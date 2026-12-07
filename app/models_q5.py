"""Additive, eigenständige steuerliche Zuordnung.

Eigentum und wirtschaftliche Abrechnung bleiben getrennt. Zeiträume sind inklusiv.
Keine steuerliche Fachentscheidung allein durch Persistenz eines Datensatzes.
"""
from sqlalchemy import Boolean, CheckConstraint, Column, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint

from app.models import Base


class SteuerZurechnungskreis(Base):
    __tablename__ = "steuer_zurechnungskreise"
    __table_args__ = (
        CheckConstraint("rechtsform IN ('alleineigentum', 'bruchteil', 'ehegatten_bruchteil', 'erbengemeinschaft', 'vv_gbr', 'vv_egbr', 'vv_ohg', 'vv_kg', 'gewerbliche_personengesellschaft', 'gmbh', 'ug', 'ag', 'genossenschaft', 'stiftung', 'guetergemeinschaft', 'fortgesetzte_guetergemeinschaft', 'treuhand', 'wirtschaftliches_eigentum', 'erbbaurecht', 'altgemeinschaft', 'auslaendisch', 'mehrstufig', 'zebragesellschaft', 'verein', 'oeffentliche_koerperschaft', 'weg', 'unbekannt', 'sonstige')", name="ck_steuer_zurechnungskreise_rechtsform"),
        CheckConstraint("gueltig_bis IS NULL OR gueltig_bis >= gueltig_ab", name="ck_steuer_zurechnungskreise_zeitraum"),
        CheckConstraint("niessbrauch_bis IS NULL OR (niessbrauch_ab IS NOT NULL AND niessbrauch_bis >= niessbrauch_ab)", name="ck_steuer_zurechnungskreise_niessbrauch_zeitraum"),
    )
    id = Column(Integer, primary_key=True)
    name = Column(String(), nullable=False)
    rechtsform = Column(String(), nullable=False)
    rechtsform_freitext = Column(Text(), nullable=True)
    auswertbar = Column(Boolean(), nullable=False)
    gueltig_ab = Column(Date(), nullable=False)
    gueltig_bis = Column(Date(), nullable=True)
    notiz = Column(Text(), nullable=True)
    dokument_id = Column(Integer(), ForeignKey("dokumente.id", name="fk_steuer_zurechnungskreise_dokument_id"), nullable=True)
    niessbrauch_ab = Column(Date(), nullable=True)
    niessbrauch_bis = Column(Date(), nullable=True)
    niessbrauch_notiz = Column(Text(), nullable=True)


class SteuerKreisEinheit(Base):
    __tablename__ = "steuer_kreis_einheiten"
    __table_args__ = (
        CheckConstraint("gueltig_bis IS NULL OR gueltig_bis >= gueltig_ab", name="ck_steuer_kreis_einheiten_zeitraum"),
        CheckConstraint("afa_status IN ('ungeklaert', 'gemeinsam', 'keine')", name="ck_steuer_kreis_einheiten_afa_status"),
        UniqueConstraint("einheit_id", "gueltig_ab", name="uq_steuer_kreis_einheiten_einheit_beginn"),
    )
    id = Column(Integer, primary_key=True)
    kreis_id = Column(Integer(), ForeignKey("steuer_zurechnungskreise.id", name="fk_steuer_kreis_einheiten_kreis_id"), nullable=False)
    einheit_id = Column(Integer(), ForeignKey("einheiten.id", name="fk_steuer_kreis_einheiten_einheit_id"), nullable=False)
    gueltig_ab = Column(Date(), nullable=False)
    gueltig_bis = Column(Date(), nullable=True)
    selbstgenutzt = Column(Boolean(), nullable=False)
    afa_status = Column(String(), nullable=False)


