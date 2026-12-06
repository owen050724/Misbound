"""Check the common CLI reports against the full and reduced django-wiki runs."""

from hashlib import sha256
import json
import os
from pathlib import Path
import unittest


class WikiVerifyReports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(os.environ.get("MISBOUND_WIKI_OUT", "build/django-wiki"))
        cls.full = json.loads((cls.root / "verify/verification.json").read_bytes())
        cls.missing = json.loads((cls.root / "verify-missing-shared/verification.json").read_bytes())

    def test_reports_bind_the_same_plan_and_baseline_to_each_real_run(self):
        plan = Path(__file__).with_name("reviewed-plan.json")
        for name, report in (("after", self.full), ("after-missing-shared", self.missing)):
            files = {"plan": plan, "before": self.root / "before/bundle.json", "after": self.root / name / "bundle.json"}
            expected = {key: sha256(path.read_bytes()).hexdigest() for key, path in files.items()}
            self.assertEqual(report["input_sha256"], expected)

    def test_complete_pair_recovers_only_the_outside_edit(self):
        self.assertEqual((self.full["status"], self.full["exit_code"]), ("VERIFIED", 0))
        covered = {"planned": 3, "declared": 3, "evidenced": 3}
        self.assertEqual(self.full["coverage"], {"before": covered, "after": covered})
        cases = {case["id"]: case for case in self.full["cases"]}
        allowed = ("MATCH", "ALLOW", "WRITE_COMMITTED")
        denied = ("MATCH", "DENY", "NO_EFFECT_CONFIRMED")
        expected = {
            "owner-edit": (allowed, allowed),
            "shared-edit": (allowed, allowed),
            "outside-edit": (("MISMATCH", "ALLOW", "WRITE_COMMITTED"), denied),
        }
        self.assertEqual(cases.keys(), expected.keys())
        for name, outcomes in expected.items():
            with self.subTest(case=name):
                case = cases[name]
                self.assertEqual(case["status"], "SATISFIED")
                for phase, outcome in zip(("before", "after"), outcomes):
                    row = case[phase]
                    self.assertEqual((row["behavior"], row["decision_outcome"], row["observed_effect"]), outcome)

    def test_absent_shared_test_leaves_one_required_case_unverified(self):
        self.assertEqual((self.missing["status"], self.missing["exit_code"]), ("INSUFFICIENT", 3))
        self.assertEqual(self.missing["coverage"]["before"], self.full["coverage"]["before"])
        self.assertEqual(self.missing["coverage"]["after"], {"planned": 3, "declared": 2, "evidenced": 2})
        cases = {case["id"]: case for case in self.missing["cases"]}
        shared = cases["shared-edit"]
        self.assertIsNone(shared["after"])
        self.assertEqual(shared["status"], "INSUFFICIENT")
        self.assertEqual(shared["reasons"], [{"phase": "after", "code": "CASE_MISSING", "field": "cases"}])
        self.assertEqual([cases[name]["status"] for name in ("owner-edit", "outside-edit")], ["SATISFIED"] * 2)

        full = json.loads((self.root / "after/observation.json").read_bytes())
        reduced = json.loads((self.root / "after-missing-shared/observation.json").read_bytes())
        self.assertEqual(set(reduced), {"owner-edit", "outside-edit"})
        article = str(full["shared-edit"]["article_id"])
        initial = full["shared-edit"]["inventory_before"][article]
        for row in reduced.values():
            self.assertEqual(row["inventory_before"][article], initial)
            self.assertEqual(row["inventory_after"][article], initial)
