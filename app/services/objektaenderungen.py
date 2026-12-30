"""Objektweite Änderungen erst nach Bestätigung der konkreten Version anwenden."""

import json
from datetime import date
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import Integer, JSON, and_, cast, func, or_, select, type_coerce
from sqlalchemy.orm import Session

from app import zeitbasis
from app import security, zugriff_dokumente
from app.crud.finanzierung import (
    darlehen_anlegen, einheiten_setzen, pruefe_centbetrag, pruefe_sondertilgungen_ab, validiere_auszahlungsstand,
)
from app.models import Darlehen, Einheit, Erwerb, Immobilie, darlehen_einheiten
from app.models_auth import BenutzerEigentuemer, DokumentFreigabe, ObjektAenderung, ObjektAenderungBestaetigung
from app.models_extensions import Auszahlung, Dokument, EigentumsAnteil, Zinsperiode
from app.schemas import (
    DarlehenUpdate, DarlehensAbloesung, DarlehensAuszahlungen, DarlehensAuszahlungVorschlag, DarlehensErstzuordnung, DarlehensErwerbswechsel,
    DarlehensKonditionenUpdate, DarlehensZinsperiodeVorschlag, GemeinsamesDarlehenCreate, ImmobilieUpdate,
)
from app.services.audit import sicherheit_protokollieren
from app.services.dokumente import DATEITYPEN
from app.zugriff_auszahlungen import bearbeitbare_auszahlungen, darlehensfenster, tag_im_fenster
from app.zugriff_zeit import aktive_zuordnung

STAMMDATENFELDER = ("name", "adresse", "bundesland", "flurstueck")
KONDITIONEN = tuple(DarlehensKonditionenUpdate.model_fields)
# Reine Angabe für Unterlagen an die Bank, keine Kondition: braucht keinen Vorschlag und macht offene Vorschläge nicht hinfällig.
OHNE_BESTAETIGUNG = {"grundschuld"}


def objektweite_darlehen():
    """Nur Darlehen mit ausdrücklicher Zuordnung zu genau allen Einheiten."""
    links = darlehen_einheiten.c
    zugeordnet = select(1).where(
        links.darlehen_id == Darlehen.id, links.einheit_id == Einheit.id,
    ).correlate(Darlehen, Einheit).exists()
    einheiten = select(1).where(Einheit.immobilie_id == Darlehen.immobilie_id).correlate(Darlehen)
    fremde = select(1).select_from(darlehen_einheiten.join(Einheit)).where(
        links.darlehen_id == Darlehen.id, Einheit.immobilie_id != Darlehen.immobilie_id,
    ).correlate(Darlehen).exists()
    return select(Darlehen.id).where(einheiten.exists(), ~einheiten.where(~zugeordnet).exists(), ~fremde)


def ist_objektweites_darlehen(db: Session, darlehen_id: int) -> bool:
    return db.scalar(objektweite_darlehen().where(Darlehen.id == darlehen_id)) is not None


def _finanzierbare_alteinheiten():
    return select(Einheit.id).where(
        Einheit.immobilie_id == Darlehen.immobilie_id,
        or_(Darlehen.erwerb_id.is_(None), Einheit.erwerb_id == Darlehen.erwerb_id),
    ).correlate(Darlehen)


def implizit_zugeordnete_darlehen():
    """Aktive Altdarlehen ohne ausdrücklich gespeicherte Einheitslinks."""
    links = select(1).where(darlehen_einheiten.c.darlehen_id == Darlehen.id).correlate(Darlehen)
    return select(Darlehen.id).where(Darlehen.abgeloest_am.is_(None), _finanzierbare_alteinheiten().exists(), ~links.exists())


def finanzierbare_alteinheiten(darlehen: Darlehen) -> list[Einheit]:
    return [einheit for einheit in darlehen.immobilie.einheiten
            if darlehen.erwerb_id is None or einheit.erwerb_id == darlehen.erwerb_id]


def _erstzuordnung_beteiligung(darlehen: Darlehen, anteile: dict[int, list[int]]) -> dict[int, list[int]]:
    return {einheit.id: anteile[einheit.id] for einheit in finanzierbare_alteinheiten(darlehen)}


def personenauswahl(benutzer_id: int, heute: date):
    z = BenutzerEigentuemer
    return select(z.eigentuemer_id).where(
        *aktive_zuordnung(benutzer_id, heute),
        or_(z.daten_ab.is_(None), z.daten_ab <= heute),
        or_(z.daten_bis.is_(None), z.daten_bis >= heute),
    )


def beteiligung(db: Session, immobilie_id: int, heute: date) -> dict[int, list[int]]:
    a = EigentumsAnteil
    q = (
        select(Einheit.id, a.eigentuemer_id).select_from(Einheit)
        .outerjoin(a, and_(
            a.einheit_id == Einheit.id, a.gueltig_ab <= heute,
            or_(a.gueltig_bis.is_(None), a.gueltig_bis >= heute),
            a.zaehler > 0, a.nenner > 0,
        ))
        .where(Einheit.immobilie_id == immobilie_id).distinct()
        .order_by(Einheit.id, a.eigentuemer_id)
    )
    ergebnis: dict[int, list[int]] = {}
    for einheit_id, eigentuemer_id in db.execute(q):
        personen = ergebnis.setdefault(einheit_id, [])
        if eigentuemer_id is not None:
            personen.append(eigentuemer_id)
    return ergebnis


def vorschlagsberechtigte_personen(db: Session, benutzer_id: int, anteile: dict[int, list[int]], heute: date) -> set[int]:
    if not anteile:
        return set()
    gemeinsam = set.intersection(*(set(personen) for personen in anteile.values()))
    return gemeinsam.intersection(db.scalars(personenauswahl(benutzer_id, heute)))


def _enthaltene_personen(anteile: dict[int, list[int]]) -> set[int]:
    return {person for personen in anteile.values() for person in personen}


def bestaetigende_personen(db: Session, darlehen: Darlehen, *, erstzuordnung: bool) -> set[int]:
    anteile = beteiligung(db, darlehen.immobilie_id, zeitbasis.heute())
    if erstzuordnung:
        anteile = _erstzuordnung_beteiligung(darlehen, anteile)
    return _enthaltene_personen(anteile) if anteile and all(anteile.values()) else set()


