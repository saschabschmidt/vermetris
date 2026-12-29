"""Rücklagen und Bewirtschaftungsübersicht."""
import pytest


def _stamm(client, kaltmiete=1000, nk=200, start="2025-01-01"):
    o = client.post("/immobilien/", json={"name": "Lindenhof", "adresse": "A", "bundesland": "NW"}).json()["id"]
    e = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "WE 1"}).json()["id"]
    m = client.post("/miete/mieter", json={"vorname": "M.", "nachname": "TEST-Becker"}).json()["id"]
    v = client.post("/miete/vertraege", json={"einheit_id": e, "mieter_id": m, "startdatum": start,
                                              "erste_kondition": {"kaltmiete": kaltmiete, "nk_vorauszahlung": nk}}).json()["id"]
    return o, v


def test_ruecklage_betrag_und_bewegungen(client):
    o, _ = _stamm(client)
    r = client.post("/ruecklagen", json={"immobilie_id": o, "name": "Instandhaltung", "zweck": "instandhaltung", "zufuehrung_wert": 100,
                                        "beginn": "2025-01-15", "anfangsbestand": 500, "zielbestand": 3000})
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    lesen = lambda tag: next(x for x in client.get("/ruecklagen", params={"immobilie_id": o, "stichtag": tag}).json() if x["id"] == rid)
    x = lesen("2025-06-30")
    assert x["bestand"] == 500 + 6 * 100 and x["zufuehrung_aktuell"] == 100
    assert any("Unterdeckung" in h for h in x["hinweise"])
    a = client.post("/ausgaben", json={"datum": "2025-05-10", "bezahlt_am": "2025-05-20", "immobilie_id": o,
                                      "positionen": [{"kategorie": "instandhaltung", "betrag": 1500}]}).json()
    b = client.post(f"/ruecklagen/{rid}/bewegungen", json={"datum": "2025-05-20", "typ": "entnahme", "betrag": 1500, "ausgabe_id": a["id"]})
    assert b.status_code == 201, b.text
    client.post(f"/ruecklagen/{rid}/bewegungen", json={"datum": "2025-06-01", "typ": "korrektur", "betrag": -50})
    x = lesen("2025-06-30")
    assert x["bestand"] == 1100 - 1500 - 50
    assert any("übersteigen" in h for h in x["hinweise"])
    assert lesen("2025-04-30")["bestand"] == 900  # Bewegungen nach dem Stichtag zählen nicht
    # Rechnung löschen entfernt nur den Verweis
    client.delete(f"/ausgaben/{a['id']}")
    assert lesen("2025-06-30")["bewegungen"][0]["ausgabe_id"] is None
    assert client.delete(f"/ruecklagen/{rid}").status_code == 409


def test_ruecklage_prozent_der_kaltmiete(client):
    o, _ = _stamm(client, kaltmiete=1000, start="2025-03-16")  # März anteilig: 16/31
    r = client.post("/ruecklagen", json={"immobilie_id": o, "name": "Mietausfall", "zweck": "mietausfall", "zufuehrung_art": "prozent",
                                        "zufuehrung_wert": 10, "beginn": "2025-01-01"}).json()
    x = client.get("/ruecklagen", params={"immobilie_id": o, "stichtag": "2025-04-30"}).json()[0]
    assert x["id"] == r["id"]
    assert x["bestand"] == pytest.approx(51.61 + 100.0)
    assert client.post("/ruecklagen", json={"immobilie_id": o, "name": "X", "zufuehrung_art": "prozent", "zufuehrung_wert": 120, "beginn": "2025-01-01"}).status_code == 422


def test_entnahme_mit_fremder_rechnung(client):
    o, _ = _stamm(client)
    p = client.post("/immobilien/", json={"name": "Anderes", "adresse": "B"}).json()["id"]
    rid = client.post("/ruecklagen", json={"immobilie_id": o, "name": "R", "beginn": "2025-01-01"}).json()["id"]
    a = client.post("/ausgaben", json={"datum": "2025-05-10", "immobilie_id": p, "positionen": [{"kategorie": "instandhaltung", "betrag": 10}]}).json()
    assert client.post(f"/ruecklagen/{rid}/bewegungen", json={"datum": "2025-05-20", "typ": "entnahme", "betrag": 10, "ausgabe_id": a["id"]}).status_code == 422
    assert client.post(f"/ruecklagen/{rid}/bewegungen", json={"datum": "2025-05-20", "typ": "einlage", "betrag": -5}).status_code == 422


