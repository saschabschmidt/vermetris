"""Digitale Grundrisse: Format, Importprüfungen, Wohnfläche nach WoFlV und API."""
import copy
import json
from decimal import Decimal
from pathlib import Path

import pytest

from app.schemas_grundriss import GrundrissModell, json_schema
from app.services import grundriss as g

BEISPIEL = json.loads((Path(__file__).parent / "fixtures" / "grundriss_test_wohnung.json").read_text(encoding="utf-8"))
UMBAU = json.loads((Path(__file__).parent / "fixtures" / "grundriss_test_wohnung_umbau.json").read_text(encoding="utf-8"))


def _beispiel() -> dict:
    return copy.deepcopy(BEISPIEL)


def _raeume(modell: dict) -> list[dict]:
    return modell["geschosse"][0]["raeume"]


def _pruefungen(ergebnis, stufe=None) -> list[str]:
    return [b.pruefung for b in ergebnis.bericht.befunde if stufe is None or b.stufe == stufe]


# --- Geometrie ---------------------------------------------------------------

def test_flaeche_und_schnitt_auch_bei_l_foermigen_raeumen():
    l_form = [(0, 0), (4, 0), (4, 1), (1, 1), (1, 3), (0, 3)]
    assert g.flaeche(l_form) == pytest.approx(6.0)
    assert g.schnittflaeche(l_form, [(0.5, 0.5), (3, 0.5), (3, 2), (0.5, 2)]) == pytest.approx(1.25 + 0.5)
    assert g.schnittflaeche([(0, 0), (1, 0), (1, 1), (0, 1)], [(1, 0), (2, 0), (2, 1), (1, 1)]) == pytest.approx(0)
    assert sum(g.flaeche(d) for d in g.dreiecke(l_form)) == pytest.approx(6.0)


def test_selbstueberschneidung_wird_erkannt():
    assert g.ist_einfach([(0, 0), (2, 0), (2, 2), (0, 2)])
    assert not g.ist_einfach([(0, 0), (2, 2), (2, 0), (0, 2)])


# --- Wohnfläche --------------------------------------------------------------

def test_beispiel_ergibt_die_wohnflaeche_nach_woflv():
    e = g.pruefen(json.dumps(_beispiel()))
    assert e.bericht.gueltig
    b = e.bericht.berechnung
    zeilen = {r.id: r for r in b.raeume}
    assert zeilen["wohnen"].angerechnet == Decimal("14.00")
    # Dachschräge 0,60 × 4,00 m mit 1 bis 2 m Höhe zur Hälfte
    assert zeilen["schlafen"].grundflaeche == Decimal("9.54") and zeilen["schlafen"].hoehenabzug == Decimal("1.20")
    assert zeilen["schlafen"].angerechnet == Decimal("8.34")
    assert zeilen["balkon"].faktor == Decimal("0.25") and zeilen["balkon"].angerechnet == Decimal("1.13")
    assert b.wohnflaeche == Decimal("23.47") and b.faktor_aussenflaechen == "0.25"


def test_balkon_zur_haelfte():
    b = g.pruefen(_beispiel(), "0.5").bericht.berechnung
    assert next(r for r in b.raeume if r.id == "balkon").angerechnet == Decimal("2.25")
    assert b.wohnflaeche == Decimal("24.59")


def test_anrechnung_am_raum_geht_vor_und_zubehoer_ist_nutzflaeche():
    m = _beispiel()
    _raeume(m)[2]["anrechnung"] = {"faktor": 0.5, "grund": "TEST Vereinbarung"}
    _raeume(m).append({"id": "keller", "name": "Keller", "nutzung": "keller",
                       "polygon": [[10, 0], [12, 0], [12, 2], [10, 2]]})
    b = g.pruefen(m).bericht.berechnung
    zeilen = {r.id: r for r in b.raeume}
    assert zeilen["balkon"].angerechnet == Decimal("2.25") and zeilen["balkon"].faktor_grund == "TEST Vereinbarung"
    assert zeilen["keller"].nutzflaeche and zeilen["keller"].angerechnet == Decimal("0.00")
    assert b.nutzflaeche == Decimal("4.00") and b.wohnflaeche == Decimal("24.59")


def test_aussparungen_und_niedrige_raeume():
    m = _beispiel()
    wohnen = _raeume(m)[0]
    wohnen["aussparungen"] = [
        {"polygon": [[0, 0], [0.5, 0], [0.5, 0.5], [0, 0.5]], "grund": "schornstein"},   # 0,25 m², abziehen
        {"polygon": [[3, 3], [3.3, 3], [3.3, 3.3], [3, 3.3]], "grund": "pfeiler"},       # 0,09 m², bleibt
    ]
    _raeume(m)[1]["hoehe"] = 1.8
    zeilen = {r.id: r for r in g.pruefen(m).bericht.berechnung.raeume}
    assert zeilen["wohnen"].angerechnet == Decimal("13.75")
    assert zeilen["schlafen"].angerechnet == Decimal("4.77")


