"""Wirtschaftsplan der WEG und Fortschreibung der Hausgeld-Serie."""
import json
from datetime import date
from decimal import Decimal

import pytest

from app.services.weg_buchungen import vorschuesse_laut_plan

PFAD = "/wirtschaftsplaene"
HAUSGELD = [
    {"kategorie": "hausgeld_umlagefaehig", "betrag": 150, "umlagefaehig": True},
    {"kategorie": "hausgeld_nicht_umlagefaehig", "betrag": 60},
    {"kategorie": "weg_ruecklage", "betrag": 40},
]


def _stamm(client):
    objekt = client.post("/immobilien/", json={"name": "TEST-Plan-Haus", "adresse": "TEST-Weg 3", "bundesland": "NW"}).json()["id"]
    einheit = client.post("/einheiten/", json={"immobilie_id": objekt, "typ": "Wohnung"}).json()["id"]
    return objekt, einheit


def _serie(client, objekt, einheit, **mehr):
    r = client.post("/vorlagen", json={
        "bezeichnung": "TEST-Hausgeld", "immobilie_id": objekt, "einheit_id": einheit, "lieferant": "TEST-WEG",
        "turnus": "monatlich", "erster_termin": "2025-01-03", "positionen": HAUSGELD, **mehr,
    })
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _rate(client, objekt, einheit, vorlage, termin):
    r = client.post("/ausgaben", json={
        "datum": termin, "immobilie_id": objekt, "einheit_id": einheit, "vorlage_id": vorlage, "vorlage_termin": termin,
        "lieferant": "TEST-WEG", "positionen": HAUSGELD,
    })
    assert r.status_code == 201, r.text


def _plan(einheit, **mehr):
    return {
        "einheit_id": einheit, "gueltig_ab": "2026-01-01", "beschluss_am": "2026-03-10",
        "hausgeld_monat": "280.00", "ruecklage_jahr": "600.00",
        "positionen": [
            {"kategorie": "allgemeinstrom", "bezeichnung": "Allgemeinstrom", "jahresbetrag": "960.00", "umlagefaehig": True},
            {"kategorie": "versicherung", "bezeichnung": "Gebäudeversicherung", "jahresbetrag": "1200.00", "umlagefaehig": True},
            {"kategorie": "verwaltung", "bezeichnung": "Verwaltervergütung", "jahresbetrag": "600.00"},
        ],
        **mehr,
    }


def _vorlage(client, objekt, vorlage_id):
    return next(v for v in client.get("/vorlagen", params={"immobilie_id": objekt}).json() if v["id"] == vorlage_id)


def test_reihenfolge_der_positionen_aendern(client):
    _, einheit = _stamm(client)
    d = _plan(einheit, lieferant="TEST-WEG")
    plan = client.post(PFAD, json=d).json()
    d["positionen"].reverse()
    r = client.put(f"{PFAD}/{plan['id']}", json=d)
    assert r.status_code == 200, r.text
    neu = next(p for p in client.get(PFAD, params={"einheit_id": einheit}).json() if p["id"] == plan["id"])
    assert [(p["nummer"], p["bezeichnung"]) for p in neu["positionen"]] == [
        (1, "Verwaltervergütung"), (2, "Gebäudeversicherung"), (3, "Allgemeinstrom")]
    assert neu["monat"] == plan["monat"] and neu["serie"] == plan["serie"]


def test_plan_schreibt_hausgeldserie_fort_mit_ausgleich(client):
    objekt, einheit = _stamm(client)
    alt = _serie(client, objekt, einheit)
    for termin in ("2025-12-03", "2026-01-03", "2026-02-03"):
        _rate(client, objekt, einheit, alt, termin)

    r = client.post(PFAD, json=_plan(einheit))
    assert r.status_code == 201, r.text
    plan = r.json()
    # 2.160 € umlagefähig / 12 = 180, Rücklage 600 / 12 = 50, Rest 280 − 180 − 50 = 50
    assert {k: Decimal(v) for k, v in plan["monat"].items()} == {
        "umlagefaehig": Decimal("180.00"), "nicht_umlagefaehig": Decimal("50.00"), "ruecklage": Decimal("50.00")}
    # Januar und Februar sind zum alten Betrag erfasst: je (neu − alt) × 2
    a = plan["ausgleich"]
    assert a["monate"] == 2
    assert [Decimal(a[k]) for k in ("umlagefaehig", "nicht_umlagefaehig", "ruecklage", "summe")] == [
        Decimal("60.00"), Decimal("-20.00"), Decimal("20.00"), Decimal("60.00")]
    assert plan["vorgaenger"]["id"] == alt and plan["vorgaenger"]["letzter_termin"] == "2026-02-03"
    assert plan["serie"]["erster_termin"] == "2026-03-03"
    assert plan["hinweise"] == []

    neu = _vorlage(client, objekt, plan["serie"]["id"])
    assert neu["einheit_id"] == einheit and neu["lieferant"] == "TEST-WEG" and neu["turnus"] == "monatlich"
    assert neu["summe"] == 280
    assert {(p["kategorie"], p["betrag"], p["umlagefaehig"]) for p in neu["positionen"]} == {
        ("hausgeld_umlagefaehig", 180, True), ("hausgeld_nicht_umlagefaehig", 50, False), ("weg_ruecklage", 50, False)}

    # Löschen stellt die alte Serie wieder her
    assert client.delete(f"{PFAD}/{plan['id']}").status_code == 204
    assert _vorlage(client, objekt, alt)["letzter_termin"] is None
    assert all(v["id"] != plan["serie"]["id"] for v in client.get("/vorlagen", params={"immobilie_id": objekt}).json())


def test_ohne_erfasste_raten_endet_die_alte_serie_vor_dem_plan(client):
    objekt, einheit = _stamm(client)
    alt = _serie(client, objekt, einheit)
    plan = client.post(PFAD, json=_plan(einheit)).json()
    assert plan["ausgleich"] is None
    assert plan["vorgaenger"]["letzter_termin"] == "2025-12-03"
    assert plan["serie"]["erster_termin"] == "2026-01-03"
    assert _vorlage(client, objekt, alt)["letzter_termin"] == "2025-12-03"


