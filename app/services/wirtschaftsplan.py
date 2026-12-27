"""Wirtschaftsplan der WEG je Einheit und Fortschreibung der Hausgeld-Serie.

Der Plan hängt an der Einheit, Beträge werden je Kostenart erfasst und die
Hausgeld-Serie entsteht aus drei Anteilen (umlagefähig, nicht umlagefähig, Rücklage). Die bisherige
monatliche Serie endet mit dem letzten schon erfassten Termin ab dem Gültigkeitsdatum, sonst mit dem
letzten Termin davor. Für alle Termine ab dem Gültigkeitsdatum, die damit noch zum alten Betrag laufen,
wird ein Ausgleich ausgewiesen.

Ein früherer Plan lässt sich auch nachträglich erfassen, wenn schon ein späterer besteht: Seine Serie
endet dann vor dem Beginn des späteren Plans, dessen Serie unverändert bleibt.

Wird ein Plan rückwirkend zum selben Datum neu beschlossen, ersetzt ihn eine neue Fassung. Der ersetzte Plan
bleibt mit seiner Serie und den erfassten Raten erhalten; der Ausgleich der neuen Fassung vergleicht mit ihm.
Ein Ausgleich, der schon zum ersetzten Plan gehört, bleibt davon getrennt bestehen.

Wurde die Hausgeld-Serie eines Plans gelöscht, lässt sie sich aus dem Plan neu anlegen. Die erfassten Raten haben
beim Löschen ihren Termin behalten und werden der neuen Serie darüber wieder zugeordnet.
"""
from __future__ import annotations

import calendar
from collections.abc import Sequence
from datetime import date, timedelta
from decimal import Decimal
from typing import NoReturn

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.geld import auf_cent
from app.models import Ausgabe, Einheit, KostenVorlage, KostenVorlagePosition
from app.models_extensions import BankUmsatz, BankZuordnung, Dokument
from app.models_weg import WegAbrechnung, Wirtschaftsplan, WirtschaftsplanPosition
from app.schemas_weg import WirtschaftsplanIn
from app.services.betriebskosten_berechnung import HAUSGELD, TELEKOMMUNIKATION
from app.services.kategorien import grundkategorie
from app.services.kostentermine import folgetermin, termine

NULL = Decimal("0.00")
UMLAGEFAEHIG, NICHT_UMLAGEFAEHIG, RUECKLAGE = "hausgeld_umlagefaehig", "hausgeld_nicht_umlagefaehig", "weg_ruecklage"
HAUSGELD_SERIE = {UMLAGEFAEHIG, NICHT_UMLAGEFAEHIG, RUECKLAGE}
TEXTE = {UMLAGEFAEHIG: "umlagefähiger Anteil", NICHT_UMLAGEFAEHIG: "nicht umlagefähiger Anteil", RUECKLAGE: "Zuführung zur Erhaltungsrücklage"}


def _fehler(text: str, status: int = 422) -> NoReturn:
    raise HTTPException(status_code=status, detail=text)


def _datum(d: date) -> str:
    return d.strftime("%d.%m.%Y")


def laden(db: Session, plan_id: int) -> Wirtschaftsplan:
    p = db.get(Wirtschaftsplan, plan_id)
    if p is None:
        _fehler("Wirtschaftsplan nicht gefunden.", 404)
    return p


def liste(db: Session, einheit_ids: list[int]) -> list[Wirtschaftsplan]:
    return list(db.scalars(
        select(Wirtschaftsplan).where(Wirtschaftsplan.einheit_id.in_(einheit_ids))
        .options(selectinload(Wirtschaftsplan.positionen))
        .order_by(Wirtschaftsplan.einheit_id, Wirtschaftsplan.gueltig_ab.desc(), Wirtschaftsplan.fassung.desc())
    ))


def monatsanteile(hausgeld_monat: Decimal, ruecklage_jahr: Decimal, umlagefaehig_jahr: Decimal) -> dict[str, Decimal]:
    """Monatliches Hausgeld in drei Anteile; der nicht umlagefähige Anteil nimmt den Rest auf."""
    u = auf_cent(umlagefaehig_jahr / 12)
    r = auf_cent(ruecklage_jahr / 12)
    return {UMLAGEFAEHIG: u, NICHT_UMLAGEFAEHIG: auf_cent(hausgeld_monat - u - r), RUECKLAGE: r}


