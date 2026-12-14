"""Erfasste Mahnvorgänge und die Quellen ihrer Forderungsaufstellung."""
from datetime import datetime, timezone

from sqlalchemy import Boolean, CheckConstraint, Column, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, extract, false, true
from sqlalchemy.orm import relationship

from app.geld import Geld
from app.models import Base


# Erstattung: Betrag und Tag gehören zusammen; eine Gutschrift gibt es nur zu einer Erstattung.
# Mehrere Erstattungen dürfen eine Gutschrift teilen, zusammen höchstens bis zu ihrem Betrag (mahnausgaben).
ERSTATTUNG_PRUEFUNG = (
    "(erstattet_betrag IS NULL AND erstattet_am IS NULL AND erstattung_ausgabe_id IS NULL) OR "
    "({art}erstattet_betrag > 0 AND erstattet_betrag <= betrag AND erstattet_am IS NOT NULL)"
)


def jetzt() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Basiszinssatz(Base):
    __tablename__ = "basiszinssaetze"
    id = Column(Integer, primary_key=True)
    gueltig_ab = Column(Date, nullable=False, unique=True)
    __table_args__ = (
        CheckConstraint((extract("day", gueltig_ab) == 1) & extract("month", gueltig_ab).in_((1, 7)),
                        name="ck_basiszins_halbjahr"),
        CheckConstraint("quelle IN ('mitgeliefert', 'bundesbank', 'manuell')", name="ck_basiszins_quelle"),
    )
    satz = Column(Numeric(8, 4), nullable=False)
    quelle = Column(String, nullable=False)
    geaendert_am = Column(DateTime, nullable=False, default=jetzt, onupdate=jetzt)


class Mahnvorgang(Base):
    __tablename__ = "mahnvorgaenge"
    __table_args__ = (
        CheckConstraint("status IN ('offen', 'ruhend', 'erledigt')", name="ck_mahnvorgang_status"),
        CheckConstraint("zinsmethode IN ('30/360', '30/360 US', 'act/365', 'act/act')", name="ck_mahnvorgang_zinsmethode"),
    )

    id = Column(Integer, primary_key=True)
    mietvertrag_id = Column(Integer, ForeignKey("mietvertraege.id"), nullable=False, index=True)
    bezeichnung = Column(String, nullable=False)
    status = Column(String, nullable=False, default="offen", server_default="offen")
    zinsmethode = Column(String, nullable=False, default="30/360 US", server_default="30/360 US")
    bemerkung = Column(Text)
    erstellt_am = Column(DateTime, nullable=False, default=jetzt)
    geaendert_am = Column(DateTime, nullable=False, default=jetzt, onupdate=jetzt)

    vollstreckungsmassnahmen = relationship(
        "Vollstreckungsmassnahme", cascade="all, delete-orphan",
        order_by="(Vollstreckungsmassnahme.beantragt_am, Vollstreckungsmassnahme.id)",
    )
    mietvertrag = relationship("Mietvertrag")
    stufen = relationship("Mahnstufe", cascade="all, delete-orphan", order_by="(Mahnstufe.datum, Mahnstufe.id)")
    zahlungen = relationship("Mahnzahlung", back_populates="vorgang", cascade="all, delete-orphan", order_by="(Mahnzahlung.datum, Mahnzahlung.id)")


class Mahnstufe(Base):
    __tablename__ = "mahnstufen"
    __table_args__ = (
        CheckConstraint(
            "art IN ('mahnung', 'mahnbescheid', 'vollstreckungsbescheid', 'urteil', 'vergleich', 'sonstiger_titel')",
            name="ck_mahnstufe_art",
        ),
    )

    id = Column(Integer, primary_key=True)
    vorgang_id = Column(Integer, ForeignKey("mahnvorgaenge.id", ondelete="CASCADE"), nullable=False, index=True)
    art = Column(String, nullable=False)
    datum = Column(Date, nullable=False)
    zugestellt_am = Column(Date)
    beantragt_am = Column(Date)
    gericht_bundesland = Column(String(2))
    aus_vorstufe = Column(Boolean, nullable=False, default=False, server_default=false())
    gericht = Column(String)
    aktenzeichen = Column(String)
    zinsen_berechnet_bis = Column(Date)
    dokument_id = Column(Integer, ForeignKey("dokumente.id", ondelete="SET NULL"), index=True)
    bemerkung = Column(Text)

    vollstreckungstilgungen = relationship(
        "MahnstufeVollstreckungstilgung", cascade="all, delete-orphan",
    )
    posten = relationship("Mahnposten", cascade="all, delete-orphan", order_by="Mahnposten.id")


