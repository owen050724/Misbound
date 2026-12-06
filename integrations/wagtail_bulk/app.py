"""Run Wagtail's built-in bulk unpublish view against disposable, local pages."""

from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode


def configure(db: Path) -> None:
    import django
    from django.conf import settings
    from django.core.management import call_command

    settings.configure(
        SECRET_KEY="wagtail-bulk-test-only",
        ALLOWED_HOSTS=["testserver"],
        ROOT_URLCONF="integrations.wagtail_bulk.urls",
        DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": db}},
        INSTALLED_APPS=[
            "django.contrib.auth", "django.contrib.contenttypes", "django.contrib.sessions",
            "django.contrib.messages", "django.contrib.staticfiles",
            "wagtail.users", "wagtail.snippets", "wagtail.documents", "wagtail.images",
            "wagtail.embeds", "wagtail.sites", "wagtail.search", "wagtail.admin", "wagtail",
            "modelcluster", "taggit",
        ],
        MIDDLEWARE=[
            "django.contrib.sessions.middleware.SessionMiddleware",
            "django.contrib.auth.middleware.AuthenticationMiddleware",
            "django.contrib.messages.middleware.MessageMiddleware",
        ],
        TEMPLATES=[{"BACKEND": "django.template.backends.django.DjangoTemplates", "APP_DIRS": True}],
        STATIC_URL="/static/",
        USE_TZ=True,
        WAGTAILADMIN_BASE_URL="http://testserver",
    )
    django.setup()
    call_command("migrate", verbosity=0, interactive=False)


def seed():
    from django.contrib.auth import get_user_model
    from django.contrib.auth.models import Group, Permission
    from django.test import Client
    from wagtail.models import GroupPagePermission, Page

    root = Page.get_first_root_node()
    alpha = root.add_child(instance=Page(title="Alpha", slug="alpha"))
    beta = root.add_child(instance=Page(title="Beta", slug="beta"))
    first = alpha.add_child(instance=Page(title="First", slug="first", live=True))
    second = alpha.add_child(instance=Page(title="Second", slug="second", live=True))
    third = first.add_child(instance=Page(title="Child", slug="child", live=True))
    control = alpha.add_child(instance=Page(title="Control", slug="control", live=True))
    pages = {"alpha": alpha.pk, "beta": beta.pk, "first": first.pk, "second": second.pk,
             "third": third.pk, "control": control.pk}

    editor = get_user_model().objects.create_user(username="editor")
    group = Group.objects.create(name="Alpha publishers")
    group.permissions.add(Permission.objects.get(content_type__app_label="wagtailadmin", codename="access_admin"))
    GroupPagePermission.objects.create(group=group, page=alpha, permission_type="publish")
    editor.groups.add(group)
    client = Client()
    client.force_login(editor)
    return client, pages


def unpublish(client, ids, *, include_descendants=False):
    """Issue one POST; the probe delegates every permission decision to Wagtail."""
    from django.urls import reverse
    from wagtail.admin.views.pages.bulk_actions.unpublish import UnpublishBulkAction

    selected = list(ids)
    route = reverse("wagtail_bulk_action", args=("wagtailcore", "page", "unpublish"))
    path = route + "?" + urlencode({"id": selected}, doseq=True)
    checks = []
    original_check = UnpublishBulkAction.check_perm

    def record_check(view, page):
        allowed = original_check(view, page)
        checks.append({"id": page.pk, "allowed": allowed})
        return allowed

    with patch.object(UnpublishBulkAction, "check_perm", record_check):
        response = client.post(path, {"include_descendants": "on"} if include_descendants else {})
    return {
        "method": response.wsgi_request.method,
        "path": response.wsgi_request.get_full_path(),
        "selected_ids": [int(pk) for pk in response.wsgi_request.GET.getlist("id")],
        "include_descendants": "include_descendants" in response.wsgi_request.POST,
        "status": response.status_code,
        "actor": response.wsgi_request.user.get_username(),
        "checks": checks,
    }
