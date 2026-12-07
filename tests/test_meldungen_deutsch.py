import ast
import re
from pathlib import Path

APP_ORDNER = Path(__file__).resolve().parent.parent / "app"

ENGLISCHE_WOERTER = [
    "not",
    "found",
    "invalid",
    "missing",
    "already",
    "exists",
    "required",
    "error",
    "failed",
]

# Begründete Ausnahmen: "<datei>:<teilstring>" -> Grund.
AUSNAHMEN = {}

MUSTER = re.compile(r"\b(" + "|".join(ENGLISCHE_WOERTER) + r")\b", re.IGNORECASE)


def _stringliterale(knoten):
    if isinstance(knoten, ast.Constant) and isinstance(knoten.value, str):
        yield knoten.value
    elif isinstance(knoten, ast.JoinedStr):
        for teil in knoten.values:
            yield from _stringliterale(teil)


def _http_exception_details(pfad):
    baum = ast.parse(pfad.read_text(encoding="utf-8"))
    for knoten in ast.walk(baum):
        if not isinstance(knoten, ast.Call):
            continue
        funktion = knoten.func
        name = funktion.id if isinstance(funktion, ast.Name) else (
            funktion.attr if isinstance(funktion, ast.Attribute) else ""
        )
        if name != "HTTPException":
            continue
        # Meldung als zweites Positionsargument (HTTPException(404, "…")) oder als detail=…
        werte = list(knoten.args[1:2]) + [k.value for k in knoten.keywords if k.arg == "detail"]
        for wert in werte:
            for literal in _stringliterale(wert):
                yield knoten.lineno, literal


def _ist_ausnahme(rel, literal):
    for schluessel in AUSNAHMEN:
        datei, _, teil = schluessel.partition(":")
        if datei == str(rel) and teil in literal:
            return True
    return False


def test_http_exception_meldungen_auf_deutsch():
    befunde = []
    for pfad in sorted(APP_ORDNER.rglob("*.py")):
        rel = pfad.relative_to(APP_ORDNER.parent)
        for zeile, literal in _http_exception_details(pfad):
            treffer = MUSTER.search(literal)
            if treffer and not _ist_ausnahme(rel, literal):
                befunde.append(f"{rel}:{zeile}: {literal!r} (englisches Wort: {treffer.group(0)!r})")
    assert not befunde, "Englische Wörter in HTTPException-Meldungen:\n" + "\n".join(befunde)
