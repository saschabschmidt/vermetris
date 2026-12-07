from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from threading import Barrier

from sqlalchemy.orm import sessionmaker

from app.api import bewirtschaftung, grundsteuer
from app.db import get_db
from app.main import app
from app.services import cashflow
from test_abrechnung import _anteil
from test_betriebskosten_berechnung import _eingabe, _vorschau
from test_datev import PROFIL, _zeilen
from test_grundsteuer import PFAD, bescheiddaten
from test_kostenserien import importieren, post, stamm, zahlung  # noqa: F401


def _stichtag(monkeypatch, datum):
    class Stichtag(date):
        @classmethod
        def today(cls):
            return datum

    monkeypatch.setattr(grundsteuer, "date", Stichtag)
    monkeypatch.setattr(bewirtschaftung, "date", Stichtag)


def _rate(client, id_, termin):
    r = client.get(f"{PFAD}/{id_}")
    assert r.status_code == 200, r.text
    return next(rate for rate in r.json()["raten"] if rate["termin"] == termin)


def _beleg(client, typ, id_, name="TEST-Grundsteuer"):
    r = client.post("/dokumente", data={"objekt_typ": typ, "objekt_id": id_, "kategorie": "betriebskosten"},
                    files={"datei": (f"{name}.pdf", f"%PDF-1.4\n%{name}\n%%EOF\n".encode(), "application/pdf")})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_halbjahresbescheid_teilzahlung_storno_jahreswechsel_und_export(client, stamm, db_session, monkeypatch):
    immo, einheit, _, konto, anderes = stamm
    heute = date(2027, 2, 1)
    _stichtag(monkeypatch, heute)
    eigentuemer = post(client, "/eigentum/eigentuemer", {"name": "TEST-Eigentümer"}, 200)["id"]
    _anteil(client, [einheit], eigentuemer, "1", "2026-01-01")

    name = "TEST-Stadtkasse"
    importieren(client, anderes, ("15.02.2026", "-490,00", name))
    importieren(client, konto, ("15.02.2026", "-490,00", name), ("23.12.2026", "-200,37", name),
                ("20.01.2027", "-309,63", name))
    # Die Oberfläche sendet volle Euro als JSON-Zahlen. Der Vorschlag muss
    # auch nach erneutem Laden der auf Cent gespeicherten Beträge gültig sein.
    b = post(client, PFAD, bescheiddaten(stamm, [("2026-02-15", 490), ("2026-12-20", 510)]))
    serie = f"/kostenserien/einzel/{b['id']}"
    erst, zuletzt = "2026-02-15", "2026-12-20"
    erste_rate = b["raten"][0]
    assert len(erste_rate["bankvorschlaege"]) == 1
    assert _rate(client, b["id"], erst)["bankvorschlaege"] == erste_rate["bankvorschlaege"]
    erste_zahlung = zahlung(erst, erste_rate["bankvorschlaege"][0])
    post(client, serie, {"zahlungen": [erste_zahlung]}, 200)
    post(client, serie, {"zahlungen": [erste_zahlung]}, 409)
    assert [(r["status"], r["offen"]) for r in client.get(f"{PFAD}/{b['id']}").json()["raten"]] == [
        ("bezahlt", "0.00"), ("offen", "510.00"),
    ]

    zweite_rate = _rate(client, b["id"], zuletzt)
    treffer = {z["buchungstag"]: z for z in zweite_rate["bankvorschlaege"]}
    assert set(treffer) == {"2026-12-23", "2027-01-20"}
    post(client, serie, {"zahlungen": [zahlung(zuletzt, treffer["2026-12-23"])]}, 200)
    zweite_rate = _rate(client, b["id"], zuletzt)
    assert zweite_rate["offen"] == "309.63"
    assert client.get(f"/ausgaben/{zweite_rate['ausgabe_id']}").json()["bezahlt_am"] is None
    post(client, serie, {"zahlungen": [zahlung(zuletzt, treffer["2027-01-20"])]}, 409)
    post(client, serie, {"zahlungen": [zahlung(zuletzt, zweite_rate["bankvorschlaege"][0])]}, 200)
    zweite_rate = _rate(client, b["id"], zuletzt)
    assert zweite_rate["status"] == "bezahlt" and zweite_rate["offen"] == "0.00"
    assert client.get(f"/ausgaben/{zweite_rate['ausgabe_id']}").json()["bezahlt_am"] == "2027-01-20"
    assert [(z["buchungstag"], z["betrag"]) for z in zweite_rate["bankzahlungen"]] == [
        ("2026-12-23", "200.37"), ("2027-01-20", "309.63"),
    ]

    q5 = post(client, "/steuer/q5/kreise", {
        "name": "TEST-Grundsteuerkreis", "rechtsform": "alleineigentum", "auswertbar": True, "gueltig_ab": "2026-01-01",
        "einheiten": [{"einheit_id": einheit, "gueltig_ab": "2026-01-01", "afa_status": "keine"}],
        "beteiligte": [{"eigentuemer_id": eigentuemer, "gueltig_ab": "2026-01-01",
                         "zaehler": 1, "nenner": 1, "rolle": "miteigentuemer"}],
    })["id"]
    for jahr, abfluss, leistungsbetrag in [(2026, Decimal("690.37"), 1000), (2027, Decimal("309.63"), 0)]:
        abrechnung = client.get("/eigentum/abrechnung", params={"jahr": jahr}).json()
        assert abrechnung["eigentuemer"][0]["ausgaben"] == leistungsbetrag
        assert abrechnung["nicht_verteilt"]["ausgaben"] == 0
        zeitraum = {"von": f"{jahr}-01-01", "bis": f"{jahr}-12-31", "immobilie_id": immo}
        analyse = client.get("/analytics/einnahmen-ausgaben", params={**zeitraum, "bis": f"{jahr}-12-01", "raster": "jahr"})
        assert analyse.status_code == 200, analyse.text
        assert Decimal(str(analyse.json()["punkte"][0]["ausgaben_gesamt"])) == abfluss
        journal = client.get("/buchungen", params=zeitraum).json()
        assert sum(-Decimal(str(z["betrag"])) for z in journal) == abfluss
        steuer = client.get("/steuer/aufstellung", params={"jahr": jahr, "immobilie_id": immo}).json()
        assert Decimal(str(steuer["werbungskosten_gesamt"])) == abfluss
        q5_daten = client.put(f"/steuer/q5/kreise/{q5}/jahr", params={"jahr": jahr}, json={
            "verfahren": {"status": "einzel"}, "regel": {"art": "beteiligungsquote", "bestaetigt": True},
        })
        assert q5_daten.status_code == 200, q5_daten.text
        q5_posten = [p for p in q5_daten.json()["pruefliste"] if p["kategorie"] == "grundsteuer"]
        assert sum(Decimal(p["betrag"]) for p in q5_posten) == abfluss
        csv = client.get("/steuer/aufstellung/csv", params={"jahr": jahr, "immobilie_id": immo})
        assert csv.status_code == 200 and str(abfluss).replace(".", ",") in csv.text

    position = client.get(f"/ausgaben/{zweite_rate['ausgabe_id']}").json()["positionen"][0]["id"]
    jahreskorrektur = post(client, "/steuer/q5/jahreskorrekturen", {
        "ausgabe_position_id": position, "zahlungsjahr": 2027, "zieljahr": 2026, "faellig_am": zuletzt,
        "regelmaessig_bestaetigt": True, "begruendung": "TEST-Teilzahlungen prüfen", "bestaetigt": True,
    }, 422)
    zurechnung = post(client, "/steuer/q5/postenzurechnungen", {
        "kreis_id": q5, "jahr": 2027, "quellart": "ausgabe_position", "quell_id": position,
        "art": "offen", "begruendung": "TEST-Teilzahlungen prüfen", "bestaetigt": False,
    }, 422)
    assert "Grundsteuerrate wurde an mehreren Buchungstagen bezahlt" in jahreskorrektur["detail"]
    assert zurechnung["detail"] == jahreskorrektur["detail"]

    punkte = cashflow.berechnen(db_session, date(2026, 12, 1), heute=heute)["punkte"]
    assert [Decimal(str(p["ausgaben"])) for p in punkte[:2]] == [Decimal("200.37"), Decimal("309.63")]
    for monat, betrag in [("2026-12-01", "-200.37"), ("2027-01-01", "-309.63")]:
        v = client.get("/datev/vorschau", params={"bankkonto_id": konto, "monat": monat}).json()
        assert [(p["gruppe"], p["betrag"]) for p in v["posten"]] == [("ausgabe:grundsteuer", betrag)]
        assert v["prueffaelle"] == []
        stapel = client.post("/datev/buchungsstapel", json={
            "bankkonto_id": konto, "monat": monat, "stand": v["stand"],
            "profil": {**PROFIL, "gegenkonten": {"ausgabe:grundsteuer": "5002"}},
        })
        zeilen = _zeilen(stapel)
        assert zeilen[2][0] == betrag[1:].replace(".", ",") and zeilen[2][9] == ("2312" if monat[5:7] == "12" else "2001")

    umsatz = zweite_rate["bankzahlungen"][0]["umsatz_id"]
    z = client.get(f"/bankumsaetze/{umsatz}").json()["zuordnungen"][0]["id"]
    post(client, f"/bankzuordnungen/{z}/stornieren", {"grund": "TEST-Storno"}, 200)
    zweite_rate = _rate(client, b["id"], zuletzt)
    assert (zweite_rate["offen"], zweite_rate["status"]) == ("200.37", "offen")
    assert client.get(f"/ausgaben/{zweite_rate['ausgabe_id']}").json()["bezahlt_am"] is None
    offener_cashflow = cashflow.berechnen(db_session, date(2026, 12, 1), heute=heute)["punkte"][0]["faellige_serienausgaben"]
    assert Decimal(str(offener_cashflow)) == Decimal("200.37")


