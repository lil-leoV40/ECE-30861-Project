"""Checks of dataset integrity handling and evaluation report denominators."""
import importlib.util
import io
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile


def load(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


prepare = load('prepare_fsd50k')
evaluation = load('evaluate_fsd50k')


class EvaluationTests(unittest.TestCase):
    def test_short_sources_are_reported_unavailable_without_embedding(self):
        import json
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'source.wav'
            source.write_bytes(b'fixture')
            manifest = root / 'manifest.json'
            manifest.write_text(json.dumps(dict(samples=[dict(
                id='1', category='speech', file=source.name, sha256=evaluation.digest(source))])))
            output = root / 'run'
            options = SimpleNamespace(manifest=manifest, output=output, lengths=[30], channels=[1])
            with patch.object(evaluation, 'inspect', return_value=dict(duration=4, channels=1)), \
                    patch.object(evaluation, 'command', return_value='test ffmpeg'), \
                    patch.object(evaluation, 'evaluate_case') as process:
                evaluation.evaluate(options)
                process.assert_not_called()
            report = json.loads((output / 'summary.json').read_text())
            self.assertEqual((report['planned'], report['attempted'], report['successful']), (2, 0, 0))
            self.assertEqual(sum(row['unavailable'] for row in report['summary']), 2)

    def test_verification_failure_is_retained_in_case_report(self):
        with tempfile.TemporaryDirectory() as directory:
            def create_input(source, destination, *args):
                destination.write_bytes(b'fixture')
            with patch.object(evaluation, 'convert', side_effect=create_input), \
                    patch.object(evaluation, 'inspect', return_value=dict(duration=2, channels=1)), \
                    patch.object(evaluation.audio, 'detect_audio', return_value=dict(detected=False)), \
                    patch.object(evaluation.audio, 'embed_audio', side_effect=ValueError('verification failed')):
                report = evaluation.evaluate_case(Path('source.wav'), 2, 1, 'wav', Path(directory))
            self.assertFalse(report['success'])
            self.assertFalse(report['original_detected'])
            self.assertEqual(report['stage'], 'embed_and_verify')
            self.assertEqual(report['error'], 'verification failed')

    def test_summary_retains_failures_and_separates_unavailable(self):
        base = dict(category='music', seconds=5, format='mp3', channels=1)
        rows = [dict(base, success=True, original_detected=False,
                     excerpts=[dict(detected=False)]),
                dict(base, success=False, original_detected=False, error='verification failed'),
                dict(base, success=False, error='tool missing'),
                dict(base, unavailable='source too short')]
        summary, = evaluation.summarize(rows)
        self.assertEqual((summary['planned'], summary['attempted'], summary['unavailable']), (4, 3, 1))
        self.assertEqual(summary['successful'], 1)
        self.assertEqual(summary['original_detection_results'], 2)
        self.assertEqual((summary['excerpt_checks'], summary['excerpts_detected']), (1, 0))

    def test_false_positives_are_counted(self):
        row = dict(category='speech', seconds=2, format='wav', channels=1,
                   success=False, original_detected=True)
        self.assertEqual(evaluation.summarize([row])[0]['original_false_positives'], 1)

    def test_bad_source_checksum_stops_before_creating_report_directory(self):
        import json
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'source.wav').write_bytes(b'changed recording')
            manifest = root / 'manifest.json'
            manifest.write_text(json.dumps(dict(samples=[dict(id='1', file='source.wav', sha256='wrong')])))
            output = root / 'run'
            with self.assertRaisesRegex(ValueError, 'checksum'):
                evaluation.evaluate(SimpleNamespace(manifest=manifest, output=output))
            self.assertFalse(output.exists())

    def test_license_filter_excludes_noncommercial_and_sharealike(self):
        self.assertTrue(prepare.allowed_license('https://creativecommons.org/licenses/by/4.0/'))
        self.assertTrue(prepare.allowed_license('https://creativecommons.org/publicdomain/zero/1.0/'))
        self.assertFalse(prepare.allowed_license('https://creativecommons.org/licenses/by-nc/3.0/'))
        self.assertFalse(prepare.allowed_license('https://creativecommons.org/licenses/by-sa/4.0/'))

    def test_split_member_roundtrip_and_corruption(self):
        payload = b'original recorded audio bytes' * 100
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as writer:
            writer.writestr('example.wav', payload)
        raw = archive.getvalue()
        with zipfile.ZipFile(io.BytesIO(raw)) as reader:
            entries = prepare.parse_directory(raw[reader.start_dir:], 1)
        entry = entries['example.wav']
        # Exercise reads across a split-volume boundary, not just ordinary ZIPs.
        parts = {'FSD50K.eval_audio.z01': raw[:45], 'FSD50K.eval_audio.zip': raw[45:]}
        release = object.__new__(prepare.Release)
        release.size = lambda name: len(parts[name])
        release.range = lambda name, start, end: parts[name][start:end + 1]
        self.assertEqual(release.member(entry), payload)
        with self.assertRaisesRegex(RuntimeError, 'integrity'):
            release.member(dict(entry, crc=0))

    def test_malformed_directory_is_rejected(self):
        with self.assertRaises(ValueError):
            prepare.parse_directory(bytes(46), 1)


if __name__ == '__main__':
    unittest.main()
