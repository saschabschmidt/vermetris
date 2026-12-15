"""Wirtschaftsplan der WEG und Fortschreibung der Hausgeld-Serie (15.12.2026)."""
from decimal import Decimal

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
    fehler(_plan(einheit, gueltig_ab="2025-07-01"), "muss später beginnen")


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
