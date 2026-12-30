"""Tilgungsersatz am Darlehen: Zahlungen, Vertragswert, Bankabgleich, Zahlungsfluss und Szenarien (TEST-Daten)."""
import json
from datetime import date
from decimal import Decimal

import pytest

from app import zeitbasis
from app.models import Darlehen, Einheit, Immobilie
from app.models_extensions import AuditEreignis, Sondertilgung
from app.models_tilgungsersatz import Tilgungsersatz, TilgungsersatzZahlung
from app.services import cashflow, tilgungsersatz
from tests.test_szenarien import darlehen, einheit, haus, rechnen  # noqa: F401

D = Decimal
HEUTE = date(2026, 12, 29)
VERTRAG = {"anbieter": "TEST-Versicherung", "vertragsnummer": "TEST-4711", "beitrag": 250, "beitrag_ab": "2026-01-01"}


@pytest.fixture(autouse=True)
def _heute(monkeypatch):
    monkeypatch.setattr(zeitbasis, "heute", lambda: HEUTE)


@pytest.fixture()
def endfaellig(client):
    """Endfälliges Darlehen über 100.000 € zu 3 %: 250 € Zinsen im Monat."""
    o = client.post("/immobilien/", json={"name": "TEST-Haus", "adresse": "TEST-Weg 1"}).json()["id"]
    r = client.post("/finanzierung/darlehen", json={
        "immobilie_id": o, "kreditgeber": "TEST-Bank", "ursprungsbetrag": 100000, "zinssatz": 3.0, "art": "endfaellig",
        "laufzeit_beginn": "2025-12-31", "end_zinsbindung": "2035-12-31", "laufzeitende": "2035-12-31"})
    assert r.status_code in (200, 201), r.text
    return {"objekt": o, "id": r.json()["id"]}


def _anlegen(client, darlehen_id, **felder):
    r = client.post(f"/finanzierung/darlehen/{darlehen_id}/tilgungsersatz", json={**VERTRAG, **felder})
    assert r.status_code == 201, r.text
    return r.json()


def _lesen(client, vertrag_id):
    return next(t for t in client.get("/finanzierung/tilgungsersatz").json() if t["id"] == vertrag_id)


def _zahlen(client, vertrag_id, datum, betrag, art="beitrag"):
    return client.post(f"/finanzierung/tilgungsersatz/{vertrag_id}/zahlungen", json={"datum": datum, "betrag": betrag, "art": art})


