"""Wirtschaftliche Eigentümerabrechnung nach Leistungszeitraum.

- Mieten gehören dem Eigentümer des Leistungsmonats: Jede zugeordnete Zahlung wird
  über die Tage ihrer Forderung auf die Eigentümer der Einheit verteilt (taggenau).
  Steht im Notarvertrag ein späterer Beginn („Mieten ab“ am Erwerb), zählen die Tage
  davor für die neuen Eigentümer nicht.
- Kosten mit Einheitsbezug gehen an die Eigentümer dieser Einheit, Kosten ohne
  Einheitsbezug an die Eigentümer des Objekts nach Miteigentumsanteilen (MEA) im
  Leistungszeitraum; „Lasten ab“ am Erwerb gilt wie „Mieten ab“.
- Was niemandem zuzuordnen ist (vor dem Erwerb, fehlende Anteile, fehlende MEA),
  wird nicht verteilt, sondern als „nicht verteilt“ ausgewiesen.

Das ist eine wirtschaftliche Abrechnung nach Leistungszeitraum, keine Zahlungs-
(Zufluss-)Rechnung und keine steuerliche Zurechnung (die steht in der steuerlichen Zuordnung je Beteiligtem).
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from typing import Optional

from sqlalchemy.orm import Session

from app.geld import auf_cent
from app.models import Ausgabe, Einheit, Erwerb, Forderung, Grundsteuerbescheid, Immobilie, Mietvertrag, Zahlung, ZahlungZuordnung
from app.models_betriebskosten import BetriebskostenAbrechnung, BetriebskostenAusgleich
from app.models_extensions import EigentumsAnteil, Eigentuemer
from app.services.ausgabe_zahlungen import IST_GRUNDSTEUERRATE
from app.services.eigentum import mea_gewichte
from app.services.mietkonto import TITELFORDERUNGEN, NK_NACHFORDERUNG

NULL = Decimal("0.00")


def _tage(von: date, bis: date):
    d = von
    while d <= bis:
        yield d
        d += timedelta(days=1)


class Anteile:
    """Eigentumsanteile mit Beginn für Mieten bzw. Lasten laut Erwerb."""

    def __init__(self, db: Session):
        self.je_einheit: dict[int, list[tuple[EigentumsAnteil, date, date]]] = defaultdict(list)
        erwerbe = {e.id: e for e in db.query(Erwerb).all()}
        for a in db.query(EigentumsAnteil).all():
            erwerb = erwerbe.get(a.erwerb_id) if a.erwerb_id else None
            mieten_ab = max(a.gueltig_ab, erwerb.mieten_ab) if erwerb and erwerb.mieten_ab else a.gueltig_ab
            lasten_ab = max(a.gueltig_ab, erwerb.lasten_ab) if erwerb and erwerb.lasten_ab else a.gueltig_ab
            self.je_einheit[a.einheit_id].append((a, mieten_ab, lasten_ab))

    def einheit_am(self, einheit_id: int, tag: date, zweck: str) -> dict[int, Fraction]:
        ergebnis: dict[int, Fraction] = {}
        for a, mieten_ab, lasten_ab in self.je_einheit.get(einheit_id, []):
            ab = mieten_ab if zweck == "mieten" else lasten_ab
            if ab <= tag and (a.gueltig_bis is None or tag <= a.gueltig_bis):
                ergebnis[a.eigentuemer_id] = ergebnis.get(a.eigentuemer_id, Fraction(0)) + Fraction(a.zaehler, a.nenner)
        return ergebnis

    def objekt_am(self, einheiten: list[Einheit], gewichte: Optional[dict[int, Fraction]], tag: date, zweck: str) -> Optional[dict[int, Fraction]]:
        je = [self.einheit_am(e.id, tag, zweck) for e in einheiten]
        if not je:
            return {}
        if all(j == je[0] for j in je[1:]):
            return je[0]
        if gewichte is None:
            return None
        ergebnis: dict[int, Fraction] = {}
        for e, j in zip(einheiten, je):
            for eid, f in j.items():
                ergebnis[eid] = ergebnis.get(eid, Fraction(0)) + gewichte[e.id] * f
        return ergebnis


def _mittel(werte: list[Optional[dict[int, Fraction]]]) -> Optional[dict[int, Fraction]]:
    """Durchschnitt über Tage; None, wenn an einem Tag nicht verteilbar."""
    if any(w is None for w in werte):
        return None
    summe: dict[int, Fraction] = defaultdict(Fraction)
    for w in werte:
        for eid, f in w.items():
            summe[eid] += f
    return {eid: f / len(werte) for eid, f in summe.items()}


def _verteilen(betrag: Decimal, anteile: Optional[dict[int, Fraction]]) -> tuple[dict[int, Decimal], Decimal]:
    """Betrag nach Anteilen; Rest (nicht zuordenbar) zurück. Cent-genau, Rest bleibt beim Rest."""
    anteile = {eid: f for eid, f in (anteile or {}).items() if f}
    if not anteile:
        return {}, betrag
    summe = sum(anteile.values(), Fraction(0))
    verteilt = auf_cent(betrag * Decimal(summe.numerator) / Decimal(summe.denominator))
    teile = {eid: auf_cent(betrag * Decimal(f.numerator) / Decimal(f.denominator)) for eid, f in anteile.items()}
    differenz = verteilt - sum(teile.values(), NULL)
    if differenz:
        groesster = max(anteile, key=lambda eid: anteile[eid])
        teile[groesster] += differenz
    return teile, betrag - verteilt


def _kosten(db: Session, von: date, bis: date):
    for a in db.query(Ausgabe).filter(~IST_GRUNDSTEUERRATE):
        a_von = a.leistung_von or a.datum
        a_bis = a.leistung_bis or a_von
        a_von, a_bis = min(a_von, a_bis), max(a_von, a_bis)
        s_von, s_bis = max(a_von, von), min(a_bis, bis)
        if s_von <= s_bis:
            gesamt = sum((auf_cent(p.betrag) for p in a.positionen), NULL)
            betrag = auf_cent(gesamt * Decimal((s_bis - s_von).days + 1) / Decimal((a_bis - a_von).days + 1))
            yield a.einheit_id, a.immobilie_id, s_von, s_bis, betrag, a.bezahlt_am is None

    for b in db.query(Grundsteuerbescheid).filter(
        Grundsteuerbescheid.leistung_von <= bis, Grundsteuerbescheid.leistung_bis >= von,
    ):
        s_von, s_bis = max(b.leistung_von, von), min(b.leistung_bis, bis)
        tagessatz = b.jahresbetrag / Decimal((b.leistung_bis - b.leistung_von).days + 1)
        betrag = (auf_cent(tagessatz * ((s_bis - b.leistung_von).days + 1))
                  - auf_cent(tagessatz * (s_von - b.leistung_von).days))
        v = b.vorlage
        yield v.einheit_id, v.immobilie_id, s_von, s_bis, betrag, any(a.bezahlt_am is None for a in v.ausgaben)


def abrechnung(db: Session, jahr: int) -> dict:
    von, bis = date(jahr, 1, 1), date(jahr, 12, 31)
    anteile = Anteile(db)
    objekte = {o.id: o for o in db.query(Immobilie).all()}
    einheiten = {e.id: e for e in db.query(Einheit).all()}
    einheiten_je_objekt: dict[int, list[Einheit]] = defaultdict(list)
    for e in sorted(einheiten.values(), key=lambda x: x.id):
        einheiten_je_objekt[e.immobilie_id].append(e)
    gewichte = {oid: mea_gewichte(liste) for oid, liste in einheiten_je_objekt.items()}

    # werte[eid][objekt_id][feld]
    werte: dict[int, dict[int, dict[str, Decimal]]] = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: NULL)))
    nicht_verteilt = {"einnahmen": NULL, "ausgaben": NULL}
    ohne_mea: set[int] = set()

    # --- Mieten nach Leistungsmonat ---
    zuordnungen = (db.query(ZahlungZuordnung, Forderung, Zahlung, Mietvertrag)
                   .join(Forderung, Forderung.id == ZahlungZuordnung.forderung_id)
                   .join(Zahlung, Zahlung.id == ZahlungZuordnung.zahlung_id)
                   .join(Mietvertrag, Mietvertrag.id == Forderung.mietvertrag_id)
                   .filter(Forderung.monat >= von, Forderung.monat <= bis, Forderung.typ.not_in((NK_NACHFORDERUNG, *TITELFORDERUNGEN))).all())
    for zu, f, _z, v in zuordnungen:
        einheit = einheiten.get(f.einheit_id or v.einheit_id)
        if einheit is None:
            continue
        feld = "umlagen" if f.typ == "nk_vorauszahlung" else "miete"
        mittel = _mittel([anteile.einheit_am(einheit.id, t, "mieten") for t in _tage(f.von, f.bis)])
        teile, rest = _verteilen(auf_cent(zu.betrag), mittel)
        for eid, b in teile.items():
            werte[eid][einheit.immobilie_id][feld] += b
        nicht_verteilt["einnahmen"] += rest

    # --- Kosten nach Leistungszeitraum ---
    offen = 0
    for einheit_id, objekt_id, s_von, s_bis, betrag, unbezahlt in _kosten(db, von, bis):
        offen += int(unbezahlt)
        if einheit_id is not None:
            mittel = _mittel([anteile.einheit_am(einheit_id, t, "lasten") for t in _tage(s_von, s_bis)])
        else:
            liste = einheiten_je_objekt.get(objekt_id, [])
            mittel = _mittel([anteile.objekt_am(liste, gewichte.get(objekt_id), t, "lasten") for t in _tage(s_von, s_bis)])
            if mittel is None:
                ohne_mea.add(objekt_id)
        teile, rest = _verteilen(betrag, mittel)
        for eid, b in teile.items():
            werte[eid][objekt_id]["ausgaben"] += b
        nicht_verteilt["ausgaben"] += rest

    namen = {e.id: e.name for e in db.query(Eigentuemer).order_by(Eigentuemer.name)}
    liste = []
    for eid, name in namen.items():
        zeilen = []
        for oid, w in sorted(werte.get(eid, {}).items(), key=lambda x: objekte[x[0]].name if x[0] in objekte else ""):
            ergebnis = w["miete"] + w["umlagen"] - w["ausgaben"]
            zeilen.append({"immobilie_id": oid, "name": objekte[oid].name if oid in objekte else str(oid),
                           "miete": float(w["miete"]), "umlagen": float(w["umlagen"]), "ausgaben": float(w["ausgaben"]), "ergebnis": float(ergebnis)})
        liste.append({"eigentuemer_id": eid, "name": name, "objekte": zeilen,
                      **{k: round(sum(z[k] for z in zeilen), 2) for k in ("miete", "umlagen", "ausgaben", "ergebnis")}})

    hinweise = [
        "Wirtschaftliche Abrechnung nach Leistungszeitraum: Mieten nach Leistungsmonat, Kosten nach Leistungszeitraum, "
        "jeweils taggenau auf die Eigentümer dieser Zeit verteilt. Keine Zahlungsrechnung und keine steuerliche Zurechnung."
    ]
    if db.query(BetriebskostenAusgleich.id).join(BetriebskostenAbrechnung).filter(
        BetriebskostenAusgleich.storniert_am.is_(None),
        BetriebskostenAbrechnung.von <= bis, BetriebskostenAbrechnung.bis >= von,
    ).first() is not None:
        hinweise.append("Für Ausgleiche aus Betriebskostenabrechnungen gelten die Buchungsdaten im Zahlungsjournal und in Anlage V. "
                        "Die interne Verteilung der Abrechnungssalden je Eigentümer braucht eine gesonderte Grundlage.")
    if nicht_verteilt["einnahmen"] or nicht_verteilt["ausgaben"]:
        hinweise.append(
            f"Nicht verteilt: Einnahmen {_euro(nicht_verteilt['einnahmen'])}, Kosten {_euro(nicht_verteilt['ausgaben'])} – "
            "Zeiträume ohne erfassten Eigentümer (z. B. vor dem Erwerb oder vor „Mieten ab“/„Lasten ab“) oder Objekte ohne MEA.")
    for oid in sorted(ohne_mea):
        hinweise.append(f"„{objekte[oid].name}“: Die Einheiten haben unterschiedliche Eigentümer; für Kosten ohne Einheitsbezug fehlen Miteigentumsanteile (MEA).")
    if offen:
        hinweise.append(f"{offen} Ausgaben im Zeitraum sind noch nicht bezahlt; sie zählen nach Leistungszeitraum trotzdem mit.")
    return {"jahr": jahr, "eigentuemer": liste,
            "nicht_verteilt": {k: float(v) for k, v in nicht_verteilt.items()}, "hinweise": hinweise}


def _euro(d: Decimal) -> str:
    return f"{d:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")
