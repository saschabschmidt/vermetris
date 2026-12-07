"""Zurechnungskreise, Beteiligte, Abschnitte und gesperrte Formen."""
from __future__ import annotations

from datetime import date, timedelta
from fractions import Fraction

from sqlalchemy.orm import Session

from app.models import Einheit, Immobilie
from app.models_extensions import EigentumsAnteil
from app.models_q5 import (
    SteuerAbschnittsbestaetigung,
    SteuerAfATranche,
    SteuerBeteiligung,
    SteuerJahresbestaetigung,
    SteuerJahrespool,
    SteuerKreisEinheit,
    SteuerPostenzurechnung,
    SteuerSonderposten,
    SteuerSonderzuordnung,
    SteuerZurechnungskreis,
)

from .regeln import SPERRE, UNTERSTUETZT, deckt, ueberschneidet


SONDERMODELLE = (SteuerSonderposten, SteuerSonderzuordnung, SteuerAfATranche)


def jahresgrenzen(jahr: int) -> tuple[date, date]:
    return date(jahr, 1, 1), date(jahr, 12, 31)


def aktiv(zeile, jahr: int) -> bool:
    return ueberschneidet(zeile.gueltig_ab, zeile.gueltig_bis, *jahresgrenzen(jahr))


def ganzjaehrig(zeile, jahr: int) -> bool:
    return deckt(zeile.gueltig_ab, zeile.gueltig_bis, *jahresgrenzen(jahr))


def bruch(zeile) -> Fraction:
    return Fraction(zeile.zaehler, zeile.nenner)


def jahreszeile(db: Session, modell, kreis_id: int, jahr: int):
    return db.query(modell).filter_by(kreis_id=kreis_id, jahr=jahr).one_or_none()


def kreis_einheiten(db: Session, jahr: int) -> list[SteuerKreisEinheit]:
    return [x for x in db.query(SteuerKreisEinheit).order_by(SteuerKreisEinheit.id) if aktiv(x, jahr)]


def niessbrauch(kreis: SteuerZurechnungskreis, jahr: int) -> bool:
    return bool(kreis.niessbrauch_ab and ueberschneidet(kreis.niessbrauch_ab, kreis.niessbrauch_bis, *jahresgrenzen(jahr)))


def gesperrt(kreis: SteuerZurechnungskreis, jahr: int) -> bool:
    return kreis.rechtsform not in UNTERSTUETZT or niessbrauch(kreis, jahr)


def alt_hinweis(db: Session, immobilie_id: int, jahr: int, einheit_ids: set[int] | None = None) -> tuple[bool, str | None]:
    """Nur ausdrücklich gesperrte Kreise unterdrücken Bestandssteuerzahlen."""
    ids = {u.id for u in db.query(Einheit).filter_by(immobilie_id=immobilie_id)}
    if einheit_ids is not None:
        ids &= einheit_ids
    links = [x for x in kreis_einheiten(db, jahr) if x.einheit_id in ids]
    kreise = {x.kreis_id: db.get(SteuerZurechnungskreis, x.kreis_id) for x in links}
    if any(gesperrt(k, jahr) for k in kreise.values() if k is not None):
        return True, SPERRE
    eigentuemer = [x for x in db.query(EigentumsAnteil).filter(EigentumsAnteil.einheit_id.in_(ids)) if aktiv(x, jahr)]
    komplex = len({x.eigentuemer_id for x in eigentuemer}) > 1 or any(x.eigentuemer.typ == "gesellschaft" for x in eigentuemer)
    bestaetigte_ids = {x.einheit_id for x in links if kreise[x.kreis_id] and kreise[x.kreis_id].auswertbar
                       and ganzjaehrig(x, jahr) and jahreszeile(db, SteuerJahresbestaetigung, x.kreis_id, jahr)}
    if komplex and not ids <= bestaetigte_ids:
        return False, "Steuerliche Zuordnung nicht geklärt; die Bestandswerte sind keine steuerliche Zurechnung je Beteiligtem."
    return False, None


