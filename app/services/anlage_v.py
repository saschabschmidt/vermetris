"""Anlage V nach Vordruckzeilen (Entscheidungen Z-1 bis Z-3, 15.12.2026).

Zuordnung der Zeilen der steuerlichen Aufstellung zu Zeile und Kennzahl des amtlichen Vordrucks
„Anlage V – Einkünfte aus Vermietung und Verpachtung“ je Formularjahr.

Quelle: amtliche Vordrucke auf dem Formular-Management-System der Bundesfinanzverwaltung
(formulare-bfinv.de), Formular 034032_24 („2024AnlV101NET“ bis „…104NET“, Stand September 2024) und
034032_25 („2025AnlV101NET“ bis „…104NET“, Stand September 2025). Abgeglichen am 15.12.2026.

Die Vordrucke ändern sich fast jedes Jahr. Ein neues Formularjahr wird hier ergänzt und in
tests/test_anlage_v.py gegen den Vordruck geprüft. Für Jahre ohne Eintrag gibt es keine Zuordnung,
die Aufstellung bleibt unverändert.

Die Zuordnung ist ein Vorschlag. Sie sollte von der Steuerberatung gegengeprüft werden.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

NULL = Decimal("0.00")

PRUEFHINWEIS = ("Die Zuordnung zu Zeilen und Kennzahlen der Anlage V ist ein Vorschlag von Vermetris, abgeglichen mit dem "
                "amtlichen Vordruck. Bitte von der Steuerberatung gegenprüfen lassen.")


@dataclass(frozen=True)
class Feld:
    """Eintragungsstelle im Vordruck.

    zeile: Zeile, in die der Betrag eingetragen wird (bei Werbungskosten „durch direkte Zuordnung ermittelt“).
    kz: Kennzahl, unter der der Betrag ans Finanzamt geht.
    kz_zeile: Zeile, in der die Kennzahl steht, wenn sie nicht in der Eintragungszeile steht (Summenzeile).
    """
    schluessel: str
    zeile: str
    kz: Optional[str]
    text: str
    kz_zeile: Optional[str] = None
    kz_text: Optional[str] = None

    @property
    def kurz(self) -> str:
        return f"{self.zeile} · Kz {self.kz}" if self.kz else self.zeile

    def als_dict(self, pruefen: bool = False) -> dict:
        return {"zeile": self.zeile, "kz": self.kz, "kz_zeile": self.kz_zeile, "text": self.text, "pruefen": pruefen}


# Ab Zeile 13 sind die Vordrucke 2024 und 2025 gleich aufgebaut (nur die Jahreszahlen in den Zeilen 61 bis 72
# verschieben sich). Unterschiede gibt es in den allgemeinen Angaben (Zeilen 7 bis 12).
_GEMEINSAM = [
    Feld("miete_wohnungen", "13", "01", "Mieteinnahmen für Wohnungen (ohne Umlagen / ohne Umsatzsteuer)",
         "15", "Summe der Mieteinnahmen für Wohnungen"),
    Feld("miete_andere_raeume", "16", "02", "Einnahmen für andere Räume (ohne Umlagen / ohne Umsatzsteuer)",
         "18", "Summe der Einnahmen für andere Räume"),
    Feld("miete_angehoerige", "19", "03", "Einnahmen für an Angehörige vermietete Wohnungen"),
    Feld("umlagen", "20", "04", "Umlagen: auf die Zeilen 15 und 18 entfallende laufende Neben- / Betriebskosten"),
    Feld("umlagen_abrechnung", "21", "11", "Umlagen: auf die Zeilen 15 und 18 entfallende und im Jahr erhaltene "
         "Nachzahlungen / geleistete Erstattungen (Erstattungen negativ)"),
    Feld("fruehere_jahre", "25", "06", "Vereinnahmte Mieten für frühere Jahre / verrechnete Mietkautionen / "
         "Mietvorauszahlungen aus Baukostenzuschüssen"),
    Feld("garagen", "26", "07", "Einnahmen aus Vermietung von Garagen, Werbeflächen, Grund und Boden für Kioske usw."),
    Feld("sonstige_einnahmen", "29", "08", "Öffentliche Zuschüsse, Aufwendungszuschüsse, Guthabenzinsen aus "
         "Bausparverträgen und sonstige Einnahmen", "31", "Ergebnis der Zeilen 29 und 30"),
    Feld("summe_einnahmen", "32", None, "Summe der Einnahmen aus den Zeilen 15, 18 bis 28 und 31"),
    Feld("afa_gebaeude", "33", "30", "Absetzung für Abnutzung für Gebäude, durch direkte Zuordnung ermittelt",
         "35", "Abzugsfähige Werbungskosten (AfA Gebäude)"),
    Feld("schuldzinsen", "46", "33", "Schuldzinsen (ohne Tilgungsbeträge), durch direkte Zuordnung ermittelt",
         "48", "Abzugsfähige Werbungskosten (Schuldzinsen)"),
    Feld("geldbeschaffung", "49", "34", "Geldbeschaffungskosten (z. B. Schätz-, Notar-, Grundbuchgebühren), "
         "durch direkte Zuordnung ermittelt", "51", "Abzugsfähige Werbungskosten (Geldbeschaffungskosten)"),
    Feld("erhaltung", "55", "36", "Im Jahr voll abzuziehende Erhaltungsaufwendungen (einschließlich Entnahmen aus "
         "der Erhaltungsrücklage), durch direkte Zuordnung ermittelt"),
    Feld("umgelegte_kosten", "73", "52", "Umgelegte Kosten (z. B. Grundsteuer, Müllabfuhr, Wasser, Heizung, "
         "Hausversicherungen, Hauswart), durch direkte Zuordnung ermittelt", "75",
         "Abzugsfähige Werbungskosten (umgelegte Kosten)"),
    Feld("nicht_umgelegte_kosten", "76", "48", "Nicht umgelegte Kosten (z. B. Verwaltungskosten, Bank- und "
         "Kontoführungsgebühren – ohne Erhaltungsrücklage –), durch direkte Zuordnung ermittelt", "78",
         "Abzugsfähige Werbungskosten (nicht umgelegte Kosten)"),
    Feld("sonstige_kosten", "80", "49", "Sonstige Kosten, durch direkte Zuordnung ermittelt", "82",
         "Abzugsfähige Werbungskosten (sonstige Kosten)"),
    Feld("summe_werbungskosten", "83", None, "Summe der Werbungskosten"),
    Feld("ueberschuss", "85", None, "Überschuss (Einnahmen laut Zeile 32 abzüglich Werbungskosten laut Zeile 83)"),
]

_ALLGEMEIN = {
    2024: [
        Feld("lage", "4–5", None, "Lage des Grundstücks / der Eigentumswohnung"),
        Feld("aktenzeichen", "6", None, "Aktenzeichen laut Grundsteuermessbescheid – bisher Einheitswert-Aktenzeichen –"),
        Feld("angeschafft", "7", None, "Angeschafft am"),
        Feld("wohnflaeche", "10", "54", "Gesamtwohnfläche (in m²)"),
    ],
    2025: [
        Feld("lage", "4–5", None, "Lage des Grundstücks / der Eigentumswohnung"),
        Feld("aktenzeichen", "6", None, "Aktenzeichen laut Grundsteuermessbescheid – bisher Einheitswert-Aktenzeichen –"),
        Feld("kaufvertrag", "7", None, "Notar- / Kaufvertrag vom"),
        Feld("angeschafft", "7", None, "Eigentumsübergang am"),
        Feld("wohnflaeche", "11", "54", "Gesamtwohnfläche (in m²)"),
    ],
}

VORDRUCKE: dict[int, dict[str, Feld]] = {jahr: {f.schluessel: f for f in allgemein + _GEMEINSAM}
                                         for jahr, allgemein in _ALLGEMEIN.items()}
FORMULARJAHRE = tuple(sorted(VORDRUCKE))

# Einnahmearten der Aufstellung → Feld. Zweiter Wert: Zuordnung besonders mit der Steuerberatung prüfen.
EINNAHMEN: dict[str, tuple[Optional[str], bool]] = {
    "miete": ("miete_wohnungen", False),
    "umlagen": ("umlagen", False),
    "betriebskosten_nachzahlung": ("umlagen_abrechnung", False),
    "betriebskosten_erstattung": ("umlagen_abrechnung", False),
    "ohne_zuordnung": ("miete_wohnungen", True),  # als Miete ausgewiesen, nicht nach Miete und Umlagen getrennt
    "titelzinsen": ("sonstige_einnahmen", True),  # Zinsen aus Mietforderungen
    "titelkosten": ("sonstige_einnahmen", True),  # erstattete Verfahrenskosten
    "sonstige": (None, True),  # Sonstige Zahlungen der Mieter: erst zuordnen
    "mietrueckzahlung": (None, True),  # Rückzahlung an Mieter: mit der Steuerberatung klären
}

# Grundkategorien der Ausgaben → Feld. Maßgeblich ist die Voreinstellung „umlagefähig“ der Grundkategorie.
KATEGORIEN: dict[str, tuple[Optional[str], bool]] = {
    "grundsteuer": ("umgelegte_kosten", False),
    "muell_strassenreinigung": ("umgelegte_kosten", False),
    "wasser_abwasser": ("umgelegte_kosten", False),
    "heizung_warmwasser": ("umgelegte_kosten", False),
    "aufzug": ("umgelegte_kosten", False),
    "hausreinigung": ("umgelegte_kosten", False),
    "gartenpflege": ("umgelegte_kosten", False),
    "allgemeinstrom": ("umgelegte_kosten", False),
    "schornsteinfeger": ("umgelegte_kosten", False),
    "hauswart": ("umgelegte_kosten", False),
    "sonstige_betriebskosten": ("umgelegte_kosten", False),
    "versicherung": ("umgelegte_kosten", False),
    "hausgeld_umlagefaehig": ("umgelegte_kosten", False),
    "kabel_grundgebuehren": ("nicht_umgelegte_kosten", False),
    "tk_betriebsstrom": ("nicht_umgelegte_kosten", False),
    "glasfaser_bereitstellung": ("nicht_umgelegte_kosten", False),
    "verwaltung": ("nicht_umgelegte_kosten", False),
    "hausgeld_nicht_umlagefaehig": ("nicht_umgelegte_kosten", False),
    "kontofuehrung": ("nicht_umgelegte_kosten", False),
    "instandhaltung": ("erhaltung", False),
    "schuldzinsen": ("schuldzinsen", False),
    "geldbeschaffung": ("geldbeschaffung", False),
    "erwerb_finanzierung_sofort": ("geldbeschaffung", True),  # Finanzierungs- und sofort abziehbare Erwerbsnebenkosten
    "rechts_steuerberatung": ("sonstige_kosten", False),
    "rechtsverfolgung": ("sonstige_kosten", False),
    "fahrtkosten": ("sonstige_kosten", False),
    "sonstiges": ("sonstige_kosten", False),
}

HINWEIS_GARAGEN = ("Anlage V: Mieten für Garagen und Stellplätze sind in den Mieteinnahmen (Zeile 13, Kz 01) enthalten. "
                   "Werden sie getrennt von einer Wohnung vermietet, gehören sie in der Regel in Zeile 26 (Kz 07). "
                   "Bitte mit der Steuerberatung klären.")
HINWEIS_GEWERBE = ("Anlage V: Mieten für Gewerbeeinheiten sind in den Mieteinnahmen (Zeile 13, Kz 01) enthalten. "
                   "Sie gehören als Einnahmen für andere Räume in Zeile 16 (Kz 02). Bitte aufteilen.")

# Reihenfolge der Abschnitte im PDF „Werte für die Anlage V“ (Reihenfolge des Vordrucks)
_REIHENFOLGE = [f.schluessel for f in _GEMEINSAM]


def vordruck(jahr: int) -> Optional[dict[str, Feld]]:
    return VORDRUCKE.get(jahr)


def _feld(jahr: int, ziel: Optional[tuple[Optional[str], bool]]) -> Optional[dict]:
    felder = VORDRUCKE.get(jahr)
    if felder is None or ziel is None or ziel[0] is None:
        return None
    return felder[ziel[0]].als_dict(ziel[1])


def fuer_einnahme(art: Optional[str], jahr: int) -> Optional[dict]:
    return _feld(jahr, EINNAHMEN.get(art or ""))


def fuer_kategorie(kategorie: Optional[str], jahr: int) -> Optional[dict]:
    """Unbekannte (frühere) Kategorien fallen unter „Sonstige Kosten“, zum Prüfen gekennzeichnet."""
    if kategorie is None:
        return None
    return _feld(jahr, KATEGORIEN.get(kategorie, ("sonstige_kosten", True)))


def vordruck_kurz(v: Optional[dict]) -> str:
    """Kurzform für Tabellen und CSV, z. B. „73 · Kz 52“; „prüfen“, wenn die Zuordnung unsicher ist."""
    if not v:
        return ""
    text = f"{v['zeile']} · Kz {v['kz']}" if v.get("kz") else v["zeile"]
    return text + (" (prüfen)" if v.get("pruefen") else "")


def fuer_afa(jahr: int) -> Optional[dict]:
    return _feld(jahr, ("afa_gebaeude", False))


def anreichern(a: dict) -> dict:
    """Ergänzt Zeile und Kennzahl an Einnahmen, Werbungskosten und AfA der Aufstellung (in place)."""
    jahr = a["jahr"]
    a["formularjahr"] = jahr if jahr in VORDRUCKE else None
    for x in a["einnahmen"]:
        x["vordruck"] = fuer_einnahme(x.get("art"), jahr)
    for g in a["werbungskosten"]:
        for p in g["posten"]:
            p["vordruck"] = fuer_kategorie(p.get("kategorie"), jahr)
    for z in a["afa"]:
        z["vordruck"] = fuer_afa(jahr)
    return a


def werte(a: dict) -> dict:
    """Werte für die Anlage V in der Reihenfolge des Vordrucks.

    Ergebnis: {"zeilen": [...], "ohne_zuordnung": [...], "pruefen": [...]} mit Zeilen
    {"zeile", "kz", "text", "betrag", "enthaelt": [Posten der Aufstellung], "summe": bool}.
    """
    jahr = a["jahr"]
    felder = VORDRUCKE.get(jahr)
    if felder is None:
        raise ValueError(f"Für das Formularjahr {jahr} ist in Vermetris noch keine Zuordnung zur Anlage V hinterlegt "
                         f"(vorhanden: {', '.join(str(j) for j in FORMULARJAHRE)}).")
    betraege: dict[str, Decimal] = defaultdict(lambda: NULL)
    enthaelt: dict[str, list[str]] = defaultdict(list)
    ohne: list[dict] = []
    pruefen: list[str] = []

    def buchen(name: str, betrag, ziel: Optional[dict], bereich: str):
        betrag = Decimal(str(betrag))
        if ziel is None:
            if betrag:
                ohne.append({"bereich": bereich, "zeile": name, "betrag": betrag})
            return
        schluessel = next(k for k, f in felder.items() if f.zeile == ziel["zeile"] and f.kz == ziel["kz"])
        betraege[schluessel] += betrag
        if name not in enthaelt[schluessel]:
            enthaelt[schluessel].append(name)
        if ziel["pruefen"] and name not in pruefen:
            pruefen.append(name)

    for x in a["einnahmen"]:
        buchen(x["zeile"], x["betrag"], fuer_einnahme(x.get("art"), jahr), "Einnahmen")
    for z in a["afa"]:
        buchen(f"AfA {z['bezeichnung']}", z["betrag"], fuer_afa(jahr), "Werbungskosten")
    for g in a["werbungskosten"]:
        for p in g["posten"]:
            buchen(p["zeile"], p["betrag"], fuer_kategorie(p.get("kategorie"), jahr), "Werbungskosten")

    einnahmen = sum((b for k, b in betraege.items() if k in _EINNAHMEFELDER), NULL)
    werbungskosten = sum((b for k, b in betraege.items() if k not in _EINNAHMEFELDER), NULL)
    zeilen: list[dict] = []
    for schluessel in _REIHENFOLGE:
        f = felder[schluessel]
        if schluessel == "summe_einnahmen":
            zeilen.append(_zeile(f, einnahmen, [], summe=True))
        elif schluessel == "summe_werbungskosten":
            zeilen.append(_zeile(f, werbungskosten, [], summe=True))
        elif schluessel == "ueberschuss":
            zeilen.append(_zeile(f, einnahmen - werbungskosten, [], summe=True))
        elif schluessel in betraege:
            zeilen.append(_zeile(f, betraege[schluessel], enthaelt[schluessel]))
    return {"zeilen": zeilen, "ohne_zuordnung": ohne, "pruefen": pruefen,
            "einnahmen": einnahmen, "werbungskosten": werbungskosten}


_EINNAHMEFELDER = {"miete_wohnungen", "miete_andere_raeume", "miete_angehoerige", "umlagen", "umlagen_abrechnung",
                   "fruehere_jahre", "garagen", "sonstige_einnahmen"}


def _zeile(f: Feld, betrag: Decimal, enthaelt: list[str], summe: bool = False) -> dict:
    return {"zeile": f.zeile, "kz": f.kz, "kz_zeile": f.kz_zeile, "kz_text": f.kz_text, "text": f.text,
            "betrag": betrag, "enthaelt": enthaelt, "summe": summe}
