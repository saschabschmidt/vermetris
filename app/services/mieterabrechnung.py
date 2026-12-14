"""Abrechnung eines Mahnvorgangs für den Mieter: Forderung, Kosten, Zahlungen und Ergebnis."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models_mahnwesen import Mahnvorgang
from app.services import mahnakte, mahnwesen
from app.services.mietkonto import fmt_euro
from app.services.vertragsparteien import namen_vertrag

NULL = mahnwesen.NULL
STUFENARTEN = {
    "mahnung": "Mahnung", "mahnbescheid": "Mahnbescheid", "vollstreckungsbescheid": "Vollstreckungsbescheid",
    "urteil": "Urteil", "vergleich": "Vergleich", "sonstiger_titel": "Titel",
}


@dataclass(frozen=True)
class Titelposten:
    bezeichnung: str
    art: str
    laut_titel: Decimal
    angesetzt: Decimal


@dataclass(frozen=True)
class Vollstreckungsposten:
    bezeichnung: str
    entstanden_am: date | None
    betrag: Decimal
    erstattet: Decimal
    erstattet_am: date | None
    angesetzt: Decimal


@dataclass(frozen=True)
class Buchung:
    datum: date
    text: str
    zahlung: Decimal | None
    neue_zinsen: Decimal
    auf_kosten: Decimal
    auf_zinsen: Decimal
    auf_hauptforderung: Decimal
    stand: Decimal


@dataclass(frozen=True)
class Aufrechnung:
    erklaert_am: date
    forderung: str
    betrag: Decimal


@dataclass
class Mieterabrechnung:
    stichtag: date
    titel: str
    eroeffnung_am: date
    zinsmethode: str
    titelposten: list[Titelposten]
    vollstreckung: list[Vollstreckungsposten]
    buchungen: list[Buchung]
    offen: Decimal
    ueberzahlung: Decimal
    zurueckgezahlt: Decimal
    aufrechnungen: list[Aufrechnung] = field(default_factory=list)

    @property
    def zu_erstatten(self) -> Decimal:
        """Noch nicht zurückgezahlte und nicht aufgerechnete Überzahlung."""
        return max(self.ueberzahlung - sum((a.betrag for a in self.aufrechnungen), NULL), NULL)


def titeltext(vorgang: Mahnvorgang) -> str:
    stufe = mahnakte._massgeblich(vorgang)
    text = f"{STUFENARTEN.get(stufe.art, 'Titel')} vom {stufe.datum:%d.%m.%Y}"
    if stufe.gericht:
        text += f", {stufe.gericht}"
    if stufe.aktenzeichen:
        text += f", Az. {stufe.aktenzeichen}"
    return text


def berechnen(db: Session, vorgang: Mahnvorgang, stichtag: date) -> Mieterabrechnung:
    """Berichtigte Rechnung: Das, was der Vermieter tatsächlich verlangt, mit den Titelbeträgen zum Vergleich."""
    from app.services.titelbuchung import aufrechnungen_lesen

    a = mahnakte.aufstellung(db, vorgang, stichtag)
    arten = {p.schluessel: p.art for p in a.posten}
    titelposten = [
        Titelposten(p.bezeichnung, p.art, p.eroeffnung_laut_titel, p.eroeffnung_berichtigt)
        for p in a.posten if p.vollstreckungskosten_id is None
        and (p.posten_id is not None or p.eroeffnung_laut_titel or p.eroeffnung_berichtigt)
    ]
    vollstreckung = []
    for m in vorgang.vollstreckungsmassnahmen:
        for k in m.kosten:
            wirksam = max(k.betrag - (k.erstattet_betrag or NULL), NULL)
            angesetzt = min(wirksam, k.berechtigt_betrag if k.berechtigt_betrag is not None else k.betrag)
            vollstreckung.append(Vollstreckungsposten(
                k.bezeichnung, k.entstanden_am, k.betrag, k.erstattet_betrag or NULL, k.erstattet_am, angesetzt))
    vollstreckung.sort(key=lambda p: (p.entstanden_am or date.min, p.bezeichnung))

    buchungen = []
    zurueckgezahlt = NULL
    for e in a.berichtigt.ereignisse:
        teile = {"kosten": NULL, "zinsen": NULL, "hauptforderung": NULL}
        for konto, betrag in e.anrechnung.items():
            art = arten.get(konto, "zinsen")
            teile["kosten" if art in ("kosten", "sonstiges") else art] += betrag
        neue_zinsen = sum(e.zinsen.values(), NULL)
        if e.rueckzahlung_id is not None:
            text, zahlung = "Rückzahlung an Sie", e.zahlung
            zurueckgezahlt += -e.zahlung
        elif e.zahlung_id is not None:
            text, zahlung = "Ihre Zahlung", e.zahlung
        elif e.bezeichnung:
            text, zahlung = e.bezeichnung, None
        else:
            text, zahlung = "Zinsen bis zu diesem Tag", None
        if zahlung is None and not neue_zinsen and not any(teile.values()) and not e.bezeichnung:
            continue
        buchungen.append(Buchung(e.datum, text, zahlung, neue_zinsen, teile["kosten"], teile["zinsen"],
                                 teile["hauptforderung"], e.gesamtsaldo))
    aufrechnungen = [Aufrechnung(x["erklaert_am"], x["forderung"], x["betrag"])
                     for z in vorgang.zahlungen for x in aufrechnungen_lesen(z)]
    return Mieterabrechnung(
        stichtag=stichtag, titel=titeltext(vorgang), eroeffnung_am=a.eroeffnung_am, zinsmethode=a.zinsmethode,
        titelposten=titelposten, vollstreckung=vollstreckung, buchungen=buchungen,
        offen=a.berichtigt.stand_gesamt, ueberzahlung=a.berichtigt.ueberzahlung, zurueckgezahlt=zurueckgezahlt,
        aufrechnungen=sorted(aufrechnungen, key=lambda x: x.erklaert_am),
    )


def schlusstext(d: Mieterabrechnung) -> str:
    """Vorschlag für den Abschluss des Schreibens; der Nutzer passt ihn vor dem Erstellen an."""
    tag = f"{d.stichtag:%d.%m.%Y}"
    if d.offen > 0:
        return f"Zum {tag} sind aus dem Titel noch {fmt_euro(d.offen)} offen. Bitte überweisen Sie diesen Betrag."
    teile = ["Die Forderung aus dem Titel ist vollständig beglichen."]
    if d.ueberzahlung > 0 or d.zurueckgezahlt > 0:
        teile.append(f"Insgesamt haben Sie {fmt_euro(d.ueberzahlung + d.zurueckgezahlt)} mehr gezahlt als geschuldet.")
    if d.zurueckgezahlt > 0:
        teile.append(f"Davon habe ich Ihnen bereits {fmt_euro(d.zurueckgezahlt)} erstattet.")
    for x in d.aufrechnungen:
        teile.append(f"Mit {fmt_euro(x.betrag)} habe ich am {x.erklaert_am:%d.%m.%Y} gegen {x.forderung} aufgerechnet.")
    if d.zu_erstatten > 0:
        teile.append(f"Den verbleibenden Betrag von {fmt_euro(d.zu_erstatten)} erstatte ich Ihnen.")
    return " ".join(teile)


def anschrift(vorgang: Mahnvorgang, stichtag: date) -> str:
    v = vorgang.mietvertrag
    e = v.einheit
    ort = e.immobilie.adresse if e and e.immobilie else ""
    ort = re.sub(r",\s*(?=\d{5}\b)", "\n", ort or "")
    return "\n".join(x for x in [namen_vertrag(v, stichtag), ort] if x)
