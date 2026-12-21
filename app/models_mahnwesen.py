"""Erfasste Mahnvorgänge und die Quellen ihrer Forderungsaufstellung."""

from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, extract, false, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app import zeitbasis
from app.geld import Geld
from app.models import Base

if TYPE_CHECKING:
    from app.models import Ausgabe, Forderung, Mietvertrag, Zahlung


# Erstattung: Betrag und Tag gehören zusammen; eine Gutschrift gibt es nur zu einer Erstattung.
# Mehrere Erstattungen dürfen eine Gutschrift teilen, zusammen höchstens bis zu ihrem Betrag (mahnausgaben).
ERSTATTUNG_PRUEFUNG = (
    "(erstattet_betrag IS NULL AND erstattet_am IS NULL AND erstattung_ausgabe_id IS NULL) OR "
    "({art}erstattet_betrag > 0 AND erstattet_betrag <= betrag AND erstattet_am IS NOT NULL)"
)


def jetzt() -> datetime:
    return zeitbasis.jetzt()


class Basiszinssatz(Base):
    __tablename__ = "basiszinssaetze"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    gueltig_ab: Mapped[date] = mapped_column(Date, nullable=False, unique=True)
    __table_args__ = (
        CheckConstraint((extract("day", gueltig_ab) == 1) & extract("month", gueltig_ab).in_((1, 7)),
                        name="ck_basiszins_halbjahr"),
        CheckConstraint("quelle IN ('mitgeliefert', 'bundesbank', 'manuell')", name="ck_basiszins_quelle"),
    )
    satz: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False)
    quelle: Mapped[str] = mapped_column(String, nullable=False)
    geaendert_am: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=jetzt, onupdate=jetzt)


class Mahnvorgang(Base):
    __tablename__ = "mahnvorgaenge"
    __table_args__ = (
        CheckConstraint("status IN ('offen', 'ruhend', 'erledigt')", name="ck_mahnvorgang_status"),
        CheckConstraint("zinsmethode IN ('30/360', '30/360 US', 'act/365', 'act/act')", name="ck_mahnvorgang_zinsmethode"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mietvertrag_id: Mapped[int] = mapped_column(Integer, ForeignKey("mietvertraege.id"), nullable=False, index=True)
    bezeichnung: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False, default="offen", server_default="offen")
    zinsmethode: Mapped[str] = mapped_column(String, nullable=False, default="30/360 US", server_default="30/360 US")
    bemerkung: Mapped[str | None] = mapped_column(Text)
    erstellt_am: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=jetzt)
    geaendert_am: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=jetzt, onupdate=jetzt)

    vollstreckungsmassnahmen: Mapped[list["Vollstreckungsmassnahme"]] = relationship(
        "Vollstreckungsmassnahme", cascade="all, delete-orphan",
        order_by="(Vollstreckungsmassnahme.beantragt_am, Vollstreckungsmassnahme.id)",
    )
    mietvertrag: Mapped["Mietvertrag"] = relationship("Mietvertrag")
    stufen: Mapped[list["Mahnstufe"]] = relationship("Mahnstufe", cascade="all, delete-orphan", order_by="(Mahnstufe.datum, Mahnstufe.id)")
    zahlungen: Mapped[list["Mahnzahlung"]] = relationship("Mahnzahlung", back_populates="vorgang", cascade="all, delete-orphan", order_by="(Mahnzahlung.datum, Mahnzahlung.id)")


