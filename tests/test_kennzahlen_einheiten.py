"""Rendite-Kennzahlen je Einheit und je Erwerb."""
import pytest

FELDER = ("anschaffungskosten", "eigenkapital", "soll_kaltmiete", "einnahmen", "bewirtschaftungskosten", "kapitaldienst", "tilgung",
          "cashflow", "bruttorendite", "nettorendite", "kaufpreisfaktor", "dscr", "ek_rendite", "ek_rendite_mit_tilgung")


def _neu(client, pfad, **daten):
    r = client.post(pfad, json=daten)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _objekt(client, name="TEST-Haus"):
    return _neu(client, "/immobilien/", name=name, adresse="A")


def _einheit(client, objekt, name, typ="Wohnung", **daten):
    return _neu(client, "/einheiten/", immobilie_id=objekt, typ=typ, bezeichnung=name, **daten)


def _miete(client, einheit, kaltmiete, name):
    """Vertrag für 2025 mit vollständig gezahlter und zugeordneter Miete."""
    m = _neu(client, "/miete/mieter", vorname="M.", nachname=f"TEST-{name}")
    v = _neu(client, "/miete/vertraege", einheit_id=einheit, mieter_id=m, startdatum="2025-01-01", erste_kondition={"kaltmiete": kaltmiete})
    for f in client.get(f"/miete/vertraege/{v}/mietkonto").json()["forderungen"]:
        if f["monat"].startswith("2025"):
            z = _neu(client, "/miete/zahlungen", mietvertrag_id=v, datum=f["monat"][:8] + "05", betrag=f["betrag"], art="miete")
            client.post(f"/miete/zahlungen/{z}/zuordnungen", json=[{"forderung_id": f["id"], "betrag": f["betrag"]}])
    return v


def _ausgabe(client, objekt, betrag, kategorie="instandhaltung", **daten):
    return _neu(client, "/ausgaben", datum="2025-03-01", bezahlt_am="2025-03-01", immobilie_id=objekt,
                positionen=[{"kategorie": kategorie, "betrag": betrag}], **daten)


def _darlehen(client, objekt, betrag, rate, **daten):
    return _neu(client, "/finanzierung/darlehen", immobilie_id=objekt, kreditgeber="TEST-Bank", ursprungsbetrag=betrag, zinssatz=3.0,
                laufzeit_beginn="2024-01-01", art="annuitaet", rate=rate, **daten)


def _kennzahlen(client, jahr=2025):
    d = client.get("/kennzahlen", params={"jahr": jahr}).json()
    return d, {e["einheit_id"]: e for e in d["einheiten"]}, {e["erwerb_id"]: e for e in d["erwerbe"]}


def test_zwei_kaeufe_im_selben_haus_werden_getrennt(client):
    o = _objekt(client)
    we1, we2 = _einheit(client, o, "WE 1", flaeche=50), _einheit(client, o, "WE 2", flaeche=100)
    k1 = _neu(client, "/erwerbe", datum="2020-01-01", kaufpreis=100000, nebenkosten=10000, einheit_ids=[we1])
    k2 = _neu(client, "/erwerbe", datum="2024-01-01", kaufpreis=300000, nebenkosten=30000, einheit_ids=[we2])
    _darlehen(client, o, 60000, 300, erwerb_id=k1)
    _darlehen(client, o, 200000, 900, einheit_ids=[we2])
    _miete(client, we1, 500, "Eins")
    _miete(client, we2, 1200, "Zwei")
    _ausgabe(client, o, 240, einheit_id=we1)
    _ausgabe(client, o, 300, kategorie="verwaltung")  # ganzes Haus: 50 m² zu 100 m²

    d, einheit, erwerb = _kennzahlen(client)
    e1, e2 = einheit[we1], einheit[we2]
    assert (e1["anschaffungskosten"], e1["eigenkapital"], e1["einnahmen"], e1["bewirtschaftungskosten"], e1["kapitaldienst"]) == (110000, 50000, 6000, 340, 3600)
    assert (e2["anschaffungskosten"], e2["eigenkapital"], e2["einnahmen"], e2["bewirtschaftungskosten"], e2["kapitaldienst"]) == (330000, 130000, 14400, 200, 10800)
    assert e1["cashflow"] == pytest.approx(6000 - 340 - 3600) and e1["dscr"] == pytest.approx(5660 / 3600)
    assert e1["nettorendite"] == pytest.approx(5660 / 110000) and e2["kaufpreisfaktor"] == pytest.approx(330000 / 14400)
    assert any("nach Wohnfläche" in h for h in e1["hinweise"])
    # Erwerb mit einer Einheit: dieselben Werte; Reihenfolge nach Kaufdatum
    assert [x["erwerb_id"] for x in d["erwerbe"]] == [k1, k2]
    assert {f: erwerb[k1][f] for f in FELDER} == {f: e1[f] for f in FELDER}
    # Zusammen ergeben die Einheiten das Objekt
    for f in ("anschaffungskosten", "eigenkapital", "soll_kaltmiete", "einnahmen", "bewirtschaftungskosten", "kapitaldienst", "cashflow"):
        assert e1[f] + e2[f] == pytest.approx(d["objekte"][0][f], abs=0.01), f


