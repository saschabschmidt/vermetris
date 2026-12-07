"""API der steuerlichen Zuordnung je Beteiligtem: ein Einstiegspunkt, fachlich gegliederte Teilrouter."""
from fastapi import APIRouter

from . import kreise, erweiterungen, korrekturen, wechsel, zugriff

# Reihenfolge, Präfix, Tags und Funktionsnamen wie zuvor in app.main.
router = APIRouter()
router.include_router(kreise.router)
router.include_router(erweiterungen.router)
router.include_router(korrekturen.router)
router.include_router(wechsel.router)
router.include_router(zugriff.router)
