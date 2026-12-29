"""Ausgaben und Rechnungen, Kategorien und Buchungsjournal."""
from datetime import date
from decimal import Decimal
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db import get_db, sqlite_schreibsperre
from app.geld import auf_cent
from app.models import Ausgabe, AusgabePosition, Darlehen, KostenVorlage, Massnahme, EigeneKategorie, Einheit, Immobilie, Kautionsbewegung, Mietvertrag, RuecklageBewegung, Zahlung, ZahlungZuordnung
from app.models_extensions import BankUmsatz, BankZuordnung, Dokument
from app.schemas import AusgabeCreate, AusgabenEinheitErgebnis, AusgabenEinheitZuordnen, AusgabeRead, AusgabeUpdate, Buchung, EigeneKategorieIn, EigeneKategorieRead, KategorienRead
from app.schemas import AusgabeBankvorschlagIn, AusgabeBankvorschlagRead, BankAnteilIn
from app.services import vertragsparteien
from app.services.finanzierung import objekt_anteile
from app.services.kategorien import GRUNDKATEGORIEN, grundkategorie

from app.services import ausgabe_abgleich
from app.services import bankzuordnung as bz
from app.services import skonto as skonto_service
from app.services.kostentermine import termine
from app.services.audit import protokollieren

from app.zugriff import eigentuemer_lesen, nur_admin
from app.zugriff_ausgaben import ausgabenpositionen
from app.zugriff_bestand import aktuelle_objekte
from app.zugriff_zeit import eigentuemer_benutzer_id, zeitraum_pruefen

router = APIRouter(tags=["ausgaben"])


def lesen(a: Ausgabe, db: Session) -> dict:
    daten = {k: getattr(a, k) for k in AusgabeRead.model_fields
             if k not in ("summe", "rechnungssumme", "positionen", "bankzugeordnet")}
    daten["positionen"] = a.positionen
    daten["summe"] = float(skonto_service.positionssumme(a))
    daten["rechnungssumme"] = float(skonto_service.rechnungssumme(a))
    daten["bankzugeordnet"] = db.query(BankZuordnung.id).filter(
        BankZuordnung.ausgabe_id == a.id, BankZuordnung.status == "bestaetigt").first() is not None
    return daten


def _positionen(db: Session, eingaben, *, nullbetrag_erlaubt: bool = False) -> list[AusgabePosition]:
    ergebnis = []
    for p in eingaben:
        k = grundkategorie(p.kategorie)
        if k is None:
            raise HTTPException(status_code=422, detail=f"Unbekannte Kategorie „{p.kategorie}“.")
        if p.eigene_kategorie_id is not None:
            eigene = db.get(EigeneKategorie, p.eigene_kategorie_id)
            if eigene is None or eigene.grundkategorie != p.kategorie:
                raise HTTPException(status_code=422, detail="Die eigene Kategorie gehört nicht zu dieser Grundkategorie.")
        if not nullbetrag_erlaubt and auf_cent(p.betrag) == 0:
            raise HTTPException(status_code=422, detail="Positionen brauchen einen Betrag (Gutschriften negativ).")
        ergebnis.append(AusgabePosition(kategorie=p.kategorie, eigene_kategorie_id=p.eigene_kategorie_id, betrag=p.betrag,
                                        umlagefaehig=k.umlagefaehig if p.umlagefaehig is None else p.umlagefaehig, text=p.text))
    return ergebnis


