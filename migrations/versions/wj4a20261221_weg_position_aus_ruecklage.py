"""WEG-Jahresabrechnung: Positionen als aus der Erhaltungsrücklage bezahlt kennzeichnen."""

import sqlalchemy as sa
from alembic import op

revision = "wj4a20261221"
down_revision = "gr3a20261220"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Bestehende Abrechnungen behalten ihre eingetragene Entnahme, bis sie neu gespeichert werden.
    with op.batch_alter_table("weg_abrechnung_positionen") as batch:
        batch.add_column(sa.Column("aus_ruecklage", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table("weg_abrechnung_positionen") as batch:
        batch.drop_column("aus_ruecklage")
