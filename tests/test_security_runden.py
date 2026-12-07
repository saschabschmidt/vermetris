"""Schutz der Produktiv-Rundenzahl für PBKDF2 (Fachentscheidung).

Die Testsuite arbeitet mit wenigen Runden (`conftest.TEST_PBKDF2_RUNDEN`), damit ~800 Anmeldungen
schnell bleiben. Diese Tests stellen sicher, dass der Produktivcode davon unberührt bleibt und die
Prüfungen bei Produktivrunden weiterhin greifen. Nur synthetische TEST-Daten.
"""
import subprocess
import sys
from pathlib import Path

from app import security

ROOT = Path(__file__).resolve().parents[1]
PASSWORT = "TEST-Passwort-lang-genug-Runden"


def test_produktivwert_unveraendert():
    assert security.ITERATIONS_PRODUKTIV == 600_000


def test_frischer_import_nutzt_produktivrunden():
    """Ohne die Test-conftest gilt ITERATIONS == 600.000 (kein Umgebungsschalter senkt den Wert)."""
    code = ("import app.security as s; "
            "assert s.ITERATIONS == s.ITERATIONS_PRODUKTIV == 600_000, s.ITERATIONS; "
            "assert s.password_hash('TEST-Passwort-lang-genug-Runden').split(':')[2] == '600000'")
    ergebnis = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
    assert ergebnis.returncode == 0, ergebnis.stderr


def test_prueflogik_mit_produktivrunden(monkeypatch):
    schwach = security.password_hash(PASSWORT)  # Testrunden
    monkeypatch.setattr(security, "ITERATIONS", security.ITERATIONS_PRODUKTIV)
    stark = security.password_hash(PASSWORT)
    assert stark.split(":")[2] == "600000"
    assert security.password_pruefen(PASSWORT, stark)
    assert not security.password_pruefen("TEST-falsches-Passwort-lang", stark)
    # Bootstrap-Hash unter Produktivrunden wird abgelehnt, mit Produktivrunden angenommen
    try:
        security.bootstrap_hash_validieren(schwach)
    except ValueError:
        pass
    else:
        raise AssertionError("Bootstrap-Hash mit zu wenigen Runden wurde angenommen.")
    security.bootstrap_hash_validieren(stark)
    # Alte, schwächere Hashes werden zum Neuberechnen markiert
    assert security.rehash_noetig(schwach)
    assert not security.rehash_noetig(stark)