def _text(daten: dict) -> str:
    return json.dumps(daten, sort_keys=True, ensure_ascii=False)


def _zinsstand(darlehen: Darlehen) -> list[DarlehensZinsperiodeVorschlag]:
    try:
        return [
            DarlehensZinsperiodeVorschlag.model_validate(periode)
            for periode in sorted(darlehen.zinsperioden, key=lambda z: (z.beginn, z.id))
        ]
    except ValidationError:
        raise HTTPException(422, "Der gespeicherte Zinsperiodenstand kann nicht als Vorschlag verwendet werden.") from None


def _auszahlungsstand(darlehen: Darlehen) -> list[DarlehensAuszahlungVorschlag]:
    return [DarlehensAuszahlungVorschlag.model_validate(zeile)
            for zeile in sorted(darlehen.auszahlungen, key=lambda z: (z.datum, z.id))]


def _auszahlungen_pruefen(darlehen: Darlehen, stand: list[DarlehensAuszahlungVorschlag]) -> None:
    ids = [zeile.id for zeile in stand if zeile.id is not None]
    if len(ids) != len(set(ids)) or not set(ids) <= {zeile.id for zeile in darlehen.auszahlungen}:
        raise HTTPException(422, "Auszahlungen müssen eindeutig zu diesem Darlehen gehören.")
    for zeile in stand:
        pruefe_centbetrag(zeile.betrag)
    validiere_auszahlungsstand(
        stand, ursprungsbetrag=darlehen.ursprungsbetrag, laufzeit_beginn=darlehen.laufzeit_beginn,
        laufzeitende=darlehen.laufzeitende, erste_rate_am=darlehen.erste_rate_am,
    )
    # Ohne laufzeit_beginn bestimmt die früheste Valuta den Beginn; sie darf keine Sondertilgung überholen.
    pruefe_sondertilgungen_ab(
        [*darlehen.sondertilgungen, *darlehen.belastungen],
        darlehen.laufzeit_beginn or min((z.datum for z in stand), default=None),
    )


def _erstzuordnung_pruefen(db: Session, darlehen: Darlehen, payload: DarlehensErstzuordnung,
                           einheiten: set[int]) -> None:
    ids = set(payload.einheit_ids)
    if not ids or len(ids) != len(payload.einheit_ids) or not ids <= einheiten:
        raise HTTPException(422, "Wähle mindestens eine Einheit aus dem bisherigen Finanzierungsumfang des Altdarlehens.")
    if db.scalar(implizit_zugeordnete_darlehen().where(Darlehen.id == darlehen.id)) is None:
        raise HTTPException(422, "Die Erstzuordnung setzt ein Darlehen ohne gespeicherte Einheitszuordnung voraus.")


def _auszahlungsvorschlag(db: Session, darlehen: Darlehen, payload: DarlehensAuszahlungen, benutzer_id: int | None):
    bisher = {zeile.id: zeile for zeile in _auszahlungsstand(darlehen)}
    gueltig = bisher
    if benutzer_id is not None:
        fenster = darlehensfenster(db, darlehen, benutzer_id)
        gueltig = {z.id: bisher[z.id] for z in bearbeitbare_auszahlungen(db, darlehen, fenster)}
        if not all(tag_im_fenster(z.datum, fenster) and (z.id is None or z.id in gueltig) for z in payload.auszahlungen):
            raise HTTPException(403, "Für diese Valuta fehlt die Berechtigung.")
    stand = [z for ident, z in bisher.items() if ident not in gueltig]
    for zeile in payload.auszahlungen:
        if zeile.id in gueltig and "notiz" not in zeile.model_fields_set:
            zeile = zeile.model_copy(update={"notiz": gueltig[zeile.id].notiz})
        stand.append(zeile)
    _auszahlungen_pruefen(darlehen, stand)
    return sorted(stand, key=lambda z: (z.datum, z.id or 0))


def _auszahlungen_anwenden(db: Session, darlehen: Darlehen, stand: list[DarlehensAuszahlungVorschlag]) -> None:
    bisher = {zeile.id: zeile for zeile in darlehen.auszahlungen}
    for zeile in stand:
        werte = zeile.model_dump(exclude={"id"})
        if zeile.id is None:
            db.add(Auszahlung(darlehen_id=darlehen.id, **werte))
        else:
            alt = bisher.pop(zeile.id)
            for feld, wert in werte.items():
                setattr(alt, feld, wert)
    for entfallen in bisher.values():
        db.delete(entfallen)


def _basis(ziel: Immobilie | Darlehen, *, heute: date | None = None, mit_auszahlungen: bool = False) -> dict:
    if isinstance(ziel, Immobilie):
        return {feld: getattr(ziel, feld) for feld in STAMMDATENFELDER}
    basis = DarlehenUpdate.model_validate({feld: getattr(ziel, feld) for feld in DarlehenUpdate.model_fields if feld not in OHNE_BESTAETIGUNG})
    daten = basis.model_dump(mode="json", exclude=OHNE_BESTAETIGUNG)
    if mit_auszahlungen:
        daten["auszahlungen"] = [zeile.model_dump(mode="json") for zeile in _auszahlungsstand(ziel)]
    if heute is not None:
        perioden = _zinsstand(ziel)
        daten["zinsperioden"] = [periode.model_dump(mode="json") for periode in perioden]
        daten["bearbeitbare_zinsperioden"] = [periode.id for periode in perioden if periode.ende >= heute]
    return daten


