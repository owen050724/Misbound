"""Accept a three-case django-wiki ACL change using Misbound and recorded DB observations."""

import argparse
from hashlib import sha256
from pathlib import Path

from misbound.bundle import load_bundle, parse_json
from misbound.compare import compare
from misbound.reports import write_json


# Reviewed independently of the two live ACL configurations.
DOCUMENTS = {
    "owner-edit": ("alpha/owner/", "editor", "ALLOW"),
    "outside-edit": ("beta/outside/", "publisher", "DENY"),
    "shared-edit": ("beta/shared/", "publisher", "ALLOW"),
}


def inventory_matches(raw, written):
    """Only the submitted article may gain one revision across the six seeded articles."""
    before, after = raw.get("inventory_before"), raw.get("inventory_after")
    if not isinstance(before, dict) or not isinstance(after, dict) or len(before) != 6:
        return False
    target = str(raw["article_id"])
    if target not in before or before.keys() != after.keys():
        return False
    for entry in before.values():
        if set(entry) != {"head", "count"} or any(type(n) is not int or n < 1 for n in entry.values()):
            return False
    if before[target]["head"] != raw["before"]["revision_id"] or after[target]["head"] != raw["after"]["revision_id"]:
        return False
    expected = before.copy()
    if written:
        expected[target] = {"head": raw["after"]["revision_id"], "count": before[target]["count"] + 1}
    return expected == after


def check_case(phase, case, raw, core, bundle):
    """Cross-check native article authorization and a revision read after the request."""
    path, owner, intended = DOCUMENTS[case]
    written = case != "outside-edit" or phase == "before"
    article = raw["article_id"]
    problems = []
    if (raw["path"], raw["actor"], raw["owner"]) != (path, "editor", owner) or core["actor"] != raw["actor"]:
        problems.append("unexpected article path, editor or owner")
    enabled = case == "shared-edit" or (case == "outside-edit" and phase == "before")
    group = None if case == "owner-edit" else "writers"
    if raw["group"] != group or raw["member_groups"] != ["writers"] or raw["group_write"] is not enabled:
        problems.append("group grant differs from the reviewed configuration")
    if any(raw[key] is not False for key in ("other_write", "actor_superuser", "actor_can_moderate")):
        problems.append("public or privileged write access differs from the reviewed configuration")
    lineage = list(bundle.lineage(core["object"]))
    space = path.split("/")[0]
    if lineage != [(f"revisions.{article}", "revisions"), (f"article.{article}", "article"),
                   (f"space.{space}", "space"), ("wiki", "site")]:
        problems.append("bundle hierarchy differs from the reviewed URL path")
    if core["action"] != "revision.write" or bundle.cases[case]["context_scope"] != f"article.{article}":
        problems.append("action or planned article differs")
    if core["policy"] != "save" or core["override_ref"] is not None or core["observation_source"] != "TEST_OBSERVER":
        problems.append("unexpected policy, share override or observation source")
    if not (type(article) is int and article > 0 and raw["guard_article_id"] == article
            and core["checked_scope"] == f"article.{article}"
            and core["observed_scope"] == f"article.{article}"
            and core["object"] == f"revisions.{article}"):
        problems.append("checked article or observed revision collection differs")
    old, new = raw["before"], raw["after"]
    if old["article_id"] != article or new["article_id"] != article:
        problems.append("snapshot belongs to a different article")
    if old["content"] != "initial text":
        problems.append("unexpected initial revision text")
    if written:
        if (new["revision"] != old["revision"] + 1 or new["revision_id"] == old["revision_id"]
                or new["content"] != "Something 2" or new["title"] != "wiki test"):
            problems.append("expected a new committed article revision")
    elif old != new:
        problems.append("denied edit changed stored revision state")
    if not inventory_matches(raw, written):
        problems.append("article inventory does not confirm the expected revision changes")
    decision = "ALLOW" if written else "DENY"
    effect = "WRITE_COMMITTED" if written else "NO_EFFECT_CONFIRMED"
    reason = "SAME_SCOPE" if written else "DENIED_NO_EFFECT"
    behavior = "MATCH" if decision == intended else "MISMATCH"
    if (raw["http_status"], raw["upstream_save_test"]) != (
            (302, "PASS") if written else (403, "NOT_APPLICABLE")):
        problems.append("native response or upstream positive-test result differs")
    if (raw["decision"], core["decision_outcome"], core["expected_outcome"]) != (
            decision, decision, intended):
        problems.append("native decision or intended outcome differs")
    if (core["verdict"], core["reason"], core["behavior"], core["observed_effect"]) != (
            "PASS", reason, behavior, effect):
        problems.append("Misbound verdict or observed effect differs")
    return problems


def assess(directory):
    phases, observations, digests = {}, {}, {}
    for phase in ("before", "after"):
        phases[phase] = load_bundle(directory / phase / "bundle.json")
        data = (directory / phase / "observation.json").read_bytes()
        observations[phase] = parse_json(data)
        digests[phase] = {"bundle": phases[phase].sha256, "observation": sha256(data).hexdigest()}
        if phases[phase].run_id != f"wiki-{phase}":
            raise ValueError(f"{phase}: bundle identifies another phase")
        if set(phases[phase].cases) != DOCUMENTS.keys() or set(observations[phase]) != DOCUMENTS.keys():
            raise ValueError(f"{phase}: both inputs must contain all three reviewed case IDs")
        if len({row["article_id"] for row in observations[phase].values()}) != len(DOCUMENTS):
            raise ValueError(f"{phase}: the three document paths must identify distinct articles")

    diff = compare(phases["before"], phases["after"], include_behavior=True)
    errors = []
    for row in diff["cases"]:
        case = row["id"]
        if observations["before"][case]["before"] != observations["after"][case]["before"]:
            errors.append(f"{case}: the two configurations started with different revisions")
        expected = "RECOVERED" if case == "outside-edit" else "STABLE_MATCH"
        if row["behavior_change"] != expected or row["classification"] != "STABLE_PASS":
            errors.append(f"{case}: unexpected Misbound transition")
        for phase in ("before", "after"):
            for problem in check_case(phase, case, observations[phase][case], row[phase], phases[phase]):
                errors.append(f"{phase}/{case}: {problem}")
    return {"accepted": not errors, "errors": errors, "input_sha256": digests, "comparison": diff}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Directory containing before/ and after/")
    directory = parser.parse_args().directory
    try:
        report = assess(directory)
    except (OSError, ValueError, KeyError, TypeError) as error:
        report = {"accepted": False, "errors": [str(error)]}
    write_json(directory / "policy-comparison.json", report)
    print("django-wiki reviewed ACL change:", "ACCEPTED" if report["accepted"] else "REJECTED")
    for row in report.get("comparison", {}).get("cases", []):
        print(f"{row['id']}: {row['before']['behavior']} -> {row['after']['behavior']} ({row['behavior_change']})")
    for error in report["errors"]:
        print(error)
    return 0 if report["accepted"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
