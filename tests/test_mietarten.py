"""Mietarten (23.11.2026): Indexmiete (§ 557b BGB), Staffelmiete (§ 557a BGB), Nebenkostenart, Indexwerte."""
from datetime import date, timedelta

import pytest

from app.models import Einheit, Immobilie, Mieter


@pytest.fixture()
def stamm(db_session):
    immo = Immobilie(name="Indexhaus", adresse="Weg 3", bundesland="NW")
    db_session.add(immo)
    db_session.commit()
    w = Einheit(immobilie_id=immo.id, typ="Wohnung", bezeichnung="WE 1")
    w2 = Einheit(immobilie_id=immo.id, typ="Wohnung", bezeichnung="WE 2")
    m = Mieter(vorname="Ina", nachname="Index")
    db_session.add_all([w, w2, m])
    db_session.commit()
    return {"e1": w.id, "e2": w2.id, "mieter_id": m.id}


def _vertrag(client, einheit, mieter, **extra):
    r = client.post("/miete/vertraege", json={"einheit_id": einheit, "mieter_id": mieter, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def test_standard_bleibt_standard(client, stamm):
    v = _vertrag(client, stamm["e1"], stamm["mieter_id"], startdatum="2025-01-01", erste_kondition={"kaltmiete": 700})
    assert (v["mietart"], v["nebenkosten_art"]) == ("standard", "vorauszahlung")
    m = client.get(f"/miete/vertraege/{v['id']}/mietart").json()
    assert m["wohnraum"] is True and m["hinweise"] == []


def test_indexmiete_vorschlag_und_anpassung(client, stamm):
    v = _vertrag(client, stamm["e1"], stamm["mieter_id"], startdatum="2024-01-01", erste_kondition={"kaltmiete": 1000, "nk_vorauszahlung": 200},
                 mietart="index", index_basis_monat="2023-11-15", index_basis_wert=117.8, index_basisjahr=2020,
                 abschluss_am="2023-12-20")
    assert v["index_basis_monat"] == "2023-11-01"
    vs = client.get(f"/miete/vertraege/{v['id']}/indexanpassung/vorschlag", params={"zugang": "2025-10-15"}).json()
    assert vs["moeglich"] is False and any("Kein Indexwert" in h for h in vs["hinweise"])
    assert client.put("/index/vpi/2025-09-01", json={"wert": 122.6}).json()["quelle"] == "manuell"
    assert client.put("/index/vpi/2099-01-01", json={"wert": 130}).status_code == 422
    vs = client.get(f"/miete/vertraege/{v['id']}/indexanpassung/vorschlag", params={"zugang": "2025-10-15"}).json()
    assert vs["moeglich"] is True and vs["wirksam_ab"] == "2025-12-01"
    assert (vs["miete_alt"], vs["miete_neu"], vs["differenz"], vs["prozent"]) == (1000.0, 1040.75, 40.75, 4.07)
    assert "117,8" in vs["erklaerung_text"] and "122,6" in vs["erklaerung_text"] and "40,75 €" in vs["erklaerung_text"]
    assert any("Mietrechtsreform 2026" in h for h in vs["hinweise"])
    r = client.post(f"/miete/vertraege/{v['id']}/indexanpassungen", json={"zugang_am": "2025-10-15"})
    assert r.status_code == 201, r.text
    a = r.json()
    assert (a["wirksam_ab"], a["miete_neu"], a["index_neu_monat"]) == ("2025-12-01", 1040.75, "2025-09-01")
    k = client.get(f"/miete/vertraege/{v['id']}/konditionen").json()
    assert [(x["gueltig_ab"], x["gueltig_bis"], x["kaltmiete"], x["nk_vorauszahlung"]) for x in k] == \
        [("2024-01-01", "2025-11-30", 1000.0, 200.0), ("2025-12-01", None, 1040.75, 200.0)]
    # Sperrjahr: nächste Anpassung frühestens zum 01.12.2026, Erklärung ab 01.10.2026
    client.put("/index/vpi/2025-12-01", json={"wert": 124.0})
    vs = client.get(f"/miete/vertraege/{v['id']}/indexanpassung/vorschlag", params={"zugang": "2026-01-10"}).json()
    assert vs["moeglich"] is False and vs["fruehestens_wirksam"] == "2026-12-01" and vs["fruehester_zugang"] == "2026-10-01"
    assert client.post(f"/miete/vertraege/{v['id']}/indexanpassungen", json={"zugang_am": "2026-01-10"}).status_code == 422
    vs = client.get(f"/miete/vertraege/{v['id']}/indexanpassung/vorschlag", params={"zugang": "2026-10-02"}).json()
    assert vs["moeglich"] is True and vs["index_alt_wert"] == 122.6 and vs["miete_alt"] == 1040.75
    m = client.get(f"/miete/vertraege/{v['id']}/mietart").json()
    assert len(m["anpassungen"]) == 1 and m["hinweise"] == []


def test_indexmiete_ohne_basis_hinweis(client, stamm):
    v = _vertrag(client, stamm["e1"], stamm["mieter_id"], startdatum="2024-01-01", erste_kondition={"kaltmiete": 900}, mietart="index")
    m = client.get(f"/miete/vertraege/{v['id']}/mietart").json()
    assert any("Ausgangsindex" in h for h in m["hinweise"])


def test_staffelmiete(client, stamm):
    v = _vertrag(client, stamm["e1"], stamm["mieter_id"], startdatum="2025-01-01", erste_kondition={"kaltmiete": 800, "nk_vorauszahlung": 150},
                 mietart="staffel")
    m = client.get(f"/miete/vertraege/{v['id']}/mietart").json()
    assert any("noch keine Staffeln" in h for h in m["hinweise"])
    zu_kurz = client.post(f"/miete/vertraege/{v['id']}/staffeln", json={"staffeln": [{"ab": "2026-01-01", "kaltmiete": 850}, {"ab": "2026-06-01", "kaltmiete": 900}]})
    assert zu_kurz.status_code == 422 and "mindestens ein Jahr" in zu_kurz.json()["detail"]
    assert len(client.get(f"/miete/vertraege/{v['id']}/konditionen").json()) == 1  # nichts halb angelegt
    r = client.post(f"/miete/vertraege/{v['id']}/staffeln", json={"staffeln": [{"ab": "2026-01-01", "kaltmiete": 850}, {"ab": "2027-01-01", "kaltmiete": 900}]})
    assert r.status_code == 201, r.text
    assert [(x["ab"], x["kaltmiete"]) for x in r.json()["kaltmieten"]] == [("2025-01-01", 800.0), ("2026-01-01", 850.0), ("2027-01-01", 900.0)]
    assert r.json()["hinweise"] == []
    k = client.get(f"/miete/vertraege/{v['id']}/konditionen").json()
    assert all(x["nk_vorauszahlung"] == 150.0 for x in k)
    standard = _vertrag(client, stamm["e2"], stamm["mieter_id"], startdatum="2025-01-01", erste_kondition={"kaltmiete": 500})
    assert client.post(f"/miete/vertraege/{standard['id']}/staffeln", json={"staffeln": [{"ab": "2026-01-01", "kaltmiete": 550}]}).status_code == 422


def test_nebenkostenart(client, stamm):
    v = _vertrag(client, stamm["e1"], stamm["mieter_id"], startdatum="2025-01-01", erste_kondition={"kaltmiete": 700, "nk_vorauszahlung": 100},
                 nebenkosten_art="pauschale")
    m = client.get(f"/miete/vertraege/{v['id']}/mietart").json()
    assert m["nebenkosten_art"] == "pauschale" and any("Heizkostenverordnung" in h for h in m["hinweise"])
    v = client.patch(f"/miete/vertraege/{v['id']}", json={"nebenkosten_art": "vorauszahlung"}).json()
    assert v["nebenkosten_art"] == "vorauszahlung"


def test_vpi_mehrere_und_faellig(client, stamm):
    r = client.post("/index/vpi", json=[{"monat": "2025-01-01", "wert": 120.3}, {"monat": "2025-02-01", "wert": 120.8, "basisjahr": 2020}])
    assert r.status_code == 200 and len(r.json()) == 2
    client.put("/index/vpi/2025-02-01", json={"wert": 120.9})  # Korrektur
    werte = {x["monat"]: x["wert"] for x in client.get("/index/vpi").json()}
    assert werte == {"2025-01-01": 120.3, "2025-02-01": 120.9}
    v = _vertrag(client, stamm["e1"], stamm["mieter_id"], startdatum="2023-01-01", erste_kondition={"kaltmiete": 1000},
                 mietart="index", index_basis_monat="2022-10-01", index_basis_wert=110.0, index_basisjahr=2020)
    f = client.get("/miete/indexanpassungen/faellig").json()
    assert [x["mietvertrag_id"] for x in f] == [v["id"]] and f[0]["moeglich"] is True and f[0]["miete_neu"] == 1099.09

    # Gekündigt: nach dem Wirksamwerden noch gelistet, davor oder bereits beendet nicht (Vertragsende nicht gesetzt)
    wirksam = date.fromisoformat(f[0]["wirksam_ab"])
    for termin, gelistet in ((wirksam, True), (wirksam - timedelta(days=1), False), (date.today() - timedelta(days=1), False)):
        r = client.patch(f"/miete/vertraege/{v['id']}", json={"kuendigung_zum": termin.isoformat(), "kuendigung_durch": "mieter"})
        assert r.status_code == 200, r.text
        ids = [x["mietvertrag_id"] for x in client.get("/miete/indexanpassungen/faellig").json()]
        assert (v["id"] in ids) is gelistet, termin


@pytest.fixture
def altvertrag(client, stamm):
    vertrag = _vertrag(
        client, stamm["e1"], stamm["mieter_id"], startdatum="2021-01-01",
        erste_kondition={"kaltmiete": 1000, "nk_vorauszahlung": 200, "stellplatzmiete": 50},
        mietart="index", index_basis_monat="2020-10-01", index_basis_wert=105.5, index_basisjahr=2015,
        abschluss_am="2020-12-01",
    )
    return f"/miete/vertraege/{vertrag['id']}"


@pytest.fixture
def nachtrag():
    return {
        "wirksam_ab": "2022-11-01", "basisjahr": 2015,
        "index_alt_monat": "2020-10-01", "index_alt_wert": "105.50",
        "index_neu_monat": "2022-08-01", "index_neu_wert": "110.20",
        "miete_alt": "1000.00", "miete_neu": "1044.50",
    }


def test_historie_und_folgeanpassung_auf_neuem_basisjahr(client, altvertrag, nachtrag):
    historisch = f"{altvertrag}/indexanpassungen/historisch"
    vorschlag = f"{altvertrag}/indexanpassung/vorschlag"
    # Die neue Reihe enthält den Vertragsmonat und den Monat des neuen Vorschlags.
    # Der Indexmonat der letzten Anpassung fehlt zunächst auf der neuen Basis.
    assert client.put("/index/vpi/2020-10-01", json={"wert": 100, "basisjahr": 2020}).status_code == 200
    assert client.put("/index/vpi/2023-10-01", json={"wert": 112, "basisjahr": 2020}).status_code == 200
    r = client.post(f"{historisch}/vorschau", json=nachtrag)
    assert r.status_code == 200, r.text
    assert r.json()["aktion"] == "anlegen" and r.json()["miete_berechnet"] == 1044.55
    assert client.get(f"{altvertrag}/mietart").json()["anpassungen"] == []

    r = client.post(historisch, json=nachtrag)
    assert r.status_code == 200, r.text
    alt = r.json()
    assert alt["historisch"] and alt["zugang_am"] is None
    assert (alt["basisjahr"], alt["index_alt_wert"], alt["index_neu_wert"], alt["miete_neu"]) == (2015, 105.5, 110.2, 1044.50)
    assert client.post(historisch, json=nachtrag).status_code == 409
    konditionen = client.get(f"{altvertrag}/konditionen").json()
    assert [(k["gueltig_ab"], k["gueltig_bis"], k["kaltmiete"], k["nk_vorauszahlung"], k["stellplatzmiete"]) for k in konditionen] == [
        ("2021-01-01", "2022-10-31", 1000, 200, 50),
        ("2022-11-01", None, 1044.50, 200, 50),
    ]

    zugang = {"zugang": "2023-11-20"}
    v = client.get(vorschlag, params=zugang).json()
    assert v["moeglich"] is False
    assert any("08/2022 auf Basis 2020" in hinweis for hinweis in v["hinweise"])
    assert client.put("/index/vpi/2022-08-01", json={"wert": 104.6, "basisjahr": 2020}).status_code == 200
    assert client.put("/index/vpi/2022-08-01", json={"wert": 110.2, "basisjahr": 2015}).status_code == 200
    v = client.get(vorschlag, params=zugang).json()
    assert v["moeglich"] is True
    assert (v["basisjahr"], v["index_alt_monat"], v["index_alt_wert"]) == (2020, "2022-08-01", 104.6)
    assert (v["miete_alt"], v["miete_neu"]) == (1044.50, 1118.39)
    r = client.post(f"{altvertrag}/indexanpassungen", json={"zugang_am": zugang["zugang"]})
    assert r.status_code == 201, r.text
    assert (r.json()["basisjahr"], r.json()["miete_neu"], r.json()["historisch"]) == (2020, 1118.39, False)

    assert client.put("/index/vpi/2024-10-01", json={"wert": 114, "basisjahr": 2020}).status_code == 200
    v = client.get(vorschlag, params={"zugang": "2024-11-20"}).json()
    assert v["moeglich"] is True
    assert (v["index_alt_monat"], v["index_alt_wert"], v["miete_alt"], v["miete_neu"]) == (
        "2023-10-01", 112, 1118.39, 1138.36,
    )
    assert client.get(f"{altvertrag}/mietart").json()["anpassungen"][0] == alt


def test_historie_berichtigen_und_vorhandene_kondition_verknuepfen(client, altvertrag, nachtrag):
    historisch = f"{altvertrag}/indexanpassungen/historisch"
    for monat, wert in (("2020-10-01", 100), ("2022-08-01", 104.6)):
        assert client.put(f"/index/vpi/{monat}", json={"wert": wert, "basisjahr": 2020}).status_code == 200
    r = client.post(f"{altvertrag}/indexanpassungen", json={"zugang_am": "2022-09-20"})
    assert r.status_code == 201, r.text
    alt = r.json()
    assert alt["miete_neu"] == 1046

    daten = {**nachtrag, "anpassung_id": alt["id"], "erwartete_aktion": "aendern"}
    r = client.post(historisch, json=daten)
    assert r.status_code == 200, r.text
    assert (r.json()["id"], r.json()["kondition_id"], r.json()["historisch"]) == (alt["id"], alt["kondition_id"], True)
    vorschau = client.post(f"{historisch}/vorschau", json=daten).json()
    assert vorschau["aktion"] == "verknuepfen"
    assert client.post(historisch, json=daten).status_code == 409  # Veraltete Vorschau
    assert client.post(historisch, json={**daten, "erwartete_aktion": "verknuepfen"}).status_code == 200
    assert len(client.get(f"{altvertrag}/mietart").json()["anpassungen"]) == 1
    konditionen = client.get(f"{altvertrag}/konditionen").json()
    assert len(konditionen) == 2 and konditionen[-1]["kaltmiete"] == 1044.50


def test_historie_vor_einer_spaeteren_anpassung(client, altvertrag, nachtrag):
    historisch = f"{altvertrag}/indexanpassungen/historisch"
    spaeter = {
        **nachtrag, "wirksam_ab": "2025-01-01", "index_alt_monat": "2022-08-01", "index_alt_wert": 104.6,
        "index_neu_monat": "2024-10-01", "index_neu_wert": 114, "basisjahr": 2020,
        "miete_alt": 1044.50, "miete_neu": 1138.42,
    }
    r = client.post(historisch, json=spaeter)
    assert r.status_code == 200, r.text
    spaetere_anpassung = r.json()
    r = client.post(f"{historisch}/vorschau", json=nachtrag)
    assert r.status_code == 200, r.text
    assert r.json()["aktion"] == "anlegen" and r.json()["gueltig_bis"] == "2024-12-31"
    assert client.post(historisch, json=nachtrag).status_code == 200
    assert client.get(f"{altvertrag}/mietart").json()["anpassungen"][-1] == spaetere_anpassung
    assert client.put("/index/vpi/2022-08-01", json={"wert": 104.6}).status_code == 200
    assert client.put("/index/vpi/2023-10-01", json={"wert": 112}).status_code == 200
    v = client.get(f"{altvertrag}/indexanpassung/vorschlag", params={"zugang": "2023-11-20"}).json()
    assert (v["moeglich"], v["index_alt_monat"], v["miete_alt"], v["miete_neu"]) == (True, "2022-08-01", 1044.50, 1118.39)


def test_historie_mit_zugeordneter_forderung_dokumentieren(client, altvertrag, nachtrag):
    historisch = f"{altvertrag}/indexanpassungen/historisch"
    konto = f"{altvertrag}/mietkonto"
    r = client.post("/miete/zahlungen", json={
        "mietvertrag_id": int(altvertrag.rsplit("/", 1)[-1]), "datum": "2022-11-03", "betrag": 200,
    })
    assert r.status_code == 201, r.text
    zahlung = r.json()["id"]
    forderung = next(f for f in client.get(konto).json()["forderungen"]
                     if f["monat"] == "2022-11-01" and f["typ"] == "nk_vorauszahlung")
    r = client.post(f"/miete/zahlungen/{zahlung}/zuordnungen", json=[{"forderung_id": forderung["id"], "betrag": 200}])
    assert r.status_code == 201, r.text
    vorher = client.get(konto).json()

    r = client.post(f"{altvertrag}/indexanpassungen", json={
        "zugang_am": "2022-09-20", "basisjahr": 2015, "index_monat": "2022-08-01", "index_neu_wert": "110.2",
    })
    assert r.status_code == 422 and "zugeordnete Forderungen" in r.json()["detail"]
    assert client.post(f"{historisch}/vorschau", json=nachtrag).json()["aktion"] == "dokumentieren"
    r = client.post(historisch, json=nachtrag)
    assert r.status_code == 200, r.text
    assert r.json()["kondition_id"] is None and r.json()["miete_neu"] == 1044.50
    assert len(client.get(f"{altvertrag}/konditionen").json()) == 1
    danach = client.get(konto).json()
    assert (danach["forderungen"], danach["zahlungen"], danach["summen"]) == (
        vorher["forderungen"], vorher["zahlungen"], vorher["summen"],
    )
    assert any("Historische Indexanpassung ab 01.11.2022" in h for h in danach["hinweise"])

    assert client.put("/index/vpi/2022-08-01", json={"wert": 104.6}).status_code == 200
    assert client.put("/index/vpi/2023-10-01", json={"wert": 112}).status_code == 200
    v = client.get(f"{altvertrag}/indexanpassung/vorschlag", params={"zugang": "2023-11-20"}).json()
    assert v["moeglich"] is False
    assert any("weicht von der geltenden Mietkondition ab" in h for h in v["hinweise"])


def test_basisjahr_waehlen_oder_indexwerte_eingeben(client, altvertrag):
    for basisjahr, wert in ((2015, 110.2), (2020, 104.6)):
        assert client.put("/index/vpi/2022-08-01", json={"basisjahr": basisjahr, "wert": wert}).status_code == 200
    assert client.put("/index/vpi/2020-10-01", json={"basisjahr": 2020, "wert": 100}).status_code == 200
    pfad = f"{altvertrag}/indexanpassung/vorschlag"
    daten = {"zugang": "2022-09-20", "index_monat": "2022-08-01"}
    for basisjahr, erwartet in ((2015, 1044.55), (2020, 1046)):
        r = client.get(pfad, params={**daten, "basisjahr": basisjahr})
        assert r.status_code == 200, r.text
        assert (r.json()["moeglich"], r.json()["basisjahr"], r.json()["miete_neu"]) == (True, basisjahr, erwartet)

    r = client.get(pfad, params={**daten, "basisjahr": 2010})
    assert r.status_code == 200, r.text
    assert (r.json()["moeglich"], r.json()["index_alt_wert"], r.json()["index_neu_wert"]) == (False, None, None)
    r = client.get(pfad, params={**daten, "index_alt_wert": "110.00"})
    assert r.json()["moeglich"] is False and any("das Basisjahr angeben" in h for h in r.json()["hinweise"])
    manuell = {"basisjahr": 2010, "index_alt_wert": "110.00", "index_neu_wert": "115.00", "index_monat": "2022-08-01"}
    r = client.get(pfad, params={**daten, **manuell})
    assert r.status_code == 200, r.text
    assert (r.json()["moeglich"], r.json()["basisjahr"], r.json()["miete_neu"]) == (True, 2010, 1045.45)
    r = client.get(pfad, params={**daten, **manuell, "index_monat": "2022-09-01"})
    assert r.json()["moeglich"] is False and any("noch nicht veröffentlicht" in h for h in r.json()["hinweise"])
    r = client.post(f"{altvertrag}/indexanpassungen", json={**manuell, "zugang_am": daten["zugang"]})
    assert r.status_code == 201, r.text
    assert (r.json()["basisjahr"], r.json()["index_neu_wert"], r.json()["miete_neu"]) == (2010, 115, 1045.45)
    assert client.get("/index/vpi", params={"basisjahr": 2010}).json() == []


def test_abrunden_und_teilanpassung_in_vorschlag_erklaerung_und_kondition(client, altvertrag):
    assert client.put("/index/vpi/2020-10-01", json={"wert": 100}).status_code == 200
    assert client.put("/index/vpi/2022-08-01", json={"wert": 141.16}).status_code == 200
    zugang = "2022-09-20"
    vorschlag = f"{altvertrag}/indexanpassung/vorschlag"
    speichern = f"{altvertrag}/indexanpassungen"
    v = client.get(vorschlag, params={"zugang": zugang, "abrunden": True}).json()
    assert (v["moeglich"], v["miete_berechnet"], v["miete_neu"], v["differenz"]) == (True, 1411.60, 1411, 411)
    assert "1.411,00 €" in v["erklaerung_text"]
    v = client.get(vorschlag, params={"zugang": zugang, "abrunden": True, "miete_neu": "1400.50"}).json()
    assert (v["moeglich"], v["miete_berechnet"], v["miete_neu"], v["differenz"]) == (True, 1411.60, 1400, 400)
    assert "Die geltend gemachte Änderung beträgt 400,00 €" in v["erklaerung_text"]
    assert "41,16 %" in v["erklaerung_text"]  # Indexänderung bleibt die tatsächliche Prozentänderung.
    assert client.post(speichern, json={"zugang_am": zugang, "miete_neu": 1500}).status_code == 422
    assert client.post(speichern, json={"zugang_am": zugang, "miete_neu": 999}).status_code == 422
    assert client.post(speichern, json={"zugang_am": zugang, "miete_neu": 1400, "erwartet_miete_alt": 1100}).status_code == 409
    r = client.post(speichern, json={"zugang_am": zugang, "abrunden": True, "miete_neu": "1400.50"})
    assert r.status_code == 201, r.text
    assert (r.json()["miete_neu"], r.json()["index_neu_wert"]) == (1400, 141.16)
    assert client.get(f"{altvertrag}/konditionen").json()[-1]["kaltmiete"] == 1400

    assert client.put("/index/vpi/2023-10-01", json={"wert": 145.0}).status_code == 200
    v = client.get(vorschlag, params={"zugang": "2023-11-20"}).json()
    assert (v["miete_alt"], v["index_alt_wert"], v["miete_neu"]) == (1400, 141.16, 1438.08)


def test_historischer_nachtrag_mit_datenbankwerten_und_abrundung(client, altvertrag, nachtrag):
    assert client.put("/index/vpi/2020-10-01", json={"wert": 100}).status_code == 200
    assert client.put("/index/vpi/2022-08-01", json={"wert": 104.63}).status_code == 200
    r = client.get(f"{altvertrag}/indexanpassung/bezug", params={"wirksam_ab": nachtrag["wirksam_ab"], "basisjahr": 2020})
    assert r.status_code == 200, r.text
    assert r.json() == {"basisjahr": 2020, "index_alt_monat": "2020-10-01", "index_alt_wert": 100, "miete_alt": 1000}
    daten = {**nachtrag, "basisjahr": 2020, "index_alt_wert": 100, "index_neu_wert": 104.63, "miete_neu": None, "abrunden": True}
    r = client.post(f"{altvertrag}/indexanpassungen/historisch/vorschau", json=daten)
    assert r.status_code == 200, r.text
    assert (r.json()["miete_berechnet"], r.json()["miete_neu"]) == (1046.30, 1046)
    r = client.post(f"{altvertrag}/indexanpassungen/historisch", json=daten)
    assert r.status_code == 200, r.text
    assert (r.json()["miete_neu"], r.json()["historisch"]) == (1046, True)