def _zinsperioden_pruefen(
    darlehen: Darlehen, vorschlag: list[DarlehensZinsperiodeVorschlag], heute: date,
) -> list[DarlehensZinsperiodeVorschlag]:
    perioden = _zinsstand(darlehen)
    bearbeitbar = {periode.id: periode for periode in perioden if periode.ende >= heute}
    vergangen = [periode for periode in perioden if periode.ende < heute]
    bereits_begonnen = {periode_id for periode_id, periode in bearbeitbar.items() if periode.beginn < heute}
    geordnet = sorted(vorschlag, key=lambda z: (z.beginn, z.ende, z.id or 0))
    ids = [periode.id for periode in geordnet if periode.id is not None]
    if len(ids) != len(set(ids)) or not set(ids) <= bearbeitbar.keys():
        raise HTTPException(422, "Zinsperioden müssen eindeutig zum laufenden oder künftigen Stand dieses Darlehens gehören.")
    if not bereits_begonnen.issubset(ids):
        raise HTTPException(422, "Laufende Zinsperioden behalten ihren bisherigen Beginn und Zinssatz.")
    for periode in geordnet:
        if periode.ende < max(periode.beginn, heute):
            raise HTTPException(422, "Für Zinsperioden ist ein zulässiges Enddatum erforderlich.")
        if periode.id in bereits_begonnen:
            vorher = bearbeitbar[periode.id]
            if (periode.beginn, periode.zinssatz, periode.rate) != (vorher.beginn, vorher.zinssatz, vorher.rate):
                raise HTTPException(422, "Bereits vergangene Konditionen dürfen nicht überschrieben werden.")
        elif periode.beginn < heute:
            raise HTTPException(422, "Neue oder künftige Zinsperioden dürfen nicht rückdatiert werden.")
        if any(alt.beginn <= periode.ende and periode.beginn <= alt.ende for alt in vergangen):
            raise HTTPException(422, "Zinsperioden dürfen sich nicht mit früheren Perioden überschneiden.")
    if any(vorher.ende >= danach.beginn for vorher, danach in zip(geordnet, geordnet[1:])):
        raise HTTPException(422, "Vorgeschlagene Zinsperioden dürfen sich nicht überschneiden.")
    return geordnet


def _zinsperioden_anwenden(
    db: Session, darlehen: Darlehen, neue_perioden: list[DarlehensZinsperiodeVorschlag], heute: date,
) -> None:
    bisher = {periode.id: periode for periode in darlehen.zinsperioden if periode.ende >= heute}
    for periode in neue_perioden:
        daten = periode.model_dump(exclude={"id"})
        zeile = bisher.pop(periode.id, None) if periode.id is not None else None
        if zeile is None:
            db.add(Zinsperiode(darlehen_id=darlehen.id, **daten))
        else:
            for feld, wert in daten.items():
                setattr(zeile, feld, wert)
    for zeile in bisher.values():
        db.delete(zeile)


def _validieren(daten: dict) -> None:
    if not set(daten).issubset(STAMMDATENFELDER):
        raise HTTPException(422, "Vorschläge betreffen Name, Adresse, Bundesland und Flurstück.")
    if any(feld in daten and daten[feld] is None for feld in ("name", "adresse")):
        raise HTTPException(422, "Name und Adresse müssen angegeben sein.")


def freigegebene_objektbelege(immobilie_id: int):
    f = DokumentFreigabe
    return (
        select(f, Dokument).join(Dokument, Dokument.id == f.dokument_id)
        .where(
            Dokument.geloescht_am.is_(None),
            f.widerrufen_am.is_(None), f.nur_aenderung.is_(False), f.objekt_typ == "immobilie", f.objekt_id == immobilie_id,
            Dokument.objekt_typ == f.objekt_typ, Dokument.objekt_id == f.objekt_id,
            Dokument.sha256 == f.sha256, Dokument.dokument_datum.between(f.von, f.bis),
        )
    )


def _beleg(db: Session, immobilie_id: int, dokument_id: int | None):
    return db.execute(
        freigegebene_objektbelege(immobilie_id).where(Dokument.id == dokument_id)
        .order_by(DokumentFreigabe.id.desc()).limit(1)
    ).first()


def _beleg_lesbar(db: Session, benutzer_id: int, dokument_id: int | None) -> bool:
    q = zugriff_dokumente.sichtbare_dokumente(db, benutzer_id)
    return q.filter(Dokument.id == dokument_id).with_entities(Dokument.id).first() is not None


def originalbelege(darlehen: Darlehen):
    return select(Dokument).where(
        Dokument.geloescht_am.is_(None), Dokument.dokument_datum <= zeitbasis.heute(),
        Dokument.mime_typ.in_(DATEITYPEN),
        Dokument.kategorie.in_(("darlehensvertrag", "korrespondenz", "protokoll", "abrechnung", "sonstiges")),
        or_(and_(Dokument.objekt_typ == "immobilie", Dokument.objekt_id == darlehen.immobilie_id),
            and_(Dokument.objekt_typ == "darlehen", Dokument.objekt_id == darlehen.id)),
    )


def _gebundener_originalbeleg(db: Session, freigabe: DokumentFreigabe, darlehen: Darlehen) -> Dokument | None:
    if freigabe.widerrufen_am is not None:
        return None
    return db.scalar(originalbelege(darlehen).where(
        Dokument.id == freigabe.dokument_id, Dokument.sha256 == freigabe.sha256,
        Dokument.objekt_typ == freigabe.objekt_typ, Dokument.objekt_id == freigabe.objekt_id,
        Dokument.dokument_datum == freigabe.von, Dokument.dokument_datum == freigabe.bis,
    ))


def originalbeleg_lesen(db: Session, aenderung: ObjektAenderung, freigabe: DokumentFreigabe) -> Dokument | None:
    if not freigabe.nur_aenderung or aenderung.status != "offen" or aenderung.ziel_typ != "darlehen":
        return None
    daten = json.loads(aenderung.vorschlag)
    if "auszahlungen" not in daten:
        return None
    erstzuordnung = "einheit_ids" in daten
    umfang = implizit_zugeordnete_darlehen() if erstzuordnung else objektweite_darlehen()
    darlehen = db.scalar(select(Darlehen).where(
        Darlehen.id == aenderung.darlehen_id, Darlehen.immobilie_id == aenderung.immobilie_id,
        Darlehen.abgeloest_am.is_(None), Darlehen.id.in_(umfang),
    ))
    if darlehen is None:
        return None
    anteile = beteiligung(db, darlehen.immobilie_id, zeitbasis.heute())
    if erstzuordnung:
        anteile = _erstzuordnung_beteiligung(darlehen, anteile)
    if _text(anteile) != aenderung.beteiligung or _text(_basis(darlehen, mit_auszahlungen=True)) != aenderung.bisher:
        return None
    return _gebundener_originalbeleg(db, freigabe, darlehen)


