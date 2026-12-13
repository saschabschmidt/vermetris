"""Eigene Zahlungen für Verfahrenskosten als Ausgaben erfassen."""

from datetime import date

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Ausgabe, AusgabePosition
from app.models_mahnwesen import Mahnposten, Mahnvorgang, Vollstreckungskosten
from app.schemas_mahnwesen import MahnausgabeAnsicht, MahnausgabeEingabe
from app.services.audit import protokollieren

_LIEFERANTEN = {
    "gerichtskosten": "Gerichtskasse",
    "anwaltskosten": "Rechtsanwalt",
    "auslagen": "Gerichtsvollzieher",
}


def lesen(ausgabe: Ausgabe | None) -> MahnausgabeAnsicht | None:
    if ausgabe is None:
        return None
    return MahnausgabeAnsicht(id=ausgabe.id, bezahlt_am=ausgabe.bezahlt_am,
                             betrag=sum(p.betrag for p in ausgabe.positionen))


def erfassen(db: Session, vorgang: Mahnvorgang, posten: Mahnposten | Vollstreckungskosten, eingabe: MahnausgabeEingabe,
             aktenzeichen: str | None, dokument_id: int | None, *, belegdatum: date | None = None,
             stelle: str | None = None) -> None:
    if posten.ausgabe_id is not None:
        raise HTTPException(409, "Für diesen Kostenposten ist bereits eine Ausgabe verknüpft.")
    betrag = posten.betrag if eingabe.betrag is None else eingabe.betrag
    if betrag <= 0:
        raise HTTPException(422, "Der Ausgabenbetrag muss größer als null sein.")
    lieferant = eingabe.lieferant
    if "lieferant" not in eingabe.model_fields_set:
        lieferant = _LIEFERANTEN.get(posten.kostenart) or stelle
    einheit = vorgang.mietvertrag.einheit
    beschreibung = f"{posten.bezeichnung} – Mahnvorgang {vorgang.bezeichnung}"
    if aktenzeichen:
        beschreibung += f", Az. {aktenzeichen}"
    ausgabe = Ausgabe(
        datum=belegdatum or eingabe.bezahlt_am, bezahlt_am=eingabe.bezahlt_am, lieferant=lieferant,
        beschreibung=beschreibung, immobilie_id=einheit.immobilie_id, einheit_id=einheit.id,
        dokument_id=dokument_id,
        positionen=[AusgabePosition(kategorie="rechtsverfolgung", betrag=betrag, umlagefaehig=False)],
    )
    db.add(ausgabe)
    db.flush()
    protokollieren(db, ausgabe, "angelegt", "Eigene Kosten des Mahnvorgangs als Ausgabe erfasst.")
    _verknuepfen(db, posten, ausgabe.id, "Ausgabe mit dem Kostenposten verknüpft.")


def _verknuepfen(db: Session, posten: Mahnposten | Vollstreckungskosten, ausgabe_id: int | None, grund: str) -> None:
    if posten.ausgabe_id != ausgabe_id:
        protokollieren(db, posten, "geaendert", grund, {"ausgabe_id": ausgabe_id})
        posten.ausgabe_id = ausgabe_id


def trennen(db: Session, posten: Mahnposten | Vollstreckungskosten) -> None:
    _verknuepfen(db, posten, None, "Ausgabe vom Kostenposten getrennt.")


def geloeschte_ausgabe_protokollieren(db: Session, ausgabe_id: int) -> None:
    """Die Datenbank entfernt den Verweis beim Löschen der Ausgabe."""
    for modell in (Mahnposten, Vollstreckungskosten):
        for posten in db.scalars(select(modell).filter_by(ausgabe_id=ausgabe_id).with_for_update()):
            protokollieren(db, posten, "geaendert", "Verknüpfte Ausgabe gelöscht.", {"ausgabe_id": None})
