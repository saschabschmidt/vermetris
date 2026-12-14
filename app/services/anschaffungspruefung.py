"""Belegte Renovierungsaufwendungen und 15-%-Grenze je Erwerb und Einheit."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
from unicodedata import normalize

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import zeitbasis
from app.db import sqlite_schreibsperre
from app.models import AusgabePosition, Einheit, Erwerb, Massnahme
from app.models_anschaffungspruefung import Anschaffungspruefung as Pruefung, AnschaffungspruefungPosition as Position
from app.models_extensions import Dokument, EigentumsAnteil
from app.schemas_anschaffungspruefung import (
    AnschaffungsgrundlageIn, AnschaffungspositionIn, AnschaffungspositionRead, AnschaffungspruefungRead, AnschaffungseinheitRead,
)
from app.services import dokumente, steuer
from app.services.audit import protokollieren

NULL = Decimal("0.00")
GRENZE = Decimal("0.15")


def frist_bis(stichtag: date, *, tagesbeginn: bool = True) -> date:
    """Letzter Tag des taggenauen Dreijahreszeitraums ab wirtschaftlichem Erwerb."""
    zieljahr = stichtag.year + 3
    if (stichtag.month, stichtag.day) == (2, 29):
        return date(zieljahr, 2, 28)
    jahrestag = stichtag.replace(year=zieljahr)
    return jahrestag - timedelta(days=1) if tagesbeginn else jahrestag


def _einheit_lesen(e: Einheit) -> AnschaffungseinheitRead:
    return AnschaffungseinheitRead(id=e.id, immobilie_id=e.immobilie_id, bezeichnung=e.bezeichnung or e.typ)


def erwerb_lesen(db: Session, erwerb_id: int, *, sperren: bool = False) -> Erwerb:
    abfrage = select(Erwerb).where(Erwerb.id == erwerb_id)
    if sperren:
        sqlite_schreibsperre(db)
        abfrage = abfrage.with_for_update().execution_options(populate_existing=True)
    erwerb = db.scalar(abfrage)
    if erwerb is None:
        raise HTTPException(404, "Erwerb nicht gefunden.")
    return erwerb


def einheiten(db: Session, erwerb: Erwerb) -> list[AnschaffungseinheitRead]:
    historische = select(EigentumsAnteil.einheit_id).where(EigentumsAnteil.erwerb_id == erwerb.id)
    erfasste = select(Pruefung.einheit_id).where(Pruefung.erwerb_id == erwerb.id)
    abfrage = select(Einheit).where(or_(
        Einheit.erwerb_id == erwerb.id, Einheit.id.in_(historische), Einheit.id.in_(erfasste),
    )).order_by(Einheit.immobilie_id, Einheit.id)
    return [_einheit_lesen(e) for e in db.scalars(abfrage)]


def kontext(db: Session, erwerb_id: int, einheit_id: int, *, schreiben: bool = False):
    erwerb = erwerb_lesen(db, erwerb_id, sperren=schreiben)
    einheit = db.get(Einheit, einheit_id)
    if einheit is None or not any(e.id == einheit_id for e in einheiten(db, erwerb)):
        raise HTTPException(404, "Einheit gehört nicht zu diesem Erwerb.")
    abfrage = select(Pruefung).filter_by(erwerb_id=erwerb.id, einheit_id=einheit.id)
    pruefung = db.scalar(abfrage)
    if pruefung is None and schreiben:
        pruefung = Pruefung(erwerb_id=erwerb.id, einheit_id=einheit.id)
        db.add(pruefung)
        db.flush()
    return erwerb, einheit, pruefung


def _beleg_pruefen(db: Session, erwerb_id: int, einheit: Einheit, beleg_id: int | None) -> None:
    if beleg_id is None:
        return
    dok = db.scalar(select(Dokument).where(Dokument.id == beleg_id).with_for_update().execution_options(populate_existing=True))
    if dok is None or dok.geloescht_am is not None:
        raise HTTPException(422, "Der ausgewählte Nachweis ist nicht vorhanden.")
    ziele = {("erwerb", erwerb_id), ("einheit", einheit.id), ("immobilie", einheit.immobilie_id)}
    if dok.objekt_typ == "massnahme":
        massnahme = db.get(Massnahme, dok.objekt_id)
        if massnahme and massnahme.immobilie_id == einheit.immobilie_id and massnahme.einheit_id in (None, einheit.id):
            ziele.add(("massnahme", massnahme.id))
    if (dok.objekt_typ, dok.objekt_id) not in ziele:
        raise HTTPException(422, "Der Nachweis braucht einen Bezug zum Erwerb, zur Einheit oder zu ihrem Objekt.")
    if not dokumente.pruefsumme_pruefen(dok)["unveraendert"]:
        raise HTTPException(422, "Der Nachweis stimmt nicht mit der gespeicherten Prüfsumme überein.")


def kaufvertraege(erwerb_ids: set[int], objekt_ids: set[int]):
    """Kaufverträge am Erwerb oder an seinen Objekten, ohne Dokumente im Papierkorb."""
    return select(Dokument).where(
        Dokument.kategorie == "kaufvertrag", Dokument.geloescht_am.is_(None),
        or_(
            (Dokument.objekt_typ == "erwerb") & Dokument.objekt_id.in_(erwerb_ids),
            (Dokument.objekt_typ == "immobilie") & Dokument.objekt_id.in_(objekt_ids),
        ),
    )


def grundlage_speichern(db: Session, erwerb: Erwerb, einheit: Einheit, pruefung: Pruefung, payload: AnschaffungsgrundlageIn):
    if payload.stichtag and payload.stichtag > zeitbasis.heute():
        raise HTTPException(422, "Bitte den tatsächlichen, bereits eingetretenen Erwerbsstichtag erfassen.")
    _beleg_pruefen(db, erwerb.id, einheit, payload.beleg_id)
    daten = payload.model_dump()
    protokollieren(db, pruefung, "grundlage_erfasst", "Grundlage der 15-%-Prüfung erfasst oder berichtigt.", nachher=daten)
    for feld, wert in daten.items():
        setattr(pruefung, feld, wert)


def _belegstelle(wert: str | None) -> str | None:
    if wert is None:
        return None
    normalisiert = " ".join(normalize("NFKC", wert).casefold().split())
    return sha256(normalisiert.encode()).hexdigest()


def _position_pruefen(db: Session, erwerb: Erwerb, einheit: Einheit, daten: dict) -> None:
    _beleg_pruefen(db, erwerb.id, einheit, daten["beleg_id"])
    von, bis = daten["leistung_von"], daten["leistung_bis"]
    if von and bis and von > bis:
        raise HTTPException(422, "Der Leistungsbeginn darf nicht nach dem Leistungsende liegen.")
    if daten["verausgabt_am"] and daten["verausgabt_am"] > zeitbasis.heute():
        raise HTTPException(422, "Bitte das tatsächliche Zahlungs- oder Verausgabungsdatum erfassen.")
    if daten["quelle"] == "direkt" and daten["mittelherkunft"] is not None:
        raise HTTPException(422, "Die WEG-Mittelherkunft ist für WEG-Maßnahmen vorgesehen.")
    netto, erstattung = daten["nettoanteil"], daten["erstattung_netto"]
    teil, teilerstattung = daten["teilleistung_netto"], daten["teilerstattung_netto"]
    if ((netto is not None and (erstattung or NULL) > netto)
            or (teil is not None and (netto is None or teil > netto))
            or (teilerstattung is not None and (teil is None or erstattung is None or teilerstattung > min(teil, erstattung)))):
        raise HTTPException(422, "Erstattungen und Teilbeträge müssen zu den belegten Nettoanteilen passen.")

    if daten["ausgabe_position_id"] is not None:
        p = db.get(AusgabePosition, daten["ausgabe_position_id"])
        if (p is None or p.ausgabe.immobilie_id != einheit.immobilie_id
                or p.ausgabe.einheit_id not in (None, einheit.id) or p.ausgabe.erwerb_id not in (None, erwerb.id)):
            raise HTTPException(422, "Die Ausgabeposition gehört nicht zum Prüfbereich.")
        if daten["einstufung"] == "einbeziehen" and p.kategorie in {"weg_ruecklage", "hausgeld_umlagefaehig", "hausgeld_nicht_umlagefaehig"}:
            raise HTTPException(422, "Bitte die ausgeführte Maßnahme belegen. Hausgeld und Rücklagenzuführung dienen als Zahlungsnachweis.")


def position_speichern(db: Session, erwerb: Erwerb, einheit: Einheit, pruefung: Pruefung,
                       payload: AnschaffungspositionIn, bisher: Position | None = None):
    daten = payload.model_dump()
    _position_pruefen(db, erwerb, einheit, daten)
    daten["belegstellen_schluessel"] = _belegstelle(payload.belegstelle)
    for andere in pruefung.positionen:
        if andere is bisher:
            continue
        if ((payload.ausgabe_position_id is not None and andere.ausgabe_position_id == payload.ausgabe_position_id)
                or (payload.beleg_id is not None and andere.beleg_id == payload.beleg_id
                    and daten["belegstellen_schluessel"] is not None
                    and andere.belegstellen_schluessel == daten["belegstellen_schluessel"])):
            raise HTTPException(409, "Diese Ausgabeposition oder Belegstelle ist für die Einheit bereits erfasst.")
    if bisher is None:
        position = Position(pruefung_id=pruefung.id, **daten)
        db.add(position)
        db.flush()
        protokollieren(db, position, "angelegt", "Position der 15-%-Prüfung erfasst.")
    else:
        protokollieren(db, bisher, "geaendert", "Position der 15-%-Prüfung berichtigt.", nachher=daten)
        for feld, wert in daten.items():
            setattr(bisher, feld, wert)


def position_lesen(pruefung: Pruefung, position_id: int) -> Position:
    position = next((p for p in pruefung.positionen if p.id == position_id), None)
    if position is None:
        raise HTTPException(404, "Prüfposition nicht gefunden.")
    return position


def beleg_in_verwendung(db: Session, ident: int) -> bool:
    return any(db.scalar(select(t.id).where(t.beleg_id == ident).limit(1)) is not None for t in (Pruefung, Position))


def _position_bewerten(p: Position, beginn: date | None, ende: date | None, offene_grenztage: set[date]):
    """Liefert Status, berücksichtigten Nettoanteil, Erstattung und offene Nachweise."""
    von, bis = p.leistung_von, p.leistung_bis
    if p.einstufung not in ("offen", "einbeziehen"):
        return ("ausgeschlossen", None, NULL, []) if p.begruendung else (
            "offen", None, NULL, ["Begründung für die steuerliche Einstufung fehlt."],
        )
    if von is not None and bis is not None:
        if any(von <= tag <= bis for tag in offene_grenztage):
            return "offen", None, NULL, ["Bitte den Übergangszeitpunkt für die Leistung am Grenztag bestätigen."]
        if beginn is not None and ende is not None and (bis < beginn or von > ende):
            return "ausserhalb", None, NULL, []
    hinweise = []
    if p.einstufung == "offen" or not p.begruendung:
        hinweise.append("Steuerliche Einstufung und Begründung ergänzen.")
    if not (p.beleg_id and p.belegstelle):
        hinweise.append("Beleg und Fundstelle ergänzen.")
    if von is None or bis is None:
        hinweise.append("Zeitraum der ausgeführten Arbeiten ergänzen.")
    elif bis > zeitbasis.heute():
        hinweise.append("Bitte den bereits ausgeführten Leistungszeitraum bestätigen.")
    if p.nettoanteil is None or p.erstattung_netto is None:
        hinweise.append("Nettoanteil und Erstattungen bestätigen, auch bei 0 € Erstattung.")
    if ende is None:
        hinweise.append("Erwerbsstichtag mit Nachweis bestätigen.")
    if hinweise:
        return "offen", None, NULL, hinweise

    netto, erstattung = p.nettoanteil, p.erstattung_netto
    if von < beginn or bis > ende:
        if (p.teilleistung_netto is None or not p.abgrenzung
                or (p.erstattung_netto and p.teilerstattung_netto is None)):
            return "offen", None, NULL, ["Belegten Teilbetrag im Dreijahreszeitraum und dessen Erstattungen abgrenzen."]
        netto, erstattung = p.teilleistung_netto, p.teilerstattung_netto or NULL
    if p.quelle == "weg" and (not p.mittelherkunft or not p.verausgabt_am):
        hinweise.append("WEG-Mittelherkunft oder tatsächliche Verausgabung für die Steueraufbereitung ergänzen.")
    if p.quelle == "direkt" and not p.verausgabt_am:
        hinweise.append("Zahlungsdatum für die Zuordnung zu einem Steuerjahr ergänzen, sobald es vorliegt.")
    return "einbezogen", netto - erstattung, erstattung, hinweise


def lesen(db: Session, erwerb: Erwerb, einheit: Einheit, pruefung: Pruefung | None) -> AnschaffungspruefungRead:
    grundlage = AnschaffungsgrundlageIn.model_validate(pruefung, from_attributes=True) if pruefung else AnschaffungsgrundlageIn()
    alle_einheiten = einheiten(db, erwerb)
    basis_vorschlag = None
    basis_hinweise = []
    if erwerb.art == "kauf" and len(alle_einheiten) == 1 and einheit.erwerb_id == erwerb.id:
        if any(p.traeger == "kaeufer" and p.steuer == "anschaffung" and p.status != "rechnung"
               for p in erwerb.nebenkosten_positionen):
            basis_hinweise.append("Anschaffungsnebenkosten sind teilweise geschätzt. Bitte belegte Beträge verwenden.")
        else:
            wert = steuer.bemessungsgrundlage(erwerb)
            if wert and wert > 0:
                basis_vorschlag = wert
    else:
        basis_hinweise.append("Bitte den Gebäudeanschaffungswert für genau diese steuerliche Einheit belegen.")
    if erwerb.art in ("erbschaft", "schenkung"):
        stichtag_vorschlag = erwerb.vorgaenger_anschaffung_am
        basis_hinweise.append("Bei unentgeltlichem Erwerb die Grundlagen des Rechtsvorgängers prüfen.")
    else:
        stichtag_vorschlag = erwerb.datum if erwerb.art == "kauf" else None
    if erwerb.datum_vorlaeufig:
        basis_hinweise.append(steuer.UEBERGANG_VORLAEUFIG)
    if ((grundlage.gebaeudeanschaffung is not None and basis_vorschlag is not None
         and grundlage.gebaeudeanschaffung != basis_vorschlag)
            or (grundlage.stichtag is not None and stichtag_vorschlag is not None
                and grundlage.stichtag != stichtag_vorschlag)):
        basis_hinweise.append("Die hinterlegte Prüfgrundlage weicht von den Erwerbsdaten ab. Bitte den Beleg prüfen.")
    if grundlage.gebaeudeanschaffung is None or grundlage.stichtag is None:
        basis_hinweise.append("Gebäudeanschaffungskosten und wirtschaftlichen Erwerbsstichtag erfassen.")
    if not (grundlage.beleg_id and grundlage.grundlage):
        basis_hinweise.append("Beleg und Grundlage der Gebäudeanschaffung und des Stichtags ergänzen.")
    belegt = bool(grundlage.beleg_id and grundlage.grundlage)
    stichtag = grundlage.stichtag if belegt else None
    beginn, ende = None, None
    offene_grenztage: set[date] = set()
    if stichtag is not None:
        tagesbeginn = grundlage.beginnart == "tagesbeginn"
        beginn = stichtag if tagesbeginn else stichtag + timedelta(days=1)
        ende = frist_bis(stichtag, tagesbeginn=grundlage.beginnart != "ereignis")
        if grundlage.beginnart is None:
            offene_grenztage.add(stichtag)
            jahrestag = frist_bis(stichtag, tagesbeginn=False)
            if ende != jahrestag:
                offene_grenztage.add(jahrestag)
            basis_hinweise.append("Der Übergangszeitpunkt am Erwerbstag ist offen. Leistungen auf Grenztagen bleiben in Prüfung.")
    grenzbetrag = grundlage.gebaeudeanschaffung * GRENZE if belegt and grundlage.gebaeudeanschaffung is not None else None
    positionen = []
    summe, erstattungen = NULL, NULL
    jahre = set()
    for p in pruefung.positionen if pruefung else ():
        status, betrag, erstattung, hinweise = _position_bewerten(p, beginn, ende, offene_grenztage)
        if betrag is not None:
            summe += betrag
            erstattungen += erstattung
            if p.verausgabt_am and p.verausgabt_am.year < zeitbasis.heute().year:
                jahre.add(p.verausgabt_am.year)
        daten = {feld: getattr(p, feld) for feld in AnschaffungspositionIn.model_fields}
        positionen.append(AnschaffungspositionRead(
            **daten, id=p.id, status=status, pruefbetrag=betrag, hinweise=hinweise,
        ))
    rueckwirkung = grenzbetrag is not None and stichtag is not None and summe <= grenzbetrag < summe + erstattungen
    if grenzbetrag is None or ende is None:
        status = "grundlage_offen"
    elif summe > grenzbetrag:
        status = "ueberschritten"
    elif any(p.status == "offen" for p in positionen):
        status = "offene_positionen"
    else:
        status = "erreicht" if summe == grenzbetrag else "unter_grenze"
    return AnschaffungspruefungRead(
        erwerb_id=erwerb.id, einheit=_einheit_lesen(einheit), grundlage=grundlage, basis_vorschlag=basis_vorschlag,
        stichtag_vorschlag=stichtag_vorschlag, frist_von=beginn, frist_bis=ende, grenzbetrag=grenzbetrag, summe=summe,
        verbleibend=grenzbetrag - summe if grenzbetrag is not None and ende else None, status=status,
        basis_hinweise=basis_hinweise, positionen=positionen, rueckwirkung_pruefen=rueckwirkung,
        moeglich_betroffene_vorjahre=sorted(jahre) if status == "ueberschritten" or rueckwirkung else [],
    )
