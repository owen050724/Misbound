"""Exercise the acceptance gate on copies of the actual two django-wiki runs."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from .policy import assess


class WikiPolicyTests(unittest.TestCase):
    def setUp(self):
        source = Path(os.environ.get("MISBOUND_WIKI_OUT", "build/django-wiki"))
        staging = TemporaryDirectory()
        self.addCleanup(staging.cleanup)
        self.directory = Path(staging.name)
        for phase in ("before", "after"):
            (self.directory / phase).mkdir()
            for name in ("bundle.json", "observation.json"):
                path = Path(phase, name)
                (self.directory / path).write_bytes((source / path).read_bytes())

    def change(self, file, mutate):
        path = self.directory / file
        data = json.loads(path.read_bytes())
        mutate(data)
        path.write_text(json.dumps(data), encoding="utf-8")

    def test_real_collected_pair_is_accepted(self):
        report = assess(self.directory)
        self.assertTrue(report["accepted"], report["errors"])

    def test_missing_shared_case_cannot_reduce_denominator(self):
        self.change("after/observation.json", lambda rows: rows.pop("shared-edit"))
        with self.assertRaisesRegex(ValueError, "all three reviewed"):
            assess(self.directory)

    def test_application_results_alone_do_not_establish_the_reviewed_share(self):
        self.change("after/observation.json", lambda rows: rows["shared-edit"].update(group_write=False))
        report = assess(self.directory)
        self.assertFalse(report["accepted"])
        self.assertTrue(any("after/shared-edit: group grant" in error for error in report["errors"]))

    def test_swapped_snapshots_do_not_establish_the_acl_change(self):
        stale = (self.directory / "before" / "observation.json").read_bytes()
        (self.directory / "after" / "observation.json").write_bytes(stale)
        self.assertFalse(assess(self.directory)["accepted"])

    def test_matching_bundles_still_need_the_real_hierarchy(self):
        def move_shared_article(bundle):
            case = next(case for case in bundle["cases"] if case["id"] == "shared-edit")
            article = next(node for node in bundle["nodes"] if node["key"] == case["context_scope"])
            article["parent"] = "space.alpha"

        for phase in ("before", "after"):
            self.change(f"{phase}/bundle.json", move_shared_article)
        report = assess(self.directory)
        self.assertFalse(report["accepted"])
        self.assertTrue(any("after/shared-edit: bundle hierarchy" in error for error in report["errors"]))

    def test_unrelated_revision_during_denial_is_rejected(self):
        def change_sibling(rows):
            sibling = str(rows["shared-edit"]["article_id"])
            rows["outside-edit"]["inventory_after"][sibling]["count"] += 1

        self.change("after/observation.json", change_sibling)
        report = assess(self.directory)
        self.assertTrue(any("after/outside-edit: article inventory" in error for error in report["errors"]))

    def test_missing_inventory_does_not_count_as_no_effect(self):
        self.change("after/observation.json", lambda rows: rows["outside-edit"].pop("inventory_before"))
        self.assertFalse(assess(self.directory)["accepted"])
