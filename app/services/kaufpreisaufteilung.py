"""Arbeitshilfe des BMF zur Kaufpreisaufteilung: Angaben ableiten, Originaldatei ausfüllen, Ergebnis lesen.

Vermetris rechnet die Arbeitshilfe nicht nach. Es trägt die Angaben in die offenen Eingabezellen der
Originaldatei ein, die der Nutzer beim BMF herunterlädt. Ausgefüllt werden nur unveränderte Dateien bekannter
Fassungen: Ihre Zellen sind geprüft, eine andere Datei könnte Werte an falscher Stelle aufnehmen.

Die Arbeitshilfe kennt nur einen Miteigentumsanteil. Liegen Wohnung und Stellplatz auf verschiedenen
Flurstücken mit eigenen Anteilen, wird die Fläche der weiteren Flurstücke auf den Anteil des ersten umgerechnet
(Fläche × Anteil ÷ Anteil am ersten Flurstück). Der Bodenwert bleibt dabei gleich.

Arbeitshilfe: Bundesministerium der Finanzen, CC BY-ND 4.0. Die Lizenz erlaubt, die Datei für sich auszufüllen, aber nicht,
eine bearbeitete Fassung zu veröffentlichen. Vermetris liefert die Datei deshalb nicht mit und speichert sie nicht.
"""
from __future__ import annotations

import hashlib
import html
import io
import json
import re
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from fractions import Fraction
from typing import Any, Optional
from xml.sax.saxutils import escape

from sqlalchemy.orm import Session

from app.geld import auf_cent
from app.models import Einheit, Erwerb
from app.schemas_kaufpreisaufteilung import AufteilungEingaben, Flurstueck
from app.services import mietwert, steuer
from app.services.mietkonto import NULL

URL = ("https://www.bundesfinanzministerium.de/Datenportal/Daten/frei-nutzbare-produkte/Anwendungen/"
       "Kaufpreisaufteilung-Grundstuecke/Kaufpreisaufteilung-Grundstuecke.html")
# Ersatz, falls die Seite keinen Link zur Excel-Datei mehr nennt. Die Adresse kann sich laut BMF mit Aktualisierungen ändern.
DATEI_URL = ("https://www.bundesfinanzministerium.de/Datenportal/Daten/frei-nutzbare-produkte/Anwendungen/"
             "Kaufpreisaufteilung-Grundstuecke/Kaufpreisaufteilung-Grundstuecke-Arbeitshilfe-Berechnung.xlsx?__blob=publicationFile")
ZEITLIMIT = 20
MAX_BYTES = 10 * 1024 * 1024
MAX_ENTPACKT = 60 * 1024 * 1024
BLATT = "xl/worksheets/sheet1.xml"
WE = "Wohnungseigentum [WE]"
MFH = "Mietwohngrundstücke (Mehrfamilienhäuser)"


@dataclass(frozen=True)
class Fassung:
    name: str
    gueltig_bis: date  # Verfalldatum in der Datei
    indizes_bis: int  # letztes Jahr, für das die Datei nicht nur fortgeschriebene Werte enthält


# SHA-256 der unveränderten Originaldatei. Eine neue Fassung wird erst nach Prüfung ihrer Zellen ergänzt.
FASSUNGEN = {
    "51c81960c6b5abaacca6a0cefdd4b27a803842d4b241e904c5e52413f1be4327": Fassung("März 2026", date(2027, 9, 30), 2026),
}

