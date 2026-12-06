# Misbound

[English](README.md) · 버전 0.2.3

Misbound는 앱이 권한을 확인한 범위와 통합 테스트에서 실제로 읽거나 변경한 객체의 소속을 대조한다. 권한 수정 전후에 같은 테스트를 실행하면 범위 밖 편집은 차단됐는지, 소유자와 공유받은 사용자는 계속 편집할 수 있는지 확인할 수 있다.

## 데모 실행

저장소 루트에서 Python 3.11 이상으로 아래 명령을 실행한다. 데모는 표준 라이브러리와 임시 SQLite 데이터베이스만 사용한다.

```sh
python3 -m misbound demo --engine sqlite --out build/demo
```

브라우저에서 **`build/demo/commit-rollback/experiment.html`**을 연다. 앱은 두 번 모두 저장에 성공했다고 응답한다. 별도 연결로 DB를 읽어 보면 커밋한 경우에만 리비전이 0에서 1로 올라가고, 롤백한 경우에는 0에 머문다.

![동일한 저장 성공 응답을 받았지만 커밋과 롤백 후 DB 리비전이 달라진 모습을 보여 주는 Misbound 보고서](docs/commit-rollback-report.png)

## 기존 테스트가 놓친 편집

django-wiki 0.13.0에서 한 편집자는 다른 공간의 문서 두 개에 그룹 쓰기 권한을 가지고 있었다. 공유하려던 문서는 하나였다. 잘못 부여한 권한 하나를 회수하고, 각 요청에서 기존 저장 테스트의 결과와 DB에 남은 리비전을 비교했다.

| 문서 | 기존 저장 테스트 · 수정 전 → 후 | Misbound가 확인한 결과 · 수정 전 → 후 |
| --- | --- | --- |
| 소유 문서 | 통과 → 통과 | 두 번 모두 새 리비전이 생겼다. 소유자는 계속 편집할 수 있다. |
| 명시적으로 공유한 문서 | 통과 → 통과 | 두 번 모두 새 리비전이 생겼다. 그룹 구성원은 계속 편집할 수 있다. |
| 권한 범위 밖 문서 | 통과 → 요청이 거부돼 적용 대상 아님 | 의도치 않은 리비전 생성 → HTTP 403, 기존 리비전 유지. `MISMATCH → MATCH` |

기존 테스트는 범위 밖 문서도 실제로 저장됐기 때문에 통과했다. Misbound는 그 저장이 ‘거부해야 한다’는 정책과 어긋난 점을 잡았다. 다른 연동 사례인 Pallets Flaskr에서는 독립적인 DB 관찰을 생략하자 저장 테스트가 통과해도 Misbound는 근거가 부족하다는 뜻의 `UNKNOWN`을 기록했다. [django-wiki 검증 결과](integrations/django_wiki/README.ko.md) · [Flaskr 검증 결과](integrations/flaskr/README.ko.md)

| 연동 대상 | 원본 수정 | 연동에 추가한 줄 수¹ | CI 설정 |
| --- | ---: | ---: | ---: |
| django-wiki | 0줄 | 445줄 | 43줄 |
| Pallets Flaskr | 0줄 | 128줄 | 30줄 |

¹ 연동 코드, 테스트, 로컬 설정을 포함한다. 원본에서 가져온 파일과 문서는 각 연동 안내서에서 별도로 구분했다.

## CI에서 사용하기

앱의 최종 권한 결정을 `Recorder.decision`에, 요청 후 관찰한 결과를 `Recorder.observe`에 기록한다. `check`는 한 번의 실행을 판정하고, `compare`는 수정 전후를 비교하며, `verify`는 미리 검토한 계획의 모든 사례가 검증됐는지 확인한다. 실제 예시 PR에서 공유 편집 테스트를 빼자 남은 두 건은 통과했지만, 계획은 세 건을 요구했으므로 최종 판정은 증거 부족이었다. [수집기](misbound/recorder.py) · [검증 계획 예시](examples/plans/project-edit.json) · [테스트가 누락된 CI 실행](https://github.com/owen050724/Misbound/actions/runs/47624199442/job/146001879624)

<details>
<summary>데모 데이터로 검증 명령 실행하기</summary>

```sh
python3 -m misbound check build/demo/after.json --out build/check
python3 -m misbound compare build/demo/before.json build/demo/after.json --out build/diff
python3 -m misbound verify --plan examples/plans/project-edit.json --before build/demo/before.json --after build/demo/after.json --out build/verification
```

기본 테스트는 `python3 -m unittest discover -s tests -v`로 실행한다. 예제 10건의 판정을 미리 정한 정답과 비교하려면 `python3 -m misbound benchmark --out build/eval`을 실행한다. [벤치마크 정답](evaluation/labels.csv) · [CI 설정](.github/workflows/misbound.yml)

</details>

## 기여와 라이선스

Yeonoh Park이 검증 시나리오를 설계했고, Codex의 도움을 받아 수집기, 범위·동작 판정, 보고서와 CI를 구현했다. 연동에 사용한 앱과 원본 테스트의 출처는 각 연동 안내서에 기재했다. Misbound 본체의 라이선스는 Apache-2.0이다. [라이선스](LICENSE) · [연동별 출처와 저작권 고지](integrations/) · [연구 배경과 공개 제보 기록](docs/research.ko.md)
