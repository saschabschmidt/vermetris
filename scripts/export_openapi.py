"""Schreibt die OpenAPI-Beschreibung der API als JSON (für die Frontend-Typen).

Aufruf: python scripts/export_openapi.py build/openapi.json
Startet keinen Server und berührt keine Datenbank.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.main import app  # noqa: E402


def main() -> None:
    ziel = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "build" / "openapi.json"
    ziel.parent.mkdir(parents=True, exist_ok=True)
    ziel.write_text(json.dumps(app.openapi(), ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"OpenAPI geschrieben: {ziel}")


if __name__ == "__main__":
    main()
