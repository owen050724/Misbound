from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from misbound.reports import write_diff, write_report, write_verification


class WriteSetReportTests(unittest.TestCase):
    def test_all_html_views_show_differences_and_distinguish_unknown_from_empty(self):
        expected = ["doc.a", "doc.b"]
        before = {
            "id": "batch-edit", "verdict": "INCONCLUSIVE", "reason": "EFFECT_MISSING",
            "write_set": {"expected": expected, "changed": None, "unexpected": None, "missing": None},
        }
        after = {
            "id": "batch-edit", "verdict": "VIOLATION", "reason": "UNEXPECTED_WRITE",
            "write_set": {
                "expected": expected, "changed": [*expected, "<other>"],
                "unexpected": ["<other>"], "missing": [],
            },
        }
        case = {"id": "batch-edit", "before": before, "after": after}
        coverage = {"planned": 1, "declared": 1, "evidenced": 1}
        with TemporaryDirectory() as folder:
            out = Path(folder)
            write_report(out, {
                "run_id": "after", "counts": {"PASS": 0, "INCONCLUSIVE": 0, "VIOLATION": 1},
                "cases": [after],
            })
            write_diff(out, {
                "before_run": "before", "after_run": "after",
                "cases": [{**case, "after_verdict": "VIOLATION", "classification": "NOT_COMPARABLE"}],
            })
            write_verification(out, {
                "plan_id": "batch", "status": "BLOCKED",
                "coverage": {"before": {**coverage, "evidenced": 0}, "after": coverage},
                "cases": [{**case, "role": "CONTROL", "status": "CONTRADICTED", "reasons": []}],
            })
            for filename in ("report.html", "diff.html", "verification.html"):
                with self.subTest(filename=filename):
                    html = (out / filename).read_text(encoding="utf-8")
                    self.assertIn("Planned writes</dt><dd><code>doc.a</code>, <code>doc.b</code>", html)
                    self.assertIn("Unplanned writes</dt><dd><code>&lt;other&gt;</code>", html)
                    self.assertIn("Planned writes missing</dt><dd>None</dd>", html)
                    self.assertNotIn("<other>", html)
                    if filename != "report.html":
                        self.assertIn('Observed writes</dt><dd><span class="unavailable">Unavailable', html)
