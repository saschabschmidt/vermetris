"""Geführter Ablauf „Erwerb erfassen“ und Nebenkosten-Vorschläge."""
import pytest

from app.models import Einheit, Erwerb, Immobilie
from app.models_extensions import EigentumsAnteil, Eigentuemer


def _payload(**extra):
    daten = {
        "erwerb": {"datum": "2024-04-01", "vertragsdatum": "2024-02-15", "kaufpreis": 400000, "art": "kauf"},
        "objekte": [
            {"name": "Lindenhof 12", "adresse": "Lindenhof 12, 12345 Musterstadt", "bundesland": "NW",
             "einheiten": [{"typ": "Wohnung", "bezeichnung": "WE 3", "flaeche": 80, "kaufpreisanteil": 380000}]},
            {"name": "Lindenhof 14", "adresse": "Lindenhof 14, 12345 Musterstadt", "bundesland": "NW",
             "einheiten": [{"typ": "Stellplatz", "bezeichnung": "TG 4", "kaufpreisanteil": 20000}]},
        ],
        "nebenkosten_positionen": [{"art": "grunderwerbsteuer", "betrag": 26000, "status": "schaetzung", "schaetz_satz": 6.5}],
        "eigentum": [{"neuer_name": "Anna", "anteil": "1/2"}, {"neuer_name": "Ben", "anteil": "1/2"}],
    }
    daten.update(extra)
    return daten


def test_assistent_legt_alles_in_einer_transaktion_an(client, db_session):
    r = client.post("/erwerbe/assistent", json=_payload())
    assert r.status_code == 201, r.text
    e = r.json()
    assert len(e["immobilie_ids"]) == 2 and len(e["einheit_ids"]) == 2
    assert e["nebenkosten"] == 26000.0
    assert e["hinweise"] == ["1 Nebenkostenposition ist geschätzt; bitte den Rechnungsbetrag eintragen und die Rechnung hinterlegen."]
    anteile = db_session.query(EigentumsAnteil).all()
    assert len(anteile) == 4 and {(a.zaehler, a.nenner) for a in anteile} == {(1, 2)}
    assert all(str(a.gueltig_ab) == "2024-04-01" and a.erwerb_id == e["id"] for a in anteile)


def test_bestehendes_objekt_und_einheit_zukaufen(client, db_session):
    o = client.post("/immobilien/", json={"name": "Haus", "adresse": "A", "bundesland": "BY"}).json()["id"]
    we = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "WE 1"}).json()["id"]
    darlehen = client.post("/finanzierung/darlehen", json={"immobilie_id": o, "kreditgeber": "Bank", "ursprungsbetrag": 200000}).json()["id"]
    r = client.post("/erwerbe/assistent", json={
        "erwerb": {"datum": "2025-01-01", "kaufpreis": 250000},
        "objekte": [{"id": o, "einheiten": [{"id": we}, {"typ": "Stellplatz", "bezeichnung": "SP 1"}]}],
        "eigentum": [{"neuer_name": "Clara", "anteil": "1"}],
        "darlehen_ids": [darlehen],
    })
    assert r.status_code == 201, r.text
    assert r.json()["immobilie_ids"] == [o] and len(r.json()["einheit_ids"]) == 2
    assert client.get(f"/finanzierung/darlehen/{darlehen}").json()["erwerb_id"] == r.json()["id"]


@pytest.mark.parametrize("aenderung, text", [
    ({"eigentum": [{"neuer_name": "Anna", "anteil": "2/3"}, {"neuer_name": "Ben", "anteil": "1/2"}]}, "Mehr als das Ganze"),
    ({"nebenkosten_positionen": [{"art": "notar_kaufvertrag"}]}, "Betrag fehlt"),
    ({"objekte": [{"name": "", "adresse": "x", "einheiten": [{"typ": "Wohnung"}]}]}, "Name und Adresse"),
    ({"darlehen_ids": [999]}, "Darlehen 999"),
])
def test_fehler_speichert_nichts(client, db_session, aenderung, text):
    r = client.post("/erwerbe/assistent", json=_payload(**aenderung))
    assert r.status_code == 422 and text in r.text
    assert db_session.query(Erwerb).count() == 0
    assert db_session.query(Immobilie).count() == 0
    assert db_session.query(Einheit).count() == 0
    assert db_session.query(Eigentuemer).count() == 0


