"""Photo labels and no approval step.

- Adds `assets.location`: where a photo was taken, typed by people (the AI never guesses it).
- Photos no longer wait for approval. Photos that were waiting ("ready_for_review") become
  "approved" and keep their current names, tags and albums.

Downgrade drops the location column. Photos approved by this migration stay approved,
because nothing records which ones were waiting.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-13 09:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("assets", sa.Column("location", sa.String(length=200), nullable=True))
    op.execute("UPDATE assets SET status = 'approved' WHERE status = 'ready_for_review'")


def downgrade() -> None:
    op.drop_column("assets", "location")
