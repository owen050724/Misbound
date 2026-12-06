import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from misbound.bundle import validate_bundle
from misbound.recorder import Recorder


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
TARGET = "task.alpha.draft"
SECOND = "task.alpha.notes"


def example():
    return json.loads((EXAMPLES / "misbound-example-v2.json").read_text())


class WriteSetFormatTests(unittest.TestCase):
    def test_complete_observation_can_report_an_undeclared_object_without_the_target(self):
        data = example()
        data["cases"][0]["expected_writes"] = [SECOND, TARGET]
        data["observations"][0]["changed_objects"] = ["task.unplanned", SECOND]
        bundle = validate_bundle(data)
        self.assertEqual(bundle.cases["same-project"]["expected_writes"], [TARGET, SECOND])
        self.assertEqual(bundle.observations["same-project"]["changed_objects"], [SECOND, "task.unplanned"])
        self.assertEqual(data["cases"][0]["expected_writes"], [SECOND, TARGET])

    def test_empty_complete_observation_is_distinct_from_legacy_evidence(self):
        data = example()
        data["observations"][0].update(effect="NO_EFFECT_CONFIRMED", changed_objects=[])
        bundle = validate_bundle(data)
        self.assertEqual(bundle.observations["same-project"]["changed_objects"], [])
        self.assertNotIn("changed_objects", bundle.observations["other-project"])

    def test_invalid_write_sets_are_rejected(self):
        invalid = (
            ("cases", "expected_writes", []), ("cases", "expected_writes", TARGET),
            ("cases", "expected_writes", [TARGET, TARGET]), ("cases", "expected_writes", [SECOND]),
            ("cases", "expected_writes", [TARGET, "not.declared"]),
            ("cases", "expected_writes", [TARGET, "tenant.alpha"]),
            ("observations", "changed_objects", [TARGET, TARGET]),
            ("observations", "changed_objects", [None]),
            ("observations", "changed_objects", []),  # Claims a committed write.
            ("observations", "changed_objects", TARGET),
        )
        for table, field, value in invalid:
            with self.subTest(table=table, field=field, value=value):
                data = example()
                data[table][0][field] = value
                with self.assertRaises(ValueError):
                    validate_bundle(data)

    def test_effects_and_request_anchor_must_match_complete_evidence(self):
        for invalid in ({"effect": "READ_RETURNED"}, {"effect": "NO_EFFECT_CONFIRMED"}, {"object": SECOND}):
            with self.subTest(invalid=invalid):
                data = example()
                data["observations"][0].update(changed_objects=[SECOND], **invalid)
                with self.assertRaises(ValueError):
                    validate_bundle(data)

    def test_write_sets_are_unavailable_to_read_policies_and_v1(self):
        for table, field in (("cases", "expected_writes"), ("observations", "changed_objects")):
            with self.subTest(field=field):
                data = example()
                data["policies"][0]["required_effect"] = "READ_RETURNED"
                data[table][0][field] = [TARGET]
                with self.assertRaisesRegex(ValueError, "requires a write policy"):
                    validate_bundle(data)
                old = json.loads((EXAMPLES / "misbound-example.json").read_text())
                old[table][0][field] = [TARGET]
                with self.assertRaisesRegex(ValueError, "unknown field"):
                    validate_bundle(old)

    def test_recorder_copies_and_canonicalizes_caller_inputs(self):
        recorder = Recorder(run_id="one-request")
        recorder.policy(id="write", action="edit", scope_type="project", resource_type="task")
        recorder.node(key="project", type="project", parent=None)
        for key in (TARGET, SECOND):
            recorder.node(key=key, type="task", parent="project")
        case = dict(id="edit", policy="write", actor="editor", context_scope="project", object=TARGET)
        with self.assertRaises(ValueError):
            recorder.case(**case, expected_writes=TARGET)
        expected = [SECOND, TARGET]
        recorder.case(**case, expected_writes=expected)
        expected.clear()

        obs = dict(case_id="edit", ref="audit.edit", effect="WRITE_COMMITTED")
        changed = {TARGET, SECOND}
        with self.assertRaises(ValueError):
            recorder.observe(**obs, object=SECOND, changed_objects=changed)
        recorder.observe(**obs, object=TARGET, changed_objects=changed)
        changed.clear()
        with TemporaryDirectory() as folder:
            data = json.loads(recorder.export(Path(folder) / "bundle.json").read_text())
        self.assertEqual(data["cases"][0]["expected_writes"], [TARGET, SECOND])
        self.assertEqual(data["observations"][0]["changed_objects"], [TARGET, SECOND])
