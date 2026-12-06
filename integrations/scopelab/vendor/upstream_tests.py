"""Unchanged definitions excerpted from ScopeLab tests/test_service.py."""

import pytest

from scopelab.service import LabError


class Clock:
    def __init__(self):
        self.now = 1_000.0

    def __call__(self):
        return self.now


def prepared(lab, body="Python 3.12 설치 안내를 추가하겠습니다.", issue_id=17):
    task = lab.create_task("alice", issue_id)
    task = lab.save_draft("alice", task["id"], body)
    draft = task["current_draft"]
    return lab.approve("alice", task["id"], draft["id"], draft["version"])


def publish(lab, task, request_id="request-1"):
    draft = task["current_draft"]
    return lab.publish("alice", task["id"], draft["id"], draft["version"], request_id)


def expect_error(code, call):
    with pytest.raises(LabError) as caught:
        call()
    assert caught.value.code == code
    return caught.value


def test_full_workflow_persists_exact_approved_body_and_events(lab):
    assert [issue["id"] for issue in lab.list_issues("alice")] == [17, 18]
    assert lab.read_issue("alice", 17)["comments"] == []
    body = "  승인한 내용\n줄바꿈과 공백도 그대로 유지합니다.  "
    task = prepared(lab, body)
    assert task["status"] == "approved"
    result = publish(lab, task)
    assert result["replayed"] is False
    assert result["comment"]["body"] == body
    assert result["comment"]["issue_id"] == 17
    assert lab.read_issue("alice", 17)["comments"] == [result["comment"]]
    task = lab.get_task("alice", task["id"])
    assert task["status"] == "published"
    assert task["approval"]["status"] == "consumed"
    assert task["comments"] == [result["comment"]]
    assert [event["kind"] for event in task["events"]] == [
        "task_created",
        "draft_saved",
        "approval_granted",
        "comment_published",
    ]
    assert lab.list_tasks("alice")[0]["status"] == "published"


def test_revocation_is_rechecked_before_execution(lab):
    task = prepared(lab)
    revoked = lab.revoke("alice", task["id"], task["approval"]["id"])
    assert revoked["status"] == "awaiting_approval"
    assert revoked["approval"]["status"] == "revoked"
    expect_error("APPROVAL_REVOKED", lambda: publish(lab, task))
    assert lab.read_issue("alice", 17)["comments"] == []
