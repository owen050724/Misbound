"""Compare verdicts only where two runs exercised the same policy and case."""

from .bundle import Bundle
from .check import evaluate


def case_contract(bundle, case_id):
    case = bundle.cases[case_id]
    override = bundle.overrides.get(case_id, {})
    return {
        "case": {key: value for key, value in case.items() if key != "expected_outcome"},
        "policy": bundle.policies[case["policy"]],
        "context_lineage": tuple(bundle.lineage(case["context_scope"])),
        "object_lineage": tuple(bundle.lineage(case["object"])),
        "write_lineages": {key: tuple(bundle.lineage(key)) for key in case.get("expected_writes", ())},
        "override": {key: value for key, value in override.items() if key != "ref"},
    }


_SECURITY = {
    ("VIOLATION", "PASS"): "RESOLVED",
    ("PASS", "VIOLATION"): "NEW",
    ("VIOLATION", "VIOLATION"): "PERSISTING",
    ("PASS", "PASS"): "STABLE_PASS",
}
_BEHAVIOR = {
    ("MATCH", "MISMATCH"): "REGRESSION",
    ("MISMATCH", "MATCH"): "RECOVERED",
    ("MISMATCH", "MISMATCH"): "PERSISTING_MISMATCH",
    ("MATCH", "MATCH"): "STABLE_MATCH",
}


def _behavior_reason(before, after, contract_reason, transition):
    if before is None or after is None:
        return contract_reason
    old_expected, new_expected = before["expected_outcome"], after["expected_outcome"]
    if old_expected is None and new_expected is None:
        return "EXPECTATIONS_UNSET"
    if contract_reason != "COMPARABLE":
        return contract_reason
    if old_expected != new_expected:
        return "EXPECTATION_CHANGED"
    return "COMPARABLE" if transition else "EVIDENCE_INCOMPLETE"


def compare(before: Bundle, after: Bundle, *, include_behavior: bool = False) -> dict:
    detailed = include_behavior or max(before.schema_version, after.schema_version) == 2
    before_report = evaluate(before, include_behavior=detailed)
    after_report = evaluate(after, include_behavior=detailed)
    old_rows = {row["id"]: row for row in before_report["cases"]}
    new_rows = {row["id"]: row for row in after_report["cases"]}
    cases = []
    for case_id in sorted(old_rows.keys() | new_rows.keys()):
        old, new = old_rows.get(case_id), new_rows.get(case_id)
        old_verdict = old["verdict"] if old else None
        new_verdict = new["verdict"] if new else None
        if old is None:
            contract_reason = "CASE_ADDED"
        elif new is None:
            contract_reason = "CASE_REMOVED"
        elif case_contract(before, case_id) != case_contract(after, case_id):
            contract_reason = "CONTRACT_CHANGED"
        else:
            contract_reason = "COMPARABLE"
        security_transition = _SECURITY.get((old_verdict, new_verdict))
        security_reason = contract_reason
        if security_reason == "COMPARABLE" and security_transition is None:
            security_reason = "EVIDENCE_INCOMPLETE"
        row = {
            "id": case_id,
            "classification": security_transition if security_reason == "COMPARABLE" else "NOT_COMPARABLE",
            "before_verdict": old_verdict,
            "after_verdict": new_verdict,
        }
        if detailed:
            transition = _BEHAVIOR.get((old["behavior"], new["behavior"])) if old and new else None
            behavior_reason = _behavior_reason(old, new, contract_reason, transition)
            behavior_change = {
                "COMPARABLE": transition, "EXPECTATIONS_UNSET": "NOT_TRACKED",
            }.get(behavior_reason, "NOT_COMPARABLE")
            row.update(behavior_change=behavior_change, security_compare_reason=security_reason,
                       behavior_compare_reason=behavior_reason, before=old, after=new)
        cases.append(row)
    diff = {"diff_version": 2 if detailed else 1, "before_run": before.run_id,
            "after_run": after.run_id, "cases": cases}
    if detailed:
        diff.update(current_counts=after_report["counts"], current_behavior_counts=after_report["behavior_counts"])
    return diff


def compare_exit(diff: dict) -> int:
    security = {case["classification"] for case in diff["cases"]}
    behavior = {case.get("behavior_change") for case in diff["cases"]}
    if security & {"NEW", "PERSISTING"} or behavior & {"REGRESSION", "PERSISTING_MISMATCH"}:
        return 1
    return 3 if "NOT_COMPARABLE" in security | behavior else 0
