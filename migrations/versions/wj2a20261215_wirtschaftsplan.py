"""Wirtschaftsplan der WEG je Einheit ab Datum mit Positionen und Bezug zur Hausgeld-Serie."""

import sqlalchemy as sa
from alembic import op

revision = "wj2a20261215"
down_revision = "wj1a20261215"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "wirtschaftsplaene",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("einheit_id", sa.Integer(), sa.ForeignKey("einheiten.id"), nullable=False),
        sa.Column("gueltig_ab", sa.Date(), nullable=False),
        sa.Column("beschluss_am", sa.Date()),
        sa.Column("dokument_id", sa.Integer(), sa.ForeignKey("dokumente.id")),
        sa.Column("weg_abrechnung_id", sa.Integer(), sa.ForeignKey("weg_abrechnungen.id", ondelete="SET NULL")),
        sa.Column("hausgeld_monat", sa.Numeric(12, 2), nullable=False),
        sa.Column("ruecklage_jahr", sa.Numeric(12, 2), nullable=False),
        sa.Column("bemerkung", sa.Text()),
        sa.Column("kosten_vorlage_id", sa.Integer(), sa.ForeignKey("kosten_vorlagen.id", ondelete="SET NULL")),
        sa.Column("vorgaenger_vorlage_id", sa.Integer(), sa.ForeignKey("kosten_vorlagen.id", ondelete="SET NULL")),
        sa.Column("vorgaenger_ende_alt", sa.Date()),
        sa.Column("vorgaenger_ende_neu", sa.Date()),
        sa.Column("ausgleich_monate", sa.Integer(), nullable=False),
        sa.Column("alt_umlagefaehig", sa.Numeric(12, 2)),
        sa.Column("alt_nicht_umlagefaehig", sa.Numeric(12, 2)),
        sa.Column("alt_ruecklage", sa.Numeric(12, 2)),
        sa.Column("erstellt_am", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("einheit_id", "gueltig_ab", name="uq_wirtschaftsplan_einheit_ab"),
    )
    for spalte in ("einheit_id", "dokument_id", "weg_abrechnung_id", "kosten_vorlage_id", "vorgaenger_vorlage_id"):
        op.create_index(f"ix_wirtschaftsplaene_{spalte}", "wirtschaftsplaene", [spalte])
    op.create_table(
        "wirtschaftsplan_positionen",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("plan_id", sa.Integer(), sa.ForeignKey("wirtschaftsplaene.id", ondelete="CASCADE"), nullable=False),
        sa.Column("nummer", sa.Integer(), nullable=False),
        sa.Column("kategorie", sa.String(), nullable=False),
        sa.Column("bezeichnung", sa.String(), nullable=False),
        sa.Column("jahresbetrag", sa.Numeric(12, 2), nullable=False),
        sa.Column("umlagefaehig", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("plan_id", "nummer", name="uq_wirtschaftsplan_position_nummer"),
    )
    op.create_index("ix_wirtschaftsplan_positionen_plan_id", "wirtschaftsplan_positionen", ["plan_id"])


def downgrade() -> None:
    op.drop_index("ix_wirtschaftsplan_positionen_plan_id", table_name="wirtschaftsplan_positionen")
    op.drop_table("wirtschaftsplan_positionen")
    for spalte in ("vorgaenger_vorlage_id", "kosten_vorlage_id", "weg_abrechnung_id", "dokument_id", "einheit_id"):
        op.drop_index(f"ix_wirtschaftsplaene_{spalte}", table_name="wirtschaftsplaene")
    op.drop_table("wirtschaftsplaene")
