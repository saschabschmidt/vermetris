"""Erstattete Kosten und Gutschriften im Bankabgleich mit erfundenen Daten."""
from decimal import Decimal
from types import SimpleNamespace

from app.services.datev import _ausgabenanteile
from test_betriebskosten import _bankumsatz, _daten, stamm  # noqa: F401
from test_mahnwesen_abgleich import _akte, _posten

KOSTEN = {"bezeichnung": "Vorschuss Gerichtsvollzieher", "betrag": "100.00", "entstanden_am": "2026-06-10",
          "kostenart": "auslagen"}


def _vollstreckung(client, vid):
    vorgang, stufe = _akte(client, vid, art="vollstreckungsbescheid", tag="2026-05-31")
    hf = _posten(client, stufe, "Test-Hauptforderung", 500)
    massnahme = _daten(client.post(vorgang + "/vollstreckung", json={
        "art": "gerichtsvollzieher", "beantragt_am": "2026-06-05", "stelle": "Testgerichtsvollzieher",
    }), 201)
    kosten = _daten(client.post(f"/mahnwesen/vollstreckung/{massnahme['id']}/kosten", json=KOSTEN), 201)
    return vorgang, hf, kosten


def _anrechnung(client, vorgang):
    a = _daten(client.get(vorgang + "/forderungsaufstellung", params={"stichtag": "2026-07-31"}))
    ereignis = next(e for e in a["berichtigt"]["ereignisse"] if e["zahlung_id"] is not None)
    return {k: Decimal(b) for k, b in ereignis["anrechnung"].items()}, a