def _pruefen(db: Session, a: Ausgabe) -> None:
    if db.get(Immobilie, a.immobilie_id) is None:
        raise HTTPException(status_code=422, detail="Objekt nicht gefunden.")
    if a.einheit_id is not None:
        e = db.get(Einheit, a.einheit_id)
        if e is None or e.immobilie_id != a.immobilie_id:
            raise HTTPException(status_code=422, detail="Die Einheit gehört nicht zu diesem Objekt.")
    if a.massnahme_id is not None:
        from app.models import Massnahme
        m = db.get(Massnahme, a.massnahme_id)
        if m is None or m.immobilie_id != a.immobilie_id:
            raise HTTPException(status_code=422, detail="Die Maßnahme gehört nicht zu diesem Objekt.")
    if a.darlehen_id is not None:
        from app.models import Darlehen
        d = db.get(Darlehen, a.darlehen_id)
        if d is None or a.immobilie_id not in objekt_anteile(d):
            raise HTTPException(status_code=422, detail="Das Darlehen gehört nicht zu diesem Objekt.")
    if a.leistung_von and a.leistung_bis and a.leistung_bis < a.leistung_von:
        raise HTTPException(status_code=422, detail="Der Leistungszeitraum endet vor seinem Beginn.")


def _beleg_objekte(db: Session, dok: Dokument) -> set[int]:
    """Objekte, zu denen ein Dokument über sein Ablageziel gehört."""
    t, i = dok.objekt_typ, dok.objekt_id
    if t == "immobilie":
        return {i}
    if t == "einheit":
        e = db.get(Einheit, i)
        return {e.immobilie_id} if e else set()
    if t == "mietvertrag":
        v = db.get(Mietvertrag, i)
        return {db.get(Einheit, eid).immobilie_id for eid in v.einheit_ids} if v else set()
    if t == "erwerb":
        return set(db.scalars(select(Einheit.immobilie_id).where(Einheit.erwerb_id == i)))
    if t == "darlehen":
        d = db.get(Darlehen, i)
        return set(objekt_anteile(d)) if d is not None else set()
    ziel = db.get(Massnahme, i)
    return {ziel.immobilie_id} if ziel is not None and ziel.immobilie_id is not None else set()


def _beleg_pruefen(db: Session, a: Ausgabe, vorher: int | None = None) -> None:
    """Ein neu gewählter Beleg muss zum Objekt der Ausgabe gehören (Review #47).

    Bestehende Verknüpfungen bleiben unangetastet, damit ältere Daten bearbeitbar bleiben.
    """
    if a.dokument_id is None or a.dokument_id == vorher:
        return
    dok = db.get(Dokument, a.dokument_id)
    if dok is None or dok.geloescht_am is not None:
        raise HTTPException(status_code=422, detail="Der Beleg wurde nicht gefunden.")
    if a.immobilie_id not in _beleg_objekte(db, dok):
        raise HTTPException(status_code=422, detail="Der Beleg gehört zu einem anderen Objekt.")


def _einzelvorlage_pruefen(db: Session, a: Ausgabe) -> None:
    if a.vorlage_id is None:
        return
    vorlage = db.get(KostenVorlage, a.vorlage_id, with_for_update=True)
    if vorlage is None or vorlage.gruppe_id is not None:
        raise HTTPException(422, "Bitte eine gültige Einzelvorlage wählen oder den Termin über die Vorlagengruppe erfassen.")
    if vorlage.turnus == "individuell":
        raise HTTPException(422, "Raten werden über den Grundsteuerbescheid erfasst.")
    if a.vorlage_termin is None or a.vorlage_termin not in termine(vorlage, a.vorlage_termin):
        raise HTTPException(422, "Das Datum ist kein Termin dieser Vorlage.")
    q = db.query(Ausgabe.id).filter_by(vorlage_id=a.vorlage_id, vorlage_termin=a.vorlage_termin)
    if a.id is not None:
        q = q.filter(Ausgabe.id != a.id)
    if q.first():
        raise HTTPException(409, "Dieser Termin der Vorlage ist bereits erfasst.")


