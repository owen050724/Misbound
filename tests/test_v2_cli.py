import copy
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from misbound.bundle import load_bundle, validate_bundle
from misbound.check import check_exit, evaluate
from misbound.compare import compare, compare_exit
from misbound.recorder import Recorder


ROOT = Path(__file__).resolve().parents[1]


class VersionTwoTests(unittest.TestCase):
    def test_expectation_does_not_change_security_contract(self):
        source = ROOT / "examples/misbound-example-v2.json"
        before = load_bundle(source)
        edited = json.loads(source.read_text())
        next(row for row in edited["cases"] if row["id"] == "same-project")["expected_outcome"] = "DENY"
        diff = compare(before, validate_bundle(edited))
        row = next(row for row in diff["cases"] if row["id"] == "same-project")
        self.assertEqual(row["classification"], "STABLE_PASS")
        self.assertEqual(row["behavior_compare_reason"], "EXPECTATION_CHANGED")
        self.assertEqual(row["behavior_change"], "NOT_COMPARABLE")

    def test_new_violation_cannot_pass_the_gate(self):
        source = ROOT / "examples/misbound-example-v2.json"
        after = json.loads(source.read_text())
        for key in ("cases", "decisions", "observations"):
            id_key = "id" if key == "cases" else "case_id"
            after[key] = [row for row in after[key] if row[id_key] != "missing-evidence"]
        before = copy.deepcopy(after)
        for key in ("cases", "decisions", "observations"):
            id_key = "id" if key == "cases" else "case_id"
            before[key] = [row for row in before[key] if row[id_key] != "other-project"]
        actual = validate_bundle(after)
        self.assertEqual(check_exit(evaluate(actual)), 1)
        diff = compare(validate_bundle(before), actual)
        self.assertEqual(compare_exit(diff), 3)
        self.assertEqual(diff["current_counts"]["VIOLATION"], 1)

    def test_invalid_recorder_call_does_not_freeze_or_add_record(self):
        recorder = Recorder(run_id="test")
        with self.assertRaisesRegex(ValueError, "unknown case"):
            recorder.decision(case_id="edit", ref="decision.edit", outcome="ALLOW", checked_scope="p")
        recorder.node(key="t", type="task", parent="p")
        recorder.node(key="p", type="project", parent=None)
        recorder.policy(id="write", action="task.update", scope_type="project", resource_type="task")
        recorder.case(id="edit", policy="write", actor="editor", context_scope="p", object="t",
                      expected_outcome="ALLOW")
        recorder.observe(case_id="edit", ref="observer.edit", object="t", effect="WRITE_COMMITTED")
        with self.assertRaisesRegex(ValueError, "duplicate evidence"):
            recorder.decision(case_id="edit", ref="observer.edit", outcome="ALLOW", checked_scope="p")
        recorder.decision(case_id="edit", ref="decision.edit", outcome="ALLOW", checked_scope="p")
        with TemporaryDirectory() as directory:
            path = Path(directory) / "test.json"
            recorder.export(path)
            first = path.read_bytes()
            recorder.export(path)
            self.assertEqual(first, path.read_bytes())
            self.assertEqual(check_exit(evaluate(load_bundle(path))), 0)

    def test_invalid_plan_preserves_destination(self):
        recorder = Recorder(run_id="test")
        recorder.policy(id="write", action="task.update", scope_type="project", resource_type="task")
        recorder.case(id="edit", policy="write", actor="editor", context_scope="p", object="t")
        with TemporaryDirectory() as directory:
            path = Path(directory) / "test.json"
            path.write_text("existing", encoding="utf-8")
            with self.assertRaises(ValueError):
                recorder.export(path)
            self.assertEqual(path.read_text(encoding="utf-8"), "existing")
            recorder.node(key="t", type="task", parent="p")
            recorder.node(key="p", type="project", parent=None)
            recorder.export(path)
            result = evaluate(load_bundle(path))["cases"][0]
            self.assertEqual((result["reason"], result["behavior"]), ("DECISION_MISSING", "UNSPECIFIED"))

    def test_sqlite_demo_and_verify_cli(self):
        def cli(*args):
            return subprocess.run([sys.executable, "-B", "-m", "misbound", *args],
                                  cwd=ROOT, text=True, capture_output=True, timeout=25)
        with TemporaryDirectory() as directory:
            out = Path(directory)
            result = cli("demo", "--engine", "sqlite", "--out", str(out))
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            result = cli("verify", "--plan", "examples/plans/project-edit.json",
                         "--before", str(out / "case-missing-before.json"),
                         "--after", str(out / "case-missing-after.json"), "--out", str(out / "verify-manual"))
            self.assertEqual(result.returncode, 3, result.stderr)
            self.assertEqual(result.stdout.splitlines()[0], "project-edit-repair: INSUFFICIENT")
            self.assertIn("explicit-share", result.stdout)
            self.assertIn("declared=2/3", result.stdout)
            html = out / "verify-manual/verification.html"
            self.assertIn("CASE_MISSING", html.read_text())
            result = cli("verify", "--plan", "examples/plans/project-edit.json",
                         "--before", str(out / "case-missing-before.json"),
                         "--after", str(out / "absent.json"), "--out", str(out / "verify-invalid"))
            self.assertEqual(result.returncode, 2)
            self.assertIn("absent.json", result.stderr)
            self.assertEqual(result.stdout, "")
            result = cli("check", str(out / "deny-all.json"), "--out", str(out / "check-deny-all"))
            self.assertEqual(result.returncode, 1, result.stderr)


if __name__ == "__main__":
    unittest.main()
