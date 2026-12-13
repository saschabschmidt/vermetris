"""Zahlungsbuchungen aus bestätigten Bankanteilen für den DATEV-Stapel."""
from calendar import monthrange
from datetime import date
from decimal import Decimal
from hashlib import sha256
from itertools import groupby

from fastapi import HTTPException
from sqlalchemy import and_, select
from sqlalchemy.orm import Session, selectinload

from app.geld import auf_cent
from app.models import AusgabePosition, Zahlung, ZahlungZuordnung
from app.models_extensions import Bankkonto, BankUmsatz, BankZuordnung
from app.schemas_datev import DatevAuswahl, DatevPosten, DatevPrueffall, DatevVorschau
from app.services.bankzuordnung import ZIEL_TEXT
from app.services.kategorien import grundkategorie
from app.services.mietkonto import TITELKOSTEN, TITELZINSEN, titelanteile, titelrest

NULL = Decimal("0.00")
GRUPPEN = {
    "mietzahlung": ("miete", "Mietzahlungen"),
    "mieter_sonstiges": ("sonstige_miete", "Sonstige Mieterzahlungen"),
    "kaution": ("kaution", "Kaution"),
    "kaution_rueckzahlung": ("kaution", "Kaution"),
    "nk_nachzahlung": ("betriebskosten", "Betriebskostenabrechnung"),
    "nk_erstattung": ("betriebskosten", "Betriebskostenabrechnung"),
    "nk_ruecklastschrift": ("betriebskosten", "Betriebskostenabrechnung"),
}
TITELGRUPPEN = {TITELZINSEN: "Zinsen laut Titel", TITELKOSTEN: "Kosten laut Titel"}
MAX_BUCHUNGEN = 99999


def _gruppe_ausgabe(kategorie: str) -> str:
    return f"ausgabe:{kategorie}"


def _label(gruppe: str) -> str:
    if gruppe.startswith("ausgabe:"):
        kategorie = gruppe.removeprefix("ausgabe:")
        k = grundkategorie(kategorie)
        return k.name if k else "Ausgabe ohne Grundkategorie"
    return (dict(GRUPPEN.values()) | TITELGRUPPEN)[gruppe]


def _ausgabenanteile(anteil: Decimal, positionen: list[AusgabePosition]) -> dict[str, Decimal]:
    """Bankanteil je Kategorie in Flussrichtung: positiv = Abfluss bei einer Ausgabe, Zufluss bei einer Gutschrift."""
    summen: dict[str, Decimal] = {}
    for p in positionen:
        summen[p.kategorie] = summen.get(p.kategorie, NULL) + auf_cent(p.betrag)
    gesamt = sum(summen.values(), NULL)
    gutschrift = gesamt < 0
    if gutschrift:  # Ausgabe mit negativem Betrag: das Geld fließt zurück
        summen = {k: -b for k, b in summen.items()}
        gesamt = -gesamt
    if gesamt == anteil:
        return {k: b for k, b in summen.items() if b}
    if (len(summen) == 1 and all((p.betrag < 0) == gutschrift and p.betrag for p in positionen)
            and anteil < gesamt):
        return {next(iter(summen)): anteil}
    return {}


def _mietzahlung_aufteilen(zahlung: Zahlung, anteil: Decimal) -> tuple[dict[str, Decimal], Decimal]:
    titel = titelanteile(zahlung)
    unverteilt = titelrest(zahlung, vor_rueckzahlung=True)
    if any(titel.values()) or unverteilt:
        if abs(anteil) != zahlung.betrag:
            return {}, anteil
        faktor = 1 if anteil > 0 else -1
        return {"miete": anteil - faktor * (sum(titel.values(), NULL) + unverteilt),
                **{typ: betrag * faktor for typ, betrag in titel.items()}}, unverteilt * faktor
    return {"miete": anteil}, NULL


