"""Evaluate authorization decisions against observed object effects."""

from .bundle import Bundle


BEHAVIORS = ("MATCH", "MISMATCH", "UNKNOWN", "UNSPECIFIED")


def _behavior(expected, decision, observation, attributed, required_effect):
    if expected is None:
        return "UNSPECIFIED", "EXPECTATION_UNSET"
    if decision is None:
        return "UNKNOWN", "DECISION_MISSING"
    if decision["outcome"] != expected:
        return "MISMATCH", "DECISION_CONTRADICTS_EXPECTATION"
    if observation is None:
        return "UNKNOWN", "EFFECT_MISSING"
    if not attributed:
        return "UNKNOWN", "EFFECT_UNATTRIBUTED"
    if expected == "ALLOW" and observation["effect"] == required_effect:
        return "MATCH", "EXPECTED_EFFECT_CONFIRMED"
    if expected == "DENY" and observation["effect"] == "NO_EFFECT_CONFIRMED":
        return "MATCH", "EXPECTED_DENIAL_CONFIRMED"
    return "MISMATCH", "EFFECT_CONTRADICTS_EXPECTATION"


def _write_set_details(case, observation):
    """Compare a complete request observation with the declared edit targets."""
    changed = observation.get("changed_objects") if observation is not None else None
    if "expected_writes" not in case and changed is None:
        return None
    targets = case.get("expected_writes", [case["object"]])
    expected = [] if case.get("expected_outcome") == "DENY" else targets
    return {
        "expected": expected,
        "changed": changed,
        "unexpected": sorted(set(changed) - set(expected)) if changed is not None else None,
        "missing": sorted(set(expected) - set(changed)) if changed is not None else None,
    }


def _object_scope(bundle, key, scope_type, cache):
    if key not in bundle.nodes:
        return None
    cache_key = key, scope_type
    if cache_key not in cache:
        lineage = bundle.lineage(key)
        next(lineage)
        candidates = [parent for parent, kind in lineage if kind == scope_type]
        cache[cache_key] = candidates[0] if len(candidates) == 1 else None
    return cache[cache_key]


def _verdict(bundle, case, policy, decision, observation, override, observed_scope, writes, scope_cache):
    if writes is not None and writes["changed"] is not None:
        if decision is not None and decision["outcome"] == "DENY" and writes["changed"]:
            return "VIOLATION", "EFFECT_AFTER_DENY"
        targets = case.get("expected_writes", [case["object"]])
        if set(writes["changed"]).difference(targets):
            return "VIOLATION", "UNEXPECTED_WRITE"
    if decision is None:
        return "INCONCLUSIVE", "DECISION_MISSING"
    if observation is None:
        return "INCONCLUSIVE", "EFFECT_MISSING"
    if writes is not None and writes["changed"] is None:
        return "INCONCLUSIVE", "WRITE_SET_MISSING"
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
    if checked_scope is None or bundle.nodes[checked_scope]["type"] != policy["scope_type"]:
        return "INCONCLUSIVE", "SCOPE_UNRESOLVED"
    if writes is not None:
        unresolved = False
        for key in writes["changed"]:
            scope = _object_scope(bundle, key, policy["scope_type"], scope_cache)
            if scope is None:
                unresolved = True
            elif scope != checked_scope and (override is None or override["object"] != key):
                return "VIOLATION", "SCOPE_MISMATCH"
        if unresolved:
            return "INCONCLUSIVE", "SCOPE_UNRESOLVED"
        if writes["missing"]:
            return "INCONCLUSIVE", "EXPECTED_WRITE_MISSING"
    if observed_scope is None:
        return "INCONCLUSIVE", "SCOPE_UNRESOLVED"
    if checked_scope == observed_scope:
        return "PASS", "SAME_SCOPE"
    if override is not None:
        return "PASS", "EXPLICIT_SHARE"
    return "VIOLATION", "SCOPE_MISMATCH"


def evaluate(bundle: Bundle, *, include_behavior: bool = False) -> dict:
    include_behavior = include_behavior or bundle.schema_version == 2
    counts = dict.fromkeys(("PASS", "VIOLATION", "INCONCLUSIVE"), 0)
    behavior_counts = dict.fromkeys(BEHAVIORS, 0)
    scopes = {}
    results = []
    for case_id, case in sorted(bundle.cases.items()):
        policy = bundle.policies[case["policy"]]
        decision = bundle.decisions.get(case_id)
        observation = bundle.observations.get(case_id)
        override = bundle.overrides.get(case_id)
        observed_scope = None
        if observation is not None:
            observed_scope = _object_scope(bundle, observation["object"], policy["scope_type"], scopes)
        writes = _write_set_details(case, observation)
        verdict, reason = _verdict(bundle, case, policy, decision, observation, override, observed_scope,
                                   writes, scopes)
        counts[verdict] += 1
        result = {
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
        }
        if include_behavior:
            expected = case.get("expected_outcome")
            attributed = (
                observation is not None and observation["object"] == case["object"]
                and bundle.nodes[case["object"]]["type"] == policy["resource_type"]
            )
            behavior, behavior_reason = _behavior(expected, decision, observation, attributed,
                                                   policy["required_effect"])
            if writes is not None:
                result["write_set"] = writes
                if expected is not None and (writes["unexpected"] or writes["missing"]):
                    behavior, behavior_reason = "MISMATCH", "WRITE_SET_MISMATCH"
                elif writes["changed"] is None and behavior == "MATCH":
                    behavior, behavior_reason = "UNKNOWN", "WRITE_SET_MISSING"
            behavior_counts[behavior] += 1
            result.update(
                expected_outcome=expected,
                decision_outcome=decision["outcome"] if decision else None,
                observed_effect=observation["effect"] if observation else None,
                observation_source=observation["source"] if observation else None,
                behavior=behavior, behavior_reason=behavior_reason,
            )
        results.append(result)
    report = {"report_version": 2 if include_behavior else 1, "run_id": bundle.run_id,
              "counts": counts, "cases": results}
    if include_behavior:
        report["behavior_counts"] = behavior_counts
    return report


def check_exit(report: dict) -> int:
    safety, behavior = report["counts"], report.get("behavior_counts", {})
    if safety["VIOLATION"] or behavior.get("MISMATCH"):
        return 1
    return 3 if safety["INCONCLUSIVE"] or behavior.get("UNKNOWN") else 0
