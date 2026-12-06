"""Collect evidence from an application's integration tests."""

from pathlib import Path
from typing import Literal

from .bundle import INDEX_FIELDS, _identifier, _validate_row, validate_bundle
from .reports import write_json

Decision = Literal["ALLOW", "DENY"]
RequiredEffect = Literal["WRITE_COMMITTED", "READ_RETURNED"]
Effect = Literal["WRITE_COMMITTED", "READ_RETURNED", "NO_EFFECT_CONFIRMED"]
Source = Literal["DOMAIN_AUDIT", "TEST_OBSERVER"]
_PLAN_FIELDS = {"policies", "nodes", "cases", "overrides"}


class Recorder:
    """One isolated run, with case declarations frozen before evidence arrives."""

    def __init__(self, *, run_id: str) -> None:
        _identifier(run_id, "$.run_id")
        self._run_id = run_id
        self._rows = {name: {} for name in INDEX_FIELDS}
        self._refs = set()
        self._frozen = False
        self._closed = False

    def _record(self, name, **row):
        id_field = INDEX_FIELDS[name]
        key = row[id_field]
        path = f"$.{name}[{key!r}]"
        if self._closed or (self._frozen and name in _PLAN_FIELDS):
            raise ValueError(f"{path}: recorder plan or run is closed")
        _validate_row(name, row, path, 2)
        if key in self._rows[name]:
            raise ValueError(f"{path}.{id_field}: duplicate record")
        if "case_id" in row and key not in self._rows["cases"]:
            raise ValueError(f"{path}.case_id: unknown case")
        ref = row.get("ref")
        if ref is not None and ref in self._refs:
            raise ValueError(f"{path}.ref: duplicate evidence identifier")
        if name == "overrides":
            case = self._rows["cases"][key]
            for field in ("policy", "actor", "object"):
                if row[field] != case[field]:
                    raise ValueError(f"{path}.{field}: override must match its case")
        if name in ("decisions", "observations"):
            field = "checked_scope" if name == "decisions" else "object"
            if row[field] is not None and row[field] not in self._rows["nodes"]:
                raise ValueError(f"{path}.{field}: unknown node")

        self._rows[name][key] = row
        if ref is not None:
            self._refs.add(ref)
        if name in ("decisions", "observations"):
            self._frozen = True

    def policy(self, *, id: str, action: str, scope_type: str, resource_type: str,
               required_effect: RequiredEffect = "WRITE_COMMITTED") -> None:
        self._record("policies", id=id, action=action, scope_type=scope_type,
                     resource_type=resource_type, required_effect=required_effect)

    def node(self, *, key: str, type: str, parent: str | None) -> None:
        self._record("nodes", key=key, type=type, parent=parent)

    def case(self, *, id: str, policy: str, actor: str, context_scope: str,
             object: str, expected_outcome: Decision | None = None) -> None:
        expectation = {} if expected_outcome is None else {"expected_outcome": expected_outcome}
        self._record("cases", id=id, policy=policy, actor=actor, context_scope=context_scope,
                     object=object, **expectation)

    def share(self, *, case_id: str, policy: str, actor: str, object: str, ref: str) -> None:
        self._record("overrides", case_id=case_id, policy=policy, actor=actor, object=object, ref=ref)

    def decision(self, *, case_id: str, ref: str, outcome: Decision, checked_scope: str | None) -> None:
        self._record("decisions", case_id=case_id, ref=ref, outcome=outcome, checked_scope=checked_scope)

    def observe(self, *, case_id: str, ref: str, object: str, effect: Effect,
                source: Source = "TEST_OBSERVER") -> None:
        self._record("observations", case_id=case_id, ref=ref, object=object, effect=effect, source=source)

    def export(self, path: Path) -> Path:
        """Validate the whole bundle before replacing the destination file."""
        destination = Path(path)
        data = {"schema_version": 2, "run_id": self._run_id}
        data.update({name: [rows[key] for key in sorted(rows)] for name, rows in self._rows.items()})
        validate_bundle(data)
        write_json(destination, data)
        self._closed = True
        return destination
