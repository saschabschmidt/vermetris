"""Eingaben und Ansichten für das Mahnwesen."""
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from app.services.feiertage import BUNDESLAENDER
from app.services.mahnwesen import Anrechnungsart, Postenart, Stufenart, Zinsart, Zinsmethode

Bezeichnung = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250)]
Datumstext = Annotated[str, StringConstraints(strip_whitespace=True, max_length=250)]
Bemerkung = Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)]
Geldbetrag = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
Zinssatz = Annotated[Decimal, Field(max_digits=8, decimal_places=4)]
Kostenart = Literal["gerichtskosten", "anwaltskosten", "auslagen", "mahnkosten", "sonstige"]
Basiszinsquelle = Literal["mitgeliefert", "bundesbank", "manuell"]


class BasiszinsEingabe(BaseModel):
    gueltig_ab: date
    satz: Zinssatz


class BasiszinsAnsicht(BasiszinsEingabe):
    model_config = ConfigDict(from_attributes=True)

    quelle: Basiszinsquelle
    geaendert_am: datetime


class BasiszinsAbweichung(BaseModel):
    gueltig_ab: date
    vorhanden: Decimal
    bundesbank: Decimal
    uebernommen: bool


class BasiszinsAbruf(BaseModel):
    uebernommen: int
    abweichungen: list[BasiszinsAbweichung]


class MahnvorgangEingabe(BaseModel):
    bezeichnung: Bezeichnung
    status: Literal["offen", "ruhend", "erledigt"] = "offen"
    zinsmethode: Zinsmethode = "30/360 US"
    bemerkung: Bemerkung | None = None


class Mahnfristen(BaseModel):
    widerspruch_bis: date | None = None
    vollstreckungsbescheid_ab: date | None = None
    wirkungsverlust_am: date | None = None
    wirkungsverlust_verschoben: date | None = None
    einspruch_bis: date | None = None
    warnstufe: Literal["naht", "abgelaufen"] | None = None
    hinweise: list[str] = Field(default_factory=list)


class MahnvorgangKurz(MahnvorgangEingabe):
    model_config = ConfigDict(from_attributes=True)

    id: int
    mietvertrag_id: int
    erstellt_am: datetime
    geaendert_am: datetime
    fristen: Mahnfristen | None = None


class MahnstufeEingabe(BaseModel):
    art: Stufenart
    datum: date
    zugestellt_am: date | None = None
    beantragt_am: date | None = None
    gericht_bundesland: str | None = None
    gericht: Datumstext | None = None
    aktenzeichen: Datumstext | None = None
    zinsen_berechnet_bis: date | None = None
    dokument_id: int | None = None
    bemerkung: Bemerkung | None = None


    @field_validator("gericht_bundesland")
    @classmethod
    def bundesland_pruefen(cls, wert: str | None) -> str | None:
        if wert is not None and wert not in BUNDESLAENDER:
            raise ValueError("Bitte ein gültiges Bundesland für das Gericht auswählen.")
        return wert


class FolgestufeEingabe(BaseModel):
    datum: date
    art: Stufenart | None = None


class MahnpostenEingabe(BaseModel):
    art: Postenart
    bezeichnung: Bezeichnung
    betrag: Geldbetrag
    kostenart: Kostenart | None = None
    rang: int | None = Field(default=None, ge=0, le=2_147_483_647)
    zins_art: Zinsart = "keine"
    zins_wert: Zinssatz | None = None
    zinsen_ab: date | None = None
    berechtigt_betrag: Geldbetrag | None = None
    berechtigt_begruendung: Bemerkung | None = None
    forderung_ids: list[int] = Field(default_factory=list)

    @model_validator(mode="after")
    def posten_pruefen(self) -> Self:
        if self.kostenart is not None and self.art != "kosten":
            raise ValueError("Eine Kostenart kann nur für Kostenposten angegeben werden.")
        if self.art == "hauptforderung":
            if self.rang is None:
                self.rang = 0
        elif self.rang is not None or self.forderung_ids:
            raise ValueError("Rang und verknüpfte Forderungen sind nur für Hauptforderungen möglich.")
        if self.art == "zinsen" and self.berechtigt_betrag is not None:
            raise ValueError("Zinsbeträge können nicht als berechtigter Betrag berichtigt werden.")
        if self.zins_art == "keine":
            if self.zins_wert is not None or self.zinsen_ab is not None:
                raise ValueError("Zinssatz und Zinsbeginn erfordern eine Zinsregel.")
        elif self.art == "zinsen" or self.zinsen_ab is None or self.zins_wert is None:
            raise ValueError("Eine Zinsregel erfordert Zinsbeginn und Zinssatz. Zinspositionen tragen keine Zinsen.")
        if self.berechtigt_betrag is not None:
            if not self.berechtigt_begruendung or self.berechtigt_betrag > self.betrag:
                raise ValueError("Der berichtigte Betrag darf den Titelbetrag nicht übersteigen und braucht eine Begründung.")
        elif self.berechtigt_begruendung:
            raise ValueError("Bitte einen berichtigten Betrag zur Begründung angeben.")
        self.berechtigt_begruendung = self.berechtigt_begruendung or None
        self.forderung_ids = sorted(set(self.forderung_ids))
        return self


