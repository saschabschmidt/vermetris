"""Erfassung vorhandener Betriebskostenabrechnungen am Mietvertrag."""

import re
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import zeitbasis
from app.db import get_db
from app.models import Mietvertrag
from app.models_betriebskosten import BetriebskostenAbrechnung, BetriebskostenAusgleich
from app.models_extensions import EigentumsAnteil
from app.schemas_betriebskosten import BerechnungIn, BerechnungSpeichern, BerechnungVorschau, Berechnungsstand, BerechnungsEntwurf
from app.services import betriebskosten as service, betriebskosten_berechnung, betriebskosten_vermieter
from app.zugriff import eigentuemer_lesen, nur_admin
from app.zugriff_zeit import eigentuemer_benutzer_id

router = APIRouter(prefix="/betriebskosten", tags=["betriebskosten"])
Geldfeld = Annotated[Decimal, Field(max_digits=12, decimal_places=2)]
PositiverBetrag = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]
Kostenbetrag = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
Beschreibung = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
Umfang = Literal["gesamt", "betriebskosten", "heizkosten"]


class GlasfaserIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    errichtet_am: date | None = None
    erhebung_von: date | None = None
    erhebung_bis: date | None = None
    betrag_jahr: Kostenbetrag | None = None
    betrag_gesamt: Kostenbetrag | None = None
    schon_umgelegt: bool | None = None
    modernisierungserhoehung: bool | None = None
    freie_anbieterwahl: bool | None = None
    nachweis: Beschreibung | None = None


class FassungIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    saldo: Geldfeld | None = None
    kosten: Kostenbetrag | None = None
    vorauszahlungen: Kostenbetrag | None = None
    nutzung_von: date | None = None
    nutzung_bis: date | None = None
    abrechnungsdatum: date | None = None
    versandt_am: date | None = None
    zugegangen_am: date | None = None
    faellig_am: date | None = None
    anschreiben_id: int | None = None
    abrechnung_dokument_id: int | None = None
    heizkosten_id: int | None = None
    zugangsnachweis_id: int | None = None
    glasfaser_beleg_id: int | None = None
    glasfaser: GlasfaserIn | None = None
    fehlende_belege: Beschreibung | None = None
    pruefvermerk: Beschreibung | None = None
    verspaetungsgrund: Beschreibung | None = None
    nur_zahlungshistorie: bool = False
    korrekturgrund: Beschreibung | None = None
    vermieter_id: int | None = None
    eigentumsuebergang: date | None = None
    vorschuss_neu: Kostenbetrag | None = None
    vorschuss_ab: date | None = None
    vorschuss_grund: Beschreibung | None = None


class AbrechnungIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    von: date
    bis: date
    umfang: Umfang = "gesamt"
    einheit_id: int | None = None
    fassung: FassungIn


class AbloesungIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    forderung_id: int
    betrag: PositiverBetrag


class UebernahmeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fassung_id: int
    abloesungen: list[AbloesungIn] = Field(default_factory=list)


class VorschussIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fassung_id: int


class AusgleichIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    art: Literal["nachzahlung", "erstattung", "aufrechnung"]
    datum: date
    betrag: PositiverBetrag
    zahlung_id: int | None = None
    gegen_forderung_id: int | None = None
    beleg_id: int | None = None
    notiz: Beschreibung | None = None
    aufrechnungslage_am: date | None = None


class AusgleichStornoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    grund: Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=2000)]


class AbloesungRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    forderung_id: int
    betrag: float
    wirksam_am: date
    aufgehoben_am: date | None


