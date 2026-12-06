# 연구 배경

[프로젝트 README](../README.ko.md) · [English](research.md)

Misbound는 Yeonoh Park의 공개 취약점 연구에서 출발했다. 연구에서 제기한 질문은 앱이 실제로 읽거나 변경한 객체에 대해 권한을 확인했는지다. 프로젝트 README의 측정값은 이 저장소에 포함된 테스트에서 얻었다.

## 공개 제보

| 프로젝트 | 버전 정보 | 공개 기록 |
| --- | --- | --- |
| Apache DolphinScheduler | 3.4.2에서 영향 확인, 3.4.3에서 수정 | [CVE-2026-57590](https://nvd.nist.gov/vuln/detail/CVE-2026-57590) · [CVE-2026-71897](https://nvd.nist.gov/vuln/detail/CVE-2026-71897) · [CVE-2026-66082](https://nvd.nist.gov/vuln/detail/CVE-2026-66082) · [CVE-2026-66084](https://nvd.nist.gov/vuln/detail/CVE-2026-66084) |
| ToolJet | 3.16.208 미만에 영향, 3.16.208에서 수정 | [CVE-2026-82872](https://www.cve.org/CVERecord?id=CVE-2026-82872) · [GHSA-2jhv-482p-4php](https://github.com/ToolJet/ToolJet/security/advisories/GHSA-2jhv-482p-4php) |

Apache 기록 4건에는 Yeonoh Park이 공동 발견자로, ToolJet의 CVE-2026-82872 기록에는 `owen050724`가 발견자로 기재돼 있다. [ToolJet CVE 기록](https://github.com/CVEProject/cvelistV5/blob/main/cves/2026/82xxx/CVE-2026-82872.json)

아래 ToolJet 기록 3건은 `owen050724`를 제보자로 명시하고, `3.21.96-LTS`를 영향 없는 버전으로 표기한다.

| 연구 주제 | 공개 기록 |
| --- | --- |
| 파일이 어느 워크스페이스에 속하는지 확인하는 문제 | [CVE-2026-137532](https://www.cve.org/CVERecord?id=CVE-2026-137532) · [GHSA-69p8-5h7m-23cm](https://github.com/ToolJet/ToolJet/security/advisories/GHSA-69p8-5h7m-23cm) |
| 쿼리 메타데이터의 비밀값 노출에 관한 별도 연구 | [CVE-2026-137534](https://www.cve.org/CVERecord?id=CVE-2026-137534) · [GHSA-fh59-qrp9-3r65](https://github.com/ToolJet/ToolJet/security/advisories/GHSA-fh59-qrp9-3r65) |
| 조직·환경의 권한 범위를 모델링할 때 참고할 워크스페이스 간 경계 문제 | [CVE-2026-137535](https://www.cve.org/CVERecord?id=CVE-2026-137535) · [GHSA-6c72-fxvv-xp9f](https://github.com/ToolJet/ToolJet/security/advisories/GHSA-6c72-fxvv-xp9f) |

## 관련 자료

객체 수준의 권한 오류와 관련 테스트 방식을 다루는 자료다. [OWASP API1:2023](https://owasp.org/API-Security/editions/2023/en/0xa1-broken-object-level-authorization/) · [RESTler 리소스 계층 검사](https://github.com/microsoft/restler-fuzzer/blob/main/docs/user-guide/Checkers.md#resourcehierarchychecker) · [AuthzTrace](https://pypi.org/project/authztrace/#the-contract)