def _positionen_pruefen(daten: WirtschaftsplanIn) -> list[dict]:
    ergebnis = []
    for nummer, p in enumerate(daten.positionen, start=1):
        wo = f"Position {nummer}"
        kategorie = grundkategorie(p.kategorie)
        if kategorie is None:
            _fehler(f"{wo}: Unbekannte Kostenart.")
        if p.kategorie in HAUSGELD_SERIE:
            _fehler(f"{wo}: Hausgeld und Zuführung zur Rücklage sind keine Kostenpositionen des Plans. "
                    "Die Zuführung steht im Feld für die Rücklage.")
        if p.umlagefaehig and (p.kategorie in TELEKOMMUNIKATION or not kategorie.umlagefaehig or p.kategorie in HAUSGELD):
            _fehler(f"{wo}: Diese Kostenart ist nicht auf Mieter umlegbar.")
        ergebnis.append({**p.model_dump(), "nummer": nummer})
    return ergebnis


def _anteile_pruefen(daten: WirtschaftsplanIn) -> dict[str, Decimal]:
    umlagefaehig = sum((p.jahresbetrag for p in daten.positionen if p.umlagefaehig), NULL)
    anteile = monatsanteile(daten.hausgeld_monat, daten.ruecklage_jahr, umlagefaehig)
    if anteile[NICHT_UMLAGEFAEHIG] < 0:
        _fehler("Das monatliche Hausgeld ist kleiner als umlagefähige Kosten und Rücklage laut Plan je Monat. Bitte die Beträge prüfen.")
    return anteile


def _bezuege_pruefen(db: Session, daten: WirtschaftsplanIn, einheit: Einheit) -> None:
    if daten.beschluss_am is not None and daten.beschluss_am > daten.gueltig_ab + timedelta(days=366):
        _fehler("Der Beschluss liegt mehr als ein Jahr nach dem Gültigkeitsdatum.")
    if daten.dokument_id is not None:
        dok = db.get(Dokument, daten.dokument_id)
        if (dok is None or dok.geloescht_am is not None
                or (dok.objekt_typ, dok.objekt_id) not in {("einheit", einheit.id), ("immobilie", einheit.immobilie_id)}):
            _fehler("Der Beleg muss bei der Einheit oder ihrem Objekt hinterlegt sein.")
    if daten.weg_abrechnung_id is not None:
        ja = db.get(WegAbrechnung, daten.weg_abrechnung_id)
        if ja is None or ja.einheit_id != einheit.id:
            _fehler("Die Jahresabrechnung gehört nicht zu dieser Einheit.")


def _ist_hausgeldserie(v: KostenVorlage) -> bool:
    kategorien = {p.kategorie for p in v.positionen}
    return v.gruppe_id is None and v.turnus != "individuell" and bool(kategorien) and kategorien <= HAUSGELD_SERIE


def _erfasste_termine(db: Session, v: KostenVorlage, ab: date) -> list[date]:
    """Termine der Serie ab einem Datum, zu denen eine Rate erfasst ist."""
    # Raten jenseits eines eingetragenen Serienendes verlängern die Serie nicht (Review #50).
    return [a.vorlage_termin for a in db.scalars(select(Ausgabe).where(Ausgabe.vorlage_id == v.id))
            if a.vorlage_termin is not None and a.vorlage_termin >= ab
            and (v.letzter_termin is None or a.vorlage_termin <= v.letzter_termin)]


def vorgaenger_finden(db: Session, einheit_id: int, gueltig_ab: date, vor: date | None = None) -> KostenVorlage | None:
    """Die Hausgeld-Serie der Einheit, die am Gültigkeitsdatum läuft.

    Mit `vor` (Beginn des späteren Plans) zählen nur Serien, die davor beginnen. Eine erst ab dem
    Gültigkeitsdatum begonnene Serie gilt als bisherige Serie, wenn zu ihr schon Raten erfasst sind.
    """
    serien = [v for v in db.scalars(select(KostenVorlage).where(KostenVorlage.einheit_id == einheit_id)
                                    .options(selectinload(KostenVorlage.positionen)))
              if _ist_hausgeldserie(v) and (vor is None or v.erster_termin < vor)]
    # Review #50: Eine Serie ohne Raten, die erst ab dem Gültigkeitsdatum beginnt, würde sich mit der neuen überschneiden.
    spaeter = sorted((v for v in serien if v.erster_termin >= gueltig_ab and not _erfasste_termine(db, v, gueltig_ab)), key=lambda v: v.erster_termin)
    if spaeter:
        _fehler(f"Die Hausgeld-Serie „{spaeter[0].bezeichnung}“ beginnt erst am {_datum(spaeter[0].erster_termin)}. "
                "Bitte sie zuerst anpassen oder löschen.", 409)
    kandidaten = [v for v in serien if v.letzter_termin is None or v.letzter_termin >= gueltig_ab]
    if len(kandidaten) > 1:
        namen = ", ".join(f"„{v.bezeichnung}“" for v in kandidaten)
        _fehler(f"Für diese Einheit laufen mehrere Hausgeld-Serien ({namen}). Bitte überzählige zuerst beenden.", 409)
    return kandidaten[0] if kandidaten else None