class FassungRead(FassungIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    nummer: int
    saldo: float
    kosten: float | None
    vorauszahlungen: float | None
    vorschuss_neu: float | None
    erstellt_am: datetime
    uebernommen_am: datetime | None
    kondition_id: int | None
    abloesungen: list[AbloesungRead]
    berechnung: Berechnungsstand | None = None


class Vorauszahlungsvorschlag(BaseModel):
    betrag: float | None
    hinweis: str | None


class OffeneVorauszahlung(BaseModel):
    id: int
    von: date
    bis: date
    betrag: float


class AusgleichRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    art: str
    datum: date
    betrag: float
    zahlung_id: int | None
    gegen_forderung_id: int | None
    beleg_id: int | None
    notiz: str | None
    aufrechnungslage_am: date | None
    storniert_am: datetime | None
    storno_grund: str | None


class SaldoVeraltet(BaseModel):
    jahr: int
    betrag: float


class TiteltilgungRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    vorgang_id: int
    bezeichnung: str
    betrag: float
    zuletzt_am: date


class ZustaendigkeitRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    vermieter: list[str]
    hinweis: str | None
    klaerung: str | None


class AbrechnungRead(BaseModel):
    id: int
    mietvertrag_id: int
    einheit_id: int
    von: date
    bis: date
    umfang: Umfang
    frist_am: date
    einwendungsfrist_am: date | None
    fassungen: list[FassungRead]
    ausgleiche: list[AusgleichRead]
    titeltilgungen: list[TiteltilgungRead]
    wirksame_fassung_id: int | None
    forderung_id: int | None
    offen: float | None
    eingang_buchbar: float
    herkunft: str
    abloesbar: list[OffeneVorauszahlung]
    hinweise: list[str]
    saldo_veraltet: SaldoVeraltet | None
    zustaendigkeit: ZustaendigkeitRead | None  # nur vor der Übernahme der letzten Fassung


class EigeneAbrechnungRead(BaseModel):
    id: int
    von: date
    bis: date
    umfang: Umfang
    saldo: float
    beleg_ids: list[int]


def _lesen(db: Session, a: BetriebskostenAbrechnung) -> AbrechnungRead:
    f = service.wirksame_fassung(a)
    letzte = a.fassungen[-1]
    return AbrechnungRead(
        id=a.id, mietvertrag_id=a.mietvertrag_id, einheit_id=a.einheit_id, von=a.von, bis=a.bis,
        umfang=a.umfang, frist_am=service.frist(a),
        einwendungsfrist_am=service.jahresfrist(letzte.zugegangen_am, a.einheit.immobilie.bundesland)
        if letzte.zugegangen_am else None,
        fassungen=[FassungRead.model_validate(fassung) for fassung in a.fassungen],
        ausgleiche=[AusgleichRead.model_validate(ausgleich) for ausgleich in a.ausgleiche],
        titeltilgungen=[TiteltilgungRead.model_validate(t) for t in service.titeltilgungen(a)],
        wirksame_fassung_id=f.id if f else None, forderung_id=a.forderung_id,
        offen=service.offen(a), eingang_buchbar=service.eingang_buchbar(a), herkunft=a.herkunft,
        abloesbar=[OffeneVorauszahlung(id=f.id, von=f.von, bis=f.bis, betrag=betrag)
                   for f, betrag in service.abloesbare_forderungen(a)],
        hinweise=service.offene_pruefpunkte(a, letzte),
        saldo_veraltet=(SaldoVeraltet(jahr=a.von.year, betrag=float(betrag))
                        if (betrag := service.saldo_veraltet(a)) is not None else None),
        zustaendigkeit=(ZustaendigkeitRead.model_validate(betriebskosten_vermieter.ermitteln(db, a, letzte))
                        if letzte.uebernommen_am is None else None),
    )


@router.get("/vertraege/{vertrag_id}", dependencies=[nur_admin], response_model=list[AbrechnungRead])
def liste(vertrag_id: int, db: Session = Depends(get_db)):
    return [_lesen(db, a) for a in db.scalars(select(BetriebskostenAbrechnung)
            .where(BetriebskostenAbrechnung.mietvertrag_id == vertrag_id)
            .order_by(BetriebskostenAbrechnung.bis.desc(), BetriebskostenAbrechnung.id.desc()))]


@router.get("/eigene", dependencies=[eigentuemer_lesen], response_model=list[EigeneAbrechnungRead])
def eigene(request: Request, vertrag_id: int | None = None, db: Session = Depends(get_db)):
    from app.zugriff_dokumente import sichtbare_dokumente
    from app.models_extensions import Dokument

    benutzer_id = eigentuemer_benutzer_id(request)
    sichtbar = {ident for ident, in sichtbare_dokumente(db, benutzer_id).with_entities(Dokument.id)}
    ergebnis = []
    abfrage = select(BetriebskostenAbrechnung).order_by(BetriebskostenAbrechnung.bis.desc())
    if vertrag_id is not None:
        abfrage = abfrage.where(BetriebskostenAbrechnung.mietvertrag_id == vertrag_id)
    for a in db.scalars(abfrage):
        f = service.wirksame_fassung(a)
        if f is None:
            continue
        einheiten = sorted(set(f.einheiten_ids) | set(a.mietvertrag.einheit_ids))
        if benutzer_id is not None and not service.umfasst(db, benutzer_id, einheiten, f.nutzung_von, f.nutzung_bis):
            continue
        belege = {getattr(f, feld) for feld in service.DOKUMENTFELDER} & sichtbar
        ergebnis.append(EigeneAbrechnungRead(id=a.id, von=a.von, bis=a.bis, umfang=a.umfang, saldo=f.saldo, beleg_ids=sorted(belege)))
    return ergebnis


@router.post("/vertraege/{vertrag_id}", dependencies=[nur_admin], response_model=AbrechnungRead, status_code=201)
def anlegen(vertrag_id: int, payload: AbrechnungIn, db: Session = Depends(get_db)):
    a = service.anlegen(db, vertrag_id, **payload.model_dump())
    db.commit()
    return _lesen(db, a)


@router.get("/vertraege/{vertrag_id}/entwurf", dependencies=[nur_admin], response_model=BerechnungsEntwurf)
def entwurf(vertrag_id: int, db: Session = Depends(get_db)):
    """Vorbelegung für „Abrechnung erstellen“.

    - Zeitraum: Folgejahr der letzten Abrechnung der Einheit, sonst das Vorjahr. Der Abrechnungszeitraum bleibt
      der Kostenzeitraum (meist das Kalenderjahr); die Mietzeit darin (nutzung_von/bis) kürzt den Mieteranteil.
    - Anschrift des Mieters: Namen der Mietparteien und Anschrift der Einheit; Absender aus der letzten Abrechnung.
    - Zeilen der letzten Abrechnung derselben Einheit (auch eines früheren Mieters) ohne Beleg, Betrag und Zeitraum.
    """
    from app.services.vertragsparteien import namen_vertrag

    v = db.get(Mietvertrag, vertrag_id)
    if v is None:
        raise HTTPException(status_code=404, detail="Mietvertrag nicht gefunden.")
    einheiten = set(v.einheit_ids)
    fruehere = [a for a in db.scalars(select(BetriebskostenAbrechnung).order_by(BetriebskostenAbrechnung.bis.desc(), BetriebskostenAbrechnung.id.desc()))
                if a.einheit_id in einheiten or a.mietvertrag_id == v.id]
    mit_eingabe = next(((a, f) for a in fruehere for f in reversed(a.fassungen) if (f.berechnung or {}).get("eingabe")), None)
    if fruehere:
        letzte = fruehere[0]
        try:
            von, bis = letzte.von.replace(year=letzte.von.year + 1), letzte.bis.replace(year=letzte.bis.year + 1)
        except ValueError:  # 29.02.
            von, bis = date(letzte.von.year + 1, 3, 1), date(letzte.bis.year + 1, 2, 28)
    else:
        jahr = zeitbasis.heute().year - 1
        von, bis = date(jahr, 1, 1), date(jahr, 12, 31)
    nutzung_von, nutzung_bis = max(von, v.startdatum), min(bis, v.enddatum or bis)
    if nutzung_von > nutzung_bis:
        nutzung_von = nutzung_bis = None
    e = v.einheit
    ort = e.immobilie.adresse if e and e.immobilie else ""
    # Die Einheitsbezeichnung ist intern und gehört nicht in die Anschrift.
    # "Straße 1, 12345 Ort" wird zweizeilig wie im Briefkopf.
    ort = re.sub(r",\s*(?=\d{5}\b)", "\n", ort)
    anschrift = "\n".join(x for x in [namen_vertrag(v, nutzung_bis or bis), ort] if x)
    eingabe = (mit_eingabe[1].berechnung or {})["eingabe"] if mit_eingabe else {}
    absender = next((f.berechnung["eingabe"].get("absender", "") for a in fruehere for f in reversed(a.fassungen)
                     if (f.berechnung or {}).get("eingabe", {}).get("absender")), "")
    if not absender and e:
        # Ohne frühere Abrechnung: Name des Vermieters, d. h. der Eigentümer der Einheit am Ende des Zeitraums
        #. Anschrift ergänzt der Nutzer; Kontaktfelder sind freier Text.
        stichtag = nutzung_bis or bis
        anteile = db.scalars(select(EigentumsAnteil).where(
            EigentumsAnteil.einheit_id == e.id, EigentumsAnteil.gueltig_ab <= stichtag,
            (EigentumsAnteil.gueltig_bis.is_(None)) | (EigentumsAnteil.gueltig_bis >= stichtag),
        ).order_by(EigentumsAnteil.id))
        namen = list(dict.fromkeys(a.eigentuemer.name for a in anteile))
        absender = " und ".join(namen)
    zeilen = []
    for p in eingabe.get("positionen", []):
        einheit_id = p.get("einheit_id") if p.get("einheit_id") in einheiten else v.einheit_id
        zeilen.append({k: p.get(k) for k in ("quelle", "kategorie", "bezeichnung", "belegzeile", "umlagefaehig",
                                             "schluessel", "zaehler", "nenner", "fachvermerk")} | {"einheit_id": einheit_id})
    gleich = bool(mit_eingabe and mit_eingabe[0].mietvertrag_id == v.id)
    return BerechnungsEntwurf(
        von=von, bis=bis, nutzung_von=nutzung_von, nutzung_bis=nutzung_bis, empfaengeranschrift=anschrift,
        absender=absender, positionen=zeilen,
        umlagegrundlage=eingabe.get("umlagegrundlage", "") if gleich else "",
        heizung=eingabe.get("heizung", ""), waerme_pruefung="", zahlungsabgleich="",
        vorlage_von=mit_eingabe[0].von if mit_eingabe else None, vorlage_gleicher_vertrag=gleich,
    )


@router.get("/vertraege/{vertrag_id}/vorauszahlungsvorschlag", dependencies=[nur_admin], response_model=Vorauszahlungsvorschlag)
def vorauszahlungsvorschlag(vertrag_id: int, von: date, bis: date, umfang: Umfang = "gesamt",
                            nutzung_von: date | None = None, nutzung_bis: date | None = None,
                            abrechnungsdatum: date | None = None, db: Session = Depends(get_db)):
    vertrag = db.get(Mietvertrag, vertrag_id)
    if vertrag is None:
        raise HTTPException(404, "Mietvertrag nicht gefunden.")
    betrag, hinweis = service.vorauszahlungen_vorschlagen(
        vertrag, von, bis, umfang, nutzung_von=nutzung_von, nutzung_bis=nutzung_bis, abrechnungsdatum=abrechnungsdatum,
    )
    return Vorauszahlungsvorschlag(betrag=betrag, hinweis=hinweis)


@router.post("/vertraege/{vertrag_id}/vorschau", dependencies=[nur_admin], response_model=BerechnungVorschau)
def berechnung_vorschau(vertrag_id: int, payload: BerechnungIn, db: Session = Depends(get_db)):
    vertrag = db.get(Mietvertrag, vertrag_id)
    if vertrag is None:
        raise HTTPException(404, "Mietvertrag nicht gefunden.")
    return betriebskosten_berechnung.vorschau(db, vertrag, payload)


@router.post("/vertraege/{vertrag_id}/erstellen", dependencies=[nur_admin], response_model=AbrechnungRead, status_code=201)
def abrechnung_erstellen(vertrag_id: int, payload: BerechnungSpeichern, db: Session = Depends(get_db)):
    return _lesen(db, betriebskosten_berechnung.erstellen(db, vertrag_id, payload))


@router.post("/{abrechnung_id}/neu-berechnen", dependencies=[nur_admin], response_model=AbrechnungRead, status_code=201)
def abrechnung_neu_berechnen(abrechnung_id: int, payload: BerechnungSpeichern, db: Session = Depends(get_db)):
    a = service.abrechnung_lesen(db, abrechnung_id, sperren=True)
    return _lesen(db, betriebskosten_berechnung.erstellen(db, a.mietvertrag_id, payload, abrechnung=a))


@router.post("/{abrechnung_id}/fassungen", dependencies=[nur_admin], response_model=AbrechnungRead, status_code=201)
def fassung_anlegen(abrechnung_id: int, payload: FassungIn, db: Session = Depends(get_db)):
    a = service.abrechnung_lesen(db, abrechnung_id, sperren=True)
    service.neue_fassung(db, a, payload.model_dump())
    db.commit()
    return _lesen(db, a)


@router.post("/{abrechnung_id}/uebernehmen", dependencies=[nur_admin], response_model=AbrechnungRead)
def uebernehmen(abrechnung_id: int, payload: UebernahmeIn, db: Session = Depends(get_db)):
    zuordnungen = {e.forderung_id: e.betrag for e in payload.abloesungen}
    if len(zuordnungen) != len(payload.abloesungen):
        raise HTTPException(422, "Jede Vorauszahlung darf einmal zur Ablösung ausgewählt werden.")
    a = service.abrechnung_lesen(db, abrechnung_id, sperren=True)
    service.uebernehmen(db, a, payload.fassung_id, zuordnungen)
    db.commit()
    return _lesen(db, a)


@router.post("/{abrechnung_id}/vorauszahlung", dependencies=[nur_admin], response_model=AbrechnungRead)
def vorschuss_bestaetigen(abrechnung_id: int, payload: VorschussIn, db: Session = Depends(get_db)):
    a = service.abrechnung_lesen(db, abrechnung_id, sperren=True)
    service.vorschuss_bestaetigen(db, a, payload.fassung_id)
    db.commit()
    return _lesen(db, a)


@router.post("/{abrechnung_id}/ausgleiche", dependencies=[nur_admin], response_model=AbrechnungRead, status_code=201)
def ausgleichen(abrechnung_id: int, payload: AusgleichIn, db: Session = Depends(get_db)):
    a = service.abrechnung_lesen(db, abrechnung_id, sperren=True)
    service.ausgleichen(db, a, **payload.model_dump())
    db.commit()
    return _lesen(db, a)


@router.post("/ausgleiche/{ausgleich_id}/stornieren", dependencies=[nur_admin], response_model=AbrechnungRead)
def ausgleich_stornieren(ausgleich_id: int, payload: AusgleichStornoIn, db: Session = Depends(get_db)):
    ausgleich = db.get(BetriebskostenAusgleich, ausgleich_id)
    if ausgleich is None:
        raise HTTPException(404, "Ausgleich nicht gefunden.")
    service.stornieren(db, ausgleich, payload.grund)
    db.commit()
    return _lesen(db, ausgleich.abrechnung)