def test_zimmeranzahl_aus_den_raeumen():
    b = g.pruefen(_beispiel()).bericht.berechnung
    assert b.zimmer == Decimal("2")  # Wohnen 14 m² und Schlafen 9,54 m²: je ein Zimmer
    m = _beispiel()
    _raeume(m)[1]["polygon"] = [[3.615, 0], [5.0, 0], [5.0, 4.0], [3.615, 4.0]]   # 5,54 m²
    del _raeume(m)[1]["hoehenzonen"]
    assert g.pruefen(m).bericht.berechnung.zimmer == Decimal("1")


# --- Einlesen und Prüfungen --------------------------------------------------

def test_ki_antwort_mit_codeblock_und_text_wird_gelesen():
    text = "Hier ist das Ergebnis:\n```json\n" + json.dumps(_beispiel()) + "\n```\nViel Erfolg!"
    assert g.pruefen(text).bericht.gueltig


def test_kein_json():
    e = g.pruefen("TEST kein JSON {")
    assert not e.bericht.gueltig and _pruefungen(e) == ["json"]


def test_schemafehler_auf_deutsch_mit_element():
    m = _beispiel()
    _raeume(m)[0]["nutzung"] = "salon"
    _raeume(m)[1]["farbe"] = "blau"
    del m["geschosse"][0]["waende"][0]["staerke"]
    e = g.pruefen(m)
    assert not e.bericht.gueltig
    meldungen = {b.element_id: b.meldung for b in e.bericht.befunde}
    assert "Wert nicht erlaubt" in meldungen["wohnen"]
    assert "nicht vorgesehen" in meldungen["schlafen"]
    assert "Pflichtfeld fehlt" in meldungen["a-sued"]


def test_unbekannte_version():
    m = _beispiel()
    m["version"] = "2.0"
    e = g.pruefen(m)
    assert "Version '2.0' unbekannt" in e.bericht.befunde[0].meldung


def test_doppelte_ids_und_fehlende_wand():
    m = _beispiel()
    _raeume(m)[1]["id"] = "wohnen"
    m["geschosse"][0]["oeffnungen"][0]["wand_id"] = "x-9"
    assert {"ids", "oeffnung"} <= set(_pruefungen(g.pruefen(m), "fehler"))


def test_oeffnung_laenger_als_wand_und_ueberlappend():
    m = _beispiel()
    oeffnungen = m["geschosse"][0]["oeffnungen"]
    oeffnungen[0]["abstand"] = 5.8          # f-1 an a-sued (6,30 m)
    oeffnungen[1]["abstand"] = 1.5          # bt-1 1,50 bis 2,50
    oeffnungen.append({"id": "f-2", "wand_id": "a-sued", "art": "fenster", "abstand": 2.0, "breite": 1.0})
    meldungen = [b.meldung for b in g.pruefen(m).bericht.befunde if b.pruefung == "oeffnung"]
    assert any("Wand a-sued ist nur 6,30 m lang" in t for t in meldungen)
    assert any("überlappen" in t for t in meldungen)


def test_zu_kurze_wand_und_kleiner_raum():
    m = _beispiel()
    m["geschosse"][0]["waende"][4]["bis"] = [3.558, 0.01]
    _raeume(m).append({"id": "nische", "name": "TEST Nische", "nutzung": "sonstiges",
                       "polygon": [[20, 0], [20.5, 0], [20.5, 0.5], [20, 0.5]]})
    assert {"wand", "raum"} <= set(_pruefungen(g.pruefen(m), "fehler"))


def test_polygon_im_uhrzeigersinn_wird_still_umgedreht():
    m = _beispiel()
    _raeume(m)[0]["polygon"].reverse()
    e = g.pruefen(m)
    assert e.bericht.gueltig
    assert g.flaeche_signiert(e.normalisiert["geschosse"][0]["raeume"][0]["polygon"]) > 0


def test_ueberlappende_raeume_und_hoehenzone_ausserhalb():
    m = _beispiel()
    _raeume(m)[1]["polygon"] = [[3.0, 0], [6.0, 0], [6.0, 4.0], [3.0, 4.0]]
    _raeume(m)[1]["hoehenzonen"][0]["polygon"] = [[5.4, 0], [7.0, 0], [7.0, 4.0], [5.4, 4.0]]
    fehler = _pruefungen(g.pruefen(m), "fehler")
    assert "ueberlappung" in fehler and "raum_teil" in fehler


def test_koordinaten_werden_auf_millimeter_gerundet():
    m = _beispiel()
    _raeume(m)[0]["polygon"][1] = [3.50004, 0]
    e = g.pruefen(m)
    assert e.bericht.gueltig and "koordinaten" in _pruefungen(e, "warnung")
    assert e.normalisiert["geschosse"][0]["raeume"][0]["polygon"][1] == [3.5, 0]


def test_warnungen_zu_plan_stammdaten_und_unsicherheiten():
    m = _beispiel()
    _raeume(m)[0]["flaeche_laut_plan"] = 16.0
    e = g.pruefen(m, stammdaten_flaeche=30.0, stammdaten_zimmer=3)
    warnungen = {b.pruefung: b.meldung for b in e.bericht.befunde if b.stufe == "warnung"}
    assert "16,00 m² laut Plan" in warnungen["flaeche_laut_plan"]
    assert "Minderung" in warnungen["stammdaten"]          # mehr als 10 % Abweichung
    assert "2 Zimmer" in warnungen["zimmer"] and "3 erfasst" in warnungen["zimmer"]
    assert "unsicherheiten" in warnungen
    assert e.bericht.unsicherheiten[0].element_id == "i-1"
    leicht = g.pruefen(_beispiel(), stammdaten_flaeche=24.0, stammdaten_zimmer=2)
    assert "Minderung" not in next(b.meldung for b in leicht.bericht.befunde if b.pruefung == "stammdaten")
    assert "zimmer" not in _pruefungen(leicht)


