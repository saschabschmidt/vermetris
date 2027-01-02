"""Immobilienaufstellung für die Bank mit Baujahr, Grundstücksfläche und Grundschuld (nur erfundene TEST-Werte)."""
import csv
import io
from datetime import date
from types import SimpleNamespace as NS

import pytest
from openpyxl import load_workbook

PFAD = "/banktabellen/immobilienaufstellung"
JAHR = date.today().year


def _neu(client, pfad, **daten):
    r = client.post(pfad, json=daten)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _lesen(client, **params):
    r = client.get(PFAD, params=params)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def bestand(client):
    """Ein Zweifamilienhaus und eine Eigentumswohnung mit Stellplatz; ein Darlehen für die Wohnung, eines fürs Haus."""
    h = _neu(client, "/immobilien/", name="TEST-Haus", adresse="TEST-Weg 1", baujahr=1965, grundstuecksflaeche=620.5)
    w = _neu(client, "/immobilien/", name="TEST-WEG", adresse="TEST-Allee 5")
    h1 = _neu(client, "/einheiten/", immobilie_id=h, typ="Wohnung", bezeichnung="TEST-H1", flaeche=80)
    h2 = _neu(client, "/einheiten/", immobilie_id=h, typ="Wohnung", bezeichnung="TEST-H2", flaeche=70)
    e1 = _neu(client, "/einheiten/", immobilie_id=w, typ="Wohnung", bezeichnung="TEST-W1", flaeche=50, mea_zaehler=100, mea_nenner=1000)
    sp = _neu(client, "/einheiten/", immobilie_id=w, typ="Stellplatz", bezeichnung="TEST-SP")
    _neu(client, "/erwerbe", bezeichnung="TEST-Hauskauf", datum="2019-03-01", kaufpreis=400000, nebenkosten=0, einheit_ids=[h1, h2])
    kw = _neu(client, "/erwerbe", bezeichnung="TEST-Wohnungskauf", datum="2021-03-01", kaufpreis=150000, nebenkosten=0, einheit_ids=[e1, sp], baujahr=1998)
    dh = _neu(client, "/finanzierung/darlehen", immobilie_id=h, kreditgeber="TEST-Bank Eins", ursprungsbetrag=300000, restschuld=200000, rate=1200, zinssatz=2.5,
              end_zinsbindung="2031-06-30", grundschuld=320000)
    dw = _neu(client, "/finanzierung/darlehen", immobilie_id=w, kreditgeber="TEST-Bank Zwei", ursprungsbetrag=100000, restschuld=90000, rate=400, zinssatz=3.75)
    for e, miete in ((h1, 800), (h2, 700), (e1, 500)):
        mieter = _neu(client, "/miete/mieter", vorname="TEST", nachname=f"TEST-{e}")
        _neu(client, "/miete/vertraege", einheit_id=e, weitere_einheit_ids=[sp] if e == e1 else [], mieter_id=mieter,
             startdatum=f"{JAHR - 1}-01-01", erste_kondition={"kaltmiete": miete})
    return NS(h=h, w=w, h1=h1, h2=h2, e1=e1, sp=sp, kw=kw, dh=dh, dw=dw)


def test_felder_am_haus_und_darlehen(client, bestand):
    haus = f"/immobilien/{bestand.h}"
    assert client.get(haus).json()["grundstuecksflaeche"] == 620.5
    assert client.patch(haus, json={"baujahr": None}).json()["baujahr"] is None
    for falsch in ({"baujahr": 19}, {"grundstuecksflaeche": 0}, {"grundstuecksflaeche": -1}):
        assert client.patch(haus, json=falsch).status_code == 422, falsch
    darlehen = f"/finanzierung/darlehen/{bestand.dh}"
    assert client.patch(darlehen, json={"rate": 1250}).json()["grundschuld"] == 320000
    assert client.patch(darlehen, json={"grundschuld": 0}).json()["grundschuld"] == 0  # ausdrücklich ohne Grundschuld
    assert client.patch(darlehen, json={"grundschuld": -1}).status_code == 422


