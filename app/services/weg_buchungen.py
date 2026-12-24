"""Abrechnungsspitze der WEG-Jahresabrechnung und Ausgleich zum Wirtschaftsplan als Ausgabe.

Die Nachzahlung oder Erstattung an die WEG entsteht als Ausgabe mit den drei Hausgeld-
anteilen. Der umlagefähige Anteil ist der umlagefähige Kostenanteil der Einheit abzüglich der umlagefähigen
Vorschüsse laut Wirtschaftsplan im Wirtschaftsjahr, die Rücklage die Zuführung abzüglich der Rücklagen-
vorschüsse; der Rest ist nicht umlagefähig. Fehlt für einen Monat ein Plan, wird alles nicht umlagefähig
gebucht und ein Hinweis gezeigt. Die Entnahme für Erhaltung mindert den nicht umlagefähigen Rest: Aus der
Rücklage bezahlte Erhaltungskosten sind nicht umlagefähig, umlagefähige Positionen gelten als laufende
Kosten aus dem Hausgeld (Review #51).
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.geld import auf_cent
from app.models import Ausgabe, AusgabePosition, Einheit, KostenVorlage
from app.models_weg import WegAbrechnung, Wirtschaftsplan
from app.services import weg_abrechnung
from app.services.darlehensplan import plus_monate
from app.services.mietkonto import fmt_euro
from app.services.wirtschaftsplan import NICHT_UMLAGEFAEHIG, RUECKLAGE, TEXTE, UMLAGEFAEHIG, monatsanteile

NULL = Decimal("0.00")
OHNE_PLAN = ("Für das Wirtschaftsjahr ist nicht für jeden Monat ein Wirtschaftsplan erfasst. Die Abrechnungsspitze "
             "wird deshalb vollständig als nicht umlagefähiges Hausgeld gebucht; bitte bei Bedarf aufteilen.")


def _datum(d: date) -> str:
    return d.strftime("%d.%m.%Y")


def _monatsersten(von: date, bis: date) -> list[date]:
    ergebnis, m = [], date(von.year, von.month, 1)
    while m <= bis:
        ergebnis.append(m)
        m = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
    return ergebnis


def vorschuesse_laut_plan(db: Session, einheit_id: int, von: date, bis: date) -> dict[str, Decimal] | None:
    """Summe der Monatsanteile laut Wirtschaftsplan im Zeitraum; None, wenn ein Monat ohne Plan ist.

    Bei einem rückwirkend neu beschlossenen Plan zählt dessen Fassung: Raten zum alten Betrag und Ausgleich ergeben zusammen sein Soll.
    """
    plaene = sorted(db.scalars(select(Wirtschaftsplan).where(Wirtschaftsplan.einheit_id == einheit_id)), key=lambda p: (p.gueltig_ab, p.fassung))
    summe = {UMLAGEFAEHIG: NULL, NICHT_UMLAGEFAEHIG: NULL, RUECKLAGE: NULL}
    for monat in _monatsersten(von, bis):
        gueltig = [p for p in plaene if p.gueltig_ab <= monat]
        if not gueltig:
            return None
        p = gueltig[-1]
        anteile = monatsanteile(p.hausgeld_monat, p.ruecklage_jahr, sum((x.jahresbetrag for x in p.positionen if x.umlagefaehig), NULL))
        for k in summe:
            summe[k] += anteile[k]
    return summe


def spitze_aufteilen(db: Session, a: WegAbrechnung) -> tuple[dict[str, Decimal], list[str]] | None:
    """Aufteilung der Abrechnungsspitze auf die Hausgeldanteile; None ohne eingetragene Vorschüsse."""
    s = weg_abrechnung.summen(a)
    if s["abrechnungsspitze"] is None:
        return None
    vor = vorschuesse_laut_plan(db, a.einheit_id, a.von, a.bis)
    if vor is None:
        return {UMLAGEFAEHIG: NULL, NICHT_UMLAGEFAEHIG: s["abrechnungsspitze"], RUECKLAGE: NULL}, [OHNE_PLAN]
    u = auf_cent(s["umlagefaehig"] - vor[UMLAGEFAEHIG])
    r = auf_cent((a.ruecklage_zufuehrung or NULL) - vor[RUECKLAGE])
    return {UMLAGEFAEHIG: u, NICHT_UMLAGEFAEHIG: auf_cent(s["abrechnungsspitze"] - u - r), RUECKLAGE: r}, _plausibel(a, vor)


def _plausibel(a: WegAbrechnung, vor: dict[str, Decimal]) -> list[str]:
    """Hinweise, wenn Vorschüsse oder Zuführung nicht zu den Wirtschaftsplänen passen.

    Die Vorschüsse sind das ganze Hausgeld laut Plan einschließlich Rücklagenanteil; ihm steht die Zuführung gegenüber.
    Fehlt eins von beiden, ist die Spitze um den Rücklagenanteil falsch.
    """
    hinweise = []
    plan = auf_cent(sum(vor.values(), NULL))
    if a.vorschuesse_soll is not None and a.vorschuesse_soll != plan:
        if vor[RUECKLAGE] and a.vorschuesse_soll == plan - vor[RUECKLAGE]:
            hinweise.append(f"Die Hausgeld-Vorschüsse ({fmt_euro(a.vorschuesse_soll)}) entsprechen den Wirtschaftsplänen ohne den "
                            f"Rücklagenanteil. Bitte das ganze Hausgeld einschließlich Rücklage eintragen ({fmt_euro(plan)}).")
        else:
            hinweise.append(f"Die Hausgeld-Vorschüsse ({fmt_euro(a.vorschuesse_soll)}) weichen von den Wirtschaftsplänen für das "
                            f"Wirtschaftsjahr ab ({fmt_euro(plan)}). Bitte prüfen.")
    if vor[RUECKLAGE] and not a.ruecklage_zufuehrung:
        hinweise.append(f"Die Zuführung zur Rücklage fehlt. Laut Wirtschaftsplänen beträgt sie {fmt_euro(vor[RUECKLAGE])}; "
                        "ohne sie ist die Abrechnungsspitze um diesen Betrag zu niedrig.")
    return hinweise


def _lieferant(db: Session, einheit_id: int, vorlage_id: int | None = None) -> str | None:
    if vorlage_id is not None and (v := db.get(KostenVorlage, vorlage_id)) is not None and v.lieferant:
        return v.lieferant
    serien = db.scalars(select(KostenVorlage).where(KostenVorlage.einheit_id == einheit_id).order_by(KostenVorlage.erster_termin.desc()))
    return next((v.lieferant for v in serien if v.lieferant and v.positionen
                 and {p.kategorie for p in v.positionen} <= {UMLAGEFAEHIG, NICHT_UMLAGEFAEHIG, RUECKLAGE}), None)


def _ausgabe(db: Session, einheit: Einheit, datum: date, anteile: dict[str, Decimal], **felder) -> Ausgabe:
    positionen = [AusgabePosition(kategorie=k, betrag=b, umlagefaehig=k == UMLAGEFAEHIG, text=TEXTE[k])
                  for k, b in anteile.items() if b != 0]
    if not positionen:
        raise HTTPException(status_code=422, detail="Es gibt keinen Betrag zu buchen.")
    a = Ausgabe(immobilie_id=einheit.immobilie_id, einheit_id=einheit.id, datum=datum, positionen=positionen, **felder)
    db.add(a)
    db.flush()
    return a


def _schon_gebucht(db: Session, ausgabe_id: int | None) -> bool:
    return ausgabe_id is not None and db.get(Ausgabe, ausgabe_id) is not None


def spitze_buchen(db: Session, ja: WegAbrechnung, datum: date) -> Ausgabe:
    if _schon_gebucht(db, ja.spitze_ausgabe_id):
        raise HTTPException(status_code=409, detail="Die Abrechnungsspitze ist schon als Ausgabe gebucht.")
    aufteilung = spitze_aufteilen(db, ja)
    if aufteilung is None:
        raise HTTPException(status_code=422, detail="Für die Abrechnungsspitze bitte die Hausgeld-Vorschüsse laut Plan eintragen.")
    einheit = db.get(Einheit, ja.einheit_id)
    spitze = weg_abrechnung.summen(ja)["abrechnungsspitze"]
    if spitze == 0:
        # Review #51: Bei ausgeglichener Abrechnung gibt es nichts zu zahlen, auch wenn sich die Anteile verschieben.
        raise HTTPException(status_code=422, detail="Die Abrechnung ist ausgeglichen; es gibt keine Abrechnungsspitze zu buchen.")
    art = "Nachzahlung" if spitze > 0 else "Erstattung"
    a = _ausgabe(db, einheit, datum, aufteilung[0], lieferant=_lieferant(db, einheit.id), dokument_id=ja.dokument_id,
                 leistung_von=ja.von, leistung_bis=ja.bis,
                 beschreibung=f"{art} laut WEG-Jahresabrechnung {_datum(ja.von)} bis {_datum(ja.bis)}")
    ja.spitze_ausgabe_id = a.id
    db.flush()
    return a


def ausgleich_buchen(db: Session, plan: Wirtschaftsplan, datum: date) -> Ausgabe:
    from app.services import wirtschaftsplan

    if _schon_gebucht(db, plan.ausgleich_ausgabe_id):
        raise HTTPException(status_code=409, detail="Der Ausgleich ist schon als Ausgabe gebucht.")
    ausgleich = wirtschaftsplan.lesen(db, plan)["ausgleich"]
    if ausgleich is None:
        raise HTTPException(status_code=422, detail="Zu diesem Plan gibt es keinen Ausgleich.")
    einheit = db.get(Einheit, plan.einheit_id)
    monate = ausgleich["monate"]
    # Der Leistungszeitraum hält den Ausgleich von den laufenden Raten getrennt: Ohne ihn gälte er im Monat
    # des Belegdatums als mögliche Dublette der Hausgeldrate.
    bis = plus_monate(plan.gueltig_ab, monate) - timedelta(days=1)
    a = _ausgabe(db, einheit, datum, {UMLAGEFAEHIG: ausgleich["umlagefaehig"], NICHT_UMLAGEFAEHIG: ausgleich["nicht_umlagefaehig"],
                                      RUECKLAGE: ausgleich["ruecklage"]},
                 lieferant=_lieferant(db, einheit.id, plan.kosten_vorlage_id), dokument_id=plan.dokument_id,
                 leistung_von=plan.gueltig_ab, leistung_bis=bis,
                 beschreibung=f"{'Nachzahlung' if ausgleich['summe'] > 0 else 'Erstattung' if ausgleich['summe'] < 0 else 'Ausgleich'} laut Wirtschaftsplan ab {_datum(plan.gueltig_ab)} für {monate} {'Monat' if monate == 1 else 'Monate'}")
    plan.ausgleich_ausgabe_id = a.id
    db.flush()
    return a
