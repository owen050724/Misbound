# Misbound

[한국어](README.ko.md) · Version 0.2.3

Misbound compares the scope an app checked with the object it actually read or changed during an integration test. Run the same tests before and after a permission fix to see whether it blocks out-of-scope edits and preserves owner and shared edits.

## Run the demo

From the repository root, run this command with Python 3.11 or later. The demo uses only the standard library and a temporary SQLite database.

```sh
python3 -m misbound demo --engine sqlite --out build/demo
```

Open **`build/demo/commit-rollback/experiment.html`** in a browser. The app reports a successful save in both runs. An independent database read shows that the revision advanced from 0 to 1 after commit and stayed at 0 after rollback.

![Misbound report showing the same save response and different stored revisions after commit and rollback.](docs/commit-rollback-report.png)

## What an existing test can miss

In django-wiki 0.13.0, an editor had group write access to two documents in another space. Only one was meant to be shared. We removed the extra grant and compared the original save assertions with the revisions observed after each request.

| Document | Original save test, before → after | Misbound, before → after |
| --- | --- | --- |
| Owner’s document | Passed → passed | A new revision in both runs. Owner editing still works. |
| Explicitly shared document | Passed → passed | A new revision in both runs. Group editing still works. |
| Document outside the intended scope | Passed → save test inapplicable on denial | Unexpected revision → HTTP 403 and unchanged revision. `MISMATCH → MATCH` |

The original test correctly confirmed the out-of-scope save. Misbound flagged it because the policy required denial. A second integration, Pallets Flaskr, shows what happens when the test omits the independent observation. The save test passes and Misbound reports `UNKNOWN`. [django-wiki results](integrations/django_wiki/README.md) · [Flaskr results](integrations/flaskr/README.md)

| Integration | Upstream lines changed | Integration lines added¹ | CI lines |
| --- | ---: | ---: | ---: |
| django-wiki | 0 | 445 | 43 |
| Pallets Flaskr | 0 | 128 | 30 |

¹ Includes adapter code, tests and local configuration. Copied upstream files and documentation are counted separately in the integration guides.

## Use it in CI

Record the app’s final decision with `Recorder.decision` and the observed effect with `Recorder.observe`. Run `check` on the exported evidence, `compare` across revisions, or `verify` against a reviewed plan. In the sample PR, removing the shared-edit test left two passing cases. The plan still required three, so verification reported insufficient evidence. [Recorder](misbound/recorder.py) · [Example plan](examples/plans/project-edit.json) · [Missing-test CI run](https://github.com/owen050724/Misbound/actions/runs/47624199442/job/146001879624)

<details>
<summary>Try the checks on the demo data</summary>

```sh
python3 -m misbound check build/demo/after.json --out build/check
python3 -m misbound compare build/demo/before.json build/demo/after.json --out build/diff
python3 -m misbound verify --plan examples/plans/project-edit.json --before build/demo/before.json --after build/demo/after.json --out build/verification
```

Run the core tests with `python3 -m unittest discover -s tests -v`. To score the 10 labelled examples, run `python3 -m misbound benchmark --out build/eval`. [Benchmark labels](evaluation/labels.csv) · [CI workflow](.github/workflows/misbound.yml)

</details>

## Credits and license

Yeonoh Park designed the verification scenarios. Misbound’s recorder, scope and behavior checks, reports and CI were developed for this project with Codex assistance. The integration guides credit the original applications and tests. Misbound is licensed under Apache-2.0. [License](LICENSE) · [Integration sources and notices](integrations/) · [Research background and disclosures](docs/research.md)
