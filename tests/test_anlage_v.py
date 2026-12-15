"""Anlage V nach Vordruckzeilen (Z-1 bis Z-3, 15.12.2026)."""
import csv
import io
import zipfile

import pytest

from app.services import anlage_v
from app.services import kategorien as K

# Abgleich mit den amtlichen Vordrucken (Formular-Management-System der Bundesfinanzverwaltung,
# 034032_24 und 034032_25): Schlüssel → (Eintragungszeile, Kennzahl, Zeile der Kennzahl)
ERWARTET_GEMEINSAM = {
    "miete_wohnungen": ("13", "01", "15"),
    "miete_andere_raeume": ("16", "02", "18"),
    "miete_angehoerige": ("19", "03", None),
    "umlagen": ("20", "04", None),
    "umlagen_abrechnung": ("21", "11", None),
    "fruehere_jahre": ("25", "06", None),
    "garagen": ("26", "07", None),
    "sonstige_einnahmen": ("29", "08", "31"),
    "summe_einnahmen": ("32", None, None),
    "afa_gebaeude": ("33", "30", "35"),
    "schuldzinsen": ("46", "33", "48"),
    "geldbeschaffung": ("49", "34", "51"),
    "erhaltung": ("55", "36", None),
    "umgelegte_kosten": ("73", "52", "75"),
    "nicht_umgelegte_kosten": ("76", "48", "78"),
    "sonstige_kosten": ("80", "49", "82"),
    "summe_werbungskosten": ("83", None, None),
    "ueberschuss": ("85", None, None),
}


@pytest.mark.parametrize("jahr,wohnflaeche_zeile", [(2024, "10"), (2025, "11")])
def test_vordruck_zeilen_und_kennzahlen(jahr, wohnflaeche_zeile):
    felder = anlage_v.vordruck(jahr)
    for schluessel, (zeile, kz, kz_zeile) in ERWARTET_GEMEINSAM.items():
        f = felder[schluessel]
        assert (f.zeile, f.kz, f.kz_zeile) == (zeile, kz, kz_zeile), schluessel
    assert (felder["wohnflaeche"].zeile, felder["wohnflaeche"].kz) == (wohnflaeche_zeile, "54")
    assert felder["aktenzeichen"].zeile == "6"
    assert ("kaufvertrag" in felder) == (jahr == 2025)
    assert anlage_v.vordruck(2023) is None


def test_jede_grundkategorie_hat_eine_zeile():
    """Neue Grundkategorien brauchen eine Zuordnung zum Vordruck (oder sind bewusst nicht abziehbar)."""
    ohne = {k.schluessel for k in K.GRUNDKATEGORIEN} - set(anlage_v.KATEGORIEN)
    assert ohne == {"weg_ruecklage", "hauptmiete"}
    for art in ("miete", "umlagen", "betriebskosten_nachzahlung", "betriebskosten_erstattung", "ohne_zuordnung",
                "sonstige", "mietrueckzahlung", "titelzinsen", "titelkosten"):
        assert art in anlage_v.EINNAHMEN


def _stamm(client):
    o = client.post("/immobilien/", json={"name": "Lindenhof", "adresse": "Lindenstr. 12", "bundesland": "NW"}).json()["id"]
    e = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "WE 1", "flaeche": 62.5,
                                         "grundsteuer_aktenzeichen": "TEST-123"}).json()["id"]
    m = client.post("/miete/mieter", json={"vorname": "M.", "nachname": "TEST-Becker"}).json()["id"]
    v = client.post("/miete/vertraege", json={"einheit_id": e, "mieter_id": m, "startdatum": "2025-01-01",
                                              "erste_kondition": {"kaltmiete": 800, "nk_vorauszahlung": 150}}).json()["id"]
    r = client.post("/erwerbe", json={"datum": "2024-04-15", "vertragsdatum": "2024-02-01", "kaufpreis": 300000,
                                     "nebenkosten": 30000, "einheit_ids": [e], "gebaeudeanteil_methode": "kaufvertrag",
                                     "gebaeudeanteil": 80, "afa_satz": 2, "baujahr": 1990})
    assert r.status_code == 201, r.text
    konto = client.get(f"/miete/vertraege/{v}/mietkonto").json()
    fs = [f for f in konto["forderungen"] if f["monat"] == "2025-01-01"]
    zid = client.post("/miete/zahlungen", json={"mietvertrag_id": v, "datum": "2025-01-05", "betrag": 950, "art": "miete"}).json()["id"]
    r = client.post(f"/miete/zahlungen/{zid}/zuordnungen", json=[{"forderung_id": f["id"], "betrag": f["betrag"]} for f in fs])
    assert r.status_code == 201, r.text
    r = client.post("/ausgaben", json={"datum": "2025-03-01", "bezahlt_am": "2025-03-01", "immobilie_id": o, "positionen": [
        {"kategorie": "grundsteuer", "betrag": 200}, {"kategorie": "verwaltung", "betrag": 120},
        {"kategorie": "instandhaltung", "betrag": 500}, {"kategorie": "schuldzinsen", "betrag": 900},
        {"kategorie": "weg_ruecklage", "betrag": 100}]})
    assert r.status_code == 201, r.text
    return o


