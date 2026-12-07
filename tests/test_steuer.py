"""Steuerliche Aufstellung nach Anlage V."""


def _stamm(client):
    o = client.post("/immobilien/", json={"name": "Lindenhof", "adresse": "Lindenstr. 12", "bundesland": "NW"}).json()["id"]
    e = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "WE 1"}).json()["id"]
    m = client.post("/miete/mieter", json={"vorname": "M.", "nachname": "TEST-Becker"}).json()["id"]
    v = client.post("/miete/vertraege", json={"einheit_id": e, "mieter_id": m, "startdatum": "2025-01-01",
                                              "erste_kondition": {"kaltmiete": 800, "nk_vorauszahlung": 150}}).json()["id"]
    return o, e, v


def _zahlen(client, v, tag, monat):
    konto = client.get(f"/miete/vertraege/{v}/mietkonto").json()
    fs = [f for f in konto["forderungen"] if f["monat"] == monat]
    zid = client.post("/miete/zahlungen", json={"mietvertrag_id": v, "datum": tag, "betrag": 950, "art": "miete"}).json()["id"]
    r = client.post(f"/miete/zahlungen/{zid}/zuordnungen", json=[{"forderung_id": f["id"], "betrag": f["betrag"]} for f in fs])
    assert r.status_code == 201, r.text


def test_aufstellung_einnahmen_werbungskosten_afa(client):
    o, e, v = _stamm(client)
    r = client.post("/erwerbe", json={"datum": "2024-04-15", "kaufpreis": 300000, "nebenkosten": 30000, "einheit_ids": [e],
                                     "gebaeudeanteil_methode": "kaufvertrag", "gebaeudeanteil": 80, "afa_satz": 2, "baujahr": 1990})
    assert r.status_code == 201, r.text
    _zahlen(client, v, "2025-01-05", "2025-01-01")
    _zahlen(client, v, "2025-12-30", "2026-01-01")  # Zufluss 2025, wirtschaftlich 2026
    client.post("/ausgaben", json={"datum": "2025-03-01", "bezahlt_am": "2025-03-01", "immobilie_id": o, "positionen": [
        {"kategorie": "grundsteuer", "betrag": 200}, {"kategorie": "weg_ruecklage", "betrag": 100}]})
    client.post("/ausgaben", json={"datum": "2025-06-01", "immobilie_id": o, "positionen": [{"kategorie": "instandhaltung", "betrag": 500}]})

    a = client.get("/steuer/aufstellung", params={"immobilie_id": o, "jahr": 2025}).json()
    zeilen = {x["zeile"]: x["betrag"] for x in a["einnahmen"]}
    assert zeilen["Mieteinnahmen (Kaltmiete, Stellplätze)"] == 1600 and zeilen["Umlagen (Nebenkostenvorauszahlungen)"] == 300
    assert a["einnahmen_summe"] == 1900 and a["werbungskosten_summe"] == 200
    assert a["nicht_abziehbar"] == [{"zeile": "Zuführung zur WEG-Erhaltungsrücklage", "betrag": 100.0}]
    afa = a["afa"][0]
    assert afa["bemessungsgrundlage"] == 264000 and afa["betrag"] == 5280 and afa["restwert"] == 264000 - 3960 - 5280
    assert a["ergebnis"] == 1900 - 200 - 5280
    assert any("Jahreswechsel" in h and "30.12.2025" in h for h in a["hinweise"])
    assert any("noch nicht bezahlt" in h for h in a["hinweise"])
    erstes = client.get("/steuer/aufstellung", params={"immobilie_id": o, "jahr": 2024}).json()
    assert erstes["afa"][0]["betrag"] == 3960  # April bis Dezember

    c = client.get("/steuer/aufstellung/csv", params={"immobilie_id": o, "jahr": 2025})
    assert c.status_code == 200 and c.headers["content-type"].startswith("text/csv")
    text = c.content.decode("utf-8")
    assert text.startswith("﻿") and "5280,00" in text and "Summe einschließlich AfA" in text
    p = client.get("/steuer/aufstellung/pdf", params={"immobilie_id": o, "jahr": 2025})
    assert p.status_code == 200 and p.content.startswith(b"%PDF")


