#!/usr/bin/env python3
"""Explainable release workflow: preview by default; deploy only on explicit request."""
import argparse
import copy
from datetime import datetime, timezone
import io
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import time
from urllib.parse import urlsplit
import uuid

import requests
from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[1]


def command(args, *, cwd=ROOT, timeout=900, env=None):
    # Argument lists avoid shell interpretation of paths and user input.
    result = subprocess.run(args, cwd=cwd, text=True, capture_output=True, timeout=timeout, env=env)
    if result.returncode:
        raise RuntimeError(f'{args[0]} {args[1]} failed: {result.stderr[-1500:]}')
    return result.stdout.strip()


def save_container_logs(container, directory, report):
    """Docker emits application stderr separately; retain both output streams."""
    path = directory / 'local-container.log'
    try:
        result = subprocess.run(['docker', 'logs', '--tail', '200', container],
                                text=True, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=20)
        path.write_text(result.stdout or '')
        report['local_container_log'] = str(path)
        print(f'Local container logs saved to {path}')
    except Exception as exc:
        # Diagnostics must not replace the original failure or prevent cleanup.
        report['local_container_log_error'] = str(exc)


def aws(profile, *args):
    return json.loads(command(['aws', '--profile', profile, '--region', 'us-east-2',
                               '--output', 'json', '--no-cli-pager', *args]))


def parse_upload_output(output, service_name):
    """Plugin output is version-dependent: JSON or a text registration receipt."""
    prefix = ':' + service_name + '.release.'
    pattern = re.escape(prefix) + r'[1-9][0-9]*'
    try:
        result = json.loads(output)
    except json.JSONDecodeError:
        result = None
    if isinstance(result, dict):
        image = (result.get('containerImage') or {}).get('image')
        if isinstance(image, str) and re.fullmatch(pattern, image):
            return result
    images = set(re.findall(r'(?<![\w.:-])' + pattern + r'(?![\w.])', output))
    if len(images) != 1:
        raise RuntimeError('Upload may have completed, but no unique registered image was identified. '
                           'Inspect upload-output.log and service state before retrying.')
    return {'containerImage': {'image': images.pop()}}


def push_image(profile, service_name, tag, output_path=None):
    # Older helper SDKs may not understand aws-login profiles or inherit --profile.
    # Let the CLI resolve its login, and pass short-lived credentials only to this
    # subprocess. Never print or persist credential output or change os.environ.
    credentials = json.loads(command([
        'aws', '--profile', profile, '--region', 'us-east-2', '--no-cli-pager',
        'configure', 'export-credentials', '--format', 'process']))
    variables = {'AWS_ACCESS_KEY_ID': 'AccessKeyId',
                 'AWS_SECRET_ACCESS_KEY': 'SecretAccessKey',
                 'AWS_SESSION_TOKEN': 'SessionToken'}
    if any(not isinstance(credentials.get(field), str) or not credentials[field]
           for field in variables.values()):
        raise RuntimeError('CLI did not export complete temporary credentials; verify your aws-project login.')
    environment = os.environ.copy()
    environment.update({key: credentials[field] for key, field in variables.items()})
    environment.pop('AWS_PROFILE', None)
    environment.pop('AWS_DEFAULT_PROFILE', None)
    environment.update({'AWS_REGION': 'us-east-2', 'AWS_DEFAULT_REGION': 'us-east-2',
                        'AWS_EC2_METADATA_DISABLED': 'true'})
    if not environment.get('DOCKER_HOST'):
        endpoint = command(['docker', 'context', 'inspect', '--format', '{{.Endpoints.docker.Host}}'])
        if not endpoint:
            raise RuntimeError('Docker context did not provide an endpoint.')
        environment['DOCKER_HOST'] = endpoint
    # Do not forward a profile: it makes the helper re-resolve that profile
    # instead of using the temporary credentials supplied above.
    result = command(['aws', '--region', 'us-east-2',
                      '--output', 'json', '--no-cli-pager', 'lightsail',
                      'push-container-image', '--service-name', service_name,
                      '--image', tag, '--label', 'release'], env=environment)
    if output_path is not None:
        output_path.write_text(result)
    return parse_upload_output(result, service_name)


def service(profile, name):
    found = aws(profile, 'lightsail', 'get-container-services', '--service-name', name)['containerServices']
    if len(found) != 1:
        raise RuntimeError('Expected exactly one existing service; this script does not create services.')
    return found[0]