def _bankumsatz_zuordnen(db: Session, a: Ausgabe, umsatz_id: int) -> None:
    """Ausgabe beim Speichern einem Bankumsatz zuordnen.

    Betrag = Rest des Umsatzes, höchstens der noch offene Betrag der Ausgabe. Fehler aus
    `zuordnen` (422/409) propagieren; ohne Commit wird nichts gespeichert.
    """
    u = db.get(BankUmsatz, umsatz_id)
    if u is None:
        raise HTTPException(status_code=422, detail="Bankumsatz nicht gefunden.")
    rest = abs(auf_cent(u.betrag)) - bz.zugeordnet(u, db)
    bisher = sum((auf_cent(z.betrag) for z in db.query(BankZuordnung).filter(
        BankZuordnung.ausgabe_id == a.id, BankZuordnung.status == "bestaetigt")), auf_cent(0))
    betrag = min(rest, skonto_service.positionssumme(a) - bisher)
    if betrag <= 0:
        raise HTTPException(status_code=422, detail="Umsatz und Ausgabe haben keinen offenen Betrag mehr.")
    bz.zuordnen(db, u, [BankAnteilIn(ziel="ausgabe", ausgabe_id=a.id, betrag=float(betrag))])


def _belastung_sperren(db: Session, a: Ausgabe) -> None:
    """Ausgaben einer Belastung am Darlehenskonto nur über die Belastung pflegen."""
    from app.models_extensions import DarlehensBelastung
    if db.query(DarlehensBelastung.id).filter(DarlehensBelastung.ausgabe_id == a.id).first():
        raise HTTPException(status_code=409, detail=(
            "Diese Ausgabe gehört zu einer Belastung am Darlehenskonto. Bitte die Belastung beim Darlehen ändern oder löschen."
        ))


# --- Kategorien ---
@router.get("/ausgaben/kategorien", dependencies=[nur_admin], response_model=KategorienRead)
def kategorien(db: Session = Depends(get_db)):
    # „Miete an Hauptvermieter“ nur anbieten, wenn es Anmietungen
    # oder schon so gebuchte Ausgaben gibt – wer nichts anmietet, sieht die Kategorie nicht.
    from app.models import Anmietung
    mit_hauptmiete = (db.query(Anmietung.id).first() is not None
                      or db.query(AusgabePosition.id).filter(AusgabePosition.kategorie == "hauptmiete").first() is not None)
    grund = [k.__dict__ for k in GRUNDKATEGORIEN if k.schluessel != "hauptmiete" or mit_hauptmiete]
    return {"grund": grund, "eigene": db.query(EigeneKategorie).order_by(EigeneKategorie.name).all()}


@router.post("/ausgaben/kategorien", dependencies=[nur_admin], response_model=EigeneKategorieRead, status_code=201)
def kategorie_anlegen(payload: EigeneKategorieIn, db: Session = Depends(get_db)):
    if grundkategorie(payload.grundkategorie) is None:
        raise HTTPException(status_code=422, detail="Unbekannte Grundkategorie.")
    k = EigeneKategorie(grundkategorie=payload.grundkategorie, name=payload.name.strip())
    db.add(k)
    db.commit()
    db.refresh(k)
    return k


@router.delete("/ausgaben/kategorien/{kategorie_id}", dependencies=[nur_admin], status_code=204)
def kategorie_loeschen(kategorie_id: int, db: Session = Depends(get_db)):
    k = db.get(EigeneKategorie, kategorie_id)
    if k is None:
        raise HTTPException(status_code=404, detail="Kategorie nicht gefunden")
    if db.query(AusgabePosition).filter(AusgabePosition.eigene_kategorie_id == kategorie_id).count():
        raise HTTPException(status_code=409, detail="Die Kategorie wird noch in Ausgaben verwendet.")
    db.delete(k)
    db.commit()


# --- Ausgaben ---
class EigeneAusgabenposition(BaseModel):
    id: int
    immobilie_id: int
    einheit_id: int | None
    objekt: str | None
    einheit: str | None
    bezahlt_am: date
    leistung_von: date
    leistung_bis: date
    grundkategorie: str | None
    betrag: Decimal
    gruppenhinweis: str | None = None


