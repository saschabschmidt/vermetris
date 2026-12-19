"""Darlehensgruppe: ein Bankdarlehen für mehrere Objekte, verteilt nach Mittelverwendung."""
import json
from decimal import Decimal

import pytest

from app.services import darlehensgruppen as dg

CSV = """Buchungstag;Betrag;Name;Verwendungszweck;Transaktions-ID
02.02.2026;-500,00;TEST-Bank;Rate Darlehen;G-1
02.03.2026;-500,00;TEST-Bank;Rate Darlehen;G-2
01.04.2026;-480,00;TEST-Bank;Rate Darlehen;G-3
"""

BASIS = {"kreditgeber": "TEST-Bank", "zinssatz": 3.0, "art": "annuitaet", "laufzeit_beginn": "2026-01-01",
         "zinsmethode": "30/360"}


@pytest.fixture()
def objekte(client):
    return [client.post("/immobilien/", json={"name": f"TEST-Haus {n}", "adresse": f"TEST-Weg {n}"}).json()["id"] for n in "AB"]


@pytest.fixture()
def gruppe(client, objekte):
    r = client.post("/finanzierung/darlehensgruppen/neu", json={
        **BASIS, "bezeichnung": "TEST-Renovierung", "ursprungsbetrag": 100000, "rate": 500,
        "verwendungen": [{"immobilie_id": objekte[0], "mittelverwendung": 30000},
                         {"immobilie_id": objekte[1], "mittelverwendung": 70000}]})
    assert r.status_code == 201, r.text
    return r.json()


def _bank(client):
    k = client.post("/bankkonten", json={"name": "TEST-Konto"}).json()["id"]
    files = {"datei": ("a.csv", CSV.encode(), "text/csv")}
    profil = client.post("/bankimporte/vorschau", data={"bankkonto_id": str(k)}, files=files).json()["profil"]
    assert client.post("/bankimporte", data={"bankkonto_id": str(k), "profil": json.dumps(profil)}, files=files).status_code == 201
    return {u["bank_id"]: u["id"] for u in client.get("/bankumsaetze", params={"bankkonto_id": k}).json()}


def _ist(client, darlehen_id):
    return client.get(f"/finanzierung/darlehen/{darlehen_id}/ist-zahlungen").json()


# --- Cent-Verteilung --------------------------------------------------------

def test_aufteilen_ist_centgenau_und_stabil():
    assert dg.aufteilen(Decimal("100.01"), {1: Decimal(1), 2: Decimal(1), 3: Decimal(1)}) == {
        1: Decimal("33.34"), 2: Decimal("33.34"), 3: Decimal("33.33")}
    teile = dg.aufteilen(Decimal("1234.57"), {7: Decimal("30000"), 3: Decimal("70000")})
    assert sum(teile.values()) == Decimal("1234.57")
    assert teile == {3: Decimal("864.20"), 7: Decimal("370.37")}
    with pytest.raises(ValueError):
        dg.aufteilen(Decimal("1"), {1: Decimal("0")})


# --- Anlegen und Bestandsumzug -----------------------------------------------

def test_neuanlage_teilt_betrag_und_rate_nach_mittelverwendung(client, gruppe, objekte):
    teile = {t["immobilie_id"]: t for t in gruppe["teildarlehen"]}
    assert teile[objekte[0]]["ursprungsbetrag"] == 30000 and teile[objekte[1]]["ursprungsbetrag"] == 70000
    assert teile[objekte[0]]["quote_prozent"] == 30 and teile[objekte[1]]["quote_prozent"] == 70
    assert gruppe["ursprungsbetrag_summe"] == 100000
    assert len(gruppe["hinweise"]) == 1 and "unbelegt" in gruppe["hinweise"][0]
    d = client.get(f"/finanzierung/darlehen/{teile[objekte[1]]['darlehen_id']}").json()
    assert d["rate"] == 350 and d["zinssatz"] == 3.0 and d["immobilie_id"] == objekte[1]


