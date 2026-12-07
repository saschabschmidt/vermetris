import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTDATEN_DOK = ROOT / "tests" / "TESTDATEN.md"
SUCHORDNER = [ROOT / "tests", ROOT / "docs" / "testdaten", ROOT / "frontend" / "e2e"]
EIGENE_DATEIEN = {TESTDATEN_DOK, Path(__file__).resolve()}

IBAN_MUSTER = re.compile(r"\b[A-Z]{2}[0-9]{2}(?:[ ]?[A-Z0-9]{4}){2,7}[ ]?[A-Z0-9]{0,4}\b")


def _erlaubte_ibans():
    text = TESTDATEN_DOK.read_text(encoding="utf-8")
    return {re.sub(r"\s", "", m) for m in IBAN_MUSTER.findall(text)}


def _gefundene_ibans():
    for ordner in SUCHORDNER:
        for pfad in sorted(ordner.rglob("*")):
            if not pfad.is_file() or pfad.resolve() in EIGENE_DATEIEN:
                continue
            try:
                text = pfad.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            for treffer in IBAN_MUSTER.findall(text):
                iban = re.sub(r"\s", "", treffer)
                if 15 <= len(iban) <= 34 and iban.isalnum():
                    yield pfad.relative_to(ROOT), treffer, iban


def test_ibans_nur_aus_dokumentierter_beispiel_liste():
    erlaubt = _erlaubte_ibans()
    assert erlaubt, "Keine Beispiel-IBANs in tests/TESTDATEN.md gefunden."
    befunde = [
        f"{pfad}: {treffer!r} (nicht in tests/TESTDATEN.md)"
        for pfad, treffer, iban in _gefundene_ibans()
        if iban not in erlaubt
    ]
    assert not befunde, "IBANs außerhalb der dokumentierten Beispiel-Liste:\n" + "\n".join(befunde)