# Auswahlliste „Grundstücksart“ in der Schreibweise der Datei (einschließlich doppelter Leerzeichen).
GRUNDSTUECKSARTEN = (
    "Mietwohngrundstücke (Mehrfamilienhäuser)",
    "Teileigentum: Mietwohngrundstücke (Mehrfamilienhäuser)",
    "Wohnungseigentum [WE]",
    "gemischt genutzte Grundstücke, Wohnhäuser mit Mischnutzung (gewerbl. Anteil < 50%)",
    "Teileigentum: gemischt genutzte Grundstücke (gewerbl. Anteil < 50%) ",
    "gemischt genutzte Grundstücke, Wohnhäuser mit Mischnutzung (gewerbl. Anteil > 50%)",
    "Teileigentum: gemischt genutzte Grundstücke  (gewerbl. Anteil > 50%) ",
    "Geschäftsgrundstücke, Geschäftshäuser",
    "Teileigentum: Geschäftsgrundstücke (Geschäfts.)",
    "Geschäftsgrundstücke, Bürogebäude",
    "Teileigentum: Geschäftsgrundstücke (Bürog.) ",
    "[EFH] freistehend, KG, EG, DG voll ausgebaut",
    "[EFH] freistehend, KG, EG, DG nicht ausgebaut",
    "[EFH] freistehend, KG, EG, Flachdach oder flach geneigtes Dach",
    "[EFH] freistehend, KG, EG, OG, DG voll ausgebaut",
    "[EFH] freistehend, KG, EG, OG, DG nicht ausgebaut",
    "[EFH] freistehend, KG, EG, OG, Flachdach oder flach geneigtes Dach",
    "[EFH] freistehend, EG, nicht unterkellert, DG voll ausgebaut",
    "[EFH] freistehend, EG, nicht unterkellert, DG nicht ausgebaut",
    "[EFH] freistehend, EG, nicht unterkellert, Flachdach oder flach geneigtes Dach",
    "[EFH] freistehend, EG, OG, nicht unterkellert, DG voll ausgebaut",
    "[EFH] freistehend, EG, OG, nicht unterkellert, DG nicht ausgebaut",
    "[EFH] freistehend, EG, OG, nicht unterkellert, Flachdach oder flach geneigtes Dach",
    "[ZFH] freistehend, KG, EG, DG voll ausgebaut",
    "[ZFH] freistehend, KG, EG, DG nicht ausgebaut",
    "[ZFH] freistehend, KG, EG, Flachdach oder flach geneigtes Dach",
    "[ZFH] freistehend, KG, EG, OG, DG voll ausgebaut",
    "[ZFH] freistehend, KG, EG, OG, DG nicht ausgebaut",
    "[ZFH] freistehend, KG, EG, OG, Flachdach oder flach geneigtes Dach",
    "[ZFH] freistehend, EG, nicht unterkellert, DG voll ausgebaut",
    "[ZFH] freistehend, EG, nicht unterkellert, DG nicht ausgebaut",
    "[ZFH] freistehend, EG, nicht unterkellert, Flachdach oder flach geneigtes Dach",
    "[ZFH] freistehend, EG, OG, nicht unterkellert, DG voll ausgebaut",
    "[ZFH] freistehend, EG, OG, nicht unterkellert, DG nicht ausgebaut",
    "[ZFH] freistehend, EG, OG, nicht unterkellert, Flachdach oder flach geneigtes Dach",
    "[EFH/ZFH] Doppel- und Reihenendh., KG, EG, DG voll ausgebaut",
    "[EFH/ZFH]Doppel- und Reihenendh., KG, EG, DG nicht ausgebaut",
    "[EFH/ZFH] Doppel- und Reihenendh., KG, EG, Flachdach oder flach geneigtes Dach",
    "[EFH/ZFH] Doppel- und Reihenendh., KG, EG, OG, DG voll ausgebaut",
    "[EFH/ZFH] Doppel- und Reihenendh., KG, EG, OG, DG nicht ausgebaut",
    "[EFH/ZFH] Doppel- und Reihenendh., KG, EG, OG, Flachdach oder flach geneigtes Dach",
    "[EFH/ZFH] Doppel- und Reihenendh., EG, nicht unterkellert, DG voll ausgebaut",
    "[EFH/ZFH] Doppel- und Reihenendh., EG, nicht unterkellert, DG nicht ausgebaut",
    "[EFH/ZFH] Doppel- und Reihenendh., EG, nicht unterkellert, Flachdach oder flach geneigtes Dach",
    "[EFH/ZFH] Doppel- und Reihenendh., EG, OG, nicht unterkellert, DG voll ausgebaut",
    "[EFH/ZFH] Doppel- und Reihenendh., EG, OG, nicht unterkellert, DG nicht ausgebaut",
    "[EFH/ZFH] Doppel- und Reihenendh., EG, OG, nicht unterkellert, Flachdach oder flach geneigtes Dach",
    "[EFH/ZFH] Reihenmittelh., KG, EG, DG voll ausgebaut",
    "[EFH/ZFH] Reihenmittelh., KG, EG, DG nicht ausgebaut",
    "[EFH/ZFH] Reihenmittelh.,  KG, EG, Flachdach oder flach geneigtes Dach",
    "[EFH/ZFH] Reihenmittelh., KG, EG, OG, DG voll ausgebaut",
    "[EFH/ZFH] Reihenmittelh.,  KG, EG, OG, DG nicht ausgebaut",
    "[EFH/ZFH] Reihenmittelh., KG, EG, OG, Flachdach oder flach geneigtes Dach",
    "[EFH/ZFH] Reihenmittelh., EG, nicht unterkellert, DG voll ausgebaut",
    "[EFH/ZFH] Reihenmittelh., EG, nicht unterkellert, DG nicht ausgebaut",
    "[EFH/ZFH] Reihenmittelh., EG, nicht unterkellert, Flachdach oder flach geneigtes Dach",
    "[EFH/ZFH] Reihenmittelh., EG, OG, nicht unterkellert, DG voll ausgebaut",
    "[EFH/ZFH] Reihenmittelh.,  EG, OG, nicht unterkellert, DG nicht ausgebaut",
    "[EFH/ZFH] Reihenmittelh., EG, OG, nicht unterkellert, Flachdach oder flach geneigtes Dach",
)

