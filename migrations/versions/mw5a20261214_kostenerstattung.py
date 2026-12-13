"""Erstattungen zu Kosten im Mahnvorgang und in der Zwangsvollstreckung."""

import sqlalchemy as sa
from alembic import op

revision = "mw5a20261214"
down_revision = "mw4b20261213"
branch_labels = None
depends_on = None

PRUEFUNG = (
    "(erstattet_betrag IS NULL AND erstattet_am IS NULL AND erstattung_ausgabe_id IS NULL) OR "
    "({art}erstattet_betrag > 0 AND erstattet_betrag <= betrag AND erstattet_am IS NOT NULL)"
)
TABELLEN = {
    "mahnposten": "art IN ('kosten', 'sonstiges') AND ",
    "vollstreckungskosten": "",
}


def upgrade() -> None:
    for tabelle, art in TABELLEN.items():
        with op.batch_alter_table(tabelle) as batch:
            batch.add_column(sa.Column("erstattet_betrag", sa.Numeric(12, 2)))
            batch.add_column(sa.Column("erstattet_am", sa.Date()))
            batch.add_column(sa.Column("erstattung_ausgabe_id", sa.Integer()))
            batch.create_foreign_key(f"fk_{tabelle}_erstattung_ausgabe", "ausgaben", ["erstattung_ausgabe_id"], ["id"],
                                     ondelete="SET NULL")
            batch.create_index(f"ix_{tabelle}_erstattung_ausgabe_id", ["erstattung_ausgabe_id"])
            batch.create_check_constraint(f"ck_{tabelle}_erstattung", PRUEFUNG.format(art=art))


def downgrade() -> None:
    for tabelle in TABELLEN:
        with op.batch_alter_table(tabelle) as batch:
            batch.drop_constraint(f"ck_{tabelle}_erstattung", type_="check")
            batch.drop_index(f"ix_{tabelle}_erstattung_ausgabe_id")
            batch.drop_constraint(f"fk_{tabelle}_erstattung_ausgabe", type_="foreignkey")
            batch.drop_column("erstattung_ausgabe_id")
            batch.drop_column("erstattet_am")
            batch.drop_column("erstattet_betrag")
