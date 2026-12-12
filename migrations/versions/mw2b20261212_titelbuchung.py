"""Verfolgbare Zuordnungen und Forderungen aus Titelbuchungen."""
from alembic import op
import sqlalchemy as sa

from app.geld import Geld


revision = "mw2b20261212"
down_revision = "mw2a20261212"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("mahnzahlungen", sa.Column("gebucht_fingerabdruck", sa.String(64)))
    op.add_column("mahnzahlungen", sa.Column("gebucht_am", sa.DateTime()))
    op.add_column("mahnzahlungen", sa.Column("gebucht_rest", Geld()))
    with op.batch_alter_table("forderungen") as batch:
        batch.add_column(sa.Column("mahnzahlung_id", sa.Integer()))
        batch.create_foreign_key("fk_forderungen_mahnzahlung", "mahnzahlungen",
                                 ["mahnzahlung_id"], ["id"], ondelete="CASCADE")
        batch.create_unique_constraint("uq_forderung_mahnzahlung_typ", ["mahnzahlung_id", "typ"])
    with op.batch_alter_table("zahlung_zuordnungen") as batch:
        batch.add_column(sa.Column("mahnzahlung_id", sa.Integer()))
        batch.create_foreign_key("fk_zuordnungen_mahnzahlung", "mahnzahlungen",
                                 ["mahnzahlung_id"], ["id"], ondelete="CASCADE")
        batch.create_index("ix_zahlung_zuordnungen_mahnzahlung_id", ["mahnzahlung_id"])


def downgrade() -> None:
    op.execute("DELETE FROM zahlung_zuordnungen WHERE forderung_id IN "
               "(SELECT id FROM forderungen WHERE mahnzahlung_id IS NOT NULL)")
    op.execute("UPDATE zahlung_zuordnungen SET methode = 'manuell' WHERE mahnzahlung_id IS NOT NULL")
    op.execute("DELETE FROM forderungen WHERE mahnzahlung_id IS NOT NULL")
    with op.batch_alter_table("zahlung_zuordnungen") as batch:
        batch.drop_index("ix_zahlung_zuordnungen_mahnzahlung_id")
        batch.drop_constraint("fk_zuordnungen_mahnzahlung", type_="foreignkey")
        batch.drop_column("mahnzahlung_id")
    with op.batch_alter_table("forderungen") as batch:
        batch.drop_constraint("uq_forderung_mahnzahlung_typ", type_="unique")
        batch.drop_constraint("fk_forderungen_mahnzahlung", type_="foreignkey")
        batch.drop_column("mahnzahlung_id")
    op.drop_column("mahnzahlungen", "gebucht_rest")
    op.drop_column("mahnzahlungen", "gebucht_am")
    op.drop_column("mahnzahlungen", "gebucht_fingerabdruck")
