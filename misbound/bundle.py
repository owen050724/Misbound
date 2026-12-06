"""Load and validate version 1 and version 2 evidence."""

import json
import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Any


EFFECTS = ("WRITE_COMMITTED", "READ_RETURNED")
ID_PATTERN = re.compile(r"[a-z][a-z0-9._-]{0,95}")


@dataclass(frozen=True)
class Bundle:
    run_id: str
    policies: dict
    nodes: dict
    cases: dict
    decisions: dict
    observations: dict
    overrides: dict
    schema_version: int = 1
    sha256: str | None = None

    def lineage(self, key):
        """Yield the node and its ancestors, nearest first."""
        while key is not None:
            node = self.nodes[key]
            yield key, node["type"]
            key = node["parent"]


# Identifiers are the default. None allows an identifier or JSON null.
FIELDS = {
    "policies": {
        "id": str, "action": str, "scope_type": str, "resource_type": str,
        "required_effect": EFFECTS,
    },
    "nodes": {"key": str, "type": str, "parent": None},
    "cases": {"id": str, "policy": str, "actor": str, "context_scope": str, "object": str},
    "decisions": {
        "case_id": str, "ref": str, "outcome": ("ALLOW", "DENY"), "checked_scope": None,
    },
    "observations": {
        "case_id": str, "ref": str, "object": str,
        "effect": (*EFFECTS, "NO_EFFECT_CONFIRMED"),
        "source": ("DOMAIN_AUDIT", "TEST_OBSERVER"),
    },
    "overrides": {"case_id": str, "policy": str, "actor": str, "object": str, "ref": str},
}
INDEX_FIELDS = {
    "policies": "id", "nodes": "key", "cases": "id", "decisions": "case_id",
    "observations": "case_id", "overrides": "case_id",
}


class _Pairs(list):
    """Retain JSON object pairs until duplicate keys can be located."""


def _decode(value, path="$"):
    if isinstance(value, _Pairs):
        result = {}
        for key, item in value:
            child = f"{path}.{key}"
            if key in result:
                raise ValueError(f"{child}: duplicate JSON member")
            result[key] = _decode(item, child)
        return result
    if isinstance(value, list):
        return [_decode(item, f"{path}[{i}]") for i, item in enumerate(value)]
    return value


def _reject_constant(value):
    raise ValueError(f"$: invalid JSON constant {value}")


def _check_object(value, path, required, allowed):
    if not isinstance(value, dict):
        raise ValueError(f"{path}: expected an object")
    missing = sorted(set(required) - value.keys())
    extra = sorted(value.keys() - set(allowed))
    if missing:
        raise ValueError(f"{path}.{missing[0]}: required field is missing")
    if extra:
        raise ValueError(f"{path}.{extra[0]}: unknown field")


def _identifier(value, path):
    if not isinstance(value, str) or ID_PATTERN.fullmatch(value) is None:
        raise ValueError(f"{path}: expected an identifier matching {ID_PATTERN.pattern}")


def _load_rows(data):
    rows, locations, refs = {}, {}, set()
    for name in FIELDS:
        items = data[name]
        if not isinstance(items, list):
            raise ValueError(f"$.{name}: expected an array")
        if name in ("policies", "nodes", "cases") and not items:
            raise ValueError(f"$.{name}: expected at least one row")
        rows[name], locations[name] = {}, {}
        for index, item in enumerate(items):
            path = f"$.{name}[{index}]"
            item = _validate_row(name, item, path, data["schema_version"])
            index_field = INDEX_FIELDS[name]
            key = item[index_field]
            if key in rows[name]:
                raise ValueError(f"{path}.{index_field}: duplicate {key!r}")
            if "ref" in item:
                ref = item["ref"]
                if ref in refs:
                    raise ValueError(f"{path}.ref: duplicate {ref!r}")
                refs.add(ref)
            if name == "policies":
                item = {"required_effect": "WRITE_COMMITTED", **item}
            rows[name][key], locations[name][key] = item, path
    return rows, locations


