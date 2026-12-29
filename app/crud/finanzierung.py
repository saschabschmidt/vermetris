from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session
from app.crud._common import commit_or_rollback

from app.db import sqlite_schreibsperre
from app.geld import auf_cent
from app.models import Ausgabe, AusgabePosition, Darlehen, Einheit
from app.services.audit import protokollieren
from app.services.finanzierung import am_objekt, objekt_anteile, objekt_betraege
from app.models_extensions import Auszahlung, DarlehenRatenaenderung, DarlehensBelastung, Sondertilgung, Zinsperiode
from app.schemas import (
    DarlehenCreate,
    DarlehenUpdate,
    ZinsperiodeCreate,
    ZinsperiodeUpdate,
    SondertilgungCreate,
    SondertilgungUpdate,
    AuszahlungCreate,
    AuszahlungUpdate,
    BelastungIn,
    RatenaenderungCreate,
    RatenaenderungUpdate,
)

# helper: pydantic v1/v2 kompatibel dumpen
def _dump(model, *, exclude_unset: bool = False) -> dict:
    if hasattr(model, "model_dump"):  # pydantic v2
        return model.model_dump(exclude_unset=exclude_unset)
    return model.dict(exclude_unset=exclude_unset)  # type: ignore


# -------------------------
# Darlehen
# -------------------------

def list_darlehen(db: Session, immobilie_id: int | None = None) -> list[Darlehen]:
    """Nach fachlichem Beginn sortiert: effektiver_beginn (Laufzeitbeginn, sonst frueheste Valuta);
    ohne Beginndaten ans Ende, Gleichstaende stabil nach id (Anlegereihenfolge)."""
    from app.services.darlehensplan import effektiver_beginn

    q = db.query(Darlehen)
    if immobilie_id is not None:
        q = q.filter(am_objekt([immobilie_id]))
    objs = q.order_by(Darlehen.id.asc()).all()
    return sorted(objs, key=lambda d: (effektiver_beginn(d) is None, effektiver_beginn(d) or date.max, d.id))

def get_darlehen(db: Session, darlehen_id: int) -> Darlehen | None:
    return db.get(Darlehen, darlehen_id)

def einheiten_setzen(db: Session, obj: Darlehen, ids: list[int] | None) -> None:
    """Finanzierte Einheiten setzen.

    Sie gehören zum Objekt des Darlehens. Umfasst der finanzierte Kauf mehrere Objekte, darf das Darlehen auch
    dessen Einheiten in den anderen Objekten finanzieren; aufgeteilt wird dann nach Kaufpreisanteilen.
    """
    from fastapi import HTTPException

    if ids is None:
        return
    einheiten = db.query(Einheit).filter(Einheit.id.in_(ids)).order_by(Einheit.id).all() if ids else []
    objekte = {e.immobilie_id for e in einheiten}
    if len(einheiten) != len(set(ids)) or (len(objekte) == 1 and obj.immobilie_id not in objekte):
        raise HTTPException(status_code=422, detail="Die finanzierten Einheiten müssen zum Objekt des Darlehens gehören.")
    if einheiten and obj.immobilie_id not in objekte:
        raise HTTPException(status_code=422, detail="Bitte auch eine Einheit aus dem Objekt wählen, bei dem das Darlehen angelegt ist.")
    if len(objekte) > 1:
        _mehrere_objekte_pruefen(db, obj, einheiten)
    obj.einheiten = einheiten


def _mehrere_objekte_pruefen(db: Session, obj: Darlehen, einheiten: list[Einheit]) -> None:
    from fastapi import HTTPException

    from app.services.darlehensgruppen import gruppe_von
    from app.services.finanzierung import kaufpreis_einheit

    erwerbe = {e.erwerb_id for e in einheiten}
    if len(erwerbe) != 1 or None in erwerbe:
        raise HTTPException(status_code=422, detail=(
            "Einheiten aus mehreren Objekten müssen zum selben Erwerb gehören. Für ein Darlehen über mehrere Käufe bitte eine Darlehensgruppe anlegen."))
    [erwerb_id] = erwerbe
    if obj.erwerb_id not in (None, erwerb_id):
        raise HTTPException(status_code=422, detail="Die finanzierten Einheiten gehören nicht zum gewählten Erwerb.")
    if any(not kaufpreis_einheit(e) for e in einheiten):
        raise HTTPException(status_code=422, detail=(
            "Bitte zuerst am Erwerb für jede finanzierte Einheit einen Kaufpreisanteil eintragen. Danach werden Restschuld und Zinsen auf die Objekte verteilt."))
    if obj.id is not None and (gruppe := gruppe_von(db, obj.id)) is not None:
        raise HTTPException(status_code=409, detail=(
            f"Das Darlehen gehört zur Darlehensgruppe „{gruppe.bezeichnung}“. Dort hat jedes Objekt ein eigenes Teildarlehen."))
    obj.erwerb_id = erwerb_id


