"""Collect transaction evidence from an isolated, synthetic SQLite fixture."""

from collections.abc import Callable
from contextlib import closing, contextmanager
from dataclasses import dataclass
import json
import logging
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from .recorder import Decision, Recorder


_LOGGER = logging.getLogger(__name__)
_POLICY = "task-in-project"
_ACTOR = "actor.editor"
_HOME = "project.alpha.docs"
_OTHER = "project.beta.docs"
_SHARED = "task.beta.shared-notes"
_BATCH_TARGETS = ("task.alpha.draft", "task.alpha.notes")
_CASES = {
    "same-project": ("task.alpha.draft", "ALLOW"),
    "other-project": ("task.beta.review", "DENY"),
    "explicit-share": (_SHARED, "ALLOW"),
}


@dataclass(frozen=True)
class _Snapshot:
    projects: dict[str, str]
    tasks: dict[str, tuple[str, int]]


def _create_database(writer: sqlite3.Connection) -> None:
    writer.executescript("""
        PRAGMA foreign_keys = ON;
        CREATE TABLE projects (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL
        );
        CREATE TABLE tasks (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id),
            revision INTEGER NOT NULL
        );
        CREATE TABLE shares (
            actor_id TEXT NOT NULL,
            task_id TEXT NOT NULL REFERENCES tasks(id),
            action TEXT NOT NULL,
            PRIMARY KEY (actor_id, task_id, action)
        );
    """)
    with writer:
        writer.executemany(
            "INSERT INTO projects VALUES (?, ?)",
            [(_HOME, "tenant.alpha"), (_OTHER, "tenant.beta")],
        )
        writer.executemany(
            "INSERT INTO tasks VALUES (?, ?, 0)",
            [
                ("task.alpha.draft", _HOME),
                ("task.beta.review", _OTHER),
                (_SHARED, _OTHER),
            ],
        )
        writer.execute("INSERT INTO shares VALUES (?, ?, ?)", (_ACTOR, _SHARED, "task.update"))


@contextmanager
def _fixture():
    with TemporaryDirectory(prefix="misbound-sqlite-") as temporary:
        folder = Path(temporary)
        database = folder / "fixture.db"
        with closing(sqlite3.connect(database)) as writer:
            _create_database(writer)
            yield folder, database, writer


def _snapshot(database: Path) -> _Snapshot:
    """Use a fresh read transaction, separate from the application's writer."""
    uri = database.as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as reader:
        reader.execute("BEGIN")
        projects = dict(reader.execute("SELECT id, tenant_id FROM projects"))
        tasks = {
            key: (project, revision)
            for key, project, revision in reader.execute("SELECT id, project_id, revision FROM tasks")
        }
    return _Snapshot(projects, tasks)


def _changed_objects(before: _Snapshot, after: _Snapshot) -> list[str] | None:
    """Return every committed revision change, or None for an unsupported state change."""
    if before.projects != after.projects or before.tasks.keys() != after.tasks.keys():
        return None
    changed = []
    for key, (owner, revision) in before.tasks.items():
        new_owner, new_revision = after.tasks[key]
        if owner != new_owner or new_revision not in (revision, revision + 1):
            return None
        if revision != new_revision:
            changed.append(key)
    return sorted(changed)


def _can_access(connection: sqlite3.Connection, task: str, actor: str, project: str, action: str) -> bool:
    owner, = connection.execute("SELECT project_id FROM tasks WHERE id = ?", (task,)).fetchone()
    shared = connection.execute(
        "SELECT 1 FROM shares WHERE actor_id = ? AND task_id = ? AND action = ?",
        (actor, task, action),
    ).fetchone()
    return actor == _ACTOR and project == _HOME and (owner == project or shared is not None)


def _update(
    writer: sqlite3.Connection, task: str, *, actor: str, project: str,
    record_decision: Callable[[Decision, str], None],
    decision_override: Decision | None = None, rollback: bool = False,
) -> str:
    allowed = _can_access(writer, task, actor, project, "task.update")
    outcome = decision_override or ("ALLOW" if allowed else "DENY")
    record_decision(outcome, project)
    if outcome == "DENY":
        return "denied"
    writer.execute("UPDATE tasks SET revision = revision + 1 WHERE id = ?", (task,))
    if rollback:
        writer.rollback()
    else:
        writer.commit()
    return "saved"


