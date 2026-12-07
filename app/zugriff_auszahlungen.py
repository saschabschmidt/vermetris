"""Belegte Zeiträume und bestätigte Stände gemeinsamer Darlehensauszahlungen."""

import json
from collections import Counter
from datetime import date, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Darlehen
from app.models_auth import ObjektAenderung
from app.models_extensions import Auszahlung
from app.schemas import AuszahlungHistorisch
from app.geld import auf_cent
from app.zugriff_finanzierung import eindeutige_zuordnung
from app.zugriff_zeit import eigene_einheitsfenster


def darlehensfenster(db: Session, darlehen: Darlehen, benutzer_id: int) -> list[tuple[date, date]]:
    if db.scalar(select(Darlehen.id).where(Darlehen.id == darlehen.id, eindeutige_zuordnung())) is None:
        return []
    return gemeinsames_einheitsfenster(db, darlehen.einheit_ids, benutzer_id)


def gemeinsames_einheitsfenster(db: Session, einheiten: list[int], benutzer_id: int) -> list[tuple[date, date]]:
    if not einheiten:
        return []
    fenster = eigene_einheitsfenster(db, benutzer_id)
    je_einheit: dict[int, list[tuple[date, date]]] = {einheit: [] for einheit in einheiten}
    for einheit, von, bis in db.execute(select(fenster.c.einheit_id, fenster.c.von, fenster.c.bis)
                                        .where(fenster.c.einheit_id.in_(einheiten))):
        je_einheit[einheit].append((von, bis))
    gemeinsam, *weitere = je_einheit.values()
    for perioden in weitere:
        gemeinsam = [(max(a, c), min(b, d)) for a, b in gemeinsam for c, d in perioden if max(a, c) <= min(b, d)]
    return sorted(gemeinsam)


def tag_im_fenster(tag: date, fenster: list[tuple[date, date]]) -> bool:
    return any(von <= tag <= bis for von, bis in fenster)


def bestaetigte_auszahlungen(db: Session, darlehen: Darlehen, fenster: list[tuple[date, date]]) -> list[AuszahlungHistorisch]:
    staende = []
    for aenderung in db.scalars(select(ObjektAenderung).where(
        ObjektAenderung.darlehen_id == darlehen.id, ObjektAenderung.immobilie_id == darlehen.immobilie_id,
        ObjektAenderung.ziel_typ == "darlehen", ObjektAenderung.status == "wirksam",
        ObjektAenderung.erledigt_am.is_not(None),
    ).order_by(ObjektAenderung.erledigt_am.desc(), ObjektAenderung.id.desc())):
        daten = json.loads(aenderung.vorschlag)
        if "auszahlungen" in daten:
            datum = aenderung.erledigt_am.replace(tzinfo=timezone.utc).astimezone().date()
            basis = json.loads(aenderung.bisher)
            if "einheit_ids" in daten:
                basis["einheit_ids"] = daten["einheit_ids"]
            staende.append((datum, basis, daten["auszahlungen"]))
    ausgabe = []
    for von, bis in fenster:
        stand = next(((basis, zeilen) for datum, basis, zeilen in staende if datum <= bis), None)
        if stand is None:
            continue
        basis, zeilen = stand
        if sorted(basis["einheit_ids"]) != sorted(darlehen.einheit_ids) or basis["erwerb_id"] != darlehen.erwerb_id:
            continue
        for wert in zeilen:
            zeile = AuszahlungHistorisch.model_validate(wert)
            if von <= zeile.datum <= bis:
                ausgabe.append(AuszahlungHistorisch(datum=zeile.datum, betrag=auf_cent(zeile.betrag)))
    return sorted(ausgabe, key=lambda z: z.datum)


def bearbeitbare_auszahlungen(db: Session, darlehen: Darlehen, fenster: list[tuple[date, date]]) -> list[Auszahlung]:
    """IDs bestehender Zeilen nur für aktuell berechtigte Vorschlagsautoren."""
    bestaetigt = Counter((z.datum, z.betrag) for z in bestaetigte_auszahlungen(db, darlehen, fenster))
    ausgabe = []
    for zeile in sorted(darlehen.auszahlungen, key=lambda z: (z.datum, z.id)):
        schluessel = (zeile.datum, zeile.betrag)
        if bestaetigt[schluessel]:
            ausgabe.append(zeile)
            bestaetigt[schluessel] -= 1
    return ausgabe
