# Misbound

Python CLI · [English](README.md) · [Apache-2.0](LICENSE)

Misbound는 **권한 변경 전후에 같은 편집 요청을 실행한 기록**을 비교하는 통합 테스트 도구다. 예를 들어 읽기 전용 문서의 편집을 차단한 뒤에도 사용자는 자신이 소유한 문서와 그룹을 통해 공유받은 문서를 계속 편집할 수 있어야 한다. Misbound는 세 요청에서 앱이 내린 권한 결정과 실제로 저장된 결과를 같은 검증 계획과 대조한다.

## 핵심 기능

- **저장 결과 확인** — 앱이 검사한 권한을 기록하고, 요청이 끝난 뒤 DB를 다시 읽어 어떤 객체가 바뀌었는지 확인한다. 앱의 응답이 같더라도 DB에 남은 변경을 보면 실제 커밋과 롤백을 구분할 수 있다.
- **수정 전후 비교** — 권한 변경 전후의 실행 결과를 미리 정한 기대값과 대조한다. 범위 밖의 편집이 차단되었는지, 허용해야 할 편집은 계속 가능한지를 함께 살핀다.
- **누락된 테스트 확인** — 계획에 포함된 사례를 실행하지 않은 경우, 어느 사례의 기록이 빠졌는지 보고서에 표시한다.

## 시작하기

