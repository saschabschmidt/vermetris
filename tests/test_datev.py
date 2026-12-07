"""DATEV-Format und Datenherkunft vom Bankimport bis zum Download."""
import csv
import io
import json
from decimal import Decimal

from app.api import datev
from app.schemas_datev import DatevVorschau
from test_bankzuordnung import _vertrag, _zuordnen, stamm  # noqa: F401


VORSCHAU = "/datev/vorschau"
EXPORT = "/datev/buchungsstapel"
PROFIL = {"beraternummer": 9999999, "mandantennummer": 99999, "sachkontenlaenge": 4, "bankkonto": "1800",
          "gegenkonten": {"miete": "8001", "betriebskosten": "8002", "ausgabe:instandhaltung": "5001"}}


def _vorschau(client, auswahl):
    r = client.get(VORSCHAU, params=auswahl)
    assert r.status_code == 200, r.text
    assert r.headers["Cache-Control"] == "no-store"
    return r.json()


def _zeilen(r):
    assert r.status_code == 200, r.text
    return list(csv.reader(io.StringIO(r.content.decode("cp1252")), delimiter=";"))


def test_beispielstapel_liefert_datev_v13_mit_gegenbuchung(client):
    auswahl = {"monat": "2026-10-01"}
    v = _vorschau(client, auswahl)
    assert (v["eingaenge"], v["ausgaenge"], v["bank_summe"]) == ("2500.50", "700.15", "1800.35")
    assert v["prueffaelle"] == []
    r = client.post(EXPORT, json={**auswahl, "stand": v["stand"], "profil": PROFIL})
    assert r.headers["Content-Disposition"] == 'attachment; filename="EXTF_TEST_2026-10.csv"'
    assert r.headers["Content-Type"] == "text/csv; charset=windows-1252"
    assert r.headers["Cache-Control"] == "no-store"
    assert r.content.count(b"\r\n") == r.content.count(b"\n") == 8
    assert b"R\xfccklastschrift" in r.content
    assert r.content.startswith(b'"EXTF";700;21;"Buchungsstapel";13;')

    header, spalten, *zeilen = _zeilen(r)
    assert len(header) == 31 and len(header[5]) == 17 and header[5].isdigit()
    assert header[10:17] == ["9999999", "99999", "20260101", "4", "20261001", "20261031", "TEST Vermetris 2026-10"]
    assert header[20:22] == ["0", "EUR"]
    assert header[17] == header[26] == ""  # Diktatkürzel und Sachkontenrahmen sind optional.
    assert len(spalten) == 125 and all(len(z) == 125 for z in zeilen)
    assert [spalten[i] for i in (0, 6, 9, 113, 124)] == [
        "Umsatz (ohne Soll/Haben-Kz)", "Konto", "Belegdatum", "Festschreibung", "Abw. Skontokonto",
    ]
    assert zeilen[2][:2] == ["245,00", "S"]
    assert zeilen[4][:2] == ["245,00", "H"]
    assert zeilen[2][6:8] == zeilen[4][6:8] == ["1800", "8002"]
    assert zeilen[4][9:14] == ["1010", "TEST-005", "", "", "Rücklastschrift Betriebskostennachzahlung"]


