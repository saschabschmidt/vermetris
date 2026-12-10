"""Berichte verwenden den gemeinsamen Stil aus app/reports/stil.py (10.12.2026)."""
import re
from pathlib import Path

BERICHTE = Path(__file__).resolve().parents[1] / "app" / "reports"
VERBOTEN = re.compile(r"""HexColor\(|["']Helvetica|colors\.(white|grey|gray|whitesmoke|lightgrey|black)\b""")


def test_keine_eigenen_farben_oder_schriften_in_berichten():
    funde = []
    for datei in sorted(BERICHTE.glob("*.py")):
        if datei.name == "stil.py":
            continue
        for nr, zeile in enumerate(datei.read_text(encoding="utf-8").splitlines(), 1):
            if VERBOTEN.search(zeile):
                funde.append(f"{datei.name}:{nr}: {zeile.strip()}")
    assert funde == [], "Farben und Schriften bitte über app.reports.stil:\n" + "\n".join(funde)