def test_geaenderte_zufuehrung_ab_monat(client):
    o, _ = _stamm(client, kaltmiete=1000)
    rid = client.post("/ruecklagen", json={"immobilie_id": o, "name": "R", "zufuehrung_wert": 100, "beginn": "2025-01-15", "ende": "2025-12-31"}).json()["id"]

    def stufe(ab, wert, art="betrag"):
        return client.post(f"/ruecklagen/{rid}/stufen", json={"gueltig_ab": ab, "zufuehrung_art": art, "zufuehrung_wert": wert})

    def lesen(tag):
        return client.get("/ruecklagen", params={"immobilie_id": o, "stichtag": tag}).json()[0]

    erste = stufe("2025-07-20", 150)  # gilt ab dem Monatsersten
    assert erste.status_code == 201, erste.text
    assert [s["gueltig_ab"] for s in erste.json()["stufen"]] == ["2025-07-01"]
    assert stufe("2025-10-01", 5, "prozent").status_code == 201  # 5 % von 1.000 €
    x = lesen("2025-06-30")
    assert (x["bestand"], x["aktuell_wert"], x["aktuell_art"]) == (600, 100, "betrag")
    x = lesen("2025-09-30")
    assert (x["bestand"], x["zufuehrung_aktuell"]) == (600 + 3 * 150, 150)
    x = lesen("2025-12-31")
    assert (x["bestand"], x["aktuell_art"], x["aktuell_wert"]) == (600 + 450 + 3 * 50, "prozent", 5)
    assert client.get("/bewirtschaftung/uebersicht", params={"jahr": 2025}).json()["summe"]["ruecklagen"]["zufuehrung"] == 1200

    assert stufe("2025-07-01", 1).status_code == 409  # Monat schon belegt
    assert stufe("2025-01-31", 1).status_code == 422  # im Monat des Beginns
    assert stufe("2026-01-01", 1).status_code == 422  # nach dem Ende
    assert stufe("2025-11-01", 101, "prozent").status_code == 422
    # Zeitraum der Rücklage darf keine geänderte Zuführung abschneiden
    grund = {"immobilie_id": o, "name": "R", "zufuehrung_wert": 100, "ende": "2025-12-31"}
    assert client.put(f"/ruecklagen/{rid}", json={**grund, "beginn": "2025-08-01"}).status_code == 422
    assert client.put(f"/ruecklagen/{rid}", json={**grund, "beginn": "2025-02-01"}).status_code == 200

    sid = erste.json()["stufen"][0]["id"]
    assert client.delete(f"/ruecklagen/stufen/{sid}").status_code == 204
    assert client.delete(f"/ruecklagen/stufen/{sid}").status_code == 404
    assert lesen("2025-09-30")["bestand"] == 8 * 100
    assert client.delete(f"/ruecklagen/{rid}").status_code == 204  # verbliebene Stufe wird mit gelöscht


def test_geaenderte_zufuehrung_nach_flaeche(client):
    o, _ = _flaechen_stamm(client, (60.0,))
    rid = client.post("/ruecklagen", json={"immobilie_id": o, "name": "R", "zufuehrung_wert": 10, "beginn": "2025-01-01"}).json()["id"]
    client.post(f"/ruecklagen/{rid}/stufen", json={"gueltig_ab": "2025-07-01", "zufuehrung_art": "flaeche", "zufuehrung_wert": 12})
    vorher, nachher = (client.get("/ruecklagen", params={"immobilie_id": o, "stichtag": tag}).json()[0] for tag in ("2025-06-30", "2025-07-31"))
    assert vorher["flaeche_aktuell"] is None and nachher["flaeche_aktuell"] == 60
    assert nachher["bestand"] == 6 * 10 + 60


def test_rechnung_hoechstens_einmal_entnehmen(client):
    """Über alle Töpfe des Objekts zusammen ist höchstens der Rechnungsbetrag entnehmbar."""
    o, _ = _stamm(client)
    toepfe = [client.post("/ruecklagen", json={"immobilie_id": o, "name": n, "beginn": "2025-01-01"}).json()["id"] for n in ("R1", "R2")]
    a = client.post("/ausgaben", json={"datum": "2025-05-10", "immobilie_id": o, "positionen": [{"kategorie": "instandhaltung", "betrag": 1000}]}).json()["id"]

    def entnehmen(topf, betrag):
        return client.post(f"/ruecklagen/{topf}/bewegungen", json={"datum": "2025-05-20", "typ": "entnahme", "betrag": betrag, "ausgabe_id": a})

    assert entnehmen(toepfe[0], 1000.01).status_code == 422
    erste = entnehmen(toepfe[0], 700)
    assert erste.status_code == 201
    abgelehnt = entnehmen(toepfe[1], 400)
    assert abgelehnt.status_code == 422 and "300,00" in abgelehnt.json()["detail"]
    assert entnehmen(toepfe[1], 300).status_code == 201
    # Nach dem Löschen einer Entnahme ist der Betrag wieder verfügbar
    assert client.delete(f"/ruecklagen/bewegungen/{erste.json()['id']}").status_code == 204
    assert entnehmen(toepfe[1], 700).status_code == 201


def test_entnahme_mindert_frei_verfuegbar_nicht_doppelt(client):
    o, _ = _stamm(client)
    rid = client.post("/ruecklagen", json={"immobilie_id": o, "name": "R", "zufuehrung_wert": 100, "beginn": "2025-01-01"}).json()["id"]
    a = client.post("/ausgaben", json={"datum": "2025-05-10", "bezahlt_am": "2025-05-20", "immobilie_id": o,
                                      "positionen": [{"kategorie": "instandhaltung", "betrag": 1000}]}).json()["id"]
    for b in ({"datum": "2025-05-20", "typ": "entnahme", "betrag": 1000, "ausgabe_id": a},
              {"datum": "2025-06-01", "typ": "einlage", "betrag": 200},
              {"datum": "2025-06-02", "typ": "korrektur", "betrag": -30},
              {"datum": "2024-12-31", "typ": "entnahme", "betrag": 5}):  # Vorjahr zählt nicht
        assert client.post(f"/ruecklagen/{rid}/bewegungen", json=b).status_code == 201
    d = client.get("/bewirtschaftung/uebersicht", params={"jahr": 2025}).json()
    for x in (d["objekte"][0], d["objekte"][0]["gemeinsam"], d["summe"]):
        assert (x["ruecklagen"]["zufuehrung"], x["ruecklagen"]["entnahmen"], x["ruecklagen"]["einlagen"]) == (1200, 1000, 200)
        assert x["cashflow"]["nach_kapitaldienst"] == -1000
        assert x["cashflow"]["nach_ruecklagen"] == -1000 - 1200 - 200 + 1000