def test_duenne_aussenwaende_ohne_fensterfronten_und_bruestungen():
    m = _beispiel()
    waende = m["geschosse"][0]["waende"]
    for w in waende[:4]:
        w["staerke"] = 0.12
    # Brüstung des Balkons (Außenkante y = -1,8 m) als dünne Außenwand
    waende.append({"id": "b-1", "von": [1.0, -1.86], "bis": [4.0, -1.86], "staerke": 0.12, "art": "aussen"})
    warnungen = [b for b in g.pruefen(m).bericht.befunde if b.pruefung == "wandstaerke"]
    # a-sued hat Fenster und Balkontür, b-1 liegt am Balkon: nicht gemeldet; der Rest in einer Meldung
    assert len(warnungen) == 1
    assert "a-ost, a-west" in warnungen[0].meldung and "a-sued" not in warnungen[0].meldung
    assert "b-1" not in warnungen[0].meldung


def test_raum_ohne_tuer():
    m = _beispiel()
    m["geschosse"][0]["oeffnungen"] = [o for o in m["geschosse"][0]["oeffnungen"] if o["id"] != "t-1"]
    e = g.pruefen(m)
    assert [b.element_id for b in e.bericht.befunde if b.pruefung == "zugang"] == ["schlafen"]


def test_zu_viele_elemente():
    m = _beispiel()
    m["geschosse"][0]["waende"] = [
        {"id": f"w-{i}", "von": [0, i / 100], "bis": [1, i / 100], "staerke": 0.1} for i in range(2001)]
    assert _pruefungen(g.pruefen(m)) == ["umfang"]


def test_json_schema_beschreibt_das_format():
    schema = json_schema()
    assert schema["title"] == "Vermetris-Grundriss"
    assert schema["additionalProperties"] is False
    assert "wohnen" in json.dumps(schema)
    GrundrissModell.model_validate(_beispiel())


# --- API ---------------------------------------------------------------------

@pytest.fixture()
def einheit(client):
    objekt = client.post("/immobilien/", json={"name": "TEST-Haus", "adresse": "TEST-Weg 1"}).json()["id"]
    r = client.post("/einheiten/", json={"immobilie_id": objekt, "typ": "Wohnung", "bezeichnung": "TEST WE 1",
                                         "flaeche": 23.5, "zimmeranzahl": 1.5})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_api_pruefen_anlegen_aendern_loeschen(client, einheit):
    inhalt = json.dumps(_beispiel())
    pruefung = client.post(f"/einheiten/{einheit}/grundrisse/pruefen", json={"inhalt": inhalt})
    assert pruefung.status_code == 200 and pruefung.json()["gueltig"]
    assert pruefung.json()["berechnung"]["wohnflaeche"] == "23.47"

    r = client.post(f"/einheiten/{einheit}/grundrisse", json={"inhalt": inhalt, "gueltig_ab": "2026-01-01"})
    assert r.status_code == 201, r.text
    fassung = r.json()
    assert fassung["status"] == "entwurf" and fassung["bezeichnung"] == "TEST Wohnung 1, nach Umbau"
    assert fassung["wohnflaeche_berechnet"] == "23.47" and fassung["faktor_aussenflaechen"] == "0.25"
    assert len(fassung["pruefbericht"]["berechnung"]["raeume"]) == 3

    doppelt = client.post(f"/einheiten/{einheit}/grundrisse", json={"inhalt": inhalt, "gueltig_ab": "2026-01-01"})
    assert doppelt.status_code == 409

    url = f"/einheiten/{einheit}/grundrisse/{fassung['id']}"
    r = client.patch(url, json={"faktor_aussenflaechen": "0.5", "status": "geprueft", "bezeichnung": "TEST Bestand"})
    assert r.status_code == 200, r.text
    assert r.json()["wohnflaeche_berechnet"] == "24.59" and r.json()["status"] == "geprueft"
    assert r.json()["pruefbericht"]["berechnung"]["faktor_aussenflaechen"] == "0.5"

    liste = client.get(f"/einheiten/{einheit}/grundrisse").json()
    assert [f["bezeichnung"] for f in liste] == ["TEST Bestand"]

    assert client.delete(url).status_code == 204
    assert client.get(url).status_code == 404


def test_api_lehnt_fehlerhaften_grundriss_ab(client, einheit):
    m = _beispiel()
    _raeume(m)[1]["id"] = "wohnen"
    r = client.post(f"/einheiten/{einheit}/grundrisse", json={"inhalt": json.dumps(m), "gueltig_ab": "2026-01-01"})
    assert r.status_code == 422 and "doppelt vergeben" in r.json()["detail"]
    assert client.get(f"/einheiten/{einheit}/grundrisse").json() == []
    assert client.post("/einheiten/999999/grundrisse/pruefen", json={"inhalt": "{}"}).status_code == 404


