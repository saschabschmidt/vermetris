"""Gebäudeanteil je Einheit und Ausfüllen der Arbeitshilfe zur Kaufpreisaufteilung.

Die Originaldatei des BMF liegt nicht im Repo. Die Tests bauen eine erfundene Mappe mit denselben Zellen.
"""
import hashlib
import io
import json
import re
import urllib.error
import zipfile
from datetime import date
from email.message import Message

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font

from app.services import kaufpreisaufteilung as ka
from app.services import steuer


def _mappe(fuss="KPA  1 - Kaufpreisaufteilung – März 2026", **werte) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "KPA"
    for zelle in ka.ZELLEN:
        ws[zelle].font = Font(bold=True)
    ws["A1"], ws["K59"], ws["K116"] = "TEST-Arbeitshilfe", "=G17*K17", "#N/A"
    ws["D114"] = "Vorläufiger Ertragswert"
    ws.oddFooter.left.text = fuss
    wb.create_sheet("Zweites")["A1"] = "bleibt"
    for zelle, wert in werte.items():
        ws[zelle] = wert
    datei = io.BytesIO()
    wb.save(datei)
    return datei.getvalue()


@pytest.fixture
def original(monkeypatch):
    roh = _mappe()
    monkeypatch.setattr(ka, "FASSUNGEN", {hashlib.sha256(roh).hexdigest(): ka.Fassung("März 2026", date(2099, 9, 30), 2026)})
    return roh


def _kauf(client, **erwerb):
    """Erfundener Kauf: Wohnung und Stellplatz auf zwei Flurstücken."""
    haus = client.post("/immobilien/", json={"name": "TEST-Haus", "adresse": "TEST-Weg 1"}).json()["id"]
    platz = client.post("/immobilien/", json={"name": "TEST-Stellplätze", "adresse": "TEST-Weg 2"}).json()["id"]
    we = client.post("/einheiten/", json={"immobilie_id": haus, "typ": "Wohnung", "bezeichnung": "TEST-WE 7", "flaeche": 61.5,
                                          "mea_zaehler": 4.888, "mea_nenner": 1000}).json()["id"]
    sp = client.post("/einheiten/", json={"immobilie_id": platz, "typ": "Stellplatz", "bezeichnung": "TEST-SP 3",
                                          "mea_zaehler": 1, "mea_nenner": 40}).json()["id"]
    r = client.post("/erwerbe", json={"datum": "2026-08-01", "vertragsdatum": "2026-06-15", "kaufpreis": 190000, "nebenkosten": 10000,
                                      "baujahr": 1994, "afa_satz": 2, "gebaeudeanteil": 80, "gebaeudeanteil_methode": "frei",
                                      "einheit_ids": [we, sp]} | erwerb)
    assert r.status_code == 201, r.text
    return haus, platz, we, sp, r.json()["id"]


def _anteile(client, we, sp):
    client.patch(f"/einheiten/{we}", json={"kaufpreisanteil": 171000})
    client.patch(f"/einheiten/{sp}", json={"kaufpreisanteil": 19000})


def _afa(client, objekt, jahr=2027):
    return client.get("/steuer/aufstellung", params={"immobilie_id": objekt, "jahr": jahr}).json()["afa"][0]


def test_gebaeudeanteil_je_einheit_bestimmt_basis_und_verteilung(client):
    haus, platz, we, sp, e = _kauf(client)
    pfad = f"/erwerbe/{e}/kaufpreisaufteilung"
    r = client.put(pfad, json={"einheit_ids": [sp], "gebaeudeanteil": 30, "methode": "kaufvertrag"})
    assert r.status_code == 200, r.text
    # Ohne Kaufpreisanteile lassen sich verschiedene Gebäudeanteile nicht gewichten.
    assert r.json()["gebaeudeanteil"] is None and "Kaufpreisanteile" in r.json()["fehlt"]
    assert _afa(client, haus)["betrag"] == 0
    assert any("Kaufpreisanteile" in p["text"] for p in client.get(f"/erwerbe/{e}").json()["offene_punkte"] if p["schluessel"] == "afa")
    _anteile(client, we, sp)
    # Wohnung 90 % × 80 % = 144 000 €, Stellplatz 10 % × 30 % = 6 000 € von 200 000 €
    stand = client.get(pfad).json()
    assert stand["gebaeudeanteil"] == 75 and stand["fehlt"] is None
    assert [(x["gebaeudeanteil"], x["methode"], x["eigener"]) for x in stand["einheiten"]] == [(80, "frei", False), (30, "kaufvertrag", True)]
    a, b = _afa(client, haus), _afa(client, platz)
    assert a["bemessungsgrundlage"] == 150000 and a["methode"] == "frei / kaufvertrag"
    assert (a["betrag"], b["betrag"]) == (2880, 120)
    assert a["restwert"] + b["restwert"] == 150000 - 1250 - 3000
    assert any("TEST-SP 3 30" in h for h in a["hinweise"])
    # Für alle Einheiten zusammen gilt wieder ein Wert am Erwerb.
    stand = client.put(pfad, json={"einheit_ids": [we, sp], "gebaeudeanteil": 70, "methode": "frei"}).json()
    assert stand["gebaeudeanteil"] == 70 and not any(x["eigener"] for x in stand["einheiten"])
    assert _afa(client, haus)["betrag"] == 2520