def test_ganzes_haus_in_einem_erwerb_ergibt_die_objektwerte(client):
    o = _objekt(client)
    ids = [_einheit(client, o, f"WE {i}", flaeche=f) for i, f in ((1, 33.3), (2, 47.1), (3, 61.9))] + [_einheit(client, o, "SP 1", typ="Stellplatz")]
    k = _neu(client, "/erwerbe", datum="2023-05-01", kaufpreis=500000, nebenkosten=45678.9, einheit_ids=ids)
    d1 = _darlehen(client, o, 400000, 1700)
    client.post(f"/finanzierung/darlehen/{d1}/sondertilgungen", json={"darlehen_id": d1, "datum": "2025-06-30", "betrag": 5000})
    v = _miete(client, ids[0], 512.34, "Eins")
    _miete(client, ids[1], 700, "Zwei")
    _neu(client, "/miete/zahlungen", mietvertrag_id=v, datum="2025-07-20", betrag=77.77, art="miete")  # nicht zugeordnet
    _ausgabe(client, o, 1234.56, kategorie="grundsteuer")
    _ausgabe(client, o, 99.99, kategorie="schuldzinsen", darlehen_id=d1)
    _ausgabe(client, o, 50, erwerb_id=k, kategorie="verwaltung")

    d, einheit, erwerb = _kennzahlen(client)
    objekt = d["objekte"][0]
    for f in FELDER:
        assert erwerb[k][f] == pytest.approx(objekt[f], abs=1e-6), f
    assert sum(einheit[i]["cashflow"] or 0 for i in ids) == pytest.approx(objekt["cashflow"], abs=0.03)
    # Ohne Kaufpreisanteile lassen sich die Anschaffungskosten einer Einheit nicht nennen
    assert einheit[ids[0]]["anschaffungskosten"] is None and any("Kaufpreisanteile fehlen" in h for h in einheit[ids[0]]["hinweise"])


def test_erwerb_ueber_zwei_objekte(client):
    haus, flurstueck = _objekt(client), _objekt(client, "TEST-Stellplätze")
    we = _einheit(client, haus, "WE 1", flaeche=60, kaufpreisanteil=90000)
    sp = _einheit(client, flurstueck, "SP 1", typ="Stellplatz", kaufpreisanteil=10000)
    k = _neu(client, "/erwerbe", datum="2022-01-01", kaufpreis=100000, nebenkosten=5000, einheit_ids=[we, sp])
    _miete(client, we, 600, "Eins")
    _miete(client, sp, 40, "Zwei")
    _ausgabe(client, flurstueck, 30, kategorie="verwaltung")

    _, einheit, erwerb = _kennzahlen(client)
    assert (erwerb[k]["anschaffungskosten"], erwerb[k]["einnahmen"], erwerb[k]["bewirtschaftungskosten"]) == (105000, 7680, 30)
    assert (einheit[we]["anschaffungskosten"], einheit[sp]["anschaffungskosten"]) == (94500, 10500)
    assert einheit[sp]["bewirtschaftungskosten"] == 30


