"""Load and validate the version 1 evidence format."""

import json
import re
from dataclasses import dataclass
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
    rows, locations = {}, {}
    refs = set()
    for name, fields in FIELDS.items():
        items = data[name]
        if not isinstance(items, list):
            raise ValueError(f"$.{name}: expected an array")
        if name in ("policies", "nodes", "cases") and not items:
            raise ValueError(f"$.{name}: expected at least one row")
        rows[name], locations[name] = {}, {}
        required = fields.keys() - {"required_effect"}
        for index, item in enumerate(items):
            path = f"$.{name}[{index}]"
            _check_object(item, path, required, fields)
            for field, value in item.items():
                rule = fields[field]
                field_path = f"{path}.{field}"
                if isinstance(rule, tuple):
                    if value not in rule:
                        raise ValueError(f"{field_path}: expected one of {', '.join(rule)}")
                elif rule is str or value is not None:
                    _identifier(value, field_path)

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
        if bundle.nodes[case["context_scope"]]["type"] != bundle.policies[case["policy"]]["scope_type"]:
            raise ValueError(f"{path}.context_scope: node type differs from policy scope_type")
    for name in ("decisions", "observations", "overrides"):
        for case_id, row in getattr(bundle, name).items():
            path = locations[name][case_id]
            require(case_id, bundle.cases, f"{path}.case_id")
            if name == "decisions" and row["checked_scope"] is not None:
                require(row["checked_scope"], bundle.nodes, f"{path}.checked_scope")
            if name == "observations":
                require(row["object"], bundle.nodes, f"{path}.object")
            if name == "overrides":
                for field in ("policy", "actor", "object"):
                    if row[field] != bundle.cases[case_id][field]:
                        raise ValueError(f"{path}.{field}: override must match its case")


def load_bundle(path: Path) -> Bundle:
    """Read UTF-8 JSON and apply structural and cross-reference checks."""
    try:
        data: Any = _decode(json.loads(
            Path(path).read_text(encoding="utf-8"),
            object_pairs_hook=_Pairs,
            parse_constant=_reject_constant,
        ))
    except RecursionError as error:
        raise ValueError("$: JSON nesting is too deep") from error
    fields = ("schema_version", "run_id", *FIELDS)
    _check_object(data, "$", fields, fields)
    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise ValueError("$.schema_version: expected integer version 1")
    _identifier(data["run_id"], "$.run_id")
    rows, locations = _load_rows(data)
    bundle = Bundle(run_id=data["run_id"], **rows)
    _check_references(bundle, locations)
    return bundle
