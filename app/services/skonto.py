"""Skonto mindert die Positionen (Entscheidung 02.12.2026).

Positionen enthalten immer den tatsächlich gezahlten Betrag; `rechnungsbetrag` hält den Betrag
laut Rechnung. Nebenkosten, Steuer und Berichte summieren weiter `AusgabePosition.betrag`.
Die Verteilung der Skonto-Kürzung folgt der Rundung nach dem größten Rest (app/services/q5/regeln.py::verteilen)
(Schlüssel = Positionsindex, Quote = Rechnungsbetrag / Rechnungssumme), sodass die Summe der
Kürzungen exakt dem Skonto entspricht.
"""
from decimal import Decimal
from fractions import Fraction

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.geld import auf_cent
from app.models import Ausgabe
from app.services.q5.regeln import cent, verteilen

NULL = Decimal("0.00")


def positionssumme(a: Ausgabe) -> Decimal:
    return sum((auf_cent(p.betrag) for p in a.positionen), NULL)


def rechnungssumme(a: Ausgabe) -> Decimal:
    return sum((auf_cent(p.rechnungsbetrag if p.rechnungsbetrag is not None else p.betrag) for p in a.positionen), NULL)


def pruefen(db: Session, a: Ausgabe, skonto: Decimal, rechnungsbetraege: list[Decimal]) -> None:
    """Skonto nur bei ausschließlich positiven Positionen, kleiner als die Rechnungssumme,
    nicht bei Teilausgaben einer Ausgabengruppe und nicht bei einer Darlehensbelastung."""
    if any(auf_cent(b) <= 0 for b in rechnungsbetraege):
        raise HTTPException(status_code=422, detail="Skonto ist nur bei ausschließlich positiven Positionen möglich.")
    rechnung = sum((auf_cent(b) for b in rechnungsbetraege), NULL)
    if auf_cent(skonto) >= rechnung:
        raise HTTPException(status_code=422, detail="Das Skonto muss kleiner als die Rechnungssumme sein.")
    if a.gruppe_id is not None:
        raise HTTPException(status_code=422, detail="Skonto ist bei Teilausgaben einer Ausgabengruppe nicht möglich.")
    from app.models_extensions import DarlehensBelastung

    if a.id is not None and db.query(DarlehensBelastung.id).filter(DarlehensBelastung.ausgabe_id == a.id).first():
        raise HTTPException(status_code=422, detail="Skonto ist bei Ausgaben einer Darlehensbelastung nicht möglich.")


def anwenden(a: Ausgabe, skonto: Decimal, rechnungsbetraege: list[Decimal]) -> None:
    """Speichert die Rechnungsbeträge und kürzt die Positionen exakt auf das Skonto."""
    gesamt_c = sum(cent(b) for b in rechnungsbetraege)
    teile = verteilen(cent(skonto), {i: Fraction(cent(b), gesamt_c) for i, b in enumerate(rechnungsbetraege)})
    for i, p in enumerate(a.positionen):
        rechnungsbetrag = auf_cent(rechnungsbetraege[i])
        p.rechnungsbetrag = rechnungsbetrag
        p.betrag = rechnungsbetrag - Decimal(teile[i]).scaleb(-2)
    a.skonto = auf_cent(skonto)


def entfernen(a: Ausgabe) -> None:
    """Entfernt das Skonto: Positionen zurück auf den Rechnungsbetrag, beide Skonto-Felder leer."""
    for p in a.positionen:
        if p.rechnungsbetrag is not None:
            p.betrag = p.rechnungsbetrag
        p.rechnungsbetrag = None
    a.skonto = None
