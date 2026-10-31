import importlib.util
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from werkzeug.serving import make_server

spec = importlib.util.spec_from_file_location('release', Path(__file__).parents[1] / 'lightsail_release.py')
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


class ReleaseTests(unittest.TestCase):
    def test_preserves_live_settings_without_copying_readonly_fields(self):
        live = {'containerServiceName': 'example', 'currentDeployment': {
            'state': 'ACTIVE', 'version': 3,
            'containers': {'web': {'image': 'old', 'environment': {'TESTER_ALLOWED_HOSTS': 'a,b'},
                                  'ports': {'8000': 'HTTP'}, 'command': ['gunicorn']}},
            'publicEndpoint': {'containerName': 'web', 'containerPort': 8000,
                               'healthCheck': {'path': '/system/health'}, 'healthCheckSuccess': True}}}
        payload = release.deployment_payload(live, 'new')
        self.assertEqual(payload['containers']['web']['environment']['TESTER_ALLOWED_HOSTS'], 'a,b')
        self.assertEqual(payload['containers']['web']['image'], 'new')
        self.assertEqual(live['currentDeployment']['containers']['web']['image'], 'old')
        self.assertNotIn('healthCheckSuccess', payload['publicEndpoint'])
        live['nextDeployment'] = {'version': 4}
        with self.assertRaises(RuntimeError):
            release.deployment_payload(live, 'new')

    def test_old_active_version_does_not_count_as_new_release(self):
        states = [
            {'currentDeployment': {'version': 3, 'state': 'ACTIVE'},
             'nextDeployment': {'version': 4, 'state': 'ACTIVATING'}},
            {'currentDeployment': {'version': 4, 'state': 'ACTIVE'}}]
        with patch.object(release, 'service', side_effect=states) as get, patch.object(release.time, 'sleep'):
            release.wait_active('p', 's', 4, 30)
        self.assertEqual(get.call_count, 2)

    def test_failed_deployment_is_not_success(self):
        with patch.object(release, 'service', return_value={
                'currentDeployment': {'version': 3, 'state': 'ACTIVE'},
                'nextDeployment': {'version': 4, 'state': 'FAILED'}}):
            with self.assertRaises(RuntimeError):
                release.wait_active('p', 's', 4, 30)

    def test_bad_url_and_server_failure_cannot_pass(self):
        with self.assertRaises(ValueError):
            release.validate('http://localhost/system', {})
        report = {}
        with patch.object(release.requests.Session, 'request', side_effect=release.requests.ConnectionError('offline')):
            with self.assertRaises(release.requests.ConnectionError):
                release.validate('http://127.0.0.1:1', report)
        self.assertFalse(report['checks'][0]['passed'])
        self.assertFalse(report.get('validation_passed', False))

    def test_container_logs_keep_stderr_and_allow_cleanup_on_log_failure(self):
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            report = {}
            with patch.object(release.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, 'Permission denied: /app/wsgi.py')) as run:
                release.save_container_logs('example', Path(tmp), report)
            self.assertEqual(run.call_args.kwargs['stderr'], subprocess.STDOUT)
            self.assertIn('Permission denied', Path(report['local_container_log']).read_text())
            with patch.object(release.subprocess, 'run', side_effect=TimeoutError('logs timed out')):
                release.save_container_logs('example', Path(tmp), report)
            self.assertIn('logs timed out', report['local_container_log_error'])

    def test_upload_passes_temporary_credentials_only_to_child(self):
        import json
        import os
        credentials = {'AccessKeyId': 'test-access', 'SecretAccessKey': 'test-secret',
                       'SessionToken': 'test-session'}
        response = {'containerImage': {'image': ':example.release.1'}}
        original_environment = dict(os.environ)
        with patch.object(release, 'command', side_effect=[json.dumps(credentials), json.dumps(response)]) as run:
            self.assertEqual(release.push_image('test-profile', 'example', 'local-image'), response)
        exported, uploaded = run.call_args_list
        self.assertIn('export-credentials', exported.args[0])
        self.assertEqual(uploaded.kwargs['env']['AWS_SESSION_TOKEN'], 'test-session')
        self.assertFalse('AWS_PROFILE' in uploaded.kwargs['env'])
        self.assertFalse('AWS_DEFAULT_PROFILE' in uploaded.kwargs['env'])
        self.assertNotIn('--profile', uploaded.args[0])
        self.assertIn('test-profile', exported.args[0])
        self.assertEqual(uploaded.kwargs['env']['AWS_REGION'], 'us-east-2')
        self.assertNotIn('test-secret', str(uploaded.args[0]))
        self.assertEqual(dict(os.environ), original_environment)

    def test_upload_stops_if_credentials_are_incomplete(self):
        with patch.object(release, 'command', return_value='{"AccessKeyId":"test-access"}') as run:
            with self.assertRaisesRegex(RuntimeError, 'complete temporary credentials'):
                release.push_image('test-profile', 'example', 'local-image')
        self.assertEqual(run.call_count, 1)

    def test_real_local_application_upload_and_rejections(self):
        import os
        # This test runs in its own process; isolate SQLite and media from developer data.
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(os.environ, {'DATA_DIR': tmp, 'TESTER_DB_PATH': tmp + '/tester.db'}):
                import wsgi
                server = make_server('127.0.0.1', 0, wsgi.application, threaded=True)
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    report = {}
                    release.validate(f'http://127.0.0.1:{server.server_port}', report)
                    self.assertTrue(report['validation_passed'])
                    self.assertEqual(len(report['checks']), 7)
                finally:
                    server.shutdown()
                    thread.join()
                    server.server_close()


if __name__ == '__main__':
    unittest.main()