def _serienpositionen(anteile: dict[str, Decimal]) -> list[KostenVorlagePosition]:
    return [KostenVorlagePosition(kategorie=k, betrag=b, umlagefaehig=k == UMLAGEFAEHIG, text=TEXTE[k])
            for k, b in anteile.items() if b != 0]


def _bezeichnung(gueltig_ab: date) -> str:
    return f"Hausgeld laut Wirtschaftsplan ab {_datum(gueltig_ab)}"


def _serie_anlegen(db: Session, einheit: Einheit, gueltig_ab: date, erster: date, lieferant: str | None,
                   konto: int | None, anteile: dict[str, Decimal]) -> KostenVorlage:
    serie = KostenVorlage(
        bezeichnung=_bezeichnung(gueltig_ab), immobilie_id=einheit.immobilie_id,
        einheit_id=einheit.id, lieferant=lieferant, bankkonto_id=konto, turnus="monatlich", erster_termin=erster,
        positionen=_serienpositionen(anteile),
    )
    db.add(serie)
    return serie


def _plan_anteile(plan: Wirtschaftsplan) -> dict[str, Decimal]:
    umlagefaehig = sum((p.jahresbetrag for p in plan.positionen if p.umlagefaehig), NULL)
    return monatsanteile(plan.hausgeld_monat, plan.ruecklage_jahr, umlagefaehig)


def _plan_davor(db: Session, einheit_id: int, gueltig_ab: date, fassung: int = 1) -> Wirtschaftsplan | None:
    """Der Plan, der ohne die angegebene Fassung gelten würde: die Fassung davor, sonst der letzte frühere Plan."""
    return db.scalar(select(Wirtschaftsplan).where(
        Wirtschaftsplan.einheit_id == einheit_id,
        or_(Wirtschaftsplan.gueltig_ab < gueltig_ab, and_(Wirtschaftsplan.gueltig_ab == gueltig_ab, Wirtschaftsplan.fassung < fassung)),
    ).order_by(Wirtschaftsplan.gueltig_ab.desc(), Wirtschaftsplan.fassung.desc()).limit(1))


def _fassungen(db: Session, plan: Wirtschaftsplan) -> list[Wirtschaftsplan]:
    return list(db.scalars(select(Wirtschaftsplan).where(
        Wirtschaftsplan.einheit_id == plan.einheit_id, Wirtschaftsplan.gueltig_ab == plan.gueltig_ab,
    ).order_by(Wirtschaftsplan.fassung)))


def ist_ersetzt(db: Session, plan: Wirtschaftsplan) -> bool:
    return _fassungen(db, plan)[-1].id != plan.id


def _ausgleich_monate(alt: KostenVorlage, letzter: date, ab: date, vor: date | None, ersetzt: Wirtschaftsplan | None = None) -> int:
    """Termine der bisherigen Serie von `ab` bis vor den nächsten Plan.

    Hat der ersetzte Plan selbst Monate einer älteren Serie ausgeglichen, gelten auch diese als zu seinem Betrag gezahlt.
    """
    monate = sum(1 for t in termine(alt, letzter) if t >= ab and (vor is None or t < vor))
    if ersetzt is not None and ersetzt.vorgaenger_vorlage_id != alt.id:
        monate += ersetzt.ausgleich_monate
    return monate


def _ausgleich_anpassen(db: Session, plan: Wirtschaftsplan, alt: KostenVorlage, letzter: date, vor: date | None) -> None:
    """Zahl der Monate neu bestimmen, für den Plan und alle Fassungen mit demselben Datum, die auf `alt` folgen."""
    ersetzt: Wirtschaftsplan | None = None
    for p in _fassungen(db, plan):
        if p.vorgaenger_vorlage_id == alt.id:
            monate = _ausgleich_monate(alt, letzter, p.gueltig_ab, vor, ersetzt)
            if monate != p.ausgleich_monate and p.ausgleich_ausgabe_id is not None:
                _fehler(f"Der Ausgleich zum Wirtschaftsplan ab {_datum(p.gueltig_ab)} ist schon als Ausgabe gebucht und würde sich ändern. "
                        "Bitte diese Ausgabe zuerst löschen.", 409)
            p.ausgleich_monate = monate
        ersetzt = p


def _bisherige_deckt_ab(db: Session, plan: Wirtschaftsplan) -> bool:
    """Reicht die bisherige Serie bis zum nächsten Plan? Dann hat der Plan keine eigene Serie."""
    naechster = db.scalar(select(func.min(Wirtschaftsplan.gueltig_ab)).where(
        Wirtschaftsplan.einheit_id == plan.einheit_id, Wirtschaftsplan.gueltig_ab > plan.gueltig_ab))
    alt = db.get(KostenVorlage, plan.vorgaenger_vorlage_id) if plan.vorgaenger_vorlage_id is not None else None
    if naechster is None or alt is None or plan.vorgaenger_ende_neu is None:
        return False
    ende = folgetermin(alt, plan.vorgaenger_ende_neu)
    return ende is not None and ende >= naechster


