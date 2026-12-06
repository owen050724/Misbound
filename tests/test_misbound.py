import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from misbound.bundle import load_bundle
from misbound.check import evaluate
from misbound.compare import compare


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "misbound-example.json"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def node_for(data, key):
    return next(node for node in data["nodes"] if node["key"] == key)


class MisboundTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.sample = read_json(EXAMPLE)

    def write_bundle(self, data):
        path = self.directory / "input.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def single_case(self, case_id):
        data = copy.deepcopy(self.sample)
        data["cases"] = [row for row in data["cases"] if row["id"] == case_id]
        for key in ("decisions", "observations"):
            data[key] = [row for row in data[key] if row["case_id"] == case_id]
        return data

    def run_cli(self, *arguments):
        return subprocess.run(
            [sys.executable, "-m", "misbound", *map(str, arguments)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=15,
        )

    def assert_verdict(self, data, verdict, reason):
        report = evaluate(load_bundle(self.write_bundle(data)))
        result, = report["cases"]
        self.assertEqual((result["verdict"], result["reason"]), (verdict, reason))
        return result

    def test_example_end_to_end(self):
        output = self.directory / "sample"
        process = self.run_cli("check", EXAMPLE, "--out", output)
        self.assertEqual(process.returncode, 1, process.stderr)
        report = read_json(output / "report.json")
        self.assertEqual(report["report_version"], 1)
        self.assertEqual(report["run_id"], "sample-run")
        self.assertEqual(report["counts"], {"PASS": 1, "VIOLATION": 1, "INCONCLUSIVE": 1})
        self.assertEqual(
            [(row["id"], row["verdict"], row["reason"]) for row in report["cases"]],
            [
                ("missing-evidence", "INCONCLUSIVE", "EFFECT_MISSING"),
                ("other-project", "VIOLATION", "SCOPE_MISMATCH"),
                ("same-project", "PASS", "SAME_SCOPE"),
            ],
        )
        missing, violation, _ = report["cases"]
        self.assertIsNone(missing["observation_ref"])
        self.assertEqual(violation["checked_scope"], "project.alpha.docs")
        self.assertEqual(violation["observed_scope"], "project.beta.docs")
        self.assertEqual(violation["observation_ref"], "audit.review")
        html = (output / "report.html").read_text(encoding="utf-8")
        for case in report["cases"]:
            self.assertIn(case["id"], html)
        self.assertIn("audit.review", html)

    def test_case_order_and_array_order_are_independent(self):
        normal = evaluate(load_bundle(EXAMPLE))
        for value in self.sample.values():
            if isinstance(value, list):
                value.reverse()
        path = self.write_bundle(self.sample)
        reordered = evaluate(load_bundle(path))
        self.assertEqual(normal, reordered)
        result = self.run_cli("check", path, "--out", self.directory / "reordered")
        self.assertEqual(result.returncode, 1, result.stderr)

    def test_colliding_local_names_keep_independent_scopes(self):
        data = self.single_case("other-project")
        old_key = data["cases"][0]["object"]
        new_key = "task.beta.draft"
        self.assertIn("task.alpha.draft", [node["key"] for node in data["nodes"]])
        node_for(data, old_key)["key"] = new_key
        data["cases"][0]["object"] = new_key
        data["observations"][0]["object"] = new_key
        self.assert_verdict(data, "VIOLATION", "SCOPE_MISMATCH")

    def test_only_exact_override_applies(self):
        data = self.single_case("other-project")
        case = data["cases"][0]
        override = {
            "case_id": case["id"],
            "policy": case["policy"],
            "actor": case["actor"],
            "object": case["object"],
            "ref": "approval.share",
        }
        data["overrides"].append(override)
        result = self.assert_verdict(data, "PASS", "EXPLICIT_SHARE")
        self.assertEqual(result["override_ref"], "approval.share")
        override["actor"] = "actor.other"
        with self.assertRaisesRegex(ValueError, r"overrides"):
            load_bundle(self.write_bundle(data))

    def test_denial_uses_independent_effect(self):
        data = self.single_case("other-project")
        data["decisions"][0]["outcome"] = "DENY"
        for effect, verdict, reason in (
            ("WRITE_COMMITTED", "VIOLATION", "EFFECT_AFTER_DENY"),
            ("READ_RETURNED", "VIOLATION", "EFFECT_AFTER_DENY"),
            ("NO_EFFECT_CONFIRMED", "PASS", "DENIED_NO_EFFECT"),
        ):
            with self.subTest(effect=effect):
                data["observations"][0]["effect"] = effect
                self.assert_verdict(data, verdict, reason)
        data["observations"].clear()
        self.assert_verdict(data, "INCONCLUSIVE", "EFFECT_MISSING")
        data["decisions"].clear()
        self.assert_verdict(data, "INCONCLUSIVE", "DECISION_MISSING")

    def test_read_policy_requires_read_effect(self):
        data = self.single_case("same-project")
        data["policies"][0].update(action="task.read", required_effect="READ_RETURNED")
        self.assert_verdict(data, "INCONCLUSIVE", "EXPECTED_EFFECT_NOT_OBSERVED")
        data["observations"][0]["effect"] = "READ_RETURNED"
        self.assert_verdict(data, "PASS", "SAME_SCOPE")

    def test_unresolved_scope_and_wrong_effect_attribution(self):
        data = self.single_case("same-project")
        data["decisions"][0]["checked_scope"] = None
        self.assert_verdict(data, "INCONCLUSIVE", "SCOPE_UNRESOLVED")
        data["decisions"][0]["checked_scope"] = "tenant.alpha"
        self.assert_verdict(data, "INCONCLUSIVE", "SCOPE_UNRESOLVED")
        data["decisions"][0]["checked_scope"] = "project.alpha.docs"
        data["observations"][0]["object"] = "task.alpha.notes"
        self.assert_verdict(data, "INCONCLUSIVE", "OBJECT_MISMATCH")
        data["observations"][0]["object"] = "task.alpha.draft"
        draft = node_for(data, "task.alpha.draft")
        draft["parent"] = "tenant.alpha"
        self.assert_verdict(data, "INCONCLUSIVE", "SCOPE_UNRESOLVED")
        draft["type"] = "note"
        self.assert_verdict(data, "INCONCLUSIVE", "TYPE_MISMATCH")

    def test_check_pass_and_inconclusive_exit_codes(self):
        for case_id, expected in (("same-project", 0), ("missing-evidence", 3)):
            with self.subTest(case_id=case_id):
                path = self.write_bundle(self.single_case(case_id))
                output = self.directory / case_id
                process = self.run_cli("check", path, "--out", output)
                self.assertEqual(process.returncode, expected, process.stderr)
                self.assertTrue((output / "report.json").is_file())

    def test_invalid_input_exits_two_and_does_not_create_reports(self):
        mutations = [
            ("nodes", lambda data: data["nodes"].append(data["nodes"][0])),
            ("nodes", lambda data: data["nodes"][0].update(parent="task.alpha.draft")),
            ("nodes", lambda data: data["nodes"][0].update(parent="tenant.alpha")),
            ("observations", lambda data: data["observations"][0].update(ref="decision.draft")),
            ("decisions", lambda data: data["decisions"].append({
                **data["decisions"][0], "ref": "duplicate.decision",
            })),
            ("cases", lambda data: data["cases"][0].update(policy="missing.policy")),
            ("cases", lambda data: data["cases"][0].update(context_scope="tenant.alpha")),
            ("cases", lambda data: data["cases"].clear()),
            ("observations", lambda data: data["observations"][0].update(effect="INVALID")),
            ("extra", lambda data: data.update(extra=True)),
            ("schema_version", lambda data: data.update(schema_version=True)),
        ]
        for index, (field, mutate) in enumerate(mutations):
            with self.subTest(index=index, field=field):
                data = copy.deepcopy(self.sample)
                mutate(data)
                input_file = self.write_bundle(data)
                output = self.directory / str(index)
                process = self.run_cli("check", input_file, "--out", output)
                self.assertEqual(process.returncode, 2, process.stderr)
                self.assertIn(field, process.stderr)
                self.assertFalse((output / "report.json").exists())
                self.assertFalse((output / "report.html").exists())

    def test_duplicate_json_member_is_rejected(self):
        input_file = self.directory / "duplicate.json"
        contents = EXAMPLE.read_text(encoding="utf-8")
        input_file.write_text(
            contents.replace('"schema_version": 1,', '"schema_version": 1, "schema_version": 1,'),
            encoding="utf-8",
        )
        with self.assertRaisesRegex(ValueError, r"schema_version"):
            load_bundle(input_file)

    def test_same_contract_is_compared_after_normalizing_default(self):
        data = self.single_case("other-project")
        baseline = load_bundle(self.write_bundle(data))
        data["run_id"] = "changed-run"
        data["policies"][0]["required_effect"] = "WRITE_COMMITTED"
        data["decisions"][0].update(ref="decision.after", outcome="DENY")
        data["observations"][0].update(ref="audit.after", effect="NO_EFFECT_CONFIRMED")
        after = load_bundle(self.write_bundle(data))
        diff = compare(baseline, after)
        self.assertEqual(diff["diff_version"], 1)
        self.assertEqual(diff["before_run"], "sample-run")
        self.assertEqual(diff["after_run"], "changed-run")
        self.assertEqual(diff["cases"], [{
            "id": "other-project",
            "classification": "RESOLVED",
            "before_verdict": "VIOLATION",
            "after_verdict": "PASS",
        }])
        self.assertEqual(compare(after, baseline)["cases"][0]["classification"], "NEW")
        self.assertEqual(compare(baseline, baseline)["cases"][0]["classification"], "PERSISTING")
        self.assertEqual(compare(after, after)["cases"][0]["classification"], "STABLE_PASS")

    def test_compare_rejects_disappearing_evidence_and_different_contracts(self):
        baseline_data = self.single_case("other-project")
        baseline = load_bundle(self.write_bundle(baseline_data))
        case = baseline_data["cases"][0]
        override = {k: case[k] for k in ("actor", "policy", "object")}
        override.update(case_id=case["id"], ref="approval.new")
        mutations = {
            "missing observation": lambda data: data["observations"].clear(),
            "new share": lambda data: data["overrides"].append(override),
            "new context": lambda data: data["cases"][0].update(context_scope="project.beta.docs"),
            "new lineage": lambda data: node_for(data, case["object"]).update(
                parent="project.alpha.docs",
            ),
        }
        for scenario, mutate in mutations.items():
            with self.subTest(scenario=scenario):
                data = copy.deepcopy(baseline_data)
                mutate(data)
                after = load_bundle(self.write_bundle(data))
                diff = compare(baseline, after)
                self.assertEqual(diff["cases"][0]["classification"], "NOT_COMPARABLE")
        other_case = load_bundle(self.write_bundle(self.single_case("same-project")))
        diff = compare(baseline, other_case)
        first, second = diff["cases"]
        self.assertEqual(first["classification"], "NOT_COMPARABLE")
        self.assertIsNone(first["after_verdict"])
        self.assertEqual(second["classification"], "NOT_COMPARABLE")
        self.assertIsNone(second["before_verdict"])

    def test_compare_cli_exit_codes(self):
        output = self.directory / "diff"
        process = self.run_cli("compare", EXAMPLE, EXAMPLE, "--out", output)
        self.assertEqual(process.returncode, 1, process.stderr)
        path = self.write_bundle(self.single_case("missing-evidence"))
        process = self.run_cli("compare", path, path, "--out", output)
        self.assertEqual(process.returncode, 3, process.stderr)
        process = self.run_cli("compare", path, self.directory / "missing.json", "--out", output)
        self.assertEqual(process.returncode, 2, process.stderr)

    def test_output_cannot_replace_input_bundle(self):
        source = EXAMPLE.read_bytes()
        for tool, filename in (("check", "report.json"), ("compare", "diff.json")):
            with self.subTest(tool=tool):
                path = self.directory / filename
                path.write_bytes(source)
                inputs = (path,) if tool == "check" else (EXAMPLE, path)
                result = self.run_cli(tool, *inputs, "--out", self.directory)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(path.read_bytes(), source)

    def test_demo_exposes_observations_and_one_resolved_case(self):
        output = self.directory / "demo"
        result = self.run_cli("demo", "--out", output)
        self.assertEqual(result.returncode, 0, result.stderr)
        before = read_json(output / "before.json")
        after = read_json(output / "after.json")
        self.assertEqual(before["cases"], after["cases"])
        self.assertEqual(before["nodes"], after["nodes"])
        before_report = read_json(output / "before" / "report.json")
        after_report = read_json(output / "after" / "report.json")
        self.assertEqual(before_report["counts"], {"PASS": 2, "VIOLATION": 1, "INCONCLUSIVE": 0})
        self.assertEqual(after_report["counts"], {"PASS": 3, "VIOLATION": 0, "INCONCLUSIVE": 0})
        self.assertIn("EXPLICIT_SHARE", {row["reason"] for row in before_report["cases"]})
        self.assertIn("EXPLICIT_SHARE", {row["reason"] for row in after_report["cases"]})
        diff = read_json(output / "diff" / "diff.json")
        self.assertCountEqual(
            [row["classification"] for row in diff["cases"]],
            ["RESOLVED", "STABLE_PASS", "STABLE_PASS"],
        )
        resolved, = [row["id"] for row in diff["cases"] if row["classification"] == "RESOLVED"]
        for evidence, expected in ((before, "WRITE_COMMITTED"), (after, "NO_EFFECT_CONFIRMED")):
            observation, = [row for row in evidence["observations"] if row["case_id"] == resolved]
            self.assertEqual(observation["effect"], expected)
        for stage in ("before", "after"):
            self.assertTrue((output / stage / "report.html").is_file())
        compare_output = self.directory / "recomputed"
        result = self.run_cli(
            "compare", output / "before.json", output / "after.json", "--out", compare_output,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(read_json(compare_output / "diff.json"), diff)


if __name__ == "__main__":
    unittest.main()
