"""Collect evidence from a deterministic, in-memory integration test."""

from dataclasses import dataclass


_POLICY = "task-in-project"
_ACTOR = "actor.editor"
_EDITOR_PROJECT = "project.alpha.docs"
_OTHER_PROJECT = "project.beta.docs"
_CASES = {
    "same-project": ("task.alpha.draft", _EDITOR_PROJECT),
    "other-project": ("task.beta.review", _OTHER_PROJECT),
    "explicit-share": ("task.beta.shared-notes", _OTHER_PROJECT),
}


@dataclass(frozen=True)
class _Decision:
    checked_project: str
    allowed: bool


class _DemoApp:
    def __init__(self, *, inject_fixture_fault: bool) -> None:
        self._inject_fixture_fault = inject_fixture_fault
        self._revisions = {task: 0 for task, _ in _CASES.values()}

    def snapshot(self) -> dict[str, int]:
        return self._revisions.copy()

    def update(self, case_id: str) -> _Decision:
        task, owner = _CASES[case_id]
        allowed = owner == _EDITOR_PROJECT or case_id == "explicit-share"
        # The before fixture injects a single predetermined decision fault.
        if self._inject_fixture_fault and case_id == "other-project":
            allowed = True
        if allowed:
            self._revisions[task] += 1
        return _Decision(_EDITOR_PROJECT, allowed)


def _observe_update(
    before: dict[str, int], after: dict[str, int], planned_task: str
) -> tuple[str, str]:
    """Read committed revisions independently of the authorization decision."""
    changed = [task for task in after if after[task] != before[task]]
    if not changed:
        return planned_task, "NO_EFFECT_CONFIRMED"
    if len(changed) != 1:
        raise RuntimeError("a demo update changed more than one task")
    return changed[0], "WRITE_COMMITTED"


def _run_demo(run_id: str, *, inject_fixture_fault: bool) -> dict:
    app = _DemoApp(inject_fixture_fault=inject_fixture_fault)
    nodes = [
        {"key": "tenant.alpha", "type": "tenant", "parent": None},
        {"key": "tenant.beta", "type": "tenant", "parent": None},
        {"key": _EDITOR_PROJECT, "type": "project", "parent": "tenant.alpha"},
        {"key": _OTHER_PROJECT, "type": "project", "parent": "tenant.beta"},
    ]
    cases, decisions, observations, overrides = [], [], [], []
    for case_id, (task, owner) in _CASES.items():
        nodes.append({"key": task, "type": "task", "parent": owner})
        cases.append({
            "id": case_id,
            "policy": _POLICY,
            "actor": _ACTOR,
            "context_scope": _EDITOR_PROJECT,
            "object": task,
        })
        if case_id == "explicit-share":
            overrides.append({
                "case_id": case_id,
                "policy": _POLICY,
                "actor": _ACTOR,
                "object": task,
                "ref": f"{run_id}.share.{case_id}",
            })

        initial = app.snapshot()
        decision = app.update(case_id)
        observed_task, effect = _observe_update(initial, app.snapshot(), task)
        decisions.append({
            "case_id": case_id,
            "ref": f"{run_id}.decision.{case_id}",
            "outcome": "ALLOW" if decision.allowed else "DENY",
            "checked_scope": decision.checked_project,
        })
        observations.append({
            "case_id": case_id,
            "ref": f"{run_id}.observer.{case_id}",
            "object": observed_task,
            "effect": effect,
            "source": "TEST_OBSERVER",
        })

    return {
        "schema_version": 1,
        "run_id": run_id,
        "policies": [{
            "id": _POLICY,
            "action": "task.update",
            "scope_type": "project",
            "resource_type": "task",
        }],
        "nodes": nodes,
        "cases": cases,
        "decisions": decisions,
        "observations": observations,
        "overrides": overrides,
    }


def build_demo_bundles() -> tuple[dict, dict]:
    """Run the same tests against independent before and after stores."""
    return (
        _run_demo("demo-before", inject_fixture_fault=True),
        _run_demo("demo-after", inject_fixture_fault=False),
    )
