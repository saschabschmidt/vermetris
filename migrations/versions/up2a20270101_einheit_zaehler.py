"""Zähler je Einheit und nachgetragene alte Übergabeprotokolle."""

import sqlalchemy as sa
from alembic import op

revision = "up2a20270101"
down_revision = "up1a20270101"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "einheit_zaehler",
        sa.Column("einheit_id", sa.Integer(), sa.ForeignKey("einheiten.id", name="fk_einheit_zaehler_einheit", ondelete="CASCADE"),
                  primary_key=True),
        sa.Column("zaehler", sa.JSON(), nullable=False),
    )
    op.add_column("uebergaben", sa.Column("nachgetragen", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("uebergaben", "nachgetragen")
    op.drop_table("einheit_zaehler")
