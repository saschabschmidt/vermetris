"""Wirtschaftsplan: mehrere Fassungen mit demselben Gültigkeitsdatum (rückwirkend neu beschlossener Plan)."""

import sqlalchemy as sa
from alembic import op

revision = "wj5a20261223"
down_revision = "mw8a20261221"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("wirtschaftsplaene") as batch:
        batch.add_column(sa.Column("fassung", sa.Integer(), nullable=False, server_default="1"))
        batch.drop_constraint("uq_wirtschaftsplan_einheit_ab", type_="unique")
        batch.create_unique_constraint("uq_wirtschaftsplan_einheit_ab_fassung", ["einheit_id", "gueltig_ab", "fassung"])


def downgrade() -> None:
    # Das alte Schema kennt je Datum nur einen Plan. Ersetzte Fassungen still zu löschen, würde Daten vernichten.
    if op.get_bind().execute(sa.text("SELECT 1 FROM wirtschaftsplaene WHERE fassung > 1 LIMIT 1")).first() is not None:
        raise RuntimeError("Es gibt ersetzte Wirtschaftspläne mit demselben Gültigkeitsdatum. Bitte zuerst die neueren Fassungen löschen.")
    with op.batch_alter_table("wirtschaftsplaene") as batch:
        batch.drop_constraint("uq_wirtschaftsplan_einheit_ab_fassung", type_="unique")
        batch.create_unique_constraint("uq_wirtschaftsplan_einheit_ab", ["einheit_id", "gueltig_ab"])
        batch.drop_column("fassung")
