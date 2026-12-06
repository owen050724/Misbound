# django-wiki의 두 공간에서 편집 권한 검증하기

[English](README.md) · **한국어**

관리자가 django-wiki 0.13.0에서 문서 하나의 그룹 쓰기 설정을 바꿨을 때 다른 문서의 편집도 영향을 받는지 검사한다. 편집자는 `alpha/owner/`를 소유하며, `writers` 그룹의 구성원으로서 `beta/shared/`도 편집할 수 있다. `beta/outside/`는 이 사용자에게 읽기만 허용하기로 한 문서다. 초기 설정에서는 이 문서에도 그룹 쓰기가 켜져 있다. 수정 후에는 해당 문서의 `group_write`만 끈다. 두 실행 모두 같은 앱 버전, 데이터베이스 구조, 문서 트리와 그룹 멤버십을 사용한다. [검증에 사용한 django-wiki 버전](https://github.com/django-wiki/django-wiki/tree/ef97d373718a7118ee7bd83b81ad9d2e671caa66)

## 실행

Misbound 저장소 루트에서 Python 3.12로 실행한다.

```sh
python3.12 -m venv .venv-wiki
. .venv-wiki/bin/activate
python -m pip install -r integrations/django_wiki/requirements.txt
python -m integrations.django_wiki.run --out build/django-wiki
WIKI=build/django-wiki
PLAN=integrations/django_wiki/reviewed-plan.json
python -m misbound verify --plan "$PLAN" --before "$WIKI/before/bundle.json" \
  --after "$WIKI/after/bundle.json" --out "$WIKI/verify"
python -m integrations.django_wiki.policy build/django-wiki
python -m misbound compare build/django-wiki/before/bundle.json build/django-wiki/after/bundle.json --out build/django-wiki/diff
python -m unittest integrations.django_wiki.test_policy -v
```

`build/django-wiki/diff/diff.html`을 열면 세 문서의 수정 전후 결과를 한눈에 비교할 수 있다. `build/django-wiki/` 아래 `before/check/report.html`과 `after/check/report.html`을 열면 각 문서의 판정을 볼 수 있다. 두 디렉터리의 `observation.json`에는 앱 응답과 권한 결정, DB에서 읽은 값이 있다. `bundle.json`은 Misbound 명령에 사용하는 입력이다. `policy-comparison.json`은 정상 편집과 공유 편집이 유지됐는지, 범위 밖 편집이 차단됐는지, 실제 문서 계층과 저장 결과가 의도한 정책과 일치하는지를 종합한다.

### 공유 테스트를 빼고 같은 계획으로 검증하기

공통 `verify`의 판정은 `VERIFIED`(종료 코드 0)이고 수정 전후 모두 3/3이다. `build/django-wiki/verify/verification.html`에서 문서별 결과를 볼 수 있다. 미리 검토한 계획은 범위 밖 문서에 실제 쓰기가 일어난 상태(검사 대상은 맞아 `SAME_SCOPE`, 거부 정책과 어긋나 `MISMATCH`)에서 거부와 저장 효과 없음으로 바뀌어야 한다고 정한다. 소유자와 그룹 구성원의 편집은 두 실행에서 모두 성공해야 한다. `policy.py`는 앱 고유의 그룹 권한과 리비전 관찰값을 검사한다. [검증 계획](reviewed-plan.json)

위 명령을 실행한 셸에서 공유 문서는 그대로 두고 수정 후의 공유 편집 테스트만 생략한다.

```sh
python -m integrations.django_wiki.run --phase after --omit-shared --out "$WIKI/after-missing-shared"
python -m misbound verify --plan "$PLAN" --before "$WIKI/before/bundle.json" \
  --after "$WIKI/after-missing-shared/bundle.json" --out "$WIKI/verify-missing-shared"
```

두 번째 명령은 `INSUFFICIENT`(종료 코드 3)를 반환한다. `build/django-wiki/verify-missing-shared/verification.html`에는 누락된 사례가 `shared-edit`로 표시된다. 수정 전 증거는 3/3이고 수정 후 증거는 2/3이다. CI는 이 종료 코드와 두 보고서의 판정, 그리고 같은 계획과 수정 전 기록을 사용했는지 검사한다.

## 실행에서 확인한 값

| 문서 | 원본 저장 성공 테스트, 수정 전 → 후 | 같은 POST의 응답 및 DB 조회 | Misbound 동작 판정, 수정 전 → 후 |
| --- | --- | --- | --- |
| 자기 문서 `alpha/owner/` | 통과 → 통과 | 두 실행 모두 HTTP 302, 리비전 1 → 2 | `MATCH → MATCH` |
| 공유 문서 `beta/shared/` | 통과 → 통과 | 두 실행 모두 HTTP 302, 리비전 1 → 2 | `MATCH → MATCH` |
| 읽기 전용으로 지정한 `beta/outside/` | 통과 → 거부된 편집에는 적용 대상 없음 | 수정 전 HTTP 302, 리비전 1 → 2. 수정 후 HTTP 403, 리비전 1 유지 | `MISMATCH → MATCH` |

## 원본 테스트와 Misbound가 각각 확인한 것

저장을 허용한 다섯 요청에는 업스트림의 `test_edit_save` 본문을 그대로 실행한다. 원본 테스트가 루트 문서를 조회하는 자리에 검사할 하위 문서를 연결한다. 드라이버는 해당 URL에서 실제 편집 폼을 채우고 저장한 뒤 리디렉션을 따른다. 원본 테스트는 화면의 새 본문과 성공 메시지, 저장된 리비전의 본문, 리비전 번호가 1 증가했는지를 확인한다. CI는 고정한 업스트림 체크아웃에서 루트 문서를 대상으로 수정하지 않은 원본 테스트도 별도로 실행한다. [원본 편집 테스트](https://github.com/django-wiki/django-wiki/blob/ef97d373718a7118ee7bd83b81ad9d2e671caa66/tests/core/test_views.py#L620-L645) · [CI 설정](../../.github/workflows/misbound.yml)

수정 후 범위 밖 문서에는 편집 폼에 접근할 수 없어, 동일한 제목·본문·요약과 현재 리비전 ID를 담아 편집 요청을 직접 보낸다. 원본 테스트는 저장 성공만 검사하므로 표에서 이 요청을 적용 대상 없음으로 표시했다. 연동 코드는 앱의 편집 권한 검사인 `Article.can_write`를 호출하고 검사한 문서·사용자·반환값을 기록한다. 요청 전후에 별도의 읽기 전용 SQLite 연결로 대상 문서의 제목·본문·현재 리비전을 조회한다. 루트, 공간 2곳, 하위 문서 3개 모두의 현재 리비전 ID와 리비전 개수도 확인해 다른 문서에 기록이 생기면 실패한다. [편집 처리 코드](https://github.com/django-wiki/django-wiki/blob/ef97d373718a7118ee7bd83b81ad9d2e671caa66/src/wiki/views/article.py#L251) · [요청의 권한 검사](https://github.com/django-wiki/django-wiki/blob/ef97d373718a7118ee7bd83b81ad9d2e671caa66/src/wiki/decorators.py#L160) · [문서 권한 모델](https://github.com/django-wiki/django-wiki/blob/ef97d373718a7118ee7bd83b81ad9d2e671caa66/src/wiki/core/permissions.py#L45-L66)

요청 여섯 건 모두 앱이 실제 대상 문서의 권한을 확인했으므로 Misbound의 범위 판정은 `PASS`다. 설정 오류는 **기대 동작과의 비교**에서 드러난다. 범위 밖 문서의 초기 쓰기 결정은 `ALLOW`였고 의도한 정책은 `DENY`여서 `MISMATCH`다. 설정 수정 후에는 `DENY`와 저장 효과 없음이 함께 관찰돼 `MATCH`가 된다. 이 결과는 로컬 테스트 문서에서 관리자가 설정한 공유 권한을 검증한 것이다. [관찰 코드](run.py) · [검토 정책 및 수정 전후 비교](policy.py)

## 구현 분량과 출처

| 연동 작업 | 줄 수 |
| --- | ---: |
| 업스트림 앱과 원본 테스트 수정 | 0 |
| Django 설정, 편집 요청, DB 관찰 및 URL 연결 (`run.py`, `urls.py`) | 234 |
| 정책 비교 (`policy.py`) | 143 |
| 회귀 테스트 7건 (`test_policy.py`) | 73 |
| 공통 검증 보고서 테스트 (`test_verify_reports.py`) | 63 |
| 검토한 계획 (`reviewed-plan.json`) | 31 |
| 의존성 버전 고정 (`requirements.txt`) | 3 |
| **연동 코드·테스트·계획·의존성 합계** | **547** |
| GitHub Actions 작업, 별도 집계 | 57 |
| 원본 테스트 발췌 파일, 별도 집계 | 24 |

빈 줄과 주석을 포함한 실제 줄 수다. 문서·라이선스 본문·생성된 보고서는 집계에서 제외했다.

테스트 발췌 파일은 24줄이다. django-wiki의 `test_edit_save` 메서드 18줄을 그대로 포함하며, 나머지 6줄은 출처 표기·모듈 불러오기·클래스 선언·빈 줄이다. 업스트림 GPL v3 라이선스 본문을 함께 제공한다. 실행기와 정책 비교 코드는 이 프로젝트에서 작성했다. [발췌한 테스트](vendor/save_regression.py) · [업스트림 라이선스](vendor/COPYING) · [원본 프로젝트 메타데이터](https://github.com/django-wiki/django-wiki/blob/ef97d373718a7118ee7bd83b81ad9d2e671caa66/pyproject.toml)