ZELLEN = {
    "E5": "Lage des Grundstücks", "E7": "Grundstücksart", "G9": "Datum des Kaufvertrags", "K9": "Kaufpreis mit Nebenkosten",
    "G11": "Baujahr", "K11": "Wohn- oder Nutzfläche (m²)", "G13": "Garagenstellplätze", "K13": "Tiefgaragenstellplätze",
    "G15": "Miteigentumsanteil, Zähler", "K15": "Miteigentumsanteil, Nenner", "G17": "Fläche 1 (m²)", "K17": "Bodenrichtwert 1 (€/m²)",
    "G20": "Fläche 2 (m²)", "K20": "Bodenrichtwert 2 (€/m²)", "G38": "Miete bekannt", "G40": "Miete je Monat", "G42": "Anzahl der Einheiten",
}


class DateiFehler(ValueError):
    """Die hochgeladene Datei lässt sich nicht verwenden; der Text ist für den Nutzer bestimmt."""


class AbrufFehler(RuntimeError):
    """Die Datei ließ sich beim BMF nicht abrufen."""


@dataclass
class Berechnung:
    werte: dict[str, Any]
    rechenweg: list[str]
    hinweise: list[str]
    fehlend: list[str]


def einheitname(e: Einheit) -> str:
    return e.bezeichnung or f"{e.typ} #{e.id}"


def _bruch(wert: float | Decimal) -> Fraction:
    return Fraction(str(wert))


def _zahl(wert: Any, stellen: int | None = None) -> str:
    """Zahl in deutscher Schreibweise; ohne Stellenzahl so genau wie erfasst."""
    if stellen is None:
        text = f"{Decimal(str(wert)):,f}"
        text = text.rstrip("0").rstrip(".") if "." in text else text
    else:
        text = f"{wert:,.{stellen}f}"
    return text.translate(str.maketrans(",.", ".,"))


def anzeige(zelle: str, wert: Any) -> str:
    if isinstance(wert, date):
        return f"{wert:%d.%m.%Y}"
    if isinstance(wert, str) or zelle == "G11":
        return str(wert)
    return _zahl(wert, 2 if zelle in ("K9", "G40") else None) + (" €" if zelle in ("K9", "G40") else "")


def _runden(wert: Fraction) -> int:
    return int(wert + Fraction(1, 2))


# --- Angaben aus den Stammdaten ---
def _ist_wohnung(e: Einheit) -> bool:
    return (e.typ or "").strip().casefold() not in {"stellplatz", "garage", "tiefgarage", "carport"}


def _ist_tiefgarage(e: Einheit) -> bool:
    text = f"{e.typ} {e.bezeichnung or ''}".casefold()
    return "tiefgarage" in text or re.search(r"\btg\b", text) is not None


def _gespeicherte(erwerb: Erwerb) -> dict[str, Any]:
    return json.loads(erwerb.arbeitshilfe) if erwerb.arbeitshilfe else {}


def _mea_summe(einheiten: list[Einheit]) -> tuple[Optional[float], Optional[float]]:
    if any(e.mea_zaehler is None or not e.mea_nenner for e in einheiten):
        return None, None
    nenner = {e.mea_nenner for e in einheiten}
    if len(nenner) == 1:
        return float(sum((e.mea_zaehler or NULL for e in einheiten), NULL)), float(nenner.pop() or 0)
    summe = sum((_bruch(e.mea_zaehler or 0) / _bruch(e.mea_nenner or 1) for e in einheiten), Fraction(0))
    return float(summe.numerator), float(summe.denominator)


