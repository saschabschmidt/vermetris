"""Mietaufstellung zum Stichtag (Rent Roll) für Finanzierungsgespräche.

Eine Zeile je Einheit wie in den Banktabellen 2 und 3: Ein mitvermieteter Stellplatz gehört zur
Zeile seiner Haupteinheit. Mieternamen werden standardmäßig durch „Mietpartei 1, 2, …“ ersetzt
(Datensparsamkeit); mit ``mieter_namen=True`` stehen die Namen der Vertragsparteien am Stichtag drin.

Rückstand: offene Beträge aller Forderungen, die vor dem Stichtag fällig waren (am Stichtag fällige
Beträge sind noch nicht überfällig). Es zählen nur Zahlungen mit Datum bis zum Stichtag, Erlasse
und Ablösungen nach ihrem Wirksamwerden. Rückstände früherer, beendeter Verträge derselben Einheit
zählen mit, auch bei Leerstand.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.geld import auf_cent
from app.models import Einheit, Forderung, Mietvertrag
from app.services import vertragsparteien
from app.services.banktabellen import _flaeche, _hauptvertrag, _name, _wohnen, positionen
from app.services.indexmiete import kaltmiete_aenderungen, kondition_am
from app.services.mietkonto import TITELFORDERUNGEN, summe_abgeloest, summe_erlassen

NULL = Decimal("0.00")
MIETART = {"standard": "fest", "index": "Indexmiete", "staffel": "Staffelmiete"}


@dataclass
class Ergebnis:
    stichtag: date
    mieter_namen: bool
    zeilen: list[dict] = field(default_factory=list)
    summe: dict = field(default_factory=dict)
    hinweise: list[str] = field(default_factory=list)


def offen_am(f: Forderung, tag: date) -> Decimal:
    """Offener Betrag einer Forderung am Stichtag (nur Zahlungen bis zum Stichtag)."""
    gezahlt = sum((auf_cent(z.betrag) for z in f.zuordnungen if z.zahlung is not None and z.zahlung.datum <= tag), NULL)
    return auf_cent(f.betrag) - gezahlt - summe_erlassen(f, tag) - summe_abgeloest(f, tag)


def rueckstand(v: Mietvertrag, tag: date) -> Decimal:
    return sum((max(NULL, offen_am(f, tag)) for f in v.forderungen if f.faellig_am < tag and f.typ not in TITELFORDERUNGEN), NULL)


def _rueckstand_frueher(db: Session, e: Einheit, tag: date, laufend: Mietvertrag | None) -> Decimal | None:
    """Rückstände früherer (beendeter) Verträge der Einheit; None, wenn es keinen gab."""
    vertraege = db.scalars(select(Mietvertrag).where(
        Mietvertrag.einheit_id == e.id, Mietvertrag.startdatum <= tag,
    ).order_by(Mietvertrag.startdatum)).all()
    frueher = [v for v in vertraege if laufend is None or v.id != laufend.id]
    if not frueher:
        return None
    return sum((rueckstand(v, tag) for v in frueher), NULL)


def _leer_seit(db: Session, e: Einheit, tag: date) -> date | None:
    ende = db.scalar(select(Mietvertrag.enddatum).where(
        Mietvertrag.einheit_id == e.id, Mietvertrag.enddatum.is_not(None), Mietvertrag.enddatum < tag,
    ).order_by(Mietvertrag.enddatum.desc()).limit(1))
    return ende + timedelta(days=1) if ende else None


def _euro(betrag: Decimal) -> str:
    return f"{betrag:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def _vertragsende(v: Mietvertrag) -> str | None:
    if v.kuendigung_zum:
        return f"gekündigt zum {v.kuendigung_zum:%d.%m.%Y}"
    if v.enddatum:
        return f"bis {v.enddatum:%d.%m.%Y}"
    return None


def berechnen(db: Session, tag: date, auswahl: list[int] | None = None, mieter_namen: bool = False) -> Ergebnis:
    _, einzeln, _ = positionen(db, tag, auswahl, [])
    ergebnis = Ergebnis(stichtag=tag, mieter_namen=mieter_namen)
    nummer = 0
    flaeche_gesamt = flaeche_leer = kalt_summe = nk_summe = stellplatz_summe = rueck_summe = NULL
    vermietet = leer = 0
    for p in einzeln:
        e = p.einheiten[0]
        flaeche = _flaeche(p.einheiten)
        vertrag = _hauptvertrag(db, e, tag)
        besonderheiten = [x.besonderheit for x in p.einheiten if x.besonderheit]
        mit = [_name(x) for x in p.einheiten[1:]]
        if mit:
            besonderheiten.append("mitvermietet: " + ", ".join(mit))
        zeile = dict(
            kuerzel=(p.kuerzel or "").strip() or _name(e), einheit_id=e.id, objekt=e.immobilie.name, typ=e.typ,
            wohnflaeche=flaeche, mietpartei=None, mietbeginn=None, vertragsende=None, mietart=None,
            kaltmiete=None, kaltmiete_je_qm=None, nk_vorauszahlung=None, stellplatz=None,
            letzte_mietaenderung=None, rueckstand=None, leerstand=vertrag is None, besonderheit=None,
        )
        if flaeche:
            flaeche_gesamt += flaeche
        if vertrag is None:
            if _wohnen(e):
                leer += 1
                if flaeche:
                    flaeche_leer += flaeche
                seit = _leer_seit(db, e, tag)
                besonderheiten.insert(0, f"Leerstand seit {seit:%d.%m.%Y}" if seit else "Leerstand")
            else:
                besonderheiten.insert(0, "ohne Vertrag")
            alt = _rueckstand_frueher(db, e, tag, None)
            if alt is not None:
                zeile["rueckstand"] = alt
                rueck_summe += alt
                if alt > 0:
                    besonderheiten.append("Rückstand aus beendetem Vertrag")
        else:
            vermietet += 1
            nummer += 1
            if mieter_namen:
                zeile["mietpartei"] = vertragsparteien.namen_vertrag(vertrag, tag) or f"Mietpartei {nummer}"
            else:
                zeile["mietpartei"] = f"Mietpartei {nummer}"
            zeile["mietbeginn"] = vertrag.startdatum
            zeile["vertragsende"] = _vertragsende(vertrag)
            zeile["mietart"] = MIETART.get(vertrag.mietart or "standard", vertrag.mietart)
            k = kondition_am(db, vertrag, tag)
            if k is None:
                besonderheiten.insert(0, "Kondition fehlt")
            else:
                kalt = auf_cent(k.kaltmiete) if k.kaltmiete is not None else None
                zeile["kaltmiete"] = kalt
                if vertrag.nebenkosten_art == "inklusiv":
                    besonderheiten.insert(0, "Inklusivmiete (Nebenkosten enthalten)")
                else:
                    zeile["nk_vorauszahlung"] = auf_cent(k.nk_vorauszahlung) if k.nk_vorauszahlung is not None else None
                zeile["stellplatz"] = auf_cent(k.stellplatzmiete) if k.stellplatzmiete is not None else None
                if kalt is not None and flaeche:
                    zeile["kaltmiete_je_qm"] = (kalt / flaeche).quantize(Decimal("0.01"))
                kalt_summe += kalt or NULL
                nk_summe += zeile["nk_vorauszahlung"] or NULL
                stellplatz_summe += zeile["stellplatz"] or NULL
            aenderungen = [d for d, _ in kaltmiete_aenderungen(db, vertrag)[1:] if d <= tag]
            zeile["letzte_mietaenderung"] = max(aenderungen) if aenderungen else None
            r = rueckstand(vertrag, tag)
            alt = _rueckstand_frueher(db, e, tag, vertrag)
            if alt:
                r += alt
                besonderheiten.append(f"davon {_euro(alt)} aus beendetem Vertrag")
            zeile["rueckstand"] = r
            rueck_summe += r
            if vertrag.konto_ab and vertrag.konto_ab > vertrag.startdatum and not vertrag.anfangssaldo:
                ergebnis.hinweise.append(
                    f"{zeile['kuerzel']}: Das Mietkonto beginnt am {vertrag.konto_ab:%d.%m.%Y}; "
                    "ohne Anfangssaldo umfasst der Rückstand nur Forderungen ab diesem Tag.")
        zeile["besonderheit"] = "; ".join(besonderheiten) or None
        ergebnis.zeilen.append(zeile)
    ergebnis.summe = dict(
        einheiten=len(einzeln), vermietet=vermietet, leerstand=leer, wohnflaeche=flaeche_gesamt or None,
        kaltmiete=kalt_summe, jahresnettokaltmiete=(kalt_summe + stellplatz_summe) * 12, nk_vorauszahlung=nk_summe, stellplatz=stellplatz_summe,
        rueckstand=rueck_summe,
        leerstandsquote=(flaeche_leer / flaeche_gesamt).quantize(Decimal("0.0001")) if flaeche_gesamt else None,
    )
    return ergebnis
