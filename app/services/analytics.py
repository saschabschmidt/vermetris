"""Analysen: Miet-Soll, erfüllte Forderungen und Zufluss je Monat; offene Forderungen nach Alter.

Zwei Sichtweisen werden nie still gemischt:
- **Leistungsmonat:** Soll = Forderungen des Monats (Kalt, NK-Vorauszahlung, Stellplatz); „erfüllt“ = Zahlungen,
  die diesen Forderungen zugeordnet sind – auch wenn sie später eingingen.
- **Eingangsmonat:** Zufluss = erfasste Mietzahlungen nach Zahlungsdatum (ohne Kaution und ohne Anfangsguthaben).
  Erfasst heißt nicht bankabgeglichen.
Lesend; die Sollstellung (Forderungen anlegen) bleibt beim Aufrufer (POST /miete/sollstellungen).
"""
from __future__ import annotations

from calendar import monthrange
from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Literal, Optional

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app import zeitbasis
from app.services.ausgabe_zahlungen import IST_GRUNDSTEUERRATE, mit_bankanteilen
from app.models import Ausgabe, AusgabePosition, Darlehen, Einheit, Forderung, Forderungserlass, Mietvertrag, Zahlung, ZahlungZuordnung
from app.models_betriebskosten import BetriebskostenAbloesung, BetriebskostenAbrechnung, BetriebskostenAusgleich
from app.services import mietrueckzahlungen
from app.services.betriebskosten import KASSENARTEN, NACHFORDERUNG
from app.services.finanzierung import am_objekt, objekt_betrag
from app.services.kategorien import AUSGABENGRUPPEN, GRUNDKATEGORIEN, ausgabengruppe
from app.services.mietkonto import TITELFORDERUNGEN, fmt_euro, mietzufluss

NULL = Decimal("0")
ALTERSKLASSEN = (("0–30 Tage", 0, 30), ("31–60 Tage", 31, 60), ("61–90 Tage", 61, 90), ("über 90 Tage", 91, None))
DEFINITION = "analytics-v1"


def _monate(bis: date, anzahl: int) -> list[date]:
    j, m = bis.year, bis.month
    ergebnis = []
    for _ in range(anzahl):
        ergebnis.append(date(j, m, 1))
        m -= 1
        if m == 0:
            j, m = j - 1, 12
    return list(reversed(ergebnis))


def _forderungen(db: Session, immobilie_id: Optional[int]):
    q = db.query(Forderung).filter(Forderung.typ.not_in(TITELFORDERUNGEN))
    if immobilie_id is not None:
        q = q.join(Einheit, Einheit.id == Forderung.einheit_id).filter(Einheit.immobilie_id == immobilie_id)
    return q