def _bisher_merken(plan: Wirtschaftsplan, bisher: dict[str, Decimal]) -> None:
    plan.alt_umlagefaehig, plan.alt_nicht_umlagefaehig, plan.alt_ruecklage = (
        bisher[UMLAGEFAEHIG], bisher[NICHT_UMLAGEFAEHIG], bisher[RUECKLAGE])


def _plan_speichern(db: Session, plan: Wirtschaftsplan, daten: WirtschaftsplanIn, positionen: list[dict]) -> None:
    for feld, wert in daten.model_dump(exclude={"positionen", "lieferant", "bankkonto_id", "ersetzen"}).items():
        setattr(plan, feld, wert)
    plan.positionen = [WirtschaftsplanPosition(**p) for p in positionen]
    db.add(plan)
    db.flush()


def _serie_uebernehmen(db: Session, plan: Wirtschaftsplan, ersetzt: Wirtschaftsplan, serie: KostenVorlage, daten: WirtschaftsplanIn,
                       positionen: list[dict], anteile: dict[str, Decimal]) -> Wirtschaftsplan:
    """Zur Serie des ersetzten Plans ist noch keine Rate erfasst: Die neue Fassung führt sie mit ihren Beträgen weiter."""
    plan.ausgleich_monate = ersetzt.ausgleich_monate
    _bisher_merken(plan, _plan_anteile(ersetzt))
    _plan_speichern(db, plan, daten, positionen)
    ersetzt.kosten_vorlage_id, plan.kosten_vorlage_id = None, serie.id
    serie.positionen = _serienpositionen(anteile)
    db.flush()
    return plan


