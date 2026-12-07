"""Golden-Vertrag für die steuerliche Zuordnung: vollständige Auswertung und tatsächliche CSV-Bytes.

Szenarien aus den unveränderten Referenztests wiederverwenden: deren fachliche
Sollwert-Assertions laufen weiterhin, zusätzlich wird jeder Auswertungs-
Checkpoint vollständig eingefroren. Keine dynamische Ableitung der Sollwerte
im normalen Testbetrieb. Aufnahme ausschließlich mit unverändertem main
c20963c3d5f9c1792bf358f975a91e90641de6dd (siehe README der Fixtures).
"""
import base64
import json
import os
from datetime import date
from pathlib import Path
import re
import subprocess
from urllib.parse import urlsplit

from fastapi.encoders import jsonable_encoder
import pytest

from app.models_q5 import SteuerZurechnungskreis
from app.services import q5
import test_q5_stufe_2a as a
import test_q5_stufe_2b as b
import test_q5_stufe_2c1 as c
import test_q5_stufe_2c2 as d
from q5_konsolidierung_faelle import erbfall

BASIS = "c20963c3d5f9c1792bf358f975a91e90641de6dd"
FIXTURES = Path(__file__).parent / "fixtures" / "q5_golden"
FINGERPRINT = re.compile(r"^[0-9a-f]{64}$")
FAELLE = [
    ("schnellweg", a.test_schnellweg_und_gesellschaft_unbekannt, ()),
    ("q3-6", a.test_q3_6_drittel_api, ()),
    ("q3-5", a.test_q3_5_unbestimmt, ()),
    ("gbr-60-40", b.test_gbr_und_sondereinnahme, ()),
    ("q3-3-eigen", b.test_q3_3_keine_doppelzaehlung, (False,)),
    ("q3-3-quelle", b.test_q3_3_keine_doppelzaehlung, (True,)),
    ("sonder-e", b.test_sonder_e, ()),
    ("erbe-afa", b.test_erbe_und_restwert, ()),
    ("teil", b.test_teilentgeltlich, ()),
    ("erg", b.test_ergaenzung, ()),
    ("82b-fuenf-jahre", b.test_82b_1_und_altweg, ()),
    ("82b-zwei-kreise", b.test_82b_3_objektkosten, ()),
    ("jan", c.test_jan_und_vorschlag, ()),
    ("storno-voll", c.test_storno_spiegelt_original, (-100, ["-33.34", "-33.33", "-33.33"])),
    ("storno-teil", c.test_storno_spiegelt_original, (-50, ["-16.67", "-16.67", "-16.66"])),
    ("q3-1", d.test_q3_1_sammel, ()),
    ("q3-2a", d.test_q3_2_nachzahlung, (0,)),
    ("q3-2b", d.test_q3_2_nachzahlung, (1,)),
    ("q3-2c", d.test_q3_2_nachzahlung, (None,)),
    ("gbr-w", d.test_gbr_w, ()),
    ("afa-01-07", d.test_afa_abgang, (date(2025, 7, 1), "ausschliesslich", "1000.00")),
    ("afa-15-07", d.test_afa_abgang, (date(2025, 7, 15), "einschliesslich", "1166.67")),
    ("82b-rest", d.test_82b_rest, ()),
    ("82b-erbfall-bfh", erbfall, ("bfh",)),
    ("gmbh", a.test_sperre_inkl_altansichten, ("gmbh",)),
    ("niessbrauch", a.test_niessbrauch_sperrt, ()),
    ("null", a.test_null_und_ungueltige_jahresversion, ()),
    ("historie", c.test_abschluss_abweichung_und_export, ()),
]


def _normalisieren(wert):
    # Nur die ausdrücklich ausgenommenen Felder, Null bleibt Null.
    if isinstance(wert, dict):
        return {k: ("<VERSION>" if k == "version" else "<ZEITSTEMPEL>") if
                k in {"version", "bestaetigt_am", "ersetzt_am"} and v is not None
                else _normalisieren(v) for k, v in wert.items()}
    if isinstance(wert, list):
        return [_normalisieren(x) for x in wert]
    return wert


def _csv_normalisieren(content, a):
    # Nur die beiden dynamischen Metadatenzellen ersetzen. BOM, CRLF,
    # Trennzeichen, Escaping, Reihenfolge und sämtliche anderen Bytes bleiben.
    for feld, marke, bezeichnung in (("version", b"<VERSION>", b"Version"),
                                     ("bestaetigt_am", b"<ZEITSTEMPEL>", "Bestätigt am".encode())):
        if a[feld] is not None:
            alt = b"Metadaten;;;;;" + bezeichnung + b";" + a[feld].encode() + b";"
            neu = b"Metadaten;;;;;" + bezeichnung + b";" + marke + b";"
            assert content.count(alt) == 1, "Dynamische CSV-Metadatenzelle nicht eindeutig"
            content = content.replace(alt, neu, 1)
    return content