def miete_monate(db: Session, bis: date, anzahl: int = 12, immobilie_id: Optional[int] = None) -> dict:
    monate = _monate(bis, anzahl)
    von, ende = monate[0], monate[-1]
    soll: dict[date, Decimal] = defaultdict(lambda: NULL)
    erfuellt: dict[date, Decimal] = defaultdict(lambda: NULL)
    erlassen: dict[date, Decimal] = defaultdict(lambda: NULL)
    zufluss: dict[date, Decimal] = defaultdict(lambda: NULL)

    for monat, betrag in (_forderungen(db, immobilie_id).filter(Forderung.monat >= von, Forderung.monat <= ende, Forderung.typ != NACHFORDERUNG)
                          .with_entities(Forderung.monat, func.sum(Forderung.betrag)).group_by(Forderung.monat)):
        soll[monat] = Decimal(betrag or 0)
    for monat, betrag in (_forderungen(db, immobilie_id).filter(Forderung.monat >= von, Forderung.monat <= ende, Forderung.typ != NACHFORDERUNG)
                          .join(ZahlungZuordnung, ZahlungZuordnung.forderung_id == Forderung.id)
                          .with_entities(Forderung.monat, func.sum(ZahlungZuordnung.betrag)).group_by(Forderung.monat)):
        erfuellt[monat] = Decimal(betrag or 0)
    for monat, betrag in (_forderungen(db, immobilie_id).filter(Forderung.monat >= von, Forderung.monat <= ende, Forderung.typ != NACHFORDERUNG)
                          .join(Forderungserlass, Forderungserlass.forderung_id == Forderung.id)
                          .filter(Forderungserlass.wirksam_am <= zeitbasis.heute())
                          .with_entities(Forderung.monat, func.sum(Forderungserlass.betrag)).group_by(Forderung.monat)):
        erlassen[monat] = Decimal(betrag or 0)

    abloesungen = (_forderungen(db, immobilie_id).filter(Forderung.monat.between(von, ende))
                   .join(BetriebskostenAbloesung, BetriebskostenAbloesung.forderung_id == Forderung.id)
                   .filter(BetriebskostenAbloesung.wirksam_am <= zeitbasis.heute(),
                           or_(BetriebskostenAbloesung.aufgehoben_am.is_(None),
                               BetriebskostenAbloesung.aufgehoben_am > zeitbasis.heute()))
                   .with_entities(Forderung.monat, func.sum(BetriebskostenAbloesung.betrag)).group_by(Forderung.monat))
    for monat, betrag in abloesungen:
        erlassen[monat] += Decimal(betrag or 0)

    zq = db.query(Zahlung).options(selectinload(Zahlung.zuordnungen).joinedload(ZahlungZuordnung.forderung)).filter(
        Zahlung.art == "miete", Zahlung.datum >= von,
                                                       Zahlung.datum < (date(ende.year + (ende.month == 12), ende.month % 12 + 1, 1)))
    if immobilie_id is not None:
        zq = (zq.join(Mietvertrag, Mietvertrag.id == Zahlung.mietvertrag_id)
              .join(Einheit, Einheit.id == Mietvertrag.einheit_id).filter(Einheit.immobilie_id == immobilie_id))
    for z in zq:
        zufluss[z.datum.replace(day=1)] += mietzufluss(z)
    for r in mietrueckzahlungen.im_zeitraum(db, von, ende.replace(day=monthrange(ende.year, ende.month)[1]), immobilie_id):
        zufluss[r.datum.replace(day=1)] -= r.betrag

    punkte = [{"monat": m, "soll": float(soll[m]), "erfuellt": float(erfuellt[m]), "zufluss": float(zufluss[m]),
               "offen": float(max(soll[m] - erfuellt[m] - erlassen[m], NULL))} for m in monate]
    hinweise = ["Zufluss = erfasste Mietzahlungen nach Zahlungsdatum; nicht zwingend mit dem Bankkonto abgeglichen.",
                "Soll und „erfüllt“ beziehen sich auf den Leistungsmonat (Nachzahlungen zählen für den Monat, für den sie bestimmt sind)."]
    if any(erlassen.values()):
        hinweise.append("Offen zeigt den aktuellen Rest je Leistungsmonat, einschließlich späterer Nachzahlungen und wirksamer Erlasse.")
    if all(p["soll"] == 0 for p in punkte):
        hinweise.append("Im Zeitraum gibt es noch keine Forderungen (Mietverträge mit Konditionen anlegen).")
    return {"definition_version": DEFINITION, "einheit": "EUR", "von": von, "bis": ende, "punkte": punkte, "hinweise": hinweise}