def test_api_prompt_mit_bekannten_angaben(client, einheit):
    r = client.get(f"/einheiten/{einheit}/grundrisse/prompt")
    assert r.status_code == 200
    text = r.json()["prompt"]
    assert "Wohnfläche laut Unterlagen: 23,50 m²" in text and "Zimmer: 1,5" in text
    assert "zu einem Viertel" in text and "{bekannte_angaben}" not in text
    client.post(f"/einheiten/{einheit}/grundrisse", json={"inhalt": json.dumps(_beispiel()), "gueltig_ab": "2026-01-01"})
    text = client.get(f"/einheiten/{einheit}/grundrisse/prompt", params={"faktor_aussenflaechen": "0.5"}).json()["prompt"]
    assert "Räume: Wohnen/Kochen, Schlafen, Balkon" in text and "zur Hälfte" in text


def test_api_schema_und_loeschen_der_einheit(client, einheit):
    assert client.get("/grundrisse/schema").json()["title"] == "Vermetris-Grundriss"
    client.post(f"/einheiten/{einheit}/grundrisse", json={"inhalt": json.dumps(_beispiel()), "gueltig_ab": "2026-01-01"})
    assert client.delete(f"/einheiten/{einheit}").status_code == 204


# --- Räume mit Maßen (Eingabe von Hand) ---------------------------------------

def _von_hand() -> dict:
    return {
        "format": "vermetris-grundriss", "version": "1.0", "bezeichnung": "TEST von Hand", "quelle": {"art": "aufmass"},
        "flaeche_laut_plan": 33.53,
        "geschosse": [{"id": "eg", "name": "Erdgeschoss", "waende": [], "raeume": [
            {"id": "wohnen", "name": "Wohnen", "nutzung": "wohnen", "flaeche_laut_plan": 16.13,
             "masse": [{"laenge": 4.2, "breite": 3.9}, {"laenge": 0.4, "breite": 0.3, "abzug": True, "bezeichnung": "Schornstein"}]},
            {"id": "bad", "name": "Bad", "nutzung": "bad", "masse": [{"flaeche": 4.61}]},
            {"id": "schlafen", "name": "Schlafen", "nutzung": "schlafen",
             "masse": [{"laenge": 3.5, "breite": 3.0}, {"laenge": 3.5, "breite": 0.8, "hoehe": "1_bis_2m"},
                       {"laenge": 3.5, "breite": 0.2, "hoehe": "unter_1m"}]},
            {"id": "balkon", "name": "Balkon", "nutzung": "balkon", "masse": [{"laenge": 3.0, "breite": 1.5}]},
        ]}],
    }


def test_raeume_mit_massen_wie_in_der_wohnflaechenberechnung():
    e = g.pruefen(_von_hand())
    assert e.bericht.gueltig, e.bericht.befunde
    zeilen = {r.id: r for r in e.bericht.berechnung.raeume}
    assert zeilen["wohnen"].grundflaeche == Decimal("16.26") and zeilen["wohnen"].angerechnet == Decimal("16.26")
    assert zeilen["bad"].angerechnet == Decimal("4.61")
    # 10,50 + 2,80 + 0,70 = 14,00; Abzug 2,80 / 2 + 0,70 = 2,10
    assert zeilen["schlafen"].grundflaeche == Decimal("14.00") and zeilen["schlafen"].hoehenabzug == Decimal("2.10")
    assert zeilen["schlafen"].angerechnet == Decimal("11.90")
    assert zeilen["balkon"].angerechnet == Decimal("1.13")
    assert e.bericht.berechnung.wohnflaeche == Decimal("33.90")
    assert "zugang" not in _pruefungen(e)
    assert g.pruefen(_von_hand(), "0.5").bericht.berechnung.wohnflaeche == Decimal("35.02")


def test_raum_mit_massen_pruefungen():
    m = _von_hand()
    m["geschosse"][0]["raeume"][0]["flaeche_laut_plan"] = 15.0
    assert "flaeche_laut_plan" in _pruefungen(g.pruefen(m), "warnung")
    for raum in ({"id": "x", "name": "X", "nutzung": "flur"},
                 {"id": "x", "name": "X", "nutzung": "flur", "masse": [{"laenge": 2.0}]},
                 {"id": "x", "name": "X", "nutzung": "flur", "masse": [{"flaeche": 2}],
                  "polygon": [[0, 0], [1, 0], [1, 2]]}):
        m = _von_hand()
        m["geschosse"][0]["raeume"].append(raum)
        e = g.pruefen(m)
        assert not e.bericht.gueltig and e.bericht.befunde[0].element_id == "x", e.bericht.befunde
    m = _von_hand()
    m["geschosse"][0]["raeume"].append({"id": "x", "name": "X", "nutzung": "flur",
                                        "masse": [{"flaeche": 1}, {"flaeche": 0.8, "abzug": True}]})
    assert "raum" in _pruefungen(g.pruefen(m), "fehler")