def test_uebersicht_objekt_und_portfolio(client):
    o, v = _stamm(client)
    konto = client.get(f"/miete/vertraege/{v}/mietkonto").json()
    jan = [f for f in konto["forderungen"] if f["monat"] == "2025-01-01"]
    zid = client.post("/miete/zahlungen", json={"mietvertrag_id": v, "datum": "2025-01-05", "betrag": 1200, "art": "miete"}).json()["id"]
    client.post(f"/miete/zahlungen/{zid}/zuordnungen", json=[{"forderung_id": f["id"], "betrag": f["betrag"]} for f in jan])
    client.post("/miete/zahlungen", json={"mietvertrag_id": v, "datum": "2025-02-05", "betrag": 1200, "art": "miete"})  # ohne Zuordnung
    client.post("/ausgaben", json={"datum": "2025-02-15", "bezahlt_am": "2025-02-15", "immobilie_id": o, "positionen": [
        {"kategorie": "grundsteuer", "betrag": 120}, {"kategorie": "weg_ruecklage", "betrag": 60}]})
    client.post("/ausgaben", json={"datum": "2025-12-01", "immobilie_id": o, "positionen": [{"kategorie": "instandhaltung", "betrag": 300}]})  # offen
    client.post("/ruecklagen", json={"immobilie_id": o, "name": "Steuern", "zweck": "steuern", "zufuehrung_wert": 50, "beginn": "2025-01-01"})
    m = client.post("/massnahmen", json={"titel": "Dach", "immobilie_id": o, "gemeldet_am": "2025-06-01", "budget": 8000}).json()
    client.post(f"/massnahmen/{m['id']}/angebote", json={"anbieter": "Dach GmbH", "betrag": 7000, "angenommen": True})
    client.post("/immobilien/", json={"name": "Zweites", "adresse": "B"})

    r = client.get("/bewirtschaftung/uebersicht", params={"jahr": 2025})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["stichtag"] == "2025-12-31" and len(d["objekte"]) == 2
    x = next(ob for ob in d["objekte"] if ob["immobilie_id"] == o)
    assert x["einnahmen"]["miete"] == 1000 and x["einnahmen"]["umlagen"] == 200 and x["einnahmen"]["nicht_zugeordnet"] == 1200
    assert x["einnahmen"]["soll_miete"] == 12000 and x["einnahmen"]["soll_umlagen"] == 2400
    assert x["ausgaben"]["summe"] == 180 and x["ausgaben"]["umlagefaehig"] == 120
    assert {g["gruppe"]: g["betrag"] for g in x["ausgaben"]["gruppen"]} == {"Grundsteuer und öffentliche Abgaben": 120, "Nicht als Werbungskosten bei Zahlung": 60}
    assert (x["ausgaben"]["offen"], x["ausgaben"]["offen_anzahl"]) == (300, 1)
    assert x["ruecklagen"]["zufuehrung"] == 600
    assert x["massnahmen"] == {"offen": 1, "volumen": 7000}
    assert x["cashflow"]["vor_kapitaldienst"] == 2400 - 180
    assert x["cashflow"]["nach_ruecklagen"] == 2400 - 180 - 600
    assert any("ohne Zuordnung" in h for h in x["hinweise"])
    assert d["summe"]["einnahmen"]["summe"] == 2400 and d["summe"]["massnahmen"]["offen"] == 1
    einzeln = client.get("/bewirtschaftung/uebersicht", params={"jahr": 2025, "immobilie_id": o}).json()
    assert [ob["immobilie_id"] for ob in einzeln["objekte"]] == [o]


def _flaechen_stamm(client, flaechen=(62.5, 50.0, None)):
    o = client.post("/immobilien/", json={"name": "Flaechenhaus", "adresse": "A"}).json()["id"]
    ids = []
    for i, f in enumerate(flaechen, 1):
        payload = {"immobilie_id": o, "typ": "Wohnung", "bezeichnung": f"WE {i}"}
        if f is not None:
            payload["flaeche"] = f
        ids.append(client.post("/einheiten/", json=payload).json()["id"])
    return o, ids


def test_ruecklage_flaeche_je_qm_und_jahr(client):
    o, _ = _flaechen_stamm(client)
    r = client.post("/ruecklagen", json={"immobilie_id": o, "name": "Instandhaltung", "zweck": "instandhaltung",
                                        "zufuehrung_art": "flaeche", "zufuehrung_wert": 12, "beginn": "2025-01-01"})
    assert r.status_code == 201, r.text
    x = client.get("/ruecklagen", params={"immobilie_id": o, "stichtag": "2025-06-30"}).json()[0]
    # 112,5 m² × 12 €/m²/Jahr ÷ 12 = 112,50 € je Monat
    assert x["flaeche_aktuell"] == 112.5
    assert x["zufuehrung_aktuell"] == 112.5
    assert x["bestand"] == 6 * 112.5
    assert any("1 Einheiten ohne Wohnfläche" in h for h in x["hinweise"])
    # andere Art: kein flaeche_aktuell
    r2 = client.post("/ruecklagen", json={"immobilie_id": o, "name": "Fest", "zufuehrung_art": "betrag",
                                         "zufuehrung_wert": 100, "beginn": "2025-01-01"})
    assert r2.status_code == 201, r2.text
    x2 = next(y for y in client.get("/ruecklagen", params={"immobilie_id": o}).json() if y["id"] == r2.json()["id"])
    assert x2["flaeche_aktuell"] is None and x2["zufuehrung_aktuell"] == 100