class SteuerBeteiligung(Base):
    __tablename__ = "steuer_beteiligungen"
    __table_args__ = (
        CheckConstraint("nenner > 0 AND zaehler > 0 AND zaehler <= nenner", name="ck_steuer_beteiligungen_bruch"),
        CheckConstraint("gueltig_bis IS NULL OR gueltig_bis >= gueltig_ab", name="ck_steuer_beteiligungen_zeitraum"),
        UniqueConstraint("kreis_id", "eigentuemer_id", "gueltig_ab", name="uq_steuer_beteiligungen_person_beginn"),
    )
    id = Column(Integer, primary_key=True)
    kreis_id = Column(Integer(), ForeignKey("steuer_zurechnungskreise.id", name="fk_steuer_beteiligungen_kreis_id"), nullable=False)
    eigentuemer_id = Column(Integer(), ForeignKey("eigentuemer.id", name="fk_steuer_beteiligungen_eigentuemer_id"), nullable=False)
    rolle = Column(String(), nullable=False)
    zaehler = Column(Integer(), nullable=False)
    nenner = Column(Integer(), nullable=False)
    gueltig_ab = Column(Date(), nullable=False)
    gueltig_bis = Column(Date(), nullable=True)
    beschraenkt_steuerpflichtig = Column(Boolean(), nullable=False)


class SteuerVerfahren(Base):
    __tablename__ = "steuer_verfahren"
    __table_args__ = (
        UniqueConstraint("kreis_id", "jahr", name="uq_steuer_verfahren_kreis_jahr"),
        CheckConstraint("status IN ('ungeklaert', 'feststellung', 'entbehrlich_bestaetigt', 'einzel')", name="ck_steuer_verfahren_status"),
    )
    id = Column(Integer, primary_key=True)
    kreis_id = Column(Integer(), ForeignKey("steuer_zurechnungskreise.id", name="fk_steuer_verfahren_kreis_id"), nullable=False)
    jahr = Column(Integer(), nullable=False)
    status = Column(String(), nullable=False)
    aktenzeichen = Column(String(), nullable=True)
    begruendung = Column(Text(), nullable=True)
    kg_verlustbeschraenkung_nicht_relevant = Column(Boolean(), nullable=False)


class SteuerVerteilregel(Base):
    __tablename__ = "steuer_verteilregeln"
    __table_args__ = (
        UniqueConstraint("kreis_id", "jahr", name="uq_steuer_verteilregeln_kreis_jahr"),
        CheckConstraint("art IN ('beteiligungsquote', 'vereinbart')", name="ck_steuer_verteilregeln_art"),
    )
    id = Column(Integer, primary_key=True)
    kreis_id = Column(Integer(), ForeignKey("steuer_zurechnungskreise.id", name="fk_steuer_verteilregeln_kreis_id"), nullable=False)
    jahr = Column(Integer(), nullable=False)
    art = Column(String(), nullable=False)
    vereinbart_am = Column(Date(), nullable=True)
    dokument_id = Column(Integer(), ForeignKey("dokumente.id", name="fk_steuer_verteilregeln_dokument_id"), nullable=True)
    begruendung = Column(Text(), nullable=True)
    bestaetigt = Column(Boolean(), nullable=False)


class SteuerVerteilquote(Base):
    __tablename__ = "steuer_verteilquoten"
    __table_args__ = (
        UniqueConstraint("regel_id", "eigentuemer_id", name="uq_steuer_verteilquoten_regel_person"),
        CheckConstraint("nenner > 0 AND zaehler > 0 AND zaehler <= nenner", name="ck_steuer_verteilquoten_bruch"),
    )
    id = Column(Integer, primary_key=True)
    regel_id = Column(Integer(), ForeignKey("steuer_verteilregeln.id", name="fk_steuer_verteilquoten_regel_id"), nullable=False)
    eigentuemer_id = Column(Integer(), ForeignKey("eigentuemer.id", name="fk_steuer_verteilquoten_eigentuemer_id"), nullable=False)
    zaehler = Column(Integer(), nullable=False)
    nenner = Column(Integer(), nullable=False)