def test_vertrag_zahlungen_und_werte(client, endfaellig, db_session):
    a = _anlegen(client, endfaellig["id"], eingezahlt_vorher=5000)
    b = _anlegen(client, endfaellig["id"], anbieter="TEST-Zweitvertrag", art="lebensversicherung")
    assert (a["eingezahlt"], a["wert"], a["kreditgeber"]) == (5000, None, "TEST-Bank")
    assert _zahlen(client, a["id"], "2026-02-01", 250).status_code == 201
    assert _zahlen(client, a["id"], "2026-03-01", 250).status_code == 201
    assert _zahlen(client, a["id"], "2026-03-05", 250, "erstattung").json()["eingezahlt"] == 5250
    werte = f"/finanzierung/tilgungsersatz/{a['id']}/werte"
    assert client.post(werte, json={"datum": "2025-12-31", "wert": 4800}).status_code == 201
    assert client.post(werte, json={"datum": "2026-06-30", "wert": 5300}).status_code == 201
    r = client.post(werte, json={"datum": "2026-06-30", "wert": 5400}).json()  # gleicher Tag: ersetzt
    assert (r["wert"], r["wert_am"], [w["wert"] for w in r["werte"]]) == (5400, "2026-06-30", [5400, 4800])
    assert client.post(werte, json={"datum": "2027-01-01", "wert": 1}).status_code == 422
    assert _zahlen(client, a["id"], "2027-01-01", 250).status_code == 422
    # Restschuld des Darlehens bleibt unverändert, der Vertrag steht daneben
    assert client.get("/finanzierung/darlehen", params={"immobilie_id": endfaellig["objekt"]}).json()[0]["restschuld_aktuell"] == 100000
    assert [t["id"] for t in client.get("/finanzierung/tilgungsersatz", params={"darlehen_id": endfaellig["id"]}).json()] == [a["id"], b["id"]]
    # Nach der Auszahlung ist der Vertragswert null
    r = _zahlen(client, a["id"], "2026-12-01", 5600, "auszahlung").json()
    assert (r["ausgezahlt"], r["wert"], r["wert_am"], r["eingezahlt"]) == (5600, 0, "2026-12-01", 5250)

    zahlung = r["zahlungen"][0]["id"]
    assert client.delete(f"/finanzierung/tilgungsersatz/zahlungen/{zahlung}").status_code == 204
    assert _lesen(client, a["id"])["wert"] == 5400
    assert client.delete(f"/finanzierung/tilgungsersatz/werte/{r['werte'][0]['id']}").status_code == 204
    assert _lesen(client, a["id"])["wert"] == 4800
    # Das Darlehen lässt sich erst löschen, wenn die Verträge gelöscht sind
    assert client.delete(f"/finanzierung/darlehen/{endfaellig['id']}").status_code == 409
    for vertrag in (a, b):
        assert client.delete(f"/finanzierung/tilgungsersatz/{vertrag['id']}").status_code == 204
    assert db_session.query(TilgungsersatzZahlung).count() == 0
    assert db_session.query(AuditEreignis).filter_by(quelle="tilgungsersatz_zahlungen", aktion="geloescht").count() == 4
    assert client.delete(f"/finanzierung/darlehen/{endfaellig['id']}").status_code == 204


def test_pruefungen(client, endfaellig):
    url = f"/finanzierung/darlehen/{endfaellig['id']}/tilgungsersatz"
    for falsch in ({"beitrag": 0}, {"anbieter": " "}, {"beitrag_bis": "2025-12-31"}, {"auszahlung_am": "2025-12-31"}, {"turnus": "woechentlich"}):
        assert client.post(url, json={**VERTRAG, **falsch}).status_code == 422, falsch
    assert client.post("/finanzierung/darlehen/999/tilgungsersatz", json=VERTRAG).status_code == 404
    t = _anlegen(client, endfaellig["id"])
    r = client.put(f"/finanzierung/tilgungsersatz/{t['id']}", json={**VERTRAG, "beitrag": 300, "turnus": "jaehrlich"})
    assert (r.json()["beitrag"], r.json()["turnus"]) == (300, "jaehrlich")
    assert client.put("/finanzierung/tilgungsersatz/999", json=VERTRAG).status_code == 404


def test_beitraege_nachtragen_ohne_doppelte(client, endfaellig):
    t = _anlegen(client, endfaellig["id"])
    _zahlen(client, t["id"], "2026-02-03", 250)  # deckt den Termin am 1.2.
    url = f"/finanzierung/tilgungsersatz/{t['id']}/beitraege-nachtragen"
    assert client.post(url, json={"ab": "2026-01-01"}).json() == {"angelegt": 11, "summe": 2750}
    assert client.post(url, json={"ab": "2025-01-01"}).json() == {"angelegt": 0, "summe": 0}
    assert _lesen(client, t["id"])["eingezahlt"] == 3000


def test_beitragstermine_nach_turnus():
    def tage(von, bis, **felder):
        t = Tilgungsersatz(**{"turnus": "monatlich", "beitrag_ab": date(2026, 1, 31), **felder})
        return tilgungsersatz.beitragstermine(t, von, bis)

    assert tage(date(2026, 1, 1), date(2026, 4, 30)) == [date(2026, 1, 31), date(2026, 2, 28), date(2026, 3, 31), date(2026, 4, 30)]
    assert tage(date(2026, 6, 1), date(2027, 12, 31), turnus="halbjaehrlich") == [date(2026, 7, 31), date(2027, 1, 31), date(2027, 7, 31)]
    # Letzter Beitrag und Auszahlung beenden die Beiträge
    assert tage(date(2026, 1, 1), date(2027, 1, 1), beitrag_bis=date(2026, 2, 28)) == [date(2026, 1, 31), date(2026, 2, 28)]
    assert tage(date(2026, 1, 1), date(2027, 1, 1), auszahlung_am=date(2026, 2, 28)) == [date(2026, 1, 31)]