class Mahnposten(Base):
    __tablename__ = "mahnposten"
    __table_args__ = (
        CheckConstraint("art IN ('hauptforderung', 'zinsen', 'kosten', 'sonstiges')", name="ck_mahnposten_art"),
        CheckConstraint("betrag >= 0", name="ck_mahnposten_betrag"),
        CheckConstraint("kostenart IS NULL OR (art = 'kosten' AND "
                        "kostenart IN ('gerichtskosten', 'anwaltskosten', 'auslagen', 'mahnkosten', 'sonstige'))",
                        name="ck_mahnposten_kostenart"),
        CheckConstraint("(art = 'hauptforderung' AND rang IS NOT NULL AND rang >= 0) OR "
                        "(art <> 'hauptforderung' AND rang IS NULL)", name="ck_mahnposten_rang"),
        CheckConstraint(
            "(zins_art = 'keine' AND zins_wert IS NULL AND zinsen_ab IS NULL) OR "
            "(zins_art IN ('basis_plus', 'fest') AND art <> 'zinsen' AND zins_wert IS NOT NULL AND zinsen_ab IS NOT NULL)",
            name="ck_mahnposten_zinsregel",
        ),
        CheckConstraint(
            "(berechtigt_betrag IS NULL AND berechtigt_begruendung IS NULL) OR "
            "(art <> 'zinsen' AND berechtigt_betrag IS NOT NULL AND berechtigt_betrag BETWEEN 0 AND betrag "
            "AND berechtigt_begruendung IS NOT NULL AND length(trim(berechtigt_begruendung)) > 0)",
            name="ck_mahnposten_berichtigung",
        ),
        CheckConstraint(ERSTATTUNG_PRUEFUNG.format(art="art IN ('kosten', 'sonstiges') AND "),
                        name="ck_mahnposten_erstattung"),
    )

    id = Column(Integer, primary_key=True)
    stufe_id = Column(Integer, ForeignKey("mahnstufen.id", ondelete="CASCADE"), nullable=False, index=True)
    art = Column(String, nullable=False)
    bezeichnung = Column(String, nullable=False)
    betrag = Column(Geld(), nullable=False)
    rang = Column(Integer)
    kostenart = Column(String)
    zins_art = Column(String, nullable=False, default="keine", server_default="keine")
    zins_wert = Column(Numeric(8, 4))
    zinsen_ab = Column(Date)
    berechtigt_betrag = Column(Geld())
    berechtigt_begruendung = Column(Text)

    ausgabe_id = Column(Integer, ForeignKey("ausgaben.id", name="fk_mahnposten_ausgabe", ondelete="SET NULL"), index=True)
    # Posten der Vorstufe, aus dem eine Folgestufe diesen Posten übernommen hat (14.12.2026)
    vorgaenger_id = Column(Integer, ForeignKey("mahnposten.id", name="fk_mahnposten_vorgaenger", ondelete="SET NULL"),
                           index=True)
    # Später zurückerhaltener Teil der Kosten, z. B. von der Gerichtskasse (14.12.2026)
    erstattet_betrag = Column(Geld())
    erstattet_am = Column(Date)
    erstattung_ausgabe_id = Column(Integer, ForeignKey("ausgaben.id", name="fk_mahnposten_erstattung_ausgabe",
                                                       ondelete="SET NULL"), index=True)

    ausgabe = relationship("Ausgabe", foreign_keys=[ausgabe_id])
    erstattung_ausgabe = relationship("Ausgabe", foreign_keys=[erstattung_ausgabe_id])
    forderungen = relationship("MahnpostenForderung", cascade="all, delete-orphan", order_by="MahnpostenForderung.forderung_id")


