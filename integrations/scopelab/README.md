# Misbound in existing ScopeLab tests

**English** · [한국어](README.ko.md)

ScopeLab is a separate local application by the same project author. The integration runs its existing comment publication and approval revocation tests against the application's SQLite service.

## Run the integration

From the Misbound repository root, use Python 3.12 and pytest.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install 'pytest>=8,<10'
MISBOUND_SCOPELAB_OUT=build/scopelab python -m pytest -c integrations/scopelab/pytest.ini -q integrations/scopelab
```

Both test parameters should pass. The second parameter deliberately omits the observer for the approved publication while running the same two application tests.

| Application case | State read from separate SQLite connections | Misbound result |
| --- | --- | --- |
| `approved-publication` | Approval `active → consumed`, linked comments `0 → 1` | `PASS / SAME_SCOPE`, behavior `MATCH` |
| `revoked-publication` | Approval `revoked → revoked`, linked comments `0 → 0` | `PASS / DENIED_NO_EFFECT`, behavior `MATCH` |
| `approved-publication` with the observer omitted | The application's original assertions pass again and the authorization callback reports `ALLOW` | `INCONCLUSIVE / EFFECT_MISSING`, behavior `UNKNOWN` |

Open `build/scopelab/check/report.html` and `build/scopelab/without-observer/check/report.html`. Their directories also contain `report.json`. Each run's `observation.json` shows the database states, and its `bundle.json` contains the recorded evidence. To verify the expected command exit codes directly, run these two commands separately. They return 0 and 3, respectively.

```sh
python -m misbound check build/scopelab/bundle.json --out build/scopelab/check
python -m misbound check build/scopelab/without-observer/bundle.json --out build/scopelab/without-observer/check
```

## How the tests are connected

The fixture associates each test's approval with its parent task. A local callback records the decision at ScopeLab's approval validation point. Success includes the task ID from the approved record. Revocation is evaluated before comparing the task scope, so the denial has a null checked scope. The pytest adapter reads the approval and its linked comment state in new read-only SQLite connections. It waits until the service call has returned or raised to read the final state. The existing tests keep their original business assertions.

The results cover one checkout of a same-author application and use that application's local fixtures. This demonstrates integration with existing tests in a separate codebase. The Misbound SQLite repair demo supplies the before/after experiment.

## Origin and license

The vendored service and package initializer come from ScopeLab commit `33f39edde347d89e926df74c00f1ffecea2dd22d`, in `src/scopelab/`. `upstream_tests.py` contains an excerpt of the original `tests/test_service.py`. The selected test and helper definitions are unchanged.

- [Vendored source and preserved MIT notice](vendor/LICENSE)
- [Decision observer patch, 13 lines added and 2 removed in the existing service](decision-observer.patch)
- [Misbound pytest adapter and observation code](test_integration.py)