def test_bestand_zusammenfassen_ohne_neueingabe(client, objekte):
    ids = [client.post("/finanzierung/darlehen", json={**BASIS, "immobilie_id": o, "ursprungsbetrag": b, "rate": r}).json()["id"]
           for o, b, r in ((objekte[0], 40000, 200), (objekte[1], 60000, 300))]
    vorschlag = client.get("/finanzierung/darlehensgruppen/vorschlaege").json()
    assert [v["darlehen_ids"] for v in vorschlag] == [ids]
    r = client.post("/finanzierung/darlehensgruppen", json={
        "bezeichnung": "TEST-Gruppe", "mitglieder": [{"darlehen_id": i} for i in ids]})
    assert r.status_code == 201, r.text
    g = r.json()
    assert [t["mittelverwendung"] for t in g["teildarlehen"]] == [40000, 60000]
    assert [t["quote_prozent"] for t in g["teildarlehen"]] == [40, 60]
    assert g["kreditgeber"] == "TEST-Bank" and g["rate_aktuell"] == 500
    assert client.get("/finanzierung/darlehensgruppen/vorschlaege").json() == []
    # ein Darlehen gehört höchstens zu einer Gruppe; mindestens zwei Teildarlehen
    zweite = client.post("/finanzierung/darlehensgruppen", json={
        "bezeichnung": "TEST-Doppelt", "mitglieder": [{"darlehen_id": i} for i in ids]})
    assert zweite.status_code == 409
    assert client.post("/finanzierung/darlehensgruppen", json={
        "bezeichnung": "TEST-Allein", "mitglieder": [{"darlehen_id": ids[0]}]}).status_code == 422
    # Mittelverwendung ändern gilt für künftige Aufteilungen
    g = client.patch(f"/finanzierung/darlehensgruppen/{g['id']}", json={
        "mitglieder": [{"darlehen_id": ids[0], "mittelverwendung": 25000}, {"darlehen_id": ids[1], "mittelverwendung": 75000}]}).json()
    assert [t["quote_prozent"] for t in g["teildarlehen"]] == [25, 75]


def test_hinweis_bei_abweichenden_konditionen(client, objekte):
    ids = [client.post("/finanzierung/darlehen", json={**BASIS, "immobilie_id": o, "ursprungsbetrag": 50000, "zinssatz": z}).json()["id"]
           for o, z in ((objekte[0], 3.0), (objekte[1], 3.5))]
    g = client.post("/finanzierung/darlehensgruppen", json={
        "bezeichnung": "TEST-Gruppe", "mitglieder": [{"darlehen_id": i} for i in ids]}).json()
    assert any("Zinssatz" in h for h in g["hinweise"])


def test_vorschlag_ohne_zinssatz_und_hinweis_bei_einzelaenderung(client, objekte, gruppe):
    for o in objekte:
        client.post("/finanzierung/darlehen", json={"immobilie_id": o, "kreditgeber": "TEST-Andere", "ursprungsbetrag": 1000,
                                                    "laufzeit_beginn": "2026-01-01"})
    assert client.get("/finanzierung/darlehensgruppen/vorschlaege").json() == []
    a = gruppe["teildarlehen"][0]["darlehen_id"]
    client.post(f"/finanzierung/darlehen/{a}/sondertilgungen", json={"darlehen_id": a, "datum": "2026-05-01", "betrag": 1000})
    g = client.get(f"/finanzierung/darlehensgruppen/{gruppe['id']}").json()
    assert any(h.startswith("Sondertilgungen") for h in g["hinweise"])


def test_aufloesen_laesst_teildarlehen_stehen_und_protokolliert(client, gruppe):
    ids = [t["darlehen_id"] for t in gruppe["teildarlehen"]]
    # Teildarlehen einer Gruppe lassen sich nicht einzeln löschen
    assert client.delete(f"/finanzierung/darlehen/{ids[0]}").status_code == 409
    assert client.delete(f"/finanzierung/darlehensgruppen/{gruppe['id']}").status_code == 204
    assert all(client.get(f"/finanzierung/darlehen/{i}").status_code == 200 for i in ids)
    audit = client.get("/audit/ereignisse", params={"quelle": "darlehensgruppen", "quelle_id": gruppe["id"]}).json()
    assert {e["aktion"] for e in audit} == {"angelegt", "geloescht"}
    assert client.delete(f"/finanzierung/darlehen/{ids[0]}").status_code == 204


# --- Raten ---------------------------------------------------------------------