def darlehen_anlegen(db: Session, payload: DarlehenCreate) -> Darlehen:
    daten = _dump(payload)
    ids = daten.pop("einheit_ids", None)
    obj = Darlehen(**daten)
    einheiten_setzen(db, obj, ids)
    db.add(obj)
    return obj


def create_darlehen(db: Session, payload: DarlehenCreate) -> Darlehen:
    obj = darlehen_anlegen(db, payload)
    db.commit()
    db.refresh(obj)
    return obj


def update_darlehen(db: Session, darlehen_id: int, payload: DarlehenUpdate) -> Darlehen | None:
    sqlite_schreibsperre(db)
    obj = get_darlehen(db, darlehen_id)
    if not obj:
        return None
    data = _dump(payload, exclude_unset=True)
    ids = data.pop("einheit_ids", None)
    for k, v in data.items():
        setattr(obj, k, v)
    if "immobilie_id" in data and ids is None and obj.einheiten and obj.immobilie_id not in {e.immobilie_id for e in obj.einheiten}:
        obj.einheiten = []  # Objekt gewechselt: Zuordnung zurück auf den Standard
    einheiten_setzen(db, obj, ids)
    try:
        validiere_auszahlungen(db, obj)
    except Exception:
        db.rollback()
        raise
    db.commit()
    db.refresh(obj)
    return obj

def delete_darlehen(db: Session, darlehen_id: int) -> bool:
    obj = get_darlehen(db, darlehen_id)
    if not obj:
        return False
    db.delete(obj)
    commit_or_rollback(db)
    return True


# -------------------------
# Zinsperioden
# -------------------------

def list_zinsperioden(db: Session, darlehen_id: int) -> list[Zinsperiode]:
    return (
        db.query(Zinsperiode)
        .filter(Zinsperiode.darlehen_id == darlehen_id)
        .order_by(Zinsperiode.beginn.asc())
        .all()
    )

def get_zinsperiode(db: Session, zinsperiode_id: int) -> Zinsperiode | None:
    return db.get(Zinsperiode, zinsperiode_id)

def create_zinsperiode(db: Session, payload: ZinsperiodeCreate) -> Zinsperiode:
    obj = Zinsperiode(**_dump(payload))
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return obj

def update_zinsperiode(db: Session, zinsperiode_id: int, payload: ZinsperiodeUpdate) -> Zinsperiode | None:
    obj = get_zinsperiode(db, zinsperiode_id)
    if not obj:
        return None
    data = _dump(payload, exclude_unset=True)
    for k, v in data.items():
        setattr(obj, k, v)
    db.commit()
    db.refresh(obj)
    return obj

def delete_zinsperiode(db: Session, zinsperiode_id: int) -> bool:
    obj = get_zinsperiode(db, zinsperiode_id)
    if not obj:
        return False
    db.delete(obj)
    commit_or_rollback(db)
    return True


# -------------------------
# Sondertilgungen
# -------------------------

def list_sondertilgungen(db: Session, darlehen_id: int) -> list[Sondertilgung]:
    return (
        db.query(Sondertilgung)
        .filter(Sondertilgung.darlehen_id == darlehen_id)
        .order_by(Sondertilgung.datum.asc())
        .all()
    )

def get_sondertilgung(db: Session, sondertilgung_id: int) -> Sondertilgung | None:
    return db.get(Sondertilgung, sondertilgung_id)

def validiere_sondertilgungen(db: Session, darlehen: Darlehen) -> None:
    """Sondertilgungen vor dem Darlehensbeginn ablehnen; wirft HTTPException 422.

    Darlehensbeginn ist laufzeit_beginn, sonst die früheste Valuta (wie effektiver_beginn im Plan).
    Der Plan überginge eine frühere Sondertilgung sonst still (Fachentscheidung).
    """

    db.flush()
    beginn = darlehen.laufzeit_beginn or min((a.datum for a in list_auszahlungen(db, darlehen.id)), default=None)
    pruefe_sondertilgungen_ab(
        [*db.query(Sondertilgung).filter(Sondertilgung.darlehen_id == darlehen.id).all(),
         *db.query(DarlehensBelastung).filter(DarlehensBelastung.darlehen_id == darlehen.id).all()], beginn,
    )


