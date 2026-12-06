"""Render Misbound reports as standalone JSON and HTML files."""

from html import escape
import json
from pathlib import Path
from tempfile import NamedTemporaryFile


STATUSES = {
    "PASS": ("Pass", "pass"),
    "VIOLATION": ("Violation", "violation"),
    "INCONCLUSIVE": ("Inconclusive", "inconclusive"),
}

STYLE = """
    :root {
      color-scheme: light;
      --ink: #152235;
      --muted: #4e5f73;
      --border: #dbe3ec;
      --paper: #fff;
      --page: #f4f7fb;
      --pass: #176448;
      --pass-bg: #e7f5ed;
      --violation: #a22736;
      --violation-bg: #fcecef;
      --inconclusive: #785100;
      --inconclusive-bg: #fff3d7;
      font: 16px/1.55 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      color: var(--ink);
      background: var(--page);
    }
    * { box-sizing: border-box; }
    body { margin: 0; }
    main { max-width: 82rem; margin: auto; padding: 3rem 2.5rem 2rem; }
    header { display: flex; align-items: end; justify-content: space-between; gap: 1rem; }
    h1, h2, p { margin: 0; }
    h1 { font-size: clamp(1.8rem, 3vw, 2.75rem); letter-spacing: -.045em; line-height: 1.15; }
    h2 { font-size: 1.25rem; letter-spacing: -.025em; }
    header p { color: var(--muted); margin-top: .65rem; }
    header a { color: #244d76; font-size: .88rem; font-weight: 650; }
    dl { margin: 0; }
    code { font: .82rem/1.4 ui-monospace, "SFMono-Regular", Consolas, monospace; overflow-wrap: anywhere; }
    .summary { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 1rem; margin: 1.6rem 0 1.8rem; }
    .card { padding: 1rem 1.1rem; border: 1px solid var(--border); border-radius: .85rem; background: var(--paper); }
    .card.pass, .status.pass { color: var(--pass); }
    .card.violation, .status.violation { color: var(--violation); }
    .card.inconclusive, .status.inconclusive { color: var(--inconclusive); }
    .card dt { font-size: .88rem; font-weight: 650; }
    .card dd { font-size: 2rem; font-weight: 720; line-height: 1.2; margin: .24rem 0 0; color: var(--ink); }
    .panel { margin-top: .6rem; border: 1px solid var(--border); border-radius: .85rem; background: var(--paper); overflow: hidden; }
    .panel h2 { padding: .95rem 1.1rem; }
    .grid { overflow-x: auto; }
    .grid:focus-visible { outline: .16rem solid #4779af; outline-offset: -.16rem; }
    table { width: 100%; min-width: 56rem; border-collapse: collapse; text-align: left; }
    thead { background: #eaf0f7; }
    th, td { padding: .9rem 1.1rem; vertical-align: top; }
    thead th { color: #33475e; font-size: .83rem; }
    tbody tr + tr { border-top: 1px solid var(--border); }
    tbody th { width: 28%; font-size: .95rem; }
    tbody th > code { font-size: .87rem; }
    td.result { width: 21%; }
    .status { display: inline-block; padding: .15rem .58rem; border-radius: 1rem; font-size: .79rem; font-weight: 700; }
    .status.pass { background: var(--pass-bg); }
    .status.violation { background: var(--violation-bg); }
    .status.inconclusive { background: var(--inconclusive-bg); }
    .reason { margin-top: .35rem; }
    .fields { margin-top: .4rem; font-size: .81rem; font-weight: 400; }
    td > .fields { margin-top: 0; }
    .fields div + div { margin-top: .4rem; }
    .fields dt, .unavailable { color: var(--muted); }
    .fields dd { margin: 0; }
    ul.fields { padding-left: 1.15rem; overflow-wrap: anywhere; }
    dl[aria-label="Functional behavior counts"] { grid-template-columns: repeat(4, minmax(0, 1fr)); }
    .footer { color: var(--muted); font-size: .86rem; margin-top: 1rem; }
    @media (max-width: 42rem) {
      main { padding: 1.4rem 1rem; }
      header { align-items: start; flex-direction: column; }
      .summary { gap: .4rem; }
      .card { padding: .65rem .55rem; }
      .card dt { font-size: .76rem; }
      .card dd { font-size: 1.5rem; }
      dl[aria-label="Functional behavior counts"] { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    }
    @media print {
      :root { background: white; }
      main { padding: 0; }
      table { min-width: 0; }
      tr { break-inside: avoid; }
    }
"""


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=path.parent,
            prefix=f".{path.name}.", suffix=".tmp", delete=False,
        ) as stream:
            temporary = Path(stream.name)
            stream.write(text)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def write_json(path: Path, data: dict) -> None:
    """Write complete JSON to a temporary file, then replace the destination."""
    _write_text(path, json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def _value(value: str | list[str] | None) -> str:
    if value is None:
        return '<span class="unavailable">Unavailable</span>'
    if isinstance(value, list):
        return ", ".join(_value(key) for key in value) or "None"
    return f"<code>{escape(value)}</code>"


def _fields(case: dict, labels: tuple[tuple[str, str], ...]) -> str:
    entries = "".join(
        f"<div><dt>{label}</dt><dd>{_value(case.get(key))}</dd></div>"
        for key, label in labels
    )
    return f'<dl class="fields">{entries}</dl>'


def _write_set_fields(case: dict) -> str:
    if "write_set" not in case:
        return ""
    return _fields(case["write_set"], (
        ("expected", "Planned writes"), ("changed", "Observed writes"),
        ("unexpected", "Unplanned writes"), ("missing", "Planned writes missing"),
    ))


def _case_row(case: dict) -> str:
    verdict, style = STATUSES[case["verdict"]]
    identity = _fields(case, (
        ("policy", "Policy"), ("action", "Action"), ("actor", "Actor"), ("object", "Object"),
    ))
    scope = _fields(case, (
        ("checked_scope", "Checked scope"), ("observed_scope", "Observed scope"),
    ))
    evidence = _fields(case, (
        ("decision_ref", "Decision"), ("observation_ref", "Observation"), ("override_ref", "Override"),
    ))
    behavior = ""
    if "behavior" in case:
        behavior = f'<p class="reason">{_status(case["behavior"])}</p>' + _fields(case, (
            ("expected_outcome", "Expected decision"), ("behavior_reason", "Behavior reason"),
        ))
        evidence += _fields(case, (
            ("decision_outcome", "Actual decision"), ("observed_effect", "Observed effect"),
            ("observation_source", "Observation source"),
        ))
    return f"""
            <tr>
              <th scope="row">{_value(case["id"])}{identity}</th>
              <td class="result"><span class="status {style}">{verdict}</span>
                <p class="reason">{_value(case["reason"])}</p>{behavior}
              </td>
              <td>{scope}</td>
              <td>{evidence}{_write_set_fields(case)}</td>
            </tr>"""


def _html_report(report: dict) -> str:
    run_id = escape(report["run_id"])
    counts = report["counts"]
    summary = "".join(
        f'<div class="card {style}"><dt>{label}</dt><dd>{counts[status]:d}</dd></div>'
        for status, (label, style) in STATUSES.items()
    )
    behavior = ""
    if "behavior_counts" in report:
        behavior = _summary("Functional behavior counts", [
            (f"Behavior {status.lower()}", str(count), _RESULT_STYLE.get(status, "inconclusive"))
            for status, count in report["behavior_counts"].items()
        ])
    cases = "".join(_case_row(case) for case in report["cases"])
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Misbound report · {run_id}</title>
  <style>{STYLE}</style>
</head>
<body>
  <main>
    <header>
      <div>
        <h1>Misbound evidence report</h1>
        <p>Run <code>{run_id}</code></p>
      </div>
      <a href="report.json">View JSON report</a>
    </header>
    <dl class="summary" aria-label="Case verdict counts">{summary}</dl>
    {behavior}
    <section class="panel" aria-labelledby="cases">
      <h2 id="cases">Cases</h2>
      <div class="grid" role="region" aria-label="Case evidence table" tabindex="0">
        <table>
          <thead>
            <tr>
              <th scope="col">Case</th>
              <th scope="col">Verdict</th>
              <th scope="col">Scope</th>
              <th scope="col">Evidence references</th>
            </tr>
          </thead>
          <tbody>{cases}
          </tbody>
        </table>
      </div>
    </section>
    <p class="footer">Verdicts apply to the evidence recorded for this run.</p>
  </main>
</body>
</html>
"""


def write_report(out: Path, report: dict) -> None:
    """Write machine-readable and browser-readable views of the same report."""
    html = _html_report(report)
    write_json(out / "report.json", report)
    _write_text(out / "report.html", html)


_RESULT_STYLE = {
    "PASS": "pass", "MATCH": "pass", "RESOLVED": "pass", "STABLE_PASS": "pass",
    "RECOVERED": "pass", "STABLE_MATCH": "pass", "VERIFIED": "pass",
    "SATISFIED": "pass", "VIOLATION": "violation", "MISMATCH": "violation",
    "NEW": "violation", "PERSISTING": "violation", "REGRESSION": "violation",
    "PERSISTING_MISMATCH": "violation", "BLOCKED": "violation", "CONTRADICTED": "violation",
}


def _status(value: str | None) -> str:
    if value is None:
        return _value(value)
    style = _RESULT_STYLE.get(value, "inconclusive")
    return f'<span class="status {style}">{escape(value)}</span>'


def _summary(label: str, entries: list[tuple[str, str, str]]) -> str:
    cards = "".join(
        f'<div class="card {style}"><dt>{escape(title)}</dt><dd>{escape(value)}</dd></div>'
        for title, value, style in entries
    )
    return f'<dl class="summary" aria-label="{escape(label)}">{cards}</dl>'


def _evidence_cell(row: dict | None, fallback_verdict: str | None = None) -> str:
    if row is None:
        return _status(fallback_verdict)
    decision = _fields(row, (
        ("expected_outcome", "Expected decision"),
        ("decision_outcome", "Actual decision"),
        ("observed_effect", "Observed effect"),
        ("observation_source", "Observation source"),
        ("checked_scope", "Checked scope"),
        ("observed_scope", "Observed scope"),
        ("decision_ref", "Decision ref"),
        ("observation_ref", "Observation ref"),
        ("override_ref", "Override ref"),
    ))
    return (
        f'{_status(row.get("verdict"))} {_status(row.get("behavior"))}'
        f'<p class="reason">{_value(row.get("reason"))} {_value(row.get("behavior_reason"))}</p>'
        f'{decision}{_write_set_fields(row)}'
    )


def _comparison_row(case: dict) -> str:
    comparison = _fields(case, (
        ("security_compare_reason", "Security comparison"),
        ("behavior_compare_reason", "Behavior comparison"),
    ))
    return (
        f'<tr><th scope="row">{_value(case["id"])}</th>'
        f'<td>{_evidence_cell(case.get("before"), case.get("before_verdict"))}</td>'
        f'<td>{_evidence_cell(case.get("after"), case.get("after_verdict"))}</td>'
        f'<td>{_status(case["classification"])} {_status(case.get("behavior_change", "NOT_TRACKED"))}'
        f'{comparison}</td></tr>'
    )


def _table(columns: tuple[str, ...], rows: str, label: str) -> str:
    headings = "".join(f'<th scope="col">{escape(heading)}</th>' for heading in columns)
    return (
        f'<section class="panel"><h2>{escape(label)}</h2>'
        f'<div class="grid" role="region" aria-label="{escape(label)}" tabindex="0">'
        f'<table><thead><tr>{headings}</tr></thead><tbody>{rows}</tbody></table></div></section>'
    )


def _page(title: str, subtitle: str, source: str, content: str) -> str:
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(title)}</title>
  <style>{STYLE}</style>
</head>
<body>
  <main>
    <header>
      <div><h1>{escape(title)}</h1><p>{escape(subtitle)}</p></div>
      <a href="{escape(source)}">View JSON report</a>
    </header>
    {content}
  </main>
</body>
</html>
"""


def write_diff(out: Path, diff: dict, *, details: dict | None = None) -> None:
    """Write legacy or v2 comparison JSON and a standalone evidence comparison."""
    display = diff if details is None else details
    cases = display["cases"]
    current = display.get("current_counts", {})
    behavior = display.get("current_behavior_counts", {})
    summary = _summary("Current findings and comparison", [
        ("Current violations", str(current.get("VIOLATION", sum(
            case["after_verdict"] == "VIOLATION" for case in cases
        ))), "violation"),
        ("Current security inconclusive", str(current.get("INCONCLUSIVE", sum(
            case["after_verdict"] == "INCONCLUSIVE" for case in cases
        ))), "inconclusive"),
        ("Current behavior mismatches", str(behavior.get("MISMATCH", 0)), "violation"),
        ("Current behavior unknown", str(behavior.get("UNKNOWN", 0)), "inconclusive"),
        ("Resolved", str(sum(case["classification"] == "RESOLVED" for case in cases)), "pass"),
        ("Functional regressions", str(sum(
            case.get("behavior_change") == "REGRESSION" for case in cases
        )), "violation"),
    ])
    table = _table(("Case", "Before", "After", "Change"), "".join(map(_comparison_row, cases)),
                   "Case comparison")
    html = _page("Misbound evidence comparison", f"{display['before_run']} → {display['after_run']}",
                 "diff.json", summary + table)
    write_json(out / "diff.json", diff)
    _write_text(out / "diff.html", html)


def _reason_list(reasons: list) -> str:
    labels = []
    for reason in reasons:
        if isinstance(reason, dict):
            label = " · ".join(str(reason[key]) for key in ("phase", "code", "field")
                                 if reason.get(key) is not None)
            if not label:
                label = str(reason.get("reason", ""))
        else:
            label = str(reason)
        labels.append(f"<li>{escape(label)}</li>")
    return f'<ul class="fields">{"".join(labels)}</ul>' if labels else ""


def write_verification(out: Path, report: dict) -> None:
    """Write verification evidence and a reviewable local summary."""
    cards = [("Verification", report["status"], _RESULT_STYLE.get(report["status"], "inconclusive"))]
    for phase in ("before", "after"):
        coverage = report["coverage"][phase]
        planned = coverage["planned"]
        cards.extend([
            (f"{phase.title()} declared", f"{coverage['declared']}/{planned}", "inconclusive"),
            (f"{phase.title()} evidenced", f"{coverage['evidenced']}/{planned}", "inconclusive"),
        ])
    rows = "".join(
        f'<tr><th scope="row">{_value(case["id"])}<p class="reason">{_value(case["role"])}</p></th>'
        f'<td>{_evidence_cell(case["before"])}</td><td>{_evidence_cell(case["after"])}</td>'
        f'<td>{_status(case["status"])}{_reason_list(case["reasons"])}</td></tr>'
        for case in report["cases"]
    )
    blockers = report.get("current_blockers", [])
    blocker_table = (
        _table(("Case", "Reason"), "".join(
            f'<tr><th scope="row">{_value(item["id"])}</th>'
            f'<td>{_reason_list(item.get("reasons", [item.get("reason", item.get("code", ""))]))}</td></tr>'
            for item in blockers
        ), "Current blockers") if blockers else ""
    )
    html = _page("Misbound repair verification", f"Reviewed plan {report['plan_id']}",
                 "verification.json", _summary("Verification and evidence coverage", cards)
                 + _table(("Planned case", "Before", "After", "Verification"), rows, "Reviewed cases")
                 + blocker_table)
    write_json(out / "verification.json", report)
    _write_text(out / "verification.html", html)


def write_experiment(out: Path, experiment: dict) -> None:
    """Show how a committed-state observation changes the result of each run."""
    rows = "".join(
        f'<tr><th scope="row">{_value(label)}</th>'
        f'<td>{_value(row["decision"])} {_value(row["app_result"])}</td>'
        f'<td>{row["revision_before"]:d} → {row["revision_after"]:d}</td>'
        f'<td>{_status(row["security"])} {_status(row["behavior"])}'
        f'<p class="reason">{_value(row["observation_ref"])}</p></td>'
        f'<td>{_status(row["without_observer_security"])} '
        f'{_status(row["without_observer_behavior"])}</td></tr>'
        for label, row in experiment.items()
    )
    title = "SQLite commit and rollback"
    columns = ("Run", "Application decision and result", "Observed revision",
               "Verdicts with observation", "Verdicts without observation")
    html = _page(title, "Two runs with the same application result", "experiment.json",
                 _table(columns, rows, "State observation"))
    write_json(out / "experiment.json", experiment)
    _write_text(out / "experiment.html", html)
