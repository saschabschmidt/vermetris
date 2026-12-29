"""Tilgungsersatz am Darlehen: Verträge, Zahlungen, Vertragswerte und das Bankziel dazu."""

import sqlalchemy as sa
from alembic import op

revision = "te1a20261230"
down_revision = "rl2a20261229"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tilgungsersatz",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("darlehen_id", sa.Integer(), sa.ForeignKey("darlehen.id", name="fk_tilgungsersatz_darlehen", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("art", sa.String(30), nullable=False),
        sa.Column("anbieter", sa.String(200), nullable=False),
        sa.Column("vertragsnummer", sa.String(100)),
        sa.Column("beitrag", sa.Numeric(12, 2), nullable=False),
        sa.Column("turnus", sa.String(20), nullable=False),
        sa.Column("beitrag_ab", sa.Date(), nullable=False),
        sa.Column("beitrag_bis", sa.Date()),
        sa.Column("eingezahlt_vorher", sa.Numeric(12, 2), nullable=False),
        sa.Column("auszahlung_am", sa.Date()),
        sa.Column("erwartete_auszahlung", sa.Numeric(12, 2)),
        sa.Column("notiz", sa.Text()),
        sa.CheckConstraint("beitrag > 0", name="ck_tilgungsersatz_beitrag_positiv"),
    )
    op.create_index("ix_tilgungsersatz_darlehen_id", "tilgungsersatz", ["darlehen_id"])
    op.create_table(
        "tilgungsersatz_zahlungen",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tilgungsersatz_id", sa.Integer(),
                  sa.ForeignKey("tilgungsersatz.id", name="fk_tilgungsersatz_zahlung", ondelete="CASCADE"), nullable=False),
        sa.Column("datum", sa.Date(), nullable=False),
        sa.Column("art", sa.String(20), nullable=False),
        sa.Column("betrag", sa.Numeric(12, 2), nullable=False),
        sa.Column("notiz", sa.Text()),
        sa.CheckConstraint("betrag > 0", name="ck_tilgungsersatz_zahlung_positiv"),
    )
    op.create_index("ix_tilgungsersatz_zahlungen_tilgungsersatz_id", "tilgungsersatz_zahlungen", ["tilgungsersatz_id"])
    op.create_table(
        "tilgungsersatz_werte",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tilgungsersatz_id", sa.Integer(),
                  sa.ForeignKey("tilgungsersatz.id", name="fk_tilgungsersatz_wert", ondelete="CASCADE"), nullable=False),
        sa.Column("datum", sa.Date(), nullable=False),
        sa.Column("wert", sa.Numeric(12, 2), nullable=False),
        sa.Column("notiz", sa.Text()),
        sa.UniqueConstraint("tilgungsersatz_id", "datum", name="uq_tilgungsersatz_wert_datum"),
    )
    op.create_index("ix_tilgungsersatz_werte_tilgungsersatz_id", "tilgungsersatz_werte", ["tilgungsersatz_id"])
    with op.batch_alter_table("bank_zuordnungen") as batch:
        batch.add_column(sa.Column("tilgungsersatz_zahlung_id", sa.Integer()))
        batch.create_foreign_key("fk_bank_zuordnungen_tilgungsersatz", "tilgungsersatz_zahlungen", ["tilgungsersatz_zahlung_id"], ["id"],
                                 ondelete="SET NULL")
        batch.create_index("ix_bank_zuordnungen_tilgungsersatz_zahlung_id", ["tilgungsersatz_zahlung_id"])


def downgrade() -> None:
    with op.batch_alter_table("bank_zuordnungen") as batch:
        batch.drop_index("ix_bank_zuordnungen_tilgungsersatz_zahlung_id")
        batch.drop_constraint("fk_bank_zuordnungen_tilgungsersatz", type_="foreignkey")
        batch.drop_column("tilgungsersatz_zahlung_id")
    for tabelle in ("tilgungsersatz_werte", "tilgungsersatz_zahlungen"):
        op.drop_index(f"ix_{tabelle}_tilgungsersatz_id", table_name=tabelle)
        op.drop_table(tabelle)
    op.drop_index("ix_tilgungsersatz_darlehen_id", table_name="tilgungsersatz")
    op.drop_table("tilgungsersatz")