def test_api_fassung_von_hand_bearbeiten(client, einheit):
    r = client.post(f"/einheiten/{einheit}/grundrisse", json={"inhalt": json.dumps(_von_hand()), "gueltig_ab": "2026-02-01"})
    assert r.status_code == 201, r.text
    url = f"/einheiten/{einheit}/grundrisse/{r.json()['id']}"
    assert client.patch(url, json={"status": "geprueft"}).json()["status"] == "geprueft"
    m = _von_hand()
    m["geschosse"][0]["raeume"][1]["masse"] = [{"laenge": 2.0, "breite": 2.5}]
    r = client.patch(url, json={"inhalt": json.dumps(m)})
    assert r.status_code == 200, r.text
    assert r.json()["wohnflaeche_berechnet"] == "34.29" and r.json()["status"] == "entwurf"
    m["geschosse"][0]["raeume"][1]["id"] = "wohnen"
    assert client.patch(url, json={"inhalt": json.dumps(m)}).status_code == 422
    assert client.get(url).json()["wohnflaeche_berechnet"] == "34.29"


# --- Zeichnung und Flächenabgleich -------------------------------------------

def test_zeichnung_als_svg_mit_maskierten_namen():
    from app.services.grundriss_svg import beschriftungspunkt, zeichnen
    m = _beispiel()
    _raeume(m)[0]["name"] = "TEST <Wohnen & Kochen>"
    svg = zeichnen(GrundrissModell.model_validate(m))
    assert svg.startswith("<svg") and "TEST &lt;Wohnen &amp; Kochen&gt;" in svg and "<Wohnen" not in svg
    assert "14,00 m²" in svg and "1,13 m²" in svg and "Wohnfläche nach WoFlV 23,47 m²" in svg
    assert svg.count('class="luecke"') == 4 and svg.count('class="schwenk"') == 3
    # L-förmiger Raum: Beschriftung liegt innen, nicht im Schwerpunkt außerhalb
    x, y = beschriftungspunkt([(0, 0), (4, 0), (4, 1), (1, 1), (1, 4), (0, 4)])
    assert (x <= 1 or y <= 1) and 0 < x < 4 and 0 < y < 4
    assert zeichnen(GrundrissModell.model_validate(_von_hand())) is None


def test_zeichnung_innenwand_endet_an_der_aussenwand():
    from app.services.grundriss_svg import _enden, _wandpolygon
    m = GrundrissModell.model_validate(_beispiel())
    waende = m.geschosse[0].waende
    innen = next(w for w in waende if w.id == "i-1")
    assert _enden(innen, waende) == (False, False)
    ys = [p[1] for p in _wandpolygon(innen, _enden(innen, waende))]
    assert min(ys) == pytest.approx(0) and max(ys) == pytest.approx(4.0)
    # Stößt eine Innenwand an eine andere Innenwand, wird sie dort verlängert (kein Spalt im Stoß)
    quer = m.geschosse[0].waende[0].model_copy(update={
        "id": "i-2", "von": (0.0, 2.0), "bis": (3.5, 2.0), "staerke": 0.115, "art": "innen", "tragend": "nein"})
    assert _enden(quer, [*waende, quer]) == (False, True)
    assert _enden(innen, [*waende, quer]) == (False, False)


def test_api_zeichnung(client, einheit):
    gid = client.post(f"/einheiten/{einheit}/grundrisse", json={"inhalt": json.dumps(_beispiel()), "gueltig_ab": "2026-01-01"}).json()["id"]
    r = client.get(f"/einheiten/{einheit}/grundrisse/{gid}/zeichnung.svg")
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml")
    assert "default-src 'none'" in r.headers["content-security-policy"]
    assert client.get(f"/einheiten/{einheit}/grundrisse").json()[0]["gezeichnet"] is True
    hand = client.post(f"/einheiten/{einheit}/grundrisse", json={"inhalt": json.dumps(_von_hand()), "gueltig_ab": "2026-02-01"}).json()
    assert hand["gezeichnet"] is False
    assert client.get(f"/einheiten/{einheit}/grundrisse/{hand['id']}/zeichnung.svg").status_code == 404


def test_api_flaeche_uebernehmen_oder_behalten(client, einheit):
    client.patch(f"/einheiten/{einheit}", json={"flaeche": 30.0})
    alt = client.post(f"/einheiten/{einheit}/grundrisse", json={"inhalt": json.dumps(_beispiel()), "gueltig_ab": "2020-01-01"}).json()
    url = f"/einheiten/{einheit}/grundrisse/{alt['id']}"
    assert alt["abgleich_offen"] is False                       # Entwurf
    assert client.post(f"{url}/flaeche", json={"aktion": "uebernehmen"}).status_code == 409
    r = client.patch(url, json={"status": "geprueft"}).json()
    assert r["abgleich_offen"] is True                          # 23,47 statt 30,00 m²

    behalten = client.post(f"{url}/flaeche", json={"aktion": "behalten"}).json()
    assert behalten["flaechenabgleich"] == "behalten" and behalten["abgleich_offen"] is False
    assert client.get(f"/einheiten/{einheit}").json()["flaeche"] == 30.0

    # Andere Anrechnung des Balkons: neue Fläche, Entscheidung wieder offen
    r = client.patch(url, json={"faktor_aussenflaechen": "0.5"}).json()
    assert r["flaechenabgleich"] is None and r["abgleich_offen"] is True

    r = client.post(f"{url}/flaeche", json={"aktion": "uebernehmen"}).json()
    assert r["flaechenabgleich"] == "uebernommen" and r["abgleich_offen"] is False
    assert client.get(f"/einheiten/{einheit}").json()["flaeche"] == 24.59
    audit = client.get("/audit/ereignisse", params={"quelle": "grundrisse", "quelle_id": alt["id"]}).json()
    assert sorted(e["aktion"] for e in audit) == ["flaeche_behalten", "flaeche_uebernehmen"]

    # Eine spätere Fassung (in der Zukunft) ändert nichts an der heute gültigen
    zukunft = client.post(f"/einheiten/{einheit}/grundrisse", json={"inhalt": json.dumps(_von_hand()), "gueltig_ab": "2099-01-01"}).json()
    client.patch(f"/einheiten/{einheit}/grundrisse/{zukunft['id']}", json={"status": "geprueft"})
    assert {f["id"]: f["abgleich_offen"] for f in client.get(f"/einheiten/{einheit}/grundrisse").json()} == {
        zukunft["id"]: False, alt["id"]: False}