# --- Zahlungsfluss ----------------------------------------------------------

def test_beitraege_mindern_den_cashflow_aber_nicht_die_steuer(client, endfaellig):
    o = endfaellig["objekt"]
    t = _anlegen(client, endfaellig["id"])

    def stand():
        ue = client.get("/bewirtschaftung/uebersicht", params={"jahr": 2026}).json()["summe"]
        steuer = client.get("/steuer/aufstellung", params={"immobilie_id": o, "jahr": 2026}).json()
        return ue, steuer

    vorher, steuer_vorher = stand()
    _zahlen(client, t["id"], "2026-02-01", 250)
    _zahlen(client, t["id"], "2026-03-01", 250)
    _zahlen(client, t["id"], "2026-03-05", 250, "erstattung")
    _zahlen(client, t["id"], "2025-12-31", 250)  # anderes Jahr
    nachher, steuer_nachher = stand()
    assert nachher["tilgungsersatz"] == {"beitraege": 250, "auszahlungen": 0}
    assert nachher["cashflow"]["nach_kapitaldienst"] == vorher["cashflow"]["nach_kapitaldienst"] - 250
    assert (nachher["ausgaben"], nachher["kapitaldienst"]) == (vorher["ausgaben"], vorher["kapitaldienst"])
    assert steuer_nachher == steuer_vorher

    # Ablösung: Auszahlung und Sondertilgung in gleicher Höhe heben sich auf
    _zahlen(client, t["id"], "2026-12-01", 100000, "auszahlung")
    r = client.post(f"/finanzierung/darlehen/{endfaellig['id']}/sondertilgungen",
                    json={"darlehen_id": endfaellig["id"], "datum": "2026-12-01", "betrag": 100000})
    assert r.status_code == 201, r.text
    ue, _ = stand()
    assert ue["kapitaldienst"]["tilgung"] == 100000 and ue["tilgungsersatz"]["auszahlungen"] == 100000
    assert ue["cashflow"]["nach_kapitaldienst"] == pytest.approx(nachher["cashflow"]["nach_kapitaldienst"], abs=250)  # nur Zinsen im Dezember


def test_kennzahlen_mit_beitraegen(client, endfaellig):
    t = _anlegen(client, endfaellig["id"])

    def werte():
        return client.get("/kennzahlen", params={"jahr": 2026}).json()["objekte"][0]

    vorher = werte()
    _zahlen(client, t["id"], "2026-02-01", 250)
    k = werte()
    assert (k["tilgungsersatz"], k["cashflow"]) == (250, vorher["cashflow"] - 250)
    assert (k["kapitaldienst"], k["dscr"]) == (vorher["kapitaldienst"], vorher["dscr"])
    assert any("DSCR rechnet nur mit Zins und Tilgung" in h for h in k["hinweise"])


