"""Stabile Serialisierung und Fingerabdrücke."""
from __future__ import annotations

import json
from hashlib import sha256


def _fingerprint(*werte) -> str:
    return sha256(snapshot(werte).encode()).hexdigest()


def _daten(zeile) -> dict | None:
    if zeile is None:
        return None
    return {c.name: getattr(zeile, c.name) for c in zeile.__table__.columns}


def snapshot(q):
    return json.dumps(q, default=str, sort_keys=True, ensure_ascii=False)