def test_rate_von_hand_nach_plan_oder_quote(client, gruppe):
    a, b = (t["darlehen_id"] for t in gruppe["teildarlehen"])
    r = client.post(f"/finanzierung/darlehensgruppen/{gruppe['id']}/raten", json={"datum": "2026-02-01", "betrag": 500}).json()
    assert r["grundlage"] == "plan"
    assert {t["darlehen_id"]: t["betrag"] for t in r["teile"]} == {a: 150, b: 350}
    r = client.post(f"/finanzierung/darlehensgruppen/{gruppe['id']}/raten", json={"datum": "2026-03-01", "betrag": 333.33}).json()
    assert r["grundlage"] == "quote" and r["hinweise"]
    assert {t["darlehen_id"]: t["betrag"] for t in r["teile"]} == {a: 100.0, b: 233.33}
    assert sorted(z["betrag"] for z in _ist(client, a)) == [100, 150]
    assert "TEST-Renovierung" in _ist(client, b)[0]["notiz"]


def test_bankrate_wird_aufgeteilt_und_gemeinsam_storniert(client, gruppe):
    a, b = (t["darlehen_id"] for t in gruppe["teildarlehen"])
    umsaetze = _bank(client)
    # Betragstreffer auf die Summe der Raten
    v = client.get(f"/bankumsaetze/{umsaetze['G-1']}/vorschlaege").json()
    assert any(x.get("darlehensgruppe_id") == gruppe["id"] for x in v)
    assert not any(x.get("darlehen_id") in (a, b) for x in v)  # Teildarlehen nur über die Gruppe
    falsch = client.post(f"/bankumsaetze/{umsaetze['G-1']}/zuordnungen", json={"anteile": [
        {"ziel": "darlehensrate", "darlehen_id": a, "darlehensgruppe_id": gruppe["id"]}]})
    assert falsch.status_code == 422
    r = client.post(f"/bankumsaetze/{umsaetze['G-1']}/zuordnungen", json={"anteile": [
        {"ziel": "darlehensrate", "darlehensgruppe_id": gruppe["id"], "ratenmonat": "2026-02-01"}]})
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["status"] == "zugeordnet" and d["rest"] == 0
    assert {z["darlehen_id"]: z["betrag"] for z in d["zuordnungen"]} == {a: 150, b: 350}
    assert len({z["gruppenbuchung"] for z in d["zuordnungen"]}) == 1
    assert [(z["betrag"], z["quelle"], z["ratenmonat"]) for z in _ist(client, a)] == [(150, "bank", "2026-02-01")]
    # Folgemonat: „wie zuletzt“ schlägt die Gruppe als Ganzes vor
    v = client.get(f"/bankumsaetze/{umsaetze['G-2']}/vorschlaege").json()
    assert v[0]["sicher"]
    assert v[0]["anteile"] == [{**v[0]["anteile"][0], "ziel": "darlehensrate", "darlehensgruppe_id": gruppe["id"]}]
    # Storno eines Teils storniert alle Teile und entfernt die Ist-Raten
    s = client.post(f"/bankzuordnungen/{d['zuordnungen'][0]['id']}/stornieren", json={"grund": "TEST-Korrektur"})
    assert s.status_code == 200, s.text
    assert s.json()["status"] != "zugeordnet" and s.json()["rest"] == 500
    assert _ist(client, a) == [] and _ist(client, b) == []


def test_bankrate_mit_abweichendem_betrag_nach_quote(client, gruppe):
    a, b = (t["darlehen_id"] for t in gruppe["teildarlehen"])
    umsaetze = _bank(client)
    d = client.post(f"/bankumsaetze/{umsaetze['G-3']}/zuordnungen", json={"anteile": [
        {"ziel": "darlehensrate", "darlehensgruppe_id": gruppe["id"]}]}).json()
    assert {z["darlehen_id"]: z["betrag"] for z in d["zuordnungen"]} == {a: 144, b: 336}


# --- Sondertilgung und Ablösung ------------------------------------------------

def test_sondertilgung_nach_quote(client, gruppe):
    a, b = (t["darlehen_id"] for t in gruppe["teildarlehen"])
    r = client.post(f"/finanzierung/darlehensgruppen/{gruppe['id']}/sondertilgungen",
                    json={"datum": "2026-05-15", "betrag": 10000, "quelle": "TEST-Eigenkapital"})
    assert r.status_code == 201, r.text
    assert [s["betrag"] for s in client.get(f"/finanzierung/darlehen/{a}/sondertilgungen").json()] == [3000]
    assert [s["betrag"] for s in client.get(f"/finanzierung/darlehen/{b}/sondertilgungen").json()] == [7000]
    zu_viel = client.post(f"/finanzierung/darlehensgruppen/{gruppe['id']}/sondertilgungen", json={"datum": "2026-05-20", "betrag": 200000})
    assert zu_viel.status_code == 422