class MahnausgabeEingabe(BaseModel):
    bezahlt_am: date | None = None
    betrag: Geldbetrag | None = None
    lieferant: Datumstext | None = None
    dokument_id: int | None = None
    bankumsatz_id: int | None = None

    @model_validator(mode="after")
    def zahlungsdatum_pruefen(self) -> Self:
        if self.bezahlt_am is None and self.bankumsatz_id is None:
            raise ValueError("Bitte ein Zahlungsdatum oder einen Bankumsatz angeben.")
        return self


class MahnausgabeVerknuepfung(BaseModel):
    ausgabe_id: int


class KostenerstattungEingabe(BaseModel):
    """Zurückerhaltener Teil von Kosten, z. B. der Überschuss eines Gerichtsvollzieher-Vorschusses."""
    erstattet_am: date
    erstattet_betrag: Annotated[Geldbetrag, Field(gt=0)]
    # Gutschrift als Ausgabe mit negativem Betrag: keine, neu anlegen oder vorhandene verknüpfen.
    gutschrift: Literal["keine", "anlegen", "verknuepfen"] = "keine"
    ausgabe_id: int | None = None
    bankumsatz_id: int | None = None
    lieferant: Datumstext | None = None

    @model_validator(mode="after")
    def gutschrift_pruefen(self) -> Self:
        if (self.gutschrift == "verknuepfen") != (self.ausgabe_id is not None):
            raise ValueError("Zum Verknüpfen bitte genau eine vorhandene Gutschrift wählen.")
        if self.gutschrift != "anlegen" and (self.bankumsatz_id is not None or self.lieferant is not None):
            raise ValueError("Bankumsatz und Lieferant gehören zu einer neuen Gutschrift.")
        return self


class MahnausgabeAnsicht(BaseModel):
    id: int
    bezahlt_am: date | None
    betrag: Decimal


class MahnausgabeKandidat(MahnausgabeAnsicht):
    datum: date
    lieferant: str | None
    beschreibung: str | None
    im_vorgang_verknuepft: bool


class MahnausgabeBankumsatz(BaseModel):
    id: int
    buchungstag: date
    betrag: Decimal
    rest: Decimal
    gegenpartei: str | None
    verwendungszweck: str | None


class GerichtskostenVorschlag(BaseModel):
    stufe_id: int
    posten_id: int | None = None
    betrag: Decimal
    streitwert: Decimal
    hinweis: str | None = None


class ErstattungAnsicht(BaseModel):
    erstattet_betrag: Decimal | None = None
    erstattet_am: date | None = None
    erstattung_ausgabe_id: int | None = None
    erstattung_ausgabe: MahnausgabeAnsicht | None = None


class MahnpostenAnsicht(MahnpostenEingabe, ErstattungAnsicht):
    ausgabe_id: int | None = None
    vorgaenger_id: int | None = None
    ausgabe: MahnausgabeAnsicht | None = None
    id: int
    stufe_id: int


class MahnstufeAnsicht(MahnstufeEingabe):
    id: int
    vorgang_id: int
    posten: list[MahnpostenAnsicht]
    aus_vorstufe: bool


class MahnzahlungEingabe(BaseModel):
    datum: date
    betrag: Annotated[Geldbetrag, Field(gt=0)]
    anrechnung: Anrechnungsart = "gesetzlich"
    posten_id: int | None = None
    zahlung_id: int | None = None
    im_titel_beruecksichtigt: bool = True
    bemerkung: Bemerkung | None = None

    @model_validator(mode="after")
    def anrechnung_pruefen(self) -> Self:
        if (self.anrechnung == "posten") != (self.posten_id is not None):
            raise ValueError("Bei Anrechnung auf einen Posten muss genau ein Posten angegeben werden.")
        return self


class AufrechnungAnsicht(BaseModel):
    id: int
    forderung_id: int
    forderung: str
    betrag: Decimal
    erklaert_am: date


class MahnzahlungAnsicht(MahnzahlungEingabe):
    model_config = ConfigDict(from_attributes=True)

    id: int
    vorgang_id: int
    gebucht_am: datetime | None = None
    gebucht_rest: Decimal | None = None
    # Teil des offenen Rests, der den Titel übersteigt; der übrige Rest fand keine offene verknüpfte Forderung.
    gebucht_ueberzahlung: Decimal | None = None
    buchung_veraltet: bool = False
    aufrechnungen: list[AufrechnungAnsicht] = []


