"""Anlagen zum Übergabepaket: Bescheinigungen des Jahres und Auszug der zugeordneten Bankumsätze.

Bescheinigungen sind Zinsbescheinigungen der Darlehen, Grundsteuerbescheide und Abrechnungen
(Hausgeld, Betriebskosten), die am Objekt oder an einer Einheit hinterlegt sind. Abrechnungen an
Mieter hängen am Mietvertrag und enthalten Namen; sie gehören nicht ins Paket.

Der Kontoauszug-Auszug enthält nur Umsätze, die einem Posten des Pakets zugeordnet sind. Bei
Mieteinnahmen und Rückzahlungen an Mieter stehen statt Gegenpartei und Verwendungszweck nur die
Vertragsnummer, damit keine Mieternamen ins Paket gelangen.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session

from app.services.csv_export import csv_text

# Abrechnungen an Objekt oder Einheit; „abrechnung“ ist z. B. die Hausgeldabrechnung der WEG.
ABRECHNUNGSKATEGORIEN = {"abrechnung": "Abrechnung", "weg_abrechnung": "Jahresabrechnung der WEG", "betriebskosten": "Betriebskostenabrechnung"}
_JAHR = re.compile(r"(?<!\d)(20\d{2})(?!\d)")


@dataclass
class Umfang:
    """Objekte und Einheiten des Pakets; einheit_ids None heißt: alle Einheiten der Objekte."""

    immobilie_ids: set[int]
    einheit_ids: Optional[set[int]] = None


@dataclass
class Bescheinigung:
    art: str
    datum: Optional[date]
    dokument_id: int
    bezug: str
    regel: str


@dataclass
class Umsatzzeile:
    buchungstag: date
    valuta: Optional[date]
    konto: str
    betrag: Decimal
    anteil: Decimal = Decimal(0)
    gegenpartei: str = ""
    verwendungszweck: str = ""
    bezuege: list[str] = field(default_factory=list)
    belege: list[str] = field(default_factory=list)
    vertraege: set[int] = field(default_factory=set)


def bezugsjahr_passt(beschreibung: Optional[str], datum: Optional[date], jahr: int) -> Optional[str]:
    """Gehört ein hochgeladenes Schreiben zum Steuerjahr? Gibt die angewandte Regel zurück oder None.

    1. Nennt die Beschreibung das Jahr, gehört es dazu; nennt sie nur andere Jahre, nicht.
    2. Sonst zählt das Datum des Schreibens: vom 1.12. des Jahres bis zum 30.11. des Folgejahres.
       Bescheinigungen und Abrechnungen kommen meist nach Ablauf des Jahres.
    """
    jahre = {int(j) for j in _JAHR.findall(beschreibung or "")}
    if jahr in jahre:
        return "Jahr in der Beschreibung"
    if jahre:
        return None
    if datum is not None and date(jahr, 12, 1) <= datum <= date(jahr + 1, 11, 30):
        return "Datum des Schreibens"
    return None


def bescheinigungen(db: Session, jahr: int, umfang: Umfang, darlehen_ids: set[int]) -> list[Bescheinigung]:
    from app.services.finanzierung import am_objekt
    from app.models import Darlehen, Einheit, Grundsteuerbescheid, KostenVorlage
    from app.models_extensions import Dokument

    ergebnis: list[Bescheinigung] = []
    gesehen: set[int] = set()

    def neu(b: Bescheinigung) -> None:
        if b.dokument_id not in gesehen:
            gesehen.add(b.dokument_id)
            ergebnis.append(b)

    # Grundsteuerbescheide mit Leistungszeitraum im Jahr (Datei am Bescheid der Kostenvorlage)
    for g, v in (db.query(Grundsteuerbescheid, KostenVorlage).join(KostenVorlage, KostenVorlage.id == Grundsteuerbescheid.vorlage_id)
                 .filter(KostenVorlage.immobilie_id.in_(sorted(umfang.immobilie_ids)), Grundsteuerbescheid.dokument_id.isnot(None))
                 .order_by(Grundsteuerbescheid.leistung_von, Grundsteuerbescheid.vorlage_id)):
        if umfang.einheit_ids is not None and v.einheit_id is not None and v.einheit_id not in umfang.einheit_ids:
            continue
        if g.leistung_von <= date(jahr, 12, 31) and g.leistung_bis >= date(jahr, 1, 1):
            neu(Bescheinigung("Grundsteuerbescheid", g.leistung_von, g.dokument_id,
                              f"Leistungszeitraum {g.leistung_von:%d.%m.%Y}–{g.leistung_bis:%d.%m.%Y}", "Leistungszeitraum"))

    def hochgeladene(objekt_typ: str, ids: set[int], kategorien: dict[str, str], bezug) -> None:
        if not ids:
            return
        for d in (db.query(Dokument).filter(Dokument.objekt_typ == objekt_typ, Dokument.objekt_id.in_(sorted(ids)),
                                            Dokument.kategorie.in_(sorted(kategorien)), Dokument.geloescht_am.is_(None))
                  .order_by(Dokument.dokument_datum, Dokument.id)):
            datum = d.dokument_datum or d.hochgeladen_am
            regel = bezugsjahr_passt(d.beschreibung, datum, jahr)
            if regel:
                neu(Bescheinigung(kategorien[d.kategorie], datum, d.id, bezug(d), regel))

    # Zinsbescheinigungen: Darlehen mit Zinsen im Paket, ohne Einheitenauswahl alle Darlehen der Objekte
    darlehen = set(darlehen_ids)
    if umfang.einheit_ids is None:
        darlehen |= {d.id for d in db.query(Darlehen.id).filter(am_objekt(sorted(umfang.immobilie_ids)))}
    nummer = {d_id: i + 1 for i, d_id in enumerate(sorted(darlehen))}
    hochgeladene("darlehen", darlehen, {"zinsbescheinigung": "Zinsbescheinigung"},
                 lambda d: f"Darlehen {nummer.get(d.objekt_id, '')}".strip())

    # Abrechnungen am Objekt und an den Einheiten des Pakets
    hochgeladene("immobilie", umfang.immobilie_ids, ABRECHNUNGSKATEGORIEN, lambda d: "Objekt")
    einheiten = umfang.einheit_ids if umfang.einheit_ids is not None else {
        e.id for e in db.query(Einheit.id).filter(Einheit.immobilie_id.in_(sorted(umfang.immobilie_ids)))}
    hochgeladene("einheit", einheiten, ABRECHNUNGSKATEGORIEN, lambda d: "Einheit")
    return ergebnis


def _zahl(wert) -> str:
    return "" if wert is None else f"{Decimal(str(wert)):.2f}".replace(".", ",")


def _datum(wert) -> str:
    return f"{wert:%d.%m.%Y}" if isinstance(wert, date) else ""


def bankumsaetze(db: Session, posten: list[dict], belegnummern: dict[int, str], jahr: int) -> list[Umsatzzeile]:
    """Umsätze, die einem Posten des Pakets zugeordnet sind, je Umsatz eine Zeile."""
    from app.api.bank import iban_maskieren
    from app.models import Ausgabe, Mietrueckzahlung, Zahlung, ZahlungZuordnung
    from app.models_extensions import Bankkonto, BankUmsatz, BankZuordnung

    # Schlüssel der Zuordnung → Bezüge (Posten, Belegnummer)
    nach_zahlung: dict[int, list[dict]] = defaultdict(list)
    nach_ausgabe: dict[int, list[dict]] = defaultdict(list)
    nach_nebenkosten: dict[int, list[dict]] = defaultdict(list)
    nach_rueckzahlung: dict[int, list[dict]] = defaultdict(list)
    zuordnung_ids: dict[int, list[dict]] = defaultdict(list)
    for p in posten:
        art, _, roh = (p.get("quelle") or "").partition(":")
        if not roh.isdigit():
            continue
        i = int(roh)
        if art in ("zahlung", "zahlung_rest"):
            nach_zahlung[i].append(p)
        elif art == "zahlung_zuordnung":
            zuordnung_ids[i].append(p)
        elif art == "ausgabe":
            nach_ausgabe[i].append(p)
        elif art == "erwerbsnebenkosten":
            nach_nebenkosten[i].append(p)
        elif art == "mietrueckzahlung":
            nach_rueckzahlung[i].append(p)
    if zuordnung_ids:
        for zu_id, z_id in db.query(ZahlungZuordnung.id, ZahlungZuordnung.zahlung_id).filter(ZahlungZuordnung.id.in_(sorted(zuordnung_ids))):
            nach_zahlung[z_id].extend(zuordnung_ids[zu_id])

    vertrag_je_zahlung = dict(db.query(Zahlung.id, Zahlung.mietvertrag_id).filter(Zahlung.id.in_(sorted(nach_zahlung)))) if nach_zahlung else {}
    rueckzahlungen = {r.bank_zuordnung_id: r for r in db.query(Mietrueckzahlung).filter(Mietrueckzahlung.id.in_(sorted(nach_rueckzahlung)),
                                                                                         Mietrueckzahlung.bank_zuordnung_id.isnot(None))} \
        if nach_rueckzahlung else {}
    darlehen: dict[int, list[dict]] = defaultdict(list)
    if nach_ausgabe:
        for a_id, d_id in db.query(Ausgabe.id, Ausgabe.darlehen_id).filter(Ausgabe.id.in_(sorted(nach_ausgabe)), Ausgabe.darlehen_id.isnot(None)):
            darlehen[d_id].extend(nach_ausgabe[a_id])

    bedingungen = []
    if nach_zahlung:
        bedingungen.append(BankZuordnung.zahlung_id.in_(sorted(nach_zahlung)))
    if nach_ausgabe:
        bedingungen.append(BankZuordnung.ausgabe_id.in_(sorted(nach_ausgabe)))
    if nach_nebenkosten:
        bedingungen.append(BankZuordnung.erwerb_nebenkosten_id.in_(sorted(nach_nebenkosten)))
    if rueckzahlungen:
        bedingungen.append(BankZuordnung.id.in_(sorted(rueckzahlungen)))
    if darlehen:
        bedingungen.append((BankZuordnung.ziel == "darlehensrate") & BankZuordnung.darlehen_id.in_(sorted(darlehen)))
    if not bedingungen:
        return []
    from sqlalchemy import or_

    zeilen: dict[int, Umsatzzeile] = {}
    for z, u, k in (db.query(BankZuordnung, BankUmsatz, Bankkonto)
                    .join(BankUmsatz, BankUmsatz.id == BankZuordnung.bankumsatz_id)
                    .join(Bankkonto, Bankkonto.id == BankUmsatz.bankkonto_id)
                    .filter(BankZuordnung.status == "bestaetigt", or_(*bedingungen))
                    .order_by(BankUmsatz.buchungstag, BankUmsatz.id, BankZuordnung.id)):
        bezug: list[dict] = []
        vertrag: Optional[int] = None
        darlehensrate = False
        if z.zahlung_id in nach_zahlung:
            bezug = nach_zahlung[z.zahlung_id]
            vertrag = vertrag_je_zahlung.get(z.zahlung_id) or z.mietvertrag_id
        elif z.id in rueckzahlungen:
            bezug = nach_rueckzahlung[rueckzahlungen[z.id].id]
            vertrag = rueckzahlungen[z.id].mietvertrag_id
        elif z.ausgabe_id in nach_ausgabe:
            bezug = nach_ausgabe[z.ausgabe_id]
        elif z.erwerb_nebenkosten_id in nach_nebenkosten:
            bezug = nach_nebenkosten[z.erwerb_nebenkosten_id]
        elif z.ziel == "darlehensrate" and z.darlehen_id in darlehen:
            if u.buchungstag.year != jahr:
                continue
            bezug = darlehen[z.darlehen_id]
            darlehensrate = True
        else:
            continue
        konto = k.name + (f" ({iban_maskieren(k.iban)})" if k.iban else "")
        zeile = zeilen.setdefault(u.id, Umsatzzeile(u.buchungstag, u.valuta, konto, u.betrag,
                                                    gegenpartei=u.gegenpartei or "", verwendungszweck=u.verwendungszweck or ""))
        anteil = abs(Decimal(str(z.betrag)))  # Anteile sind ohne Vorzeichen gespeichert
        zeile.anteil += -anteil if u.betrag < 0 else anteil
        if vertrag is not None:
            zeile.vertraege.add(vertrag)
        texte = sorted({p["zeile"] for p in bezug})
        if darlehensrate:
            texte = ["Darlehensrate (Zins- und Tilgungsanteil) zu " + ", ".join(texte)]
        for t in texte:
            if t not in zeile.bezuege:
                zeile.bezuege.append(t)
        for p in bezug:
            nr = belegnummern.get(p.get("dokument_id")) if p.get("dokument_id") else None
            if nr and nr not in zeile.belege:
                zeile.belege.append(nr)
    for zeile in zeilen.values():
        if zeile.vertraege:  # Mieteinnahme oder Rückzahlung: keine Namen, keine Texte der Mieter
            zeile.gegenpartei = "Mietpartei (Vertrag Nr. " + ", ".join(str(v) for v in sorted(zeile.vertraege)) + ")"
            zeile.verwendungszweck = ""
    return list(zeilen.values())


def kontoauszug_zeilen(umsaetze: list[Umsatzzeile]) -> list[list[str]]:
    zeilen = [["Buchungstag", "Valuta", "Konto", "Betrag des Umsatzes (EUR)", "davon im Paket (EUR)", "Gegenpartei",
               "Verwendungszweck", "Bezug in der Aufstellung", "Belegnr."]]
    for u in umsaetze:
        zeilen.append([_datum(u.buchungstag), _datum(u.valuta), csv_text(u.konto), _zahl(u.betrag), _zahl(u.anteil),
                       csv_text(u.gegenpartei), csv_text(u.verwendungszweck), csv_text("; ".join(u.bezuege)),
                       ", ".join(u.belege)])
    return zeilen
