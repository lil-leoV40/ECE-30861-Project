"""WAV/MP3 watermarking using audiowmark and FFmpeg.

Exact message recovery identifies a public marker, not AI origin, authenticity,
or continuous coverage. Outputs are verified after their final encoding.
"""
import hashlib
import json
import logging
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

AUDIO_EXTENSIONS = {"wav", "mp3"}
WATERMARK_MESSAGE = hashlib.sha256(b"ECE-30861 audio watermark v1").hexdigest()[:32]
WATERMARK_STRENGTH = 10
COMMAND_TIMEOUT = 120
MAX_DECODED_BYTES = 200_000_000
MAX_OUTPUT_BYTES = 100_000_000
MAX_REPORT_BYTES = 1_000_000
logger = logging.getLogger(__name__)


class AudioProcessingError(RuntimeError):
    """A server tool failed, rather than the user supplying invalid audio."""


def is_audio_file(filename):
    return Path(filename).suffix.lower().lstrip(".") in AUDIO_EXTENSIONS


def run_command(arguments, *, invalid_input=False):
    # Files avoid accumulating decoder output in RAM; no shell interprets paths.
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        try:
            result = subprocess.run(
                arguments, stdin=subprocess.DEVNULL, stdout=output, stderr=errors,
                timeout=COMMAND_TIMEOUT, check=False,
            )
        except FileNotFoundError as error:
            raise AudioProcessingError("Required audio processing software is unavailable.") from error
        except subprocess.TimeoutExpired as error:
            raise AudioProcessingError("Audio processing timed out.") from error
        if result.returncode != 0:
            errors.seek(0)
            logger.warning("%s failed: %s", arguments[0], errors.read(4096).decode("utf-8", errors="replace"))
            if invalid_input:
                raise ValueError("Upload a valid WAV or MP3 recording.")
            raise AudioProcessingError("Audio processing failed.")
        if output.tell() > MAX_REPORT_BYTES:
            raise AudioProcessingError("Audio tool returned an oversized report.")
        output.seek(0)
        return output.read().decode("utf-8", errors="replace")


def inspect_audio(path):
    path = Path(path)
    if not is_audio_file(path.name):
        raise ValueError("Upload a WAV or MP3 recording.")
    raw = run_command([
        "ffprobe", "-v", "error", "-protocol_whitelist", "file,pipe",
        "-format_whitelist", "wav,mp3", "-select_streams", "a", "-show_entries",
        "format=format_name:stream=codec_type,codec_name,channels",
        "-of", "json", str(path),
    ], invalid_input=True)
    try:
        information = json.loads(raw)
        streams = information["streams"]
        formats = information["format"]["format_name"].split(",")
        if (len(streams) != 1 or streams[0].get("codec_type") != "audio"
                or streams[0].get("channels") not in (1, 2)):
            raise ValueError("Use a mono or stereo recording with one audio track.")
        extension = path.suffix.lower().lstrip(".")
        if extension not in formats:
            raise ValueError("The audio format does not match its extension.")
        if extension == "mp3" and streams[0].get("codec_name") != "mp3":
            raise ValueError("Upload a valid MP3 recording.")
    except (KeyError, TypeError, json.JSONDecodeError) as error:
        raise AudioProcessingError("Could not read the audio inspection report.") from error


def check_wav_data(path):
    """Check declared PCM frames, including truncated uploaded WAV files."""
    try:
        with wave.open(str(path), "rb") as reader:
            remaining = reader.getnframes()
            if not remaining:
                raise ValueError("The recording contains no audio samples.")
            frame_size = reader.getnchannels() * reader.getsampwidth()
            while remaining:
                count = min(remaining, 65536)
                if len(reader.readframes(count)) != count * frame_size:
                    raise ValueError("The WAV recording is truncated.")
                remaining -= count
    except (wave.Error, EOFError) as error:
        raise ValueError("Upload a valid uncompressed PCM WAV recording.") from error