def test_cashflow_je_monat_und_anteil_am_objekt(db_session):
    a, b = Immobilie(name="TEST-A", adresse="TEST-Weg 1"), Immobilie(name="TEST-B", adresse="TEST-Weg 2")
    db_session.add_all([a, b])
    db_session.flush()
    e1, e2 = (Einheit(immobilie_id=o.id, typ="Wohnung", bezeichnung=f"TEST-{n}", flaeche=50, kaufpreisanteil=p)
              for n, (o, p) in enumerate([(a, 60000), (b, 40000)]))
    db_session.add_all([e1, e2])
    db_session.flush()
    d = Darlehen(immobilie_id=a.id, kreditgeber="TEST-Bank", ursprungsbetrag=100000, zinssatz=3, art="endfaellig",
                 laufzeit_beginn=date(2025, 12, 31), end_zinsbindung=date(2035, 12, 31), laufzeitende=date(2035, 12, 31), einheiten=[e1, e2])
    t = Tilgungsersatz(art="rentenversicherung", anbieter="TEST-Versicherung", beitrag=D(250), turnus="monatlich", beitrag_ab=date(2026, 1, 1))
    t.zahlungen = [TilgungsersatzZahlung(datum=date(2026, 11, 2), art="beitrag", betrag=D(250))]
    d.tilgungsersatz = [t]
    db_session.add(d)
    db_session.flush()

    def monat(objekt=None, **kw):
        e = cashflow.berechnen(db_session, date(2026, 10, 1), ebene="objekt" if objekt else "portfolio", immobilie_id=objekt,
                               planersatz=True, heute=HEUTE, **kw)
        return {p["periode"]: p for p in e["punkte"]}

    gesamt = monat(prognose_jahre=1)
    assert (gesamt["2026-11"]["tilgungsersatz"], gesamt["2026-11"]["netto"]) == (250, -500)
    assert (gesamt["2026-10"]["tilgungsersatz"], gesamt["2026-10"]["netto"]) == (0, -250)  # nur gezahlte Beiträge
    assert gesamt["2027"]["tilgungsersatz"] == 3000
    assert [monat(o.id)["2026-11"]["tilgungsersatz"] for o in (a, b)] == [150, 100]


# --- Bankabgleich -----------------------------------------------------------

CSV = """Buchungstag;Betrag;Name;Verwendungszweck;Transaktions-ID
02.01.2026;-250,00;TEST-Versicherung AG;Vertrag TEST-4711;V-1
02.02.2026;-250,00;TEST-Versicherung AG;Vertrag TEST-4711;V-2
04.02.2026;250,00;TEST-Versicherung AG;Rueckgabe;V-3
01.12.2026;9000,00;TEST-Versicherung AG;Auszahlung;V-4
"""


@pytest.fixture()
def umsaetze(client):
    k = client.post("/bankkonten", json={"name": "TEST-Konto"}).json()["id"]
    files = {"datei": ("a.csv", CSV.encode(), "text/csv")}
    profil = client.post("/bankimporte/vorschau", data={"bankkonto_id": str(k)}, files=files).json()["profil"]
    assert client.post("/bankimporte", data={"bankkonto_id": str(k), "profil": json.dumps(profil)}, files=files).status_code == 201
    return {u["bank_id"]: u["id"] for u in client.get("/bankumsaetze", params={"bankkonto_id": k}).json()}