class SteuerJahresbestaetigung(Base):
    __tablename__ = "steuer_jahresbestaetigungen"
    __table_args__ = (
        UniqueConstraint("kreis_id", "jahr", name="uq_steuer_jahresbestaetigungen_kreis_jahr"),
    )
    id = Column(Integer, primary_key=True)
    kreis_id = Column(Integer(), ForeignKey("steuer_zurechnungskreise.id", name="fk_steuer_jahresbestaetigungen_kreis_id"), nullable=False)
    jahr = Column(Integer(), nullable=False)
    bestaetigt_am = Column(DateTime(), nullable=False)
    version = Column(String(64), nullable=False)


class SteuerObjektkostenschluessel(Base):
    __tablename__ = "steuer_objektkostenschluessel"
    __table_args__ = (
        UniqueConstraint("kreis_id", "immobilie_id", "jahr", name="uq_steuer_objektkostenschluessel_kreis_objekt_jahr"),
        CheckConstraint("grundlage IN ('flaeche', 'mea', 'manuell')", name="ck_steuer_objektkostenschluessel_grundlage"),
        CheckConstraint("(grundlage = 'manuell' AND zaehler IS NOT NULL AND nenner IS NOT NULL AND nenner > 0 AND zaehler >= 0 AND zaehler <= nenner) OR (grundlage <> 'manuell' AND zaehler IS NULL AND nenner IS NULL)", name="ck_steuer_objektkostenschluessel_bruch"),
    )
    id = Column(Integer, primary_key=True)
    kreis_id = Column(Integer(), ForeignKey("steuer_zurechnungskreise.id", name="fk_steuer_objektkostenschluessel_kreis_id"), nullable=False)
    immobilie_id = Column(Integer(), ForeignKey("immobilien.id", name="fk_steuer_objektkostenschluessel_immobilie_id"), nullable=False)
    jahr = Column(Integer(), nullable=False)
    grundlage = Column(String(), nullable=False)
    zaehler = Column(Integer(), nullable=True)
    nenner = Column(Integer(), nullable=True)
    bestaetigt = Column(Boolean(), nullable=False)
    begruendung = Column(Text(), nullable=True)


# Gelöschte Quellen behalten ihre ursprüngliche typisierte ID und
# den Schnappschuss; SET NULL verhindert eine Sperre der bisherigen Löschwege.
class SteuerSonderposten(Base):
    __tablename__ = "steuer_sonderposten"
    __table_args__ = (
        CheckConstraint("betrag <> 0", name="ck_steuer_sonderposten_0"),
        CheckConstraint("rolle IN ('sonderwerbungskosten','sondereinnahme')", name="ck_steuer_sonderposten_1"),
    )
    id = Column(Integer, primary_key=True)
    kreis_id = Column(Integer(), ForeignKey("steuer_zurechnungskreise.id"), nullable=False)
    eigentuemer_id = Column(Integer(), ForeignKey("eigentuemer.id"), nullable=False)
    jahr = Column(Integer(), nullable=False)
    datum = Column(Date(), nullable=False)
    betrag = Column(Numeric(12, 2), nullable=False)
    rolle = Column(String(), nullable=False)
    kategorie = Column(String(), nullable=False)
    begruendung = Column(Text(), nullable=False)
    dokument_id = Column(Integer(), ForeignKey("dokumente.id"), nullable=False)
    bestaetigt = Column(Boolean(), nullable=False)
    aktiv = Column(Boolean(), nullable=False)
    keine_dublette = Column(Boolean(), nullable=False)