def test_plan_ohne_bisherige_serie(client):
    objekt, einheit = _stamm(client)
    r = client.post(PFAD, json=_plan(einheit, lieferant="TEST-Verwaltung", hausgeld_monat="285.00"))
    assert r.status_code == 201, r.text
    plan = r.json()
    assert plan["vorgaenger"] is None and plan["ausgleich"] is None
    assert plan["serie"]["erster_termin"] == "2026-01-01"
    assert _vorlage(client, objekt, plan["serie"]["id"])["lieferant"] == "TEST-Verwaltung"
    # 285 × 12 = 3.420 gegenüber 2.760 Kosten + 600 Rücklage
    assert plan["hinweise"] == ["Hausgeld × 12 liegt um 60,00 € über Kosten und Rücklage laut Plan. "
                                "Der Unterschied steckt im nicht umlagefähigen Anteil."]


def test_pruefungen(client):
    objekt, einheit = _stamm(client)

    def fehler(daten, text, status=422):
        r = client.post(PFAD, json=daten)
        assert r.status_code == status, r.text
        assert text in r.text, r.text

    def mit_position(**aenderung):
        d = _plan(einheit)
        d["positionen"][0] = {**d["positionen"][0], **aenderung}
        return d

    fehler(_plan(einheit, hausgeld_monat="200.00"), "kleiner als umlagefähige Kosten")
    fehler(mit_position(kategorie="weg_ruecklage", umlagefaehig=False), "keine Kostenpositionen")
    fehler(mit_position(kategorie="verwaltung"), "nicht auf Mieter umlegbar")
    fehler(mit_position(kategorie="gibtsnicht"), "Unbekannte Kostenart")

    quartal = _serie(client, objekt, einheit, turnus="vierteljaehrlich")
    fehler(_plan(einheit), "nicht monatlich")
    _serie(client, objekt, einheit, bezeichnung="TEST-Hausgeld 2")
    fehler(_plan(einheit), "mehrere Hausgeld-Serien", 409)
    client.delete(f"/vorlagen/{quartal}")

    assert client.post(PFAD, json=_plan(einheit)).status_code == 201
    fehler(_plan(einheit), "sonst den vorhandenen bearbeiten")


def test_aendern_und_loeschsperren(client):
    objekt, einheit = _stamm(client)
    _serie(client, objekt, einheit)
    erster = client.post(PFAD, json=_plan(einheit)).json()
    zweiter = client.post(PFAD, json=_plan(einheit, gueltig_ab="2027-01-01", hausgeld_monat="300.00")).json()
    assert zweiter["vorgaenger"]["id"] == erster["serie"]["id"]

    r = client.put(f"{PFAD}/{zweiter['id']}", json=_plan(einheit, gueltig_ab="2027-01-01", hausgeld_monat="310.00"))
    assert r.status_code == 200, r.text
    assert Decimal(r.json()["monat"]["nicht_umlagefaehig"]) == Decimal("80.00")
    assert _vorlage(client, objekt, zweiter["serie"]["id"])["summe"] == 310
    r = client.put(f"{PFAD}/{zweiter['id']}", json=_plan(einheit, gueltig_ab="2027-02-01"))
    assert r.status_code == 422 and "Gültigkeitsdatum" in r.text

    # Der frühere Plan lässt sich erst nach dem späteren löschen; erfasste Raten sperren das Löschen.
    r = client.delete(f"{PFAD}/{erster['id']}")
    assert r.status_code == 409 and "späteren" in r.text
    _rate(client, objekt, einheit, zweiter["serie"]["id"], zweiter["serie"]["erster_termin"])
    r = client.delete(f"{PFAD}/{zweiter['id']}")
    assert r.status_code == 409 and "Raten erfasst" in r.text
    r = client.delete(f"/einheiten/{einheit}")
    assert r.status_code == 409


def test_spaeter_beginnende_serie_und_handgeaendertes_ende(client):
    """Review #50: keine überschneidenden Serien; ein von Hand geändertes Serienende bleibt beim Löschen erhalten."""
    objekt, einheit = _stamm(client)
    zukunft = _serie(client, objekt, einheit, erster_termin="2026-03-03")
    r = client.post(PFAD, json=_plan(einheit))
    assert r.status_code == 409 and "beginnt erst am 03.03.2026" in r.text
    client.delete(f"/vorlagen/{zukunft}")

    alt = _serie(client, objekt, einheit)
    plan = client.post(PFAD, json=_plan(einheit)).json()
    vorlage = _vorlage(client, objekt, alt)
    r = client.put(f"/vorlagen/{alt}", json={
        "bezeichnung": vorlage["bezeichnung"], "immobilie_id": objekt, "einheit_id": einheit, "lieferant": "TEST-WEG",
        "turnus": "monatlich", "erster_termin": "2025-01-03", "letzter_termin": "2025-11-03", "positionen": HAUSGELD,
    })
    assert r.status_code == 200, r.text
    assert client.delete(f"{PFAD}/{plan['id']}").status_code == 204
    assert _vorlage(client, objekt, alt)["letzter_termin"] == "2025-11-03"


def test_liste_braucht_einheiten(client):
    assert client.get(PFAD).status_code == 422


def _jahresabrechnung(client, einheit, **mehr):
    r = client.post("/weg-abrechnungen", json={
        "einheit_id": einheit, "von": "2025-01-01", "bis": "2025-12-31", "vorschuesse_soll": "3360.00", "ruecklage_zufuehrung": "600.00",
        "positionen": [
            {"kategorie": "allgemeinstrom", "bezeichnung": "Allgemeinstrom", "belegstelle": "S. 2", "gesamt": "24000.00",
             "schluessel": "MEA", "zaehler": "100", "nenner": "1000", "umlagefaehig": True},
            {"kategorie": "verwaltung", "bezeichnung": "Verwaltung", "belegstelle": "S. 3", "gesamt": "1300.00", "anteil": "1300.00"},
        ],
        **mehr,
    })
    assert r.status_code == 201, r.text
    return r.json()


