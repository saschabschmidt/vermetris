"""WEG-Jahresabrechnung erfassen und prüfen.

Die Regeln für umlagefähige Positionen entsprechen denen der Betriebskostenabrechnung, damit die
Übernahme in die Abrechnung des Mieters ohne Nacharbeit gelingt.
"""
from __future__ import annotations

from decimal import Decimal
from typing import NoReturn

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.geld import auf_cent
from app.models import Ausgabe, Einheit
from app.models_extensions import Dokument
from app.models_weg import WegAbrechnung, WegAbrechnungPosition
from app.schemas_weg import WegAbrechnungIn
from app.services.betriebskosten_berechnung import HAUSGELD, HEIZUNG, TELEKOMMUNIKATION
from app.services.kategorien import grundkategorie

NULL = Decimal("0.00")


def _fehler(text: str) -> NoReturn:
    raise HTTPException(status_code=422, detail=text)


def laden(db: Session, abrechnung_id: int) -> WegAbrechnung:
    a = db.get(WegAbrechnung, abrechnung_id)
    if a is None:
        raise HTTPException(status_code=404, detail="WEG-Jahresabrechnung nicht gefunden.")
    return a


def liste(db: Session, einheit_ids: list[int]) -> list[WegAbrechnung]:
    return list(db.scalars(
        select(WegAbrechnung).where(WegAbrechnung.einheit_id.in_(einheit_ids))
        .options(selectinload(WegAbrechnung.positionen))
        .order_by(WegAbrechnung.einheit_id, WegAbrechnung.von.desc())
    ))


def pruefen(db: Session, daten: WegAbrechnungIn, abrechnung_id: int | None = None) -> list[dict]:
    """Prüft die Eingabe und liefert die Positionen mit berechnetem Anteil."""
    einheit = db.get(Einheit, daten.einheit_id)
    if einheit is None:
        _fehler("Einheit nicht gefunden.")
    if daten.bis < daten.von:
        _fehler("Das Wirtschaftsjahr endet vor seinem Beginn.")
    ueberschneidung = select(WegAbrechnung.id).where(
        WegAbrechnung.einheit_id == daten.einheit_id, WegAbrechnung.von <= daten.bis, WegAbrechnung.bis >= daten.von,
    )
    if abrechnung_id is not None:
        ueberschneidung = ueberschneidung.where(WegAbrechnung.id != abrechnung_id)
    if db.scalar(ueberschneidung.limit(1)) is not None:
        _fehler("Für diese Einheit gibt es schon eine Jahresabrechnung, die sich mit dem Zeitraum überschneidet.")
    if daten.beschluss_am is not None and daten.beschluss_am < daten.von:
        _fehler("Der Beschluss liegt vor dem Beginn des Wirtschaftsjahres.")
    if daten.dokument_id is not None:
        dok = db.get(Dokument, daten.dokument_id)
        if (dok is None or dok.geloescht_am is not None
                or (dok.objekt_typ, dok.objekt_id) not in {("einheit", einheit.id), ("immobilie", einheit.immobilie_id)}):
            _fehler("Der Beleg muss bei der Einheit oder ihrem Objekt hinterlegt sein.")

    stellen: set[str] = set()
    ergebnis = []
    for nummer, p in enumerate(daten.positionen, start=1):
        wo = f"Position {nummer}"
        kategorie = grundkategorie(p.kategorie)
        if kategorie is None:
            _fehler(f"{wo}: Unbekannte Kostenart.")
        if p.kategorie in HAUSGELD or p.kategorie == "weg_ruecklage":
            _fehler(f"{wo}: Hausgeld und Zuführung zur Rücklage sind keine Kostenpositionen der Jahresabrechnung. "
                    "Die Zuführung steht in den Angaben zur Rücklage.")
        if p.umlagefaehig and p.kategorie in TELEKOMMUNIKATION:
            # Review #49: Die Betriebskostenabrechnung verlangt dafür Angaben zur Anlage, die hier fehlen.
            _fehler(f"{wo}: Telekommunikationskosten bitte in der Betriebskostenabrechnung als eigene Zeile mit den Angaben "
                    "zur Anlage umlegen, nicht über die WEG-Jahresabrechnung.")
        if p.umlagefaehig and (not kategorie.umlagefaehig or p.kategorie in HAUSGELD):
            _fehler(f"{wo}: Diese Kostenart ist nicht auf Mieter umlegbar.")
        if p.umlagefaehig and p.aus_ruecklage:
            # Review #51: Aus der Rücklage bezahlte Kosten sind nicht umlagefähig.
            _fehler(f"{wo}: Aus der Rücklage bezahlte Kosten sind nicht auf Mieter umlegbar.")
        if (p.zaehler is None) != (p.nenner is None):
            _fehler(f"{wo}: Bitte Zähler und Nenner zusammen angeben.")
        if p.zaehler is not None and p.zaehler > p.nenner:
            _fehler(f"{wo}: Der Zähler ist größer als der Nenner.")
        # Direkt der Einheit zugeordnet (Review #49): ohne Schlüssel, Anteil gleich Gesamtbetrag
        direkt = p.schluessel is None and p.zaehler is None and p.anteil is not None and p.anteil == p.gesamt
        if p.umlagefaehig and p.kategorie != HEIZUNG and not direkt and (not p.schluessel or p.zaehler is None):
            _fehler(f"{wo}: Umlagefähige Kosten brauchen den Schlüssel mit Zähler und Gesamtnenner aus der Abrechnung. "
                    "Ist die Position direkt der Einheit zugeordnet, Anteil gleich Gesamtbetrag eintragen.")
        # Die Belegstelle verweist in der Betriebskostenabrechnung auf die Zeile der WEG-Abrechnung; ohne Angabe die Positionsnummer.
        belegstelle = p.belegstelle or f"Pos. {nummer}"
        stelle = " ".join(belegstelle.casefold().split())
        if stelle in stellen:
            _fehler(f"{wo}: Die Belegstelle „{belegstelle}“ ist schon vergeben.")
        stellen.add(stelle)
        anteil = p.anteil
        if anteil is None:
            if p.zaehler is None:
                _fehler(f"{wo}: Bitte den Anteil der Einheit oder Zähler und Nenner angeben.")
            anteil = auf_cent(p.gesamt * p.zaehler / p.nenner)
        ergebnis.append({**p.model_dump(exclude={"anteil"}), "belegstelle": belegstelle, "nummer": nummer, "anteil": auf_cent(anteil)})
    return ergebnis


