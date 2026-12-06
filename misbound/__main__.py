"""Run the evidence checker, comparison, or offline demo."""

import argparse
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

from .bundle import load_bundle
from .check import check_exit, evaluate
from .compare import compare, compare_exit
from .demo import build_demo_bundles
from .reports import write_diff, write_json, write_report, write_verification


def _protect_inputs(inputs, outputs):
    sources = {path.resolve() for path in inputs}
    for path in outputs:
        if path.resolve() in sources:
            raise ValueError(f"{path}: output would replace an input bundle")


def _check(args):
    report = evaluate(load_bundle(args.bundle))
    _protect_inputs([args.bundle], [args.out / "report.json", args.out / "report.html"])
    write_report(args.out, report)
    counts = report["counts"]
    print(f"{report['run_id']}: " + ", ".join(f"{key}={value}" for key, value in counts.items()))
    print(args.out / "report.json")
    print(args.out / "report.html")
    if "behavior_counts" in report:
        print("Behavior: " + ", ".join(f"{key}={value}" for key, value in report["behavior_counts"].items()))
    return check_exit(report)


def _compare(args):
    before, after = load_bundle(args.before), load_bundle(args.after)
    details = compare(before, after, include_behavior=True)
    legacy = before.schema_version == after.schema_version == 1
    diff = compare(before, after) if legacy else details
    path = args.out / "diff.json"
    _protect_inputs([args.before, args.after], [path, args.out / "diff.html"])
    write_diff(args.out, diff, details=details)
    types = ("RESOLVED", "NEW", "PERSISTING", "STABLE_PASS", "NOT_COMPARABLE")
    counts = Counter(case["classification"] for case in diff["cases"])
    print(f"{diff['before_run']} -> {diff['after_run']}: "
          + ", ".join(f"{kind}={counts[kind]}" for kind in types))
    print(path)
    if not legacy:
        behaviors = Counter(case["behavior_change"] for case in diff["cases"])
        print("Behavior: " + ", ".join(f"{key}={value}" for key, value in sorted(behaviors.items())))
    print(args.out / "diff.html")
    return compare_exit(diff)


def _demo(args):
    if args.engine == "sqlite":
        from .demo_run import run_sqlite_demo

        return run_sqlite_demo(args.out)
    before_data, after_data = build_demo_bundles()
    output = args.out
    before_path, after_path = output / "before.json", output / "after.json"
    write_json(before_path, before_data)
    write_json(after_path, after_data)
    before, after = load_bundle(before_path), load_bundle(after_path)
    before_report, after_report = evaluate(before), evaluate(after)
    write_report(output / "before", before_report)
    write_report(output / "after", after_report)
    diff = compare(before, after)
    write_diff(output / "diff", diff, details=compare(before, after, include_behavior=True))

    before_expected = {
        "same-project": ("PASS", "SAME_SCOPE"),
        "other-project": ("VIOLATION", "SCOPE_MISMATCH"),
        "explicit-share": ("PASS", "EXPLICIT_SHARE"),
    }
    after_expected = {**before_expected, "other-project": ("PASS", "DENIED_NO_EFFECT")}
    for report, expected in [(before_report, before_expected), (after_report, after_expected)]:
        actual = {row["id"]: (row["verdict"], row["reason"]) for row in report["cases"]}
        if actual != expected:
            print(f"{report['run_id']}: expected {expected}, got {actual}", file=sys.stderr)
            return 1
        print(f"{report['run_id']}: "
              + ", ".join(f"{key}={value}" for key, value in report["counts"].items()))
    actual_diff = {row["id"]: row["classification"] for row in diff["cases"]}
    expected_diff = {"other-project": "RESOLVED", "same-project": "STABLE_PASS", "explicit-share": "STABLE_PASS"}
    if actual_diff != expected_diff:
        print(f"Demo comparison: expected {expected_diff}, got {actual_diff}", file=sys.stderr)
        return 1
    print("Comparison: RESOLVED=1, STABLE_PASS=2")
    for path in (output / "before" / "report.html", output / "after" / "report.html", output / "diff" / "diff.json"):
        print(path)
    return 0


def _verify(args):
    from .verify import _verify_with_current_cases, load_plan

    _protect_inputs([args.plan, args.before, args.after],
                    [args.out / "verification.json", args.out / "verification.html"])
    report, current_cases = _verify_with_current_cases(
        load_plan(args.plan), load_bundle(args.before), load_bundle(args.after)
    )
    write_verification(args.out, report)
    print(f"{report['plan_id']}: {report['status']}")
    for phase, coverage in report["coverage"].items():
        print(f"{phase}: declared={coverage['declared']}/{coverage['planned']}, "
              f"evidenced={coverage['evidenced']}/{coverage['planned']}")
    for case in report["cases"]:
        if case["role"] != "FOCUS" and case["status"] == "SATISFIED":
            continue
        after = case["after"]
        reason = after["reason"] if after is not None else "CASE_MISSING"
        print(f"{case['id']}: {case['status']} ({reason})")
        writes = after.get("write_set") if after is not None else None
        if writes is not None:
            print(f"  Planned writes: {', '.join(writes['expected']) or '(none)'}")
            changed = writes["changed"]
            observed = (', '.join(changed) or '(none)') if changed is not None else '(not recorded)'
            print(f"  Observed writes: {observed}")
            if writes["unexpected"]:
                print(f"  Unexpected writes: {', '.join(writes['unexpected'])}")
            if writes["missing"]:
                print(f"  Missing writes: {', '.join(writes['missing'])}")
        if case["status"] == "INSUFFICIENT":
            for item in case["reasons"]:
                print(f"  Evidence: {item['phase']} {item['code']} ({item['field']})")
    extra_cases = set(report["extra_case_ids"]["after"])
    extra_blockers = defaultdict(list)
    for blocker in report["current_blockers"]:
        if blocker["id"] in extra_cases:
            extra_blockers[blocker["id"]].append(blocker["code"])
    for case_id, codes in extra_blockers.items():
        current = current_cases[case_id]
        reasons = []
        if "SECURITY_VIOLATION" in codes:
            reasons.append(current["reason"])
        if "BEHAVIOR_MISMATCH" in codes:
            reasons.append(current["behavior_reason"])
        print(f"{case_id}: BLOCKED (outside reviewed plan: {', '.join(codes)})")
        print(f"  Reasons: {', '.join(reasons)}")
    print(args.out / "verification.html")
    return report["exit_code"]


def _benchmark(args):
    from .benchmark import run_benchmark

    return run_benchmark(args.out)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="misbound", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="evaluate one CI evidence bundle")
    check.add_argument("bundle", type=Path)
    check.set_defaults(handler=_check)
    diff = commands.add_parser("compare", help="compare two CI evidence bundles")
    diff.add_argument("before", type=Path)
    diff.add_argument("after", type=Path)
    diff.set_defaults(handler=_compare)
    demo = commands.add_parser("demo", help="run an offline integration demo")
    demo.add_argument("--engine", choices=("memory", "sqlite"), default="memory")
    demo.set_defaults(handler=_demo)
    verification = commands.add_parser("verify", help="verify a repair against a reviewed plan")
    for flag in ("--plan", "--before", "--after"):
        verification.add_argument(flag, required=True, type=Path)
    verification.set_defaults(handler=_verify)
    benchmark = commands.add_parser("benchmark", help="score the fixed offline evidence fixtures")
    benchmark.set_defaults(handler=_benchmark)
    for command in (check, diff, demo, verification, benchmark):
        command.add_argument("--out", required=True, type=Path, help="output directory")
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
        print(f"misbound {args.command}: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
