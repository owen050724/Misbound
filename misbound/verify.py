"""Verify a reviewed plan against two recorded runs."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from .bundle import Bundle, _check_object, _identifier, parse_json, validate_bundle
from .compare import case_contract, compare


@dataclass(frozen=True)
class ReviewedPlan:
    id: str
    contract: Bundle
    focus_id: str
    controls: dict[str, str]
    sha256: str
    focus_before_reason: str = "SCOPE_MISMATCH"


def _require_fields(value, fields, path):
    _check_object(value, path, fields, fields)


def _plan_contract(value, run_id):
    _require_fields(value, ("policies", "nodes", "cases", "overrides"), "$.contract")
    raw_overrides = value["overrides"]
    if not isinstance(raw_overrides, list):
        raise ValueError("$.contract.overrides: expected an array")
    overrides = []
    for index, row in enumerate(raw_overrides):
        _require_fields(row, ("case_id", "policy", "actor", "object"), f"$.contract.overrides[{index}]")
        overrides.append({**row, "ref": f"plan-ref.{index}"})
    return validate_bundle({
        **value, "overrides": overrides, "schema_version": 2, "run_id": run_id,
        "decisions": [], "observations": [],
    })


def _plan_case(contract, case_id, expected, path):
    _identifier(case_id, path)
    case = contract.cases.get(case_id)
    if case is None:
        raise ValueError(f"{path}: unknown case {case_id!r}")
    if case.get("expected_outcome") != expected:
        raise ValueError(f"{path}: case must declare expected_outcome={expected}")
    return case


def load_plan(path: Path) -> ReviewedPlan:
    """Read a reviewed plan and remember the digest of the original bytes."""
    raw = Path(path).read_bytes()
    data = parse_json(raw)
    _require_fields(data, ("plan_version", "id", "contract", "focus", "controls"), "$")
    if type(data["plan_version"]) is not int or data["plan_version"] != 1:
        raise ValueError("$.plan_version: expected integer version 1")
    _identifier(data["id"], "$.id")
    contract = _plan_contract(data["contract"], data["id"])

    focus = data["focus"]
    _require_fields(focus, ("case_id", "before_reason", "after_reason"), "$.focus")
    focus_id = focus["case_id"]
    focus_case = _plan_case(contract, focus_id, "DENY", "$.focus.case_id")
    if contract.policies[focus_case["policy"]]["required_effect"] != "WRITE_COMMITTED":
        raise ValueError("$.focus.case_id: expected a write policy")
    before_reason = focus["before_reason"]
    if before_reason not in ("SCOPE_MISMATCH", "SAME_SCOPE"):
        raise ValueError("$.focus.before_reason: expected SCOPE_MISMATCH or SAME_SCOPE")
    if focus["after_reason"] != "DENIED_NO_EFFECT":
        raise ValueError("$.focus.after_reason: expected DENIED_NO_EFFECT")

    if not isinstance(data["controls"], list) or not data["controls"]:
        raise ValueError("$.controls: expected at least one control")
    controls = {}
    for index, row in enumerate(data["controls"]):
        key = f"$.controls[{index}]"
        _require_fields(row, ("case_id", "pass_reason"), key)
        identifier = row["case_id"]
        _plan_case(contract, identifier, "ALLOW", f"{key}.case_id")
        if identifier == focus_id or identifier in controls:
            raise ValueError(f"{key}.case_id: duplicate role for {identifier!r}")
        reason = row["pass_reason"]
        if reason not in ("SAME_SCOPE", "EXPLICIT_SHARE"):
            raise ValueError(f"{key}.pass_reason: expected SAME_SCOPE or EXPLICIT_SHARE")
        controls[identifier] = reason
    if {focus_id, *controls} != contract.cases.keys():
        raise ValueError("$.contract.cases: every case must be assigned exactly one role")
    return ReviewedPlan(data["id"], contract, focus_id, controls, sha256(raw).hexdigest(),
                        focus_before_reason=before_reason)


def _reason(code, phase, field):
    return {"code": code, "phase": phase, "field": field}


def _contract_changes(expected, actual, case_id):
    left, right = case_contract(expected, case_id), case_contract(actual, case_id)
    fields = [
        field for field in ("actor", "object", "policy", "context_scope")
        if expected.cases[case_id][field] != actual.cases[case_id][field]
    ]
    if expected.cases[case_id]["expected_outcome"] != actual.cases[case_id].get("expected_outcome"):
        fields.append("expected_outcome")
    fields.extend(
        field for field in ("policy", "context_lineage", "object_lineage", "override")
        if left[field] != right[field] and field not in fields
    )
    return fields


def _inspect(plan, bundle, case_id, report, phase):
    if report is None:
        return False, [_reason("CASE_MISSING", phase, "cases")]
    changes = _contract_changes(plan.contract, bundle, case_id)
    if changes:
        return False, [_reason("PLAN_DRIFT", phase, field) for field in changes]

    reasons = []
    case = bundle.cases[case_id]
    observation = bundle.observations.get(case_id)
    if case_id not in bundle.decisions:
        reasons.append(_reason("EVIDENCE_MISSING", phase, "decision"))
    if observation is None:
        reasons.append(_reason("EVIDENCE_MISSING", phase, "observation"))
    elif (observation["object"] != case["object"]
          or bundle.nodes[case["object"]]["type"] != bundle.policies[case["policy"]]["resource_type"]):
        reasons.append(_reason("EVIDENCE_MISSING", phase, "observation.object"))
    return not reasons, reasons


def _assertions(row, phase, baseline_reason, pass_reason, evidenced):
    """Explain required outcomes after a case has been matched to its plan."""
    if phase == "before" and baseline_reason is not None:
        # Both accepted reasons require an allowed, committed write to the observed object.
        # The application may have checked its correct scope and still violated the planned denial.
        if evidenced and (row["reason"], row["behavior"]) != (baseline_reason, "MISMATCH"):
            return [_reason("BASELINE_NOT_ESTABLISHED", phase, "reason")]
        return []

    reasons = []
    if row["behavior"] == "MISMATCH":
        reasons.append(_reason("BEHAVIOR_MISMATCH", phase, "behavior"))
    if row["verdict"] == "VIOLATION":
        reasons.append(_reason("SECURITY_VIOLATION", phase, "verdict"))
    if evidenced and row["verdict"] == "PASS" and row["reason"] != pass_reason:
        reasons.append(_reason("REQUIRED_REASON_MISMATCH", phase, "reason"))
    if evidenced and (row["behavior"] == "UNKNOWN" or row["verdict"] == "INCONCLUSIVE"):
        field = "verdict" if row["verdict"] == "INCONCLUSIVE" else "behavior"
        reasons.append(_reason("EVIDENCE_MISSING", phase, field))
    return reasons


def verify(plan: ReviewedPlan, before: Bundle, after: Bundle) -> dict:
    """Recompute evidence and evaluate a specific repair and its controls."""
    if before.schema_version != 2 or after.schema_version != 2:
        raise ValueError("verify requires version 2 evidence bundles for before and after")
    diff = compare(before, after)
    rows = {row["id"]: row for row in diff["cases"]}
    planned = plan.contract.cases
    phases = {"before": before, "after": after}
    evidence = dict.fromkeys(phases, 0)
    cases, blockers = [], []
    definite = {"BEHAVIOR_MISMATCH", "SECURITY_VIOLATION", "REQUIRED_REASON_MISMATCH"}
    for case_id in sorted(planned):
        focus = case_id == plan.focus_id
        baseline_reason = plan.focus_before_reason if focus else None
        pass_reason = "DENIED_NO_EFFECT" if focus else plan.controls[case_id]
        stage_rows = {phase: rows.get(case_id, {}).get(phase) for phase in phases}
        case_reasons = []
        for phase, bundle in phases.items():
            report = stage_rows[phase]
            observed, reasons = _inspect(plan, bundle, case_id, report, phase)
            evidence[phase] += observed
            case_reasons.extend(reasons)
            if report is not None and not any(reason["code"] == "PLAN_DRIFT" for reason in reasons):
                case_reasons.extend(_assertions(report, phase, baseline_reason, pass_reason, observed))
        contradicted = any(r["phase"] == "after" and r["code"] in definite for r in case_reasons)
        cases.append({
            "id": case_id,
            "role": "FOCUS" if focus else "CONTROL",
            "status": "CONTRADICTED" if contradicted else "INSUFFICIENT" if case_reasons else "SATISFIED",
            "reasons": case_reasons,
            **stage_rows,
        })

    for case_id, row in sorted(rows.items()):
        report = row["after"]
        if report is None:
            continue
        if report["verdict"] == "VIOLATION":
            blockers.append({"id": case_id, "code": "SECURITY_VIOLATION", "field": "verdict"})
        if report["behavior"] == "MISMATCH":
            blockers.append({"id": case_id, "code": "BEHAVIOR_MISMATCH", "field": "behavior"})
    current_counts = diff["current_counts"]
    behavior_counts = diff["current_behavior_counts"]
    if blockers or any(case["status"] == "CONTRADICTED" for case in cases):
        status, code = "BLOCKED", 1
    elif current_counts["INCONCLUSIVE"] or behavior_counts["UNKNOWN"] or any(
        case["status"] == "INSUFFICIENT" for case in cases
    ):
        status, code = "INSUFFICIENT", 3
    else:
        status, code = "VERIFIED", 0

    return {
        "verification_version": 1,
        "plan_id": plan.id,
        "input_sha256": {"plan": plan.sha256, "before": before.sha256, "after": after.sha256},
        "status": status,
        "exit_code": code,
        "coverage": {
            phase: {"planned": len(planned), "declared": len(planned.keys() & bundle.cases.keys()),
                    "evidenced": evidence[phase]}
            for phase, bundle in phases.items()
        },
        "cases": cases,
        "extra_case_ids": {phase: sorted(bundle.cases.keys() - planned.keys()) for phase, bundle in phases.items()},
        "current_counts": current_counts,
        "current_behavior_counts": behavior_counts,
        "current_blockers": blockers,
    }
