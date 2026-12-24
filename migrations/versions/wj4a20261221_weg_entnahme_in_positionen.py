"""WEG-Jahresabrechnung: angeben, ob die aus der Rücklage finanzierten Kosten in den Positionen stehen."""

import sqlalchemy as sa
from alembic import op

revision = "wj4a20261221"
down_revision = "wj5a20261223"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("weg_abrechnungen") as batch:
        batch.add_column(sa.Column("entnahme_in_positionen", sa.Boolean(), nullable=False, server_default=sa.false()))
    # Bestehende Abrechnungen rechnen weiter wie bisher: Eine eingetragene Entnahme mindert die Abrechnungsspitze.
    t = sa.table("weg_abrechnungen", sa.column("entnahme_in_positionen", sa.Boolean()),
                 sa.column("ruecklage_entnahme_erhaltung", sa.Numeric()))
    op.execute(t.update().where(t.c.ruecklage_entnahme_erhaltung > 0).values(entnahme_in_positionen=True))


def downgrade() -> None:
    with op.batch_alter_table("weg_abrechnungen") as batch:
        batch.drop_column("entnahme_in_positionen")
