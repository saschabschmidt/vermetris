"""Tatsächlich gezahlte Darlehensraten (Ist), Aufteilung und Vergleich mit dem Plan."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, PositiveInt, StringConstraints
from sqlalchemy.orm import Session

from app import zeitbasis
from app.api.auth import admin_aenderung
from app.db import get_db
from app.geld import auf_cent
from app.models import Darlehen
from app.models_auth import DarlehenszahlungFreigabe
from app.models_extensions import DarlehensZahlung
from app.schemas import DarlehensIstPlan, DarlehensZahlungAufteilung, DarlehensZahlungIn, DarlehensZahlungRead
from app.services import darlehen_ist as di
from app.services.audit import protokollieren, sicherheit_protokollieren

from app.zugriff import eigentuemer_lesen, nur_admin
from app.zugriff_darlehenszahlungen import eindeutig_gebuchte_zahlungen, sichtbare_zahlungen, zahlungsbindung
from app.zugriff_zeit import eigentuemer_benutzer_id

router = APIRouter(prefix="/finanzierung", tags=["finanzierung"])


def _darlehen(db: Session, darlehen_id: int) -> Darlehen:
    d = db.get(Darlehen, darlehen_id)
    if d is None:
        raise HTTPException(status_code=404, detail="Darlehen nicht gefunden")
    return d


def _zahlung(db: Session, zahlung_id: int) -> DarlehensZahlung:
    z = db.get(DarlehensZahlung, zahlung_id)
    if z is None:
        raise HTTPException(status_code=404, detail="Ist-Zahlung nicht gefunden")
    return z


def _aufteilung_pruefen(betrag: Decimal, zinsen: Optional[float], tilgung: Optional[float]) -> tuple[Optional[Decimal], Optional[Decimal]]:
    if zinsen is None and tilgung is None:
        return None, None
    if zinsen is None or tilgung is None:
        raise HTTPException(status_code=422, detail="Bitte Zins und Tilgung angeben (oder beide leer lassen).")
    z, t = auf_cent(zinsen), auf_cent(tilgung)
    if z < 0 or t < 0 or z + t != betrag:
        raise HTTPException(status_code=422, detail="Zins und Tilgung müssen zusammen die gezahlte Rate ergeben.")
    return z, t


def _monat_serster(monat: Optional[date]) -> Optional[date]:
    if monat is not None and monat.day != 1:
        raise HTTPException(status_code=422, detail="Bitte den Ratenmonat als Monatsersten angeben.")
    return monat


def _lesen(db: Session, z: DarlehensZahlung) -> dict:
    return di.zahlung_lesen(z, di.plan_monat(db.get(Darlehen, z.darlehen_id), di.monat_der(z), tag=di.stichtag(z)))


class DarlehenszahlungsfreigabeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    einheit_ids: list[PositiveInt] = Field(min_length=1)
    grundlage: Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=2000)]


class EigeneDarlehenszahlung(BaseModel):
    darlehen_id: int
    datum: date
    betrag: Decimal


@router.get("/eigene-darlehenszahlungen", dependencies=[eigentuemer_lesen], response_model=list[EigeneDarlehenszahlung])
def eigene_darlehenszahlungen(request: Request, von: date, bis: date, db: Session = Depends(get_db)):
    if von > bis or bis > zeitbasis.heute():
        raise HTTPException(422, "Der Zeitraum muss geordnet sein und spätestens heute enden.")
    return list(sichtbare_zahlungen(db, eigentuemer_benutzer_id(request), von, bis))


@router.post("/ist-zahlungen/{zahlung_id}/eigentuemer-freigabe", dependencies=[nur_admin], status_code=204)
def freigeben(zahlung_id: int, payload: DarlehenszahlungsfreigabeIn, request: Request, db: Session = Depends(get_db)):
    admin_id = admin_aenderung(db, request)
    _zahlung(db, zahlung_id)
    q = eindeutig_gebuchte_zahlungen(zeitbasis.heute()).where(DarlehensZahlung.id == zahlung_id)
    zeile = db.execute(q).unique().one_or_none()
    if zeile is None or sorted(payload.einheit_ids) != zeile[1].einheit_ids:
        raise HTTPException(422, "Die Freigabe braucht eine gebuchte Zahlung und genau ihre eindeutig zugeordneten Einheiten.")
    zahlung, darlehen = zeile
    bindung = zahlungsbindung(zahlung, darlehen)
    freigabe = db.get(DarlehenszahlungFreigabe, zahlung_id)
    if freigabe is None:
        freigabe = DarlehenszahlungFreigabe(zahlung_id=zahlung_id)
        db.add(freigabe)
    elif freigabe.widerrufen_am is None and freigabe.bindung == bindung and freigabe.grundlage == payload.grundlage:
        db.commit()
        return
    freigabe.bindung, freigabe.grundlage = bindung, payload.grundlage
    freigabe.erteilt_von, freigabe.erstellt_am = admin_id, zeitbasis.jetzt()
    freigabe.widerrufen_am = None
    sicherheit_protokollieren(db, "darlehenszahlung_freigegeben", ziel=zahlung_id, akteur=admin_id)
    db.commit()


@router.post("/ist-zahlungen/{zahlung_id}/eigentuemer-freigabe/widerrufen", dependencies=[nur_admin], status_code=204)
def freigabe_widerrufen(zahlung_id: int, request: Request, db: Session = Depends(get_db)):
    admin_id = admin_aenderung(db, request)
    freigabe = db.get(DarlehenszahlungFreigabe, zahlung_id)
    if freigabe is None:
        raise HTTPException(404, "Freigabe nicht gefunden.")
    if freigabe.widerrufen_am is None:
        freigabe.widerrufen_am = zeitbasis.jetzt()
        sicherheit_protokollieren(db, "darlehenszahlung_freigabe_widerrufen", ziel=zahlung_id, akteur=admin_id)
    db.commit()


@router.get("/darlehen/{darlehen_id}/ist-zahlungen", dependencies=[nur_admin], response_model=List[DarlehensZahlungRead])
def liste(darlehen_id: int, jahr: Optional[int] = None, db: Session = Depends(get_db)):
    d = _darlehen(db, darlehen_id)
    q = db.query(DarlehensZahlung).filter(DarlehensZahlung.darlehen_id == d.id)
    if jahr is not None:
        q = q.filter(DarlehensZahlung.datum >= date(jahr, 1, 1), DarlehensZahlung.datum <= date(jahr, 12, 31))
    from app.services import darlehensplan

    zahlungen = q.order_by(DarlehensZahlung.datum.desc(), DarlehensZahlung.id.desc()).all()
    # Der Ratenmonat kann nach dem Jahr der Zahlung liegen (Januarrate, Ende Dezember gezahlt)
    bis_jahr = max([jahr or zeitbasis.heute().year, *(di.monat_der(z).year for z in zahlungen)])
    plan = darlehensplan.berechnen(d, bis=date(bis_jahr, 12, 31))
    return [di.zahlung_lesen(z, di.plan_monat(d, di.monat_der(z), plan, tag=di.stichtag(z))) for z in zahlungen]


@router.post("/darlehen/{darlehen_id}/ist-zahlungen", dependencies=[nur_admin], response_model=DarlehensZahlungRead, status_code=201)
def anlegen(darlehen_id: int, payload: DarlehensZahlungIn, db: Session = Depends(get_db)):
    """Ist-Zahlung von Hand (z. B. ohne Bankimport). Aus Bankumsätzen entstehen sie über die Zuordnung „Darlehensrate“."""
    d = _darlehen(db, darlehen_id)
    betrag = auf_cent(payload.betrag)
    zinsen, tilgung = _aufteilung_pruefen(betrag, payload.zinsen, payload.tilgung)
    z = DarlehensZahlung(darlehen_id=d.id, datum=payload.datum, ratenmonat=_monat_serster(payload.ratenmonat), betrag=betrag, zinsen=zinsen, tilgung=tilgung,
                         aufteilung="manuell" if zinsen is not None else None, quelle="manuell",
                         notiz=(payload.notiz or "").strip() or None, erstellt_am=zeitbasis.jetzt())
    db.add(z)
    db.commit()
    db.refresh(z)
    return _lesen(db, z)


@router.patch("/ist-zahlungen/{zahlung_id}", dependencies=[nur_admin], response_model=DarlehensZahlungRead)
def aufteilen(
    zahlung_id: int, payload: DarlehensZahlungAufteilung, request: Request, db: Session = Depends(get_db),
):
    """Zins und Tilgung eintragen (beide leer = Aufteilung entfernen), mit `aus_plan` die Aufteilung des Plans
    übernehmen oder den Ratenmonat nachträglich ändern."""
    admin_aenderung(db, request)
    z = _zahlung(db, zahlung_id)
    vorher = {"zinsen": z.zinsen, "tilgung": z.tilgung, "ratenmonat": z.ratenmonat}
    hinweis = None
    neuer_monat = _monat_serster(payload.ratenmonat)
    if neuer_monat is not None and neuer_monat != z.ratenmonat:
        if z.aufteilung == "plan":
            # Aus dem alten Monat übernommene Aufteilung neu aus dem Plan des neuen Monats übernehmen
            p = di.plan_monat(db.get(Darlehen, z.darlehen_id), neuer_monat)
            if p is None:
                z.zinsen, z.tilgung, z.aufteilung = None, None, None
            elif p["rate"] != auf_cent(z.betrag):
                raise HTTPException(status_code=422, detail="Im neuen Ratenmonat weicht die Planrate vom gezahlten Betrag ab; "
                                                            "die Aufteilung bitte selbst eintragen.")
            else:
                z.zinsen, z.tilgung = auf_cent(p["zinsen"]), auf_cent(p["tilgung"])
        elif z.aufteilung == "manuell":
            hinweis = "Manuelle Aufteilung bleibt unverändert; bitte prüfen, ob sie zum neuen Ratenmonat passt."
        z.ratenmonat = neuer_monat
        protokollieren(db, _Snapshot(z, vorher), "korrigiert", "Ratenmonat der Ist-Zahlung geändert",
                       {"ratenmonat": str(z.ratenmonat)})
    # Ohne Aufteilungsfelder im Payload (z. B. nur Ratenmonat oder Notiz) bleibt die
    # Aufteilung unverändert; explicit null/null entfernt sie wie bisher.
    felder = payload.model_fields_set
    if payload.aus_plan or "zinsen" in felder or "tilgung" in felder:
        if payload.aus_plan:
            p = di.plan_monat(db.get(Darlehen, z.darlehen_id), di.monat_der(z), tag=di.stichtag(z))
            if p is None:
                raise HTTPException(status_code=422, detail="Für diesen Monat gibt es keine Rate im Plan.")
            if p["rate"] != auf_cent(z.betrag):
                raise HTTPException(status_code=422, detail="Die gezahlte Rate weicht vom Plan ab; die Aufteilung bitte selbst eintragen.")
            z.zinsen, z.tilgung, z.aufteilung = auf_cent(p["zinsen"]), auf_cent(p["tilgung"]), "plan"
        else:
            zinsen, tilgung = _aufteilung_pruefen(auf_cent(z.betrag), payload.zinsen, payload.tilgung)
            z.zinsen, z.tilgung, z.aufteilung = zinsen, tilgung, ("manuell" if zinsen is not None else None)
    if payload.notiz is not None:
        z.notiz = payload.notiz.strip() or None
    if vorher["zinsen"] is not None:
        protokollieren(db, _Snapshot(z, vorher), "korrigiert", "Aufteilung der Ist-Zahlung geändert",
                       {"zinsen": z.zinsen, "tilgung": z.tilgung})
    db.commit()
    db.refresh(z)
    ergebnis = _lesen(db, z)
    ergebnis["hinweis"] = hinweis
    return ergebnis


class _Snapshot:
    """Stand vor der Änderung für das Audit-Protokoll."""
    __tablename__ = "darlehenszahlungen"

    def __init__(self, z: DarlehensZahlung, vorher: dict):
        self.id, self.darlehen_id, self.datum, self.betrag = z.id, z.darlehen_id, z.datum, z.betrag
        self.zinsen, self.tilgung, self.quelle, self.notiz = vorher["zinsen"], vorher["tilgung"], z.quelle, z.notiz
        self.ratenmonat = vorher["ratenmonat"]


@router.delete("/ist-zahlungen/{zahlung_id}", dependencies=[nur_admin], status_code=204)
def loeschen(zahlung_id: int, db: Session = Depends(get_db)):
    z = _zahlung(db, zahlung_id)
    if z.quelle == "bank":
        raise HTTPException(status_code=409, detail="Diese Zahlung stammt aus einem Bankumsatz. Bitte unter „Bankumsätze“ die Zuordnung stornieren.")
    if z.gruppenbuchung is not None:
        # Teil einer Gruppenrate: alle Teile gemeinsam entfernen
        teile = db.query(DarlehensZahlung).filter(DarlehensZahlung.gruppenbuchung == z.gruppenbuchung).order_by(DarlehensZahlung.id).all()
        for teil in teile:
            protokollieren(db, teil, "geloescht", "Gruppenrate von Hand entfernt (alle Teile)")
            db.delete(teil)
    else:
        protokollieren(db, z, "geloescht", "Ist-Zahlung von Hand entfernt")
        db.delete(z)
    db.commit()


@router.get("/darlehen/{darlehen_id}/ist-plan", dependencies=[nur_admin], response_model=DarlehensIstPlan)
def ist_plan(darlehen_id: int, jahr: Optional[int] = None, db: Session = Depends(get_db)):
    """Gezahlte Raten je Monat gegen den Plan, mit Hinweisen auf fehlende Monate und Abweichungen."""
    return di.ist_plan(db, _darlehen(db, darlehen_id), jahr or zeitbasis.heute().year)
