"""Zwangsvollstreckung: vom Gerichtsvollzieher einbehaltene Kosten."""

import sqlalchemy as sa
from alembic import op

revision = "mw8a20261221"
down_revision = "gr3a20261220"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("vollstreckungskosten") as batch:
        batch.add_column(sa.Column("einbehalt_mahnzahlung_id", sa.Integer()))
        batch.add_column(sa.Column("einbehalt_ausgabe", sa.Boolean(create_constraint=True, name="ck_vollstreckungskosten_einbehalt_ausgabe"),
                                   nullable=False, server_default=sa.false()))
        batch.create_foreign_key("fk_vollstreckungskosten_einbehalt_mahnzahlung", "mahnzahlungen",
                                 ["einbehalt_mahnzahlung_id"], ["id"], ondelete="SET NULL")
        batch.create_index("ix_vollstreckungskosten_einbehalt_mahnzahlung_id", ["einbehalt_mahnzahlung_id"])


def downgrade() -> None:
    with op.batch_alter_table("vollstreckungskosten") as batch:
        batch.drop_constraint("ck_vollstreckungskosten_einbehalt_ausgabe", type_="check")
        batch.drop_index("ix_vollstreckungskosten_einbehalt_mahnzahlung_id")
        batch.drop_constraint("fk_vollstreckungskosten_einbehalt_mahnzahlung", type_="foreignkey")
        batch.drop_column("einbehalt_ausgabe")
        batch.drop_column("einbehalt_mahnzahlung_id")
