# Misbound

**Misbound checks whether the scope authorized by a multi-tenant application matches the ownership of the object it actually read or changed.**

Misbound reads evidence from integration tests in CI. It joins the application's final authorization decision with an independent observation of the resulting read or write, then checks the object's ownership against a snapshot. Each verdict points to the decision and observation that support it.

## Quick start

Run from the repository root with Python 3.11 or later. The CLI uses the Python standard library.

```sh
python3 -m misbound demo --out build/demo
```

The demo runs the same three integration cases against two in-memory versions of a sample project/task application. The test observer reads task revisions before and after each edit. Both versions exercise a normal edit and an explicit share. In the third case, the first version permits a write to a task owned by another project. The corrected version denies the edit, and the observer confirms that the task revision holds steady.

| Case | Before | After | Comparison |
| --- | --- | --- | --- |
| Same project | PASS | PASS | STABLE_PASS |
| Other project | VIOLATION | PASS | RESOLVED |
| Explicit share | PASS | PASS | STABLE_PASS |

Open `build/demo/before/report.html` and `build/demo/after/report.html` to inspect the two runs. The demo also writes `build/demo/diff/diff.json` and the input bundles for both runs.

```sh
python3 -m misbound compare build/demo/before.json build/demo/after.json --out build/diff
python3 -m misbound check examples/misbound-example.json --out build/sample
```

The sample `check` exits with code **1** and writes both HTML and JSON reports.

| Case | Verdict | Reason |
| --- | --- | --- |
| `same-project` | PASS | `SAME_SCOPE` |
| `other-project` | VIOLATION | `SCOPE_MISMATCH` |
| `missing-evidence` | INCONCLUSIVE | `EFFECT_MISSING` |

![Captured Misbound CLI output showing sample verdicts and the resolved demo case](docs/demo-output.png)

## Run it in CI

1. Declare a policy and stable case IDs in the test harness. Export object keys and parent keys from the test fixtures or a trusted data snapshot. For example, a `task.update` policy can require the task's parent project to match the authorized project.
2. Export one final authorization decision per case. Record the scope that the application actually checked in `checked_scope`.
3. Independently observe the returned test object, committed write, or confirmed absence of an effect. Join the observation to the decision by case ID. If the observer is unavailable, omit its row and keep the case in the bundle.
4. Run `python3 -m misbound check path/to/evidence.json --out build/misbound` and retain its HTML and JSON outputs as CI artifacts. Store a baseline evidence bundle if the pipeline also compares runs.

Use the [example bundle](examples/misbound-example.json) as a starting point and the [input schema](schemas/misbound-bundle.schema.json) to validate field names and types. The loader also checks duplicate IDs, references, and parent cycles. Keep test data anonymous and use opaque IDs when local identifiers can repeat across tenants. For shared resources, add an approved exception with the same case, policy, actor, and object.

A verdict applies to the recorded case and the quality of its evidence. Missing evidence produces `INCONCLUSIVE`. A comparison marks a case `NOT_COMPARABLE` when evidence is missing or its inputs, policy, ownership, or exception have changed.

| Exit | `check` | `compare` |
| --- | --- | --- |
| 0 | All cases passed | All cases comparable; no new or persistent violations |
| 1 | At least one violation | At least one new or persistent violation |
| 2 | Input or output error | Input or output error |
| 3 | Inconclusive case, with no violations | Incomparable case, with no new or persistent violations |

## Tests

```sh
python3 -m unittest discover -s tests -v
```

The suite covers verdicts and reason codes, data validation, sharing, reading and writing, deterministic reports, comparison, and the demo through the CLI.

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

- ResolverScope informed the use of synthetic fixtures and evidence-aware comparison. Misbound's evidence format, analyzer, reports, and demo were implemented for this project.
- [RESTler resource hierarchy checker](https://github.com/microsoft/restler-fuzzer/blob/main/docs/user-guide/Checkers.md#resourcehierarchychecker) and [AuthzTrace](https://pypi.org/project/authztrace/#the-contract) are related approaches to testing resource hierarchies. Misbound consumes the final decision and independent effect already emitted by an integration test.
- [OWASP API1:2023 Broken Object Level Authorization](https://owasp.org/API-Security/editions/2023/en/0xa1-broken-object-level-authorization/) describes the wider class of object authorization failures.

## License

[Apache License 2.0](LICENSE).