def beenden(db: Session, aenderung: ObjektAenderung, status: str, akteur: int) -> None:
    aenderung.status = status
    aenderung.erledigt_am = security.utc_now()
    sicherheit_protokollieren(db, "objektaenderung_" + status, ziel=aenderung.id, akteur=akteur)


def _neuanlage_pruefen(db: Session, daten: GemeinsamesDarlehenCreate, einheiten: set[int]) -> None:
    ids = daten.einheit_ids
    if len(ids) != len(einheiten) or set(ids) != einheiten:
        raise HTTPException(422, "Der Darlehensvorschlag muss genau alle Einheiten des Objekts nennen.")
    if daten.erwerb_id is not None:
        erwerbseinheiten = set(db.scalars(select(Einheit.id).where(
            Einheit.immobilie_id == daten.immobilie_id, Einheit.erwerb_id == daten.erwerb_id,
        )))
        if erwerbseinheiten != einheiten:
            raise HTTPException(422, "Der angegebene Erwerb muss alle Einheiten dieses Objekts umfassen.")


def _vorgeschlagene_einheiten(db: Session):
    a = ObjektAenderung
    if db.get_bind().dialect.name == "sqlite":
        ids = func.json_each(a.vorschlag, "$.einheit_ids").table_valued("value")
        anzahl = func.json_array_length(a.vorschlag, "$.einheit_ids")
    else:
        daten = cast(a.vorschlag, JSON)
        ids = func.json_array_elements_text(daten["einheit_ids"]).table_valued("value")
        anzahl = func.json_array_length(daten["einheit_ids"])
    return select(cast(ids.c.value, Integer)).correlate(a), anzahl


def neuanlage_einheiten_unveraendert(db: Session):
    # Solange Einheiten oder Erwerbsbezüge geändert sind, bleiben die Vertragsdaten
    # aus dem alten Vorschlag aus Eigentümerlisten und -details ausgeschlossen.
    a = ObjektAenderung
    ids, anzahl = _vorgeschlagene_einheiten(db)
    erwerb = _vorschlagsdaten(db)["erwerb_id"].as_integer()
    einheiten = select(func.count(Einheit.id)).where(
        Einheit.immobilie_id == a.immobilie_id,
    ).correlate(a)
    passend = einheiten.where(
        Einheit.id.in_(ids),
        or_(erwerb.is_(None), Einheit.erwerb_id == erwerb),
    )
    return and_(einheiten.scalar_subquery() == anzahl, passend.scalar_subquery() == anzahl)


def erstzuordnung_einheiten_unveraendert(db: Session):
    a = ObjektAenderung
    ids, anzahl = _vorgeschlagene_einheiten(db)
    bisher = type_coerce(a.bisher, JSON) if db.get_bind().dialect.name == "sqlite" else cast(a.bisher, JSON)
    passend = _finanzierbare_alteinheiten().where(Einheit.id.in_(ids)).correlate(Darlehen, a)
    links = darlehen_einheiten.c
    gespeichert = select(func.count(links.einheit_id)).where(links.darlehen_id == Darlehen.id).correlate(Darlehen)
    gespeichert_auswahl = gespeichert.where(links.einheit_id.in_(ids)).correlate(Darlehen, a)
    return select(Darlehen.id).where(
        Darlehen.id == a.darlehen_id, Darlehen.immobilie_id == a.immobilie_id,
        Darlehen.erwerb_id.is_not_distinct_from(bisher["erwerb_id"].as_integer()),
        anzahl > 0, passend.with_only_columns(func.count(Einheit.id)).scalar_subquery() == anzahl,
        or_(
            and_(a.status == "wirksam", gespeichert.scalar_subquery() == anzahl,
                 gespeichert_auswahl.scalar_subquery() == anzahl),
            and_(a.status != "wirksam", Darlehen.abgeloest_am.is_(None), gespeichert.scalar_subquery() == 0),
        ),
    ).correlate(a).exists()


def _vorschlagsdaten(db: Session):
    vorschlag = ObjektAenderung.vorschlag
    return type_coerce(vorschlag, JSON) if db.get_bind().dialect.name == "sqlite" else cast(vorschlag, JSON)


def erwerbswechsel_ziel(db: Session):
    return _vorschlagsdaten(db)["erwerb_id"].as_integer()


def abloesedatum_im_vorschlag(db: Session):
    return _vorschlagsdaten(db)["abgeloest_am"].as_string()


def auszahlungen_im_vorschlag(db: Session):
    return _vorschlagsdaten(db)["auszahlungen"].as_string()


def erstzuordnung_im_vorschlag(db: Session):
    return _vorschlagsdaten(db)["einheit_ids"].as_string()


def erwerb_im_objekt(immobilie_id, erwerb_id):
    einheiten = select(1).select_from(Einheit).correlate_except(Einheit)
    passende = einheiten.where(Einheit.immobilie_id == immobilie_id, Einheit.erwerb_id == erwerb_id)
    fremde = einheiten.where(Einheit.erwerb_id == erwerb_id, Einheit.immobilie_id != immobilie_id)
    fehlende = einheiten.where(
        Einheit.immobilie_id == immobilie_id,
        or_(Einheit.erwerb_id.is_(None), Einheit.erwerb_id != erwerb_id),
    )
    return and_(passende.exists(), ~fremde.exists(), ~fehlende.exists())


def _erwerbsstand(db: Session, immobilie_id: int, erwerb_id: int) -> dict | None:
    erwerb = db.scalar(select(Erwerb).where(Erwerb.id == erwerb_id, erwerb_im_objekt(immobilie_id, erwerb_id)))
    if erwerb is None:
        return None
    return {
        "id": erwerb.id, "art": erwerb.art, "datum": erwerb.datum.isoformat(),
        "vertragsdatum": erwerb.vertragsdatum.isoformat() if erwerb.vertragsdatum else None,
        "kaufpreis": str(erwerb.kaufpreis) if erwerb.kaufpreis is not None else None,
    }


def _abloesung_pruefen(darlehen: Darlehen, datum: date, heute: date) -> None:
    if datum > heute or (darlehen.laufzeit_beginn is not None and datum < darlehen.laufzeit_beginn):
        raise HTTPException(422, "Das Ablösedatum muss ab Darlehensbeginn und spätestens heute liegen.")


