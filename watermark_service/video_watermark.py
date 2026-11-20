"""Bounded local MP4 prototype; verifies visual and audio marks after encoding.

Up to 30 seconds, UHD/DCI 4K and 60 fps. Every frame carries a central
visual marker; detection samples frames and reports audio independently.
"""
from contextlib import contextmanager
from fractions import Fraction
import json
import shutil
from pathlib import Path
import subprocess
import tempfile
from threading import Timer
import time
import wave

import numpy as np
import cv2
import pywt

from . import audio_watermark as audio
from .machine_readable import ImageWatermarkCodec, PayloadCodec

VISUAL_STRENGTH = 96
AUDIO_REQUIRED_SECONDS = 5
MAX_SECONDS = 30
MAX_FPS = 60
MAX_FRAMES = 1800
MAX_WIDTH = 4096
MAX_HEIGHT = 4096
MAX_PIXELS = 4096 * 2160
MAX_OUTPUT_BYTES = 100_000_000
PROCESSING_SECONDS = 300


class VideoProcessingError(RuntimeError):
    """Video tool failure or incomplete final watermark verification."""


def is_video_file(filename):
    return Path(filename).suffix.lower() == '.mp4'



class VideoFrameCodec(ImageWatermarkCodec):
    """Same DWT/DCT/SVD bit encoding, batched over a bounded central region.

    The region is deterministic from resolution, so extraction needs no original.
    Fixed work per frame keeps Python watermarking practical at 4K/60 fps.
    """
    def __init__(self):
        super().__init__(strength=VISUAL_STRENGTH)
        n = np.arange(self.block_size, dtype=np.float32)
        self.dct = np.cos(np.pi / self.block_size * (n[None, :] + .5) * n[:, None])
        self.dct *= np.sqrt(2 / self.block_size)
        self.dct[0] /= np.sqrt(2)

    @staticmethod
    def region(image):
        height, width = image.shape[:2]
        h, w = min(height // 8 * 8, 240), min(width // 8 * 8, 320)
        y, x = (height - h) // 4 * 2, (width - w) // 4 * 2
        return y, x, h, w

    def embed(self, image, bits):
        y, x, h, w = self.region(image)
        yuv = cv2.cvtColor(image[y:y+h, x:x+w], cv2.COLOR_BGR2YUV)
        ll, details = pywt.dwt2(yuv[:, :, 0].astype(np.float32), 'haar')
        restored = pywt.idwt2((self._embed_frame(ll, bits), details), 'haar')
        yuv[:, :, 0] = np.clip(np.rint(restored), 0, 255).astype(np.uint8)
        # Luminance survives 4:2:0 chroma subsampling; images retain their codec.
        image[y:y+h, x:x+w] = cv2.cvtColor(yuv, cv2.COLOR_YUV2BGR)
        return image

    def extract(self, image, return_confidence=False):
        y, x, h, w = self.region(image)
        yuv = cv2.cvtColor(image[y:y+h, x:x+w], cv2.COLOR_BGR2YUV)
        ll, _ = pywt.dwt2(yuv[:, :, 0].astype(np.float32), 'haar')
        return self._extract_frame(ll, return_confidence=return_confidence)

    def blocks(self, frame):
        rows, cols = frame.shape
        size = self.block_size
        return frame.reshape(rows//size, size, cols//size, size).transpose(0, 2, 1, 3).reshape(-1, size, size)

    def _embed_frame(self, frame, bits):
        blocks = self.blocks(frame)
        coefficients = self.dct @ blocks @ self.dct.T
        u, singular, vt = np.linalg.svd(coefficients)
        bit = np.asarray(bits)[np.arange(len(blocks)) % len(bits)]
        phase = .25 + .5 * bit
        singular[:, 0] = np.maximum(phase, np.rint(singular[:, 0] / self.strength - phase) + phase) * self.strength
        blocks = self.dct.T @ ((u * singular[:, None, :]) @ vt) @ self.dct
        rows, cols = frame.shape
        size = self.block_size
        return blocks.reshape(rows//size, cols//size, size, size).transpose(0, 2, 1, 3).reshape(frame.shape)

    def _extract_frame(self, frame, return_confidence=False):
        blocks = self.blocks(frame)
        if len(blocks) < self.bit_length:
            raise ValueError('Not enough blocks for the watermark')
        singular = np.linalg.svd(self.dct @ blocks @ self.dct.T, compute_uv=False)
        bit = singular[:, 0] % self.strength > self.strength / 2
        positions = np.arange(len(bit)) % self.bit_length
        counts = np.bincount(positions, minlength=self.bit_length)
        ones = np.bincount(positions, weights=bit, minlength=self.bit_length)
        bits = (ones * 2 > counts).astype(np.uint8)
        confidence = float(np.mean(2 * np.maximum(ones, counts - ones) / counts - 1))
        return (bits, confidence) if return_confidence else bits


def run(arguments, deadline, *, invalid_input=False):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise VideoProcessingError('Video processing exceeded the 300 second limit.')
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        try:
            result = subprocess.run(arguments, stdin=subprocess.DEVNULL, stdout=output,
                                    stderr=errors, timeout=min(120, remaining), check=False)
        except FileNotFoundError as error:
            raise VideoProcessingError('Required video processing software is unavailable.') from error
        except subprocess.TimeoutExpired as error:
            raise VideoProcessingError('Video processing timed out.') from error
        if result.returncode:
            if invalid_input:
                raise ValueError('Upload a valid, decodable MP4 video.')
            raise VideoProcessingError('Could not decode or encode this MP4.')
        if output.tell() > 1_000_000:
            raise VideoProcessingError('Video inspection report was too large.')
        output.seek(0)
        return output.read()


def inspect_video(path, deadline=None):
    deadline = deadline or time.monotonic() + PROCESSING_SECONDS
    if not is_video_file(path):
        raise ValueError('Upload an MP4 video.')
    try:
        report = json.loads(run([
            'ffprobe', '-v', 'error', '-protocol_whitelist', 'file,pipe',
            '-format_whitelist', 'mov', '-show_streams', '-show_format', '-of', 'json', str(path),
        ], deadline, invalid_input=True))
        streams = report['streams']
        videos = [s for s in streams if s['codec_type'] == 'video']
        sounds = [s for s in streams if s['codec_type'] == 'audio']
        if len(videos) != 1 or len(sounds) > 1 or len(streams) != len(videos) + len(sounds):
            raise ValueError('Use one video track, at most one audio track, and no extra tracks.')
        video = videos[0]
        width, height = int(video['width']), int(video['height'])
        fps = Fraction(video['avg_frame_rate'])
        duration = float(video.get('duration', report['format']['duration']))
        if not 0 < duration <= MAX_SECONDS or not 0 < fps <= MAX_FPS:
            raise ValueError('MP4 prototype supports at most 30 seconds and 60 frames per second.')
        if width > MAX_WIDTH or height > MAX_HEIGHT or width * height > MAX_PIXELS:
            raise ValueError('Video resolution exceeds the 4K limit (4096×2160 or portrait equivalent).')
        if width < 96 or height < 96 or width % 2 or height % 2:
            raise ValueError('Use even video dimensions, with both width and height at least 96 pixels.')
        if any(s.get('rotation', 0) for s in video.get('side_data_list', [])) or video.get('tags', {}).get('rotate', '0') != '0':
            raise ValueError('Export the video without rotation metadata before uploading.')
        if sounds and abs(float(sounds[0].get('duration', duration)) - duration) > .1:
            raise ValueError('Audio must span the video duration; export aligned tracks first.')
        if sounds and sounds[0].get('channels') not in (1, 2):
            raise ValueError('Video audio must be mono or stereo.')
        # Inspect actual timestamps rather than silently flattening variable-rate video.
        frames = json.loads(run([
            'ffprobe', '-v', 'error', '-protocol_whitelist', 'file,pipe', '-format_whitelist', 'mov',
            '-select_streams', 'v:0', '-read_intervals', f'%+#{MAX_FRAMES + 1}', '-show_packets', '-show_entries',
            'packet=pts_time', '-of', 'json', str(path),
        ], deadline, invalid_input=True))['packets']
        timestamps = sorted(float(f['pts_time']) for f in frames)
        if not 1 <= len(timestamps) <= MAX_FRAMES:
            raise ValueError('MP4 prototype supports at most 1800 frames.')
        step = 1 / float(fps)
        if any(abs((b - a) - step) > max(0.001, step * .02)
               for a, b in zip(timestamps, timestamps[1:])):
            raise ValueError('Export this MP4 at a constant frame rate before uploading.')
        start = timestamps[0]
        if abs(start) > .05 or (sounds and abs(float(sounds[0].get('start_time', 0))) > .05):
            raise ValueError('Video and audio tracks must start together at time zero.')
        return dict(width=width, height=height, fps=str(fps), duration=duration,
                    frames=len(frames), has_audio=bool(sounds))
    except (KeyError, TypeError, ZeroDivisionError, OverflowError, json.JSONDecodeError) as error:
        raise ValueError('Could not read a supported MP4 video.') from error


def validate_video_upload(file):
    try:
        with tempfile.TemporaryDirectory(prefix='video-validate-') as directory:
            path = Path(directory) / 'upload.mp4'
            file.stream.seek(0)
            file.save(path)
            inspect_video(path)
    finally:
        file.stream.seek(0)


@contextmanager
def pipe_process(arguments, deadline, **pipes):
    """A watchdog kills blocked decoders/encoders; always reap child processes."""
    with tempfile.TemporaryFile() as errors:
        try:
            process = subprocess.Popen(arguments, stderr=errors, **pipes)
        except FileNotFoundError as error:
            raise VideoProcessingError('Required video processing software is unavailable.') from error
        timer = Timer(max(.001, deadline - time.monotonic()), process.kill)
        timer.start()
        try:
            yield process
            if process.stdin:
                process.stdin.close()
            if process.wait() != 0:
                raise VideoProcessingError('Video processing failed or exceeded its time limit.')
        finally:
            timer.cancel()
            if process.poll() is None:
                process.kill()
            process.wait()
            for stream in (process.stdin, process.stdout):
                if stream and not stream.closed:
                    stream.close()


def read_frame(stream, size):
    data = bytearray()
    while len(data) < size:
        part = stream.read(size - len(data))
        if not part:
            if data:
                raise VideoProcessingError('Video ended with an incomplete frame.')
            return None
        data.extend(part)
    return data


def decoder(path):
    return ['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-threads', '1',
            '-filter_threads', '1', '-protocol_whitelist', 'file,pipe', '-f', 'mov',
            '-noautorotate', '-i', str(path), '-map', '0:v:0', '-an',
            '-fps_mode', 'passthrough', '-pix_fmt', 'bgr24', '-f', 'rawvideo', 'pipe:1']


def extract_sound(source, destination, deadline):
    run(['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-threads', '1',
         '-protocol_whitelist', 'file,pipe', '-f', 'mov', '-i', str(source),
         '-map', '0:a:0', '-vn', '-ar', '44100', '-c:a', 'pcm_s16le',
         '-t', str(MAX_SECONDS + 1), '-fs', '6000000', '-n', str(destination)], deadline)
    with wave.open(str(destination), 'rb') as recording:
        if recording.getnframes() / recording.getframerate() > MAX_SECONDS + .1:
            raise ValueError('Decoded video audio exceeds the prototype duration limit.')



def required_audio(wav, duration):
    if duration < AUDIO_REQUIRED_SECONDS:
        return False
    with wave.open(str(wav), 'rb') as recording:
        while block := recording.readframes(65536):
            if np.any(np.abs(np.frombuffer(block, dtype='<i2').astype(np.int32)) > 1):
                return True
    return False

def recover_visual_samples(samples, payload_codec):
    """Recover only CRC/ECC-valid payloads; reject conflicting valid messages.

    Temporal majority voting can repair scattered bit errors across frames,
    but never substitutes for payload integrity/field validation.
    """
    recovered = []
    for bits in samples:
        try:
            recovered.append(payload_codec.decode(np.packbits(bits).tobytes()))
        except ValueError:
            recovered.append(None)
    valid = [item for item in recovered if item is not None]
    pooled = None
    if samples:
        majority = (np.sum(np.stack(samples), axis=0) * 2 > len(samples)).astype(np.uint8)
        try:
            pooled = payload_codec.decode(np.packbits(majority).tobytes())
        except ValueError:
            pass
    candidates = valid + ([pooled] if pooled is not None else [])
    decoded = candidates[0] if candidates and all(item == candidates[0] for item in candidates) else None
    return decoded, sum(item == decoded for item in valid), bool(decoded is not None and not valid)


def detect_video(path, deadline=None):
    deadline = deadline or time.monotonic() + PROCESSING_SECONDS
    info = inspect_video(path, deadline)
    sample_indices = set(np.linspace(0, info['frames'] - 1, min(5, info['frames']), dtype=int))
    codec, payload_codec = VideoFrameCodec(), PayloadCodec()
    samples = []
    # Accurate seeks decode only the GOP around each sample. Never pull a full
    # 4K frame through Python merely to inspect the small marked region.
    y, x, h, w = codec.region(np.empty((info['height'], info['width'], 0), np.uint8))
    for index in sorted(sample_indices):
        timestamp = max(0, (int(index) - .25) / float(Fraction(info['fps'])))
        arguments = ['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-threads', '1',
                     '-filter_threads', '1', '-protocol_whitelist', 'file,pipe',
                     '-ss', f'{timestamp:.6f}', '-f', 'mov', '-noautorotate', '-i', str(path),
                     '-map', '0:v:0', '-an', '-vf', f'crop={w}:{h}:{x}:{y}', '-frames:v', '1',
                     '-pix_fmt', 'bgr24', '-f', 'rawvideo', 'pipe:1']
        with pipe_process(arguments, deadline, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE) as process:
            raw = read_frame(process.stdout, w * h * 3)
            if raw is None:
                raise VideoProcessingError('Could not decode a sampled video frame.')
            image = np.frombuffer(raw, np.uint8).reshape(h, w, 3)
            samples.append(codec.extract(image))
    decoded, matching, temporal = recover_visual_samples(samples, payload_codec)
    picture = decoded is not None
    sound = None
    audio_required = False
    if info['has_audio']:
        with tempfile.TemporaryDirectory(prefix='video-detect-') as directory:
            wav = Path(directory) / 'audio.wav'
            extract_sound(path, wav, deadline)
            audio_required = required_audio(wav, info['duration'])
            sound = audio.find_message(wav, Path(directory) / 'report.json',
                                       command_runner=lambda args: run(args, deadline))
    detected = picture and (sound is True or not audio_required)
    result = dict(detected=detected, confidence=1.0 if detected else 0.0, mediaKind='video',
                  visualDetected=picture, audioPresent=info['has_audio'], audioDetected=sound,
                  audioRequired=audio_required,
                  sampledFrames=len(samples), matchingFrames=matching, temporalRecovery=temporal,
                  message='A picture watermark is required. Audio detection is reported separately; both marks are required '
                          'for non-silent audio in videos at least five seconds long. '
                          'Visual detection samples frames; '
                          'it does not establish AI origin or continuous watermark coverage.')
    if picture:
        statuses = {v: k for k, v in payload_codec.AI_STATUSES.items()}
        result.update(decoded=decoded, ai_status=statuses[decoded['ai_status']],
                      ai_tools=[payload_codec.AI_NAMES.get(c, 'unknown') for c in decoded['ai_codes']],
                      payload=payload_codec.encode(decoded['ai_status'], decoded['ai_codes']).hex())
    return result


def embed_video(input_path, output_path, status, ai_codes):
    input_path, output_path = Path(input_path), Path(output_path)
    if input_path.resolve() == output_path.resolve() or output_path.exists():
        raise ValueError('Use a separate, new MP4 output path.')
    deadline = time.monotonic() + PROCESSING_SECONDS
    info = inspect_video(input_path, deadline)
    codec, payload_codec = VideoFrameCodec(), PayloadCodec()
    payload = payload_codec.encode(payload_codec.AI_STATUSES[status], ai_codes)
    bits = np.unpackbits(np.frombuffer(payload, dtype=np.uint8))
    expected = payload_codec.decode(payload)
    try:
        with tempfile.TemporaryDirectory(prefix='.' + output_path.stem + '-', dir=output_path.parent) as directory:
            temporary = Path(directory)
            visual = temporary / 'visual.mp4'
            encoder = ['ffmpeg', '-nostdin', '-v', 'error', '-threads', '1', '-filter_threads', '1',
                       '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f"{info['width']}x{info['height']}",
                       '-r', info['fps'], '-i', 'pipe:0', '-an', '-c:v', 'libx264', '-threads', '1',
                       '-preset', 'ultrafast', '-crf', '16', '-maxrate', '20M', '-bufsize', '40M', '-pix_fmt', 'yuv420p', '-map_metadata', '-1',
                       '-fs', str(MAX_OUTPUT_BYTES + 1), '-n', str(visual)]
            with pipe_process(encoder, deadline, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL) as writer:
                with pipe_process(decoder(input_path), deadline, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE) as reader:
                    size = info['width'] * info['height'] * 3
                    for _ in range(info['frames']):
                        raw = read_frame(reader.stdout, size)
                        if raw is None:
                            raise VideoProcessingError('Video ended before all frames were processed.')
                        frame = np.frombuffer(raw, np.uint8).reshape(info['height'], info['width'], 3)
                        writer.stdin.write(codec.embed(frame, bits).tobytes())
                    if read_frame(reader.stdout, size) is not None:
                        raise VideoProcessingError('Video has more frames than declared.')
            source_audio_required = False
            if info['has_audio']:
                source, marked = temporary / 'source.wav', temporary / 'marked.wav'
                extract_sound(input_path, source, deadline)
                source_audio_required = required_audio(source, info['duration'])
                try:
                    run(['audiowmark', 'add', '--strength', str(audio.WATERMARK_STRENGTH),
                         str(source), str(marked), audio.WATERMARK_MESSAGE], deadline)
                except VideoProcessingError:
                    if time.monotonic() >= deadline:
                        raise
                    shutil.copyfile(source, marked)
                run(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(visual), '-i', str(marked),
                     '-map', '0:v:0', '-map', '1:a:0', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k',
                     '-map_metadata', '-1', '-movflags', '+faststart', '-fs', str(MAX_OUTPUT_BYTES + 1),
                     '-n', str(output_path)], deadline)
            else:
                shutil.copyfile(visual, output_path)
            if output_path.stat().st_size > MAX_OUTPUT_BYTES:
                raise ValueError('Processed video exceeds the 100 MB file limit.')
            output_info = inspect_video(output_path, deadline)
            if (output_info['frames'] != info['frames'] or output_info['has_audio'] != info['has_audio']
                    or abs(output_info['duration'] - info['duration']) > .1):
                raise VideoProcessingError('Video timing or tracks changed unexpectedly.')
            result = detect_video(output_path, deadline)
            if info['has_audio'] and not result['audioDetected'] and not source_audio_required and not result['audioRequired']:
                output_path.unlink()
                run(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(visual), '-i', str(input_path),
                     '-map', '0:v:0', '-map', '1:a:0', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k',
                     '-t', str(info['duration']), '-map_metadata', '-1', '-movflags', '+faststart',
                     '-fs', str(MAX_OUTPUT_BYTES + 1), '-n', str(output_path)], deadline)
                if output_path.stat().st_size > MAX_OUTPUT_BYTES:
                    raise ValueError('Processed video exceeds the 100 MB file limit.')
                result = detect_video(output_path, deadline)
            if (not result['detected'] or result.get('decoded') != expected
                    or (source_audio_required and not result['audioDetected'])):
                raise VideoProcessingError('Final MP4 watermark verification failed; no result is available.')
            return result
    except Exception:
        output_path.unlink(missing_ok=True)
        raise
