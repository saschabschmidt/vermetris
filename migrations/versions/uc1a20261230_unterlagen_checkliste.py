"""Checkliste der Unterlagen für die Bank: Energieausweis am Haus, abgewählte Unterlagen und eigene Fristen."""

import sqlalchemy as sa
from alembic import op

revision = "uc1a20261230"
down_revision = "ia1a20261230"
branch_labels = None
depends_on = None

ZIELE = (("immobilie", "immobilien"), ("erwerb", "erwerbe"), ("einheit", "einheiten"))


def upgrade() -> None:
    op.create_table(
        "energieausweise",
        sa.Column("immobilie_id", sa.Integer(), sa.ForeignKey("immobilien.id", name="fk_energieausweise_immobilie", ondelete="CASCADE"), primary_key=True),
        sa.Column("art", sa.String(10)),
        sa.Column("kennwert", sa.Numeric(7, 2)),
        sa.Column("klasse", sa.String(2)),
        sa.Column("energietraeger", sa.String(100)),
        sa.Column("ausgestellt_am", sa.Date()),
        sa.Column("gueltig_bis", sa.Date()),
    )
    op.create_table(
        "bankunterlagen_abwahl",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("art", sa.String(30), nullable=False),
        *[sa.Column(f"{ziel}_id", sa.Integer(), sa.ForeignKey(f"{tabelle}.id", name=f"fk_bankunterlagen_abwahl_{ziel}", ondelete="CASCADE"))
          for ziel, tabelle in ZIELE],
        sa.CheckConstraint("(immobilie_id IS NOT NULL) + (erwerb_id IS NOT NULL) + (einheit_id IS NOT NULL) = 1", name="ck_bankunterlagen_abwahl_ziel"),
        *[sa.UniqueConstraint("art", f"{ziel}_id", name=f"uq_bankunterlagen_abwahl_{ziel}") for ziel, _ in ZIELE],
    )
    for ziel, _ in ZIELE:
        op.create_index(f"ix_bankunterlagen_abwahl_{ziel}_id", "bankunterlagen_abwahl", [f"{ziel}_id"])
    op.create_table(
        "bankunterlagen_fristen",
        sa.Column("art", sa.String(30), primary_key=True),
        sa.Column("monate", sa.Integer(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("bankunterlagen_fristen")
    for ziel, _ in ZIELE:
        op.drop_index(f"ix_bankunterlagen_abwahl_{ziel}_id", table_name="bankunterlagen_abwahl")
    op.drop_table("bankunterlagen_abwahl")
    op.drop_table("energieausweise")
