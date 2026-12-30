"""Restschuld, Zinsbindungen und Kapitaldienstdeckung für ein Objekt, eine Einheit oder einen Erwerb.

Gleiche Berechnung wie die Finanzierungsanalyse des Bestands, aber jedes Darlehen zählt nur
mit dem Teil, der auf die Auswahl entfällt. Aufgeteilt wird wie bei den Rendite-Kennzahlen:
Darlehen für mehrere Einheiten nach Kaufpreisanteil (ersatzweise Fläche oder gleiche Teile),
gemeinsame Kosten des Hauses nach Wohnfläche. Fehlt sie, bleibt die Kapitaldienstdeckung leer.
"""
from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from decimal import Decimal

from sqlalchemy import or_
from sqlalchemy.orm import Session, selectinload

from app import zeitbasis
from app.geld import auf_cent
from app.models import Ausgabe, Darlehen, Einheit, Erwerb, Forderung, Immobilie, Mietvertrag, Zahlung, ZahlungZuordnung
from app.services import analytics, finanzierung as fin, finanzierungsanalyse as fa
from app.services.kennzahlen import anteil_der_auswahl


def _prozent(anteil: Decimal) -> str:
    return f"{anteil * 100:.1f}".replace(".", ",").removesuffix(",0") + " %"


def bestand_der_objekte(db: Session, objekte: Iterable[int]) -> dict[int, list[Einheit]]:
    bestand: dict[int, list[Einheit]] = {i: [] for i in objekte}
    for e in db.query(Einheit).filter(Einheit.immobilie_id.in_(list(bestand))).order_by(Einheit.id):
        bestand[e.immobilie_id].append(e)
    return bestand


def darlehen_der_einheiten(db: Session, einheiten: list[Einheit], bestand: dict[int, list[Einheit]],
                           erwerb: Erwerb | None = None) -> dict[int, tuple[Darlehen, Decimal, str | None]]:
    """Darlehen der Einheiten mit Anteil und Grundlage der Aufteilung."""
    gewaehlt = {e.id for e in einheiten}
    bedingung = fin.am_objekt(bestand)
    if erwerb is not None:
        bedingung = or_(bedingung, Darlehen.erwerb_id == erwerb.id)
    ergebnis: dict[int, tuple[Darlehen, Decimal, str | None]] = {}
    for d in db.query(Darlehen).options(selectinload(Darlehen.einheiten)).filter(bedingung).order_by(Darlehen.id):
        if erwerb is not None and not erwerb.einheiten and d.erwerb_id == erwerb.id and not d.einheiten:
            ergebnis[d.id] = (d, Decimal(1), None)  # Erwerb noch ohne Einheiten
            continue
        gruppe = fin.darlehen_einheiten(db, d, bestand.get(d.immobilie_id))
        teile = [fin.gewicht(e, gruppe) for e in gruppe if e.id in gewaehlt]
        if anteil := sum((a for a, _ in teile), Decimal(0)):
            ganz = len(teile) == len(gruppe)
            ergebnis[d.id] = (d, Decimal(1) if ganz else anteil, None if ganz else teile[0][1])
    return ergebnis