def test_quartalsbescheid_und_parallele_bestaetigungen(client, stamm, db_session, monkeypatch):
    _, _, _, konto, _ = stamm
    _stichtag(monkeypatch, date(2026, 11, 30))
    raten = [("2026-02-15", "245.00"), ("2026-05-15", "245.00"), ("2026-08-15", "245.00"), ("2026-11-15", "265.00")]
    importieren(client, konto, ("15.02.2026", "-245,00", "TEST-Stadtkasse"),
                ("15.11.2026", "-265,00", "TEST-Stadtkasse"), ("16.11.2026", "-265,00", "TEST-Stadtkasse"))
    b = post(client, PFAD, bescheiddaten(stamm, raten))
    serie = f"/kostenserien/einzel/{b['id']}"
    post(client, serie, {"zahlungen": [zahlung(raten[0][0], b["raten"][0]["bankvorschlaege"][0])]}, 200)
    assert [r["offen"] for r in client.get(f"{PFAD}/{b['id']}").json()["raten"]] == ["0.00", "245.00", "245.00", "265.00"]
    schlussrate = _rate(client, b["id"], raten[-1][0])
    assert len(schlussrate["bankvorschlaege"]) == 2

    session = sessionmaker(bind=db_session.get_bind(), autoflush=False)

    def get_test_db():
        with session() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, get_test_db)
    start = Barrier(2, timeout=5)

    def bestaetigen(z):
        start.wait()
        return client.post(serie, json={"zahlungen": [zahlung(raten[-1][0], z)]}).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(bestaetigen, schlussrate["bankvorschlaege"])) == [200, 409]
    schlussrate = _rate(client, b["id"], raten[-1][0])
    assert schlussrate["offen"] == "0.00" and len(schlussrate["bankzahlungen"]) == 1


