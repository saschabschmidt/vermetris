"""Punkt 11, Teil 2 (07.12.2026): Aufstellung Untervermietung (Anlage V-Sonstige), Phasentrennung in der
Anlage V, AfA-Beginn-Hinweis und Kennzahlen ohne rein angemietete Objekte. Nur synthetische TEST-Daten."""


def _objekt(client, name):
    return client.post("/immobilien/", json={"name": name, "adresse": "Weg 1", "bundesland": "NW"}).json()["id"]


def _einheit(client, o, typ, bez):
    return client.post("/einheiten/", json={"immobilie_id": o, "typ": typ, "bezeichnung": bez}).json()["id"]


def _vertrag(client, e, kalt, nk, name="TEST-Untermieter"):
    m = client.post("/miete/mieter", json={"vorname": "U.", "nachname": name}).json()["id"]
    r = client.post("/miete/vertraege", json={"einheit_id": e, "mieter_id": m, "startdatum": "2025-01-01",
                                              "erste_kondition": {"kaltmiete": kalt, "nk_vorauszahlung": nk}})
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


def _zahlen(client, v, tag, monat):
    konto = client.get(f"/miete/vertraege/{v}/mietkonto").json()
    fs = [f for f in konto["forderungen"] if f["monat"] == monat and f["betrag"] > 0]
    betrag = sum(f["betrag"] for f in fs)
    zid = client.post("/miete/zahlungen", json={"mietvertrag_id": v, "datum": tag, "betrag": betrag, "art": "miete"}).json()["id"]
    r = client.post(f"/miete/zahlungen/{zid}/zuordnungen", json=[{"forderung_id": f["id"], "betrag": f["betrag"]} for f in fs])
    assert r.status_code == 201, r.text


def _ausgabe(client, o, e, datum, kategorie, betrag):
    r = client.post("/ausgaben", json={"datum": datum, "bezahlt_am": datum, "immobilie_id": o, "einheit_id": e,
                                       "positionen": [{"kategorie": kategorie, "betrag": betrag}]})
    assert r.status_code == 201, r.text


def _anmieten(client, *einheiten):
    r = client.post("/anmietungen", json={"hauptvermieter": "TEST-Hauptvermieter", "beginn": "2025-01-01",
                                          "einheiten": [{"einheit_id": e} for e in einheiten]})
    assert r.status_code == 201, r.text


def test_kauf_zur_jahresmitte_trennt_phasen_genau_einmal(client):
    o = _objekt(client, "TEST-Haus Kauf")
    e = _einheit(client, o, "Wohnung", "WE 1")
    _anmieten(client, e)
    v = _vertrag(client, e, 800, 150)
    for m in range(1, 13):
        if m == 5:
            continue
        _zahlen(client, v, f"2025-{m:02d}-03", f"2025-{m:02d}-01")
    _zahlen(client, v, "2025-08-20", "2025-05-01")    # Rückstand aus Mai, nach dem Kauf bezahlt → Untervermietung
    _zahlen(client, v, "2025-12-30", "2026-01-01")    # Vorauszahlung für Januar → Eigentumsphase, Steuerjahr 2025
    for m in range(1, 7):
        _ausgabe(client, o, e, f"2025-{m:02d}-01", "hauptmiete", 700)
    _ausgabe(client, o, e, "2025-04-10", "instandhaltung", 100)   # Anmietungsphase
    _ausgabe(client, o, e, "2025-09-10", "instandhaltung", 200)   # Eigentumsphase
    r = client.post("/erwerbe", json={"datum": "2025-07-01", "kaufpreis": 200000, "einheit_ids": [e],
                                     "gebaeudeanteil_methode": "kaufvertrag", "gebaeudeanteil": 80, "afa_satz": 2, "baujahr": 1990})
    assert r.status_code == 201, r.text

    v_anlage = client.get("/steuer/aufstellung", params={"immobilie_id": o, "jahr": 2025}).json()
    zeilen = {x["zeile"]: x["betrag"] for x in v_anlage["einnahmen"]}
    assert zeilen["Mieteinnahmen (Kaltmiete, Stellplätze)"] == 7 * 800   # Juli–Dezember und Januar 2026
    assert zeilen["Umlagen (Nebenkostenvorauszahlungen)"] == 7 * 150
    assert v_anlage["werbungskosten_summe"] == 200
    assert v_anlage["afa"][0]["betrag"] == 1600  # 2 % von 160 000 für sechs Monate
    assert any("Aufstellung Untervermietung" in h and "5.800,00" in h for h in v_anlage["hinweise"])

    uv = client.get("/steuer/untervermietung", params={"jahr": 2025}).json()
    assert len(uv["anmietungen"]) == 1
    a = uv["anmietungen"][0]
    ein = {x["zeile"]: x["betrag"] for x in a["einnahmen"]}
    assert ein == {"Untermiete": 6 * 800, "Umlagen (Nebenkostenvorauszahlungen)": 6 * 150}
    wk = {x["zeile"]: x["betrag"] for x in a["werbungskosten"]}
    assert wk == {"Miete an Hauptvermieter (Untervermietung)": 4200, "Instandhaltung und Reparaturen": 100}
    assert a["ergebnis"] == 5700 - 4300 and uv["ergebnis"] == 1400
    assert "Zeile 31" in uv["zeile"]
    # Jede Zahlung genau einmal: Summe beider Aufstellungen = alle Mietzahlungen 2025
    assert sum(zeilen.values()) + a["einnahmen_summe"] == 13 * 950


