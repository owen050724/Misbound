import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from misbound.benchmark import run_benchmark
from misbound.reports import write_diff, write_verification


class ReportTests(unittest.TestCase):
    def test_v1_comparison_keeps_json_and_renders_extended_details(self):
        row = {
            "id": "normal",
            "before_verdict": "PASS",
            "after_verdict": "PASS",
            "classification": "STABLE_PASS",
        }
        legacy = {"diff_version": 1, "before_run": "before", "after_run": "after", "cases": [row]}
        details = {
            **legacy,
            "cases": [{**row, "after": {"verdict": "PASS", "observed_effect": "WRITE_COMMITTED"}}],
        }
        with TemporaryDirectory() as work:
            out = Path(work)
            write_diff(out, legacy, details=details)
            self.assertEqual(json.loads((out / "diff.json").read_text()), legacy)
            self.assertIn("WRITE_COMMITTED", (out / "diff.html").read_text())

    def test_verification_escapes_details_and_displays_the_denominator(self):
        report = {
            "status": "INSUFFICIENT", "plan_id": "workspace",
            "coverage": {
                phase: {"planned": 3, "declared": 3, "evidenced": 2}
                for phase in ("before", "after")
            },
            "cases": [{
                "id": "normal", "role": "CONTROL", "status": "INSUFFICIENT",
                "before": None, "after": None,
                "reasons": [{"phase": "after", "code": "CASE_MISSING", "field": "<tag>"}],
            }],
        }
        with TemporaryDirectory() as work:
            out = Path(work)
            write_verification(out, report)
            html = (out / "verification.html").read_text()
            self.assertIn("2/3", html)
            self.assertIn("CASE_MISSING", html)
            self.assertIn("&lt;tag&gt;", html)
            self.assertNotIn("<tag>", html)


class BenchmarkTests(unittest.TestCase):
    def test_scores_all_labelled_cases_and_reports_abstentions(self):
        with TemporaryDirectory() as work:
            out = Path(work)
            self.assertEqual(run_benchmark(out), 0)
            report = json.loads((out / "summary.json").read_text())
            self.assertEqual(report["total"], 10)
            self.assertEqual(report["security_metrics"]["misbound"]["abstentions"], 3)
            self.assertEqual(report["security_metrics"]["misbound"]["decision_rate"], 0.7)
            self.assertEqual(report["security_metrics"]["decision_only"]["false_negatives"], 2)
            self.assertEqual(report["behavior_matrix"]["MATCH"]["MATCH"], 4)
            self.assertIn("7/10 (70%)", (out / "summary.md").read_text())