def test_einheit_eines_anderen_erwerbs_abgelehnt(client):
    o = client.post("/immobilien/", json={"name": "Haus", "adresse": "A"}).json()["id"]
    we = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung"}).json()["id"]
    client.post("/erwerbe", json={"datum": "2020-01-01", "kaufpreis": 1, "einheit_ids": [we]})
    r = client.post("/erwerbe/assistent", json={"erwerb": {"datum": "2024-01-01", "kaufpreis": 2}, "objekte": [{"id": o, "einheiten": [{"id": we}]}]})
    assert r.status_code == 422 and "anderen Erwerb" in r.text


def test_nebenkosten_vorschlag(client):
    r = client.get("/erwerbe/nebenkosten/vorschlag", params={"kaufpreis": 300000, "datum": "2024-04-01", "bundesland": "NW"}).json()
    grest = next(p for p in r["positionen"] if p["art"] == "grunderwerbsteuer")
    assert (grest["betrag"], grest["schaetz_satz"], grest["status"]) == (19500.0, 6.5, "schaetzung")
    assert {p["art"] for p in r["positionen"]} == {"grunderwerbsteuer", "notar_kaufvertrag", "grundbuch_eigentum"}
    assert all(p["status"] == "schaetzung" for p in r["positionen"]) and r["quellen"]


def test_vorschlag_beachtet_satzwechsel_und_fehlende_daten(client):
    vorher = client.get("/erwerbe/nebenkosten/vorschlag", params={"kaufpreis": 100000, "datum": "2023-12-31", "bundesland": "TH"}).json()
    assert not any(p["art"] == "grunderwerbsteuer" for p in vorher["positionen"])  # vor dem hinterlegten Satz kein Raten
    assert any("Kein Grunderwerbsteuersatz" in h for h in vorher["hinweise"])
    nachher = client.get("/erwerbe/nebenkosten/vorschlag", params={"kaufpreis": 100000, "datum": "2024-01-01", "bundesland": "TH"}).json()
    assert next(p for p in nachher["positionen"] if p["art"] == "grunderwerbsteuer")["betrag"] == 5000.0
    ohne_land = client.get("/erwerbe/nebenkosten/vorschlag", params={"kaufpreis": 100000, "datum": "2024-01-01"}).json()
    assert any("Bundesland" in h for h in ohne_land["hinweise"])
    erbschaft = client.get("/erwerbe/nebenkosten/vorschlag", params={"kaufpreis": 0, "datum": "2024-01-01", "bundesland": "NW", "art": "erbschaft"}).json()
    assert erbschaft["positionen"] == []


def test_neues_darlehen_mit_finanzierungskosten(client, db_session):
    from app.models import Darlehen

    r = client.post("/erwerbe/assistent", json={
        "erwerb": {"datum": "2024-04-01", "kaufpreis": 300000},
        "objekte": [{"name": "Haus", "adresse": "A", "bundesland": "NW", "einheiten": [{"typ": "Wohnung"}]}],
        "darlehen_neu": [{
            "kreditgeber": "TEST-Bank", "ursprungsbetrag": 240000, "zinssatz": 3.5, "art": "annuitaet", "anfaengliche_tilgung": 2,
            "laufzeit_beginn": "2024-04-01", "zinsmethode": "30/360",
            "finanzierungskosten": [{"art": "notar_grundschuld", "betrag": 900}, {"art": "grundbuch_grundschuld", "betrag": 400}],
        }],
    })
    assert r.status_code == 201, r.text
    e = r.json()
    d = db_session.query(Darlehen).one()
    assert (d.kreditgeber, d.erwerb_id, d.immobilie_id) == ("TEST-Bank", e["id"], e["immobilie_ids"][0])
    assert e["nebenkosten_finanzierung"] == 1300.0 and e["nebenkosten"] == 0.0
    assert {p["darlehen_id"] for p in e["nebenkosten_positionen"]} == {d.id}
    assert client.get("/finanzierung/kreditgeber").json() == ["TEST-Bank"]
    # Steuer weist die nicht enthaltenen Finanzierungskosten des Erwerbsjahrs aus
    s = client.get("/steuer/aufstellung", params={"immobilie_id": e["immobilie_ids"][0], "jahr": 2024}).json()
    assert any(("ohne Zahlungsdatum" in h) or ("Doppelerfassung" in h) for h in s["hinweise"])


