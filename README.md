# Misbound 0.2

**Misbound helps developers of multi-tenant apps verify that a permission check matches the object their integration test actually read or changed.**

A reviewed plan identifies the cases that must run. Misbound joins each final authorization decision with an independent observation of the application's effect. It can confirm that a repair blocks an out-of-scope edit, preserves legitimate editing and sharing, and has evidence for all planned cases.

## Run the SQLite demo

Run from the repository root with Python 3.11 or later. The demo uses a temporary SQLite database and the standard library.

```sh
python3 -m misbound demo --engine sqlite --out build/demo
```

| Scenario | What the demo confirms | Verification |
| --- | --- | --- |
| Corrected behavior | One scope violation resolves. Normal editing and approved sharing still succeed. | `VERIFIED` · 3/3 evidenced |
| All edits denied | The out-of-scope edit stops. Normal editing and approved sharing both regress. | `BLOCKED` · 2 functional regressions |
| Observer unavailable | The planned case ran and its decision was recorded. Its effect could not be confirmed. | `INSUFFICIENT` · 3/3 declared, 2/3 evidenced |
| Same test missing from both runs | The reviewed plan still lists the approved-share case. | `INSUFFICIENT` · 2/3 declared and evidenced |

The transaction experiment reports `ALLOW / saved` for both runs. The independent reader finds revision **0 → 1** after commit and **0 → 0** after rollback. The planned edit matches its expected outcome only in the first run. With the observer removed, the functional result is unknown in both.

![Actual CLI output showing two missing-evidence scenarios and the commit and rollback experiment](docs/misbound-0.2-demo.png)

Open these files after the demo.

- `build/demo/verify/verification.html` shows the reviewed repair and all three cases.
- `build/demo/diff-deny-all/diff.html` shows the two functional regressions beside the resolved scope violation.
- `build/demo/verify-case-missing/verification.html` shows the missing shared-edit test by ID.
- `build/demo/commit-rollback/experiment.html` shows the independent state observations and the results with those observations removed.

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

Misbound matched the predeclared labels on all 10 [synthetic cases](evaluation/labels.csv). Its security results were 5 passes, 2 violations and 3 inconclusive. A minimal baseline that merely checks for the presence of a final decision missed the two labelled violations. This experiment measures the supplied evidence cases. The research disclosures below provide background.

The [CI workflow](.github/workflows/misbound.yml) runs the SQLite demo, benchmark, current evidence check, baseline comparison and reviewed-plan verification. It uploads reports for diagnosis even when a gate fails.

## Research background

The following coordinated disclosures informed the project. The demo validates the implementation with synthetic applications and evidence.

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

## References

- [AuthZest](https://github.com/casing1/authzest) informed the use of reviewed expectations and evidence-backed result summaries. Misbound uses its own object model, SQLite observer and repair verification.
- ResolverScope informed the use of synthetic fixtures and evidence-aware comparison. Misbound's evidence format, analyzer, reports, and demo were implemented for this project.
- [RESTler resource hierarchy checker](https://github.com/microsoft/restler-fuzzer/blob/main/docs/user-guide/Checkers.md#resourcehierarchychecker) and [AuthzTrace](https://pypi.org/project/authztrace/#the-contract) are related approaches to testing resource hierarchies. Misbound consumes the final decision and independent effect already emitted by an integration test.
- [OWASP API1:2023 Broken Object Level Authorization](https://owasp.org/API-Security/editions/2023/en/0xa1-broken-object-level-authorization/) describes the wider class of object authorization failures.

## License

[Apache License 2.0](LICENSE).
