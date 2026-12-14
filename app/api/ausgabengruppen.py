"""Verknüpfte Ausgaben und Vorlagen (E2)."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app import zeitbasis
from app.api.ausgaben import _loeschen
from app.db import get_db, sqlite_schreibsperre
from app.models import Ausgabe, AusgabeGruppe
from app.models_extensions import BankZuordnung
from app.schemas import EntgeltGrundlage, Turnus
from app.services import ausgabengruppen as gruppen, kostenserien
from app.services.kostentermine import termine
from app.zugriff import nur_admin

router = APIRouter(tags=["ausgabengruppen"], dependencies=[nur_admin])

Grundlage = Literal["bescheid", "grundsteuerwertbescheid", "flaeche", "mea", "gleich", "schaetzung"]
Geldbetrag = Annotated[Decimal, Field(max_digits=12, decimal_places=2)]


class GruppenPosition(BaseModel):
    einheit_id: int
    kategorie: str
    eigene_kategorie_id: int | None = None
    umlagefaehig: bool | None = None
    text: str | None = None


class GruppenTeilIn(GruppenPosition):
    betrag: Geldbetrag | None = None
    quote: Decimal | None = Field(None, ge=0, le=100, decimal_places=12)
    model_config = ConfigDict(extra="forbid")


class GruppenTeilRead(GruppenPosition):
    einheit_id: int | None  # Historische Bankentgelte wurden je Objekt gespeichert.
    immobilie_id: int
    betrag: Decimal
    quote: Decimal | None
    umlagefaehig: bool


class GruppeIn(BaseModel):
    bezeichnung: str = Field(min_length=1, max_length=300)
    gesamtbetrag: Geldbetrag
    grundlage: Grundlage
    begruendung: str | None = None
    dokument_id: int | None = None
    lieferant: str | None = None
    teile: list[GruppenTeilIn] = Field(min_length=2)
    model_config = ConfigDict(extra="forbid")


class AusgabengruppeIn(GruppeIn):
    datum: date
    bezahlt_am: date | None = None
    rechnungsnummer: str | None = None
    beschreibung: str | None = None
    leistung_von: date | None = None
    leistung_bis: date | None = None


class VorlagengruppeIn(GruppeIn):
    bankkonto_id: int | None = None
    turnus: Turnus
    erster_termin: date
    letzter_termin: date | None = None


class GruppenUebersicht(BaseModel):
    id: int
    bezeichnung: str
    gesamtbetrag: Decimal
    einheiten_anzahl: int


class AusgabengruppeUebersicht(GruppenUebersicht):
    datum: date
    bankrest: Decimal


class VorlagengruppeUebersicht(GruppenUebersicht):
    turnus: Turnus
    erster_termin: date
    letzter_termin: date | None


class GruppeRead(GruppenUebersicht):
    grundlage: Grundlage
    begruendung: str | None
    dokument_id: int | None
    lieferant: str | None
    teile: list[GruppenTeilRead]
    erstellt_am: datetime
    aktualisiert_am: datetime


class AusgabengruppeRead(GruppeRead):
    datum: date
    bezahlt_am: date | None
    rechnungsnummer: str | None
    beschreibung: str | None
    leistung_von: date | None
    leistung_bis: date | None


class VorlagengruppeRead(GruppeRead):
    bankkonto_id: int | None = None
    turnus: Turnus
    erster_termin: date
    letzter_termin: date | None


class VorschlagIn(BaseModel):
    gesamtbetrag: Geldbetrag
    grundlage: EntgeltGrundlage
    einheit_ids: list[int] = Field(min_length=2)
    model_config = ConfigDict(extra="forbid")


class TerminIn(BaseModel):
    termin: date
    model_config = ConfigDict(extra="forbid")


def _kopf(g: AusgabeGruppe, anzahl: int) -> dict:
    return {"id": g.id, "bezeichnung": g.bezeichnung, "gesamtbetrag": g.gesamtbetrag, "einheiten_anzahl": anzahl}


def _lesen(g: AusgabeGruppe, *, vorlage: bool = False) -> dict:
    teile = g.vorlagen if vorlage else g.ausgaben
    felder = ("turnus", "erster_termin", "letzter_termin") if vorlage else (
        "datum", "bezahlt_am", "rechnungsnummer", "beschreibung", "leistung_von", "leistung_bis",
    )
    kopf = teile[0]
    daten = {feld: getattr(kopf, feld) for feld in (*felder, "lieferant")}
    if vorlage:
        daten["bankkonto_id"] = g.bankkonto_id
    elif any(a.bezahlt_am != kopf.bezahlt_am for a in teile):
        daten["bezahlt_am"] = None
    return {
        **_kopf(g, len(teile)), **daten, "grundlage": g.grundlage, "begruendung": g.begruendung,
        "dokument_id": g.dokument_id, "erstellt_am": g.erstellt_am, "aktualisiert_am": g.aktualisiert_am,
        "teile": [{
            "einheit_id": t.einheit_id, "immobilie_id": t.immobilie_id, "quote": g.quoten.get(str(t.einheit_id)),
            **gruppen.positionsdaten(t.positionen[0]),
        } for t in teile],
    }


def _aufloesen(db: Session, g: AusgabeGruppe, *, vorlage: bool = False) -> None:
    if g.dokument_id is not None:
        raise HTTPException(409, "Bitte den zugeordneten Beleg vor dem Auflösen aus der Gruppe entfernen.")
    if vorlage:
        for v in g.vorlagen:
            gruppen.vorlagenteil_loeschen(db, v)
    else:
        for a in g.ausgaben:
            _loeschen(db, a)
    db.flush()
    db.delete(g)
    db.commit()


@router.get("/ausgabengruppen", response_model=list[AusgabengruppeUebersicht])
def ausgabengruppen(db: Session = Depends(get_db)):
    bankbetraege = (
        select(Ausgabe.gruppe_id, func.sum(BankZuordnung.betrag).label("summe"))
        .join(BankZuordnung, BankZuordnung.ausgabe_id == Ausgabe.id)
        .where(Ausgabe.gruppe_id.is_not(None), BankZuordnung.status == "bestaetigt")
        .group_by(Ausgabe.gruppe_id).subquery()
    )
    gruppenliste = db.execute(
        select(AusgabeGruppe, bankbetraege.c.summe)
        .outerjoin(bankbetraege, bankbetraege.c.gruppe_id == AusgabeGruppe.id)
        .where(AusgabeGruppe.ist_vorlage.is_(False))
        .options(selectinload(AusgabeGruppe.ausgaben)).order_by(AusgabeGruppe.id.desc())
    )
    return [{
        **_kopf(g, len(g.ausgaben)), "datum": g.ausgaben[0].datum, "bankrest": g.gesamtbetrag - (bankbetrag or 0),
    } for g, bankbetrag in gruppenliste]


@router.post("/ausgabengruppen", response_model=AusgabengruppeRead, status_code=201)
def ausgabengruppe_anlegen(payload: AusgabengruppeIn, db: Session = Depends(get_db)):
    sqlite_schreibsperre(db)
    g = AusgabeGruppe(ist_vorlage=False, erstellt_am=zeitbasis.jetzt())
    gruppen.setzen(db, g, payload)
    db.commit()
    return _lesen(g)


@router.post("/ausgabengruppen/vorschlag", response_model=dict[int, Decimal])
def aufteilung_vorschlagen(payload: VorschlagIn, db: Session = Depends(get_db)):
    return gruppen.vorschlag(gruppen.einheiten(db, payload.einheit_ids), payload.grundlage, payload.gesamtbetrag)


@router.get("/ausgabengruppen/{gruppe_id}", response_model=AusgabengruppeRead)
def ausgabengruppe_lesen(gruppe_id: int, db: Session = Depends(get_db)):
    return _lesen(gruppen.gruppe(db, gruppe_id))


@router.put("/ausgabengruppen/{gruppe_id}", response_model=AusgabengruppeRead)
def ausgabengruppe_aendern(gruppe_id: int, payload: AusgabengruppeIn, db: Session = Depends(get_db)):
    g = gruppen.gruppe(db, gruppe_id, sperren=True)
    gruppen.setzen(db, g, payload)
    db.commit()
    return _lesen(g)


@router.delete("/ausgabengruppen/{gruppe_id}", status_code=204)
def ausgabengruppe_loeschen(gruppe_id: int, db: Session = Depends(get_db)):
    _aufloesen(db, gruppen.gruppe(db, gruppe_id, sperren=True))


@router.get("/vorlagengruppen", response_model=list[VorlagengruppeUebersicht])
def vorlagengruppen(db: Session = Depends(get_db)):
    gruppenliste = db.scalars(select(AusgabeGruppe).where(AusgabeGruppe.ist_vorlage.is_(True))
                             .options(selectinload(AusgabeGruppe.vorlagen)).order_by(AusgabeGruppe.bezeichnung))
    return [{
        **_kopf(g, len(g.vorlagen)), "turnus": g.vorlagen[0].turnus, "erster_termin": g.vorlagen[0].erster_termin,
        "letzter_termin": g.vorlagen[0].letzter_termin,
    } for g in gruppenliste]


@router.post("/vorlagengruppen", response_model=VorlagengruppeRead, status_code=201)
def vorlagengruppe_anlegen(payload: VorlagengruppeIn, anlage_id: UUID | None = None, db: Session = Depends(get_db)):
    sqlite_schreibsperre(db)
    if anlage_id:
        bestand = db.query(AusgabeGruppe).filter_by(ist_vorlage=True, anlage_id=str(anlage_id)).one_or_none()
        if bestand is not None:
            daten = _lesen(bestand, vorlage=True)
            db.commit()
            return daten
    g = AusgabeGruppe(ist_vorlage=True, erstellt_am=zeitbasis.jetzt(), anlage_id=str(anlage_id) if anlage_id else None)
    _vorlagengruppe_setzen(db, g, payload)
    db.commit()
    return _lesen(g, vorlage=True)


@router.get("/vorlagengruppen/{gruppe_id}", response_model=VorlagengruppeRead)
def vorlagengruppe_lesen(gruppe_id: int, db: Session = Depends(get_db)):
    return _lesen(gruppen.gruppe(db, gruppe_id, vorlage=True), vorlage=True)


def _vorlagengruppe_setzen(db: Session, g: AusgabeGruppe, payload: VorlagengruppeIn) -> None:
    if "bankkonto_id" in payload.model_fields_set:
        g.bankkonto_id = payload.bankkonto_id
    if g.bankkonto_id is not None:
        kostenserien.konto_pruefen(db, g.bankkonto_id, {t.einheit_id for t in payload.teile})
    gruppen.setzen(db, g, payload)


@router.put("/vorlagengruppen/{gruppe_id}", response_model=VorlagengruppeRead)
def vorlagengruppe_aendern(gruppe_id: int, payload: VorlagengruppeIn, db: Session = Depends(get_db)):
    g = gruppen.gruppe(db, gruppe_id, vorlage=True, sperren=True)
    _vorlagengruppe_setzen(db, g, payload)
    db.commit()
    return _lesen(g, vorlage=True)


@router.delete("/vorlagengruppen/{gruppe_id}", status_code=204)
def vorlagengruppe_loeschen(gruppe_id: int, db: Session = Depends(get_db)):
    _aufloesen(db, gruppen.gruppe(db, gruppe_id, vorlage=True, sperren=True), vorlage=True)


@router.post("/vorlagengruppen/{gruppe_id}/erfassen", response_model=AusgabengruppeRead, status_code=201)
def vorlagengruppe_erfassen(gruppe_id: int, payload: TerminIn, db: Session = Depends(get_db)):
    vg = gruppen.gruppe(db, gruppe_id, vorlage=True, sperren=True)
    termin = payload.termin
    if termin not in termine(vg.vorlagen[0], termin):
        raise HTTPException(422, "Das Datum ist kein Termin dieser Vorlagengruppe.")
    vorhanden = db.scalar(select(AusgabeGruppe).where(
        AusgabeGruppe.vorlage_gruppe_id == vg.id, AusgabeGruppe.vorlage_termin == termin,
    ))
    if vorhanden is not None:
        raise HTTPException(409, "Dieser Termin der Vorlagengruppe ist bereits erfasst.")
    daten = {e["termin"]: e for e in kostenserien.plan(db, vg.vorlagen[0], vg, termin, von=termin, mit_altbestand=True)}
    kostenserien.erfassen(db, vg.vorlagen[0], vg, daten, [termin], [])
    g = db.scalar(select(AusgabeGruppe).filter_by(vorlage_gruppe_id=vg.id, vorlage_termin=termin))
    db.commit()
    return _lesen(g)
