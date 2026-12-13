"""Bereits angerechnete Vollstreckungskosten in Folgestufen berücksichtigen."""

import sqlalchemy as sa
from alembic import op

revision = "mw3c20261213"
down_revision = "mw3b20261213"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "mahnstufen_vollstreckungstilgungen",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("stufe_id", sa.Integer(), sa.ForeignKey("mahnstufen.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kosten_id", sa.Integer(), sa.ForeignKey("vollstreckungskosten.id", ondelete="CASCADE"), nullable=False),
        sa.Column("zahlung_id", sa.Integer(), sa.ForeignKey("mahnzahlungen.id", ondelete="CASCADE"), nullable=False),
        sa.Column("betrag", sa.Numeric(12, 2), nullable=False),
        sa.UniqueConstraint("stufe_id", "kosten_id", "zahlung_id", name="uq_mahnstufen_vollstreckungstilgung"),
        sa.CheckConstraint("betrag > 0", name="ck_mahnstufen_vollstreckungstilgung_betrag"),
    )
    op.create_index("ix_mahnstufen_vollstreckungstilgungen_kosten_id", "mahnstufen_vollstreckungstilgungen", ["kosten_id"])
    op.create_index("ix_mahnstufen_vollstreckungstilgungen_zahlung_id", "mahnstufen_vollstreckungstilgungen", ["zahlung_id"])


def downgrade() -> None:
    op.drop_table("mahnstufen_vollstreckungstilgungen")