def anlegen(db: Session, daten: WirtschaftsplanIn) -> Wirtschaftsplan:
    einheit = db.get(Einheit, daten.einheit_id)
    if einheit is None:
        _fehler("Einheit nicht gefunden.")
    _bezuege_pruefen(db, daten, einheit)
    positionen = _positionen_pruefen(daten)
    anteile = _anteile_pruefen(daten)
    ersetzt = db.scalar(select(Wirtschaftsplan).where(
        Wirtschaftsplan.einheit_id == einheit.id, Wirtschaftsplan.gueltig_ab == daten.gueltig_ab,
    ).order_by(Wirtschaftsplan.fassung.desc()).limit(1))
    if ersetzt is not None and not daten.ersetzen:
        _fehler(f"Es gibt schon einen Wirtschaftsplan ab {_datum(daten.gueltig_ab)}. Wurde er rückwirkend neu beschlossen, "
                "bitte angeben, dass der neue Plan ihn ersetzt; sonst den vorhandenen bearbeiten.")
    spaeter = db.scalar(select(Wirtschaftsplan).where(
        Wirtschaftsplan.einheit_id == einheit.id, Wirtschaftsplan.gueltig_ab > daten.gueltig_ab,
    ).order_by(Wirtschaftsplan.gueltig_ab, Wirtschaftsplan.fassung).limit(1))
    vor = spaeter.gueltig_ab if spaeter is not None else None

    plan = Wirtschaftsplan(ausgleich_monate=0, fassung=ersetzt.fassung + 1 if ersetzt is not None else 1)
    serie_ersetzt = db.get(KostenVorlage, ersetzt.kosten_vorlage_id) if ersetzt is not None and ersetzt.kosten_vorlage_id is not None else None
    if ersetzt is not None and serie_ersetzt is not None and not _erfasste_termine(db, serie_ersetzt, daten.gueltig_ab):
        return _serie_uebernehmen(db, plan, ersetzt, serie_ersetzt, daten, positionen, anteile)
    if ersetzt is not None and _bisherige_deckt_ab(db, ersetzt):
        alt = db.get(KostenVorlage, ersetzt.vorgaenger_vorlage_id)
    else:
        alt = serie_ersetzt or vorgaenger_finden(db, einheit.id, daten.gueltig_ab, vor)
    if alt is not None:
        if alt.turnus != "monatlich":
            _fehler(f"Die bisherige Hausgeld-Serie „{alt.bezeichnung}“ ist nicht monatlich. Bitte sie zuerst beenden.")
        erfasst = _erfasste_termine(db, alt, daten.gueltig_ab)
        letzter = max(erfasst) if erfasst else termine(alt, daten.gueltig_ab - timedelta(days=1))[-1]
        plan.ausgleich_monate = _ausgleich_monate(alt, letzter, daten.gueltig_ab, vor, ersetzt)
        davor = _plan_davor(db, einheit.id, daten.gueltig_ab)
        if davor is not None:
            # Die Monate ab dem neuen Plan zählen nicht mehr zum Ausgleich des Plans davor.
            _ausgleich_anpassen(db, davor, alt, letzter, daten.gueltig_ab)
        _bisher_merken(plan, _plan_anteile(ersetzt) if ersetzt is not None else {
            k: sum((p.betrag for p in alt.positionen if p.kategorie == k), NULL) for k in HAUSGELD_SERIE})
        ende_alt = alt.letzter_termin
        if spaeter is not None and spaeter.vorgaenger_vorlage_id == alt.id and spaeter.vorgaenger_ende_neu == ende_alt:
            # Das jetzige Ende stammt vom späteren Plan; wiederherzustellen ist das Ende davor.
            ende_alt = spaeter.vorgaenger_ende_alt
        plan.vorgaenger_vorlage_id, plan.vorgaenger_ende_alt, plan.vorgaenger_ende_neu = alt.id, ende_alt, letzter
        alt.letzter_termin = letzter
        erster, lieferant, konto = folgetermin(alt, letzter), alt.lieferant or daten.lieferant, alt.bankkonto_id
    else:
        erster, lieferant, konto = daten.gueltig_ab, daten.lieferant, daten.bankkonto_id
        if konto is not None:
            from app.services import kostenserien
            kostenserien.konto_pruefen(db, konto, {einheit.id}, einheit.immobilie_id)
        folgeserie = db.get(KostenVorlage, spaeter.kosten_vorlage_id) if spaeter is not None and spaeter.kosten_vorlage_id is not None else None
        if folgeserie is not None:
            lieferant, konto = lieferant or folgeserie.lieferant, konto or folgeserie.bankkonto_id
    if erster is None:
        _fehler("Für die neue Hausgeld-Serie ließ sich kein erster Termin bestimmen.")

    # Sind alle Monate bis zum späteren Plan schon erfasst, bleibt für eine eigene Serie kein Termin.
    serie = _serie_anlegen(db, einheit, daten.gueltig_ab, erster, lieferant, konto, anteile) if vor is None or erster < vor else None
    if serie is not None and vor is not None:
        serie.letzter_termin = termine(serie, vor - timedelta(days=1))[-1]
    _plan_speichern(db, plan, daten, positionen)
    if serie is not None:
        plan.kosten_vorlage_id = serie.id
        if spaeter is not None:
            # Wird der spätere Plan gelöscht, läuft die Serie dieses Plans ohne Ende weiter.
            spaeter.vorgaenger_vorlage_id, spaeter.vorgaenger_ende_alt, spaeter.vorgaenger_ende_neu = serie.id, None, serie.letzter_termin
        db.flush()
    return plan


def aendern(db: Session, plan: Wirtschaftsplan, daten: WirtschaftsplanIn) -> Wirtschaftsplan:
    if (daten.einheit_id, daten.gueltig_ab) != (plan.einheit_id, plan.gueltig_ab):
        _fehler("Einheit und Gültigkeitsdatum lassen sich nicht ändern. Bitte den Plan löschen und neu anlegen.")
    if ist_ersetzt(db, plan):
        _fehler("Der Plan wurde durch einen neueren Beschluss ersetzt und lässt sich nicht mehr ändern.", 409)
    einheit = db.get(Einheit, plan.einheit_id)
    _bezuege_pruefen(db, daten, einheit)
    positionen = _positionen_pruefen(daten)
    anteile = _anteile_pruefen(daten)
    for feld, wert in daten.model_dump(exclude={"positionen", "lieferant", "bankkonto_id", "ersetzen", "einheit_id", "gueltig_ab"}).items():
        setattr(plan, feld, wert)
    plan.positionen.clear()
    db.flush()
    plan.positionen.extend(WirtschaftsplanPosition(**p) for p in positionen)
    serie = db.get(KostenVorlage, plan.kosten_vorlage_id) if plan.kosten_vorlage_id is not None else None
    if serie is not None:
        # Bereits erfasste Raten behalten ihren Betrag; die Serie plant ab jetzt mit den neuen Anteilen.
        serie.positionen = _serienpositionen(anteile)
    db.flush()
    return plan


