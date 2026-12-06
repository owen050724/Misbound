"""Score the shipped synthetic evidence against independently stored labels."""

import csv
from pathlib import Path

from .bundle import load_bundle
from .check import evaluate
from .reports import _write_text, write_json


SECURITY = ("PASS", "VIOLATION", "INCONCLUSIVE")
BEHAVIOR = ("MATCH", "MISMATCH", "UNKNOWN", "UNSPECIFIED")
EVALUATION = Path(__file__).resolve().parent.parent / "evaluation"


def _predict(evaluation: Path) -> dict:
    predictions = {}
    for path in sorted((evaluation / "inputs").glob("*.json")):
        bundle = load_bundle(path)
        for case in evaluate(bundle)["cases"]:
            case_id = case["id"]
            if case_id in predictions:
                raise ValueError(f"Duplicate case ID in evaluation inputs: {case_id}")
            predictions[case_id] = (
                case["verdict"], case["behavior"],
                "PASS" if case_id in bundle.decisions else "INCONCLUSIVE",
            )
    if not predictions:
        raise ValueError("No evaluation cases found")
    return predictions


def _load_labels(path: Path) -> dict:
    labels = {}
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ["id", "security", "behavior"]:
            raise ValueError(f"Expected id,security,behavior columns in {path.name}")
        for row in reader:
            case_id = row["id"]
            if None in row or not case_id or case_id in labels:
                raise ValueError(f"Invalid or duplicate label ID on row {reader.line_num}")
            if row["security"] not in SECURITY or row["behavior"] not in BEHAVIOR:
                raise ValueError(f"Invalid label status for {case_id}")
            labels[case_id] = (row["security"], row["behavior"])
    return labels


def _empty_matrix(statuses: tuple[str, ...]) -> dict:
    return {label: dict.fromkeys(statuses, 0) for label in statuses}


def _security_metrics(matrix: dict, total: int) -> dict:
    abstentions = sum(row["INCONCLUSIVE"] for row in matrix.values())
    return {
        "false_positives": matrix["PASS"]["VIOLATION"],
        "false_negatives": matrix["VIOLATION"]["PASS"],
        "abstentions": abstentions,
        "decided": total - abstentions,
        "decision_rate": (total - abstentions) / total,
        "premature_decisions": sum(matrix["INCONCLUSIVE"][value] for value in ("PASS", "VIOLATION")),
    }


def _score(predictions: dict, labels: dict) -> dict:
    if labels.keys() != predictions.keys():
        missing = ", ".join(sorted(predictions.keys() - labels.keys()))
        extra = ", ".join(sorted(labels.keys() - predictions.keys()))
        raise ValueError(f"Evaluation labels differ from inputs (missing: {missing}; extra: {extra})")
    models = ("misbound", "decision_only")
    security = {model: _empty_matrix(SECURITY) for model in models}
    behavior = _empty_matrix(BEHAVIOR)
    per_case = []
    for case_id, (predicted_sec, predicted_behavior, baseline) in sorted(predictions.items()):
        expected_sec, expected_behavior = labels[case_id]
        security["misbound"][expected_sec][predicted_sec] += 1
        security["decision_only"][expected_sec][baseline] += 1
        behavior[expected_behavior][predicted_behavior] += 1
        per_case.append({
            "id": case_id, "expected_security": expected_sec, "expected_behavior": expected_behavior,
            "predicted_security": predicted_sec, "predicted_behavior": predicted_behavior,
            "baseline_security": baseline,
        })
    total = len(per_case)
    return {
        "suite_version": 1, "total": total, "security_matrices": security,
        "security_metrics": {model: _security_metrics(security[model], total) for model in models},
        "behavior_matrix": behavior, "per_case": per_case,
    }


def _render_matrix(matrix: dict) -> str:
    statuses = tuple(matrix)
    header = "| Expected / predicted | " + " | ".join(statuses) + " |"
    separator = "| " + " | ".join(["---"] + ["---:"] * len(statuses)) + " |"
    rows = [
        "| " + " | ".join([expected, *(str(matrix[expected][predicted]) for predicted in statuses)]) + " |"
        for expected in statuses
    ]
    return "\n".join([header, separator, *rows])


def _render_markdown(summary: dict) -> str:
    total = summary["total"]
    parts = [
        "# Synthetic evidence benchmark",
        "",
        f"{total} labelled cases. The decision-only baseline checks for a final decision.",
        "",
        "| Analyzer | False positives | False negatives | Abstentions | Decided | Premature decisions |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    metrics = summary["security_metrics"]
    for model in ("misbound", "decision_only"):
        m = metrics[model]
        parts.append(
            f"| {model} | {m['false_positives']} | {m['false_negatives']} | {m['abstentions']} "
            f"| {m['decided']}/{total} ({m['decision_rate']:.0%}) | {m['premature_decisions']} |"
        )
    for model, matrix in summary["security_matrices"].items():
        parts.extend(["", f"## Security · {model}", "", _render_matrix(matrix)])
    parts.extend(["", "## Behavior · Misbound", "", _render_matrix(summary["behavior_matrix"])])
    parts.extend([
        "", "## Case results", "",
        "| Case | Expected security | Predicted security | Decision-only | Expected behavior | Predicted behavior |",
        "| --- | --- | --- | --- | --- | --- |",
    ])
    for case in summary["per_case"]:
        parts.append(
            "| {id} | {expected_security} | {predicted_security} | {baseline_security} "
            "| {expected_behavior} | {predicted_behavior} |".format(**case)
        )
    return "\n".join(parts) + "\n"


def run_benchmark(out: Path) -> int:
    """Write reproducible benchmark results and return 1 when a label differs."""
    predictions = _predict(EVALUATION)
    labels = _load_labels(EVALUATION / "labels.csv")
    summary = _score(predictions, labels)
    write_json(out / "summary.json", summary)
    _write_text(out / "summary.md", _render_markdown(summary))
    return int(any(
        (row["expected_security"], row["expected_behavior"])
        != (row["predicted_security"], row["predicted_behavior"])
        for row in summary["per_case"]
    ))
