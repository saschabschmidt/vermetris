"""Zinsszenarien zum Ende der Zinsbindung mit synthetischen TEST-Werten (siehe tests/TESTDATEN.md)."""
from datetime import date
from decimal import Decimal

from app.services.zinsszenario import anschlussrate


def _post(client, pfad, daten):
    antwort = client.post(pfad, json=daten)
    assert antwort.status_code == 201, antwort.text
    return antwort.json()


def _darlehen(client, o, **extra):
    body = {"immobilie_id": o, "kreditgeber": "TEST-Bank", "ursprungsbetrag": 100000, "zinssatz": 3.0,
            "laufzeit_beginn": "2024-01-01", "art": "annuitaet", "rate": 500}
    body.update(extra)
    return _post(client, "/finanzierung/darlehen", body)


def _bestand(client):
    o = _post(client, "/immobilien/", {"name": "TEST-Haus", "adresse": "TEST-Weg 1, TEST-Ort"})["id"]
    e = _post(client, "/einheiten/", {"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "TEST-ETW1"})["id"]
    m = _post(client, "/miete/mieter", {"vorname": "TEST", "nachname": "Mieter"})["id"]
    vorjahr = date.today().year - 1
    v = _post(client, "/miete/vertraege", {"einheit_id": e, "mieter_id": m, "startdatum": "2024-01-01",
                                           "erste_kondition": {"kaltmiete": 1000}})["id"]
    _post(client, "/miete/zahlungen", {"mietvertrag_id": v, "datum": f"{vorjahr}-06-15", "betrag": 12000, "status": "bezahlt"})
    return o


def test_anschlussrate_formel():
    assert anschlussrate(Decimal("120000.00"), Decimal(4), Decimal(2)) == Decimal("600.00")
    assert anschlussrate(Decimal("100000.00"), Decimal("3.5"), Decimal("1.5")) == Decimal("416.67")


def test_zinsszenario_je_darlehen_und_objekt(client):
    o = _bestand(client)
    mit = _darlehen(client, o, end_zinsbindung="2030-12-31")
    ohne = _darlehen(client, o, kreditgeber="TEST-Kasse", rate=300)
    folge = _darlehen(client, o, kreditgeber="TEST-Sparkasse", rate=400, end_zinsbindung="2028-12-31")
    antwort = client.post(f"/finanzierung/darlehen/{folge['id']}/zinsperioden",
                          json={"darlehen_id": folge["id"], "beginn": "2029-01-01", "ende": "2038-12-31", "zinssatz": 3.8})
    assert antwort.status_code in (200, 201), antwort.text

    r = client.get("/finanzierung/zinsszenario")
    assert r.status_code == 200, r.text
    s = r.json()
    assert [Decimal(z) for z in s["zinssaetze"]] == [3, 4, 5, 6] and Decimal(s["tilgung"]) == 2
    assert s["basisjahr"] == date.today().year - 1
    zeilen = {z["darlehen_id"]: z for z in s["darlehen"]}

    z = zeilen[mit["id"]]
    plan = client.get(f"/finanzierung/darlehen/{mit['id']}/plan").json()
    rest = Decimal(str(plan["restschuld_zinsbindungsende"]))
    assert z["im_szenario"] is True and z["end_zinsbindung"] == "2030-12-31"
    assert Decimal(z["restschuld_zinsbindungsende"]) == rest and Decimal(z["rate_heute"]) == 500
    assert [Decimal(x["rate"]) for x in z["szenarien"]] == [anschlussrate(rest, Decimal(p), Decimal(2)) for p in (3, 4, 5, 6)]
    assert Decimal(z["szenarien"][0]["differenz"]) == Decimal(z["szenarien"][0]["rate"]) - 500

    assert zeilen[ohne["id"]]["im_szenario"] is False
    assert any("Kein Ende der Zinsbindung" in h for h in zeilen[ohne["id"]]["hinweise"])
    assert zeilen[folge["id"]]["im_szenario"] is False
    assert any("Anschlusskondition ab 01.01.2029" in h for h in zeilen[folge["id"]]["hinweise"])
    # Sortierung nach Zinsbindungsende, ohne Ende zuletzt
    assert [z["darlehen_id"] for z in s["darlehen"]] == [folge["id"], mit["id"], ohne["id"]]

    [objekt] = s["objekte"]
    assert objekt["name"] == "TEST-Haus" and objekt["immobilie_id"] == o
    assert Decimal(objekt["kapitaldienst_heute"]) == (500 + 300 + 400) * 12
    assert Decimal(objekt["ertrag_zahlungsfluss"]) == 12000
    assert Decimal(objekt["dscr_zahlungsfluss_heute"]) == (Decimal(12000) / Decimal(14400)).quantize(Decimal("0.01"))
    erstes = objekt["szenarien"][0]
    kd = (Decimal(z["szenarien"][0]["rate"]) + 300 + 400) * 12
    assert Decimal(erstes["kapitaldienst"]) == kd
    assert Decimal(erstes["dscr_zahlungsfluss"]) == (Decimal(12000) / kd).quantize(Decimal("0.01"))
    assert s["portfolio"]["name"] == "Portfolio" and Decimal(s["portfolio"]["kapitaldienst_heute"]) == 14400

    nur = client.get("/finanzierung/zinsszenario", params={"immobilie_id": o, "zinssaetze": ["4.5"], "tilgung": "1.5"}).json()
    assert nur["portfolio"] is None and [Decimal(x) for x in nur["zinssaetze"]] == [Decimal("4.5")]
    z = next(x for x in nur["darlehen"] if x["darlehen_id"] == mit["id"])
    assert Decimal(z["szenarien"][0]["rate"]) == anschlussrate(rest, Decimal("4.5"), Decimal("1.5"))


def test_zinsszenario_pruefungen_und_pdf(client):
    o = _bestand(client)
    _darlehen(client, o, end_zinsbindung="2030-12-31")
    assert client.get("/finanzierung/zinsszenario", params={"zinssaetze": [1, 2, 3, 4, 5, 6, 7]}).status_code == 422
    assert client.get("/finanzierung/zinsszenario", params={"zinssaetze": [25]}).status_code == 422
    assert client.get("/finanzierung/zinsszenario", params={"tilgung": 11}).status_code == 422
    assert client.get("/finanzierung/zinsszenario", params={"immobilie_id": 999999}).status_code == 404
    pdf = client.get("/finanzierung/zinsszenario.pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert "zinsszenario_" in pdf.headers["content-disposition"]


def test_zinsszenario_ohne_darlehen(client):
    _bestand(client)
    s = client.get("/finanzierung/zinsszenario").json()
    assert s["darlehen"] == [] and s["objekte"] == [] and s["portfolio"] is None
