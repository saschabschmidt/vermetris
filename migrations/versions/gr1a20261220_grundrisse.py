"""Digitale Grundrisse: eine Fassung je Einheit und Stichtag."""

import sqlalchemy as sa
from alembic import op

revision = "gr1a20261220"
down_revision = "dg1a20261219"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "grundrisse",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("einheit_id", sa.Integer(), sa.ForeignKey("einheiten.id", name="fk_grundrisse_einheit", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("gueltig_ab", sa.Date(), nullable=False),
        sa.Column("bezeichnung", sa.String(200)),
        sa.Column("modell", sa.JSON(), nullable=False),
        sa.Column("format_version", sa.String(10), nullable=False),
        sa.Column("faktor_aussenflaechen", sa.Numeric(3, 2), nullable=False),
        sa.Column("wohnflaeche_berechnet", sa.Numeric(10, 2), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("erstellt_am", sa.DateTime(), nullable=False),
        sa.Column("geaendert_am", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("einheit_id", "gueltig_ab", name="uq_grundrisse_einheit_gueltig_ab"),
        sa.CheckConstraint("status IN ('entwurf', 'geprueft')", name="ck_grundrisse_status"),
        sa.CheckConstraint("faktor_aussenflaechen IN (0.25, 0.5)", name="ck_grundrisse_faktor_aussenflaechen"),
    )
    op.create_index("ix_grundrisse_einheit_id", "grundrisse", ["einheit_id"])


def downgrade() -> None:
    op.drop_index("ix_grundrisse_einheit_id", table_name="grundrisse")
    op.drop_table("grundrisse")