def test_ganzer_bestand_mit_summen(client, bestand):
    assert client.patch(f"/finanzierung/darlehen/{bestand.dw}", json={"grundschuld": 100000}).status_code == 200
    a = _lesen(client, je_erwerb=True)
    assert (a["auszug"], a["einheiten"], a["einheiten_gesamt"], a["kosten_jahr"]) == (False, 4, 4, None)
    haus, wohnung = a["zeilen"]
    assert (haus["name"], haus["objektart"], haus["baujahr"], haus["wohnflaeche"], haus["grundstueck"]) == ("TEST-Hauskauf", "Zweifamilienhaus", "1965", "150.00", "620.50")
    assert (haus["verkehrswert"], haus["wert_quelle"], haus["kaltmiete"], haus["restschuld"], haus["rate"]) == ("400000.00", "kaufpreis", "1500.00", "200000.00", "1200.00")
    [d] = haus["darlehen"]
    assert (d["kreditgeber"], d["zinssatz"], d["zinsbindung"], d["grundschuld"], d["anteil"]) == ("TEST-Bank Eins", "2.5", "2031-06-30", "320000.00", "1")
    # Baujahr der Wohnung aus dem Erwerb; Grundstücksfläche fehlt und wird zum Nachtragen genannt
    assert (wohnung["objektart"], wohnung["baujahr"], wohnung["grundstueck"]) == ("Eigentumswohnung, Stellplatz", "1998", None)
    assert a["offen"] == [{"feld": "Grundstücksfläche", "name": "TEST-WEG", "ziel": "objekt", "ziel_id": bestand.w}]
    s = a["summe"]
    assert (s["verkehrswert"], s["kaltmiete"], s["jahresnettokaltmiete"], s["restschuld"], s["rate"], s["grundschuld"], s["wohnflaeche"]) == (
        "550000.00", "2000.00", "24000.00", "290000.00", "1600.00", "420000.00", "200.00")


def test_fehlende_grundschuld_laesst_die_summe_leer(client, bestand):
    a = _lesen(client, je_erwerb=True)
    assert a["summe"]["grundschuld"] is None
    assert {"feld": "Grundschuld", "name": "Darlehen TEST-Bank Zwei", "ziel": "darlehen", "ziel_id": bestand.dw} in a["offen"]
    assert "Ohne Summe, weil Angaben fehlen: Grundschuld." in a["hinweise"]


def test_auszug_mit_anteiligem_darlehen(client, bestand, pdf_text):
    a = _lesen(client, einheit_ids=[bestand.h1])
    assert (a["auszug"], a["einheiten"], a["einheiten_gesamt"]) == (True, 1, 4)
    [z] = a["zeilen"]
    # Ohne Kaufpreisanteile nach Fläche: 80 von 150 m²
    assert (z["objektart"], z["restschuld"], z["grundschuld"], z["bemerkung"]) == ("Wohnung", "106666.67", "170666.67", "Darlehen anteilig")
    r = client.get(f"{PFAD}/export", params={"format": "pdf", "einheit_ids": [bestand.h1]})
    assert "immobilienaufstellung_auszug_" in r.headers["content-disposition"]
    text = pdf_text(r)
    assert "Auszug: 1 von 4 Einheiten des Bestands." in text
    assert "TEST-Bank Eins ¹" in text
    assert "53,3 % von 300.000,00 EUR" in text
    assert "finanziert auch 1 Einheit, die nicht zu dieser Auswahl gehört" in text