# --- Maßnahmen je Raum ----------------------------------------------------------

def test_api_massnahme_raeumen_zuordnen(client, einheit):
    objekt = client.get(f"/einheiten/{einheit}").json()["immobilie_id"]
    alt = client.post(f"/einheiten/{einheit}/grundrisse", json={"inhalt": json.dumps(_beispiel()), "gueltig_ab": "2026-01-01"}).json()
    m = client.post("/massnahmen", json={"titel": "TEST Boden erneuern", "immobilie_id": objekt, "einheit_id": einheit,
                                         "gemeldet_am": "2026-03-01"}).json()
    assert m["raeume"] == []
    url = f"/massnahmen/{m['id']}/raeume"

    r = client.put(url, json={"grundriss_id": alt["id"], "raum_ids": ["schlafen", "wohnen", "wohnen"]})
    assert r.status_code == 200, r.text
    # Reihenfolge wie im Grundriss, doppelte Angaben nur einmal
    assert [(x["raum_id"], x["name"]) for x in r.json()["raeume"]] == [("wohnen", "Wohnen/Kochen"), ("schlafen", "Schlafen")]
    assert client.get("/massnahmen").json()[0]["raeume"][0]["gueltig_ab"] == "2026-01-01"

    fassung = client.get(f"/einheiten/{einheit}/grundrisse/{alt['id']}").json()
    assert fassung["massnahmen"] == [{"massnahme_id": m["id"], "titel": "TEST Boden erneuern", "status": "gemeldet",
                                      "gemeldet_am": "2026-03-01", "raum_ids": ["schlafen", "wohnen"]}]

    # Unbekannter Raum, fremde Fassung, Maßnahme ohne Einheit
    assert client.put(url, json={"grundriss_id": alt["id"], "raum_ids": ["keller"]}).status_code == 422
    assert client.put(url, json={"grundriss_id": 999999, "raum_ids": ["wohnen"]}).status_code == 422
    ohne = client.post("/massnahmen", json={"titel": "TEST Dach", "immobilie_id": objekt, "gemeldet_am": "2026-03-01"}).json()
    assert client.put(f"/massnahmen/{ohne['id']}/raeume", json={"grundriss_id": alt["id"], "raum_ids": ["wohnen"]}).status_code == 422
    assert len(client.get("/massnahmen").json()[-1]["raeume"]) == 2

    # Fassung mit Zuordnung: nicht löschbar, zugeordnete Räume bleiben erhalten, Einheit der Maßnahme fest
    fassung_url = f"/einheiten/{einheit}/grundrisse/{alt['id']}"
    assert client.delete(fassung_url).status_code == 409
    ohne_schlafen = _beispiel()
    _raeume(ohne_schlafen).pop(1)
    r = client.patch(fassung_url, json={"inhalt": json.dumps(ohne_schlafen)})
    assert r.status_code == 409 and "schlafen" in r.json()["detail"]
    zweite = client.post("/einheiten/", json={"immobilie_id": objekt, "typ": "Wohnung", "bezeichnung": "TEST WE 2"}).json()["id"]
    assert client.patch(f"/massnahmen/{m['id']}", json={"einheit_id": zweite}).status_code == 409

    # Aufheben, dann ist alles wieder frei; Löschen der Maßnahme nimmt die Zuordnung mit
    assert client.put(url, json={"raum_ids": []}).json()["raeume"] == []
    assert client.patch(fassung_url, json={"inhalt": json.dumps(ohne_schlafen)}).status_code == 200
    client.put(url, json={"grundriss_id": alt["id"], "raum_ids": ["wohnen"]})
    assert client.delete(f"/massnahmen/{m['id']}").status_code == 204
    assert client.get(fassung_url).json()["massnahmen"] == []
    assert client.delete(fassung_url).status_code == 204


# --- Mengen für Renovierungen ---------------------------------------------------

