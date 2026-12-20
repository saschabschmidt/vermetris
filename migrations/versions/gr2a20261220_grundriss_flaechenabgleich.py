"""Grundrisse: Entscheidung zur Fläche der Einheit (übernommen oder behalten)."""

import sqlalchemy as sa
from alembic import op

revision = "gr2a20261220"
down_revision = "gr1a20261220"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("grundrisse") as batch:
        batch.add_column(sa.Column("flaechenabgleich", sa.String(12)))
        batch.add_column(sa.Column("flaechenabgleich_am", sa.DateTime()))
        batch.create_check_constraint("ck_grundrisse_flaechenabgleich", "flaechenabgleich IN ('uebernommen', 'behalten')")


def downgrade() -> None:
    with op.batch_alter_table("grundrisse") as batch:
        batch.drop_constraint("ck_grundrisse_flaechenabgleich", type_="check")
        batch.drop_column("flaechenabgleich_am")
        batch.drop_column("flaechenabgleich")
