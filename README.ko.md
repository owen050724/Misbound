# Misbound 0.2.3

[English](README.md) · **한국어**

**멀티테넌트 앱을 위한 계층 기반 권한 테스트.** Misbound는 앱이 권한을 확인한 범위와 통합 테스트에서 실제로 읽거나 변경한 객체의 소속을 대조하는 Python 도구다.

프로젝트 A의 편집자는 A 안의 작업을 수정할 수 있다. 그런데 권한 검사는 A를 보고 실제 변경은 B에 속한 작업에 기록된다면? 권한 검사와 저장이 각각 성공해도 둘 사이의 연결이 틀렸다. 이런 소속 불일치(CWE-863)가 Misbound의 출발점이다. 개발자는 기존 통합 테스트에서 앱의 최종 결정과 실행 후 관찰한 값을 제공한다. 리뷰어는 수정이 잘못된 변경을 막았는지, 정상 편집과 명시적 공유도 계속 동작하는지 확인한다.

## 바로 실행하기

저장소를 내려받거나 소스 ZIP을 푼 뒤 `README.md`가 있는 폴더에서 실행한다. 기본 데모는 Python 3.11 이상의 표준 라이브러리와 임시 SQLite 데이터베이스를 사용한다.

```sh
python3 -m misbound demo --engine sqlite --out build/demo
```

명령이 끝나면 **`build/demo/commit-rollback/experiment.html`을 브라우저에서 연다.** macOS에서는 `open build/demo/commit-rollback/experiment.html`로 열 수 있다. 실행과 CI 자동화는 CLI가 맡고, 결과는 브라우저에서 읽는 독립 HTML 파일과 기계 판독용 JSON으로 저장한다.

![실제 커밋·롤백 실험의 HTML 보고서. 같은 허용 결정 이후 DB 수정 번호가 각각 1과 0으로 나타난다.](docs/commit-rollback-report.png)

위 화면은 데모가 생성한 HTML을 WebKit 브라우저에서 직접 촬영했다. 앱은 두 실행에서 모두 `ALLOW / saved`를 반환한다. 트랜잭션이 끝난 후 다른 DB 연결로 읽은 수정 번호는 커밋에서 **0 → 1**(`MATCH`), 롤백에서 **0 → 0**(`MISMATCH`)이다. 이 관찰을 빼면 두 경우 모두 기능 판정은 `UNKNOWN`이다.

## 기존 앱 테스트에 연결한 결과

### django-wiki · 두 공간에서 소유자 편집과 그룹 공유 검증