def test_bankanteile_storno_und_unvollstaendiger_stapel(client, stamm):
    k = client.post("/bankkonten", json={"name": "TEST-DATEV-Konto"}).json()["id"]
    roh = (
        "Buchungstag;Betrag;Name;Verwendungszweck;Transaktions-ID\n"
        "02.01.2026;990,10;TEST-TENANT;TEST-PURPOSE;TEST-DV-1\n"
        "05.01.2026;-75,40;TEST-SUPPLIER;TEST-PURPOSE;TEST-DV-2\n"
        "01.02.2026;55,00;TEST-NEXT;TEST-PURPOSE;TEST-DV-3\n"
    ).encode()
    files = {"datei": ("TEST-Datev.csv", roh, "text/csv")}
    profil = client.post("/bankimporte/vorschau", data={"bankkonto_id": str(k)}, files=files).json()["profil"]
    r = client.post("/bankimporte", data={"bankkonto_id": str(k), "profil": json.dumps(profil)}, files=files)
    assert r.status_code == 201, r.text
    umsaetze = {u["bank_id"]: u["id"] for u in client.get("/bankumsaetze", params={"bankkonto_id": k}).json()}
    vertrag = _vertrag(client, stamm["e1"], stamm["m1"], 900)

    r = _zuordnen(client, umsaetze["TEST-DV-1"], {"ziel": "mietzahlung", "betrag": "900.00", "mietvertrag_id": vertrag})
    assert r.status_code == 201, r.text
    zuordnung = r.json()["zuordnungen"][0]["id"]
    ausgabe = client.post("/ausgaben", json={"immobilie_id": stamm["immobilie_id"], "datum": "2026-01-04", "positionen": [
        {"kategorie": "instandhaltung", "betrag": "60.00"}, {"kategorie": "hauswart", "betrag": "15.40"},
    ]})
    assert ausgabe.status_code == 201, ausgabe.text
    r = _zuordnen(client, umsaetze["TEST-DV-2"], {"ziel": "ausgabe", "ausgabe_id": ausgabe.json()["id"]})
    assert r.status_code == 201, r.text

    auswahl = {"monat": "2026-01-01", "bankkonto_id": k}
    v = _vorschau(client, auswahl)
    assert v["bankbewegungen"] == 2
    assert v["bank_summe"] == "914.70"
    assert [(p["gruppe"], Decimal(p["betrag"])) for p in v["posten"]] == [
        ("miete", Decimal("900.00")), ("ausgabe:instandhaltung", Decimal("-60.00")), ("ausgabe:hauswart", Decimal("-15.40")),
    ]
    assert v["posten"][0]["referenz"] == f"VM-Z{zuordnung}"
    assert v["prueffaelle"] == [{
        "datum": "2026-01-02", "referenz": f"VM-B{umsaetze['TEST-DV-1']}",
        "grund": "Bankanteil ohne bestätigte Zuordnung", "betrag": "90.10",
    }]
    body = {**auswahl, "stand": v["stand"], "profil": PROFIL}
    assert client.post(EXPORT, json=body).status_code == 422
    body["auslassungen_bestaetigt"] = True
    fehlt = client.post(EXPORT, json=body)
    assert fehlt.status_code == 422 and "Hauswart" in fehlt.json()["detail"]
    body["profil"] = {**PROFIL, "gegenkonten": {**PROFIL["gegenkonten"], "ausgabe:hauswart": "5002"}}
    r = client.post(EXPORT, json=body)
    assert r.headers["Content-Disposition"] == 'attachment; filename="EXTF_Vermetris_2026-01.csv"'
    zeilen = _zeilen(r)[2:]
    assert [(z[0], z[1], z[7]) for z in zeilen] == [("900,00", "S", "8001"), ("60,00", "H", "5001"), ("15,40", "H", "5002")]
    assert b"TEST-TENANT" not in r.content and b"TEST-PURPOSE" not in r.content and b"TEST-SUPPLIER" not in r.content

    r = client.post(f"/bankzuordnungen/{zuordnung}/stornieren", json={"grund": "TEST: Mietanteil falsch zugeordnet"})
    assert r.status_code == 200, r.text
    assert client.post(EXPORT, json=body).status_code == 409
    neu = _vorschau(client, auswahl)
    assert neu["eingaenge"] == "0.00" and neu["ausgelassen"] == "990.10"
    assert all(p["referenz"] != f"VM-Z{zuordnung}" for p in neu["posten"])


def test_datev_prueft_eingaben_und_fremde_monate(client):
    assert client.get(VORSCHAU, params={"monat": "2026-02-02"}).status_code == 422
    assert client.get(VORSCHAU, params={"monat": "2026-02-01", "bankkonto_id": 999999}).status_code == 404
    auswahl = {"monat": "2028-02-01"}
    v = _vorschau(client, auswahl)
    assert v["bis"] == "2028-02-29"
    export = {**auswahl, "stand": v["stand"], "profil": {**PROFIL, "bankkonto": "11800"}}
    assert client.post(EXPORT, json=export).status_code == 422
    del client.headers["X-Vermetris-CSRF"]
    assert client.post(EXPORT, json={**export, "profil": PROFIL}).status_code == 403
    client.cookies.clear()
    assert client.get(VORSCHAU, params=auswahl).status_code == 401


def test_datev_prueft_belegreferenz_und_bereinigt_buchungstext(client, monkeypatch):
    auswahl = {"monat": "2026-10-01"}
    vorschau = DatevVorschau.model_validate(_vorschau(client, auswahl))
    monkeypatch.setattr(datev, "vorschau", lambda db, auswahl: vorschau)
    export = {**auswahl, "stand": vorschau.stand, "profil": PROFIL}
    posten = vorschau.posten[0]
    posten.referenz = "TEST_A$&%*-/+01"
    posten.text = '\t\u200b\u00a0=TEST; "Miete"\r\n' + "X" * 70

    antwort = client.post(EXPORT, json=export)
    _, _, zeile, *_ = _zeilen(antwort)
    assert antwort.content.count(b"\r\n") == antwort.content.count(b"\n") == 8
    assert zeile[10] == posten.referenz
    assert zeile[13].startswith("'=TEST; \"Miete\"  ")
    assert len(zeile[13]) == 60

    for referenz in ("", "TEST-ä", "TEST.001", "+TEST", "-TEST", "X" * 37):
        posten.referenz = referenz
        antwort = client.post(EXPORT, json=export)
        assert antwort.status_code == 422
        assert antwort.json() == {"detail": "Mindestens eine DATEV-Belegreferenz ist ungültig."}

    posten.referenz = "TEST-001"
    posten.text = "TEST-Text mit Schneemann \u2603"
    antwort = client.post(EXPORT, json=export)
    assert antwort.status_code == 422
    assert antwort.json() == {"detail": "Ein Buchungstext enthält Zeichen außerhalb von Windows-1252."}