def speichern(db: Session, daten: WegAbrechnungIn, a: WegAbrechnung | None = None) -> WegAbrechnung:
    positionen = pruefen(db, daten, a.id if a is not None else None)
    if a is None:
        a = WegAbrechnung()
        db.add(a)
    for feld, wert in daten.model_dump(exclude={"positionen"}).items():
        setattr(a, feld, wert)
    # Die Entnahme ergibt sich aus den Positionen, die aus der Rücklage bezahlt wurden. So gleicht sie nur Kosten aus,
    # die auch in der Abrechnung stehen, und kann die Abrechnungsspitze nicht ohne Gegenposten mindern.
    aus_ruecklage = [p["anteil"] for p in positionen if p["aus_ruecklage"]]
    a.ruecklage_entnahme_erhaltung = sum(aus_ruecklage, NULL) if aus_ruecklage else None
    a.positionen.clear()
    db.flush()
    a.positionen.extend(WegAbrechnungPosition(**p) for p in positionen)
    db.flush()
    return a


def summen(a: WegAbrechnung) -> dict:
    kosten = sum((p.anteil for p in a.positionen), NULL)
    umlagefaehig = sum((p.anteil for p in a.positionen if p.umlagefaehig), NULL)
    spitze = None
    if a.vorschuesse_soll is not None:
        # Die Zuführung zur Rücklage ist Teil des Hausgelds und wird mit dem Rücklagenanteil der Vorschüsse bezahlt; sie
        # ergibt keine Spitze. Deshalb zählen nur die Vorschüsse ohne Rücklagenanteil. Aus der Rücklage bezahlte Positionen
        # sind schon über die Rücklage finanziert; die Entnahme nimmt sie wieder heraus, sonst würden sie doppelt verlangt.
        spitze = auf_cent(kosten - (a.ruecklage_entnahme_erhaltung or NULL) - a.vorschuesse_soll)
    return {"kosten": kosten, "umlagefaehig": umlagefaehig, "nicht_umlagefaehig": kosten - umlagefaehig, "abrechnungsspitze": spitze}


def lesen(db: Session, a: WegAbrechnung) -> dict:
    from app.services.weg_buchungen import spitze_aufteilen
    from app.services.wirtschaftsplan import NICHT_UMLAGEFAEHIG, RUECKLAGE, UMLAGEFAEHIG

    felder = ("id", "einheit_id", "von", "bis", "beschluss_am", "dokument_id", "vorschuesse_soll", "ruecklage_zufuehrung",
              "ruecklage_entnahme_erhaltung", "ruecklage_anteil_ende", "bemerkung", "erstellt_am", "positionen")
    aufteilung = spitze_aufteilen(db, a)
    gebucht = a.spitze_ausgabe_id if a.spitze_ausgabe_id is not None and db.get(Ausgabe, a.spitze_ausgabe_id) is not None else None
    return {
        **{f: getattr(a, f) for f in felder}, **summen(a),
        "spitze_aufteilung": {"umlagefaehig": aufteilung[0][UMLAGEFAEHIG], "nicht_umlagefaehig": aufteilung[0][NICHT_UMLAGEFAEHIG],
                              "ruecklage": aufteilung[0][RUECKLAGE]} if aufteilung else None,
        "spitze_hinweise": aufteilung[1] if aufteilung else [], "spitze_ausgabe_id": gebucht,
    }


def beleg_in_verwendung(db: Session, dokument_id: int) -> bool:
    return db.scalar(select(WegAbrechnung.id).where(WegAbrechnung.dokument_id == dokument_id).limit(1)) is not None


def einheit_hat_abrechnungen(db: Session, einheit_id: int) -> bool:
    return db.scalar(select(WegAbrechnung.id).where(WegAbrechnung.einheit_id == einheit_id).limit(1)) is not None
