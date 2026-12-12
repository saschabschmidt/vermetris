"""Nummer im Haus und halbe Zimmer je Einheit.

- Neue Spalte ``einheiten.nummer_im_haus``: Nummer der Hausverwaltung, an Klingel
  und Briefkasten. Erscheint in Schreiben an Mieter und Verwaltung statt der
  eigenen Bezeichnung.
- ``einheiten.zimmeranzahl`` wird FLOAT statt INTEGER, damit 2,5 Zimmer möglich sind.
  Ohne Neuaufbau der Tabelle (andere Tabellen verweisen auf ``einheiten``): neue
  Spalte anlegen, Werte kopieren, alte Spalte entfernen, neue umbenennen.
"""

import sqlalchemy as sa
from alembic import op


revision = "nh1a20261211"
down_revision = "mw2a20261212"
branch_labels = None
depends_on = None


def _zimmer_umstellen(typ: str) -> None:
    op.execute(f"ALTER TABLE einheiten ADD COLUMN zimmeranzahl_neu {typ}")
    op.execute(f"UPDATE einheiten SET zimmeranzahl_neu = "
               f"{'zimmeranzahl' if typ == 'FLOAT' else 'CAST(ROUND(zimmeranzahl) AS INTEGER)'}")
    op.execute("ALTER TABLE einheiten DROP COLUMN zimmeranzahl")
    op.execute("ALTER TABLE einheiten RENAME COLUMN zimmeranzahl_neu TO zimmeranzahl")


def upgrade() -> None:
    op.add_column("einheiten", sa.Column("nummer_im_haus", sa.String(), nullable=True))
    _zimmer_umstellen("FLOAT")


def downgrade() -> None:
    _zimmer_umstellen("INTEGER")
    op.drop_column("einheiten", "nummer_im_haus")