def _anwenden(
    db: Session, aenderung: ObjektAenderung, ziel: Immobilie | Darlehen, daten: dict, akteur: int, heute: date,
) -> None:
    if aenderung.ziel_typ == "darlehen_anlegen":
        darlehen = darlehen_anlegen(db, GemeinsamesDarlehenCreate.model_validate(daten))
        db.flush()
        aenderung.darlehen_id = darlehen.id
        beenden(db, aenderung, "wirksam", akteur)
        return
    if isinstance(ziel, Darlehen):
        if "erwerb_id" in daten:
            daten = DarlehensErwerbswechsel.model_validate(daten).model_dump()
        elif "abgeloest_am" in daten:
            daten = DarlehensAbloesung.model_validate(daten).model_dump()
        elif "auszahlungen" in daten:
            payload: DarlehensAuszahlungen
            if "einheit_ids" in daten:
                payload = DarlehensErstzuordnung.model_validate(daten)
                einheiten_setzen(db, ziel, payload.einheit_ids)
            else:
                payload = DarlehensAuszahlungen.model_validate(daten)
            _auszahlungen_anwenden(db, ziel, payload.auszahlungen)
            daten = {}
        else:
            konditionen = DarlehensKonditionenUpdate.model_validate(daten)
            daten = konditionen.model_dump(exclude_unset=True, exclude={"zinsperioden"})
            if konditionen.zinsperioden is not None:
                _zinsperioden_anwenden(db, ziel, konditionen.zinsperioden, heute)
    for feld, wert in daten.items():
        setattr(ziel, feld, wert)
    beenden(db, aenderung, "wirksam", akteur)


def offene_aenderungen(immobilie_id, ziel_typ: str):
    return select(ObjektAenderung.id).where(
        ObjektAenderung.immobilie_id == immobilie_id, ObjektAenderung.status == "offen",
        ObjektAenderung.ziel_typ == ziel_typ,
    )


def eigentum_erfasst(db: Session, immobilie_id: int) -> bool:
    q = (
        select(EigentumsAnteil.id)
        .join(Einheit, Einheit.id == EigentumsAnteil.einheit_id)
        .where(Einheit.immobilie_id == immobilie_id, EigentumsAnteil.zaehler > 0, EigentumsAnteil.nenner > 0)
    )
    return db.scalar(q.limit(1)) is not None


def gemeinsame_zuordnung(db: Session, immobilie_id: int, einheit_ids: list[int] | None, erwerb_id: int | None) -> bool:
    """Prüft auch die vom Darlehensplan abgeleitete Zuordnung."""
    einheiten = dict(db.execute(
        select(Einheit.id, Einheit.erwerb_id).where(Einheit.immobilie_id == immobilie_id),
    ).all())
    if not einheiten:
        return False
    wirksam = set(einheit_ids or ())
    if not wirksam and erwerb_id is not None:
        wirksam = {id_ for id_, erwerb in einheiten.items() if erwerb == erwerb_id}
    return not wirksam or wirksam == einheiten.keys()


def direkt_pflegbar(db: Session, objekt: Immobilie, daten: dict) -> bool:
    if not any(feld in STAMMDATENFELDER and getattr(objekt, feld) != wert for feld, wert in daten.items()):
        return True
    return (
        db.scalar(offene_aenderungen(objekt.id, "stammdaten").limit(1)) is None
        and not eigentum_erfasst(db, objekt.id)
    )


def darlehen_bestaetigung_noetig(db: Session, darlehen: Darlehen) -> bool:
    if darlehen.abgeloest_am is not None:
        return True
    offen = offene_aenderungen(darlehen.immobilie_id, "darlehen").where(ObjektAenderung.darlehen_id == darlehen.id)
    return db.scalar(offen.limit(1)) is not None or (
        ist_objektweites_darlehen(db, darlehen.id) and eigentum_erfasst(db, darlehen.immobilie_id)
    )


def _mehrere_objekte_in_einer_hand(db: Session, darlehen: Darlehen, einheit_ids: set[int]) -> bool:
    """Wechsel zwischen einem und mehreren Objekten: Gehören alle Einheiten derselben Person, betrifft er niemanden sonst."""
    einheiten = list(db.scalars(select(Einheit).where(Einheit.id.in_(einheit_ids))))
    objekte = {e.immobilie_id for e in einheiten}
    offen = offene_aenderungen(darlehen.immobilie_id, "darlehen").where(ObjektAenderung.darlehen_id == darlehen.id)
    if len(objekte) < 2 or db.scalar(offen.limit(1)) is not None:
        return False
    heute = zeitbasis.heute()
    personen = {einheit: ids for objekt in objekte for einheit, ids in beteiligung(db, objekt, heute).items()}
    return all(len(personen[e.id]) == 1 for e in einheiten) and len({personen[e.id][0] for e in einheiten}) == 1


def darlehen_direkt_pflegbar(db: Session, darlehen: Darlehen, payload: DarlehenUpdate) -> bool:
    basis = _basis(darlehen)
    daten = payload.model_dump(mode="json", exclude_unset=True, exclude=OHNE_BESTAETIGUNG)
    if daten.get("einheit_ids") is not None:
        daten["einheit_ids"] = sorted(set(daten["einheit_ids"]))
    else:
        daten.pop("einheit_ids", None)  # Bestehender PATCH: null lässt die Zuordnung unangetastet.
    geaendert = {feld for feld, wert in daten.items() if wert != basis[feld]}
    if darlehen.abgeloest_am is not None:
        return not geaendert
    zuordnung = {"immobilie_id", "einheit_ids", "erwerb_id"}
    if geaendert and geaendert <= {"einheit_ids", "erwerb_id"} and _mehrere_objekte_in_einer_hand(
            db, darlehen, set(darlehen.einheit_ids) | set(daten.get("einheit_ids", ()))):
        return True
    if geaendert.intersection(zuordnung):
        immobilie_id = daten.get("immobilie_id", darlehen.immobilie_id)
        standard = [] if immobilie_id != darlehen.immobilie_id else darlehen.einheit_ids
        if (eigentum_erfasst(db, immobilie_id)
                and gemeinsame_zuordnung(db, immobilie_id, daten.get("einheit_ids", standard),
                                        daten.get("erwerb_id", darlehen.erwerb_id))):
            return False
    return not (
        geaendert.intersection((*KONDITIONEN, *zuordnung))
        and darlehen_bestaetigung_noetig(db, darlehen)
    )


