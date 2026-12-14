"""Herkunft eines Mahnpostens aus der Vorstufe."""

import sqlalchemy as sa
from alembic import op

revision = "mw6a20261214"
down_revision = "mw5a20261214"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("mahnposten") as batch:
        batch.add_column(sa.Column("vorgaenger_id", sa.Integer()))
        batch.create_foreign_key("fk_mahnposten_vorgaenger", "mahnposten", ["vorgaenger_id"], ["id"], ondelete="SET NULL")
        batch.create_index("ix_mahnposten_vorgaenger_id", ["vorgaenger_id"])


def downgrade() -> None:
    with op.batch_alter_table("mahnposten") as batch:
        batch.drop_index("ix_mahnposten_vorgaenger_id")
        batch.drop_constraint("fk_mahnposten_vorgaenger", type_="foreignkey")
        batch.drop_column("vorgaenger_id")
