"""Run the public verification command on committed state from the SQLite fixture."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from misbound.bundle import load_bundle
from misbound.check import evaluate
from misbound.sqlite_demo import _changed_objects, _fixture, _prepare_recorder, _record_write, _snapshot


ROOT = Path(__file__).resolve().parents[1]


class MultiDocumentDemoTests(unittest.TestCase):
    def test_verify_distinguishes_exact_and_extra_commits_in_one_request(self):
        def cli(*args):
            return subprocess.run([sys.executable, "-B", "-m", "misbound", *args], cwd=ROOT,
                                  capture_output=True, text=True, timeout=25)

        with TemporaryDirectory() as directory:
            out = Path(directory)
            demo = cli("demo", "--engine", "sqlite", "--out", str(out))
            self.assertEqual(demo.returncode, 0, demo.stderr + demo.stdout)
            batch = out / "multi-document"

            def verify(phase):
                return cli("verify", "--plan", "examples/plans/multi-document-edit.json",
                           "--before", str(batch / "before.json"), "--after", str(batch / f"{phase}.json"),
                           "--out", str(out / f"manual-{phase}"))

            expected = ["task.alpha.draft", "task.alpha.notes"]
            for phase, extra, status, code in (("after", [], "VERIFIED", 0),
                                               ("extra", ["task.beta.review"], "BLOCKED", 1)):
                with self.subTest(phase=phase):
                    bundle = json.loads((batch / f"{phase}.json").read_bytes())
                    decisions = [row for row in bundle["decisions"] if row["case_id"] == "batch-edit"]
                    writes = [row for row in bundle["observations"] if row["case_id"] == "batch-edit"]
                    self.assertEqual([row["outcome"] for row in decisions], ["ALLOW"])
                    self.assertEqual([row["changed_objects"] for row in writes], [expected + extra])
                    report_dir = out / f"manual-{phase}"
                    command = verify(phase)
                    self.assertEqual(command.returncode, code, command.stderr + command.stdout)
                    self.assertEqual(command.stdout.splitlines()[0], f"multi-document-edit: {status}")
                    self.assertNotIn("\x1b", command.stdout)
                    if extra:
                        self.assertRegex(command.stdout, r"Planned writes:.*task\.alpha\.draft.*task\.alpha\.notes")
                        self.assertRegex(command.stdout, r"Unexpected writes:\s*task\.beta\.review\b")
                        self.assertNotRegex(command.stdout, r"Planned writes:.*task\.beta\.review")
                        self.assertNotIn("Missing writes:", command.stdout)
                    else:
                        self.assertNotIn("Unexpected writes:", command.stdout)
                        self.assertNotIn("task.beta.review", command.stdout)
                    report = json.loads((report_dir / "verification.json").read_bytes())
                    self.assertEqual(report["status"], status)
                    case = next(row for row in report["cases"] if row["id"] == "batch-edit")
                    self.assertEqual(case["role"], "FOCUS")
                    self.assertEqual(case["before"]["write_set"]["changed"], expected + ["task.beta.review"])
                    self.assertEqual(case["before"]["reason"], "UNEXPECTED_WRITE")
                    self.assertEqual(case["after"]["write_set"]["changed"], expected + extra)
                    self.assertEqual(case["after"]["write_set"]["unexpected"], extra)
                    control = next(row for row in report["cases"] if row["id"] == "explicit-share")
                    self.assertEqual(control["role"], "CONTROL")
                    self.assertEqual(control["before"]["reason"], "EXPLICIT_SHARE")
                    self.assertEqual(control["after"]["reason"], "EXPLICIT_SHARE")
                    self.assertEqual(case["after"]["reason"], "UNEXPECTED_WRITE" if extra else "SAME_SCOPE")
                    self.assertTrue((report_dir / "verification.html").is_file())

            partial = json.loads((batch / "after.json").read_bytes())
            observation = next(row for row in partial["observations"] if row["case_id"] == "batch-edit")
            observation["changed_objects"] = ["task.alpha.draft"]
            (batch / "partial.json").write_text(json.dumps(partial), encoding="utf-8")
            command = verify("partial")
            self.assertEqual(command.returncode, 1, command.stderr + command.stdout)
            self.assertRegex(command.stdout, r"Missing writes:\s*task\.alpha\.notes\b")
            self.assertNotIn("Unexpected writes:", command.stdout)

    def test_single_target_request_still_identifies_a_different_document_write(self):
        with _fixture() as (folder, db, writer):
            before = _snapshot(db)
            recorder = _prepare_recorder("single-target", before, ("same-project",))
            recorder.decision(case_id="same-project", ref="decision.edit", outcome="ALLOW",
                              checked_scope="project.alpha.docs")
            with writer:
                writer.execute("UPDATE tasks SET revision = revision + 1 WHERE id = ?", ("task.beta.review",))
            _record_write(recorder, "same-project", "task.alpha.draft", before, _snapshot(db))
            report = evaluate(load_bundle(recorder.export(folder / "bundle.json")))
            case, = report["cases"]
            self.assertEqual(case["reason"], "UNEXPECTED_WRITE")
            self.assertEqual(case["write_set"]["unexpected"], ["task.beta.review"])
            self.assertEqual(case["write_set"]["missing"], ["task.alpha.draft"])

    def test_uncommitted_batch_and_rollback_leave_no_visible_writes(self):
        with _fixture() as (_, db, writer):
            before = _snapshot(db)
            writer.execute("UPDATE tasks SET revision = revision + 1")
            self.assertEqual(_changed_objects(before, _snapshot(db)), [])
            writer.rollback()
            self.assertEqual(_changed_objects(before, _snapshot(db)), [])

    def test_incomplete_snapshot_never_means_no_writes(self):
        with _fixture() as (_, db, writer):
            before = _snapshot(db)
            with writer:
                writer.execute("DELETE FROM tasks WHERE id = ?", ("task.alpha.draft",))
            self.assertIsNone(_changed_objects(before, _snapshot(db)))