def test_aufstellung_mit_zeile_und_kennzahl(client):
    o = _stamm(client)
    a = client.get("/steuer/aufstellung", params={"immobilie_id": o, "jahr": 2025}).json()
    assert a["formularjahr"] == 2025
    einnahmen = {x["zeile"]: x["vordruck"] for x in a["einnahmen"]}
    assert (einnahmen["Mieteinnahmen (Kaltmiete, Stellplätze)"]["zeile"], einnahmen["Mieteinnahmen (Kaltmiete, Stellplätze)"]["kz"]) == ("13", "01")
    assert einnahmen["Umlagen (Nebenkostenvorauszahlungen)"]["kz"] == "04"
    posten = {p["zeile"]: p["vordruck"] for g in a["werbungskosten"] for p in g["posten"]}
    assert {k: (v["zeile"], v["kz"]) for k, v in posten.items()} == {
        "Grundsteuer": ("73", "52"), "Verwaltung": ("76", "48"),
        "Instandhaltung und Reparaturen": ("55", "36"), "Schuldzinsen": ("46", "33")}
    assert a["afa"][0]["vordruck"]["kz"] == "30"
    assert a["nicht_abziehbar"] == [{"zeile": "Zuführung zur WEG-Erhaltungsrücklage", "betrag": 100.0}]

    # Jahr ohne hinterlegten Vordruck: Aufstellung unverändert, keine Zuordnung
    alt = client.get("/steuer/aufstellung", params={"immobilie_id": o, "jahr": 2023}).json()
    assert alt["formularjahr"] is None and all(x["vordruck"] is None for x in alt["einnahmen"])


def test_werte_in_vordruckreihenfolge(client, db_session):
    from app.models import Immobilie
    from app.services.steuer import aufstellung

    o = _stamm(client)
    a = aufstellung(db_session, db_session.get(Immobilie, o), 2025)
    w = anlage_v.werte(a)
    zeilen = [(z["zeile"], z["kz"]) for z in w["zeilen"]]
    assert zeilen == [("13", "01"), ("20", "04"), ("32", None), ("33", "30"), ("46", "33"), ("55", "36"),
                      ("73", "52"), ("76", "48"), ("83", None), ("85", None)]
    assert w["einnahmen"] == a["einnahmen_summe"] and w["werbungskosten"] == a["werbungskosten_gesamt"]
    assert w["zeilen"][-1]["betrag"] == a["ergebnis"]
    assert not w["ohne_zuordnung"]
    assert a["allgemein"]["wohnflaeche"] == 62.5 or float(a["allgemein"]["wohnflaeche"]) == 62.5
    with pytest.raises(ValueError, match="Formularjahr 2023"):
        anlage_v.werte(aufstellung(db_session, db_session.get(Immobilie, o), 2023))


def test_nachzahlung_und_erstattung_in_kennzahl_11():
    a = {"jahr": 2024, "einnahmen": [
        {"zeile": "Nachzahlungen aus Betriebskostenabrechnungen", "betrag": 120, "art": "betriebskosten_nachzahlung"},
        {"zeile": "Erstattungen aus Betriebskostenabrechnungen", "betrag": -45, "art": "betriebskosten_erstattung"},
        {"zeile": "Sonstige Zahlungen der Mieter", "betrag": 30, "art": "sonstige"},
    ], "werbungskosten": [], "afa": []}
    w = anlage_v.werte(anlage_v.anreichern(a))
    kz11 = next(z for z in w["zeilen"] if z["kz"] == "11")
    assert float(kz11["betrag"]) == 75 and kz11["zeile"] == "21"
    assert [x["zeile"] for x in w["ohne_zuordnung"]] == ["Sonstige Zahlungen der Mieter"]
    assert a["einnahmen"][2]["vordruck"] is None


def test_pdf_csv_und_uebergabepaket(client):
    o = _stamm(client)
    r = client.get("/steuer/anlage-v/pdf", params={"immobilie_id": o, "jahr": 2025})
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    assert "werte_anlage_v_2025" in r.headers["content-disposition"]
    assert client.get("/steuer/anlage-v/pdf", params={"immobilie_id": o, "jahr": 2023}).status_code == 422

    zeilen = list(csv.reader(io.StringIO(client.get("/steuer/aufstellung/csv", params={"immobilie_id": o, "jahr": 2025})
                                         .content.decode("utf-8-sig")), delimiter=";"))
    assert zeilen[0][-1] == "Zeile/Kz. Anlage V 2025"
    assert ["Werbungskosten", "Grundsteuer und öffentliche Abgaben", "Grundsteuer", "200,00", "73 · Kz 52"] in zeilen

    z = zipfile.ZipFile(io.BytesIO(client.get("/steuer/paket.zip", params={"immobilie_id": o, "jahr": 2025}).content))
    assert z.read("werte-anlage-v.pdf").startswith(b"%PDF")
    einzel = list(csv.reader(io.StringIO(z.read("einzelposten.csv").decode("utf-8-sig")), delimiter=";"))
    assert einzel[0][-1] == "Zeile/Kz. Anlage V 2025"
    assert any(x[2] == "Schuldzinsen" and x[-1] == "46 · Kz 33" for x in einzel)
    assert any(x[1] == "Nicht abgezogen" and x[-1] == "" for x in einzel)
    assert "werte-anlage-v.pdf" in z.read("liesmich.txt").decode("utf-8")

    alt = zipfile.ZipFile(io.BytesIO(client.get("/steuer/paket.zip", params={"immobilie_id": o, "jahr": 2023}).content))
    assert "werte-anlage-v.pdf" not in alt.namelist()


def test_je_aktenzeichen(client):
    _stamm(client)
    a = client.get("/steuer/aufstellung", params={"aktenzeichen": "TEST-123", "jahr": 2025}).json()
    assert a["formularjahr"] == 2025
    assert all(p["vordruck"] for g in a["werbungskosten"] for p in g["posten"])
    r = client.get("/steuer/anlage-v/pdf", params={"aktenzeichen": "TEST-123", "jahr": 2025})
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
