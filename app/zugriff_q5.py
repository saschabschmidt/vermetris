"""Autorisierung der steuerlichen Zuordnung und Ausgabe aus der bereits bestätigten Berechnung."""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal, get_args

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, defer

from app import zeitbasis
from app.models_auth import BenutzerEigentuemer, Q5FeldFreigabe
from app.models_q5 import SteuerBeteiligung, SteuerJahresabschluss, SteuerPostenzurechnung, SteuerZurechnungskreis
from app.services.q5 import auswertung, jahresgrenzen
from app.zugriff_zeit import aktive_zuordnung

Q5Feld = Literal[
    "einnahmen", "werbungskosten", "nicht_abziehbar", "afa",
    "sondereinnahmen", "sonderwerbungskosten", "afa_individuell", "ergaenzung",
]
FELDER = get_args(Q5Feld)
GEMEINSAME_FELDER = ("einnahmen", "werbungskosten", "nicht_abziehbar", "afa")


@dataclass
class Q5Zugriff:
    abschluss: SteuerJahresabschluss
    auswertung: dict
    eigene: set[int]


def _kreise_mit_abschluss(benutzer_id: int | None, jahr: int):
    a, k = SteuerJahresabschluss, SteuerZurechnungskreis
    q = (
        select(a, k).options(defer(a.daten))
        .join(k, k.id == a.kreis_id).where(a.jahr == jahr, a.ersetzt_am.is_(None))
    )
    if benutzer_id is not None:
        b, z, anspruch = SteuerBeteiligung, BenutzerEigentuemer, SteuerPostenzurechnung
        von, bis = jahresgrenzen(jahr)
        nachlauf = (
            select(anspruch.id).where(
                anspruch.kreis_id == b.kreis_id, anspruch.jahr == jahr,
                anspruch.eigentuemer_id == b.eigentuemer_id, anspruch.art == "person",
                anspruch.aktiv.is_(True), anspruch.bestaetigt.is_(True),
            ).correlate(b).exists()
        )
        zugeordnet = (
            select(b.id)
            .join(z, z.eigentuemer_id == b.eigentuemer_id)
            .where(
                b.kreis_id == k.id, b.gueltig_ab <= bis,
                or_(b.gueltig_bis.is_(None), b.gueltig_bis >= von, nachlauf),
                *aktive_zuordnung(benutzer_id, zeitbasis.heute()),
            )
        )
        q = q.where(zugeordnet.exists())
    return q


def _deckt(fenster: list[tuple[date, date]], von: date, bis: date) -> bool:
    if von > bis:
        return False
    for start, ende in fenster:
        if start > von:
            break
        if ende >= bis:
            return True
        if ende >= von:
            von = ende + timedelta(days=1)
    return False


def _eigene_personen(
    db: Session, benutzer_id: int, kreis: SteuerZurechnungskreis, jahr: int, ausgabe: dict,
) -> set[int]:
    zuordnung, beteiligung = BenutzerEigentuemer, SteuerBeteiligung
    von, bis = jahresgrenzen(jahr)
    von, bis = max(von, kreis.gueltig_ab), min(bis, kreis.gueltig_bis or bis)
    zeilen = db.execute(
        select(beteiligung.eigentuemer_id, beteiligung.gueltig_ab, beteiligung.gueltig_bis,
               zuordnung.daten_ab, zuordnung.daten_bis)
        .join(zuordnung, zuordnung.eigentuemer_id == beteiligung.eigentuemer_id)
        .where(beteiligung.kreis_id == kreis.id, beteiligung.gueltig_ab <= bis,
               *aktive_zuordnung(benutzer_id, zeitbasis.heute()))
    )
    zeitraeume = {}
    abschnitte, beteiligungen = {}, {}
    for person, ab, ende, daten_ab, daten_bis in zeilen:
        ende = ende or date.max
        zeitraeume.setdefault(person, set()).add((daten_ab or date.min, daten_bis or date.max))
        beteiligungen.setdefault(person, set()).add((ab, ende))
        if ende >= von:
            abschnitte.setdefault(person, set()).add((max(von, ab), min(bis, ende)))
    zeitraeume = {person: sorted(fenster) for person, fenster in zeitraeume.items()}
    beteiligungen = {person: sorted(fenster) for person, fenster in beteiligungen.items()}
    eigene = {
        p["eigentuemer_id"]
        for p in ausgabe["beteiligte"]
        if (zeit := zeitraeume.get(p["eigentuemer_id"]))
        and all(_deckt(zeit, ab, ende) for ab, ende in abschnitte.get(p["eigentuemer_id"], ()))
    }
    altansprueche = set()
    leistungsfenster = {
        (p["quellart"], p["quell_id"]): (p["leistung_von"], p["leistung_bis"])
        for p in ausgabe.get("abschnittspruefung", {}).get("posten", [])
        if p["leistung_von"] and p["leistung_bis"]
    }
    # Der bestätigte eigene Jahresanteil bleibt zusammen. Bei beschränkter
    # Historie würde ein unzulässiger Quellposten auch das Jahresergebnis verraten.
    for posten in ausgabe["pruefliste"]:
        person_ids = {z["eigentuemer_id"] for z in posten["zuordnungen"] if z["betrag"] != "0.00"} & eigene
        if not person_ids:
            continue
        zeile = (posten.get("original_teilquelle", posten["quelle"]), posten["quelle_id"])
        try:
            tag = date.fromisoformat(posten["datum"])
            leistung = tuple(map(date.fromisoformat, leistungsfenster[zeile])) if zeile in leistungsfenster else None
        except (TypeError, ValueError):
            eigene.difference_update(person_ids)
            continue
        for person in person_ids:
            zeit = zeitraeume[person]
            if not _deckt(zeit, tag, tag) or (leistung and not _deckt(zeit, *leistung)):
                eigene.discard(person)
                continue
            if person not in abschnitte:
                if leistung and _deckt(beteiligungen[person], *leistung):
                    altansprueche.add(person)
                else:
                    eigene.discard(person)
    eigene.intersection_update(abschnitte.keys() | altansprueche)
    return eigene