def test_ruecklage_flaeche_rundung_auf_cent(client):
    o, _ = _flaechen_stamm(client, flaechen=(1.5,))
    client.post("/ruecklagen", json={"immobilie_id": o, "name": "R", "zufuehrung_art": "flaeche",
                                    "zufuehrung_wert": 1, "beginn": "2025-01-01"})
    x = client.get("/ruecklagen", params={"immobilie_id": o, "stichtag": "2025-03-31"}).json()[0]
    # 1,5 m² × 1 € ÷ 12 = 0,125 € → kaufmännisch aufgerundet 0,13 €
    assert x["zufuehrung_aktuell"] == 0.13
    assert x["bestand"] == 3 * 0.13


def test_ruecklage_flaeche_erst_ab_erwerb_im_bestand(client):
    o, (alt, neu) = _flaechen_stamm(client, flaechen=(100.0, 50.0))
    e = client.post("/erwerbe", json={"datum": "2025-06-15", "kaufpreis": 100000, "einheit_ids": [neu]})
    assert e.status_code == 201, e.text
    client.post("/ruecklagen", json={"immobilie_id": o, "name": "R", "zufuehrung_art": "flaeche",
                                    "zufuehrung_wert": 12, "beginn": "2025-01-01"})
    mai = client.get("/ruecklagen", params={"immobilie_id": o, "stichtag": "2025-05-31"}).json()[0]
    assert mai["flaeche_aktuell"] == 100.0 and mai["zufuehrung_aktuell"] == 100.0 and mai["bestand"] == 500.0
    juni = client.get("/ruecklagen", params={"immobilie_id": o, "stichtag": "2025-06-30"}).json()[0]
    assert juni["flaeche_aktuell"] == 150.0 and juni["zufuehrung_aktuell"] == 150.0 and juni["bestand"] == 650.0


def test_ruecklage_flaeche_ohne_wohnflaeche(client):
    o, _ = _flaechen_stamm(client, flaechen=(None,))
    client.post("/ruecklagen", json={"immobilie_id": o, "name": "R", "zufuehrung_art": "flaeche",
                                    "zufuehrung_wert": 12, "beginn": "2025-01-01"})
    x = client.get("/ruecklagen", params={"immobilie_id": o, "stichtag": "2025-02-28"}).json()[0]
    assert x["flaeche_aktuell"] == 0 and x["zufuehrung_aktuell"] == 0 and x["bestand"] == 0
    assert any("Keine Wohnfläche erfasst" in h for h in x["hinweise"])


def test_ruecklage_flaeche_validierung(client):
    o, _ = _flaechen_stamm(client, flaechen=(80.0,))
    basis = {"immobilie_id": o, "name": "R", "zufuehrung_art": "flaeche", "beginn": "2025-01-01"}
    assert client.post("/ruecklagen", json={**basis, "zufuehrung_wert": 1000}).status_code == 201
    assert client.post("/ruecklagen", json={**basis, "zufuehrung_wert": 1000.01}).status_code == 422
    assert client.post("/ruecklagen", json={**basis, "zufuehrung_wert": -1}).status_code == 422


def test_ruecklage_flaeche_ohne_stellplatz_und_garage(client):
    """Stellplätze und Garagen zählen weder zur Fläche noch zum Hinweis „ohne Wohnfläche“."""
    o, _ = _flaechen_stamm(client, flaechen=(80.0,))
    client.post("/einheiten/", json={"immobilie_id": o, "typ": "Stellplatz", "bezeichnung": "SP 1"})
    client.post("/einheiten/", json={"immobilie_id": o, "typ": "Garage", "bezeichnung": "G 1", "flaeche": 18})
    client.post("/ruecklagen", json={"immobilie_id": o, "name": "R", "zufuehrung_art": "flaeche",
                                    "zufuehrung_wert": 12, "beginn": "2025-01-01"})
    x = client.get("/ruecklagen", params={"immobilie_id": o, "stichtag": "2025-01-31"}).json()[0]
    assert x["flaeche_aktuell"] == 80.0 and x["zufuehrung_aktuell"] == 80.0
    assert not any("ohne Wohnfläche" in h for h in x["hinweise"])


def _zwei_wohnungen(client, flaechen=(50.0, 75.0), kaltmieten=(800.0, 1000.0), start="2025-01-01"):
    o = client.post("/immobilien/", json={"name": "Zweifachhaus", "adresse": "A"}).json()["id"]
    ids = []
    for i, (f, km) in enumerate(zip(flaechen, kaltmieten), 1):
        e = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung", "bezeichnung": f"WE {i}", "flaeche": f}).json()["id"]
        m = client.post("/miete/mieter", json={"vorname": "M.", "nachname": f"TEST-Zweifach-{i}"}).json()["id"]
        client.post("/miete/vertraege", json={"einheit_id": e, "mieter_id": m, "startdatum": start,
                                               "erste_kondition": {"kaltmiete": km, "nk_vorauszahlung": 0}})
        ids.append(e)
    return o, ids