def test_abrechnungsspitze_nach_planvorschuessen_aufteilen_und_buchen(client):
    _, einheit = _stamm(client)
    plan = _plan(einheit, gueltig_ab="2025-01-01", beschluss_am="2024-11-20", lieferant="TEST-Verwaltung")
    plan["positionen"] = [{"kategorie": "allgemeinstrom", "bezeichnung": "Allgemeinstrom", "jahresbetrag": "2160.00", "umlagefaehig": True},
                          {"kategorie": "verwaltung", "bezeichnung": "Verwaltung", "jahresbetrag": "600.00"}]
    assert client.post(PFAD, json=plan).status_code == 201
    ja = _jahresabrechnung(client, einheit)
    # Kosten 3.700 − Vorschüsse einschließlich Rücklage 3.360 = 340; umlagefähig 2.400 − 12 × 180 = 240.
    # Die Zuführung von 600 wirkt nicht auf die Spitze, die Rücklage bekommt keinen Anteil.
    assert Decimal(ja["abrechnungsspitze"]) == Decimal("340.00")
    assert {k: Decimal(v) for k, v in ja["spitze_aufteilung"].items()} == {
        "umlagefaehig": Decimal("240.00"), "nicht_umlagefaehig": Decimal("100.00"), "ruecklage": Decimal("0.00")}
    assert ja["spitze_hinweise"] == [] and ja["spitze_ausgabe_id"] is None

    r = client.post(f"/weg-abrechnungen/{ja['id']}/spitze-buchen", json={"datum": "2026-05-20"})
    assert r.status_code == 200, r.text
    ausgabe = client.get(f"/ausgaben/{r.json()['spitze_ausgabe_id']}").json()
    assert ausgabe["summe"] == 340 and ausgabe["lieferant"] == "TEST-Verwaltung"
    assert (ausgabe["datum"], ausgabe["leistung_von"], ausgabe["leistung_bis"]) == ("2026-05-20", "2025-01-01", "2025-12-31")
    assert [(p["kategorie"], p["betrag"], p["umlagefaehig"]) for p in ausgabe["positionen"]] == [
        ("hausgeld_umlagefaehig", 240, True), ("hausgeld_nicht_umlagefaehig", 100, False)]
    r = client.post(f"/weg-abrechnungen/{ja['id']}/spitze-buchen", json={"datum": "2026-05-20"})
    assert r.status_code == 409

    # Review #51: Wird die Ausgabe gelöscht, fällt der Verweis weg und die Spitze lässt sich neu buchen.
    ausgabe_id = ausgabe["id"]
    assert client.delete(f"/ausgaben/{ausgabe_id}").status_code == 204
    assert client.get(f"/weg-abrechnungen/{ja['id']}").json()["spitze_ausgabe_id"] is None
    r = client.post(f"/weg-abrechnungen/{ja['id']}/spitze-buchen", json={"datum": "2026-05-21"})
    assert r.status_code == 200, r.text
    # SQLite kann die ID der gelöschten Ausgabe wiederverwenden; maßgeblich ist die neue Buchung.
    neu = client.get(f"/ausgaben/{r.json()['spitze_ausgabe_id']}").json()
    assert neu["datum"] == "2026-05-21" and neu["summe"] == 340


def test_spitze_mit_zufuehrung_bucht_die_abweichung_vom_plan_als_ruecklage(client):
    _, einheit = _stamm(client)
    plan = _plan(einheit, gueltig_ab="2025-01-01", beschluss_am="2024-11-20", lieferant="TEST-Verwaltung")
    plan["positionen"] = [{"kategorie": "allgemeinstrom", "bezeichnung": "Allgemeinstrom", "jahresbetrag": "2160.00", "umlagefaehig": True},
                          {"kategorie": "verwaltung", "bezeichnung": "Verwaltung", "jahresbetrag": "600.00"}]
    assert client.post(PFAD, json=plan).status_code == 201
    positionen = [
        {"kategorie": "allgemeinstrom", "bezeichnung": "Allgemeinstrom", "gesamt": "24000.00",
         "schluessel": "MEA", "zaehler": "100", "nenner": "1000", "umlagefaehig": True},
        {"kategorie": "verwaltung", "bezeichnung": "Verwaltung", "gesamt": "700.00", "anteil": "700.00"},
    ]
    ja = _jahresabrechnung(client, einheit, zufuehrung_in_spitze=True, ruecklage_zufuehrung="630.00", positionen=positionen)
    # Kosten 3.100 + Zuführung 630 − Vorschüsse 3.360 = 370. Umlagefähig 2.400 − 2.160, Rücklage 630 − 600, Rest 700 − 600.
    assert Decimal(ja["abrechnungsspitze"]) == Decimal("370.00")
    assert {k: Decimal(v) for k, v in ja["spitze_aufteilung"].items()} == {
        "umlagefaehig": Decimal("240.00"), "nicht_umlagefaehig": Decimal("100.00"), "ruecklage": Decimal("30.00")}
    assert ja["spitze_hinweise"] == []
    r = client.post(f"/weg-abrechnungen/{ja['id']}/spitze-buchen", json={"datum": "2026-05-20"})
    assert r.status_code == 200, r.text
    ausgabe = client.get(f"/ausgaben/{r.json()['spitze_ausgabe_id']}").json()
    assert [(p["kategorie"], p["betrag"]) for p in ausgabe["positionen"]] == [
        ("hausgeld_umlagefaehig", 240), ("hausgeld_nicht_umlagefaehig", 100), ("weg_ruecklage", 30)]


def test_hinweis_bei_vorschuessen_ohne_ruecklagenanteil(client):
    _, einheit = _stamm(client)
    assert client.post(PFAD, json=_plan(einheit, gueltig_ab="2025-01-01", beschluss_am="2024-11-20")).status_code == 201
    # Plan: 12 × 280 = 3.360 Hausgeld, davon 600 Rücklage. Eingetragen nur das Hausgeld ohne Rücklage.
    ja = _jahresabrechnung(client, einheit, vorschuesse_soll="2760.00")
    assert len(ja["spitze_hinweise"]) == 1
    assert "ohne den Rücklagenanteil" in ja["spitze_hinweise"][0] and "3.360,00" in ja["spitze_hinweise"][0]

    _, andere = _stamm(client)
    assert client.post(PFAD, json=_plan(andere, gueltig_ab="2025-01-01", beschluss_am="2024-11-20")).status_code == 201
    ja = _jahresabrechnung(client, andere, vorschuesse_soll="3300.00")
    assert ja["spitze_hinweise"] and "weichen von den Wirtschaftsplänen" in ja["spitze_hinweise"][0]


def test_ausgeglichene_abrechnung_wird_nicht_gebucht(client):
    _, einheit = _stamm(client)
    # Kosten 3.700 = Vorschüsse 3.700
    ja = _jahresabrechnung(client, einheit, vorschuesse_soll="3700.00")
    assert Decimal(ja["abrechnungsspitze"]) == 0
    r = client.post(f"/weg-abrechnungen/{ja['id']}/spitze-buchen", json={"datum": "2026-05-20"})
    assert r.status_code == 422 and "ausgeglichen" in r.text