def _aufnahme_erlaubt():
    # Kein unabsichtliches Neubasieren der Sollwerte nach einem Refactoring.
    # Auch unversionierte Produktionsdateien werden ausgeschlossen.
    repo = Path(__file__).resolve().parents[1]
    pfade = ["app", "migrations", "scripts", "frontend", "requirements.txt",
             "pyproject.toml", "alembic.ini"]
    subprocess.run(["git", "diff", "--exit-code", BASIS, "--", *pfade],
                   cwd=repo, check=True, capture_output=True)
    r = subprocess.run(["git", "ls-files", "--others", "--exclude-standard", "--", *pfade],
                       cwd=repo, check=True, capture_output=True, text=True)
    assert not r.stdout.strip(), "Unversionierte Produktionsdateien verhindern Golden-Aufnahme."


@pytest.mark.parametrize("name,fall,args", FAELLE, ids=[f[0] for f in FAELLE])
def test_q5_golden(client, db_session, monkeypatch, name, fall, args):
    checkpoints, versionen = [], []
    request = client.request

    def beobachten(method, url, **kwargs):
        response = request(method, url, **kwargs)
        if not urlsplit(str(url)).path.startswith(a.P) or response.status_code not in (200, 201):
            return response
        if "application/json" not in response.headers.get("content-type", ""):
            return response
        res = response.json()
        if not isinstance(res, dict) or not {"kreis_id", "jahr", "version", "pruefliste", "methode", "status"} <= res.keys():
            return response
        kreis = db_session.get(SteuerZurechnungskreis, res["kreis_id"])
        assert kreis is not None
        direkt = jsonable_encoder(q5.auswertung(db_session, kreis, res["jahr"]))
        wiederholt = jsonable_encoder(q5.auswertung(db_session, kreis, res["jahr"]))
        assert direkt == wiederholt == res, "Auswertung nicht stabil bzw. API weicht von Service ab"
        v = res["version"]
        av = res.get("abschnittspruefung", {}).get("version")
        for hashwert in (v, av):
            assert hashwert is None or FINGERPRINT.fullmatch(hashwert)
        versionen.append({"version": v, "abschnitt_version": av})
        csv = request("GET", a.P + "/aufstellung/csv",
                      params={"kreis_id": res["kreis_id"], "jahr": res["jahr"]})
        if res["status"] in {"vollstaendig_zur_pruefung", "unvollstaendig"}:
            assert csv.status_code == 200, csv.text
            assert csv.content.startswith(b"\xef\xbb\xbf")
            csv_bytes = _csv_normalisieren(csv.content, res)
        else:
            assert csv.status_code == 422, csv.text
            csv_bytes = csv.content
        checkpoints.append({"anfrage": method + " " + urlsplit(str(url)).path,
                            "auswertung": _normalisieren(direkt),
                            "csv_status": csv.status_code,
                            "csv_base64": base64.b64encode(csv_bytes).decode("ascii")})
        return response

    monkeypatch.setattr(client, "request", beobachten)
    # Unabhängige Sollwert-Assertions aus den bisherigen Tests unverändert.
    fall(client, db_session, *args)
    assert checkpoints, "Kein Auswertungs-Checkpoint erfasst"
    if name == "null":
        # Der unveränderte Referenztest prüft außerdem die Invalidierung
        # und 409 nach einer Datenänderung.
        assert len({v["version"] for v in versionen if v["version"]}) >= 2
    aktuell = {"basis": BASIS, "checkpoints": checkpoints, "versionen": versionen}
    pfad = FIXTURES / (name + ".json")
    if os.environ.get("VERMETRIS_Q5_GOLDEN_AUFZEICHNEN") == "ja":
        _aufnahme_erlaubt()
        pfad.write_text(json.dumps(aktuell, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return
    if not pfad.is_file():
        # Fail closed. Der Entwurf kann über CI aus unverändertem main die
        # synthetischen Kandidaten ausgeben; niemals automatisch übernehmen.
        print("Q5_GOLDEN_KANDIDAT:" + name + ":" + json.dumps(aktuell, ensure_ascii=True, separators=(",", ":")))
        pytest.fail("Golden-Sollwerte fehlen: zuerst auf unverändertem main aufzeichnen und prüfen.")
    soll = json.loads(pfad.read_text(encoding="utf-8"))
    assert soll["basis"] == BASIS
    assert checkpoints == soll["checkpoints"]
    # Normaler Golden-Test vergleicht keine konkreten Hashwerte.
    # Optionaler strikter Vorher/Nachher-Audit bei deterministischem Szenario.
    # In der CI (GitHub setzt CI=true) immer strikt: lokal fehlen den beteiligten
    # Modellen Abhängigkeiten bzw. Netz, die CI ist die einzige verlässliche Ausführung.
    if os.environ.get("VERMETRIS_Q5_GOLDEN_HASH_AUDIT") == "ja" or os.environ.get("CI") == "true":
        assert versionen == soll["versionen"], "Fingerprint gegenüber Basis verändert; begründen und prüfen"
