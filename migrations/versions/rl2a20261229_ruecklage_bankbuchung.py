"""Rücklagen: Bankbuchungen zuordnen, Bestand wahlweise nach gebuchten Zuführungen."""

import sqlalchemy as sa
from alembic import op

revision = "rl2a20261229"
down_revision = "rl1a20261229"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("ruecklagen") as batch:
        batch.add_column(sa.Column("zufuehrung_gebucht", sa.Boolean(), nullable=False, server_default=sa.false()))
    with op.batch_alter_table("bank_zuordnungen") as batch:
        batch.add_column(sa.Column("ruecklage_bewegung_id", sa.Integer()))
        batch.create_foreign_key("fk_bank_zuordnungen_ruecklagebewegung", "ruecklage_bewegungen", ["ruecklage_bewegung_id"], ["id"],
                                 ondelete="SET NULL")
        batch.create_index("ix_bank_zuordnungen_ruecklage_bewegung_id", ["ruecklage_bewegung_id"])


def downgrade() -> None:
    with op.batch_alter_table("bank_zuordnungen") as batch:
        batch.drop_index("ix_bank_zuordnungen_ruecklage_bewegung_id")
        batch.drop_constraint("fk_bank_zuordnungen_ruecklagebewegung", type_="foreignkey")
        batch.drop_column("ruecklage_bewegung_id")
    with op.batch_alter_table("ruecklagen") as batch:
        batch.drop_column("zufuehrung_gebucht")
