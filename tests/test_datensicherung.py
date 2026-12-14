"""Datensicherung über die Oberfläche (23.11.2026): Geheimnisablage, Wartungstor, Zeitplan, restic lokal und WebDAV."""
import base64
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from starlette.datastructures import State

from app import security
from app import db as datenbank
from app import main as anwendung
from app.db import make_engine
from app.models_auth import AuthFaktor, AuthTotpVorstufe, Benutzer
from app.models_extensions import SicherungEinstellung, SicherungLauf, SicherungZiel
from app.services import benutzer, geheim, sicherungs_auth, totp
from app.services import sicherung as s

SCHLUESSEL = "test-schluessel-fuer-die-geheimnisablage-0123456789"
TEST_PASSWORT = "TEST-Passwort-lang-genug-Admin"
RESTIC = shutil.which("restic") is not None
RCLONE = shutil.which("rclone") is not None
# Startet restic/rclone-Dienste und Sicherungsläufe: per xdist_group auf einem einzigen Worker.
pytestmark = pytest.mark.xdist_group(name="datensicherung")


def test_restic_cli_baut_sicherungsziel_in_eigenem_prozess():
    code = """
from argparse import Namespace
from scripts.sicherung_restic import _ziel

assert _ziel(Namespace(repo="/tmp/vermetris-test")).art == "repo"
"""
    lauf = subprocess.run(
        [sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[1],
        capture_output=True, text=True, check=False,
    )
    assert lauf.returncode == 0, lauf.stderr


@pytest.fixture()
def daten(tmp_path, monkeypatch):
    d = tmp_path / "daten"
    d.mkdir()
    monkeypatch.setenv("VERMETRIS_DATA_DIR", str(d))
    monkeypatch.setenv(geheim.SCHLUESSEL_ENV, SCHLUESSEL)
    return d


def test_geheimnisablage_verschluesselt(daten, monkeypatch):
    geheim.setzen("streng-geheim-123", "sicherung", "passwort")
    geheim.setzen("dav", "sicherung", "ziele", "3", "webdav_passwort")
    roh = (daten / "geheim" / "geheimnisse.bin").read_bytes()
    assert b"streng-geheim-123" not in roh and b"sicherung" not in roh
    assert oct((daten / "geheim" / "geheimnisse.bin").stat().st_mode & 0o777) == "0o600"
    assert geheim.holen("sicherung", "passwort") == "streng-geheim-123"
    geheim.setzen(None, "sicherung", "ziele", "3")
    assert geheim.holen("sicherung", "ziele", "3") is None
    monkeypatch.setenv(geheim.SCHLUESSEL_ENV, "ein-anderer-schluessel-mit-mehr-als-32-zeichen")
    with pytest.raises(geheim.GeheimFehler):
        geheim.holen("sicherung", "passwort")
    monkeypatch.setenv(geheim.SCHLUESSEL_ENV, "zu-kurz")
    assert not geheim.eingerichtet()
    with pytest.raises(geheim.GeheimFehler):
        geheim.setzen("x", "a")


def test_passwort_format():
    pw = s.passwort_erzeugen()
    assert len(pw) == 39 and pw.count("-") == 7 and set(pw.replace("-", "")) <= set(s.PASSWORT_ZEICHEN)
    assert s.passwort_erzeugen() != pw


def test_wartungstor_sperrt_nur_aendernde_anfragen(client):
    assert s.TOR.betreten()  # eine laufende Änderung
    s.TOR.verlassen()
    s.TOR._zu = True
    try:
        assert client.get("/immobilien/").status_code == 200
        r = client.post("/immobilien/", json={"name": "Tor", "adresse": "Weg"})
        assert r.status_code == 503 and "Datensicherung" in r.json()["detail"]
    finally:
        s.TOR._zu = False
    assert client.post("/immobilien/", json={"name": "Tor", "adresse": "Weg"}).status_code in (200, 201)


def test_zeitplan(db_session, daten):
    e = s.einstellung(db_session)
    e.aktiv, e.rhythmus, e.uhrzeit, e.geaendert_am = True, "taeglich", "03:15", datetime(2026, 11, 20, 12, 0)
    geheim.setzen("pw", "sicherung", "passwort")
    db_session.commit()
    assert s.letzter_termin(e, datetime(2026, 11, 23, 3, 14)) == datetime(2026, 11, 22, 3, 15)
    assert s.naechster_termin(e, datetime(2026, 11, 23, 3, 16)) == datetime(2026, 11, 24, 3, 15)
    assert s.sicherung_faellig(db_session, datetime(2026, 11, 20, 13, 0)) is False  # Termin lag vor dem Einschalten
    assert s.sicherung_faellig(db_session, datetime(2026, 11, 21, 3, 16)) is True
    db_session.add(SicherungLauf(art="sicherung", ausloeser="plan", gestartet_am=datetime(2026, 11, 21, 3, 16), status="ok"))
    db_session.commit()
    assert s.sicherung_faellig(db_session, datetime(2026, 11, 21, 23, 0)) is False
    assert s.sicherung_faellig(db_session, datetime(2026, 11, 23, 9, 0)) is True  # verpasst (Pi aus): einmal nachholen
    e.rhythmus, e.wochentag = "woechentlich", 6  # Sonntag
    assert s.letzter_termin(e, datetime(2026, 11, 25, 12, 0)) == datetime(2026, 11, 22, 3, 15)
    assert s.pruefung_faellig(db_session, datetime(2026, 11, 25)) is True


def test_zeitplan_in_ortszeit(monkeypatch):
    """Die eingestellte Uhrzeit meint die Ortszeit des Betriebs; Zeitpunkte sind naive UTC-Werte."""
    from types import SimpleNamespace

    from app import zeitbasis

    monkeypatch.setenv(zeitbasis.ZEITZONE_ENV, "Europe/Berlin")
    e = SimpleNamespace(rhythmus="taeglich", uhrzeit="03:15", wochentag=0)
    assert s.letzter_termin(e, datetime(2026, 11, 23, 2, 14)) == datetime(2026, 11, 22, 2, 15)  # Winterzeit, UTC+1
    assert s.letzter_termin(e, datetime(2026, 7, 1, 1, 16)) == datetime(2026, 7, 1, 1, 15)  # Sommerzeit, UTC+2
    assert s.naechster_termin(e, datetime(2026, 3, 28, 2, 16)) == datetime(2026, 3, 29, 1, 15)  # über die Umstellung


def test_api_ohne_schluessel(client, monkeypatch):
    monkeypatch.delenv(geheim.SCHLUESSEL_ENV, raising=False)
    st = client.get("/einstellungen/sicherung").json()
    assert st["geheim_eingerichtet"] is False and any("VERMETRIS_GEHEIM_SCHLUESSEL" in h for h in st["hinweise"])
    assert client.post("/einstellungen/sicherung/einrichten").status_code == 409
    assert client.post("/einstellungen/sicherung/ziele", json={"name": "x", "art": "lokal", "pfad": "/tmp"}).status_code == 409


def test_ziele_pruefen(client, daten, tmp_path):
    ziel = tmp_path / "usb"
    ziel.mkdir()
    def anlegen(**w):
        return client.post("/einstellungen/sicherung/ziele", json={"name": "Z", **w})
    assert anlegen(art="lokal", pfad="relativ").status_code == 422
    assert anlegen(art="lokal", pfad=str(daten / "x")).status_code == 422
    assert anlegen(art="lokal", pfad=str(tmp_path / "gibtsnicht")).status_code == 422
    assert anlegen(art="webdav", pfad="v", url="http://cloud.example.de/dav/").status_code == 422
    assert anlegen(art="webdav", pfad="v", url="https://u:p@cloud.example.de/dav/").status_code == 422
    assert anlegen(art="webdav", pfad="../x", url="https://cloud.example.de/dav/").status_code == 422
    r = anlegen(art="webdav", pfad="vermetris", url="https://cloud.example.de/dav/", benutzer="ich", webdav_passwort="dav-geheim-987")
    assert r.status_code == 201 and r.json()["passwort_hinterlegt"] is True
    r = anlegen(art="lokal", pfad=str(ziel))
    assert r.status_code == 201 and r.json()["anzeige"] == str(ziel / "vermetris")
    assert client.post("/einstellungen/sicherung/einrichten").json()["ok"] is True
    st = client.get("/einstellungen/sicherung")
    assert st.status_code == 200 and "dav-geheim-987" not in st.text and s.passwort() not in st.text
    assert st.json()["passwort_vorhanden"] is True and any("Notfallblatt" in h for h in st.json()["hinweise"])
    pdf = client.post("/einstellungen/sicherung/notfallblatt", json={"passwort": "TEST-Passwort-lang-genug-Admin"})
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert not any("Notfallblatt" in h for h in client.get("/einstellungen/sicherung").json()["hinweise"])


def test_vorhandenes_passwort_uebernehmen(client, daten):
    assert client.post("/einstellungen/sicherung/einrichten", json={"vorhandenes_passwort": "kurz"}).status_code == 422
    r = client.post("/einstellungen/sicherung/einrichten", json={"vorhandenes_passwort": "ABCD-EFGH-JKLM-NPQR-STUV-WXYZ-2345-6789"})
    assert r.status_code == 200 and "übernommen" in r.json()["meldung"]
    assert s.passwort() == "ABCD-EFGH-JKLM-NPQR-STUV-WXYZ-2345-6789"
    # ein gespeichertes Passwort wird nie überschrieben
    assert "bereits" in client.post("/einstellungen/sicherung/einrichten").json()["meldung"]
    assert s.passwort() == "ABCD-EFGH-JKLM-NPQR-STUV-WXYZ-2345-6789"


def test_einstellung_speichern(client, daten):
    r = client.put("/einstellungen/sicherung", json={"aktiv": True, "rhythmus": "woechentlich", "uhrzeit": "02:30", "wochentag": 0,
                                                     "behalten_taeglich": 7, "behalten_woechentlich": 4, "behalten_monatlich": 12,
                                                     "pruefen_tage": 30})
    assert r.status_code == 200 and r.json()["einstellung"]["rhythmus"] == "woechentlich" and r.json()["naechster_termin"]
    assert client.put("/einstellungen/sicherung", json={"aktiv": True, "rhythmus": "taeglich", "uhrzeit": "25:00", "wochentag": 0,
                                                        "behalten_taeglich": 7, "behalten_woechentlich": 4, "behalten_monatlich": 12,
                                                        "pruefen_tage": 30}).status_code == 422


def _ablauf(db_session, ziel: SicherungZiel, tmp_path: Path):
    s.einrichten(db_session)
    db_session.add(ziel)
    db_session.commit()
    assert "angelegt" in s.verbinden(db_session, ziel)
    db_session.commit()
    assert "Passwort passt" in s.verbinden(db_session, ziel)
    erg = s.sichern(db_session)
    assert (erg.ok, erg.fehler) == (1, 0), erg.meldungen
    lauf = db_session.query(SicherungLauf).filter(SicherungLauf.art == "sicherung").one()
    assert lauf.status == "ok" and lauf.snapshot
    assert not (s.arbeitsordner() / "stand").exists()
    erg = s.pruefen(db_session)
    assert erg.ok == 1, db_session.query(SicherungLauf).filter(SicherungLauf.art == "pruefung").one().meldung
    wieder = tmp_path / "wieder"
    m = s.wiederherstellen(ziel, s.passwort(), wieder)
    assert (wieder / "vermetris.db").is_file() and (wieder / "dokumente").is_dir() and m["alembic_revision"]
    with pytest.raises(s.SicherungsFehler):
        s.wiederherstellen(ziel, s.passwort(), wieder)  # nie überschreiben
    with pytest.raises(s.SicherungsFehler):
        s.wiederherstellen(ziel, "falsches-passwort", tmp_path / "wieder2")


@pytest.mark.skipif(not RESTIC, reason="restic nicht installiert")
def test_sicherung_lokal(db_session, daten, tmp_path):
    (Path(os.environ["VERMETRIS_DOCUMENTS_DIR"]) / "test-sicherung.txt").write_text("Beleg", encoding="utf-8")
    ziel_ordner = tmp_path / "usb"
    ziel_ordner.mkdir()
    z = SicherungZiel(name="USB", art="lokal", pfad=str(ziel_ordner), aktiv=True, http_erlaubt=False, angelegt_am=datetime.now())
    _ablauf(db_session, z, tmp_path)
    assert (tmp_path / "wieder" / "dokumente" / "test-sicherung.txt").read_text(encoding="utf-8") == "Beleg"
    assert not (daten / "geheim").is_relative_to(ziel_ordner)
    # anderes Passwort für ein vorhandenes Repository wird erkannt
    geheim.setzen(s.passwort_erzeugen(), "sicherung", "passwort")
    with pytest.raises(s.SicherungsFehler, match="anderen Passwort"):
        s.verbinden(db_session, z)


def _freier_port() -> int:
    with socket.socket() as so:
        so.bind(("127.0.0.1", 0))
        return so.getsockname()[1]


@pytest.mark.skipif(not (RESTIC and RCLONE), reason="restic/rclone nicht installiert")
def test_sicherung_webdav(db_session, daten, tmp_path):
    port = _freier_port()
    server_ordner = tmp_path / "dav"
    server_ordner.mkdir()
    env = {**os.environ, "RCLONE_CONFIG": str(tmp_path / "leer.conf")}
    server = subprocess.Popen(["rclone", "serve", "webdav", str(server_ordner), "--addr", f"127.0.0.1:{port}", "--user", "nutzer",
                               "--pass", "dav-pass-123"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.1)
        z = SicherungZiel(name="Nextcloud", art="webdav", pfad="vermetris-sicherung", url=f"http://127.0.0.1:{port}/", benutzer="nutzer",
                          anbieter="other", http_erlaubt=True, aktiv=True, angelegt_am=datetime.now())
        db_session.add(z)
        db_session.commit()
        geheim.setzen("dav-pass-123", "sicherung", "ziele", str(z.id), "webdav_passwort")
        _ablauf(db_session, z, tmp_path)
        assert (server_ordner / "vermetris-sicherung" / "config").is_file()
        # falsches WebDAV-Passwort: verständlicher Fehler, kein Klartext im Protokoll
        geheim.setzen("falsch-falsch", "sicherung", "ziele", str(z.id), "webdav_passwort")
        erg = s.sichern(db_session)
        assert erg.fehler == 1
        assert all("falsch-falsch" not in (l.meldung or "") for l in db_session.query(SicherungLauf).all())
    finally:
        server.terminate()
        server.wait(timeout=10)


def test_abgebrochene_laeufe(db_session, daten):
    db_session.add(SicherungLauf(art="sicherung", ausloeser="plan", gestartet_am=datetime.now(), status="laeuft"))
    db_session.commit()
    s.abgebrochene_markieren(db_session)
    assert db_session.query(SicherungLauf).one().status == "abgebrochen"


def test_einstellung_get_schreibt_nicht(client, db_session):
    client.get("/einstellungen/sicherung")
    assert db_session.query(SicherungEinstellung).count() == 0


SMB_BASIS = dict(pfad="vermetris", url="nas.local", port=445, freigabe="sicherung", benutzer="nutzer",
                 smb_passwort="TEST-smb-geheim-123")


def test_ziele_pruefen_smb(client, daten):
    def anlegen(**w):
        return client.post("/einstellungen/sicherung/ziele", json={"name": "NAS", "art": "smb", **w})
    # ungültige Eingaben
    assert anlegen(**{**SMB_BASIS, "url": "https://nas.local/falsch"}).status_code == 422
    assert anlegen(**{**SMB_BASIS, "url": "nas..local"}).status_code == 422
    assert anlegen(**{**SMB_BASIS, "url": ""}).status_code == 422
    assert anlegen(**{**SMB_BASIS, "url": "na\ts.local"}).status_code == 422
    assert anlegen(**{**SMB_BASIS, "port": 0}).status_code == 422
    assert anlegen(**{**SMB_BASIS, "port": 70000}).status_code == 422
    assert anlegen(**{**SMB_BASIS, "freigabe": "../etc"}).status_code == 422
    assert anlegen(**{**SMB_BASIS, "freigabe": ""}).status_code == 422
    assert anlegen(**{**SMB_BASIS, "benutzer": "  "}).status_code == 422
    assert anlegen(**{**SMB_BASIS, "smb_domaene": "bad;dom"}).status_code == 422
    assert anlegen(**{**SMB_BASIS, "pfad": "../x"}).status_code == 422
    assert anlegen(**{**SMB_BASIS, "pfad": "a\x01b"}).status_code == 422
    # gültig: privater Name und private Adressen ohne Hinweis
    r = anlegen(**SMB_BASIS)
    assert r.status_code == 201, r.text
    z = r.json()
    assert z["passwort_hinterlegt"] is True and z["hinweis"] is None
    assert z["anzeige"] == "smb://nutzer@nas.local:445/sicherung/vermetris"
    assert "TEST-smb-geheim-123" not in r.text
    for server in ("192.168.1.10", "10.0.0.5", "fd00::10", "nas.lan"):
        r = anlegen(**{**SMB_BASIS, "url": server})
        assert r.status_code == 201 and r.json()["hinweis"] is None, server
    # öffentliche Adresse bzw. öffentlicher Name: Hinweis, aber kein Fehler
    for server in ("nas.example.com", "8.8.8.8"):
        r = anlegen(**{**SMB_BASIS, "url": server})
        assert r.status_code == 201 and "eigenen Netz" in r.json()["hinweis"], server
    # Passwort liegt verschlüsselt in der Ablage und taucht in keiner API-Antwort auf
    roh = (daten / "geheim" / "geheimnisse.bin").read_bytes()
    assert b"TEST-smb-geheim-123" not in roh
    st = client.get("/einstellungen/sicherung")
    assert st.status_code == 200 and "TEST-smb-geheim-123" not in st.text
    # Ändern ohne neues Passwort: hinterlegtes Passwort bleibt erhalten
    ziel_id = z["id"]
    r = client.put(f"/einstellungen/sicherung/ziele/{ziel_id}", json={"art": "smb", **SMB_BASIS, "smb_passwort": None, "name": "NAS neu"})
    assert r.status_code == 200 and r.json()["passwort_hinterlegt"] is True and r.json()["name"] == "NAS neu"
    assert geheim.holen("sicherung", "ziele", str(ziel_id), "smb_passwort") == "TEST-smb-geheim-123"


def test_smb_server_hinweis_einheiten():
    assert s.smb_server_hinweis("192.168.1.10") is None
    assert s.smb_server_hinweis("172.16.0.1") is None
    assert s.smb_server_hinweis("169.254.10.10") is None
    assert s.smb_server_hinweis("fd00::1") is None
    assert s.smb_server_hinweis("fe80::1") is None
    assert s.smb_server_hinweis("nas.local") is None
    assert s.smb_server_hinweis("nas") is None
    assert s.smb_server_hinweis("nas.example.com") == s.SMB_HINWEIS_OEFFENTLICH
    assert s.smb_server_hinweis("8.8.8.8") == s.SMB_HINWEIS_OEFFENTLICH
    assert s.smb_server_hinweis("") is None or s.smb_server_hinweis("") == s.SMB_HINWEIS_OEFFENTLICH  # leer wird in ziel_pruefen abgefangen


def test_smb_fehler_uebersetzung():
    assert "Anmeldung" in s._smb_fehler("Failed to list: STATUS_LOGON_FAILURE: The attempted logon is invalid")
    assert "Anmeldung" in s._smb_fehler("... access denied ...")
    assert "Freigabe nicht gefunden" in s._smb_fehler("... STATUS_BAD_NETWORK_NAME: The network name cannot be found")
    assert "nicht erreichbar" in s._smb_fehler("... dial tcp 192.0.2.1:445: connect: connection refused")
    assert "nicht erreichbar" in s._smb_fehler("... i/o timeout")
    assert s._smb_fehler("etwas anderes") == "etwas anderes"


def test_smb_fehler_namensaufloesung_und_protokoll():
    # synthetische rclone-Ausgaben: Name im Container nicht auflösbar (Bonjour/.local, NetBIOS)
    for ausgabe in ("lookup nas.local on 10.0.0.1:53: no such host",
                    "dial tcp: lookup nas.local: no such host",
                    "dial tcp: lookup NAS: no such host",
                    "read tcp ...: read: server misbehaving"):
        m = s._smb_fehler(ausgabe, "nas.local")
        assert "nicht auflösen" in m and "nas.local" in m and "IP-Adresse" in m, ausgabe
        assert "nicht erreichbar" not in m, ausgabe  # eigener Hinweis statt generischem
    m = s._smb_fehler("lookup nas.local: no such host")  # ohne Server: generischer Satz
    assert "Servername" in m and "nicht auflösen" in m
    # Protokollfehler beim Aushandeln (z. B. NAS bietet nur SMB1)
    for ausgabe in ("smb: negotiate protocol failed: NT_STATUS_NOT_SUPPORTED",
                    "failed to connect: protocol negotiation failed",
                    "read: connection reset: negotiate error"):
        assert "SMB2/SMB3" in s._smb_fehler(ausgabe, "192.0.2.10"), ausgabe


def _smb_ziel(db_session) -> SicherungZiel:
    z = SicherungZiel(name="NAS", art="smb", pfad="vermetris", url="nas.local", port=445, freigabe="sicherung",
                      benutzer="nutzer", smb_domaene="WORKGROUP", http_erlaubt=False, aktiv=True, angelegt_am=datetime.now())
    db_session.add(z)
    db_session.commit()
    return z


def test_smb_umgebung_nur_obscured(monkeypatch, db_session, daten):
    z = _smb_ziel(db_session)
    geheim.setzen("TEST-smb-passwort-456", "sicherung", "ziele", str(z.id), "smb_passwort")
    aufrufe = []

    class R:
        returncode = 0
        stdout = ""
        stderr = ""

    monkeypatch.setattr(s.subprocess, "run", lambda args, **kw: aufrufe.append((args, kw)) or R())
    monkeypatch.setattr(s.shutil, "which", lambda p: f"/usr/bin/{p}")
    monkeypatch.setattr(s, "_obscure", lambda v: "OBSCURED-" + v[::-1])
    s._restic(z, "sicherungspw", ["cat", "config"])
    args, kw = aufrufe[0]
    env = kw["env"]
    assert args[:2] == ["restic", "cat"]  # Zugangsdaten nie in Kommandozeilenargumenten
    assert env["RCLONE_CONFIG_VMZIEL_TYPE"] == "smb"
    assert env["RCLONE_CONFIG_VMZIEL_HOST"] == "nas.local"
    assert env["RCLONE_CONFIG_VMZIEL_PORT"] == "445"
    assert env["RCLONE_CONFIG_VMZIEL_USER"] == "nutzer"
    assert env["RCLONE_CONFIG_VMZIEL_DOMAIN"] == "WORKGROUP"
    assert env["RCLONE_CONFIG_VMZIEL_PASS"] == "OBSCURED-654-trowssap-bms-TSET"
    assert env["RESTIC_REPOSITORY"] == "rclone:vmziel:sicherung/vermetris/vermetris"
    for v in list(args) + list(env.values()):
        assert "TEST-smb-passwort-456" not in str(v)  # SMB-Passwort nirgends (nur obscured)
    for v in args:
        assert "sicherungspw" not in str(v)  # restic-Passwort nur in der Umgebung, nie in Argumenten


def test_smb_fehler_im_protokoll_uebersetzt_und_ohne_passwort(monkeypatch, db_session, daten):
    z = _smb_ziel(db_session)
    geheim.setzen("TEST-smb-geheim-789", "sicherung", "ziele", str(z.id), "smb_passwort")

    class R:
        returncode = 1
        stdout = ""
        stderr = "Fatal: unable to open repository: STATUS_LOGON_FAILURE; details: TEST-smb-geheim-789"

    monkeypatch.setattr(s.subprocess, "run", lambda *a, **k: R())
    monkeypatch.setattr(s.shutil, "which", lambda p: f"/usr/bin/{p}")
    monkeypatch.setattr(s, "_obscure", lambda v: "OBSC")
    with pytest.raises(s.ResticFehler) as ei:
        s._restic(z, "pw", ["cat", "config"])
    assert "Anmeldung" in ei.value.text
    assert "TEST-smb-geheim-789" not in ei.value.text
    # Namensauflösung: Servername aus dem Ziel landet in der Meldung, nie das Passwort
    class R2:
        returncode = 1
        stdout = ""
        stderr = "dial tcp: lookup nas.local: no such host; pass TEST-smb-geheim-789"
    monkeypatch.setattr(s.subprocess, "run", lambda *a, **k: R2())
    with pytest.raises(s.ResticFehler) as ei:
        s._restic(z, "pw", ["cat", "config"])
    assert "nas.local" in ei.value.text and "nicht auflösen" in ei.value.text
    assert "TEST-smb-geheim-789" not in ei.value.text


def test_lokaler_ordner_docker_hinweis():
    with pytest.raises(s.SicherungsFehler, match="Netzwerkfreigabe"):
        s.ziel_pruefen("lokal", "/vermetris-test-gibt-es-nicht", None, False)


def test_smb_cli_repositorium_gleich_oberflaeche():
    from argparse import Namespace
    from scripts.sicherung_restic import _ziel
    # Ziel wie aus der Oberfläche (Standard-Unterordner vermetris-sicherung)
    ui = SicherungZiel(name="NAS", art="smb", pfad="vermetris-sicherung", url="nas.local", port=445, freigabe="sicherung",
                       benutzer="nutzer", smb_domaene="WORKGROUP", http_erlaubt=False, aktiv=True, angelegt_am=datetime.now())
    args = Namespace(repo=None, webdav_url=None, webdav_ordner=None, anbieter="nextcloud", smb_server="nas.local",
                     smb_port=445, smb_freigabe="sicherung", smb_ordner="vermetris-sicherung", smb_benutzer="nutzer",
                     smb_domaene="WORKGROUP")
    cli = _ziel(args)
    assert s._repository(ui) == s._repository(cli) == "rclone:vmziel:sicherung/vermetris-sicherung/vermetris"
    # Anzeige enthält alle Restore-Angaben außer dem Passwort
    anzeige = s.ziel_anzeige(ui)
    for teil in ("nas.local", "445", "sicherung", "vermetris-sicherung", "nutzer", "WORKGROUP"):
        assert teil in anzeige
    # ohne --smb-ordner: Fehlermeldung
    with pytest.raises(s.SicherungsFehler, match="--smb-ordner"):
        _ziel(Namespace(**{**vars(args), "smb_ordner": None}))


def test_artwechsel_entfernt_altes_passwort(client, daten):
    r = client.post("/einstellungen/sicherung/ziele", json={"name": "Z", "art": "webdav", "pfad": "vermetris",
                                                            "url": "https://cloud.example.de/dav/", "benutzer": "ich",
                                                            "webdav_passwort": "TEST-dav-geheim-1"})
    assert r.status_code == 201 and r.json()["passwort_hinterlegt"] is True
    zid = r.json()["id"]
    # Wechsel webdav -> smb: WebDAV-Passwort wird entfernt, passwort_hinterlegt bezieht sich nur auf die neue Art
    r = client.put(f"/einstellungen/sicherung/ziele/{zid}", json={"name": "Z", "art": "smb", "pfad": "vermetris-sicherung",
                                                                  "url": "nas.local", "port": 445, "freigabe": "sicherung", "benutzer": "nutzer"})
    assert r.status_code == 200 and r.json()["passwort_hinterlegt"] is False
    assert geheim.holen("sicherung", "ziele", str(zid), "webdav_passwort") is None
    # smb-Passwort setzen, dann Wechsel smb -> webdav: SMB-Passwort wird entfernt
    r = client.put(f"/einstellungen/sicherung/ziele/{zid}", json={"name": "Z", "art": "smb", "pfad": "vermetris-sicherung",
                                                                  "url": "nas.local", "port": 445, "freigabe": "sicherung", "benutzer": "nutzer",
                                                                  "smb_passwort": "TEST-smb-geheim-2"})
    assert r.status_code == 200 and r.json()["passwort_hinterlegt"] is True
    r = client.put(f"/einstellungen/sicherung/ziele/{zid}", json={"name": "Z", "art": "webdav", "pfad": "vermetris",
                                                                  "url": "https://cloud.example.de/dav/", "benutzer": "ich",
                                                                  "webdav_passwort": "TEST-dav-geheim-3"})
    assert r.status_code == 200 and r.json()["passwort_hinterlegt"] is True
    assert geheim.holen("sicherung", "ziele", str(zid), "smb_passwort") is None
    assert geheim.holen("sicherung", "ziele", str(zid), "webdav_passwort") == "TEST-dav-geheim-3"
    st = client.get("/einstellungen/sicherung")
    assert "TEST-dav-geheim-3" not in st.text and "TEST-smb-geheim-2" not in st.text


def test_systeminfo(client):
    r = client.get("/einstellungen/system")
    assert r.status_code == 200 and "werkzeuge" in r.json()


def test_systeminfo_version_und_commit(client, monkeypatch):
    # Version und Commit kommen aus den Build-Umgebungsvariablen (Dockerfile ARG/ENV).
    monkeypatch.setenv("VERMETRIS_VERSION", "0.1.0")
    monkeypatch.setenv("VERMETRIS_COMMIT", "abc1234")
    r = client.get("/einstellungen/system")
    assert r.status_code == 200
    assert r.json()["version"] == "0.1.0"
    assert r.json()["commit"] == "abc1234"


@pytest.fixture
def totp_sicherungsstand(client, db_session, daten, tmp_path, monkeypatch):
    jetzt = datetime(2026, 11, 27, 15)
    monkeypatch.setattr(security, "utc_now", lambda: jetzt)
    db_pfad = Path(db_session.get_bind().url.database)
    monkeypatch.setenv("VERMETRIS_DATABASE_URL", f"sqlite:///{db_pfad}")
    db_session.connection().exec_driver_sql("CREATE TABLE alembic_version (version_num TEXT NOT NULL)")
    head = ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
    db_session.connection().exec_driver_sql("INSERT INTO alembic_version VALUES (?)", (head,))
    db_session.commit()
    sitzungsschluessel = base64.urlsafe_b64encode(bytes(range(32))).decode().rstrip("=")
    ablage_schluessel = base64.urlsafe_b64encode(bytes(range(32, 64))).decode().rstrip("=")
    monkeypatch.setenv("VERMETRIS_SESSION_SECRET", sitzungsschluessel)
    monkeypatch.setenv(geheim.SCHLUESSEL_ENV, ablage_schluessel)
    client.cookies.clear()
    login = client.post("/auth/login", json={"benutzername": "TEST-Admin", "passwort": TEST_PASSWORT})
    assert login.status_code == 200
    client.headers["X-Vermetris-CSRF"] = login.json()["csrf_token"]
    setup = client.post("/auth/totp/einrichtung", json={"passwort": TEST_PASSWORT})
    assert setup.status_code == 201
    geheimnis = base64.b32decode(setup.json()["schluessel"])
    aktivierung = client.post("/auth/totp/bestaetigung", json={"code": totp.zeitcode(geheimnis, totp._schritt(jetzt))})
    assert aktivierung.status_code == 200
    cookie = client.cookies[security.COOKIE_NAME]
    konto = db_session.scalar(select(Benutzer))
    zweites = benutzer.anlegen(db_session, "TEST-Backup-Konto", "TEST-Backup-Konto")
    reset, _ = benutzer.ruecksetzung_erteilen(db_session, zweites, konto.id)
    # Eine offene Ersteinrichtung und ein noch unbestätigter Ersatz gehören nicht zur Schlüsselkopie.
    totp.einrichtung_beginnen(db_session, zweites.id, "TEST-Vorbereitung")
    ersatz = totp.vorstufe_beginnen(db_session, konto.id, ersatz=True)
    db_session.commit()
    geheim.setzen("TEST-Backup-Passwort", "sicherung", "passwort")
    geheim.setzen("TEST-Webdav-Passwort", "sicherung", "ziele", "1", "webdav_passwort")
    geheim.setzen("TEST-Genesis-Token", "genesis", "token")
    dokumente = tmp_path / "dokumente"
    dokumente.mkdir()
    (dokumente / "TEST-Beleg.txt").write_text("TEST-Beleg", encoding="utf-8")
    monkeypatch.setenv("VERMETRIS_DOCUMENTS_DIR", str(dokumente))
    (daten / ".env").write_text("TEST-Geheimnis-Konfiguration", encoding="utf-8")
    return db_pfad, dokumente, konto.id, geheimnis, cookie, reset, ersatz, aktivierung.json()["wiederherstellungscodes"], jetzt


@pytest.mark.parametrize("mit_restic", [False, pytest.param(True, marks=pytest.mark.skipif(not RESTIC, reason="restic nicht installiert"))])
def test_totp_sicherung_und_restore_mit_aktiven_faktoren(totp_sicherungsstand, tmp_path, monkeypatch, mit_restic):
    db_pfad, _, konto_id, schluessel, cookie, reset, ersatz, alte_codes, jetzt = totp_sicherungsstand
    stand = tmp_path / "stand"
    manifest = s.momentaufnahme(stand)
    datei = stand / sicherungs_auth.TOTP_DATEI
    assert set(manifest["eintraege"]) == {"database.sqlite3", "documents/TEST-Beleg.txt", "geheim/geheimnisse.bin"}
    auszug = geheim.aus_datei_lesen(datei)
    assert set(auszug) == {"auth-totp-versionen"}
    assert set(auszug["auth-totp-versionen"]) == {str(konto_id)}
    wert, = auszug["auth-totp-versionen"][str(konto_id)].values()
    assert base64.b32decode(wert) == schluessel
    assert wert.encode() not in datei.read_bytes() and ersatz.schluessel.encode() not in datei.read_bytes()
    assert datei.stat().st_mode & 0o777 == 0o600

    ziel = SicherungZiel(name="TEST-Ziel", art="repo", pfad=str(tmp_path / "repository"))
    if mit_restic:
        s._restic(ziel, "TEST-Passwort", ["init"])
        s._restic(ziel, "TEST-Passwort", ["backup", "--host", s.RESTIC_HOST, "--tag", s.RESTIC_TAG, str(stand)])
    else:
        def test_restore(*args, **kwargs):
            befehl = args[2]
            shutil.copytree(stand, befehl[befehl.index("--target") + 1], dirs_exist_ok=True)

        monkeypatch.setattr(s, "_restic", test_restore)

    with monkeypatch.context() as m:
        m.setenv(geheim.SCHLUESSEL_ENV, "TEST-Abweichender-Schluessel-nur-fuer-die-Probe")
        with pytest.raises(s.SicherungsFehler, match="passt nicht"):
            s.wiederherstellen(ziel, "TEST-Passwort", tmp_path / "falsch")
        assert not list((tmp_path / "falsch").iterdir())
    richtig = tmp_path / "richtig"
    s.wiederherstellen(ziel, "TEST-Passwort", richtig)
    assert (richtig / "dokumente" / "TEST-Beleg.txt").read_text() == "TEST-Beleg"
    monkeypatch.setenv("VERMETRIS_DATA_DIR", str(richtig))
    assert geheim.lesen() == auszug
    engine = make_engine(f"sqlite:///{richtig / 'vermetris.db'}")
    try:
        with Session(engine) as db:
            assert security.sitzung_lesen(db, cookie) is None
            assert not benutzer.ruecksetzung_einloesen(db, reset, "TEST-Neues-Backup-Passwort")
            assert totp.vorstufe_lesen(db, ersatz.token) is None
            assert db.scalar(select(AuthTotpVorstufe.benutzer_id)) is None
            assert totp.verfuegbare_codes(db, konto_id) == 0
            assert [f.benutzer_id for f in db.scalars(select(AuthFaktor))] == [konto_id]
            passwort = "TEST-Passwort-lang-genug-Admin"
            def anmelden(code):
                return benutzer.login(db, "test-admin", passwort, None, "TEST", code)

            assert anmelden(alte_codes[0]) is None
            assert anmelden(totp.zeitcode(schluessel, totp._schritt(jetzt) + 1)) is None
            monkeypatch.setattr(security, "utc_now", lambda: jetzt + timedelta(minutes=1))
            assert anmelden(totp.zeitcode(schluessel, totp._schritt(security.utc_now()))) is not None
    finally:
        engine.dispose()
    with closing(sqlite3.connect(db_pfad)) as quelle:
        assert quelle.execute("SELECT count(*) FROM auth_wiederherstellungscodes WHERE verbraucht_am IS NULL").fetchone() == (8,)
        assert quelle.execute("SELECT count(*) FROM konto_ruecksetzungen WHERE widerrufen_am IS NULL").fetchone() == (1,)


def test_oeffentliche_anmeldung_und_neue_codes_nach_restore(totp_sicherungsstand, tmp_path, monkeypatch):
    _, _, _, schluessel, cookie, reset, ersatz, alte_codes, jetzt = totp_sicherungsstand
    stand = tmp_path / "stand"
    ziel = tmp_path / "wiederhergestellt"
    s.momentaufnahme(stand)

    def restore_dateien(_ziel, _passwort, args, **_optionen):
        shutil.copytree(stand, args[args.index("--target") + 1], dirs_exist_ok=True)

    monkeypatch.setattr(s, "_restic", restore_dateien)
    s.wiederherstellen(SicherungZiel(name="TEST-Repository", art="repo", pfad="TEST"), "TEST-Passwort", ziel)

    origin = "https://vermetris.example.invalid"
    db_url = f"sqlite:///{ziel / 'vermetris.db'}"
    engine = make_engine(db_url)
    app = anwendung.app
    factory = sessionmaker(bind=engine, autoflush=False)
    try:
        with monkeypatch.context() as oeffentlich:
            for name, wert in {
                "VERMETRIS_OEFFENTLICH": "true",
                "VERMETRIS_COOKIE_SECURE": "true",
                "VERMETRIS_OEFFENTLICHE_ORIGIN": origin,
                "VERMETRIS_TRUSTED_PROXIES": "192.0.2.3",
                "VERMETRIS_DATA_DIR": str(ziel),
                "VERMETRIS_DATABASE_URL": db_url,
                "VERMETRIS_DOCUMENTS_DIR": str(ziel / "dokumente"),
            }.items():
                oeffentlich.setenv(name, wert)
            oeffentlich.setattr(datenbank, "engine", engine)
            oeffentlich.setattr(datenbank, "SessionLocal", factory)
            oeffentlich.setattr(anwendung, "SessionLocal", factory)
            oeffentlich.setattr(app, "state", State({"auth_session_factory": factory}))
            oeffentlich.delitem(app.dependency_overrides, datenbank.get_db)
            with TestClient(app, base_url=origin, client=("192.0.2.3", 12345),
                            headers={"X-Forwarded-Proto": "https", "Origin": origin}) as proxy:
                proxy.cookies.set(security.COOKIE_NAME, cookie)
                assert proxy.get("/immobilien/").status_code == 401
                proxy.cookies.clear()
                login = {"benutzername": "TEST-Admin", "passwort": TEST_PASSWORT}
                assert proxy.post("/auth/login", json=login).status_code == 401
                assert proxy.post("/auth/login", json={**login, "zweiter_faktor": alte_codes[0]}).status_code == 401
                assert proxy.post("/auth/ruecksetzung", json={
                    "token": reset, "neues_passwort": "TEST-Neues-Backup-Passwort",
                }).status_code == 400
                assert proxy.post("/auth/totp/anmeldung-bestaetigen", json={
                    "token": ersatz.token, "code": "000000",
                }).status_code == 401

                neu = jetzt + timedelta(minutes=1)
                oeffentlich.setattr(security, "utc_now", lambda: neu)
                code = totp.zeitcode(schluessel, totp._schritt(neu))
                angemeldet = proxy.post("/auth/login", json={**login, "zweiter_faktor": code})
                assert angemeldet.status_code == 200
                assert proxy.get("/immobilien/").status_code == 200
                assert proxy.get("/auth/totp").json()["verfuegbare_codes"] == 0
                pfad = "/auth/totp/wiederherstellungscodes"
                neuer_code = {"passwort": TEST_PASSWORT, "code": totp.zeitcode(schluessel, totp._schritt(neu) + 1)}
                assert proxy.post(pfad, json=neuer_code).status_code == 403
                csrf = {"X-Vermetris-CSRF": angemeldet.json()["csrf_token"]}
                erneuert = proxy.post(pfad, json=neuer_code, headers=csrf)
                assert erneuert.status_code == 200 and erneuert.headers["cache-control"] == "no-store"
                assert len(set(erneuert.json()["wiederherstellungscodes"])) == 8
                assert proxy.get("/auth/totp").json()["verfuegbare_codes"] == 8
                assert proxy.post(pfad, json=neuer_code, headers=csrf).status_code == 422
    finally:
        engine.dispose()


def test_altformat_mit_totp_braucht_passende_separate_datei(totp_sicherungsstand, tmp_path):
    stand = tmp_path / "stand"
    manifest = s.momentaufnahme(stand)
    (stand / sicherungs_auth.TOTP_DATEI).unlink()
    (stand / sicherungs_auth.TOTP_DATEI.parent).rmdir()
    manifest["format"] = 1
    del manifest["eintraege"]["geheim/geheimnisse.bin"]
    (stand / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(s.SicherungsFehler, match="fehlt"):
        s.stand_pruefen(stand)
    assert s.stand_pruefen(stand, totp_ablage=geheim.datei()) == manifest