def vorschlag(db: Session, erwerb: Erwerb, einheiten: list[Einheit]) -> tuple[AufteilungEingaben, bool, list[str]]:
    """Zuletzt verwendete Angaben zu genau diesen Einheiten, sonst aus Erwerb, Einheiten und Mietverträgen abgeleitet."""
    ids = sorted(e.id for e in einheiten)
    alt = _gespeicherte(erwerb)
    for b in alt.get("berechnungen") or []:
        if sorted(b["einheit_ids"]) == ids:
            return AufteilungEingaben.model_validate(b), True, []

    hinweise: list[str] = []
    wohnungen = [e for e in einheiten if _ist_wohnung(e)]
    nach_objekt: dict[int, list[Einheit]] = {}
    # Das Gebäude mit der (größten) Wohnung steht vorn: Sein Miteigentumsanteil kommt in die Arbeitshilfe.
    for e in sorted(einheiten, key=lambda x: (not _ist_wohnung(x), -(x.flaeche or 0), x.id)):
        nach_objekt.setdefault(e.immobilie_id, []).append(e)
    flurstuecke = []
    for liste in nach_objekt.values():
        objekt = liste[0].immobilie
        zaehler, nenner = _mea_summe(liste)
        name = objekt.name + (f" ({' '.join(objekt.flurstueck.split())})" if objekt.flurstueck else "")
        flurstuecke.append(Flurstueck(bezeichnung=name[:200], mea_zaehler=zaehler, mea_nenner=nenner))
    if flurstuecke:
        erstes = flurstuecke[0]
        erstes.flaeche, erstes.bodenrichtwert = alt.get("grundstuecksflaeche"), alt.get("bodenrichtwert")
        if erstes.mea_zaehler is None and alt.get("miteigentumsanteil_zaehler") and alt.get("miteigentumsanteil_nenner"):
            erstes.mea_zaehler, erstes.mea_nenner = alt["miteigentumsanteil_zaehler"], alt["miteigentumsanteil_nenner"]
    # Fläche und Bodenrichtwert aus einer anderen Berechnung desselben Erwerbs übernehmen.
    bekannt = {f["bezeichnung"]: f for b in alt.get("berechnungen") or [] for f in b.get("flurstuecke", [])}
    for f in flurstuecke:
        if f.flaeche is None and f.bezeichnung in bekannt:
            f.flaeche, f.bodenrichtwert = bekannt[f.bezeichnung].get("flaeche"), bekannt[f.bezeichnung].get("bodenrichtwert")

    gesamt = auf_cent(erwerb.kaufpreis) + auf_cent(erwerb.nebenkosten or 0)
    kaufpreis: Optional[Decimal] = None
    if len(einheiten) == len(erwerb.einheiten):
        kaufpreis = gesamt
    elif steuer.kaufpreisanteile_vollstaendig(erwerb.einheiten):
        summe = sum((auf_cent(e.kaufpreisanteil or 0) for e in erwerb.einheiten), NULL)
        kaufpreis = auf_cent(gesamt * sum((auf_cent(e.kaufpreisanteil or 0) for e in einheiten), NULL) / summe)
        hinweise.append("Kaufpreis und Nebenkosten sind nach den Kaufpreisanteilen auf die gewählten Einheiten verteilt.")
    else:
        hinweise.append("Ohne Kaufpreisanteile an den Einheiten lässt sich der Kaufpreis der gewählten Einheiten nicht ableiten.")

    art = alt.get("gebaeudeart") if alt.get("gebaeudeart") in GRUNDSTUECKSARTEN else None
    if art is None and wohnungen:
        haupt = [e for e in wohnungen if e.immobilie_id == wohnungen[0].immobilie_id]
        art = WE if all(e.mea_zaehler for e in haupt) else MFH if len(haupt) > 2 else None
    offen = [e for e in einheiten if not _ist_wohnung(e) and not _ist_tiefgarage(e) and (e.typ or "").strip().casefold() != "garage"]
    if offen:
        hinweise.append("Offene Stellplätze und Carports zählen in der Arbeitshilfe nicht als Garage: " + ", ".join(einheitname(e) for e in offen) + ".")

    tag = erwerb.vertragsdatum or erwerb.datum
    mieten = [mietwert.jahresmiete_einheit(db, e, tag) for e in einheiten]
    miete: Optional[Decimal] = None
    if mieten and all(m.betrag is not None and not m.geschaetzt for m in mieten) and sum((m.betrag or NULL for m in mieten), NULL) > 0:
        miete = auf_cent(sum((m.betrag or NULL for m in mieten), NULL) / 12)
        hinweise.append(f"Miete laut Mietvertrag am {tag:%d.%m.%Y}. Bitte die ortsübliche Miete eintragen, wenn sie davon abweicht.")
    else:
        hinweise.append(f"Für den {tag:%d.%m.%Y} ist keine Miete erfasst. Ohne Miete rechnet die Arbeitshilfe bei Eigentumswohnungen "
                        "und Mietshäusern mit dem Sachwert.")
    flaechen = [e.flaeche for e in wohnungen]
    return AufteilungEingaben(
        einheit_ids=ids, lage=(wohnungen or einheiten)[0].anschrift[:200], grundstuecksart=art, vertragsdatum=erwerb.vertragsdatum,
        kaufpreis=None if kaufpreis is None else float(kaufpreis), baujahr=erwerb.baujahr,
        wohnflaeche=alt.get("wohnflaeche") or (sum(f or 0 for f in flaechen) if flaechen and all(flaechen) else None),
        garagen=sum(1 for e in einheiten if (e.typ or "").strip().casefold() == "garage" and not _ist_tiefgarage(e)),
        tiefgaragen=sum(1 for e in einheiten if not _ist_wohnung(e) and _ist_tiefgarage(e)),
        flurstuecke=flurstuecke, miete_monat=None if miete is None else float(miete),
        anzahl_einheiten=len(wohnungen) if art == MFH else None,
    ), False, hinweise


