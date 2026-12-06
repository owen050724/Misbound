"""Run the evidence checker, comparison, or offline demo."""

import argparse
import sys
from collections import Counter
from pathlib import Path

from .bundle import load_bundle
from .check import evaluate
from .compare import compare
from .demo import build_demo_bundles
from .reports import write_json, write_report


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
    if counts["VIOLATION"]:
        return 1
    return 3 if counts["INCONCLUSIVE"] else 0


def _compare(args):
    diff = compare(load_bundle(args.before), load_bundle(args.after))
    path = args.out / "diff.json"
    _protect_inputs([args.before, args.after], [path])
    write_json(path, diff)
    types = ("RESOLVED", "NEW", "PERSISTING", "STABLE_PASS", "NOT_COMPARABLE")
    counts = Counter(case["classification"] for case in diff["cases"])
    print(f"{diff['before_run']} -> {diff['after_run']}: "
          + ", ".join(f"{kind}={counts[kind]}" for kind in types))
    print(path)
    if counts["NEW"] or counts["PERSISTING"]:
        return 1
    return 3 if counts["NOT_COMPARABLE"] else 0


def _demo(args):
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
    write_json(output / "diff" / "diff.json", diff)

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
    demo = commands.add_parser("demo", help="run the local in-memory integration test")
    demo.set_defaults(handler=_demo)
    for command in (check, diff, demo):
        command.add_argument("--out", required=True, type=Path, help="output directory")
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"misbound {args.command}: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