def test_position_mit_fremdem_darlehen_abgelehnt(client):
    a = client.post("/immobilien/", json={"name": "A", "adresse": "A"}).json()["id"]
    b = client.post("/immobilien/", json={"name": "B", "adresse": "B"}).json()["id"]
    we = client.post("/einheiten/", json={"immobilie_id": a, "typ": "Wohnung"}).json()["id"]
    fremd = client.post("/finanzierung/darlehen", json={"immobilie_id": b, "kreditgeber": "Bank", "ursprungsbetrag": 1000}).json()["id"]
    e = client.post("/erwerbe", json={"datum": "2024-01-01", "kaufpreis": 1, "einheit_ids": [we]}).json()
    r = client.patch(f"/erwerbe/{e['id']}", json={"nebenkosten_positionen": [{"art": "notar_grundschuld", "betrag": 100, "darlehen_id": fremd}]})
    assert r.status_code == 422 and "Darlehen" in r.text


def _neues_darlehen_payload(**extra):
    daten = {
        "erwerb": {"datum": "2024-04-01", "kaufpreis": 300000},
        "objekte": [{"name": "Haus", "adresse": "A 1", "bundesland": "NW", "einheiten": [{"typ": "Wohnung"}]}],
        "darlehen_neu": [{"kreditgeber": "TEST-Bank", "ursprungsbetrag": 240000}],
    }
    daten.update(extra)
    return daten


def test_position_mit_darlehen_neu_index_wird_aufgeloest(client, db_session):
    from app.models import Darlehen

    r = client.post("/erwerbe/assistent", json=_neues_darlehen_payload(nebenkosten_positionen=[
        {"art": "notar_grundschuld", "betrag": 900, "steuer": "finanzierung", "darlehen_neu_index": 0},
        {"art": "grunderwerbsteuer", "betrag": 19500, "steuer": "anschaffung"},
    ]))
    assert r.status_code == 201, r.text
    e = r.json()
    d = db_session.query(Darlehen).one()
    pos = {p["art"]: p for p in e["nebenkosten_positionen"]}
    assert pos["notar_grundschuld"]["darlehen_id"] == d.id
    assert pos["grunderwerbsteuer"]["darlehen_id"] is None
    # Finanzierungskosten zählen nicht zu den Anschaffungsnebenkosten
    assert e["nebenkosten_finanzierung"] == 900.0 and e["nebenkosten"] == 19500.0


def test_darlehen_neu_index_auf_zweites_neues_darlehen(client, db_session):
    from app.models import Darlehen

    r = client.post("/erwerbe/assistent", json=_neues_darlehen_payload(
        darlehen_neu=[
            {"kreditgeber": "Bank A", "ursprungsbetrag": 100000},
            {"kreditgeber": "Bank B", "ursprungsbetrag": 140000},
        ],
        nebenkosten_positionen=[{"art": "grundbuch_grundschuld", "betrag": 400, "steuer": "finanzierung", "darlehen_neu_index": 1}],
    ))
    assert r.status_code == 201, r.text
    darlehen = db_session.query(Darlehen).order_by(Darlehen.id).all()
    assert len(darlehen) == 2
    pos = r.json()["nebenkosten_positionen"][0]
    assert pos["darlehen_id"] == darlehen[1].id and pos["art"] == "grundbuch_grundschuld"


def test_position_mit_darlehen_id_eines_gewaehlten_bestehenden_darlehens(client, db_session):
    o = client.post("/immobilien/", json={"name": "Haus", "adresse": "A", "bundesland": "NW"}).json()["id"]
    we = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung"}).json()["id"]
    darlehen = client.post("/finanzierung/darlehen", json={"immobilie_id": o, "kreditgeber": "Bank", "ursprungsbetrag": 200000}).json()["id"]
    r = client.post("/erwerbe/assistent", json={
        "erwerb": {"datum": "2025-01-01", "kaufpreis": 250000},
        "objekte": [{"id": o, "einheiten": [{"id": we}]}],
        "darlehen_ids": [darlehen],
        "nebenkosten_positionen": [{"art": "grundbuch_grundschuld", "betrag": 400, "steuer": "finanzierung", "darlehen_id": darlehen}],
    })
    assert r.status_code == 201, r.text
    e = r.json()
    assert next(p for p in e["nebenkosten_positionen"] if p["art"] == "grundbuch_grundschuld")["darlehen_id"] == darlehen
    assert e["nebenkosten_finanzierung"] == 400.0 and e["nebenkosten"] == 0.0


