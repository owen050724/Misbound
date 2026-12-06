"""Observe committed Wagtail Page rows from outside the request's connection."""

from contextlib import closing
from pathlib import Path
import sqlite3


def page_inventory(database: Path, identities: dict[int, str]) -> dict:
    """Read every persisted Page column, including pages absent from the test plan."""
    uri = database.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as reader:
        reader.row_factory = sqlite3.Row
        return {
            identities.get(row["id"], f"page.pk-{row['id']}"): dict(row)
            for row in reader.execute("SELECT * FROM wagtailcore_page ORDER BY id")
        }


def changed_pages(before: dict, after: dict) -> list[str]:
    """Compare complete inventories, including inserted and removed pages."""
    return sorted(key for key in before.keys() | after.keys() if before.get(key) != after.get(key))