def pruefe_sondertilgungen_ab(vorgaenge, beginn) -> None:
    """Sondertilgungen und Belastungen nicht vor dem Darlehensbeginn.

    Gemeinsame Regel für direkte Pflege und Auszahlungsvorschläge von Eigentümern.
    """
    from fastapi import HTTPException

    if beginn is None:
        return
    frueh = min((s for s in vorgaenge if s.datum < beginn), key=lambda s: (s.datum, s.id or 0), default=None)
    if frueh is not None:
        vorgang = "Belastung" if isinstance(frueh, DarlehensBelastung) else "Sondertilgung"
        raise HTTPException(status_code=422, detail=(
            f"Die {vorgang} vom {frueh.datum:%d.%m.%Y} liegt vor dem Darlehensbeginn ({beginn:%d.%m.%Y})."
        ))


# -------------------------
# Belastungen am Darlehenskonto
# -------------------------

BELASTUNG_KATEGORIE = {"bereitstellungszinsen": "schuldzinsen", "gebuehr": "geldbeschaffung", "sonstiges": "geldbeschaffung"}
BELASTUNG_TEXT = {"bereitstellungszinsen": "Bereitstellungszinsen", "gebuehr": "Gebühr", "sonstiges": "Sonstige Belastung"}


def _belastung_ausgabe(darlehen: Darlehen, b: DarlehensBelastung, ausgabe: Ausgabe | None, immobilie_id: int) -> Ausgabe:
    """Finanzierungskosten-Ausgabe zur Belastung, ohne Leistungszeitraum.

    Ohne Leistungszeitraum deckt sie keine Planzinsen der Zinsübernahme ab; als Belastung ist sie
    nicht zahlungswirksam und bleibt aus Zahlungsfluss und Cashflow heraus (analytics.zahlungsfluss_ausgaben).
    """
    text = f"Belastung am Darlehenskonto: {BELASTUNG_TEXT[b.art]}" + (f" – {b.notiz}" if b.notiz else "")
    if ausgabe is None:
        ausgabe = Ausgabe(immobilie_id=immobilie_id)
    ausgabe.datum = ausgabe.bezahlt_am = b.datum
    ausgabe.lieferant = darlehen.kreditgeber
    ausgabe.immobilie_id = immobilie_id
    ausgabe.erwerb_id = darlehen.erwerb_id
    ausgabe.darlehen_id = darlehen.id
    ausgabe.leistung_von = ausgabe.leistung_bis = None
    ausgabe.beschreibung = text
    position = ausgabe.positionen[0] if len(ausgabe.positionen) == 1 else None
    if position is None:
        ausgabe.positionen = [AusgabePosition(kategorie=BELASTUNG_KATEGORIE[b.art], betrag=b.betrag, umlagefaehig=False)]
    else:
        position.kategorie, position.betrag, position.umlagefaehig = BELASTUNG_KATEGORIE[b.art], b.betrag, False
    return ausgabe


def list_belastungen(db: Session, darlehen_id: int) -> list[DarlehensBelastung]:
    return (db.query(DarlehensBelastung).filter(DarlehensBelastung.darlehen_id == darlehen_id)
            .order_by(DarlehensBelastung.datum, DarlehensBelastung.id).all())


def create_belastung(db: Session, darlehen: Darlehen, payload: BelastungIn) -> DarlehensBelastung:
    """Bei einem Darlehen über mehrere Objekte entsteht je Objekt eine Belastung mit eigener Ausgabe; Ergebnis ist die erste."""
    sqlite_schreibsperre(db)
    daten = payload.model_dump()
    neu = [(i, DarlehensBelastung(darlehen_id=darlehen.id, **{**daten, "betrag": betrag}))
           for i, betrag in objekt_betraege(darlehen, daten["betrag"]).items() if betrag > 0]
    db.add_all(b for _, b in neu)
    try:
        validiere_sondertilgungen(db, darlehen)
        for immobilie_id, b in neu:
            ausgabe = _belastung_ausgabe(darlehen, b, None, immobilie_id)
            db.add(ausgabe)
            db.flush()
            b.ausgabe_id = ausgabe.id
    except Exception:
        db.rollback()
        raise
    db.commit()
    db.refresh(neu[0][1])
    return neu[0][1]


