# Misbound

**Test permission changes against the document edits your app actually saves.**

A fix that rejects every edit can pass a denial test and still lock out the document’s owner. Misbound is a Python CLI that checks the denied edit, the owner’s edit and the shared edit against one reviewed plan. It pairs the app’s permission decisions with database observations from your tests.

[한국어](README.ko.md) · [Quick start](#quick-start) · [django-wiki results](#django-wiki-results) · [Use in CI](#use-in-ci)

![Misbound’s HTML verification report generated from the django-wiki document edits.](docs/django-wiki-verify.png)

## Quick start

Run the SQLite demo from the repository root with Python 3.11 or later. It uses the standard library and a temporary database.

```sh
python3 -m misbound demo --engine sqlite --out build/demo
```

Open **`build/demo/verify/verification.html`** in a browser to compare the three planned edits before and after the fix. In `build/demo/commit-rollback/experiment.html`, two requests both returned “saved”, but only the committed request advanced the database revision.

## django-wiki results

An editor owns one document and can edit a second through a group share. A third document accidentally granted the same group write access. In django-wiki 0.13.0 we removed that one grant and ran the edits again. A separate database connection read the revisions after each request.

| Edit | Original save test, before → after | What Misbound observed |
| --- | --- | --- |
| Owner’s document | Passed → passed | Both edits saved a new revision. |
| Group-shared document | Passed → passed | Both edits saved a new revision. |
| Document outside the editor’s scope | Passed → inapplicable on denial | An unexpected revision before the fix. HTTP 403 and no revision change after it. |

**All three edits tested · `VERIFIED` (3/3).** The original save test passed even for the unwanted write. Misbound recorded a policy mismatch there before the fix and a match afterwards.

**Shared edit omitted · `INSUFFICIENT` (2/3).** With the same plan and complete baseline, skipping the shared-edit test in the corrected run leaves that case unverified. The CLI exits with code 3.

[Reproduce the wiki runs](integrations/django_wiki/README.md) · [View the three-case plan](integrations/django_wiki/reviewed-plan.json) · [GitHub Actions runs](https://github.com/owen050724/Misbound/actions/workflows/misbound.yml)

## Use in CI

1. **Review the plan.** Identify the edit that must start failing and the owner or shared edits that must keep working.
2. **Collect two runs.** Record the scope checked by the app and independently read the affected object after each request. Export one evidence file before the fix and one after it. [Recorder API](misbound/recorder.py)
3. **Run `python3 -m misbound verify`.** The CLI writes HTML and JSON. `VERIFIED` passes (exit 0), `BLOCKED` marks a confirmed regression or violation (exit 1), and `INSUFFICIENT` marks incomplete or inconclusive evidence (exit 3). Invalid input returns exit 2. [Workflow](.github/workflows/misbound.yml)

<details>
<summary>Integration effort and sources</summary>

| Integration and source | Upstream lines changed | Integration lines added | CI lines |
| --- | ---: | ---: | ---: |
| [django-wiki](integrations/django_wiki/README.md) | 0 | 547 | 57 |
| [Pallets Flaskr](integrations/flaskr/README.md) | 0 | 128 | 30 |

Integration lines include the adapter, tests, local settings and any reviewed plan. Each guide identifies the reused upstream files.

</details>

## Credits

Yeonoh Park designed the verification scenarios and used Codex to develop the recorder, verifier, reports and CI. The integration guides credit the upstream applications and tests. [Apache-2.0 license](LICENSE) · [Research and disclosures](docs/research.md)