class AufrechnungPosition(BaseModel):
    forderung_id: int
    betrag: Annotated[Geldbetrag, Field(gt=0)]


class AufrechnungEingabe(BaseModel):
    """Erklärte Aufrechnung der Überzahlung auf den Titel mit anderen fälligen Forderungen."""
    erklaert_am: date
    positionen: Annotated[list[AufrechnungPosition], Field(min_length=1)]


class AufrechnungVorschlag(BaseModel):
    forderung_id: int
    forderung: str
    faellig_am: date
    offen: Decimal
    vorschlag: Decimal


class FehlendeMietzahlung(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    datum: date
    betrag: Decimal


Vollstreckungsart = Literal["gerichtsvollzieher", "vermoegensauskunft", "pfaendung_forderung", "sonstige"]
Vollstreckungsstatus = Literal["beantragt", "laeuft", "erfolgreich", "teilweise", "fruchtlos", "zurueckgenommen"]


class VollstreckungskostenEingabe(BaseModel):
    bezeichnung: Bezeichnung
    betrag: Geldbetrag
    entstanden_am: date
    kostenart: Kostenart | None = None
    berechtigt_betrag: Geldbetrag | None = None
    berechtigt_begruendung: Bemerkung | None = None

    @model_validator(mode="after")
    def berichtigung_pruefen(self) -> Self:
        if self.berechtigt_betrag is not None:
            if self.berechtigt_betrag > self.betrag or not self.berechtigt_begruendung:
                raise ValueError("Der berechtigte Betrag darf die Kosten nicht überschreiten und braucht eine Begründung.")
        elif self.berechtigt_begruendung is not None:
            raise ValueError("Bitte zur Begründung den berechtigten Betrag angeben.")
        return self


class EinbehaltEingabe(BaseModel):
    """Vom Gerichtsvollzieher aus dem eingezogenen Geld einbehaltene Kosten."""
    datum: date
    betrag: Annotated[Geldbetrag, Field(gt=0)]
    lieferant: Datumstext | None = None


class EinbehaltAnsicht(BaseModel):
    mahnzahlung_id: int
    zahlung_id: int | None
    datum: date
    betrag: Decimal
    ausgabe_angelegt: bool


class VollstreckungskostenAnsicht(VollstreckungskostenEingabe, ErstattungAnsicht):
    model_config = ConfigDict(from_attributes=True)

    id: int
    massnahme_id: int
    ausgabe_id: int | None
    ausgabe: MahnausgabeAnsicht | None = None
    einbehalt: EinbehaltAnsicht | None = None


class VollstreckungsmassnahmeEingabe(BaseModel):
    art: Vollstreckungsart
    beantragt_am: date
    stelle: Datumstext | None = None
    aktenzeichen: Datumstext | None = None
    status: Vollstreckungsstatus = "beantragt"
    erledigt_am: date | None = None
    dokument_id: int | None = None
    bemerkung: Bemerkung | None = None

    @model_validator(mode="after")
    def erledigung_pruefen(self) -> Self:
        if self.erledigt_am is not None and self.erledigt_am < self.beantragt_am:
            raise ValueError("Das Erledigungsdatum darf nicht vor dem Antragsdatum liegen.")
        return self


class VollstreckungsmassnahmeAnsicht(VollstreckungsmassnahmeEingabe):
    id: int
    vorgang_id: int
    erstellt_am: datetime
    geaendert_am: datetime
    kosten: list[VollstreckungskostenAnsicht]


class MahnvorgangAnsicht(MahnvorgangKurz):
    gerichtskosten_vorschlaege: list[GerichtskostenVorschlag]
    vollstreckung: list[VollstreckungsmassnahmeAnsicht]
    vollstreckung_hinweise: list[str]
    verjaehrung_hinweise: list[str] = []
    stufen: list[MahnstufeAnsicht]
    zahlungen: list[MahnzahlungAnsicht]
    fehlende_mietzahlungen: list[FehlendeMietzahlung]
    zahlungen_seit_mahnbescheid: list[MahnzahlungAnsicht]
    summe_seit_mahnbescheid: Decimal


class MieterabrechnungVorbelegung(BaseModel):
    absender: str
    empfaengeranschrift: str
    schlusstext: str


class MieterabrechnungEingabe(BaseModel):
    """Schreiben an den Mieter mit der Abrechnung des Titels (Texte vom Nutzer geprüft)."""
    stichtag: date
    absender: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    empfaengeranschrift: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    schlusstext: Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)] = ""