def _darlehen_noetig(darlehen: Darlehen | None) -> Darlehen:
    """Darlehensvorschläge brauchen ein bestehendes Darlehen."""
    if darlehen is None:
        raise HTTPException(422, "Der Vorschlag braucht ein bestehendes Darlehen.")
    return darlehen


def freigabe_der_aenderung(db: Session, aenderung: ObjektAenderung) -> DokumentFreigabe:
    """Belegfreigabe einer Änderung; der Fremdschlüssel verhindert eine fehlende Freigabe."""
    freigabe = db.get(DokumentFreigabe, aenderung.beleg_freigabe_id)
    if freigabe is None:
        raise ValueError(f"Belegfreigabe {aenderung.beleg_freigabe_id} fehlt")
    return freigabe


def anlegen(
    db: Session, objekt: Immobilie,
    payload: (ImmobilieUpdate | DarlehensKonditionenUpdate | GemeinsamesDarlehenCreate
              | DarlehensErwerbswechsel | DarlehensAbloesung | DarlehensAuszahlungen),
    beleg_id: int, akteur: int, *, ist_admin: bool, erfasst_fuer: int | None, darlehen: Darlehen | None = None,
    anfrage_id: UUID | None = None,
    originalbeleg_grundlage: str | None = None, originalbeleg_personen: set[int] | None = None,
    ersetzt: ObjektAenderung | None = None,
) -> ObjektAenderung:
    heute = zeitbasis.heute()
    anteile = beteiligung(db, objekt.id, heute)
    ziel = darlehen if darlehen is not None else objekt
    ziel_typ = "darlehen" if darlehen is not None else "stammdaten"
    daten = payload.model_dump(mode="json", exclude_unset=True)
    if ist_admin:
        if erfasst_fuer is not None:
            raise HTTPException(422, "Ein administrativer Vorschlag wird ohne Eigentümervertretung erfasst.")
    elif erfasst_fuer not in vorschlagsberechtigte_personen(db, akteur, anteile, heute):
        raise HTTPException(403, "Für diese Objektänderung fehlt die Berechtigung.")

    if isinstance(payload, DarlehensErstzuordnung):
        if not ist_admin:
            raise HTTPException(403, "Nur der Admin kann die Erstzuordnung vorschlagen.")
        if darlehen is None:
            raise HTTPException(422, "Die Erstzuordnung braucht ein bestehendes Darlehen.")
        anteile = _erstzuordnung_beteiligung(darlehen, anteile)
        _erstzuordnung_pruefen(db, darlehen, payload, set(anteile))
        daten["einheit_ids"] = sorted(payload.einheit_ids)

    personen = _enthaltene_personen(anteile)
    if originalbeleg_grundlage is not None:
        if not ist_admin:
            raise HTTPException(403, "Nur der Admin kann einen Originalbeleg freigeben.")
        if darlehen is None or not isinstance(payload, DarlehensAuszahlungen):
            raise HTTPException(422, "Ein Originalbeleg ist nur für Auszahlungsvorschläge zulässig.")
        if not anteile or not all(anteile.values()) or personen != originalbeleg_personen:
            raise HTTPException(409, "Die bestätigenden Personen haben sich geändert. Lade den Vorschlag erneut.")
    neuanlage = isinstance(payload, GemeinsamesDarlehenCreate)
    version = uuid4().hex
    if isinstance(payload, GemeinsamesDarlehenCreate):
        ziel_typ = "darlehen_anlegen"
        _neuanlage_pruefen(db, payload, set(anteile))
        if not all(anteile.values()):
            raise HTTPException(422, "Für alle Einheiten muss aktuelles Eigentum erfasst sein.")
        daten = payload.model_dump(mode="json")
        daten["einheit_ids"] = sorted(payload.einheit_ids)
        version = uuid5(NAMESPACE_URL, f"vermetris:darlehen-anlegen:{akteur}:{anfrage_id}").hex
    elif darlehen is None:
        _validieren(daten)
    elif darlehen.abgeloest_am is not None:
        raise HTTPException(409, "Das Darlehen ist bereits abgelöst.")
    elif isinstance(payload, (DarlehensErwerbswechsel, DarlehensAbloesung, DarlehensAuszahlungen)) and not all(anteile.values()):
        raise HTTPException(422, "Für alle Einheiten muss aktuelles Eigentum erfasst sein.")
    perioden = payload.zinsperioden if isinstance(payload, DarlehensKonditionenUpdate) else None
    ist_auszahlung = isinstance(payload, DarlehensAuszahlungen)
    bisher = _basis(ziel, heute=heute if perioden is not None else None, mit_auszahlungen=ist_auszahlung)
    if isinstance(payload, DarlehensAuszahlungen):
        stand = _auszahlungsvorschlag(db, _darlehen_noetig(darlehen), payload, None if ist_admin else akteur)
        daten["auszahlungen"] = [zeile.model_dump(mode="json") for zeile in stand]
    if isinstance(payload, DarlehensKonditionenUpdate) and "laufzeitende" in daten:
        konditionen_darlehen = _darlehen_noetig(darlehen)
        validiere_auszahlungsstand(konditionen_darlehen.auszahlungen, ursprungsbetrag=konditionen_darlehen.ursprungsbetrag,
            laufzeit_beginn=konditionen_darlehen.laufzeit_beginn, laufzeitende=payload.laufzeitende,
            erste_rate_am=konditionen_darlehen.erste_rate_am)
    if isinstance(payload, DarlehensErwerbswechsel):
        stand = _erwerbsstand(db, objekt.id, payload.erwerb_id)
        if stand is None:
            raise HTTPException(422, "Der Zielerwerb muss genau die Einheiten dieses Objekts umfassen.")
        bisher["zielerwerb"] = stand
    if isinstance(payload, DarlehensAbloesung):
        _abloesung_pruefen(_darlehen_noetig(darlehen), payload.abgeloest_am, heute)
        bisher["abgeloest_am"] = None
    daten.pop("zinsperioden", None)
    if not neuanlage:
        daten = {feld: wert for feld, wert in daten.items() if wert != bisher[feld]}
    if isinstance(payload, DarlehensErstzuordnung):
        # Der Vorschlag enthält auch den ausdrücklich bestätigten Stand ohne Auszahlungen.
        daten.setdefault("auszahlungen", bisher["auszahlungen"])
    if perioden is not None:
        vorschlag = [periode.model_dump(mode="json") for periode in _zinsperioden_pruefen(_darlehen_noetig(darlehen), perioden, heute)]
        bisherige_perioden = [periode for periode in bisher["zinsperioden"] if periode["id"] in bisher["bearbeitbare_zinsperioden"]]
        if vorschlag != bisherige_perioden:
            daten["zinsperioden"] = vorschlag
    if not daten:
        raise HTTPException(422, "Der Vorschlag enthält keine Änderung.")
    if originalbeleg_grundlage is None:
        zeile = _beleg(db, objekt.id, beleg_id)
        if zeile is None or (not ist_admin and not _beleg_lesbar(db, akteur, beleg_id)):
            raise HTTPException(422, "Für den Vorschlag ist ein für dieses Objekt freigegebener Beleg erforderlich.")
        belegfreigabe, beleg = zeile
    else:
        beleg = db.scalar(originalbelege(_darlehen_noetig(darlehen)).where(Dokument.id == beleg_id))
        if beleg is None:
            raise HTTPException(422, "Der Originalbeleg ist für dieses Darlehen nicht verfügbar.")
        belegfreigabe = DokumentFreigabe(
            dokument_id=beleg.id, erteilt_von=akteur, objekt_typ=beleg.objekt_typ, objekt_id=beleg.objekt_id,
            sha256=beleg.sha256, von=beleg.dokument_datum, bis=beleg.dokument_datum,
            grundlage=originalbeleg_grundlage, erstellt_am=security.utc_now(), nur_aenderung=True,
        )
    zugriff_dokumente.dokument_bytes(beleg)
    offen = offene_aenderungen(objekt.id, ziel_typ)
    if darlehen is not None:
        offen = offen.where(ObjektAenderung.darlehen_id == darlehen.id)
    alt_id = db.scalar(
        select(ObjektAenderung.id).where(ObjektAenderung.version == version) if neuanlage else offen.limit(1),
    )
    alt = db.get(ObjektAenderung, alt_id) if alt_id is not None else None
    if ersetzt is not None:
        if (alt is None or alt.id != ersetzt.id or alt.bisher != _text(bisher)
                or alt.beteiligung != _text(anteile) or alt.vorschlag != _text(daten)):
            raise HTTPException(409, "Der Ausgangsstand hat sich geändert. Prüfe den Vorschlag erneut.")
        beenden(db, alt, "widerrufen", akteur)
    elif alt is not None:
        alte_freigabe = freigabe_der_aenderung(db, alt)
        gleicher_beleg = alt.beleg_freigabe_id == belegfreigabe.id or (
            originalbeleg_grundlage is not None and alte_freigabe.nur_aenderung
            and alte_freigabe.grundlage == originalbeleg_grundlage
            and (original := _gebundener_originalbeleg(db, alte_freigabe, _darlehen_noetig(darlehen))) is not None
            and original.id == beleg.id
        )
        if (
            alt.erfasst_von == akteur and alt.erfasst_fuer == erfasst_fuer
            and alt.ziel_typ == ziel_typ and alt.vorschlag == _text(daten)
            and gleicher_beleg
            and (neuanlage or (alt.bisher == _text(bisher) and alt.beteiligung == _text(anteile)))
        ):
            return alt
        if neuanlage:
            raise HTTPException(409, "Diese Anfrage-ID ist bereits an einen anderen Darlehensvorschlag gebunden.")
        raise HTTPException(409, "Für dieses Objekt liegt bereits eine offene Änderung vor.")

    if originalbeleg_grundlage is not None:
        db.add(belegfreigabe)
        db.flush()
        sicherheit_protokollieren(db, "originalbeleg_fuer_vorschlag_freigegeben", ziel=belegfreigabe.id, akteur=akteur)
    aenderung = ObjektAenderung(
        immobilie_id=objekt.id, ziel_typ=ziel_typ, darlehen_id=darlehen.id if darlehen is not None else None,
        erfasst_von=akteur, erfasst_fuer=erfasst_fuer,
        beleg_freigabe_id=belegfreigabe.id, version=version, bisher=_text(bisher),
        vorschlag=_text(daten), beteiligung=_text(anteile), status="offen", erfasst_am=security.utc_now(),
    )
    db.add(aenderung)
    db.flush()
    erforderlich = personen - {erfasst_fuer}
    db.add_all(ObjektAenderungBestaetigung(aenderung_id=aenderung.id, eigentuemer_id=p)
               for p in sorted(erforderlich))
    sicherheit_protokollieren(db, "objektaenderung_erfasst", ziel=aenderung.id, akteur=akteur)
    if not erforderlich:
        _anwenden(db, aenderung, ziel, daten, akteur, heute)
    db.flush()
    return aenderung


