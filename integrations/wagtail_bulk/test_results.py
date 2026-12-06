"""Cross-check the common CLI verdicts against Wagtail's requests and committed page rows."""

import json
import os
import unittest
from hashlib import sha256
from pathlib import Path


OUT = Path(os.environ.get("MISBOUND_WAGTAIL_OUT", "build/wagtail-bulk"))
PLAN = Path(__file__).with_name("reviewed-plan.json")
SELECTED = ["page.alpha.first", "page.alpha.second"]
THIRD = "page.alpha.child"
CONTROL = "page.alpha.control"


def read(name):
    return json.loads((OUT / name).read_bytes())


class BulkUnpublishResults(unittest.TestCase):
    def test_selected_pages_and_actual_full_table_changes(self):
        requests = []
        for phase in ("before", "after", "extra"):
            with self.subTest(phase=phase):
                raw = read(f"{phase}-observations.json")
                for case, selected in (("batch-unpublish", SELECTED), ("control-unpublish", [CONTROL])):
                    event = raw["cases"][case]
                    request = event["request"]
                    cascade = case == "batch-unpublish" and phase != "after"
                    self.assertEqual(request["include_descendants"], cascade)
                    self.assertEqual(request["method"], "POST")
                    self.assertEqual(request["actor"], "editor")
                    self.assertEqual(request["status"], 302)
                    self.assertEqual(request["selected_ids"], [raw["page_ids"][key] for key in selected])
                    expected = sorted([*selected, THIRD] if cascade else selected)
                    self.assertEqual({item["id"] for item in request["checks"]},
                                     {raw["page_ids"][key] for key in expected})
                    self.assertTrue(all(item["allowed"] for item in request["checks"]))
                    if case == "batch-unpublish":
                        requests.append((request["path"], request["selected_ids"]))

                    before, after = event["before"], event["after"]
                    self.assertEqual(before.keys(), after.keys())
                    self.assertGreaterEqual(len(before), 6)  # includes the scope and the tree root
                    self.assertTrue({*SELECTED, THIRD, CONTROL, "scope.alpha"} <= before.keys())
                    self.assertEqual(before[THIRD]["depth"], before[SELECTED[0]]["depth"] + 1)
                    self.assertTrue(before[THIRD]["path"].startswith(before[SELECTED[0]]["path"]))
                    changed = sorted(key for key in before if before[key] != after[key])
                    self.assertEqual(changed, expected)
                    self.assertEqual(changed, event["changed_objects"])
                    for key in changed:
                        self.assertEqual((before[key]["live"], after[key]["live"]), (1, 0))
        self.assertEqual(requests, [requests[0]] * 3)

    def test_same_plan_and_baseline_distinguish_an_extra_commit(self):
        for phase, folder, status, code in (("after", "verify", "VERIFIED", 0),
                                             ("extra", "verify-extra", "BLOCKED", 1)):
            with self.subTest(phase=phase):
                report = read(f"{folder}/verification.json")
                inputs = {"plan": PLAN, "before": OUT / "before.json", "after": OUT / f"{phase}.json"}
                self.assertEqual(report["input_sha256"], {
                    name: sha256(path.read_bytes()).hexdigest() for name, path in inputs.items()
                })
                self.assertEqual((report["status"], report["exit_code"]), (status, code))
                cases = {case["id"]: case for case in report["cases"]}
                self.assertEqual(cases["control-unpublish"]["status"], "SATISFIED")
                focus = cases["batch-unpublish"]
                self.assertEqual(focus["before"]["write_set"]["unexpected"], [THIRD])
                writes = focus["after"]["write_set"]
                self.assertEqual(writes["expected"], SELECTED)
                self.assertEqual(writes["missing"], [])
                self.assertEqual(writes["unexpected"], [THIRD] if phase == "extra" else [])
                observed = read(f"{phase}-observations.json")["cases"]["batch-unpublish"]
                self.assertEqual(writes["changed"], observed["changed_objects"])
                self.assertTrue((OUT / folder / "verification.html").is_file())