def test_ohne_kauf_wohnung_und_garage_nur_anlage_v_sonstige_und_kennzahlen(client):
    eigen = _objekt(client, "TEST-Eigenes Haus")
    eigen_e = _einheit(client, eigen, "Wohnung", "E 1")
    assert client.post("/erwerbe", json={"datum": "2020-01-01", "kaufpreis": 100000, "einheit_ids": [eigen_e]}).status_code == 201
    _vertrag(client, eigen_e, 500, 0, "TEST-Mieter Eigen")
    o = _objekt(client, "TEST-Angemietet")
    whg = _einheit(client, o, "Wohnung", "WE 3")
    garage = _einheit(client, o, "Garage", "G 1")
    _anmieten(client, whg, garage)
    v1 = _vertrag(client, whg, 900, 0, "TEST-Unter A")
    v2 = _vertrag(client, garage, 60, 0, "TEST-Unter B")
    for jahr in (2025, 2026):
        _zahlen(client, v1, f"{jahr}-03-03", f"{jahr}-03-01")
        _zahlen(client, v2, f"{jahr}-03-03", f"{jahr}-03-01")
        _ausgabe(client, o, whg, f"{jahr}-03-01", "hauptmiete", 750)
        _ausgabe(client, o, garage, f"{jahr}-03-01", "hauptmiete", 40)
    for jahr in (2025, 2026):
        anlage_v = client.get("/steuer/aufstellung", params={"immobilie_id": o, "jahr": jahr}).json()
        assert anlage_v["einnahmen_summe"] == 0 and anlage_v["werbungskosten_summe"] == 0
        uv = client.get("/steuer/untervermietung", params={"jahr": jahr}).json()
        a = uv["anmietungen"][0]
        assert a["einheiten"] == ["WE 3", "G 1"]
        assert a["einnahmen_summe"] == 960 and a["werbungskosten_summe"] == 790 and uv["ergebnis"] == 170
    k = client.get("/kennzahlen", params={"jahr": 2025}).json()
    objekte = {x["name"]: x for x in k["objekte"]}
    assert objekte["TEST-Angemietet"]["nur_angemietet"] is True
    assert objekte["TEST-Eigenes Haus"]["nur_angemietet"] is False
    assert not any("fehlt die Basis" in h for h in k["hinweise"])
    assert any("Nur angemietete Objekte" in h for h in k["hinweise"])
    assert k["summe"]["anschaffungskosten"] == objekte["TEST-Eigenes Haus"]["anschaffungskosten"]


def test_afa_beginn_vor_uebergang_gibt_hinweis(client):
    o = _objekt(client, "TEST-AfA")
    e = _einheit(client, o, "Wohnung", "W")
    r = client.post("/erwerbe", json={"datum": "2025-07-01", "afa_beginn": "2025-01-01", "kaufpreis": 100000, "einheit_ids": [e],
                                     "gebaeudeanteil_methode": "kaufvertrag", "gebaeudeanteil": 80, "afa_satz": 2})
    assert r.status_code == 201, r.text
    a = client.get("/steuer/aufstellung", params={"immobilie_id": o, "jahr": 2025}).json()
    assert any("vor dem Übergang" in h for h in a["afa"][0]["hinweise"])


def test_ohne_anmietung_leer(client):
    uv = client.get("/steuer/untervermietung", params={"jahr": 2025}).json()
    assert uv["anmietungen"] == [] and uv["ergebnis"] == 0