def test_einheitstoepfe_flaeche_und_gemeinsamer_topf(client):
    o, (we1, we2) = _zwei_wohnungen(client, flaechen=(50.0, 75.0), kaltmieten=(0, 0))
    r1 = client.post("/ruecklagen", json={"immobilie_id": o, "einheit_id": we1, "name": "WE 1", "zufuehrung_art": "flaeche",
                                          "zufuehrung_wert": 12, "beginn": "2025-01-01", "anfangsbestand": 0})
    r2 = client.post("/ruecklagen", json={"immobilie_id": o, "einheit_id": we2, "name": "WE 2", "zufuehrung_art": "flaeche",
                                          "zufuehrung_wert": 12, "beginn": "2025-01-01", "anfangsbestand": 0})
    g = client.post("/ruecklagen", json={"immobilie_id": o, "name": "Alle", "zufuehrung_wert": 25, "beginn": "2025-01-01"})
    assert r1.status_code == 201 and r2.status_code == 201 and g.status_code == 201, (r1.text, r2.text, g.text)
    x = {t["id"]: t for t in client.get("/ruecklagen", params={"immobilie_id": o, "stichtag": "2025-01-31"}).json()}
    # 50 m² bzw. 75 m² × 12 €/m²/Jahr ÷ 12 = 50 € bzw. 75 € im Januar; gemeinsamer Topf 25 €
    assert x[r1.json()["id"]]["bestand"] == 50.0 and x[r1.json()["id"]]["einheit_id"] == we1
    assert x[r2.json()["id"]]["bestand"] == 75.0 and x[r2.json()["id"]]["einheit_id"] == we2
    assert x[g.json()["id"]]["bestand"] == 25.0 and x[g.json()["id"]]["einheit_id"] is None
    assert sum(t["bestand"] for t in x.values()) == 150.0
    assert x[r1.json()["id"]]["flaeche_aktuell"] == 50.0 and x[r2.json()["id"]]["flaeche_aktuell"] == 75.0
    assert x[g.json()["id"]]["flaeche_aktuell"] is None
    # Einheiten-Filter und fremde Einheit
    assert [t["id"] for t in client.get("/ruecklagen", params={"einheit_id": we2}).json()] == [r2.json()["id"]]
    fremd = client.post("/einheiten/", json={"immobilie_id": client.post("/immobilien/", json={"name": "Fremd", "adresse": "B"}).json()["id"], "typ": "Wohnung"}).json()["id"]
    assert client.post("/ruecklagen", json={"immobilie_id": o, "einheit_id": fremd, "name": "X", "beginn": "2025-01-01"}).status_code == 422


def test_einheitstoepfe_prozent_der_kaltmiete(client):
    o, (we1, we2) = _zwei_wohnungen(client, kaltmieten=(800.0, 1000.0))
    r1 = client.post("/ruecklagen", json={"immobilie_id": o, "einheit_id": we1, "name": "WE 1", "zufuehrung_art": "prozent",
                                          "zufuehrung_wert": 4, "beginn": "2025-01-01"})
    r2 = client.post("/ruecklagen", json={"immobilie_id": o, "einheit_id": we2, "name": "WE 2", "zufuehrung_art": "prozent",
                                          "zufuehrung_wert": 4, "beginn": "2025-01-01"})
    assert r1.status_code == 201 and r2.status_code == 201
    x = {t["id"]: t for t in client.get("/ruecklagen", params={"immobilie_id": o, "stichtag": "2025-01-31"}).json()}
    assert x[r1.json()["id"]]["zufuehrung_aktuell"] == 32.0 and x[r1.json()["id"]]["bestand"] == 32.0  # 4 % von 800 €
    assert x[r2.json()["id"]]["zufuehrung_aktuell"] == 40.0 and x[r2.json()["id"]]["bestand"] == 40.0
    # Untermonatige Vertragsgrenze: Beginn am 16.01. -> 800 × 16/31 = 412,90 €, 4 % = 16,52 €
    o2, (w,) = _zwei_wohnungen(client, flaechen=(0,), kaltmieten=(800.0,), start="2025-01-16")
    client.post("/ruecklagen", json={"immobilie_id": o2, "einheit_id": w, "name": "Teilmonat", "zufuehrung_art": "prozent",
                                     "zufuehrung_wert": 4, "beginn": "2025-01-01"})
    t = client.get("/ruecklagen", params={"immobilie_id": o2, "stichtag": "2025-01-31"}).json()[0]
    assert t["zufuehrung_aktuell"] == 16.52 and t["bestand"] == 16.52


def test_einheitstopf_entnahme_nur_mit_rechnung_der_einheit(client):
    o, (we1, we2) = _zwei_wohnungen(client)
    rid = client.post("/ruecklagen", json={"immobilie_id": o, "einheit_id": we1, "name": "WE 1", "beginn": "2025-01-01"}).json()["id"]
    a2 = client.post("/ausgaben", json={"datum": "2025-05-10", "immobilie_id": o, "einheit_id": we2,
                                        "positionen": [{"kategorie": "instandhaltung", "betrag": 10}]}).json()["id"]
    # Rechnung der WE 2 eignet sich nicht für die Entnahme aus dem Topf der WE 1
    assert client.post(f"/ruecklagen/{rid}/bewegungen", json={"datum": "2025-05-20", "typ": "entnahme", "betrag": 10, "ausgabe_id": a2}).status_code == 422
    a1 = client.post("/ausgaben", json={"datum": "2025-05-10", "immobilie_id": o, "einheit_id": we1,
                                        "positionen": [{"kategorie": "instandhaltung", "betrag": 10}]}).json()["id"]
    b = client.post(f"/ruecklagen/{rid}/bewegungen", json={"datum": "2025-05-20", "typ": "entnahme", "betrag": 10, "ausgabe_id": a1})
    assert b.status_code == 201, b.text
    # Fremdes Objekt bleibt abgewiesen
    p = client.post("/immobilien/", json={"name": "Anderes", "adresse": "B"}).json()["id"]
    pe = client.post("/einheiten/", json={"immobilie_id": p, "typ": "Wohnung"}).json()["id"]
    ap = client.post("/ausgaben", json={"datum": "2025-05-10", "immobilie_id": p, "einheit_id": pe,
                                        "positionen": [{"kategorie": "instandhaltung", "betrag": 10}]}).json()["id"]
    assert client.post(f"/ruecklagen/{rid}/bewegungen", json={"datum": "2025-05-20", "typ": "entnahme", "betrag": 10, "ausgabe_id": ap}).status_code == 422
    # Änderung der verknüpften Rechnung auf eine andere Einheit: historischem Bezug bleibt WE 1
    assert client.patch(f"/ausgaben/{a1}", json={"einheit_id": we2}).status_code == 200
    topf = next(t for t in client.get("/ruecklagen", params={"immobilie_id": o}).json() if t["id"] == rid)
    assert topf["bewegungen"][0]["ausgabe_id"] == a1  # Verweis bleibt, Bestand unverändert
    # Löschung der Rechnung: Verweis wird entfernt, Ursprungsbezug bleibt historisch
    assert client.delete(f"/ausgaben/{a1}").status_code == 204
    topf = next(t for t in client.get("/ruecklagen", params={"immobilie_id": o}).json() if t["id"] == rid)
    assert topf["bewegungen"][0]["ausgabe_id"] is None