def test_fehlende_wohnflaeche_laesst_werte_leer(client):
    o = _objekt(client)
    we1, we2 = _einheit(client, o, "WE 1", flaeche=50), _einheit(client, o, "WE 2")
    _neu(client, "/erwerbe", datum="2020-01-01", kaufpreis=100000, einheit_ids=[we1])
    _miete(client, we1, 500, "Eins")
    _, einheit, _ = _kennzahlen(client)
    assert einheit[we1]["cashflow"] == 6000  # ohne gemeinsame Kosten fehlt nichts
    _ausgabe(client, o, 300)
    _, einheit, _ = _kennzahlen(client)
    e = einheit[we1]
    assert e["bewirtschaftungskosten"] is None and e["cashflow"] is None and e["dscr"] is None and e["nettorendite"] is None
    assert e["bruttorendite"] == pytest.approx(0.06) and any("Wohnflächen fehlen" in h for h in e["hinweise"])
    assert einheit[we2]["anschaffungskosten"] is None


def test_unterjaehriger_und_spaeterer_erwerb(client):
    o = _objekt(client)
    we1, we2 = _einheit(client, o, "WE 1", flaeche=50), _einheit(client, o, "WE 2", flaeche=50)
    k1 = _neu(client, "/erwerbe", datum="2025-07-01", kaufpreis=100000, einheit_ids=[we1])
    k2 = _neu(client, "/erwerbe", datum="2026-02-01", kaufpreis=100000, einheit_ids=[we2])
    _miete(client, we1, 500, "Eins")
    _, einheit, erwerb = _kennzahlen(client)
    assert erwerb[k1]["kaufpreisfaktor"] is None and any("Erwerb im Laufe des Jahres 2025" in h for h in erwerb[k1]["hinweise"])
    assert k2 not in erwerb and einheit[we2]["anschaffungskosten"] is None


def test_schuldzinsen_stehen_bei_der_finanzierten_einheit(client):
    o = _objekt(client)
    we1, we2 = _einheit(client, o, "WE 1", flaeche=50), _einheit(client, o, "WE 2", flaeche=50)
    k1 = _neu(client, "/erwerbe", datum="2020-01-01", kaufpreis=100000, einheit_ids=[we1])
    d1 = _darlehen(client, o, 60000, 300, einheit_ids=[we1])
    d2 = _darlehen(client, o, 50000, 250)
    for d in (d1, d2):
        r = client.post(f"/finanzierung/darlehen/{d}/zinsen", json={"von": "2025-01-01", "bis": "2025-12-31", "zusammenfassen": True})
        assert r.status_code == 201 and r.json()["angelegt"] == 1, r.text
    _ausgabe(client, o, 80, erwerb_id=k1, kategorie="verwaltung")

    x = client.get("/bewirtschaftung/uebersicht", params={"jahr": 2025, "immobilie_id": o}).json()["objekte"][0]
    e = {z["einheit_id"]: z for z in x["einheiten"]}
    kosten = {g["gruppe"]: g["betrag"] for g in e[we1]["ausgaben"]["gruppen"]}
    assert 1600 < e[we1]["ausgaben"]["summe"] - 80 < 1800 and len(kosten) == 2
    assert e[we1]["kapitaldienst"]["zinsen"] == 0 and e[we1]["kapitaldienst"]["tilgung"] > 0
    assert e[we2]["ausgaben"]["summe"] == 0
    # Das Darlehen ohne eindeutige Einheit bleibt gemeinsam, die Objektsumme unverändert
    assert 1300 < x["gemeinsam"]["ausgaben"]["summe"] < 1500
    assert x["ausgaben"]["summe"] == pytest.approx(e[we1]["ausgaben"]["summe"] + x["gemeinsam"]["ausgaben"]["summe"])