def deployment_payload(live, image):
    current = live.get('currentDeployment', {})
    if current.get('state') != 'ACTIVE' or live.get('nextDeployment'):
        raise RuntimeError('Service must have one active deployment and no pending deployment.')
    containers = current.get('containers', {})
    if len(containers) != 1:
        raise RuntimeError('This workflow supports exactly one container; review multi-container releases manually.')
    endpoint = current['publicEndpoint']
    name = endpoint['containerName']
    # Copy only fields accepted by the deployment API. Preserve live settings,
    # especially the tester host allowlist; the old checked-in JSON may be stale.
    payload = {'serviceName': live['containerServiceName'], 'containers': {}}
    config = containers[name]
    payload['containers'][name] = {k: copy.deepcopy(config[k]) for k in
                                  ('command', 'environment', 'ports') if k in config}
    payload['containers'][name]['image'] = image
    payload['publicEndpoint'] = {k: copy.deepcopy(endpoint[k]) for k in
                                 ('containerName', 'containerPort', 'healthCheck') if k in endpoint}
    return payload


def wait_active(profile, name, version, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        live = service(profile, name)
        current = live.get('currentDeployment', {})
        pending = live.get('nextDeployment', {}) or {}
        for dep in (current, pending):
            if dep.get('version') == version and dep.get('state') == 'FAILED':
                raise RuntimeError(f'Deployment {version} failed; inspect Lightsail logs.')
        if current.get('version') == version and current.get('state') == 'ACTIVE':
            return live
        if current.get('version', 0) > version or pending.get('version', 0) > version:
            raise RuntimeError('A different release superseded this release; validation stopped.')
        print(f'Waiting for deployment {version} to become ACTIVE...', flush=True)
        time.sleep(10)
    raise TimeoutError('Deployment did not become active within the allowed time.')


def validate(base, report, job_timeout=90):
    parts = urlsplit(base)
    if parts.scheme not in ('http', 'https') or not parts.netloc or parts.path not in ('', '/') or parts.query or parts.fragment or parts.username:
        raise ValueError('Use the site root URL, without /system or /tester or credentials.')
    base = base.rstrip('/')
    report['target_url'] = base
    report['checks'] = []
    # Ignore ambient netrc credentials: these checks exercise our public interface.
    session = requests.Session()
    session.trust_env = False

    def check(name, fn):
        try:
            detail = fn()
            report['checks'].append({'name': name, 'passed': True, 'detail': detail})
            print(f'PASS {name}')
        except Exception as exc:
            report['checks'].append({'name': name, 'passed': False, 'detail': str(exc)})
            raise

    def request(method, path, expected, **kwargs):
        r = session.request(method, base + path, timeout=(5, 20), allow_redirects=False, **kwargs)
        if r.status_code != expected:
            raise RuntimeError(f'{method} {path}: expected {expected}, received {r.status_code}: {r.text[:160]}')
        return r

    def frontend():
        r = request('GET', '/', 200)
        if 'text/html' not in r.headers.get('Content-Type', '') or b'<html' not in r.content.lower():
            raise RuntimeError('Root did not return an HTML page.')
        return 'HTML page served; browser interactions still require a manual check.'

    def health():
        if request('GET', '/system/health', 200).json() != {'status': 'ok'}:
            raise RuntimeError('Unexpected health response.')
        return '200 {"status":"ok"}'

    check('frontend', frontend)
    check('health', health)

    def image_flow(fmt, ext):
        photo = io.BytesIO()
        with Image.open(ROOT / 'pod_system_tester' / 'fixtures' / ('sample.' + ext)) as fixture:
            original = fixture.convert('RGB')
        original.save(photo, format=fmt)
        job = request('POST', '/system/watermark-jobs', 202,
                      files={'file': ('release-check.' + ext, photo.getvalue(), 'image/' + fmt.lower())},
                      data={'ai_status': 'both', 'ai_tools': ['stable_diffusion', 'firefly']}).json()
        job_id = job['id']
        report.setdefault('job_ids', []).append(job_id)
        path = '/system/watermark-jobs/' + requests.utils.quote(job_id, safe='')
        deadline = time.monotonic() + job_timeout
        while time.monotonic() < deadline:
            job = request('GET', path, 200).json()
            if job['status'] == 'failed':
                raise RuntimeError(f'Image job failed: {job}')
            if job['status'] == 'completed':
                break
            time.sleep(1)
        else:
            raise TimeoutError(f'Image job exceeded {job_timeout} seconds.')
        # Use the known same-origin endpoint rather than following an arbitrary resultUrl.
        data = request('GET', path + '/result', 200).content
        with Image.open(io.BytesIO(data)) as output:
            output.load()
            if output.format != fmt or output.size != original.size:
                raise RuntimeError('Downloaded image has the wrong format or dimensions.')
            if ImageChops.difference(output.convert('RGB'), original).getbbox() is None:
                raise RuntimeError('Downloaded pixels were not modified.')
        return 'Upload 202, completed job, valid modified image downloaded. Does not prove machine-readable watermarking.'

    check('PNG upload/process/download', lambda: image_flow('PNG', 'png'))
    check('JPEG upload/process/download', lambda: image_flow('JPEG', 'jpg'))
    check('missing-file rejection', lambda: request('POST', '/system/watermark-jobs', 400).status_code)
    check('unsupported-file rejection', lambda: request('POST', '/system/watermark-jobs', 415,
          files={'file': ('invalid.gif', b'GIF89a', 'image/gif')}).status_code)
    check('unknown-job rejection', lambda: request('GET', '/system/watermark-jobs/' + str(uuid.uuid4()), 404).status_code)
    report['validation_passed'] = True


def full_suite(base, directory, report):
    # The existing runner checks report shape, not test outcomes. Keep these
    # results informational and count outcomes explicitly instead of trusting its exit code.
    directory.mkdir(parents=True, exist_ok=True)
    try:
        output = command([sys.executable, '-m', 'pod_system_tester.run_remote', '--tester', base + '/tester',
                          '--target', base + '/system'], cwd=ROOT, timeout=720)
        (directory / 'full-suite-output.txt').write_text(output)
        # run_remote writes its report into cwd. Read the path it reports, then copy it.
        saved = [line[6:] for line in output.splitlines() if line.startswith('Saved report_')]
        if not saved:
            raise RuntimeError('Runner did not identify a saved report.')
        data = json.loads((ROOT / saved[-1]).read_text())
        (directory / 'full-suite.json').write_text(json.dumps(data, indent=2))
        counts = {}
        for result in data['results']:
            outcome = result['outcome']
            counts[outcome] = counts.get(outcome, 0) + 1
        report['full_suite'] = {'informational': True, 'outcomes': counts}
    except Exception as exc:
        report['full_suite'] = {'informational': True, 'collection_error': str(exc)}
        print(f'Full-suite collection failed (not a release gate): {exc}')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('mode', choices=['plan', 'validate', 'deploy'], nargs='?', default='plan')
    ap.add_argument('--profile', default='aws-project')
    ap.add_argument('--service', default='watermarking-photos')
    ap.add_argument('--base-url', help='Required for validate; use the root URL.')
    ap.add_argument('--expected-project', help='Required for deployment: AWS project numeric ID (STS Account).')
    ap.add_argument('--confirm', action='store_true', help='Explicitly authorize updating the existing service.')
    ap.add_argument('--report-dir', type=Path, default=ROOT / 'release-reports')
    ap.add_argument('--deployment-timeout', type=int, default=900)
    ap.add_argument('--skip-full-suite', action='store_true', help='Only collect focused smoke checks.')
    args = ap.parse_args()
    if args.mode == 'plan':
        print('PLAN ONLY: no AWS calls or changes.\n1. Require a clean Git checkout and verify AWS project identity.\n'
              '2. Read live configuration and free/paid plan; preserve power, scale and environment.\n'
              '3. Build Linux/amd64 image and validate a local container.\n'
              '4. Upload image; update the existing service (temporary data may be lost).\n'
              '5. Wait for the exact deployment version, then validate its public URL.\n'
              '6. Save evidence and informational full-suite results. No automatic rollback or resource creation.')
        return 0
    if args.mode == 'deploy' and (not args.confirm or not args.expected_project):
        ap.error('deploy requires --confirm and --expected-project; run plan first.')
    if args.mode == 'validate' and not args.base_url:
        ap.error('validate requires --base-url')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S') + '-' + uuid.uuid4().hex[:6]
    directory = args.report_dir.resolve() / stamp
    directory.mkdir(parents=True)
    report = {'started_at': datetime.now(timezone.utc).isoformat(), 'mode': args.mode,
              'region': 'us-east-2', 'validation_passed': False}
    try:
        if args.mode == 'deploy':
            for executable in ('git', 'docker', 'aws', 'lightsailctl'):
                if not shutil.which(executable):
                    raise RuntimeError(f'Missing prerequisite on PATH: {executable}. See scripts/RELEASING.md.')
            command(['docker', 'info'], timeout=30)
            if command(['git', 'status', '--porcelain']):
                raise RuntimeError('Commit/review working-tree changes before deployment; no untracked files allowed.')
            report['source_commit'] = command(['git', 'rev-parse', 'HEAD'])
            identity = aws(args.profile, 'sts', 'get-caller-identity')
            if identity['Account'] != args.expected_project:
                raise RuntimeError('AWS project identity does not match --expected-project.')
            report['project_id'] = identity['Account']
            report['plan_type'] = aws(args.profile, 'freetier', 'get-account-plan-state').get('accountPlanType')
            live = service(args.profile, args.service)
            if live.get('scale') != 1:
                raise RuntimeError('The application uses local SQLite/files; review storage before using multiple nodes.')
            report['previous_version'] = live.get('currentDeployment', {}).get('version')
            payload = deployment_payload(live, 'placeholder')
            report['previous_image'] = next(iter(live['currentDeployment']['containers'].values()))['image']
            tag = 'watermarking-release:' + stamp.lower()
            print('Building a Linux image from this exact checkout...', flush=True)
            command(['docker', 'build', '--platform', 'linux/amd64', '-t', tag, '.'])
            container = command(['docker', 'run', '-d', '-p', '127.0.0.1::8000', tag])
            try:
                port = command(['docker', 'port', container, '8000/tcp']).split(':')[-1]
                local = 'http://127.0.0.1:' + port
                for attempt in range(30):
                    state = command(['docker', 'inspect', '--format', '{{.State.Status}}', container], timeout=20)
                    if state in ('exited', 'dead'):
                        raise RuntimeError('Local container exited before startup. See local-container.log in the report directory.')
                    try:
                        r = requests.get(local + '/system/health', timeout=2)
                        if r.status_code == 200:
                            break
                    except requests.RequestException:
                        pass
                    time.sleep(1)
                else:
                    raise TimeoutError('Local health check did not become ready. See local-container.log in the report directory.')
                validate(local, report.setdefault('local_validation', {}))
            finally:
                save_container_logs(container, directory, report)
                command(['docker', 'rm', '-f', container])
            # Recheck immediately before mutation, so we do not overwrite another release.
            fresh = service(args.profile, args.service)
            if fresh.get('currentDeployment', {}).get('version') != report['previous_version'] or fresh.get('nextDeployment'):
                raise RuntimeError('Live deployment changed during the build; inspect and retry.')
            print('Uploading image and updating the existing service...', flush=True)
            pushed = push_image(args.profile, args.service, tag, directory / 'upload-output.log')
            image = pushed['containerImage']['image']
            payload = deployment_payload(fresh, image)
            created = aws(args.profile, 'lightsail', 'create-container-service-deployment',
                          '--cli-input-json', json.dumps(payload))['containerService']
            dep = created.get('nextDeployment') or created.get('currentDeployment')
            if not dep or dep.get('version', 0) <= report['previous_version']:
                raise RuntimeError('AWS did not identify a new deployment version; inspect service state before retrying.')
            if next(iter(dep.get('containers', {}).values()), {}).get('image') != image:
                raise RuntimeError('AWS returned a different deployment image; inspect service state before retrying.')
            version = dep['version']
            report.update({'deployment_version': version, 'image': image})
            ready = wait_active(args.profile, args.service, version, args.deployment_timeout)
            base = ready['url'].rstrip('/')
        else:
            base = args.base_url.rstrip('/')
        validate(base, report)
        if not args.skip_full_suite:
            full_suite(base, directory, report)
        return 0
    except Exception as exc:
        report['error'] = str(exc)
        print(f'FAILED: {exc}', file=sys.stderr)
        print('No automatic rollback. If a release was submitted, inspect its state and logs before retrying.', file=sys.stderr)
        return 1
    finally:
        report['finished_at'] = datetime.now(timezone.utc).isoformat()
        path = directory / 'release.json'
        path.write_text(json.dumps(report, indent=2))
        print(f'Evidence saved to {path}')


if __name__ == '__main__':
    sys.exit(main())
