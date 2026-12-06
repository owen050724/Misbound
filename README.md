<h1 align="center">Misbound</h1>
<p align="center"><strong>Did the permission fix block the right edit?</strong><br>
Verify the change against the records your application actually saved.</p>
<p align="center"><b>English</b> · <a href="README.ko.md">한국어</a> · <a href="#quick-start">Quick start</a> · <a href="#the-wiki-experiment">Wiki experiment</a> · <a href="#use-it-in-your-tests">Integration guide</a></p>

## Quick start

From the repository root, run the SQLite demo with **Python 3.11+**. It uses the standard library.

```sh
python3 -m misbound demo \
  --engine sqlite --out build/demo
```

Open **`build/demo/verify/verification.html`**. The first result is **`VERIFIED` · 3/3**. The out-of-scope edit stopped, the owner could still edit, and the explicitly shared edit still worked.

## How it works

A denial test can pass even when a permission change locks everyone out. Misbound lets a reviewer write down which edits **must stop** and which **must keep working** before running the tests.

1. **Set the expectation.** The plan names the actor, the object and the expected decision for each case.
2. **Observe the request.** The test records the app’s authorization decision and checked scope. For a write, it then reads the affected object after the transaction ends.
3. **Verify the change.** Misbound compares the two runs against the same plan. A required case that disappears still counts toward the total.

## The wiki experiment

In **django-wiki 0.13.0**, an editor could save changes to two documents in a neighboring space. Only one was meant to be shared. We removed the group’s write permission on the other document and repeated the same edits. A separate database connection checked which revisions persisted.

| Document | Before the change | After the change |
| --- | --- | --- |
| Owned by the editor | Saved | Saved |
| Shared with the editor’s group | Saved | Saved |
| Outside the editor’s permissions | Saved unexpectedly | HTTP 403 · revision unchanged |

**What did the original test miss?** The unwanted edit passed the wiki’s save test because the new text really was there. Misbound flagged the write because the reviewed plan required denial.

After the change, the complete run returned **`VERIFIED` (3/3)**. Running the corrected wiki again with the shared-edit test omitted returned **`INSUFFICIENT` (2/3)** against the same plan. [Reproduce both runs](integrations/django_wiki/README.md) · [Read the CI log](https://github.com/owen050724/Misbound/actions/runs/47627471168/job/146012110379)

<details>
<summary>View the report from the complete wiki run</summary>

![HTML report for the wiki repair. All three cases have evidence before and after. The outside edit changes from a committed write to a denial with no effect.](docs/django-wiki-verify.png)

</details>

## Use it in your tests

Declare the cases with `Recorder`. Record the final guard decision with `decision()` and the observed effect with `observe()`, then `export()` one JSON file per run. For example, the Flaskr integration reads the post from SQLite after the response. The wiki integration reads article revisions after each edit. [Recorder API](misbound/recorder.py) · [Flaskr adapter](integrations/flaskr/test_integration.py)

Try the verifier on the evidence files created by the quick start:

```sh
python3 -m misbound verify --plan examples/plans/project-edit.json \
  --before build/demo/before.json --after build/demo/after.json \
  --out build/verification
```

| Result | What to look for in CI |
| --- | --- |
| `VERIFIED` · 0 | The targeted edit was blocked and the required allowed edits still worked. |
| `BLOCKED` · 1 | A violation or regression was observed. Open the report to find the affected case. |
| `INSUFFICIENT` · 3 | A required case, observation or comparable baseline is missing. |

Invalid input or an I/O error exits with code 2. The verifier checks the cases in the plan and relies on the evidence supplied by the tests. [Wiki plan](integrations/django_wiki/reviewed-plan.json) · [Actions workflow](.github/workflows/misbound.yml)

<details>
<summary>Integration effort and test commands</summary>

| Integration | Upstream lines changed | Integration lines added | CI lines |
| --- | ---: | ---: | ---: |
| [django-wiki](integrations/django_wiki/README.md) | 0 | 547 | 57 |
| [Pallets Flaskr](integrations/flaskr/README.md) | 0 | 128 | 30 |

Integration lines include the adapter, tests, local settings and any reviewed plan. The guides identify the reused code, its source and its license.

```sh
python3 -m unittest discover -s tests -v
python3 -m misbound benchmark --out build/eval
```

</details>

## Credits and license

Yeonoh Park designed the verification scenarios and developed the recorder, verifier, reports and CI with Codex assistance. The original app tests are credited in their integration guides. [Research and disclosures](docs/research.md) · [Apache-2.0 license](LICENSE)