def merken(erwerb: Erwerb, eingaben: AufteilungEingaben) -> None:
    """Angaben je Auswahl von Einheiten am Erwerb ablegen."""
    stand = _gespeicherte(erwerb)
    neu = eingaben.model_copy(update={"einheit_ids": sorted(eingaben.einheit_ids)}).model_dump(mode="json")
    stand["berechnungen"] = [b for b in stand.get("berechnungen") or [] if sorted(b["einheit_ids"]) != neu["einheit_ids"]] + [neu]
    erwerb.arbeitshilfe = json.dumps(stand, ensure_ascii=False)


# --- Umrechnung auf die Zellen der Arbeitshilfe ---
def _mea_ganzzahlig(f: Flurstueck) -> tuple[int, int]:
    """Zähler und Nenner als ganze Zahlen, z. B. 4,888/1000 als 4888/1000000; anderes lässt die Datei nicht zu."""
    zaehler, nenner = _bruch(f.mea_zaehler or 0), _bruch(f.mea_nenner or 1)
    while zaehler.denominator != 1 or nenner.denominator != 1:
        zaehler, nenner = zaehler * 10, nenner * 10
    return int(zaehler), int(nenner)


def _mea_text(f: Flurstueck) -> str:
    return f"{_zahl(f.mea_zaehler)}/{_zahl(f.mea_nenner)}"


def _flaechen(eingaben: AufteilungEingaben, eigentum: bool, b: Berechnung) -> None:
    for nr, f in enumerate(eingaben.flurstuecke, start=1):
        name = f"Flurstück {nr}"
        if not f.flaeche:
            b.fehlend.append(f"{name}: Fläche")
        if not f.bodenrichtwert:
            b.fehlend.append(f"{name}: Bodenrichtwert")
        if (f.mea_zaehler is None) != (f.mea_nenner is None) or (eigentum and not f.mea_zaehler):
            b.fehlend.append(f"{name}: Miteigentumsanteil")
    if not eingaben.flurstuecke:
        b.fehlend.append("Flurstück mit Fläche und Bodenrichtwert")
    if any(t.startswith("Flurstück") for t in b.fehlend):
        return
    erstes = eingaben.flurstuecke[0]
    anteile = [_bruch(f.mea_zaehler) / _bruch(f.mea_nenner) if f.mea_zaehler and f.mea_nenner else Fraction(1) for f in eingaben.flurstuecke]
    # Ohne Wohnungs- oder Teileigentum rechnet die Arbeitshilfe mit dem ganzen Grundstück.
    bezug = anteile[0] if eigentum else Fraction(1)
    gleich, anders = Fraction(0), Fraction(0)
    wert_anders = Fraction(0)
    for f, anteil in zip(eingaben.flurstuecke, anteile):
        flaeche = _bruch(f.flaeche or 0) * anteil / bezug
        brw = _bruch(f.bodenrichtwert or 0)
        if anteil != bezug:
            bezug_text = _mea_text(erstes) if eigentum else "1"
            b.rechenweg.append(f"{f.bezeichnung or 'Flurstück'}: {_zahl(f.flaeche)} m² × {_mea_text(f)} ÷ {bezug_text} = {_zahl(float(flaeche), 2)} m²")
        elif len(eingaben.flurstuecke) > 1:
            b.rechenweg.append(f"{f.bezeichnung or 'Flurstück'}: {_zahl(f.flaeche)} m²")
        if f.bodenrichtwert == erstes.bodenrichtwert:
            gleich += flaeche
        else:
            anders += flaeche
            wert_anders += flaeche * brw
    b.werte["G17"], b.werte["K17"] = _runden(gleich), _runden(_bruch(erstes.bodenrichtwert or 0))
    if len(eingaben.flurstuecke) > 1:
        b.rechenweg.append(f"Fläche 1: {_zahl(b.werte['G17'])} m² zum Bodenrichtwert von {_zahl(erstes.bodenrichtwert)} €/m²")
    if anders:
        mittel = wert_anders / anders
        b.werte["G20"], b.werte["K20"] = _runden(anders), _runden(mittel)
        b.rechenweg.append(f"Fläche 2: {_zahl(b.werte['G20'])} m² zum Bodenrichtwert von {_zahl(float(mittel), 2)} €/m²")
        b.hinweise.append("Flurstücke mit anderem Bodenrichtwert stehen in Fläche 2. Im Ertragswertverfahren berücksichtigt die Arbeitshilfe "
                          "Fläche 2 beim Bodenwert, aber nicht bei dessen Verzinsung.")
    if any(a != bezug for a in anteile):
        b.hinweise.append("Die Arbeitshilfe kennt nur einen Miteigentumsanteil. Die Umrechnung der Flächen ist eine eigene Herleitung, die den "
                          "Bodenwert unverändert lässt; die Anleitung des BMF äußert sich dazu nicht. Bitte den Rechenweg aufbewahren und mit "
                          "der Steuerberatung abstimmen.")
    if eigentum:
        b.werte["G15"], b.werte["K15"] = _mea_ganzzahlig(erstes)
    if any(_bruch(f.bodenrichtwert or 0).denominator != 1 for f in eingaben.flurstuecke) or ("K20" in b.werte and wert_anders / anders != b.werte["K20"]):
        b.hinweise.append("Die Arbeitshilfe rundet Bodenrichtwerte auf volle Euro.")