django-wiki 0.13.0은 문서를 URL 트리로 구성하고 문서별로 Django 그룹에 쓰기 권한을 부여할 수 있다. 연동 테스트는 문서 세 개를 만든다. 검토한 정책은 편집자가 `alpha/`의 자기 문서와 `beta/`에서 공유받은 문서를 수정하도록 허용하고, `beta/`의 나머지 문서는 그대로 보존하도록 정한다. 수정 전에는 이 마지막 문서에도 그룹 쓰기가 허용돼 있다. 수정 후에는 해당 문서의 그룹 쓰기만 끈다. 두 실행의 django-wiki 코드와 편집자는 같다. [고정한 django-wiki 소스](https://github.com/django-wiki/django-wiki/tree/ef97d373718a7118ee7bd83b81ad9d2e671caa66) · [원본 편집 회귀 테스트](https://github.com/django-wiki/django-wiki/blob/ef97d373718a7118ee7bd83b81ad9d2e671caa66/tests/core/test_views.py#L620-L639)

원본 `EditViewTestsWebTest.test_edit_save`는 저장 성공 화면의 본문과 메시지를 확인한 뒤, 실제 본문과 리비전 번호 증가를 검사한다. CI에서는 원본 테스트를 원래 조건인 루트 문서에서도 실행한다. 아래 비교에서는 편집 가능한 각 하위 문서에 원본 테스트 본문을 실행했다. 별도의 읽기 전용 데이터베이스 연결로 같은 POST 전후의 리비전을 조회했다. 접근을 거부해야 하는 경우에는 편집 요청을 직접 보내 HTTP 403을 확인했다.

| 편집 대상 | 원본 저장 성공 단언, 수정 전 → 후 | 같은 요청에서 Misbound가 관찰한 결과, 수정 전 → 후 | 검토한 정책과의 일치 여부 |
| --- | --- | --- | --- |
| 자기 문서 `alpha/owner/` | 통과 → 통과 | 두 실행 모두 HTTP 302. 요청한 본문이 저장되고 리비전이 1 → 2로 증가했다. | `MATCH → MATCH` · `STABLE_MATCH` |
| 공유 문서 `beta/shared/` | 통과 → 통과 | 그룹 구성원의 편집이 두 실행 모두 HTTP 302. 본문이 저장되고 리비전이 1 → 2로 증가했다. | `MATCH → MATCH` · `STABLE_MATCH` |
| 범위 밖 문서 `beta/outside/` | 그룹 쓰기를 허용한 상태에서 통과 → 거부된 요청에는 저장 성공 단언 적용 대상 없음 | 수정 전 HTTP 302, 리비전 1 → 2. 수정 후 HTTP 403, 리비전 1과 본문이 유지됐다. | `MISMATCH → MATCH` · `RECOVERED` |

앱의 `Article.can_write`는 문서 자체의 권한을 확인한다. 그래서 범위 밖 문서가 저장된 경우에도 검사한 문서와 바뀐 문서가 같으면 Misbound의 범위 판정은 `PASS / SAME_SCOPE`가 된다. 이때 그 문서를 보존해야 한다는 검토 정책과의 일치 여부는 `MISMATCH`다. 정책 비교 시에는 문서 URL 상위 경로와 그룹 쓰기 설정도 확인한다. 또한 요청마다 루트·공간 두 곳을 포함한 문서 여섯 개 전체의 현재 리비전 ID와 리비전 개수를 검사한다.

저장소 루트에서 django-wiki용 Python 3.12 가상환경을 별도로 만들어 실행한다.

```sh
python3.12 -m venv .venv-wiki
. .venv-wiki/bin/activate
python -m pip install -r integrations/django_wiki/requirements.txt
python -m integrations.django_wiki.run --out build/django-wiki
python -m integrations.django_wiki.policy build/django-wiki
python -m misbound compare build/django-wiki/before/bundle.json build/django-wiki/after/bundle.json --out build/django-wiki/diff
```

`build/django-wiki/diff/diff.html`을 열면 문서 세 건의 수정 전후 결과를 비교할 수 있다. `build/django-wiki/` 아래 `policy-comparison.json`에는 최종 판정이 기록된다. `before/`와 `after/`에는 각각 사례별 보고서(`check/report.html`), 앱에서 관찰한 값(`observation.json`), Misbound 입력(`bundle.json`)이 생성된다. CI는 범위 밖 편집이 저장된 수정 전 실행의 종료 코드가 1이고 수정 후에는 0인지 확인한다.

| 연동 작업 | 추가한 실제 줄 수 |
| --- | ---: |
| 업스트림 앱 및 기존 테스트 수정 | 0 |
| Django 앱 설정, 편집 요청, DB 관찰 및 URL 연결 (`run.py`, `urls.py`) | 226 |
| 수정 전후 정책 검증 (`policy.py`) | 143 |
| 정책 검증기 테스트 7건 (`test_policy.py`) | 73 |
| 의존성 버전 고정 (`requirements.txt`) | 3 |
| **연동 코드·테스트·의존성 합계** | **445** |
| GitHub Actions 작업, 별도 집계 | 43 |
| 업스트림 테스트 발췌본 및 호출용 코드, 별도 집계 | 24 |

빈 줄과 주석을 포함해 셌다. 발췌 파일 24줄은 원본 테스트 코드 18줄과 출처 표기·모듈 불러오기·클래스 선언·빈 줄 6줄로 구성된다. 문서, 업스트림 라이선스 674줄, 실행 결과물은 집계에서 제외했다. [연동 소스와 설정 방법](integrations/django_wiki/README.ko.md)

### Pallets의 Flaskr 블로그

Flaskr는 Pallets가 유지보수하는 Flask의 튜토리얼 블로그 앱이다. Flask 3.1.2에 포함된 `test_update`와 `test_author_required`를 실행해, 작성자의 편집이 데이터베이스에 남는지와 다른 사용자의 요청을 거부한 뒤 같은 글이 보존되는지를 검사한다. [사용한 Flaskr 소스](https://github.com/pallets/flask/tree/2c1b30d0503cfb064f1cb252e6614a06915a362a/examples/tutorial)

| 기존 테스트와 조건 | 앱 응답과 DB에서 확인한 결과 | Misbound의 판정 |
| --- | --- | --- |
| `test_update` · 글 작성자가 수정 | HTTP 302. 1번 글 제목이 `test title → updated`로 바뀌고 작성자는 그대로였다. | `PASS / SAME_SCOPE` · `MATCH` |
| `test_author_required` · 다른 사용자가 수정 시도 | HTTP 403. 요청자는 1번 사용자, 작성자는 2번 사용자였다. 별도 연결로 확인한 글의 모든 열이 요청 전후 동일했다. | `PASS / DENIED_NO_EFFECT` · `MATCH` |
| `test_update` · 편집 후 DB 관찰만 끔 | 원래 테스트의 단언은 통과하고 HTTP 302를 받았다. Misbound가 읽을 편집 후 상태는 없다. | `INCONCLUSIVE / EFFECT_MISSING` · `UNKNOWN` |

**연동 변경량**은 Flaskr 앱과 원래 테스트의 수정 **0줄**, 새로 작성한 테스트 어댑터 **122줄**, pytest 설정 **4줄**, 의존성 목록 **2줄**이다. 합계 **128줄**은 빈 줄·주석을 포함한 연동 파일의 물리적 줄 수다. 배포에 포함한 업스트림 원본 16개(799줄), 문서와 GitHub Actions는 이 합계에서 제외했다. PR과 push에서 이 연동을 실행하는 CI 작업은 별도로 30줄 추가했다. 이 사례는 작성자 한 단계의 소속 관계를 검사한다. 여러 테넌트·프로젝트의 계층과 명시적 공유는 SQLite 데모에서 따로 확인한다. [연동 소스와 변경량 산정 방법](integrations/flaskr/README.ko.md) · [실제 Flaskr 판정 화면](docs/flaskr-case-report.png)

저장소 루트에서 Python 3.12 가상환경을 만들고 아래와 같이 실행한다.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r integrations/flaskr/requirements.txt
MISBOUND_FLASKR_OUT=build/flaskr python -m pytest -c integrations/flaskr/pytest.ini -q integrations/flaskr
```

`build/flaskr/check/report.html`에서 정상·거부 사례를, `build/flaskr/without-observer/check/report.html`에서 관찰을 뺀 결과를 확인할 수 있다.

### ScopeLab

같은 작성자가 먼저 개발한 별도 앱의 댓글 게시·승인 철회 테스트를 연결했다. 승인된 게시에서는 승인 상태가 `active → consumed`로 바뀌고 댓글이 0개에서 1개가 된다. 철회 후에는 승인이 `revoked`로 유지되고 댓글이 0개다. 게시 후 관찰을 생략하면 원래 앱 단언은 통과하고 Misbound는 `UNKNOWN`을 기록한다. [연동 코드·원본 출처](integrations/scopelab/README.ko.md)

위 Python 3.12 환경에서 다음 명령을 실행한 뒤 `build/scopelab/check/report.html`을 연다.

```sh
MISBOUND_SCOPELAB_OUT=build/scopelab python -m pytest -c integrations/scopelab/pytest.ini -q integrations/scopelab
```

## 보호 범위와 기능을 함께 판정하는 방법

1. 테스트를 실행하기 전에 정책, 객체와 상위 범위의 관계, 성공 또는 거부가 예상되는 사례를 선언한다. 공유를 허용한 경우에는 행위자·객체·정책이 일치하는 예외를 함께 기록한다.
2. 앱의 최종 권한 검사에서 실제 결정과 검사한 범위를 기록한다. 쓰기 테스트에서는 트랜잭션이 끝난 시점에 독립적으로 DB를 읽어 영향을 받은 객체를 식별한다.
3. `check`는 객체의 계층을 따라 검사 범위와 관찰 범위를 대조한다. 보안 판정(`PASS / VIOLATION / INCONCLUSIVE`)과 기대 기능의 충족 여부(`MATCH / MISMATCH / UNKNOWN`)를 나란히 보여 준다. 모든 편집을 막으면 보안상 거부는 성공해도 정상 기능의 회귀가 드러난다.
4. `compare`는 수정 전후 개별 사례의 변화를 보여 준다. `verify`는 미리 검토한 계획에서 요구한 사례 전체를 분모로 삼는다. 현재 제공하는 수정 검증은 범위 밖 쓰기 한 건을 막고 정상 편집·공유 대조군을 보존하는 경우에 맞춰져 있다.

![공유 테스트가 빠진 실제 수정 검증 보고서. 계획이 요구한 사례와 두 실행의 관찰 수를 대조한다.](docs/missing-share-report.png)

| SQLite 데모 시나리오 | 확인된 결과 | 보고서 (모두 `build/demo/` 아래) |
| --- | --- | --- |
| 범위 밖 편집만 차단 | `VERIFIED`, 3/3. 정상 편집과 공유 유지 | `verify/verification.html` |
| 모든 편집을 거부 | `BLOCKED`, 정상 기능 2건 회귀 | `diff-deny-all/diff.html` |
| 테스트가 실행됐지만 효과 관찰 누락 | `INSUFFICIENT`, 사례 선언 3/3, 증거 2/3 | `verify-observer-missing/verification.html` |
| 수정 전후 모두 같은 공유 테스트 누락 | `INSUFFICIENT`, 사례 선언과 증거 모두 2/3 | `verify-case-missing/verification.html` |

### 현재 프로젝트에서 재사용하기

`Recorder`에 정책과 객체를 선언하고, 앱의 결정 기록과 테스트의 관찰을 각각 `decision`, `observe`로 전달한 뒤 `export`한다. 테넌트마다 같은 로컬 ID를 쓰는 앱은 객체 키에 테넌트를 포함한다. 한 번의 실행에서 얻은 증거 파일이 번들이다. 다음 명령은 위 데모가 실제로 만든 번들에 바로 실행할 수 있다. [수집기](misbound/recorder.py) · [번들 스키마](schemas/misbound-bundle-v2.schema.json) · [검토 계획 예시](examples/plans/project-edit.json)

```sh
python3 -m misbound check build/demo/after.json --out build/check
python3 -m misbound compare build/demo/before.json build/demo/after.json --out build/diff
python3 -m misbound verify --plan examples/plans/project-edit.json \
  --before build/demo/before.json --after build/demo/after.json --out build/verification
```

종료 코드 `0`은 요구 조건 충족, `1`은 확인된 위반·기능 불일치·회귀, `2`는 입력 또는 입출력 오류, `3`은 증거 부족 또는 비교 불가다. v1 번들의 기존 CLI 계약도 유지한다.

## 테스트·벤치마크·CI

```sh
python3 -m unittest discover -s tests -v
python3 -m misbound benchmark --out build/eval
```

기본 테스트는 45개다. 사전에 라벨을 정한 합성 사례 10건의 보안 판정은 `PASS` 5건, `VIOLATION` 2건, `INCONCLUSIVE` 3건으로 라벨과 모두 일치했다. 이 중 3건은 판단 유보다. 권한 결정의 존재 여부만 확인하는 단순 기준선은 위반 2건을 놓쳤다. 이 수치는 포함된 합성 사례에 대한 결과다. [평가 입력과 라벨](evaluation/labels.csv)

PR에서는 후보 커밋이 증거를 만들고, 별도 러너가 기준 커밋의 검증기·승인 계획·비교 기준으로 그 증거를 판정한다. 과거 0.2.1의 실제 GitHub Actions에서 정상 후보는 3/3으로 통과했다. 공유 테스트와 후보 쪽 계획을 함께 줄인 PR은 자체 `check=0`이었지만, 기준 계획을 적용하자 이전 3/3·이후 2/3으로 `verify=3`이 나왔다. 기준을 고정한 뒤에도 관찰기의 정확성은 앱의 기록과 테스트 설계에 달려 있다. [워크플로](.github/workflows/misbound.yml) · [정상 PR 로그](https://github.com/owen050724/Misbound/actions/runs/47624166554/job/146001799309) · [누락 PR 로그](https://github.com/owen050724/Misbound/actions/runs/47624199442/job/146001879624)

## 연구 배경과 공개 제보 기록

Yeonoh Park (`owen050724`)의 공개 취약점 연구에서 프로젝트가 출발했다. 아래는 문제 설정에 참고한 제보 기록이다. 이 README의 실행 결과와 수치는 저장소에 포함된 테스트에서 측정했다.

| 프로젝트 | CVE | 영향 버전 | 수정 버전 |
| --- | --- | --- | --- |
| Apache DolphinScheduler | [CVE-2026-57590](https://nvd.nist.gov/vuln/detail/CVE-2026-57590) | 3.4.2 | 3.4.3 |
| Apache DolphinScheduler | [CVE-2026-71897](https://nvd.nist.gov/vuln/detail/CVE-2026-71897) | 3.4.2 | 3.4.3 |
| Apache DolphinScheduler | [CVE-2026-66082](https://nvd.nist.gov/vuln/detail/CVE-2026-66082) | 3.4.2 | 3.4.3 |
| Apache DolphinScheduler | [CVE-2026-66084](https://nvd.nist.gov/vuln/detail/CVE-2026-66084) | 3.4.2 | 3.4.3 |
| ToolJet | [CVE-2026-82872](https://www.cve.org/CVERecord?id=CVE-2026-82872) ([vendor advisory](https://github.com/ToolJet/ToolJet/security/advisories/GHSA-2jhv-482p-4php)) | < 3.16.208 | 3.16.208 |

Apache 4건의 공개 기록은 Yeonoh Park을 공동 발견자 중 한 명으로 명시한다. ToolJet의 CVE-2026-82872 기록은 `owen050724`를 발견자로 명시한다. [ToolJet CVE 기록](https://github.com/CVEProject/cvelistV5/blob/main/cves/2026/82xxx/CVE-2026-82872.json)

### 그 밖의 공개 제보

아래 ToolJet 제보 3건은 모두 `owen050724`를 제보자로 기재하고 `3.21.96-LTS`를 영향 없는 버전으로 표시한다.

| CVE | 공급사 공지 | Misbound와의 관련성 |
| --- | --- | --- |
| [CVE-2026-137532](https://www.cve.org/CVERecord?id=CVE-2026-137532) | [GHSA-69p8-5h7m-23cm](https://github.com/ToolJet/ToolJet/security/advisories/GHSA-69p8-5h7m-23cm) | 파일이 해당 워크스페이스 소속인지 확인하는 문제로, 객체 소속을 판정하는 비교 사례다. |
| [CVE-2026-137534](https://www.cve.org/CVERecord?id=CVE-2026-137534) | [GHSA-fh59-qrp9-3r65](https://github.com/ToolJet/ToolJet/security/advisories/GHSA-fh59-qrp9-3r65) | 쿼리 메타데이터의 비밀값 노출에 대한 별도 연구다. |
| [CVE-2026-137535](https://www.cve.org/CVERecord?id=CVE-2026-137535) | [GHSA-6c72-fxvv-xp9f](https://github.com/ToolJet/ToolJet/security/advisories/GHSA-6c72-fxvv-xp9f) | 워크스페이스 간 경계와 관련된 동작은 향후 조직·환경 계층을 모델링할 때 참고할 수 있다. |

## 구현 범위와 출처

| 구분 | 기여와 사용 범위 |
| --- | --- |
| Misbound | Yeonoh Park이 연구 문제와 검증 시나리오를 정하고 Codex를 코드·테스트·문서 작성에 활용했다. 객체 계층과 공유 예외 모델, 결정·효과 수집기, 수정 검증, 보고서 및 CI를 이 프로젝트에서 구현했다. |
| django-wiki | 위키 서비스, 문서·그룹 권한 모델과 편집 회귀 테스트는 업스트림 프로젝트에서 제공한다. 이 프로젝트에서는 테스트용 권한 설정, 독립적인 리비전 관찰, 검토 정책 비교를 추가했다. [원본 프로젝트](https://github.com/django-wiki/django-wiki/tree/ef97d373718a7118ee7bd83b81ad9d2e671caa66) |
| Pallets Flaskr | Flaskr 서비스와 기존 회귀 테스트의 원저작자는 Pallets 및 기여자다. 이번 작업에서 Misbound 연동과 효과 관찰을 추가했다. [업스트림 출처와 변경 내역](integrations/flaskr/README.ko.md) |
| ScopeLab | 기존 서비스와 테스트는 같은 작성자의 별도 프로젝트에서 가져왔다. 결정 관찰 지점·독립 DB 조회·증거 검증은 Misbound 연동 때 추가했다. [원본 커밋·패치와 MIT 고지](integrations/scopelab/README.ko.md) |

객체 수준 권한 오류 분류와 관련 테스트 방식은 다음 자료에서 확인할 수 있다. [OWASP API1:2023](https://owasp.org/API-Security/editions/2023/en/0xa1-broken-object-level-authorization/) · [RESTler Resource Hierarchy Checker](https://github.com/microsoft/restler-fuzzer/blob/main/docs/user-guide/Checkers.md#resourcehierarchychecker) · [AuthzTrace](https://pypi.org/project/authztrace/#the-contract)

## 라이선스

Misbound 본체는 Apache-2.0, 포함한 ScopeLab 소스와 테스트는 MIT, Flaskr 코드는 BSD-3-Clause로 배포된다. [Misbound 라이선스](LICENSE) · [ScopeLab 고지](integrations/scopelab/vendor/LICENSE) · [Flaskr BSD-3-Clause 고지](integrations/flaskr/vendor/LICENSE.txt)

연동에 사용하는 django-wiki는 의존성으로 설치하며, 저장소에는 원본 편집 회귀 테스트의 발췌본이 포함돼 있다. 업스트림 소스에는 GPL-3.0-or-later가 명시돼 있다. [포함된 테스트 발췌본](integrations/django_wiki/vendor/save_regression.py) · [포함된 GPL 본문](integrations/django_wiki/vendor/COPYING) · [원본 저작권과 라이선스](https://github.com/django-wiki/django-wiki/blob/ef97d373718a7118ee7bd83b81ad9d2e671caa66/src/wiki/__init__.py)
