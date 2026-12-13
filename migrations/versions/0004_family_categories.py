"""Family-friendly photo categories (cats, dogs, cars and more).

Renames the original 14 categories to plainer names, merges a few, and adds Cats and Dogs.
Existing photos keep their category under its new name:

    Animals -> Other animals          Plants & Nature -> Nature
    Vehicles & Motorsports -> Cars & vehicles
    Travel & Locations, Architecture -> Places & travel
    Events -> Parties & holidays      Sports -> Sports & games
    Products -> Home & things         Artwork -> Art & crafts
    Documents, Screenshots -> Documents & screenshots
    Miscellaneous -> Everything else  (People and Food are unchanged)

Downgrade restores the old names. Merged categories can't be split again, so photos that
were in Architecture return under Travel & Locations, Screenshots under Documents, and
Cats and Dogs under Animals.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-13 07:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# old name -> new name (written out so later code changes can't alter this migration)
FORWARD = {
    "People": "People",
    "Animals": "Other animals",
    "Plants & Nature": "Nature",
    "Vehicles & Motorsports": "Cars & vehicles",
    "Travel & Locations": "Places & travel",
    "Architecture": "Places & travel",
    "Sports": "Sports & games",
    "Events": "Parties & holidays",
    "Food": "Food",
    "Products": "Home & things",
    "Documents": "Documents & screenshots",
    "Screenshots": "Documents & screenshots",
    "Artwork": "Art & crafts",
    "Miscellaneous": "Everything else",
}
NEW_ONLY = ["Cats", "Dogs"]

BACKWARD = {
    "People": "People",
    "Cats": "Animals",
    "Dogs": "Animals",
    "Other animals": "Animals",
    "Cars & vehicles": "Vehicles & Motorsports",
    "Nature": "Plants & Nature",
    "Places & travel": "Travel & Locations",
    "Parties & holidays": "Events",
    "Sports & games": "Sports",
    "Food": "Food",
    "Home & things": "Products",
    "Art & crafts": "Artwork",
    "Documents & screenshots": "Documents",
    "Everything else": "Miscellaneous",
}
OLD_ONLY = ["Architecture", "Screenshots"]


def _remap(mapping: dict[str, str], create: list[str]) -> None:
    """Points every asset at its new category, then removes categories nobody maps to."""
    conn = op.get_bind()
    targets = sorted(set(mapping.values()) | set(create))
    for name in targets:
        conn.execute(sa.text("INSERT INTO categories (name) VALUES (:n) ON CONFLICT (name) DO NOTHING"), {"n": name})
    for old, new in mapping.items():
        if old == new:
            continue
        conn.execute(
            sa.text(
                "UPDATE assets SET category_id = (SELECT id FROM categories WHERE name = :new) "
                "WHERE category_id = (SELECT id FROM categories WHERE name = :old)"
            ),
            {"old": old, "new": new},
        )
    conn.execute(sa.text("DELETE FROM categories WHERE name <> ALL(:keep)"), {"keep": targets})


def upgrade() -> None:
    _remap(FORWARD, NEW_ONLY)


def downgrade() -> None:
    _remap(BACKWARD, OLD_ONLY)