def test_einheit_bearbeiten_ohne_einheitsfeld_loescht_bezug_nicht(client):
    o, (we1, we2) = _zwei_wohnungen(client)
    rid = client.post("/ruecklagen", json={"immobilie_id": o, "einheit_id": we1, "name": "WE 1", "beginn": "2025-01-01"}).json()["id"]
    basis = {"immobilie_id": o, "name": "WE 1 umbenannt", "beginn": "2025-01-01"}
    r = client.put(f"/ruecklagen/{rid}", json=basis)  # einheit_id ausgelassen
    assert r.status_code == 200 and r.json()["einheit_id"] == we1
    r = client.put(f"/ruecklagen/{rid}", json={**basis, "einheit_id": we2})
    assert r.status_code == 200 and r.json()["einheit_id"] == we2
    r = client.put(f"/ruecklagen/{rid}", json={**basis, "einheit_id": None})
    assert r.status_code == 200 and r.json()["einheit_id"] is None
    fremd = client.post("/einheiten/", json={"immobilie_id": client.post("/immobilien/", json={"name": "Fremd", "adresse": "B"}).json()["id"], "typ": "Wohnung"}).json()["id"]
    assert client.put(f"/ruecklagen/{rid}", json={**basis, "einheit_id": fremd}).status_code == 422


def _wohnungen_mit_vertraegen(client):
    o = client.post("/immobilien/", json={"name": "BewHaus", "adresse": "A"}).json()["id"]
    out = []
    for i, (f, km) in enumerate([(50.0, 800.0), (75.0, 1000.0)], 1):
        e = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung", "bezeichnung": f"WE {i}", "flaeche": f}).json()["id"]
        m = client.post("/miete/mieter", json={"vorname": "M.", "nachname": f"TEST-Bew-{i}"}).json()["id"]
        v = client.post("/miete/vertraege", json={"einheit_id": e, "mieter_id": m, "startdatum": "2025-01-01",
                                                   "erste_kondition": {"kaltmiete": km, "nk_vorauszahlung": 0}}).json()["id"]
        out.append((e, v))
    return o, out


def _januar_kaltmiete(client, v):
    konto = client.get(f"/miete/vertraege/{v}/mietkonto").json()
    return next(f for f in konto["forderungen"] if f["monat"] == "2025-01-01" and f["typ"] == "kaltmiete")


def test_bewirtschaftung_je_einheit(client):
    o, ((we1, v1), (we2, v2)) = _wohnungen_mit_vertraegen(client)
    we3 = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "WE 3"}).json()["id"]
    # Sammelzahlung: eine Zahlung, je Anteil ist die getilgte Forderung maßgeblich
    f1, f2 = _januar_kaltmiete(client, v1), _januar_kaltmiete(client, v2)
    zid = client.post("/miete/zahlungen", json={"mietvertrag_id": v1, "datum": "2025-01-05", "betrag": 1400, "art": "miete"}).json()["id"]
    client.post(f"/miete/zahlungen/{zid}/zuordnungen", json=[{"forderung_id": f1["id"], "betrag": 800}, {"forderung_id": f2["id"], "betrag": 600}])
    # Ausgaben je Einheit und eine gemeinsame
    client.post("/ausgaben", json={"datum": "2025-02-10", "bezahlt_am": "2025-02-10", "immobilie_id": o, "einheit_id": we1,
                                   "positionen": [{"kategorie": "instandhaltung", "betrag": 100}]})
    client.post("/ausgaben", json={"datum": "2025-02-10", "bezahlt_am": "2025-02-10", "immobilie_id": o, "einheit_id": we2,
                                   "positionen": [{"kategorie": "instandhaltung", "betrag": 200}]})
    client.post("/ausgaben", json={"datum": "2025-02-10", "bezahlt_am": "2025-02-10", "immobilie_id": o,
                                   "positionen": [{"kategorie": "grundsteuer", "betrag": 60}]})
    # Rücklagenzuführung 150 € im Jahr (gemeinsamer Topf)
    assert client.post("/ruecklagen", json={"immobilie_id": o, "name": "Alle", "zufuehrung_wert": 150,
                                            "beginn": "2025-01-01", "ende": "2025-01-31"}).status_code == 201

    d = client.get("/bewirtschaftung/uebersicht", params={"jahr": 2025}).json()
    x = next(ob for ob in d["objekte"] if ob["immobilie_id"] == o)
    # Objektsummen wie bisher (bestehende Verbraucher)
    assert x["einnahmen"]["summe"] == 1400 and x["ausgaben"]["summe"] == 360
    assert x["cashflow"]["vor_kapitaldienst"] == 1040
    assert x["ruecklagen"]["zufuehrung"] == 150 and x["cashflow"]["nach_ruecklagen"] == 890
    # Einheitswerte, auch die leere Einheit ist sichtbar
    e = {z["einheit_id"]: z for z in x["einheiten"]}
    assert set(e) == {we1, we2, we3}
    assert e[we1]["einnahmen"]["summe"] == 800 and e[we1]["ausgaben"]["summe"] == 100 and e[we1]["cashflow"]["vor_kapitaldienst"] == 700
    assert e[we2]["einnahmen"]["summe"] == 600 and e[we2]["ausgaben"]["summe"] == 200 and e[we2]["cashflow"]["vor_kapitaldienst"] == 400
    assert e[we3]["einnahmen"]["summe"] == 0 and e[we3]["cashflow"]["vor_kapitaldienst"] == 0
    assert e[we1]["einnahmen"]["soll_miete"] == 9600 and e[we2]["einnahmen"]["soll_miete"] == 12000
    # gemeinsame Beträge erscheinen einmal beim Objekt
    g = x["gemeinsam"]
    assert g["ausgaben"]["summe"] == 60 and g["cashflow"]["vor_kapitaldienst"] == -60
    assert g["ruecklagen"]["zufuehrung"] == 150 and g["cashflow"]["nach_ruecklagen"] == -210
    assert e[we1]["cashflow"]["nach_ruecklagen"] == 700 and e[we2]["cashflow"]["nach_ruecklagen"] == 400
    # Portfoliosumme aus denselben Posten
    assert d["summe"]["einnahmen"]["summe"] == 1400 and d["summe"]["cashflow"]["vor_kapitaldienst"] == 1040
    assert d["summe"]["cashflow"]["nach_ruecklagen"] == 890


