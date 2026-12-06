"""Collect evidence from an application's integration tests."""

from collections.abc import Sequence, Set
from pathlib import Path
from typing import Literal

from .bundle import INDEX_FIELDS, _check_write_observation, _identifier, _validate_row, validate_bundle
from .reports import write_json

Decision = Literal["ALLOW", "DENY"]
RequiredEffect = Literal["WRITE_COMMITTED", "READ_RETURNED"]
Effect = Literal["WRITE_COMMITTED", "READ_RETURNED", "NO_EFFECT_CONFIRMED"]
Source = Literal["DOMAIN_AUDIT", "TEST_OBSERVER"]
_PLAN_FIELDS = {"policies", "nodes", "cases", "overrides"}


def _object_ids(value: Sequence[str] | Set[str], name: str) -> list[str]:
    if not isinstance(value, (Sequence, Set)) or isinstance(value, (str, bytes, bytearray)):
        raise ValueError(f"{name}: expected a sequence or set of object IDs")
    return list(value)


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
        row = _validate_row(name, row, path, 2)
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
        if "changed_objects" in row:
            case = self._rows["cases"][key]
            policy = self._rows["policies"].get(case["policy"])
            if policy is None:
                raise ValueError(f"{path}.case_id: case refers to an unknown policy")
            _check_write_observation(row, case, policy, path)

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
             object: str, expected_outcome: Decision | None = None,
             expected_writes: Sequence[str] | Set[str] | None = None) -> None:
        """Declare the request target and, optionally, its complete intended write set on success."""
        expectation = {} if expected_outcome is None else {"expected_outcome": expected_outcome}
        if expected_writes is not None:
            expectation["expected_writes"] = _object_ids(expected_writes, "expected_writes")
        self._record("cases", id=id, policy=policy, actor=actor, context_scope=context_scope,
                     object=object, **expectation)

    def share(self, *, case_id: str, policy: str, actor: str, object: str, ref: str) -> None:
        self._record("overrides", case_id=case_id, policy=policy, actor=actor, object=object, ref=ref)

    def decision(self, *, case_id: str, ref: str, outcome: Decision, checked_scope: str | None) -> None:
        self._record("decisions", case_id=case_id, ref=ref, outcome=outcome, checked_scope=checked_scope)

    def observe(self, *, case_id: str, ref: str, object: str, effect: Effect,
                source: Source = "TEST_OBSERVER",
                changed_objects: Sequence[str] | Set[str] | None = None) -> None:
        """For a complete write observation, supply the request target and all committed changes."""
        evidence = {}
        if changed_objects is not None:
            evidence["changed_objects"] = _object_ids(changed_objects, "changed_objects")
        self._record("observations", case_id=case_id, ref=ref, object=object, effect=effect,
                     source=source, **evidence)

    def export(self, path: Path) -> Path:
        """Validate the whole bundle before replacing the destination file."""
        destination = Path(path)
        data = {"schema_version": 2, "run_id": self._run_id}
        data.update({name: [rows[key] for key in sorted(rows)] for name, rows in self._rows.items()})
        validate_bundle(data)
        write_json(destination, data)
        self._closed = True
        return destination
