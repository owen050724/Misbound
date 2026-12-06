# Misbound 0.2.1

**Misbound helps developers of multi-tenant apps verify that a permission check matches the object their integration test actually read or changed.**

Misbound compares the scope checked by the application with the scope that contains the affected object. A reviewed plan identifies the cases that must run, so reviewers can see whether a repair blocks an out-of-scope edit, preserves legitimate editing and sharing, and supplies evidence for each required test.

## Run the SQLite demo

Run from the repository root with Python 3.11 or later. The demo uses a temporary SQLite database and the standard library.

```sh
python3 -m misbound demo --engine sqlite --out build/demo
```

| Application decision and response | Revision from a separate SQLite connection | Functional result |
| --- | --- | --- |
| `ALLOW / saved` | Commit, **0 → 1** | `MATCH` |
| `ALLOW / saved` | Rollback, **0 → 0** | `MISMATCH` |

Removing the DB observation makes the functional result `UNKNOWN` in both runs. Open `build/demo/commit-rollback/experiment.html` to see the recorded decision and effect side by side.

| Scenario | What the demo confirms | Verification |
| --- | --- | --- |
| Corrected behavior | One scope violation resolves. Normal editing and approved sharing still succeed. | `VERIFIED` · 3/3 evidenced |
| All edits denied | The out-of-scope edit stops. Normal editing and approved sharing both regress. | `BLOCKED` · 2 functional regressions |
| Observer unavailable | The planned case ran and its decision was recorded. Its effect could not be confirmed. | `INSUFFICIENT` · 3/3 declared, 2/3 evidenced |
| Same test missing from both runs | The reviewed plan still lists the approved-share case. | `INSUFFICIENT` · 2/3 declared and evidenced |

![Actual CLI output showing two missing-evidence scenarios and the commit and rollback experiment](docs/misbound-0.2-demo.png)

Open these files after the demo.

- `build/demo/verify/verification.html` shows the reviewed repair and all three cases.
- `build/demo/diff-deny-all/diff.html` shows the two functional regressions beside the resolved scope violation.
- `build/demo/verify-case-missing/verification.html` shows the missing shared-edit test by ID.

## Run the ScopeLab integration

ScopeLab is a separate application by the same author. Its existing tests exercise approved comment publication and denial after approval revocation. The adapter records the application's decision and opens a separate SQLite connection after the request to inspect the approval and comment rows.

From the repository root, use Python 3.12 and pytest 8 or 9. The bundle and with/without-observer reports are written to `build/scopelab`.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install 'pytest>=8,<10'
MISBOUND_SCOPELAB_OUT=build/scopelab python -m pytest -c integrations/scopelab/pytest.ini -q integrations/scopelab
```

| Existing behavior | Independent observations | Misbound result |
| --- | --- | --- |
| Approved publication | Approval `active → consumed` and comments `0 → 1` | `PASS / SAME_SCOPE`, `MATCH` |
| Publication rejected after revocation | Approval stays `revoked` and comments stay at zero | `PASS / DENIED_NO_EFFECT`, `MATCH` |
| Approved publication with observation omitted | The application's decision is recorded | `INCONCLUSIVE / EFFECT_MISSING`, `UNKNOWN` |

Open `build/scopelab/check/report.html` or read `build/scopelab/observation.json` for the rows behind the report. The run without the publication observer is under `build/scopelab/without-observer/`. [ScopeLab integration and provenance](integrations/scopelab/README.md)

## Use it in an existing integration test

Declare stable case IDs, policies and object ownership in test setup. Record the final decision at the application's permission check. From the test, independently observe the returned object or committed write. For writes, the SQLite example reads state after the transaction ends using a separate connection. When an observer fails, retain the case and omit its observation.

```python
from pathlib import Path
from misbound.recorder import Recorder

