"""Darlehensplan, Bankplan und Zinsübernahme."""
from datetime import date
from decimal import Decimal

import pytest

from app.services.darlehensplan import tage_und_basis


def _objekt(client):
    return client.post("/immobilien/", json={"name": "Haus", "adresse": "A"}).json()["id"]


def _darlehen(client, o, **extra):
    body = {"immobilie_id": o, "kreditgeber": "Bank", "ursprungsbetrag": 100000, "zinssatz": 3.0, "laufzeit_beginn": "2024-01-01",
            "art": "annuitaet", "rate": 500}
    body.update(extra)
    r = client.post("/finanzierung/darlehen", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _plan(client, d):
    r = client.get(f"/finanzierung/darlehen/{d['id']}/plan")
    assert r.status_code == 200, r.text
    return r.json()


def test_zinstage_30_360_und_act():
    assert tage_und_basis(date(2024, 1, 31), date(2024, 2, 29), "30/360") == (30, 360)
    assert tage_und_basis(date(2024, 1, 15), date(2024, 3, 15), "30/360") == (60, 360)
    assert tage_und_basis(date(2024, 1, 1), date(2024, 2, 1), "act/365") == (31, 365)
    assert tage_und_basis(date(2024, 1, 1), date(2024, 2, 1), "act/360") == (31, 360)


def test_annuitaet_erste_raten(client):
    p = _plan(client, _darlehen(client, _objekt(client)))
    assert p["berechnet"] and p["quelle"] == "plan" and p["rate"] == 500
    z1, z2 = p["zeilen"][:2]
    assert (z1["datum"], z1["zinsen"], z1["tilgung"], z1["restschuld"]) == ("2024-02-01", 250.0, 250.0, 99750.0)
    assert (z2["zinsen"], z2["tilgung"], z2["restschuld"]) == (249.38, 250.62, 99499.38)
    letzte = p["zeilen"][-1]
    assert letzte["restschuld"] == 0 and letzte["zahlung"] <= 500 and p["getilgt_am"] == letzte["datum"]


def test_anfaengliche_tilgung_und_act365(client):
    o = _objekt(client)
    p = _plan(client, _darlehen(client, o, rate=None, anfaengliche_tilgung=2.0))
    assert p["rate"] == 416.67
    p = _plan(client, _darlehen(client, o, zinsmethode="act/365"))
    assert p["zeilen"][0]["zinsen"] == round(100000 * 0.03 * 31 / 365, 2)


def test_sondertilgung_kuerzt_laufzeit_rate_bleibt(client):
    o = _objekt(client)
    ohne = _plan(client, _darlehen(client, o))
    d = _darlehen(client, o)
    client.post(f"/finanzierung/darlehen/{d['id']}/sondertilgungen", json={"darlehen_id": d["id"], "datum": "2024-03-15", "betrag": 10000})
    mit = _plan(client, d)
    st = next(z for z in mit["zeilen"] if z["art"] == "sondertilgung")
    assert st["datum"] == "2024-03-15" and st["tilgung"] == 10000
    raten = [z for z in mit["zeilen"] if z["art"] == "rate"]
    assert all(z["zahlung"] == 500 for z in raten[:-1])
    assert mit["getilgt_am"] < ohne["getilgt_am"]
    # Zinsen im März taggenau: 14 Tage auf dem alten, 16 Tage auf dem neuen Saldo
    april = next(z for z in raten if z["datum"] == "2024-04-01")
    vor = next(z for z in raten if z["datum"] == "2024-03-01")["restschuld"]
    erwartet = vor * 0.03 * 14 / 360 + (vor - 10000) * 0.03 * 16 / 360
    assert april["zinsen"] == pytest.approx(erwartet, abs=0.01)


def test_anlaufjahre_endfaellig_und_neue_rate(client):
    o = _objekt(client)
    p = _plan(client, _darlehen(client, o, tilgungsfreie_monate=3))
    assert [z["tilgung"] for z in p["zeilen"][:4]][:3] == [0, 0, 0] and p["zeilen"][3]["tilgung"] > 0
    e = _plan(client, _darlehen(client, o, art="endfaellig", rate=None, laufzeitende="2026-01-01"))
    assert all(z["tilgung"] == 0 for z in e["zeilen"]) and e["zeilen"][-1]["restschuld"] == 100000
    assert any("Endfällig" in h for h in e["hinweise"])
    d = _darlehen(client, o)
    client.post(f"/finanzierung/darlehen/{d['id']}/zinsperioden", json={"darlehen_id": d["id"], "beginn": "2025-01-01", "ende": "2034-12-31", "zinssatz": 4.0, "rate": 600})
    zeile = next(z for z in _plan(client, d)["zeilen"] if z["datum"] == "2025-02-01")
    assert zeile["zinssatz"] == 4.0 and zeile["zahlung"] == 600


def test_restschuld_aus_plan_in_beleihung(client):
    o = _objekt(client)
    d = _darlehen(client, o, restschuld=999)
    gelesen = client.get(f"/finanzierung/darlehen/{d['id']}").json()
    assert gelesen["plan_quelle"] == "plan" and gelesen["restschuld_aktuell"] < 100000 and gelesen["restschuld_aktuell"] != 999
    k = next(x for x in client.get("/finanzierung/kpis/portfolio").json()["pro_objekt"] if x["immobilie_id"] == o)
    assert k["restschuld"] == gelesen["restschuld_aktuell"]
    ohne = _darlehen(client, o, art=None, rate=None, restschuld=5000)
    assert client.get(f"/finanzierung/darlehen/{ohne['id']}").json()["restschuld_aktuell"] == 5000


def test_bankplan_csv_und_abgleich(client):
    o = _objekt(client)
    d = _darlehen(client, o)
    csv = "Fälligkeit;Rate;Zinsen;Tilgung;Restschuld\n01.02.2024;500,00;250,00;250,00;99.750,00\n01.03.2024;500,00;249,38;250,62;99.499,38\n"
    r = client.post(f"/finanzierung/darlehen/{d['id']}/bankplan/csv", files={"datei": ("plan.csv", csv.encode("utf-8"), "text/csv")})
    assert r.status_code == 200, r.text
    assert r.json() == {"zeilen": 2, "verglichen": 2, "abweichungen": [], "unklar": []}
    falsch = csv.replace("99.499,38", "99.400,00")
    r = client.post(f"/finanzierung/darlehen/{d['id']}/bankplan/csv", files={"datei": ("plan.csv", falsch.encode("utf-8"), "text/csv")}).json()
    assert len(r["abweichungen"]) == 1 and r["abweichungen"][0]["differenz"] == 99.38
    assert any("Abweichung" in h for h in _plan(client, d)["hinweise"])
    assert len(client.get(f"/finanzierung/darlehen/{d['id']}/bankplan").json()) == 2
    assert client.delete(f"/finanzierung/darlehen/{d['id']}").status_code == 409
    # Ohne Konditionen dient der Bankplan als Plan (JSON, z. B. aus einer Bankanbindung)
    ohne = _darlehen(client, o, art=None, rate=None)
    r = client.put(f"/finanzierung/darlehen/{ohne['id']}/bankplan", json=[{"datum": "2024-02-01", "rate": 500, "zinsanteil": 250, "tilgungsanteil": 250, "restschuld": 99750}])
    assert r.status_code == 200 and _plan(client, ohne)["quelle"] == "bank"
    assert client.post(f"/finanzierung/darlehen/{d['id']}/bankplan/csv", files={"datei": ("x.csv", b"a;b\n1;2\n", "text/csv")}).status_code == 422


def test_zinsen_uebernehmen_steuer_und_bewirtschaftung(client):
    o = _objekt(client)
    d = _darlehen(client, o)
    v = client.get(f"/finanzierung/darlehen/{d['id']}/zinsen", params={"von": "2024-01-01", "bis": "2024-12-31"}).json()
    assert len(v) == 11 and not any(x["uebernommen"] for x in v) and v[0]["von"] == "2024-01-02"
    summe = round(sum(x["zinsen"] for x in v), 2)
    steuer = client.get("/steuer/aufstellung", params={"immobilie_id": o, "jahr": 2024}).json()
    assert any("noch nicht als Ausgabe übernommen" in h for h in steuer["hinweise"])
    ue = client.get("/bewirtschaftung/uebersicht", params={"jahr": 2024, "immobilie_id": o}).json()["objekte"][0]
    assert ue["kapitaldienst"]["zinsen"] == pytest.approx(summe, abs=0.01)

    r = client.post(f"/finanzierung/darlehen/{d['id']}/zinsen", json={"von": "2024-01-01", "bis": "2024-06-30"})
    assert r.status_code == 201 and r.json()["angelegt"] == 5
    r = client.post(f"/finanzierung/darlehen/{d['id']}/zinsen", json={"von": "2024-01-01", "bis": "2024-12-31", "zusammenfassen": True}).json()
    assert r["angelegt"] == 1
    assert all(x["uebernommen"] for x in client.get(f"/finanzierung/darlehen/{d['id']}/zinsen", params={"von": "2024-01-01", "bis": "2024-12-31"}).json())
    assert client.post(f"/finanzierung/darlehen/{d['id']}/zinsen", json={"von": "2024-01-01", "bis": "2024-12-31"}).json()["angelegt"] == 0

    steuer = client.get("/steuer/aufstellung", params={"immobilie_id": o, "jahr": 2024}).json()
    assert steuer["werbungskosten_summe"] == pytest.approx(summe, abs=0.01)
    assert not any("noch nicht als Ausgabe übernommen" in h for h in steuer["hinweise"])
    ue = client.get("/bewirtschaftung/uebersicht", params={"jahr": 2024, "immobilie_id": o}).json()["objekte"][0]
    assert ue["kapitaldienst"]["zinsen"] == 0 and ue["ausgaben"]["summe"] == pytest.approx(summe, abs=0.01)
    assert client.delete(f"/finanzierung/darlehen/{d['id']}").status_code == 409
    p = client.post("/immobilien/", json={"name": "Anderes", "adresse": "B"}).json()["id"]
    r = client.post("/ausgaben", json={"datum": "2024-02-01", "immobilie_id": p, "darlehen_id": d["id"], "positionen": [{"kategorie": "schuldzinsen", "betrag": 1}]})
    assert r.status_code == 422


# --- Teilauszahlungen ---

def _darlehen_teilauszahlung(client, o, **extra):
    body = {"ursprungsbetrag": 200000, "zinssatz": 4.0, "laufzeit_beginn": "2026-01-15", "rate": 800}
    body.update(extra)
    return _darlehen(client, o, **body)


def _auszahlung(client, d, datum, betrag):
    r = client.post(f"/finanzierung/darlehen/{d['id']}/auszahlungen", json={"darlehen_id": d["id"], "datum": datum, "betrag": betrag})
    assert r.status_code == 201, r.text
    return r.json()


def test_teilauszahlungen_sollwerte(client, db_session):
    """Synthetisches Beispiel aus dem Konzept; Sollwerte unabhängig hergeleitet (30/360, 30 Tage je 15.->15.)."""
    from app.models import Darlehen
    from app.services import darlehensplan as dp

    o = _objekt(client)
    d = _darlehen_teilauszahlung(client, o)
    _auszahlung(client, d, "2026-01-15", 120000)
    _auszahlung(client, d, "2026-07-15", 80000)
    obj = db_session.query(Darlehen).get(d["id"])
    plan = dp.berechnen(obj)
    erwartet = [("2026-02-15", 400.00, 400.00, 119600.00), ("2026-03-15", 398.67, 401.33, 119198.67),
                ("2026-04-15", 397.33, 402.67, 118796.00), ("2026-05-15", 395.99, 404.01, 118391.99),
                ("2026-06-15", 394.64, 405.36, 117986.63), ("2026-07-15", 393.29, 406.71, 117579.92)]
    raten = [z for z in plan.zeilen if z.art == "rate"][:6]
    assert len(raten) == len(erwartet)
    for z, (tag, zins, tilg, rest) in zip(raten, erwartet):
        assert (str(z.datum), float(z.zinsen), float(z.tilgung), float(z.restschuld)) == (tag, zins, tilg, rest)
    az = next(z for z in plan.zeilen if z.art == "auszahlung" and str(z.datum) == "2026-07-15")
    assert float(az.tilgung) == -80000 and float(az.restschuld) == 197579.92
    # Auszahlung am Ratentermin steht nach der Rate
    assert plan.zeilen.index(az) > plan.zeilen.index(next(z for z in plan.zeilen if z.art == "rate" and str(z.datum) == "2026-07-15"))
    aug = next(z for z in plan.zeilen if z.art == "rate" and str(z.datum) == "2026-08-15")
    assert (float(aug.zinsen), float(aug.tilgung), float(aug.restschuld)) == (658.60, 141.40, 197438.52)
    # Die Plantabelle erhält die Auszahlungen in derselben Reihenfolge wie die Berechnung.
    p = _plan(client, d)
    assert [(z["datum"], z["zahlung"], z["restschuld"]) for z in p["zeilen"] if z["art"] == "auszahlung"] == [
        ("2026-01-15", -120000, 120000), ("2026-07-15", -80000, 197579.92),
    ]
    assert [z["art"] for z in p["zeilen"] if z["datum"] == "2026-07-15"] == ["rate", "auszahlung"]
    assert next(z for z in p["zeilen"] if z["datum"] == "2026-08-15")["restschuld"] == 197438.52


def test_auszahlung_crud_validierung_und_bestandsmodus(client):
    o = _objekt(client)
    d = _darlehen_teilauszahlung(client, o, laufzeitende="2030-01-15")
    a1 = _auszahlung(client, d, "2026-01-15", 120000)
    a2 = _auszahlung(client, d, "2026-07-15", 80000)
    assert len(client.get(f"/finanzierung/darlehen/{d['id']}/auszahlungen").json()) == 2
    post = lambda datum, betrag: client.post(f"/finanzierung/darlehen/{d['id']}/auszahlungen",
                                            json={"darlehen_id": d["id"], "datum": datum, "betrag": betrag})
    assert post("2026-08-15", 1).status_code == 422          # Übersumme (T2a)
    assert post("2026-08-15", 0).status_code == 422           # Betrag <= 0
    assert post("2026-01-14", 1000).status_code == 422        # Valuta vor laufzeit_beginn
    assert post("2030-01-16", 1000).status_code == 422        # Valuta nach laufzeitende
    r = client.post(f"/finanzierung/darlehen/{d['id']}/auszahlungen", json={"darlehen_id": d["id"] + 999, "datum": "2026-08-15", "betrag": 1})
    assert r.status_code == 400                               # darlehen_id mismatch
    assert client.patch(f"/finanzierung/auszahlungen/{a2['id']}", json={"datum": "2026-06-15"}).status_code == 200
    assert client.patch(f"/finanzierung/auszahlungen/{a2['id']}", json={"datum": "2025-12-31"}).status_code == 422
    assert client.patch(f"/finanzierung/darlehen/{d['id']}", json={"laufzeit_beginn": "2026-02-01"}).status_code == 422
    assert client.patch(f"/finanzierung/darlehen/{d['id']}", json={"erste_rate_am": "2026-01-10"}).status_code == 422      # erste Rate vor Laufzeitbeginn
    assert client.patch(f"/finanzierung/darlehen/{d['id']}", json={"ursprungsbetrag": 100000}).status_code == 422           # Summenregel
    assert client.get("/finanzierung/darlehen/99999/auszahlungen").status_code == 404
    assert client.patch("/finanzierung/auszahlungen/99999", json={"betrag": 5}).status_code == 404
    assert client.delete("/finanzierung/auszahlungen/99999").status_code == 404
    # Letzte Tranche löschen → Bestandsmodus (einmalige Vollauszahlung am laufzeit_beginn, T3a)
    assert client.delete(f"/finanzierung/auszahlungen/{a1['id']}").status_code == 204
    assert client.delete(f"/finanzierung/auszahlungen/{a2['id']}").status_code == 204
    p = _plan(client, d)
    z1 = p["zeilen"][0]
    assert (z1["datum"], z1["zinsen"], z1["tilgung"], z1["restschuld"]) == ("2026-02-15", 666.67, 133.33, 199866.67)


def test_teilauszahlung_ohne_rate_und_wiederanstieg_nach_nullsaldo(client, db_session):
    from app.models import Darlehen
    from app.services import darlehensplan as dp

    o = _objekt(client)
    d = _darlehen_teilauszahlung(client, o, rate=130000)
    _auszahlung(client, d, "2026-01-15", 120000)
    _auszahlung(client, d, "2026-05-15", 50000)
    obj = db_session.query(Darlehen).get(d["id"])
    # Valuta ohne Rate im Ausschnitt: Restschuld vor erster Rate spiegelt die Valuta
    assert dp.restschuld_zum(obj, date(2026, 1, 20)) == Decimal("120000.00")
    plan = dp.berechnen(obj)
    feb = next(z for z in plan.zeilen if z.art == "rate" and str(z.datum) == "2026-02-15")
    assert float(feb.tilgung) == 120000 and float(feb.restschuld) == 0  # Tranche 1 voll getilgt
    # Plan läuft über den Nullsaldo hinaus bis zur zweiten Valuta (keine endgültige Tilgung)
    # Nullsaldo-Ausnahme: Valuta am Ratentermin bei Saldo 0 -> Auszahlung vor der Rate,
    # die Rate tilgt die Tranche sofort (hier vollständig).
    mai = [z for z in plan.zeilen if str(z.datum) == "2026-05-15"]
    assert [z.art for z in mai] == ["auszahlung", "rate"]
    assert float(mai[0].restschuld) == 50000
    assert (float(mai[1].zinsen), float(mai[1].tilgung), float(mai[1].restschuld)) == (0.00, 50000.00, 0.00)
    assert plan.zeilen[-1].datum == mai[1].datum  # keine Nullraten nach endgültiger Tilgung
    p = _plan(client, d)
    assert p["getilgt_am"] == "2026-05-15"


def test_gleicher_tag_rate_sondertilgung_auszahlung(client, db_session):
    """Am selben Tag erst Rate, dann Sondertilgung, dann Auszahlung."""
    from app.models import Darlehen
    from app.services import darlehensplan as dp

    o = _objekt(client)
    d = _darlehen(client, o, ursprungsbetrag=150000, zinssatz=3.0, laufzeit_beginn="2024-01-01", rate=500)
    _auszahlung(client, d, "2024-01-01", 100000)
    _auszahlung(client, d, "2024-03-01", 50000)
    client.post(f"/finanzierung/darlehen/{d['id']}/sondertilgungen", json={"darlehen_id": d["id"], "datum": "2024-03-01", "betrag": 10000})
    obj = db_session.query(Darlehen).get(d["id"])
    plan = dp.berechnen(obj)
    maerz = [z for z in plan.zeilen if str(z.datum) == "2024-03-01"]
    assert [z.art for z in maerz] == ["rate", "sondertilgung", "auszahlung"]
    assert float(maerz[0].zinsen) == 249.38 and float(maerz[0].restschuld) == 99499.38
    assert float(maerz[2].restschuld) == 139499.38


def test_nullsaldo_auszahlung_vor_rate_am_valutatag(client, db_session):
    """Nullsaldo-Ausnahme: Erste Auszahlung UND erste Rate am selben Tag, Saldo 0
    -> Auszahlung vor der Rate, damit die Rate tilgen kann. Tranche verzinst weiterhin ab Folgetag.
    Zweite Tranche am Ratentermin mit positivem Saldo bleibt Rate-vor-Auszahlung (Reihenfolge unveraendert).
    Synthetische TEST-Werte; Sollwerte unabhaengig per Decimal/30/360 hergeleitet."""
    from app.models import Darlehen
    from app.services import darlehensplan as dp

    o = _objekt(client)
    d = _darlehen(client, o, ursprungsbetrag=100000, zinssatz=4.0, laufzeit_beginn="2026-01-15",
                  erste_rate_am="2026-01-15", rate=500)
    _auszahlung(client, d, "2026-01-15", 40000)   # Valutatag == erste Rate, Saldo davor 0
    _auszahlung(client, d, "2026-07-15", 60000)   # Ratentermin mit positivem Saldo
    obj = db_session.query(Darlehen).get(d["id"])
    plan = dp.berechnen(obj, date(2026, 12, 15))

    tag1 = [z for z in plan.zeilen if str(z.datum) == "2026-01-15"]
    assert [z.art for z in tag1] == ["auszahlung", "rate"]          # Nullsaldo-Ausnahme greift
    assert float(tag1[0].restschuld) == 40000.00
    assert (float(tag1[1].zinsen), float(tag1[1].tilgung), float(tag1[1].restschuld)) == (0.00, 500.00, 39500.00)
    # Verzinsung ab Folgetag: Februar-Zins auf 39.500 (nicht auf 40.000): 39500*4%*30/360 = 131,67
    feb = next(z for z in plan.zeilen if str(z.datum) == "2026-02-15")
    assert (float(feb.zinsen), float(feb.tilgung), float(feb.restschuld)) == (131.67, 368.33, 39131.67)
    # Positiver Saldo am 15.07.: Reihenfolge unveraendert (Rate zuerst), dann Auszahlung
    tag2 = [z for z in plan.zeilen if str(z.datum) == "2026-07-15"]
    assert [z.art for z in tag2] == ["rate", "auszahlung"]
    assert (float(tag2[0].zinsen), float(tag2[0].tilgung), float(tag2[0].restschuld)) == (125.49, 374.51, 37271.51)
    assert float(tag2[1].restschuld) == 97271.51
    assert dp.restschuld_zum(obj, date(2026, 12, 15)) == Decimal("96386.81")
    # API-Plan uebernimmt dieselbe Reihenfolge
    p = _plan(client, d)
    assert [z["art"] for z in p["zeilen"] if z["datum"] == "2026-01-15"] == ["auszahlung", "rate"]
    assert [z["art"] for z in p["zeilen"] if z["datum"] == "2026-07-15"] == ["rate", "auszahlung"]
    assert p["restschuld_heute"] is not None


@pytest.mark.parametrize("spaetere_valuta", [False, True], ids=["erste-valuta", "nach-nullsaldo"])
def test_nullsaldo_mit_sondertilgung_und_auszahlung_am_ratentag(client, db_session, spaetere_valuta):
    from app.models import Darlehen
    from app.services import darlehensplan as dp

    beginn = "2026-01-15"
    termin = "2026-02-15" if spaetere_valuta else beginn
    folgetermin = "2026-03-15" if spaetere_valuta else "2026-02-15"
    d = _darlehen(client, _objekt(client), kreditgeber="TEST-Nullsaldo", ursprungsbetrag=40500,
                  zinssatz=4, zinsmethode="30/360", laufzeit_beginn=beginn, erste_rate_am=beginn, rate=500)
    if spaetere_valuta:
        # Auszahlung und erste Rate heben sich am ersten Termin auf.
        _auszahlung(client, d, beginn, 500)
        tranchen = [40000]
    else:
        tranchen = [15000, 25000]
    for betrag in tranchen:
        _auszahlung(client, d, termin, betrag)
    sondertilgung = client.post(f"/finanzierung/darlehen/{d['id']}/sondertilgungen", json={
        "darlehen_id": d["id"], "datum": termin, "betrag": 1000,
    })
    assert sondertilgung.status_code == 201, sondertilgung.text

    plan = _plan(client, d)
    zeilen = [z for z in plan["zeilen"] if z["datum"] == termin]
    # Variante a: Auszahlung → Rate → Sondertilgung. Die Sondertilgung
    # trifft nicht mehr auf den Saldo 0 und bleibt mit vollem Betrag erhalten.
    assert [z["art"] for z in zeilen] == ["auszahlung"] * len(tranchen) + ["rate", "sondertilgung"]
    assert [z["tilgung"] for z in zeilen[:-2]] == [-betrag for betrag in tranchen]
    assert (zeilen[-2]["zinsen"], zeilen[-2]["tilgung"], zeilen[-2]["restschuld"]) == (0, 500, 39500)
    assert (zeilen[-1]["tilgung"], zeilen[-1]["restschuld"]) == (1000, 38500)
    assert not any("übersteigt die Restschuld" in h for h in plan["hinweise"])
    # Der nächste Zinsabschnitt beginnt mit 38.500 €: 38.500 × 4 % × 30/360 = 128,33 €.
    folge = next(z for z in plan["zeilen"] if z["datum"] == folgetermin and z["art"] == "rate")
    assert (folge["zinsen"], folge["tilgung"], folge["restschuld"]) == (128.33, 371.67, 38128.33)
    assert dp.restschuld_zum(db_session.get(Darlehen, d["id"]), date.fromisoformat(termin)) == Decimal("38500.00")


def test_gekappte_sondertilgung_mit_hinweis(client, db_session):
    """Eine Sondertilgung über die Restschuld hinaus wird begrenzt, aber nicht still."""
    d = _darlehen(client, _objekt(client), kreditgeber="TEST-Kappung", ursprungsbetrag=10000, zinssatz=0,
                  zinsmethode="30/360", laufzeit_beginn="2026-01-15", erste_rate_am="2026-02-15", rate=500)
    r = client.post(f"/finanzierung/darlehen/{d['id']}/sondertilgungen", json={
        "darlehen_id": d["id"], "datum": "2026-03-01", "betrag": 12000,
    })
    assert r.status_code == 201, r.text
    plan = _plan(client, d)
    st = next(z for z in plan["zeilen"] if z["art"] == "sondertilgung")
    assert (st["tilgung"], st["restschuld"]) == (9500, 0)
    assert any("01.03.2026" in h and "12000.00 €" in h and "Restschuld von 9500.00 €" in h for h in plan["hinweise"])


def _nullsaldo_darlehen(client, kreditgeber):
    return _darlehen(client, _objekt(client), kreditgeber=kreditgeber, ursprungsbetrag=40500, zinssatz=4,
                     zinsmethode="30/360", laufzeit_beginn="2026-01-15", erste_rate_am="2026-01-15", rate=500)


def _sondertilgung(client, d, datum, betrag):
    r = client.post(f"/finanzierung/darlehen/{d['id']}/sondertilgungen", json={
        "darlehen_id": d["id"], "datum": datum, "betrag": betrag,
    })
    assert r.status_code == 201, r.text


def test_nullsaldo_sondertilgung_groesser_als_saldo_nach_rate(client, db_session):
    """Variante a: Die Sondertilgung nach der Rate wird auf den verbleibenden Saldo begrenzt, mit Hinweis."""
    d = _nullsaldo_darlehen(client, "TEST-Nullsaldo-Kappung")
    _auszahlung(client, d, "2026-01-15", 40000)
    _sondertilgung(client, d, "2026-01-15", 50000)
    plan = _plan(client, d)
    zeilen = [z for z in plan["zeilen"] if z["datum"] == "2026-01-15"]
    assert [z["art"] for z in zeilen] == ["auszahlung", "rate", "sondertilgung"]
    assert (zeilen[1]["tilgung"], zeilen[1]["restschuld"]) == (500, 39500)
    assert (zeilen[2]["tilgung"], zeilen[2]["restschuld"]) == (39500, 0)
    assert plan["zeilen"][-1] == zeilen[2]  # jedes Ereignis genau einmal, keine Folgeraten
    assert any("50000.00 €" in h and "Restschuld von 39500.00 €" in h for h in plan["hinweise"])
    assert plan["getilgt_am"] == "2026-01-15"


def test_nullsaldo_mehrere_sondertilgungen_am_valutatag(client, db_session):
    d = _nullsaldo_darlehen(client, "TEST-Nullsaldo-Mehrfach")
    _auszahlung(client, d, "2026-01-15", 40000)
    _sondertilgung(client, d, "2026-01-15", 1000)
    _sondertilgung(client, d, "2026-01-15", 2000)
    plan = _plan(client, d)
    zeilen = [z for z in plan["zeilen"] if z["datum"] == "2026-01-15"]
    assert [z["art"] for z in zeilen] == ["auszahlung", "rate", "sondertilgung", "sondertilgung"]
    assert [(z["tilgung"], z["restschuld"]) for z in zeilen[2:]] == [(1000, 38500), (2000, 36500)]
    assert not any("übersteigt die Restschuld" in h for h in plan["hinweise"])
    # 36.500 × 4 % × 30/360 = 121,67 €
    feb = next(z for z in plan["zeilen"] if z["datum"] == "2026-02-15" and z["art"] == "rate")
    assert (feb["zinsen"], feb["tilgung"], feb["restschuld"]) == (121.67, 378.33, 36121.67)


def test_nullsaldo_sondertilgung_ohne_auszahlung_am_tag(client, db_session):
    """Ohne taggleiche Auszahlung greift die Ausnahme nicht; die Sondertilgung trifft auf 0 und wird gemeldet."""
    d = _nullsaldo_darlehen(client, "TEST-Nullsaldo-ohne-Valuta")
    _auszahlung(client, d, "2026-01-15", 500)    # erste Rate tilgt die Tranche vollständig
    _auszahlung(client, d, "2026-03-15", 40000)
    _sondertilgung(client, d, "2026-02-15", 1000)
    plan = _plan(client, d)
    feb = [z for z in plan["zeilen"] if z["datum"] == "2026-02-15"]
    assert [z["art"] for z in feb] == ["rate", "sondertilgung"]
    assert (feb[1]["tilgung"], feb[1]["restschuld"]) == (0, 0)
    assert any("15.02.2026" in h and "1000.00 €" in h and "Restschuld von 0.00 €" in h for h in plan["hinweise"])
    maerz = [z for z in plan["zeilen"] if z["datum"] == "2026-03-15"]
    assert [z["art"] for z in maerz] == ["auszahlung", "rate"]
    assert (maerz[1]["tilgung"], maerz[1]["restschuld"]) == (500, 39500)


def test_erste_rate_einen_monat_nach_valuta_unveraendert(client, db_session):
    """Kontrolle: Ohne Gleichzeitigkeit (erste Rate 2026-02-15) aendert die Ausnahme nichts."""
    from app.models import Darlehen
    from app.services import darlehensplan as dp

    o = _objekt(client)
    d = _darlehen(client, o, ursprungsbetrag=100000, zinssatz=4.0, laufzeit_beginn="2026-01-15", rate=500)
    _auszahlung(client, d, "2026-01-15", 40000)
    obj = db_session.query(Darlehen).get(d["id"])
    plan = dp.berechnen(obj)
    jan = [z for z in plan.zeilen if str(z.datum) == "2026-01-15"]
    assert [z.art for z in jan] == ["auszahlung"]                    # keine Rate am Valutatag
    feb = next(z for z in plan.zeilen if str(z.datum) == "2026-02-15")
    assert (float(feb.zinsen), float(feb.tilgung), float(feb.restschuld)) == (133.33, 366.67, 39633.33)


def test_nullzins_und_zinssatzluecke(client, db_session):
    from app.models import Darlehen
    from app.services import darlehensplan as dp

    o = _objekt(client)
    # Zinssatz erst ab erster Valuta bekannt; davor Nullsaldo → Nullzins ohne Zinssatz
    d = client.post("/finanzierung/darlehen", json={"immobilie_id": o, "kreditgeber": "Bank", "ursprungsbetrag": 100000,
                                                    "laufzeit_beginn": "2026-01-01", "art": "annuitaet", "rate": 500}).json()
    _auszahlung(client, d, "2026-03-01", 100000)
    client.post(f"/finanzierung/darlehen/{d['id']}/zinsperioden", json={"darlehen_id": d["id"], "beginn": "2026-03-01", "ende": "2030-12-31", "zinssatz": 4.0})
    obj = db_session.query(Darlehen).get(d["id"])
    plan = dp.berechnen(obj)
    feb = next(z for z in plan.zeilen if z.art == "rate" and str(z.datum) == "2026-02-01")
    assert float(feb.zinsen) == 0 and float(feb.tilgung) == 0
    # Nullsaldo-Ausnahme: Valuta am 01.03. bei Saldo 0 -> Auszahlung vor der Rate
    maerz = [z for z in plan.zeilen if str(z.datum) == "2026-03-01"]
    assert [z.art for z in maerz] == ["auszahlung", "rate"]
    assert (float(maerz[1].zinsen), float(maerz[1].tilgung), float(maerz[1].restschuld)) == (0.00, 500.00, 99500.00)
    april = next(z for z in plan.zeilen if z.art == "rate" and str(z.datum) == "2026-04-01")
    assert float(april.zinsen) == 331.67  # 99.500 * 4 % * 30/360 (am Valutatag wurden bereits 500 getilgt)
    # Fehlender Zinssatz bei subjektiv positivem Saldo mit Zinstagen bleibt Lücke (Plan endet mit Hinweis)
    d2 = client.post("/finanzierung/darlehen", json={"immobilie_id": o, "kreditgeber": "Bank", "ursprungsbetrag": 100000,
                                                     "laufzeit_beginn": "2026-01-01", "art": "annuitaet", "rate": 500}).json()
    _auszahlung(client, d2, "2026-03-01", 100000)
    plan2 = dp.berechnen(db_session.query(Darlehen).get(d2["id"]))
    assert any("kein Zinssatz" in h for h in plan2.hinweise)
    assert str(plan2.zeilen[-1].datum) == "2026-03-01"


def test_kapitaldienst_und_abgleich_mit_tranchen(client, db_session):
    from app.models import Darlehen
    from app.services import darlehensplan as dp

    o = _objekt(client)
    d = _darlehen_teilauszahlung(client, o)
    _auszahlung(client, d, "2026-01-15", 120000)
    _auszahlung(client, d, "2026-07-15", 80000)
    obj = db_session.query(Darlehen).get(d["id"])
    k = dp.kapitaldienst(db_session, o, date(2026, 1, 1), date(2026, 12, 31))
    plan = dp.berechnen(obj, bis=date(2026, 12, 31))
    raten = [z for z in plan.zeilen if z.art == "rate" and z.datum <= date(2026, 12, 31)]
    assert k.zinsen == sum((z.zinsen for z in raten), Decimal(0))       # keine Auszahlungszeilen in den Summen
    assert k.tilgung == sum((z.tilgung for z in raten), Decimal(0))
    assert k.sondertilgung == 0
    csv = "Fälligkeit;Rate;Zinsen;Tilgung;Restschuld\n15.02.2026;800,00;400,00;400,00;119.600,00\n15.08.2026;800,00;658,60;141,40;197.438,52\n"
    r = client.post(f"/finanzierung/darlehen/{d['id']}/bankplan/csv", files={"datei": ("plan.csv", csv.encode("utf-8"), "text/csv")})
    assert r.status_code == 200 and r.json()["abweichungen"] == []
    p = _plan(client, d)
    assert p["bank_verglichen"] == 2 and p["abweichungen"] == []


def test_zinsabweichungen_nach_plantruncation_t6a(client):
    """Übernommene Ausgaben ohne passende Planrate werden nur gemeldet, nie automatisch geändert."""
    o = _objekt(client)
    d = _darlehen(client, o)
    r = client.post(f"/finanzierung/darlehen/{d['id']}/zinsen", json={"von": "2024-01-01", "bis": "2024-06-30"})
    assert r.status_code == 201 and r.json()["angelegt"] == 5
    assert client.patch(f"/finanzierung/darlehen/{d['id']}", json={"laufzeitende": "2024-03-01"}).status_code == 200
    abw = client.get(f"/finanzierung/darlehen/{d['id']}/zinsen/abweichungen").json()
    assert len(abw) == 3 and all("Keine Planrate" in a["hinweis"] for a in abw)
    # Vorschau bleibt lesend; erneute Übernahme legt nichts Neues an (bestehende Ausgaben bleiben erhalten)
    r = client.post(f"/finanzierung/darlehen/{d['id']}/zinsen", json={"von": "2024-01-01", "bis": "2024-12-31"})
    assert r.json()["angelegt"] == 0


def test_darlehen_loeschen_kaskadiert_auszahlungen(client, db_session):
    from app.models_extensions import Auszahlung

    o = _objekt(client)
    d = _darlehen_teilauszahlung(client, o)
    _auszahlung(client, d, "2026-01-15", 120000)
    assert client.delete(f"/finanzierung/darlehen/{d['id']}").status_code == 204
    assert db_session.query(Auszahlung).count() == 0


# --- Korrekturen nach Fachentscheidung (817fbc8) ---

def test_ereignisse_chronologisch_zwischen_raten(client, db_session):
    """Sondertilgung (01.03.) und Auszahlung (05.03.) chronologisch; Stichtag ohne Rate."""
    from app.models import Darlehen
    from app.services import darlehensplan as dp

    o = _objekt(client)
    d = _darlehen(client, o, ursprungsbetrag=170000, zinssatz=4.0, laufzeit_beginn="2026-01-15", rate=800)
    _auszahlung(client, d, "2026-01-15", 120000)
    _auszahlung(client, d, "2026-03-05", 50000)
    client.post(f"/finanzierung/darlehen/{d['id']}/sondertilgungen", json={"darlehen_id": d["id"], "datum": "2026-03-01", "betrag": 10000})
    obj = db_session.query(Darlehen).get(d["id"])
    # Stichtag 02.03.: Sondertilgung ist wirksam, auch ohne Rate davor
    assert dp.restschuld_zum(obj, date(2026, 3, 2)) == Decimal("109600.00")  # 120.000 - 400 (Feb-Rate) - 10.000 (ST)
    plan = dp.berechnen(obj)
    maerz = [z for z in plan.zeilen if z.datum.month == 3 and z.datum.year == 2026]
    assert [z.art for z in maerz] == ["sondertilgung", "auszahlung", "rate"]
    # Zins bis 15.03.: 16 Tage auf 119.600 + 4 Tage auf 109.600 + 10 Tage auf 159.600 (30/360)
    assert float(maerz[2].zinsen) == 438.67


def test_summenregel_mit_schreibsperre(tmp_path):
    """Parallele Änderungen dürfen die Summenregel der Auszahlungen nicht verletzen."""
    import pytest as _pytest
    from sqlalchemy import create_engine
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.orm import sessionmaker
    from fastapi import HTTPException

    import app.models, app.models_extensions  # noqa: F401
    from app.crud import finanzierung as crud
    from app.db import Base, sqlite_schreibsperre
    from app.models import Darlehen, Immobilie
    from app.models_extensions import Auszahlung

    url = f"sqlite:///{(tmp_path / 'race.sqlite').as_posix()}"
    engine = create_engine(url, connect_args={"timeout": 0.2})
    Base.metadata.create_all(engine)
    S = sessionmaker(bind=engine)
    with S() as db:
        immo = Immobilie(name="TEST-Haus", adresse="TEST-Adresse")
        db.add(immo)
        db.flush()
        db.add(Darlehen(immobilie_id=immo.id, kreditgeber="TEST-Bank", ursprungsbetrag=Decimal("150000.00")))
        db.commit()
        did = db.query(Darlehen).first().id
    s1, s2 = S(), S()
    try:
        sqlite_schreibsperre(s1)
        s1.add(Auszahlung(darlehen_id=did, datum=date(2026, 1, 15), betrag=Decimal("100000.00")))
        crud.validiere_auszahlungen(s1, s1.get(Darlehen, did))  # 100.000 <= 150.000: ok
        with _pytest.raises(OperationalError, match="locked"):
            sqlite_schreibsperre(s2)  # paralleler Schreiber wird blockiert
        s2.rollback()
        # echter Darlehens-PATCH überlappt die gehaltene Sperre und darf sie nicht umgehen
        import threading
        from app.schemas import DarlehenUpdate
        erg = {}
        def _patch():
            s3 = S()
            try:
                crud.update_darlehen(s3, did, DarlehenUpdate(ursprungsbetrag=90000))
                erg["ok"] = True
            except Exception as e:  # noqa: BLE001
                erg["exc"] = e
            finally:
                s3.close()
        t = threading.Thread(target=_patch)
        t.start()
        t.join(timeout=15)
        assert not t.is_alive()
        assert not erg.get("ok") and isinstance(erg.get("exc"), OperationalError), erg
        s1.commit()
        # nach Freigabe wird der PATCH gegen den resultierenden Stand validiert: 100.000 > 90.000 -> 422
        with _pytest.raises(HTTPException) as exc2:
            crud.update_darlehen(s2, did, DarlehenUpdate(ursprungsbetrag=90000))
        assert exc2.value.status_code == 422
        s2.rollback()
        sqlite_schreibsperre(s2)
        s2.add(Auszahlung(darlehen_id=did, datum=date(2026, 2, 15), betrag=Decimal("90000.00")))
        with _pytest.raises(HTTPException) as exc:
            crud.validiere_auszahlungen(s2, s2.get(Darlehen, did))  # 190.000 > 150.000
        assert exc.value.status_code == 422
        s2.rollback()
        s1.expire_all()
        assert s1.get(Darlehen, did).ursprungsbetrag == Decimal("150000.00")
        assert s1.query(Auszahlung).count() == 1
    finally:
        s1.close(); s2.close(); engine.dispose()


def test_t7_rate_erst_bei_positivem_saldo(client, db_session):
    """W: erste Rate vor erster Valuta darf die abgeleitete Rate nicht auf 0 € festschreiben."""
    from app.models import Darlehen
    from app.services import darlehensplan as dp

    o = _objekt(client)
    d = client.post("/finanzierung/darlehen", json={"immobilie_id": o, "kreditgeber": "Bank", "ursprungsbetrag": 120000,
                                                    "zinssatz": 4.0, "laufzeit_beginn": "2026-01-15", "art": "annuitaet",
                                                    "anfaengliche_tilgung": 2.0}).json()
    _auszahlung(client, d, "2026-03-01", 120000)  # erste Rate 15.02. liegt vor der Valuta
    obj = db_session.query(Darlehen).get(d["id"])
    plan = dp.berechnen(obj)
    feb = next(z for z in plan.zeilen if z.art == "rate" and str(z.datum) == "2026-02-15")
    assert float(feb.zinsen) == 0 and float(feb.tilgung) == 0  # Saldo 0: keine Ableitung
    april = next(z for z in plan.zeilen if z.art == "rate" and str(z.datum) == "2026-04-15")
    assert float(plan.rate) == 600.00 and float(april.zinsen) == 398.62 and float(april.tilgung) == 201.38


def test_zinsabweichungen_vergleicht_betraege(client):
    """W (T6a): Betragsabweichung je Rate melden (auch bei 0 € Planzins)."""
    o = _objekt(client)
    d = _darlehen(client, o)  # 100.000 €, 3 %, Rate 500 → Februar-Zins 250 €
    client.post(f"/finanzierung/darlehen/{d['id']}/zinsen", json={"von": "2024-01-01", "bis": "2024-02-29"})
    assert client.patch(f"/finanzierung/darlehen/{d['id']}", json={"zinssatz": 1.5}).status_code == 200
    abw = client.get(f"/finanzierung/darlehen/{d['id']}/zinsen/abweichungen").json()
    assert len(abw) == 1 and abw[0]["betrag"] == 250.0 and abw[0]["erwartet"] == 125.0
    assert client.patch(f"/finanzierung/darlehen/{d['id']}", json={"zinssatz": 0.0}).status_code == 200
    abw = client.get(f"/finanzierung/darlehen/{d['id']}/zinsen/abweichungen").json()
    assert len(abw) == 1 and abw[0]["erwartet"] == 0.0


def test_getilgt_am_mit_anfangssaldo(client):
    """W: Bestandsmodus – volle Tilgung mit der ersten Rate liefert getilgt_am (Anfangssaldo > 0)."""
    o = _objekt(client)
    d = _darlehen(client, o, ursprungsbetrag=1000, zinssatz=0.0, rate=1000)
    p = _plan(client, d)
    assert p["zeilen"][-1]["restschuld"] == 0 and p["getilgt_am"] == "2024-02-01"


def test_bankfallback_mit_tranchen_stichtag_unbekannt(client):
    """W: Bank-Fallback mit Tranchen – vor erster Bankzeile Restschuld unbekannt, Auszahlungssumme separat."""
    o = _objekt(client)
    d = _darlehen(client, o, ursprungsbetrag=200000, zinssatz=4.0, laufzeit_beginn="2026-01-15", art=None, rate=None)
    _auszahlung(client, d, "2026-01-15", 120000)
    r = client.put(f"/finanzierung/darlehen/{d['id']}/bankplan",
                   json=[{"datum": "2030-01-15", "rate": 800, "zinsanteil": 400, "tilgungsanteil": 400, "restschuld": 119600}])
    assert r.status_code == 200
    p = _plan(client, d)
    assert p["quelle"] == "bank"
    assert p["restschuld_heute"] is None       # vor erster verwertbarer Bankzeile unbekannt
    assert p["ausgezahlt_bis_heute"] == 120000.0


def test_cashflow_prognose_mit_tranche_nach_horizont(client):
    """W: Cashflow-Prognose ohne laufzeit_beginn darf nicht an plus_monate(None, 1) scheitern."""
    o = _objekt(client)
    d = client.post("/finanzierung/darlehen", json={"immobilie_id": o, "kreditgeber": "Bank", "ursprungsbetrag": 100000,
                                                    "zinssatz": 3.0, "art": "annuitaet", "rate": 500}).json()
    _auszahlung(client, d, "2030-06-01", 100000)
    r = client.get("/analytics/cashflow", params={"von": "2026-01-01", "ebene": "objekt", "immobilie_id": o, "prognose_jahre": 2})
    assert r.status_code == 200, r.text


def test_auszahlung_patch_cent_und_null(client):
    """W: 0,001 € vor dem Speichern ablehnen; explizites null bei Pflichtfeldern = nicht ändern."""
    o = _objekt(client)
    d = _darlehen_teilauszahlung(client, o)
    a1 = _auszahlung(client, d, "2026-01-15", 120000)
    assert client.post(f"/finanzierung/darlehen/{d['id']}/auszahlungen",
                       json={"darlehen_id": d["id"], "datum": "2026-03-01", "betrag": 0.001}).status_code == 422
    r = client.patch(f"/finanzierung/auszahlungen/{a1['id']}", json={"betrag": None, "datum": None})
    assert r.status_code == 200 and r.json()["betrag"] == 120000 and r.json()["datum"] == "2026-01-15"
    assert client.patch(f"/finanzierung/auszahlungen/{a1['id']}", json={"betrag": 0.005}).status_code == 422


# --- Korrekturen nach Fachentscheidung zu 77646bc (2. Runde) ---

def test_bestandsmodus_unveraendert_ohne_tranchen(client, db_session):
    """Ohne Tranchen: Ereignisse bis zum Stichtag zählen, kein Nullzins ohne Zinssatz."""
    from app.models import Darlehen
    from app.services import darlehensplan as dp

    o = _objekt(client)
    d = _darlehen(client, o, ursprungsbetrag=120000, zinssatz=4.0, laufzeit_beginn="2026-01-15", rate=800)
    client.post(f"/finanzierung/darlehen/{d['id']}/sondertilgungen", json={"darlehen_id": d["id"], "datum": "2026-03-01", "betrag": 10000})
    obj = db_session.query(Darlehen).get(d["id"])
    # Stichtag 02.03.: die Sondertilgung nach der letzten Rate im Ausschnitt zählt sofort, nicht erst mit der
    # nächsten Rate; der begrenzte Plan stimmt mit dem vollständigen überein
    assert dp.restschuld_zum(obj, date(2026, 3, 2)) == Decimal("109600.00")
    voll = dp.berechnen(obj)
    for tag in (date(2026, 3, 1), date(2026, 3, 2), date(2026, 3, 14), date(2026, 3, 15), date(2026, 4, 20)):
        assert dp.restschuld_zum(obj, tag) == dp.stichtagssaldo(obj, tag, voll)
    # Fehlender Zinssatz an der ersten Rate (erste_rate_am == beginn): Plan bricht mit Hinweis ab, keine 800-€-Tilgung
    d2 = client.post("/finanzierung/darlehen", json={"immobilie_id": o, "kreditgeber": "Bank", "ursprungsbetrag": 50000,
                                                     "laufzeit_beginn": "2024-01-01", "erste_rate_am": "2024-01-01",
                                                     "art": "annuitaet", "rate": 800}).json()
    plan2 = dp.berechnen(db_session.query(Darlehen).get(d2["id"]))
    assert any("kein Zinssatz" in h for h in plan2.hinweise)
    assert all(not (z.art == "rate" and z.tilgung > 0) for z in plan2.zeilen)


def test_bankfallback_stichtag_konsistent_und_getilgt_nur_belegt(client, db_session):
    """Bank-Fallback mit Tranchen – fehlende Bankwerte = unbekannt; getilgt_am nur aus belegten Salden."""
    from app.models import Darlehen
    from app.services import darlehensplan as dp

    o = _objekt(client)
    d = _darlehen(client, o, ursprungsbetrag=200000, zinssatz=4.0, laufzeit_beginn="2026-01-15", art=None, rate=None,
                  end_zinsbindung="2029-06-30")
    _auszahlung(client, d, "2026-01-15", 120000)
    # Bankzeile ohne Restschuldwert und eine spätere belegte Zeile
    client.put(f"/finanzierung/darlehen/{d['id']}/bankplan", json=[
        {"datum": "2030-01-15", "rate": 800, "zinsanteil": 400, "tilgungsanteil": 400, "restschuld": None},
        {"datum": "2030-02-15", "rate": 800, "zinsanteil": 390, "tilgungsanteil": 410, "restschuld": 119190},
    ])
    obj = db_session.query(Darlehen).get(d["id"])
    assert dp.stichtagssaldo(obj, date(2026, 11, 26)) is None          # vor erster belegten Bankzeile: unbekannt
    assert dp.stichtagssaldo(obj, date(2029, 6, 30)) is None           # Zinsbindungsende ebenso
    assert dp.stichtagssaldo(obj, date(2030, 2, 15)) == Decimal("119190.00")
    p = _plan(client, d)
    assert p["quelle"] == "bank" and p["restschuld_heute"] is None and p["restschuld_zinsbindungsende"] is None
    assert p["ausgezahlt_bis_heute"] == 120000.0
    # getilgt_am nicht aus einer Bankzeile ohne Restschuldwert auslösen
    client.put(f"/finanzierung/darlehen/{d['id']}/bankplan", json=[
        {"datum": "2030-01-15", "rate": 800, "zinsanteil": 400, "tilgungsanteil": 400, "restschuld": None}])
    assert _plan(client, d)["getilgt_am"] is None


def test_getilgt_am_sondertilgung_verschiebt_nicht(client, db_session):
    """Spätere Sondertilgung bei Saldo 0 hält den Plan nicht offen und verschiebt getilgt_am nicht."""
    o = _objekt(client)
    d = _darlehen_teilauszahlung(client, o, rate=130000)
    _auszahlung(client, d, "2026-01-15", 120000)
    client.post(f"/finanzierung/darlehen/{d['id']}/sondertilgungen", json={"darlehen_id": d["id"], "datum": "2026-04-15", "betrag": 5000})
    p = _plan(client, d)
    assert p["getilgt_am"] == "2026-02-15"
    assert all(z["datum"] <= "2026-02-15" or z["art"] != "rate" for z in p["zeilen"])


def test_abgleich_gleichdatige_bankzeilen_unklar(client):
    """Mehrere Bankstände am selben Tag → als unklar kennzeichnen, nicht als Abweichung."""
    o = _objekt(client)
    d = _darlehen_teilauszahlung(client, o)
    _auszahlung(client, d, "2026-01-15", 120000)
    _auszahlung(client, d, "2026-07-15", 80000)
    r = client.put(f"/finanzierung/darlehen/{d['id']}/bankplan", json=[
        {"datum": "2026-07-15", "rate": 800, "zinsanteil": 393.29, "tilgungsanteil": 406.71, "restschuld": 117579.92},
        {"datum": "2026-07-15", "rate": 80000, "zinsanteil": 0, "tilgungsanteil": 80000, "restschuld": 197579.92},
        {"datum": "2026-08-15", "rate": 800, "zinsanteil": 658.60, "tilgungsanteil": 141.40, "restschuld": 197438.52},
    ])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["unklar"] == ["2026-07-15"] and body["abweichungen"] == [] and body["verglichen"] == 1
    p = _plan(client, d)
    assert p["abweichungen"] == [] and any("Tagesendstand" in h for h in p["hinweise"])


def test_abweichungen_ignoriert_ausgaben_ohne_schuldzinsen(client):
    """Darlehensbezogene Ausgabe ohne Schuldzinsposition ist keine Zinsübernahme."""
    o = _objekt(client)
    d = _darlehen(client, o)
    r = client.post("/ausgaben", json={"datum": "2024-02-01", "immobilie_id": o, "darlehen_id": d["id"],
                                       "leistung_von": "2024-01-02", "leistung_bis": "2024-02-01",
                                       "positionen": [{"kategorie": "verwaltung", "betrag": 50}]})
    assert r.status_code == 201, r.text
    assert client.get(f"/finanzierung/darlehen/{d['id']}/zinsen/abweichungen").json() == []


def test_auszahlung_betrag_nicht_endlich(client):
    """Nicht endlicher Betrag → 422 ohne Persistierung (kein Serverfehler)."""
    o = _objekt(client)
    d = _darlehen_teilauszahlung(client, o)
    body = ('{"darlehen_id": %d, "datum": "2026-01-15", "betrag": 1e999}' % d["id"]).encode()
    r = client.post(f"/finanzierung/darlehen/{d['id']}/auszahlungen", content=body,
                    headers={"Content-Type": "application/json"})
    assert r.status_code == 422, r.text
    assert client.get(f"/finanzierung/darlehen/{d['id']}/auszahlungen").json() == []


# --- Weitere Fälle ---

def test_bankfallback_gueltigkeit_einheitlich_und_unbelegte_zeile(client, db_session):
    """Bankstand gilt zentral bis zur nächsten Valuta; unbelegte Bankzeile = unbekannt, auch in zeilen."""
    from app.models import Darlehen
    from app.services import darlehensplan as dp
    from app.services.finanzierungsanalyse import _PlanIndex, _planstand

    o = _objekt(client)
    d = _darlehen(client, o, ursprungsbetrag=200000, zinssatz=4.0, laufzeit_beginn="2026-01-15", art=None, rate=None)
    _auszahlung(client, d, "2026-01-15", 120000)
    client.put(f"/finanzierung/darlehen/{d['id']}/bankplan", json=[
        {"datum": "2030-02-15", "rate": 800, "zinsanteil": 400, "tilgungsanteil": 400, "restschuld": 119600},
        {"datum": "2030-03-15", "rate": 800, "zinsanteil": 398, "tilgungsanteil": 402, "restschuld": None},
    ])
    obj = db_session.query(Darlehen).get(d["id"])
    plan = dp.berechnen(obj)
    ix = _PlanIndex(obj, plan)
    # Stichtag außerhalb des letzten belegten Bankmonats: letzter belegter Stand gilt zentral (API, Analyse, PDF)
    assert dp.stichtagssaldo(obj, date(2030, 3, 10)) == Decimal("119600.00")
    assert dp.bankstand_am(obj, date(2030, 3, 10)) == Decimal("119600.00")
    assert _planstand(ix, date(2030, 3, 10)) == Decimal("119600.00")
    # Bankzeile ohne Restschuldwert: in den ausgegebenen Planzeilen unbekannt (null), nicht 0 €
    p = _plan(client, d)
    assert p["quelle"] == "bank"
    assert next(z for z in p["zeilen"] if z["datum"] == "2030-02-15")["restschuld"] == 119600.0
    assert next(z for z in p["zeilen"] if z["datum"] == "2030-03-15")["restschuld"] is None


def test_bankfallback_ohne_tranchen_altverhalten(client, db_session):
    """Ohne Tranchen bleibt das Altverhalten – Analyse nur im Bankmonat, API unbelegte Zeile = 0."""
    from app.models import Darlehen
    from app.services import darlehensplan as dp
    from app.services.finanzierungsanalyse import _PlanIndex, _planstand

    o = _objekt(client)
    d = _darlehen(client, o, ursprungsbetrag=200000, zinssatz=4.0, laufzeit_beginn="2026-01-15", art=None, rate=None)
    client.put(f"/finanzierung/darlehen/{d['id']}/bankplan", json=[
        {"datum": "2030-02-15", "rate": 800, "zinsanteil": 400, "tilgungsanteil": 400, "restschuld": 119600},
        {"datum": "2030-03-15", "rate": 800, "zinsanteil": 398, "tilgungsanteil": 402, "restschuld": None},
    ])
    obj = db_session.query(Darlehen).get(d["id"])
    ix = _PlanIndex(obj, dp.berechnen(obj))
    assert _planstand(ix, date(2030, 2, 20)) == Decimal("119600.00")
    assert _planstand(ix, date(2030, 3, 10)) is None  # Altverhalten: keine Interpolation über fehlende Monate
    assert dp.stichtagssaldo(obj, date(2030, 3, 20)) == Decimal("0.00")  # unbelegte letzte Bankzeile bisher 0


def test_bankfallback_spaetere_tranche_hebt_nullsaldo_auf(client, db_session):
    """Bankstand vor späterer Valuta belegt keine Schuldenfreiheit; Restschuld danach unbekannt."""
    from app.models import Darlehen
    from app.services import darlehensplan as dp

    o = _objekt(client)
    d = _darlehen(client, o, ursprungsbetrag=200000, zinssatz=4.0, laufzeit_beginn="2026-01-15", art=None, rate=None)
    _auszahlung(client, d, "2026-01-15", 120000)
    _auszahlung(client, d, "2030-07-15", 80000)
    client.put(f"/finanzierung/darlehen/{d['id']}/bankplan", json=[
        {"datum": "2030-02-15", "rate": 800, "zinsanteil": 400, "tilgungsanteil": 400, "restschuld": 119600},
        {"datum": "2030-03-15", "rate": 800, "zinsanteil": 398, "tilgungsanteil": 402, "restschuld": 0},
    ])
    obj = db_session.query(Darlehen).get(d["id"])
    assert dp.stichtagssaldo(obj, date(2030, 6, 10)) == Decimal("0.00")  # vor der Juli-Valuta gilt der Nullstand
    assert dp.stichtagssaldo(obj, date(2030, 7, 20)) is None             # danach ohne neuen Bankstand: unbekannt
    assert _plan(client, d)["getilgt_am"] is None                        # März-Nullsaldo ist nicht endgültig
    # Belegter Nullstand nach der Valuta (ohne Bank-Zwischenzeile) bestätigt erneut
    client.put(f"/finanzierung/darlehen/{d['id']}/bankplan", json=[
        {"datum": "2030-02-15", "rate": 800, "zinsanteil": 400, "tilgungsanteil": 400, "restschuld": 119600},
        {"datum": "2030-03-15", "rate": 800, "zinsanteil": 398, "tilgungsanteil": 402, "restschuld": 0},
        {"datum": "2030-08-15", "rate": 20000, "zinsanteil": 0, "tilgungsanteil": 20000, "restschuld": 0},
    ])
    assert _plan(client, d)["getilgt_am"] == "2030-08-15"
    # Kontrolle: frühere Tranche allein blockiert nicht – ohne Juli-Valuta ist der Nullstand endgültig
    d2 = _darlehen(client, o, ursprungsbetrag=200000, zinssatz=4.0, laufzeit_beginn="2026-01-15", art=None, rate=None)
    _auszahlung(client, d2, "2026-01-15", 120000)
    client.put(f"/finanzierung/darlehen/{d2['id']}/bankplan", json=[
        {"datum": "2030-02-15", "rate": 800, "zinsanteil": 400, "tilgungsanteil": 400, "restschuld": 119600},
        {"datum": "2030-03-15", "rate": 800, "zinsanteil": 398, "tilgungsanteil": 402, "restschuld": 0},
    ])
    assert _plan(client, d2)["getilgt_am"] == "2030-03-15"


def test_getilgt_am_volltilgung_durch_sondertilgung(client):
    """Volle Tilgung per Sondertilgung nach der Rate liefert das Tilgungsdatum – mit und ohne Tranchen."""
    o = _objekt(client)
    d = _darlehen(client, o, ursprungsbetrag=120000, zinssatz=4.0, laufzeit_beginn="2026-01-15", rate=800)
    client.post(f"/finanzierung/darlehen/{d['id']}/sondertilgungen",
                json={"darlehen_id": d["id"], "datum": "2026-02-15", "betrag": 119600})
    assert _plan(client, d)["getilgt_am"] == "2026-02-15"
    d2 = _darlehen_teilauszahlung(client, o, ursprungsbetrag=120000, rate=800)
    _auszahlung(client, d2, "2026-01-15", 120000)
    client.post(f"/finanzierung/darlehen/{d2['id']}/sondertilgungen",
                json={"darlehen_id": d2["id"], "datum": "2026-02-15", "betrag": 119600})
    assert _plan(client, d2)["getilgt_am"] == "2026-02-15"


def test_auszahlung_betrag_zu_gross(client):
    """Sehr große endliche Beträge → 422 vor dem Speichern (POST und PATCH), kein Serverfehler."""
    o = _objekt(client)
    d = _darlehen_teilauszahlung(client, o)
    r = client.post(f"/finanzierung/darlehen/{d['id']}/auszahlungen",
                    json={"darlehen_id": d["id"], "datum": "2026-01-15", "betrag": 1e30})
    assert r.status_code == 422, r.text
    a1 = _auszahlung(client, d, "2026-01-15", 120000)
    r = client.patch(f"/finanzierung/auszahlungen/{a1['id']}", json={"betrag": 1e30})
    assert r.status_code == 422, r.text
    listed = client.get(f"/finanzierung/darlehen/{d['id']}/auszahlungen").json()
    assert len(listed) == 1 and listed[0]["betrag"] == 120000


def test_cashflow_ist_terminbasis_ohne_ratenzeile(client, db_session):
    """Ohne Ratenzeile Ist-Terminbasis = erster Ratentermin, nicht die Valuta (kein 0-€-Monat)."""
    from app.services import cashflow

    o = _objekt(client)
    d = client.post("/finanzierung/darlehen", json={"immobilie_id": o, "kreditgeber": "Bank", "ursprungsbetrag": 100000,
                                                    "zinssatz": None, "laufzeit_beginn": "2026-12-05",
                                                    "erste_rate_am": "2026-12-15", "art": "annuitaet", "rate": 800}).json()
    _auszahlung(client, d, "2026-12-05", 100000)
    # bezahlte Dezember-Ausgabe, damit das Dezember-Feld nicht schon wegen fehlender Beobachtung null ist
    from app.models import Ausgabe, AusgabePosition
    a = Ausgabe(immobilie_id=o, datum=date(2026, 12, 10), bezahlt_am=date(2026, 12, 10))
    a.positionen = [AusgabePosition(kategorie="instandhaltung", betrag=Decimal("50"))]
    db_session.add(a)
    db_session.commit()
    r = cashflow.berechnen(db_session, von=date(2026, 12, 1), ebene="objekt", immobilie_id=o,
                           prognose_jahre=0, heute=date(2026, 12, 20))
    dez = next(p for p in r["punkte"] if p.get("periode") == "2026-12" and p.get("art") == "ist")
    assert dez["ausgaben"] == 50.0  # Ausgabe ist erfasst, Dezember ist beobachtet
    assert dez["kapitaldienst_gesamt"] is None  # erwartete, nicht erfasste Dezember-Rate fehlt – nicht 0 €


# --- Weitere Fälle ---

def test_bankfallback_widerspruechlicher_tag_importreihenfolge(client, db_session):
    """Widersprüchliche Tagesstände -> unabhängig von der Importreihenfolge unbekannt (API/Analyse/PDF)."""
    from app.models import Darlehen
    from app.services import darlehensplan as dp
    from app.services.finanzierungsanalyse import _PlanIndex, _planstand

    o = _objekt(client)
    d = _darlehen(client, o, ursprungsbetrag=200000, zinssatz=4.0, laufzeit_beginn="2026-01-15", art=None, rate=None)
    _auszahlung(client, d, "2026-01-15", 120000)
    zeilen = [
        {"datum": "2030-02-15", "rate": 800, "zinsanteil": 400, "tilgungsanteil": 400, "restschuld": 119600},
        {"datum": "2030-07-15", "rate": 800, "zinsanteil": 393, "tilgungsanteil": 407, "restschuld": 119600},
        {"datum": "2030-07-15", "rate": 0, "zinsanteil": 0, "tilgungsanteil": 0, "restschuld": 0},
    ]
    for reihenfolge in (zeilen, list(reversed(zeilen))):
        r = client.put(f"/finanzierung/darlehen/{d['id']}/bankplan", json=reihenfolge)
        assert r.status_code == 200, r.text
        # Bank-Import meldet den unklaren Termin auch im Fallback (ohne Vergleich)
        assert r.json()["unklar"] == ["2030-07-15"] and r.json()["verglichen"] == 0 and r.json()["abweichungen"] == []
        obj = db_session.query(Darlehen).get(d["id"])
        ix = _PlanIndex(obj, dp.berechnen(obj))
        assert dp.stichtagssaldo(obj, date(2030, 3, 10)) == Decimal("119600.00")  # eindeutiger früherer Stand gilt
        assert dp.stichtagssaldo(obj, date(2030, 7, 20)) is None                   # widersprüchlicher Tag: unbekannt
        assert _planstand(ix, date(2030, 7, 20)) is None                           # Analyse übernimmt dieselbe Regel
        p = _plan(client, d)
        assert any("Tagesendstand" in h for h in p["hinweise"])
        # unklarer letzter Banktag -> Jahresrestschuld null, kein Tilgungsdatum (beide Reihenfolgen)
        assert all(z["restschuld"] is None for z in p["zeilen"] if z["datum"] == "2030-07-15")
        assert next(z for z in p["zeilen"] if z["datum"] == "2030-02-15")["restschuld"] == 119600.0
        assert p["getilgt_am"] is None


def test_endfaellig_sondertilgung_am_laufzeitende_mit_aufgelaufenen_zinsen(client, db_session):
    """Volle Sondertilgung außerhalb des Ratentermins – aufgelaufene Zinsen bleiben sichtbar (213,33 €)."""
    from app.models import Darlehen
    from app.services import darlehensplan as dp

    o = _objekt(client)
    d = client.post("/finanzierung/darlehen", json={"immobilie_id": o, "kreditgeber": "Bank", "ursprungsbetrag": 120000,
                                                    "zinssatz": 4.0, "laufzeit_beginn": "2026-01-15", "art": "endfaellig",
                                                    "rate": 400, "laufzeitende": "2026-03-01", "erste_rate_am": "2026-02-15"}).json()
    _auszahlung(client, d, "2026-01-15", 120000)
    client.post(f"/finanzierung/darlehen/{d['id']}/sondertilgungen",
                json={"darlehen_id": d["id"], "datum": "2026-03-01", "betrag": 120000})
    obj = db_session.query(Darlehen).get(d["id"])
    plan = dp.berechnen(obj)
    st = next(z for z in plan.zeilen if z.art == "sondertilgung")
    assert float(st.zinsen) == 213.33 and float(st.tilgung) == 120000 and float(st.zahlung) == 120213.33
    assert float(st.restschuld) == 0
    p = _plan(client, d)
    assert p["getilgt_am"] == "2026-03-01"          # endgültige Tilgung nach Ausgleich von Saldo und Zinsen
    assert p["zinsen_summe"] == 613.33               # 400,00 € Februar-Rate + 213,33 € aufgelaufene Zinsen


def test_bankfallback_zweite_endgueltige_tilgung_nach_wiederanstieg(client):
    """Letzte belegte positiv->0-Übergang entscheidet; spätere Valuta/positive Stände werden geprüft."""
    o = _objekt(client)
    d = _darlehen(client, o, ursprungsbetrag=200000, zinssatz=4.0, laufzeit_beginn="2026-01-15", art=None, rate=None)
    _auszahlung(client, d, "2026-01-15", 120000)
    _auszahlung(client, d, "2030-07-15", 80000)
    client.put(f"/finanzierung/darlehen/{d['id']}/bankplan", json=[
        {"datum": "2030-02-15", "rate": 800, "zinsanteil": 400, "tilgungsanteil": 400, "restschuld": 119600},
        {"datum": "2030-03-15", "rate": 800, "zinsanteil": 398, "tilgungsanteil": 402, "restschuld": 0},
        {"datum": "2030-08-15", "rate": 800, "zinsanteil": 260, "tilgungsanteil": 540, "restschuld": 79000},
        {"datum": "2030-09-15", "rate": 800, "zinsanteil": 263, "tilgungsanteil": 537, "restschuld": 0},
    ])
    assert _plan(client, d)["getilgt_am"] == "2030-09-15"  # September-Nullstand nach der Juli-Valuta ist endgültig


# --- Weitere Fälle ---

def test_unklarer_banktag_getilgt_am_reihenfolge_unabhaengig(client):
    """Unklarer Banktag gibt keinen positiv->0-Übergang vor; späterer belegter Nullstand entscheidet."""
    o = _objekt(client)
    d = _darlehen(client, o, ursprungsbetrag=200000, zinssatz=4.0, laufzeit_beginn="2026-01-15", art=None, rate=None)
    _auszahlung(client, d, "2026-01-15", 120000)
    basis = [{"datum": "2030-02-15", "rate": 800, "zinsanteil": 400, "tilgungsanteil": 400, "restschuld": 119600}]
    juli = [
        {"datum": "2030-07-15", "rate": 800, "zinsanteil": 33, "tilgungsanteil": 767, "restschuld": 10000},
        {"datum": "2030-07-15", "rate": 0, "zinsanteil": 0, "tilgungsanteil": 0, "restschuld": 0},
    ]
    august = [{"datum": "2030-08-15", "rate": 800, "zinsanteil": 33, "tilgungsanteil": 767, "restschuld": 0}]
    for reihenfolge in (juli, list(reversed(juli))):
        r = client.put(f"/finanzierung/darlehen/{d['id']}/bankplan", json=basis + reihenfolge + august)
        assert r.status_code == 200, r.text
        assert r.json()["unklar"] == ["2030-07-15"]
        assert _plan(client, d)["getilgt_am"] == "2030-08-15"  # eindeutiger August-Nullstand, unabhängig von der Juli-Reihenfolge


def test_sondertilgung_betrag_unabhaengig_von_abfragegrenze(client, db_session):
    """Bis kürzt nur die Ausgabe – ST-Zahlung und Zinsaufteilung identisch im vollen und gekürzten Plan."""
    from app.models import Darlehen
    from app.services import darlehensplan as dp

    o = _objekt(client)
    d = _darlehen(client, o, ursprungsbetrag=170000, zinssatz=4.0, laufzeit_beginn="2026-01-15", rate=800,
                  laufzeitende="2026-06-15")
    _auszahlung(client, d, "2026-01-15", 120000)
    client.post(f"/finanzierung/darlehen/{d['id']}/sondertilgungen",
                json={"darlehen_id": d["id"], "datum": "2026-03-01", "betrag": 10000})
    obj = db_session.query(Darlehen).get(d["id"])
    voll = next(z for z in dp.berechnen(obj).zeilen if z.art == "sondertilgung")
    kurz = next(z for z in dp.berechnen(obj, bis=date(2026, 3, 2)).zeilen if z.art == "sondertilgung")
    assert float(voll.zahlung) == 10000.00 and float(voll.zinsen) == 0
    assert float(kurz.zahlung) == float(voll.zahlung) and float(kurz.zinsen) == float(voll.zinsen)
    assert float(kurz.restschuld) == float(voll.restschuld) == 109600.00


def test_schlusszinsen_in_allen_verbrauchern(client, db_session):
    """Schlusszinsen (213,33 €) konsistent in Plan, Kapitaldienst, Vorschau, Abweichung, Übernahme."""
    from app.services import darlehensplan as dp

    o = _objekt(client)
    d = client.post("/finanzierung/darlehen", json={"immobilie_id": o, "kreditgeber": "Bank", "ursprungsbetrag": 120000,
                                                    "zinssatz": 4.0, "laufzeit_beginn": "2026-01-15", "art": "endfaellig",
                                                    "rate": 400, "laufzeitende": "2026-03-01", "erste_rate_am": "2026-02-15"}).json()
    _auszahlung(client, d, "2026-01-15", 120000)
    client.post(f"/finanzierung/darlehen/{d['id']}/sondertilgungen",
                json={"darlehen_id": d["id"], "datum": "2026-03-01", "betrag": 120000})
    assert _plan(client, d)["zinsen_summe"] == 613.33  # Plan enthält die Schlusszinsen
    # Zentraler Kapitaldienst: Zinsen und offene Zinsen enthalten 213,33 €, Tilgung bleibt Sondertilgung
    k = dp.kapitaldienst(db_session, o, date(2026, 1, 1), date(2026, 3, 31))
    assert float(k.zinsen) == 613.33 and float(k.zinsen_offen) == 613.33 and float(k.sondertilgung) == 120000
    # Bereits gebuchte Ausgabe über genau 213,33 € im Leistungszeitraum der Schlusszinsen: kein Befund
    r = client.post("/ausgaben", json={"datum": "2026-03-01", "immobilie_id": o, "darlehen_id": d["id"],
                                       "leistung_von": "2026-02-16", "leistung_bis": "2026-03-01",
                                       "positionen": [{"kategorie": "schuldzinsen", "betrag": 213.33}]})
    assert r.status_code == 201, r.text
    assert client.get(f"/finanzierung/darlehen/{d['id']}/zinsen/abweichungen").json() == []
    # Vorschau: Schlusszinsen als eigener Vorschlag, als übernommen markiert
    v = client.get(f"/finanzierung/darlehen/{d['id']}/zinsen", params={"von": "2026-01-01", "bis": "2026-03-31"}).json()
    st = next(x for x in v if x["datum"] == "2026-03-01")
    assert st["zinsen"] == 213.33 and st["von"] == "2026-02-16" and st["uebernommen"] is True
    # Übernahme legt nur noch die Februar-Rate an; danach weiterhin keine Abweichungen
    r = client.post(f"/finanzierung/darlehen/{d['id']}/zinsen",
                    json={"von": "2026-01-01", "bis": "2026-03-31", "zusammenfassen": False})
    assert r.status_code == 201 and r.json()["angelegt"] == 1 and r.json()["summe"] == 400.0, r.text
    assert client.get(f"/finanzierung/darlehen/{d['id']}/zinsen/abweichungen").json() == []


# --- Weitere Fälle ---

def test_teil_sondertilgung_vor_laufzeitende_bis_unabhaengig(client, db_session):
    """Teil-ST nach letzter Rate vor Laufzeitende – Betrag unabhängig von der Abfragegrenze bis."""
    from app.models import Darlehen
    from app.services import darlehensplan as dp

    o = _objekt(client)
    d = client.post("/finanzierung/darlehen", json={"immobilie_id": o, "kreditgeber": "Bank", "ursprungsbetrag": 120000,
                                                    "zinssatz": 4.0, "laufzeit_beginn": "2026-01-15", "art": "endfaellig",
                                                    "rate": 400, "laufzeitende": "2026-03-10", "erste_rate_am": "2026-02-15"}).json()
    _auszahlung(client, d, "2026-01-15", 120000)
    client.post(f"/finanzierung/darlehen/{d['id']}/sondertilgungen",
                json={"darlehen_id": d["id"], "datum": "2026-03-01", "betrag": 10000})
    client.post(f"/finanzierung/darlehen/{d['id']}/sondertilgungen",
                json={"darlehen_id": d["id"], "datum": "2026-03-10", "betrag": 110000})
    obj = db_session.query(Darlehen).get(d["id"])
    voll = next(z for z in dp.berechnen(obj).zeilen if z.art == "sondertilgung" and z.datum == date(2026, 3, 1))
    kurz = next(z for z in dp.berechnen(obj, bis=date(2026, 3, 2)).zeilen if z.art == "sondertilgung" and z.datum == date(2026, 3, 1))
    # Schlusszinsen (16 Tage auf 120.000 € = 213,33 €) sitzen auf der Teil-ST – in beiden Ansichten identisch
    assert float(voll.zahlung) == 10213.33 and float(voll.zinsen) == 213.33
    assert float(kurz.zahlung) == float(voll.zahlung) and float(kurz.zinsen) == float(voll.zinsen)
    assert _plan(client, d)["getilgt_am"] == "2026-03-10"  # Volltilgung am vertraglichen Ende


def test_unklarer_banktag_nach_nullsaldo_kein_getilgt(client):
    """Späterer unklarer Banktag löscht belegtes Tilgungsdatum; späterer belegter Nullstand schließt wieder."""
    o = _objekt(client)
    d = _darlehen(client, o, ursprungsbetrag=200000, zinssatz=4.0, laufzeit_beginn="2026-01-15", art=None, rate=None,
                  end_zinsbindung="2030-04-30")
    _auszahlung(client, d, "2026-01-15", 120000)
    basis = [
        {"datum": "2030-02-15", "rate": 800, "zinsanteil": 400, "tilgungsanteil": 400, "restschuld": 119600},
        {"datum": "2030-03-15", "rate": 800, "zinsanteil": 398, "tilgungsanteil": 402, "restschuld": 0},
    ]
    april = [
        {"datum": "2030-04-15", "rate": 0, "zinsanteil": 0, "tilgungsanteil": 0, "restschuld": 0},
        {"datum": "2030-04-15", "rate": 800, "zinsanteil": 20, "tilgungsanteil": 780, "restschuld": 5000},
    ]
    mai = [{"datum": "2030-05-15", "rate": 800, "zinsanteil": 20, "tilgungsanteil": 780, "restschuld": 0}]
    for reihenfolge in (april, list(reversed(april))):
        r = client.put(f"/finanzierung/darlehen/{d['id']}/bankplan", json=basis + reihenfolge)
        assert r.status_code == 200 and r.json()["unklar"] == ["2030-04-15"]
        p = _plan(client, d)
        assert p["restschuld_zinsbindungsende"] is None  # April-Stichtag korrekt unbekannt
        assert p["getilgt_am"] is None                    # 15.03. ist nach unklarem 15.04. nicht bestätigt
        # Ein späterer belegter Nullstand schließt die Lücke wieder – unabhängig von der April-Reihenfolge
        r = client.put(f"/finanzierung/darlehen/{d['id']}/bankplan", json=basis + reihenfolge + mai)
        assert r.status_code == 200
        assert _plan(client, d)["getilgt_am"] == "2030-05-15"


def test_sachfremde_ausgabe_ist_keine_zinsuebernahme(client, db_session):
    """Ausgabe ohne Schuldzinsposition deckt Schlusszinsen nicht ab (Vorschau, Übernahme, offene Zinsen)."""
    from app.services import darlehensplan as dp

    o = _objekt(client)
    d = client.post("/finanzierung/darlehen", json={"immobilie_id": o, "kreditgeber": "Bank", "ursprungsbetrag": 120000,
                                                    "zinssatz": 4.0, "laufzeit_beginn": "2026-01-15", "art": "endfaellig",
                                                    "rate": 400, "laufzeitende": "2026-03-01", "erste_rate_am": "2026-02-15"}).json()
    _auszahlung(client, d, "2026-01-15", 120000)
    client.post(f"/finanzierung/darlehen/{d['id']}/sondertilgungen",
                json={"darlehen_id": d["id"], "datum": "2026-03-01", "betrag": 120000})
    # Dem Darlehen zugeordnete Verwaltungsausgabe im Schlusszinszeitraum
    r = client.post("/ausgaben", json={"datum": "2026-03-01", "immobilie_id": o, "darlehen_id": d["id"],
                                       "leistung_von": "2026-02-16", "leistung_bis": "2026-03-01",
                                       "positionen": [{"kategorie": "verwaltung", "betrag": 50}]})
    assert r.status_code == 201, r.text
    k = dp.kapitaldienst(db_session, o, date(2026, 1, 1), date(2026, 3, 31))
    assert float(k.zinsen_offen) == 613.33  # Verwaltungsausgabe zählt nicht als Zinsübernahme
    v = client.get(f"/finanzierung/darlehen/{d['id']}/zinsen", params={"von": "2026-01-01", "bis": "2026-03-31"}).json()
    assert all(x["uebernommen"] is False for x in v)
    r = client.post(f"/finanzierung/darlehen/{d['id']}/zinsen",
                    json={"von": "2026-01-01", "bis": "2026-03-31", "zusammenfassen": False})
    assert r.status_code == 201 and r.json()["angelegt"] == 2 and r.json()["summe"] == 613.33, r.text
    assert client.get(f"/finanzierung/darlehen/{d['id']}/zinsen/abweichungen").json() == []


def test_cashflow_schlusszins_abgrenzung(client, db_session):
    """Ist-Cashflow ordnet die übernommene Schlusszins-Ausgabe der aufgeteilten Ist-Schlusszahlung zu (Netto nicht null)."""
    from datetime import datetime
    from app.models_extensions import DarlehensZahlung
    from app.services import cashflow

    o = _objekt(client)
    d = client.post("/finanzierung/darlehen", json={"immobilie_id": o, "kreditgeber": "Bank", "ursprungsbetrag": 120000,
                                                    "zinssatz": 4.0, "laufzeit_beginn": "2026-01-15", "art": "endfaellig",
                                                    "rate": 400, "laufzeitende": "2026-03-01", "erste_rate_am": "2026-02-15"}).json()
    _auszahlung(client, d, "2026-01-15", 120000)
    client.post(f"/finanzierung/darlehen/{d['id']}/sondertilgungen",
                json={"darlehen_id": d["id"], "datum": "2026-03-01", "betrag": 120000})
    # Zinsübernahme legt die Schlusszins-Ausgabe (213,33 €) an
    r = client.post(f"/finanzierung/darlehen/{d['id']}/zinsen",
                    json={"von": "2026-01-01", "bis": "2026-03-31", "zusammenfassen": False})
    assert r.status_code == 201 and r.json()["angelegt"] == 2, r.text
    # Vollaufgeteilte Ist-Schlusszahlung: 120.213,33 € = 213,33 € Zins + 120.000 € Tilgung (plus Februar-Rate 400 €)
    db_session.add(DarlehensZahlung(darlehen_id=d["id"], datum=date(2026, 2, 15), betrag=Decimal("400.00"),
                                    zinsen=Decimal("400.00"), tilgung=Decimal("0.00"), quelle="manuell",
                                    erstellt_am=datetime(2026, 3, 31)))
    db_session.add(DarlehensZahlung(darlehen_id=d["id"], datum=date(2026, 3, 1), betrag=Decimal("120213.33"),
                                    zinsen=Decimal("213.33"), tilgung=Decimal("120000.00"), quelle="manuell",
                                    erstellt_am=datetime(2026, 3, 31)))
    db_session.commit()
    r = cashflow.berechnen(db_session, von=date(2026, 1, 1), ebene="objekt", immobilie_id=o,
                           prognose_jahre=0, heute=date(2026, 3, 31))
    maerz = next(p for p in r["punkte"] if p.get("periode") == "2026-03" and p.get("art") == "ist")
    assert maerz["zins"] == Decimal("213.33") and maerz["tilgung"] == Decimal("120000.00")  # Ist-Kapitaldienst erkannt
    assert maerz["netto"] is not None  # Schlusszins-Ausgabe der Ist-Zahlung zugeordnet, nicht doppelt und nicht unklar
    assert maerz["netto"] == Decimal("-120213.33")


# --- Weitere Fälle ---

def test_bank_nullstand_wiederholung_und_unklarer_tag(client):
    """Wiederholte Bank-Nullzeile verschiebt getilgt_am nicht; nach unklarem Tag erneute Bestätigung nötig."""
    for mit_tranche in (False, True):
        o = _objekt(client)
        d = _darlehen(client, o, ursprungsbetrag=200000, zinssatz=4.0, laufzeit_beginn="2026-01-15", art=None, rate=None)
        if mit_tranche:
            _auszahlung(client, d, "2026-01-15", 120000)
        basis = [
            {"datum": "2030-02-15", "rate": 800, "zinsanteil": 400, "tilgungsanteil": 400, "restschuld": 119600},
            {"datum": "2030-03-15", "rate": 800, "zinsanteil": 398, "tilgungsanteil": 402, "restschuld": 0},
        ]
        # zusätzliche Nullzeile ohne Zahlung am 15.04.: Tilgungsdatum bleibt der 15.03.
        r = client.put(f"/finanzierung/darlehen/{d['id']}/bankplan", json=basis + [
            {"datum": "2030-04-15", "rate": 0, "zinsanteil": 0, "tilgungsanteil": 0, "restschuld": 0}])
        assert r.status_code == 200, r.text
        assert _plan(client, d)["getilgt_am"] == "2030-03-15"
        # danach widersprüchlicher 15.04.: Tilgungsdatum nicht bestätigt
        unklare_april = [
            {"datum": "2030-04-15", "rate": 0, "zinsanteil": 0, "tilgungsanteil": 0, "restschuld": 0},
            {"datum": "2030-04-15", "rate": 800, "zinsanteil": 20, "tilgungsanteil": 780, "restschuld": 5000},
        ]
        r = client.put(f"/finanzierung/darlehen/{d['id']}/bankplan", json=basis + unklare_april)
        assert r.status_code == 200 and r.json()["unklar"] == ["2030-04-15"]
        assert _plan(client, d)["getilgt_am"] is None
        # belegter Nullstand nach dem unklaren Tag bestätigt erneut
        r = client.put(f"/finanzierung/darlehen/{d['id']}/bankplan", json=basis + unklare_april + [
            {"datum": "2030-05-15", "rate": 800, "zinsanteil": 20, "tilgungsanteil": 780, "restschuld": 0}])
        assert r.status_code == 200
        assert _plan(client, d)["getilgt_am"] == "2030-05-15"


def test_cashflow_schlusszins_ohne_zinsanteil_unklar(client, db_session):
    """Ist-Schlusszahlung mit ausdrücklich 0 € Zins deckt die Schlusszins-Ausgabe nicht – Periode unklar."""
    from datetime import datetime
    from app.models_extensions import DarlehensZahlung
    from app.services import cashflow

    o = _objekt(client)
    d = client.post("/finanzierung/darlehen", json={"immobilie_id": o, "kreditgeber": "Bank", "ursprungsbetrag": 120000,
                                                    "zinssatz": 4.0, "laufzeit_beginn": "2026-01-15", "art": "endfaellig",
                                                    "rate": 400, "laufzeitende": "2026-03-01", "erste_rate_am": "2026-02-15"}).json()
    _auszahlung(client, d, "2026-01-15", 120000)
    client.post(f"/finanzierung/darlehen/{d['id']}/sondertilgungen",
                json={"darlehen_id": d["id"], "datum": "2026-03-01", "betrag": 120000})
    r = client.post(f"/finanzierung/darlehen/{d['id']}/zinsen",
                    json={"von": "2026-01-01", "bis": "2026-03-31", "zusammenfassen": False})
    assert r.status_code == 201 and r.json()["angelegt"] == 2, r.text
    # Reine Tilgungszahlung: 120.000 € über 120.000 € Tilgung, ausdrücklich 0 € Zins
    db_session.add(DarlehensZahlung(darlehen_id=d["id"], datum=date(2026, 3, 1), betrag=Decimal("120000.00"),
                                    zinsen=Decimal("0.00"), tilgung=Decimal("120000.00"), quelle="manuell",
                                    erstellt_am=datetime(2026, 3, 31)))
    db_session.commit()
    r = cashflow.berechnen(db_session, von=date(2026, 1, 1), ebene="objekt", immobilie_id=o,
                           prognose_jahre=0, heute=date(2026, 3, 31))
    maerz = next(p for p in r["punkte"] if p.get("periode") == "2026-03" and p.get("art") == "ist")
    assert maerz["tilgung"] == Decimal("120000.00")  # Ist-Zahlung erkannt
    assert maerz["netto"] is None  # 0-€-Zinsanteil deckt die 213,33-€-Ausgabe nicht – Periode unklar, nicht bestätigt


# --- Weitere Fälle ---

def test_cashflow_schlusszins_gemischte_ist_zahlungen(client, db_session):
    """Gemischte Ist-Zahlungen (0 € Zins + unaufgeteilt 5 €) decken 226,67 € Schlusszinsen nicht – unklar."""
    from datetime import datetime
    from app.models_extensions import DarlehensZahlung
    from app.services import cashflow

    o = _objekt(client)
    # 17 Zinstage (15.02.->02.03.) auf 120.000 € = 226,67 € Schlusszinsen
    d = client.post("/finanzierung/darlehen", json={"immobilie_id": o, "kreditgeber": "Bank", "ursprungsbetrag": 120000,
                                                    "zinssatz": 4.0, "laufzeit_beginn": "2026-01-15", "art": "endfaellig",
                                                    "rate": 400, "laufzeitende": "2026-03-02", "erste_rate_am": "2026-02-15"}).json()
    _auszahlung(client, d, "2026-01-15", 120000)
    client.post(f"/finanzierung/darlehen/{d['id']}/sondertilgungen",
                json={"darlehen_id": d["id"], "datum": "2026-03-02", "betrag": 120000})
    p = _plan(client, d)
    assert p["zinsen_summe"] == 626.67  # 400,00 + 226,67
    r = client.post(f"/finanzierung/darlehen/{d['id']}/zinsen",
                    json={"von": "2026-01-01", "bis": "2026-03-31", "zusammenfassen": False})
    assert r.status_code == 201 and r.json()["angelegt"] == 2, r.text
    # Im Schlusszins-Leistungszeitraum: 120.000 € mit 0 € Zins + unaufgeteilte 5 €
    db_session.add(DarlehensZahlung(darlehen_id=d["id"], datum=date(2026, 3, 2), betrag=Decimal("120000.00"),
                                    zinsen=Decimal("0.00"), tilgung=Decimal("120000.00"), quelle="manuell",
                                    erstellt_am=datetime(2026, 3, 31)))
    db_session.add(DarlehensZahlung(darlehen_id=d["id"], datum=date(2026, 3, 2), betrag=Decimal("5.00"),
                                    quelle="manuell", erstellt_am=datetime(2026, 3, 31)))
    db_session.commit()
    r = cashflow.berechnen(db_session, von=date(2026, 1, 1), ebene="objekt", immobilie_id=o,
                           prognose_jahre=0, heute=date(2026, 3, 31))
    maerz = next(p for p in r["punkte"] if p.get("periode") == "2026-03" and p.get("art") == "ist")
    # 0 € bekannter + höchstens 5 € unaufgeteilt < 226,67 €: Deckung nicht belegbar -> unklar, nicht gedeckt
    assert maerz["netto"] is None


# --- Weitere Fälle ---

def test_bank_nullstand_am_valutatag(client):
    """Eindeutiger Bank-Nullstand am Valutatag zählt für Restschuld UND Tilgungsdatum; spätere Nullzeile verschiebt nicht."""
    o = _objekt(client)
    d = _darlehen(client, o, ursprungsbetrag=200000, zinssatz=4.0, laufzeit_beginn="2026-01-15", art=None, rate=None,
                  end_zinsbindung="2030-07-15")
    _auszahlung(client, d, "2026-01-15", 120000)
    _auszahlung(client, d, "2030-07-15", 20000)  # erneute Valuta am 15.07.
    basis = [
        {"datum": "2030-02-15", "rate": 800, "zinsanteil": 400, "tilgungsanteil": 400, "restschuld": 119600},
        {"datum": "2030-03-15", "rate": 800, "zinsanteil": 398, "tilgungsanteil": 402, "restschuld": 0},
    ]
    valutatag = {"datum": "2030-07-15", "rate": 20000, "zinsanteil": 0, "tilgungsanteil": 20000, "restschuld": 0}
    r = client.put(f"/finanzierung/darlehen/{d['id']}/bankplan", json=basis + [valutatag])
    assert r.status_code == 200, r.text
    p = _plan(client, d)
    assert p["restschuld_zinsbindungsende"] == 0.0  # taggleicher eindeutiger Stand zählt für die Restschuld
    assert p["getilgt_am"] == "2030-07-15"           # ... und für das Tilgungsdatum
    # folgende Nullzeile ohne Zahlung verschiebt das Tilgungsdatum nicht
    r = client.put(f"/finanzierung/darlehen/{d['id']}/bankplan", json=basis + [valutatag] + [
        {"datum": "2030-08-15", "rate": 0, "zinsanteil": 0, "tilgungsanteil": 0, "restschuld": 0}])
    assert r.status_code == 200, r.text
    assert _plan(client, d)["getilgt_am"] == "2030-07-15"


def test_cashflow_schlusszins_gemischt_bekannter_anteil_zu_hoch(client, db_session):
    """Gemischte Ist-Zahlungen mit belegtem Zinsanteil 250 € > Ausgabe 226,67 € -> außerhalb der Grenzen, unklar."""
    from datetime import datetime
    from app.models_extensions import DarlehensZahlung
    from app.services import cashflow

    o = _objekt(client)
    d = client.post("/finanzierung/darlehen", json={"immobilie_id": o, "kreditgeber": "Bank", "ursprungsbetrag": 120000,
                                                    "zinssatz": 4.0, "laufzeit_beginn": "2026-01-15", "art": "endfaellig",
                                                    "rate": 400, "laufzeitende": "2026-03-02", "erste_rate_am": "2026-02-15"}).json()
    _auszahlung(client, d, "2026-01-15", 120000)
    client.post(f"/finanzierung/darlehen/{d['id']}/sondertilgungen",
                json={"darlehen_id": d["id"], "datum": "2026-03-02", "betrag": 120000})
    r = client.post(f"/finanzierung/darlehen/{d['id']}/zinsen",
                    json={"von": "2026-01-01", "bis": "2026-03-31", "zusammenfassen": False})
    assert r.status_code == 201 and r.json()["angelegt"] == 2, r.text
    # Im Schlusszins-Leistungszeitraum: 250 € mit explizitem Zinsanteil + unaufgeteilte 5 € (Spanne 250–255 €)
    db_session.add(DarlehensZahlung(darlehen_id=d["id"], datum=date(2026, 3, 2), betrag=Decimal("250.00"),
                                    zinsen=Decimal("250.00"), tilgung=Decimal("0.00"), quelle="manuell",
                                    erstellt_am=datetime(2026, 3, 31)))
    db_session.add(DarlehensZahlung(darlehen_id=d["id"], datum=date(2026, 3, 2), betrag=Decimal("5.00"),
                                    quelle="manuell", erstellt_am=datetime(2026, 3, 31)))
    db_session.commit()
    r = cashflow.berechnen(db_session, von=date(2026, 1, 1), ebene="objekt", immobilie_id=o,
                           prognose_jahre=0, heute=date(2026, 3, 31))
    maerz = next(p for p in r["punkte"] if p.get("periode") == "2026-03" and p.get("art") == "ist")
    # 226,67 € liegt unterhalb der Untergrenze 250 €: Zuordnung unmöglich -> unklar, nicht gedeckt
    assert maerz["netto"] is None


def test_sondertilgung_vor_darlehensbeginn_abgelehnt(client, db_session):
    """Eine Sondertilgung vor dem Darlehensbeginn wird beim Anlegen, Ändern und bei späterem Beginn abgewiesen."""
    d = _darlehen(client, _objekt(client), kreditgeber="TEST-Beginn", laufzeit_beginn="2026-01-15")
    zu_frueh = client.post(f"/finanzierung/darlehen/{d['id']}/sondertilgungen", json={
        "darlehen_id": d["id"], "datum": "2026-01-14", "betrag": 1000,
    })
    assert zu_frueh.status_code == 422
    assert "14.01.2026" in zu_frueh.json()["detail"] and "15.01.2026" in zu_frueh.json()["detail"]
    assert client.get(f"/finanzierung/darlehen/{d['id']}/sondertilgungen").json() == []

    am_beginn = client.post(f"/finanzierung/darlehen/{d['id']}/sondertilgungen", json={
        "darlehen_id": d["id"], "datum": "2026-01-15", "betrag": 1000,
    })
    assert am_beginn.status_code == 201, am_beginn.text
    st = am_beginn.json()
    vorverlegt = client.patch(f"/finanzierung/sondertilgungen/{st['id']}", json={"datum": "2025-12-31"})
    assert vorverlegt.status_code == 422
    assert client.get(f"/finanzierung/darlehen/{d['id']}/sondertilgungen").json()[0]["datum"] == "2026-01-15"

    spaeter = client.patch(f"/finanzierung/darlehen/{d['id']}", json={"laufzeit_beginn": "2026-02-01"})
    assert spaeter.status_code == 422
    assert client.get(f"/finanzierung/darlehen/{d['id']}").json()["laufzeit_beginn"] == "2026-01-15"


def test_alte_sondertilgung_vor_beginn_mit_planhinweis(client, db_session):
    """Altbestand aus der Zeit vor der Validierung bleibt unberücksichtigt, aber nicht still."""
    from app.models_extensions import Sondertilgung

    d = _darlehen(client, _objekt(client), kreditgeber="TEST-Altbestand", laufzeit_beginn="2026-01-15")
    db_session.add(Sondertilgung(darlehen_id=d["id"], datum=date(2026, 1, 1), betrag=1000))
    db_session.commit()
    plan = _plan(client, d)
    assert not any(z["art"] == "sondertilgung" for z in plan["zeilen"])
    assert any("01.01.2026" in h and "vor dem Darlehensbeginn (15.01.2026)" in h for h in plan["hinweise"])


def test_sondertilgung_vor_erster_valuta_ohne_laufzeitbeginn(client, db_session):
    """Ohne laufzeit_beginn ist die früheste Valuta der Beginn; Tranchen dürfen ihn nicht hinter eine Sondertilgung schieben."""
    from fastapi import HTTPException
    from app.models import Darlehen
    from app.services import objektaenderungen

    d = _darlehen(client, _objekt(client), kreditgeber="TEST-ohne-Beginn", ursprungsbetrag=20000,
                  laufzeit_beginn=None, erste_rate_am=None)
    erste = _auszahlung(client, d, "2026-01-15", 10000)
    _auszahlung(client, d, "2026-03-15", 10000)
    zu_frueh = client.post(f"/finanzierung/darlehen/{d['id']}/sondertilgungen", json={
        "darlehen_id": d["id"], "datum": "2026-01-14", "betrag": 500,
    })
    assert zu_frueh.status_code == 422 and "15.01.2026" in zu_frueh.json()["detail"]
    ok = client.post(f"/finanzierung/darlehen/{d['id']}/sondertilgungen", json={
        "darlehen_id": d["id"], "datum": "2026-02-01", "betrag": 500,
    })
    assert ok.status_code == 201, ok.text

    # Direkt: Das Löschen der ersten Tranche würde den Beginn auf den 15.03. verschieben.
    geloescht = client.delete(f"/finanzierung/auszahlungen/{erste['id']}")
    assert geloescht.status_code == 422 and "01.02.2026" in geloescht.json()["detail"]
    assert len(client.get(f"/finanzierung/darlehen/{d['id']}/auszahlungen").json()) == 2

    # Ein Eigentümervorschlag mit demselben Ergebnis wird ebenso abgewiesen.
    darlehen = db_session.get(Darlehen, d["id"])
    db_session.refresh(darlehen)
    ohne_erste = [z for z in objektaenderungen._auszahlungsstand(darlehen) if z.id != erste["id"]]
    with pytest.raises(HTTPException) as fehler:
        objektaenderungen._auszahlungen_pruefen(darlehen, ohne_erste)
    assert fehler.value.status_code == 422 and "01.02.2026" in fehler.value.detail
    objektaenderungen._auszahlungen_pruefen(darlehen, objektaenderungen._auszahlungsstand(darlehen))


def test_belastung_am_darlehenskonto_nach_der_rate(client, db_session):
    """Belastung: erhöht die Restschuld nach der Rate, wird ab Folgetag verzinst, erzeugt
    eine nicht zahlungswirksame Finanzierungskosten-Ausgabe. Synthetische Werte, 30/360."""
    from app.models import Ausgabe
    from app.services import analytics

    d = _darlehen(client, _objekt(client), kreditgeber="TEST-Belastung", ursprungsbetrag=100000, zinssatz=1.5,
                  zinsmethode="30/360", laufzeit_beginn="2024-03-02", erste_rate_am="2024-03-30", rate=400)
    pfad = f"/finanzierung/darlehen/{d['id']}/belastungen"
    assert client.post(pfad, json={"datum": "2024-03-01", "betrag": "15.37", "art": "bereitstellungszinsen"}).json()["detail"] \
        == "Die Belastung vom 01.03.2024 liegt vor dem Darlehensbeginn (02.03.2024)."
    r = client.post(pfad, json={"datum": "2024-03-30", "betrag": "15.37", "art": "bereitstellungszinsen"})
    assert r.status_code == 201, r.text
    b = r.json()
    st = client.post(f"/finanzierung/darlehen/{d['id']}/sondertilgungen",
                     json={"darlehen_id": d["id"], "datum": "2024-03-30", "betrag": 100})
    assert st.status_code == 201, st.text

    plan = _plan(client, d)
    maerz = [z for z in plan["zeilen"] if z["datum"] == "2024-03-30"]
    # Rate → Belastung → Sondertilgung; 100.000 × 1,5 % × 28/360 = 116,67 Zinsen
    assert [z["art"] for z in maerz] == ["rate", "belastung", "sondertilgung"]
    assert (maerz[0]["zinsen"], maerz[0]["tilgung"], maerz[0]["restschuld"]) == (116.67, 283.33, 99716.67)
    assert (maerz[1]["tilgung"], maerz[1]["zahlung"], maerz[1]["restschuld"]) == (-15.37, 0, 99732.04)
    assert maerz[2]["restschuld"] == 99632.04
    # 99.632,04 × 1,5 % × 30/360 = 124,54
    april = next(z for z in plan["zeilen"] if z["datum"] == "2024-04-30")
    assert (april["zinsen"], april["tilgung"], april["restschuld"]) == (124.54, 275.46, 99356.58)

    ausgabe = db_session.get(Ausgabe, b["ausgabe_id"])
    assert (ausgabe.darlehen_id, ausgabe.bezahlt_am.isoformat(), ausgabe.leistung_von) == (d["id"], "2024-03-30", None)
    assert [(p.kategorie, str(p.betrag)) for p in ausgabe.positionen] == [("schuldzinsen", "15.37")]
    assert all(a.id != ausgabe.id for a, _ in analytics.zahlungsfluss_ausgaben(db_session).all())
    # Die Zinsübernahme der Raten bleibt unberührt.
    vorschlag = client.get(f"/finanzierung/darlehen/{d['id']}/zinsen", params={"von": "2024-03-01", "bis": "2024-04-30"}).json()
    assert [(v["datum"], v["uebernommen"]) for v in vorschlag] == [("2024-03-30", False), ("2024-04-30", False)]

    geaendert = client.put(f"/finanzierung/belastungen/{b['id']}", json={"datum": "2024-03-30", "betrag": "20", "art": "gebuehr"})
    assert geaendert.status_code == 200, geaendert.text
    db_session.expire_all()
    assert [(p.kategorie, str(p.betrag)) for p in db_session.get(Ausgabe, b["ausgabe_id"]).positionen] == [("geldbeschaffung", "20.00")]
    assert [z["art"] for z in client.get(pfad).json()] == ["gebuehr"]
    assert client.delete(f"/finanzierung/belastungen/{b['id']}").status_code == 204
    db_session.expire_all()
    assert db_session.get(Ausgabe, b["ausgabe_id"]) is None
    assert not any(z["art"] == "belastung" for z in _plan(client, d)["zeilen"])
    assert client.delete(f"/finanzierung/belastungen/{b['id']}").status_code == 404


def test_belastung_am_nullsaldo_valutatag(client, db_session):
    """Valutatag bei Saldo 0: Auszahlung → Rate → Belastung → Sondertilgung."""
    d = _nullsaldo_darlehen(client, "TEST-Belastung-Nullsaldo")
    _auszahlung(client, d, "2026-01-15", 40000)
    _sondertilgung(client, d, "2026-01-15", 1000)
    assert client.post(f"/finanzierung/darlehen/{d['id']}/belastungen",
                       json={"datum": "2026-01-15", "betrag": "12.50", "art": "bereitstellungszinsen"}).status_code == 201
    tag = [z for z in _plan(client, d)["zeilen"] if z["datum"] == "2026-01-15"]
    assert [z["art"] for z in tag] == ["auszahlung", "rate", "belastung", "sondertilgung"]
    assert [z["restschuld"] for z in tag] == [40000, 39500, 39512.5, 38512.5]


def test_belastungsausgabe_nur_ueber_belastung_pflegbar(client, db_session):
    d = _darlehen(client, _objekt(client), kreditgeber="TEST-Belastung-Sperre", laufzeit_beginn="2024-01-01")
    b = client.post(f"/finanzierung/darlehen/{d['id']}/belastungen",
                    json={"datum": "2024-02-01", "betrag": "9.99", "art": "gebuehr", "notiz": "Testgebühr"}).json()
    assert client.patch(f"/ausgaben/{b['ausgabe_id']}", json={"beschreibung": "x"}).status_code == 409
    assert client.delete(f"/ausgaben/{b['ausgabe_id']}").status_code == 409
    r = client.delete(f"/finanzierung/darlehen/{d['id']}")
    assert r.status_code == 409 and "Belastungen am Darlehenskonto" in r.json()["detail"]
    assert client.delete(f"/finanzierung/belastungen/{b['id']}").status_code == 204
    assert client.delete(f"/finanzierung/darlehen/{d['id']}").status_code == 204


def test_belastung_nach_tilgung_als_hinweis(client, db_session):
    d = _darlehen(client, _objekt(client), kreditgeber="TEST-Belastung-nach-Tilgung", laufzeit_beginn="2024-01-01")
    _sondertilgung(client, d, "2024-01-15", 100000)
    assert client.post(f"/finanzierung/darlehen/{d['id']}/belastungen",
                       json={"datum": "2024-06-01", "betrag": "5", "art": "sonstiges"}).status_code == 201
    plan = _plan(client, d)
    assert not any(z["art"] == "belastung" for z in plan["zeilen"])
    assert any("Belastung am 01.06.2024 liegt nach der Tilgung" in h for h in plan["hinweise"])


# --- Zinsbelastung zum Monatsende ---

def test_zinsbelastung_monatsende_rate_am_ersten(client):
    p = _plan(client, _darlehen(client, _objekt(client), zinsbelastung="monatsende", erste_rate_am="2024-02-01"))
    z1, z2 = p["zeilen"][:2]
    # 31.01.: Zinsen 02.–31.01. (29 Zinstage) zugeschlagen, die Rate am 01.02. bezahlt sie
    assert (z1["datum"], z1["zinsen"], z1["tilgung"], z1["restschuld"]) == ("2024-02-01", 241.67, 258.33, 99741.67)
    # Februar: der Ratentag zählt mit dem Saldo vor der Rate, danach 29 Tage mit dem Saldo nach der Rate
    feb = round(100241.67 * 0.03 / 360 + 99741.67 * 0.03 * 29 / 360, 2)
    assert (z2["datum"], z2["zinsen"], z2["tilgung"]) == ("2024-03-01", feb, round(500 - feb, 2)) == ("2024-03-01", 249.40, 250.60)
    assert z2["restschuld"] == 99491.07
    letzte = p["zeilen"][-1]
    assert letzte["restschuld"] == 0 and p["getilgt_am"] == letzte["datum"]
    assert round(sum(z["tilgung"] for z in p["zeilen"]), 2) == 100000


def test_zinsbelastung_monatsende_rate_zur_monatsmitte(client):
    p = _plan(client, _darlehen(client, _objekt(client), zinsbelastung="monatsende", erste_rate_am="2024-02-15"))
    z1, z2 = p["zeilen"][:2]
    assert (z1["datum"], z1["zinsen"], z1["restschuld"]) == ("2024-02-15", 241.67, 99741.67)
    # Zugeschlagene Januarzinsen verzinsen sich bis zur Rate am 15.02. mit
    assert z2["zinsen"] == round(100241.67 * 0.03 * 15 / 360 + 99741.67 * 0.03 * 15 / 360, 2) == 249.98


def test_zinsbelastung_monatsende_restschuld_am_monatsende_mit_zinsen():
    from types import SimpleNamespace as NS
    from app.services import darlehensplan as dp

    d = NS(id=1, art="annuitaet", laufzeit_beginn=date(2024, 1, 1), ursprungsbetrag=Decimal(100000), rate=Decimal(500),
           anfaengliche_tilgung=None, tilgungsfreie_monate=1, zinsmethode="30/360", erste_rate_am=date(2024, 2, 1),
           laufzeitende=None, zinssatz=3.0, end_zinsbindung=None, zinsperioden=[], ratenaenderungen=[], sondertilgungen=[],
           belastungen=[], auszahlungen=[], tilgungsplan=[], abgeloest_am=None, restschuld=None, zinsbelastung="monatsende")
    plan = dp.berechnen(d, bis=date(2024, 6, 30))
    z1 = plan.zeilen[0]
    assert (z1.zinsen, z1.tilgung, z1.restschuld) == (Decimal("241.67"), 0, Decimal("100000.00"))  # tilgungsfrei
    # Am Monatsletzten steht die Restschuld einschließlich der zugeschlagenen Zinsen:
    # 1 Tag auf 100.241,67 € (vor der Rate) und 29 Tage auf 100.000 €
    assert plan.restschuld_zum(date(2024, 2, 29), Decimal(100000), date(2024, 1, 1)) == Decimal("100250.02")
    assert plan.restschuld_zum(date(2024, 2, 28), Decimal(100000), date(2024, 1, 1)) == Decimal(100000)
    # Ohne die Einstellung: bisheriges Verhalten, keine Zuschläge
    d.zinsbelastung = None
    standard = dp.berechnen(d, bis=date(2024, 6, 30))
    assert standard.zuschlaege == [] and standard.zeilen[1].zinsen == Decimal("250.00")


# --- Ratentag Monatsletzter und act/act ---

def test_act_act_teilt_am_jahreswechsel():
    from app.services.darlehensplan import zinsfaktor
    assert tage_und_basis(date(2024, 1, 31), date(2024, 2, 29), "act/act") == (29, 366)
    assert tage_und_basis(date(2025, 1, 31), date(2025, 2, 28), "act/act") == (28, 365)
    assert zinsfaktor(date(2023, 12, 15), date(2024, 1, 15), "act/act") == Decimal(16) / 365 + Decimal(15) / 366


def test_ratentag_monatsletzter_mit_act_act(client):
    p = _plan(client, _darlehen(client, _objekt(client), laufzeit_beginn="2024-01-10", erste_rate_am="2024-01-31",
                                ratentag="monatsende", zinsmethode="act/act"))
    z = p["zeilen"]
    assert [x["datum"] for x in z[:4]] == ["2024-01-31", "2024-02-29", "2024-03-31", "2024-04-30"]
    assert z[0]["zinsen"] == round(100000 * 0.03 * 21 / 366, 2)
    assert z[1]["zinsen"] == round(z[0]["restschuld"] * 0.03 * 29 / 366, 2)
    assert z[2]["zinsen"] == round(z[1]["restschuld"] * 0.03 * 31 / 366, 2)


@pytest.mark.parametrize("extra", [
    {"ratentag": "monatsende", "zinsmethode": "act/365", "erste_rate_am": "2024-01-31"},
    {"zinsmethode": "30/360", "erste_rate_am": "2024-01-30"},
])
def test_rate_am_zuschlagstag_rechnet_wie_ohne_monatsende(client, extra):
    # Fällt die Rate auf den Zuschlagstag, wird zuerst zugeschlagen: gleicher Plan wie mit Zinsen je Rate
    o = _objekt(client)
    ohne = _plan(client, _darlehen(client, o, **extra))
    mit = _plan(client, _darlehen(client, o, zinsbelastung="monatsende", **extra))
    felder = ("datum", "zinsen", "tilgung", "restschuld")
    assert [[x[f] for f in felder] for x in mit["zeilen"]] == [[x[f] for f in felder] for x in ohne["zeilen"]]


# --- Review PR #14 ---

def _ns_darlehen(**kw):
    from types import SimpleNamespace as NS
    werte = dict(id=1, art="annuitaet", laufzeit_beginn=date(2024, 1, 1), ursprungsbetrag=Decimal(100000), rate=Decimal(500),
                 anfaengliche_tilgung=None, tilgungsfreie_monate=None, zinsmethode="30/360", erste_rate_am=date(2024, 2, 1),
                 laufzeitende=None, zinssatz=3.0, end_zinsbindung=None, zinsperioden=[], ratenaenderungen=[],
                 sondertilgungen=[], belastungen=[], auszahlungen=[], tilgungsplan=[], abgeloest_am=None, restschuld=None,
                 zinsbelastung="monatsende", ratentag=None)
    werte.update(kw)
    return NS(**werte)


def test_monatsende_zuschlag_am_stichtag_ueber_den_stichtagspfad():
    from app.services import darlehensplan as dp

    d = _ns_darlehen()
    voll = dp.berechnen(d).restschuld_zum(date(2024, 12, 30), Decimal(100000), date(2024, 1, 1))
    # berechnen(d, bis=stichtag) endet am Stichtag; der Zuschlag dieses Tages gehört dazu
    assert dp.stichtagssaldo(d, date(2024, 12, 30)) == voll
    assert dp.stichtagssaldo(d, date(2024, 12, 31)) == voll
    assert voll > dp.stichtagssaldo(d, date(2024, 12, 29))


def test_monatsende_mit_ratenaussetzung_und_sondertilgung_am_zuschlagstag():
    from types import SimpleNamespace as NS
    from app.services import darlehensplan as dp

    aussetzung = NS(id=1, ab=date(2024, 4, 1), bis=date(2024, 4, 30), art="ratenaussetzung", rate=None, gueltig_ab=date(2024, 4, 1))
    d = _ns_darlehen(ratenaenderungen=[aussetzung], sondertilgungen=[NS(id=1, datum=date(2024, 6, 30), betrag=Decimal(1000))])
    plan = dp.berechnen(d, bis=date(2024, 12, 31))
    april = next(z for z in plan.zeilen if z.datum == date(2024, 4, 1))
    assert april.art == "aussetzung" and not april.zahlung
    mai = next(z for z in plan.zeilen if z.datum == date(2024, 5, 1))
    # Nach der Aussetzung bezahlt die Rate genau einmal die Zinsen eines Monats (keine Doppelbuchung)
    assert mai.restschuld == april.restschuld - mai.tilgung
    # Saldo = Ursprung + ausgesetzte (zugeschlagene) Zinsen − Tilgungen einschließlich Sondertilgung
    assert plan.zeilen[-1].restschuld == Decimal(100000) + april.zinsen - sum(z.tilgung or 0 for z in plan.zeilen)
    juni = next(z for z in plan.zeilen if z.datum == date(2024, 6, 30))
    assert juni.art == "sondertilgung" and juni.tilgung == 1000


def test_act_act_im_plan_ueber_den_jahreswechsel():
    from app.services import darlehensplan as dp

    d = _ns_darlehen(zinsbelastung=None, zinsmethode="act/act", laufzeit_beginn=date(2024, 11, 15),
                     erste_rate_am=date(2024, 12, 15))
    z1, z2 = dp.berechnen(d, bis=date(2025, 2, 28)).zeilen[:2]
    assert z1.zinsen == (Decimal(100000) * 3 * 30 / 36600).quantize(Decimal("0.01"))
    erwartet = z1.restschuld * Decimal("0.03") * (Decimal(16) / 366 + Decimal(15) / 365)
    assert (z2.datum, z2.zinsen) == (date(2025, 1, 15), erwartet.quantize(Decimal("0.01")))
