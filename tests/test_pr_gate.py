"""Run the Actions gate locally against independently checked-out evidence."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import textwrap
import unittest

from misbound.sqlite_demo import build_sqlite_runs


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "misbound.yml"
PLAN = Path("examples/plans/project-edit.json")
BASELINE = Path("examples/baselines/sqlite-before.v2.json")


def workflow_gate():
    """Read the Bash body of the evaluation step, the same code CI runs."""
    step = WORKFLOW.read_text(encoding="utf-8").split("        id: evaluate\n", 1)[1]
    body = step.split("        run: |\n", 1)[1]
    lines = []
    for line in body.splitlines():
        if line and not line.startswith("          "):
            break
        lines.append(line)
    return textwrap.dedent("\n".join(lines)) + "\n"


def git(root, *args):
    result = subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        text=True,
        capture_output=True,
        env={**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"},
    )
    return result.stdout.strip()


def commit(root, message):
    git(root, "add", ".")
    git(root, "-c", "user.name=Misbound Test", "-c", "user.email=test@example.invalid",
        "-c", "commit.gpgsign=false", "commit", "-qm", message)
    return git(root, "rev-parse", "HEAD")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@unittest.skipUnless(shutil.which("git") and shutil.which("bash"), "requires Git and Bash")
class PullRequestGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = TemporaryDirectory(prefix="misbound-pr-gate-")
        cls.addClassCleanup(temporary.cleanup)
        cls.folder = Path(temporary.name)
        cls.base = cls.folder / "base"
        cls.base.mkdir()
        cls.copy_sources(cls.base)
        git(cls.base, "init", "-q")
        cls.base_sha = commit(cls.base, "Reviewed plan and verifier")
        cls.scenarios = build_sqlite_runs()
        cls.script = workflow_gate()

    @staticmethod
    def copy_sources(destination):
        for name in ("misbound", "examples", "ci"):
            shutil.copytree(ROOT / name, destination / name, ignore=shutil.ignore_patterns("__pycache__"))

    def setUp(self):
        staging = TemporaryDirectory(dir=self.folder)
        self.addCleanup(staging.cleanup)
        self.staging = Path(staging.name)
        self.after = self.staging / "after.json"
        self.report = self.staging / "report"

    def collect(self, checkout):
        subprocess.run(
            [sys.executable, "-m", "ci.collect_evidence", "--out", str(self.after)],
            cwd=checkout,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            check=True,
            capture_output=True,
        )

    def gate(self, *, base=None, base_sha=None, tested_sha=None):
        result = subprocess.run(
            ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", self.script],
            cwd=base or self.base,
            text=True,
            capture_output=True,
            env={
                **os.environ,
                "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"],
                "PYTHONDONTWRITEBYTECODE": "1",
                "BASE_SHA": base_sha or self.base_sha,
                "TESTED_SHA": tested_sha or self.base_sha,
                "MISBOUND_AFTER": str(self.after),
                "MISBOUND_REPORT": str(self.report),
                "GITHUB_RUN_ID": "123",
                "GITHUB_RUN_ATTEMPT": "1",
            },
        )
        summary = self.report / "run-metadata.json"
        self.assertTrue(summary.is_file(), result.stdout + result.stderr)
        metadata = json.loads(summary.read_bytes())
        self.assertEqual(result.returncode, metadata["exit_code"], result.stdout + result.stderr)
        return metadata

    def verification(self):
        return json.loads((self.report / "verify" / "verification.json").read_bytes())

    def use_scenario(self, name):
        self.after.write_text(json.dumps(self.scenarios[name]), encoding="utf-8")

    def test_healthy_candidate_uses_the_reviewed_inputs(self):
        self.collect(self.base)
        metadata = self.gate()
        report = self.verification()
        self.assertEqual(metadata["exit_codes"], {"check": 0, "compare": 0, "verify": 0})
        self.assertEqual(metadata["input_sha256"], {
            "plan": digest(self.base / PLAN),
            "before": digest(self.base / BASELINE),
            "after": digest(self.after),
        })
        self.assertEqual(report["status"], "VERIFIED")
        self.assertEqual(report["coverage"]["after"]["evidenced"], 3)

    def test_candidate_deletes_case_and_shrinks_its_plan(self):
        candidate = self.staging / "candidate"
        git(self.staging, "clone", "-q", "--no-hardlinks", str(self.base), str(candidate))
        plan_path = candidate / PLAN
        plan = json.loads(plan_path.read_bytes())
        plan["contract"]["cases"] = [row for row in plan["contract"]["cases"] if row["id"] != "explicit-share"]
        plan["contract"]["overrides"] = []
        plan["controls"] = [row for row in plan["controls"] if row["case_id"] != "explicit-share"]
        plan_path.write_text(json.dumps(plan), encoding="utf-8")
        source = candidate / "misbound" / "sqlite_demo.py"
        before_edit = source.read_text(encoding="utf-8")
        after_edit = before_edit.replace('return _run_scenario("after")',
                                         'return _run_scenario("after", case_missing=True)')
        self.assertNotEqual(before_edit, after_edit)
        source.write_text(after_edit, encoding="utf-8")
        candidate_sha = commit(candidate, "Omit shared edit from candidate test and plan")
        self.collect(candidate)
        metadata = self.gate(tested_sha=candidate_sha)
        self.assertEqual(metadata["exit_codes"], {"check": 0, "compare": 3, "verify": 3})
        self.assertEqual((metadata["base_sha"], metadata["tested_sha"]), (self.base_sha, candidate_sha))
        self.assertEqual(metadata["input_sha256"]["plan"], digest(self.base / PLAN))
        self.assertNotEqual(metadata["input_sha256"]["plan"], digest(plan_path))
        report = self.verification()
        self.assertEqual(report["status"], "INSUFFICIENT")
        self.assertEqual(report["coverage"]["before"]["evidenced"], 3)
        self.assertEqual(report["coverage"]["after"], {"planned": 3, "declared": 2, "evidenced": 2})
        missing = next(row for row in report["cases"] if row["id"] == "explicit-share")
        self.assertIn({"code": "CASE_MISSING", "phase": "after", "field": "cases"}, missing["reasons"])

    def test_missing_observation_retains_the_case(self):
        self.use_scenario("observer-missing")
        self.assertEqual(self.gate()["exit_code"], 3)
        self.assertEqual(self.verification()["coverage"]["after"],
                         {"planned": 3, "declared": 3, "evidenced": 2})

    def test_deny_all_is_a_confirmed_regression(self):
        self.use_scenario("deny-all")
        self.assertEqual(self.gate()["exit_code"], 1)
        report = self.verification()
        self.assertEqual(report["status"], "BLOCKED")
        self.assertEqual(report["current_behavior_counts"]["MISMATCH"], 2)

    def test_missing_reviewed_plan_is_an_input_error(self):
        self.use_scenario("after")
        base = self.staging / "incomplete-base"
        git(self.staging, "clone", "-q", "--no-hardlinks", str(self.base), str(base))
        (base / PLAN).unlink()
        sha = commit(base, "Remove the reviewed plan")
        metadata = self.gate(base=base, base_sha=sha)
        self.assertEqual(metadata["exit_code"], 2)
        self.assertIsNone(metadata["input_sha256"]["plan"])
        self.assertIsNone(metadata["exit_codes"]["verify"])
        self.assertTrue(any(str(PLAN) in error for error in metadata["errors"]))

    def test_candidate_evidence_missing_is_an_input_error(self):
        metadata = self.gate()
        self.assertEqual(metadata["exit_code"], 2)
        self.assertIsNone(metadata["input_sha256"]["after"])
        self.assertTrue(any(str(self.after) in error for error in metadata["errors"]))

    def test_wrong_base_checkout_is_an_input_error(self):
        self.use_scenario("after")
        metadata = self.gate(base_sha="0" * 40)
        self.assertEqual(metadata["exit_code"], 2)
        self.assertTrue(any("Base checkout mismatch" in error for error in metadata["errors"]))

    def test_confirmed_violation_outside_the_plan_blocks(self):
        bundle = self.scenarios["after"]
        extra_case, decision, observation = (
            next(row for row in self.scenarios["before"][collection]
                 if row[key] == "other-project")
            for collection, key in (("cases", "id"), ("decisions", "case_id"), ("observations", "case_id"))
        )
        evidence = {
            **bundle,
            "cases": [*bundle["cases"], {**extra_case, "id": "extra"}],
            "decisions": [*bundle["decisions"], {**decision, "case_id": "extra", "ref": "decision.extra"}],
            "observations": [*bundle["observations"], {**observation, "case_id": "extra", "ref": "observer.extra"}],
        }
        self.after.write_text(json.dumps(evidence), encoding="utf-8")
        metadata = self.gate()
        self.assertEqual((metadata["exit_codes"]["check"], metadata["exit_codes"]["verify"]), (1, 1))
        self.assertEqual(self.verification()["extra_case_ids"]["after"], ["extra"])
