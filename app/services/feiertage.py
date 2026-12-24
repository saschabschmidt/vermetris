"""Gesetzliche Feiertage und Fälligkeit der Miete.

Fällig ist die Miete nach § 556b Abs. 1 BGB spätestens am dritten Werktag des
Monats. Der Samstag zählt dabei nicht als Werktag (BGH, VIII ZR 129/09), ebenso
Sonntage und die gesetzlichen Feiertage des Bundeslands. Feiertage, die nur in
einzelnen Gemeinden gelten (z. B. Mariä Himmelfahrt in Teilen Bayerns,
Fronleichnam in Teilen Sachsens und Thüringens), sind nicht berücksichtigt.
"""
from __future__ import annotations

from datetime import date, timedelta
from functools import lru_cache
from typing import Optional

BUNDESLAENDER = {
    "BW": "Baden-Württemberg", "BY": "Bayern", "BE": "Berlin", "BB": "Brandenburg",
    "HB": "Bremen", "HH": "Hamburg", "HE": "Hessen", "MV": "Mecklenburg-Vorpommern",
    "NI": "Niedersachsen", "NW": "Nordrhein-Westfalen", "RP": "Rheinland-Pfalz",
    "SL": "Saarland", "SN": "Sachsen", "ST": "Sachsen-Anhalt", "SH": "Schleswig-Holstein",
    "TH": "Thüringen",
}


def ostersonntag(jahr: int) -> date:
    """Gaußsche Osterformel (gregorianisch, Algorithmus nach Meeus/Jones/Butcher)."""
    a = jahr % 19
    b, c = divmod(jahr, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    monat, tag = divmod(h + l - 7 * m + 114, 31)
    return date(jahr, monat, tag + 1)


@lru_cache(maxsize=256)
def feiertage(jahr: int, land: Optional[str] = None) -> frozenset[date]:
    """Gesetzliche Feiertage; ohne Bundesland nur die bundesweiten."""
    ostern = ostersonntag(jahr)
    tage = {
        date(jahr, 1, 1),  # Neujahr
        ostern - timedelta(days=2),  # Karfreitag
        ostern + timedelta(days=1),  # Ostermontag
        date(jahr, 5, 1),  # Tag der Arbeit
        ostern + timedelta(days=39),  # Christi Himmelfahrt
        ostern + timedelta(days=50),  # Pfingstmontag
        date(jahr, 10, 3),  # Tag der Deutschen Einheit
        date(jahr, 12, 25),
        date(jahr, 12, 26),
    }
    if land in {"BW", "BY", "ST"}:
        tage.add(date(jahr, 1, 6))  # Heilige Drei Könige
    if (land == "BE" and jahr >= 2019) or (land == "MV" and jahr >= 2023):
        tage.add(date(jahr, 3, 8))  # Internationaler Frauentag
    if land in {"BW", "BY", "HE", "NW", "RP", "SL"}:
        tage.add(ostern + timedelta(days=60))  # Fronleichnam
    if land == "SL":
        tage.add(date(jahr, 8, 15))  # Mariä Himmelfahrt
    if land == "TH" and jahr >= 2019:
        tage.add(date(jahr, 9, 20))  # Weltkindertag
    if land in {"BB", "MV", "SN", "ST", "TH"} or (land in {"HB", "HH", "NI", "SH"} and jahr >= 2018):
        tage.add(date(jahr, 10, 31))  # Reformationstag
    if land in {"BW", "BY", "NW", "RP", "SL"}:
        tage.add(date(jahr, 11, 1))  # Allerheiligen
    if land == "SN":
        # Buß- und Bettag: Mittwoch vor dem 23. November
        d = date(jahr, 11, 22)
        while d.weekday() != 2:
            d -= timedelta(days=1)
        tage.add(d)
    return frozenset(tage)


def ist_werktag(tag: date, land: Optional[str] = None) -> bool:
    """Montag bis Freitag, kein Feiertag (Samstag zählt bei der Mietzahlung nicht)."""
    return tag.weekday() < 5 and tag not in feiertage(tag.year, land)


def naechster_werktag(tag: date, land: Optional[str] = None) -> date:
    """Der Tag selbst oder, wenn er auf Samstag, Sonntag oder einen Feiertag fällt, der nächste Werktag (§ 193 BGB)."""
    while not ist_werktag(tag, land):
        tag += timedelta(days=1)
    return tag


def nter_werktag(jahr: int, monat: int, n: int = 3, land: Optional[str] = None) -> date:
    tag = date(jahr, monat, 1)
    gezaehlt = 0
    while True:
        if ist_werktag(tag, land):
            gezaehlt += 1
            if gezaehlt == n:
                return tag
        tag += timedelta(days=1)