def test_bankabgleich(client, endfaellig, umsaetze, db_session):
    t = _anlegen(client, endfaellig["id"])["id"]

    def zuordnen(bank_id, **felder):
        return client.post(f"/bankumsaetze/{umsaetze[bank_id]}/zuordnungen", json={"anteile": [{"ziel": "tilgungsersatz", **felder}]})

    def vorschlag(bank_id):
        return next((v for v in client.get(f"/bankumsaetze/{umsaetze[bank_id]}/vorschlaege").json() if v["ziel"] == "tilgungsersatz"), None)

    # Schon der erste Beitrag wird über Anbieter, Vertragsnummer und Betrag erkannt
    v = vorschlag("V-1")
    assert (v["tilgungsersatz_id"], v["tilgungsersatz_art"], v["sicher"], len(v["gruende"])) == (t, "beitrag", True, 3)
    r = client.post(f"/bankumsaetze/{umsaetze['V-1']}/zuordnungen", json={"anteile": v["anteile"]})
    assert r.status_code == 201, r.text
    z = r.json()["zuordnungen"][0]
    assert (z["tilgungsersatz_id"], z["tilgungsersatz_art"], r.json()["status"]) == (t, "beitrag", "zugeordnet")
    assert vorschlag("V-2")["sicher"] and zuordnen("V-2", tilgungsersatz_id=t).status_code == 201
    assert vorschlag("V-3") is None  # Eingänge schlägt Vermetris nicht als Beitrag vor

    assert zuordnen("V-3", tilgungsersatz_id=t, tilgungsersatz_art="beitrag").status_code == 422
    assert zuordnen("V-3").status_code == 422
    assert client.post(f"/bankumsaetze/{umsaetze['V-3']}/zuordnungen", json={"anteile": [{"ziel": "privat", "tilgungsersatz_id": t}]}).status_code == 422
    assert zuordnen("V-3", tilgungsersatz_id=t, tilgungsersatz_art="erstattung").status_code == 201
    assert zuordnen("V-4", tilgungsersatz_id=t).status_code == 201  # Eingang ohne Angabe = Auszahlung
    stand = _lesen(client, t)
    assert (stand["eingezahlt"], stand["ausgezahlt"]) == (250, 9000)
    assert [x["bankumsatz_id"] for x in stand["zahlungen"]] == [umsaetze[i] for i in ("V-4", "V-3", "V-2", "V-1")]

    # Nur das Storno entfernt die Zahlung, mit Protokoll
    erste = stand["zahlungen"][-1]["id"]
    assert client.delete(f"/finanzierung/tilgungsersatz/zahlungen/{erste}").status_code == 409
    assert client.delete(f"/finanzierung/tilgungsersatz/{t}").status_code == 409
    storno = client.post(f"/bankzuordnungen/{z['id']}/stornieren", json={"grund": "TEST falscher Vertrag"})
    assert storno.status_code == 200 and storno.json()["rest"] == 250
    assert _lesen(client, t)["eingezahlt"] == 0
    assert db_session.query(AuditEreignis).filter_by(quelle="tilgungsersatz_zahlungen", quelle_id=erste, aktion="storniert").count() == 1


# --- Szenarien --------------------------------------------------------------

def _mit_vertrag(db, o, *, auszahlung=100_000, am=date(2035, 12, 1), **kw):
    d = darlehen(db, o, **{"ursprungsbetrag": 100_000, "zinssatz": 3.0, "art": "endfaellig", "rate": None, "laufzeit_beginn": date(2025, 12, 31),
                           "end_zinsbindung": date(2035, 12, 31), "laufzeitende": date(2035, 12, 31), **kw})
    d.tilgungsersatz = [Tilgungsersatz(art="rentenversicherung", anbieter="TEST-Versicherung", beitrag=D(250), turnus="monatlich",
                                       beitrag_ab=date(2026, 1, 1), auszahlung_am=am, erwartete_auszahlung=auszahlung)]
    db.flush()
    return d


def test_szenario_beitraege_und_abloesung(db_session, haus):  # noqa: F811
    d = _mit_vertrag(db_session, haus)
    e, jahre, ereignisse = rechnen(db_session)
    assert (jahre[2027]["zins"], jahre[2027]["tilgungsersatz"], jahre[2027]["ueberschuss"]) == (3000, 3000, -6000)
    assert (jahre[2035]["tilgungsersatz"], jahre[2035]["tilgung"], jahre[2035]["restschuld"]) == (11 * 250, 0, 0)
    assert (jahre[2034]["restschuld"], jahre[2036]["ueberschuss"], jahre[2036]["restschuld"]) == (100_000, 0, 0)
    texte = [x["text"] for x in ereignisse]
    assert any("mindert die Restschuld um 100.000 €, das Darlehen ist abgelöst" in x for x in texte)
    assert any("von 250 € im Monat entfällt" in x for x in texte)
    assert not any("Zinsbindung endet" in x or "Laufzeit endet" in x for x in texte)
    # Geplante Sondertilgung über denselben Betrag: gleiche Zahlen, kein eigener Abfluss
    db_session.add(Sondertilgung(darlehen_id=d.id, datum=date(2035, 12, 31), betrag=100_000))
    db_session.flush()
    db_session.refresh(d)
    _, mit_sonder, _ = rechnen(db_session)
    assert {j: z["ueberschuss"] for j, z in mit_sonder.items()} == {j: z["ueberschuss"] for j, z in jahre.items()}
    assert mit_sonder[2035]["restschuld"] == 0