def test_nur_eigene_einheiten(client, bestand):
    fremd = _neu(client, "/einheiten/", immobilie_id=bestand.w, typ="Wohnung", bezeichnung="TEST-Gemietet", flaeche=30)
    verkauft = _neu(client, "/einheiten/", immobilie_id=bestand.w, typ="Wohnung", bezeichnung="TEST-Verkauft", flaeche=30)
    r = client.post("/anmietungen", json={"hauptvermieter": "TEST-Hauptvermieter", "beginn": f"{JAHR - 1}-01-01", "einheiten": [{"einheit_id": fremd}]})
    assert r.status_code == 201, r.text
    person = client.post("/eigentum/eigentuemer", json={"name": "TEST-Person"}).json()["id"]
    r = client.post("/eigentum/anteile", json={"einheit_ids": [verkauft], "eigentuemer_id": person, "anteil": "1/1", "gueltig_ab": "2015-01-01",
                                                "gueltig_bis": f"{JAHR - 1}-06-30"})
    assert r.status_code == 201, r.text
    a = _lesen(client, je_erwerb=True)
    assert (a["einheiten_gesamt"], a["auszug"], len(a["zeilen"])) == (4, False, 2)
    assert "Nicht enthalten, weil angemietet zur Untervermietung: TEST-Gemietet." in a["hinweise"]
    assert "Nicht enthalten, weil am Stichtag kein Eigentum erfasst: TEST-Verkauft." in a["hinweise"]
    assert client.get(PFAD, params={"einheit_ids": [fremd]}).status_code == 422


def test_excel_csv_und_kosten(client, bestand):
    _neu(client, "/ausgaben", datum=f"{JAHR - 1}-03-01", bezahlt_am=f"{JAHR - 1}-03-01", immobilie_id=bestand.h, positionen=[{"kategorie": "verwaltung", "betrag": 600}])
    client.patch("/immobilien/" + str(bestand.h), json={"name": "=TEST-Formel", "adresse": "=TEST-Weg 1"})
    spalte = f"Nicht umlegbare Kosten {JAHR - 1} [EUR]"

    def abruf(format, **mehr):
        r = client.get(f"{PFAD}/export", params={"format": format, "je_erwerb": True, **mehr})
        assert r.status_code == 200, r.text
        return r

    mappe = load_workbook(io.BytesIO(abruf("xlsx", mit_kosten=True).content))
    assert mappe.sheetnames == ["Immobilienaufstellung", "Darlehen"]
    blatt = mappe["Immobilienaufstellung"]
    kopf = [z.value for z in blatt[4]]
    haus, summe = ({k: z.value for k, z in zip(kopf, blatt[n])} for n in (5, 7))
    assert (haus["Position"], haus[spalte], haus["Zinssatz"], haus["Grundlage Verkehrswert"]) == ("TEST-Hauskauf", 600, "2,50 %", "K")
    assert blatt["B5"].data_type == "s" and haus["Anschrift"] != "=TEST-Weg 1"
    assert (summe["Position"], summe["Verkehrswert [EUR]"], summe["Grundschuld [EUR]"]) == ("Summe", 550000, None)
    assert [z.value for z in mappe["Darlehen"][5]][:4] == ["TEST-Hauskauf", "TEST-Bank Eins", 300000, 200000]

    zeilen = list(csv.reader(io.StringIO(abruf("csv").content.decode("utf-8-sig")), delimiter=";"))
    assert spalte not in zeilen[0]
    assert zeilen[1][zeilen[0].index("Grundschuld [EUR]")] == "320.000,00"
    assert zeilen[4][0] == "Gesamter Bestand: 4 Einheiten."


def test_gruppendarlehen_teilt_die_grundschuld(client, bestand):
    r = client.post("/finanzierung/darlehensgruppen/neu", json={
        "bezeichnung": "TEST-Gruppe", "kreditgeber": "TEST-Bank Drei", "ursprungsbetrag": 90000, "grundschuld": 120000,
        "verwendungen": [{"immobilie_id": bestand.h, "mittelverwendung": 60000}, {"immobilie_id": bestand.w, "mittelverwendung": 30000}]})
    assert r.status_code in (200, 201), r.text
    neu = [d["grundschuld"] for d in client.get("/finanzierung/darlehen").json() if d["kreditgeber"] == "TEST-Bank Drei"]
    assert sorted(neu) == [40000, 80000]