def test_bankangelegte_ratenuebernahme_und_storno_lassen_beleg_bestehen(client, stamm, monkeypatch):
    _stichtag(monkeypatch, date(2026, 12, 31))
    immo, einheit, _, konto, _ = stamm
    bank = importieren(client, konto, ("15.02.2026", "-490,00", "TEST-Stadtkasse"))[0]
    detail = post(client, f"/bankumsaetze/{bank['id']}/zuordnungen", {
        "anteile": [{"ziel": "ausgabe", "ausgabe_neu": {
            "immobilie_id": immo, "einheit_id": einheit, "kategorie": "grundsteuer",
        }}],
    })
    z = detail["zuordnungen"][0]
    beleg = _beleg(client, "einheit", einheit)
    r = client.patch(f"/ausgaben/{z['ausgabe_id']}", json={"dokument_id": beleg})
    assert r.status_code == 200, r.text
    daten = bescheiddaten(stamm, dokument_id=beleg, auswahl=[{"termin": "2026-02-15", "ausgabe_id": z["ausgabe_id"]}])
    b = post(client, PFAD, daten)
    rate = b["raten"][0]
    assert rate["ausgabe_id"] == z["ausgabe_id"] and rate["bankzahlungen"][0]["umsatz_id"] == bank["id"]
    post(client, f"/bankzuordnungen/{z['id']}/stornieren", {"grund": "TEST-Storno Altbeleg"}, 200)
    a = client.get(f"/ausgaben/{z['ausgabe_id']}").json()
    assert a["dokument_id"] == beleg and a["summe"] == 490 and a["bezahlt_am"] is None
    assert _rate(client, b["id"], "2026-02-15")["offen"] == "490.00"


