"""Vertragsbasisdaten eindeutig zugeordneter, laufender Darlehen."""

from datetime import date

from sqlalchemy import and_, or_, select

from app.models import Darlehen, Einheit, Immobilie, darlehen_einheiten


def ausdruecklich_finanzierte_einheiten():
    links = darlehen_einheiten.c
    return select(links.einheit_id).where(links.darlehen_id == Darlehen.id).correlate(Darlehen)


def objektuebergreifender_erwerb(erwerb_id, immobilie_id):
    return select(1).where(
        Einheit.erwerb_id == erwerb_id, Einheit.immobilie_id != immobilie_id,
    ).correlate(Darlehen).exists()


def eindeutige_zuordnung():
    """Alle expliziten Einheiten befinden sich mitsamt Erwerbsbezug im selben Objekt."""
    darlehen = Darlehen
    zuordnung = ausdruecklich_finanzierte_einheiten()
    unzulaessig = zuordnung.select_from(darlehen_einheiten.outerjoin(Einheit)).where(or_(
        Einheit.id.is_(None), Einheit.immobilie_id != darlehen.immobilie_id,
        and_(darlehen.erwerb_id.is_not(None), Einheit.erwerb_id.is_distinct_from(darlehen.erwerb_id)),
    ))
    return and_(zuordnung.exists(), ~unzulaessig.exists(),
                ~objektuebergreifender_erwerb(darlehen.erwerb_id, darlehen.immobilie_id))


def laufende_darlehen(eigene_einheiten, heute: date):
    darlehen = Darlehen
    abfrage = (
        select(
            darlehen.id, darlehen.immobilie_id, Immobilie.name.label("objekt"),
            darlehen.zinssatz.label("zinssatz_basis"), darlehen.rate.label("rate_basis"),
            darlehen.end_zinsbindung, darlehen.laufzeitende,
        )
        .join(Immobilie, Immobilie.id == darlehen.immobilie_id)
        .where(
            darlehen.laufzeit_beginn <= heute,
            or_(darlehen.laufzeitende.is_(None), darlehen.laufzeitende >= heute),
            darlehen.abgeloest_am.is_(None),
        )
    )
    if eigene_einheiten is None:
        return abfrage

    fremde_einheiten = ausdruecklich_finanzierte_einheiten().where(~darlehen_einheiten.c.einheit_id.in_(eigene_einheiten))
    return abfrage.where(eindeutige_zuordnung(), ~fremde_einheiten.exists())
