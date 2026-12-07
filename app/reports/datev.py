"""DATEV-Format 700, Buchungsstapel v13, gemäß DATEV Developer Portal."""
import re
from datetime import datetime
from decimal import Decimal
from unicodedata import category

from app.schemas_datev import DatevProfil, DatevVorschau
from app.services.csv_export import csv_text

SPALTEN = (
    "Umsatz (ohne Soll/Haben-Kz)",
    "Soll/Haben-Kennzeichen",
    "WKZ Umsatz",
    "Kurs",
    "Basis-Umsatz",
    "WKZ Basis-Umsatz",
    "Konto",
    "Gegenkonto (ohne BU-Schlüssel)",
    "BU-Schlüssel",
    "Belegdatum",
    "Belegfeld 1",
    "Belegfeld 2",
    "Skonto",
    "Buchungstext",
    "Postensperre",
    "Diverse Adressnummer",
    "Geschäftspartnerbank",
    "Sachverhalt",
    "Zinssperre",
    "Beleglink",
    *(f"Beleginfo - {teil} {i}" for i in range(1, 9) for teil in ("Art", "Inhalt")),
    "KOST1 - Kostenstelle",
    "KOST2 - Kostenstelle",
    "Kost-Menge",
    "EU-Land u. UStID (Bestimmung)",
    "EU-Steuersatz (Bestimmung)",
    "Abw. Versteuerungsart",
    "Sachverhalt L+L",
    "Funktionsergänzung L+L",
    "BU 49 Hauptfunktionstyp",
    "BU 49 Hauptfunktionsnummer",
    "BU 49 Funktionsergänzung",
    *(titel for i in range(1, 21) for titel in (f"Zusatzinformation - Art {i}", f"Zusatzinformation- Inhalt {i}")),
    "Stück",
    "Gewicht",
    "Zahlweise",
    "Forderungsart",
    "Veranlagungsjahr",
    "Zugeordnete Fälligkeit",
    "Skontotyp",
    "Auftragsnummer",
    "Buchungstyp",
    "USt-Schlüssel (Anzahlungen)",
    "EU-Land (Anzahlungen)",
    "Sachverhalt L+L (Anzahlungen)",
    "EU-Steuersatz (Anzahlungen)",
    "Erlöskonto (Anzahlungen)",
    "Herkunft-Kz",
    "Buchungs GUID",
    "KOST-Datum",
    "SEPA-Mandatsreferenz",
    "Skontosperre",
    "Gesellschaftername",
    "Beteiligtennummer",
    "Identifikationsnummer",
    "Zeichnernummer",
    "Postensperre bis",
    "Bezeichnung SoBil-Sachverhalt",
    "Kennzeichen SoBil-Buchung",
    "Festschreibung",
    "Leistungsdatum",
    "Datum Zuord. Steuerperiode",
    "Fälligkeit",
    "Generalumkehr (GU)",
    "Steuersatz",
    "Land",
    "Abrechnungsreferenz",
    "BVV-Position",
    "EU-Land u. UStID (Ursprung)",
    "EU-Steuersatz (Ursprung)",
    "Abw. Skontokonto",
)
BETRAG_GRENZE = Decimal("10000000000")
_BELEGREFERENZ = re.compile(r"[A-Za-z0-9_$&%*+/\-]{1,36}")


class DatevFormatFehler(ValueError):
    """Ein Wert lässt sich nicht im DATEV-Format exportieren."""


def _text(wert: str) -> str:
    return '"' + wert.replace('"', '""') + '"'


def dateiname(vorschau: DatevVorschau, beispiel: bool) -> str:
    art = "TEST" if beispiel else "Vermetris"
    return f"EXTF_{art}_{vorschau.von:%Y-%m}.csv"


def buchungsstapel(vorschau: DatevVorschau, profil: DatevProfil, erzeugt: datetime, *, beispiel: bool) -> bytes:
    von, bis = vorschau.von, vorschau.bis
    name = "TEST Vermetris" if beispiel else "Vermetris"
    header = [
        _text("EXTF"), "700", "21", _text("Buchungsstapel"), "13", erzeugt.strftime("%Y%m%d%H%M%S%f")[:-3],
        "", _text("RE"), _text(""), _text(""), str(profil.beraternummer), str(profil.mandantennummer),
        f"{von.year}0101", str(profil.sachkontenlaenge), f"{von:%Y%m%d}", f"{bis:%Y%m%d}",
        _text(f"{name} {von:%Y-%m}"), _text(""), "1", "0", "0", _text("EUR"),
        "", _text(""), "", "", _text(""), "", "", _text(""), _text("Vermetris"),
    ]
    zeilen = [";".join(header), ";".join(SPALTEN)]
    for posten in vorschau.posten:
        referenz = posten.referenz
        if not _BELEGREFERENZ.fullmatch(referenz) or csv_text(referenz) != referenz:
            raise DatevFormatFehler("Mindestens eine DATEV-Belegreferenz ist ungültig.")

        buchungstext = "".join(" " if category(c) in {"Cc", "Cf"} else c for c in posten.text).strip()
        zeile = [
            f"{abs(posten.betrag):.2f}".replace(".", ","), _text("S" if posten.betrag > 0 else "H"),
            _text("EUR"), "", "", "", profil.bankkonto, profil.gegenkonten[posten.gruppe],
            "", f"{posten.datum:%d%m}", _text(referenz), "", "", _text(csv_text(buchungstext)[:60]),
        ]
        zeilen.append(";".join(zeile + [""] * (len(SPALTEN) - len(zeile))))
    try:
        return ("\r\n".join(zeilen) + "\r\n").encode("cp1252")
    except UnicodeEncodeError as exc:
        raise DatevFormatFehler("Ein Buchungstext enthält Zeichen außerhalb von Windows-1252.") from exc
