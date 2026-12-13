"""Eigene Ausgabe mit einem Mahnposten verknüpfen."""

import sqlalchemy as sa
from alembic import op

revision = "mw3a20261213"
down_revision = "mw2b20261212"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_context().dialect.name == "sqlite":
        op.execute(
            "ALTER TABLE mahnposten ADD COLUMN ausgabe_id INTEGER "
            "CONSTRAINT fk_mahnposten_ausgabe REFERENCES ausgaben (id) ON DELETE SET NULL"
        )
    else:
        op.add_column("mahnposten", sa.Column("ausgabe_id", sa.Integer()))
        op.create_foreign_key("fk_mahnposten_ausgabe", "mahnposten", "ausgaben", ["ausgabe_id"], ["id"],
                              ondelete="SET NULL")
    op.create_index("ix_mahnposten_ausgabe_id", "mahnposten", ["ausgabe_id"])


def downgrade() -> None:
    op.drop_index("ix_mahnposten_ausgabe_id", table_name="mahnposten")
    op.drop_column("mahnposten", "ausgabe_id")