@router.get("/ausgaben/eigene-positionen", dependencies=[eigentuemer_lesen], response_model=list[EigeneAusgabenposition])
def eigene_positionen(
    request: Request, von: date, bis: date, skip: int = Query(0, ge=0, le=2_147_483_647), limit: int = Query(100, ge=1, le=100),
    db: Session = Depends(get_db),
):
    zeitraum_pruefen(von, bis)
    return ausgabenpositionen(db, eigentuemer_benutzer_id(request), aktuelle_objekte(request), von, bis, skip, limit)


@router.get("/ausgaben", dependencies=[nur_admin], response_model=List[AusgabeRead])
def liste(
    immobilie_id: Optional[int] = None,
    von: Optional[date] = None,
    bis: Optional[date] = None,
    offen: Optional[bool] = Query(None, description="true = noch nicht bezahlt"),
    massnahme_id: Optional[int] = None,
    db: Session = Depends(get_db),
):
    q = db.query(Ausgabe).options(selectinload(Ausgabe.positionen), selectinload(Ausgabe.vorlage))
    if immobilie_id is not None:
        q = q.filter(Ausgabe.immobilie_id == immobilie_id)
    if von is not None:
        q = q.filter(Ausgabe.datum >= von)
    if bis is not None:
        q = q.filter(Ausgabe.datum <= bis)
    if offen is not None:
        q = q.filter(Ausgabe.bezahlt_am.is_(None) if offen else Ausgabe.bezahlt_am.isnot(None))
    if massnahme_id is not None:
        q = q.filter(Ausgabe.massnahme_id == massnahme_id)
    return [lesen(a, db) for a in q.order_by(Ausgabe.datum.desc(), Ausgabe.id.desc()).all()]


@router.post("/ausgaben/bankvorschlaege", dependencies=[nur_admin], response_model=List[AusgabeBankvorschlagRead],
            summary="Passende Bankumsätze zu einer gerade erfassten Ausgabe")
def bankvorschlaege(payload: AusgabeBankvorschlagIn, db: Session = Depends(get_db)):
    return ausgabe_abgleich.bankvorschlaege(db, payload.datum, auf_cent(payload.zahlbetrag),
                                            payload.lieferant or None, payload.rechnungsnummer or None, payload.ausgabe_id)


@router.post("/ausgaben", dependencies=[nur_admin], response_model=AusgabeRead, status_code=201)
def anlegen(payload: AusgabeCreate, db: Session = Depends(get_db)):
    sqlite_schreibsperre(db)
    a = Ausgabe(**payload.model_dump(exclude={"positionen", "skonto", "bankumsatz_id"}))
    _einzelvorlage_pruefen(db, a)
    _pruefen(db, a)
    _beleg_pruefen(db, a)
    a.positionen = _positionen(db, payload.positionen)
    skonto = auf_cent(payload.skonto) if payload.skonto is not None else None
    if skonto is not None and skonto > 0:
        # Positionsbeträge sind die Rechnungsbeträge; Skonto mindert die Positionen.
        skonto_service.pruefen(db, a, skonto, [p.betrag for p in a.positionen])
        skonto_service.anwenden(a, skonto, [p.betrag for p in a.positionen])
    db.add(a)
    db.flush()
    if payload.bankumsatz_id is not None:
        _bankumsatz_zuordnen(db, a, payload.bankumsatz_id)  # setzt „bezahlt am“; Fehler rollen alles zurück
    db.commit()
    db.refresh(a)
    return lesen(a, db)


@router.post("/ausgaben/einheit", dependencies=[nur_admin], response_model=AusgabenEinheitErgebnis,
             summary="Ausgaben ohne Einheit gesammelt einer Einheit zuordnen")