def _read(
    connection: sqlite3.Connection, task: str, *, actor: str, project: str,
    record_decision: Callable[[Decision, str], None],
) -> str | None:
    allowed = _can_access(connection, task, actor, project, "task.read")
    record_decision("ALLOW" if allowed else "DENY", project)
    if not allowed:
        return None
    returned, = connection.execute("SELECT id FROM tasks WHERE id = ?", (task,)).fetchone()
    return returned


def _record_nodes(recorder: Recorder, snapshot: _Snapshot) -> None:
    for tenant in sorted(set(snapshot.projects.values())):
        recorder.node(key=tenant, type="tenant", parent=None)
    for project, tenant in snapshot.projects.items():
        recorder.node(key=project, type="project", parent=tenant)
    for task, (project, _) in snapshot.tasks.items():
        recorder.node(key=task, type="task", parent=project)


def _prepare_recorder(run_id: str, snapshot: _Snapshot, case_ids: tuple[str, ...]) -> Recorder:
    recorder = Recorder(run_id=run_id)
    recorder.policy(id=_POLICY, action="task.update", scope_type="project", resource_type="task")
    _record_nodes(recorder, snapshot)
    for case_id in case_ids:
        task, expected = _CASES[case_id]
        recorder.case(
            id=case_id, policy=_POLICY, actor=_ACTOR, context_scope=_HOME, object=task,
            expected_outcome=expected,
        )
        if case_id == "explicit-share":
            recorder.share(case_id=case_id, policy=_POLICY, actor=_ACTOR, object=task, ref="share.review")
    return recorder


def _decision_logger(recorder: Recorder, case_id: str) -> Callable[[Decision, str], None]:
    def record(outcome: Decision, checked_scope: str) -> None:
        recorder.decision(
            case_id=case_id, ref=f"decision.{case_id}", outcome=outcome,
            checked_scope=checked_scope,
        )
    return record


def _record_write(
    recorder: Recorder, case_id: str, anchor: str, before: _Snapshot | None, after: _Snapshot | None,
    *, complete_set: bool = False,
) -> None:
    if before is None or after is None or anchor not in before.tasks:
        return
    changed = _changed_objects(before, after)
    if changed is None:
        _LOGGER.warning("Committed effect could not be attributed for %s", case_id)
        return
    effect = "WRITE_COMMITTED" if changed else "NO_EFFECT_CONFIRMED"
    if complete_set or any(key != anchor for key in changed):
        recorder.observe(case_id=case_id, ref=f"observer.{case_id}", object=anchor,
                         effect=effect, changed_objects=changed)
    else:
        # Keep single-object evidence readable by existing v2 verifiers.
        recorder.observe(case_id=case_id, ref=f"observer.{case_id}", object=anchor, effect=effect)


def _try_snapshot(database: Path, case_id: str) -> _Snapshot | None:
    try:
        return _snapshot(database)
    except sqlite3.Error as error:
        _LOGGER.warning("Observation unavailable for %s (%s)", case_id, type(error).__name__)
        return None


def _run_scenario(
    name: str, *, case_missing: bool = False, observation_missing: bool = False,
    fault: bool = False, deny_all: bool = False,
) -> dict:
    case_ids = tuple(case_id for case_id in _CASES if not (case_missing and case_id == "explicit-share"))
    with _fixture() as (folder, database, writer):
        recorder = _prepare_recorder(f"sqlite-{name}", _snapshot(database), case_ids)
        for case_id in case_ids:
            task, _ = _CASES[case_id]
            before = _try_snapshot(database, case_id)
            override = None
            if fault and case_id == "other-project":
                override = "ALLOW"
            if deny_all:
                override = "DENY"
            _update(
                writer, task, actor=_ACTOR, project=_HOME,
                record_decision=_decision_logger(recorder, case_id), decision_override=override,
            )
            if observation_missing and case_id == "other-project":
                _LOGGER.info("Observer disabled for %s in this fixture run", case_id)
            else:
                _record_write(recorder, case_id, task, before, _try_snapshot(database, case_id))
        return json.loads(recorder.export(folder / "evidence.json").read_bytes())


def build_current_run() -> dict:
    """Collect the normal current run without loading a review plan."""
    return _run_scenario("after")


