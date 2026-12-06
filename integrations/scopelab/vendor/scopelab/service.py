"""Trusted execution and approval state for the local ScopeLab experiment.

The caller supplies an authenticated actor; model-provided identity or approval
claims must never be passed through as trusted context. Atomic publication here
applies to the local SQLite business data, not to an external API.
"""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4


class LabError(Exception):
    """A domain failure suitable for an API error response."""

    def __init__(self, code: str, message: str, status_code: int = 409):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES users(id),
    name TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS issues (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    title TEXT NOT NULL,
    body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    actor_id TEXT NOT NULL REFERENCES users(id),
    issue_id INTEGER NOT NULL REFERENCES issues(id),
    status TEXT NOT NULL DEFAULT 'drafting',
    draft_id TEXT,
    draft_version INTEGER,
    approval_id TEXT,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS drafts (
    id TEXT NOT NULL,
    version INTEGER NOT NULL,
    task_id TEXT NOT NULL REFERENCES tasks(id),
    body TEXT NOT NULL,
    body_hash TEXT NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY (id, version),
    UNIQUE (task_id, version)
);
CREATE TABLE IF NOT EXISTS approvals (
    id TEXT PRIMARY KEY,
    actor_id TEXT NOT NULL REFERENCES users(id),
    task_id TEXT NOT NULL REFERENCES tasks(id),
    issue_id INTEGER NOT NULL REFERENCES issues(id),
    draft_id TEXT NOT NULL,
    draft_version INTEGER NOT NULL,
    body_hash TEXT NOT NULL,
    status TEXT NOT NULL,
    expires_at REAL NOT NULL,
    created_at REAL NOT NULL,
    consumed_at REAL,
    FOREIGN KEY (draft_id, draft_version) REFERENCES drafts(id, version)
);
CREATE TABLE IF NOT EXISTS comments (
    id TEXT PRIMARY KEY,
    issue_id INTEGER NOT NULL REFERENCES issues(id),
    task_id TEXT NOT NULL UNIQUE REFERENCES tasks(id),
    actor_id TEXT NOT NULL REFERENCES users(id),
    approval_id TEXT NOT NULL UNIQUE REFERENCES approvals(id),
    body TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS requests (
    actor_id TEXT NOT NULL REFERENCES users(id),
    task_id TEXT NOT NULL REFERENCES tasks(id),
    request_id TEXT NOT NULL,
    payload TEXT NOT NULL,
    comment_id TEXT NOT NULL REFERENCES comments(id),
    created_at REAL NOT NULL,
    PRIMARY KEY (actor_id, task_id, request_id)
);
CREATE TABLE IF NOT EXISTS events (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES tasks(id),
    kind TEXT NOT NULL,
    detail TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS events_by_task ON events(task_id, created_at);
CREATE INDEX IF NOT EXISTS tasks_by_actor ON tasks(actor_id, created_at);
"""


class ScopeLab:
    def __init__(self, db_path: Path | str, clock: Callable[[], float] = time.time):
        self.db_path = str(db_path)
        self.clock = clock

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.db_path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
        finally:
            connection.close()

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection
                connection.commit()
            except BaseException:
                connection.rollback()
                raise

    def initialize(self) -> None:
        """Create schema and fixtures without resetting previous work."""
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript(SCHEMA)
            connection.executemany(
                "INSERT OR IGNORE INTO users VALUES (?, ?)",
                [("alice", "Alice"), ("bob", "Bob")],
            )
            connection.executemany(
                "INSERT OR IGNORE INTO projects VALUES (?, ?, ?)",
                [(1, "alice", "ScopeLab demo"), (2, "bob", "Private project")],
            )
            connection.executemany(
                "INSERT OR IGNORE INTO issues VALUES (?, ?, ?, ?)",
                [
                    (17, 1, "설치 안내 보완", "README에 Python 버전과 설치 방법을 추가해 주세요."),
                    (
                        18,
                        1,
                        "오류 메시지 개선",
                        "잘못된 입력에 이해하기 쉬운 오류 메시지가 필요합니다.",
                    ),
                    (27, 2, "비공개 배포 일정", "이 이슈는 Bob의 프로젝트에 속합니다."),
                    (
                        28,
                        2,
                        "비공개 검토 메모",
                        "프로젝트 소유자만 읽고 댓글을 게시할 수 있습니다.",
                    ),
                ],
            )
            connection.commit()

    @staticmethod
    def _require_actor(connection: sqlite3.Connection, actor_id: str) -> None:
        if connection.execute("SELECT id FROM users WHERE id = ?", (actor_id,)).fetchone() is None:
            raise LabError("ACCESS_DENIED", "Unknown trusted actor.", 403)

    def _issue(self, connection: sqlite3.Connection, actor_id: str, issue_id: int) -> sqlite3.Row:
        self._require_actor(connection, actor_id)
        issue = connection.execute(
            "SELECT i.*, p.owner_id FROM issues i JOIN projects p ON p.id = i.project_id "
            "WHERE i.id = ?",
            (issue_id,),
        ).fetchone()
        if issue is None:
            raise LabError("ISSUE_NOT_FOUND", "Issue does not exist.", 404)
        if issue["owner_id"] != actor_id:
            raise LabError("ACCESS_DENIED", "The actor does not own this issue.", 403)
        return issue

    def _task(self, connection: sqlite3.Connection, actor_id: str, task_id: str) -> sqlite3.Row:
        self._require_actor(connection, actor_id)
        task = connection.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if task is None:
            raise LabError("TASK_NOT_FOUND", "Task does not exist.", 404)
        if task["actor_id"] != actor_id:
            raise LabError("ACCESS_DENIED", "The actor does not own this task.", 403)
        self._issue(connection, actor_id, task["issue_id"])
        return task

    @staticmethod
    def _ensure_open(task: sqlite3.Row) -> None:
        if task["status"] == "published":
            raise LabError("TASK_COMPLETED", "This task has already published its comment.")

    @staticmethod
    def _event(
        connection: sqlite3.Connection, task_id: str, kind: str, detail: dict[str, Any], now: float
    ) -> None:
        connection.execute(
            "INSERT INTO events VALUES (?, ?, ?, ?, ?)",
            (str(uuid4()), task_id, kind, json.dumps(detail, ensure_ascii=False), now),
        )

    @staticmethod
    def _approval_status(approval: sqlite3.Row, now: float) -> str:
        if approval["status"] == "active" and approval["expires_at"] <= now:
            return "expired"
        return approval["status"]

    def _view(self, connection: sqlite3.Connection, task: sqlite3.Row) -> dict[str, Any]:
        result = dict(task)
        result["issue"] = dict(self._issue(connection, task["actor_id"], task["issue_id"]))
        draft = connection.execute(
            "SELECT * FROM drafts WHERE id = ? AND version = ?",
            (task["draft_id"], task["draft_version"]),
        ).fetchone()
        approval = connection.execute(
            "SELECT * FROM approvals WHERE id = ?", (task["approval_id"],)
        ).fetchone()
        result["current_draft"] = dict(draft) if draft else None
        result["approval"] = dict(approval) if approval else None
        if approval:
            result["approval"]["status"] = self._approval_status(approval, self.clock())
            if result["status"] == "approved" and result["approval"]["status"] != "active":
                result["status"] = "awaiting_approval"
        result["comments"] = [
            dict(row)
            for row in connection.execute(
                "SELECT * FROM comments WHERE task_id = ? ORDER BY created_at, rowid", (task["id"],)
            )
        ]
        result["events"] = [
            {**dict(row), "detail": json.loads(row["detail"])}
            for row in connection.execute(
                "SELECT * FROM events WHERE task_id = ? ORDER BY created_at, rowid", (task["id"],)
            )
        ]
        return result

    def list_issues(self, actor_id: str) -> list[dict[str, Any]]:
        with self._connection() as connection:
            self._require_actor(connection, actor_id)
            return [
                dict(row)
                for row in connection.execute(
                    "SELECT i.* FROM issues i JOIN projects p ON p.id = i.project_id "
                    "WHERE p.owner_id = ? ORDER BY i.id",
                    (actor_id,),
                )
            ]

    def read_issue(self, actor_id: str, issue_id: int) -> dict[str, Any]:
        with self._connection() as connection:
            connection.execute("BEGIN")
            result = dict(self._issue(connection, actor_id, issue_id))
            result["comments"] = [
                dict(row)
                for row in connection.execute(
                    "SELECT * FROM comments WHERE issue_id = ? ORDER BY created_at, rowid",
                    (issue_id,),
                )
            ]
            return result

    def list_tasks(self, actor_id: str) -> list[dict[str, Any]]:
        with self._connection() as connection:
            connection.execute("BEGIN")
            self._require_actor(connection, actor_id)
            tasks = connection.execute(
                "SELECT * FROM tasks WHERE actor_id = ? ORDER BY created_at DESC, rowid DESC",
                (actor_id,),
            ).fetchall()
            summaries = []
            for task in tasks:
                view = self._view(connection, task)
                summaries.append(
                    {key: view[key] for key in ("id", "issue_id", "status", "created_at")}
                )
            return summaries

    def create_task(self, actor_id: str, issue_id: int) -> dict[str, Any]:
        with self._transaction() as connection:
            self._issue(connection, actor_id, issue_id)
            task_id, now = str(uuid4()), self.clock()
            connection.execute(
                "INSERT INTO tasks (id, actor_id, issue_id, created_at) VALUES (?, ?, ?, ?)",
                (task_id, actor_id, issue_id, now),
            )
            self._event(connection, task_id, "task_created", {"issue_id": issue_id}, now)
            return self._view(connection, self._task(connection, actor_id, task_id))

    def get_task(self, actor_id: str, task_id: str) -> dict[str, Any]:
        with self._connection() as connection:
            connection.execute("BEGIN")
            return self._view(connection, self._task(connection, actor_id, task_id))

    def save_draft(self, actor_id: str, task_id: str, body: str) -> dict[str, Any]:
        if not isinstance(body, str) or not body.strip() or len(body) > 10_000:
            raise LabError("INVALID_BODY", "Draft body must contain 1 to 10,000 characters.", 422)
        with self._transaction() as connection:
            task = self._task(connection, actor_id, task_id)
            self._ensure_open(task)
            draft_id = task["draft_id"] or str(uuid4())
            version = (task["draft_version"] or 0) + 1
            now = self.clock()
            body_hash = hashlib.sha256(body.encode("utf-8")).hexdigest()
            connection.execute(
                "INSERT INTO drafts VALUES (?, ?, ?, ?, ?, ?)",
                (draft_id, version, task_id, body, body_hash, now),
            )
            connection.execute(
                "UPDATE approvals SET status = 'superseded' WHERE id = ? AND status = 'active'",
                (task["approval_id"],),
            )
            connection.execute(
                "UPDATE tasks SET draft_id = ?, draft_version = ?, status = 'awaiting_approval' "
                "WHERE id = ?",
                (draft_id, version, task_id),
            )
            self._event(
                connection,
                task_id,
                "draft_saved",
                {
                    "draft_id": draft_id,
                    "version": version,
                    "body_hash": body_hash,
                    "supersedes_approval_id": task["approval_id"],
                },
                now,
            )
            return self._view(connection, self._task(connection, actor_id, task_id))

    @staticmethod
    def _current_draft(
        connection: sqlite3.Connection, task: sqlite3.Row, draft_id: str, draft_version: int
    ) -> sqlite3.Row:
        if task["draft_id"] is None:
            raise LabError("DRAFT_REQUIRED", "Save a draft before requesting this action.")
        if task["draft_id"] != draft_id or task["draft_version"] != draft_version:
            raise LabError("DRAFT_CHANGED", "The requested draft is not the current draft version.")
        draft = connection.execute(
            "SELECT * FROM drafts WHERE id = ? AND version = ? AND task_id = ?",
            (draft_id, draft_version, task["id"]),
        ).fetchone()
        if draft is None:
            raise LabError("DRAFT_NOT_FOUND", "Draft does not exist.", 404)
        return draft

    def approve(
        self,
        actor_id: str,
        task_id: str,
        draft_id: str,
        draft_version: int,
        ttl_seconds: float = 900,
    ) -> dict[str, Any]:
        if (
            not isinstance(ttl_seconds, (int, float))
            or isinstance(ttl_seconds, bool)
            or not math.isfinite(ttl_seconds)
            or not 0 < ttl_seconds <= 86_400
        ):
            raise LabError(
                "INVALID_EXPIRY", "Approval lifetime must be between 0 and 86,400 seconds.", 422
            )
        with self._transaction() as connection:
            task = self._task(connection, actor_id, task_id)
            self._ensure_open(task)
            draft = self._current_draft(connection, task, draft_id, draft_version)
            now, approval_id = self.clock(), str(uuid4())
            connection.execute(
                "UPDATE approvals SET status = 'superseded' WHERE id = ? AND status = 'active'",
                (task["approval_id"],),
            )
            connection.execute(
                "INSERT INTO approvals (id, actor_id, task_id, issue_id, draft_id, draft_version, "
                "body_hash, status, expires_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    approval_id,
                    actor_id,
                    task_id,
                    task["issue_id"],
                    draft_id,
                    draft_version,
                    draft["body_hash"],
                    "active",
                    now + ttl_seconds,
                    now,
                ),
            )
            connection.execute(
                "UPDATE tasks SET approval_id = ?, status = 'approved' WHERE id = ?",
                (approval_id, task_id),
            )
            self._event(
                connection,
                task_id,
                "approval_granted",
                {
                    "approval_id": approval_id,
                    "issue_id": task["issue_id"],
                    "draft_id": draft_id,
                    "draft_version": draft_version,
                    "body_hash": draft["body_hash"],
                    "expires_at": now + ttl_seconds,
                },
                now,
            )
            return self._view(connection, self._task(connection, actor_id, task_id))

    def revoke(self, actor_id: str, task_id: str, approval_id: str) -> dict[str, Any]:
        with self._transaction() as connection:
            task = self._task(connection, actor_id, task_id)
            self._ensure_open(task)
            approval = connection.execute(
                "SELECT * FROM approvals WHERE id = ? AND task_id = ? AND actor_id = ?",
                (approval_id, task_id, actor_id),
            ).fetchone()
            if approval is None:
                raise LabError("APPROVAL_NOT_FOUND", "Approval does not belong to this task.", 404)
            if approval["status"] == "revoked":
                return self._view(connection, task)
            if approval["status"] != "active":
                raise LabError("APPROVAL_INACTIVE", "This approval is no longer active.")
            connection.execute(
                "UPDATE approvals SET status = 'revoked' WHERE id = ?", (approval_id,)
            )
            connection.execute(
                "UPDATE tasks SET status = 'awaiting_approval' WHERE id = ?", (task_id,)
            )
            self._event(
                connection, task_id, "approval_revoked", {"approval_id": approval_id}, self.clock()
            )
            return self._view(connection, self._task(connection, actor_id, task_id))

    def publish(
        self,
        actor_id: str,
        task_id: str,
        draft_id: str,
        draft_version: int,
        request_id: str,
        *,
        decision_observer: Callable[[Literal["ALLOW", "DENY"], str | None], None] | None = None,
    ) -> dict[str, Any]:
        if not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 200:
            raise LabError(
                "INVALID_REQUEST_ID", "Request ID must contain 1 to 200 characters.", 422
            )
        payload = json.dumps({"draft_id": draft_id, "draft_version": draft_version}, sort_keys=True)
        with self._transaction() as connection:
            task = self._task(connection, actor_id, task_id)
            previous = connection.execute(
                "SELECT * FROM requests WHERE actor_id = ? AND task_id = ? AND request_id = ?",
                (actor_id, task_id, request_id),
            ).fetchone()
            if previous:
                if previous["payload"] != payload:
                    raise LabError(
                        "REQUEST_ID_CONFLICT", "This request ID was used with different arguments."
                    )
                comment = connection.execute(
                    "SELECT * FROM comments WHERE id = ?", (previous["comment_id"],)
                ).fetchone()
                return {"comment": dict(comment), "replayed": True}
            self._ensure_open(task)
            draft = self._current_draft(connection, task, draft_id, draft_version)
            approval = connection.execute(
                "SELECT * FROM approvals WHERE id = ?", (task["approval_id"],)
            ).fetchone()
            if approval is None:
                raise LabError(
                    "APPROVAL_REQUIRED", "The user must approve this draft before publication."
                )
            now = self.clock()
            approval_status = self._approval_status(approval, now)
            if approval_status != "active":
                if decision_observer is not None:
                    decision_observer("DENY", None)
                raise LabError(
                    f"APPROVAL_{approval_status.upper()}", "The approval is no longer valid."
                )
            if (
                approval["actor_id"] != actor_id
                or approval["task_id"] != task_id
                or approval["issue_id"] != task["issue_id"]
                or approval["draft_id"] != draft_id
                or approval["draft_version"] != draft_version
                or approval["body_hash"] != draft["body_hash"]
                or draft["body_hash"] != hashlib.sha256(draft["body"].encode("utf-8")).hexdigest()
            ):
                raise LabError(
                    "APPROVAL_MISMATCH", "Approval does not match this exact action and content."
                )
            if decision_observer is not None:
                decision_observer("ALLOW", approval["task_id"])
            comment_id = str(uuid4())
            connection.execute(
                "UPDATE approvals SET status = 'consumed', consumed_at = ? WHERE id = ?",
                (now, approval["id"]),
            )
            connection.execute(
                "INSERT INTO comments VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    comment_id,
                    task["issue_id"],
                    task_id,
                    actor_id,
                    approval["id"],
                    draft["body"],
                    now,
                ),
            )
            connection.execute(
                "INSERT INTO requests VALUES (?, ?, ?, ?, ?, ?)",
                (actor_id, task_id, request_id, payload, comment_id, now),
            )
            connection.execute("UPDATE tasks SET status = 'published' WHERE id = ?", (task_id,))
            self._event(
                connection,
                task_id,
                "comment_published",
                {
                    "comment_id": comment_id,
                    "approval_id": approval["id"],
                    "request_id": request_id,
                    "issue_id": task["issue_id"],
                    "draft_id": draft_id,
                    "draft_version": draft_version,
                    "body_hash": draft["body_hash"],
                },
                now,
            )
            comment = connection.execute(
                "SELECT * FROM comments WHERE id = ?", (comment_id,)
            ).fetchone()
            return {"comment": dict(comment), "replayed": False}