def einheit_zuordnen(payload: AusgabenEinheitZuordnen, db: Session = Depends(get_db)):
    """Setzt nur den Bezug auf die Einheit; Beträge, Zahlungen und Belege bleiben unverändert."""
    from app.models_extensions import DarlehensBelastung

    sqlite_schreibsperre(db)
    einheit = db.get(Einheit, payload.einheit_id)
    if einheit is None:
        raise HTTPException(status_code=422, detail="Einheit nicht gefunden.")
    ids = set(payload.ausgabe_ids)
    ausgaben = list(db.scalars(select(Ausgabe).where(Ausgabe.id.in_(ids)).order_by(Ausgabe.id).with_for_update()))
    if len(ausgaben) != len(ids):
        raise HTTPException(status_code=404, detail="Mindestens eine Ausgabe wurde nicht gefunden.")
    if any(a.immobilie_id != einheit.immobilie_id for a in ausgaben):
        raise HTTPException(status_code=422, detail="Die Einheit gehört nicht zum Objekt aller gewählten Ausgaben.")
    if any(a.einheit_id not in (None, einheit.id) for a in ausgaben):
        raise HTTPException(status_code=409, detail="Mindestens eine Ausgabe gehört schon zu einer anderen Einheit. Bitte die Liste neu laden.")
    belastungen = set(db.scalars(select(DarlehensBelastung.ausgabe_id).where(DarlehensBelastung.ausgabe_id.in_(ids))))
    geaendert = uebersprungen = 0
    for a in ausgaben:
        if a.gruppe_id is not None or a.grundsteuerbescheid_id is not None or a.id in belastungen:
            uebersprungen += 1
        elif a.einheit_id is None:
            protokollieren(db, a, "korrigiert", "Ausgabe einer Einheit zugeordnet", {"einheit_id": einheit.id})
            a.einheit_id = einheit.id
            geaendert += 1
    db.commit()
    return {"geaendert": geaendert, "uebersprungen": uebersprungen}


@router.get("/ausgaben/{ausgabe_id}", dependencies=[nur_admin], response_model=AusgabeRead)
def lesen_einzeln(ausgabe_id: int, db: Session = Depends(get_db)):
    a = db.get(Ausgabe, ausgabe_id)
    if a is None:
        raise HTTPException(status_code=404, detail="Ausgabe nicht gefunden")
    return lesen(a, db)


@router.patch("/ausgaben/{ausgabe_id}", dependencies=[nur_admin], response_model=AusgabeRead)
def aendern(ausgabe_id: int, payload: AusgabeUpdate, db: Session = Depends(get_db)):
    sqlite_schreibsperre(db)
    a = db.get(Ausgabe, ausgabe_id, with_for_update=True)
    if a is None:
        raise HTTPException(status_code=404, detail="Ausgabe nicht gefunden")
    _belastung_sperren(db, a)
    daten = payload.model_dump(exclude_unset=True)
    if a.grundsteuerbescheid_id is not None and daten.keys() - {"beschreibung"}:
        raise HTTPException(422, "Diese Ausgabe gehört zu einem Grundsteuerbescheid.")
    if a.gruppe_id is not None and daten.keys() - {"beschreibung"}:
        raise HTTPException(422, "Diese Teilausgabe gehört zu einem Beleg. Bitte die Gruppe gemeinsam bearbeiten.")
    alter_termin = (a.vorlage_id, a.vorlage_termin)
    alter_beleg = a.dokument_id
    # Snapshot vor jeder Änderung, damit alle Positionen historisch nachvollziehbar bleiben.
    protokollieren(db, a, "korrigiert", "Ausgabe aktualisiert", daten)
    skonto_uebergeben = "skonto" in daten
    skonto_neu = daten.pop("skonto", None) if skonto_uebergeben else None
    bankumsatz_id = daten.pop("bankumsatz_id", None) if "bankumsatz_id" in daten else None
    positionen = daten.pop("positionen", None)
    for feld, wert in daten.items():
        setattr(a, feld, wert)
    if alter_termin != (a.vorlage_id, a.vorlage_termin):
        _einzelvorlage_pruefen(db, a)
    _pruefen(db, a)
    _beleg_pruefen(db, a, alter_beleg)
    if positionen is not None:
        if not positionen:
            raise HTTPException(status_code=422, detail="Mindestens eine Position ist nötig.")
        a.positionen = _positionen(db, payload.positionen)
    # Skonto: übergeben > 0 setzt/ändert es (Positionsbeträge = Rechnungsbeträge), 0/leer entfernt es,
    # nicht übergeben bei bestehendem Skonto behält es und verteilt es auf die neuen Positionen neu.
    bestehend = auf_cent(a.skonto) if a.skonto is not None else None
    rechnungsbetraege = [p.rechnungsbetrag if p.rechnungsbetrag is not None else p.betrag for p in a.positionen]
    if skonto_uebergeben and (skonto_neu is None or auf_cent(skonto_neu) == 0):
        skonto_service.entfernen(a)
    elif skonto_uebergeben and auf_cent(skonto_neu) > 0:
        skonto_service.pruefen(db, a, auf_cent(skonto_neu), rechnungsbetraege)
        skonto_service.anwenden(a, auf_cent(skonto_neu), rechnungsbetraege)
    elif bestehend is not None and bestehend > 0 and positionen is not None:
        skonto_service.pruefen(db, a, bestehend, [p.betrag for p in a.positionen])
        skonto_service.anwenden(a, bestehend, [p.betrag for p in a.positionen])
    bank_anteile = sum((auf_cent(z.betrag) for z in db.query(BankZuordnung).filter(
        BankZuordnung.ausgabe_id == a.id, BankZuordnung.status == "bestaetigt")), auf_cent(0))
    if bank_anteile > skonto_service.positionssumme(a):
        raise HTTPException(status_code=422, detail=(
            f"Dieser Ausgabe sind Bankzahlungen über {f'{bank_anteile:.2f}'.replace('.', ',')} € zugeordnet; "
            "der Zahlbetrag darf nicht kleiner werden. Bitte zuerst die Bankzuordnung stornieren."))
    if bankumsatz_id is not None:
        db.flush()
        _bankumsatz_zuordnen(db, a, bankumsatz_id)  # Fehler rollen alles zurück, auch die Änderung
    db.commit()
    db.refresh(a)
    return lesen(a, db)