def _bankdaten(db: Session, auswahl: DatevAuswahl, bis: date):
    if db.get(Bankkonto, auswahl.bankkonto_id) is None:
        raise HTTPException(404, "Bankkonto nicht gefunden.")

    # Umsatz, Zuordnung und Ausgabepositionen aus demselben Datenbankstand lesen.
    abfrage = (
        select(BankUmsatz, BankZuordnung, AusgabePosition, Zahlung)
        .outerjoin(BankZuordnung, and_(BankZuordnung.bankumsatz_id == BankUmsatz.id, BankZuordnung.status == "bestaetigt"))
        .outerjoin(AusgabePosition, AusgabePosition.ausgabe_id == BankZuordnung.ausgabe_id)
        .outerjoin(Zahlung, Zahlung.id == BankZuordnung.zahlung_id)
        .options(selectinload(Zahlung.zuordnungen).joinedload(ZahlungZuordnung.forderung))
        .where(BankUmsatz.bankkonto_id == auswahl.bankkonto_id, BankUmsatz.buchungstag.between(auswahl.monat, bis))
        .order_by(BankUmsatz.buchungstag, BankUmsatz.id, BankZuordnung.id, AusgabePosition.id)
        .execution_options(yield_per=1000)
    )
    posten: list[DatevPosten] = []
    prueffaelle: list[DatevPrueffall] = []
    bankbewegungen = 0
    bank_summe = NULL
    for umsatz_id, bankzeilen in groupby(db.execute(abfrage), key=lambda z: z[0].id):
        zeilen = list(bankzeilen)
        umsatz = zeilen[0][0]
        datum = umsatz.buchungstag
        rest = betrag = auf_cent(umsatz.betrag)
        bankbewegungen += 1
        if umsatz.waehrung != "EUR":
            # Kein Vermischen der Originalwährung mit den EUR-Abgleichsummen.
            prueffaelle.append(DatevPrueffall(datum=datum, referenz=f"VM-B{umsatz_id}",
                grund=f"Fremdwährungsumsatz ({umsatz.waehrung})", betrag=None))
            continue
        bank_summe += betrag
        vorzeichen = 1 if betrag > 0 else -1
        for zuordnung_id, zuordnungszeilen in groupby(zeilen, key=lambda z: z[1].id if z[1] else None):
            if zuordnung_id is None:
                continue
            zuordnungsliste = list(zuordnungszeilen)
            z = zuordnungsliste[0][1]
            anteil = auf_cent(z.betrag)
            vorzeichenanteil = anteil * vorzeichen
            rest -= vorzeichenanteil
            referenz = f"VM-Z{zuordnung_id}"
            zahlung = zuordnungsliste[0][3]
            if z.ziel == "mietzahlung" and zahlung is not None:
                gruppen, titel_pruefen = _mietzahlung_aufteilen(zahlung, vorzeichenanteil)
                for gruppe, teilbetrag in gruppen.items():
                    if teilbetrag:
                        posten.append(DatevPosten(datum=datum, referenz=referenz if gruppe == "miete" else f"{referenz}-{gruppe}",
                                                  text=ZIEL_TEXT[z.ziel] if gruppe == "miete" else _label(gruppe),
                                                  gruppe=gruppe, betrag=teilbetrag))
                if titel_pruefen:
                    prueffaelle.append(DatevPrueffall(datum=datum, referenz=referenz,
                        grund="Titelzahlung: Höhe oder Zuordnung des Titelanteils prüfen", betrag=titel_pruefen))
            elif z.ziel in GRUPPEN:
                posten.append(DatevPosten(datum=datum, referenz=referenz,
                    text=ZIEL_TEXT[z.ziel], gruppe=GRUPPEN[z.ziel][0], betrag=vorzeichenanteil))
            elif z.ziel == "ausgabe":
                summen = _ausgabenanteile(anteil, [p for _, _, p, _ in zuordnungsliste if p is not None])
                if not summen:
                    prueffaelle.append(DatevPrueffall(datum=datum, referenz=referenz,
                        grund="Ausgabe: Zahlungsanteil nicht eindeutig auf Kategorien aufteilbar", betrag=vorzeichenanteil))
                for nr, (kategorie, teilbetrag) in enumerate(summen.items(), 1):
                    gruppe = _gruppe_ausgabe(kategorie)
                    beleg = referenz if len(summen) == 1 else f"{referenz}-{nr}"
                    posten.append(DatevPosten(datum=datum, referenz=beleg, text=_label(gruppe),
                        gruppe=gruppe, betrag=teilbetrag * vorzeichen))
            else:
                grund = ("Rücklastschrift: ursprüngliche Gegenkonten prüfen"
                         if z.ziel in {"ruecklastschrift", "zurueckgebucht"}
                         else "Rückzahlung an Mieter: steuerliche Zuordnung mit der Steuerberatung klären"
                         if z.ziel == "mietrueckzahlung"
                         else f"Außerhalb des Stapels: {ZIEL_TEXT.get(z.ziel, 'Sonstige Zuordnung')}")
                prueffaelle.append(DatevPrueffall(datum=datum, referenz=referenz, grund=grund, betrag=vorzeichenanteil))
        if rest:
            prueffaelle.append(DatevPrueffall(datum=datum, referenz=f"VM-B{umsatz_id}",
                grund="Bankanteil ohne bestätigte Zuordnung", betrag=rest))
    return posten, prueffaelle, bankbewegungen, bank_summe


