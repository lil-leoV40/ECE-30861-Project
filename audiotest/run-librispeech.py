from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import os
import json
from math import comb
import time

import requests

ROOT = Path(os.environ['AUDIO_TEST_DATA']) / 'librispeech-voice-pilot'
BASE = os.environ['AUDIO_TEST_URL']
RUN = Path(os.environ['AUDIO_TEST_RESULTS']) / 'librispeech'
RUN.mkdir(exist_ok=False)
manifest_path = ROOT / 'input-manifest.json'
manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
started = datetime.now(timezone.utc).isoformat()
items = [(s['speaker_id'], kind, s[kind]) for s in manifest['samples'] for kind in ('wav', 'mp3')]

def detect(data, filename):
    response = requests.post(BASE + '/detect', files={'file': (filename, data)}, timeout=130)
    body = response.json()
    return {'http': response.status_code, 'detected': body.get('detected'), 'code': body.get('code')}

def check(item):
    speaker, kind, metadata = item
    report = {'speaker_id': speaker, 'format': kind, 'input': metadata['file'],
              'expected': {'original_detected': False, 'marked_detected': True}}
    path = ROOT / metadata['file']
    data = path.read_bytes()
    assert hashlib.sha256(data).hexdigest() == metadata['sha256'], path
    try:
        report['original'] = detect(data, path.name)
    except Exception as exc:
        report['original_error'] = str(exc)
    stage = 'embed'
    try:
        response = requests.post(BASE + '/watermark-jobs', files={'file': (path.name, data)}, timeout=130)
        job = response.json()
        report['embed_http'] = response.status_code
        if response.status_code != 202:
            report['embed_error'] = job
            return report
        endpoint = BASE + '/watermark-jobs/' + job['id']
        stage = 'poll'
        deadline = time.monotonic() + 240
        while job['status'] in ('queued', 'processing') and time.monotonic() < deadline:
            time.sleep(1)
            response = requests.get(endpoint, timeout=20)
            response.raise_for_status()
            job = response.json()
        report['job_status'] = job['status']
        if job['status'] != 'completed':
            report['embed_error'] = job.get('error') or 'Job polling deadline exceeded'
            return report
        stage = 'download'
        response = requests.get(endpoint + '/result', timeout=30)
        report['download_http'] = response.status_code
        response.raise_for_status()
        data = response.content
        assert data, 'Empty result file'
        report['output_bytes'] = len(data)
        report['output_sha256'] = hashlib.sha256(data).hexdigest()
        stage = 'redetect'
        report['marked'] = detect(data, 'marked-' + path.name)
    except Exception as exc:
        report[stage + '_error'] = str(exc)
    return report

def lower_exact(k, n):
    if k == 0:
        return 0.0
    low, high = 0.0, 1.0
    for _ in range(55):
        p = (low + high) / 2
        tail = sum(comb(n, i) * p**i * (1-p)**(n-i) for i in range(k, n+1))
        if tail < 0.025:
            low = p
        else:
            high = p
    return (low + high) / 2

def stat(k, n):
    return {'count': k, 'total': n, 'rate': k/n,
            'exact_95_ci': [lower_exact(k, n), 1-lower_exact(n-k, n)]} if n else {'count':k, 'total':n}

results = []
with (RUN / 'results.jsonl').open('x', encoding='utf-8') as file, ThreadPoolExecutor(max_workers=2) as pool:
    for future in as_completed([pool.submit(check, item) for item in items]):
        result = future.result()
        results.append(result)
        file.write(json.dumps(result) + '\n')
        file.flush()
        print(len(results), result['speaker_id'], result['format'], result.get('original'),
              result.get('job_status'), result.get('marked'), flush=True)
assert len(results) == 40
summary = {}
for kind in ('wav', 'mp3'):
    rows = [r for r in results if r['format'] == kind]
    valid = [r for r in rows if r.get('original', {}).get('http') == 200 and isinstance(r['original']['detected'], bool)]
    downloaded = [r for r in rows if r.get('output_bytes', 0) > 0]
    marked = [r for r in rows if r.get('marked', {}).get('http') == 200 and r['marked']['detected'] is True]
    summary[kind] = {
        'original_detection_errors': len(rows)-len(valid),
        'false_positive_rate': stat(sum(r['original']['detected'] for r in valid), len(valid)),
        'embed_and_download_success': stat(len(downloaded), len(rows)),
        'end_to_end_success': stat(len(marked), len(rows)),
    }
details = {'run': RUN.parent.name, 'started_utc': started, 'finished_utc': datetime.now(timezone.utc).isoformat(),
           'manifest_sha256': hashlib.sha256(manifest_path.read_bytes()).hexdigest(), 'metrics':summary}
(RUN / 'summary.json').write_text(json.dumps(details, indent=2) + '\n', encoding='utf-8')
print(json.dumps(summary), flush=True)