def update_belastung(db: Session, belastung_id: int, payload: BelastungIn) -> DarlehensBelastung | None:
    sqlite_schreibsperre(db)
    b = db.get(DarlehensBelastung, belastung_id)
    if b is None:
        return None
    for k, v in payload.model_dump().items():
        setattr(b, k, v)
    try:
        validiere_sondertilgungen(db, b.darlehen)
        ausgabe = db.get(Ausgabe, b.ausgabe_id) if b.ausgabe_id is not None else None
        if ausgabe is not None:
            protokollieren(db, ausgabe, "korrigiert", "Belastung am Darlehenskonto geändert", payload.model_dump(mode="json"))
        objekte = objekt_anteile(b.darlehen)
        immobilie_id = ausgabe.immobilie_id if ausgabe is not None and ausgabe.immobilie_id in objekte else b.darlehen.immobilie_id
        ausgabe = _belastung_ausgabe(b.darlehen, b, ausgabe, immobilie_id)
        db.add(ausgabe)
        db.flush()
        b.ausgabe_id = ausgabe.id
    except Exception:
        db.rollback()
        raise
    db.commit()
    db.refresh(b)
    return b


def delete_belastung(db: Session, belastung_id: int) -> bool:
    """Löscht die Belastung und ihre Finanzierungskosten-Ausgabe."""
    sqlite_schreibsperre(db)
    b = db.get(DarlehensBelastung, belastung_id)
    if b is None:
        return False
    ausgabe = db.get(Ausgabe, b.ausgabe_id) if b.ausgabe_id is not None else None
    db.delete(b)
    if ausgabe is not None:
        protokollieren(db, ausgabe, "geloescht", "Belastung am Darlehenskonto entfernt")
        db.delete(ausgabe)
    commit_or_rollback(db)
    return True


def create_sondertilgung(db: Session, payload: SondertilgungCreate) -> Sondertilgung:
    sqlite_schreibsperre(db)
    obj = Sondertilgung(**_dump(payload))
    db.add(obj)
    db.flush()
    try:
        if obj.darlehen is not None:
            validiere_sondertilgungen(db, obj.darlehen)
    except Exception:
        db.rollback()
        raise
    db.commit()
    db.refresh(obj)
    return obj

def update_sondertilgung(db: Session, sondertilgung_id: int, payload: SondertilgungUpdate) -> Sondertilgung | None:
    sqlite_schreibsperre(db)
    obj = get_sondertilgung(db, sondertilgung_id)
    if not obj:
        return None
    data = _dump(payload, exclude_unset=True)
    for k, v in data.items():
        setattr(obj, k, v)
    try:
        if obj.darlehen is not None:
            validiere_sondertilgungen(db, obj.darlehen)
    except Exception:
        db.rollback()
        raise
    db.commit()
    db.refresh(obj)
    return obj

def delete_sondertilgung(db: Session, sondertilgung_id: int) -> bool:
    obj = get_sondertilgung(db, sondertilgung_id)
    if not obj:
        return False
    db.delete(obj)
    commit_or_rollback(db)
    return True


# -------------------------
# Auszahlungen (Teilauszahlungen)
# -------------------------

def validiere_auszahlungen(db: Session, obj: Darlehen) -> None:
    """Summen- und Datumsgrenzen für den resultierenden Stand; wirft HTTPException 422.

    Gilt transaktional für Tranchen-CRUD und Darlehens-PATCH:
    Übersumme > ursprungsbetrag, Valuta vor laufzeit_beginn / nach laufzeitende,
    erste_rate_am vor der ersten Valuta.
    """
    db.flush()  # ausstehende Änderungen vor der Prüfung sichtbar machen (autoflush kann aus sein)
    validiere_auszahlungsstand(
        list_auszahlungen(db, obj.id), ursprungsbetrag=obj.ursprungsbetrag, laufzeit_beginn=obj.laufzeit_beginn,
        laufzeitende=obj.laufzeitende, erste_rate_am=obj.erste_rate_am,
    )
    # Ein späterer Beginn oder eine entfernte erste Valuta darf keine Sondertilgung vor den Beginn rücken.
    validiere_sondertilgungen(db, obj)


