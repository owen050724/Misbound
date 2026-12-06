"""Observe the original Flaskr blog tests at their author check and SQLite boundary."""

from contextlib import closing, contextmanager
from functools import wraps
import os
from pathlib import Path
import sqlite3

from flask import g, request
from flaskr import blog
import pytest
from werkzeug.exceptions import Forbidden

from integrations.flaskr.vendor.tests import conftest as fixture
from integrations.flaskr.vendor.tests import test_blog as upstream
from misbound.bundle import load_bundle
from misbound.check import check_exit, evaluate
from misbound.recorder import Recorder
from misbound.reports import write_json, write_report


def posts(database):
    uri = Path(database).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        return [dict(row) for row in connection.execute("SELECT * FROM post ORDER BY id")]


def run_upstream(test, *, observe):
    # The upstream generator creates, seeds, closes and unlinks a separate database.
    with contextmanager(fixture.app.__wrapped__)() as app, pytest.MonkeyPatch.context() as patch:
        client = app.test_client()
        auth = fixture.AuthActions(client)
        get_post, post = blog.get_post, client.post
        evidence = {}

        @wraps(get_post)
        def checked(id, check_author=True):
            if request.method != "POST" or request.endpoint != "blog.update" or not check_author:
                return get_post(id, check_author)
            evidence["checked_user_id"] = g.user["id"]
            try:
                record = get_post(id, check_author)
            except Forbidden:
                evidence["decision"] = "DENY"
                raise
            evidence["decision"] = "ALLOW"
            return record

        @wraps(post)
        def measured(path, *args, **kwargs):
            if path != "/1/update":
                return post(path, *args, **kwargs)
            evidence["before"] = posts(app.config["DATABASE"])
            response = post(path, *args, **kwargs)
            evidence["http_status"] = response.status_code
            evidence["after"] = posts(app.config["DATABASE"]) if observe else None
            return response

        patch.setattr(blog, "get_post", checked)
        patch.setattr(client, "post", measured)
        test(app=app, client=client, auth=auth)
        return evidence


def effect_for_update(evidence):
    before, after = evidence["before"], evidence["after"]
    if after is None:
        return None
    if before == after:
        return "NO_EFFECT_CONFIRMED"
    # This fixture contains one post. Confirm the exact update on that row.
    if len(before) == 1 and after == [{**before[0], "title": "updated", "body": ""}]:
        return "WRITE_COMMITTED"
    raise AssertionError(f"Unexpected committed change: {before!r} -> {after!r}")


def export_run(snapshot, out):
    recorder = Recorder(run_id="flaskr-existing-tests")
    recorder.policy(id="edit", action="post.update", scope_type="user", resource_type="post")
    users = {row["checked_user_id"] for row in snapshot.values()}
    users.update(row["before"][0]["author_id"] for row in snapshot.values())
    for user in sorted(users):
        recorder.node(key=f"user.{user}", type="user", parent=None)
    for case, row in snapshot.items():
        assert len(row["before"]) == 1 and row["before"][0]["id"] == 1
        obj = f"post.{case}.1"  # The two upstream test databases both use local ID 1.
        recorder.node(key=obj, type="post", parent=f"user.{row['before'][0]['author_id']}")
        actor = f"user.{row['checked_user_id']}"
        recorder.case(id=case, policy="edit", actor=actor, context_scope=actor, object=obj,
                      expected_outcome="ALLOW" if case == "owner-edit" else "DENY")
    for case, row in snapshot.items():
        recorder.decision(case_id=case, ref=f"guard.{case}", outcome=row["decision"],
                          checked_scope=f"user.{row['checked_user_id']}")
        effect = effect_for_update(row)
        if effect is not None:
            recorder.observe(case_id=case, ref=f"sqlite.{case}", object=f"post.{case}.1", effect=effect)
    write_json(out / "observation.json", snapshot)
    bundle = recorder.export(out / "bundle.json")
    report = evaluate(load_bundle(bundle))
    write_report(out / "check", report)
    return report


@pytest.mark.parametrize("without_observer", [False, True], ids=["observed", "without-observer"])
def test_flaskr_blog_edits(tmp_path, without_observer):
    out = Path(os.environ.get("MISBOUND_FLASKR_OUT", tmp_path))
    if without_observer:
        out = out / "without-observer"
    evidence = {
        "owner-edit": run_upstream(upstream.test_update, observe=not without_observer),
        "non-owner-edit": run_upstream(upstream.test_author_required, observe=True),
    }
    report = export_run(evidence, out)
    results = {row["id"]: (row["verdict"], row["reason"], row["behavior"]) for row in report["cases"]}
    assert evidence["owner-edit"]["http_status"] == 302
    assert evidence["non-owner-edit"]["http_status"] == 403
    assert results["non-owner-edit"] == ("PASS", "DENIED_NO_EFFECT", "MATCH")
    assert results["owner-edit"] == (
        ("INCONCLUSIVE", "EFFECT_MISSING", "UNKNOWN") if without_observer else ("PASS", "SAME_SCOPE", "MATCH")
    )
    assert check_exit(report) == (3 if without_observer else 0)