def berechnen(erwerb: Erwerb, eingaben: AufteilungEingaben, fassung: Fassung | None = None) -> Berechnung:
    fassung = fassung or list(FASSUNGEN.values())[-1]
    b = Berechnung({}, [], [], [])
    art = eingaben.grundstuecksart
    if art is not None and art not in GRUNDSTUECKSARTEN:
        art = None
    eigentum = "eigentum" in (art or "").casefold()
    for zelle, wert in (("E5", eingaben.lage or None), ("E7", art), ("G9", eingaben.vertragsdatum), ("K9", eingaben.kaufpreis or None),
                        ("G11", eingaben.baujahr), ("K11", eingaben.wohnflaeche or None)):
        if wert is None:
            b.fehlend.append(ZELLEN[zelle])
        else:
            b.werte[zelle] = wert
    if eingaben.garagen:
        b.werte["G13"] = eingaben.garagen
    if eingaben.tiefgaragen:
        b.werte["K13"] = eingaben.tiefgaragen
    _flaechen(eingaben, eigentum, b)
    if eingaben.miete_monat:
        b.werte |= {"G38": "Ja", "G40": eingaben.miete_monat}
    if eingaben.anzahl_einheiten:
        b.werte["G42"] = eingaben.anzahl_einheiten
    b.werte = {z: b.werte[z] for z in ZELLEN if z in b.werte}

    gewaehlt = [e for e in erwerb.einheiten if e.id in eingaben.einheit_ids]
    wohnungen = [e for e in gewaehlt if _ist_wohnung(e)]
    if not wohnungen:
        b.hinweise.append("Für einzelne Garagen und Stellplätze hat die Arbeitshilfe keine eigene Grundstücksart. Das Ergebnis ist dafür nicht "
                          "ausgelegt; nennt der Kaufvertrag eine Aufteilung, bitte diese eintragen.")
    elif art == WE and len(wohnungen) > 1:
        b.hinweise.append("Bei mehreren Eigentumswohnungen bitte jede für sich berechnen, mit ihrem Kaufpreis und ihrem Miteigentumsanteil.")
    tag = eingaben.vertragsdatum
    if tag and tag.year > fassung.indizes_bis:
        b.hinweise.append(f"Die Fassung {fassung.name} enthält für {tag.year} nur fortgeschriebene Werte. Bitte beim BMF nach einer neueren Fassung sehen.")
    if tag and erwerb.vertragsdatum and tag != erwerb.vertragsdatum:
        b.hinweise.append(f"Am Erwerb ist der {erwerb.vertragsdatum:%d.%m.%Y} als Vertragsdatum erfasst.")
    return b


# --- Datei prüfen, ausfüllen und lesen ---
def _archiv(roh: bytes) -> zipfile.ZipFile:
    try:
        z = zipfile.ZipFile(io.BytesIO(roh))
    except zipfile.BadZipFile:
        raise DateiFehler("Die Datei ist keine Excel-Datei im Format .xlsx.")
    if len(z.infolist()) > 500 or sum(i.file_size for i in z.infolist()) > MAX_ENTPACKT:
        raise DateiFehler("Die Datei ist entpackt zu groß.")
    if "xl/workbook.xml" not in z.namelist():
        raise DateiFehler("Die Datei ist keine Excel-Datei im Format .xlsx.")
    return z


def _fassung_laut_fusszeile(z: zipfile.ZipFile) -> str | None:
    """Fassung aus der Druckfußzeile; die Datei kann dort zusätzlich eine alte Fußzeile enthalten."""
    gefunden: list[tuple[int, int, str]] = []
    monate = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]
    for name in z.namelist():
        if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", name):
            text = z.read(name).decode("utf-8", "replace")
            for monat, jahr in re.findall(r"Kaufpreisaufteilung\W{1,5}(" + "|".join(monate) + r") (\d{4})\b", text):
                gefunden.append((int(jahr), monate.index(monat), f"{monat} {jahr}"))
    return max(gefunden)[2] if gefunden else None


