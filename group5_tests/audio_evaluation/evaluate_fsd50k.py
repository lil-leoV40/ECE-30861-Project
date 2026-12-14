"""Evaluate a prepared real-audio corpus without requiring every sample to pass.

Uses the application's actual audio wrapper, not a running API server. This is
an evaluation report, separate from regression tests and deployed-service tests.
"""
import argparse
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import itertools
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from watermark_service import audio_watermark as audio


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def command(arguments):
    process = subprocess.run(arguments, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             timeout=120, check=False)
    if process.returncode:
        raise RuntimeError(process.stderr.decode(errors='replace')[-2000:])
    return process.stdout.decode()


def inspect(path):
    raw = command(['ffprobe', '-v', 'error', '-select_streams', 'a:0',
                   '-show_entries', 'format=duration:stream=channels,sample_rate',
                   '-of', 'json', str(path)])
    info = json.loads(raw)
    return dict(duration=float(info['format']['duration']),
                channels=int(info['streams'][0]['channels']),
                sample_rate=int(info['streams'][0]['sample_rate']))


def convert(source, destination, start, length, channels):
    args = ['ffmpeg', '-nostdin', '-v', 'error', '-i', str(source),
            '-ss', str(start), '-t', str(length), '-ar', '44100', '-ac', str(channels)]
    args += (['-c:a', 'libmp3lame', '-b:a', '128k'] if destination.suffix == '.mp3'
             else ['-c:a', 'pcm_s16le'])
    command(args + ['-n', str(destination)])


def evaluate_case(source, seconds, channels, extension, temporary):
    input_path = temporary / f'input.{extension}'
    output_path = temporary / f'marked.{extension}'
    row = dict(stage='prepare', success=False)
    began = time.monotonic()
    try:
        convert(source, input_path, 0, seconds, channels)
        row['input_sha256'] = digest(input_path)
        row['input_info'] = inspect(input_path)
        row['stage'] = 'unmarked_detection'
        row['original_detected'] = audio.detect_audio(input_path)['detected']
        row['stage'] = 'embed_and_verify'
        audio.embed_audio(input_path, output_path)
        row['output_sha256'] = digest(output_path)
        row['output_info'] = inspect(output_path)
        row['stage'] = 'redetect'
        row['marked_detected'] = audio.detect_audio(output_path)['detected']
        row['channels_preserved'] = row['output_info']['channels'] == row['input_info']['channels']
        row['duration_preserved'] = abs(row['output_info']['duration'] -
                                        row['input_info']['duration']) <= .1
        row['success'] = (row['original_detected'] is False and
                          row['marked_detected'] is True and
                          row['channels_preserved'] and row['duration_preserved'])
        # Excerpts come from an already marked final file, then are saved again.
        row['stage'] = 'excerpts'
        row['excerpts'] = []
        if seconds >= 5:
            for number, start in enumerate(sorted({0, (seconds - 5) / 2, seconds - 5})):
                excerpt = temporary / f'excerpt-{number}.{extension}'
                convert(output_path, excerpt, start, 5, channels)
                row['excerpts'].append(dict(start_seconds=start, seconds=5,
                                            detected=audio.detect_audio(excerpt)['detected']))
        row['stage'] = 'complete'
    except Exception as error:
        row['error_type'] = type(error).__name__
        row['error'] = str(error)
        row['success'] = False
    row['elapsed_seconds'] = round(time.monotonic() - began, 3)
    return row


def summarize(rows):
    groups = defaultdict(list)
    for row in rows:
        key = (row['category'], row['seconds'], row['format'], row['channels'])
        groups[key].append(row)
    summary = []
    for key, group in sorted(groups.items()):
        attempted = [row for row in group if not row.get('unavailable')]
        judged_originals = [row for row in attempted if 'original_detected' in row]
        excerpts = [excerpt for row in attempted for excerpt in row.get('excerpts', [])]
        summary.append(dict(category=key[0], seconds=key[1], format=key[2], channels=key[3],
                            planned=len(group), attempted=len(attempted),
                            unavailable=len(group) - len(attempted),
                            successful=sum(row['success'] for row in attempted),
                            original_detection_results=len(judged_originals),
                            original_false_positives=sum(row['original_detected'] for row in judged_originals),
                            excerpt_checks=len(excerpts),
                            excerpts_detected=sum(excerpt['detected'] for excerpt in excerpts)))
    return summary