def _beispiel(monat: date):
    werte = [
        (2, "miete", "Mietzahlung", "1280.00"),
        (3, "miete", "Mietzahlung", "975.50"),
        (4, "betriebskosten", "Betriebskostennachzahlung", "245.00"),
        (8, "ausgabe:instandhaltung", "Instandhaltung und Reparaturen", "-368.75"),
        (10, "betriebskosten", "Rücklastschrift Betriebskostennachzahlung", "-245.00"),
        (18, "betriebskosten", "Betriebskostenerstattung", "-86.40"),
    ]
    posten = [
        DatevPosten(datum=monat.replace(day=tag), referenz=f"TEST-{nr:03}", text=text, gruppe=gruppe, betrag=Decimal(betrag))
        for nr, (tag, gruppe, text, betrag) in enumerate(werte, 1)
    ]
    return posten, [], len(posten), sum((p.betrag for p in posten), NULL)


def vorschau(db: Session, auswahl: DatevAuswahl) -> DatevVorschau:
    monat = auswahl.monat
    bis = monat.replace(day=monthrange(monat.year, monat.month)[1])
    if auswahl.bankkonto_id is None:
        posten, prueffaelle, anzahl, bank_summe = _beispiel(monat)
    else:
        posten, prueffaelle, anzahl, bank_summe = _bankdaten(db, auswahl, bis)
    if len(posten) > MAX_BUCHUNGEN:
        raise HTTPException(422, "Der Monat überschreitet die DATEV-Grenze von 99.999 Buchungszeilen.")
    ergebnis = DatevVorschau(
        von=monat, bis=bis, posten=posten, prueffaelle=prueffaelle, bankbewegungen=anzahl, bank_summe=bank_summe,
        eingaenge=sum((p.betrag for p in posten if p.betrag > 0), NULL),
        ausgaenge=sum((-p.betrag for p in posten if p.betrag < 0), NULL),
        ausgelassen=sum((p.betrag for p in prueffaelle if p.betrag is not None), NULL),
        gruppen={g: _label(g) for g in dict.fromkeys(p.gruppe for p in posten)},
        stand="",
    )
    quelle = f"{auswahl.bankkonto_id}:{ergebnis.model_dump_json(exclude={'stand'})}"
    ergebnis.stand = sha256(quelle.encode()).hexdigest()
    return ergebnis
