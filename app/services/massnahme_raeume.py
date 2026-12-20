"""Maßnahmen einzelnen Räumen eines Grundrisses zuordnen.

Eine Maßnahme an einer Einheit kann Räumen einer Fassung des Grundrisses dieser Einheit zugeordnet
werden. Die Oberfläche schlägt die Fassung vor, die am Meldedatum der Maßnahme galt. Die Zuordnung
nennt die Fassung mit, damit sie nach einem Umbau (neue Fassung) lesbar bleibt.
"""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Massnahme
from app.models_grundriss import Grundriss, MassnahmeRaum

NICHT_MEHR_DA = "(nicht mehr im Grundriss)"


def raumnamen(modell: dict) -> dict[str, str]:
    """Raum-ID → Name über alle Geschosse."""
    return {r["id"]: r.get("name") or r["id"] for g in modell.get("geschosse", []) for r in g.get("raeume", [])}


def raeume_lesen(db: Session, massnahme_ids: list[int]) -> dict[int, list[dict]]:
    """Zugeordnete Räume je Maßnahme, in der Reihenfolge des Grundrisses."""
    if not massnahme_ids:
        return {}
    zeilen = db.execute(select(MassnahmeRaum, Grundriss).join(Grundriss, Grundriss.id == MassnahmeRaum.grundriss_id)
                        .where(MassnahmeRaum.massnahme_id.in_(massnahme_ids))).all()
    ergebnis: dict[int, list[dict]] = {}
    for zuordnung, fassung in zeilen:
        namen = raumnamen(fassung.modell)
        reihenfolge = list(namen)
        ergebnis.setdefault(zuordnung.massnahme_id, []).append({
            "grundriss_id": fassung.id, "gueltig_ab": fassung.gueltig_ab, "raum_id": zuordnung.raum_id,
            "name": namen.get(zuordnung.raum_id, NICHT_MEHR_DA),
            "_sort": (fassung.gueltig_ab, reihenfolge.index(zuordnung.raum_id) if zuordnung.raum_id in namen else len(reihenfolge)),
        })
    for liste in ergebnis.values():
        liste.sort(key=lambda r: r.pop("_sort"))
    return ergebnis


def setzen(db: Session, m: Massnahme, grundriss_id: int | None, raum_ids: list[str]) -> None:
    """Ersetzt die Raumzuordnung der Maßnahme. Prüft Einheit, Fassung und Raum-IDs."""
    db.query(MassnahmeRaum).filter(MassnahmeRaum.massnahme_id == m.id).delete()
    if not raum_ids:
        return
    if m.einheit_id is None:
        raise HTTPException(status_code=422, detail="Räume lassen sich nur einer Maßnahme an einer Einheit zuordnen.")
    fassung = db.get(Grundriss, grundriss_id) if grundriss_id is not None else None
    if fassung is None or fassung.einheit_id != m.einheit_id:
        raise HTTPException(status_code=422, detail="Der Grundriss gehört nicht zur Einheit der Maßnahme.")
    namen = raumnamen(fassung.modell)
    fehlend = [r for r in raum_ids if r not in namen]
    if fehlend:
        raise HTTPException(status_code=422, detail="Diese Räume gibt es im Grundriss nicht: " + ", ".join(fehlend))
    for raum_id in dict.fromkeys(raum_ids):
        db.add(MassnahmeRaum(massnahme_id=m.id, grundriss_id=fassung.id, raum_id=raum_id))


def hat_zuordnungen(db: Session, *, massnahme_id: int | None = None, grundriss_id: int | None = None) -> bool:
    q = select(MassnahmeRaum.id)
    if massnahme_id is not None:
        q = q.where(MassnahmeRaum.massnahme_id == massnahme_id)
    if grundriss_id is not None:
        q = q.where(MassnahmeRaum.grundriss_id == grundriss_id)
    return db.scalars(q.limit(1)).first() is not None


def massnahmen_der_fassung(db: Session, grundriss_id: int) -> list[dict]:
    zeilen = db.execute(select(MassnahmeRaum, Massnahme).join(Massnahme, Massnahme.id == MassnahmeRaum.massnahme_id)
                        .where(MassnahmeRaum.grundriss_id == grundriss_id)
                        .order_by(Massnahme.gemeldet_am.desc(), Massnahme.id.desc(), MassnahmeRaum.id)).all()
    ergebnis: dict[int, dict] = {}
    for zuordnung, m in zeilen:
        eintrag = ergebnis.setdefault(m.id, {"massnahme_id": m.id, "titel": m.titel, "status": m.status,
                                             "gemeldet_am": m.gemeldet_am, "raum_ids": []})
        eintrag["raum_ids"].append(zuordnung.raum_id)
    return list(ergebnis.values())


def zugeordnete_raeume(db: Session, grundriss_id: int) -> set[str]:
    return set(db.scalars(select(MassnahmeRaum.raum_id).where(MassnahmeRaum.grundriss_id == grundriss_id)).all())