def _validate_row(name, item, path, version):
    """Validate a row and copy its set-valued fields into canonical order."""
    fields = FIELDS[name]
    if name == "cases" and version == 2:
        fields = {**fields, "expected_outcome": ("ALLOW", "DENY"), "expected_writes": list}
    elif name == "observations" and version == 2:
        fields = {**fields, "changed_objects": list}
    required = fields.keys() - {"required_effect", "expected_outcome", "expected_writes", "changed_objects"}
    _check_object(item, path, required, fields)
    for field, value in item.items():
        rule = fields[field]
        field_path = f"{path}.{field}"
        if rule is list:
            if not isinstance(value, list):
                raise ValueError(f"{field_path}: expected an array of object IDs")
            for index, key in enumerate(value):
                _identifier(key, f"{field_path}[{index}]")
            if len(value) != len(set(value)):
                raise ValueError(f"{field_path}: duplicate object ID")
            item = {**item, field: sorted(value)}
        elif isinstance(rule, tuple):
            if value not in rule:
                raise ValueError(f"{field_path}: expected one of {', '.join(rule)}")
        elif rule is str or value is not None:
            _identifier(value, field_path)
    if "expected_writes" in item and item["object"] not in item["expected_writes"]:
        raise ValueError(f"{path}.expected_writes: must include the case object")
    if "changed_objects" in item:
        effect = "WRITE_COMMITTED" if item["changed_objects"] else "NO_EFFECT_CONFIRMED"
        if item["effect"] != effect:
            raise ValueError(f"{path}.effect: changed_objects requires {effect}")
    return item


def _check_write_observation(row, case, policy, path):
    if row["object"] != case["object"]:
        raise ValueError(f"{path}.object: expected the request's case object")
    if policy["required_effect"] != "WRITE_COMMITTED":
        raise ValueError(f"{path}.changed_objects: requires a write policy")


def _check_references(bundle, locations):
    def require(value, table, path):
        if value not in table:
            raise ValueError(f"{path}: unknown reference {value!r}")

    for key, node in bundle.nodes.items():
        if node["parent"] is not None:
            require(node["parent"], bundle.nodes, f"{locations['nodes'][key]}.parent")
    finished = set()
    for key in bundle.nodes:
        parents = set()
        while key is not None and key not in finished:
            if key in parents:
                raise ValueError(f"{locations['nodes'][key]}.parent: parent cycle at {key!r}")
            parents.add(key)
            key = bundle.nodes[key]["parent"]
        finished.update(parents)

    for key, case in bundle.cases.items():
        path = locations["cases"][key]
        require(case["policy"], bundle.policies, f"{path}.policy")
        require(case["object"], bundle.nodes, f"{path}.object")
        require(case["context_scope"], bundle.nodes, f"{path}.context_scope")
        policy = bundle.policies[case["policy"]]
        if bundle.nodes[case["context_scope"]]["type"] != policy["scope_type"]:
            raise ValueError(f"{path}.context_scope: node type differs from policy scope_type")
        if "expected_writes" in case:
            if policy["required_effect"] != "WRITE_COMMITTED":
                raise ValueError(f"{path}.expected_writes: requires a write policy")
            for object_id in case["expected_writes"]:
                require(object_id, bundle.nodes, f"{path}.expected_writes")
                if bundle.nodes[object_id]["type"] != policy["resource_type"]:
                    raise ValueError(f"{path}.expected_writes: {object_id!r} differs from policy resource_type")
    for name in ("decisions", "observations", "overrides"):
        for case_id, row in getattr(bundle, name).items():
            path = locations[name][case_id]
            require(case_id, bundle.cases, f"{path}.case_id")
            if name == "decisions" and row["checked_scope"] is not None:
                require(row["checked_scope"], bundle.nodes, f"{path}.checked_scope")
            if name == "observations":
                require(row["object"], bundle.nodes, f"{path}.object")
                if "changed_objects" in row:
                    case = bundle.cases[case_id]
                    _check_write_observation(row, case, bundle.policies[case["policy"]], path)
            if name == "overrides":
                for field in ("policy", "actor", "object"):
                    if row[field] != bundle.cases[case_id][field]:
                        raise ValueError(f"{path}.{field}: override must match its case")


def parse_json(raw: bytes) -> Any:
    """Read UTF-8 JSON and reject duplicate members."""
    try:
        return _decode(json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_Pairs,
            parse_constant=_reject_constant,
        ))
    except RecursionError as error:
        raise ValueError("$: JSON nesting is too deep") from error


def validate_bundle(data: dict, *, digest: str | None = None) -> Bundle:
    """Apply structural and cross-reference checks to decoded evidence."""
    fields = ("schema_version", "run_id", *FIELDS)
    _check_object(data, "$", fields, fields)
    version = data["schema_version"]
    if type(version) is not int or version not in (1, 2):
        raise ValueError("$.schema_version: expected integer version 1 or 2")
    _identifier(data["run_id"], "$.run_id")
    rows, locations = _load_rows(data)
    bundle = Bundle(run_id=data["run_id"], schema_version=version, sha256=digest, **rows)
    _check_references(bundle, locations)
    return bundle


def load_bundle(path: Path) -> Bundle:
    """Read a bundle and retain the digest of the exact input bytes."""
    raw = Path(path).read_bytes()
    return validate_bundle(parse_json(raw), digest=sha256(raw).hexdigest())
