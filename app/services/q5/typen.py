"""Interne Posten vor der Cent-Verteilung; keine Änderung des API-Schemas."""
from typing import TypedDict, NotRequired

class Posten(TypedDict):
    quelle: str
    quelle_id: int
    art: str
    betrag_cent: int
    datum: str
    einheit_id: int | None
    kategorie: NotRequired[str | None]
    offen: NotRequired[bool]
    direkt: NotRequired[int]
    teile: NotRequired[dict[int | None, int]]
    objektweiter_rest: NotRequired[bool]
    jahreswechsel: NotRequired[str | bool | None]
    mehrdeutig: NotRequired[bool]
    originalquelle: NotRequired[str]
    original_id: NotRequired[int]
    jahreskorrektur_id: NotRequired[int]
    korrekturbezug_id: NotRequired[int]
    verteilung_id: NotRequired[int]
    originalbetrag_cent: NotRequired[int]
    restwert_cent: NotRequired[int]
    restereignis_id: NotRequired[int]
