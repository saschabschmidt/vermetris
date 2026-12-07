from datetime import date
from decimal import Decimal


def _post(client, pfad, daten):
    antwort = client.post(pfad, json=daten)
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def _bestand(client):
    o = _post(client, "/immobilien/", {"name": "TEST-Haus", "adresse": "TEST-Adresse"})
    wohnung = _post(client, "/einheiten/", {"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "TEST-WE"})
    parkplatz = _post(client, "/einheiten/", {"immobilie_id": o, "typ": "Stellplatz", "bezeichnung": "TEST-SP"})
    person = _post(client, "/miete/mieter", {"vorname": "TEST-Vorname", "nachname": "TEST-Nachname"})
    return o, wohnung, parkplatz, person


def test_ortsfaktor_objektrendite_stellplatz_und_verschuldungsgrad(client):
    o, wohnung, parkplatz, person = _bestand(client)
    _post(client, "/miete/vertraege", {
        "einheit_id": wohnung, "weitere_einheit_ids": [parkplatz], "mieter_id": person, "startdatum": "2024-02-15",
        "erste_kondition": {"kaltmiete": 700.03, "nk_vorauszahlung": 199.55, "stellplatzmiete": 41.97},
    })
    _post(client, "/finanzierung/darlehen", {
        "immobilie_id": o, "kreditgeber": "TEST-Bank", "ursprungsbetrag": 87000, "restschuld": 66780,
    })
    _post(client, "/bewertungen", {"immobilie_id": o, "datum": "2024-03-01", "methode": "gutachten", "betrag": 155000})
    ort = _post(client, "/mietwert/orte", {"name": "TEST-Ort", "art": "faktor", "wert": "15"})
    pfad = f"/mietwert/objekte/{o}"

    assert client.get(pfad).json()["marktwert"] is None
    assert client.put(pfad, json={"ort_id": ort, "ansatz": None}).status_code == 200
    r = client.get(pfad).json()
    assert r["quelle"] == "ort"
    assert r["stichtag"] == date.today().isoformat()
    assert Decimal(r["jahresnettokaltmiete"]) == Decimal("8904.00")
    assert Decimal(r["marktwert"]) == Decimal("133560.00")
    assert Decimal(r["restschuld"]) == Decimal("66780.00")
    assert Decimal(r["verschuldungsgrad"]) == Decimal("0.50")
    assert Decimal(r["rendite_prozent"]).quantize(Decimal("0.01")) == Decimal("6.67")

    vergangen = client.get(pfad, params={"stichtag": "2024-02-15"}).json()
    assert Decimal(vergangen["marktwert"]) == Decimal("133560.00")
    assert vergangen["restschuld"] is None and vergangen["verschuldungsgrad"] is None
    # Leerstand ohne hinterlegte Marktmiete: Miete und Wert bleiben offen statt 0 (30.11.2026).
    vor_vertrag = client.get(pfad, params={"stichtag": "2024-02-14"}).json()
    assert vor_vertrag["jahresnettokaltmiete"] is None and vor_vertrag["marktwert"] is None
    assert any("keine geschätzte Marktmiete" in h for h in vor_vertrag["hinweise"])

    assert client.put(pfad, json={"ort_id": ort, "ansatz": {"art": "rendite", "wert": "5"}}).status_code == 200
    r = client.get(pfad).json()
    assert r["quelle"] == "objekt"
    assert Decimal(r["faktor"]) == 20 and Decimal(r["marktwert"]) == Decimal("178080.00")
    assert Decimal(r["verschuldungsgrad"]) == Decimal("0.375")
    assert client.get("/finanzierung/kpis/portfolio").json()["pro_objekt"][0]["wert_basis"] == 155000

    assert client.put(f"/mietwert/orte/{ort}", json={"name": "TEST-Ort", "art": "faktor", "wert": "16.5"}).status_code == 200
    assert client.put(pfad, json={"ort_id": ort, "ansatz": None}).status_code == 200
    assert Decimal(client.get(pfad).json()["marktwert"]) == Decimal("146916.00")
    assert client.put(pfad, json={"ort_id": None, "ansatz": None}).status_code == 200
    assert client.get(pfad).json()["marktwert"] is None


def test_unvollstaendige_miete_erzeugt_keinen_teilwert(client):
    o, wohnung, _, person = _bestand(client)
    _post(client, "/miete/vertraege", {
        "einheit_id": wohnung, "mieter_id": person, "startdatum": "2025-01-01", "nebenkosten_art": "inklusiv",
        "erste_kondition": {"kaltmiete": 989},
    })
    pfad = f"/mietwert/objekte/{o}"
    assert client.put(pfad, json={"ort_id": None, "ansatz": {"art": "faktor", "wert": "15"}}).status_code == 200
    r = client.get(pfad).json()
    assert r["jahresnettokaltmiete"] is None and r["marktwert"] is None and r["verschuldungsgrad"] is None
    assert any("Inklusivmiete" in h for h in r["hinweise"])


def test_historischer_verschuldungsgrad_aus_darlehensplan(client):
    o, wohnung, _, person = _bestand(client)
    _post(client, "/miete/vertraege", {
        "einheit_id": wohnung, "mieter_id": person, "startdatum": "2024-01-01",
        "erste_kondition": {"kaltmiete": 550},
    })
    _post(client, "/finanzierung/darlehen", {
        "immobilie_id": o, "kreditgeber": "TEST-Bank", "ursprungsbetrag": 100000, "art": "annuitaet",
        "laufzeit_beginn": "2024-01-01", "erste_rate_am": "2024-02-01", "rate": 1000, "zinssatz": 0,
    })
    pfad = f"/mietwert/objekte/{o}"
    assert client.put(pfad, json={"ort_id": None, "ansatz": {"art": "faktor", "wert": "15"}}).status_code == 200
    am_ratetag = client.get(pfad, params={"stichtag": "2024-02-01"}).json()
    assert Decimal(am_ratetag["marktwert"]) == Decimal("99000.00")
    assert Decimal(am_ratetag["restschuld"]) == Decimal("99000.00")
    assert Decimal(am_ratetag["verschuldungsgrad"]) == 1


def test_einstellungen_pruefen_werte_und_zuordnung(client):
    o, _, _, _ = _bestand(client)
    pfad = f"/mietwert/objekte/{o}"
    assert client.get("/mietwert/objekte/9999").status_code == 404
    assert client.get(pfad, params={"stichtag": "2099-01-01"}).status_code == 422
    assert client.put(pfad, json={"ort_id": 9999, "ansatz": None}).status_code == 422
    for wert in ("-5", "0", "NaN", "Infinity", "1.0000001", "1000000"):
        assert client.put(pfad, json={"ort_id": None, "ansatz": {"art": "faktor", "wert": wert}}).status_code == 422
    _post(client, "/mietwert/orte", {"name": "TEST-Ort", "art": "faktor", "wert": "15"})
    assert client.post("/mietwert/orte", json={"name": " TEST-Ort ", "art": "faktor", "wert": "16"}).status_code == 409


def test_ortsnamen_sind_beim_anlegen_und_umbenennen_eindeutig(client):
    pfad = "/mietwert/orte"
    daten = {"art": "faktor", "wert": "15"}
    erster = _post(client, pfad, {**daten, "name": "TEST-München"})
    zweiter = _post(client, pfad, {**daten, "name": "TEST-Zweiter Ort"})

    for doppelt in ("test-münchen", "  TEST-MU\u0308NCHEN  "):
        assert client.post(pfad, json={**daten, "name": doppelt}).status_code == 409
        assert client.put(f"{pfad}/{zweiter}", json={**daten, "name": doppelt, "wert": "16"}).status_code == 409

    umbenannt = client.put(f"{pfad}/{erster}", json={**daten, "name": "TEST-MÜNCHEN"})
    assert umbenannt.status_code == 200
    assert umbenannt.json()["name"] == "TEST-MÜNCHEN"
    orte = client.get(pfad).json()
    assert {ort["id"]: ort["name"] for ort in orte} == {erster: "TEST-MÜNCHEN", zweiter: "TEST-Zweiter Ort"}
    assert all(Decimal(ort["wert"]) == Decimal("15") for ort in orte)


def test_bewertung_je_einheit_mit_vererbung_leerstand_und_restschuld(client):
    o, wohnung, parkplatz, person = _bestand(client)
    assert client.patch(f"/einheiten/{wohnung}", json={"flaeche": 61.5}).status_code == 200
    leer = _post(client, "/einheiten/", {"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "TEST-WE2", "flaeche": 50})
    _post(client, "/miete/vertraege", {
        "einheit_id": wohnung, "weitere_einheit_ids": [parkplatz], "mieter_id": person, "startdatum": "2024-02-15",
        "erste_kondition": {"kaltmiete": 700.03, "nk_vorauszahlung": 199.55, "stellplatzmiete": 41.97},
    })
    _post(client, "/finanzierung/darlehen", {
        "immobilie_id": o, "kreditgeber": "TEST-Bank", "ursprungsbetrag": 87000, "restschuld": 66780, "einheit_ids": [wohnung],
    })
    ort = _post(client, "/mietwert/orte", {"name": "TEST-Ort", "art": "faktor", "wert": "15", "marktmiete_qm": "10"})
    assert client.put(f"/mietwert/objekte/{o}", json={"ort_id": ort, "ansatz": None}).status_code == 200

    w = client.get(f"/mietwert/einheiten/{wohnung}").json()
    assert w["quelle_ansatz"] == "ort" and w["leerstand"] is False and w["miete_geschaetzt"] is False
    assert Decimal(w["jahresnettokaltmiete"]) == Decimal("8904.00") and Decimal(w["marktwert"]) == Decimal("133560.00")
    assert Decimal(w["restschuld"]) == Decimal("66780.00") and w["restschuld_anteilig"] is False
    assert Decimal(w["verschuldungsgrad"]) == Decimal("0.50")

    sp = client.get(f"/mietwert/einheiten/{parkplatz}").json()
    assert Decimal(sp["jahresnettokaltmiete"]) == 0 and sp["marktwert"] is None
    assert any("mitvermietet" in h for h in sp["hinweise"])

    l = client.get(f"/mietwert/einheiten/{leer}").json()
    assert l["leerstand"] is True and l["miete_geschaetzt"] is True and l["quelle_marktmiete"] == "ort"
    assert Decimal(l["jahresnettokaltmiete"]) == Decimal("6000.00") and Decimal(l["marktwert"]) == Decimal("90000.00")
    assert Decimal(l["restschuld"]) == 0 and Decimal(l["verschuldungsgrad"]) == 0
    assert any("Leerstand" in h and "10,00 €/m² × 50 m²" in h for h in l["hinweise"])

    eigen = {"ansatz": {"art": "rendite", "wert": "5"}, "marktmiete_qm": "12"}
    assert client.put(f"/mietwert/einheiten/{leer}", json=eigen).status_code == 200
    l = client.get(f"/mietwert/einheiten/{leer}").json()
    assert l["quelle_ansatz"] == "einheit" and l["quelle_marktmiete"] == "einheit"
    assert Decimal(l["jahresnettokaltmiete"]) == Decimal("7200.00") and Decimal(l["marktwert"]) == Decimal("144000.00")
    assert l["einstellung"]["ansatz"]["art"] == "rendite"

    # Objekt: Summe der Einheiten, die Marktmiete der leeren Einheit fließt gekennzeichnet ein; Ansatz des Objekts bzw. Orts.
    objekt = client.get(f"/mietwert/objekte/{o}").json()
    assert Decimal(objekt["jahresnettokaltmiete"]) == Decimal("16104.00") and objekt["miete_geschaetzt"] is True
    assert Decimal(objekt["marktwert"]) == Decimal("241560.00")

    assert client.put(f"/mietwert/einheiten/{leer}", json={"ansatz": None, "marktmiete_qm": None}).status_code == 200
    assert client.get(f"/mietwert/einheiten/{leer}").json()["quelle_ansatz"] == "ort"
    assert client.get("/mietwert/einheiten/999999").status_code == 404
    assert client.put(f"/mietwert/einheiten/{leer}", json={"ansatz": None, "marktmiete_qm": "0"}).status_code == 422


def test_marktmiete_am_objekt_hat_vorrang_vor_ort(client):
    o, wohnung, _, _ = _bestand(client)
    assert client.patch(f"/einheiten/{wohnung}", json={"flaeche": 40}).status_code == 200
    ort = _post(client, "/mietwert/orte", {"name": "TEST-Ort-2", "art": "faktor", "wert": "20", "marktmiete_qm": "9"})
    assert client.put(f"/mietwert/objekte/{o}", json={"ort_id": ort, "ansatz": None, "marktmiete_qm": "11.50"}).status_code == 200
    w = client.get(f"/mietwert/einheiten/{wohnung}").json()
    assert w["quelle_marktmiete"] == "objekt" and Decimal(w["jahresnettokaltmiete"]) == Decimal("5520.00")
    assert client.get(f"/mietwert/objekte/{o}").json()["einstellung"]["marktmiete_qm"] == "11.50"


def test_besonderheit_nur_fuer_verwaltung(client):
    o, wohnung, _, _ = _bestand(client)
    r = client.patch(f"/einheiten/{wohnung}", json={"besonderheit": "TEST-Kommentar für die Bank"})
    assert r.status_code == 200 and r.json()["besonderheit"] == "TEST-Kommentar für die Bank"
    assert client.patch(f"/einheiten/{wohnung}", json={"besonderheit": "x" * 501}).status_code == 422
    from app.zugriff_bestand import einheitsfelder
    from app.models import Einheit

    assert einheitsfelder(Einheit(id=1, immobilie_id=o, typ="Wohnung", besonderheit="geheim")).besonderheit is None


def test_empfangskonto_je_vertrag_mit_gueltigkeit(client, db_session):
    o, wohnung, _, person = _bestand(client)
    vertrag = _post(client, "/miete/vertraege", {
        "einheit_id": wohnung, "mieter_id": person, "startdatum": "2024-01-01", "enddatum": "2025-12-31",
        "erste_kondition": {"kaltmiete": 500},
    })
    konto = _post(client, "/bankkonten", {"name": "TEST-Mietkonto", "iban": "DE00TEST"})
    pfad = f"/miete/vertraege/{vertrag}/empfangskonten"
    assert client.post(pfad, json={"bankkonto_id": konto, "gueltig_ab": "2023-12-31"}).status_code == 422
    assert client.post(pfad, json={"bankkonto_id": konto, "gueltig_ab": "2024-01-01", "gueltig_bis": "2026-01-31"}).status_code == 422
    erster = _post(client, pfad, {"bankkonto_id": konto, "gueltig_ab": "2024-01-01", "gueltig_bis": "2024-12-31"})
    assert client.post(pfad, json={"bankkonto_id": konto, "gueltig_ab": "2024-06-01"}).status_code == 409
    zweiter = _post(client, pfad, {"bankkonto_id": konto, "gueltig_ab": "2025-01-01"})
    liste = client.get(pfad).json()
    assert [z["id"] for z in liste] == [erster, zweiter] and liste[0]["bankkonto_name"] == "TEST-Mietkonto"

    from app.api.empfangskonten import empfangskonto_am

    assert empfangskonto_am(db_session, vertrag, date(2024, 6, 1)).id == konto
    assert empfangskonto_am(db_session, vertrag, date(2023, 6, 1)) is None
    assert client.put(f"{pfad}/{zweiter}", json={"bankkonto_id": konto, "gueltig_ab": "2024-12-01"}).status_code == 409
    assert client.delete(f"{pfad}/{erster}").status_code == 204
    assert client.put(f"{pfad}/{zweiter}", json={"bankkonto_id": konto, "gueltig_ab": "2024-12-01"}).status_code == 200
    assert client.delete(f"/miete/vertraege/999999/empfangskonten/{zweiter}").status_code == 404
