"""WEG-Jahresabrechnung: Zuführung zur Rücklage je nach Verwaltung in der Abrechnungsspitze."""

import sqlalchemy as sa
from alembic import op

revision = "wj6a20261226"
down_revision = "wj5a20261223"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("weg_abrechnungen", sa.Column("zufuehrung_in_spitze", sa.Boolean(), server_default=sa.false(), nullable=False))


def downgrade() -> None:
    with op.batch_alter_table("weg_abrechnungen") as batch:
        batch.drop_column("zufuehrung_in_spitze")
