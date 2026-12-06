# Misbound

**권한을 수정한 뒤, 누가 어느 문서를 실제로 편집할 수 있는지 검증한다.**

모든 편집을 막아도 접근 거부 테스트는 통과한다. 하지만 문서 소유자까지 편집하지 못하면 수정은 실패다. Misbound는 차단할 편집과 계속 허용할 소유·공유 편집을 한 계획으로 검증하는 Python CLI다. 앱의 권한 결정과 요청 후 DB에서 읽은 결과를 대조한다.

[English](README.md) · [바로 실행](#바로-실행) · [django-wiki 검증 결과](#django-wiki-검증-결과) · [CI에 연결하기](#ci에-연결하기)

![django-wiki 문서 편집 기록으로 생성한 Misbound HTML 검증 보고서](docs/django-wiki-verify.png)

## 바로 실행

저장소 루트에서 Python 3.11 이상으로 SQLite 데모를 실행한다. 표준 라이브러리와 임시 데이터베이스만 사용한다.

```sh
python3 -m misbound demo --engine sqlite --out build/demo
```

브라우저에서 **`build/demo/verify/verification.html`**을 열면 편집 세 건의 수정 전후 결과가 나온다. 같은 데모의 `build/demo/commit-rollback/experiment.html`에서는 앱이 두 번 모두 “저장 성공”을 반환해도 커밋한 요청에서만 DB 리비전이 증가하는 모습을 볼 수 있다.

## django-wiki 검증 결과

한 편집자가 자기 문서 하나와 그룹으로 공유받은 문서 하나를 편집할 수 있다. 그런데 세 번째 문서에도 그룹 쓰기 권한이 잘못 부여됐다. django-wiki 0.13.0에서 그 권한 하나만 회수한 뒤 편집을 다시 실행하고, 요청마다 별도 DB 연결로 리비전을 읽었다.

| 편집 대상 | 기존 저장 테스트 · 수정 전 → 후 | Misbound가 관찰한 결과 |
| --- | --- | --- |
| 자기 문서 | 통과 → 통과 | 수정 전후 모두 새 리비전이 생겼다. |
| 그룹으로 공유받은 문서 | 통과 → 통과 | 수정 전후 모두 새 리비전이 생겼다. |
| 편집 권한 범위 밖 문서 | 통과 → 요청이 거부돼 적용 대상 아님 | 수정 전에는 의도치 않은 리비전이 생겼다. 수정 후에는 HTTP 403을 반환하고 리비전이 유지됐다. |

**세 편집을 모두 실행하면 `VERIFIED` (3/3).** 기존 저장 테스트는 범위 밖 편집도 실제로 저장됐으므로 통과했다. Misbound는 수정 전의 정책 불일치와 수정 후의 정책 일치를 각각 확인했다.

**공유 편집을 빼면 `INSUFFICIENT` (2/3).** 같은 계획과 수정 전 기록을 두고 수정 후 실행에서 공유 편집 테스트만 생략했다. 세 번째 사례를 검증할 근거가 없어 CLI가 종료 코드 3을 반환한다.

[위키 실험 재현](integrations/django_wiki/README.ko.md) · [세 사례의 검증 계획](integrations/django_wiki/reviewed-plan.json) · [GitHub Actions 실행 기록](https://github.com/owen050724/Misbound/actions/workflows/misbound.yml)

## CI에 연결하기

1. **계획을 정한다.** 수정 후 차단할 편집과, 계속 허용해야 할 소유·공유 편집을 지정한다.
2. **수정 전후를 실행한다.** 앱이 검사한 권한 범위를 기록하고 요청 후 실제로 영향을 받은 객체를 독립적으로 읽는다. 수정 전후 기록을 각각 파일로 내보낸다. [수집기 API](misbound/recorder.py)
3. **`python3 -m misbound verify`로 판정한다.** CLI는 HTML과 JSON을 생성한다. `VERIFIED`는 검증 통과(종료 코드 0), `BLOCKED`는 확인된 위반이나 회귀(1), `INSUFFICIENT`는 증거 부족(3)이다. 입력 오류는 종료 코드 2다. [CI 설정](.github/workflows/misbound.yml)

<details>
<summary>연동에 필요한 코드와 원본 출처</summary>

| 연동 대상과 출처 | 원본 수정 | 연동에 추가한 줄 수 | CI 설정 |
| --- | ---: | ---: | ---: |
| [django-wiki](integrations/django_wiki/README.ko.md) | 0줄 | 547줄 | 57줄 |
| [Pallets Flaskr](integrations/flaskr/README.ko.md) | 0줄 | 128줄 | 30줄 |

연동 분량에는 수집 코드, 테스트, 로컬 설정과 검증 계획이 포함된다. 가져온 원본 파일은 각 안내서에 따로 표시했다.

</details>

## 기여와 라이선스

Yeonoh Park이 검증 시나리오를 설계했고, Codex의 도움을 받아 수집기·검증기·보고서·CI를 개발했다. 연동에 사용한 앱과 원본 테스트는 각 연동 안내서에 출처를 밝혔다. [Apache-2.0 라이선스](LICENSE) · [연구 배경과 공개 제보](docs/research.ko.md)
