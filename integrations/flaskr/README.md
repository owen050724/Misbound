# Pallets Flaskr integration

**English** · [한국어](README.ko.md)

Flaskr is the SQLite blog application maintained in Pallets’ Flask tutorial. Two of its existing blog tests exercise the same edit route as an author and as another signed-in user. This integration executes both original test bodies and observes the application’s author check and the committed post rows. [Upstream application and tests at Flask 3.1.2](https://github.com/pallets/flask/tree/2c1b30d0503cfb064f1cb252e6614a06915a362a/examples/tutorial)

## Run

From the Misbound repository root with Python 3.12:

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r integrations/flaskr/requirements.txt
MISBOUND_FLASKR_OUT=build/flaskr python -m pytest -c integrations/flaskr/pytest.ini -q integrations/flaskr
```

Both pytest runs should pass. Each calls the original `test_update` and `test_author_required` against separate temporary databases. The adapter observes only the POST to the edit route. The upstream test also checks deletion and the index page.

| Original test and observation | Guard and HTTP response | Committed post state | Misbound result |
| --- | --- | --- | --- |
| `test_update` with observation | Checked user 1, allowed, 302 | Author 1. Title `test title → updated`, body cleared | `PASS / SAME_SCOPE / MATCH` |
| `test_author_required` with observation | Checked user 1, denied, 403 | Author 2. All post rows and columns identical before and after | `PASS / DENIED_NO_EFFECT / MATCH` |
| `test_update` with post-request observation omitted | Checked user 1, allowed, 302 | Original test asserts the update. Its post-request state is absent from the Misbound bundle. | `INCONCLUSIVE / EFFECT_MISSING / UNKNOWN` |

Open `build/flaskr/check/report.html` and `build/flaskr/without-observer/check/report.html`. Each run includes `observation.json` with the captured guard result, status and DB snapshots, and `bundle.json` for the CLI. Running each command separately returns 0 and 3 respectively.

```sh
python -m misbound check build/flaskr/bundle.json --out build/flaskr/check
python -m misbound check build/flaskr/without-observer/bundle.json --out build/flaskr/without-observer/check
```

## What the adapter observes

The adapter wraps the real `blog.get_post` during the test. It captures the signed-in user's ID at the ownership check and records whether the function returned or raised `Forbidden`. Around the client’s POST to `/1/update`, it opens fresh read-only SQLite connections before the request and after the response. The DB row supplies the post’s owner. The report keys are namespaced per isolated test because both fixtures use post ID 1. The measured effect covers the fixture's `post` table. The test name and expected decision provide the contract; the HTTP response never supplies the stored effect. [Application check](vendor/flaskr/blog.py) · [Original test cases](vendor/tests/test_blog.py) · [Adapter](test_integration.py)

## Integration size and attribution

| Item | Physical lines | Origin |
| --- | ---: | --- |
| Changes to the existing application and tests | **0** | The 16 vendored files (799 lines including license, templates and fixture data) match their upstream bytes. |
| Test adapter, observers and assertions | **122** | New `test_integration.py` |
| Local test configuration and dependency pins | **6** | New `pytest.ini` (4) and `requirements.txt` (2) |

The new integration and local setup total **128 lines**, including blanks and comments, measured with `wc -l`. Repository-level CI and documentation are counted separately. The upstream copy comes from `examples/tutorial/` at commit `2c1b30d0503cfb064f1cb252e6614a06915a362a`. Copyright 2010 Pallets. The vendored files retain their BSD-3-Clause terms. [Preserved license](vendor/LICENSE.txt)
