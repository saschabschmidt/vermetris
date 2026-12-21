"""WEG-Jahresabrechnung: angeben, ob die aus der Rücklage finanzierten Kosten in den Positionen stehen."""

import sqlalchemy as sa
from alembic import op

revision = "wj4a20261221"
down_revision = "gr3a20261220"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Bestehende Abrechnungen: Die Entnahme bleibt eingetragen, wirkt aber erst wieder auf die Abrechnungsspitze,
    # wenn beim Bearbeiten angegeben wird, dass die finanzierten Kosten in den Positionen stehen.
    with op.batch_alter_table("weg_abrechnungen") as batch:
        batch.add_column(sa.Column("entnahme_in_positionen", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table("weg_abrechnungen") as batch:
        batch.drop_column("entnahme_in_positionen")
