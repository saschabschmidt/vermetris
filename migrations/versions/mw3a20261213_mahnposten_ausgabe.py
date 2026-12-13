"""Eigene Ausgabe mit einem Mahnposten verknüpfen."""

import sqlalchemy as sa
from alembic import op

revision = "mw3a20261213"
down_revision = "mw2b20261212"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("mahnposten") as batch:
        batch.add_column(sa.Column("ausgabe_id", sa.Integer()))
        batch.create_foreign_key("fk_mahnposten_ausgabe", "ausgaben", ["ausgabe_id"], ["id"], ondelete="SET NULL")
        batch.create_index("ix_mahnposten_ausgabe_id", ["ausgabe_id"])


def downgrade() -> None:
    with op.batch_alter_table("mahnposten") as batch:
        batch.drop_index("ix_mahnposten_ausgabe_id")
        batch.drop_constraint("fk_mahnposten_ausgabe", type_="foreignkey")
        batch.drop_column("ausgabe_id")
