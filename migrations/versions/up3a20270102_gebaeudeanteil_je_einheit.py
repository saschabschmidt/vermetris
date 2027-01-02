"""Gebäudeanteil je Einheit innerhalb eines Erwerbs."""

import sqlalchemy as sa
from alembic import op

revision = "up3a20270102"
down_revision = "up2a20270101"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "einheit_gebaeudeanteile",
        sa.Column("einheit_id", sa.Integer(),
                  sa.ForeignKey("einheiten.id", name="fk_einheit_gebaeudeanteil_einheit", ondelete="CASCADE"), primary_key=True),
        sa.Column("erwerb_id", sa.Integer(),
                  sa.ForeignKey("erwerbe.id", name="fk_einheit_gebaeudeanteil_erwerb", ondelete="CASCADE"), nullable=False),
        sa.Column("gebaeudeanteil", sa.Numeric(12, 2), nullable=False),
        sa.Column("methode", sa.String(), nullable=False),
    )
    op.create_index("ix_einheit_gebaeudeanteile_erwerb_id", "einheit_gebaeudeanteile", ["erwerb_id"])


def downgrade() -> None:
    op.drop_index("ix_einheit_gebaeudeanteile_erwerb_id", table_name="einheit_gebaeudeanteile")
    op.drop_table("einheit_gebaeudeanteile")