def test_storno_einer_bestaetigung_erhaelt_manuellen_zahlungsstand(client, stamm, monkeypatch):
    _stichtag(monkeypatch, date(2026, 12, 31))
    immo, einheit, _, konto, _ = stamm
    ausgabe = post(client, "/ausgaben", {
        "immobilie_id": immo, "einheit_id": einheit, "datum": "2026-02-14", "bezahlt_am": "2026-02-14",
        "lieferant": "TEST-Stadtkasse", "positionen": [{"kategorie": "grundsteuer", "betrag": "490.00"}],
    })
    umsatz = importieren(client, konto, ("15.02.2026", "-490,00", "TEST-Stadtkasse"))[0]
    detail = post(client, f"/bankumsaetze/{umsatz['id']}/zuordnungen", {
        "anteile": [{"ziel": "ausgabe", "ausgabe_id": ausgabe["id"]}],
    })
    bescheid = post(client, PFAD, bescheiddaten(stamm, auswahl=[{"termin": "2026-02-15", "ausgabe_id": ausgabe["id"]}]))
    z = detail["zuordnungen"][0]
    post(client, f"/bankzuordnungen/{z['id']}/stornieren", {"grund": "TEST-Storno Bankbestätigung"}, 200)
    assert client.get(f"/ausgaben/{ausgabe['id']}").json()["bezahlt_am"] == "2026-02-14"
    assert _rate(client, bescheid["id"], "2026-02-15")["offen"] == "0.00"


def test_betriebskosten_verwenden_belegten_jahresbetrag_einmal(client, stamm):
    immo, einheit, _, _, _ = stamm
    mieter = post(client, "/miete/mieter", {"vorname": "Test", "nachname": "Bk"})["id"]
    vertrag = post(client, "/miete/vertraege", {
        "einheit_id": einheit, "mieter_id": mieter, "startdatum": "2023-01-01", "konto_ab": "2023-01-01",
        "nebenkosten_art": "vorauszahlung", "erste_kondition": {"kaltmiete": 700, "nk_vorauszahlung": 100},
    })["id"]
    beleg = _beleg(client, "immobilie", immo)
    b = post(client, PFAD, bescheiddaten(
        stamm, [("2023-02-15", "490.00"), ("2023-12-20", "510.00")], dokument_id=beleg, einheit_id=None,
        leistung_von="2023-01-01", leistung_bis="2023-12-31",
    ))
    daten = _eingabe(einheit, beleg)
    zeile = daten["positionen"][0] | {
        "quelle": "direkt", "grundsteuerbescheid_id": b["id"], "gesamt": "1000.00", "zaehler": "50", "nenner": "100",
    }
    daten["positionen"] = [zeile]
    r = _vorschau(client, vertrag, daten)
    assert r.status_code == 200, r.text
    assert r.json()["ergebnis"]["kosten"] == "500.00"
    kopie = {**zeile, "belegzeile": "Zweite Zeile", "grundsteuerbescheid_id": None}
    assert _vorschau(client, vertrag, {**daten, "positionen": [zeile, kopie]}).status_code == 422
    assert _vorschau(client, vertrag, {**daten, "positionen": [{**zeile, "gesamt": "490.00"}]}).status_code == 422


def test_betriebskosten_bescheid_ohne_dokument_mit_nachgereichtem_beleg(client, stamm):
    immo, einheit, _, _, _ = stamm
    mieter = post(client, "/miete/mieter", {"vorname": "Test", "nachname": "Bn"})["id"]
    vertrag = post(client, "/miete/vertraege", {
        "einheit_id": einheit, "mieter_id": mieter, "startdatum": "2023-01-01", "konto_ab": "2023-01-01",
        "nebenkosten_art": "vorauszahlung", "erste_kondition": {"kaltmiete": 700, "nk_vorauszahlung": 100},
    })["id"]
    beleg = _beleg(client, "immobilie", immo)
    b = post(client, PFAD, bescheiddaten(
        stamm, [("2023-02-15", "490.00"), ("2023-12-20", "510.00")], dokument_id=None, einheit_id=None,
        leistung_von="2023-01-01", leistung_bis="2023-12-31",
    ))
    daten = _eingabe(einheit, beleg)
    zeile = daten["positionen"][0] | {
        "quelle": "direkt", "grundsteuerbescheid_id": b["id"], "gesamt": "1000.00", "zaehler": "50", "nenner": "100",
    }
    r = _vorschau(client, vertrag, {**daten, "positionen": [zeile]})
    assert r.status_code == 200, r.text
    assert r.json()["ergebnis"]["kosten"] == "500.00"
    zweiter_beleg = _beleg(client, "einheit", einheit, "TEST-Zweiter-Beleg")
    doppelt = _vorschau(client, vertrag, {**daten, "positionen": [zeile, {**zeile, "beleg_id": zweiter_beleg}]})
    assert doppelt.status_code == 422, doppelt.text
    assert "je Einheit nur einmal" in doppelt.json()["detail"]
    manuell = zeile | {"grundsteuerbescheid_id": None}
    kopie = manuell | {"belegzeile": "Zweite Zeile"}
    assert _vorschau(client, vertrag, {**daten, "positionen": [manuell, kopie]}).status_code == 422
