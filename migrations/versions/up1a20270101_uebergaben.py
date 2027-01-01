"""Übergaben beim Ein- und Auszug: Protokoll, Fotos und Nachträge."""

import sqlalchemy as sa
from alembic import op

revision = "up1a20270101"
down_revision = "ea1a20261230"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "uebergaben",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("mietvertrag_id", sa.Integer(), sa.ForeignKey("mietvertraege.id", name="fk_uebergaben_mietvertrag"), nullable=False),
        sa.Column("art", sa.String(10), nullable=False),
        sa.Column("status", sa.String(15), nullable=False),
        sa.Column("termin_am", sa.Date()),
        sa.Column("termin_uhrzeit", sa.String(5)),
        sa.Column("uebergeben_am", sa.Date()),
        sa.Column("unterschrift", sa.String(20), nullable=False),
        sa.Column("unterschrift_notiz", sa.Text()),
        sa.Column("inhalt", sa.JSON(), nullable=False),
        sa.Column("notiz", sa.Text()),
        sa.Column("protokoll_dokument_id", sa.Integer(), sa.ForeignKey("dokumente.id", name="fk_uebergaben_protokoll")),
        sa.Column("frist_erledigt_am", sa.Date()),
        sa.Column("abgeschlossen_am", sa.DateTime()),
        sa.Column("erstellt_am", sa.DateTime(), nullable=False),
        sa.Column("geaendert_am", sa.DateTime(), nullable=False),
        sa.CheckConstraint("art IN ('einzug', 'auszug')", name="ck_uebergaben_art"),
        sa.CheckConstraint("status IN ('entwurf', 'abgeschlossen')", name="ck_uebergaben_status"),
        sa.CheckConstraint("unterschrift IN ('offen', 'beide', 'verweigert', 'nicht_erschienen')", name="ck_uebergaben_unterschrift"),
    )
    op.create_index("ix_uebergaben_mietvertrag_id", "uebergaben", ["mietvertrag_id"])
    op.create_index("ix_uebergaben_protokoll_dokument_id", "uebergaben", ["protokoll_dokument_id"])
    op.create_table(
        "uebergabe_fotos",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("uebergabe_id", sa.Integer(),
                  sa.ForeignKey("uebergaben.id", name="fk_uebergabe_fotos_uebergabe", ondelete="CASCADE"), nullable=False),
        sa.Column("dokument_id", sa.Integer(), sa.ForeignKey("dokumente.id", name="fk_uebergabe_fotos_dokument"), nullable=False),
        sa.Column("raum_id", sa.String(40)),
        sa.UniqueConstraint("uebergabe_id", "dokument_id", name="uq_uebergabe_foto"),
    )
    op.create_index("ix_uebergabe_fotos_uebergabe_id", "uebergabe_fotos", ["uebergabe_id"])
    op.create_index("ix_uebergabe_fotos_dokument_id", "uebergabe_fotos", ["dokument_id"])
    op.create_table(
        "uebergabe_nachtraege",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("uebergabe_id", sa.Integer(),
                  sa.ForeignKey("uebergaben.id", name="fk_uebergabe_nachtraege_uebergabe", ondelete="CASCADE"), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("erstellt_am", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_uebergabe_nachtraege_uebergabe_id", "uebergabe_nachtraege", ["uebergabe_id"])


def downgrade() -> None:
    op.drop_index("ix_uebergabe_nachtraege_uebergabe_id", table_name="uebergabe_nachtraege")
    op.drop_table("uebergabe_nachtraege")
    op.drop_index("ix_uebergabe_fotos_dokument_id", table_name="uebergabe_fotos")
    op.drop_index("ix_uebergabe_fotos_uebergabe_id", table_name="uebergabe_fotos")
    op.drop_table("uebergabe_fotos")
    op.drop_index("ix_uebergaben_protokoll_dokument_id", table_name="uebergaben")
    op.drop_index("ix_uebergaben_mietvertrag_id", table_name="uebergaben")
    op.drop_table("uebergaben")