Python 3.11 이상에서 실행할 수 있다. 먼저 Git으로 저장소를 복제하거나 ZIP 파일을 내려받아 압축을 푼다. 기본 데모는 Python 표준 라이브러리와 임시 SQLite DB를 사용하므로 **추가 패키지 설치나 환경 변수 설정 없이** 실행할 수 있다. Wagtail의 두 판정을 재현하려면 릴리스의 **Assets**에 있는 재현용 ZIP을 받는다. 소스코드, 관찰 기록, 오프라인 재현 스크립트가 들어 있다. [최신 릴리스](https://github.com/owen050724/Misbound/releases/latest)

`README.md`가 있는 폴더에서 다음 명령을 실행한다.

```sh
python3 -m misbound demo --engine sqlite --out build/demo
```

Windows PowerShell에서는 Python 런처로 다음 명령을 실행한다.

```powershell
py -3 -m misbound demo --engine sqlite --out build/demo
```

데모를 실행하면 터미널에 판정 결과와 보고서 경로가 표시된다. 아래 화면은 데모 데이터로 `verify`를 두 번 실행한 기록을 터미널 에뮬레이터에서 재생해 캡처한 것이다. 첫 번째 실행에는 세 사례가 모두 포함되었다. 두 번째 실행에서는 권한 변경 후 공유 문서의 편집 테스트를 생략하였다.

![세 사례를 모두 확인한 실행은 VERIFIED 3/3, 공유 편집이 빠진 실행은 INSUFFICIENT 2/3으로 표시된 터미널 화면](docs/cli-verify.png)

브라우저에서 `build/demo/verify/verification.html`을 열면 CLI가 생성한 정적 HTML 보고서를 볼 수 있다. 보고서에는 각 요청의 허용·거부 여부와 실제 저장 결과가 표로 정리되어 있다. 같은 결과를 담은 JSON 파일도 보고서에서 열 수 있다. [커밋과 롤백을 비교한 보고서 화면](docs/commit-rollback-report.png)

## 사용 예시

### django-wiki에서 문서 편집 권한 확인하기

django-wiki 0.13.0에서 한 사용자가 세 문서를 각각 편집하는 경우를 살펴보았다. 검증 계획에서는 사용자가 소유한 문서와 그룹을 통해 공유받은 문서의 편집을 허용하고, 세 번째 문서는 읽기 전용으로 두었다. 초기 설정에서는 세 번째 문서에도 그룹 쓰기 권한이 있었다. 이 문서의 그룹 쓰기 권한만 회수한 뒤 같은 편집 요청을 다시 보냈다.

| 편집 대상 | 기존 저장 테스트 (수정 전 → 후) | 실제 편집 결과 (수정 전 → 후) |
| --- | --- | --- |
| 사용자가 소유한 문서 | 통과 → 통과 | 수정 전후 모두 새 리비전이 저장되었다. |
| 그룹을 통해 공유받은 문서 | 통과 → 통과 | 수정 전후 모두 새 리비전이 저장되었다. |
| 읽기 전용이어야 하는 문서 | 통과 → 저장 성공 검사 대상에서 제외 | 수정 전에는 새 리비전이 저장되었다. 수정 후에는 앱이 HTTP 403을 반환했고 기존 리비전이 유지되었다. |

세 번째 문서의 본문도 실제로 저장되었으므로, 수정 전 위키의 저장 테스트는 통과하였다. 같은 결과를 검증 계획과 대조하면 **읽기 전용으로 두기로 한 문서에 변경이 저장되었다**는 점을 확인할 수 있다.

![django-wiki의 HTML 보고서. 수정 전후 세 사례의 기록이 모두 있고, 권한 변경 후 읽기 전용 문서의 편집만 차단된 결과](docs/django-wiki-verify.png)

세 요청을 모두 실행했을 때 판정은 `VERIFIED`(3/3)였다. 검증 계획은 그대로 두고 수정 후 공유 문서의 편집 테스트만 생략했을 때는 `INSUFFICIENT`(2/3)였다. 나머지 두 요청의 결과만으로는 공유 문서를 계속 편집할 수 있는지 판단할 수 없기 때문이다. [실험 재현 방법](integrations/django_wiki/README.ko.md) · [두 판정이 나온 CI 로그](https://github.com/owen050724/Misbound/actions/runs/47642363431/job/146059404143)

### 한 요청에서 문서 두 개를 함께 편집하기

Wagtail CMS의 **일괄 게시 취소** 기능에서 같은 두 페이지를 선택한 뒤, ‘하위 페이지 포함’ 옵션만 바꾸어 각 조건에서 POST 요청을 한 번씩 보냈다. 검증 계획에는 선택한 두 페이지만 바뀌어야 한다고 명시하였고, 두 조건에 같은 계획을 적용하였다. 실제로 어느 페이지가 바뀌었는지 확인하기 위해 요청 전후에 별도의 읽기 전용 DB 연결로 전체 페이지를 조회하였다. [검증 계획](integrations/wagtail_bulk/reviewed-plan.json)

| 하위 페이지 포함 | 실제로 게시 취소된 페이지 | `verify` 결과 |
| --- | --- | --- |
| 끔 | 선택한 `page.alpha.first`, `page.alpha.second` | `VERIFIED` (종료 코드 0) |
| 켬 | 선택한 두 페이지와 첫 페이지의 하위 페이지 `page.alpha.child` | `BLOCKED` (종료 코드 1) |

아래 터미널 화면에서 `BLOCKED` 판정과 함께 계획에 없던 변경 대상으로 `page.alpha.child`가 표시된다.

![Wagtail verify 실행 화면. 예상하지 않은 변경 대상 page.alpha.child와 종료 코드 1이 표시된다](docs/wagtail-verify-terminal.png)

이 실험에서 편집자는 하위 페이지의 게시를 취소할 권한도 가지고 있었고, Wagtail은 두 요청 모두에 HTTP 302를 반환하였다. 옵션을 켠 경우 Wagtail은 하위 페이지까지 게시를 취소하였다. `BLOCKED`는 이때 실제 변경이 검증 계획에서 정한 두 페이지의 범위를 벗어났음을 뜻한다. 별도의 대조 요청에서 게시가 취소된 페이지는 두 조건 모두 `page.alpha.control` 하나였다. [Wagtail 실행 방법과 관찰 범위](integrations/wagtail_bulk/README.md) · [두 판정이 나온 CI 로그](https://github.com/owen050724/Misbound/actions/runs/47642363431/job/146059404091) · [기본 SQLite 데모 계획](examples/plans/multi-document-edit.json)

### 내 테스트에 연결하기

1. 어떤 사용자가 어느 객체를 편집할 수 있어야 하는지 검증 계획에 명시한다. [위키 검증 계획](integrations/django_wiki/reviewed-plan.json)
2. 앱이 검사한 범위와 요청의 허용·거부 여부를 `Recorder.decision()`에 기록한다. 요청이 끝나면 별도의 DB 연결로 저장 결과를 읽어 `observe()`에 전달한다. 수정 전후에 각각 `export()`를 호출해 두 실행의 기록을 별도의 JSON 파일로 저장한다. [수집기 API](misbound/recorder.py)
3. 두 실행의 기록을 같은 계획과 대조한다. 다음 명령은 앞서 실행한 SQLite 데모에서 생성한 파일을 사용한다.

```sh
python3 -m misbound verify \
  --plan examples/plans/project-edit.json \
  --before build/demo/before.json \
  --after build/demo/after.json \
  --out build/verification
```

CI에서는 `verify`의 종료 코드로 판정 결과를 구분할 수 있다. **0**은 검증 통과, **1**은 위반 또는 기능 회귀, **2**는 입력 또는 입출력 오류, **3**은 증거 부족을 뜻한다. 전체 명령 목록은 `python3 -m misbound --help`로 확인할 수 있다.

검증 계획에 없던 테스트에서 위반이 확인된 경우에도 `BLOCKED`가 반환된다. 터미널에 해당 테스트 ID와 `SCOPE_MISMATCH` 같은 구체적인 판정 사유가 표시된다. Windows에서는 `python3` 대신 `py -3`을 사용하고, 각 줄 끝의 `\`를 빼고 `verify` 명령을 한 줄로 입력한다.

일괄 편집을 검증할 때는 `expected_writes`에 바뀌어야 할 문서의 ID를 미리 기록한다. 요청이 끝나면 실제로 바뀐 문서의 ID **전체**를 `changed_objects`에 기록한다. 전체 목록을 확인할 수 없는 경우에는 관찰 기록을 생략한다. 이 예제에서 해당 기록을 생략하면 판정은 `INSUFFICIENT`가 된다.

저장소 루트에서 `python3 -m unittest discover -s tests -v`를 실행하면 기본 테스트 결과를 확인할 수 있다. [CI 설정](.github/workflows/misbound.yml)

## 폴더 구조

| 경로 | 내용 |
| --- | --- |
| `misbound/` | CLI, 증거 수집기, 판정 로직, 보고서 생성기 |
| `examples/` · `schemas/` | 검증 계획과 입력 데이터 예시, 증거 파일의 JSON 스키마 |
| `integrations/` | 기존 앱 테스트에 Misbound를 연결한 코드와 실행 안내 |
| `tests/` · `evaluation/` | 회귀 테스트, 벤치마크 입력과 기대 결과 |
| `ci/` · `.github/workflows/` | CI용 증거 수집 코드와 GitHub Actions 설정 |
| `docs/` | 실행 화면과 연구 배경 문서 |

## 출처와 라이선스

검증 시나리오는 Yeonoh Park이 설계하였다. django-wiki와 Flaskr 연동에는 원본 앱과 기존 테스트를 사용하였다. Wagtail 연동은 배포 패키지에 포함된 관리자 기능을 호출한다. 각 안내서에는 원본 커밋과 라이선스, Misbound에서 작성한 부분을 명시하였다.

함께 배포하는 ScopeLab 테스트 자료에는 원본 MIT 고지를 포함하였다. 원본 커밋과 가져온 파일은 연동 문서에 기록하였다. [ScopeLab 연동과 출처](integrations/scopelab/README.ko.md)

| 연동 및 원본 출처 | 원본 수정 | 연동 코드·설정·테스트 | CI 설정 |
| --- | ---: | ---: | ---: |
| [django-wiki](integrations/django_wiki/README.ko.md) | 0줄 | 547줄 | 57줄 |
| [Pallets Flaskr](integrations/flaskr/README.ko.md) | 0줄 | 128줄 | 30줄 |
| [Wagtail](integrations/wagtail_bulk/README.md) | 0줄 | 339줄 | 33줄 |

Misbound 본체는 Apache-2.0 라이선스로 배포한다. [연구 배경과 공개 제보](docs/research.ko.md) · [Apache-2.0 라이선스](LICENSE)