def test_abrechnungsspitze_ohne_plan_und_ohne_vorschuesse(client):
    _, einheit = _stamm(client)
    ja = _jahresabrechnung(client, einheit, vorschuesse_soll="3000.00")
    assert {k: Decimal(v) for k, v in ja["spitze_aufteilung"].items()} == {
        "umlagefaehig": Decimal("0.00"), "nicht_umlagefaehig": Decimal("700.00"), "ruecklage": Decimal("0.00")}
    assert "nicht für jeden Monat ein Wirtschaftsplan" in ja["spitze_hinweise"][0]

    _, andere = _stamm(client)
    ohne = _jahresabrechnung(client, andere, vorschuesse_soll=None)
    assert ohne["spitze_aufteilung"] is None
    r = client.post(f"/weg-abrechnungen/{ohne['id']}/spitze-buchen", json={"datum": "2026-05-20"})
    assert r.status_code == 422 and "Vorschüsse" in r.text


def test_ausgleich_als_ausgabe_buchen(client):
    objekt, einheit = _stamm(client)
    alt = _serie(client, objekt, einheit)
    for termin in ("2026-01-03", "2026-02-03"):
        _rate(client, objekt, einheit, alt, termin)
    plan = client.post(PFAD, json=_plan(einheit)).json()
    r = client.post(f"{PFAD}/{plan['id']}/ausgleich-buchen", json={"datum": "2026-03-15"})
    assert r.status_code == 200, r.text
    ausgabe = client.get(f"/ausgaben/{r.json()['ausgleich_ausgabe_id']}").json()
    assert ausgabe["summe"] == 60 and ausgabe["lieferant"] == "TEST-WEG"
    assert sorted((p["kategorie"], p["betrag"]) for p in ausgabe["positionen"]) == [
        ("hausgeld_nicht_umlagefaehig", -20), ("hausgeld_umlagefaehig", 60), ("weg_ruecklage", 20)]
    assert client.post(f"{PFAD}/{plan['id']}/ausgleich-buchen", json={"datum": "2026-03-15"}).status_code == 409

    ohne = client.post(PFAD, json=_plan(einheit, gueltig_ab="2027-01-01")).json()
    r = client.post(f"{PFAD}/{ohne['id']}/ausgleich-buchen", json={"datum": "2027-03-15"})
    assert r.status_code == 422 and "keinen Ausgleich" in r.text


def _anteile(plan):
    return {k: Decimal(v) for k, v in plan["monat"].items()}


def test_frueherer_plan_ohne_bisherige_serie(client):
    """Der Plan ab Juli besteht schon, der im Vorjahr beschlossene Plan ab Januar wird nachgetragen."""
    objekt, einheit = _stamm(client)
    spaet = client.post(PFAD, json=_plan(einheit, gueltig_ab="2026-07-01", lieferant="TEST-Verwaltung")).json()
    r = client.post(PFAD, json=_plan(einheit, beschluss_am="2025-11-20"))
    assert r.status_code == 201, r.text
    frueh = r.json()
    assert (frueh["serie"]["erster_termin"], frueh["serie"]["letzter_termin"]) == ("2026-01-01", "2026-06-01")
    assert frueh["ausgleich"] is None and frueh["hinweise"] == []
    assert _vorlage(client, objekt, frueh["serie"]["id"])["lieferant"] == "TEST-Verwaltung"
    neu = client.get(f"{PFAD}/{spaet['id']}").json()
    assert neu["serie"] == spaet["serie"] and neu["vorgaenger"]["id"] == frueh["serie"]["id"]

    # Ohne den späteren Plan läuft der frühere weiter.
    assert client.delete(f"{PFAD}/{spaet['id']}").status_code == 204
    assert client.get(f"{PFAD}/{frueh['id']}").json()["serie"]["letzter_termin"] is None


def test_frueherer_plan_teilt_die_bisherige_serie(client):
    objekt, einheit = _stamm(client)
    alt = _serie(client, objekt, einheit)
    for termin in ("2026-01-03", "2026-02-03"):
        _rate(client, objekt, einheit, alt, termin)
    spaet = client.post(PFAD, json=_plan(einheit, gueltig_ab="2026-07-01")).json()
    assert spaet["vorgaenger"]["letzter_termin"] == "2026-06-03"

    frueh = client.post(PFAD, json=_plan(einheit)).json()
    assert frueh["ausgleich"]["monate"] == 2
    assert frueh["vorgaenger"]["letzter_termin"] == "2026-02-03"
    assert (frueh["serie"]["erster_termin"], frueh["serie"]["letzter_termin"]) == ("2026-03-03", "2026-06-03")
    assert client.get(f"{PFAD}/{spaet['id']}").json()["serie"]["erster_termin"] == "2026-07-03"

    # Löschen in umgekehrter Reihenfolge stellt die ursprüngliche, offene Serie wieder her.
    assert client.delete(f"{PFAD}/{frueh['id']}").status_code == 409
    for plan in (spaet, frueh):
        assert client.delete(f"{PFAD}/{plan['id']}").status_code == 204
    assert _vorlage(client, objekt, alt)["letzter_termin"] is None


def test_frueherer_plan_wenn_alle_raten_schon_erfasst_sind(client):
    """Raten bis über den Beginn des späteren Plans hinaus: Jeder Plan gleicht nur seine Monate aus."""
    objekt, einheit = _stamm(client)
    alt = _serie(client, objekt, einheit, erster_termin="2026-01-03")
    for monat in range(1, 9):
        _rate(client, objekt, einheit, alt, f"2026-{monat:02d}-03")
    spaet = client.post(PFAD, json=_plan(einheit, gueltig_ab="2026-07-01", hausgeld_monat="300.00")).json()
    assert spaet["ausgleich"]["monate"] == 2

    frueh = client.post(PFAD, json=_plan(einheit)).json()
    assert frueh["serie"] is None and frueh["hinweise"] == []
    assert frueh["ausgleich"]["monate"] == 6 and Decimal(frueh["ausgleich"]["summe"]) == Decimal("180.00")
    assert client.get(f"{PFAD}/{spaet['id']}").json() == spaet

    # Ein weiterer Plan dazwischen übernimmt seine Monate vom Plan davor.
    mitte = client.post(PFAD, json=_plan(einheit, gueltig_ab="2026-04-01", hausgeld_monat="290.00")).json()
    assert mitte["ausgleich"]["monate"] == 3
    assert client.get(f"{PFAD}/{frueh['id']}").json()["ausgleich"]["monate"] == 3

    # Fällt der spätere Plan weg, gilt der Plan davor weiter und bekommt ab September eine Serie.
    assert client.delete(f"{PFAD}/{spaet['id']}").status_code == 204
    mitte = client.get(f"{PFAD}/{mitte['id']}").json()
    assert mitte["ausgleich"]["monate"] == 5
    assert mitte["serie"]["erster_termin"] == "2026-09-03" and mitte["serie"]["letzter_termin"] is None
    assert _vorlage(client, objekt, alt)["letzter_termin"] == "2026-08-03"


