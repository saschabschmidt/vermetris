"""WEG-Jahresabrechnung je Einheit und Wirtschaftsjahr mit Positionen."""

import sqlalchemy as sa
from alembic import op

revision = "wj1a20261215"
down_revision = "mw7a20261214"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "weg_abrechnungen",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("einheit_id", sa.Integer(), sa.ForeignKey("einheiten.id"), nullable=False),
        sa.Column("von", sa.Date(), nullable=False),
        sa.Column("bis", sa.Date(), nullable=False),
        sa.Column("beschluss_am", sa.Date()),
        sa.Column("dokument_id", sa.Integer(), sa.ForeignKey("dokumente.id")),
        sa.Column("vorschuesse_soll", sa.Numeric(12, 2)),
        sa.Column("ruecklage_zufuehrung", sa.Numeric(12, 2)),
        sa.Column("ruecklage_entnahme_erhaltung", sa.Numeric(12, 2)),
        sa.Column("ruecklage_anteil_ende", sa.Numeric(12, 2)),
        sa.Column("bemerkung", sa.Text()),
        sa.Column("erstellt_am", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("einheit_id", "von", name="uq_weg_abrechnung_einheit_von"),
        sa.CheckConstraint("bis >= von", name="ck_weg_abrechnung_zeitraum"),
    )
    op.create_index("ix_weg_abrechnungen_einheit_id", "weg_abrechnungen", ["einheit_id"])
    op.create_index("ix_weg_abrechnungen_dokument_id", "weg_abrechnungen", ["dokument_id"])
    op.create_table(
        "weg_abrechnung_positionen",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("abrechnung_id", sa.Integer(), sa.ForeignKey("weg_abrechnungen.id", ondelete="CASCADE"), nullable=False),
        sa.Column("nummer", sa.Integer(), nullable=False),
        sa.Column("kategorie", sa.String(), nullable=False),
        sa.Column("bezeichnung", sa.String(), nullable=False),
        sa.Column("belegstelle", sa.String(), nullable=False),
        sa.Column("gesamt", sa.Numeric(12, 2), nullable=False),
        sa.Column("schluessel", sa.String()),
        sa.Column("zaehler", sa.Numeric(18, 6)),
        sa.Column("nenner", sa.Numeric(18, 6)),
        sa.Column("anteil", sa.Numeric(12, 2), nullable=False),
        sa.Column("umlagefaehig", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("abrechnung_id", "nummer", name="uq_weg_abrechnung_position_nummer"),
    )
    op.create_index("ix_weg_abrechnung_positionen_abrechnung_id", "weg_abrechnung_positionen", ["abrechnung_id"])


def downgrade() -> None:
    op.drop_index("ix_weg_abrechnung_positionen_abrechnung_id", table_name="weg_abrechnung_positionen")
    op.drop_table("weg_abrechnung_positionen")
    op.drop_index("ix_weg_abrechnungen_dokument_id", table_name="weg_abrechnungen")
    op.drop_index("ix_weg_abrechnungen_einheit_id", table_name="weg_abrechnungen")
    op.drop_table("weg_abrechnungen")
