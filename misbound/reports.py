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
    .footer { color: var(--muted); font-size: .86rem; margin-top: 1rem; }
    @media (max-width: 42rem) {
      main { padding: 1.4rem 1rem; }
      header { align-items: start; flex-direction: column; }
      .summary { gap: .4rem; }
      .card { padding: .65rem .55rem; }
      .card dt { font-size: .76rem; }
      .card dd { font-size: 1.5rem; }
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


def _value(value: str | None) -> str:
    if value is None:
        return '<span class="unavailable">Unavailable</span>'
    return f"<code>{escape(value)}</code>"


def _fields(case: dict, labels: tuple[tuple[str, str], ...]) -> str:
    entries = "".join(
        f"<div><dt>{label}</dt><dd>{_value(case[key])}</dd></div>"
        for key, label in labels
    )
    return f'<dl class="fields">{entries}</dl>'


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
    return f"""
            <tr>
              <th scope="row">{_value(case["id"])}{identity}</th>
              <td class="result"><span class="status {style}">{verdict}</span>
                <p class="reason">{_value(case["reason"])}</p>
              </td>
              <td>{scope}</td>
              <td>{evidence}</td>
            </tr>"""


def _html_report(report: dict) -> str:
    run_id = escape(report["run_id"])
    counts = report["counts"]
    summary = "".join(
        f'<div class="card {style}"><dt>{label}</dt><dd>{counts[status]:d}</dd></div>'
        for status, (label, style) in STATUSES.items()
    )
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