def validiere_auszahlungsstand(az, *, ursprungsbetrag, laufzeit_beginn, laufzeitende, erste_rate_am) -> None:
    from fastapi import HTTPException

    if not az:
        return
    summe = sum((auf_cent(a.betrag) or Decimal("0.00") for a in az), Decimal("0.00"))
    if ursprungsbetrag is not None and summe > auf_cent(ursprungsbetrag):
        raise HTTPException(status_code=422, detail=f"Auszahlungen ({summe} €) übersteigen den Darlehensbetrag ({auf_cent(ursprungsbetrag)} €).")
    erste_valuta = min(a.datum for a in az)
    for a in az:
        if laufzeit_beginn and a.datum < laufzeit_beginn:
            raise HTTPException(status_code=422, detail=f"Valuta {a.datum:%d.%m.%Y} liegt vor dem Darlehensbeginn ({laufzeit_beginn:%d.%m.%Y}).")
        if laufzeitende and a.datum > laufzeitende:
            raise HTTPException(status_code=422, detail=f"Valuta {a.datum:%d.%m.%Y} liegt nach dem Laufzeitende ({laufzeitende:%d.%m.%Y}).")
    if erste_rate_am and erste_rate_am < erste_valuta:
        raise HTTPException(status_code=422, detail=f"Erste Rate {erste_rate_am:%d.%m.%Y} liegt vor der ersten Valuta ({erste_valuta:%d.%m.%Y}).")


def list_auszahlungen(db: Session, darlehen_id: int) -> list[Auszahlung]:
    return (
        db.query(Auszahlung)
        .filter(Auszahlung.darlehen_id == darlehen_id)
        .order_by(Auszahlung.datum.asc(), Auszahlung.id.asc())
        .all()
    )

def get_auszahlung(db: Session, auszahlung_id: int) -> Auszahlung | None:
    return db.get(Auszahlung, auszahlung_id)

def pruefe_centbetrag(betrag) -> None:
    """Betrag muss endlich, im Wertebereich und ein positiver, exakter Centbetrag sein – vor dem Speichern prüfen."""
    from decimal import InvalidOperation
    from fastapi import HTTPException
    import math

    if not isinstance(betrag, (int, float)) or not math.isfinite(betrag):
        raise HTTPException(status_code=422, detail="Betrag muss eine endliche Zahl sein.")
    raw = Decimal(str(betrag))
    if raw.copy_abs() >= Decimal(10) ** 10:  # Geld = Numeric(12,2): maximal 9.999.999.999,99
        raise HTTPException(status_code=422, detail="Betrag ist zu groß (maximal 9.999.999.999,99 €).")
    try:
        b = auf_cent(betrag)
    except InvalidOperation:
        raise HTTPException(status_code=422, detail="Betrag ist nicht als Centbetrag darstellbar.")
    if b is None or b <= 0 or raw != b:
        raise HTTPException(status_code=422, detail="Betrag muss ein positiver Centbetrag sein (exakt zwei Nachkommastellen).")


def create_auszahlung(db: Session, payload: AuszahlungCreate) -> Auszahlung:
    sqlite_schreibsperre(db)
    try:
        pruefe_centbetrag(payload.betrag)
    except Exception:
        db.rollback()
        raise
    obj = Auszahlung(**_dump(payload))
    db.add(obj)
    db.flush()
    try:
        if obj.darlehen is not None:
            validiere_auszahlungen(db, obj.darlehen)
    except Exception:
        db.rollback()
        raise
    db.commit()
    db.refresh(obj)
    return obj

def update_auszahlung(db: Session, auszahlung_id: int, payload: AuszahlungUpdate) -> Auszahlung | None:
    sqlite_schreibsperre(db)
    obj = get_auszahlung(db, auszahlung_id)
    if not obj:
        return None
    data = _dump(payload, exclude_unset=True)
    try:
        if data.get("betrag") is not None:
            pruefe_centbetrag(data["betrag"])
    except Exception:
        db.rollback()
        raise
    for k, v in data.items():
        if v is None and k in ("datum", "betrag"):
            continue  # explizites null bei Pflichtfeldern = nicht ändern
        setattr(obj, k, v)
    try:
        if obj.darlehen is not None:
            validiere_auszahlungen(db, obj.darlehen)
    except Exception:
        db.rollback()
        raise
    db.commit()
    db.refresh(obj)
    return obj

def delete_auszahlung(db: Session, auszahlung_id: int) -> bool:
    sqlite_schreibsperre(db)
    obj = get_auszahlung(db, auszahlung_id)
    if not obj:
        return False
    darlehen = obj.darlehen
    db.delete(obj)
    db.flush()
    try:
        if darlehen is not None:
            validiere_auszahlungen(db, darlehen)
    except Exception:
        db.rollback()
        raise
    commit_or_rollback(db)
    return True