def test_gebuchter_ausgleich_sperrt_verschobene_monate(client):
    objekt, einheit = _stamm(client)
    alt = _serie(client, objekt, einheit)
    for monat in range(1, 8):
        _rate(client, objekt, einheit, alt, f"2026-{monat:02d}-03")
    spaet = client.post(PFAD, json=_plan(einheit, gueltig_ab="2026-07-01")).json()
    frueh = client.post(PFAD, json=_plan(einheit)).json()
    assert client.post(f"{PFAD}/{frueh['id']}/ausgleich-buchen", json={"datum": "2026-08-01"}).status_code == 200
    r = client.delete(f"{PFAD}/{spaet['id']}")
    assert r.status_code == 409 and "schon als Ausgabe gebucht" in r.text
    assert client.get(f"{PFAD}/{spaet['id']}").json()["serie"] == spaet["serie"]


def test_frueherer_plan_mit_unveraenderten_betraegen_ohne_ausgleich(client):
    objekt, einheit = _stamm(client)
    alt = _serie(client, objekt, einheit, positionen=[
        {"kategorie": "hausgeld_umlagefaehig", "betrag": 180, "umlagefaehig": True},
        {"kategorie": "hausgeld_nicht_umlagefaehig", "betrag": 50}, {"kategorie": "weg_ruecklage", "betrag": 50}])
    for monat in range(1, 7):
        _rate(client, objekt, einheit, alt, f"2026-{monat:02d}-03")
    client.post(PFAD, json=_plan(einheit, gueltig_ab="2026-07-01", hausgeld_monat="300.00"))
    frueh = client.post(PFAD, json=_plan(einheit)).json()
    assert _anteile(frueh)["umlagefaehig"] == 180
    assert frueh["ausgleich"] is None and frueh["serie"] is None and frueh["hinweise"] == []


def _neu_beschlossen(client, einheit, **mehr):
    r = client.post(PFAD, json=_plan(einheit, ersetzen=True, beschluss_am="2026-06-15", **mehr))
    assert r.status_code == 201, r.text
    return r.json()


def _lesen(client, plan):
    return client.get(f"{PFAD}/{plan['id']}").json()


def _raten_des_plans(client, objekt, einheit, plan, anzahl):
    """Fällige Raten der Plan-Serie mit den Beträgen des Plans erfassen."""
    m = plan["monat"]
    for monat in range(1, anzahl + 1):
        termin = f"2026-{monat:02d}-01"
        r = client.post("/ausgaben", json={
            "datum": termin, "immobilie_id": objekt, "einheit_id": einheit, "vorlage_id": plan["serie"]["id"], "vorlage_termin": termin,
            "lieferant": "TEST-WEG", "positionen": [
                {"kategorie": "hausgeld_umlagefaehig", "betrag": m["umlagefaehig"], "umlagefaehig": True},
                {"kategorie": "hausgeld_nicht_umlagefaehig", "betrag": m["nicht_umlagefaehig"]},
                {"kategorie": "weg_ruecklage", "betrag": m["ruecklage"]}]})
        assert r.status_code == 201, r.text


def _ausgleich(plan):
    return [Decimal(plan["ausgleich"][k]) for k in ("umlagefaehig", "nicht_umlagefaehig", "ruecklage", "summe")]


def test_rueckwirkend_neu_beschlossener_plan_mit_nachzahlung(client):
    """Plan ab Januar, sechs Raten gezahlt, im Juni rückwirkend zum 1. Januar neu beschlossen."""
    objekt, einheit = _stamm(client)
    alt = client.post(PFAD, json=_plan(einheit, lieferant="TEST-WEG")).json()
    _raten_des_plans(client, objekt, einheit, alt, 6)
    positionen = _plan(einheit)["positionen"]
    positionen[0] = {**positionen[0], "jahresbetrag": "1200.00"}
    positionen[2] = {**positionen[2], "jahresbetrag": "720.00"}
    neu = _neu_beschlossen(client, einheit, hausgeld_monat="330.00", ruecklage_jahr="840.00", positionen=positionen)

    # umlagefähig 200 statt 180, Rücklage 70 statt 50, Rest 60 statt 50, je sechs Monate
    assert neu["fassung"] == 2 and neu["ausgleich"]["monate"] == 6
    assert _ausgleich(neu) == [Decimal("120.00"), Decimal("60.00"), Decimal("120.00"), Decimal("300.00")]
    assert neu["serie"]["erster_termin"] == "2026-07-01" and neu["hinweise"] == []
    ersetzt = _lesen(client, alt)
    assert ersetzt["ersetzt"] and Decimal(ersetzt["hausgeld_monat"]) == 280 and ersetzt["hinweise"] == []
    assert ersetzt["serie"]["letzter_termin"] == "2026-06-01"
    assert [p["id"] for p in client.get(PFAD, params={"einheit_id": einheit}).json()] == [neu["id"], alt["id"]]
    assert client.put(f"{PFAD}/{alt['id']}", json=_plan(einheit)).status_code == 409
    assert client.delete(f"{PFAD}/{alt['id']}").status_code == 409

    gebucht = client.post(f"{PFAD}/{neu['id']}/ausgleich-buchen", json={"datum": "2026-07-10"}).json()
    ausgabe = client.get(f"/ausgaben/{gebucht['ausgleich_ausgabe_id']}").json()
    assert ausgabe["summe"] == 300 and ausgabe["beschreibung"].startswith("Nachzahlung laut Wirtschaftsplan ab 01.01.2026")
    assert (ausgabe["leistung_von"], ausgabe["leistung_bis"]) == ("2026-01-01", "2026-06-30")


def test_vorschuesse_der_jahresabrechnung_nach_neuer_fassung(client, db_session):
    """Raten zum alten Betrag, Ausgleich und neue Raten ergeben zusammen das Soll, mit dem die Jahresabrechnung rechnet."""
    objekt, einheit = _stamm(client)
    alt = client.post(PFAD, json=_plan(einheit, lieferant="TEST-WEG")).json()
    _raten_des_plans(client, objekt, einheit, alt, 6)
    neu = _neu_beschlossen(client, einheit, hausgeld_monat="330.00", ruecklage_jahr="840.00")
    soll = vorschuesse_laut_plan(db_session, einheit, date(2026, 1, 1), date(2026, 12, 31))
    for kurz, lang in (("umlagefaehig", "hausgeld_umlagefaehig"), ("nicht_umlagefaehig", "hausgeld_nicht_umlagefaehig"), ("ruecklage", "weg_ruecklage")):
        gezahlt = 6 * Decimal(alt["monat"][kurz]) + Decimal(neu["ausgleich"][kurz]) + 6 * Decimal(neu["monat"][kurz])
        assert soll[lang] == gezahlt


