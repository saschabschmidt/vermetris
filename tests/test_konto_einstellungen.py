"""Benutzer-Einstellungen unter /konto/einstellungen (03.12.2026): eigenes Konto, Validierung, Kaskade."""

from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app import security
from app.main import app
from app.models_auth import AuthZustand, Benutzer, BenutzerEinstellung, BenutzerRolle, Rolle
from app.services import benutzer

PASSWORT = "TEST-Passwort-lang-genug-Admin"
ZWEITES_PASSWORT = "TEST-Passwort-zweites-Konto-lang"
SCHLUESSEL = "seite.objekt.bloecke"
WERT = {"reihenfolge": ["einheiten", "erwerbe", "bilder"], "eingeklappt": ["bilder"]}


def _anmelden(client, login, passwort):
    antwort = client.post("/auth/login", json={"benutzername": login, "passwort": passwort})
    assert antwort.status_code == 200, antwort.text
    return {"X-Vermetris-CSRF": antwort.json()["csrf_token"]}


def test_eigene_einstellung_speichern_und_lesen(client):
    assert client.get(f"/konto/einstellungen/{SCHLUESSEL}").json() is None
    antwort = client.put(f"/konto/einstellungen/{SCHLUESSEL}", json=WERT)
    assert antwort.status_code == 200, antwort.text
    assert antwort.json() == {"schluessel": SCHLUESSEL, "wert": WERT}
    gelesen = client.get(f"/konto/einstellungen/{SCHLUESSEL}")
    assert gelesen.status_code == 200
    assert gelesen.json()["wert"] == WERT
    # Überschreiben aktualisiert denselben Datensatz (unique benutzer_id + schluessel)
    neu = {"reihenfolge": ["erwerbe"], "eingeklappt": []}
    assert client.put(f"/konto/einstellungen/{SCHLUESSEL}", json=neu).status_code == 200
    assert client.get(f"/konto/einstellungen/{SCHLUESSEL}").json()["wert"] == neu


def test_fremdes_konto_sieht_nur_eigene_einstellungen(client, auth_unangemeldet, db_session):
    benutzer.anlegen(db_session, "TEST-Zweites", "TEST-Zweites", passwort_hash=security.password_hash(ZWEITES_PASSWORT))
    db_session.commit()
    assert client.put(f"/konto/einstellungen/{SCHLUESSEL}", json=WERT).status_code == 200
    # Zweiter angemeldeter Client: sieht nichts von der Einstellung des Admins, legt eine eigene an.
    with TestClient(app) as zweiter:
        zweites_csrf = _anmelden(zweiter, "TEST-Zweites", ZWEITES_PASSWORT)
        assert zweiter.get(f"/konto/einstellungen/{SCHLUESSEL}").json() is None
        eigenes = {"reihenfolge": ["bilder"], "eingeklappt": ["bilder"]}
        assert zweiter.put(f"/konto/einstellungen/{SCHLUESSEL}", json=eigenes, headers=zweites_csrf).status_code == 200
        assert zweiter.get(f"/konto/einstellungen/{SCHLUESSEL}").json()["wert"] == eigenes
    # Der Admin-Datensatz ist unverändert.
    assert client.get(f"/konto/einstellungen/{SCHLUESSEL}").json()["wert"] == WERT


def test_unangemeldet_kein_zugriff(auth_unangemeldet):
    assert auth_unangemeldet.get(f"/konto/einstellungen/{SCHLUESSEL}").status_code == 401
    assert auth_unangemeldet.put(f"/konto/einstellungen/{SCHLUESSEL}", json=WERT).status_code == 401