def test_eigener_gebaeudeanteil_endet_mit_der_zuordnung(client):
    _, _, we, sp, e = _kauf(client)
    pfad = f"/erwerbe/{e}/kaufpreisaufteilung"
    client.put(pfad, json={"einheit_ids": [sp], "gebaeudeanteil": 30})
    assert client.put(pfad, json={"einheit_ids": [sp], "gebaeudeanteil": None}).json()["gebaeudeanteil"] == 80
    client.put(pfad, json={"einheit_ids": [sp], "gebaeudeanteil": 30})
    client.patch(f"/erwerbe/{e}", json={"einheit_ids": [we]})
    assert client.put(pfad, json={"einheit_ids": [sp], "gebaeudeanteil": 30}).status_code == 422
    client.patch(f"/erwerbe/{e}", json={"einheit_ids": [we, sp]})
    assert client.get(pfad).json()["gebaeudeanteil"] == 80


@pytest.mark.parametrize("vertrag,uebergang,text", [
    ("2026-12-22", "2027-02-01", "IX R 26/19"), ("2026-12-23", "2027-02-01", "§ 6f EStG, für"),
    (None, "2024-02-01", "IX R 26/19"), (None, "2027-02-01", "Vertragsdatum fehlt")])
def test_rechtshinweis_nach_vertragsdatum(client, vertrag, uebergang, text):
    _, _, _, _, e = _kauf(client, vertragsdatum=vertrag, datum=uebergang)
    assert text in client.get(f"/erwerbe/{e}/kaufpreisaufteilung").json()["rechtshinweis"]


def _vorschlag(client, e, *ids):
    r = client.get(f"/erwerbe/{e}/kaufpreisaufteilung/arbeitshilfe", params={"einheit_ids": ids})
    assert r.status_code == 200, r.text
    return r.json()


def _mit_flaechen(eingaben, brw2=310.0):
    for f, flaeche, brw in zip(eingaben["flurstuecke"], (8450, 600), (310, brw2)):
        f["flaeche"], f["bodenrichtwert"] = flaeche, brw
    return eingaben


def _berechnung(client, e, eingaben):
    r = client.post(f"/erwerbe/{e}/kaufpreisaufteilung/arbeitshilfe/berechnung", json=eingaben)
    assert r.status_code == 200, r.text
    return r.json() | {"werte": {z["zelle"]: z["wert"] for z in r.json()["zellen"]}}


def test_vorschlag_und_umrechnung_zweier_flurstuecke(client):
    _, _, we, sp, e = _kauf(client)
    m = client.post("/miete/mieter", json={"vorname": "T.", "nachname": "TEST-Mieter"}).json()["id"]
    client.post("/miete/vertraege", json={"einheit_id": we, "mieter_id": m, "startdatum": "2025-01-01",
                                          "erste_kondition": {"kaltmiete": 560, "stellplatzmiete": 25.5, "nk_vorauszahlung": 90}})
    v = _vorschlag(client, e, we, sp)
    ein = v["eingaben"]
    assert not v["gespeichert"] and ein["grundstuecksart"] == ka.WE and ein["kaufpreis"] == 200000 and ein["lage"] == "TEST-Weg 1"
    assert ein["wohnflaeche"] == 61.5 and ein["miete_monat"] == 585.5 and ein["garagen"] == 0
    assert [(f["mea_zaehler"], f["mea_nenner"]) for f in ein["flurstuecke"]] == [(4.888, 1000), (1, 40)]
    offen = _berechnung(client, e, ein)
    assert offen["fehlend"] == ["Flurstück 1: Fläche", "Flurstück 1: Bodenrichtwert", "Flurstück 2: Fläche", "Flurstück 2: Bodenrichtwert"]

    b = _berechnung(client, e, _mit_flaechen(ein))
    # 600 m² × 1/40 ÷ 4,888/1000 = 3 068,74 m²; der Bodenwert bleibt gleich
    assert b["fehlend"] == [] and b["werte"]["G17"] == "11.519" and "G20" not in b["werte"]
    assert (b["werte"]["G15"], b["werte"]["K15"], b["werte"]["G38"]) == ("4.888", "1.000.000", "Ja")
    assert "3.068,74 m²" in b["rechenweg"][1] and any("eigene Herleitung" in h for h in b["hinweise"])
    assert 11519 * 310 * 4.888 / 1000 == pytest.approx(8450 * 310 * 4.888 / 1000 + 600 * 310 / 40, abs=1)

    b = _berechnung(client, e, _mit_flaechen(ein, 150))
    assert (b["werte"]["G17"], b["werte"]["K17"], b["werte"]["G20"], b["werte"]["K20"]) == ("8.450", "310", "3.069", "150")
    assert any("Verzinsung" in h for h in b["hinweise"])