def test_bewirtschaftung_kapitaldienst_je_einheit_und_gemeinsam(client):
    o, ((we1, _v1), (we2, _v2)) = _wohnungen_mit_vertraegen(client)
    basis = {"immobilie_id": o, "kreditgeber": "TEST-Bank", "ursprungsbetrag": 100000, "zinssatz": 3.0,
             "laufzeit_beginn": "2024-01-01", "art": "annuitaet"}
    d1 = client.post("/finanzierung/darlehen", json={**basis, "rate": 500, "einheit_ids": [we1]})
    d2 = client.post("/finanzierung/darlehen", json={**basis, "rate": 300})
    assert d1.status_code == 201 and d2.status_code == 201, (d1.text, d2.text)
    x = next(ob for ob in client.get("/bewirtschaftung/uebersicht", params={"jahr": 2025}).json()["objekte"] if ob["immobilie_id"] == o)
    e = {z["einheit_id"]: z for z in x["einheiten"]}
    # eindeutige Darlehenszuordnung: Kapitaldienst bei der Einheit; gemeinsames Darlehen einmal beim Objekt
    assert e[we1]["kapitaldienst"]["summe"] == 6000 and e[we2]["kapitaldienst"]["summe"] == 0
    assert x["gemeinsam"]["kapitaldienst"]["summe"] == 3600
    assert x["kapitaldienst"]["summe"] == 9600
    assert x["cashflow"]["nach_kapitaldienst"] == x["cashflow"]["vor_kapitaldienst"] - 9600
    assert e[we1]["cashflow"]["nach_kapitaldienst"] == e[we1]["cashflow"]["vor_kapitaldienst"] - 6000


def test_put_objektwechsel_prueft_uebernommene_einheit(client):
    """P2: PUT mit neuem Objekt und ausgelassenem Einheitsfeld darf das widersprüchliche Paar nicht speichern."""
    o, (we1, _) = _zwei_wohnungen(client)
    andere = client.post("/immobilien/", json={"name": "Anderes Haus", "adresse": "B"}).json()["id"]
    rid = client.post("/ruecklagen", json={"immobilie_id": o, "einheit_id": we1, "name": "WE 1", "beginn": "2025-01-01"}).json()["id"]
    r = client.put(f"/ruecklagen/{rid}", json={"immobilie_id": andere, "name": "Umgezogen", "beginn": "2025-01-01"})
    assert r.status_code == 422, r.text  # übernommene Einheit WE 1 gehört nicht zum neuen Objekt
    topf = client.get("/ruecklagen", params={"immobilie_id": o}).json()[0]
    assert topf["einheit_id"] == we1 and topf["immobilie_id"] == o  # unverändert gespeichert


def test_sammelzahlung_ueber_objektgrenzen(client):
    """P2: Sammelzahlung an einem Vertrag, deren Anteile Forderungen eines anderen Objekts tilgen."""
    o1, ((we1, v1), _) = _wohnungen_mit_vertraegen(client)
    o2 = client.post("/immobilien/", json={"name": "ZweitHaus", "adresse": "B"}).json()["id"]
    we2 = client.post("/einheiten/", json={"immobilie_id": o2, "typ": "Wohnung", "bezeichnung": "WE Fremd", "flaeche": 60}).json()["id"]
    m = client.post("/miete/mieter", json={"vorname": "M.", "nachname": "TEST-Sammel-Fremd"}).json()["id"]
    v2 = client.post("/miete/vertraege", json={"einheit_id": we2, "mieter_id": m, "startdatum": "2025-01-01",
                                                "erste_kondition": {"kaltmiete": 1000, "nk_vorauszahlung": 0}}).json()["id"]
    f1 = _januar_kaltmiete(client, v1)
    f2 = _januar_kaltmiete(client, v2)
    zid = client.post("/miete/zahlungen", json={"mietvertrag_id": v1, "datum": "2025-01-05", "betrag": 1400, "art": "miete"}).json()["id"]
    client.post(f"/miete/zahlungen/{zid}/zuordnungen", json=[{"forderung_id": f1["id"], "betrag": 800}, {"forderung_id": f2["id"], "betrag": 600}])
    d = {ob["immobilie_id"]: ob for ob in client.get("/bewirtschaftung/uebersicht", params={"jahr": 2025}).json()["objekte"]}
    # maßgeblich ist die getilgte Forderung: 800 € beim Objekt 1, 600 € beim Objekt 2
    assert d[o1]["einnahmen"]["summe"] == 800 and {z["einheit_id"]: z for z in d[o1]["einheiten"]}[we1]["einnahmen"]["summe"] == 800
    assert d[o2]["einnahmen"]["summe"] == 600 and {z["einheit_id"]: z for z in d[o2]["einheiten"]}[we2]["einnahmen"]["summe"] == 600
    assert d["summe" if False else o1]["einnahmen"]["nicht_zugeordnet"] == 0
    assert client.get("/bewirtschaftung/uebersicht", params={"jahr": 2025}).json()["summe"]["einnahmen"]["summe"] == 1400