def test_validierung_422(client):
    # Verbotene Schlüssel
    for schluessel in ["seite.objekt", "objekt.bloecke", "seite..bloecke", "seite.OBJEKT.bloecke", "einstellung", "x" * 101]:
        assert client.get(f"/konto/einstellungen/{schluessel}").status_code == 422, schluessel
        assert client.put(f"/konto/einstellungen/{schluessel}", json=WERT).status_code == 422, schluessel
    # Falsche Wert-Struktur
    for wert in [{"reihenfolge": "einheiten"}, {"eingeklappt": []}, {"reihenfolge": [], "eingeklappt": [], "extra": 1},
                 {"reihenfolge": ["a"] * 51, "eingeklappt": []}, {"reihenfolge": ["x" * 61], "eingeklappt": []},
                 {"reihenfolge": [], "eingeklappt": [1]}, "keine-struktur", 42]:
        antwort = client.put(f"/konto/einstellungen/{SCHLUESSEL}", json=wert)
        assert antwort.status_code == 422, wert
    # Zu großer Wert (> 10 KB trotz erlaubter Einträge: mehr-byte Zeichen)
    gross = {"reihenfolge": ["€" * 60] * 50, "eingeklappt": ["€" * 60] * 50}
    assert client.put(f"/konto/einstellungen/{SCHLUESSEL}", json=gross).status_code == 422
    # Nach den 422-Fällen ist nichts gespeichert
    assert client.get(f"/konto/einstellungen/{SCHLUESSEL}").json() is None


def test_gleichzeitige_erstanlage_wird_als_update_wiederholt(client, db_session, monkeypatch):
    """Zwei Tabs legen denselben Schlüssel gleichzeitig an: Unique-Verletzung wird abgefangen (S2)."""
    from app.api import konto as konto_api
    from app.models_auth import Benutzer
    admin = db_session.scalar(select(Benutzer).where(Benutzer.login == "TEST-Admin"))
    db_session.add(BenutzerEinstellung(benutzer_id=admin.id, schluessel=SCHLUESSEL, wert='{"reihenfolge":[],"eingeklappt":[]}',
                                       aktualisiert_am=security.utc_now()))
    db_session.commit()
    original = konto_api._eintrag_lesen
    aufrufe = {"n": 0}

    def ohne_lesbare_zeile(db, benutzer_id, schluessel):
        # Erste Abfrage (vor dem INSERT) sieht die Zeile des „anderen Tabs“ nicht.
        aufrufe["n"] += 1
        if aufrufe["n"] == 1:
            return None
        return original(db, benutzer_id, schluessel)

    monkeypatch.setattr(konto_api, "_eintrag_lesen", ohne_lesbare_zeile)
    antwort = client.put(f"/konto/einstellungen/{SCHLUESSEL}", json=WERT)
    assert antwort.status_code == 200, antwort.text
    assert antwort.json()["wert"] == WERT
    assert db_session.scalar(select(BenutzerEinstellung.wert).where(
        BenutzerEinstellung.benutzer_id == admin.id, BenutzerEinstellung.schluessel == SCHLUESSEL)) is not None


def test_kaskade_beim_loeschen_des_benutzers(db_session):
    db_session.add_all([Rolle(schluessel="admin"), AuthZustand(id=1)])
    db_session.commit()
    konto = benutzer.anlegen(db_session, "TEST-Kaskade", "TEST-Kaskade", passwort_hash=security.password_hash(PASSWORT))
    db_session.add(BenutzerEinstellung(benutzer_id=konto.id, schluessel=SCHLUESSEL, wert='{"reihenfolge":[],"eingeklappt":[]}',
                                       aktualisiert_am=security.utc_now()))
    db_session.commit()
    assert db_session.scalar(select(BenutzerEinstellung.id).where(BenutzerEinstellung.benutzer_id == konto.id)) is not None
    # Rollen/Sitzungen verweisen per RESTRICT auf das Konto und müssen zuerst weg.
    db_session.execute(delete(BenutzerRolle).where(BenutzerRolle.benutzer_id == konto.id))
    db_session.delete(db_session.get(Benutzer, konto.id))
    db_session.commit()
    assert db_session.scalar(select(BenutzerEinstellung.id).where(BenutzerEinstellung.benutzer_id == konto.id)) is None
