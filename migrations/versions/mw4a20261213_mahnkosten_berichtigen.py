"""Auch Kosten und sonstige Mahnposten berichtigen."""

from alembic import op

revision = "mw4a20261213"
down_revision = "nh1a20261211"
branch_labels = None
depends_on = None

NAME = "ck_mahnposten_berichtigung"


def _ersetzen(art: str) -> None:
    with op.batch_alter_table("mahnposten") as batch:
        batch.drop_constraint(NAME, type_="check")
        batch.create_check_constraint(
            NAME,
            "(berechtigt_betrag IS NULL AND berechtigt_begruendung IS NULL) OR "
            f"({art} AND berechtigt_betrag IS NOT NULL AND berechtigt_betrag BETWEEN 0 AND betrag "
            "AND berechtigt_begruendung IS NOT NULL AND length(trim(berechtigt_begruendung)) > 0)",
        )


def upgrade() -> None:
    _ersetzen("art <> 'zinsen'")


def downgrade() -> None:
    op.execute("UPDATE mahnposten SET berechtigt_betrag = NULL, berechtigt_begruendung = NULL "
               "WHERE art IN ('kosten', 'sonstiges')")
    _ersetzen("art = 'hauptforderung'")
