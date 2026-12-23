"""Wirtschaftsplan der WEG und Fortschreibung der Hausgeld-Serie."""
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
    fehler(_plan(einheit), "Bitte diesen bearbeiten")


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
        "einheit_id": einheit, "von": "2025-01-01", "bis": "2025-12-31", "vorschuesse_soll": "2760.00", "ruecklage_zufuehrung": "600.00",
        "positionen": [
            {"kategorie": "allgemeinstrom", "bezeichnung": "Allgemeinstrom", "belegstelle": "S. 2", "gesamt": "24000.00",
             "schluessel": "MEA", "zaehler": "100", "nenner": "1000", "umlagefaehig": True},
            {"kategorie": "verwaltung", "bezeichnung": "Verwaltung", "belegstelle": "S. 3", "gesamt": "700.00", "anteil": "700.00"},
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
    # Kosten 3.100 − Vorschüsse ohne Rücklage 12 × 230 = 340; umlagefähig 2.400 − 12 × 180 = 240, die Rücklage ergibt keine Spitze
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


def test_hinweis_bei_vorschuessen_mit_ruecklagenanteil(client):
    _, einheit = _stamm(client)
    assert client.post(PFAD, json=_plan(einheit, gueltig_ab="2025-01-01", beschluss_am="2024-11-20")).status_code == 201
    # Plan: 12 × 280 = 3.360 Hausgeld, davon 600 Rücklage. Eingetragen das ganze Hausgeld.
    ja = _jahresabrechnung(client, einheit, vorschuesse_soll="3360.00")
    assert len(ja["spitze_hinweise"]) == 1
    assert "Rücklagenanteil" in ja["spitze_hinweise"][0] and "2.760,00" in ja["spitze_hinweise"][0]
    # Die Zuführung ändert die Spitze nicht: Kosten 3.100 − 3.360 = Erstattung 260.
    assert Decimal(ja["abrechnungsspitze"]) == Decimal("-260.00")

    ja = client.put(f"/weg-abrechnungen/{ja['id']}", json={**{k: ja[k] for k in ("einheit_id", "von", "bis", "ruecklage_zufuehrung")},
                                                          "vorschuesse_soll": "3300.00", "positionen": [
        {k: p[k] for k in ("kategorie", "bezeichnung", "belegstelle", "gesamt", "schluessel", "zaehler", "nenner", "anteil", "umlagefaehig")}
        for p in ja["positionen"]]}).json()
    assert ja["spitze_hinweise"] and "weichen von den Wirtschaftsplänen" in ja["spitze_hinweise"][0]


def test_ausgeglichene_abrechnung_wird_nicht_gebucht(client):
    _, einheit = _stamm(client)
    # Kosten 3.100 = Vorschüsse ohne Rücklage 3.100
    ja = _jahresabrechnung(client, einheit, vorschuesse_soll="3100.00")
    assert Decimal(ja["abrechnungsspitze"]) == 0
    r = client.post(f"/weg-abrechnungen/{ja['id']}/spitze-buchen", json={"datum": "2026-05-20"})
    assert r.status_code == 422 and "ausgeglichen" in r.text


def test_abrechnungsspitze_ohne_plan_und_ohne_vorschuesse(client):
    _, einheit = _stamm(client)
    ja = _jahresabrechnung(client, einheit, vorschuesse_soll="3000.00")
    assert {k: Decimal(v) for k, v in ja["spitze_aufteilung"].items()} == {
        "umlagefaehig": Decimal("0.00"), "nicht_umlagefaehig": Decimal("100.00"), "ruecklage": Decimal("0.00")}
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
