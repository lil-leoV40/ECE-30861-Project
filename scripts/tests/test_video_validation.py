"""Protect the evaluation denominator and prevent incomplete acceptance claims."""
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('video_validation', Path(__file__).parents[1] / 'validate_video_ac03.py')
validation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(validation)


class VideoValidationTests(unittest.TestCase):
    def test_partial_and_diagnostic_runs_cannot_claim_full_acceptance(self):
        partial = validation.summarize([{'passed': True}] * 20, 21, True)
        self.assertFalse(partial['complete'])
        self.assertFalse(partial['acceptance_met_for_synthetic_set'])
        self.assertAlmostEqual(partial['end_to_end_success_rate'], 20/21)
        diagnostic = validation.summarize([{'passed': True}], 1, False)
        self.assertFalse(diagnostic['acceptance_met_for_synthetic_set'])

    def test_failures_stay_in_denominator_and_threshold_is_independent_of_all_pass(self):
        report = validation.summarize([{'passed': True}] * 19 + [{'passed': False}] * 2, 21, True)
        self.assertEqual(report['failed'], 2)
        self.assertAlmostEqual(report['end_to_end_success_rate'], 19/21)
        self.assertTrue(report['acceptance_met_for_synthetic_set'])
        self.assertFalse(report['all_cases_passed'])
