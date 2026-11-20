"""Reproducible synthetic AC-03 evaluation; does not establish real-AI accuracy.

Run inside the application image with this script mounted read-only and an output
folder writable. Every attempted case stays in the success-rate denominator.
"""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile
import time

from watermark_service.video_watermark import embed_video, detect_video, inspect_video

# Fixed before evaluation: do not discard failed inputs or change the denominator.
CASES = [
    ('144p-single-frame', 256, 144, 60, 1/60, 'testsrc2', None),
    ('144p-sub-half-second', 256, 144, 60, .25, 'testsrc2', None),
    ('144p-exact-30-seconds', 256, 144, 60, 30, 'testsrc2', None),
    ('144p-fractional-fps', 256, 144, '30000/1001', .4, 'testsrc2', None),
    ('short-audio', 256, 144, 60, .25, 'testsrc2', 'tone'),
    ('short-silent-track', 256, 144, 60, .25, 'testsrc2', 'silence'),
    ('480p-half-second', 640, 480, 30, .5, 'testsrc2', None),
    ('144p-30s-audio', 256, 144, 60, 30, 'testsrc2', 'tone'),
    ('480p-audio', 640, 480, 30, 12, 'testsrc2', 'tone'),
    ('720p-60fps', 1280, 720, 60, 1, 'testsrc2', None),
    ('1080p-60fps', 1920, 1080, 60, 1, 'testsrc2', None),
    ('uhd-4k-short', 3840, 2160, 60, .1, 'testsrc2', None),
    ('uhd-4k-30s-60fps', 3840, 2160, 60, 30, 'testsrc2', None),
    ('uhd-4k-30fps', 3840, 2160, 30, .2, 'testsrc2', None),
    ('dci-4k', 4096, 2160, 60, .1, 'testsrc2', None),
    ('portrait-4k', 2160, 3840, 60, .1, 'testsrc2', None),
    ('144p-bars', 256, 144, 30, .25, 'smptebars', None),
    ('144p-gray', 256, 144, 30, .25, 'color=c=gray', None),
    ('144p-black', 256, 144, 30, .25, 'color=c=black', None),
    ('144p-white', 256, 144, 30, .25, 'color=c=white', None),
    ('480p-rgb-pattern', 640, 480, 30, .5, 'testsrc', None),
    ('144p-portrait', 144, 256, 60, .25, 'testsrc2', None),
    ('144p-noise', 256, 144, 60, .5, 'testsrc2|noise=all_seed=30861:alls=20:allf=t+u', None),
    ('720p-noisy-motion', 1280, 720, 60, .5, 'testsrc2|noise=all_seed=30861:alls=20:allf=t+u', None),
    ('480p-scene-change', 640, 480, 30, 1, 'testsrc2|negate=enable=gte(t\\,0.5)', None),
    ('ultrawide-4k', 4096, 144, 60, .25, 'testsrc2', None),
    ('uhd-4k-30s-60fps-stereo', 3840, 2160, 60, 30, 'testsrc2', 'stereo'),
]


def generate(path, width, height, fps, seconds, pattern, sound):
    pattern, _, visual_filter = pattern.partition('|')
    separator = ':' if '=' in pattern else '='
    source = f'{pattern}{separator}size={width}x{height}:rate={fps}'
    command = ['ffmpeg', '-nostdin', '-v', 'error', '-threads', '1', '-filter_threads', '1',
               '-f', 'lavfi', '-i', source]
    if sound:
        command += ['-f', 'lavfi', '-i', ('anullsrc=r=44100:cl=mono' if sound == 'silence'
                                         else 'sine=frequency=440:sample_rate=44100')]
    command += ['-t', f'{seconds:.9f}', '-c:v', 'libx264', '-threads', '1', '-preset', 'ultrafast',
                '-b:v', '10M', '-maxrate', '10M', '-bufsize', '20M', '-pix_fmt', 'yuv420p']
    if visual_filter:
        command += ['-vf', visual_filter]
    if sound == 'stereo':
        command += ['-ac', '2']
    if sound:
        command += ['-c:a', 'aac', '-b:a', '192k']
    subprocess.run(command + ['-n', str(path)], check=True, capture_output=True, timeout=300)


def check_playable_and_editable(path, edited):
    # Decode every frame/audio sample, then exercise seek+trim+stream-copy editing.
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-threads', '1',
                    '-i', str(path), '-map', '0:v:0', '-map', '0:a?', '-f', 'null', '-'],
                   check=True, capture_output=True, timeout=300)
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-ss', '0', '-i', str(path),
                    '-t', '0.1', '-map', '0', '-c', 'copy', str(edited)],
                   check=True, capture_output=True, timeout=30)
    assert edited.stat().st_size > 0
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-threads', '1',
                    '-i', str(edited), '-map', '0:v:0', '-map', '0:a?', '-f', 'null', '-'],
                   check=True, capture_output=True, timeout=30)