def forderungen_alter(db: Session, stichtag: date, immobilie_id: Optional[int] = None) -> dict:
    """Offene Beträge fälliger Forderungen am Stichtag nach Tagen seit Fälligkeit."""
    zugeordnet = (db.query(ZahlungZuordnung.forderung_id, func.sum(ZahlungZuordnung.betrag).label("summe"))
                  .join(Zahlung, Zahlung.id == ZahlungZuordnung.zahlung_id)
                  .filter(Zahlung.datum <= stichtag)
                  .group_by(ZahlungZuordnung.forderung_id).subquery())
    erlassen = (db.query(Forderungserlass.forderung_id, func.sum(Forderungserlass.betrag).label("summe"))
                .filter(Forderungserlass.wirksam_am <= stichtag).group_by(Forderungserlass.forderung_id).subquery())
    abloesungen = (db.query(BetriebskostenAbloesung.forderung_id, func.sum(BetriebskostenAbloesung.betrag).label("summe"))
                   .filter(BetriebskostenAbloesung.wirksam_am <= stichtag,
                           or_(BetriebskostenAbloesung.aufgehoben_am.is_(None),
                               BetriebskostenAbloesung.aufgehoben_am > stichtag))
                   .group_by(BetriebskostenAbloesung.forderung_id).subquery())
    q = (_forderungen(db, immobilie_id).filter(Forderung.faellig_am <= stichtag)
         .outerjoin(zugeordnet, zugeordnet.c.forderung_id == Forderung.id)
         .outerjoin(erlassen, erlassen.c.forderung_id == Forderung.id)
         .outerjoin(abloesungen, abloesungen.c.forderung_id == Forderung.id)
         .with_entities(Forderung.mietvertrag_id, Forderung.faellig_am, Forderung.betrag, zugeordnet.c.summe,
                        erlassen.c.summe, abloesungen.c.summe))
    klassen = {name: {"betrag": NULL, "anzahl": 0} for name, _, _ in ALTERSKLASSEN}
    vertraege: dict[int, Decimal] = defaultdict(lambda: NULL)
    for vid, faellig, betrag, summe, erlass, abgeloest in q:
        offen = Decimal(betrag) - Decimal(summe or 0) - Decimal(erlass or 0) - Decimal(abgeloest or 0)
        if offen <= 0:
            continue
        tage = (stichtag - faellig).days
        for name, ab, bis in ALTERSKLASSEN:
            if tage >= ab and (bis is None or tage <= bis):
                klassen[name]["betrag"] += offen
                klassen[name]["anzahl"] += 1
                break
        vertraege[vid] += offen
    return {"definition_version": DEFINITION, "einheit": "EUR", "stichtag": stichtag,
            "klassen": [{"klasse": name, "betrag": float(klassen[name]["betrag"]), "anzahl": klassen[name]["anzahl"]} for name, _, _ in ALTERSKLASSEN],
            "summe": float(sum((k["betrag"] for k in klassen.values()), NULL)),
            "vertraege": sorted(({"mietvertrag_id": k, "offen": float(v)} for k, v in vertraege.items()), key=lambda x: -x["offen"]),
            "hinweise": ["Offen = Forderungsbetrag abzüglich zugeordneter Zahlungen, wirksamer Erlasse und Ablösungen. Alter nach Fälligkeit."]}


# ausschließlich erfasste Zahlungsflüsse, keine Sollstellung oder Steuerrechnung.
def anzahl_monate(von: date, bis: date) -> int:
    """Inklusive beider Monatsgrenzen; API und Service verwenden dieselbe Prüfung."""
    if von.day != 1 or bis.day != 1:
        raise ValueError("Von und bis müssen jeweils der erste Tag eines Monats sein.")
    if von > bis:
        raise ValueError("Der Beginn liegt nach dem Ende des Zeitraums.")
    anzahl = (bis.year - von.year) * 12 + bis.month - von.month + 1
    if anzahl > 240:
        raise ValueError("Der Zeitraum darf höchstens 240 Monate umfassen.")
    return anzahl


