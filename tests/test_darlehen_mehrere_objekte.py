"""Ein Darlehen finanziert einen Kauf mit Einheiten in mehreren Objekten."""
from datetime import date, datetime

import pytest

from app.models_extensions import DarlehensZahlung


def _neu(client, pfad, status=201, **daten):
    r = client.post(pfad, json=daten)
    assert r.status_code == status, r.text
    return r.json()


@pytest.fixture
def kauf(client):
    """Wohnung (90.000 €) und Stellplatz auf eigenem Flurstück (10.000 €) in einem Kauf."""
    haus = _neu(client, "/immobilien/", name="TEST-Haus", adresse="A")["id"]
    platz = _neu(client, "/immobilien/", name="TEST-Stellplätze", adresse="B")["id"]
    we = _neu(client, "/einheiten/", immobilie_id=haus, typ="Wohnung", bezeichnung="WE 1", flaeche=60, kaufpreisanteil=90000)["id"]
    sp = _neu(client, "/einheiten/", immobilie_id=platz, typ="Stellplatz", bezeichnung="SP 1", kaufpreisanteil=10000)["id"]
    erwerb = _neu(client, "/erwerbe", datum="2024-01-01", kaufpreis=100000, einheit_ids=[we, sp])["id"]
    return {"haus": haus, "platz": platz, "we": we, "sp": sp, "erwerb": erwerb}


def _darlehen(client, k, status=201, **daten):
    return _neu(client, "/finanzierung/darlehen", status, **{
        "immobilie_id": k["haus"], "kreditgeber": "TEST-Bank", "ursprungsbetrag": 80000, "zinssatz": 3.0, "laufzeit_beginn": "2024-01-01",
        "art": "annuitaet", "rate": 400, "einheit_ids": [k["we"], k["sp"]], **daten})


def test_objekte_tragen_ihren_anteil(client, kauf):
    d = _darlehen(client, kauf)
    assert d["erwerb_id"] == kauf["erwerb"] and d["immobilie_ids"] == [kauf["haus"], kauf["platz"]]
    assert d["objekt_aufteilung"] == "TEST-Haus 90 %, TEST-Stellplätze 10 %" and d["hinweise"] == []
    kpis = client.get("/finanzierung/kpis/portfolio").json()
    je = {o["immobilie_id"]: o for o in kpis["pro_objekt"]}
    assert (je[kauf["haus"]]["summe_ursprungsdarlehen"], je[kauf["platz"]]["summe_ursprungsdarlehen"]) == (72000, 8000)
    assert je[kauf["haus"]]["restschuld"] + je[kauf["platz"]]["restschuld"] == pytest.approx(d["restschuld_aktuell"])
    assert je[kauf["haus"]]["ltv"] == pytest.approx(je[kauf["platz"]]["ltv"], abs=1e-6)
    assert kpis["portfolio"]["restschuld"] == pytest.approx(d["restschuld_aktuell"])
    # Filter nach dem zweiten Objekt findet das Darlehen
    assert [x["id"] for x in client.get("/finanzierung/darlehen", params={"immobilie_id": kauf["platz"]}).json()] == [d["id"]]

    ue = client.get("/bewirtschaftung/uebersicht", params={"jahr": 2025}).json()
    objekte = {o["immobilie_id"]: o for o in ue["objekte"]}
    kd = [objekte[kauf[x]]["kapitaldienst"]["summe"] for x in ("haus", "platz")]
    assert kd == [4320, 480] and ue["summe"]["kapitaldienst"]["summe"] == 4800
    assert objekte[kauf["platz"]]["einheiten"][0]["kapitaldienst"]["summe"] == 480

    kz = client.get("/kennzahlen", params={"jahr": 2025}).json()
    eigen = {o["immobilie_id"]: o["eigenkapital"] for o in kz["objekte"]}
    assert eigen == {kauf["haus"]: 18000, kauf["platz"]: 2000}
    [erwerb] = kz["erwerbe"]
    assert (erwerb["eigenkapital"], erwerb["kapitaldienst"]) == (20000, 4800)


