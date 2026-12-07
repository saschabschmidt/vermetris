"""Vergleicht die vollständige OpenAPI-Beschreibung mit einem Git-Basisstand.

Aufruf im Repository: python scripts/vergleich_openapi.py <commit>
Die Basis muss lokal verfügbar sein. Kein Netzwerkzugriff durch dieses Skript,
kein Checkout-Wechsel, keine Änderung von generierten Dateien oder Datenbanken.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def _schema(root: Path, ziel: Path, env: dict[str, str]) -> dict:
    subprocess.run(
        [sys.executable, str(root / "scripts" / "export_openapi.py"), str(ziel)],
        cwd=root, env=env, check=True,
    )
    return json.loads(ziel.read_text(encoding="utf-8"))


def _abweichungen(alt, neu, pfad="$"):
    """Nur Strukturpfade ausgeben, keine Feldwerte oder Umgebungsdaten."""
    if isinstance(alt, dict) and isinstance(neu, dict):
        for key in sorted(alt.keys() - neu.keys()):
            yield f"{pfad}/{key}: entfernt"
        for key in sorted(neu.keys() - alt.keys()):
            yield f"{pfad}/{key}: hinzugefügt"
        for key in sorted(alt.keys() & neu.keys()):
            yield from _abweichungen(alt[key], neu[key], f"{pfad}/{key}")
    elif isinstance(alt, list) and isinstance(neu, list):
        if len(alt) != len(neu):
            yield f"{pfad}: Listenlänge {len(alt)} -> {len(neu)}"
        for i, (a, n) in enumerate(zip(alt, neu)):
            yield from _abweichungen(a, n, f"{pfad}/{i}")
    elif type(alt) is not type(neu) or alt != neu:
        yield f"{pfad}: geändert"


def _kanonisch(schema):
    return json.dumps(schema, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("basis", help="Lokaler Git-Commit als Basis")
    args = parser.parse_args()
    commit = subprocess.check_output(
        ["git", "rev-parse", "--verify", args.basis + "^{commit}"], cwd=ROOT, text=True,
    ).strip()
    with tempfile.TemporaryDirectory(prefix="vermetris-openapi-vergleich-") as tmp:
        tmp = Path(tmp)
        basis = tmp / "basis"
        basis.mkdir()
        archiv = subprocess.check_output(["git", "archive", "--format=tar", commit], cwd=ROOT)
        with tarfile.open(fileobj=io.BytesIO(archiv), mode="r:") as tar:
            tar.extractall(basis, filter="data")
        env = os.environ.copy()
        env["VERMETRIS_DATABASE_URL"] = f"sqlite:///{tmp / 'openapi.db'}"
        # Gleicher Interpreter, Abhängigkeiten und Umgebungsvariablen.
        alt = _schema(basis, tmp / "vorher.json", env)
        neu = _schema(ROOT, tmp / "nachher.json", env)
        a, n = _kanonisch(alt), _kanonisch(neu)
        print(f"OpenAPI Basis {commit}: {sha256(a).hexdigest()}")
        print(f"OpenAPI Head: {sha256(n).hexdigest()}")
        if a == n:
            print(f"OpenAPI exakt identisch: {len(alt['paths'])} Pfade, "
                  f"{len(alt.get('components', {}).get('schemas', {}))} Schemata.")
            return 0
        diff = list(_abweichungen(alt, neu))
        print(f"OpenAPI unterscheidet sich in {len(diff)} Strukturpfaden:")
        for zeile in diff[:100]:
            print(zeile)
        if len(diff) > 100:
            print(f"... weitere {len(diff) - 100} Abweichungen.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
