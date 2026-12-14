"""Zeitlicher Lesebereich aus aktiven Nutzerzuordnungen und positiven Eigentumsanteilen."""

from datetime import date

from fastapi import HTTPException, Request
from sqlalchemy import Date, case, func, literal, or_, select
from sqlalchemy.orm import Session

from app import zeitbasis
from app.models import Einheit
from app.models_auth import BenutzerEigentuemer
from app.models_extensions import EigentumsAnteil


def zeitraum_pruefen(von: date, bis: date) -> None:
    if von > bis or bis > zeitbasis.heute():
        raise HTTPException(422, "Der Zeitraum muss geordnet sein und spätestens heute enden.")


def eigentuemer_benutzer_id(request: Request) -> int | None:
    rollen = getattr(request.state, "benutzer_rollen", frozenset())
    if "admin" in rollen:
        return None
    benutzer_id = getattr(request.state, "benutzer_id", None)
    if "eigentuemer" not in rollen or benutzer_id is None:
        raise HTTPException(403, "Für diese Aktion fehlt die Berechtigung.")
    return benutzer_id


def aktive_zuordnung(benutzer_id: int, stichtag: date):
    z = BenutzerEigentuemer
    return (
        z.benutzer_id == benutzer_id,
        z.widerrufen_am.is_(None),
        z.gueltig_ab <= stichtag,
        or_(z.gueltig_bis.is_(None), z.gueltig_bis >= stichtag),
    )


def _eigene_rohfenster(benutzer_id: int, heute: date):
    zuordnung, anteil = BenutzerEigentuemer, EigentumsAnteil
    von = case((zuordnung.daten_ab > anteil.gueltig_ab, zuordnung.daten_ab), else_=anteil.gueltig_ab)
    heute_sql = literal(heute, type_=Date)
    vorlaeufiges_ende = case(
        (anteil.gueltig_bis < heute_sql, anteil.gueltig_bis), else_=heute_sql,
    )
    bis = case((zuordnung.daten_bis < vorlaeufiges_ende, zuordnung.daten_bis), else_=vorlaeufiges_ende)
    return (
        select(anteil.einheit_id, anteil.eigentuemer_id, von.label("von"), bis.label("bis"))
        .select_from(zuordnung)
        .join(anteil, anteil.eigentuemer_id == zuordnung.eigentuemer_id)
        .where(*aktive_zuordnung(benutzer_id, heute), anteil.zaehler > 0, anteil.nenner > 0, von <= bis)
        .cte()
    )


def _zeitfenster_vereinigen(db: Session, tabelle, schluessel: tuple[str, ...]):
    """Vereint sich überschneidende und tageweise anschließende Zeitfenster."""
    spalten = [tabelle.c[s] for s in schluessel]
    reihenfolge = (tabelle.c.von, tabelle.c.bis)
    vorher = func.max(tabelle.c.bis).over(
        partition_by=spalten, order_by=reihenfolge, rows=(None, -1),
    )
    if db.get_bind().dialect.name == "sqlite":
        folgetag = func.date(vorher, "+1 day")
    else:
        folgetag = vorher + literal(1)
    grenze = case((or_(vorher.is_(None), tabelle.c.von > folgetag), 1), else_=0)
    grenzen = select(*spalten, *reihenfolge, grenze.label("grenze")).cte()
    spalten = [grenzen.c[s] for s in schluessel]
    gruppen = select(
        *spalten, grenzen.c.von, grenzen.c.bis,
        func.sum(grenzen.c.grenze).over(
            partition_by=spalten, order_by=(grenzen.c.von, grenzen.c.bis),
        ).label("gruppe"),
    ).cte()
    spalten = [gruppen.c[s] for s in schluessel]
    return select(
        *spalten, func.min(gruppen.c.von).label("von"), func.max(gruppen.c.bis).label("bis"),
    ).group_by(*spalten, gruppen.c.gruppe).cte()


def eigene_einheitsfenster(db: Session, benutzer_id: int, *, je_eigentuemer: bool = False):
    roh = _eigene_rohfenster(benutzer_id, zeitbasis.heute())
    schluessel = ("einheit_id", "eigentuemer_id") if je_eigentuemer else ("einheit_id",)
    return _zeitfenster_vereinigen(db, roh, schluessel)


def eigene_objektfenster(db: Session, benutzer_id: int):
    roh = _eigene_rohfenster(benutzer_id, zeitbasis.heute())
    objekte = select(Einheit.immobilie_id, roh.c.von, roh.c.bis).join(roh, roh.c.einheit_id == Einheit.id).cte()
    return _zeitfenster_vereinigen(db, objekte, ("immobilie_id",))


def fenster_umfasst(fenster, einheit_id, von, bis, *, eigentuemer_id=None):
    q = select(1).select_from(fenster).where(
        fenster.c.einheit_id == einheit_id, fenster.c.von <= von, fenster.c.bis >= bis, von <= bis,
    )
    if eigentuemer_id is not None:
        q = q.where(fenster.c.eigentuemer_id == eigentuemer_id)
    return q.correlate_except(fenster).exists()