def test_abloesung_tilgt_jedes_teildarlehen_vollstaendig(client, gruppe):
    a, b = (t["darlehen_id"] for t in gruppe["teildarlehen"])
    url = f"/finanzierung/darlehensgruppen/{gruppe['id']}/abloesung"
    v = client.post(f"{url}/vorschau", json={"datum": "2026-06-15", "bankbetrag": 100000}).json()
    summe = sum(t["restschuld"] for t in v["teildarlehen"])
    assert v["restschuld_summe"] == pytest.approx(summe) and 95000 < summe < 100000
    assert v["differenz"] == pytest.approx(100000 - summe) and any("Vorfälligkeit" in h for h in v["hinweise"])
    assert client.post(f"{url}/vorschau", json={"datum": "2999-01-01"}).status_code == 422
    assert client.post(url, json={"datum": "2026-06-15", "bankbetrag": 1000}).status_code == 422
    r = client.post(url, json={"datum": "2026-06-15"})
    assert r.status_code == 201 and r.json()["gebucht"]
    for t in v["teildarlehen"]:
        st = client.get(f"/finanzierung/darlehen/{t['darlehen_id']}/sondertilgungen").json()
        assert [s["betrag"] for s in st] == [t["restschuld"]] and st[0]["quelle"] == "Ablösung"
    plan = client.get(f"/finanzierung/darlehensgruppen/{gruppe['id']}").json()
    assert plan["restschuld_aktuell"] == 0


# --- Gegenprüfung: Grenzfälle ----------------------------------------------------

def test_ablosung_ist_endzustand_und_sperrt_weitere_raten(client, gruppe):
    url = f"/finanzierung/darlehensgruppen/{gruppe['id']}"
    assert client.post(f"{url}/abloesung", json={"datum": "2026-06-15"}).status_code == 201
    assert client.post(f"{url}/abloesung", json={"datum": "2026-06-15"}).status_code == 409
    assert client.post(f"{url}/raten", json={"datum": "2026-07-01", "betrag": 200}).status_code == 409
    assert client.post(f"{url}/sondertilgungen", json={"datum": "2026-07-01", "betrag": 100}).status_code == 409


def test_ablosung_nur_mit_berechnetem_plan(client, objekte):
    ids = [client.post("/finanzierung/darlehen", json={"immobilie_id": o, "kreditgeber": "TEST-Bank", "ursprungsbetrag": 1000,
                                                       "restschuld": 900}).json()["id"] for o in objekte]
    g = client.post("/finanzierung/darlehensgruppen", json={
        "bezeichnung": "TEST-Ohne-Plan", "mitglieder": [{"darlehen_id": i} for i in ids]}).json()
    url = f"/finanzierung/darlehensgruppen/{g['id']}"
    assert client.post(f"{url}/abloesung", json={"datum": "2026-06-15"}).status_code == 422
    assert client.post(f"{url}/sondertilgungen", json={"datum": "2026-06-15", "betrag": 100}).status_code == 422
    assert all(client.get(f"/finanzierung/darlehen/{i}/sondertilgungen").json() == [] for i in ids)


def test_ratenaussetzung_eines_teildarlehens(client, gruppe):
    a, b = (t["darlehen_id"] for t in gruppe["teildarlehen"])
    r = client.post(f"/finanzierung/darlehen/{a}/ratenaenderungen", json={
        "darlehen_id": a, "art": "ratenaussetzung", "ab": "2026-05-01", "bis": "2026-05-31"})
    assert r.status_code == 201, r.text
    url = f"/finanzierung/darlehensgruppen/{gruppe['id']}/raten/vorschau"
    genau = client.get(url, params={"datum": "2026-05-02", "betrag": 350}).json()
    assert genau["grundlage"] == "plan" and {t["darlehen_id"]: t["betrag"] for t in genau["teile"]} == {b: 350}
    abweichend = client.get(url, params={"datum": "2026-05-02", "betrag": 300}).json()
    assert abweichend["grundlage"] == "quote" and {t["darlehen_id"]: t["betrag"] for t in abweichend["teile"]} == {b: 300}


