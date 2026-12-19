"""Darlehensgruppen: ein Bankdarlehen für mehrere Objekte, aufgeteilt nach Mittelverwendung.

Dazu die Gruppe an Bankzuordnungen und eine gemeinsame Kennung für von Hand erfasste Gruppenraten.
"""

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
    with op.batch_alter_table("bank_zuordnungen") as batch:
        batch.add_column(sa.Column("darlehensgruppe_id", sa.Integer()))
        batch.create_foreign_key("fk_bank_zuordnungen_darlehensgruppe", "darlehensgruppen", ["darlehensgruppe_id"], ["id"],
                                 ondelete="SET NULL")
        batch.create_index("ix_bank_zuordnungen_darlehensgruppe_id", ["darlehensgruppe_id"])
    with op.batch_alter_table("darlehenszahlungen") as batch:
        batch.add_column(sa.Column("gruppenbuchung", sa.String(32)))
        batch.create_index("ix_darlehenszahlungen_gruppenbuchung", ["gruppenbuchung"])


def downgrade() -> None:
    with op.batch_alter_table("darlehenszahlungen") as batch:
        batch.drop_index("ix_darlehenszahlungen_gruppenbuchung")
        batch.drop_column("gruppenbuchung")
    with op.batch_alter_table("bank_zuordnungen") as batch:
        batch.drop_index("ix_bank_zuordnungen_darlehensgruppe_id")
        batch.drop_constraint("fk_bank_zuordnungen_darlehensgruppe", type_="foreignkey")
        batch.drop_column("darlehensgruppe_id")
    op.drop_index("ix_darlehensgruppe_mitglieder_gruppe_id", table_name="darlehensgruppe_mitglieder")
    op.drop_table("darlehensgruppe_mitglieder")
    op.drop_index("ix_darlehensgruppen_dokument_id", table_name="darlehensgruppen")
    op.drop_table("darlehensgruppen")
