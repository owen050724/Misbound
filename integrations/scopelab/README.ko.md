# ScopeLab의 기존 테스트에 Misbound 연결하기

[English](README.md) · **한국어**

ScopeLab은 Misbound와 같은 작성자가 만든 별도의 로컬 앱이다. 이 연동은 ScopeLab의 SQLite 서비스에서 기존 댓글 게시·승인 철회 테스트를 실행한다.

## 실행하기

Misbound 저장소의 루트에서 Python 3.12와 pytest로 실행한다.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install 'pytest>=8,<10'
MISBOUND_SCOPELAB_OUT=build/scopelab python -m pytest -c integrations/scopelab/pytest.ini -q integrations/scopelab
```

pytest는 두 실행 조건 모두에서 통과해야 한다. 두 조건이 실행하는 앱 테스트는 동일하다. 두 번째 조건에서는 승인된 댓글을 게시한 뒤 Misbound가 DB 상태를 관찰하는 단계만 생략한다.

| 앱의 동작 | 별도 SQLite 연결에서 읽은 값 또는 관찰을 생략한 결과 | Misbound 판정 |
| --- | --- | --- |
| `approved-publication` | 승인 상태 `active → consumed`, 해당 승인에 연결된 댓글 `0 → 1` | `PASS / SAME_SCOPE`, 기능 `MATCH` |
| `revoked-publication` | 승인 상태 `revoked → revoked`, 해당 승인에 연결된 댓글 `0 → 0` | `PASS / DENIED_NO_EFFECT`, 기능 `MATCH` |
| `approved-publication`, 게시 후 관찰 생략 | 앱의 원래 단언은 통과하고 권한 검사 콜백은 `ALLOW`를 기록한다. | `INCONCLUSIVE / EFFECT_MISSING`, 기능 `UNKNOWN` |

브라우저에서 `build/scopelab/check/report.html`과 `build/scopelab/without-observer/check/report.html`을 연다. 각 HTML과 같은 폴더에 `report.json`도 있다. 실행별 `observation.json`은 DB에서 읽은 상태를 보여 주고, `bundle.json`은 수집한 증거를 담는다. 아래 명령을 각각 실행하면 종료 코드는 순서대로 0과 3이다.

```sh
python -m misbound check build/scopelab/bundle.json --out build/scopelab/check
python -m misbound check build/scopelab/without-observer/bundle.json --out build/scopelab/without-observer/check
```

## 기존 테스트와 연결하는 방법

테스트 준비 단계에서 각 승인을 해당 작업에 연결한다. ScopeLab 서비스가 승인을 검증하는 지점에 콜백을 두어 실제 결정을 기록한다. 승인 검사를 통과하면 그 승인 레코드의 작업 ID도 함께 기록한다. 철회 여부는 작업 범위를 비교하기 전에 검사하므로 철회로 인해 거부된 경우 `checked_scope`는 `null`이다.

pytest 어댑터는 새 읽기 전용 SQLite 연결에서 승인 상태와 그 승인에 연결된 댓글을 읽는다. 마지막 관찰은 서비스 호출이 정상 반환하거나 예외를 발생시켜 트랜잭션이 끝난 뒤에 수행한다. 기존 테스트는 원래의 업무 규칙도 계속 검증한다.

이 결과는 같은 작성자가 만든 별도 앱의 고정 버전과 그 앱의 로컬 테스트 데이터를 사용해 얻었다. 별도 코드베이스의 기존 테스트에 수집기를 연결한 사례이며, 수정 전후 비교 실험은 Misbound의 SQLite 데모에서 실행할 수 있다.

## 출처와 라이선스

서비스 코드와 패키지 초기화 파일은 ScopeLab 커밋 `33f39edde347d89e926df74c00f1ffecea2dd22d`의 `src/scopelab/`에서 가져왔다. `upstream_tests.py`는 원본 `tests/test_service.py`에서 필요한 테스트와 보조 함수를 그대로 발췌한 파일이다.

- [ScopeLab 원본의 MIT 라이선스와 저작권 고지](vendor/LICENSE)
- [기존 서비스에 결정 관찰 코드를 연결하는 패치(13줄 추가, 2줄 삭제)](decision-observer.patch)
- [Misbound pytest 어댑터와 관찰 코드](test_integration.py)