def vorschlaege(db: Session, jahr: int) -> list[dict]:
    """Kein Auflösen von Gesellschaften, keine Schätzung von wechselnden Quoten."""
    zugeordnet = {x.einheit_id for x in kreis_einheiten(db, jahr)}
    alle = db.query(EigentumsAnteil).all()
    result = []
    for o in db.query(Immobilie).order_by(Immobilie.id):
        ids = {u.id for u in o.einheiten}
        if not ids or ids & zugeordnet:
            continue
        je = []
        gruende = []
        for uid in sorted(ids):
            anteile = [a for a in alle if a.einheit_id == uid and aktiv(a, jahr)]
            if not anteile or not all(ganzjaehrig(a, jahr) for a in anteile):
                gruende.append("Eigentumsanteile fehlen oder wechseln im Jahr.")
                continue
            f = {a.eigentuemer_id: bruch(a) for a in anteile}
            if sum(f.values(), Fraction(0)) != 1:
                gruende.append("Eigentumsanteile sind nicht vollständig.")
            if any(a.eigentuemer.typ == "gesellschaft" for a in anteile):
                gruende.append("Gesellschaft als Eigentümer: Rechtsform und Beteiligte separat klären.")
            je.append(f)
        gleich = bool(je) and len(je) == len(ids) and all(x == je[0] for x in je)
        if not gleich:
            gruende.append("Einheiten haben unterschiedliche oder ungeklärte Eigentumsanteile.")
        quoten = je[0] if gleich else {}
        form = "unbekannt" if gruende else ("alleineigentum" if len(quoten) == 1 else "bruchteil")
        gemeinsam = not gruende and all(u.erwerb_id is not None and all(
            a.erwerb_id == u.erwerb_id for a in alle if a.einheit_id == u.id and aktiv(a, jahr)
        ) for u in o.einheiten)
        afa_vorschlag = "gemeinsam" if gemeinsam else "ungeklaert"
        result.append({"immobilie_id": o.id, "name": o.name, "rechtsform": form,
                       "einheiten": sorted(ids), "beteiligte": [{"eigentuemer_id": k, "zaehler": f.numerator,
                       "nenner": f.denominator} for k, f in sorted(quoten.items())],
                       "hinweise": list(dict.fromkeys(gruende)), "bestaetigbar": not gruende, "afa_status_vorschlag": afa_vorschlag})
    return result


def scope(db, kreis_id, jahr):

    links = [x for x in kreis_einheiten(db, jahr) if x.kreis_id == kreis_id]
    personen = [x for x in db.query(SteuerBeteiligung).filter_by(kreis_id=kreis_id) if aktiv(x, jahr)]
    return links, personen


def bei_kreisaenderung(db, kreis_id, p, formwechsel):
    personen = {b.eigentuemer_id for b in p.beteiligte}
    einheiten = {u.einheit_id for u in p.einheiten}
    for modell in SONDERMODELLE:
        for z in db.query(modell).filter_by(kreis_id=kreis_id):
            if z.eigentuemer_id not in personen or (modell is SteuerAfATranche and z.einheit_id not in einheiten):
                z.aktiv = False
                z.bestaetigt = False
            elif formwechsel:
                z.bestaetigt = False


def abschnitte(kreis, personen, jahr):

    ab, bis = jahresgrenzen(jahr)
    ab, bis = max(ab, kreis.gueltig_ab), min(bis, kreis.gueltig_bis or bis)
    if bis < ab:
        return []
    ende = bis + timedelta(days=1)
    grenzen = {ab, ende}
    for b in personen:
        if ab < b.gueltig_ab < ende:
            grenzen.add(b.gueltig_ab)
        if b.gueltig_bis and ab <= b.gueltig_bis < bis:
            grenzen.add(b.gueltig_bis + timedelta(days=1))
    g = sorted(grenzen)
    result = []
    for von, danach in zip(g, g[1:]):
        bis = danach - timedelta(days=1)
        quoten = {p.eigentuemer_id: bruch(p) for p in personen if p.gueltig_ab <= von <= (p.gueltig_bis or date.max)}
        result.append((von, bis, quoten))
    return result


def abschnitt_daten(abschnitte):
    return [{"beginn": str(a), "ende": str(b), "quoten": [{"eigentuemer_id": pid, "zaehler": q.numerator, "nenner": q.denominator}
             for pid, q in sorted(qs.items())]} for a, b, qs in abschnitte]


def kreis_aenderung(db,k,p,formwechsel):
    ids = {b.eigentuemer_id for b in p.beteiligte}
    for z in db.query(SteuerPostenzurechnung).filter_by(kreis_id=k.id,aktiv=True):
        z.bestaetigt = False
        if z.eigentuemer_id and z.eigentuemer_id not in ids:
            z.aktiv = False
    for modell in (SteuerAbschnittsbestaetigung,SteuerJahrespool):
        for z in db.query(modell).filter_by(kreis_id=k.id,aktiv=True):
            z.bestaetigt = False
            if formwechsel:
                z.aktiv = False