def test_zinsen_und_belastungen_je_objekt(client, kauf):
    d = _darlehen(client, kauf)
    r = client.post(f"/finanzierung/darlehen/{d['id']}/zinsen", json={"von": "2025-01-01", "bis": "2025-12-31", "zusammenfassen": True}).json()
    assert r["angelegt"] == 2
    ausgaben = {a["immobilie_id"]: a["summe"] for a in client.get("/ausgaben").json()}
    assert sum(ausgaben.values()) == pytest.approx(r["summe"]) and ausgaben[kauf["platz"]] == pytest.approx(r["summe"] / 10, abs=0.01)
    assert client.get(f"/finanzierung/darlehen/{d['id']}/zinsen/abweichungen").json() == []
    # Nichts ist mehr offen, eine zweite Übernahme legt nichts an
    assert client.post(f"/finanzierung/darlehen/{d['id']}/zinsen", json={"von": "2025-01-01", "bis": "2025-12-31"}).json()["angelegt"] == 0
    for objekt, anteil in (("haus", 0.9), ("platz", 0.1)):
        steuer = client.get("/steuer/aufstellung", params={"jahr": 2025, "immobilie_id": kauf[objekt]}).json()
        assert steuer["werbungskosten_summe"] == pytest.approx(r["summe"] * anteil, abs=0.01)

    pfad = f"/finanzierung/darlehen/{d['id']}/belastungen"
    _neu(client, pfad, datum="2025-06-01", betrag=100.05, art="gebuehr")
    belastungen = client.get(pfad).json()
    assert [(b["betrag"], b["objekt"]) for b in belastungen] == [(90.04, "TEST-Haus"), (10.01, "TEST-Stellplätze")]
    r = client.put(f"/finanzierung/belastungen/{belastungen[1]['id']}", json={"datum": "2025-06-01", "betrag": 12, "art": "gebuehr"})
    assert r.status_code == 200, r.text
    assert next(a for a in client.get("/ausgaben").json() if a["id"] == belastungen[1]["ausgabe_id"])["immobilie_id"] == kauf["platz"]


def test_cashflow_verrechnet_zinsausgaben_beider_objekte(client, kauf):
    d = _darlehen(client, kauf)
    plan = client.get(f"/finanzierung/darlehen/{d['id']}/plan").json()
    for z in plan["zeilen"]:
        if z["datum"].startswith("2025") and z["art"] == "rate":
            r = client.post(f"/finanzierung/darlehen/{d['id']}/ist-zahlungen", json={
                "datum": z["datum"], "betrag": z["zahlung"], "zinsen": z["zinsen"], "tilgung": z["tilgung"]})
            assert r.status_code == 201, r.text
    client.post(f"/finanzierung/darlehen/{d['id']}/zinsen", json={"von": "2025-01-01", "bis": "2025-12-31", "zusammenfassen": True})

    def jahr(**auswahl):
        r = client.get("/analytics/cashflow", params={"von": "2025-01-01", **auswahl})
        assert r.status_code == 200, r.text
        return [p for p in r.json()["punkte"] if p["periode"].startswith("2025")]

    summen = []
    for auswahl in ({"ebene": "portfolio"}, {"ebene": "objekt", "immobilie_id": kauf["haus"]}, {"ebene": "objekt", "immobilie_id": kauf["platz"]}):
        punkte = jahr(**auswahl)
        assert all(p["netto"] is not None for p in punkte), auswahl
        summen.append((sum(p["kapitaldienst_gesamt"] for p in punkte), sum(p["ausgaben"] for p in punkte)))
    assert summen[0] == pytest.approx((4800, 0)) and summen[1] == pytest.approx((4320, 0)) and summen[2] == pytest.approx((480, 0))


def test_frueher_uebernommene_zinsen_aufteilen(client, kauf):
    d = _darlehen(client, kauf, einheit_ids=[kauf["we"]], erwerb_id=kauf["erwerb"])
    for jahr in (2024, 2025):
        client.post(f"/finanzierung/darlehen/{d['id']}/zinsen", json={"von": f"{jahr}-01-01", "bis": f"{jahr}-12-31", "zusammenfassen": True})
    r = client.patch(f"/finanzierung/darlehen/{d['id']}", json={"einheit_ids": [kauf["we"], kauf["sp"]]})
    assert r.status_code == 200, r.text
    assert r.json()["ungeteilte_zinsen"] == [2024, 2025]
    vorher = sum(a["summe"] for a in client.get("/ausgaben").json())
    pfad = f"/finanzierung/darlehen/{d['id']}/zinsen/aufteilen"
    assert client.post(pfad, json={"ab_jahr": 2025}).json()["angelegt"] == 1
    assert client.get(f"/finanzierung/darlehen/{d['id']}").json()["ungeteilte_zinsen"] == [2024]
    assert client.post(pfad, json={"ab_jahr": 2025}).json()["angelegt"] == 0
    assert sum(a["summe"] for a in client.get("/ausgaben").json()) == pytest.approx(vorher)
    assert client.get(f"/finanzierung/darlehen/{d['id']}/zinsen/abweichungen").json() == []


def test_regeln_der_zuordnung(client, kauf):
    fremd = _neu(client, "/einheiten/", immobilie_id=kauf["platz"], typ="Stellplatz", bezeichnung="SP 2")["id"]
    assert "selben Erwerb" in _darlehen(client, kauf, 422, einheit_ids=[kauf["we"], fremd])["detail"]
    assert "zum Objekt" in _darlehen(client, kauf, 422, einheit_ids=[kauf["sp"]])["detail"]
    assert client.put(f"/einheiten/{kauf['sp']}", json={"kaufpreisanteil": None}).status_code == 200
    assert "Kaufpreisanteil" in _darlehen(client, kauf, 422)["detail"]


