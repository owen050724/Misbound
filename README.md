# Misbound

Python CLI · [English](README.en.md) · [Apache-2.0](LICENSE)

Misbound는 **권한을 수정한 뒤 막으려던 편집만 막혔는지** 확인하는 통합 테스트 도구입니다. 예를 들어 읽기 전용 문서의 편집을 막더라도, 소유자와 문서를 공유받은 사용자는 계속 편집할 수 있어야 합니다. Misbound는 이 세 가지 요청을 같은 계획으로 검증합니다.

## 핵심 기능

- **실제 저장 결과 확인** — 앱이 어떤 권한을 검사했는지 기록하고, 요청이 끝난 뒤 DB를 다시 읽어 어느 객체가 바뀌었는지 확인합니다. 앱이 저장에 성공했다고 응답해도 트랜잭션이 롤백됐다면 그 차이가 드러납니다.
- **수정 전후 비교** — 미리 정해 둔 기대 결과와 두 실행을 대조해, 범위 밖 편집이 차단됐는지와 허용해야 할 편집이 유지됐는지를 함께 확인합니다.
- **빠진 테스트 확인** — 계획에 있던 사례가 실행에서 빠지면 어떤 사례의 증거가 부족한지 보고서에 표시합니다.

## 시작하기

Python 3.11 이상을 준비하고, Git으로 저장소를 복제하거나 ZIP을 내려받아 압축을 푸세요. 기본 데모는 Python 표준 라이브러리와 임시 SQLite DB를 사용하므로 **추가 패키지 설치나 환경 변수 설정 없이** 실행할 수 있습니다.

`README.md`가 있는 폴더에서 다음 명령을 실행하세요.

```sh
python3 -m misbound demo \
  --engine sqlite --out build/demo
```

데모를 실행하면 터미널에 판정과 보고서 경로가 출력됩니다. 아래는 데모 데이터로 `verify`를 두 번 실행한 기록을 터미널 에뮬레이터에서 재생해 캡처한 화면입니다. 첫 실행에서는 세 사례를 모두 검증했고, 두 번째 실행에서는 수정 후 공유 편집 테스트가 빠졌습니다.

![세 사례를 모두 확인한 실행은 VERIFIED 3/3, 공유 편집이 빠진 실행은 INSUFFICIENT 2/3으로 표시된 터미널 화면](docs/cli-verify.png)

자세한 결과는 브라우저에서 `build/demo/verify/verification.html`을 열어 확인하세요. 이 파일은 CLI가 생성한 정적 HTML 보고서입니다. 사례별 권한 결정과 저장 결과를 표로 볼 수 있고, 같은 결과를 담은 JSON 파일도 열 수 있습니다. [커밋과 롤백을 비교한 보고서 화면](docs/commit-rollback-report.png)

## 사용 예시

### django-wiki에서 문서 편집 권한 확인하기

django-wiki 0.13.0에서 한 사용자가 문서 세 개를 편집하는 상황을 테스트했습니다. 자기 문서와 그룹으로 공유받은 문서는 편집할 수 있어야 하고, 세 번째 문서는 읽기 전용이어야 합니다. 처음에는 세 번째 문서에도 그룹 쓰기 권한이 켜져 있었습니다. 그 권한 하나만 회수한 뒤 같은 요청을 다시 실행했습니다.

| 편집 대상 | 기존 저장 테스트 (수정 전 → 후) | 실제 편집 결과 (수정 전 → 후) |
| --- | --- | --- |
| 자기 문서 | 통과 → 통과 | 두 실행 모두 새 리비전이 저장됐습니다. |
| 그룹으로 공유받은 문서 | 통과 → 통과 | 두 실행 모두 새 리비전이 저장됐습니다. |
| 읽기 전용이어야 하는 문서 | 통과 → 저장 성공 검사 대상 아님 | 수정 전에는 저장됐습니다. 수정 후에는 HTTP 403이 반환됐고 기존 리비전이 유지됐습니다. |

수정 전에도 위키의 저장 테스트는 통과했습니다. 본문이 실제로 저장됐기 때문입니다. Misbound는 그 저장이 **읽기 전용 문서는 바뀌면 안 된다**는 기대와 어긋났음을 보여 줍니다.

![django-wiki의 HTML 보고서. 수정 전후 세 사례를 모두 확인했고 읽기 전용 문서의 편집만 차단됐습니다.](docs/django-wiki-verify.png)