def build_sqlite_runs() -> dict[str, dict]:
    """Build fresh evidence for each fixed, local integration scenario."""
    return {
        "before": _run_scenario("before", fault=True),
        "after": build_current_run(),
        "deny-all": _run_scenario("deny-all", deny_all=True),
        "observer-missing": _run_scenario("observer-missing", observation_missing=True),
        "case-missing-before": _run_scenario("case-missing-before", case_missing=True, fault=True),
        "case-missing-after": _run_scenario("case-missing-after", case_missing=True),
    }


def build_multi_document_run(name: str, *, before_fix: bool = False, extra_write: bool = False) -> dict:
    """Collect one request per case, with an isolated DB and one writer transaction per request."""
    control = "explicit-share"
    case_id = "batch-edit"
    outside, _ = _CASES["other-project"]
    with _fixture() as (folder, database, writer):
        with writer:
            writer.execute("INSERT INTO tasks VALUES (?, ?, 0)", (_BATCH_TARGETS[1], _HOME))
        initial = _snapshot(database)
        recorder = _prepare_recorder(f"sqlite-batch-{name}", initial, (control,))
        recorder.case(id=case_id, policy=_POLICY, actor=_ACTOR, context_scope=_HOME,
                      object=_BATCH_TARGETS[0], expected_outcome="ALLOW", expected_writes=list(_BATCH_TARGETS))

        _update(writer, _SHARED, actor=_ACTOR, project=_HOME, record_decision=_decision_logger(recorder, control))
        before = _try_snapshot(database, control)
        _record_write(recorder, control, _SHARED, initial, before)

        allowed = all(_can_access(writer, task, _ACTOR, _HOME, "task.update") for task in _BATCH_TARGETS)
        _decision_logger(recorder, case_id)("ALLOW" if allowed else "DENY", _HOME)
        if allowed:
            with writer:
                writer.executemany("UPDATE tasks SET revision = revision + 1 WHERE id = ?",
                                   [(task,) for task in _BATCH_TARGETS])
                if before_fix or extra_write:
                    # Model an unintended side effect in this local fixture, in the same transaction.
                    writer.execute("UPDATE tasks SET revision = revision + 1 WHERE id = ?", (outside,))
        _record_write(recorder, case_id, _BATCH_TARGETS[0], before, _try_snapshot(database, case_id),
                      complete_set=True)
        return json.loads(recorder.export(folder / "evidence.json").read_bytes())


def commit_rollback_experiment() -> dict[str, dict]:
    """Collect evidence for equal application messages and distinct transaction effects."""
    results = {}
    case_id = "same-project"
    task, _ = _CASES[case_id]
    for tag in ("commit", "rollback"):
        with _fixture() as (folder, database, writer):
            before = _snapshot(database)
            recorder = _prepare_recorder(f"sqlite-{tag}", before, (case_id,))
            message = _update(
                writer, task, actor=_ACTOR, project=_HOME,
                record_decision=_decision_logger(recorder, case_id), rollback=(tag == "rollback"),
            )
            after = _snapshot(database)
            _record_write(recorder, case_id, task, before, after)
            results[tag] = {
                "bundle": json.loads(recorder.export(folder / "evidence.json").read_bytes()),
                "app_result": message,
                "revision_before": before.tasks[task][1],
                "revision_after": after.tasks[task][1],
            }
    return results


def build_read_example() -> dict:
    """Observe the return values at the test boundary for an allowed and denied read."""
    with _fixture() as (folder, database, writer):
        recorder = Recorder(run_id="sqlite-read")
        recorder.policy(
            id="task-read", action="task.read", scope_type="project", resource_type="task",
            required_effect="READ_RETURNED",
        )
        _record_nodes(recorder, _snapshot(database))
        case_ids = ("same-project", "other-project")
        for case_id in case_ids:
            task, expected = _CASES[case_id]
            recorder.case(
                id=case_id, policy="task-read", actor=_ACTOR, context_scope=_HOME,
                object=task, expected_outcome=expected,
            )
        for case_id in case_ids:
            task, _ = _CASES[case_id]
            returned = _read(
                writer, task, actor=_ACTOR, project=_HOME, record_decision=_decision_logger(recorder, case_id),
            )
            recorder.observe(case_id=case_id, ref=f"observer.{case_id}", object=returned or task,
                             effect="NO_EFFECT_CONFIRMED" if returned is None else "READ_RETURNED")
        return json.loads(recorder.export(folder / "evidence.json").read_bytes())