def test_erstatteter_vorschuss_als_gutschrift_mit_bankeingang(client, stamm):
    _, vid = stamm
    vorgang, hf, kosten = _vollstreckung(client, vid)
    pfad = f"/mahnwesen/vollstreckung/kosten/{kosten['id']}"
    ausgang, konto = _bankumsatz(client, "2026-06-10", -100)
    eingang, _ = _bankumsatz(client, "2026-07-02", 60, konto)
    _daten(client.post(pfad + "/ausgabe", json={"bankumsatz_id": ausgang}), 201)
    _daten(client.post(vorgang + "/zahlungen", json={"datum": "2026-06-20", "betrag": 100}), 201)
    kostenkonto, hfkonto = f"vollstreckungskosten_{kosten['id']}", f"posten_{hf['id']}"
    assert _anrechnung(client, vorgang)[0] == {kostenkonto: 100}

    assert [u["id"] for u in _daten(client.get("/mahnwesen/ausgabe-bankumsaetze", params={
        "betrag": "60.00", "datum": "2026-07-01", "eingang": True,
    }))] == [eingang]
    assert client.put(pfad + "/erstattung", json={
        "erstattet_am": "2026-06-01", "erstattet_betrag": 60,
    }).status_code == 422  # vor dem Entstehen
    assert client.put(pfad + "/erstattung", json={
        "erstattet_am": "2026-07-01", "erstattet_betrag": 120,
    }).status_code == 422  # mehr als die Kosten
    assert client.put(pfad + "/erstattung", json={
        "erstattet_am": "2026-07-01", "erstattet_betrag": 60, "gutschrift": "anlegen", "bankumsatz_id": ausgang,
    }).status_code == 422  # Ausgang statt Eingang
    daten = _daten(client.put(pfad + "/erstattung", json={
        "erstattet_am": "2026-07-01", "erstattet_betrag": 60, "gutschrift": "anlegen", "bankumsatz_id": eingang,
    }))
    assert Decimal(daten["erstattet_betrag"]) == 60 and daten["erstattet_am"] == "2026-07-01"
    assert Decimal(daten["erstattung_ausgabe"]["betrag"]) == -60
    gutschrift = _daten(client.get(f"/ausgaben/{daten['erstattung_ausgabe_id']}"))
    # Lieferant wie bei der Vorschuss-Ausgabe, Zahlungstag aus dem Bankumsatz
    assert (gutschrift["bezahlt_am"], gutschrift["lieferant"]) == ("2026-07-02", "Gerichtsvollzieher")
    assert [p["kategorie"] for p in gutschrift["positionen"]] == ["rechtsverfolgung"]
    umsatz = _daten(client.get(f"/bankumsaetze/{eingang}"))
    assert umsatz["status"] == "zugeordnet"
    assert umsatz["zuordnungen"][0]["ausgabe_id"] == gutschrift["id"]

    # Die tatsächlichen Kosten sind 40 €, die Zahlung tilgt den Rest der Forderung.
    anrechnung, a = _anrechnung(client, vorgang)
    assert anrechnung == {kostenkonto: 40, hfkonto: 60}
    assert any("60,00 € erstattet am 01.07.2026" in h for h in a["hinweise"])
    assert client.put(pfad + "/erstattung", json={
        "erstattet_am": "2026-07-01", "erstattet_betrag": 60, "gutschrift": "anlegen",
    }).status_code == 409
    kandidaten = _daten(client.get(vorgang + "/ausgabe-kandidaten", params={"gutschriften": True}))
    assert [(k["id"], k["im_vorgang_verknuepft"]) for k in kandidaten] == [(gutschrift["id"], True)]
    assert all(Decimal(k["betrag"]) > 0 for k in _daten(client.get(vorgang + "/ausgabe-kandidaten")))
    assert client.put(pfad, json={**KOSTEN, "betrag": "50.00"}).status_code == 422

    # Entfernen stellt den Vorschuss wieder her, die Gutschrift bleibt als Ausgabe stehen.
    assert client.delete(pfad + "/erstattung").status_code == 204
    assert _anrechnung(client, vorgang)[0] == {kostenkonto: 100}
    assert _daten(client.get(f"/ausgaben/{gutschrift['id']}"))["id"] == gutschrift["id"]
    daten = _daten(client.put(pfad + "/erstattung", json={
        "erstattet_am": "2026-07-01", "erstattet_betrag": 60, "gutschrift": "verknuepfen", "ausgabe_id": gutschrift["id"],
    }))
    assert daten["erstattung_ausgabe_id"] == gutschrift["id"]
    # Eine Gutschrift deckt Erstattungen nur bis zu ihrem Betrag, auch über mehrere Kostenposten.
    assert client.put(pfad + "/erstattung", json={"erstattet_am": "2026-07-01", "erstattet_betrag": 70}).status_code == 422
    zweite = _daten(client.post(f"/mahnwesen/vollstreckung/{kosten['massnahme_id']}/kosten", json=KOSTEN), 201)
    assert client.put(f"/mahnwesen/vollstreckung/kosten/{zweite['id']}/erstattung", json={
        "erstattet_am": "2026-07-01", "erstattet_betrag": 10, "gutschrift": "verknuepfen", "ausgabe_id": gutschrift["id"],
    }).status_code == 422
    _daten(client.put(pfad + "/erstattung", json={"erstattet_am": "2026-07-01", "erstattet_betrag": 50}))
    daten = _daten(client.put(f"/mahnwesen/vollstreckung/kosten/{zweite['id']}/erstattung", json={
        "erstattet_am": "2026-07-01", "erstattet_betrag": 10, "gutschrift": "verknuepfen", "ausgabe_id": gutschrift["id"],
    }))
    assert daten["erstattung_ausgabe_id"] == gutschrift["id"]


def test_erstattung_von_gerichtskosten_auf_der_stufe(client, stamm):
    _, vid = stamm
    vorgang, stufe = _akte(client, vid, art="vollstreckungsbescheid", tag="2026-05-31")
    hf = _posten(client, stufe, "Test-Hauptforderung", 500)
    kosten = _posten(client, stufe, "Gerichtskosten", 38, art="kosten", kostenart="gerichtskosten")
    pfad = f"/mahnwesen/posten/{kosten['id']}"
    assert client.put(f"/mahnwesen/posten/{hf['id']}/erstattung", json={
        "erstattet_am": "2026-06-15", "erstattet_betrag": 10,
    }).status_code == 422
    daten = _daten(client.put(pfad + "/erstattung", json={
        "erstattet_am": "2026-06-15", "erstattet_betrag": 10, "gutschrift": "anlegen",
    }))
    gutschrift = _daten(client.get(f"/ausgaben/{daten['erstattung_ausgabe_id']}"))
    assert gutschrift["lieferant"] == "Gerichtskasse" and gutschrift["bezahlt_am"] == "2026-06-15"
    a = _daten(client.get(vorgang + "/forderungsaufstellung", params={"stichtag": "2026-06-30"}))
    zeile = next(p for p in a["posten"] if p["posten_id"] == kosten["id"])
    assert (Decimal(zeile["eroeffnung_laut_titel"]), Decimal(zeile["eroeffnung_berichtigt"])) == (38, 28)
    assert Decimal(zeile["erstattet"]) == 10
    # Wird die Gutschrift gelöscht, bleibt die Erstattung ohne Verknüpfung stehen.
    assert client.delete(f"/ausgaben/{gutschrift['id']}").status_code == 204
    daten = _daten(client.get(pfad))
    assert (Decimal(daten["erstattet_betrag"]), daten["erstattung_ausgabe_id"]) == (10, None)
    eingabe = {"art": "kosten", "bezeichnung": "Gerichtskosten", "betrag": 5, "kostenart": "gerichtskosten"}
    assert client.put(pfad, json=eingabe).status_code == 422
    assert client.put(pfad, json={**eingabe, "art": "hauptforderung", "betrag": 38, "kostenart": None}).status_code == 409
    # Die Folgestufe übernimmt den Betrag nach Erstattung, nicht die Erstattung selbst.
    neu = _daten(client.post(stufe + "/folgestufe", json={"art": "urteil", "datum": "2026-07-01"}), 201)
    folgekosten = next(p for p in neu["posten"] if p["art"] == "kosten")
    assert Decimal(folgekosten["betrag"]) == 28 and folgekosten["erstattet_betrag"] is None