def _jahreszugriff(
    db: Session, benutzer_id: int | None, abschluss: SteuerJahresabschluss, kreis: SteuerZurechnungskreis,
) -> Q5Zugriff | None:
    ergebnis = auswertung(db, kreis, abschluss.jahr)
    if ergebnis["status"] != "vollstaendig_zur_pruefung" or ergebnis["version"] != abschluss.version:
        return None
    eigene = (
        {person["eigentuemer_id"] for person in ergebnis["beteiligte"]}
        if benutzer_id is None else _eigene_personen(db, benutzer_id, kreis, abschluss.jahr, ergebnis)
    )
    return Q5Zugriff(abschluss, ergebnis, eigene) if eigene else None


def sichtbare_kreisjahre(db: Session, benutzer_id: int | None, jahr: int):
    if jahr > zeitbasis.heute().year:
        return []
    q = _kreise_mit_abschluss(benutzer_id, jahr).order_by(SteuerJahresabschluss.kreis_id)
    return [
        {"kreis_id": abschluss.kreis_id, "jahr": jahr}
        for abschluss, kreis in db.execute(q).all()
        if _jahreszugriff(db, benutzer_id, abschluss, kreis) is not None
    ]


def jahreszugriff(db: Session, benutzer_id: int | None, kreis_id: int, jahr: int) -> Q5Zugriff | None:
    if jahr > zeitbasis.heute().year:
        return None
    a = SteuerJahresabschluss
    zeile = db.execute(_kreise_mit_abschluss(benutzer_id, jahr).where(a.kreis_id == kreis_id)).one_or_none()
    return _jahreszugriff(db, benutzer_id, *zeile) if zeile is not None else None


def auszug(db: Session, benutzer_id: int | None, zugriff: Q5Zugriff) -> dict:
    a, ids = zugriff.auswertung, zugriff.eigene
    gemeinsam, weitere = {}, []
    if benutzer_id is None:
        gemeinsam = {feld: a["gemeinsam"][feld] for feld in GEMEINSAME_FELDER}
    else:
        f = Q5FeldFreigabe
        heute = zeitbasis.heute()
        freigaben = {(person, feld) for person, feld in db.execute(select(f.eigentuemer_id, f.feld).where(
            f.abschluss_id == zugriff.abschluss.id, f.benutzer_id == benutzer_id,
            f.widerrufen_am.is_(None), f.gueltig_ab <= heute,
            or_(f.gueltig_bis.is_(None), f.gueltig_bis >= heute),
        ))}
        andere = {p["eigentuemer_id"]: p for p in a["beteiligte"] if p["eigentuemer_id"] not in ids}
        for pid, person in andere.items():
            werte = {feld: person[feld] for feld in FELDER if (pid, feld) in freigaben}
            if werte:
                weitere.append({"eigentuemer_id": pid, "werte": werte})
        # Mit Eigenanteil und Gruppensumme können fremde Anteile schon durch
        # Subtraktion erschließbar sein. Die ausdrückliche Feldfreigabe deckt
        # daher auch alle daraus ersichtlichen fremden Anteile ab.
        gemeinsam = {
            feld: a["gemeinsam"][feld] for feld in GEMEINSAME_FELDER
            if (None, feld) in freigaben and all((pid, feld) in freigaben for pid in andere)
        }
    return {
        "kreis_id": a["kreis_id"], "jahr": a["jahr"], "bestaetigt_am": zugriff.abschluss.bestaetigt_am,
        "eigene_anteile": [
            {"eigentuemer_id": p["eigentuemer_id"], "orientierung": p["orientierung"],
             "werte": {feld: p[feld] for feld in FELDER}, "ergebnis": p["ergebnis"],
             "pool_rundung": p.get("pool_rundung")}
            for p in a["beteiligte"] if p["eigentuemer_id"] in ids
        ],
        "gemeinsame_felder": gemeinsam, "weitere_anteile": weitere,
    }