def bestaetigungen(db: Session, aenderung: ObjektAenderung) -> list[ObjektAenderungBestaetigung]:
    b = ObjektAenderungBestaetigung
    return list(db.scalars(select(b).where(b.aenderung_id == aenderung.id).order_by(b.eigentuemer_id)))


def bestaetigen(
    db: Session, aenderung: ObjektAenderung, objekt: Immobilie, *, version: str, person: int, akteur: int,
) -> None:
    heute = zeitbasis.heute()
    zeilen = bestaetigungen(db, aenderung)
    eigene = next((z for z in zeilen if z.eigentuemer_id == person), None)
    if eigene is None or person not in set(db.scalars(personenauswahl(akteur, heute))):
        raise HTTPException(403, "Für diese Bestätigung fehlt die Berechtigung.")
    if version != aenderung.version:
        raise HTTPException(409, "Die Bestätigung muss zur vorgelegten Änderungsversion gehören.")
    belegfreigabe = freigabe_der_aenderung(db, aenderung)
    daten = json.loads(aenderung.vorschlag)
    erwerbswechsel = aenderung.ziel_typ == "darlehen" and "erwerb_id" in daten
    erstzuordnung = aenderung.ziel_typ == "darlehen" and "einheit_ids" in daten
    if eigene.bestaetigt_am is not None and aenderung.status == "wirksam":
        if (belegfreigabe.widerrufen_am is not None
                or (not belegfreigabe.nur_aenderung and not _beleg_lesbar(db, akteur, belegfreigabe.dokument_id))):
            raise HTTPException(403, "Für diese Bestätigung fehlt die Berechtigung.")
        if aenderung.ziel_typ == "darlehen_anlegen" and not db.scalar(select(
            neuanlage_einheiten_unveraendert(db),
        ).select_from(ObjektAenderung).where(ObjektAenderung.id == aenderung.id)):
            raise HTTPException(403, "Für diese Bestätigung fehlt die Berechtigung.")
        if erstzuordnung and not db.scalar(select(
            erstzuordnung_einheiten_unveraendert(db),
        ).select_from(ObjektAenderung).where(ObjektAenderung.id == aenderung.id)):
            raise HTTPException(403, "Für diese Bestätigung fehlt die Berechtigung.")
        if erwerbswechsel and not db.scalar(select(erwerb_im_objekt(objekt.id, daten["erwerb_id"]))):
            raise HTTPException(403, "Für diese Bestätigung fehlt die Berechtigung.")
        return
    if aenderung.status != "offen":
        raise HTTPException(409, "Der Vorschlag ist abgeschlossen.")
    if belegfreigabe.nur_aenderung:
        original = originalbeleg_lesen(db, aenderung, belegfreigabe)
        nachweis = (belegfreigabe, original) if original is not None else None
    else:
        nachweis = _beleg(db, objekt.id, belegfreigabe.dokument_id)
    aktuell = beteiligung(db, objekt.id, heute)
    ziel: Immobilie | Darlehen | None = objekt
    if aenderung.ziel_typ == "darlehen":
        darf_vorgeschlagen_werden = implizit_zugeordnete_darlehen() if erstzuordnung else objektweite_darlehen()
        ziel = db.scalar(select(Darlehen).where(
            Darlehen.id == aenderung.darlehen_id, Darlehen.immobilie_id == objekt.id,
            Darlehen.id.in_(darf_vorgeschlagen_werden),
        ))
        if erstzuordnung and ziel is not None:
            aktuell = _erstzuordnung_beteiligung(ziel, aktuell)
    mit_zinsperioden = "zinsperioden" in json.loads(aenderung.bisher)
    auszahlungen = aenderung.ziel_typ == "darlehen" and "auszahlungen" in daten
    stand = _basis(ziel, heute=heute if mit_zinsperioden else None, mit_auszahlungen=auszahlungen) if ziel is not None else None
    if stand is not None and erwerbswechsel:
        stand["zielerwerb"] = _erwerbsstand(db, objekt.id, daten["erwerb_id"])
    abloesung = aenderung.ziel_typ == "darlehen" and "abgeloest_am" in daten
    ziel_darlehen = ziel if isinstance(ziel, Darlehen) else None
    if stand is not None and abloesung:
        stand["abgeloest_am"] = (ziel_darlehen.abgeloest_am.isoformat()
                                 if ziel_darlehen is not None and ziel_darlehen.abgeloest_am is not None else None)
    if (
        ziel is None or stand is None or _text(aktuell) != aenderung.beteiligung
        or _text(stand) != aenderung.bisher
        or nachweis is None or nachweis[0].id != aenderung.beleg_freigabe_id
    ):
        beenden(db, aenderung, "veraltet", akteur)
        db.commit()
        raise HTTPException(409, "Der Vorschlag ist veraltet und muss neu erfasst werden.")
    if not belegfreigabe.nur_aenderung and not _beleg_lesbar(db, akteur, nachweis[1].id):
        raise HTTPException(403, "Für diese Bestätigung fehlt die Berechtigung.")
    try:
        zugriff_dokumente.dokument_bytes(nachweis[1])
    except HTTPException:
        raise HTTPException(409, "Der freigegebene Beleg ist momentan nicht verifizierbar.") from None
    if aenderung.ziel_typ == "stammdaten":
        _validieren(daten)
    else:
        try:
            if aenderung.ziel_typ == "darlehen_anlegen":
                _neuanlage_pruefen(db, GemeinsamesDarlehenCreate.model_validate(daten), set(aktuell))
            elif abloesung:
                _abloesung_pruefen(_darlehen_noetig(ziel_darlehen), DarlehensAbloesung.model_validate(daten).abgeloest_am, heute)
            elif auszahlungen:
                payload: DarlehensAuszahlungen
                if "einheit_ids" in daten:
                    payload = DarlehensErstzuordnung.model_validate(daten)
                    _erstzuordnung_pruefen(db, _darlehen_noetig(ziel_darlehen), payload, set(aktuell))
                else:
                    payload = DarlehensAuszahlungen.model_validate(daten)
                _auszahlungen_pruefen(_darlehen_noetig(ziel_darlehen), payload.auszahlungen)
            elif not erwerbswechsel:
                konditionen = DarlehensKonditionenUpdate.model_validate(daten)
                konditionen_darlehen = _darlehen_noetig(ziel_darlehen)
                if konditionen.zinsperioden is not None:
                    _zinsperioden_pruefen(konditionen_darlehen, konditionen.zinsperioden, heute)
                if "laufzeitende" in daten:
                    validiere_auszahlungsstand(konditionen_darlehen.auszahlungen, ursprungsbetrag=konditionen_darlehen.ursprungsbetrag,
                        laufzeit_beginn=konditionen_darlehen.laufzeit_beginn, laufzeitende=konditionen.laufzeitende,
                        erste_rate_am=konditionen_darlehen.erste_rate_am)
        except HTTPException:
            beenden(db, aenderung, "veraltet", akteur)
            db.commit()
            raise HTTPException(409, "Der Darlehensvorschlag ist veraltet und muss neu erfasst werden.") from None
    if eigene.bestaetigt_am is None:
        eigene.bestaetigt_am = security.utc_now()
        eigene.bestaetigt_von = akteur
        sicherheit_protokollieren(db, "objektaenderung_bestaetigt", ziel=aenderung.id, akteur=akteur)
    if all(z.bestaetigt_am is not None for z in zeilen):
        _anwenden(db, aenderung, ziel, daten, akteur, heute)
    db.flush()