class SteuerSonderzuordnung(Base):
    __tablename__ = "steuer_sonderzuordnungen"
    __table_args__ = (
        CheckConstraint("betrag <> 0", name="ck_steuer_sonderzuordnungen_0"),
        CheckConstraint("rolle IN ('sonderwerbungskosten','sondereinnahme','nicht_abziehbar')", name="ck_steuer_sonderzuordnungen_1"),
        CheckConstraint("(quellart = 'ausgabe_position' AND zahlung_id IS NULL AND (ausgabe_position_id = quell_id OR ausgabe_position_id IS NULL)) OR (quellart = 'zahlung' AND ausgabe_position_id IS NULL AND (zahlung_id = quell_id OR zahlung_id IS NULL))", name="ck_steuer_sonderzuordnungen_2"),
    )
    id = Column(Integer, primary_key=True)
    kreis_id = Column(Integer(), ForeignKey("steuer_zurechnungskreise.id"), nullable=False)
    eigentuemer_id = Column(Integer(), ForeignKey("eigentuemer.id"), nullable=False)
    jahr = Column(Integer(), nullable=False)
    ausgabe_position_id = Column(Integer(), ForeignKey("ausgabe_positionen.id", ondelete="SET NULL"), nullable=True)
    zahlung_id = Column(Integer(), ForeignKey("zahlungen.id", ondelete="SET NULL"), nullable=True)
    quellart = Column(String(), nullable=False)
    quell_id = Column(Integer(), nullable=False)
    quelle_snapshot = Column(Text(), nullable=False)
    betrag = Column(Numeric(12, 2), nullable=False)
    rolle = Column(String(), nullable=False)
    begruendung = Column(Text(), nullable=False)
    dokument_id = Column(Integer(), ForeignKey("dokumente.id"), nullable=False)
    bestaetigt = Column(Boolean(), nullable=False)
    aktiv = Column(Boolean(), nullable=False)


class SteuerAfATranche(Base):
    __tablename__ = "steuer_afa_tranchen"
    __table_args__ = (
        CheckConstraint("art IN ('entgeltlich','fortgefuehrt')", name="ck_steuer_afa_tranchen_0"),
        CheckConstraint("basis >= 0 AND satz IN (2, 2.5, 3)", name="ck_steuer_afa_tranchen_1"),
        CheckConstraint("ende IS NULL OR ende >= beginn", name="ck_steuer_afa_tranchen_2"),
        CheckConstraint("(art = 'entgeltlich' AND bisherige_afa IS NULL) OR (art = 'fortgefuehrt' AND bisherige_afa IS NOT NULL AND bisherige_afa >= 0 AND bisherige_afa <= basis)", name="ck_steuer_afa_tranchen_3"),
        CheckConstraint("NOT ergaenzung OR art = 'entgeltlich'", name="ck_steuer_afa_tranchen_4"),
    )
    id = Column(Integer, primary_key=True)
    kreis_id = Column(Integer(), ForeignKey("steuer_zurechnungskreise.id"), nullable=False)
    eigentuemer_id = Column(Integer(), ForeignKey("eigentuemer.id"), nullable=False)
    einheit_id = Column(Integer(), ForeignKey("einheiten.id"), nullable=False)
    erwerb_id = Column(Integer(), ForeignKey("erwerbe.id", ondelete="SET NULL"), nullable=True)
    art = Column(String(), nullable=False)
    gruppe = Column(String(), nullable=True)
    basis = Column(Numeric(12, 2), nullable=False)
    satz = Column(Numeric(4, 2), nullable=False)
    beginn = Column(Date(), nullable=False)
    ende = Column(Date(), nullable=True)
    bisherige_afa = Column(Numeric(12, 2), nullable=True)
    ergaenzung = Column(Boolean(), nullable=False)
    begruendung = Column(Text(), nullable=False)
    dokument_id = Column(Integer(), ForeignKey("dokumente.id"), nullable=False)
    bestaetigt = Column(Boolean(), nullable=False)
    aktiv = Column(Boolean(), nullable=False)


class SteuerErhaltungsverteilung(Base):
    __tablename__ = "steuer_erhaltungsverteilungen"
    __table_args__ = (
        CheckConstraint("jahre BETWEEN 2 AND 5", name="ck_steuer_erhaltungsverteilungen_0"),
        CheckConstraint("ausgabe_position_id IS NULL OR ausgabe_position_id = quell_id", name="ck_steuer_erhaltungsverteilungen_1"),
        UniqueConstraint("ausgabe_position_id", name="uq_steuer_erhaltungsverteilungen_ausgabe_position_id"),
    )
    id = Column(Integer, primary_key=True)
    ausgabe_position_id = Column(Integer(), ForeignKey("ausgabe_positionen.id", ondelete="SET NULL"), nullable=True)
    quell_id = Column(Integer(), nullable=False)
    immobilie_id = Column(Integer(), ForeignKey("immobilien.id"), nullable=False)
    einheit_id = Column(Integer(), ForeignKey("einheiten.id", ondelete="SET NULL"), nullable=True)
    quelle_snapshot = Column(Text(), nullable=False)
    kreis_snapshot = Column(Text(), nullable=False)
    jahre = Column(Integer(), nullable=False)
    erstes_jahr = Column(Integer(), nullable=False)
    wohnzwecke_bestaetigt = Column(Boolean(), nullable=False)
    begruendung = Column(Text(), nullable=False)
    dokument_id = Column(Integer(), ForeignKey("dokumente.id"), nullable=True)
    bestaetigt = Column(Boolean(), nullable=False)
    aktiv = Column(Boolean(), nullable=False)


