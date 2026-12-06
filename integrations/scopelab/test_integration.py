"""Run two existing ScopeLab tests with read-only Misbound observations."""

from contextlib import closing
from dataclasses import dataclass
from functools import wraps
from pathlib import Path
import sqlite3

import pytest

from misbound.bundle import load_bundle
from misbound.check import check_exit, evaluate
from misbound.recorder import Recorder
from misbound.reports import write_json, write_report
from scopelab.service import LabError, ScopeLab
from upstream_tests import (
    Clock,
    test_full_workflow_persists_exact_approved_body_and_events as existing_publish_test,
    test_revocation_is_rechecked_before_execution as existing_revoke_test,
)


@dataclass(frozen=True)
class Snapshot:
    status: str
    task_id: str
    issue_id: int
    comments: tuple[tuple[str, int], ...]

    def summary(self):
        return {
            "approval_status": self.status,
            "issue_id": self.issue_id,
            "comment_count": len(self.comments),
            "linked_comment_count": self.comments.count((self.task_id, self.issue_id)),
        }


def read_effect(path, approval_id):
    database = Path(path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(database, uri=True)) as connection:
        connection.execute("BEGIN")
        approval = connection.execute(
            "SELECT status, task_id, issue_id FROM approvals WHERE id = ?", (approval_id,)
        ).fetchone()
        if approval is None:
            raise ValueError("The instrumented test did not establish an approval")
        comments = connection.execute(
            "SELECT task_id, issue_id FROM comments WHERE approval_id = ?", (approval_id,)
        ).fetchall()
    return Snapshot(*approval, tuple(comments))


def record_scope_lab_run(tmp_path, destination, *, omit_publish_observer):
    cases = (
        ("approved-publication", "ALLOW", existing_publish_test),
        ("revoked-publication", "DENY", existing_revoke_test),
    )
    recorder = Recorder(run_id="scopelab-existing-tests")
    recorder.policy(
        id="publish", action="approval.consume", scope_type="task", resource_type="approval",
    )
    for case_id, expected, _ in cases:
        task = f"task.{case_id}"
        approval = f"approval.{case_id}"
        recorder.node(key=task, type="task", parent=None)
        recorder.node(key=approval, type="approval", parent=task)
        recorder.case(
            id=case_id, policy="publish", actor="alice", context_scope=task, object=approval,
            expected_outcome=expected,
        )

    destination.mkdir(parents=True, exist_ok=True)
    observations = {}
    observations_path = destination / "observation.json"
    for case_id, _, test in cases:
        lab = ScopeLab(tmp_path / f"{case_id}.sqlite3", clock=Clock())
        lab.initialize()
        observe = not (omit_publish_observer and case_id == "approved-publication")
        with pytest.MonkeyPatch.context() as patch:
            observed_publish = instrumented_publish(lab, recorder, case_id, observations, observe)
            patch.setattr(lab, "publish", observed_publish)
            try:
                test(lab)
            finally:
                write_json(observations_path, observations)

    bundle = recorder.export(destination / "bundle.json")
    report = evaluate(load_bundle(bundle))
    write_report(destination / "check", report)
    return report, observations


def instrumented_publish(lab, recorder, case_id, observations, observe):
    original_publish = lab.publish
    task_key = f"task.{case_id}"
    approval_key = f"approval.{case_id}"

    @wraps(original_publish)
    def publish(actor_id, task_id, draft_id, draft_version, request_id):
        task = lab.get_task(actor_id, task_id)
        approval_id = task["approval"]["id"]
        before = read_effect(lab.db_path, approval_id)
        # Resolve the fixture alias against the approval row before running the action.
        assert before.task_id == task_id

        def record_decision(outcome, checked_task):
            if checked_task is not None:
                assert checked_task == before.task_id
            recorder.decision(
                case_id=case_id, ref=f"decision.{case_id}", outcome=outcome,
                checked_scope=task_key if checked_task is not None else None,
            )

        try:
            return original_publish(
                actor_id, task_id, draft_id, draft_version, request_id,
                decision_observer=record_decision,
            )
        finally:
            evidence = {"before": before.summary(), "after": None, "observation_ref": None}
            observations[case_id] = evidence
            if observe:
                try:
                    after = read_effect(lab.db_path, approval_id)
                except sqlite3.Error:
                    evidence["observation_status"] = "unavailable"
                else:
                    evidence["after"] = after.summary()
                    assert (after.task_id, after.issue_id) == (before.task_id, before.issue_id)
                    if (
                        before.status == "active" and after.status == "consumed"
                        and before.comments == () and after.comments == ((after.task_id, after.issue_id),)
                    ):
                        effect = "WRITE_COMMITTED"
                    elif (
                        before.status == after.status == "revoked"
                        and before.comments == after.comments == ()
                    ):
                        effect = "NO_EFFECT_CONFIRMED"
                    else:
                        raise AssertionError(f"Unexpected independently observed state: {evidence}")
                    ref = f"database.{case_id}"
                    recorder.observe(case_id=case_id, ref=ref, object=approval_key, effect=effect)
                    evidence["observation_ref"] = ref

    return publish


@pytest.mark.parametrize("omit_publish_observer", [False, True], ids=["observed", "without-observer"])
def test_existing_scope_lab_workflows(tmp_path, evidence_dir, omit_publish_observer):
    destination = evidence_dir / "without-observer" if omit_publish_observer else evidence_dir
    report, observations = record_scope_lab_run(
        tmp_path, destination, omit_publish_observer=omit_publish_observer,
    )
    cases = {row["id"]: row for row in report["cases"]}
    published, revoked = cases["approved-publication"], cases["revoked-publication"]
    assert published["decision_outcome"] == "ALLOW"
    assert published["checked_scope"] == "task.approved-publication"
    assert revoked["decision_outcome"] == "DENY"
    assert revoked["checked_scope"] is None
    assert (revoked["verdict"], revoked["reason"], revoked["behavior"]) == (
        "PASS", "DENIED_NO_EFFECT", "MATCH",
    )
    assert observations["revoked-publication"]["before"] == observations["revoked-publication"]["after"]
    assert observations["revoked-publication"]["after"]["comment_count"] == 0

    if omit_publish_observer:
        assert (published["verdict"], published["reason"], published["behavior"]) == (
            "INCONCLUSIVE", "EFFECT_MISSING", "UNKNOWN",
        )
        assert observations["approved-publication"]["after"] is None
        assert check_exit(report) == 3
    else:
        assert (published["verdict"], published["reason"], published["behavior"]) == (
            "PASS", "SAME_SCOPE", "MATCH",
        )
        evidence = observations["approved-publication"]
        assert (evidence["before"]["comment_count"], evidence["after"]["comment_count"]) == (0, 1)
        assert (evidence["before"]["approval_status"], evidence["after"]["approval_status"]) == (
            "active", "consumed",
        )
        assert check_exit(report) == 0