# -------------------------
# Ratenänderungen
# -------------------------

AUSSETZUNG_ARTEN = ("tilgungsaussetzung", "ratenaussetzung")


def validiere_ratenaenderung(db: Session, darlehen_id: int, art: str, ab, bis, rate, dokument_id=None, exclude_id: int | None = None) -> None:
    """422 bei: ab > bis, fehlendes bis/Pflicht-rate, rate <= 0, Überlappung der Aussetzungen, unbekanntes Dokument."""
    from fastapi import HTTPException

    from app.models_extensions import Dokument

    if art not in ("rate",) + AUSSETZUNG_ARTEN:
        raise HTTPException(status_code=422, detail="Unbekannte Art der Ratenänderung.")
    if art in AUSSETZUNG_ARTEN and bis is None:
        raise HTTPException(status_code=422, detail="Bei einer Aussetzung muss das Feld „bis“ gesetzt sein.")
    if bis is not None and ab is not None and ab > bis:
        raise HTTPException(status_code=422, detail="„Ab“ darf nicht nach „bis“ liegen.")
    if art == "rate" and rate is None:
        raise HTTPException(status_code=422, detail="Bei einer Ratenänderung muss eine Rate angegeben werden.")
    if rate is not None and auf_cent(rate) <= 0:
        raise HTTPException(status_code=422, detail="Die Rate muss größer als 0 sein.")
    if dokument_id is not None and db.get(Dokument, dokument_id) is None:
        raise HTTPException(status_code=422, detail="Das verknüpfte Dokument wurde nicht gefunden.")
    if art in AUSSETZUNG_ARTEN:
        ueberlappt = (db.query(DarlehenRatenaenderung)
                      .filter(DarlehenRatenaenderung.darlehen_id == darlehen_id,
                              DarlehenRatenaenderung.art.in_(AUSSETZUNG_ARTEN),
                              DarlehenRatenaenderung.ab <= bis,
                              DarlehenRatenaenderung.bis >= ab))
        if exclude_id is not None:
            ueberlappt = ueberlappt.filter(DarlehenRatenaenderung.id != exclude_id)
        if ueberlappt.first() is not None:
            raise HTTPException(status_code=422, detail="Aussetzungen dürfen sich nicht überlappen.")


def list_ratenaenderungen(db: Session, darlehen_id: int) -> list[DarlehenRatenaenderung]:
    return (
        db.query(DarlehenRatenaenderung)
        .filter(DarlehenRatenaenderung.darlehen_id == darlehen_id)
        .order_by(DarlehenRatenaenderung.ab.asc(), DarlehenRatenaenderung.id.asc())
        .all()
    )

def get_ratenaenderung(db: Session, ratenaenderung_id: int) -> DarlehenRatenaenderung | None:
    return db.get(DarlehenRatenaenderung, ratenaenderung_id)

def create_ratenaenderung(db: Session, payload: RatenaenderungCreate) -> DarlehenRatenaenderung:
    validiere_ratenaenderung(db, payload.darlehen_id, payload.art, payload.ab, payload.bis, payload.rate, payload.dokument_id)
    obj = DarlehenRatenaenderung(**_dump(payload))
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return obj

def update_ratenaenderung(db: Session, ratenaenderung_id: int, payload: RatenaenderungUpdate) -> DarlehenRatenaenderung | None:
    obj = get_ratenaenderung(db, ratenaenderung_id)
    if not obj:
        return None
    data = _dump(payload, exclude_unset=True)
    art = data.get("art", obj.art)
    ab = data.get("ab", obj.ab)
    bis = data.get("bis", obj.bis)
    rate = data.get("rate", obj.rate)
    dokument_id = data.get("dokument_id", obj.dokument_id)
    validiere_ratenaenderung(db, obj.darlehen_id, art, ab, bis, rate, dokument_id, exclude_id=obj.id)
    for k, v in data.items():
        setattr(obj, k, v)
    db.commit()
    db.refresh(obj)
    return obj

def delete_ratenaenderung(db: Session, ratenaenderung_id: int) -> bool:
    obj = get_ratenaenderung(db, ratenaenderung_id)
    if not obj:
        return False
    db.delete(obj)
    commit_or_rollback(db)
    return True

