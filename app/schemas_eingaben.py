"""Offene Eingaben je Einheit, gegliedert nach dem nächsten Arbeitsschritt."""
from typing import Literal, Optional

from pydantic import BaseModel

Ziel = Literal["einheit", "objekt", "vertrag", "erwerb", "erwerb_neu", "weg", "finanzierung"]


class OffeneEingabe(BaseModel):
    schluessel: str
    text: str
    ziel: Ziel  # Stelle in der Oberfläche, an der die Angabe ergänzt wird
    ziel_id: Optional[int] = None
    schritt: Optional[int] = None  # Schritt des Erwerbsassistenten


class Arbeitsschritt(BaseModel):
    schluessel: Literal["mietkonto", "weg", "kanzlei"]
    titel: str
    status: Literal["offen", "vollstaendig", "entfaellt"]
    hinweis: Optional[str] = None
    eingaben: list[OffeneEingabe] = []


class EinheitEingaben(BaseModel):
    einheit_id: int
    anzahl: int
    schritte: list[Arbeitsschritt]