def test_vorschlag_fuer_einen_teil_und_ein_haus(client):
    _, _, we, sp, e = _kauf(client)
    assert _vorschlag(client, e, we)["eingaben"]["kaufpreis"] is None
    _anteile(client, we, sp)
    assert _vorschlag(client, e, we)["eingaben"]["kaufpreis"] == 180000
    assert any("keine eigene Grundstücksart" in h for h in _berechnung(client, e, _vorschlag(client, e, sp)["eingaben"])["hinweise"])
    assert client.get(f"/erwerbe/{e}/kaufpreisaufteilung/arbeitshilfe", params={"einheit_ids": [99999]}).status_code == 422
    # Ein- und Mehrfamilienhaus: ganzes Grundstück, ein Anteil am Weg wird in volle Fläche umgerechnet.
    ein = _vorschlag(client, e, we)["eingaben"] | {"grundstuecksart": ka.MFH, "flurstuecke": [
        {"bezeichnung": "TEST-Haus", "flaeche": 500, "bodenrichtwert": 250},
        {"bezeichnung": "TEST-Weg", "flaeche": 120, "bodenrichtwert": 250, "mea_zaehler": 1, "mea_nenner": 6}]}
    b = _berechnung(client, e, ein)
    assert b["fehlend"] == [] and b["werte"]["G17"] == "520" and "G15" not in b["werte"]


def _senden(client, e, was, roh, eingaben):
    return client.post(f"/erwerbe/{e}/kaufpreisaufteilung/arbeitshilfe/{was}", data={"eingaben": json.dumps(eingaben)},
                       files={"datei": ("TEST.xlsx", roh, "application/octet-stream")})


def test_original_ausfuellen_und_ergebnis_uebernehmen(client, original):
    _, _, we, sp, e = _kauf(client)
    ein = _mit_flaechen(_vorschlag(client, e, we, sp)["eingaben"]) | {"lage": "TEST-Weg <1> & 2", "miete_monat": 585.5}
    r = _senden(client, e, "ausgefuellt", original, ein)
    assert r.status_code == 200, r.text
    vorher, nachher = zipfile.ZipFile(io.BytesIO(original)), zipfile.ZipFile(io.BytesIO(r.content))
    geaendert = [n for n in vorher.namelist() if vorher.read(n) != nachher.read(n)]
    assert nachher.namelist() == vorher.namelist() and set(geaendert) <= {ka.BLATT, "xl/workbook.xml"}
    assert b"fullCalcOnLoad" in nachher.read("xl/workbook.xml")
    ws = load_workbook(io.BytesIO(r.content))["KPA"]
    assert ws["E5"].value == "TEST-Weg <1> & 2" and ws["E7"].value == ka.WE and ws["G9"].value == 46188 and ws["G9"].font.bold
    assert ws["G17"].value == 11519 and ws["G40"].value == 585.5 and ws["K59"].value == "=G17*K17"
    gemerkt = _vorschlag(client, e, sp, we)
    assert gemerkt["gespeichert"] and gemerkt["eingaben"]["flurstuecke"][1]["flaeche"] == 600
    # Die gemerkten Angaben überstehen das Bearbeiten des Erwerbs und stehen auch für die Wohnung allein bereit.
    assert client.patch(f"/erwerbe/{e}", json={"arbeitshilfe": client.get(f"/erwerbe/{e}").json()["arbeitshilfe"]}).status_code == 200
    assert _vorschlag(client, e, we)["eingaben"]["flurstuecke"][0]["bodenrichtwert"] == 310

    assert "noch kein Ergebnis" in _senden(client, e, "ergebnis", r.content, ein).json()["detail"]
    gespeichert = _mappe(E5="TEST-Weg <1> & 2", E7=ka.WE, G9=date(2026, 6, 15), K9=210000, G11=1994, K11=61.5, G15=4888, K15=1000000,
                         G17=11519, K17=310, G38="Ja", G40=585.5, K116=86.76)
    r = _senden(client, e, "ergebnis", gespeichert, ein)
    assert r.status_code == 200, r.text
    assert r.json() == {"gebaeudeanteil": 86.76, "verfahren": "Vorläufiger Ertragswert", "fassung": "März 2026",
                        "abweichungen": ["Kaufpreis mit Nebenkosten: in der Datei 210.000,00 €, in Vermetris 200.000,00 €"]}
    client.put(f"/erwerbe/{e}/kaufpreisaufteilung", json={"einheit_ids": [we, sp], "gebaeudeanteil": 86.76, "methode": "arbeitshilfe"})
    erwerb = client.get(f"/erwerbe/{e}").json()
    assert erwerb["gebaeudeanteil"] == 86.76 and erwerb["gebaeudeanteil_methode"] == "arbeitshilfe" and erwerb["arbeitshilfe"]["ergebnis_vom"]