# Historie und typisierte Quellenkorrekturen.
class SteuerJahreskorrektur(Base):
    __tablename__ = "steuer_jahreskorrekturen"
    __table_args__ = (
        CheckConstraint("(quellart = 'zahlung' AND ausgabe_position_id IS NULL AND (zahlung_id IS NULL OR zahlung_id = quell_id)) OR (quellart = 'ausgabe_position' AND zahlung_id IS NULL AND (ausgabe_position_id IS NULL OR ausgabe_position_id = quell_id))", name="ck_steuer_jahreskorrekturen_0"),
        CheckConstraint("zieljahr = zahlungsjahr - 1 OR zieljahr = zahlungsjahr + 1", name="ck_steuer_jahreskorrekturen_1"),
    )
    id = Column(Integer, primary_key=True)
    quellart = Column(String(), nullable=False)
    zahlung_id = Column(Integer(), ForeignKey("zahlungen.id", ondelete="SET NULL"), nullable=True)
    ausgabe_position_id = Column(Integer(), ForeignKey("ausgabe_positionen.id", ondelete="SET NULL"), nullable=True)
    quell_id = Column(Integer(), nullable=False)
    quelle_snapshot = Column(Text(), nullable=False)
    zahlungsjahr = Column(Integer(), nullable=False)
    zieljahr = Column(Integer(), nullable=False)
    faellig_am = Column(Date(), nullable=False)
    regelmaessig_bestaetigt = Column(Boolean(), nullable=False)
    dokument_id = Column(Integer(), ForeignKey("dokumente.id"), nullable=True)
    begruendung = Column(Text(), nullable=False)
    bestaetigt = Column(Boolean(), nullable=False)
    aktiv = Column(Boolean(), nullable=False)


class SteuerJahresabschluss(Base):
    __tablename__ = "steuer_jahresabschluesse"
    id = Column(Integer, primary_key=True)
    kreis_id = Column(Integer(), ForeignKey("steuer_zurechnungskreise.id"), nullable=False)
    jahr = Column(Integer(), nullable=False)
    version = Column(String(64), nullable=False)
    bestaetigt_am = Column(DateTime(), nullable=False)
    ersetzt_am = Column(DateTime(), nullable=True)
    daten = Column(Text(), nullable=False)