@pytest.mark.parametrize("hausgeld,ruecklage,anteile,umsatz,art", [
    ("330.00", "840.00", ("0.00", "180.00", "120.00", "300.00"), "-300,00", "Nachzahlung"),
    ("250.00", "480.00", ("0.00", "-120.00", "-60.00", "-180.00"), "180,00", "Erstattung"),
])
def test_ausgleich_im_bankabgleich_zuordnen(client, hausgeld, ruecklage, anteile, umsatz, art):
    objekt, einheit = _stamm(client)
    alt = client.post(PFAD, json=_plan(einheit, lieferant="TEST-WEG")).json()
    _raten_des_plans(client, objekt, einheit, alt, 6)
    neu = _neu_beschlossen(client, einheit, hausgeld_monat=hausgeld, ruecklage_jahr=ruecklage)
    assert _ausgleich(neu) == [Decimal(x) for x in anteile]
    ausgabe_id = client.post(f"{PFAD}/{neu['id']}/ausgleich-buchen", json={"datum": "2026-07-10"}).json()["ausgleich_ausgabe_id"]
    ausgabe = client.get(f"/ausgaben/{ausgabe_id}").json()
    assert ausgabe["summe"] == Decimal(anteile[3]) and ausgabe["beschreibung"].startswith(art)

    konto = client.post("/bankkonten", json={"name": "TEST-Giro"}).json()["id"]
    zeilen = f"Buchungstag;Betrag;Name;IBAN;Verwendungszweck\n15.07.2026;{umsatz};TEST-WEG;DE89370400440532013000;{art} Wirtschaftsplan\n"
    dateien = {"datei": ("a.csv", zeilen.encode(), "text/csv")}
    profil = client.post("/bankimporte/vorschau", data={"bankkonto_id": str(konto)}, files=dateien).json()["profil"]
    assert client.post("/bankimporte", data={"bankkonto_id": str(konto), "profil": json.dumps(profil)}, files=dateien).status_code == 201
    buchung = client.get("/bankumsaetze", params={"bankkonto_id": konto}).json()[0]["id"]
    vorschlaege = client.get(f"/bankumsaetze/{buchung}/vorschlaege").json()
    treffer = next(v for v in vorschlaege if v.get("ausgabe_id") == ausgabe_id)
    r = client.post(f"/bankumsaetze/{buchung}/zuordnungen", json={"anteile": [
        {"ziel": "ausgabe", "betrag": treffer["betrag"], "ausgabe_id": ausgabe_id}]})
    assert r.status_code == 201, r.text
    assert client.get(f"/ausgaben/{ausgabe_id}").json()["bezahlt_am"] == "2026-07-15"


def test_neue_fassung_ohne_erfasste_raten_uebernimmt_die_serie(client):
    objekt, einheit = _stamm(client)
    alt = client.post(PFAD, json=_plan(einheit)).json()
    neu = _neu_beschlossen(client, einheit, hausgeld_monat="300.00")
    assert neu["serie"]["id"] == alt["serie"]["id"] and neu["ausgleich"] is None
    assert _vorlage(client, objekt, neu["serie"]["id"])["summe"] == 300
    assert _lesen(client, alt)["serie"] is None and _lesen(client, alt)["hinweise"] == []
    # Löschen gibt dem ersetzten Plan die Serie mit seinen Beträgen zurück.
    assert client.delete(f"{PFAD}/{neu['id']}").status_code == 204
    zurueck = _lesen(client, alt)
    assert zurueck["serie"]["id"] == alt["serie"]["id"] and not zurueck["ersetzt"]
    assert _vorlage(client, objekt, alt["serie"]["id"])["summe"] == 280


def test_neue_fassung_neben_eigenem_ausgleich_des_ersetzten_plans(client):
    """Zwei Raten zur Serie vor dem Plan, zwei zum Plan: Der neue Beschluss gleicht alle vier gegen den ersetzten Plan aus."""
    objekt, einheit = _stamm(client)
    serie = _serie(client, objekt, einheit)
    for termin in ("2026-01-03", "2026-02-03"):
        _rate(client, objekt, einheit, serie, termin)
    alt = client.post(PFAD, json=_plan(einheit)).json()
    for termin in ("2026-03-03", "2026-04-03"):
        _rate(client, objekt, einheit, alt["serie"]["id"], termin)
    neu = _neu_beschlossen(client, einheit, hausgeld_monat="300.00")
    assert neu["ausgleich"]["monate"] == 4 and Decimal(neu["ausgleich"]["summe"]) == 80
    assert _lesen(client, alt)["ausgleich"] == alt["ausgleich"]  # weiterhin 2 × 30 €
    assert neu["serie"]["erster_termin"] == "2026-05-03"
    dritte = _neu_beschlossen(client, einheit, hausgeld_monat="310.00")
    assert dritte["fassung"] == 3 and dritte["ausgleich"]["monate"] == 4 and Decimal(dritte["ausgleich"]["summe"]) == 40
    for plan in (dritte, neu, alt):
        assert client.delete(f"{PFAD}/{plan['id']}").status_code == (409 if plan is alt else 204)
    assert _lesen(client, alt)["serie"]["letzter_termin"] is None


def test_neue_fassung_vor_einem_spaeteren_plan(client):
    """Die Raten reichen über den Beginn des späteren Plans hinaus; die neue Fassung braucht keine eigene Serie."""
    objekt, einheit = _stamm(client)
    serie = _serie(client, objekt, einheit)
    for monat in range(1, 9):
        _rate(client, objekt, einheit, serie, f"2026-{monat:02d}-03")
    spaet = client.post(PFAD, json=_plan(einheit, gueltig_ab="2026-07-01", hausgeld_monat="320.00")).json()
    alt = client.post(PFAD, json=_plan(einheit)).json()
    neu = _neu_beschlossen(client, einheit, hausgeld_monat="300.00")
    assert neu["serie"] is None and "gelöscht" not in str(neu["hinweise"]) and neu["ausgleich"]["monate"] == 6
    assert Decimal(neu["ausgleich"]["summe"]) == 120
    assert _lesen(client, spaet) == spaet

    # Ein Plan ab April kürzt den Ausgleich beider Fassungen.
    mitte = client.post(PFAD, json=_plan(einheit, gueltig_ab="2026-04-01", hausgeld_monat="310.00")).json()
    assert [_lesen(client, p)["ausgleich"]["monate"] for p in (alt, neu, mitte)] == [3, 3, 3]
    assert client.delete(f"{PFAD}/{spaet['id']}").status_code == 204
    assert _lesen(client, mitte)["ausgleich"]["monate"] == 5
    assert client.delete(f"{PFAD}/{mitte['id']}").status_code == 204
    assert [_lesen(client, p)["ausgleich"]["monate"] for p in (alt, neu)] == [8, 8]
    assert client.delete(f"{PFAD}/{neu['id']}").status_code == 204
    alt = _lesen(client, alt)
    assert alt["serie"]["erster_termin"] == "2026-09-03" and alt["ausgleich"]["monate"] == 8