def test_nur_unveraenderte_freigegebene_fassung(client, original, monkeypatch):
    _, _, we, sp, e = _kauf(client)
    ein = _mit_flaechen(_vorschlag(client, e, we, sp)["eingaben"])

    def fehler(roh, eingaben=ein):
        r = _senden(client, e, "ausgefuellt", roh, eingaben)
        assert r.status_code == 422
        return r.json()["detail"]

    assert "bereits ausgefüllt oder neu gespeichert" in fehler(_mappe(E5="TEST"))
    assert "Fassung Januar 2028 ist in Vermetris noch nicht freigegeben" in fehler(_mappe("KPA 1 - Kaufpreisaufteilung – Januar 2028"))
    assert "nicht die Arbeitshilfe" in fehler(_mappe("TEST"))
    assert "keine Excel-Datei" in fehler(b"TEST")
    assert "Es fehlen noch Angaben: Baujahr" in fehler(original, ein | {"baujahr": None})
    assert not _vorschlag(client, e, we, sp)["gespeichert"]
    monkeypatch.setattr(ka, "FASSUNGEN", {k: ka.Fassung(f.name, date(2020, 1, 1), 2026) for k, f in ka.FASSUNGEN.items()})
    assert "abgelaufen" in fehler(original)
    monkeypatch.setattr(ka, "MAX_ENTPACKT", 1000)
    assert "entpackt zu groß" in fehler(_mappe(E5="TEST"))
    monkeypatch.setattr(ka, "MAX_BYTES", 1000)
    assert _senden(client, e, "ausgefuellt", original, ein).status_code == 413


def test_hinweise_zu_jahr_und_mehreren_wohnungen(client):
    haus, _, we, sp, e = _kauf(client, vertragsdatum="2027-01-15", datum="2027-02-01")
    zweite = client.post("/einheiten/", json={"immobilie_id": haus, "typ": "Wohnung", "bezeichnung": "TEST-WE 8", "flaeche": 50,
                                              "mea_zaehler": 4, "mea_nenner": 1000}).json()["id"]
    client.patch(f"/erwerbe/{e}", json={"einheit_ids": [we, sp, zweite]})
    ein = _vorschlag(client, e, we, sp, zweite)["eingaben"]
    assert ein["flurstuecke"][0]["mea_zaehler"] == 8.888 and ein["wohnflaeche"] == 111.5
    hinweise = " ".join(_berechnung(client, e, ein)["hinweise"])
    assert "jede für sich berechnen" in hinweise and "für 2027 nur fortgeschriebene Werte" in hinweise
    assert steuer.AUFTEILUNG_GESETZ_NACH == date(2026, 12, 22)


class _Antwort(io.BytesIO):
    def __init__(self, ziel, inhalt):
        super().__init__(inhalt)
        self.geturl = lambda: ziel


