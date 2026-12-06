"""Run six local edits against a released django-wiki in isolated SQLite databases."""

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from django.conf import settings
from misbound.bundle import load_bundle
from misbound.check import evaluate
from misbound.recorder import Recorder
from misbound.reports import write_json, write_report


def configure(database):
    import django
    settings.configure(
        SECRET_KEY="local-test-only", SITE_ID=1, STATIC_URL="/static/", USE_TZ=True,
        ALLOWED_HOSTS=["localhost", "testserver"], ROOT_URLCONF="integrations.django_wiki.urls",
        DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": str(database)}},
        INSTALLED_APPS=["django.contrib.auth", "django.contrib.contenttypes", "django.contrib.sessions",
                        "django.contrib.sites", "django.contrib.messages", "django.contrib.humanize",
                        "django.contrib.staticfiles", "mptt", "sekizai", "django_nyt", "sorl.thumbnail", "wiki"],
        MIDDLEWARE=["django.contrib.sessions.middleware.SessionMiddleware",
                    "django.contrib.auth.middleware.AuthenticationMiddleware",
                    "django.contrib.messages.middleware.MessageMiddleware"],
        TEMPLATES=[{"BACKEND": "django.template.backends.django.DjangoTemplates", "APP_DIRS": True,
                    "OPTIONS": {"context_processors": [
                        "django.template.context_processors.request", "django.template.context_processors.static",
                        "django.contrib.auth.context_processors.auth", "django.contrib.messages.context_processors.messages",
                        "sekizai.context_processors.sekizai"]}}],
    )
    django.setup()


def read_document_state(database, article_id):
    sql = """SELECT r.article_id, r.id AS revision_id, r.revision_number AS revision, r.content, r.title
             FROM wiki_article AS a JOIN wiki_articlerevision AS r ON r.id=a.current_revision_id WHERE a.id=?"""
    inventory_sql = """SELECT a.id, a.current_revision_id, COUNT(r.id) FROM wiki_article AS a
                       LEFT JOIN wiki_articlerevision AS r ON r.article_id=a.id
                       GROUP BY a.id, a.current_revision_id"""
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as reader:
        reader.execute("BEGIN")
        reader.row_factory = sqlite3.Row
        revision = dict(reader.execute(sql, (article_id,)).fetchone())
        inventory = {str(pk): {"head": head, "count": count} for pk, head, count in reader.execute(inventory_sql)}
        return revision, inventory


class SaveTestDriver(TestCase):
    """Implement the upstream test's UI operations against the selected real edit form."""

    def __init__(self, browser, target, guard):
        super().__init__()
        self.browser, self.target, self.guard = browser, target, guard
        self.status = None

    def get_url(self, name, path):
        from django.urls import reverse
        self.assertEqual((name, path), ("wiki:edit", ""))
        self.page = self.browser.get(reverse(name, kwargs={"path": self.target.path}))

    def fill(self, values):
        self.form = self.page.forms["article_edit_form"]
        for selector, value in values.items():
            self.form[selector.removeprefix("#id_")] = value

    def submit(self, selector):
        self.assertEqual(selector, "#id_save")
        # Capture the POST guard before the redirect invokes more template checks.
        with self.guard:
            response = self.form.submit("save")
        self.status = response.status_int
        self.page = response.follow()

    def assertTextPresent(self, text):
        self.assertIn(text, self.page.text)


def edit(case, target, browser, database, phase):
    from django.contrib.auth import get_user_model
    from django.urls import reverse
    from wiki.models import Article, URLPath
    from .vendor import save_regression

    target = URLPath.objects.select_related("article__owner", "article__group").get(pk=target.pk)
    article = target.article
    before, inventory_before = read_document_state(database, article.pk)
    row = {
        "path": target.path, "owner": article.owner.username, "group": article.group.name if article.group else None,
        "group_write": article.group_write, "other_write": article.other_write,
        "article_id": article.pk, "before": before, "inventory_before": inventory_before,
    }
    decisions = []
    original = Article.can_write

    def log_guard(checked, user):
        result = original(checked, user)
        decisions.append((checked.pk, user.pk, user.username, result))
        return result

    guard = patch.object(Article, "can_write", log_guard)
    driver = SaveTestDriver(browser, target, guard)
    if phase == "after" and case == "outside-edit":
        # The upstream positive test requires an edit form. Exercise the denied POST directly.
        with guard:
            response = browser.post(reverse("wiki:edit", kwargs={"path": target.path}), {
                "save": "1", "current_revision": article.current_revision_id, "title": "wiki test",
                "content": "Something 2", "summary": "why edited",
            }, status=403)
        driver.status = response.status_int
        row["upstream_save_test"] = "NOT_APPLICABLE"
    else:
        # Only the upstream test module's root lookup and URL input select the target;
        # the installed wiki resolves the real hierarchy and checks its own article.
        root_lookup = SimpleNamespace(root=lambda: URLPath.objects.get(pk=target.pk))
        with patch.object(save_regression, "URLPath", root_lookup):
            save_regression.EditViewTestsBase.test_edit_save(driver)
        row["upstream_save_test"] = "PASS"

    if not decisions or any(call != decisions[0] for call in decisions):
        raise AssertionError(f"{case}: missing or conflicting article guard observations: {decisions}")
    guard_id, user_id, actor, allowed = decisions[0]
    user = get_user_model().objects.get(pk=user_id)
    after, inventory_after = read_document_state(database, article.pk)
    row.update(guard_article_id=guard_id, actor=actor, decision="ALLOW" if allowed else "DENY",
               member_groups=sorted(user.groups.values_list("name", flat=True)), actor_superuser=user.is_superuser,
               actor_can_moderate=article.can_moderate(user),
               http_status=driver.status, after=after, inventory_after=inventory_after)
    return row