def test_mengen_je_raum():
    from app.services import grundriss_mengen
    zeilen = {z.id: z for z in grundriss_mengen.berechnen(GrundrissModell.model_validate(_beispiel()))}
    wohnen, schlafen, balkon = zeilen["wohnen"], zeilen["schlafen"], zeilen["balkon"]
    # 3,50 × 4,00 m, Höhe 2,50 m; Balkontür, Zimmertür und Wohnungstür grenzen an
    assert (wohnen.boden, wohnen.decke, wohnen.umfang, wohnen.hoehe) == (Decimal("14.00"), Decimal("14.00"), Decimal("15.00"), Decimal("2.50"))
    assert (wohnen.tueren, wohnen.fenster) == (3, 0)
    assert wohnen.sockelleisten == Decimal("12.23")                       # 15 − 1,0 − 2 × 0,885
    assert wohnen.wandflaeche == Decimal("31.84")                         # 37,5 − 1,0 × 2,1 − 2 × 0,885 × 2,01
    assert "Wohnungstür 0,885 × 2,01 m (Höhe angenommen)" in wohnen.oeffnungen
    # Dachschräge wird nicht abgezogen, aber benannt; das Fenster gehört nur zum Schlafraum
    assert schlafen.boden == Decimal("9.54") and (schlafen.tueren, schlafen.fenster) == (1, 1)
    assert schlafen.hinweise == ["Dachschräge: Wand- und Deckenfläche nur grob."]
    # Außenfläche: Boden und Umfang, keine Decke, Wand oder Sockelleiste
    assert balkon.boden == Decimal("4.50") and balkon.decke is None and balkon.wandflaeche is None and balkon.tueren == 1


def test_mengen_bei_raeumen_mit_massen():
    from app.services import grundriss_mengen
    m = _von_hand()
    m["geschosse"][0]["lichte_hoehe"] = 2.5
    zeilen = {z.id: z for z in grundriss_mengen.berechnen(GrundrissModell.model_validate(m))}
    assert zeilen["wohnen"].boden == Decimal("16.26") and zeilen["wohnen"].umfang is None
    bad = zeilen["bad"]
    assert bad.boden == Decimal("4.61") and bad.wandflaeche is None and "Türen und Fenster unbekannt" in bad.hinweise[0]


