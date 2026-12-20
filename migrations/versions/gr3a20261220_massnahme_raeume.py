"""Grundrisse: Maßnahmen einzelnen Räumen einer Fassung zuordnen."""

import sqlalchemy as sa
from alembic import op

revision = "gr3a20261220"
down_revision = "gr2a20261220"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "massnahme_raeume",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("massnahme_id", sa.Integer(),
                  sa.ForeignKey("massnahmen.id", name="fk_massnahme_raeume_massnahme", ondelete="CASCADE"), nullable=False),
        sa.Column("grundriss_id", sa.Integer(),
                  sa.ForeignKey("grundrisse.id", name="fk_massnahme_raeume_grundriss", ondelete="CASCADE"), nullable=False),
        sa.Column("raum_id", sa.String(40), nullable=False),
        sa.UniqueConstraint("massnahme_id", "grundriss_id", "raum_id", name="uq_massnahme_raeume"),
    )
    op.create_index("ix_massnahme_raeume_massnahme_id", "massnahme_raeume", ["massnahme_id"])
    op.create_index("ix_massnahme_raeume_grundriss_id", "massnahme_raeume", ["grundriss_id"])


def downgrade() -> None:
    op.drop_index("ix_massnahme_raeume_grundriss_id", table_name="massnahme_raeume")
    op.drop_index("ix_massnahme_raeume_massnahme_id", table_name="massnahme_raeume")
    op.drop_table("massnahme_raeume")