class SteuerKorrekturbezug(Base):
    __tablename__ = "steuer_korrekturbezuege"
    __table_args__ = (
        CheckConstraint("(((quellart = 'zahlung' AND ausgabe_position_id IS NULL AND (zahlung_id IS NULL OR zahlung_id = quell_id)) OR (quellart = 'ausgabe_position' AND zahlung_id IS NULL AND (ausgabe_position_id IS NULL OR ausgabe_position_id = quell_id))) AND sonderposten_id IS NULL) OR (quellart = 'sonderposten' AND zahlung_id IS NULL AND ausgabe_position_id IS NULL AND (sonderposten_id IS NULL OR sonderposten_id = quell_id))", name="ck_steuer_korrekturbezuege_0"),
        CheckConstraint("(verteilung = 'spiegeln' AND original_abschluss_id IS NOT NULL AND original_quelle IS NOT NULL AND original_quelle_id IS NOT NULL) OR (verteilung = 'aktuell' AND original_abschluss_id IS NULL AND original_quelle IS NULL AND original_quelle_id IS NULL AND quellart <> 'sonderposten')", name="ck_steuer_korrekturbezuege_1"),
    )
    id = Column(Integer, primary_key=True)
    quellart = Column(String(), nullable=False)
    zahlung_id = Column(Integer(), ForeignKey("zahlungen.id", ondelete="SET NULL"), nullable=True)
    ausgabe_position_id = Column(Integer(), ForeignKey("ausgabe_positionen.id", ondelete="SET NULL"), nullable=True)
    quell_id = Column(Integer(), nullable=False)
    quelle_snapshot = Column(Text(), nullable=False)
    sonderposten_id = Column(Integer(), ForeignKey("steuer_sonderposten.id", ondelete="SET NULL"), nullable=True)
    kreis_id = Column(Integer(), ForeignKey("steuer_zurechnungskreise.id"), nullable=False)
    jahr = Column(Integer(), nullable=False)
    original_abschluss_id = Column(Integer(), ForeignKey("steuer_jahresabschluesse.id"), nullable=True)
    original_quelle = Column(String(), nullable=True)
    original_quelle_id = Column(Integer(), nullable=True)
    verteilung = Column(String(), nullable=False)
    begruendung = Column(Text(), nullable=False)
    bestaetigt = Column(Boolean(), nullable=False)
    aktiv = Column(Boolean(), nullable=False)


# Bestehende Regel-/Quotentabellen bleiben unverändert.
class SteuerPostenzurechnung(Base):
    __tablename__ = "steuer_postenzurechnungen"
    __table_args__ = (
        CheckConstraint("quellart IN ('zahlung','zahlung_rest','zahlung_zuordnung','ausgabe_position')", name="ck_steuer_postenzurechnungen_0"),
        CheckConstraint("(art = 'person' AND eigentuemer_id IS NOT NULL AND abschnitt_beginn IS NULL) OR (art = 'abschnitt' AND eigentuemer_id IS NULL AND abschnitt_beginn IS NOT NULL) OR (art = 'offen' AND eigentuemer_id IS NULL AND abschnitt_beginn IS NULL)", name="ck_steuer_postenzurechnungen_1"),
        CheckConstraint("(quellart IN ('zahlung','zahlung_rest') AND ausgabe_position_id IS NULL AND zahlung_zuordnung_id IS NULL AND (zahlung_id IS NULL OR zahlung_id = quell_id)) OR (quellart = 'zahlung_zuordnung' AND ausgabe_position_id IS NULL AND (zahlung_zuordnung_id IS NULL OR zahlung_zuordnung_id = quell_id)) OR (quellart = 'ausgabe_position' AND zahlung_id IS NULL AND zahlung_zuordnung_id IS NULL AND (ausgabe_position_id IS NULL OR ausgabe_position_id = quell_id))", name="ck_steuer_postenzurechnungen_2"),
    )
    id = Column(Integer, primary_key=True)
    kreis_id = Column(Integer(), ForeignKey("steuer_zurechnungskreise.id"), nullable=False)
    jahr = Column(Integer(), nullable=False)
    quellart = Column(String(), nullable=False)
    zahlung_id = Column(Integer(), ForeignKey("zahlungen.id", ondelete="SET NULL"), nullable=True)
    zahlung_zuordnung_id = Column(Integer(), ForeignKey("zahlung_zuordnungen.id", ondelete="SET NULL"), nullable=True)
    ausgabe_position_id = Column(Integer(), ForeignKey("ausgabe_positionen.id", ondelete="SET NULL"), nullable=True)
    quell_id = Column(Integer(), nullable=False)
    quelle_snapshot = Column(Text(), nullable=False)
    art = Column(String(), nullable=False)
    eigentuemer_id = Column(Integer(), ForeignKey("eigentuemer.id"), nullable=True)
    abschnitt_beginn = Column(Date(), nullable=True)
    begruendung = Column(Text(), nullable=False)
    dokument_id = Column(Integer(), ForeignKey("dokumente.id"), nullable=True)
    bestaetigt = Column(Boolean(), nullable=False)
    aktiv = Column(Boolean(), nullable=False)


