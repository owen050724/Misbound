"""Compare verdicts only where two runs exercised the same policy and case."""

from .bundle import Bundle
from .check import evaluate


def _contract(bundle, case_id):
    case = bundle.cases[case_id]
    override = bundle.overrides.get(case_id, {})
    return (
        case,
        bundle.policies[case["policy"]],
        tuple(bundle.lineage(case["context_scope"])),
        tuple(bundle.lineage(case["object"])),
        {key: value for key, value in override.items() if key != "ref"},
    )


_TRANSITIONS = {
    ("VIOLATION", "PASS"): "RESOLVED",
    ("PASS", "VIOLATION"): "NEW",
    ("VIOLATION", "VIOLATION"): "PERSISTING",
    ("PASS", "PASS"): "STABLE_PASS",
}


def compare(before: Bundle, after: Bundle) -> dict:
    before_verdicts = {row["id"]: row["verdict"] for row in evaluate(before)["cases"]}
    after_verdicts = {row["id"]: row["verdict"] for row in evaluate(after)["cases"]}
    cases = []
    for case_id in sorted(before_verdicts.keys() | after_verdicts.keys()):
        previous, current = before_verdicts.get(case_id), after_verdicts.get(case_id)
        classification = _TRANSITIONS.get((previous, current), "NOT_COMPARABLE")
        if classification != "NOT_COMPARABLE" and _contract(before, case_id) != _contract(after, case_id):
            classification = "NOT_COMPARABLE"
        cases.append({
            "id": case_id,
            "classification": classification,
            "before_verdict": previous,
            "after_verdict": current,
        })
    return {
        "diff_version": 1, "before_run": before.run_id, "after_run": after.run_id, "cases": cases,
    }