def test_gutschrift_im_bankabgleich_und_datev(client, stamm, db_session):
    from app.models_extensions import BankUmsatz
    from app.services.bankvorschlag import vorschlaege

    immo, _ = stamm
    eingang, konto = _bankumsatz(client, "2026-07-02", 60)
    ausgang, _ = _bankumsatz(client, "2026-07-03", -60, konto)
    gutschrift = _daten(client.post("/ausgaben", json={
        "datum": "2026-07-01", "bezahlt_am": "2026-07-02", "immobilie_id": immo, "lieferant": "Testgerichtsvollzieher",
        "positionen": [{"kategorie": "rechtsverfolgung", "betrag": -60}],
    }), 201)
    rechnung = _daten(client.post("/ausgaben", json={
        "datum": "2026-07-01", "immobilie_id": immo, "lieferant": "Testhandwerk",
        "positionen": [{"kategorie": "rechtsverfolgung", "betrag": 60}],
    }), 201)
    ergebnis = vorschlaege(db_session, db_session.get(BankUmsatz, eingang))
    assert any(v.get("ausgabe_id") == gutschrift["id"] for v in ergebnis)

    def zuordnen(umsatz, **anteil):
        return client.post(f"/bankumsaetze/{umsatz}/zuordnungen", json={"anteile": [{"ziel": "ausgabe", **anteil}]})

    assert zuordnen(eingang, ausgabe_id=rechnung["id"]).status_code == 422
    assert zuordnen(ausgang, ausgabe_id=gutschrift["id"]).status_code == 422
    assert zuordnen(eingang, ausgabe_neu={"immobilie_id": immo, "kategorie": "rechtsverfolgung"}).status_code == 422
    assert zuordnen(eingang, ausgabe_id=gutschrift["id"], betrag=61).status_code == 422
    assert zuordnen(eingang, ausgabe_id=gutschrift["id"], betrag=50, skonto_uebernehmen=True).status_code == 422
    assert _daten(zuordnen(eingang, ausgabe_id=gutschrift["id"]), 201)["status"] == "zugeordnet"


def test_datev_teilt_gutschriften_in_flussrichtung():
    def pos(kategorie, betrag):
        return SimpleNamespace(kategorie=kategorie, betrag=Decimal(betrag))

    assert _ausgabenanteile(Decimal(60), [pos("rechtsverfolgung", -60)]) == {"rechtsverfolgung": Decimal(60)}
    assert _ausgabenanteile(Decimal(20), [pos("rechtsverfolgung", -60)]) == {"rechtsverfolgung": Decimal(20)}
    assert _ausgabenanteile(Decimal(50), [pos("rechtsverfolgung", -60), pos("sonstiges", 10)]) == {
        "rechtsverfolgung": Decimal(60), "sonstiges": Decimal(-10),
    }
    assert _ausgabenanteile(Decimal(100), [pos("instandhaltung", 100)]) == {"instandhaltung": Decimal(100)}
    assert _ausgabenanteile(Decimal(20), [pos("rechtsverfolgung", -60), pos("sonstiges", 10)]) == {}