record = Recorder(run_id="local-tests")
record.policy(id="edit", action="task.update", scope_type="project", resource_type="task")
record.node(key="project.alpha", type="project", parent=None)
record.node(key="task.draft", type="task", parent="project.alpha")
record.case(id="edit-draft", policy="edit", actor="editor", context_scope="project.alpha",
            object="task.draft", expected_outcome="ALLOW")

# In the final decision callback, with the scope the application actually checked:
record.decision(case_id="edit-draft", ref="decision.edit", outcome="ALLOW",
                checked_scope="project.alpha")
# After an independent test observer has confirmed the committed write:
record.observe(case_id="edit-draft", ref="audit.edit", object="task.draft",
               effect="WRITE_COMMITTED")
record.export(Path("build/evidence.json"))
```

The callback and observer calls above demonstrate record serialization. The [SQLite demo source](misbound/sqlite_demo.py) shows how to supply those values from actual test execution.

```sh
python3 -m misbound check build/evidence.json --out build/results
python3 -m misbound compare build/demo/before.json build/demo/after.json --out build/diff
python3 -m misbound verify --plan examples/plans/project-edit.json \
  --before build/demo/before.json --after build/demo/after.json --out build/verification
```

The [v2 example](examples/misbound-example-v2.json) and [schema](schemas/misbound-bundle-v2.schema.json) describe the evidence format. The [reviewed plan](examples/plans/project-edit.json) is a separate input. Keep it in a reviewed revision and generate the run bundles in the test environment. Use identifiers you can safely publish, and use globally unique object keys when local IDs repeat across tenants.

`check` grades security and expected behavior for the current run. `compare` explains changes under the same test contract. `verify` also checks which planned cases were observed and whether a named repair and its controls were satisfied. Its SHA-256 values identify the exact input files.

| Exit | Meaning |
| --- | --- |
| 0 | The requested checks pass |
| 1 | A violation, functional mismatch or confirmed regression blocks the requested result |
| 2 | Invalid input or I/O error |
| 3 | Evidence is missing or an expected comparison could not be established |

Version 1 bundles retain the original JSON and exit-code contracts. Version 2 adds functional expectations. The legacy in-memory demo remains available with `python3 -m misbound demo --out build/legacy`.

## Tests, benchmark and CI

```sh
python3 -m unittest discover -s tests -v
python3 -m misbound benchmark --out build/eval
```

Misbound matched the expected labels on all 10 synthetic cases, including three cases where it withheld a verdict. The security outcomes were five passes, two violations and three inconclusive. A decision-presence baseline missed the two labelled violations. The measurements describe this labelled suite. [Evaluation labels](evaluation/labels.csv)

The full local suite includes 45 core and PR verification tests. The ScopeLab suite adds two runs of its existing publication and revocation assertions, with and without the publication observer.

### Reviewed inputs in pull requests

The pull request workflow collects the evidence bundle from the pull request head. A fresh runner checks out the pull request base SHA and uses its Misbound code, reviewed plan and baseline to evaluate the bundle. The report identifies those two commits and hashes the exact input files. Push runs exercise the submitted version's own tests, demo and benchmark. [GitHub Actions workflow](.github/workflows/misbound.yml)

The local missing-test regression stages the base with three required cases and a candidate with two. Even when the candidate's own plan drops the shared-edit case, the verifier counts `explicit-share` from the base plan and reports 3/3 evidenced before, 2/3 after, `INSUFFICIENT` and exit 3.

```sh
python3 -m unittest discover -s tests -p test_pr_gate.py -v
```

The recorded hashes identify which files the verifier read. The workflow still relies on the candidate to produce accurate evidence. Review changes to the workflow and evidence-producing tests alongside application changes.

## Research background

The following coordinated disclosures informed the project. The reported measurements come from the included test fixtures and local applications.

| Target | CVE | Vulnerable | Fixed |
| --- | --- | --- | --- |
| Apache DolphinScheduler | [CVE-2026-57590](https://nvd.nist.gov/vuln/detail/CVE-2026-57590) | 3.4.2 | 3.4.3 |
| Apache DolphinScheduler | [CVE-2026-71897](https://nvd.nist.gov/vuln/detail/CVE-2026-71897) | 3.4.2 | 3.4.3 |
| Apache DolphinScheduler | [CVE-2026-66082](https://nvd.nist.gov/vuln/detail/CVE-2026-66082) | 3.4.2 | 3.4.3 |
| Apache DolphinScheduler | [CVE-2026-66084](https://nvd.nist.gov/vuln/detail/CVE-2026-66084) | 3.4.2 | 3.4.3 |
| ToolJet | [CVE-2026-82872](https://www.cve.org/CVERecord?id=CVE-2026-82872) ([vendor advisory](https://github.com/ToolJet/ToolJet/security/advisories/GHSA-2jhv-482p-4php)) | < 3.16.208 | 3.16.208 |

The four Apache records list Yeonoh Park among the credited finders. The [ToolJet CVE record](https://github.com/CVEProject/cvelistV5/blob/main/cves/2026/82xxx/CVE-2026-82872.json) credits `owen050724` as finder.

### Related disclosures by the author

All three ToolJet CVE records below credit `owen050724` as reporter and list `3.21.96-LTS` as unaffected. Their relevance to the scope-binding model differs.

| Public record | Vendor advisory | Relevance |
| --- | --- | --- |
| [CVE-2026-137532](https://www.cve.org/CVERecord?id=CVE-2026-137532) | [GHSA-69p8-5h7m-23cm](https://github.com/ToolJet/ToolJet/security/advisories/GHSA-69p8-5h7m-23cm) | Adjacent ownership case. A file's workspace membership was not verified. A useful comparison with single-object authorization. |
| [CVE-2026-137534](https://www.cve.org/CVERecord?id=CVE-2026-137534) | [GHSA-fh59-qrp9-3r65](https://github.com/ToolJet/ToolJet/security/advisories/GHSA-fh59-qrp9-3r65) | Related research on disclosure of secret values in query metadata. Outside the scope-binding benchmark. |
| [CVE-2026-137535](https://www.cve.org/CVERecord?id=CVE-2026-137535) | [GHSA-6c72-fxvv-xp9f](https://github.com/ToolJet/ToolJet/security/advisories/GHSA-6c72-fxvv-xp9f) | Extension candidate for organization/environment binding. Only the cross-workspace aspect is relevant to scope validation. |

## Contributions and references

Misbound implements the evidence recorder, object hierarchy and effect checks, repair verification, reports, and CI pipeline in this repository. The author directed the implementation and used Codex assistance for code, tests, and documentation.

- AuthZest informed the use of reviewed expectations and evidence-backed summaries. Its repository HTTP view checks planned cases and the preservation of legitimate access. Misbound links the checked scope to the committed object through a separate database observation. [AuthZest v0.1.1](https://github.com/casing1/authzest/blob/v0.1.1/README.md)
- ResolverScope informed the use of synthetic fixtures and evidence-aware comparison. Misbound's evidence format, analyzer, reports, and demo were implemented for this project.
- ScopeLab contributes the existing publication service and test cases from commit `33f39edde347d89e926df74c00f1ffecea2dd22d`. The decision hook, independent state reader and evidence assertions were added for this integration. [ScopeLab provenance and source](integrations/scopelab/README.md)
- [RESTler resource hierarchy checker](https://github.com/microsoft/restler-fuzzer/blob/main/docs/user-guide/Checkers.md#resourcehierarchychecker) and [AuthzTrace](https://pypi.org/project/authztrace/#the-contract) are related approaches to testing resource hierarchies. Misbound consumes the final decision and independent effect already emitted by an integration test.
- [OWASP API1:2023 Broken Object Level Authorization](https://owasp.org/API-Security/editions/2023/en/0xa1-broken-object-level-authorization/) describes the wider class of object authorization failures.

## License

Misbound uses Apache-2.0. The included ScopeLab source and tests retain their upstream MIT license. [Misbound license](LICENSE) · [ScopeLab license](integrations/scopelab/vendor/LICENSE)
