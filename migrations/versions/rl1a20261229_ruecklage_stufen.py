"""Rücklagen: geänderte Zuführung ab einem Monat."""

import sqlalchemy as sa
from alembic import op

revision = "rl1a20261229"
down_revision = "wj6a20261226"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ruecklage_stufen",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("ruecklage_id", sa.Integer(), sa.ForeignKey("ruecklagen.id", name="fk_ruecklage_stufen_ruecklage", ondelete="CASCADE"), nullable=False),
        sa.Column("gueltig_ab", sa.Date(), nullable=False),
        sa.Column("zufuehrung_art", sa.String(), nullable=False),
        sa.Column("zufuehrung_wert", sa.Numeric(12, 2), nullable=False),
        sa.UniqueConstraint("ruecklage_id", "gueltig_ab", name="uq_ruecklage_stufen_monat"),
    )
    op.create_index("ix_ruecklage_stufen_ruecklage_id", "ruecklage_stufen", ["ruecklage_id"])


def downgrade() -> None:
    op.drop_table("ruecklage_stufen")
