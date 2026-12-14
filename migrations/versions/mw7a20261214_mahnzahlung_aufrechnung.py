"""Erklärte Aufrechnungen zu Titelzahlungen und Überzahlungsanteil der Titelbuchung."""

import sqlalchemy as sa
from alembic import op

revision = "mw7a20261214"
down_revision = "mw6a20261214"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "mahnzahlung_aufrechnungen",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("mahnzahlung_id", sa.Integer(), sa.ForeignKey("mahnzahlungen.id", ondelete="CASCADE"), nullable=False),
        sa.Column("forderung_id", sa.Integer(), sa.ForeignKey("forderungen.id", ondelete="CASCADE"), nullable=False),
        sa.Column("betrag", sa.Numeric(12, 2), nullable=False),
        sa.Column("erklaert_am", sa.Date(), nullable=False),
        sa.Column("erstellt_am", sa.DateTime(), nullable=False),
        sa.CheckConstraint("betrag > 0", name="ck_mahnzahlung_aufrechnung_betrag"),
    )
    op.create_index("ix_mahnzahlung_aufrechnungen_mahnzahlung_id", "mahnzahlung_aufrechnungen", ["mahnzahlung_id"])
    op.create_index("ix_mahnzahlung_aufrechnungen_forderung_id", "mahnzahlung_aufrechnungen", ["forderung_id"])
    op.add_column("mahnzahlungen", sa.Column("gebucht_ueberzahlung", sa.Numeric(12, 2)))


def downgrade() -> None:
    with op.batch_alter_table("mahnzahlungen") as batch:
        batch.drop_column("gebucht_ueberzahlung")
    op.drop_index("ix_mahnzahlung_aufrechnungen_forderung_id", table_name="mahnzahlung_aufrechnungen")
    op.drop_index("ix_mahnzahlung_aufrechnungen_mahnzahlung_id", table_name="mahnzahlung_aufrechnungen")
    op.drop_table("mahnzahlung_aufrechnungen")