class Mahnstufe(Base):
    __tablename__ = "mahnstufen"
    __table_args__ = (
        CheckConstraint(
            "art IN ('mahnung', 'mahnbescheid', 'vollstreckungsbescheid', 'urteil', 'vergleich', 'sonstiger_titel')",
            name="ck_mahnstufe_art",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vorgang_id: Mapped[int] = mapped_column(Integer, ForeignKey("mahnvorgaenge.id", ondelete="CASCADE"), nullable=False, index=True)
    art: Mapped[str] = mapped_column(String, nullable=False)
    datum: Mapped[date] = mapped_column(Date, nullable=False)
    zugestellt_am: Mapped[date | None] = mapped_column(Date)
    beantragt_am: Mapped[date | None] = mapped_column(Date)
    gericht_bundesland: Mapped[str | None] = mapped_column(String(2))
    aus_vorstufe: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    gericht: Mapped[str | None] = mapped_column(String)
    aktenzeichen: Mapped[str | None] = mapped_column(String)
    zinsen_berechnet_bis: Mapped[date | None] = mapped_column(Date)
    dokument_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("dokumente.id", ondelete="SET NULL"), index=True)
    bemerkung: Mapped[str | None] = mapped_column(Text)

    vollstreckungstilgungen: Mapped[list["MahnstufeVollstreckungstilgung"]] = relationship(
        "MahnstufeVollstreckungstilgung", cascade="all, delete-orphan",
    )
    posten: Mapped[list["Mahnposten"]] = relationship("Mahnposten", cascade="all, delete-orphan", order_by="Mahnposten.id")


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

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    stufe_id: Mapped[int] = mapped_column(Integer, ForeignKey("mahnstufen.id", ondelete="CASCADE"), nullable=False, index=True)
    art: Mapped[str] = mapped_column(String, nullable=False)
    bezeichnung: Mapped[str] = mapped_column(String, nullable=False)
    betrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
    rang: Mapped[int | None] = mapped_column(Integer)
    kostenart: Mapped[str | None] = mapped_column(String)
    zins_art: Mapped[str] = mapped_column(String, nullable=False, default="keine", server_default="keine")
    zins_wert: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))
    zinsen_ab: Mapped[date | None] = mapped_column(Date)
    berechtigt_betrag: Mapped[Decimal | None] = mapped_column(Geld())
    berechtigt_begruendung: Mapped[str | None] = mapped_column(Text)

    ausgabe_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("ausgaben.id", name="fk_mahnposten_ausgabe", ondelete="SET NULL"), index=True)
    # Posten der Vorstufe, aus dem eine Folgestufe diesen Posten übernommen hat
    vorgaenger_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("mahnposten.id", name="fk_mahnposten_vorgaenger", ondelete="SET NULL"),
                           index=True)
    # Später zurückerhaltener Teil der Kosten, z. B. von der Gerichtskasse
    erstattet_betrag: Mapped[Decimal | None] = mapped_column(Geld())
    erstattet_am: Mapped[date | None] = mapped_column(Date)
    erstattung_ausgabe_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("ausgaben.id", name="fk_mahnposten_erstattung_ausgabe",
                                                       ondelete="SET NULL"), index=True)

    ausgabe: Mapped["Ausgabe | None"] = relationship("Ausgabe", foreign_keys=[ausgabe_id])
    erstattung_ausgabe: Mapped["Ausgabe | None"] = relationship("Ausgabe", foreign_keys=[erstattung_ausgabe_id])
    forderungen: Mapped[list["MahnpostenForderung"]] = relationship("MahnpostenForderung", cascade="all, delete-orphan", order_by="MahnpostenForderung.forderung_id")


class MahnpostenForderung(Base):
    __tablename__ = "mahnposten_forderungen"

    posten_id: Mapped[int] = mapped_column(Integer, ForeignKey("mahnposten.id", ondelete="CASCADE"), primary_key=True)
    forderung_id: Mapped[int] = mapped_column(Integer, ForeignKey("forderungen.id", ondelete="CASCADE"), primary_key=True, index=True)

    forderung: Mapped["Forderung"] = relationship("Forderung", viewonly=True)


class Mahnzahlung(Base):
    __tablename__ = "mahnzahlungen"
    __table_args__ = (
        CheckConstraint("betrag > 0", name="ck_mahnzahlung_betrag"),
        CheckConstraint(
            "(anrechnung = 'gesetzlich' AND posten_id IS NULL) OR (anrechnung = 'posten' AND posten_id IS NOT NULL)",
            name="ck_mahnzahlung_anrechnung",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vorgang_id: Mapped[int] = mapped_column(Integer, ForeignKey("mahnvorgaenge.id", ondelete="CASCADE"), nullable=False, index=True)
    datum: Mapped[date] = mapped_column(Date, nullable=False)
    betrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
    anrechnung: Mapped[str] = mapped_column(String, nullable=False, default="gesetzlich", server_default="gesetzlich")
    posten_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("mahnposten.id"), index=True)
    zahlung_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("zahlungen.id"), index=True)
    im_titel_beruecksichtigt: Mapped[bool] = mapped_column(Boolean(create_constraint=True, name="ck_mahnzahlung_beruecksichtigt"),
                                      nullable=False, default=True, server_default=true())
    bemerkung: Mapped[str | None] = mapped_column(Text)

    gebucht_fingerabdruck: Mapped[str | None] = mapped_column(String(64))
    gebucht_am: Mapped[datetime | None] = mapped_column(DateTime)
    gebucht_rest: Mapped[Decimal | None] = mapped_column(Geld())
    # Teil des Rests, der den Titel übersteigt; der übrige Rest ist Hauptforderungsanteil ohne
    # offene verknüpfte Mietkonto-Forderung.
    gebucht_ueberzahlung: Mapped[Decimal | None] = mapped_column(Geld())

    zahlung: Mapped["Zahlung | None"] = relationship("Zahlung", back_populates="mahnzahlungen")
    vorgang: Mapped["Mahnvorgang"] = relationship("Mahnvorgang", back_populates="zahlungen")
    aufrechnungen: Mapped[list["MahnzahlungAufrechnung"]] = relationship("MahnzahlungAufrechnung", back_populates="mahnzahlung",
                                 cascade="all, delete-orphan", order_by="MahnzahlungAufrechnung.id")