@router.delete("/ausgaben/{ausgabe_id}", dependencies=[nur_admin], status_code=204)
def loeschen(ausgabe_id: int, db: Session = Depends(get_db)):
    sqlite_schreibsperre(db)
    a = db.get(Ausgabe, ausgabe_id, with_for_update=True)
    if a is None:
        raise HTTPException(status_code=404, detail="Ausgabe nicht gefunden")
    if a.gruppe_id is not None:
        raise HTTPException(422, "Diese Teilausgabe gehört zu einem Beleg. Bitte die Gruppe gemeinsam auflösen.")
    _loeschen(db, a)
    db.commit()


def _loeschsperren(db: Session, a: Ausgabe) -> None:
    if a.grundsteuerbescheid_id is not None:
        raise HTTPException(409, "Diese Ausgabe gehört zu einem Grundsteuerbescheid.")
    _belastung_sperren(db, a)
    from app.services.bankzuordnung import loeschen_verhindern
    loeschen_verhindern(db, ausgabe_id=a.id)


def _loeschen(db: Session, a: Ausgabe) -> None:
    _loeschsperren(db, a)
    protokollieren(db, a, "geloescht", "Ausgabe entfernt; Beleg-Snapshot archiviert")
    # Entnahmen aus Rücklagen bleiben bestehen, verlieren aber den Verweis.
    db.query(RuecklageBewegung).filter(RuecklageBewegung.ausgabe_id == a.id).update({"ausgabe_id": None})
    from app.services import mahnausgaben
    mahnausgaben.geloeschte_ausgabe_protokollieren(db, a.id)
    db.delete(a)


