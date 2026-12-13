"""Übernommene Ausgaben, Bankabgleich und Kostenberichtigung mit erfundenen Daten."""
from decimal import Decimal

from test_betriebskosten import _bankumsatz, _daten, stamm  # noqa: F401
from test_mahnwesen_abgleich import _akte, _posten


def _kosten(client, stufe, betrag=38):
    return _posten(client, stufe, "Gerichtskosten", betrag, art="kosten", kostenart="gerichtskosten")


def _ausgabepfad(posten):
    return f"/mahnwesen/posten/{posten['id']}/ausgabe"


def _ausgabe(client, immobilie, datum):
    return _daten(client.post("/ausgaben", json={
        "datum": datum, "immobilie_id": immobilie, "lieferant": "Testgericht",
        "positionen": [{"kategorie": "rechtsverfolgung", "betrag": 38}],
    }), 201)


def test_folgestufe_und_manueller_posten_nutzen_dieselbe_ausgabe(client, stamm):
    immo, vid = stamm
    vorgang, stufe = _akte(client, vid)
    posten = _kosten(client, stufe)
    ausgabe = _daten(client.post(_ausgabepfad(posten), json={"bezahlt_am": "2026-03-16"}), 201)["ausgabe_id"]
    neu = _daten(client.post(stufe + "/folgestufe", json={"datum": "2026-03-22"}), 201)
    assert neu["posten"][0]["ausgabe_id"] == ausgabe
    zweite = _ausgabe(client, immo, "2026-03-25")
    kandidaten = _daten(client.get(vorgang + "/ausgabe-kandidaten"))
    assert [a["id"] for a in kandidaten] == [ausgabe, zweite["id"]]
    assert kandidaten[0]["im_vorgang_verknuepft"]
    fremd = _daten(client.post("/immobilien/", json={"name": "Fremdes Testobjekt", "adresse": "Testweg 7"}), 201)
    fremde_ausgabe = _ausgabe(client, fremd["id"], "2026-03-23")
    manuell = _kosten(client, f"/mahnwesen/stufen/{neu['id']}")
    pfad = _ausgabepfad(manuell) + "/verknuepfen"
    assert client.post(pfad, json={"ausgabe_id": fremde_ausgabe["id"]}).status_code == 422
    assert _daten(client.post(pfad, json={"ausgabe_id": ausgabe}))["ausgabe_id"] == ausgabe
    assert client.post(pfad, json={"ausgabe_id": zweite["id"]}).status_code == 409


def test_bankumsatz_anlegen_und_eine_volle_zuordnung_schlaegt_atomar_fehl(client, stamm):
    immo, vid = stamm
    _, stufe = _akte(client, vid, tag="2026-02-02")
    posten = _kosten(client, stufe)
    umsatz, konto = _bankumsatz(client, "2026-02-03", -38)
    teilumsatz, _ = _bankumsatz(client, "2026-02-02", -39, konto)
    _bankumsatz(client, "2025-10-10", -38, konto)
    _bankumsatz(client, "2026-02-04", 38, konto)
    assert [u["id"] for u in _daten(client.get("/mahnwesen/ausgabe-bankumsaetze", params={
        "betrag": "38.00", "datum": "2026-02-02",
    }))] == [umsatz, teilumsatz]

    daten = _daten(client.post(_ausgabepfad(posten), json={
        "bankumsatz_id": umsatz, "bezahlt_am": "2026-02-01",
    }), 201)
    ausgabe = _daten(client.get(f"/ausgaben/{daten['ausgabe_id']}"))
    assert ausgabe["bezahlt_am"] == "2026-02-03"
    details = _daten(client.get(f"/bankumsaetze/{umsatz}"))
    assert details["status"] == "zugeordnet"
    assert details["zuordnungen"][0]["ausgabe_id"] == ausgabe["id"]
    zweiter = _kosten(client, stufe)
    pfad = _ausgabepfad(zweiter)
    assert client.post(pfad, json={"bankumsatz_id": umsatz}).status_code == 409
    assert len(_daten(client.get("/ausgaben", params={"immobilie_id": immo}))) == 1
    assert _daten(client.get(pfad.removesuffix("/ausgabe")))["ausgabe_id"] is None

    _daten(client.post(f"/bankumsaetze/{teilumsatz}/zuordnungen", json={
        "anteile": [{"ziel": "sonstiges", "betrag": 1}],
    }), 201)
    kandidaten = _daten(client.get("/mahnwesen/ausgabe-bankumsaetze", params={
        "betrag": "38.00", "datum": "2026-02-02",
    }))
    assert [(u["id"], Decimal(u["rest"])) for u in kandidaten] == [(teilumsatz, 38)]
    _daten(client.post(pfad, json={"bankumsatz_id": teilumsatz}), 201)
    assert _daten(client.get(f"/bankumsaetze/{teilumsatz}"))["status"] == "zugeordnet"