세 요청을 모두 실행한 결과는 `VERIFIED`(3/3)입니다. 같은 계획으로 수정 후 공유 편집 테스트만 생략하면 `INSUFFICIENT`(2/3)가 됩니다. 나머지 두 사례가 통과해도 공유 편집이 유지됐는지는 확인할 수 없기 때문입니다. [실험 재현 방법](integrations/django_wiki/README.ko.md) · [두 판정이 나온 CI 로그](https://github.com/owen050724/Misbound/actions/runs/47627471168/job/146012110379)

### 한 요청에서 문서 두 개를 함께 편집하기

Wagtail CMS의 **일괄 게시 취소** 기능에서 같은 두 페이지를 선택하고, 하위 페이지 포함 옵션만 바꿔 POST 요청을 한 번씩 보냈습니다. 검증 계획은 두 실행 모두 ‘선택한 두 페이지만 바뀐다’입니다. Misbound는 요청 전후에 별도의 읽기 전용 DB 연결로 전체 페이지를 읽어 실제 변경과 계획을 대조합니다. [검증 계획](integrations/wagtail_bulk/reviewed-plan.json)

| 하위 페이지 포함 | 실제로 게시 취소된 페이지 | `verify` 결과 |
| --- | --- | --- |
| 끔 | 선택한 `page.alpha.first`, `page.alpha.second` | `VERIFIED` (종료 코드 0) |
| 켬 | 선택한 두 페이지와 첫 페이지의 하위 페이지 `page.alpha.child` | `BLOCKED` (종료 코드 1) |

편집자는 하위 페이지의 게시도 취소할 권한이 있습니다. `BLOCKED`는 Wagtail이 옵션대로 처리한 결과가 이번 작업에서 정한 두 페이지의 범위를 넘었다는 뜻입니다. 별도 대조 요청에서는 두 실행 모두 `page.alpha.control`만 게시 취소됐습니다. [Wagtail 실행 방법과 관찰 범위](integrations/wagtail_bulk/README.md) · [기본 SQLite 데모 계획](examples/plans/multi-document-edit.json)

### 내 테스트에 연결하기

1. 누가 어떤 객체를 편집할 수 있어야 하는지 검증 계획에 적으세요. [위키 검증 계획](integrations/django_wiki/reviewed-plan.json)
2. 앱이 검사한 범위와 허용·거부 결정을 `Recorder.decision()`에 기록하세요. 요청이 끝나면 별도 DB 연결로 결과를 읽어 `observe()`에 전달하고, `export()`로 수정 전후 기록을 각각 JSON 파일로 저장하세요. [수집기 API](misbound/recorder.py)
3. 두 기록을 같은 계획으로 검증하세요. 아래 명령은 앞에서 실행한 SQLite 데모의 파일을 그대로 사용합니다.

```sh
python3 -m misbound verify \
  --plan examples/plans/project-edit.json \
  --before build/demo/before.json \
  --after build/demo/after.json \
  --out build/verification
```

CI에서는 `verify`의 종료 코드로 결과를 구분할 수 있습니다. **0**은 검증 통과, **1**은 위반 또는 기능 회귀, **2**는 입력 또는 입출력 오류, **3**은 증거 부족입니다. 전체 명령 목록은 `python3 -m misbound --help`로 확인하세요.

일괄 편집을 검증할 때는 `expected_writes`에 바뀌어야 할 문서 ID를 미리 적으세요. 요청 뒤에는 실제로 바뀐 문서 ID **전체**를 `changed_objects`에 기록하세요. 변경 목록 전체를 확인할 수 없으면 관찰을 생략하세요. 이 경우 결과는 `INSUFFICIENT`입니다.

## 폴더 구조

| 경로 | 내용 |
| --- | --- |
| `misbound/` | CLI, 증거 수집기, 판정 로직, 보고서 생성기 |
| `examples/` · `schemas/` | 검증 계획과 입력 데이터 예시, 증거 파일의 JSON 스키마 |
| `integrations/` | 기존 앱 테스트에 Misbound를 연결한 코드와 실행 안내 |
| `tests/` · `evaluation/` | 회귀 테스트, 벤치마크 입력과 기대 결과 |
| `ci/` · `.github/workflows/` | CI용 증거 수집 코드와 GitHub Actions 설정 |
| `docs/` | 실행 화면과 연구 배경 문서 |

## 기여 방법 및 라이선스

판정이 예상과 다르다면 **실행한 명령, 기대한 결과, 실제 결과**를 이슈(Issue)에 남겨 주세요. 코드를 수정했다면 저장소 루트에서 `python3 -m unittest discover -s tests -v`로 기본 테스트를 실행한 뒤, 풀 리퀘스트(Pull Request)에 어떤 사례를 확인했는지 적어 주세요. [이슈 등록](https://github.com/owen050724/Misbound/issues) · [테스트와 CI 설정](.github/workflows/misbound.yml)

Yeonoh Park이 검증 시나리오를 설계했습니다. 아래 연동에서는 각 프로젝트의 앱과 기존 테스트를 사용했습니다. 원본 커밋, 재사용한 파일과 라이선스는 각 안내서에서 확인할 수 있습니다.

| 연동 및 원본 출처 | 원본 수정 | 연동 코드·설정·테스트 | CI 설정 |
| --- | ---: | ---: | ---: |
| [django-wiki](integrations/django_wiki/README.ko.md) | 0줄 | 547줄 | 57줄 |
| [Pallets Flaskr](integrations/flaskr/README.ko.md) | 0줄 | 128줄 | 30줄 |

Misbound 본체는 Apache-2.0 라이선스로 배포합니다. [연구 배경과 공개 제보](docs/research.ko.md) · [Apache-2.0 라이선스](LICENSE)