def test_api_mengen_und_csv(client, einheit):
    m = _beispiel()
    _raeume(m)[0]["name"] = "=TEST Wohnen"
    f = client.post(f"/einheiten/{einheit}/grundrisse", json={"inhalt": json.dumps(m), "gueltig_ab": "2026-01-01"}).json()
    assert [z["boden"] for z in f["mengen"]] == ["14.00", "9.54", "4.50"]
    r = client.get(f"/einheiten/{einheit}/grundrisse/{f['id']}/mengen.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert 'filename="mengen-grundriss-' in r.headers["content-disposition"]
    zeilen = r.content.decode("utf-8-sig").splitlines()
    assert zeilen[0].startswith("Geschoss;Raum;Nutzung;Boden m²")
    assert zeilen[1].startswith("1. Obergeschoss;'=TEST Wohnen;Wohnen;14,00;14,00;15,00;12,23;2,50;31,84;3;0;")
    assert zeilen[-1] == "Grobe Mengen aus dem Grundriss, kein Aufmaß."


# --- Vergleich von Fassungen und Bankbericht ---------------------------------

def _umbau() -> dict:
    """Beispiel nach einem erfundenen Umbau: Schlafen geteilt (neues Bad), Fenster breiter, Balkon entfällt."""
    return copy.deepcopy(UMBAU)


def test_vergleich_zweier_fassungen():
    from app.services.grundriss_vergleich import vergleichen
    e = vergleichen(GrundrissModell.model_validate(_beispiel()), GrundrissModell.model_validate(_umbau()))
    arten = {r.id: r.art for r in e.raeume}
    assert arten == {"bad": "neu", "balkon": "entfallen", "schlafen": "geaendert", "wohnen": "gleich"}
    schlafen = next(r for r in e.raeume if r.id == "schlafen")
    assert schlafen.angerechnet_vorher == Decimal("8.34") and schlafen.differenz == schlafen.angerechnet - Decimal("8.34")
    assert any(a.startswith("Grundfläche 9,54 m²") for a in schlafen.aenderungen)
    assert [(w.art, w.id) for w in e.waende] == [("neu", "i-2")]
    assert {(o.art, o.id) for o in e.oeffnungen} == {("neu", "t-2"), ("geaendert", "f-1")}
    assert "Breite 1,20 m → 1,50 m" in next(o.beschreibung for o in e.oeffnungen if o.id == "f-1")
    assert e.wohnflaeche_vorher == Decimal("23.47") and not e.grob
    m = e.markierung
    assert ("og1", "i-2") in m.waende_neu and ("og1", "bad") in m.raeume_neu and ("og1", "f-1") in m.oeffnungen_geaendert
    assert [r.id for r in m.raeume_entfallen["og1"]] == ["balkon"]


def test_vergleich_nach_neuem_import_mit_anderen_ids():
    from app.services.grundriss_vergleich import vergleichen
    neu = _beispiel()
    g0 = neu["geschosse"][0]
    g0["id"] = "eg"
    umbenennen = {w["id"]: f"w{i}" for i, w in enumerate(g0["waende"])}
    for w in g0["waende"]:
        w["id"] = umbenennen[w["id"]]
        w["von"], w["bis"] = w["bis"], w["von"]  # andere Laufrichtung, gleiche Lage
    for o in g0["oeffnungen"]:
        o["wand_id"] = umbenennen[o["wand_id"]]
    for r in g0["raeume"]:
        r["id"] = "r-" + r["id"]
    e = vergleichen(GrundrissModell.model_validate(_beispiel()), GrundrissModell.model_validate(neu))
    # Räume über den Namen, Wände über die Lage gefunden; Öffnungen gelten als verschoben, weil die Wand andersherum läuft
    assert {r.art for r in e.raeume} == {"gleich"} and {r.zuordnung for r in e.raeume} == {"name"}
    assert e.waende == []
    # Ohne passende Namen bleibt nur der grobe Vergleich
    for r in g0["raeume"]:
        r["name"] = "TEST " + r["id"]
    e = vergleichen(GrundrissModell.model_validate(_beispiel()), GrundrissModell.model_validate(neu))
    assert e.grob and any("nur die Summen" in h for h in e.hinweise)


def test_vergleichszeichnung_markiert_aenderungen():
    from app.services.grundriss_svg import zeichnen
    from app.services.grundriss_vergleich import vergleichen
    neu = GrundrissModell.model_validate(_umbau())
    e = vergleichen(GrundrissModell.model_validate(_beispiel()), neu)
    svg = zeichnen(neu, markierung=e.markierung)
    assert 'class="markiert-neu"' in svg and 'class="markiert-geaendert"' in svg and 'class="raum-neu"' in svg
    assert "Balkon (entfallen)" in svg and 'class="raum-entfallen"' in svg
    # Ohne Markierung keine Vergleichsstile
    assert "markiert-" not in zeichnen(neu)


def test_api_vergleich(client, einheit):
    alt = client.post(f"/einheiten/{einheit}/grundrisse", json={"inhalt": json.dumps(_beispiel()), "gueltig_ab": "2025-01-01"}).json()["id"]
    neu = client.post(f"/einheiten/{einheit}/grundrisse", json={"inhalt": json.dumps(_umbau()), "gueltig_ab": "2026-01-01"}).json()["id"]
    # Reihenfolge egal: verglichen wird immer früher → später
    for gid, mit in ((neu, alt), (alt, neu)):
        r = client.get(f"/einheiten/{einheit}/grundrisse/{gid}/vergleich", params={"mit": mit})
        assert r.status_code == 200, r.text
        v = r.json()
        assert v["vorher"]["id"] == alt and v["nachher"]["id"] == neu
        assert v["wohnflaeche_vorher"] == "23.47" and Decimal(v["differenz"]) == Decimal(v["wohnflaeche"]) - Decimal("23.47")
        assert v["gezeichnet"] is True
    svg = client.get(f"/einheiten/{einheit}/grundrisse/{neu}/vergleich.svg", params={"mit": alt})
    assert svg.status_code == 200 and "markiert-neu" in svg.text
    assert client.get(f"/einheiten/{einheit}/grundrisse/{neu}/vergleich", params={"mit": neu}).status_code == 422
    assert client.get(f"/einheiten/{einheit}/grundrisse/{neu}/vergleich", params={"mit": 99999}).status_code == 404


def _bankbericht_text(client, einheit, monkeypatch) -> bytes:
    from reportlab import rl_config
    monkeypatch.setattr(rl_config, "pageCompression", 0)
    objekt = client.get(f"/einheiten/{einheit}").json()["immobilie_id"]
    r = client.get(f"/reports/immobilien/{objekt}/bank")
    assert r.status_code == 200, r.text
    return r.content


def test_bankbericht_zeigt_nur_gepruefte_digitale_fassung(client, einheit, monkeypatch):
    gid = client.post(f"/einheiten/{einheit}/grundrisse", json={"inhalt": json.dumps(_beispiel()), "gueltig_ab": "2025-01-01"}).json()["id"]
    pdf = _bankbericht_text(client, einheit, monkeypatch)
    assert b"Digitaler Grundriss" not in pdf  # Entwurf kommt nicht in den Bericht
    client.patch(f"/einheiten/{einheit}/grundrisse/{gid}", json={"status": "geprueft"})
    pdf = _bankbericht_text(client, einheit, monkeypatch)
    assert b"Digitaler Grundriss, g" in pdf and b"01.01.2025" in pdf
    assert b"Wohnen/Kochen" in pdf and b"14,00 m" in pdf
    # Nur mit Maßen erfasst: keine Zeichnung, kein Abbruch
    client.post(f"/einheiten/{einheit}/grundrisse", json={"inhalt": json.dumps(_von_hand()), "gueltig_ab": "2025-06-01"})
    hand = client.get(f"/einheiten/{einheit}/grundrisse").json()[0]["id"]
    client.patch(f"/einheiten/{einheit}/grundrisse/{hand}", json={"status": "geprueft"})
    assert b"Digitaler Grundriss" not in _bankbericht_text(client, einheit, monkeypatch)


def test_pdf_zeichnung_aus_denselben_formen():
    from reportlab.graphics.shapes import PolyLine, String

    from app.reports.grundriss_zeichnung import MIN_SCHRIFT, als_drawing
    from app.services.grundriss_svg import szene
    s = szene(GrundrissModell.model_validate(_beispiel()))
    d = als_drawing(s, 200, 150)
    assert d.width <= 200.001 and d.height <= 150.001
    texte = [c.text for c in d.contents if isinstance(c, String)]
    assert "Wohnen/Kochen" in texte and "14,00 m²" in texte
    assert all(c.fontSize >= MIN_SCHRIFT for c in d.contents if isinstance(c, String))
    assert sum(isinstance(c, PolyLine) for c in d.contents) == 3  # drei Türschwenks
