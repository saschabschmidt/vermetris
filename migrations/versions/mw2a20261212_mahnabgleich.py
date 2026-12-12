"""Mahnabgleich, Gerichtsdaten und Vorschlag aus der Vorstufe."""
from alembic import op
import sqlalchemy as sa


revision = "mw2a20261212"
down_revision = "mw1a20261212"
branch_labels = None
depends_on = None

KOSTENART = (
    "kostenart IS NULL OR (art = 'kosten' AND "
    "kostenart IN ('gerichtskosten', 'anwaltskosten', 'auslagen', 'mahnkosten', 'sonstige'))"
)


def upgrade() -> None:
    op.add_column("mahnstufen", sa.Column("beantragt_am", sa.Date()))
    op.add_column("mahnstufen", sa.Column("gericht_bundesland", sa.String(2)))
    op.add_column("mahnstufen", sa.Column("aus_vorstufe", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("mahnposten", sa.Column("kostenart", sa.String(), sa.CheckConstraint(
        KOSTENART, name="ck_mahnposten_kostenart",
    )))


def downgrade() -> None:
    with op.batch_alter_table("mahnposten") as batch:
        batch.drop_constraint("ck_mahnposten_kostenart", type_="check")
        batch.drop_column("kostenart")
    with op.batch_alter_table("mahnstufen") as batch:
        batch.drop_column("aus_vorstufe")
        batch.drop_column("gericht_bundesland")
        batch.drop_column("beantragt_am")
