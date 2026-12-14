"""Rückzahlung von tatsächlichen Mietguthaben nach Zahlungsdatum."""

from datetime import date
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import zeitbasis
from app.db import sqlite_schreibsperre
from app.models import Mietrueckzahlung, Mietrueckzahlungsanteil, Mietvertrag, Zahlung
from app.models_mahnwesen import Mahnvorgang, jetzt
from app.services import mietkonto
from app.services.audit import protokollieren

NULL = mietkonto.NULL


def _verwendbare_zahlung(z: Zahlung, datum: date) -> bool:
    return z.art == "miete" and z.status == "bezahlt" and z.datum <= datum


def rueckzahlbar(vertrag: Mietvertrag, datum: date) -> Decimal:
    return sum((max(mietkonto.rest_der_zahlung(z), NULL)
                for z in vertrag.zahlungen if _verwendbare_zahlung(z, datum)), NULL)


def erfassen(db: Session, vertrag_id: int, datum: date, betrag: Decimal, grund: str,
             mahnvorgang_id: int | None = None, *, bank_zuordnung_id: int | None = None) -> Mietrueckzahlung:
    if betrag <= 0 or datum > zeitbasis.heute() or not grund.strip():
        raise HTTPException(422, "Bitte einen positiven Betrag, einen Grund und ein tatsächliches Zahlungsdatum angeben.")
    sqlite_schreibsperre(db)
    if mahnvorgang_id is not None:
        from app.services import mahnakte

        vorgang = db.get(Mahnvorgang, mahnvorgang_id, with_for_update=True)
        if vorgang is None or vorgang.mietvertrag_id != vertrag_id:
            raise HTTPException(422, "Der Mahnvorgang gehört nicht zu diesem Mietvertrag.")
        if betrag > mahnakte.aufstellung(db, vorgang, datum).berichtigt.ueberzahlung:
            raise HTTPException(422, "Die Rückzahlung übersteigt die berichtigte Überzahlung im Mahnvorgang.")
    if db.get(Mietvertrag, vertrag_id, with_for_update=True) is None:
        raise HTTPException(404, "Mietvertrag nicht gefunden.")

    zahlungen = db.scalars(select(Zahlung).where(
        Zahlung.mietvertrag_id == vertrag_id, Zahlung.datum <= datum, Zahlung.art == "miete", Zahlung.status == "bezahlt",
    ).order_by(Zahlung.id).with_for_update().execution_options(populate_existing=True)).all()
    anteile = []
    rest = betrag
    for z in sorted(zahlungen, key=lambda z: (z.datum, z.id)):
        if rest <= 0:
            break
        zahlungsrest = min(rest, max(mietkonto.rest_der_zahlung(z), NULL))
        frei = max(mietkonto.verfuegbarer_rest(z), NULL)
        teil = min(zahlungsrest, frei)
        if teil:
            anteile.append(Mietrueckzahlungsanteil(zahlung_id=z.id, betrag=teil))
            rest -= teil
            zahlungsrest -= teil
        # Der reservierte Titelrest ist Guthaben und darf ebenfalls ausgezahlt werden.
        for titel in sorted(z.mahnzahlungen, key=lambda m: (m.vorgang_id != mahnvorgang_id, m.id)):
            teil = min(zahlungsrest, mietkonto.offener_titelrest(titel))
            if teil:
                anteile.append(Mietrueckzahlungsanteil(zahlung_id=z.id, mahnzahlung_id=titel.id, betrag=teil))
                rest -= teil
                zahlungsrest -= teil
            if zahlungsrest <= 0:
                break
    if rest:
        raise HTTPException(422, f"Rückzahlbares Mietguthaben am Zahlungstag: {mietkonto.fmt_euro(betrag - rest)}.")

    rueckzahlung = Mietrueckzahlung(mietvertrag_id=vertrag_id, datum=datum, betrag=betrag, grund=grund.strip(),
                                    mahnvorgang_id=mahnvorgang_id, bank_zuordnung_id=bank_zuordnung_id,
                                    erstellt_am=jetzt(), anteile=anteile)
    db.add(rueckzahlung)
    db.flush()
    protokollieren(db, rueckzahlung, "angelegt", "Mietguthaben zurückgezahlt.")
    for anteil in anteile:
        protokollieren(db, anteil, "angelegt", "Anteil der Mietzahlung für die Rückzahlung verwendet.")
    return rueckzahlung


def stornieren(db: Session, rueckzahlung: Mietrueckzahlung, grund: str, *, bank: bool = False) -> None:
    if rueckzahlung.bank_zuordnung_id is not None and not bank:
        raise HTTPException(409, "Bitte zuerst die Zuordnung im Bankabgleich stornieren.")
    for zahlung in db.scalars(select(Zahlung).where(
        Zahlung.id.in_({a.zahlung_id for a in rueckzahlung.anteile}),
    ).order_by(Zahlung.id).with_for_update()):
        db.expire(zahlung, ["rueckzahlungsanteile"])
    for anteil in rueckzahlung.anteile:
        protokollieren(db, anteil, "storniert", grund)
    protokollieren(db, rueckzahlung, "storniert", grund)
    db.delete(rueckzahlung)


def quellzahlung_schuetzen(zahlung: Zahlung) -> None:
    if zahlung.rueckzahlungsanteile:
        raise HTTPException(409, "Diese Zahlung wurde für eine Mietrückzahlung verwendet. Bitte zuerst die Rückzahlung stornieren.")


def im_zeitraum(db: Session, von: date, bis: date, immobilie_id: int | None = None):
    from app.models import Einheit

    abfrage = select(Mietrueckzahlung).where(Mietrueckzahlung.datum.between(von, bis))
    if immobilie_id is not None:
        abfrage = (abfrage.join(Mietvertrag, Mietvertrag.id == Mietrueckzahlung.mietvertrag_id)
            .join(Einheit, Einheit.id == Mietvertrag.einheit_id).where(Einheit.immobilie_id == immobilie_id))
    return db.scalars(abfrage)
