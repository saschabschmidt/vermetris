"""Steueraufstellung für eine Einheit oder einen Erwerb, auch über mehrere Objekte."""
import io
import zipfile

import pytest

PFAD = "/steuer/aufstellung"
JAHR = 2025


def _post(client, pfad, daten, status=201):
    r = client.post(pfad, json=daten)
    assert r.status_code == status, r.text
    return r.json()


def _ausgabe(client, objekt, betrag, kategorie="versicherung", **daten):
    return _post(client, "/ausgaben", {"datum": f"{JAHR}-03-01", "bezahlt_am": f"{JAHR}-03-01", "immobilie_id": objekt,
                                       "positionen": [{"kategorie": kategorie, "betrag": betrag}], **daten})


def _a(client, status=200, **params):
    r = client.get(PFAD, params={"jahr": JAHR, **params})
    assert r.status_code == status, r.text
    return r.json()


def _posten(a):
    return {p["zeile"]: p["betrag"] for g in a["werbungskosten"] for p in g["posten"]}


@pytest.fixture
def haus(client):
    """Haus mit zwei Wohnungen aus zwei Käufen; zum zweiten Kauf gehört ein Stellplatz in einem anderen Objekt."""
    h = _post(client, "/immobilien/", {"name": "TEST-Haus", "adresse": "TEST-Weg 1"})["id"]
    s = _post(client, "/immobilien/", {"name": "TEST-Stellplätze", "adresse": "TEST-Weg 2"})["id"]

    def einheit(objekt, name, typ="Wohnung", **daten):
        return _post(client, "/einheiten/", {"immobilie_id": objekt, "typ": typ, "bezeichnung": name, **daten})["id"]

    w1 = einheit(h, "TEST-W1", flaeche=60, grundsteuer_aktenzeichen="TEST-AZ-1")
    w2 = einheit(h, "TEST-W2", flaeche=40, kaufpreisanteil=90000, grundsteuer_aktenzeichen="TEST-AZ-2")
    p = einheit(s, "TEST-P", typ="Stellplatz", kaufpreisanteil=10000, grundsteuer_aktenzeichen="TEST-AZ-3")
    k1 = _post(client, "/erwerbe", {"datum": "2020-01-01", "bezeichnung": "TEST-Kauf 1", "kaufpreis": 200000, "gebaeudeanteil": 80,
                                    "afa_satz": 2, "einheit_ids": [w1]})["id"]
    k2 = _post(client, "/erwerbe", {"datum": "2021-01-01", "bezeichnung": "TEST-Kauf 2", "kaufpreis": 100000, "gebaeudeanteil": 50,
                                    "afa_satz": 2, "einheit_ids": [w2, p]})["id"]
    return dict(h=h, s=s, w1=w1, w2=w2, p=p, k1=k1, k2=k2)


def _darlehen(client, objekt, **daten):
    return _post(client, "/finanzierung/darlehen", {"immobilie_id": objekt, "kreditgeber": "TEST-Bank", "ursprungsbetrag": 100000,
                                                    "restschuld": 90000, **daten})["id"]


def test_einheit_direkte_und_gemeinsame_kosten(client, haus):
    _ausgabe(client, haus["h"], 1000)
    _ausgabe(client, haus["h"], 300, einheit_id=haus["w2"])
    a1, a2 = _a(client, einheit_id=haus["w1"]), _a(client, einheit_id=haus["w2"])
    assert a1["werbungskosten_summe"] == 600 and a1["afa_summe"] == 3200
    assert a2["werbungskosten_summe"] == 700 and a2["afa_summe"] == 900  # 90 % des zweiten Kaufs
    assert a1["name"] == "TEST-W1 · TEST-Haus" and a1["adresse"] == "TEST-Weg 1" and a1["auswahl_einheiten"] == ["TEST-W1"]
    assert a1["anteil_gemeinsame_kosten"] == 0.6 and a1["schluessel"] == "flaeche"
    assert any("60,00 %" in h for h in a1["hinweise"])
    gesamt = _a(client, immobilie_id=haus["h"])
    assert gesamt["ergebnis"] == a1["ergebnis"] + a2["ergebnis"]


def test_ohne_gemeinsame_kosten_kein_hinweis_zum_schluessel(client, haus):
    _ausgabe(client, haus["h"], 300, einheit_id=haus["w1"])
    assert not any("ohne Einheitsbezug" in h for h in _a(client, einheit_id=haus["w1"])["hinweise"])


def test_erwerb_ueber_zwei_objekte(client, haus):
    _ausgabe(client, haus["h"], 1000)
    _ausgabe(client, haus["s"], 50)
    a = _a(client, erwerb_id=haus["k2"])
    assert a["name"] == "TEST-Kauf 2 · 01.01.2021" and [o["name"] for o in a["objekte"]] == ["TEST-Haus", "TEST-Stellplätze"]
    assert a["adresse"] == "TEST-Weg 1; TEST-Weg 2"
    assert a["werbungskosten_summe"] == 450 and a["afa_summe"] == 1000 and len(a["afa"]) == 1
    assert a["afa"][0]["anteil_objekt"] == 1
    assert [z["aktenzeichen"] for z in a["aktenzeichen"]] == ["TEST-AZ-2", "TEST-AZ-3"]
    assert any("verschiedene Aktenzeichen" in h for h in a["hinweise"])