def _abruf(monkeypatch, antworten):
    """Ersetzt den Netzzugriff; je Adresse Inhalt, Fehler oder (Endadresse, Inhalt)."""
    gerufen = []

    def urlopen(anfrage, timeout=None):
        gerufen.append(anfrage.full_url)
        antwort = antworten[anfrage.full_url]
        if isinstance(antwort, Exception):
            raise antwort
        ziel, inhalt = antwort if isinstance(antwort, tuple) else (anfrage.full_url, antwort)
        return _Antwort(ziel, inhalt)

    monkeypatch.setattr(ka.urllib.request, "urlopen", urlopen)
    return gerufen


def test_original_beim_ministerium_abrufen(client, original, monkeypatch):
    _, _, we, sp, e = _kauf(client)
    ein = _mit_flaechen(_vorschlag(client, e, we, sp)["eingaben"])
    pfad = f"/erwerbe/{e}/kaufpreisaufteilung/arbeitshilfe/ausgefuellt"

    def holen():
        return client.post(pfad, data={"eingaben": json.dumps(ein)})

    neu = "https://www.bundesfinanzministerium.de/TEST/Kaufpreisaufteilung-TEST.xlsx?__blob=publicationFile&v=10"
    seite = ('<a href="https://example.org/Kaufpreisaufteilung.xlsx">fremd</a><a href="/TEST/Kaufpreisaufteilung-Anleitung.pdf">PDF</a>'
             '<a href="/TEST/Kaufpreisaufteilung-TEST.xlsx?__blob=publicationFile&amp;v=10">Excel</a>').encode()
    gerufen = _abruf(monkeypatch, {ka.URL: seite, neu: original})
    r = holen()
    assert r.status_code == 200 and gerufen == [ka.URL, neu], r.text
    assert load_workbook(io.BytesIO(r.content))["KPA"]["G17"].value == 11519
    assert _vorschlag(client, e, we, sp)["gespeichert"]
    # Ohne Link auf der Seite gilt die bekannte Adresse; eine neue Fassung wird nicht ausgefüllt.
    gerufen = _abruf(monkeypatch, {ka.URL: b"TEST", ka.DATEI_URL: _mappe("KPA 1 - Kaufpreisaufteilung – Januar 2028")})
    r = holen()
    assert r.status_code == 422 and "andere Datei (Fassung Januar 2028)" in r.json()["detail"] and gerufen == [ka.URL, ka.DATEI_URL]
    _abruf(monkeypatch, {ka.URL: b"TEST", ka.DATEI_URL: b"<html>Wartung</html>"})
    assert "noch nicht freigegeben" in holen().json()["detail"]
    for antwort in (OSError("TEST"), ("https://example.org/", b"TEST"), ("http://www.bundesfinanzministerium.de/", b"TEST")):
        _abruf(monkeypatch, {ka.URL: antwort})
        r = holen()
        assert r.status_code == 502 and "hier hochladen" in r.json()["detail"]
    for code, text in ((503, "Abruf abgelehnt"), (404, "Fehler 404")):
        _abruf(monkeypatch, {ka.URL: urllib.error.HTTPError(ka.URL, code, "TEST", Message(), None)})
        r = holen()
        assert r.status_code == 502 and text in r.json()["detail"]
    # Fehlen Angaben, wird gar nicht erst abgerufen.
    gerufen = _abruf(monkeypatch, {})
    ein["baujahr"] = None
    assert holen().status_code == 422 and gerufen == []


def test_alte_ergebnisse_entfallen_damit_auch_libreoffice_neu_rechnet():
    quelle = zipfile.ZipFile(io.BytesIO(_mappe()))
    ziel = io.BytesIO()
    with zipfile.ZipFile(ziel, "w") as z:
        for name in quelle.namelist():
            text = quelle.read(name)
            if name == ka.BLATT:
                text = re.sub(rb'<c r="K59"([^>]*)>.*?</c>', rb'<c r="K59"\1 t="str"><f>G17*K17</f><v>alt</v></c>'
                              rb'<c r="L59" t="e"><f t="shared" si="0"/><v>#N/A</v></c><c r="M59"><v>7</v></c>', text, flags=re.S)
            z.writestr(name, text)
    neu = zipfile.ZipFile(io.BytesIO(ka.ausfuellen(ziel.getvalue(), {"K11": 61.5}))).read(ka.BLATT)
    assert re.search(rb'<c r="K59"[^>]*><f>G17\*K17</f></c><c r="L59"><f t="shared" si="0"/></c><c r="M59"><v>7</v></c>', neu)
    assert b"alt</v>" not in neu and b't="str"' not in neu