# --- Buchungsjournal ---
@router.get("/buchungen", dependencies=[nur_admin], response_model=List[Buchung], tags=["buchungen"])
def journal(von: date, bis: date, immobilie_id: Optional[int] = None, db: Session = Depends(get_db)):
    """Alle Geldbewegungen im Zeitraum nach Zahlungsdatum: Zahlungseingänge, Kautionsrückzahlungen,
    bezahlte Ausgaben. Abgeleitet aus den Quelldaten, nicht doppelt gespeichert."""
    from app.services import ausgabe_zahlungen, betriebskosten, mietkonto

    buchungen: list[dict] = []
    zahlungen = (db.query(Zahlung).join(Mietvertrag)
                 .options(selectinload(Zahlung.zuordnungen).joinedload(ZahlungZuordnung.forderung))
                 .filter(Zahlung.datum >= von, Zahlung.datum <= bis).all())
    for z in zahlungen:
        if z.art in ("anfangsguthaben", betriebskosten.AUFRECHNUNG, betriebskosten.AUFRECHNUNG_ERSTATTUNG):
            continue
        e = z.mietvertrag.einheit
        if z.art in betriebskosten.KASSENARTEN:
            einheit_id = betriebskosten.auszahlung_einheit(z)
            if einheit_id is not None:
                e = db.get(Einheit, einheit_id) or e
        if immobilie_id is not None and (e is None or e.immobilie_id != immobilie_id):
            continue
        art = z.art if z.art in ("miete", "kaution", *betriebskosten.KASSENARTEN) else "sonstige_einnahme"
        daten = {"datum": z.datum, "immobilie_id": e.immobilie_id if e else None,
                 "einheit_id": e.id if e else None, "quelle": "zahlung", "quelle_id": z.id}
        betrag = z.betrag
        if art == "miete":
            zusatz = {**mietkonto.titelanteile(z), "titelrest": mietkonto.titelrest(z)}
            for typ, anteil in zusatz.items():
                if anteil:
                    text = mietkonto.BEZEICHNUNG.get(typ, "Titelanteil ohne Zuordnung")
                    buchungen.append(dict(daten, betrag=float(anteil), art="sonstige_einnahme", kategorie=typ, text=text))
                    betrag -= anteil
        if betrag or betrag == z.betrag:
            text = vertragsparteien.namen_vertrag(z.mietvertrag, z.datum) or "Zahlung"
            buchungen.append(dict(daten, betrag=float(betrag), art=art, text=text))
    for b in db.query(Kautionsbewegung).filter(Kautionsbewegung.datum >= von, Kautionsbewegung.datum <= bis, Kautionsbewegung.typ == "rueckzahlung").all():
        e = b.mietvertrag.einheit
        if immobilie_id is not None and (e is None or e.immobilie_id != immobilie_id):
            continue
        buchungen.append({"datum": b.datum, "betrag": -float(b.betrag), "art": "kaution_rueckzahlung", "text": "Kautionsrückzahlung",
                          "kategorie": None, "immobilie_id": e.immobilie_id if e else None, "einheit_id": b.mietvertrag.einheit_id, "quelle": "kautionsbewegung", "quelle_id": b.id})
    q = db.query(Ausgabe, AusgabePosition).join(AusgabePosition)
    if immobilie_id is not None:
        q = q.filter(Ausgabe.immobilie_id == immobilie_id)
    manuell = q.filter(~ausgabe_zahlungen.IST_GRUNDSTEUERRATE, Ausgabe.bezahlt_am.between(von, bis))
    zeilen = [(a, p, a.bezahlt_am, p.betrag) for a, p in manuell]
    for a, _, ist, _ in ausgabe_zahlungen.mit_bankanteilen(db, q.filter(ausgabe_zahlungen.IST_GRUNDSTEUERRATE), bis):
        zeilen.extend((a, p, tag, betrag) for p, tag, betrag in ist if tag >= von)
    for a, p, tag, betrag in zeilen:
        k = grundkategorie(p.kategorie)
        buchungen.append({"datum": tag, "betrag": -float(betrag), "art": "ausgabe", "text": a.lieferant or (k.name if k else p.kategorie),
                          "kategorie": p.kategorie, "immobilie_id": a.immobilie_id, "einheit_id": a.einheit_id, "quelle": "ausgabe", "quelle_id": a.id})
    return sorted(buchungen, key=lambda b: (b["datum"], b["quelle"], b["quelle_id"]))