def summarize(rows, planned, full_suite):
    passed = sum(row['passed'] for row in rows)
    complete = len(rows) == planned
    return dict(kind='synthetic clips using this application detector; not real-AI or cross-team accuracy',
                cases=rows, planned=planned, attempted=len(rows), passed=passed,
                failed=sum(not row['passed'] for row in rows), complete=complete,
                full_suite=full_suite, end_to_end_success_rate=passed/planned,
                threshold=.9, acceptance_met_for_synthetic_set=bool(full_suite and complete and passed/planned >= .9),
                all_cases_passed=complete and passed == planned)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--only', help='Evaluate a single named case')
    parser.add_argument('--keep-media', action='store_true')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    cases = [c for c in CASES if not args.only or c[0] == args.only]
    if not cases:
        parser.error('Unknown case')
    rows = []
    for index, (name, width, height, fps, seconds, pattern, sound) in enumerate(cases):
        with tempfile.TemporaryDirectory(prefix='video-ac03-', dir=args.output) as directory:
            directory = Path(directory)
            source, marked = directory / 'source.mp4', directory / 'marked.mp4'
            row = dict(name=name, width=width, height=height, fps=str(fps), requested_seconds=seconds,
                       passed=False, synthetic=True)
            try:
                generate(source, width, height, fps, seconds, pattern, sound)
                row['input_bytes'] = source.stat().st_size
                assert row['input_bytes'] <= 100_000_000
                row['unmarked_control'] = detect_video(source)
                assert not row['unmarked_control']['detected'], 'Unmarked control was detected'
                before = inspect_video(source)
                status, codes = [('generated', [1]), ('edited', [1, 5]), ('both', [3, 5])][index % 3]
                started = time.monotonic()
                row['embedding_detection'] = embed_video(source, marked, status, codes)
                row['processing_seconds'] = round(time.monotonic() - started, 3)
                result = detect_video(marked)
                row['independent_detection'] = result
                expected_status = {'generated': 1, 'edited': 2, 'both': 3}[status]
                assert result['detected'] and result['decoded'] == dict(ai_status=expected_status, ai_count=len(codes), ai_codes=codes)
                after = inspect_video(marked)
                assert (before['width'], before['height'], before['frames'], before['fps'], before['has_audio']) == (after['width'], after['height'], after['frames'], after['fps'], after['has_audio'])
                assert abs(before['duration'] - after['duration']) < .05
                if sound:
                    channels=[]
                    for media in (source, marked):
                        probe=subprocess.run(['ffprobe','-v','error','-select_streams','a:0',
                                              '-show_entries','stream=channels,start_time,duration','-of','json',str(media)],
                                             capture_output=True,text=True,check=True,timeout=30)
                        channels.append(json.loads(probe.stdout)['streams'][0])
                    assert channels[0]['channels']==channels[1]['channels']
                    assert abs(float(channels[0].get('start_time',0))-float(channels[1].get('start_time',0)))<=.05
                    assert abs(float(channels[0]['duration'])-float(channels[1]['duration']))<=.05
                    row['audio_streams_before_after']=channels
                row['output_bytes'] = marked.stat().st_size
                assert row['output_bytes'] <= 100_000_000
                check_playable_and_editable(marked, directory / 'edited.mp4')
                row['playback_decode_and_edit'] = True
                row['passed'] = True
                if args.keep_media:
                    import shutil
                    shutil.copyfile(source, args.output / (name + '-original.mp4'))
                    shutil.copyfile(marked, args.output / (name + '-watermarked.mp4'))
            except Exception as error:
                row['error'] = f'{type(error).__name__}: {error}'
                if isinstance(error, subprocess.CalledProcessError):
                    row['tool_error'] = error.stderr.decode(errors='replace')[-1500:]
            rows.append(row)
            report = summarize(rows, len(cases), not args.only)
            (args.output / 'report.json').write_text(json.dumps(report, indent=2))
            print(('PASS ' if row['passed'] else 'FAIL ') + name + ' ' + str(row.get('processing_seconds', ''))
                  + ' ' + row.get('error', ''), flush=True)
    return 0 if all(r['passed'] for r in rows) else 1


if __name__ == '__main__':
    raise SystemExit(main())
