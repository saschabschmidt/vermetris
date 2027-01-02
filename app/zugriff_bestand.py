"""DB-Filter und Feldfreigaben für den aktuellen Objektbestand."""


from fastapi import Request
from sqlalchemy import Select, func, or_, select

from app import zeitbasis
from app.models import Einheit, Immobilie
from app.models_auth import BenutzerEigentuemer
from app.models_extensions import EigentumsAnteil
from app.schemas import Einheit as EinheitSchema, Immobilie as ImmobilieSchema
from app.zugriff_zeit import aktive_zuordnung, eigentuemer_benutzer_id


def aktuelle_objekte(request: Request) -> Select[tuple[int]] | None:
    """Admin hat Vollzugriff. Eigentümer erhalten eine Teilabfrage für ihren aktuellen Bestand."""
    einheiten = aktuell_eigene_einheiten(request)
    return einheiten.with_only_columns(Einheit.immobilie_id) if einheiten is not None else None


def aktuelle_eigene_einheiten_ids(benutzer_id: int | None) -> Select[tuple[int]] | None:
    """Nur Einheiten mit aktueller direkter Beteiligung und freigegebenem Stichtag."""
    if benutzer_id is None:
        return None

    heute = zeitbasis.heute()
    zuordnung = BenutzerEigentuemer
    anteil = EigentumsAnteil
    return (
        select(Einheit.id)
        .select_from(zuordnung)
        .join(anteil, anteil.eigentuemer_id == zuordnung.eigentuemer_id)
        .join(Einheit, Einheit.id == anteil.einheit_id)
        .where(
            *aktive_zuordnung(benutzer_id, heute),
            or_(zuordnung.daten_ab.is_(None), zuordnung.daten_ab <= heute),
            or_(zuordnung.daten_bis.is_(None), zuordnung.daten_bis >= heute),
            anteil.gueltig_ab <= heute,
            or_(anteil.gueltig_bis.is_(None), anteil.gueltig_bis >= heute),
            anteil.zaehler > 0,
            anteil.nenner > 0,
        )
    )


def aktuell_eigene_einheiten(request: Request) -> Select[tuple[int]] | None:
    return aktuelle_eigene_einheiten_ids(eigentuemer_benutzer_id(request))


def bestandszeilen(sichtbare_objekte: Select[tuple[int]] | None):
    """Je Einheit eine Zeile im sichtbaren Objektbestand, auch Objekte ohne Einheiten."""
    abfrage = select(
        Immobilie.id.label("objekt_id"), Immobilie.name.label("objekt"),
        func.coalesce(Einheit.adresse, Immobilie.adresse).label("adresse"),
        Einheit.id.label("einheit_id"), Einheit.bezeichnung.label("einheit"), Einheit.typ,
    ).outerjoin(Einheit, Einheit.immobilie_id == Immobilie.id)
    if sichtbare_objekte is not None:
        abfrage = abfrage.where(Immobilie.id.in_(sichtbare_objekte))
    return abfrage


def objektfelder(objekt: Immobilie) -> ImmobilieSchema:
    return ImmobilieSchema(
        id=objekt.id, name=objekt.name, adresse=objekt.adresse,
        bundesland=objekt.bundesland, flurstueck=objekt.flurstueck,
        baujahr=objekt.baujahr, grundstuecksflaeche=float(objekt.grundstuecksflaeche) if objekt.grundstuecksflaeche is not None else None,
    )


def einheitsfelder(einheit: Einheit) -> EinheitSchema:
    return EinheitSchema(
        id=einheit.id, immobilie_id=einheit.immobilie_id, typ=einheit.typ,
        bezeichnung=einheit.bezeichnung, nummer_im_haus=einheit.nummer_im_haus, adresse=einheit.adresse, flaeche=einheit.flaeche,
        zimmeranzahl=einheit.zimmeranzahl, mea_zaehler=einheit.mea_zaehler, mea_nenner=einheit.mea_nenner,
    )
