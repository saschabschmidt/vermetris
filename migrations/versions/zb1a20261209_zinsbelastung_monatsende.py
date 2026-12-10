"""Zinsbelastung und Ratentag je Darlehen.

Neue Spalten:
- ``darlehen.zinsbelastung``: leer = Zinsen werden mit der Rate abgerechnet
  (bisheriges Verhalten), ``monatsende`` = die Bank schlägt die Zinsen am
  Monatsletzten dem Darlehen zu und die Rate bezahlt sie.
- ``darlehen.ratentag``: leer = am Tag der ersten Rate (bisheriges Verhalten),
  ``monatsende`` = jeweils am Monatsletzten.
"""

import sqlalchemy as sa
from alembic import op


revision = "zb1a20261209"
down_revision = "am1a20261206"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("darlehen", sa.Column("zinsbelastung", sa.String(), nullable=True))
    op.add_column("darlehen", sa.Column("ratentag", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("darlehen", "ratentag")
    op.drop_column("darlehen", "zinsbelastung")