def einnahmen_ausgaben(db: Session, von: date, bis: date, immobilie_id: Optional[int] = None,
                     raster: Literal["monat", "jahr"] = "monat") -> dict:
    """Zahlungsfluss nach Zahlungsdatum; auch im Jahresraster nur gewählte Monate."""
    monate = _monate(bis, anzahl_monate(von, bis))
    if raster not in ("monat", "jahr"):
        raise ValueError("Unbekanntes Raster.")
    ende = bis.replace(day=monthrange(bis.year, bis.month)[1])

    def periode(d: date) -> str:
        return f"{d.year:04d}-{d.month:02d}" if raster == "monat" else f"{d.year:04d}"

    kategorien = {k.schluessel: k.name for k in GRUNDKATEGORIEN}
    punkte = {periode(m): {"periode": periode(m), "miete": NULL, "sonstige_einnahmen": NULL,
                          "ausgaben_gesamt": NULL, "ausgaben_je_kategorie": defaultdict(lambda: NULL),
                          "ausgaben_je_gruppe": {g: NULL for g, _ in AUSGABENGRUPPEN},
                          "tilgung": NULL, "miete_je_vertrag": defaultdict(lambda: NULL),
                          "saldo": NULL} for m in monate}

    zahlungen = zahlungsfluss_einnahmen(db, von, ende, immobilie_id).options(
        selectinload(Zahlung.zuordnungen).joinedload(ZahlungZuordnung.forderung))
    vertrag_ids: set[int] = set()
    for z, _ in zahlungen:
        punkt = punkte[periode(z.datum)]
        if z.art == "miete":
            miete = mietzufluss(z)
            punkt["miete"] += miete
            punkt["sonstige_einnahmen"] += z.betrag - miete
            punkt["miete_je_vertrag"][z.mietvertrag_id] += miete
            vertrag_ids.add(z.mietvertrag_id)
        else:
            punkt["sonstige_einnahmen"] += z.betrag

    for r in mietrueckzahlungen.im_zeitraum(db, von, ende, immobilie_id):
        punkt = punkte[periode(r.datum)]
        punkt["miete"] -= r.betrag
        punkt["miete_je_vertrag"][r.mietvertrag_id] -= r.betrag
        vertrag_ids.add(r.mietvertrag_id)

    ausgaben = zahlungsfluss_ausgaben(db, immobilie_id)
    positionen = ausgaben.filter(~IST_GRUNDSTEUERRATE).with_entities(
        Ausgabe.bezahlt_am, AusgabePosition.kategorie, AusgabePosition.betrag,
    )
    offen = sum((betrag for _, _, betrag in positionen.filter(
        Ausgabe.bezahlt_am.is_(None), Ausgabe.datum.between(von, ende),
    )), NULL)

    def erfassen(bezahlt_am, kategorie, betrag):
        # Auch ältere, unbekannte Kategorien bleiben in der Summe.
        if kategorie not in kategorien:
            kategorien[kategorie] = f"Unbekannte Kategorie ({kategorie})"
        punkt = punkte[periode(bezahlt_am)]
        punkt["ausgaben_je_kategorie"][kategorie] += betrag
        punkt["ausgaben_je_gruppe"][ausgabengruppe(kategorie)] += betrag
        punkt["ausgaben_gesamt"] += betrag

    for bezahlt_am, kategorie, betrag in positionen.filter(Ausgabe.bezahlt_am.between(von, ende)):
        erfassen(bezahlt_am, kategorie, betrag)
    for a, _, ist, salden in mit_bankanteilen(db, ausgaben.filter(IST_GRUNDSTEUERRATE), ende):
        for p, tag, betrag in ist:
            if tag >= von:
                erfassen(tag, p.kategorie, betrag)
        if von <= a.vorlage_termin <= ende:
            offen += sum(salden.values(), NULL)
    # Tilgung (Punkt 9): nur zur Ergänzung, nicht in Ausgaben und Saldo. Quellen: aufgeteilte
    # Ist-Raten (DarlehensZahlung.tilgung) und Sondertilgungen, jeweils nach Zahlungsdatum.
    from app.models_extensions import DarlehensZahlung, Sondertilgung

    darlehen_q = db.query(Darlehen)
    if immobilie_id is not None:
        darlehen_q = darlehen_q.filter(am_objekt([immobilie_id]))
    darlehen = {d.id: d for d in darlehen_q}
    ohne_aufteilung = NULL
    if darlehen:
        for d_id, datum, betrag, tilgung in db.query(DarlehensZahlung.darlehen_id, DarlehensZahlung.datum, DarlehensZahlung.betrag, DarlehensZahlung.tilgung).filter(
                DarlehensZahlung.darlehen_id.in_(darlehen), DarlehensZahlung.datum.between(von, ende)):
            if tilgung is None:
                ohne_aufteilung += objekt_betrag(darlehen[d_id], Decimal(betrag), immobilie_id)
            else:
                punkte[periode(datum)]["tilgung"] += objekt_betrag(darlehen[d_id], Decimal(tilgung), immobilie_id)
        for d_id, datum, betrag in db.query(Sondertilgung.darlehen_id, Sondertilgung.datum, Sondertilgung.betrag).filter(
                Sondertilgung.darlehen_id.in_(darlehen), Sondertilgung.datum.between(von, ende)):
            punkte[periode(datum)]["tilgung"] += objekt_betrag(darlehen[d_id], Decimal(betrag), immobilie_id)

    hinweise = [
        "Zahlungsfluss, kein steuerliches Ergebnis: erfasste Zahlungen nach Zahlungsdatum, nicht zwingend bankabgeglichen.",
        "Kautionen und Anfangsguthaben sind nicht enthalten.",
        "Schuldzinsen zählen nur als bezahlte Ausgabe; Tilgungen und Darlehenszahlungen werden nicht hinzugerechnet.",
        f"Unbezahlte Ausgaben mit Belegdatum im Zeitraum: {fmt_euro(offen)} (nicht eingerechnet).",
    ]
    if any(p["tilgung"] for p in punkte.values()):
        hinweise.append("Tilgung (aufgeteilte Ist-Raten und Sondertilgungen) wird nur ergänzend gezeigt und ist nicht im Saldo enthalten.")
    if ohne_aufteilung:
        hinweise.append(f"Darlehensraten ohne Zins-/Tilgungsaufteilung im Zeitraum: {fmt_euro(ohne_aufteilung)} (Tilgung darin unbekannt, nicht gezeigt).")
    for p in punkte.values():
        p["ausgaben_je_kategorie"] = {k: p["ausgaben_je_kategorie"][k] for k in kategorien}
        p["miete_je_vertrag"] = {str(v): b for v, b in p["miete_je_vertrag"].items()}
        p["saldo"] = p["miete"] + p["sonstige_einnahmen"] - p["ausgaben_gesamt"]
    from app.services.vertragsparteien import namen_vertrag

    vertraege = []
    for v in db.query(Mietvertrag).filter(Mietvertrag.id.in_(vertrag_ids)).order_by(Mietvertrag.id) if vertrag_ids else []:
        e = v.einheit
        ort = " ".join(filter(None, [e.immobilie.name if e and e.immobilie else None,
                                     (e.bezeichnung or e.typ) if e else None]))
        name = namen_vertrag(v, ende) or f"Vertrag {v.id}"
        vertraege.append({"id": v.id, "name": f"{name} · {ort}" if ort else name})
    return {"definition_version": "einnahmen-ausgaben-v2", "einheit": "EUR", "von": von, "bis": bis,
            "raster": raster, "kategorien": [{"schluessel": k, "name": name} for k, name in kategorien.items()],
            "gruppen": [{"schluessel": g, "name": n} for g, n in AUSGABENGRUPPEN],
            "vertraege": vertraege, "punkte": list(punkte.values()), "hinweise": hinweise}