@pytest.mark.parametrize("bezug", ["einheiten", "erwerb"])
def test_zinsen_gehoeren_zur_finanzierten_einheit(client, haus, bezug):
    """Zinsen ohne Einheit an der Ausgabe folgen dem Darlehen, nicht der Wohnfläche des Hauses."""
    d = _darlehen(client, haus["h"], **({"einheit_ids": [haus["w1"]]} if bezug == "einheiten" else {"erwerb_id": haus["k1"]}))
    _ausgabe(client, haus["h"], 500, kategorie="schuldzinsen", darlehen_id=d)
    assert _a(client, einheit_id=haus["w1"])["werbungskosten_summe"] == 500
    assert _a(client, einheit_id=haus["w2"])["werbungskosten_summe"] == 0
    assert _a(client, erwerb_id=haus["k1"])["werbungskosten_summe"] == 500
    # Auch je Aktenzeichen
    assert _a(client, aktenzeichen="TEST-AZ-1")["werbungskosten_summe"] == 500
    assert _a(client, aktenzeichen="TEST-AZ-2")["werbungskosten_summe"] == 0


def test_zinsen_des_ganzen_hauses_nach_schluessel(client, haus):
    d = _darlehen(client, haus["h"])
    _ausgabe(client, haus["h"], 500, kategorie="schuldzinsen", darlehen_id=d)
    assert _a(client, einheit_id=haus["w1"])["werbungskosten_summe"] == 300


def test_offene_zinsen_nur_bei_der_finanzierten_einheit(client, haus):
    _darlehen(client, haus["h"], einheit_ids=[haus["w1"]], zinssatz=3, art="annuitaet", rate=400, laufzeit_beginn=f"{JAHR}-01-01")
    offen = "noch nicht als Ausgabe übernommen"
    assert any(offen in h for h in _a(client, einheit_id=haus["w1"])["hinweise"])
    assert not any(offen in h for h in _a(client, einheit_id=haus["w2"])["hinweise"])


def test_stellplatz_ohne_flaeche_haelt_aufteilung_nicht_auf(client, haus):
    p = _post(client, "/einheiten/", {"immobilie_id": haus["h"], "typ": "Stellplatz", "bezeichnung": "TEST-Hof"})["id"]
    _ausgabe(client, haus["h"], 1000)
    assert _a(client, einheit_id=haus["w1"])["werbungskosten_summe"] == 600
    assert _a(client, einheit_id=p)["werbungskosten_summe"] == 0


def test_hinweis_auf_weitere_einheiten_des_aktenzeichens(client, haus):
    client.patch(f"/einheiten/{haus['p']}", json={"grundsteuer_aktenzeichen": "TEST-AZ-1"})
    a = _a(client, einheit_id=haus["w1"])
    assert any("Zum Aktenzeichen TEST-AZ-1 gehören auch TEST-P („TEST-Stellplätze“)" in h for h in a["hinweise"])


def test_eigentuemeranteil_der_einheit(client, haus):
    e = _post(client, "/eigentum/eigentuemer", {"name": "TEST-Eigentümer"}, 200)["id"]
    f = _post(client, "/eigentum/eigentuemer", {"name": "TEST-Eigentümerin"}, 200)["id"]
    for einheit, person in ((haus["w1"], e), (haus["w2"], f)):
        _post(client, "/eigentum/anteile", {"einheit_ids": [einheit], "eigentuemer_id": person, "anteil": "1/1", "gueltig_ab": "2020-01-01"})
    _ausgabe(client, haus["h"], 300, einheit_id=haus["w1"])
    assert _a(client, einheit_id=haus["w1"])["eigentuemer_ids"] == [e]
    a = _a(client, einheit_id=haus["w1"], eigentuemer_id=e)
    assert a["werbungskosten_summe"] == 300 and "Anteil TEST-Eigentümer" in a["name"]
    _a(client, status=422, einheit_id=haus["w1"], eigentuemer_id=f)


def test_unzulaessige_auswahl(client, haus):
    _a(client, status=422)
    _a(client, status=422, einheit_id=haus["w1"], erwerb_id=haus["k1"])
    _a(client, status=422, einheit_id=haus["w1"], immobilie_id=haus["h"])
    _a(client, status=404, einheit_id=99999)
    _a(client, status=404, erwerb_id=99999)
    leer = _post(client, "/erwerbe", {"datum": "2024-01-01", "kaufpreis": 1000, "einheit_ids": []})["id"]
    assert "keine Einheit" in _a(client, status=422, erwerb_id=leer)["detail"]


def test_exporte_und_uebergabepaket(client, haus):
    _ausgabe(client, haus["h"], 1000)
    for auswahl in ({"einheit_id": haus["w1"]}, {"erwerb_id": haus["k2"]}):
        for pfad in (PFAD + "/csv", PFAD + "/pdf", "/steuer/anlage-v/pdf"):
            assert client.get(pfad, params={"jahr": JAHR, **auswahl}).status_code == 200
        r = client.get("/steuer/paket.zip", params={"jahr": JAHR, **auswahl})
        assert r.status_code == 200, r.text
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            name = next(n for n in z.namelist() if n.endswith("einzelposten.csv"))
            assert ("600,00" if "einheit_id" in auswahl else "400,00") in z.read(name).decode("utf-8-sig")
