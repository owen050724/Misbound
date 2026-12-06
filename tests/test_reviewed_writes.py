import unittest
from pathlib import Path

from misbound.bundle import validate_bundle
from misbound.check import evaluate
from misbound.sqlite_demo import build_multi_document_run
from misbound.verify import load_plan, verify


PLAN = Path(__file__).resolve().parents[1] / "examples/plans/multi-document-edit.json"
FIRST, SECOND = "task.alpha.draft", "task.alpha.notes"


class ReviewedWritesTests(unittest.TestCase):
    def setUp(self):
        self.plan = load_plan(PLAN)
        self.before = validate_bundle(build_multi_document_run("before", before_fix=True))
        self.after = build_multi_document_run("after")
        self.case = next(row for row in self.after["cases"] if row["id"] == "batch-edit")
        self.observation = next(row for row in self.after["observations"] if row["case_id"] == "batch-edit")

    def verify_after(self):
        report = verify(self.plan, self.before, validate_bundle(self.after))
        case = next(row for row in report["cases"] if row["id"] == "batch-edit")
        return report, case

    def test_complete_partial_commit_is_a_regression(self):
        self.observation["changed_objects"] = [FIRST]
        report, case = self.verify_after()
        self.assertEqual((report["status"], report["exit_code"]), ("BLOCKED", 1))
        self.assertEqual(case["after"]["write_set"]["missing"], [SECOND])
        self.assertEqual(case["after"]["behavior"], "MISMATCH")

    def test_already_clean_batch_does_not_prove_the_repair(self):
        self.before = validate_bundle(self.after)
        report, case = self.verify_after()
        self.assertEqual(report["status"], "INSUFFICIENT")
        self.assertIn({"code": "BASELINE_NOT_ESTABLISHED", "phase": "before", "field": "reason"}, case["reasons"])

    def test_single_object_observation_cannot_verify_a_batch(self):
        del self.observation["changed_objects"]
        report, case = self.verify_after()
        self.assertEqual((report["status"], report["exit_code"]), ("INSUFFICIENT", 3))
        self.assertEqual(report["coverage"]["after"]["evidenced"], 1)
        self.assertIsNone(case["after"]["write_set"]["changed"])

    def test_unplanned_write_cannot_be_hidden_by_expanding_the_run_contract(self):
        extra = "task.alpha.appendix"
        self.after["nodes"].append({"key": extra, "type": "task", "parent": "project.alpha.docs"})
        self.case["expected_writes"].append(extra)
        self.observation["changed_objects"].append(extra)
        report, case = self.verify_after()
        self.assertEqual((report["status"], case["status"]), ("BLOCKED", "CONTRADICTED"))
        self.assertEqual(case["after"]["write_set"]["unexpected"], [extra])
        self.assertIn({"code": "PLAN_DRIFT", "phase": "after", "field": "expected_writes"}, case["reasons"])

    def test_multiple_targets_do_not_inherit_the_anchors_share(self):
        self.case.update(object="task.beta.shared-notes", expected_writes=["task.beta.shared-notes", "task.beta.review"])
        self.after["overrides"].append({"case_id": "batch-edit", "policy": self.case["policy"],
                                        "actor": self.case["actor"], "object": self.case["object"], "ref": "bulk.share"})
        self.observation.update(object=self.case["object"], changed_objects=self.case["expected_writes"])
        report = evaluate(validate_bundle(self.after))
        batch = next(row for row in report["cases"] if row["id"] == "batch-edit")
        self.assertEqual((batch["verdict"], batch["reason"]), ("VIOLATION", "SCOPE_MISMATCH"))

    def test_unresolved_scope_does_not_mask_a_known_violation(self):
        next(node for node in self.after["nodes"] if node["key"] == FIRST)["parent"] = None
        for row, field in ((self.case, "expected_writes"), (self.observation, "changed_objects")):
            row[field].append("task.beta.review")
        report = evaluate(validate_bundle(self.after))
        batch = next(row for row in report["cases"] if row["id"] == "batch-edit")
        self.assertEqual((batch["verdict"], batch["reason"]), ("VIOLATION", "SCOPE_MISMATCH"))