def test_hinweis_bei_darlehen_nur_ueber_den_erwerb(client, kauf):
    """Vorhandene Darlehen bleiben unverändert beim Objekt; ein Hinweis nennt die weiteren Einheiten."""
    d = _darlehen(client, kauf, einheit_ids=None, erwerb_id=kauf["erwerb"])
    assert d["immobilie_ids"] == [kauf["haus"]] and "auch Einheiten in anderen Objekten" in d["hinweise"][0]


def test_analyse_und_zinsszenario(client, kauf):
    d = _darlehen(client, kauf, end_zinsbindung="2030-12-31")
    alle = client.get("/analytics/finanzierung").json()
    [zeile] = alle["darlehen"]
    assert zeile["immobilie_ids"] == [kauf["haus"], kauf["platz"]]
    assert sum(o["restschuld"] for o in alle["objekte"]) == pytest.approx(zeile["restschuld"])
    nur = client.get("/analytics/finanzierung", params={"immobilie_id": kauf["platz"]}).json()
    assert nur["gesamt"]["restschuld"] == pytest.approx(zeile["restschuld"] / 10, abs=0.01)
    s = client.get("/finanzierung/zinsszenario").json()
    assert sorted(float(o["kapitaldienst_heute"]) for o in s["objekte"]) == [480, 4320] and float(s["portfolio"]["kapitaldienst_heute"]) == 4800
    for pfad in (f"/reports/immobilien/{kauf['platz']}/bank", "/reports/portfolio/bank"):
        r = client.get(pfad)
        assert r.status_code == 200 and r.content[:4] == b"%PDF", (pfad, d["id"], r.text[:200])


@pytest.mark.parametrize("alleineigentum", [True, False])
def test_erweiterung_bei_erfasstem_eigentum(client, kauf, alleineigentum):
    """Gehören alle Einheiten derselben Person, lässt sich ein objektweites Darlehen auf den ganzen Kauf erweitern."""
    d = _darlehen(client, kauf, einheit_ids=[kauf["we"]], erwerb_id=kauf["erwerb"])
    person = [_neu(client, "/eigentum/eigentuemer", 200, name=f"TEST-Person {i}")["id"] for i in (1, 2)]
    for einheit, eigentuemer in ((kauf["we"], person[0]), (kauf["sp"], person[0 if alleineigentum else 1])):
        _neu(client, "/eigentum/anteile", einheit_ids=[einheit], eigentuemer_id=eigentuemer, anteil="1", gueltig_ab="2024-01-01")
    pfad = f"/finanzierung/darlehen/{d['id']}"
    r = client.patch(pfad, json={"einheit_ids": [kauf["we"], kauf["sp"]]})
    assert r.status_code == (200 if alleineigentum else 409), r.text
    if alleineigentum:
        assert client.patch(pfad, json={"einheit_ids": [kauf["we"]]}).json()["immobilie_ids"] == [kauf["haus"]]
        # Die Konditionen des wieder objektweiten Darlehens bleiben bestätigungspflichtig
        assert client.patch(pfad, json={"rate": 500}).status_code == 409


def test_planraten_und_sondertilgung_nur_mit_anteil(client, db_session, kauf):
    """Nicht erfasste Raten und Sondertilgungen aus dem Plan zählen je Objekt mit dem Anteil, im Portfolio voll."""
    d = _darlehen(client, kauf)
    db_session.add(DarlehensZahlung(darlehen_id=d["id"], datum=date(2025, 6, 1), betrag=400, quelle="manuell", erstellt_am=datetime(2025, 6, 1)))
    db_session.commit()
    _neu(client, f"/finanzierung/darlehen/{d['id']}/sondertilgungen", darlehen_id=d["id"], datum="2025-06-15", betrag=1000)

    def monate(**umfang):
        r = client.get("/analytics/cashflow", params={"von": "2025-05-01", "planersatz": True, **umfang}).json()
        return {p["periode"]: p for p in r["punkte"]}
    alle = monate()
    haus, platz = (monate(ebene="objekt", immobilie_id=kauf[x]) for x in ("haus", "platz"))
    for monat, summe in (("2025-05", 400), ("2025-06", 1400)):
        assert [x[monat]["kapitaldienst_gesamt"] for x in (alle, haus, platz)] == [summe, summe * 0.9, summe * 0.1]
        assert alle[monat]["planersatz"]

    def dscr(**filter_):
        jahre = client.get("/analytics/finanzierung", params=filter_).json()["dscr"]
        return next(j for j in jahre if j["jahr"] == 2025)["kapitaldienst_mit_plan"]
    assert [dscr(), dscr(immobilie_id=kauf["haus"]), dscr(immobilie_id=kauf["platz"])] == [4800, 4320, 480]
