# Research background

[Project README](../README.en.md) · [한국어](research.ko.md)

Yeonoh Park’s public vulnerability research prompted Misbound to examine whether an application checks permission for the object it actually reads or changes. The measurements in the project README come from the repository’s own tests.

## Public disclosures

| Project | Version information | Records |
| --- | --- | --- |
| Apache DolphinScheduler | Affected in 3.4.2, fixed in 3.4.3 | [CVE-2026-57590](https://nvd.nist.gov/vuln/detail/CVE-2026-57590) · [CVE-2026-71897](https://nvd.nist.gov/vuln/detail/CVE-2026-71897) · [CVE-2026-66082](https://nvd.nist.gov/vuln/detail/CVE-2026-66082) · [CVE-2026-66084](https://nvd.nist.gov/vuln/detail/CVE-2026-66084) |
| ToolJet | Affected before 3.16.208, fixed in 3.16.208 | [CVE-2026-82872](https://www.cve.org/CVERecord?id=CVE-2026-82872) · [GHSA-2jhv-482p-4php](https://github.com/ToolJet/ToolJet/security/advisories/GHSA-2jhv-482p-4php) |

The four Apache records list Yeonoh Park among the finders. ToolJet credits `owen050724` as the finder of CVE-2026-82872. [ToolJet’s CVE record](https://github.com/CVEProject/cvelistV5/blob/main/cves/2026/82xxx/CVE-2026-82872.json)

Three other ToolJet disclosures credit `owen050724` as reporter and list `3.21.96-LTS` as unaffected.

| Research topic | Records |
| --- | --- |
| Checking which workspace owns a file | [CVE-2026-137532](https://www.cve.org/CVERecord?id=CVE-2026-137532) · [GHSA-69p8-5h7m-23cm](https://github.com/ToolJet/ToolJet/security/advisories/GHSA-69p8-5h7m-23cm) |
| Exposure of secrets in query metadata, a separate research topic | [CVE-2026-137534](https://www.cve.org/CVERecord?id=CVE-2026-137534) · [GHSA-fh59-qrp9-3r65](https://github.com/ToolJet/ToolJet/security/advisories/GHSA-fh59-qrp9-3r65) |
| Cross-workspace behavior relevant to modeling organization and environment scopes | [CVE-2026-137535](https://www.cve.org/CVERecord?id=CVE-2026-137535) · [GHSA-6c72-fxvv-xp9f](https://github.com/ToolJet/ToolJet/security/advisories/GHSA-6c72-fxvv-xp9f) |

## Related work

Background on object-level authorization and testing approaches. [OWASP API1:2023](https://owasp.org/API-Security/editions/2023/en/0xa1-broken-object-level-authorization/) · [RESTler resource hierarchy checker](https://github.com/microsoft/restler-fuzzer/blob/main/docs/user-guide/Checkers.md#resourcehierarchychecker) · [AuthzTrace](https://pypi.org/project/authztrace/#the-contract)
