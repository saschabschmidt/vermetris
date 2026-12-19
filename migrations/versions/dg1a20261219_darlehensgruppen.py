"""Darlehensgruppen: ein Bankdarlehen für mehrere Objekte, aufgeteilt nach Mittelverwendung."""

import sqlalchemy as sa
from alembic import op

revision = "dg1a20261219"
down_revision = "wj3a20261215"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "darlehensgruppen",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("bezeichnung", sa.String(200), nullable=False),
        sa.Column("kreditgeber", sa.String(), nullable=False),
        sa.Column("notiz", sa.Text()),
        sa.Column("dokument_id", sa.Integer(), sa.ForeignKey("dokumente.id", name="fk_darlehensgruppe_dokument", ondelete="SET NULL")),
        sa.Column("erstellt_am", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "darlehensgruppe_mitglieder",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("gruppe_id", sa.Integer(), sa.ForeignKey("darlehensgruppen.id", name="fk_dgm_gruppe", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("darlehen_id", sa.Integer(), sa.ForeignKey("darlehen.id", name="fk_dgm_darlehen", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("mittelverwendung", sa.Numeric(12, 2), nullable=False),
        sa.CheckConstraint("mittelverwendung > 0", name="ck_dgm_mittelverwendung_positiv"),
        sa.UniqueConstraint("darlehen_id", name="uq_dgm_darlehen"),
    )
    op.create_index("ix_darlehensgruppen_dokument_id", "darlehensgruppen", ["dokument_id"])
    op.create_index("ix_darlehensgruppe_mitglieder_gruppe_id", "darlehensgruppe_mitglieder", ["gruppe_id"])


def downgrade() -> None:
    op.drop_index("ix_darlehensgruppe_mitglieder_gruppe_id", table_name="darlehensgruppe_mitglieder")
    op.drop_table("darlehensgruppe_mitglieder")
    op.drop_index("ix_darlehensgruppen_dokument_id", table_name="darlehensgruppen")
    op.drop_table("darlehensgruppen")
