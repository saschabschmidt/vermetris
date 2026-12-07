import sys

import pytest

import app.db as db_mod
from app.services import sicherung as s
from scripts import sicherung_restic


class _DummySession:
    def __enter__(self):
        return object()

    def __exit__(self, *args):
        return False


def _cli_aufruf(monkeypatch, ergebnis=None, fehler=None):
    monkeypatch.setattr(db_mod, "assert_database_at_head", lambda: None)
    monkeypatch.setattr(db_mod, "SessionLocal", lambda: _DummySession())
    aufrufe = []

    def fake_sichern(db, ausloeser="hand"):
        aufrufe.append(ausloeser)
        if fehler is not None:
            raise fehler
        return ergebnis

    monkeypatch.setattr(s, "sichern", fake_sichern)
    monkeypatch.setattr(sys, "argv", ["sicherung_restic", "sichern"])
    return aufrufe


def test_sichern_cli_ok(monkeypatch, capsys):
    aufrufe = _cli_aufruf(monkeypatch, ergebnis=s.Ergebnis(ok=2, fehler=0))
    with pytest.raises(SystemExit) as exc:
        sicherung_restic.main()
    assert exc.value.code == 0
    assert aufrufe == ["hand"]
    assert "2 Ziel(e) erfolgreich, 0 Fehler" in capsys.readouterr().out


def test_sichern_cli_fehler_exit_ungleich_null(monkeypatch, capsys):
    _cli_aufruf(monkeypatch, ergebnis=s.Ergebnis(ok=0, fehler=1, meldungen=["TEST-Ziel: TEST-Fehler"]))
    with pytest.raises(SystemExit) as exc:
        sicherung_restic.main()
    assert exc.value.code != 0
    out = capsys.readouterr().out
    assert "TEST-Ziel: TEST-Fehler" in out and "1 Fehler" in out


def test_sichern_cli_laufende_sicherung_exit_ungleich_null(monkeypatch, capsys):
    _cli_aufruf(monkeypatch, fehler=s.SicherungsFehler("Es läuft bereits eine Sicherung oder Prüfung."))
    with pytest.raises(SystemExit) as exc:
        sicherung_restic.main()
    assert exc.value.code != 0
    assert "bereits eine Sicherung" in capsys.readouterr().err


@pytest.mark.xdist_group(name="datensicherung")
def test_sperre_gilt_auch_fuer_einen_zweiten_prozess():
    """Hält ein anderer Prozess die Dateisperre (z. B. die Kommandozeile neben dem Planer),
    lehnt ein weiterer Lauf ab und gibt die Thread-Sperre wieder frei."""
    import fcntl

    ordner = s.arbeitsordner()
    ordner.mkdir(parents=True, exist_ok=True)
    with open(ordner / "lauf.sperre", "a") as fremd:
        fcntl.flock(fremd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(s.SicherungsFehler, match="bereits"):
            s.sichern(object())
        with pytest.raises(s.SicherungsFehler, match="bereits"):
            s.pruefen(object())
        assert not s.laeuft()
        fcntl.flock(fremd, fcntl.LOCK_UN)
    datei = s._lauf_sperren()
    assert s.laeuft()
    s._lauf_freigeben(datei)
    assert not s.laeuft()
