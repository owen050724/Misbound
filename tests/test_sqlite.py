import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from misbound.bundle import load_bundle
from misbound.check import evaluate
from misbound.sqlite_demo import (
    _fixture, _observe_write, _snapshot, build_read_example, build_sqlite_runs, commit_rollback_experiment,
)


class SqliteDemoTest(unittest.TestCase):
    def test_equal_app_results_with_different_transaction_effects(self):
        outcomes = commit_rollback_experiment()
        self.assertEqual({row["app_result"] for row in outcomes.values()}, {"saved"})
        expected = {
            "commit": (1, "WRITE_COMMITTED", "PASS", "MATCH"),
            "rollback": (0, "NO_EFFECT_CONFIRMED", "INCONCLUSIVE", "MISMATCH"),
        }
        with TemporaryDirectory() as folder:
            path = Path(folder) / "experiment.json"
            for action, evidence in outcomes.items():
                with self.subTest(action=action):
                    revision, effect, verdict, behavior = expected[action]
                    self.assertEqual((evidence["revision_before"], evidence["revision_after"]), (0, revision))
                    bundle = evidence["bundle"]
                    self.assertEqual(bundle["decisions"][0]["outcome"], "ALLOW")
                    self.assertEqual(bundle["observations"][0]["effect"], effect)
                    path.write_text(json.dumps(bundle), encoding="utf-8")
                    case, = evaluate(load_bundle(path))["cases"]
                    self.assertEqual((case["verdict"], case["behavior"]), (verdict, behavior))

    def test_missing_plan_case_and_missing_observation_are_distinct(self):
        runs = build_sqlite_runs()
        self.assertEqual(runs, build_sqlite_runs())
        missing_observer = runs["observer-missing"]
        self.assertEqual(missing_observer["cases"], runs["after"]["cases"])
        self.assertNotIn("other-project", {row["case_id"] for row in missing_observer["observations"]})
        for name in ("case-missing-before", "case-missing-after"):
            bundle = runs[name]
            self.assertEqual({row["id"] for row in bundle["cases"]}, {"same-project", "other-project"})
            self.assertEqual(bundle["overrides"], [])
            self.assertEqual({row["case_id"] for row in bundle["observations"]}, {"same-project", "other-project"})

    def test_independent_observer_attributes_actual_single_changed_object(self):
        with _fixture() as (_, database, writer):
            original = _snapshot(database)
            writer.execute("UPDATE tasks SET revision = revision + 1 WHERE id = ?", ("task.beta.review",))
            self.assertEqual(_snapshot(database), original)
            writer.commit()
            after = _snapshot(database)
            self.assertEqual(
                _observe_write(original, after, "task.alpha.draft"),
                ("task.beta.review", "WRITE_COMMITTED"),
            )
            writer.execute("UPDATE tasks SET revision = revision + 1 WHERE id = ?", ("task.alpha.draft",))
            writer.commit()
            self.assertIsNone(_observe_write(original, _snapshot(database), "task.alpha.draft"))

    def test_observer_rejects_ownership_changes(self):
        with _fixture() as (_, database, writer):
            original = _snapshot(database)
            writer.execute(
                "UPDATE tasks SET project_id = ? WHERE id = ?",
                ("project.beta.docs", "task.alpha.draft"),
            )
            writer.commit()
            self.assertIsNone(_observe_write(original, _snapshot(database), "task.alpha.draft"))

    def test_read_observations_come_from_the_returned_identity(self):
        bundle = build_read_example()
        outcomes = {row["case_id"]: (row["object"], row["effect"]) for row in bundle["observations"]}
        self.assertEqual(outcomes, {
            "same-project": ("task.alpha.draft", "READ_RETURNED"),
            "other-project": ("task.beta.review", "NO_EFFECT_CONFIRMED"),
        })