def zahlungsfluss_einnahmen(db: Session, von: date, bis: date, immobilie_id: Optional[int] = None):
    """Gemeinsame Quelle für Zahlungsfluss und Cashflow: erfasste Miet- und sonstige Zahlungen, nach Zahlungsdatum."""
    abrechnung_einheit = (select(BetriebskostenAbrechnung.einheit_id)
                          .join(BetriebskostenAusgleich, BetriebskostenAusgleich.abrechnung_id == BetriebskostenAbrechnung.id)
                          .where(BetriebskostenAusgleich.zahlung_id == Zahlung.id,
                                 BetriebskostenAusgleich.storniert_am.is_(None), Zahlung.art.in_(KASSENARTEN))
                          .limit(1).correlate(Zahlung).scalar_subquery())
    einheit = func.coalesce(abrechnung_einheit, Mietvertrag.einheit_id)
    q = (db.query(Zahlung, einheit)
         .join(Mietvertrag, Mietvertrag.id == Zahlung.mietvertrag_id)
         .join(Einheit, Einheit.id == einheit)
         .filter(Zahlung.art.in_(("miete", "sonstiges", *KASSENARTEN)), Zahlung.datum >= von, Zahlung.datum <= bis))
    return q.filter(Einheit.immobilie_id == immobilie_id) if immobilie_id is not None else q


def zahlungsfluss_ausgaben(db: Session, immobilie_id: Optional[int] = None):
    """Gemeinsame Quelle für Zahlungsfluss und Cashflow: Ausgabepositionen, Zahlungs-/Belegdatum beim Aufrufer."""
    from app.models_extensions import DarlehensBelastung

    q = db.query(Ausgabe, AusgabePosition).join(AusgabePosition, AusgabePosition.ausgabe_id == Ausgabe.id)
    # Belastungen am Darlehenskonto erhöhen die Restschuld, fließen aber nicht vom Konto ab.
    q = q.filter(~select(DarlehensBelastung.id).where(DarlehensBelastung.ausgabe_id == Ausgabe.id).exists())
    return q.filter(Ausgabe.immobilie_id == immobilie_id) if immobilie_id is not None else q
