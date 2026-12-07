"""Eigentumsanteile des Erwerbs nach den Regeln für Einheiten speichern."""

from collections import defaultdict
from fractions import Fraction

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Erwerb
from app.models_extensions import EigentumsAnteil, Eigentuemer
from app.schemas import ErwerbsEigentumSpeichern
from app.services.eigentum import anteil_hinzufuegen, bruch, bruch_parsen


def _anteile_je_einheit(db: Session, einheit_ids: set[int]) -> dict[int, list[EigentumsAnteil]]:
    a = EigentumsAnteil
    ergebnis = {ident: [] for ident in sorted(einheit_ids)}
    for zeile in db.scalars(select(a).where(a.einheit_id.in_(einheit_ids)).order_by(a.id)):
        ergebnis[zeile.einheit_id].append(zeile)
    return ergebnis


def _hat_spaetere_historie(erwerb: Erwerb, anteile: list[EigentumsAnteil]) -> bool:
    eigene = [a for a in anteile if a.erwerb_id == erwerb.id]
    beginn = min((a.gueltig_ab for a in eigene), default=erwerb.datum)
    return (
        any(a.gueltig_bis is not None or a.gueltig_ab > beginn for a in eigene)
        or any(a.gueltig_ab > min(beginn, erwerb.datum) for a in anteile if a.erwerb_id != erwerb.id)
    )


def assistent_anteile(db: Session, erwerb: Erwerb) -> tuple[list[EigentumsAnteil], list[int]]:
    """Liefert die Erwerbsanteile und zusätzlich fremd zugeordnete Anteile am Übergang."""
    zeilen = _anteile_je_einheit(db, {e.id for e in erwerb.einheiten})
    anteile = [a for liste in zeilen.values() for a in liste if a.erwerb_id == erwerb.id or (
        a.gueltig_ab <= erwerb.datum and (a.gueltig_bis is None or a.gueltig_bis >= erwerb.datum)
    )]
    gesperrt = [ident for ident, liste in zeilen.items() if _hat_spaetere_historie(erwerb, liste)]
    return anteile, gesperrt


def speichern(db: Session, erwerb: Erwerb, payload: ErwerbsEigentumSpeichern) -> list[EigentumsAnteil]:
    einheiten = {e.id for e in erwerb.einheiten}
    umfang = set(payload.einheit_ids) if payload.einheit_ids is not None else einheiten
    if not umfang <= einheiten or any(not set(e.einheit_ids) <= umfang for e in payload.anteile):
        raise HTTPException(422, "Wähle Einheiten dieses Erwerbs, deren Eigentum gespeichert werden soll.")

    zeilen = _anteile_je_einheit(db, einheiten)
    eigene = {ident: [a for a in liste if a.erwerb_id == erwerb.id] for ident, liste in zeilen.items()}
    personen_nach_name: dict[str, set[int]] = defaultdict(set)
    for liste in eigene.values():
        for anteil in liste:
            personen_nach_name[anteil.eigentuemer.name].add(anteil.eigentuemer_id)

    soll: dict[int, dict[int, Fraction]] = {ident: {} for ident in sorted(umfang)}
    for eintrag in payload.anteile:
        name = (eintrag.neuer_name or "").strip()
        if (eintrag.eigentuemer_id is not None) == bool(name):
            raise HTTPException(422, "Bitte einen Eigentümer wählen oder einen neuen Namen eingeben.")
        eigentuemer_id = eintrag.eigentuemer_id
        if eigentuemer_id is None:
            bekannte = personen_nach_name[name]
            if len(bekannte) > 1:
                raise HTTPException(422, "Dieser Name ist im Erwerb mehrdeutig. Bitte den Eigentümer aus der Liste wählen.")
            if bekannte:
                eigentuemer_id = next(iter(bekannte))
            else:
                person = Eigentuemer(name=name, typ="natuerliche_person")
                db.add(person)
                db.flush()
                eigentuemer_id = person.id
                bekannte.add(eigentuemer_id)
        anteil = bruch_parsen(eintrag.anteil)
        for ident in set(eintrag.einheit_ids):
            if eigentuemer_id in soll[ident]:
                raise HTTPException(422, "Ein Eigentümer darf je Einheit nur einmal angegeben werden.")
            soll[ident][eigentuemer_id] = anteil

    for ident, gewuenscht in soll.items():
        bisher = eigene[ident]
        gleich = {(a.eigentuemer_id, bruch(a)) for a in bisher} == set(gewuenscht.items())
        gesperrt = _hat_spaetere_historie(erwerb, zeilen[ident])
        if gleich and (gesperrt or all(a.gueltig_ab == erwerb.datum for a in bisher)):
            continue
        if gesperrt:
            raise HTTPException(409, "Für diese Einheit gibt es späteres Eigentum oder beendete Anteile. Bitte die Eigentumshistorie auf der Objektseite bearbeiten.")
        for a in bisher:
            db.delete(a)
        db.flush()
        eigene[ident] = []
        for person, anteil in gewuenscht.items():
            a = anteil_hinzufuegen(db, ident, person, anteil, erwerb.datum, None, erwerb.id)
            db.flush()
            eigene[ident].append(a)
    return [a for liste in eigene.values() for a in liste]
