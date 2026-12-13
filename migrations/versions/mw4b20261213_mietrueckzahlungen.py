"""Rückzahlungen aus nicht zugeordneten Mietzahlungen abbilden."""

import sqlalchemy as sa
from alembic import op

revision = "mw4b20261213"
down_revision = "mw4a20261213"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "mietrueckzahlungen",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("mietvertrag_id", sa.Integer(), sa.ForeignKey("mietvertraege.id"), nullable=False),
        sa.Column("datum", sa.Date(), nullable=False),
        sa.Column("betrag", sa.Numeric(12, 2), nullable=False),
        sa.Column("grund", sa.Text(), nullable=False),
        sa.Column("mahnvorgang_id", sa.Integer(), sa.ForeignKey("mahnvorgaenge.id", ondelete="SET NULL")),
        sa.Column("bank_zuordnung_id", sa.Integer(), sa.ForeignKey("bank_zuordnungen.id")),
        sa.Column("erstellt_am", sa.DateTime(), nullable=False),
        sa.CheckConstraint("betrag > 0", name="ck_mietrueckzahlung_betrag"),
        sa.UniqueConstraint("bank_zuordnung_id", name="uq_mietrueckzahlung_bankzuordnung"),
    )
    op.create_index("ix_mietrueckzahlungen_mietvertrag_id", "mietrueckzahlungen", ["mietvertrag_id"])
    op.create_index("ix_mietrueckzahlungen_mahnvorgang_id", "mietrueckzahlungen", ["mahnvorgang_id"])
    op.create_table(
        "mietrueckzahlungsanteile",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("rueckzahlung_id", sa.Integer(), sa.ForeignKey("mietrueckzahlungen.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("zahlung_id", sa.Integer(), sa.ForeignKey("zahlungen.id"), nullable=False),
        sa.Column("mahnzahlung_id", sa.Integer(), sa.ForeignKey("mahnzahlungen.id", ondelete="SET NULL")),
        sa.Column("betrag", sa.Numeric(12, 2), nullable=False),
        sa.CheckConstraint("betrag > 0", name="ck_mietrueckzahlungsanteil_betrag"),
    )
    for feld in ("rueckzahlung_id", "zahlung_id", "mahnzahlung_id"):
        op.create_index(f"ix_mietrueckzahlungsanteile_{feld}", "mietrueckzahlungsanteile", [feld])


def downgrade() -> None:
    # Die alten Bankregeln kennen dieses Ziel nicht. Die Ausgänge werden im Abgleich wieder offen.
    op.execute("UPDATE bank_zuordnungen SET status = 'storniert', storniert_am = CURRENT_TIMESTAMP, "
               "storno_grund = 'Rückzahlung bei Datenbank-Downgrade gelöst' "
               "WHERE ziel = 'mietrueckzahlung' AND status = 'bestaetigt'")
    op.execute("UPDATE bank_umsaetze SET status = CASE WHEN EXISTS "
               "(SELECT 1 FROM bank_zuordnungen z WHERE z.bankumsatz_id = bank_umsaetze.id AND z.status = 'bestaetigt') "
               "THEN 'teilweise' ELSE 'offen' END WHERE id IN "
               "(SELECT bankumsatz_id FROM bank_zuordnungen WHERE ziel = 'mietrueckzahlung') "
               "AND status IN ('zugeordnet', 'teilweise') AND "
               "ABS(betrag) > COALESCE((SELECT SUM(betrag) FROM bank_zuordnungen z "
               "WHERE z.bankumsatz_id = bank_umsaetze.id AND z.status = 'bestaetigt'), 0)")
    op.drop_table("mietrueckzahlungsanteile")
    op.drop_table("mietrueckzahlungen")
