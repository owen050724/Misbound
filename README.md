# Misbound

Python CLI · [English](README.en.md) · [Apache-2.0](LICENSE)

권한 수정 전후에 **누가 무엇을 바꿨는지** 검사하는 통합 테스트 도구다. 앱의 허용·거부 결정과 요청이 끝난 뒤 DB에 남은 기록을 대조한다. 범위 밖 쓰기를 막으면서 소유자와 공유받은 사용자의 편집은 유지했는지 한 번에 확인할 수 있다.

## 실행과 화면

저장소 루트에서 Python 3.11 이상으로 실행한다. 기본 데모는 표준 라이브러리와 임시 SQLite DB를 사용한다.

```sh
python3 -m misbound demo \
  --engine sqlite --out build/demo
```

**터미널**에서 `verify`를 실행하면 판정, 증거가 있는 사례 수, 보고서 경로가 텍스트로 출력되고 명령이 끝난다. 아래 화면은 데모 데이터로 실행한 두 번의 출력을 터미널 에뮬레이터에 재생해 캡처한 것이다.

![CLI 검증 결과. 세 사례를 모두 실행하면 VERIFIED, 공유 편집이 빠지면 INSUFFICIENT로 표시된다.](docs/cli-verify.png)

**브라우저**에서 `build/demo/verify/verification.html`을 열면 사례별 판정과 근거를 표로 읽을 수 있다. 명령 실행이 끝난 뒤 생성되는 정적 보고서이며, 같은 결과를 JSON으로 여는 링크가 있다. [커밋과 롤백을 비교한 보고서 화면](docs/commit-rollback-report.png)

## 실행 사례 · django-wiki

**문서 세 개에서 그룹 권한 하나만 바꿨다.** django-wiki 0.13.0의 편집자가 자기 문서와 그룹 공유 문서를 계속 편집할 수 있어야 했다. 세 번째 문서는 읽기 전용이어야 했지만, 수정 전에는 위키의 저장 테스트까지 통과했다. 실제로 본문이 저장됐기 때문이다.

| 편집 요청 | 기존 저장 테스트 · 수정 전 → 후 | 요청 후 확인한 결과 · 수정 전 → 후 |
| --- | --- | --- |
| 자기 문서 | 통과 → 통과 | 새 리비전 저장 → 저장 |
| 그룹으로 공유받은 문서 | 통과 → 통과 | 새 리비전 저장 → 저장 |
| 읽기 전용이어야 하는 문서 | 통과 → 거부되어 저장 성공 검사 대상 아님 | 새 리비전 저장 → HTTP 403, 기존 리비전 유지 |

![django-wiki에서 생성한 HTML 보고서. 세 사례의 증거가 있고, 읽기 전용 문서는 실제 저장에서 변경 없는 거부로 바뀌었다.](docs/django-wiki-verify.png)

세 요청을 모두 실행한 결과는 `VERIFIED`(3/3)다. 같은 계획을 두고 수정 후 공유 편집 테스트만 생략하면 `INSUFFICIENT`(2/3)가 된다. 다른 두 테스트가 통과해도 공유 문서를 여전히 편집할 수 있는지는 알 수 없기 때문이다. [실험 재현 방법](integrations/django_wiki/README.ko.md) · [두 판정이 나온 CI 로그](https://github.com/owen050724/Misbound/actions/runs/47627471168/job/146012110379)

## 내 테스트에 적용하기

1. **기대 결과를 정한다.** 누가 어떤 객체를 편집할 수 있어야 하는지 계획에 적는다. [위키 검증 계획](integrations/django_wiki/reviewed-plan.json)
2. **증거를 수집한다.** `Recorder.decision()`에 앱이 검사한 범위와 결정을 기록한다. 별도 DB 연결에서 읽은 결과를 `observe()`에 기록하고 `export()`로 수정 전후 JSON을 각각 저장한다. [수집기 API](misbound/recorder.py)
3. **같은 계획으로 검증한다.** 아래 명령은 위 SQLite 데모가 만든 파일로 바로 실행할 수 있다.

```sh
python3 -m misbound verify \
  --plan examples/plans/project-edit.json \
  --before build/demo/before.json \
  --after build/demo/after.json \
  --out build/verification
```

`verify`의 종료 코드는 **0** 검증 통과, **1** 위반·회귀 확인, **2** 입력·입출력 오류, **3** 증거 부족이다. 전체 명령 목록은 `python3 -m misbound --help`로 확인한다.

## 구현 범위와 출처

Yeonoh Park이 검증 시나리오를 설계했다. Misbound는 증거 수집기, 판정 로직, 보고서 생성기와 CI 검증을 제공한다. 아래 연동은 각 프로젝트의 앱과 기존 테스트를 사용한다.

| 연동 및 원본 출처 | 원본 수정 | 연동 코드·설정·테스트 | CI 설정 |
| --- | ---: | ---: | ---: |
| [django-wiki](integrations/django_wiki/README.ko.md) | 0줄 | 547줄 | 57줄 |
| [Pallets Flaskr](integrations/flaskr/README.ko.md) | 0줄 | 128줄 | 30줄 |

Misbound 본체는 Apache-2.0으로 배포한다. 재사용한 코드의 원본 커밋과 라이선스는 각 연동 안내서에 기재했다. [연구 배경과 공개 제보](docs/research.ko.md) · [테스트와 CI 설정](.github/workflows/misbound.yml)
