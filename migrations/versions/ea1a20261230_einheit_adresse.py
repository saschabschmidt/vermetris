"""Adresse je Einheit.

Neue Spalte ``einheiten.adresse`` für Objekte mit mehreren Hausnummern, z. B. eine WEG.
Leer gilt weiter die Adresse des Objekts; vorhandene Daten bleiben unverändert.
"""

import sqlalchemy as sa
from alembic import op


revision = "ea1a20261230"
down_revision = "te1a20261230"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("einheiten", sa.Column("adresse", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("einheiten", "adresse")
