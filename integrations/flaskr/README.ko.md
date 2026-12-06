# Pallets Flaskr 연동

[English](README.md) · **한국어**

Flaskr는 Pallets가 Flask 튜토리얼에서 유지보수하는 SQLite 기반 블로그다. 기존 블로그 테스트 두 개가 같은 편집 요청을 서로 다른 사용자로 실행한다. 하나는 글 작성자로 로그인하고, 다른 하나는 글을 쓰지 않은 사용자로 로그인한다. Misbound 연동 코드는 두 원본 테스트를 실행하면서 앱의 작성자 검사 결과와 데이터베이스에 저장된 글을 관찰한다. [Flask 3.1.2의 원본 앱과 테스트](https://github.com/pallets/flask/tree/2c1b30d0503cfb064f1cb252e6614a06915a362a/examples/tutorial)

## 실행하기

Misbound 저장소의 루트에서 Python 3.12로 실행한다.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r integrations/flaskr/requirements.txt
MISBOUND_FLASKR_OUT=build/flaskr python -m pytest -c integrations/flaskr/pytest.ini -q integrations/flaskr
```

pytest는 두 실행 조건 모두에서 통과해야 한다. 각 조건에서 원본 `test_update`와 `test_author_required`는 각각 별도의 임시 데이터베이스를 사용한다. 어댑터의 관찰 범위는 글 편집 요청(POST)이다. 원본 테스트에는 삭제 요청과 목록 페이지를 확인하는 단언도 있다.

| 기존 테스트와 관찰 조건 | 권한 검사와 HTTP 응답 | 요청 후 DB에서 확인한 글 | Misbound 판정 |
| --- | --- | --- | --- |
| `test_update`, DB 관찰 | 사용자 1, 허용, 302 | 작성자는 사용자 1이고 제목은 `test title → updated`로 바뀌었으며 본문은 비었다. | `PASS / SAME_SCOPE / MATCH` |
| `test_author_required`, DB 관찰 | 사용자 1, 거부, 403 | 작성자는 사용자 2이며 요청 전후 모든 글의 모든 열이 동일했다. | `PASS / DENIED_NO_EFFECT / MATCH` |
| `test_update`, 요청 후 관찰 생략 | 사용자 1, 허용, 302 | 원본 테스트는 수정을 확인한다. Misbound 번들에는 요청 후 DB 상태가 없다. | `INCONCLUSIVE / EFFECT_MISSING / UNKNOWN` |

브라우저에서 `build/flaskr/check/report.html`과 `build/flaskr/without-observer/check/report.html`을 연다. 실행별 `observation.json`에는 권한 검사 결과, HTTP 상태 코드, DB의 관찰값이 담기고, `bundle.json`은 CLI의 입력이 된다. 아래 명령을 각각 실행하면 종료 코드는 순서대로 0과 3이다.

```sh
python -m misbound check build/flaskr/bundle.json --out build/flaskr/check
python -m misbound check build/flaskr/without-observer/bundle.json --out build/flaskr/without-observer/check
```

## 어댑터가 관찰하는 값

테스트 중 어댑터는 실제 `blog.get_post` 호출을 감싸서 작성자 검사 시점의 로그인 사용자 ID를 읽고, 함수가 정상 반환했는지 또는 `Forbidden` 예외를 발생시켰는지 기록한다. 클라이언트가 `/1/update`로 POST 요청을 보내기 직전과 응답을 받은 직후에 각각 새 읽기 전용 SQLite 연결을 열어 `post` 테이블을 읽는다. 글 작성자는 DB 행에서 확인한다. 두 테스트의 임시 DB 모두 글 ID 1을 쓰므로 보고서에는 테스트별로 구분되는 객체 키를 부여한다. 사례의 이름과 기대 결정은 무엇을 검증할지 지정하고, 실제 저장 효과는 DB 관찰로 확인한다. [앱의 작성자 검사](vendor/flaskr/blog.py) · [원본 테스트](vendor/tests/test_blog.py) · [어댑터](test_integration.py)

## 연동 변경량과 출처

| 항목 | 줄 수 | 출처 |
| --- | ---: | --- |
| 기존 앱과 테스트 수정 | **0** | 배포에 포함한 원본 파일 16개(라이선스·템플릿·테스트 데이터 포함 799줄)는 원본 커밋과 바이트 단위로 일치한다. |
| 관찰 코드와 단언을 포함한 테스트 어댑터 | **122** | 새로 작성한 `test_integration.py` |
| 로컬 테스트 설정과 의존성 버전 지정 | **6** | 새로 작성한 `pytest.ini` 4줄, `requirements.txt` 2줄 |

연동 코드와 로컬 설정은 `wc -l` 기준으로 빈 줄과 주석을 포함해 총 **128줄**이다. 저장소 수준의 CI 설정과 문서는 따로 집계한다. 원본은 Pallets Flask 커밋 `2c1b30d0503cfb064f1cb252e6614a06915a362a`의 `examples/tutorial/`에서 가져왔다. 원본 파일의 저작권 표기는 Copyright 2010 Pallets이며 BSD-3-Clause 라이선스가 적용된다. [원본 라이선스](vendor/LICENSE.txt)
