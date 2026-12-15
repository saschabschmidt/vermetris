"""Verweise auf die gebuchte Abrechnungsspitze und den Ausgleich zum Wirtschaftsplan."""

import sqlalchemy as sa
from alembic import op

revision = "wj3a20261215"
down_revision = "wj2a20261215"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("weg_abrechnungen") as batch:
        batch.add_column(sa.Column("spitze_ausgabe_id", sa.Integer()))
        batch.create_foreign_key("fk_weg_abrechnung_spitze_ausgabe", "ausgaben", ["spitze_ausgabe_id"], ["id"], ondelete="SET NULL")
        batch.create_index("ix_weg_abrechnungen_spitze_ausgabe_id", ["spitze_ausgabe_id"])
    with op.batch_alter_table("wirtschaftsplaene") as batch:
        batch.add_column(sa.Column("ausgleich_ausgabe_id", sa.Integer()))
        batch.create_foreign_key("fk_wirtschaftsplan_ausgleich_ausgabe", "ausgaben", ["ausgleich_ausgabe_id"], ["id"], ondelete="SET NULL")
        batch.create_index("ix_wirtschaftsplaene_ausgleich_ausgabe_id", ["ausgleich_ausgabe_id"])


def downgrade() -> None:
    with op.batch_alter_table("wirtschaftsplaene") as batch:
        batch.drop_index("ix_wirtschaftsplaene_ausgleich_ausgabe_id")
        batch.drop_constraint("fk_wirtschaftsplan_ausgleich_ausgabe", type_="foreignkey")
        batch.drop_column("ausgleich_ausgabe_id")
    with op.batch_alter_table("weg_abrechnungen") as batch:
        batch.drop_index("ix_weg_abrechnungen_spitze_ausgabe_id")
        batch.drop_constraint("fk_weg_abrechnung_spitze_ausgabe", type_="foreignkey")
        batch.drop_column("spitze_ausgabe_id")