def _ertrag_der_einheiten(db: Session, einheiten: list[Einheit], bestand: dict[int, list[Einheit]], heute: date) -> fa.Ertrag:
    gewaehlt = {e.id for e in einheiten}
    ids = list(gewaehlt)
    ertrag = fa.Ertrag()

    def einheit_von(f: Forderung) -> int:
        return f.einheit_id if f.einheit_id is not None else f.mietvertrag.einheit_id

    # Mietzahlungen folgen der Einheit ihrer Forderung (Wohnung und Stellplatz in einem Vertrag, Sammelzahlungen);
    # was keiner Forderung zugeordnet ist, zählt bei der Einheit der Zahlung.
    vertraege = db.query(Mietvertrag.id).filter(Mietvertrag.einheit_id.in_(ids))
    zahlungen = analytics.zahlungsfluss_einnahmen(db, date(1, 1, 1), heute).filter(or_(
        Einheit.id.in_(ids),
        Zahlung.zuordnungen.any(ZahlungZuordnung.forderung.has(or_(Forderung.einheit_id.in_(ids), Forderung.mietvertrag_id.in_(vertraege)))),
    )).options(selectinload(Zahlung.zuordnungen).joinedload(ZahlungZuordnung.forderung).joinedload(Forderung.mietvertrag))
    for z, einheit_id in zahlungen:
        jahr, rest = z.datum.year, z.betrag
        for zu in z.zuordnungen:
            rest -= zu.betrag
            if einheit_von(zu.forderung) not in gewaehlt:
                continue
            ertrag.jahre.add(jahr)
            ertrag.einnahmen[jahr] += zu.betrag
            if z.art == "miete" and zu.forderung.typ in fa.KALTMIETE:
                ertrag.kalt[jahr] += zu.betrag
        if einheit_id in gewaehlt and rest:
            ertrag.jahre.add(jahr)
            ertrag.einnahmen[jahr] += rest
            if z.art == "miete":
                ertrag.miete_offen[jahr] += rest

    # Kosten des ganzen Hauses zählen erst ab dem Erwerb der gewählten Einheiten.
    erworben_ab = {i: min((e.erwerb.datum if e.erwerb else date.min for e in einheiten if e.immobilie_id == i), default=date.min) for i in bestand}
    for a, p in analytics.zahlungsfluss_ausgaben(db).filter(Ausgabe.immobilie_id.in_(list(bestand)), Ausgabe.bezahlt_am <= heute):
        haus = bestand[a.immobilie_id]
        betroffen: tuple[int, ...] | None = None
        if a.einheit_id is not None:
            betroffen = (a.einheit_id,)
        elif a.erwerb_id is not None:
            betroffen = tuple(e.id for e in haus if e.erwerb_id == a.erwerb_id) or None
        if betroffen is None and a.bezahlt_am < erworben_ab[a.immobilie_id]:
            continue
        anteil, _ = anteil_der_auswahl(betroffen, gewaehlt, haus)
        if anteil is None:
            ertrag.jahre.add(a.bezahlt_am.year)
            ertrag.kosten_unbekannt.add(a.bezahlt_am.year)
        elif anteil:
            ertrag.ausgabe(a, p, anteil)
    return ertrag


def _ergebnis(db: Session, auswahl: dict[int, tuple[Darlehen, Decimal, str | None]], ertrag: fa.Ertrag, heute: date) -> dict:
    darlehen = [d for d, _, _ in auswahl.values()]
    namen = fa.bezeichnungen(db, darlehen)
    zeilen, indizes = [], {}

    def anteilig(d: Darlehen, betrag: Decimal) -> Decimal:
        anteil = auswahl[d.id][1]
        return betrag if anteil == 1 else auf_cent(betrag * anteil)

    for d, anteil, grundlage in auswahl.values():
        zeile, indizes[d.id] = fa.darlehen_verlauf(d, heute)
        if anteil != 1:
            for wert in (zeile, *zeile["punkte"]):
                if wert["restschuld"] is not None:
                    wert["restschuld"] = anteilig(d, wert["restschuld"])
            if zeile["restschuld_bindungsende"] is not None:
                zeile["restschuld_bindungsende"] = anteilig(d, zeile["restschuld_bindungsende"])
        zeile |= dict(bezeichnung=namen[d.id], immobilie_ids=list(fin.objekt_anteile(d)), anteil=anteil,
                      anteil_text=f"{_prozent(anteil)} des Darlehens" + (f", nach {grundlage}" if grundlage else "") if anteil != 1 else None)
        zeilen.append(zeile)
    zeilen.sort(key=lambda z: (z["end_zinsbindung"] is None, z["end_zinsbindung"] or date.max, z["darlehen_id"]))
    return dict(stichtag=heute, darlehen=zeilen, dscr=fa.dscr_je_jahr(db, darlehen, indizes, heute, ertrag, anteilig))


def je_objekt(db: Session, immobilie: Immobilie, *, heute: date | None = None) -> dict:
    heute = heute or zeitbasis.heute()
    auswahl: dict[int, tuple[Darlehen, Decimal, str | None]] = {}
    for d in db.query(Darlehen).filter(fin.am_objekt([immobilie.id])).order_by(Darlehen.id):
        if anteil := fin.objekt_anteile(d).get(immobilie.id):
            grundlage = next((g for g in (fin.gewicht(e, list(d.einheiten))[1] for e in d.einheiten) if g), None)
            auswahl[d.id] = (d, anteil, grundlage if anteil != 1 else None)
    return _ergebnis(db, auswahl, fa.ertrag_im_bestand(db, heute, immobilie.id), heute)


def je_auswahl(db: Session, einheiten: list[Einheit], erwerb: Erwerb | None = None, *, heute: date | None = None) -> dict:
    """Für eine Einheit oder für alle Einheiten eines Erwerbs, auch aus mehreren Objekten."""
    heute = heute or zeitbasis.heute()
    bestand = bestand_der_objekte(db, {e.immobilie_id for e in einheiten})
    return _ergebnis(db, darlehen_der_einheiten(db, einheiten, bestand, erwerb), _ertrag_der_einheiten(db, einheiten, bestand, heute), heute)
