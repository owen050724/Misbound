"""django-wiki GPL-3.0-or-later test excerpt. See ../README.md and COPYING."""

from wiki.models import URLPath


class EditViewTestsBase:
    def test_edit_save(self):
        old_revision = URLPath.root().article.current_revision
        self.get_url("wiki:edit", path="")
        self.fill(
            {
                "#id_content": "Something 2",
                "#id_summary": "why edited",
                "#id_title": "wiki test",
            }
        )
        self.submit("#id_save")
        self.assertTextPresent("Something 2")
        self.assertTextPresent("successfully added")
        new_revision = URLPath.root().article.current_revision
        self.assertIn("Something 2", new_revision.content)
        self.assertEqual(
            new_revision.revision_number, old_revision.revision_number + 1
        )