def test_neue_fassung_setzt_serie_vor_spaeterem_plan_fort(client):
    objekt, einheit = _stamm(client)
    alt = client.post(PFAD, json=_plan(einheit, lieferant="TEST-WEG")).json()
    _raten_des_plans(client, objekt, einheit, alt, 3)
    spaet = client.post(PFAD, json=_plan(einheit, gueltig_ab="2026-07-01")).json()
    neu = _neu_beschlossen(client, einheit, hausgeld_monat="300.00")
    assert neu["ausgleich"]["monate"] == 3
    assert (neu["serie"]["erster_termin"], neu["serie"]["letzter_termin"]) == ("2026-04-01", "2026-06-01")
    assert _lesen(client, spaet)["serie"] == spaet["serie"]
    for plan in (spaet, neu):
        assert client.delete(f"{PFAD}/{plan['id']}").status_code == 204
    assert _lesen(client, alt)["serie"]["letzter_termin"] is None


def test_plan_zu_serie_die_am_selben_tag_begonnen_hat(client):
    """Bisher gab es nur eine von Hand angelegte Serie ab Januar mit Raten, keinen Plan."""
    objekt, einheit = _stamm(client)
    serie = _serie(client, objekt, einheit, erster_termin="2026-01-03")
    for termin in ("2026-01-03", "2026-02-03"):
        _rate(client, objekt, einheit, serie, termin)
    plan = client.post(PFAD, json=_plan(einheit)).json()
    assert plan["ausgleich"]["monate"] == 2 and plan["serie"]["erster_termin"] == "2026-03-03"
    assert client.delete(f"{PFAD}/{plan['id']}").status_code == 204
    assert _vorlage(client, objekt, serie)["letzter_termin"] is None


def test_gebuchter_ausgleich_ist_keine_dublette_der_laufenden_rate(client):
    objekt, einheit = _stamm(client)
    alt = client.post(PFAD, json=_plan(einheit, lieferant="TEST-WEG")).json()
    _raten_des_plans(client, objekt, einheit, alt, 6)
    positionen = _plan(einheit)["positionen"]
    positionen[0] = {**positionen[0], "jahresbetrag": "1200.00"}
    neu = _neu_beschlossen(client, einheit, hausgeld_monat="330.00", ruecklage_jahr="840.00", positionen=positionen)
    assert client.post(f"{PFAD}/{neu['id']}/ausgleich-buchen", json={"datum": "2026-07-10"}).status_code == 200
    r = client.get(f"/kostenserien/einzel/{neu['serie']['id']}", params={"bis": "2026-08-31"})
    assert r.status_code == 200, r.text
    assert {t["termin"]: t["status"] for t in r.json()["termine"]}["2026-07-01"] != "pruefen"


def _wiederherstellen(client, plan):
    r = client.post(f"{PFAD}/{plan['id']}/serie-wiederherstellen")
    assert r.status_code == 200, r.text
    return r.json()


def _serie_loeschen(client, plan):
    assert client.delete(f"/vorlagen/{plan['serie']['id']}").status_code == 204
    fehlt = _lesen(client, plan)
    assert fehlt["serie"] is None and fehlt["serie_fehlt"]


def _termine_mit_rate(client, vorlage):
    return [t["termin"] for t in client.get(f"/kostenserien/einzel/{vorlage}").json()["termine"] if t["ausgabe_id"]]


@pytest.mark.parametrize("reihenfolge", [(0, 1), (1, 0)])
def test_geloeschte_serien_zweier_plaene_wiederherstellen(client, reihenfolge):
    """Beide Serien einer Einheit gelöscht: In jeder Reihenfolge entsteht wieder derselbe Stand samt Raten."""
    objekt, einheit = _stamm(client)
    alt = _serie(client, objekt, einheit)
    for termin in ("2026-01-03", "2026-02-03"):
        _rate(client, objekt, einheit, alt, termin)
    erster = client.post(PFAD, json=_plan(einheit)).json()
    for termin in ("2026-03-03", "2026-04-03", "2026-05-03", "2026-06-03", "2026-07-03"):
        _rate(client, objekt, einheit, erster["serie"]["id"], termin)
    zweiter = client.post(PFAD, json=_plan(einheit, gueltig_ab="2026-07-01", hausgeld_monat="300.00")).json()
    _rate(client, objekt, einheit, zweiter["serie"]["id"], "2026-08-03")
    plaene = [_lesen(client, p) for p in (erster, zweiter)]
    vorher = [_vorlage(client, objekt, p["serie"]["id"]) for p in plaene]
    assert not any(p["serie_fehlt"] for p in plaene)

    for p in plaene:
        _serie_loeschen(client, p)
    for i in reihenfolge:
        _wiederherstellen(client, plaene[i])

    neu = [_lesen(client, p) for p in plaene]
    ohne_id = lambda s: {k: w for k, w in s.items() if k != "id"}  # noqa: E731
    for davor, danach in zip(plaene, neu, strict=True):
        assert ohne_id(danach["serie"]) == ohne_id(davor["serie"])
        assert danach["ausgleich"] == davor["ausgleich"] and not danach["serie_fehlt"]
    assert neu[1]["vorgaenger"]["id"] == neu[0]["serie"]["id"] and neu[0]["vorgaenger"]["id"] == alt
    for davor, p in zip(vorher, neu, strict=True):
        v = _vorlage(client, objekt, p["serie"]["id"])
        assert {k: v[k] for k in ("bezeichnung", "lieferant", "summe", "turnus")} == {k: davor[k] for k in ("bezeichnung", "lieferant", "summe", "turnus")}
    assert _termine_mit_rate(client, neu[0]["serie"]["id"]) == [f"2026-{m:02d}-03" for m in range(3, 8)]
    assert _termine_mit_rate(client, neu[1]["serie"]["id"]) == ["2026-08-03"]
    # Mit den Raten gilt auch die Löschsperre wieder.
    assert client.delete(f"{PFAD}/{zweiter['id']}").status_code == 409
    r = client.post(f"{PFAD}/{zweiter['id']}/serie-wiederherstellen")
    assert r.status_code == 409 and "fehlt keine" in r.text


