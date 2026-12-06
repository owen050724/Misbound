<h1 align="center">Misbound</h1>
<p align="center"><strong>권한을 고친 뒤, 막으려던 편집만 막혔을까?</strong><br>
앱이 실제로 저장한 기록을 읽어 권한 수정 전후를 검증한다.</p>
<p align="center"><a href="README.md">English</a> · <b>한국어</b> · <a href="#바로-실행하기">바로 실행</a> · <a href="#위키-실험">위키 실험</a> · <a href="#내-테스트에-연결하기">연동 방법</a></p>

## 바로 실행하기

저장소 루트에서 **Python 3.11 이상**으로 SQLite 데모를 실행한다. 표준 라이브러리만 사용한다.

```sh
python3 -m misbound demo --engine sqlite --out build/demo
```

브라우저에서 **`build/demo/verify/verification.html`**을 연다. 첫 결과는 **`VERIFIED` · 3/3**이다. 범위 밖 편집은 차단됐고, 소유자와 명시적으로 공유받은 사용자는 계속 편집할 수 있었다.

## 작동 원리

모든 사람의 편집을 막아도 접근 거부 테스트는 통과한다. 그래서 Misbound는 실행 전에 **막아야 할 편집**과 **계속 허용해야 할 편집**을 한 계획에 적는다.

1. **기대 결과를 정한다.** 각 사례에서 누가 어느 객체에 접근하고 그 요청을 허용해야 하는지 기록한다.
2. **실제 요청을 관찰한다.** 테스트는 앱이 어느 범위의 권한을 확인했고 어떤 결정을 내렸는지 기록한다. 쓰기 요청이라면 트랜잭션이 끝난 뒤 해당 객체를 다시 읽는다.
3. **같은 계획으로 대조한다.** 수정 전후 두 실행을 비교한다. 실행에서 빠진 사례도 처음 계획의 전체 건수에 남는다.

## 위키 실험

**django-wiki 0.13.0**에서 한 편집자가 다른 공간의 문서 두 개를 수정할 수 있었다. 공유하려던 문서는 하나였다. 나머지 문서에서 그룹 쓰기 권한을 회수하고 같은 편집을 반복했다. 요청마다 별도 DB 연결로 새 리비전이 실제로 남았는지 확인했다.

| 문서 | 권한 수정 전 | 권한 수정 후 |
| --- | --- | --- |
| 편집자가 소유한 문서 | 저장됨 | 저장됨 |
| 그룹으로 공유받은 문서 | 저장됨 | 저장됨 |
| 편집 권한이 없어야 하는 문서 | 의도와 달리 저장됨 | HTTP 403 · 리비전 유지 |

**기존 테스트가 놓친 것은 무엇일까?** 수정 전에는 원치 않은 편집도 위키의 저장 테스트를 통과했다. 실제로 새 본문이 저장됐기 때문이다. Misbound는 그 저장이 ‘이 문서는 편집할 수 없어야 한다’는 계획과 어긋났음을 잡았다.

권한 수정 후 세 편집을 모두 실행하면 **`VERIFIED` (3/3)**였다. 같은 계획을 두고 공유 편집 테스트 하나만 빼고 다시 실행하자 **`INSUFFICIENT` (2/3)**가 됐다. [두 실행 재현하기](integrations/django_wiki/README.ko.md) · [실제 CI 로그](https://github.com/owen050724/Misbound/actions/runs/47627471168/job/146012110379)

<details>
<summary>세 편집을 모두 실행한 위키 보고서 보기</summary>

![위키 권한 검증 보고서. 수정 전후 모두 증거가 3/3이며, 범위 밖 편집은 실제 저장에서 변경 없는 거부로 바뀌었다.](docs/django-wiki-verify.png)

</details>

## 내 테스트에 연결하기

`Recorder`로 사례를 선언하고, 앱의 최종 권한 결정을 `decision()`에, 요청 후 관찰한 결과를 `observe()`에 기록한다. `export()`를 호출하면 한 번의 실행이 JSON 파일 하나로 저장된다. Flaskr 연동은 응답 직후 SQLite에서 게시물을 다시 읽고, 위키 연동은 편집 후 문서 리비전을 읽는다. [수집기 API](misbound/recorder.py) · [Flaskr 연동 코드](integrations/flaskr/test_integration.py)

위 데모가 생성한 수정 전후 기록으로 검증 명령을 직접 실행할 수 있다.

```sh
python3 -m misbound verify --plan examples/plans/project-edit.json \
  --before build/demo/before.json --after build/demo/after.json \
  --out build/verification
```

| 판정 | CI에서 확인할 내용 |
| --- | --- |
| `VERIFIED` · 0 | 막으려던 편집이 차단됐고, 계속 허용해야 하는 편집도 동작했다. |
| `BLOCKED` · 1 | 위반이나 기능 회귀가 관찰됐다. 보고서에서 해당 사례를 확인한다. |
| `INSUFFICIENT` · 3 | 필수 사례, 관찰 기록 또는 비교할 수 있는 수정 전 증거가 부족하다. |

입력 또는 입출력 오류의 종료 코드는 2다. 검증 범위는 계획에 적힌 사례이며, 판정에는 테스트가 수집한 증거를 사용한다. [위키 검증 계획](integrations/django_wiki/reviewed-plan.json) · [Actions 설정](.github/workflows/misbound.yml)

<details>
<summary>연동에 든 코드와 테스트 명령 보기</summary>

| 연동 대상 | 원본 수정 | 연동 코드·설정 | CI 설정 |
| --- | ---: | ---: | ---: |
| [django-wiki](integrations/django_wiki/README.ko.md) | 0줄 | 547줄 | 57줄 |
| [Pallets Flaskr](integrations/flaskr/README.ko.md) | 0줄 | 128줄 | 30줄 |

연동 분량에는 어댑터, 테스트, 로컬 설정과 검증 계획을 포함한다. 재사용한 코드의 원본과 라이선스는 각 연동 안내서에 정리했다.

```sh
python3 -m unittest discover -s tests -v
python3 -m misbound benchmark --out build/eval
```

</details>

## 기여와 라이선스

Yeonoh Park이 검증 시나리오를 설계하고 Codex의 도움을 받아 수집기, 검증기, 보고서와 CI를 개발했다. 연동에 쓴 원본 앱과 테스트의 출처는 각 연동 안내서에 기재했다. [연구 배경과 공개 제보](docs/research.ko.md) · [Apache-2.0 라이선스](LICENSE)
