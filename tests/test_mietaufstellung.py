"""Mietaufstellung zum Stichtag mit synthetischen TEST-Werten (siehe tests/TESTDATEN.md)."""
import io
from decimal import Decimal


def _post(client, pfad, daten):
    antwort = client.post(pfad, json=daten)
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def _bestand(client):
    o = _post(client, "/immobilien/", {"name": "TEST-Haus", "adresse": "TEST-Weg 12, TEST-Ort"})
    we = _post(client, "/einheiten/", {"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "TEST-ETW1", "flaeche": 61.5})
    sp = _post(client, "/einheiten/", {"immobilie_id": o, "typ": "Stellplatz", "bezeichnung": "TEST-SP1"})
    leer = _post(client, "/einheiten/", {"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "TEST-ETW2", "flaeche": 50})
    mieter = _post(client, "/miete/mieter", {"vorname": "TEST-Vorname", "nachname": "TEST-Mieter"})
    alt = _post(client, "/miete/mieter", {"vorname": "TEST", "nachname": "Altmieter"})
    vertrag = _post(client, "/miete/vertraege", {
        "einheit_id": we, "weitere_einheit_ids": [sp], "mieter_id": mieter, "startdatum": "2024-02-15",
        "erste_kondition": {"kaltmiete": 700.03, "nk_vorauszahlung": 199.55, "stellplatzmiete": 41.97},
    })
    _post(client, "/miete/vertraege", {"einheit_id": leer, "mieter_id": alt, "startdatum": "2024-01-01",
                                       "enddatum": "2025-03-31", "erste_kondition": {"kaltmiete": 500}})
    assert client.post(f"/miete/vertraege/{vertrag}/sollstellung", params={"bis_monat": "2025-07-01"}).status_code in (200, 201)
    return we, sp, leer, vertrag


def _zahlen(client, vertrag):
    """Alles bis Juni 2025 bezahlt, außer: Mai 2025 nur 100 EUR auf die Kaltmiete, Juni erst am 02.07.2025."""
    konto = client.get(f"/miete/vertraege/{vertrag}/mietkonto").json()
    offen_mai = offen_juni = Decimal(0)
    for f in konto["forderungen"]:
        if f["faellig_am"] >= "2025-06-30" or f["monat"] > "2025-06-01":
            continue
        betrag = Decimal(str(f["betrag"]))
        datum = f["faellig_am"]
        if f["monat"] == "2025-05-01":
            offen_mai += betrag
            if f["typ"] != "kaltmiete":
                continue
            betrag = Decimal(100)
            offen_mai -= betrag
        elif f["monat"] == "2025-06-01":
            offen_juni += betrag
            datum = "2025-07-02"
        _post(client, "/miete/zahlungen", {"mietvertrag_id": vertrag, "datum": datum, "betrag": float(betrag),
                                            "status": "bezahlt", "zuordnungen": [{"forderung_id": f["id"], "betrag": float(betrag)}]})
    return offen_mai, offen_juni


def test_mietaufstellung_zum_stichtag(client):
    we, sp, leer, vertrag = _bestand(client)
    offen_mai, offen_juni = _zahlen(client, vertrag)
    assert offen_mai > 0 and offen_juni > 0

    m = client.get("/banktabellen/mietaufstellung", params={"stichtag": "2025-06-30"})
    assert m.status_code == 200, m.text
    assert m.headers["cache-control"] == "no-store"
    m = m.json()
    assert m["mieter_namen"] is False
    vermietet, leerstand = m["zeilen"]
    assert vermietet["kuerzel"] == "TEST-ETW1" and vermietet["einheit_id"] == we
    assert vermietet["mietpartei"] == "Mietpartei 1"
    assert vermietet["mietbeginn"] == "2024-02-15" and vermietet["vertragsende"] is None
    assert vermietet["mietart"] == "fest" and vermietet["leerstand"] is False
    assert Decimal(vermietet["wohnflaeche"]) == Decimal("61.5")
    assert Decimal(vermietet["kaltmiete"]) == Decimal("700.03")
    assert Decimal(vermietet["kaltmiete_je_qm"]) == Decimal("11.38")
    assert Decimal(vermietet["nk_vorauszahlung"]) == Decimal("199.55")
    assert Decimal(vermietet["stellplatz"]) == Decimal("41.97")
    assert vermietet["letzte_mietaenderung"] is None
    assert Decimal(vermietet["rueckstand"]) == offen_mai + offen_juni
    assert vermietet["besonderheit"] == "mitvermietet: TEST-SP1"

    assert leerstand["kuerzel"] == "TEST-ETW2" and leerstand["einheit_id"] == leer
    assert leerstand["leerstand"] is True and leerstand["mietpartei"] is None and leerstand["kaltmiete"] is None
    # Der beendete Vertrag des Altmieters kann eigene offene Forderungen haben; sie zählen beim Leerstand mit.
    assert leerstand["besonderheit"].startswith("Leerstand seit 01.04.2025")
    alt_rueckstand = Decimal(leerstand["rueckstand"] or 0)

    s = m["summe"]
    assert (s["einheiten"], s["vermietet"], s["leerstand"]) == (2, 1, 1)
    assert Decimal(s["wohnflaeche"]) == Decimal("111.5")
    assert Decimal(s["jahresnettokaltmiete"]) == Decimal("8904.00")
    assert Decimal(s["leerstandsquote"]) == Decimal("0.4484")
    assert Decimal(s["rueckstand"]) == offen_mai + offen_juni + alt_rueckstand

    # Die Junizahlung vom 02.07.2025 zählt ab diesem Tag; die Julimiete ist dann noch nicht fällig.
    spaeter = client.get("/banktabellen/mietaufstellung", params={"stichtag": "2025-07-02", "einheit_ids": [we, sp]}).json()
    assert [z["kuerzel"] for z in spaeter["zeilen"]] == ["TEST-ETW1"]
    assert Decimal(spaeter["zeilen"][0]["rueckstand"]) == offen_mai

    namen = client.get("/banktabellen/mietaufstellung", params={"stichtag": "2025-06-30", "mieter_namen": True}).json()
    assert namen["zeilen"][0]["mietpartei"] == "TEST-Vorname TEST-Mieter"


def test_mietaufstellung_exporte(client):
    _bestand(client)
    xlsx = client.get("/banktabellen/mietaufstellung.xlsx", params={"stichtag": "2025-06-30"})
    assert xlsx.status_code == 200, xlsx.text
    assert 'filename="mietaufstellung_2025-06-30.xlsx"' in xlsx.headers["content-disposition"]
    from openpyxl import load_workbook

    blatt = load_workbook(io.BytesIO(xlsx.content))["Mietaufstellung"]
    assert blatt["A1"].value == "Mietaufstellung zum 30.06.2025"
    assert "pseudonymisiert" in blatt["A2"].value
    assert blatt["A4"].value == "Kürzel" and blatt["E4"].value == "Mietpartei"
    assert blatt["A5"].value == "TEST-ETW1" and blatt["E5"].value == "Mietpartei 1" and blatt["I5"].value == 700.03
    assert blatt["A6"].value == "TEST-ETW2" and blatt["A7"].value == "Summe"

    pdf = client.get("/banktabellen/mietaufstellung.pdf", params={"stichtag": "2025-06-30", "mieter_namen": True})
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")

    assert client.get("/banktabellen/mietaufstellung", params={"stichtag": "2999-01-01"}).status_code == 422
    assert client.get("/banktabellen/mietaufstellung.xlsx", params={"einheit_ids": [999999]}).status_code == 422


def _offen_vor(client, vertrag, tag):
    konto = client.get(f"/miete/vertraege/{vertrag}/mietkonto").json()
    return sum((Decimal(str(f["betrag"])) for f in konto["forderungen"] if f["faellig_am"] < tag), Decimal(0)), konto


def test_mietaufstellung_beendete_vertraege_erlass_kuendigung(client):
    o = _post(client, "/immobilien/", {"name": "TEST-Haus2", "adresse": "TEST-Gasse 3, TEST-Ort"})
    a = _post(client, "/einheiten/", {"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "TEST-A", "flaeche": 60})
    b = _post(client, "/einheiten/", {"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "TEST-B", "flaeche": 40})
    m1 = _post(client, "/miete/mieter", {"vorname": "TEST", "nachname": "Eins"})
    m2 = _post(client, "/miete/mieter", {"vorname": "TEST", "nachname": "Zwei"})
    m3 = _post(client, "/miete/mieter", {"vorname": "TEST", "nachname": "Drei"})
    alt = _post(client, "/miete/vertraege", {"einheit_id": a, "mieter_id": m1, "startdatum": "2024-01-01",
                                            "enddatum": "2025-02-28", "erste_kondition": {"kaltmiete": 500}})
    neu = _post(client, "/miete/vertraege", {"einheit_id": a, "mieter_id": m2, "startdatum": "2025-03-01",
                                            "kuendigung_zum": "2025-12-31", "erste_kondition": {"kaltmiete": 600}})
    leer = _post(client, "/miete/vertraege", {"einheit_id": b, "mieter_id": m3, "startdatum": "2024-06-01",
                                             "enddatum": "2025-01-31", "erste_kondition": {"kaltmiete": 400}})
    for v, bis in ((alt, "2025-02-01"), (neu, "2025-07-01"), (leer, "2025-01-01")):
        assert client.post(f"/miete/vertraege/{v}/sollstellung", params={"bis_monat": bis}).status_code in (200, 201)
    erhoehung = client.post("/miete/kondition", params={"vorherige_beenden": True},
                            json={"mietvertrag_id": neu, "gueltig_ab": "2025-06-01", "kaltmiete": 650})
    assert erhoehung.status_code == 201, erhoehung.text

    alt_offen, _ = _offen_vor(client, alt, "2025-06-30")
    neu_offen, konto_neu = _offen_vor(client, neu, "2025-06-30")
    leer_offen, konto_leer = _offen_vor(client, leer, "2025-06-30")
    erste = konto_leer["forderungen"][0]
    erlass = client.post(f"/miete/forderungen/{erste['id']}/erlasse",
                         json={"betrag": 100, "wirksam_am": "2025-02-15", "grund": "TEST-Erlass"})
    assert erlass.status_code == 201, erlass.text

    m = client.get("/banktabellen/mietaufstellung", params={"stichtag": "2025-06-30", "einheit_ids": [a, b]}).json()
    zeile_a, zeile_b = m["zeilen"]
    assert zeile_a["mietpartei"] == "Mietpartei 1"
    assert zeile_a["vertragsende"] == "gekündigt zum 31.12.2025"
    assert zeile_a["letzte_mietaenderung"] == "2025-06-01" and Decimal(zeile_a["kaltmiete"]) == 650
    assert Decimal(zeile_a["rueckstand"]) == alt_offen + neu_offen
    assert f"davon {alt_offen:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".") in zeile_a["besonderheit"]
    assert zeile_b["leerstand"] is True and zeile_b["besonderheit"].startswith("Leerstand seit 01.02.2025")
    assert "Rückstand aus beendetem Vertrag" in zeile_b["besonderheit"]
    assert Decimal(zeile_b["rueckstand"]) == leer_offen - 100
    assert Decimal(m["summe"]["rueckstand"]) == alt_offen + neu_offen + leer_offen - 100

    # Vor dem Wirksamwerden des Erlasses zählt der volle Betrag.
    frueh = client.get("/banktabellen/mietaufstellung", params={"stichtag": "2025-02-10", "einheit_ids": [b]}).json()
    vorher, _ = _offen_vor(client, leer, "2025-02-10")
    assert Decimal(frueh["zeilen"][0]["rueckstand"]) == vorher

    # Am Stichtag selbst fällige Beträge sind noch nicht rückständig.
    juni = next(f for f in konto_neu["forderungen"] if f["monat"] == "2025-06-01")
    am_tag = client.get("/banktabellen/mietaufstellung", params={"stichtag": juni["faellig_am"], "einheit_ids": [a]}).json()
    erwartet, _ = _offen_vor(client, neu, juni["faellig_am"])
    alt_am_tag, _ = _offen_vor(client, alt, juni["faellig_am"])
    assert Decimal(am_tag["zeilen"][0]["rueckstand"]) == erwartet + alt_am_tag
