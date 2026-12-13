"""Grundkategorien für Ausgaben (Entscheidung B-2).

Feste Liste, angelehnt an die Betriebskostenverordnung (BetrKV § 2) und die
Werbungskosten der Anlage V. Eigene Unterkategorien hängen je an einer
Grundkategorie und erben deren Eigenschaften. Die Gruppen benennen Abschnitte
der steuerlichen Aufstellung, keine Zeilennummern (die ändern sich jährlich).
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Grundkategorie:
    schluessel: str
    name: str
    umlagefaehig: bool  # Voreinstellung; je Position änderbar
    steuergruppe: str
    werbungskosten: bool = True  # False: bei Zahlung nicht abziehbar (z. B. WEG-Rücklage)


GRUPPE_GRUNDSTEUER = "Grundsteuer und öffentliche Abgaben"
GRUPPE_BETRIEB = "Betriebskosten"
GRUPPE_VERSICHERUNG = "Versicherungen"
GRUPPE_ERHALTUNG = "Erhaltungsaufwand"
GRUPPE_VERWALTUNG = "Verwaltung und Hausgeld"
GRUPPE_FINANZIERUNG = "Finanzierungskosten"
GRUPPE_SONSTIGES = "Sonstige Werbungskosten"
# Miete an den Hauptvermieter angemieteter Einheiten. Gehört steuerlich
# zur Untervermietung (Anlage V-Sonstige), nicht in die Anlage V des Eigentümers.
GRUPPE_UNTERVERMIETUNG = "Untervermietung (Anlage V-Sonstige)"
GRUPPE_NICHT = "Nicht als Werbungskosten bei Zahlung"

GRUNDKATEGORIEN: list[Grundkategorie] = [
    Grundkategorie("grundsteuer", "Grundsteuer", True, GRUPPE_GRUNDSTEUER),
    Grundkategorie("muell_strassenreinigung", "Müllabfuhr und Straßenreinigung", True, GRUPPE_GRUNDSTEUER),
    Grundkategorie("wasser_abwasser", "Wasser und Abwasser", True, GRUPPE_BETRIEB),
    Grundkategorie("heizung_warmwasser", "Heizung und Warmwasser", True, GRUPPE_BETRIEB),
    Grundkategorie("aufzug", "Aufzug", True, GRUPPE_BETRIEB),
    Grundkategorie("hausreinigung", "Hausreinigung und Ungezieferbekämpfung", True, GRUPPE_BETRIEB),
    Grundkategorie("gartenpflege", "Gartenpflege", True, GRUPPE_BETRIEB),
    Grundkategorie("allgemeinstrom", "Beleuchtung und Allgemeinstrom", True, GRUPPE_BETRIEB),
    Grundkategorie("schornsteinfeger", "Schornsteinreinigung", True, GRUPPE_BETRIEB),
    Grundkategorie("hauswart", "Hauswart", True, GRUPPE_BETRIEB),
    Grundkategorie("kabel_grundgebuehren", "Kabelgrundgebühren und Altentgelte", False, GRUPPE_BETRIEB),
    Grundkategorie("tk_betriebsstrom", "Betriebsstrom der Telekommunikationsanlage", False, GRUPPE_BETRIEB),
    Grundkategorie("glasfaser_bereitstellung", "Glasfaserbereitstellungsentgelt", False, GRUPPE_BETRIEB),
    Grundkategorie("sonstige_betriebskosten", "Sonstige Betriebskosten", True, GRUPPE_BETRIEB),
    Grundkategorie("versicherung", "Gebäude- und Haftpflichtversicherung", True, GRUPPE_VERSICHERUNG),
    Grundkategorie("instandhaltung", "Instandhaltung und Reparaturen", False, GRUPPE_ERHALTUNG),
    Grundkategorie("verwaltung", "Verwaltung", False, GRUPPE_VERWALTUNG),
    Grundkategorie("hausgeld_umlagefaehig", "Hausgeld – umlagefähiger Anteil", True, GRUPPE_VERWALTUNG),
    Grundkategorie("hausgeld_nicht_umlagefaehig", "Hausgeld – nicht umlagefähiger Anteil", False, GRUPPE_VERWALTUNG),
    Grundkategorie("weg_ruecklage", "Zuführung zur WEG-Erhaltungsrücklage", False, GRUPPE_NICHT, werbungskosten=False),
    Grundkategorie("schuldzinsen", "Schuldzinsen", False, GRUPPE_FINANZIERUNG),
    Grundkategorie("geldbeschaffung", "Geldbeschaffungskosten", False, GRUPPE_FINANZIERUNG),
    Grundkategorie("kontofuehrung", "Kontoführung", False, GRUPPE_SONSTIGES),
    Grundkategorie("rechts_steuerberatung", "Rechts- und Steuerberatung", False, GRUPPE_SONSTIGES),
    Grundkategorie("rechtsverfolgung", "Gerichts- und Vollstreckungskosten", False, GRUPPE_SONSTIGES),
    Grundkategorie("fahrtkosten", "Fahrtkosten", False, GRUPPE_SONSTIGES),
    Grundkategorie("sonstiges", "Sonstiges", False, GRUPPE_SONSTIGES),
    Grundkategorie("hauptmiete", "Miete an Hauptvermieter (Untervermietung)", False, GRUPPE_UNTERVERMIETUNG),
]

NACH_SCHLUESSEL = {k.schluessel: k for k in GRUNDKATEGORIEN}


def grundkategorie(schluessel: str) -> Grundkategorie | None:
    return NACH_SCHLUESSEL.get(schluessel)


# Grobe Ausgabengruppen für Diagramme (Punkt 9, 06.12.2026). Die feinen Kategorien bleiben
# in Tabelle und Auswertungen; hier nur wenige, stabile Gruppen für gestapelte Balken.
AUSGABENGRUPPEN: list[tuple[str, str]] = [
    ("laufend", "Laufende Kosten"),
    ("hausgeld", "Hausgeld und Verwaltung"),
    ("instandhaltung", "Instandhaltung"),
    ("finanzierung", "Finanzierung"),
    ("sonstiges", "Sonstiges"),
]
_GRUPPE_JE_STEUERGRUPPE = {
    GRUPPE_GRUNDSTEUER: "laufend",
    GRUPPE_BETRIEB: "laufend",
    GRUPPE_VERSICHERUNG: "laufend",
    GRUPPE_VERWALTUNG: "hausgeld",
    GRUPPE_NICHT: "hausgeld",  # WEG-Erhaltungsrücklage wird mit dem Hausgeld gezahlt
    GRUPPE_ERHALTUNG: "instandhaltung",
    GRUPPE_FINANZIERUNG: "finanzierung",
    GRUPPE_SONSTIGES: "sonstiges",
    GRUPPE_UNTERVERMIETUNG: "laufend",
}


def ausgabengruppe(schluessel: str) -> str:
    """Grobe Gruppe einer Grundkategorie; unbekannte Kategorien fallen unter „Sonstiges“."""
    k = grundkategorie(schluessel)
    return _GRUPPE_JE_STEUERGRUPPE.get(k.steuergruppe, "sonstiges") if k else "sonstiges"