def loeschen(db: Session, plan: Wirtschaftsplan) -> None:
    spaeter = db.scalar(select(Wirtschaftsplan.id).where(
        Wirtschaftsplan.einheit_id == plan.einheit_id,
        or_(Wirtschaftsplan.gueltig_ab > plan.gueltig_ab,
            and_(Wirtschaftsplan.gueltig_ab == plan.gueltig_ab, Wirtschaftsplan.fassung > plan.fassung)),
    ).limit(1))
    if spaeter is not None:
        _fehler("Bitte zuerst den späteren Wirtschaftsplan löschen.", 409)
    serie = db.get(KostenVorlage, plan.kosten_vorlage_id) if plan.kosten_vorlage_id is not None else None
    if serie is not None:
        if db.scalar(select(Ausgabe.id).where(Ausgabe.vorlage_id == serie.id).limit(1)) is not None:
            _fehler("Zur Hausgeld-Serie dieses Plans sind schon Raten erfasst. Der Plan lässt sich nicht mehr löschen.", 409)
    davor = _plan_davor(db, plan.einheit_id, plan.gueltig_ab, plan.fassung)
    if (serie is not None and plan.vorgaenger_vorlage_id is None and davor is not None
            and davor.gueltig_ab == plan.gueltig_ab and davor.kosten_vorlage_id is None):
        # Die Fassung hatte die Serie des ersetzten Plans übernommen; er bekommt sie mit seinen Beträgen zurück.
        plan.kosten_vorlage_id, davor.kosten_vorlage_id = None, serie.id
        serie.positionen = _serienpositionen(_plan_anteile(davor))
    elif serie is not None:
        db.delete(serie)
    alt = db.get(KostenVorlage, plan.vorgaenger_vorlage_id) if plan.vorgaenger_vorlage_id is not None else None
    # Nur zurücksetzen, wenn das Serienende seit dem Anlegen nicht von Hand geändert wurde (Review #50).
    if alt is not None and alt.letzter_termin is not None and alt.letzter_termin == plan.vorgaenger_ende_neu:
        erster = folgetermin(alt, alt.letzter_termin)
        if davor is not None and davor.kosten_vorlage_id is None and davor.vorgaenger_vorlage_id == alt.id and erster is not None:
            # Der Plan davor hatte keine eigene Serie; ab jetzt gilt er weiter und braucht eine.
            _ausgleich_anpassen(db, davor, alt, alt.letzter_termin, None)
            einheit = db.get(Einheit, plan.einheit_id)
            assert einheit is not None
            serie = _serie_anlegen(db, einheit, davor.gueltig_ab, erster, alt.lieferant, alt.bankkonto_id,
                                   _plan_anteile(davor))
            db.flush()
            davor.kosten_vorlage_id = serie.id
        else:
            alt.letzter_termin = plan.vorgaenger_ende_alt
    db.delete(plan)
    db.flush()


def _naechster_plan(db: Session, plan: Wirtschaftsplan) -> Wirtschaftsplan | None:
    return db.scalar(select(Wirtschaftsplan).where(
        Wirtschaftsplan.einheit_id == plan.einheit_id, Wirtschaftsplan.gueltig_ab > plan.gueltig_ab,
    ).order_by(Wirtschaftsplan.gueltig_ab, Wirtschaftsplan.fassung).limit(1))


def _geloeste_raten(db: Session, einheit_id: int, ab: date, bis: date | None) -> list[Ausgabe]:
    """Hausgeldraten, deren Serie gelöscht wurde: ohne Serie, aber noch mit ihrem Termin."""
    q = select(Ausgabe).where(
        Ausgabe.einheit_id == einheit_id, Ausgabe.vorlage_id.is_(None), Ausgabe.gruppe_id.is_(None), Ausgabe.vorlage_termin >= ab,
    ).options(selectinload(Ausgabe.positionen)).order_by(Ausgabe.vorlage_termin, Ausgabe.id)
    if bis is not None:
        q = q.where(Ausgabe.vorlage_termin <= bis)
    return [a for a in db.scalars(q) if a.positionen and {p.kategorie for p in a.positionen} <= HAUSGELD_SERIE]


def _faelligkeitstag(raten: list[Ausgabe], tage: Sequence[int]) -> int:
    """Erster Tag, zu dem alle Raten passen (am Monatsende gekürzt), sonst der späteste Tag der Raten."""
    termine_raten = [a.vorlage_termin for a in raten if a.vorlage_termin is not None]
    for tag in tage:
        if all(t.day == min(tag, calendar.monthrange(t.year, t.month)[1]) for t in termine_raten):
            return tag
    return max(t.day for t in termine_raten)