def _laden(url: str) -> bytes:
    """Adresse beim BMF abrufen; Weiterleitungen auf andere Server werden nicht angenommen."""
    anfrage = urllib.request.Request(url, headers={"User-Agent": "Vermetris"})
    try:
        with urllib.request.urlopen(anfrage, timeout=ZEITLIMIT) as antwort:  # noqa: S310 – feste https-Adresse
            ziel = urllib.parse.urlsplit(antwort.geturl())
            inhalt = antwort.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as fehler:
        if fehler.code in (403, 429, 503):  # Die Seite prüft je nach Anschluss, ob ein Mensch zugreift. Das wird nicht umgangen.
            raise AbrufFehler("Das Bundesfinanzministerium hat den automatischen Abruf abgelehnt. "
                              "Bitte die Datei über den Link herunterladen und hier hochladen.") from fehler
        raise AbrufFehler(f"Das Bundesfinanzministerium antwortet mit Fehler {fehler.code}. "
                          "Bitte die Datei über den Link herunterladen und hier hochladen.") from fehler
    except OSError as fehler:  # auch URLError und Zeitüberschreitung
        raise AbrufFehler("Die Datei ließ sich beim Bundesfinanzministerium nicht abrufen. Bitte über den Link herunterladen und hier hochladen.") from fehler
    if (ziel.scheme, ziel.hostname) != ("https", urllib.parse.urlsplit(URL).hostname) or len(inhalt) > MAX_BYTES:
        raise AbrufFehler("Das Bundesfinanzministerium hat eine unerwartete Antwort geliefert. Bitte die Datei über den Link herunterladen und hier hochladen.")
    return inhalt


def herunterladen() -> bytes:
    """Aktuelle Arbeitshilfe beim BMF abrufen, nur auf ausdrücklichen Wunsch. Der Link steht auf der Seite des Datenportals."""
    seite = _laden(URL).decode("utf-8", "replace")
    for verweis in re.findall(r'href="([^"]+)"', seite):
        ziel = urllib.parse.urljoin(URL, html.unescape(verweis))
        teile = urllib.parse.urlsplit(ziel)
        if teile.scheme == "https" and teile.hostname == urllib.parse.urlsplit(URL).hostname and re.search(r"Kaufpreisaufteilung[^/]*\.xlsx$", teile.path):
            return _laden(ziel)
    return _laden(DATEI_URL)


def fassung_pruefen(roh: bytes, heute: date, abgerufen: bool = False) -> Fassung:
    """Nur die unveränderte Originaldatei einer freigegebenen Fassung wird ausgefüllt."""
    fassung = FASSUNGEN.get(hashlib.sha256(roh).hexdigest())
    namen = ", ".join(f.name for f in FASSUNGEN.values())
    if fassung is None:
        try:
            laut_datei = _fassung_laut_fusszeile(_archiv(roh))
        except DateiFehler:
            if not abgerufen:
                raise
            laut_datei = None
        if abgerufen:
            raise DateiFehler(f"Beim Bundesfinanzministerium liegt inzwischen eine andere Datei{f' (Fassung {laut_datei})' if laut_datei else ''}. "
                              f"Sie ist in Vermetris noch nicht freigegeben (freigegeben: {namen}). Die Werte unten lassen sich von Hand übertragen.")
        if laut_datei is None:
            raise DateiFehler("Das ist nicht die Arbeitshilfe des BMF zur Kaufpreisaufteilung. Bitte die Datei über den Link herunterladen.")
        if laut_datei in {f.name for f in FASSUNGEN.values()}:
            raise DateiFehler(f"Die Datei ist die Fassung {laut_datei}, wurde aber bereits ausgefüllt oder neu gespeichert. "
                              "Bitte die Datei frisch beim BMF herunterladen und unverändert hochladen.")
        raise DateiFehler(f"Die Fassung {laut_datei} ist in Vermetris noch nicht freigegeben (freigegeben: {namen}). "
                          "Die Werte unten lassen sich von Hand übertragen.")
    if heute > fassung.gueltig_bis:
        raise DateiFehler(f"Die Fassung {fassung.name} ist am {fassung.gueltig_bis:%d.%m.%Y} abgelaufen. Bitte beim BMF die aktuelle Fassung herunterladen.")
    return fassung