def test_afa_endet_beim_restwert_und_mehrere_objekte(client):
    o, e, _ = _stamm(client)
    p = client.post("/immobilien/", json={"name": "Zweites", "adresse": "B"}).json()["id"]
    e2 = client.post("/einheiten/", json={"immobilie_id": p, "typ": "Garage", "bezeichnung": "G 1"}).json()["id"]
    er = client.post("/erwerbe", json={"datum": "2000-01-01", "kaufpreis": 100000, "einheit_ids": [e, e2], "gebaeudeanteil": 50, "afa_satz": 4}).json()
    a = client.get("/steuer/aufstellung", params={"immobilie_id": o, "jahr": 2025}).json()
    assert a["afa"][0]["betrag"] == 0 and any("Kaufpreisanteile" in h for h in a["afa"][0]["hinweise"])
    # Kaufpreisanteile 80 000 / 20 000; 4 % von 50 000 = 2 000 je Jahr, nach 25 Jahren (2024) abgeschrieben
    client.patch(f"/einheiten/{e}", json={"kaufpreisanteil": 80000})
    client.patch(f"/einheiten/{e2}", json={"kaufpreisanteil": 20000})
    a = client.get("/steuer/aufstellung", params={"immobilie_id": o, "jahr": 2010}).json()
    assert a["afa"][0]["betrag"] == 1600 and a["afa"][0]["anteil_objekt"] == 0.8
    assert client.get("/steuer/aufstellung", params={"immobilie_id": o, "jahr": 2025}).json()["afa"][0]["betrag"] == 0
    assert client.get("/steuer/aufstellung", params={"immobilie_id": p, "jahr": 2010}).json()["afa"][0]["betrag"] == 400
    assert er["id"]


def test_arbeitshilfe_eingaben_und_hinweis(client):
    o, e, _ = _stamm(client)
    r = client.post("/erwerbe", json={"datum": "2024-01-10", "kaufpreis": 250000, "einheit_ids": [e], "gebaeudeanteil_methode": "arbeitshilfe",
                                     "gebaeudeanteil": 72.35, "afa_satz": 2,
                                     "arbeitshilfe": {"grundstuecksflaeche": 812, "bodenrichtwert": 420, "miteigentumsanteil_zaehler": 125,
                                                      "miteigentumsanteil_nenner": 1000, "wohnflaeche": 74, "ergebnis_vom": "2024-02-01"}})
    assert r.status_code == 201, r.text
    er = r.json()
    assert er["arbeitshilfe"]["bodenrichtwert"] == 420 and er["arbeitshilfe"]["ergebnis_vom"] == "2024-02-01"
    assert er["gebaeudeanteil"] == 72.35
    a = client.get("/steuer/aufstellung", params={"immobilie_id": o, "jahr": 2025}).json()
    assert any("IX R 26/19" in h for h in a["afa"][0]["hinweise"])
    leer = client.patch(f"/erwerbe/{er['id']}", json={"arbeitshilfe": None, "gebaeudeanteil_methode": "frei"}).json()
    assert leer["arbeitshilfe"] is None and leer["gebaeudeanteil_methode"] == "frei"
    assert client.get("/steuer/aufstellung", params={"immobilie_id": 9999}).status_code == 404



def test_csv_textfelder_neutralisieren_excel_formeln():
    from app.api.steuer import _csv_text
    for versuch in ("=2+3", "+SUMME(1;2)", "-1+2", "@HYPERLINK(A1)",
                    "  =1+1", "\t=2+2", "\r\n@sum(A1:A3)"):
        assert _csv_text(versuch) == "'" + versuch
    assert _csv_text("Hausgeld · Reparatur") == "Hausgeld · Reparatur"
    assert _csv_text("12.05.2025") == "12.05.2025"


def test_steuer_csv_ist_textsicher_aber_betraege_bleiben_zahlen(client):
    o, e, _ = _stamm(client)
    r = client.post("/erwerbe", json={
        "datum": "2024-04-15", "kaufpreis": 300000,
        "einheit_ids": [e], "gebaeudeanteil": 80, "afa_satz": 2,
        "bezeichnung": "=HYPERLINK(\"https://example.com\")"
    })
    assert r.status_code == 201, r.text
    csv = client.get("/steuer/aufstellung/csv", params={"immobilie_id": o, "jahr": 2025})
    assert csv.status_code == 200
    text = csv.content.decode("utf-8")
    assert "'=HYPERLINK" in text
    assert "4800,00" in text  # 300.000 EUR * 80 % Gebaeudeanteil * 2 % AfA
