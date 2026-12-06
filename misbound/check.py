"""Evaluate authorization decisions against observed object effects."""

from .bundle import Bundle


def _verdict(bundle, case, policy, decision, observation, override, observed_scope):
    if decision is None:
        return "INCONCLUSIVE", "DECISION_MISSING"
    if observation is None:
        return "INCONCLUSIVE", "EFFECT_MISSING"
    if observation["object"] != case["object"]:
        return "INCONCLUSIVE", "OBJECT_MISMATCH"
    if bundle.nodes[case["object"]]["type"] != policy["resource_type"]:
        return "INCONCLUSIVE", "TYPE_MISMATCH"
    effect = observation["effect"]
    if decision["outcome"] == "DENY":
        if effect == "NO_EFFECT_CONFIRMED":
            return "PASS", "DENIED_NO_EFFECT"
        return "VIOLATION", "EFFECT_AFTER_DENY"
    if effect != policy["required_effect"]:
        return "INCONCLUSIVE", "EXPECTED_EFFECT_NOT_OBSERVED"
    checked_scope = decision["checked_scope"]
    if (observed_scope is None or checked_scope is None
            or bundle.nodes[checked_scope]["type"] != policy["scope_type"]):
        return "INCONCLUSIVE", "SCOPE_UNRESOLVED"
    if checked_scope == observed_scope:
        return "PASS", "SAME_SCOPE"
    if override is not None:
        return "PASS", "EXPLICIT_SHARE"
    return "VIOLATION", "SCOPE_MISMATCH"


def evaluate(bundle: Bundle) -> dict:
    counts = dict.fromkeys(("PASS", "VIOLATION", "INCONCLUSIVE"), 0)
    scopes = {}
    results = []
    for case_id, case in sorted(bundle.cases.items()):
        policy = bundle.policies[case["policy"]]
        decision = bundle.decisions.get(case_id)
        observation = bundle.observations.get(case_id)
        override = bundle.overrides.get(case_id)
        observed_scope = None
        if observation is not None:
            object_key, scope_type = observation["object"], policy["scope_type"]
            cache_key = (object_key, scope_type)
            if cache_key not in scopes:
                lineage = bundle.lineage(object_key)
                next(lineage)
                candidates = [key for key, kind in lineage if kind == scope_type]
                scopes[cache_key] = candidates[0] if len(candidates) == 1 else None
            observed_scope = scopes[cache_key]
        verdict, reason = _verdict(bundle, case, policy, decision, observation, override, observed_scope)
        counts[verdict] += 1
        results.append({
            "id": case_id,
            "policy": case["policy"],
            "action": policy["action"],
            "actor": case["actor"],
            "object": case["object"],
            "verdict": verdict,
            "reason": reason,
            "checked_scope": decision["checked_scope"] if decision else None,
            "observed_scope": observed_scope,
            "decision_ref": decision["ref"] if decision else None,
            "observation_ref": observation["ref"] if observation else None,
            "override_ref": override["ref"] if override else None,
        })
    return {"report_version": 1, "run_id": bundle.run_id, "counts": counts, "cases": results}