class MahnzahlungAufrechnung(Base):
    """Erklärte Aufrechnung einer Überzahlung auf den Titel mit einer anderen fälligen Forderung (§§ 387 ff. BGB).

    Die Titelbuchung ordnet den Betrag nach dem Titel zu; ohne Aufrechnung bleibt eine Überzahlung Guthaben.
    """
    __tablename__ = "mahnzahlung_aufrechnungen"
    __table_args__ = (CheckConstraint("betrag > 0", name="ck_mahnzahlung_aufrechnung_betrag"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mahnzahlung_id: Mapped[int] = mapped_column(Integer, ForeignKey("mahnzahlungen.id", ondelete="CASCADE"), nullable=False, index=True)
    forderung_id: Mapped[int] = mapped_column(Integer, ForeignKey("forderungen.id", ondelete="CASCADE"), nullable=False, index=True)
    betrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
    erklaert_am: Mapped[date] = mapped_column(Date, nullable=False)
    erstellt_am: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=jetzt)

    mahnzahlung: Mapped["Mahnzahlung"] = relationship("Mahnzahlung", back_populates="aufrechnungen")
    forderung: Mapped["Forderung"] = relationship("Forderung")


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

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vorgang_id: Mapped[int] = mapped_column(Integer, ForeignKey("mahnvorgaenge.id", ondelete="CASCADE"), nullable=False, index=True)
    art: Mapped[str] = mapped_column(String, nullable=False)
    beantragt_am: Mapped[date] = mapped_column(Date, nullable=False)
    stelle: Mapped[str | None] = mapped_column(String)
    aktenzeichen: Mapped[str | None] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, nullable=False, default="beantragt", server_default="beantragt")
    erledigt_am: Mapped[date | None] = mapped_column(Date)
    dokument_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("dokumente.id", ondelete="SET NULL"), index=True)
    bemerkung: Mapped[str | None] = mapped_column(Text)
    erstellt_am: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=jetzt)
    geaendert_am: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=jetzt, onupdate=jetzt)

    kosten: Mapped[list["Vollstreckungskosten"]] = relationship("Vollstreckungskosten", cascade="all, delete-orphan",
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

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    massnahme_id: Mapped[int] = mapped_column(Integer, ForeignKey("vollstreckungsmassnahmen.id", ondelete="CASCADE"),
                          nullable=False, index=True)
    bezeichnung: Mapped[str] = mapped_column(String, nullable=False)
    betrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
    entstanden_am: Mapped[date] = mapped_column(Date, nullable=False)
    kostenart: Mapped[str | None] = mapped_column(String)
    ausgabe_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("ausgaben.id", ondelete="SET NULL"), index=True)
    berechtigt_betrag: Mapped[Decimal | None] = mapped_column(Geld())
    berechtigt_begruendung: Mapped[str | None] = mapped_column(Text)
    # Zurückerhaltener Teil, z. B. der Überschuss eines Gerichtsvollzieher-Vorschusses
    erstattet_betrag: Mapped[Decimal | None] = mapped_column(Geld())
    erstattet_am: Mapped[date | None] = mapped_column(Date)
    erstattung_ausgabe_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("ausgaben.id", name="fk_vollstreckungskosten_erstattung_ausgabe",
                                                       ondelete="SET NULL"), index=True)
    # Vom Gerichtsvollzieher aus eingezogenem Geld einbehalten: Die Mahnzahlung steht für den einbehaltenen Teil
    # der Zahlung des Mieters; die Ausgabe ist mit dem Einbehalt angelegt, wenn einbehalt_ausgabe gesetzt ist.
    einbehalt_mahnzahlung_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("mahnzahlungen.id", name="fk_vollstreckungskosten_einbehalt_mahnzahlung", ondelete="SET NULL"),
        index=True)
    einbehalt_ausgabe: Mapped[bool] = mapped_column(Boolean(create_constraint=True, name="ck_vollstreckungskosten_einbehalt_ausgabe"),
                                                    nullable=False, default=False, server_default=false())

    ausgabe: Mapped["Ausgabe | None"] = relationship("Ausgabe", foreign_keys=[ausgabe_id])
    erstattung_ausgabe: Mapped["Ausgabe | None"] = relationship("Ausgabe", foreign_keys=[erstattung_ausgabe_id])
    einbehalt_mahnzahlung: Mapped["Mahnzahlung | None"] = relationship("Mahnzahlung", foreign_keys=[einbehalt_mahnzahlung_id])


class MahnstufeVollstreckungstilgung(Base):
    """Vollstreckungskostenanteil einer Zahlung, der im Vorschlag schon berücksichtigt ist."""

    __tablename__ = "mahnstufen_vollstreckungstilgungen"
    __table_args__ = (
        UniqueConstraint("stufe_id", "kosten_id", "zahlung_id", name="uq_mahnstufen_vollstreckungstilgung"),
        CheckConstraint("betrag > 0", name="ck_mahnstufen_vollstreckungstilgung_betrag"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    stufe_id: Mapped[int] = mapped_column(Integer, ForeignKey("mahnstufen.id", ondelete="CASCADE"), nullable=False)
    kosten_id: Mapped[int] = mapped_column(Integer, ForeignKey("vollstreckungskosten.id", ondelete="CASCADE"), nullable=False, index=True)
    zahlung_id: Mapped[int] = mapped_column(Integer, ForeignKey("mahnzahlungen.id", ondelete="CASCADE"), nullable=False, index=True)
    betrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
