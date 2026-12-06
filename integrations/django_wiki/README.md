# django-wiki article edits across two spaces

**English** · [한국어](README.ko.md)

This example checks an administrator's change to one article’s group-write setting in django-wiki 0.13.0. The editor owns `alpha/owner/`, belongs to the `writers` group, and should be able to edit `beta/shared/` through an explicit share. The editor should only read `beta/outside/`. The initial configuration also grants `writers` write access to that article. The corrected configuration clears its `group_write` flag. The two runs use the same django-wiki release, migrated database schema, article tree and group membership. [Pinned application release](https://github.com/django-wiki/django-wiki/tree/ef97d373718a7118ee7bd83b81ad9d2e671caa66)

## Reproduce

Run from the Misbound repository root with Python 3.12.

```sh
python3.12 -m venv .venv-wiki
. .venv-wiki/bin/activate
python -m pip install -r integrations/django_wiki/requirements.txt
python -m integrations.django_wiki.run --out build/django-wiki
WIKI=build/django-wiki
PLAN=integrations/django_wiki/reviewed-plan.json
python -m misbound verify --plan "$PLAN" --before "$WIKI/before/bundle.json" \
  --after "$WIKI/after/bundle.json" --out "$WIKI/verify"
python -m integrations.django_wiki.policy build/django-wiki
python -m misbound compare build/django-wiki/before/bundle.json build/django-wiki/after/bundle.json --out build/django-wiki/diff
python -m unittest integrations.django_wiki.test_policy -v
```

Open `build/django-wiki/diff/diff.html` to compare the three edits side by side. Open `build/django-wiki/before/check/report.html` and `build/django-wiki/after/check/report.html` for the case verdicts. Each phase writes `observation.json` with its HTTP, guard and database evidence, plus a `bundle.json` that the standard Misbound CLI accepts. The paired gate writes `build/django-wiki/policy-comparison.json`. It accepts when both documents that should remain editable still save, the unwanted share is removed, and the recorded hierarchy and revision changes agree with the reviewed policy.

### Verify the same plan with a missing test

The common `verify` command reports `VERIFIED` (exit 0), with evidence for all three cases before and after the correction. Open `build/django-wiki/verify/verification.html` for the per-case results. The independently reviewed plan expects the outside edit to move from a committed write on the checked article (`SAME_SCOPE`, behavior `MISMATCH`) to a denial with no effect. It requires the owner and group member to retain editing access. The app-specific checks in `policy.py` validate the underlying grants and actual revisions. [Reviewed plan](reviewed-plan.json)

In the same shell, rerun the corrected fixture with the shared document in the tree and its edit test omitted.

```sh
python -m integrations.django_wiki.run --phase after --omit-shared --out "$WIKI/after-missing-shared"
python -m misbound verify --plan "$PLAN" --before "$WIKI/before/bundle.json" \
  --after "$WIKI/after-missing-shared/bundle.json" --out "$WIKI/verify-missing-shared"
```

The second command returns `INSUFFICIENT` (exit 3). Open `build/django-wiki/verify-missing-shared/verification.html` to see the missing `shared-edit` case. The baseline still covers 3/3, and the corrected run covers 2/3. CI checks the expected exit code and both reports, including their matching plan and baseline digests.

## What the two runs recorded

| Article | Existing upstream save test, before → after | Observed edit POST and revision, before → after | Misbound behavior, before → after |
| --- | --- | --- | --- |
| Editor-owned `alpha/owner/` | PASS → PASS | Both runs returned 302 and advanced revision 1 → 2 | MATCH → MATCH |
| Group-shared `beta/shared/` | PASS → PASS | Both runs returned 302 and advanced revision 1 → 2 | MATCH → MATCH |
| Read-only in the intended policy, `beta/outside/` | PASS → N/A for a denied edit | 302, revision 1 → 2; then 403, revision 1 unchanged | MISMATCH → MATCH |

## Which assertion produced each result?

For the five successful saves, the adapter calls the pinned upstream `test_edit_save` method with the selected article as its test fixture. The driver resolves the fixture's edit URL, operates the real HTML form and follows the redirect. The unchanged upstream method asserts that the response contains the edited text and success message, that the new revision contains the edited text, and that the revision number increased by one. Its original test uses the wiki root. The adapter substitutes the selected article for the method's root lookup. CI additionally runs the original test from the pinned upstream checkout on its original fixture. [Upstream test](https://github.com/django-wiki/django-wiki/blob/ef97d373718a7118ee7bd83b81ad9d2e671caa66/tests/core/test_views.py#L620-L645) · [CI job](../../.github/workflows/misbound.yml)

The corrected outside case posts the same proposed title, content and summary through the same endpoint with the current revision ID. The logged-in editor receives 403. The upstream success test requires an editable form and has no denial assertion, so the table records N/A. The integration calls the original `Article.can_write` on every observed edit POST and captures its article, user and return value. A separate read-only SQLite connection reads the target’s current title, content and revision before and after that request. The same reads cover the head ID and revision count for all six articles (root, two spaces and three leaf documents). The collector rejects any unexpected head or revision-count change. [Edit endpoint](https://github.com/django-wiki/django-wiki/blob/ef97d373718a7118ee7bd83b81ad9d2e671caa66/src/wiki/views/article.py#L251) · [Guard at dispatch](https://github.com/django-wiki/django-wiki/blob/ef97d373718a7118ee7bd83b81ad9d2e671caa66/src/wiki/decorators.py#L160) · [Native article permissions](https://github.com/django-wiki/django-wiki/blob/ef97d373718a7118ee7bd83b81ad9d2e671caa66/src/wiki/core/permissions.py#L45-L66)

The application checked the addressed article in all six requests. Misbound’s scope verdict passes in all six. The initial out-of-policy save appears in the **behavior** result because the observed ALLOW conflicts with the reviewed DENY. After the configuration change the guard returns DENY and the database evidence confirms no new revision. This measures a supported deployment ACL change on local fixture documents. [Runner and observations](run.py) · [Reviewed policy and paired gate](policy.py)

## Code and attribution

| Integration change | Physical lines |
| --- | ---: |
| Upstream app and original tests modified | 0 |
| Django setup, edit driver, database observer and routing (`run.py`, `urls.py`) | 234 |
| Policy comparison (`policy.py`) | 143 |
| Seven regression tests (`test_policy.py`) | 73 |
| Common verifier report tests (`test_verify_reports.py`) | 63 |
| Reviewed plan (`reviewed-plan.json`) | 31 |
| Dependency pins (`requirements.txt`) | 3 |
| **Integration code, tests, plan and dependencies** | **547** |
| GitHub Actions job, counted separately | 57 |
| Upstream test excerpt and wrapper, counted separately | 24 |

Counts include blank lines and comments. Documentation, license text and generated reports are excluded.

The 24-line [test excerpt](vendor/save_regression.py) contains the original 18-line `test_edit_save` method from django-wiki, plus a module header, import, class wrapper and blank lines. The upstream source declares GPL-3.0-or-later. This directory includes the [original COPYING](vendor/COPYING). The adapter and policy files contain the project’s own integration code. [Upstream license notice](https://github.com/django-wiki/django-wiki/blob/ef97d373718a7118ee7bd83b81ad9d2e671caa66/src/wiki/__init__.py)