def evaluate(options):
    manifest_path = options.manifest.resolve()
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    sources = []
    for sample in manifest['samples']:
        path = (manifest_path.parent / sample['file']).resolve()
        if not path.is_relative_to(manifest_path.parent) or digest(path) != sample['sha256']:
            raise ValueError(f'Invalid source path or checksum: {sample["id"]}')
        sources.append((sample, path, inspect(path)))
    options.output.mkdir(parents=True, exist_ok=False)
    rows = []
    results_path = options.output / 'results.jsonl'
    started = datetime.now(timezone.utc).isoformat()
    with results_path.open('x', encoding='utf-8') as results:
        for (sample, path, source_info), seconds, channels, extension in itertools.product(
                sources, options.lengths, options.channels, ['wav', 'mp3']):
            row = dict(id=sample['id'], category=sample['category'], seconds=seconds,
                       format=extension, channels=channels,
                       source_channels=source_info['channels'], source_sha256=sample['sha256'])
            if source_info['duration'] + .001 < seconds:
                row.update(unavailable='Source shorter than requested duration; no padding or looping')
            else:
                with tempfile.TemporaryDirectory(prefix='fsd50k-eval-') as directory:
                    row.update(evaluate_case(path, seconds, channels, extension, Path(directory)))
            rows.append(row)
            results.write(json.dumps(row) + '\n')
            results.flush()
            outcome = 'unavailable' if row.get('unavailable') else ('pass' if row['success'] else 'failed')
            print(f'{len(rows)} {sample["category"]} {sample["id"]} '
                  f'{seconds}s {channels}ch {extension}: {outcome}', flush=True)
    report = dict(started_utc=started, finished_utc=datetime.now(timezone.utc).isoformat(),
                  manifest_sha256=digest(manifest_path),
                  audio_module_sha256=digest(Path(audio.__file__)),
                  evaluator_sha256=digest(Path(__file__)),
                  strength=audio.WATERMARK_STRENGTH, marker=audio.WATERMARK_MESSAGE,
                  ffmpeg_version=command(['ffmpeg', '-version']).splitlines()[0],
                  lengths=options.lengths, channels=options.channels,
                  planned=len(rows), attempted=sum(not row.get('unavailable') for row in rows),
                  successful=sum(row.get('success', False) for row in rows),
                  summary=summarize(rows),
                  limitations=['Pilot selection is not representative of all audio.',
                               'Cases derived from one recording are not independent samples.',
                               'Stereo from a mono source duplicates channels; it is not native stereo evidence.',
                               'Success counts exclude excerpt results; excerpt results are reported separately.',
                               'No listening, browser, HTTP API, or deployed-service evaluation is performed.'])
    (options.output / 'summary.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(f'Complete: {report["successful"]}/{report["attempted"]} successful; '
          f'{report["planned"] - report["attempted"]} unavailable. Report: {options.output}', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--lengths', type=float, nargs='+', default=[1, 2, 3, 5, 10, 30])
    parser.add_argument('--channels', type=int, nargs='+', default=[1, 2])
    options = parser.parse_args()
    if any(not 0 < value <= 30 for value in options.lengths) or any(value not in [1, 2] for value in options.channels):
        parser.error('lengths must be above zero and at most 30; channels must be 1 or 2')
    if len(set(options.lengths)) != len(options.lengths) or len(set(options.channels)) != len(options.channels):
        parser.error('lengths and channels must not contain duplicates')
    evaluate(options)
