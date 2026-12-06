"""Run the SQLite demonstration and render its evidence."""

from collections import Counter
from pathlib import Path

from .bundle import load_bundle, validate_bundle
from .check import check_exit, evaluate
from .compare import compare, compare_exit
from .reports import write_diff, write_experiment, write_json, write_report, write_verification
from .sqlite_demo import build_multi_document_run, build_sqlite_runs, commit_rollback_experiment
from .verify import load_plan, verify


def _run_experiment(out: Path):
    experiment = {}
    for label, result in commit_rollback_experiment().items():
        destination = out / label
        write_json(destination / "bundle.json", result["bundle"])
        full_report = evaluate(validate_bundle(result["bundle"]))
        write_report(destination, full_report)
        without_observations = {**result["bundle"], "observations": []}
        ablated = evaluate(validate_bundle(without_observations))
        write_report(destination / "without-observer", ablated)
        evidence = full_report["cases"][0]
        experiment[label] = {
            **{key: value for key, value in result.items() if key != "bundle"},
            "security": evidence["verdict"],
            "behavior": evidence["behavior"],
            "decision": evidence["decision_outcome"],
            "observation_ref": evidence["observation_ref"],
            "without_observer_security": ablated["cases"][0]["verdict"],
            "without_observer_behavior": ablated["cases"][0]["behavior"],
        }
    write_experiment(out, experiment)
    for name, row in experiment.items():
        print(f"{name}: {row['decision']} / {row['app_result']}, revision "
              f"{row['revision_before']} -> {row['revision_after']}, "
              f"{row['security']} / {row['behavior']} "
              f"(without observer: {row['without_observer_security']} / {row['without_observer_behavior']})")
    commit, rollback = experiment["commit"], experiment["rollback"]
    return (
        commit["app_result"] == rollback["app_result"] == "saved"
        and commit["decision"] == rollback["decision"] == "ALLOW"
        and (commit["revision_before"], commit["revision_after"], commit["behavior"]) == (0, 1, "MATCH")
        and (rollback["revision_before"], rollback["revision_after"], rollback["behavior"]) == (0, 0, "MISMATCH")
        and all(row["without_observer_behavior"] == "UNKNOWN" for row in experiment.values())
    )


def _run_multi_document(out: Path, plan_path: Path) -> bool:
    plan = load_plan(plan_path)
    before_path = out / "before.json"
    write_json(before_path, build_multi_document_run("before", before_fix=True))
    before = load_bundle(before_path)
    statuses = []
    for name, directory in (("after", "verify"), ("extra", "verify-extra")):
        path = out / f"{name}.json"
        write_json(path, build_multi_document_run(name, extra_write=(name == "extra")))
        report = verify(plan, before, load_bundle(path))
        write_verification(out / directory, report)
        print(f"multi-document/{name}: {report['status']}")
        print(out / directory / "verification.html")
        statuses.append(report["status"])
    return statuses == ["VERIFIED", "BLOCKED"]


def run_sqlite_demo(out: Path) -> int:
    plan_path = Path(__file__).resolve().parent.parent / "examples" / "plans" / "project-edit.json"
    plan = load_plan(plan_path)
    bundles, reports = {}, {}
    for name, data in build_sqlite_runs().items():
        path = out / f"{name}.json"
        if path.resolve() == plan_path.resolve():
            raise ValueError("demo output would replace the reviewed plan")
        write_json(path, data)
        bundles[name] = load_bundle(path)
        reports[name] = evaluate(bundles[name])
        write_report(out / name, reports[name])

    outcomes = []
    comparisons = (
        ("before", "after", "diff", "verify", 0, "VERIFIED", 3,
         {"RESOLVED": 1, "STABLE_PASS": 2}, {"RECOVERED": 1, "STABLE_MATCH": 2}),
        ("before", "deny-all", "diff-deny-all", "verify-deny-all", 1, "BLOCKED", 3,
         {"RESOLVED": 1, "STABLE_PASS": 2}, {"RECOVERED": 1, "REGRESSION": 2}),
        ("before", "observer-missing", "diff-observer-missing", "verify-observer-missing", 3, "INSUFFICIENT", 2,
         {"NOT_COMPARABLE": 1, "STABLE_PASS": 2}, {"NOT_COMPARABLE": 1, "STABLE_MATCH": 2}),
        ("case-missing-before", "case-missing-after", "diff-case-missing", "verify-case-missing", 0, "INSUFFICIENT", 2,
         {"RESOLVED": 1, "STABLE_PASS": 1}, {"RECOVERED": 1, "STABLE_MATCH": 1}),
    )
    for before, after, diff_dir, verify_dir, code, status, evidenced, security, behavior in comparisons:
        diff = compare(bundles[before], bundles[after])
        verification = verify(plan, bundles[before], bundles[after])
        write_diff(out / diff_dir, diff)
        write_verification(out / verify_dir, verification)
        coverage = verification["coverage"]["after"]
        print(f"{after}: {verification['status']}; "
              f"declared {coverage['declared']}/{coverage['planned']}, evidenced {coverage['evidenced']}/{coverage['planned']}")
        print(out / verify_dir / "verification.html")
        outcomes.append(
            check_exit(reports[after]) == compare_exit(diff) == code
            and verification["status"] == status
            and coverage["evidenced"] == evidenced
            and Counter(row["classification"] for row in diff["cases"]) == security
            and Counter(row["behavior_change"] for row in diff["cases"]) == behavior
        )
    outcomes.append(_run_experiment(out / "commit-rollback"))
    outcomes.append(_run_multi_document(out / "multi-document", plan_path.with_name("multi-document-edit.json")))
    success = all(outcomes)
    if not success:
        print("SQLite demo did not match expected results.")
    return 0 if success else 1
