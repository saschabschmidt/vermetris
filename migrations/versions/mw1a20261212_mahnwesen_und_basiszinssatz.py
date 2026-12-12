"""Basiszinssätze, Mahnvorgänge und ihre Verknüpfungen."""

from alembic import op
import sqlalchemy as sa


revision = "mw1a20261212"
down_revision = "zb1a20261209"
branch_labels = None
depends_on = None


def upgrade() -> None:
    gueltig_ab = sa.Column("gueltig_ab", sa.Date(), nullable=False)
    op.create_table(
        'basiszinssaetze',
        sa.Column('id', sa.Integer(), nullable=False),
        gueltig_ab,
        sa.Column('satz', sa.Numeric(precision=8, scale=4), nullable=False),
        sa.Column('quelle', sa.String(), nullable=False),
        sa.Column('geaendert_am', sa.DateTime(), nullable=False),
        sa.CheckConstraint((sa.extract("day", gueltig_ab) == 1) & sa.extract("month", gueltig_ab).in_((1, 7)),
                           name="ck_basiszins_halbjahr"),
        sa.CheckConstraint("quelle IN ('mitgeliefert', 'bundesbank', 'manuell')", name='ck_basiszins_quelle'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('gueltig_ab')
    )
    op.create_table(
        'mahnvorgaenge',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('mietvertrag_id', sa.Integer(), nullable=False),
        sa.Column('bezeichnung', sa.String(), nullable=False),
        sa.Column('status', sa.String(), server_default='offen', nullable=False),
        sa.Column('zinsmethode', sa.String(), server_default='30/360 US', nullable=False),
        sa.Column('bemerkung', sa.Text(), nullable=True),
        sa.Column('erstellt_am', sa.DateTime(), nullable=False),
        sa.Column('geaendert_am', sa.DateTime(), nullable=False),
        sa.CheckConstraint("status IN ('offen', 'ruhend', 'erledigt')", name='ck_mahnvorgang_status'),
        sa.CheckConstraint("zinsmethode IN ('30/360', '30/360 US', 'act/365', 'act/act')", name='ck_mahnvorgang_zinsmethode'),
        sa.ForeignKeyConstraint(['mietvertrag_id'], ['mietvertraege.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_mahnvorgaenge_mietvertrag_id', 'mahnvorgaenge', ['mietvertrag_id'], unique=False)

    op.create_table(
        'mahnstufen',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('vorgang_id', sa.Integer(), nullable=False),
        sa.Column('art', sa.String(), nullable=False),
        sa.Column('datum', sa.Date(), nullable=False),
        sa.Column('zugestellt_am', sa.Date(), nullable=True),
        sa.Column('gericht', sa.String(), nullable=True),
        sa.Column('aktenzeichen', sa.String(), nullable=True),
        sa.Column('zinsen_berechnet_bis', sa.Date(), nullable=True),
        sa.Column('dokument_id', sa.Integer(), nullable=True),
        sa.Column('bemerkung', sa.Text(), nullable=True),
        sa.CheckConstraint("art IN ('mahnung', 'mahnbescheid', 'vollstreckungsbescheid', 'urteil', 'vergleich', 'sonstiger_titel')", name='ck_mahnstufe_art'),
        sa.ForeignKeyConstraint(['dokument_id'], ['dokumente.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['vorgang_id'], ['mahnvorgaenge.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_mahnstufen_dokument_id', 'mahnstufen', ['dokument_id'], unique=False)
    op.create_index('ix_mahnstufen_vorgang_id', 'mahnstufen', ['vorgang_id'], unique=False)

    op.create_table(
        'mahnposten',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('stufe_id', sa.Integer(), nullable=False),
        sa.Column('art', sa.String(), nullable=False),
        sa.Column('bezeichnung', sa.String(), nullable=False),
        sa.Column('betrag', sa.Numeric(12, 2), nullable=False),
        sa.Column('rang', sa.Integer(), nullable=True),
        sa.Column('zins_art', sa.String(), server_default='keine', nullable=False),
        sa.Column('zins_wert', sa.Numeric(precision=8, scale=4), nullable=True),
        sa.Column('zinsen_ab', sa.Date(), nullable=True),
        sa.Column('berechtigt_betrag', sa.Numeric(12, 2), nullable=True),
        sa.Column('berechtigt_begruendung', sa.Text(), nullable=True),
        sa.CheckConstraint("(art = 'hauptforderung' AND rang IS NOT NULL AND rang >= 0) OR (art <> 'hauptforderung' AND rang IS NULL)", name='ck_mahnposten_rang'),
        sa.CheckConstraint("(berechtigt_betrag IS NULL AND berechtigt_begruendung IS NULL) OR (art = 'hauptforderung' AND berechtigt_betrag BETWEEN 0 AND betrag AND berechtigt_begruendung IS NOT NULL AND length(trim(berechtigt_begruendung)) > 0)", name='ck_mahnposten_berichtigung'),
        sa.CheckConstraint("(zins_art = 'keine' AND zins_wert IS NULL AND zinsen_ab IS NULL) OR (zins_art IN ('basis_plus', 'fest') AND art <> 'zinsen' AND zins_wert IS NOT NULL AND zinsen_ab IS NOT NULL)", name='ck_mahnposten_zinsregel'),
        sa.CheckConstraint("art IN ('hauptforderung', 'zinsen', 'kosten', 'sonstiges')", name='ck_mahnposten_art'),
        sa.CheckConstraint('betrag >= 0', name='ck_mahnposten_betrag'),
        sa.ForeignKeyConstraint(['stufe_id'], ['mahnstufen.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_mahnposten_stufe_id', 'mahnposten', ['stufe_id'], unique=False)

    op.create_table(
        'mahnposten_forderungen',
        sa.Column('posten_id', sa.Integer(), nullable=False),
        sa.Column('forderung_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['forderung_id'], ['forderungen.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['posten_id'], ['mahnposten.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('posten_id', 'forderung_id')
    )
    op.create_index('ix_mahnposten_forderungen_forderung_id', 'mahnposten_forderungen', ['forderung_id'], unique=False)

    op.create_table(
        'mahnzahlungen',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('vorgang_id', sa.Integer(), nullable=False),
        sa.Column('datum', sa.Date(), nullable=False),
        sa.Column('betrag', sa.Numeric(12, 2), nullable=False),
        sa.Column('anrechnung', sa.String(), server_default='gesetzlich', nullable=False),
        sa.Column('posten_id', sa.Integer(), nullable=True),
        sa.Column('zahlung_id', sa.Integer(), nullable=True),
        sa.Column('im_titel_beruecksichtigt', sa.Boolean(create_constraint=True, name='ck_mahnzahlung_beruecksichtigt'), server_default=sa.true(), nullable=False),
        sa.Column('bemerkung', sa.Text(), nullable=True),
        sa.CheckConstraint("(anrechnung = 'gesetzlich' AND posten_id IS NULL) OR (anrechnung = 'posten' AND posten_id IS NOT NULL)", name='ck_mahnzahlung_anrechnung'),
        sa.CheckConstraint('betrag > 0', name='ck_mahnzahlung_betrag'),
        sa.ForeignKeyConstraint(['posten_id'], ['mahnposten.id'], ),
        sa.ForeignKeyConstraint(['vorgang_id'], ['mahnvorgaenge.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['zahlung_id'], ['zahlungen.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_mahnzahlungen_posten_id', 'mahnzahlungen', ['posten_id'], unique=False)
    op.create_index('ix_mahnzahlungen_vorgang_id', 'mahnzahlungen', ['vorgang_id'], unique=False)
    op.create_index('ix_mahnzahlungen_zahlung_id', 'mahnzahlungen', ['zahlung_id'], unique=False)


def downgrade() -> None:
    for tabelle in ("mahnzahlungen", "mahnposten_forderungen", "mahnposten",
                    "mahnstufen", "mahnvorgaenge", "basiszinssaetze"):
        op.drop_table(tabelle)
