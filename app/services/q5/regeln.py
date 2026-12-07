"""Rechenregeln, Geldbeträge und Rechtsformen."""
from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction

from app.geld import auf_cent


RECHTSFORMEN = {
    "alleineigentum": "Alleineigentum (natürliche Person)",
    "bruchteil": "Bruchteilsgemeinschaft",
    "ehegatten_bruchteil": "Ehegatten/Lebenspartner im Bruchteil",
    "erbengemeinschaft": "Erbengemeinschaft",
    "vv_gbr": "Vermögensverwaltende GbR",
    "vv_egbr": "Vermögensverwaltende eGbR",
    "vv_ohg": "Vermögensverwaltende OHG",
    "vv_kg": "Vermögensverwaltende KG",
    "gewerbliche_personengesellschaft": "Gewerbliche/gewerblich geprägte Personengesellschaft",
    "gmbh": "GmbH", "ug": "UG", "ag": "AG", "genossenschaft": "Genossenschaft",
    "stiftung": "Stiftung", "guetergemeinschaft": "Gütergemeinschaft",
    "fortgesetzte_guetergemeinschaft": "Fortgesetzte Gütergemeinschaft",
    "treuhand": "Treuhand", "wirtschaftliches_eigentum": "Wirtschaftliches Eigentum",
    "erbbaurecht": "Erbbaurecht", "altgemeinschaft": "Ungeteilte Altgemeinschaft",
    "auslaendisch": "Ausländische Rechtsform", "mehrstufig": "Mehrstöckige Beteiligung",
    "zebragesellschaft": "Gemischte Beteiligung mit Körperschaft", "verein": "Verein",
    "oeffentliche_koerperschaft": "Öffentliche Körperschaft", "weg": "Gemeinschaft der Wohnungseigentümer",
    "unbekannt": "Unbekannt", "sonstige": "Sonstige Rechtsform",
}
UNTERSTUETZT = frozenset(("alleineigentum", "bruchteil", "ehegatten_bruchteil", "erbengemeinschaft", "vv_gbr", "vv_egbr", "vv_ohg", "vv_kg"))
HINWEIS = "Keine Steuerberatung; Ergebnisse vor Abgabe steuerlich prüfen lassen."
SPERRE = "Für diese Rechtsform oder steuerliche Konstellation wird keine steuerliche Auswertung angeboten."


def ueberschneidet(ab: date, bis: date | None, von: date, ende: date | None) -> bool:
    return ab <= (ende or date.max) and von <= (bis or date.max)


def deckt(ab: date, bis: date | None, von: date, ende: date) -> bool:
    return ab <= von and (bis is None or bis >= ende)


def verteilen(cent: int, quoten: dict[int, Fraction]) -> dict[int | None, int]:
    """Größter Bruchrest, stabile ID, Unbestimmt zuletzt; Vorzeichen spiegeln.

    None bezeichnet die fehlende Quote. Keine Normalisierung der bekannten Anteile.
    """
    if any(k is None or f <= 0 for k, f in quoten.items()):
        raise ValueError("Quoten müssen positiv sein.")
    rest = 1 - sum(quoten.values(), Fraction(0))
    if rest < 0:
        raise ValueError("Quoten dürfen zusammen nicht mehr als 100 % ergeben.")
    alle: dict[int | None, Fraction] = dict(quoten)
    if rest:
        alle[None] = rest
    exakt = {k: abs(cent) * f for k, f in alle.items()}
    teile = {k: f.numerator // f.denominator for k, f in exakt.items()}
    reihenfolge = sorted(alle, key=lambda k: (-(exakt[k] - teile[k]), k is None, k or 0))
    for k in reihenfolge[:abs(cent) - sum(teile.values())]:
        teile[k] += 1
    return {k: (-v if cent < 0 else v) for k, v in teile.items()}


def afa_satz_vorschlag(baujahr: int | None, wohngebaeude: bool) -> Decimal | None:
    """Nur Vorschlag nach § 7 Abs. 4 EStG, nie Speicherung ohne Bestätigung."""
    if baujahr is None or baujahr < 1:
        return None
    if baujahr < 1925:
        return Decimal("2.5")
    if baujahr > 2022 and wohngebaeude:
        return Decimal("3")
    return Decimal("2")


DIREKT = {"alleineigentum", "bruchteil", "ehegatten_bruchteil", "erbengemeinschaft"}


GESELLSCHAFTEN = {"vv_gbr", "vv_egbr", "vv_ohg", "vv_kg"}


def cent(betrag) -> int:
    """Cent-Konvertierung über die zentrale Geld-Rundung (bisher q5.cent)."""
    return int(auf_cent(betrag) * 100)


def euro(c: int | None) -> str | None:
    return None if c is None else f"{Decimal(c) / 100:.2f}"


def cent_quelle(wert):
    """Quell-Cent: bisherige Rundungsreihenfolge und Fehlerverhalten erhalten."""
    return int((Decimal(str(wert)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def anteil_cent(betrag, faktor):
    # Rundung nach dem größten Rest auch für anteilige Vorschlagsbeträge; niemals Float.
    return verteilen(betrag, {1: faktor})[1] if 0 < faktor <= 1 else 0