def test_bezahlte_mahn_ausgabe_bleibt_im_bankvorschlag(client, stamm, db_session):
    from app.models_extensions import BankUmsatz
    from app.services.bankvorschlag import vorschlaege

    _, vid = stamm
    _, stufe = _akte(client, vid, tag="2026-02-02")
    umsatz, _ = _bankumsatz(client, "2026-02-03", -38)
    post = _daten(client.post(_ausgabepfad(_kosten(client, stufe)), json={"bezahlt_am": "2026-02-03"}), 201)
    ergebnis = vorschlaege(db_session, db_session.get(BankUmsatz, umsatz))
    assert any(v.get("ausgabe_id") == post["ausgabe_id"] for v in ergebnis)


def test_gerichtskosten_aus_berichtigtem_streitwert_und_anrechnung(client, stamm):
    _, vid = stamm
    vorgang, stufe = _akte(client, vid, tag="2025-07-03", beantragt_am="2025-07-01")
    _posten(client, stufe, "Testforderung", 3000, berechtigt_betrag=465, berechtigt_begruendung="Abgleich")
    kosten = _kosten(client, stufe, "62.75")
    _kosten(client, stufe, 10)
    v = _daten(client.get(vorgang))["gerichtskosten_vorschlaege"][0]
    assert v["posten_id"] == kosten["id"] and Decimal(v["betrag"]) == 38
    assert Decimal(v["streitwert"]) == 465
    daten = _daten(client.post(f"/mahnwesen/posten/{kosten['id']}/gerichtskosten-berichtigen"))
    assert Decimal(daten["berechtigt_betrag"]) == 38
    assert daten["berechtigt_begruendung"] == "Gerichtsgebühr aus berichtigtem Streitwert 465,00 €"

    titel = _daten(client.post(vorgang + "/stufen", json={"art": "vollstreckungsbescheid", "datum": "2025-08-01"}), 201)
    titelpfad = f"/mahnwesen/stufen/{titel['id']}"
    hf = _posten(client, titelpfad, "Testforderung", 3000, berechtigt_betrag=465, berechtigt_begruendung="Abgleich")
    gericht = _kosten(client, titelpfad, "62.75")
    _daten(client.post(f"/mahnwesen/posten/{gericht['id']}/gerichtskosten-berichtigen"))
    _daten(client.post(vorgang + "/zahlungen", json={"datum": "2025-08-02", "betrag": 100}), 201)
    a = _daten(client.get(vorgang + "/forderungsaufstellung", params={"stichtag": "2025-08-03"}))
    assert next(Decimal(p["teilverzicht"]) for p in a["posten"] if p["posten_id"] == gericht["id"]) == Decimal("24.75")
    kostenkey, hfkey = f"posten_{gericht['id']}", f"posten_{hf['id']}"
    assert {k: Decimal(b) for k, b in a["berichtigt"]["ereignisse"][0]["anrechnung"].items()} == {kostenkey: 38, hfkey: 62}
    assert {k: Decimal(b) for k, b in a["laut_titel"]["ereignisse"][0]["anrechnung"].items()} == {
        kostenkey: Decimal("62.75"), hfkey: Decimal("37.25"),
    }
    _kosten(client, titelpfad, "62.75")
    v = next(v for v in _daten(client.get(vorgang))["gerichtskosten_vorschlaege"] if v["stufe_id"] == titel["id"])
    assert v["posten_id"] is None and "eindeutig" in v["hinweis"]