def ausfuellen(roh: bytes, werte: dict[str, Any]) -> bytes:
    """Ersetzt nur die Eingabezellen im XML. Formeln, Blattschutz, Grafiken und Formatregeln bleiben, die beim Laden und
    Speichern mit einer Tabellenbibliothek verloren gingen. Gerechnet wird beim Öffnen: Excel richtet sich nach der
    Vormerkung in der Mappe, LibreOffice rechnet nur Formeln ohne gespeichertes Ergebnis neu. Deshalb entfallen die alten Ergebnisse."""
    z = _archiv(roh)
    ziel = io.BytesIO()
    with zipfile.ZipFile(ziel, "w", zipfile.ZIP_DEFLATED) as neu:
        for eintrag in z.infolist():
            inhalt = z.read(eintrag)
            if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", eintrag.filename):
                text = inhalt.decode("utf-8")
                for zelle, wert in werte.items() if eintrag.filename == BLATT else ():
                    treffer = re.search(rf'<c r="{zelle}"( s="\d+")?(?: t="\w+")?\s*(?:/>|>(?:(?!</c>).)*</c>)', text, re.S)
                    if treffer is None or "<f" in treffer[0]:
                        raise DateiFehler(f"Die Zelle {zelle} ({ZELLEN[zelle]}) fehlt in der Datei.")
                    stil = treffer[1] or ""
                    if isinstance(wert, str):
                        ersatz = f'<c r="{zelle}"{stil} t="inlineStr"><is><t xml:space="preserve">{escape(_xml_text(wert))}</t></is></c>'
                    else:
                        zahl = (wert - date(1899, 12, 30)).days if isinstance(wert, date) else wert
                        ersatz = f'<c r="{zelle}"{stil}><v>{zahl}</v></c>'
                    text = text[:treffer.start()] + ersatz + text[treffer.end():]
                text = re.sub(r'<c\b([^>]*[^>/])>(<f\b(?:[^>]*/>|[^>]*>[^<]*</f>))<v>[^<]*</v></c>', _ohne_ergebnis, text)
                inhalt = text.encode("utf-8")
            elif eintrag.filename == "xl/workbook.xml":
                text = inhalt.decode("utf-8")
                if "fullCalcOnLoad" not in text:
                    text, anzahl = re.subn(r"<calcPr\b", '<calcPr fullCalcOnLoad="1"', text, count=1)
                    if not anzahl:
                        raise DateiFehler("Die Datei lässt sich nicht zum Neuberechnen vormerken.")
                inhalt = text.encode("utf-8")
            neu.writestr(eintrag, inhalt)
    return ziel.getvalue()


def _ohne_ergebnis(zelle: re.Match[str]) -> str:
    return f"<c{re.sub(r' t="[a-z]+"', '', zelle[1], flags=re.I)}>{zelle[2]}</c>"


def _xml_text(text: str) -> str:
    return re.sub(r"[^\t\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]", " ", text)


def ergebnis_lesen(roh: bytes, erwartet: dict[str, Any]) -> dict[str, Any]:
    """Ergebnis der nach dem Rechnen gespeicherten Arbeitshilfe, dazu Eingaben, die von den Angaben in Vermetris abweichen."""
    from openpyxl import load_workbook

    fassung = _fassung_laut_fusszeile(_archiv(roh))
    try:
        mappe = load_workbook(io.BytesIO(roh), read_only=True, data_only=True)
        blatt = mappe["KPA"] if "KPA" in mappe.sheetnames else None
        zellen = {c.coordinate: c.value for zeile in blatt.iter_rows(max_row=125, max_col=15) for c in zeile if c.value is not None} if blatt else {}
    except Exception as fehler:  # beschädigte Datei: openpyxl meldet sie mit sehr verschiedenen Ausnahmen
        raise DateiFehler("Die Datei lässt sich nicht lesen. Bitte im Format .xlsx speichern.") from fehler
    if not zellen or fassung is None:
        raise DateiFehler("Das ist nicht die Arbeitshilfe des BMF zur Kaufpreisaufteilung.")
    prozent = zellen.get("K116")
    if isinstance(prozent, bool) or not isinstance(prozent, (int, float)):
        raise DateiFehler("Die Datei enthält noch kein Ergebnis. Bitte in einer Tabellenkalkulation wie LibreOffice oder Excel öffnen, speichern und erneut hochladen.")
    if not 0 <= prozent <= 100:
        raise DateiFehler(f"Der Gebäudeanteil in der Datei ({_zahl(round(prozent, 2))} %) ist nicht plausibel. Bitte die Eingaben prüfen.")
    abweichungen = []
    for zelle, soll in erwartet.items():
        ist = zellen.get(zelle)
        if isinstance(ist, datetime):
            ist = ist.date()
        if isinstance(soll, (int, float)) and isinstance(ist, (int, float)):
            gleich = abs(soll - ist) < 0.005
        else:
            gleich = ist == soll or (isinstance(soll, str) and isinstance(ist, str) and ist.split() == soll.split())
        if not gleich:
            abweichungen.append(f"{ZELLEN[zelle]}: in der Datei {'leer' if ist is None else anzeige(zelle, ist)}, in Vermetris {anzeige(zelle, soll)}")
    return {"gebaeudeanteil": float(auf_cent(prozent)), "verfahren": str(zellen.get("D114") or ""), "fassung": fassung, "abweichungen": abweichungen}
