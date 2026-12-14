"""Aufteilung eines gemeinsamen Belegs auf reguläre Kosten je Einheit."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from fractions import Fraction
from typing import TYPE_CHECKING

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import zeitbasis
from app.db import sqlite_schreibsperre
from app.models import Ausgabe, AusgabeGruppe, AusgabePosition, Einheit, KostenVorlage, KostenVorlagePosition
from app.models_auth import DokumentFreigabe
from app.models_extensions import BankZuordnung, Dokument
from app.services.audit import protokollieren
from app.services.q5.regeln import cent, verteilen

if TYPE_CHECKING:
    from app.api.ausgabengruppen import AusgabengruppeIn, VorlagengruppeIn


def gruppe(db: Session, gruppe_id: int, *, vorlage: bool = False, sperren: bool = False) -> AusgabeGruppe:
    if sperren:
        sqlite_schreibsperre(db)
    g = db.get(AusgabeGruppe, gruppe_id, with_for_update=sperren)
    if g is None or g.ist_vorlage != vorlage:
        raise HTTPException(404, "Gruppe nicht gefunden.")
    return g


def einheiten(db: Session, ids: list[int]) -> dict[int, Einheit]:
    if len(set(ids)) != len(ids):
        raise HTTPException(422, "Bitte jede Einheit nur einmal wählen.")
    treffer = {e.id: e for e in db.scalars(select(Einheit).where(Einheit.id.in_(ids)))}
    if set(treffer) != set(ids):
        raise HTTPException(422, "Mindestens eine Einheit wurde nicht gefunden.")
    return treffer


def teilbetraege(gesamtbetrag: Decimal, teile) -> dict[int, Decimal]:
    gesamt = cent(gesamtbetrag)
    if not gesamt:
        raise HTTPException(422, "Der Gesamtbetrag darf nicht null sein.")
    quoten = {}
    for teil in teile:
        if (teil.betrag is None) == (teil.quote is None):
            raise HTTPException(422, "Je Einheit entweder einen festen Betrag oder eine Quote angeben.")
        quote = Fraction(cent(teil.betrag), gesamt) if teil.betrag is not None else Fraction(teil.quote) / 100
        if quote < 0:
            raise HTTPException(422, "Teilbeträge müssen das Vorzeichen des Gesamtbetrags haben.")
        quoten[teil.einheit_id] = quote
    if sum(quoten.values()) != 1:
        raise HTTPException(422, "Feste Beträge und Quoten des Gesamtbetrags müssen den Beleg vollständig aufteilen.")
    return _quoten_verteilen(gesamtbetrag, quoten)


def _quoten_verteilen(gesamtbetrag: Decimal, quoten: dict[int, Fraction]) -> dict[int, Decimal]:
    gerundet = verteilen(cent(gesamtbetrag), {eid: q for eid, q in quoten.items() if q})
    return {eid: Decimal(gerundet.get(eid, 0)).scaleb(-2) for eid in quoten}


def vorschlagsquoten(einheiten: dict[int, Einheit], grundlage: str) -> dict[int, Fraction]:
    gewichte = {}
    for eid, e in einheiten.items():
        if grundlage == "gleich":
            gewichte[eid] = Fraction(1)
        elif grundlage == "flaeche" and e.flaeche and e.flaeche > 0:
            gewichte[eid] = Fraction(str(e.flaeche))
        elif grundlage == "mea" and e.mea_zaehler and e.mea_nenner and e.mea_zaehler > 0 and e.mea_nenner > 0:
            gewichte[eid] = Fraction(e.mea_zaehler) / Fraction(e.mea_nenner)
        else:
            name = e.bezeichnung or e.typ
            feld = "Fläche" if grundlage == "flaeche" else "MEA"
            raise HTTPException(422, f"Einheit {name}: Für die Aufteilung fehlt ein gültiger Wert für {feld}.")
    summe = sum(gewichte.values())
    return {eid: wert / summe for eid, wert in gewichte.items()}


def vorschlag(einheiten: dict[int, Einheit], grundlage: str, gesamtbetrag: Decimal) -> dict[int, Decimal]:
    return _quoten_verteilen(gesamtbetrag, vorschlagsquoten(einheiten, grundlage))


def bankanteile(db: Session, gruppe_id: int) -> dict[int, Decimal]:
    return dict(db.execute(
        select(BankZuordnung.ausgabe_id, func.sum(BankZuordnung.betrag))
        .join(Ausgabe, Ausgabe.id == BankZuordnung.ausgabe_id)
        .where(Ausgabe.gruppe_id == gruppe_id, BankZuordnung.status == "bestaetigt")
        .group_by(BankZuordnung.ausgabe_id)
    ).all())


def _beleg_pruefen(db: Session, dokument_id: int, einheiten: dict) -> None:
    dok = db.get(Dokument, dokument_id, with_for_update=True)
    if dok is None or dok.geloescht_am is not None or (
        (dok.objekt_typ, dok.objekt_id) not in {
            (typ, id_) for e in einheiten.values() for typ, id_ in (("einheit", e.id), ("immobilie", e.immobilie_id))
        }
    ):
        raise HTTPException(422, "Bitte einen Beleg einer beteiligten Einheit oder eines beteiligten Objekts wählen.")
    if db.scalar(select(DokumentFreigabe.id).where(
        DokumentFreigabe.dokument_id == dokument_id, DokumentFreigabe.widerrufen_am.is_(None),
    ).limit(1)) is not None:
        raise HTTPException(409, "Bitte die Eigentümerfreigabe des gemeinsamen Belegs zuerst widerrufen.")


def setzen(
    db: Session, g: AusgabeGruppe, payload: AusgabengruppeIn | VorlagengruppeIn,
    *, quoten: dict[int, Fraction] | None = None,
) -> None:
    """Gemeinsame Erfassung für Gruppen-API und Bankbuchung, ohne Commit."""
    from app.api.ausgaben import _loeschen, _loeschsperren, _positionen, _pruefen

    vorlage = g.ist_vorlage
    bezeichnung = payload.bezeichnung.strip()
    begruendung = (payload.begruendung or "").strip() or None
    if not bezeichnung:
        raise HTTPException(422, "Bitte eine Bezeichnung eingeben.")
    if payload.grundlage == "schaetzung" and not begruendung:
        raise HTTPException(422, "Bitte die Schätzung begründen.")
    if vorlage and payload.letzter_termin and payload.letzter_termin < payload.erster_termin:
        raise HTTPException(422, "Der letzte Termin liegt vor dem ersten.")
    ziele = einheiten(db, [t.einheit_id for t in payload.teile])
    if quoten is None:
        betraege = teilbetraege(payload.gesamtbetrag, payload.teile)
        gespeicherte_quoten = {str(t.einheit_id): str(t.quote) for t in payload.teile if t.quote is not None}
    else:
        betraege = _quoten_verteilen(payload.gesamtbetrag, quoten)
        gespeicherte_quoten = {
            str(eid): str(100 * Decimal(q.numerator) / Decimal(q.denominator)) for eid, q in quoten.items()
        }
    if payload.dokument_id is not None:
        _beleg_pruefen(db, payload.dokument_id, ziele)
    if g.id is None:
        db.add(g)
    g.bezeichnung, g.grundlage, g.begruendung = bezeichnung, payload.grundlage, begruendung
    g.dokument_id, g.gesamtbetrag = payload.dokument_id, payload.gesamtbetrag
    g.quoten = gespeicherte_quoten
    g.aktualisiert_am = zeitbasis.jetzt()
    beziehung = g.vorlagen if vorlage else g.ausgaben
    bestand = {t.einheit_id: t for t in beziehung}
    if not vorlage:
        for a in bestand.values():
            _loeschsperren(db, a)
    for teil in bestand.values():
        if teil.einheit_id not in ziele:
            if vorlage:
                vorlagenteil_loeschen(db, teil)
            else:
                _loeschen(db, teil)
            beziehung.remove(teil)
    felder = payload.model_dump(exclude={"bezeichnung", "gesamtbetrag", "grundlage", "begruendung", "dokument_id", "teile", "bankkonto_id"})
    for t in payload.teile:
        teil = bestand.get(t.einheit_id)
        if teil is None:
            teil = KostenVorlage() if vorlage else Ausgabe()
            teil.einheit_id = t.einheit_id
            teil.immobilie_id = ziele[t.einheit_id].immobilie_id
            beziehung.append(teil)
        elif not vorlage:
            protokollieren(db, teil, "korrigiert", "Ausgabengruppe bearbeitet")
        for feld, wert in felder.items():
            setattr(teil, feld, wert)
        p, = _positionen(db, [t.model_copy(update={"betrag": betraege[t.einheit_id]})], nullbetrag_erlaubt=True)
        if vorlage:
            teil.bezeichnung = bezeichnung
            teil.positionen = [_vorlage_position(p)]
        else:
            teil.dokument_id = payload.dokument_id
            teil.positionen = [p]
            _pruefen(db, teil)


def positionsdaten(p) -> dict:
    return {feld: getattr(p, feld) for feld in ("kategorie", "eigene_kategorie_id", "betrag", "umlagefaehig", "text")}


def _vorlage_position(p: AusgabePosition) -> KostenVorlagePosition:
    return KostenVorlagePosition(**positionsdaten(p))


def vorlagenteil_loeschen(db: Session, v: KostenVorlage) -> None:
    db.query(Ausgabe).filter_by(vorlage_id=v.id).update({"vorlage_id": None})
    db.delete(v)


def termin_erfassen(db: Session, vg: AusgabeGruppe, termin: date, **zeitraum) -> AusgabeGruppe:
    jetzt = zeitbasis.jetzt()
    g = AusgabeGruppe(
        **{feld: getattr(vg, feld) for feld in ("bezeichnung", "gesamtbetrag", "quoten", "grundlage", "begruendung", "dokument_id")},
        ist_vorlage=False, erstellt_am=jetzt, aktualisiert_am=jetzt, vorlage_gruppe_id=vg.id, vorlage_termin=termin,
    )
    for v in vg.vorlagen:
        g.ausgaben.append(Ausgabe(
            datum=termin, lieferant=v.lieferant or vg.bezeichnung, immobilie_id=v.immobilie_id, einheit_id=v.einheit_id,
            dokument_id=vg.dokument_id, vorlage_id=v.id, vorlage_termin=termin,
            positionen=[AusgabePosition(**positionsdaten(p)) for p in v.positionen], **zeitraum,
        ))
    db.add(g)
    return g