@pytest.mark.parametrize("position, text", [
    ({"art": "notar_grundschuld", "betrag": 900, "steuer": "finanzierung", "darlehen_id": 1, "darlehen_neu_index": 0}, "gleichzeitig gesetzt"),
    ({"art": "notar_grundschuld", "betrag": 900, "steuer": "finanzierung", "darlehen_neu_index": 5}, "ungültig"),
    ({"art": "notar_grundschuld", "betrag": 900, "steuer": "finanzierung", "darlehen_id": 999}, "gewählten Darlehen"),
    ({"art": "makler", "betrag": 900, "steuer": "anschaffung", "darlehen_neu_index": 0}, "Finanzierungskosten"),
    ({"art": "notar_grundschuld", "betrag": 900, "steuer": "sofort", "darlehen_id": 1}, "Finanzierungskosten"),
])
def test_zuordnung_abgelehnt(client, db_session, position, text):
    r = client.post("/erwerbe/assistent", json=_neues_darlehen_payload(nebenkosten_positionen=[position]))
    assert r.status_code == 422 and text in r.text
    assert db_session.query(Erwerb).count() == 0
    assert db_session.query(Einheit).count() == 0


def test_darlehen_neu_index_ohne_neue_darlehen_abgelehnt(client, db_session):
    r = client.post("/erwerbe/assistent", json=_neues_darlehen_payload(
        darlehen_neu=[],
        nebenkosten_positionen=[{"art": "notar_grundschuld", "betrag": 900, "steuer": "finanzierung", "darlehen_neu_index": 0}],
    ))
    assert r.status_code == 422 and "ungültig" in r.text
    assert db_session.query(Erwerb).count() == 0


def test_darlehen_id_eines_nicht_gewaehlten_darlehens_abgelehnt(client, db_session):
    o = client.post("/immobilien/", json={"name": "Haus", "adresse": "A", "bundesland": "NW"}).json()["id"]
    we = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung"}).json()["id"]
    darlehen = client.post("/finanzierung/darlehen", json={"immobilie_id": o, "kreditgeber": "Bank", "ursprungsbetrag": 200000}).json()["id"]
    r = client.post("/erwerbe/assistent", json={
        "erwerb": {"datum": "2025-01-01", "kaufpreis": 250000},
        "objekte": [{"id": o, "einheiten": [{"id": we}]}],
        "nebenkosten_positionen": [{"art": "notar_grundschuld", "betrag": 900, "steuer": "finanzierung", "darlehen_id": darlehen}],
    })
    assert r.status_code == 422 and "gewählten Darlehen" in r.text
    assert db_session.query(Erwerb).count() == 0


def test_beide_wege_fuer_finanzierungskosten_abgelehnt(client, db_session):
    r = client.post("/erwerbe/assistent", json=_neues_darlehen_payload(
        nebenkosten_positionen=[{"art": "notar_grundschuld", "betrag": 900, "steuer": "finanzierung", "darlehen_neu_index": 0}],
        darlehen_neu=[{"kreditgeber": "TEST-Bank", "ursprungsbetrag": 240000,
                       "finanzierungskosten": [{"art": "grundbuch_grundschuld", "betrag": 400}]}],
    ))
    assert r.status_code == 422 and "beiden Wegen" in r.text
    assert db_session.query(Erwerb).count() == 0


def test_darlehen_neu_index_ausserhalb_des_assistenten_abgelehnt(client, db_session):
    o = client.post("/immobilien/", json={"name": "Haus", "adresse": "A"}).json()["id"]
    we = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung"}).json()["id"]
    e = client.post("/erwerbe", json={"datum": "2024-01-01", "kaufpreis": 1, "einheit_ids": [we]}).json()
    r = client.patch(f"/erwerbe/{e['id']}", json={"nebenkosten_positionen": [
        {"art": "notar_grundschuld", "betrag": 100, "steuer": "finanzierung", "darlehen_neu_index": 0}]})
    assert r.status_code == 422 and "Assistenten" in r.text


@pytest.mark.parametrize("zimmer, status", [(2.5, 200), (0, 422), (2.3, 422)])
def test_assistent_halbe_zimmer(client, db_session, zimmer, status):
    objekte = _payload()["objekte"]
    objekte[0]["einheiten"][0]["zimmeranzahl"] = zimmer
    r = client.post("/erwerbe/assistent", json=_payload(objekte=objekte))
    assert r.status_code in ((200, 201) if status == 200 else (status,))
    if status == 200:
        assert db_session.query(Einheit).filter_by(bezeichnung="WE 3").one().zimmeranzahl == 2.5