def test_wie_zuletzt_mit_anderem_betrag_schlaegt_nur_die_gruppe_vor(client, gruppe):
    a, b = (t["darlehen_id"] for t in gruppe["teildarlehen"])
    umsaetze = _bank(client)
    client.post(f"/bankumsaetze/{umsaetze['G-1']}/zuordnungen", json={"anteile": [
        {"ziel": "darlehensrate", "darlehensgruppe_id": gruppe["id"]}]})
    v = client.get(f"/bankumsaetze/{umsaetze['G-3']}/vorschlaege").json()
    gruppenvorschlaege = [x for x in v if x.get("darlehensgruppe_id") == gruppe["id"]]
    assert len(gruppenvorschlaege) == 1 and not gruppenvorschlaege[0]["sicher"]
    assert not any(x.get("darlehen_id") in (a, b) for x in v)
    # nach dem Auflösen kein Gruppenvorschlag mehr aus der alten Buchung
    assert client.delete(f"/finanzierung/darlehensgruppen/{gruppe['id']}").status_code == 204
    v = client.get(f"/bankumsaetze/{umsaetze['G-2']}/vorschlaege").json()
    assert not any(x.get("darlehensgruppe_id") for x in v)


def test_sammelhash_veraltet_bei_geaenderter_mittelverwendung(client, gruppe, db_session):
    from app.models_extensions import BankUmsatz
    from app.services import bankvorschlag

    a, b = (t["darlehen_id"] for t in gruppe["teildarlehen"])
    umsaetze = _bank(client)
    u = db_session.get(BankUmsatz, umsaetze["G-3"])
    v = {"anteile": [{"ziel": "darlehensrate", "betrag": 480.0, "darlehensgruppe_id": gruppe["id"]}]}
    vorher = bankvorschlag.vorschlag_hash(u, v, db_session)
    client.patch(f"/finanzierung/darlehensgruppen/{gruppe['id']}", json={
        "mitglieder": [{"darlehen_id": a, "mittelverwendung": 50000}, {"darlehen_id": b, "mittelverwendung": 50000}]})
    db_session.expire_all()
    assert bankvorschlag.vorschlag_hash(u, v, db_session) != vorher


def test_manuelle_gruppenrate_nur_gemeinsam_loeschen(client, gruppe):
    a, b = (t["darlehen_id"] for t in gruppe["teildarlehen"])
    r = client.post(f"/finanzierung/darlehensgruppen/{gruppe['id']}/raten", json={"datum": "2026-02-01", "betrag": 500}).json()
    assert len({z["gruppenbuchung"] for z in _ist(client, a) + _ist(client, b)}) == 1
    assert client.delete(f"/finanzierung/ist-zahlungen/{r['teile'][0]['id']}").status_code == 204
    assert _ist(client, a) == [] and _ist(client, b) == []


def test_neuanlage_lehnt_zu_kleine_anteile_ab_ohne_reste(client, objekte):
    anzahl = len(client.get("/finanzierung/darlehen").json())
    r = client.post("/finanzierung/darlehensgruppen/neu", json={
        **BASIS, "bezeichnung": "TEST-Klein", "ursprungsbetrag": 100000, "rate": 0.01,
        "verwendungen": [{"immobilie_id": objekte[0], "mittelverwendung": 1}, {"immobilie_id": objekte[1], "mittelverwendung": 1}]})
    assert r.status_code == 422 and "Rate" in r.json()["detail"]
    assert len(client.get("/finanzierung/darlehen").json()) == anzahl
    leer = client.post("/finanzierung/darlehensgruppen/neu", json={
        **BASIS, "kreditgeber": "  ", "bezeichnung": "TEST-Leer", "ursprungsbetrag": 1000,
        "verwendungen": [{"immobilie_id": objekte[0], "mittelverwendung": 1}, {"immobilie_id": objekte[1], "mittelverwendung": 1}]})
    assert leer.status_code == 422


def test_ein_teildarlehen_je_objekt(client, objekte):
    ids = [client.post("/finanzierung/darlehen", json={**BASIS, "immobilie_id": objekte[0], "ursprungsbetrag": 1000}).json()["id"]
           for _ in range(2)]
    r = client.post("/finanzierung/darlehensgruppen", json={
        "bezeichnung": "TEST-Gleiches-Objekt", "mitglieder": [{"darlehen_id": i} for i in ids]})
    assert r.status_code == 422