def test_kapitaldienst_darlehen_ueber_erwerb_je_einheit(client):
    """P2: Darlehen ohne ausdrückliche Einheit, aber eindeutig über den Erwerb → Kapitaldienst bei dieser Einheit."""
    o, ((we1, _v1), (we2, _v2)) = _wohnungen_mit_vertraegen(client)
    erwerb = client.post("/erwerbe", json={"datum": "2024-01-01", "kaufpreis": 200000, "einheit_ids": [we1]})
    assert erwerb.status_code == 201, erwerb.text
    d = client.post("/finanzierung/darlehen", json={"immobilie_id": o, "kreditgeber": "TEST-Bank", "ursprungsbetrag": 100000,
                                                     "zinssatz": 3.0, "laufzeit_beginn": "2024-01-01", "art": "annuitaet", "rate": 500,
                                                     "erwerb_id": erwerb.json()["id"]})
    assert d.status_code == 201, d.text
    assert d.json()["einheit_ids"] == [] and d.json()["einheit_ids_wirksam"] == [we1]
    x = next(ob for ob in client.get("/bewirtschaftung/uebersicht", params={"jahr": 2025}).json()["objekte"] if ob["immobilie_id"] == o)
    e = {z["einheit_id"]: z for z in x["einheiten"]}
    assert e[we1]["kapitaldienst"]["summe"] == 6000 and e[we2]["kapitaldienst"]["summe"] == 0
    assert x["gemeinsam"]["kapitaldienst"]["summe"] == 0 and x["kapitaldienst"]["summe"] == 6000


def test_einheit_mit_ruecklagentopf_nicht_auf_anderes_objekt_verschiebbar(client):
    """Nachreview P2: Objektwechsel einer Einheit mit gebundenem Topf ist gesperrt (409)."""
    o, (we1,) = _zwei_wohnungen(client, flaechen=(50.0,), kaltmieten=(0,))
    andere = client.post("/immobilien/", json={"name": "ZielHaus", "adresse": "C"}).json()["id"]
    rid = client.post("/ruecklagen", json={"immobilie_id": o, "einheit_id": we1, "name": "WE 1", "zufuehrung_art": "flaeche",
                                           "zufuehrung_wert": 12, "beginn": "2025-01-01"})
    assert rid.status_code == 201, rid.text
    assert client.get("/ruecklagen", params={"immobilie_id": o, "stichtag": "2025-01-31"}).json()[0]["bestand"] == 50.0
    r = client.patch(f"/einheiten/{we1}", json={"immobilie_id": andere})
    assert r.status_code == 409, r.text  # Topf bliebe am alten Objekt, Zuführung würde auf 0 sinken
    topf = client.get("/ruecklagen", params={"immobilie_id": o}).json()[0]
    assert topf["einheit_id"] == we1 and topf["immobilie_id"] == o
    # Einheit ohne Topf darf das Objekt wechseln
    _, (we2,) = _zwei_wohnungen(client, flaechen=(10.0,), kaltmieten=(0,))
    assert client.patch(f"/einheiten/{we2}", json={"immobilie_id": andere}).status_code == 200


def test_bewirtschaftung_uebersicht_laedt_zuordnungen_gebuendelt(client, db_session):
    """Nachreview P2: Die Übersicht lädt Zahlungszuordnungen gebündelt (selectinload), nicht je Forderung."""
    from sqlalchemy import event

    from app.models import Forderung

    o, ((_we1, v1), (_we2, v2)) = _wohnungen_mit_vertraegen(client)
    client.get(f"/miete/vertraege/{v1}/mietkonto")  # stellt alle Forderungen bis heute
    client.get(f"/miete/vertraege/{v2}/mietkonto")
    anzahl_forderungen = db_session.query(Forderung).count()
    assert anzahl_forderungen >= 20  # viele offene Forderungen ohne Zahlungen

    zaehler = {"sql": 0}

    def vor_cursor(_conn, _cursor, statement, *_args, **_kwargs):
        if statement.lstrip().upper().startswith("SELECT"):
            zaehler["sql"] += 1

    bind = db_session.get_bind()
    event.listen(bind, "before_cursor_execute", vor_cursor)
    try:
        r = client.get("/bewirtschaftung/uebersicht", params={"jahr": 2025})
        assert r.status_code == 200, r.text
    finally:
        event.remove(bind, "before_cursor_execute", vor_cursor)
    # Ohne gebündeltes Laden käme mindestens eine Abfrage je Forderung hinzu
    assert zaehler["sql"] < anzahl_forderungen, (zaehler["sql"], anzahl_forderungen)