def test_wiederherstellen_ohne_raten_und_ohne_serie_davor(client):
    objekt, einheit = _stamm(client)
    plan = client.post(PFAD, json=_plan(einheit, lieferant="TEST-WEG")).json()
    _serie_loeschen(client, plan)
    neu = _wiederherstellen(client, plan)
    assert neu["serie"]["erster_termin"] == "2026-01-01" and neu["serie"]["letzter_termin"] is None
    # Der Empfänger stand nur an der gelöschten Serie.
    assert _vorlage(client, objekt, neu["serie"]["id"])["lieferant"] is None
    assert _vorlage(client, objekt, neu["serie"]["id"])["summe"] == 280


def test_wiederherstellen_mit_faelligkeit_am_monatsende(client):
    """Die Raten zeigen den Fälligkeitstag, auch wenn er an der Serie von Hand geändert wurde."""
    objekt, einheit = _stamm(client)
    plan = client.post(PFAD, json=_plan(einheit, lieferant="TEST-WEG")).json()
    vorlage = _vorlage(client, objekt, plan["serie"]["id"])
    r = client.put(f"/vorlagen/{vorlage['id']}", json={
        "bezeichnung": vorlage["bezeichnung"], "immobilie_id": objekt, "einheit_id": einheit, "lieferant": "TEST-WEG",
        "turnus": "monatlich", "erster_termin": "2026-01-31", "positionen": HAUSGELD,
    })
    assert r.status_code == 200, r.text
    for termin in ("2026-01-31", "2026-02-28", "2026-03-31"):
        _rate(client, objekt, einheit, vorlage["id"], termin)
    _serie_loeschen(client, plan)
    neu = _wiederherstellen(client, plan)
    assert neu["serie"]["erster_termin"] == "2026-01-31"
    assert _termine_mit_rate(client, neu["serie"]["id"]) == ["2026-01-31", "2026-02-28", "2026-03-31"]
    assert _vorlage(client, objekt, neu["serie"]["id"])["lieferant"] == "TEST-WEG"


def test_wiederherstellen_neben_neu_angelegter_serie(client):
    objekt, einheit = _stamm(client)
    plan = client.post(PFAD, json=_plan(einheit)).json()
    _serie_loeschen(client, plan)
    ersatz = _serie(client, objekt, einheit, erster_termin="2026-02-03")
    r = client.post(f"{PFAD}/{plan['id']}/serie-wiederherstellen")
    assert r.status_code == 409 and "TEST-Hausgeld" in r.text
    assert client.delete(f"/vorlagen/{ersatz}").status_code == 204
    assert _wiederherstellen(client, plan)["serie"]["erster_termin"] == "2026-01-01"


def test_wiederherstellen_nach_uebernahme_durch_neue_fassung(client):
    """Die neue Fassung führte die Serie der ersetzten weiter; deren Anfang bestimmt den ersten Termin."""
    objekt, einheit = _stamm(client)
    alt = _serie(client, objekt, einheit)
    _rate(client, objekt, einheit, alt, "2026-01-03")
    ersetzt = client.post(PFAD, json=_plan(einheit)).json()
    neu = _neu_beschlossen(client, einheit, hausgeld_monat="300.00")
    assert neu["serie"]["id"] == ersetzt["serie"]["id"]
    _serie_loeschen(client, neu)
    assert not _lesen(client, ersetzt)["serie_fehlt"]
    assert client.post(f"{PFAD}/{ersetzt['id']}/serie-wiederherstellen").status_code == 409
    neu = _wiederherstellen(client, neu)
    assert neu["serie"]["erster_termin"] == "2026-02-03"
    v = _vorlage(client, objekt, neu["serie"]["id"])
    assert v["summe"] == 300 and v["lieferant"] == "TEST-WEG"


def test_plan_ohne_eigene_serie_braucht_keine(client):
    """Alle Monate bis zum späteren Plan liefen über die alte Serie; auch ohne sie fehlt dem Plan nichts."""
    objekt, einheit = _stamm(client)
    alt = _serie(client, objekt, einheit, erster_termin="2026-01-03")
    for monat in range(1, 9):
        _rate(client, objekt, einheit, alt, f"2026-{monat:02d}-03")
    client.post(PFAD, json=_plan(einheit, gueltig_ab="2026-07-01"))
    frueh = client.post(PFAD, json=_plan(einheit)).json()
    assert frueh["serie"] is None and not frueh["serie_fehlt"]
    assert client.delete(f"/vorlagen/{alt}").status_code == 204
    assert not _lesen(client, frueh)["serie_fehlt"]


def test_wiederherstellen_uebernimmt_konto_aus_der_bankzuordnung(client):
    objekt, einheit = _stamm(client)
    plan = client.post(PFAD, json=_plan(einheit, lieferant="TEST-WEG")).json()
    _raten_des_plans(client, objekt, einheit, plan, 1)
    r = client.post("/bankkonten", json={"name": "TEST-Giro", "einheit_ids": [einheit]})
    assert r.status_code == 201, r.text
    konto = r.json()["id"]
    dateien = {"datei": ("a.csv", b"Buchungstag;Betrag;Name;IBAN;Verwendungszweck\n02.01.2026;-280,00;TEST-WEG;DE89370400440532013000;Hausgeld\n", "text/csv")}
    profil = client.post("/bankimporte/vorschau", data={"bankkonto_id": str(konto)}, files=dateien).json()["profil"]
    assert client.post("/bankimporte", data={"bankkonto_id": str(konto), "profil": json.dumps(profil)}, files=dateien).status_code == 201
    umsatz = client.get("/bankumsaetze", params={"bankkonto_id": konto}).json()[0]["id"]
    ausgabe = client.get("/ausgaben", params={"immobilie_id": objekt}).json()
    ausgabe = (ausgabe["eintraege"] if isinstance(ausgabe, dict) else ausgabe)[0]["id"]
    r = client.post(f"/bankumsaetze/{umsatz}/zuordnungen", json={"anteile": [{"ziel": "ausgabe", "betrag": 280, "ausgabe_id": ausgabe}]})
    assert r.status_code == 201, r.text
    _serie_loeschen(client, plan)
    neu = _wiederherstellen(client, plan)
    v = _vorlage(client, objekt, neu["serie"]["id"])
    assert v["bankkonto_id"] == konto and v["lieferant"] == "TEST-WEG"
    assert client.get(f"/ausgaben/{ausgabe}").json()["bezahlt_am"] == "2026-01-02"