def _fehlende_serie(db: Session, plan: Wirtschaftsplan) -> tuple[date, date | None, list[Ausgabe]] | None:
    """Erster und letzter Termin der gelöschten Serie des Plans und die Raten dazu; None, wenn ihm keine Serie fehlt."""
    if plan.kosten_vorlage_id is not None or ist_ersetzt(db, plan):
        return None
    naechster = _naechster_plan(db, plan)
    # Das Ende der Serie davor steht am Plan auch dann noch, wenn sie selbst gelöscht ist. Hat der Plan die Serie
    # einer ersetzten Fassung übernommen, steht es bei dieser.
    anfang = next((p for p in reversed(_fassungen(db, plan)) if p.vorgaenger_ende_neu is not None), None)
    ende_davor = anfang.vorgaenger_ende_neu if anfang is not None else None
    ab = ende_davor + timedelta(days=1) if ende_davor is not None else plan.gueltig_ab
    ende = None
    if naechster is not None:
        ende = naechster.gueltig_ab - timedelta(days=1)
        if naechster.vorgaenger_vorlage_id is None and naechster.vorgaenger_ende_neu is not None and naechster.vorgaenger_ende_neu >= ab:
            # Der spätere Plan folgte auf die gelöschte Serie; ihr Ende kann auch nach seinem Beginn liegen, wenn Raten darüber hinaus erfasst sind.
            ende = naechster.vorgaenger_ende_neu
    raten = _geloeste_raten(db, plan.einheit_id, ab, ende)
    if anfang is not None and ende_davor is not None:
        davor = db.get(KostenVorlage, anfang.vorgaenger_vorlage_id) if anfang.vorgaenger_vorlage_id is not None else None
        tage = [davor.erster_termin.day] if davor is not None else []
        muster = KostenVorlage(turnus="monatlich", erster_termin=date(2000, 1, _faelligkeitstag(raten, [*tage, ende_davor.day])))
        erster = folgetermin(muster, ende_davor)
    else:
        muster = KostenVorlage(turnus="monatlich", erster_termin=date(2000, 1, _faelligkeitstag(raten, [plan.gueltig_ab.day])))
        erster = folgetermin(muster, plan.gueltig_ab.replace(day=1) - timedelta(days=1))
        if erster is not None and erster < plan.gueltig_ab:
            erster = folgetermin(muster, erster)
    if erster is None or (naechster is not None and erster >= naechster.gueltig_ab):
        # Alle Monate bis zum nächsten Plan liefen über die Serie davor; der Plan hatte keine eigene.
        return None
    if ende is None:
        return erster, None, raten
    muster.erster_termin = erster
    return erster, (termine(muster, ende) or [erster])[-1], raten


def _empfaenger_und_konto(db: Session, plan: Wirtschaftsplan, raten: list[Ausgabe]) -> tuple[str | None, int | None]:
    """Empfänger und Konto stehen nicht am Plan: aus den Raten, sonst aus den Serien davor und danach."""
    from app.services import kostenserien

    naechster = _naechster_plan(db, plan)
    ids = [p.vorgaenger_vorlage_id for p in reversed(_fassungen(db, plan))] + [naechster.kosten_vorlage_id if naechster is not None else None]
    nachbarn = [v for i in ids if i is not None and (v := db.get(KostenVorlage, i)) is not None]
    # Ohne Empfänger tragen die Raten die Bezeichnung der Serie.
    namen = [a.lieferant for a in reversed(raten) if a.lieferant != _bezeichnung(plan.gueltig_ab)] + [v.lieferant for v in nachbarn]
    konten = list(db.scalars(
        select(BankUmsatz.bankkonto_id).join(BankZuordnung, BankZuordnung.bankumsatz_id == BankUmsatz.id)
        .where(BankZuordnung.ausgabe_id.in_([a.id for a in raten]), BankZuordnung.status == "bestaetigt")
        .order_by(BankUmsatz.buchungstag.desc(), BankUmsatz.id.desc()))) + [v.bankkonto_id for v in nachbarn]
    einheit = db.get(Einheit, plan.einheit_id)
    assert einheit is not None
    konto = next((k for k in konten if k is not None and kostenserien.konto_passt(db, k, {einheit.id}, einheit.immobilie_id)), None)
    return next((n for n in namen if n), None), konto