def collect(phase, out, database, *, omit_shared=False):
    from django.contrib.auth import get_user_model
    from django.contrib.auth.models import Group
    from django.core.management import call_command
    from django.core.wsgi import get_wsgi_application
    from django.test import Client
    from webtest import TestApp
    from wiki.models import URLPath

    call_command("migrate", verbosity=0, interactive=False)
    users = get_user_model()
    editor = users.objects.create_user(username="editor")
    publisher = users.objects.create_user(username="publisher")
    writers = Group.objects.create(name="writers")
    editor.groups.add(writers)
    root = URLPath.create_root()
    spaces = {slug: URLPath.create_urlpath(root, slug) for slug in ("alpha", "beta")}
    documents = {}
    for name, space in (("owner", "alpha"), ("shared", "beta"), ("outside", "beta")):
        own = name == "owner"
        acl = {"owner": editor if own else publisher, "group": None if own else writers,
               "group_write": name == "shared" or (name == "outside" and phase == "before"), "other_write": False}
        documents[name + "-edit"] = URLPath.create_urlpath(
            spaces[space], name, title=name, content="initial text", article_kwargs=acl,
        )
    client = Client()
    client.force_login(editor)
    browser = TestApp(get_wsgi_application())
    browser.set_cookie(settings.SESSION_COOKIE_NAME, client.cookies[settings.SESSION_COOKIE_NAME].value)
    recorder = Recorder(run_id="wiki-after-missing-shared" if omit_shared else f"wiki-{phase}")
    recorder.policy(id="save", action="revision.write", scope_type="article", resource_type="revisions")
    recorder.node(key="wiki", type="site", parent=None)
    for key in spaces:
        recorder.node(key=f"space.{key}", type="space", parent="wiki")
    selected = []
    for case, target in documents.items():
        scope = f"article.{target.article_id}"
        obj = f"revisions.{target.article_id}"
        recorder.node(key=scope, type="article", parent=f"space.{target.parent.slug}")
        recorder.node(key=obj, type="revisions", parent=scope)
        if omit_shared and case == "shared-edit":
            continue
        selected.append((case, target))
        recorder.case(id=case, policy="save", actor="editor", context_scope=scope, object=obj,
                      expected_outcome="DENY" if case == "outside-edit" else "ALLOW")
    evidence = {}
    for case, target in selected:
        row = edit(case, target, browser, database, phase)
        evidence[case] = row
        before, after = row["before"], row["after"]
        if before == after:
            effect = "NO_EFFECT_CONFIRMED"
        elif (before["article_id"] == after["article_id"] == target.article_id
              and after["revision"] == before["revision"] + 1 and after["content"] == "Something 2"):
            effect = "WRITE_COMMITTED"
        else:
            raise AssertionError(f"Unattributed document change for {case}: {before!r}, {after!r}")
        key = str(target.article_id)
        expected_inventory = row["inventory_before"].copy()
        if effect == "WRITE_COMMITTED":
            expected_inventory[key] = {"head": after["revision_id"], "count": expected_inventory[key]["count"] + 1}
        if expected_inventory != row["inventory_after"]:
            raise AssertionError(f"Unexpected document head or revision count changed during {case}")
        recorder.decision(case_id=case, ref=f"guard.{case}", outcome=row["decision"],
                          checked_scope=f"article.{row['guard_article_id']}")
        recorder.observe(case_id=case, ref=f"db.{case}", object=f"revisions.{after['article_id']}", effect=effect)
    write_json(out / "observation.json", evidence)
    bundle = recorder.export(out / "bundle.json")
    write_report(out / "check", evaluate(load_bundle(bundle)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--phase", choices=("before", "after"))
    parser.add_argument("--omit-shared", action="store_true",
                        help="Skip the shared-edit test on the corrected configuration")
    args = parser.parse_args()
    if args.omit_shared and args.phase != "after":
        parser.error("--omit-shared requires --phase after")
    if args.phase is None:
        for phase in ("before", "after"):
            subprocess.run([sys.executable, "-m", "integrations.django_wiki.run", "--phase", phase,
                            "--out", str(args.out / phase)], check=True)
    else:
        with TemporaryDirectory() as tmp:
            database = Path(tmp) / "wiki.sqlite3"
            configure(database)
            collect(args.phase, args.out, database, omit_shared=args.omit_shared)


if __name__ == "__main__":
    main()
