"""scripts/mypy_baseline.py: Ausgabe von mypy lesen und Baseline-Datei schreiben/lesen."""
from scripts import mypy_baseline as mb


def test_befunde_lesen_zaehlt_je_datei_und_code():
    ausgabe = "\n".join([
        'app/a.py:3: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]',
        'app/a.py:7: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]',
        'app/a.py:9: note: See https://mypy.readthedocs.io/  [annotation-unchecked]',
        'app/b.py:1:5: error: Name "x" is not defined  [name-defined]',
        "app/c.py:2: error: invalid syntax",
    ])
    zaehler, zeilen = mb.befunde_lesen(ausgabe)
    assert zaehler == {
        ("app/a.py", "assignment"): 2,
        ("app/b.py", "name-defined"): 1,
        ("app/c.py", "ohne-code"): 1,
    }
    assert len(zeilen[("app/a.py", "assignment")]) == 2


def test_baseline_schreiben_und_lesen(tmp_path, monkeypatch):
    monkeypatch.setattr(mb, "BASELINE", tmp_path / "mypy-baseline.txt")
    zaehler = mb.Counter({("app/a.py", "assignment"): 2, ("app/b.py", "arg-type"): 0})
    mb.baseline_schreiben(zaehler)
    # Einträge mit 0 Befunden entfallen, Kommentarzeilen werden überlesen.
    assert mb.baseline_lesen() == {("app/a.py", "assignment"): 2}


def test_fehlende_baseline_ist_leer(tmp_path, monkeypatch):
    monkeypatch.setattr(mb, "BASELINE", tmp_path / "fehlt.txt")
    assert mb.baseline_lesen() == {}