def decode_audio(source, destination):
    # Extra headroom ensures hitting FFmpeg's stop limit is rejected, not
    # silently accepted as a shorter, successfully decoded recording.
    run_command([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror",
        "-protocol_whitelist", "file,pipe",
        "-f", Path(source).suffix.lower().lstrip("."), "-i", str(source),
        "-map", "0:a:0", "-vn", "-ar", "44100", "-c:a", "pcm_s16le",
        "-fs", str(MAX_DECODED_BYTES + 65536), "-n", str(destination),
    ], invalid_input=True)
    if Path(destination).stat().st_size > MAX_DECODED_BYTES:
        raise ValueError("The recording is too large after audio decoding.")
    check_wav_data(destination)


def validate_audio_upload(file):
    """Validate actual media and rewind the caller's upload stream."""
    try:
        with tempfile.TemporaryDirectory(prefix="audio-validate-") as directory:
            source = Path(directory) / ("upload" + Path(file.filename).suffix.lower())
            with source.open("wb") as destination:
                file.stream.seek(0)
                shutil.copyfileobj(file.stream, destination)
            inspect_audio(source)
            if source.suffix == ".wav":
                check_wav_data(source)
            decode_audio(source, Path(directory) / "validated.wav")
    finally:
        file.stream.seek(0)


def find_message(wav_path, report_path, *, command_runner=None):
    command_runner = command_runner or run_command
    command_runner(["audiowmark", "get", "--json", str(report_path), str(wav_path)])
    if report_path.stat().st_size > MAX_REPORT_BYTES:
        raise AudioProcessingError("Audio detector returned an oversized report.")
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
        matches = report["matches"]
        if not isinstance(matches, list) or any(not isinstance(m, dict) for m in matches):
            raise ValueError("Invalid detector matches")
    except (KeyError, TypeError, ValueError) as error:
        raise AudioProcessingError("Could not read the audio detection report.") from error
    return any(match.get("bits") == WATERMARK_MESSAGE for match in matches)


def detect_audio(path):
    path = Path(path)
    with tempfile.TemporaryDirectory(prefix="audio-detect-") as directory:
        temporary = Path(directory)
        inspect_audio(path)
        if path.suffix.lower() == ".wav":
            check_wav_data(path)
        decoded = temporary / "decoded.wav"
        decode_audio(path, decoded)
        detected = find_message(decoded, temporary / "detection.json")
    return {
        "detected": detected,
        "mediaKind": "audio",
        # API compatibility: binary match indicator, not a calibrated score.
        "confidence": 1.0 if detected else 0.0,
        "message": ("This application's audio watermark was detected." if detected
                    else "This application's audio watermark was not detected."),
    }


def embed_audio(input_path, output_path):
    input_path, output_path = Path(input_path), Path(output_path)
    if input_path.resolve() == output_path.resolve():
        raise ValueError("Input and output must be separate files.")
    if output_path.exists():
        raise ValueError("Refusing to overwrite an existing output.")
    if (not is_audio_file(input_path.name)
            or output_path.suffix.lower() != input_path.suffix.lower()):
        raise ValueError("Output must keep the WAV or MP3 input format.")
    try:
        with tempfile.TemporaryDirectory(prefix="audio-embed-") as directory:
            temporary = Path(directory)
            inspect_audio(input_path)
            if input_path.suffix.lower() == ".wav":
                check_wav_data(input_path)
            decoded, marked = temporary / "decoded.wav", temporary / "marked.wav"
            decode_audio(input_path, decoded)
            if find_message(decoded, temporary / "existing.json"):
                shutil.copyfile(input_path, output_path)
            else:
                run_command([
                    "audiowmark", "add", "--strength", str(WATERMARK_STRENGTH),
                    str(decoded), str(marked), WATERMARK_MESSAGE,
                ])
                if output_path.suffix.lower() == ".mp3":
                    run_command([
                        "ffmpeg", "-nostdin", "-v", "error", "-i", str(marked),
                        "-codec:a", "libmp3lame", "-b:a", "192k", "-n", str(output_path),
                    ])
                else:
                    shutil.copyfile(marked, output_path)
            if output_path.stat().st_size > MAX_OUTPUT_BYTES:
                raise ValueError("The processed audio exceeds the 100 MB file limit.")
            result = detect_audio(output_path)
            if not result["detected"]:
                raise ValueError("The processed audio failed watermark verification. Try a longer recording.")
            return result
    except Exception:
        output_path.unlink(missing_ok=True)
        raise
