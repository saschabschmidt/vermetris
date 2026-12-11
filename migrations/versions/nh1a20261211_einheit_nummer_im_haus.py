"""Nummer im Haus je Einheit.

Neue Spalte ``einheiten.nummer_im_haus``: Nummer der Hausverwaltung, an Klingel
und Briefkasten. Erscheint in Schreiben an Mieter und Verwaltung statt der
eigenen Bezeichnung.
"""

import sqlalchemy as sa
from alembic import op


revision = "nh1a20261211"
down_revision = "zb1a20261209"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("einheiten", sa.Column("nummer_im_haus", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("einheiten", "nummer_im_haus")
