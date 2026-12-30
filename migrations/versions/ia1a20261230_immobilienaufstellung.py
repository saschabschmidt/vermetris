"""Angaben für die Immobilienaufstellung.

Neue Spalten ``immobilien.baujahr``, ``immobilien.grundstuecksflaeche`` und ``darlehen.grundschuld``.
Alle bleiben leer, bis sie eingetragen werden; vorhandene Daten ändern sich nicht.
"""

import sqlalchemy as sa
from alembic import op


revision = "ia1a20261230"
down_revision = "ea1a20261230"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("immobilien", sa.Column("baujahr", sa.Integer(), nullable=True))
    op.add_column("immobilien", sa.Column("grundstuecksflaeche", sa.Numeric(12, 2), nullable=True))
    op.add_column("darlehen", sa.Column("grundschuld", sa.Numeric(12, 2), nullable=True))


def downgrade() -> None:
    op.drop_column("darlehen", "grundschuld")
    op.drop_column("immobilien", "grundstuecksflaeche")
    op.drop_column("immobilien", "baujahr")
