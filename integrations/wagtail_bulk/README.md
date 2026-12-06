# Verify Wagtail’s bulk unpublish action

Wagtail CMS 7.2.1 lets an editor unpublish several pages with one request. This integration calls the existing admin action through Django’s test client and checks the committed page changes on a separate SQLite connection. The same two page IDs go to Wagtail in every bulk request. [Wagtail bulk action](https://github.com/wagtail/wagtail/blob/ea118e70f73a8e16c52433cece793f04661e51f8/wagtail/admin/views/pages/bulk_actions/unpublish.py#L7-L51) · [Misbound plan](reviewed-plan.json)

## Run from the Misbound repository root

Use Python 3.12. The runner creates its own disposable database for each run.

```sh
python3.12 -m venv .venv-wagtail
. .venv-wagtail/bin/activate
python -m pip install -r integrations/wagtail_bulk/requirements.txt
OUT=build/wagtail-bulk
PLAN=integrations/wagtail_bulk/reviewed-plan.json
python -m integrations.wagtail_bulk.run --out "$OUT"
python -m misbound verify --plan "$PLAN" --before "$OUT/before.json" \
  --after "$OUT/after.json" --out "$OUT/verify"
python -m misbound verify --plan "$PLAN" --before "$OUT/before.json" \
  --after "$OUT/extra.json" --out "$OUT/verify-extra"
```

The first `verify` returns `VERIFIED` (exit code 0). The second returns `BLOCKED` (exit code 1) and identifies `page.alpha.child` as an unexpected write. Open `build/wagtail-bulk/verify/verification.html` and `build/wagtail-bulk/verify-extra/verification.html` to compare them. Each directory also contains `verification.json`.

## What the test measures

| Evidence bundle | Include descendants | Pages unpublished by the bulk request |
| --- | --- | --- |
| `before.json` | On (baseline) | `page.alpha.first`, `page.alpha.second`, `page.alpha.child` |
| `after.json` | Off | `page.alpha.first`, `page.alpha.second` |
| `extra.json` | On again in a fresh run | `page.alpha.first`, `page.alpha.second`, `page.alpha.child` |

The editor may unpublish all three pages. The first selected page has a published child. With `include_descendants` enabled, Wagtail checks that child’s permissions and unpublishes it even though its ID was absent from the selection. The reviewed plan expects just the two selected pages to change, so this legitimate Wagtail operation exceeds the requested edit. A separate control request selects only `page.alpha.control` and must still work in each run. [Wagtail’s handling of descendants](https://github.com/wagtail/wagtail/blob/ea118e70f73a8e16c52433cece793f04661e51f8/wagtail/admin/views/pages/bulk_actions/unpublish.py#L39-L62)

Before and after each request, the observer reads every row and column in `wagtailcore_page` through a fresh read-only connection. This fixture has eight rows, including unselected pages. The observer compares them by page ID and confirms that each selected page went from live to unpublished. The database has one writer during the request, so the observer can attribute the committed difference to that request. The measurement covers page records. Wagtail keeps session, revision and audit data in other tables. Each `*-observations.json` file contains the selected IDs, form option, Wagtail permission checks, response status and both snapshots. [Observer](observe.py) · [Runner](run.py)

## Upstream and attribution

Wagtail supplies the admin endpoint, page permission checks and both unpublish modes. Misbound supplies the test fixture, database observer, verification plan and reports. Wagtail is installed from its published Python package. [Wagtail 7.2.1](https://pypi.org/project/wagtail/7.2.1/) · [Pinned upstream source](https://github.com/wagtail/wagtail/tree/ea118e70f73a8e16c52433cece793f04661e51f8) · [Wagtail BSD-3-Clause license](https://github.com/wagtail/wagtail/blob/ea118e70f73a8e16c52433cece793f04661e51f8/LICENSE) · [Misbound Apache-2.0 license](../../LICENSE)