class MahnpostenForderung(Base):
    __tablename__ = "mahnposten_forderungen"

    posten_id = Column(Integer, ForeignKey("mahnposten.id", ondelete="CASCADE"), primary_key=True)
    forderung_id = Column(Integer, ForeignKey("forderungen.id", ondelete="CASCADE"), primary_key=True, index=True)


class Mahnzahlung(Base):
    __tablename__ = "mahnzahlungen"
    __table_args__ = (
        CheckConstraint("betrag > 0", name="ck_mahnzahlung_betrag"),
        CheckConstraint(
            "(anrechnung = 'gesetzlich' AND posten_id IS NULL) OR (anrechnung = 'posten' AND posten_id IS NOT NULL)",
            name="ck_mahnzahlung_anrechnung",
        ),
    )

    id = Column(Integer, primary_key=True)
    vorgang_id = Column(Integer, ForeignKey("mahnvorgaenge.id", ondelete="CASCADE"), nullable=False, index=True)
    datum = Column(Date, nullable=False)
    betrag = Column(Geld(), nullable=False)
    anrechnung = Column(String, nullable=False, default="gesetzlich", server_default="gesetzlich")
    posten_id = Column(Integer, ForeignKey("mahnposten.id"), index=True)
    zahlung_id = Column(Integer, ForeignKey("zahlungen.id"), index=True)
    im_titel_beruecksichtigt = Column(Boolean(create_constraint=True, name="ck_mahnzahlung_beruecksichtigt"),
                                      nullable=False, default=True, server_default=true())
    bemerkung = Column(Text)

    gebucht_fingerabdruck = Column(String(64))
    gebucht_am = Column(DateTime)
    gebucht_rest = Column(Geld())
    # Teil des Rests, der den Titel übersteigt (14.12.2026); der übrige Rest ist Hauptforderungsanteil ohne
    # offene verknüpfte Mietkonto-Forderung.
    gebucht_ueberzahlung = Column(Geld())

    zahlung = relationship("Zahlung", back_populates="mahnzahlungen")
    vorgang = relationship("Mahnvorgang", back_populates="zahlungen")
    aufrechnungen = relationship("MahnzahlungAufrechnung", back_populates="mahnzahlung",
                                 cascade="all, delete-orphan", order_by="MahnzahlungAufrechnung.id")


class MahnzahlungAufrechnung(Base):
    """Erklärte Aufrechnung einer Überzahlung auf den Titel mit einer anderen fälligen Forderung (§§ 387 ff. BGB).

    Die Titelbuchung ordnet den Betrag nach dem Titel zu; ohne Aufrechnung bleibt eine Überzahlung Guthaben.
    """
    __tablename__ = "mahnzahlung_aufrechnungen"
    __table_args__ = (CheckConstraint("betrag > 0", name="ck_mahnzahlung_aufrechnung_betrag"),)

    id = Column(Integer, primary_key=True)
    mahnzahlung_id = Column(Integer, ForeignKey("mahnzahlungen.id", ondelete="CASCADE"), nullable=False, index=True)
    forderung_id = Column(Integer, ForeignKey("forderungen.id", ondelete="CASCADE"), nullable=False, index=True)
    betrag = Column(Geld(), nullable=False)
    erklaert_am = Column(Date, nullable=False)
    erstellt_am = Column(DateTime, nullable=False, default=jetzt)

    mahnzahlung = relationship("Mahnzahlung", back_populates="aufrechnungen")
    forderung = relationship("Forderung")


