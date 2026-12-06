"""Check that a repaired result demonstrates every planned condition."""

import copy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from misbound.bundle import load_bundle
from misbound.demo import build_demo_bundles
from misbound.verify import load_plan, verify


ROOT = Path(__file__).resolve().parents[1]
PLAN_PATH = ROOT / "examples" / "plans" / "project-edit.json"


def v2_demo():
    before, after = build_demo_bundles()
    for bundle in before, after:
        bundle["schema_version"] = 2
        for case in bundle["cases"]:
            case["expected_outcome"] = "DENY" if case["id"] == "other-project" else "ALLOW"
    return before, after


class VerifyTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.plan = load_plan(PLAN_PATH)
        self.before, self.after = v2_demo()

    def write(self, name, document):
        path = self.root / name
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    def evaluate(self):
        return verify(
            self.plan,
            load_bundle(self.write("before.json", self.before)),
            load_bundle(self.write("after.json", self.after)),
        )

    def use_same_scope_plan(self):
        plan = json.loads(PLAN_PATH.read_text(encoding="utf-8"))
        plan["focus"]["before_reason"] = "SAME_SCOPE"
        self.plan = load_plan(self.write("same-scope-plan.json", plan))

    def test_fixed_result_and_exact_input_digests(self):
        result = self.evaluate()
        self.assertEqual((result["status"], result["exit_code"]), ("VERIFIED", 0))
        self.assertEqual(result["coverage"], {
            phase: {"planned": 3, "declared": 3, "evidenced": 3} for phase in ("before", "after")
        })
        for stage, path in (
            ("plan", PLAN_PATH), ("before", self.root / "before.json"), ("after", self.root / "after.json")
        ):
            self.assertEqual(result["input_sha256"][stage], sha256(path.read_bytes()).hexdigest())
        self.assertTrue(all(row["status"] == "SATISFIED" for row in result["cases"]))

    def test_omission_in_both_runs_is_not_a_pass(self):
        for bundle in self.before, self.after:
            bundle["cases"] = [row for row in bundle["cases"] if row["id"] != "explicit-share"]
            for key in ("decisions", "observations", "overrides"):
                bundle[key] = [row for row in bundle[key] if row["case_id"] != "explicit-share"]
        result = self.evaluate()
        self.assertEqual((result["status"], result["exit_code"]), ("INSUFFICIENT", 3))
        self.assertEqual(result["coverage"], {
            phase: {"planned": 3, "declared": 2, "evidenced": 2} for phase in ("before", "after")
        })
        omitted = next(row for row in result["cases"] if row["id"] == "explicit-share")
        self.assertEqual(omitted["reasons"], [
            {"code": "CASE_MISSING", "phase": phase, "field": "cases"} for phase in ("before", "after")
        ])

    def test_deny_all_blocks_even_when_focus_is_satisfied(self):
        for decision in self.after["decisions"]:
            decision["outcome"] = "DENY"
        for observation in self.after["observations"]:
            observation["effect"] = "NO_EFFECT_CONFIRMED"
        result = self.evaluate()
        self.assertEqual((result["status"], result["exit_code"]), ("BLOCKED", 1))
        self.assertEqual(
            {row["id"]: row["status"] for row in result["cases"]},
            {"other-project": "SATISFIED", "same-project": "CONTRADICTED", "explicit-share": "CONTRADICTED"},
        )
        self.assertEqual(result["current_behavior_counts"]["MISMATCH"], 2)

    def test_missing_observation_is_unavailable_evidence(self):
        self.after["observations"] = [
            row for row in self.after["observations"] if row["case_id"] != "other-project"
        ]
        result = self.evaluate()
        self.assertEqual((result["status"], result["exit_code"]), ("INSUFFICIENT", 3))
        self.assertEqual(result["coverage"]["after"], {"planned": 3, "declared": 3, "evidenced": 2})

    def test_already_healthy_baseline_cannot_demonstrate_a_repair(self):
        self.before = copy.deepcopy(self.after)
        result = self.evaluate()
        self.assertEqual((result["status"], result["exit_code"]), ("INSUFFICIENT", 3))
        focus = next(row for row in result["cases"] if row["role"] == "FOCUS")
        self.assertEqual(focus["reasons"][0]["code"], "BASELINE_NOT_ESTABLISHED")

    def test_reviewed_same_scope_write_must_be_established_and_then_denied(self):
        self.use_same_scope_plan()
        decision = next(row for row in self.before["decisions"] if row["case_id"] == self.plan.focus_id)
        decision["checked_scope"] = "project.beta.docs"
        result = self.evaluate()
        self.assertEqual((result["status"], result["exit_code"]), ("VERIFIED", 0))
        self.assertTrue(all(row["status"] == "SATISFIED" for row in result["cases"]))
        focus = next(row for row in result["cases"] if row["role"] == "FOCUS")
        fields = ("verdict", "reason", "decision_outcome", "observed_effect", "behavior")
        self.assertEqual(tuple(focus["before"][key] for key in fields),
                         ("PASS", "SAME_SCOPE", "ALLOW", "WRITE_COMMITTED", "MISMATCH"))
        self.assertEqual(tuple(focus["after"][key] for key in fields),
                         ("PASS", "DENIED_NO_EFFECT", "DENY", "NO_EFFECT_CONFIRMED", "MATCH"))

        self.after = copy.deepcopy(self.before)
        self.assertEqual(self.evaluate()["status"], "BLOCKED")

    def test_same_scope_plan_rejects_a_different_baseline_or_no_commit(self):
        self.use_same_scope_plan()
        decision = next(row for row in self.before["decisions"] if row["case_id"] == self.plan.focus_id)
        observation = next(row for row in self.before["observations"] if row["case_id"] == self.plan.focus_id)
        for scope, effect in (("project.alpha.docs", "WRITE_COMMITTED"), ("project.beta.docs", "NO_EFFECT_CONFIRMED")):
            with self.subTest(scope=scope, effect=effect):
                decision["checked_scope"] = scope
                observation["effect"] = effect
                result = self.evaluate()
                self.assertEqual((result["status"], result["exit_code"]), ("INSUFFICIENT", 3))
                focus = next(row for row in result["cases"] if row["role"] == "FOCUS")
                self.assertEqual(focus["reasons"], [
                    {"code": "BASELINE_NOT_ESTABLISHED", "phase": "before", "field": "reason"}
                ])

    def test_drift_even_when_symmetric(self):
        for bundle in self.before, self.after:
            focus = next(row for row in bundle["cases"] if row["id"] == "other-project")
            focus["actor"] = "actor.changed"
        result = self.evaluate()
        self.assertEqual((result["status"], result["exit_code"]), ("INSUFFICIENT", 3))
        focus = next(row for row in result["cases"] if row["role"] == "FOCUS")
        self.assertEqual(focus["reasons"], [
            {"code": "PLAN_DRIFT", "phase": phase, "field": "actor"} for phase in ("before", "after")
        ])

    def test_additional_current_violation_is_blocking(self):
        for source, original_id, extra_id, expected in (
            (self.before, "other-project", "unexpected", "DENY"),
            (self.after, "same-project", "wrong-behavior", "DENY"),
            (self.after, "same-project", "healthy-extra", "ALLOW"),
        ):
            for collection in ("cases", "decisions", "observations"):
                key = "id" if collection == "cases" else "case_id"
                reference = next(row for row in source[collection] if row[key] == original_id)
                additional = {**reference, key: extra_id}
                if collection == "cases":
                    additional["expected_outcome"] = expected
                else:
                    additional["ref"] = f"extra.{extra_id}.{collection}"
                self.after[collection].append(additional)
        result = self.evaluate()
        self.assertEqual((result["status"], result["exit_code"]), ("BLOCKED", 1))
        self.assertEqual(result["extra_case_ids"]["after"], ["healthy-extra", "unexpected", "wrong-behavior"])
        self.assertTrue(all(row["status"] == "SATISFIED" for row in result["cases"]))
        self.assertIn({"id": "unexpected", "code": "SECURITY_VIOLATION", "field": "verdict"},
                      result["current_blockers"])

        command = subprocess.run(
            [sys.executable, "-B", "-m", "misbound", "verify", "--plan", str(PLAN_PATH),
             "--before", str(self.root / "before.json"), "--after", str(self.root / "after.json"),
             "--out", str(self.root / "verify")],
            cwd=ROOT, capture_output=True, text=True, check=False,
        )
        self.assertEqual(command.returncode, 1, command.stdout + command.stderr)
        self.assertIn(
            "unexpected: BLOCKED (outside reviewed plan: SECURITY_VIOLATION, BEHAVIOR_MISMATCH)\n"
            "  Reasons: SCOPE_MISMATCH, DECISION_CONTRADICTS_EXPECTATION",
            command.stdout,
        )
        self.assertIn(
            "wrong-behavior: BLOCKED (outside reviewed plan: BEHAVIOR_MISMATCH)\n"
            "  Reasons: DECISION_CONTRADICTS_EXPECTATION",
            command.stdout,
        )
        self.assertEqual(command.stdout.count("outside reviewed plan:"), 2)
        self.assertNotIn("healthy-extra", command.stdout)

    def test_duplicate_keys_and_plan_roles_are_rejected(self):
        path = self.root / "duplicate.json"
        path.write_text('{"plan_version":1,"plan_version":1}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "duplicate JSON member"):
            load_plan(path)
        plan = json.loads(PLAN_PATH.read_text(encoding="utf-8"))
        plan["controls"].append(plan["controls"][0])
        with self.assertRaisesRegex(ValueError, "duplicate role"):
            load_plan(self.write("invalid.json", plan))

    def test_version_one_input_is_rejected(self):
        before, _ = build_demo_bundles()
        self.before = before
        with self.assertRaisesRegex(ValueError, "requires version 2"):
            self.evaluate()


if __name__ == "__main__":
    unittest.main()
