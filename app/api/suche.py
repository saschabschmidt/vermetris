"""Suche über die bereits freigegebenen Bestands- und Dokumentfelder."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import String, case, cast, func, literal, or_, select, union_all
from sqlalchemy.orm import Session

from app import zeitbasis
from app.db import get_db
from app.models import Darlehen, Einheit, Erwerb, Immobilie, Mieter, Mietvertrag, MietvertragPartei
from app.models_extensions import Dokument
from app.zugriff import bestand_lesen
from app.zugriff_bestand import aktuelle_objekte
from app.zugriff_dokumente import sichtbare_dokumente
from app.zugriff_zeit import eigentuemer_benutzer_id

router = APIRouter(tags=["suche"])


class SucheIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
    limit: int = Field(20, ge=1, le=50)
    offset: int = Field(0, ge=0, le=2**63 - 1)


class Suchtreffer(BaseModel):
    art: Literal["objekt", "einheit", "vertrag", "erwerb", "darlehen", "dokument"]
    id: int
    titel: str
    hinweis: str


def _suchfeld(feld):
    # SQLite lower() verarbeitet standardmäßig nur ASCII.
    for gross, klein in (("Ä", "ä"), ("Ö", "ö"), ("Ü", "ü"), ("ẞ", "ß")):
        feld = func.replace(feld, gross, klein)
    return func.lower(feld)


def _wortfilter(worte, *felder):
    suchfelder = [_suchfeld(feld) for feld in felder]
    return [
        or_(*(feld.contains(wort, autoescape=True) for feld in suchfelder))
        for wort in worte
    ]


def _verwaltungstreffer(worte):
    """Mietverträge nach Mietern, Erwerbe und Darlehen: nur für die Verwaltung, nie für Eigentümer."""
    parteien = (
        select(MietvertragPartei.mietvertrag_id, (Mieter.vorname + " " + Mieter.nachname).label("name"))
        .join(Mieter, Mieter.id == MietvertragPartei.mieter_id)
        .order_by(MietvertragPartei.mietvertrag_id, MietvertragPartei.reihenfolge)
        .subquery()
    )
    # Alle Parteien eines Vertrags zusammen, damit er auch bei mehreren Mietern nur einmal erscheint.
    namen = (
        select(parteien.c.mietvertrag_id, func.aggregate_strings(parteien.c.name, ", ").label("namen"))
        .group_by(parteien.c.mietvertrag_id)
        .subquery()
    )
    bezeichnung = func.coalesce(func.nullif(Einheit.bezeichnung, ""), Einheit.typ)
    vertraege = (
        select(
            literal(2), literal("vertrag"), Mietvertrag.id, namen.c.namen,
            case((Mietvertrag.enddatum < zeitbasis.heute(), "Früherer Mietvertrag"), else_="Mietvertrag")
            + " · " + bezeichnung + " · " + Immobilie.name,
        )
        .join(namen, namen.c.mietvertrag_id == Mietvertrag.id)
        .join(Einheit, Einheit.id == Mietvertrag.einheit_id)
        .join(Immobilie, Immobilie.id == Einheit.immobilie_id)
        .where(*_wortfilter(worte, namen.c.namen))
    )
    iso = cast(Erwerb.datum, String)
    datum = func.substr(iso, 9, 2) + "." + func.substr(iso, 6, 2) + "." + func.substr(iso, 1, 4)
    erwerbe = select(
        literal(3), literal("erwerb"), Erwerb.id,
        func.coalesce(func.nullif(Erwerb.bezeichnung, ""), "Erwerb"), literal("Erwerb · ") + datum,
    ).where(*_wortfilter(worte, Erwerb.bezeichnung, datum))
    darlehen = (
        select(
            literal(4), literal("darlehen"), Darlehen.id, Darlehen.kreditgeber,
            literal("Darlehen · ") + func.coalesce(func.nullif(Erwerb.bezeichnung, ""), Immobilie.name),
        )
        .join(Immobilie, Immobilie.id == Darlehen.immobilie_id)
        .outerjoin(Erwerb, Erwerb.id == Darlehen.erwerb_id)
        .where(*_wortfilter(worte, Darlehen.kreditgeber))
    )
    return [vertraege, erwerbe, darlehen]


@router.post("/suche", dependencies=[bestand_lesen], response_model=list[Suchtreffer])
def suche(payload: SucheIn, request: Request, db: Session = Depends(get_db)):
    # Suchtexte stehen im Request-Body, damit sie nicht in der URL protokolliert werden.
    worte = payload.text.lower().split()
    scope = aktuelle_objekte(request)
    objekte = select(
        literal(0).label("rang"), literal("objekt").label("art"), Immobilie.id.label("id"),
        Immobilie.name.label("titel"), Immobilie.adresse.label("hinweis"),
    ).where(*_wortfilter(worte, Immobilie.name, Immobilie.adresse))
    einheiten = select(
        literal(1), literal("einheit"), Einheit.id,
        func.coalesce(func.nullif(Einheit.bezeichnung, ""), Einheit.typ),
        Immobilie.name + func.coalesce(literal(" · ") + Einheit.adresse, ""),
    ).join(Immobilie, Immobilie.id == Einheit.immobilie_id).where(
        *_wortfilter(worte, Einheit.bezeichnung, Einheit.typ, Immobilie.name, Einheit.adresse),
    )
    if scope is not None:
        objekte = objekte.where(Immobilie.id.in_(scope))
        einheiten = einheiten.where(Einheit.immobilie_id.in_(scope))
    dokumente = sichtbare_dokumente(db, eigentuemer_benutzer_id(request)).with_entities(
        literal(5), literal("dokument"), Dokument.id, Dokument.dateiname, Dokument.kategorie,
    ).filter(*_wortfilter(worte, Dokument.dateiname, Dokument.kategorie))
    verwaltung = _verwaltungstreffer(worte) if scope is None else []
    treffer = union_all(objekte, einheiten, *verwaltung, dokumente.statement).subquery()
    abfrage = (
        select(treffer.c.art, treffer.c.id, treffer.c.titel, treffer.c.hinweis)
        .order_by(treffer.c.rang, _suchfeld(treffer.c.titel), treffer.c.id)
        .offset(payload.offset).limit(payload.limit)
    )
    return db.execute(abfrage).mappings().all()