class Vollstreckungsmassnahme(Base):
    __tablename__ = "vollstreckungsmassnahmen"
    __table_args__ = (
        CheckConstraint("art IN ('gerichtsvollzieher', 'vermoegensauskunft', 'pfaendung_forderung', 'sonstige')",
                        name="ck_vollstreckungsmassnahme_art"),
        CheckConstraint("status IN ('beantragt', 'laeuft', 'erfolgreich', 'teilweise', 'fruchtlos', 'zurueckgenommen')",
                        name="ck_vollstreckungsmassnahme_status"),
        CheckConstraint("erledigt_am IS NULL OR erledigt_am >= beantragt_am",
                        name="ck_vollstreckungsmassnahme_erledigt"),
    )

    id = Column(Integer, primary_key=True)
    vorgang_id = Column(Integer, ForeignKey("mahnvorgaenge.id", ondelete="CASCADE"), nullable=False, index=True)
    art = Column(String, nullable=False)
    beantragt_am = Column(Date, nullable=False)
    stelle = Column(String)
    aktenzeichen = Column(String)
    status = Column(String, nullable=False, default="beantragt", server_default="beantragt")
    erledigt_am = Column(Date)
    dokument_id = Column(Integer, ForeignKey("dokumente.id", ondelete="SET NULL"), index=True)
    bemerkung = Column(Text)
    erstellt_am = Column(DateTime, nullable=False, default=jetzt)
    geaendert_am = Column(DateTime, nullable=False, default=jetzt, onupdate=jetzt)

    kosten = relationship("Vollstreckungskosten", cascade="all, delete-orphan",
                          order_by="(Vollstreckungskosten.entstanden_am, Vollstreckungskosten.id)")


class Vollstreckungskosten(Base):
    __tablename__ = "vollstreckungskosten"
    __table_args__ = (
        CheckConstraint("betrag >= 0", name="ck_vollstreckungskosten_betrag"),
        CheckConstraint("kostenart IN ('gerichtskosten', 'anwaltskosten', 'auslagen', 'mahnkosten', 'sonstige')",
                        name="ck_vollstreckungskosten_kostenart"),
        CheckConstraint(
            "(berechtigt_betrag IS NULL AND berechtigt_begruendung IS NULL) OR "
            "(berechtigt_betrag IS NOT NULL AND berechtigt_betrag BETWEEN 0 AND betrag "
            "AND berechtigt_begruendung IS NOT NULL AND length(trim(berechtigt_begruendung)) > 0)",
            name="ck_vollstreckungskosten_berichtigung",
        ),
        CheckConstraint(ERSTATTUNG_PRUEFUNG.format(art=""), name="ck_vollstreckungskosten_erstattung"),
    )

    id = Column(Integer, primary_key=True)
    massnahme_id = Column(Integer, ForeignKey("vollstreckungsmassnahmen.id", ondelete="CASCADE"),
                          nullable=False, index=True)
    bezeichnung = Column(String, nullable=False)
    betrag = Column(Geld(), nullable=False)
    entstanden_am = Column(Date, nullable=False)
    kostenart = Column(String)
    ausgabe_id = Column(Integer, ForeignKey("ausgaben.id", ondelete="SET NULL"), index=True)
    berechtigt_betrag = Column(Geld())
    berechtigt_begruendung = Column(Text)
    # Zurückerhaltener Teil, z. B. der Überschuss eines Gerichtsvollzieher-Vorschusses (14.12.2026)
    erstattet_betrag = Column(Geld())
    erstattet_am = Column(Date)
    erstattung_ausgabe_id = Column(Integer, ForeignKey("ausgaben.id", name="fk_vollstreckungskosten_erstattung_ausgabe",
                                                       ondelete="SET NULL"), index=True)

    ausgabe = relationship("Ausgabe", foreign_keys=[ausgabe_id])
    erstattung_ausgabe = relationship("Ausgabe", foreign_keys=[erstattung_ausgabe_id])


class MahnstufeVollstreckungstilgung(Base):
    """Vollstreckungskostenanteil einer Zahlung, der im Vorschlag schon berücksichtigt ist."""

    __tablename__ = "mahnstufen_vollstreckungstilgungen"
    __table_args__ = (
        UniqueConstraint("stufe_id", "kosten_id", "zahlung_id", name="uq_mahnstufen_vollstreckungstilgung"),
        CheckConstraint("betrag > 0", name="ck_mahnstufen_vollstreckungstilgung_betrag"),
    )

    id = Column(Integer, primary_key=True)
    stufe_id = Column(Integer, ForeignKey("mahnstufen.id", ondelete="CASCADE"), nullable=False)
    kosten_id = Column(Integer, ForeignKey("vollstreckungskosten.id", ondelete="CASCADE"), nullable=False, index=True)
    zahlung_id = Column(Integer, ForeignKey("mahnzahlungen.id", ondelete="CASCADE"), nullable=False, index=True)
    betrag = Column(Geld(), nullable=False)
