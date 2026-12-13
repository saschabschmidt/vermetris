"""Maßnahmen und Kosten der Zwangsvollstreckung erfassen."""

import sqlalchemy as sa
from alembic import op

revision = "mw3b20261213"
down_revision = "mw3a20261213"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "vollstreckungsmassnahmen",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("vorgang_id", sa.Integer(), sa.ForeignKey("mahnvorgaenge.id", ondelete="CASCADE"), nullable=False),
        sa.Column("art", sa.String(), nullable=False),
        sa.Column("beantragt_am", sa.Date(), nullable=False),
        sa.Column("stelle", sa.String()),
        sa.Column("aktenzeichen", sa.String()),
        sa.Column("status", sa.String(), nullable=False, server_default="beantragt"),
        sa.Column("erledigt_am", sa.Date()),
        sa.Column("dokument_id", sa.Integer(), sa.ForeignKey("dokumente.id", ondelete="SET NULL")),
        sa.Column("bemerkung", sa.Text()),
        sa.Column("erstellt_am", sa.DateTime(), nullable=False),
        sa.Column("geaendert_am", sa.DateTime(), nullable=False),
        sa.CheckConstraint("art IN ('gerichtsvollzieher', 'vermoegensauskunft', 'pfaendung_forderung', 'sonstige')",
                           name="ck_vollstreckungsmassnahme_art"),
        sa.CheckConstraint("status IN ('beantragt', 'laeuft', 'erfolgreich', 'teilweise', 'fruchtlos', 'zurueckgenommen')",
                           name="ck_vollstreckungsmassnahme_status"),
        sa.CheckConstraint("erledigt_am IS NULL OR erledigt_am >= beantragt_am",
                           name="ck_vollstreckungsmassnahme_erledigt"),
    )
    op.create_index("ix_vollstreckungsmassnahmen_vorgang_id", "vollstreckungsmassnahmen", ["vorgang_id"])
    op.create_index("ix_vollstreckungsmassnahmen_dokument_id", "vollstreckungsmassnahmen", ["dokument_id"])
    op.create_table(
        "vollstreckungskosten",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("massnahme_id", sa.Integer(), sa.ForeignKey("vollstreckungsmassnahmen.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("bezeichnung", sa.String(), nullable=False),
        sa.Column("betrag", sa.Numeric(12, 2), nullable=False),
        sa.Column("entstanden_am", sa.Date(), nullable=False),
        sa.Column("kostenart", sa.String()),
        sa.Column("ausgabe_id", sa.Integer(), sa.ForeignKey("ausgaben.id", ondelete="SET NULL")),
        sa.Column("berechtigt_betrag", sa.Numeric(12, 2)),
        sa.Column("berechtigt_begruendung", sa.Text()),
        sa.CheckConstraint("betrag >= 0", name="ck_vollstreckungskosten_betrag"),
        sa.CheckConstraint("kostenart IN ('gerichtskosten', 'anwaltskosten', 'auslagen', 'mahnkosten', 'sonstige')",
                           name="ck_vollstreckungskosten_kostenart"),
        sa.CheckConstraint(
            "(berechtigt_betrag IS NULL AND berechtigt_begruendung IS NULL) OR "
            "(berechtigt_betrag IS NOT NULL AND berechtigt_betrag BETWEEN 0 AND betrag "
            "AND berechtigt_begruendung IS NOT NULL AND length(trim(berechtigt_begruendung)) > 0)",
            name="ck_vollstreckungskosten_berichtigung",
        ),
    )
    op.create_index("ix_vollstreckungskosten_massnahme_id", "vollstreckungskosten", ["massnahme_id"])
    op.create_index("ix_vollstreckungskosten_ausgabe_id", "vollstreckungskosten", ["ausgabe_id"])


def downgrade() -> None:
    op.drop_table("vollstreckungskosten")
    op.drop_table("vollstreckungsmassnahmen")
