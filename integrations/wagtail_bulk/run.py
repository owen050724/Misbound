"""Collect a bulk unpublish and an independent control in three disposable Wagtail databases."""

import argparse
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from misbound.recorder import Recorder
from misbound.reports import write_json

from .observe import changed_pages, page_inventory


PHASES = ("before", "after", "extra")
PAGES = {
    "alpha": "scope.alpha",
    "beta": "scope.beta",
    "first": "page.alpha.first",
    "second": "page.alpha.second",
    "third": "page.alpha.child",
    "control": "page.alpha.control",
}
REQUESTS = {"batch-unpublish": ("first", "second"), "control-unpublish": ("control",)}


def page_parents(inventory):
    """Resolve each fixture document's direct parent using Wagtail's materialized paths."""
    parents = {}
    for name in ("first", "second", "third", "control"):
        key = PAGES[name]
        row = inventory[key]
        candidates = [parent for parent, other in inventory.items()
                      if row["depth"] == other["depth"] + 1 and row["path"].startswith(other["path"])]
        if len(candidates) != 1:
            raise RuntimeError(f"Expected one parent for {key}, found {candidates}")
        parents[key] = candidates[0]
    return parents


def declare_run(phase, parents):
    recorder = Recorder(run_id=f"wagtail-bulk-{phase}")
    recorder.policy(id="unpublish", action="page.unpublish", scope_type="section", resource_type="page")
    for name in ("alpha", "beta"):
        recorder.node(key=PAGES[name], type="section", parent=None)
    for key, parent in parents.items():
        recorder.node(key=key, type="page", parent=parent)
    for case_id, keys in REQUESTS.items():
        targets = [PAGES[key] for key in keys]
        recorder.case(id=case_id, policy="unpublish", actor="editor", context_scope=PAGES["alpha"],
                      object=targets[0], expected_outcome="ALLOW", expected_writes=targets)
    return recorder


def collect(phase, database, out):
    from .app import configure, seed, unpublish

    configure(database)
    client, pages = seed()
    identities = {pages[key]: symbol for key, symbol in PAGES.items()}
    parents = page_parents(page_inventory(database, identities))
    recorder = declare_run(phase, parents)
    expand_batch = phase in ("before", "extra")
    audit = {"phase": phase, "include_descendants": expand_batch,
             "page_ids": {key: pk for pk, key in identities.items()}, "cases": {}}
    for case_id, keys in REQUESTS.items():
        ids = [pages[key] for key in keys]
        before = page_inventory(database, identities)
        request = unpublish(client, ids, include_descendants=expand_batch and case_id == "batch-unpublish")
        after = page_inventory(database, identities)
        checks = request["checks"]
        checked_ids = {check["id"] for check in checks}
        if not set(ids) <= checked_ids or request["selected_ids"] != ids:
            raise RuntimeError(f"{case_id}: request or observed permission checks did not cover the selection")
        scope_candidates = {scope for scope in (PAGES["alpha"], PAGES["beta"])
                            if all(before[identities[pk]]["path"].startswith(before[scope]["path"])
                                   for pk in checked_ids)}
        if len(scope_candidates) != 1 or request["method"] != "POST" or request["actor"] != "editor":
            raise RuntimeError(f"{case_id}: expected a bulk POST by editor within one section")
        changes = changed_pages(before, after)
        allowed = all(check["allowed"] for check in checks)
        if allowed and request["status"] != 302:
            raise RuntimeError(f"{case_id}: unexpected HTTP status {request['status']} after permission checks")
        recorder.decision(case_id=case_id, outcome="ALLOW" if allowed else "DENY",
                          ref=f"guard.{case_id}", checked_scope=scope_candidates.pop())
        # A missing write remains absent from the set. Other edits to a selected page cannot prove unpublish.
        ambiguous = [identities[pk] for pk in ids if identities[pk] in changes and
                     (before[identities[pk]]["live"], after.get(identities[pk], {}).get("live")) != (1, 0)]
        if not ambiguous:
            recorder.observe(case_id=case_id, ref=f"db.{case_id}", object=identities[ids[0]],
                             effect="WRITE_COMMITTED" if changes else "NO_EFFECT_CONFIRMED", changed_objects=changes)
        audit["cases"][case_id] = {"request": request, "before": before, "after": after,
                                  "changed_objects": changes, "unconfirmed_unpublishes": ambiguous}
    write_json(out / f"{phase}-observations.json", audit)
    recorder.export(out / f"{phase}.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--phase", choices=PHASES, help="Collect a single phase in a fresh database")
    args = parser.parse_args()
    if args.phase:
        with TemporaryDirectory(prefix="misbound-wagtail-") as folder:
            collect(args.phase, Path(folder) / "wagtail.sqlite3", args.out)
    else:
        for phase in PHASES:
            subprocess.run([sys.executable, "-m", "integrations.wagtail_bulk.run",
                            "--phase", phase, "--out", str(args.out)], check=True)


if __name__ == "__main__":
    main()
