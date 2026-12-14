"""Einheitliche Zeitbasis: Kalendertag in der Zeitzone des Betriebs, Zeitpunkte als naive UTC-Werte."""
from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from app import zeitbasis


@pytest.fixture
def berlin(monkeypatch):
    monkeypatch.setenv(zeitbasis.ZEITZONE_ENV, "Europe/Berlin")


class _Uhr(datetime):
    """Fester Zeitpunkt 31.12.2026 23:30 UTC (in Berlin schon 1.1.2027, 00:30)."""

    @classmethod
    def now(cls, tz=None):
        utc = datetime(2026, 12, 31, 23, 30, tzinfo=timezone.utc)
        return utc.astimezone(tz) if tz else utc.replace(tzinfo=None)


def test_heute_in_der_zeitzone_des_betriebs(berlin, monkeypatch):
    monkeypatch.setattr(zeitbasis, "datetime", _Uhr)
    assert zeitbasis.heute() == date(2027, 1, 1)
    assert zeitbasis.jetzt() == datetime(2026, 12, 31, 23, 30)
    assert zeitbasis.jetzt().tzinfo is None


def test_heute_in_utc(monkeypatch):
    monkeypatch.setenv(zeitbasis.ZEITZONE_ENV, "UTC")
    monkeypatch.setattr(zeitbasis, "datetime", _Uhr)
    assert zeitbasis.heute() == date(2026, 12, 31)


def test_ortszeit_und_zurueck_sommer_und_winter(berlin):
    assert zeitbasis.ortszeit(datetime(2026, 7, 1, 10, 0)) == datetime(2026, 7, 1, 12, 0)
    assert zeitbasis.ortszeit(datetime(2026, 12, 1, 10, 0)) == datetime(2026, 12, 1, 11, 0)
    assert zeitbasis.nach_utc(datetime(2026, 7, 1, 12, 0)) == datetime(2026, 7, 1, 10, 0)
    assert zeitbasis.nach_utc(datetime(2026, 12, 1, 11, 0)) == datetime(2026, 12, 1, 10, 0)


def test_unbekannte_zeitzone_faellt_auf_berlin_zurueck(monkeypatch, caplog):
    monkeypatch.setenv(zeitbasis.ZEITZONE_ENV, "Nirgendwo/Gibtsnicht")
    zeitbasis._zone.cache_clear()
    assert str(zeitbasis.zone()) == "Europe/Berlin"
    assert "Unbekannte Zeitzone" in caplog.text


def test_ohne_angabe_gilt_berlin(monkeypatch):
    monkeypatch.delenv(zeitbasis.ZEITZONE_ENV, raising=False)
    assert str(zeitbasis.zone()) == "Europe/Berlin"