def test_szenario_teilweise_abloesung(db_session, haus):  # noqa: F811
    _mit_vertrag(db_session, haus, auszahlung=60_000)
    _, jahre, ereignisse = rechnen(db_session)
    assert (jahre[2035]["restschuld"], jahre[2035]["tilgung"]) == (40_000, 0)
    assert any("Zinsbindung endet, Restschuld 40.000 €" in x["text"] for x in ereignisse)
    assert jahre[2036]["tilgung"] > 0  # Anschlussfinanzierung des Rests


def test_szenario_auszahlung_waehrend_der_anschlussfinanzierung(db_session, haus):  # noqa: F811
    _mit_vertrag(db_session, haus, am=date(2038, 6, 1), end_zinsbindung=date(2030, 12, 31), laufzeitende=None)
    e, jahre, _ = rechnen(db_session)
    assert jahre[2037]["restschuld"] > 0 and jahre[2038]["restschuld"] == 0
    assert jahre[2038]["tilgung"] < 2500  # nur die Raten bis Juni, nicht die Ablösung
    assert jahre[2039]["ueberschuss"] == 0
    # Die drei Szenarien verbrauchen die Auszahlung unabhängig voneinander
    assert all(z["restschuld"] == 0 for s in e["szenarien"] for z in s["jahre"] if z["jahr"] == 2038)


def test_szenario_ohne_angaben_zur_auszahlung(db_session, haus):  # noqa: F811
    _mit_vertrag(db_session, haus, auszahlung=None, am=None)
    e, jahre, _ = rechnen(db_session)
    assert jahre[2036]["tilgungsersatz"] == 3000 and jahre[2036]["restschuld"] > 0
    assert any("fehlt die erwartete Auszahlung" in h["text"] and h["ziel"] == "darlehen" for h in e["angenommen"])


def test_szenario_darlehen_ohne_bindungsende(db_session, haus):  # noqa: F811
    _mit_vertrag(db_session, haus, end_zinsbindung=None, laufzeitende=None)
    e, jahre, _ = rechnen(db_session)
    assert jahre[2036]["restschuld"] == 100_000
    assert any("nicht verrechnet" in h["text"] for h in e["angenommen"])


def test_szenario_unvollstaendiges_darlehen(db_session, haus):  # noqa: F811
    """Ohne Beginn rechnet das Szenario mit der heutigen Restschuld weiter; der Tilgungsersatz zählt trotzdem."""
    _mit_vertrag(db_session, haus, art="annuitaet", rate=250, laufzeit_beginn=None, restschuld=100_000)
    _, jahre, _ = rechnen(db_session)
    assert (jahre[2027]["tilgungsersatz"], jahre[2035]["restschuld"], jahre[2036]["ueberschuss"]) == (3000, 0, 0)


def test_szenario_je_einheit(db_session, haus):  # noqa: F811
    e1 = einheit(db_session, haus, kaufpreisanteil=75_000)
    e2 = einheit(db_session, haus, name="TEST-WE2", kaufpreisanteil=25_000)
    _mit_vertrag(db_session, haus)
    assert [rechnen(db_session, einheit_id=e.id)[1][2027]["tilgungsersatz"] for e in (e1, e2)] == [2250, 750]


def test_szenarien_schnittstelle(client, endfaellig):
    _anlegen(client, endfaellig["id"])
    jahr = client.post("/szenarien/berechnen", json={"jahre": 1}).json()["szenarien"][0]["jahre"][0]
    assert jahr["tilgungsersatz"] == 3000