class SteuerAbschnittsbestaetigung(Base):
    __tablename__ = "steuer_abschnittsbestaetigungen"
    id = Column(Integer, primary_key=True)
    kreis_id = Column(Integer(), ForeignKey("steuer_zurechnungskreise.id"), nullable=False)
    jahr = Column(Integer(), nullable=False)
    version = Column(String(64), nullable=False)
    bestaetigt = Column(Boolean(), nullable=False)
    aktiv = Column(Boolean(), nullable=False)


class SteuerJahrespool(Base):
    __tablename__ = "steuer_jahrespools"
    id = Column(Integer, primary_key=True)
    kreis_id = Column(Integer(), ForeignKey("steuer_zurechnungskreise.id"), nullable=False)
    jahr = Column(Integer(), nullable=False)
    vereinbart_am = Column(Date(), nullable=False)
    begruendung = Column(Text(), nullable=False)
    dokument_id = Column(Integer(), ForeignKey("dokumente.id"), nullable=True)
    bestaetigt = Column(Boolean(), nullable=False)
    aktiv = Column(Boolean(), nullable=False)


class SteuerJahrespoolquote(Base):
    __tablename__ = "steuer_jahrespoolquoten"
    __table_args__ = (
        CheckConstraint("nenner > 0 AND zaehler >= 0 AND zaehler <= nenner", name="ck_steuer_jahrespoolquoten_0"),
        UniqueConstraint("pool_id", "eigentuemer_id", name="uq_steuer_jahrespoolquoten_0"),
    )
    id = Column(Integer, primary_key=True)
    pool_id = Column(Integer(), ForeignKey("steuer_jahrespools.id"), nullable=False)
    eigentuemer_id = Column(Integer(), ForeignKey("eigentuemer.id"), nullable=False)
    zaehler = Column(Integer(), nullable=False)
    nenner = Column(Integer(), nullable=False)


class SteuerAfAAbgang(Base):
    __tablename__ = "steuer_afa_abgaenge"
    __table_args__ = (
        CheckConstraint("wahl IN ('einschliesslich','ausschliesslich')", name="ck_steuer_afa_abgaenge_0"),
    )
    id = Column(Integer, primary_key=True)
    tranche_id = Column(Integer(), ForeignKey("steuer_afa_tranchen.id"), nullable=False)
    ende = Column(Date(), nullable=False)
    wahl = Column(String(), nullable=False)
    begruendung = Column(Text(), nullable=False)
    dokument_id = Column(Integer(), ForeignKey("dokumente.id"), nullable=True)
    bestaetigt = Column(Boolean(), nullable=False)
    aktiv = Column(Boolean(), nullable=False)


class SteuerErhaltungsereignis(Base):
    __tablename__ = "steuer_erhaltungsereignisse"
    __table_args__ = (
        CheckConstraint("art IN ('veraeusserung','betriebsvermoegen','nutzungsende','erbfall','anteilsveraeusserung')", name="ck_steuer_erhaltungsereignisse_0"),
        CheckConstraint("erbfall_wahl IS NULL OR erbfall_wahl IN ('bfh','fortfuehrung')", name="ck_steuer_erhaltungsereignisse_1"),
    )
    id = Column(Integer, primary_key=True)
    verteilung_id = Column(Integer(), ForeignKey("steuer_erhaltungsverteilungen.id"), nullable=False)
    datum = Column(Date(), nullable=False)
    art = Column(String(), nullable=False)
    erbfall_wahl = Column(String(), nullable=True)
    nachfolger_kreis_id = Column(Integer(), ForeignKey("steuer_zurechnungskreise.id"), nullable=True)
    verteilung_snapshot = Column(Text(), nullable=False)
    begruendung = Column(Text(), nullable=False)
    dokument_id = Column(Integer(), ForeignKey("dokumente.id"), nullable=True)
    bestaetigt = Column(Boolean(), nullable=False)
    aktiv = Column(Boolean(), nullable=False)