def serie_wiederherstellen(db: Session, plan: Wirtschaftsplan) -> Wirtschaftsplan:
    """Gelöschte Hausgeld-Serie mit den Beträgen des Plans neu anlegen und ihre erfassten Raten wieder zuordnen."""
    db.refresh(plan, with_for_update=True)
    fehlend = _fehlende_serie(db, plan)
    if fehlend is None:
        _fehler("Zu diesem Wirtschaftsplan fehlt keine Hausgeld-Serie.", 409)
    erster, letzter, raten = fehlend
    for v in db.scalars(select(KostenVorlage).where(KostenVorlage.einheit_id == plan.einheit_id).options(selectinload(KostenVorlage.positionen))):
        if _ist_hausgeldserie(v) and (letzter is None or v.erster_termin <= letzter) and (v.letzter_termin is None or v.letzter_termin >= erster):
            _fehler(f"Im selben Zeitraum läuft schon die Hausgeld-Serie „{v.bezeichnung}“. "
                    "Bitte sie zuerst unter den wiederkehrenden Kosten beenden oder löschen.", 409)
    einheit = db.get(Einheit, plan.einheit_id)
    assert einheit is not None
    lieferant, konto = _empfaenger_und_konto(db, plan, raten)
    serie = _serie_anlegen(db, einheit, plan.gueltig_ab, erster, lieferant, konto, _plan_anteile(plan))
    serie.letzter_termin = letzter
    db.flush()
    plan.kosten_vorlage_id = serie.id
    if raten:
        frei = set(termine(serie, max(a.vorlage_termin for a in raten if a.vorlage_termin is not None)))
        for a in raten:
            # Je Termin eine Rate; eine zweite zum selben Termin bleibt eine einzelne Ausgabe.
            if a.vorlage_termin in frei:
                frei.remove(a.vorlage_termin)
                a.vorlage_id = serie.id
    naechster = _naechster_plan(db, plan)
    if naechster is not None and naechster.vorgaenger_vorlage_id is None:
        naechster.vorgaenger_vorlage_id, naechster.vorgaenger_ende_neu = serie.id, letzter
    db.flush()
    return plan


def _serie(v: KostenVorlage | None) -> dict | None:
    if v is None:
        return None
    return {"id": v.id, "bezeichnung": v.bezeichnung, "erster_termin": v.erster_termin, "letzter_termin": v.letzter_termin}


def lesen(db: Session, plan: Wirtschaftsplan) -> dict:
    kosten = sum((p.jahresbetrag for p in plan.positionen), NULL)
    umlagefaehig = sum((p.jahresbetrag for p in plan.positionen if p.umlagefaehig), NULL)
    anteile = monatsanteile(plan.hausgeld_monat, plan.ruecklage_jahr, umlagefaehig)
    ausgleich = None
    if plan.ausgleich_monate:
        alt = {UMLAGEFAEHIG: plan.alt_umlagefaehig or NULL, NICHT_UMLAGEFAEHIG: plan.alt_nicht_umlagefaehig or NULL,
               RUECKLAGE: plan.alt_ruecklage or NULL}
        diff = {k: auf_cent((anteile[k] - alt[k]) * plan.ausgleich_monate) for k in HAUSGELD_SERIE}
        if any(diff.values()):
            ausgleich = {"monate": plan.ausgleich_monate, "umlagefaehig": diff[UMLAGEFAEHIG],
                         "nicht_umlagefaehig": diff[NICHT_UMLAGEFAEHIG], "ruecklage": diff[RUECKLAGE], "summe": sum(diff.values(), NULL)}
    hinweise = []
    abweichung = auf_cent(plan.hausgeld_monat * 12 - kosten - plan.ruecklage_jahr)
    if abs(abweichung) >= 1:
        betrag = f"{abs(abweichung):.2f}".replace(".", ",")
        hinweise.append(f"Hausgeld × 12 liegt um {betrag} € {'über' if abweichung > 0 else 'unter'} Kosten und Rücklage laut Plan. "
                        "Der Unterschied steckt im nicht umlagefähigen Anteil.")
    serie = db.get(KostenVorlage, plan.kosten_vorlage_id) if plan.kosten_vorlage_id is not None else None
    felder = ("id", "einheit_id", "gueltig_ab", "fassung", "beschluss_am", "dokument_id", "weg_abrechnung_id", "hausgeld_monat",
              "ruecklage_jahr", "bemerkung", "erstellt_am", "positionen")
    return {
        **{f: getattr(plan, f) for f in felder}, "ersetzt": ist_ersetzt(db, plan), "kosten_jahr": kosten, "umlagefaehig_jahr": umlagefaehig,
        "monat": {"umlagefaehig": anteile[UMLAGEFAEHIG], "nicht_umlagefaehig": anteile[NICHT_UMLAGEFAEHIG], "ruecklage": anteile[RUECKLAGE]},
        "ausgleich": ausgleich, "serie": _serie(serie), "serie_fehlt": _fehlende_serie(db, plan) is not None,
        "ausgleich_ausgabe_id": plan.ausgleich_ausgabe_id,
        "vorgaenger": _serie(db.get(KostenVorlage, plan.vorgaenger_vorlage_id)) if plan.vorgaenger_vorlage_id is not None else None,
        "hinweise": hinweise,
    }


def beleg_in_verwendung(db: Session, dokument_id: int) -> bool:
    return db.scalar(select(Wirtschaftsplan.id).where(Wirtschaftsplan.dokument_id == dokument_id).limit(1)) is not None


def einheit_hat_plaene(db: Session, einheit_id: int) -> bool:
    return db.scalar(select(Wirtschaftsplan.id).where(Wirtschaftsplan.einheit_id == einheit_id).limit(1)) is not None
