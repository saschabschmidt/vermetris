"""Banktabellen (30.11.2026) mit synthetischen TEST-Werten (siehe tests/TESTDATEN.md)."""
import io
from datetime import date
from decimal import Decimal


def _post(client, pfad, daten):
    antwort = client.post(pfad, json=daten)
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def _bestand(client, db_session):
    from app.models_extensions import Eigentuemer, EigentumsAnteil

    o = _post(client, "/immobilien/", {"name": "TEST-Haus", "adresse": "TEST-Weg 12, TEST-Ort"})
    we = _post(client, "/einheiten/", {"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "TEST-ETW1", "flaeche": 61.5})
    sp = _post(client, "/einheiten/", {"immobilie_id": o, "typ": "Stellplatz", "bezeichnung": "TEST-SP1"})
    mieter = _post(client, "/miete/mieter", {"vorname": "TEST-Vorname", "nachname": "TEST-Mieter"})
    vertrag = _post(client, "/miete/vertraege", {
        "einheit_id": we, "weitere_einheit_ids": [sp], "mieter_id": mieter, "startdatum": "2024-02-15",
        "erste_kondition": {"kaltmiete": 700.03, "nk_vorauszahlung": 199.55, "stellplatzmiete": 41.97},
    })
    _post(client, "/finanzierung/darlehen", {
        "immobilie_id": o, "kreditgeber": "TEST-Bank", "ursprungsbetrag": 87000, "restschuld": 66780,
        "rate": 490, "end_zinsbindung": "2032-07-31", "einheit_ids": [we],
    })
    client.post("/bewertungen", json={"immobilie_id": o, "datum": "2025-01-01", "methode": "portal", "betrag": 133560})
    ort = _post(client, "/mietwert/orte", {"name": "TEST-Ort", "art": "faktor", "wert": "15"})
    assert client.put(f"/mietwert/objekte/{o}", json={"ort_id": ort, "ansatz": None}).status_code == 200
    konto = _post(client, "/bankkonten", {"name": "TEST-Konto", "iban": "DE89 3704 0044 0532 0130 00"})
    _post(client, f"/miete/vertraege/{vertrag}/empfangskonten", {"bankkonto_id": konto, "gueltig_ab": "2024-02-15"})
    for name in ("TEST-Eigentümer A", "TEST-Eigentümer B"):
        person = Eigentuemer(name=name)
        db_session.add(person)
        db_session.flush()
        db_session.add(EigentumsAnteil(einheit_id=we, eigentuemer_id=person.id, zaehler=1, nenner=2, gueltig_ab=date(2024, 1, 1)))
    db_session.commit()
    assert client.patch(f"/einheiten/{we}", json={"besonderheit": "TEST-Kommentar"}).status_code == 200
    return o, we, sp


def test_drei_tabellen_mit_referenzfall(client, db_session):
    o, we, sp = _bestand(client, db_session)
    v = client.get("/banktabellen/vorschau").json()
    assert v["fehler"] == []
    assert Decimal(v["faktor_einheitlich"]) == 15
    [t1] = v["finanzierung"]
    assert t1["kuerzel"] == "TEST-ETW1" and t1["einheit_ids"] == [we, sp]
    assert Decimal(t1["marktwert"]) == Decimal("133560.00") and Decimal(t1["jahresnettokaltmiete"]) == Decimal("8904.00")
    assert Decimal(t1["wohnflaeche"]) == Decimal("61.5") and Decimal(t1["darlehen_gesamt"]) == Decimal("87000.00")
    assert Decimal(t1["restschuld"]) == Decimal("66780.00") and Decimal(t1["ltv"]) == Decimal("0.5")
    assert t1["ltv_quelle"] == "bewertung" and "Bewertung vom 01.01.2025" in t1["ltv_details"]["text"]
    assert t1["zinsbindung"] == ["31.07.2032 (TEST-Bank)"] and Decimal(t1["monatsrate"]) == Decimal("490.00")
    assert t1["besonderheit"] == "TEST-Kommentar" and t1["darlehen_anteilig"] is False
    [t2] = v["eigentum"]
    assert t2["eigentuemer"] == "TEST-Eigentümer A (1/2), TEST-Eigentümer B (1/2)"
    assert t2["iban"] == "DE…3000"
    assert (Decimal(t2["kaltmiete"]), Decimal(t2["warmmiete"]), Decimal(t2["stellplatz"])) == (
        Decimal("700.03"), Decimal("941.55"), Decimal("41.97"))
    assert t2["besonderheit"] == "TEST-Kommentar; mitvermietet: TEST-SP1"
    [t3] = v["adressen"]
    assert t3 == {"kuerzel": "TEST-ETW1", "einheit_id": we, "erwerb": None, "adresse": "TEST-Weg 12, TEST-Ort",
                  "mieter": "TEST-Vorname TEST-Mieter"}
    assert {e["id"]: e["mitvermietet_bei"] for e in v["einheiten"]} == {we: None, sp: we}

    voll = client.get("/banktabellen/vorschau", params={"iban_voll": True}).json()
    assert voll["eigentum"][0]["iban"] == "DE89 3704 0044 0532 0130 00"

    csv1 = client.get("/banktabellen/export.csv", params={"tabelle": 1})
    assert csv1.status_code == 200 and csv1.headers["cache-control"] == "no-store"
    text = csv1.content.decode("utf-8-sig")
    assert text.splitlines()[0].startswith("Kürzel;Geschätzter Marktwert [EUR] (Faktor 15);")
    assert "TEST-ETW1;133.560,00;61,50;87.000,00;66.780,00;50,00 % (B);31.07.2032 (TEST-Bank);490,00;8.904,00;TEST-Kommentar" in text
    assert "LTV-Wertbasis: Bewertung, sonst Kaufpreis" in text and "E = Ertragswert" in text
    assert "TEST-ETW1: Bewertung vom 01.01.2025" in text  # W3: Grundlage je Position aus ltv_details
    assert client.get("/banktabellen/export.csv", params={"tabelle": 4}).status_code == 422

    xlsx = client.get("/banktabellen/export.xlsx")
    assert xlsx.status_code == 200
    from openpyxl import load_workbook

    mappe = load_workbook(io.BytesIO(xlsx.content))
    assert mappe.sheetnames == ["1 Finanzierung und Marktwert", "2 Eigentum und Mietkonditionen", "3 Adressen und Mieter"]
    blatt = mappe["1 Finanzierung und Marktwert"]
    assert blatt["A2"].value == "TEST-ETW1" and blatt["B2"].value == 133560 and blatt["F2"].value == "50,00 % (B)"

    pdf = client.get("/reports/portfolio/bank")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")


def test_kuerzel_fehlt_oder_doppelt_sperrt_export(client, db_session):
    o, we, sp = _bestand(client, db_session)
    andere = _post(client, "/immobilien/", {"name": "TEST-Zweites Haus", "adresse": "TEST-Gasse 1"})
    doppelt = _post(client, "/einheiten/", {"immobilie_id": andere, "typ": "Wohnung", "bezeichnung": "test-etw1 "})
    ohne = _post(client, "/einheiten/", {"immobilie_id": andere, "typ": "Wohnung"})
    v = client.get("/banktabellen/vorschau").json()
    assert any("mehrfach" in f for f in v["fehler"]) and any("keine Bezeichnung" in f for f in v["fehler"])
    assert client.get("/banktabellen/export.csv", params={"tabelle": 1}).status_code == 422
    assert client.get("/banktabellen/export.xlsx").status_code == 422
    nur_eine = {"einheit_ids": [we, sp]}
    assert client.get("/banktabellen/vorschau", params=nur_eine).json()["fehler"] == []
    assert client.get("/banktabellen/export.xlsx", params=nur_eine).status_code == 200
    assert doppelt and ohne


def test_haus_als_eine_position_und_anteiliges_darlehen(client, db_session):
    o = _post(client, "/immobilien/", {"name": "TEST-MFH", "adresse": "TEST-Allee 3"})
    a = _post(client, "/einheiten/", {"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "TEST-MFH-1", "flaeche": 60})
    b = _post(client, "/einheiten/", {"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "TEST-MFH-2", "flaeche": 40})
    mieter = _post(client, "/miete/mieter", {"vorname": "TEST", "nachname": "Mieterin"})
    for einheit, miete in ((a, 600), (b, 400)):
        _post(client, "/miete/vertraege", {"einheit_id": einheit, "mieter_id": mieter, "startdatum": "2024-01-01",
                                           "erste_kondition": {"kaltmiete": miete}})
    _post(client, "/finanzierung/darlehen", {"immobilie_id": o, "kreditgeber": "TEST-Bank", "ursprungsbetrag": 100000,
                                             "restschuld": 80000, "rate": 500, "einheit_ids": [a, b]})
    assert client.put(f"/mietwert/objekte/{o}", json={"ort_id": None, "ansatz": {"art": "faktor", "wert": "20"}}).status_code == 200

    einzeln = client.get("/banktabellen/vorschau").json()["finanzierung"]
    assert [z["kuerzel"] for z in einzeln] == ["TEST-MFH-1", "TEST-MFH-2"]
    # Aufteilung nach Fläche (60/40), als anteilig gekennzeichnet
    assert [Decimal(z["restschuld"]) for z in einzeln] == [Decimal("48000.00"), Decimal("32000.00")]
    assert all(z["darlehen_anteilig"] and "anteilig" in z["besonderheit"] for z in einzeln)

    haus = client.get("/banktabellen/vorschau", params={"haeuser": [o]}).json()
    [t1] = haus["finanzierung"]
    assert t1["kuerzel"] == "TEST-MFH" and t1["darlehen_anteilig"] is False
    assert Decimal(t1["restschuld"]) == Decimal("80000.00") and Decimal(t1["monatsrate"]) == Decimal("500.00")
    assert Decimal(t1["jahresnettokaltmiete"]) == Decimal("12000.00") and Decimal(t1["marktwert"]) == Decimal("240000.00")
    assert Decimal(t1["wohnflaeche"]) == 100
    assert [z["kuerzel"] for z in haus["eigentum"]] == ["TEST-MFH-1", "TEST-MFH-2"]


def test_haus_position_mit_teilauswahl_rechnet_ltv_aus_gewaehlten_einheiten(client):
    """Als Haus gruppiert, aber nicht alle Einheiten gewählt: Restschuld und Wertbasis
    beziehen sich auf dieselben Einheiten (sonst 48.000 / 240.000 = 20 % statt 33,33 %)."""
    o = _post(client, "/immobilien/", {"name": "TEST-MFH-T", "adresse": "TEST-Allee 4"})
    a = _post(client, "/einheiten/", {"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "TEST-MFH-T-1", "flaeche": 60})
    b = _post(client, "/einheiten/", {"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "TEST-MFH-T-2", "flaeche": 40})
    mieter = _post(client, "/miete/mieter", {"vorname": "TEST", "nachname": "Mieterin"})
    for einheit, miete in ((a, 600), (b, 400)):
        _post(client, "/miete/vertraege", {"einheit_id": einheit, "mieter_id": mieter, "startdatum": "2024-01-01",
                                           "erste_kondition": {"kaltmiete": miete}})
    _post(client, "/finanzierung/darlehen", {"immobilie_id": o, "kreditgeber": "TEST-Bank", "ursprungsbetrag": 100000,
                                             "restschuld": 80000, "rate": 500, "einheit_ids": [a, b]})
    assert client.put(f"/mietwert/objekte/{o}", json={"ort_id": None, "ansatz": {"art": "faktor", "wert": "20"}}).status_code == 200
    assert client.put("/einstellungen/kennzahlen", json={"ltv_wertbasis": "ertragswert"}).status_code == 200

    [ganz] = client.get("/banktabellen/vorschau", params={"haeuser": [o]}).json()["finanzierung"]
    assert Decimal(ganz["restschuld"]) == Decimal("80000.00")
    assert round(Decimal(str(ganz["ltv"])), 4) == Decimal("0.3333")
    assert "Teilposition" not in (ganz["besonderheit"] or "")

    teil = {"haeuser": [o], "einheit_ids": [a]}
    [t1] = client.get("/banktabellen/vorschau", params=teil).json()["finanzierung"]
    assert Decimal(t1["restschuld"]) == Decimal("48000.00") and Decimal(t1["marktwert"]) == Decimal("144000.00")
    assert round(Decimal(str(t1["ltv"])), 4) == Decimal("0.3333")
    assert "Teilposition" in t1["besonderheit"]
    assert client.get("/banktabellen/export.xlsx", params=teil).status_code == 200


def test_tabelle_1_je_erwerb_und_portfoliobericht(client, monkeypatch):
    """14.12.2026: Tabelle 1 je Erwerb; Einheiten ohne Erwerb bleiben einzeln, Tabellen 2/3 nennen den Erwerb."""
    from reportlab import rl_config

    o = _post(client, "/immobilien/", {"name": "TEST-Erwerbshaus", "adresse": "TEST-Weg 7"})
    a = _post(client, "/einheiten/", {"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "TEST-E1", "flaeche": 60})
    b = _post(client, "/einheiten/", {"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "TEST-E2", "flaeche": 40})
    c = _post(client, "/einheiten/", {"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "TEST-E3", "flaeche": 50})
    erwerb = client.post("/erwerbe", json={"bezeichnung": "TEST-Paketkauf", "datum": "2023-05-01", "kaufpreis": 200000,
                                          "nebenkosten": 20000, "einheit_ids": [a, b]})
    assert erwerb.status_code == 201, erwerb.text
    erwerb_id = erwerb.json()["id"]
    mieter = _post(client, "/miete/mieter", {"vorname": "TEST", "nachname": "Erwerbsmieter"})
    for einheit, miete in ((a, 600), (b, 400), (c, 500)):
        _post(client, "/miete/vertraege", {"einheit_id": einheit, "mieter_id": mieter, "startdatum": "2024-01-01",
                                           "erste_kondition": {"kaltmiete": miete}})
    _post(client, "/finanzierung/darlehen", {"immobilie_id": o, "kreditgeber": "TEST-Erwerbsbank", "ursprungsbetrag": 150000,
                                             "restschuld": 120000, "rate": 700, "erwerb_id": erwerb_id})

    v = client.get("/banktabellen/vorschau", params={"je_erwerb": True}).json()
    assert v["je_erwerb"] is True and v["fehler"] == []
    paket, einzeln = v["finanzierung"]
    assert paket["kuerzel"] == "TEST-Paketkauf" and paket["erwerb_id"] == erwerb_id and paket["einheit_ids"] == [a, b]
    assert Decimal(paket["restschuld"]) == Decimal("120000.00") and paket["darlehen_anteilig"] is False
    assert Decimal(paket["jahresnettokaltmiete"]) == Decimal("12000.00") and Decimal(paket["wohnflaeche"]) == 100
    assert paket["besonderheit"].startswith("Einheiten: TEST-E1, TEST-E2")
    assert einzeln["kuerzel"] == "TEST-E3" and einzeln["erwerb_id"] is None and einzeln["restschuld"] is not None
    assert [(z["kuerzel"], z["erwerb"]) for z in v["eigentum"]] == [
        ("TEST-E1", "TEST-Paketkauf"), ("TEST-E2", "TEST-Paketkauf"), ("TEST-E3", None)]
    assert [z["erwerb"] for z in v["adressen"]] == ["TEST-Paketkauf", "TEST-Paketkauf", None]

    csv1 = client.get("/banktabellen/export.csv", params={"tabelle": 1, "je_erwerb": True}).content.decode("utf-8-sig")
    assert csv1.splitlines()[0].startswith("Erwerb / Kürzel;") and "TEST-Paketkauf;" in csv1
    csv2 = client.get("/banktabellen/export.csv", params={"tabelle": 2, "je_erwerb": True}).content.decode("utf-8-sig")
    assert csv2.splitlines()[0].startswith("Kürzel;Erwerb;Eigentümer;") and "TEST-E1;TEST-Paketkauf;" in csv2
    ohne = client.get("/banktabellen/export.csv", params={"tabelle": 2}).content.decode("utf-8-sig")
    assert ohne.splitlines()[0].startswith("Kürzel;Eigentümer;")
    assert client.get("/banktabellen/export.xlsx", params={"je_erwerb": True}).status_code == 200

    monkeypatch.setattr(rl_config, "pageCompression", 0)
    pdf = client.get("/reports/portfolio/bank")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    for text in (b"Kennzahlen", b"Erwerbe", b"Einheiten", b"TEST-Paketkauf", b"ohne Erwerb", b"220.000,00", b"TEST-Erwerbshaus"):
        assert text in pdf.content, text
    assert b"(Objekte)" not in pdf.content


def test_anschaffungskosten_erwerb_unentgeltlich():
    """Erbschaft/Schenkung ohne Kaufpreis: AfA-Basis des Vorgängers (Portfoliobericht und Kennzahlen gleich)."""
    from types import SimpleNamespace

    from app.services.kennzahlen import anschaffungskosten_erwerb

    kauf = SimpleNamespace(art="kauf", kaufpreis=Decimal("200000"), nebenkosten=Decimal("20000"), vorgaenger_afa_basis=None)
    erbe = SimpleNamespace(art="erbschaft", kaufpreis=Decimal("0"), nebenkosten=None, vorgaenger_afa_basis=Decimal("150000"))
    ohne = SimpleNamespace(art="schenkung", kaufpreis=Decimal("0"), nebenkosten=None, vorgaenger_afa_basis=None)
    assert anschaffungskosten_erwerb(kauf) == (Decimal("220000.00"), False)
    assert anschaffungskosten_erwerb(erbe) == (Decimal("150000.00"), True)
    assert anschaffungskosten_erwerb(ohne) == (None, True)


def test_banktabellen_nur_fuer_admin(client):
    client.headers.pop("X-Vermetris-CSRF")
    client.cookies.clear()
    assert client.get("/banktabellen/vorschau").status_code == 401
    assert client.get("/banktabellen/vorschau", params={"stichtag": "2099-01-01"}).status_code == 401


def _eigentum(db_session, einheit_id, name, ab, bis=None):
    from app.models_extensions import Eigentuemer, EigentumsAnteil

    person = Eigentuemer(name=name)
    db_session.add(person)
    db_session.flush()
    db_session.add(EigentumsAnteil(einheit_id=einheit_id, eigentuemer_id=person.id, zaehler=1, nenner=1,
                                   gueltig_ab=ab, gueltig_bis=bis))
    db_session.commit()


def test_abnahmefall_3_wechsel_nach_stichtag_und_undatierte_restschuld(client, db_session):
    """Vertrag und Eigentum wechseln am Tag nach dem Stichtag; eine gepflegte Restschuld ohne Standdatum
    bleibt für den historischen Stichtag leer, der Verschuldungsgrad fehlt."""
    o, we, sp = _bestand(client, db_session)
    o2 = _post(client, "/immobilien/", {"name": "TEST-Wechselhaus", "adresse": "TEST-Ring 7"})
    e2 = _post(client, "/einheiten/", {"immobilie_id": o2, "typ": "Wohnung", "bezeichnung": "TEST-W2", "flaeche": 50})
    alt = _post(client, "/miete/mieter", {"vorname": "TEST", "nachname": "Altmieter"})
    neu = _post(client, "/miete/mieter", {"vorname": "TEST", "nachname": "Neumieter"})
    _post(client, "/miete/vertraege", {"einheit_id": e2, "mieter_id": alt, "startdatum": "2024-01-01", "enddatum": "2025-06-30",
                                       "erste_kondition": {"kaltmiete": 500}})
    _post(client, "/miete/vertraege", {"einheit_id": e2, "mieter_id": neu, "startdatum": "2025-07-01",
                                       "erste_kondition": {"kaltmiete": 600}})
    _eigentum(db_session, e2, "TEST-Verkäufer", date(2024, 1, 1), date(2025, 6, 30))
    _eigentum(db_session, e2, "TEST-Käufer", date(2025, 7, 1))

    vorher = client.get("/banktabellen/vorschau", params={"stichtag": "2025-06-30", "einheit_ids": [e2]}).json()
    nachher = client.get("/banktabellen/vorschau", params={"stichtag": "2025-07-01", "einheit_ids": [e2]}).json()
    assert (vorher["eigentum"][0]["eigentuemer"], Decimal(vorher["eigentum"][0]["kaltmiete"])) == ("TEST-Verkäufer (1/1)", 500)
    assert (nachher["eigentum"][0]["eigentuemer"], Decimal(nachher["eigentum"][0]["kaltmiete"])) == ("TEST-Käufer (1/1)", 600)
    assert vorher["adressen"][0]["mieter"] == "TEST Altmieter" and nachher["adressen"][0]["mieter"] == "TEST Neumieter"

    historisch = client.get("/banktabellen/vorschau", params={"stichtag": "2025-06-30", "einheit_ids": [we, sp]}).json()
    [t1] = historisch["finanzierung"]
    assert Decimal(t1["darlehen_gesamt"]) == Decimal("87000.00")
    assert t1["restschuld"] is None and t1["ltv"] is None and t1["marktwert"] is not None
    assert any("kein Standdatum" in h and "30.06.2025" in h for h in historisch["hinweise"])
    heute = client.get("/banktabellen/vorschau", params={"einheit_ids": [we, sp]}).json()["finanzierung"][0]
    assert Decimal(heute["restschuld"]) == Decimal("66780.00")


def test_abnahmefall_4_empfangskonto_und_auswahl(client, db_session):
    """Zwei Verträge auf demselben Konto: Tabelle 2 nur mit dem für den Vertragszeitraum gepflegten Konto.
    Nicht ausgewählte Einheiten und ihre Mieter erscheinen in keiner Tabelle."""
    o, we, sp = _bestand(client, db_session)
    konto = client.get("/bankkonten").json()[0]["id"]
    o2 = _post(client, "/immobilien/", {"name": "TEST-Zweithaus", "adresse": "TEST-Platz 2"})
    e2 = _post(client, "/einheiten/", {"immobilie_id": o2, "typ": "Wohnung", "bezeichnung": "TEST-W3", "flaeche": 40})
    mieter = _post(client, "/miete/mieter", {"vorname": "TEST", "nachname": "Zweitmieter"})
    v2 = _post(client, "/miete/vertraege", {"einheit_id": e2, "mieter_id": mieter, "startdatum": "2024-01-01",
                                            "erste_kondition": {"kaltmiete": 450}})
    _post(client, f"/miete/vertraege/{v2}/empfangskonten", {"bankkonto_id": konto, "gueltig_ab": "2025-01-01"})

    vor_eintrag = client.get("/banktabellen/vorschau", params={"stichtag": "2024-12-31"}).json()
    ab_eintrag = client.get("/banktabellen/vorschau").json()
    iban = lambda v: {z["kuerzel"]: z["iban"] for z in v["eigentum"]}  # noqa: E731
    assert iban(vor_eintrag) == {"TEST-ETW1": "DE…3000", "TEST-W3": None}
    assert iban(ab_eintrag) == {"TEST-ETW1": "DE…3000", "TEST-W3": "DE…3000"}

    nur_w3 = client.get("/banktabellen/vorschau", params={"einheit_ids": [e2]}).json()
    assert [z["kuerzel"] for t in ("finanzierung", "eigentum", "adressen") for z in nur_w3[t]] == ["TEST-W3"] * 3
    assert nur_w3["adressen"][0]["mieter"] == "TEST Zweitmieter"
    assert "TEST-Mieter" not in str(nur_w3["finanzierung"] + nur_w3["eigentum"] + nur_w3["adressen"])


def test_abnahmefall_5_faktoren_und_fehlende_werte(client, db_session):
    """Zwei Faktoren, ein Objekt ohne Ansatz und ein fehlender Mietwert: keine Null, kein einheitlicher Faktor."""
    o, we, sp = _bestand(client, db_session)  # Faktor 15 über den Bewertungsort
    o20 = _post(client, "/immobilien/", {"name": "TEST-Faktor20", "adresse": "TEST-Weg 20"})
    e20 = _post(client, "/einheiten/", {"immobilie_id": o20, "typ": "Wohnung", "bezeichnung": "TEST-F20", "flaeche": 30})
    ohne = _post(client, "/immobilien/", {"name": "TEST-OhneAnsatz", "adresse": "TEST-Weg 0"})
    e0 = _post(client, "/einheiten/", {"immobilie_id": ohne, "typ": "Wohnung", "bezeichnung": "TEST-F0", "flaeche": 30})
    leer = _post(client, "/einheiten/", {"immobilie_id": o20, "typ": "Wohnung", "bezeichnung": "TEST-Leer", "flaeche": 30})
    mieter = _post(client, "/miete/mieter", {"vorname": "TEST", "nachname": "Faktormieter"})
    for einheit in (e20, e0):
        _post(client, "/miete/vertraege", {"einheit_id": einheit, "mieter_id": mieter, "startdatum": "2024-01-01",
                                           "erste_kondition": {"kaltmiete": 300}})
    assert client.put(f"/mietwert/objekte/{o20}", json={"ort_id": None, "ansatz": {"art": "faktor", "wert": "20"}}).status_code == 200

    v = client.get("/banktabellen/vorschau").json()
    zeilen = {z["kuerzel"]: z for z in v["finanzierung"]}
    assert v["faktor_einheitlich"] is None
    assert Decimal(zeilen["TEST-ETW1"]["faktor"]) == 15 and Decimal(zeilen["TEST-F20"]["faktor"]) == 20
    assert Decimal(zeilen["TEST-F20"]["marktwert"]) == Decimal("72000.00")  # 300 × 12 × 20
    assert zeilen["TEST-F0"]["marktwert"] is None and zeilen["TEST-F0"]["ltv"] is None and zeilen["TEST-F0"]["ltv_quelle"] is None
    assert Decimal(zeilen["TEST-F0"]["jahresnettokaltmiete"]) == Decimal("3600.00")
    assert zeilen["TEST-Leer"]["jahresnettokaltmiete"] is None and zeilen["TEST-Leer"]["marktwert"] is None
    assert any("TEST-F0: Kein Bewertungsansatz" in h for h in v["hinweise"])
    assert any("TEST-Leer" in h and "keine geschätzte Marktmiete" in h for h in v["hinweise"])
    text = client.get("/banktabellen/export.csv", params={"tabelle": 1}).content.decode("utf-8-sig")
    assert text.splitlines()[0].startswith("Kürzel;Geschätzter Marktwert [EUR];")  # kein einheitlicher Faktor im Kopf
