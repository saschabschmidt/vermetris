"""Übergabepaket für die Steuerberatung mit synthetischen TEST-Werten (siehe tests/TESTDATEN.md)."""
import csv
import io
import zipfile
from decimal import Decimal

BELEG = b"%PDF-1.4\nTEST-Rechnung Dachrinne\n%%EOF\n"


def _stamm(client):
    o = client.post("/immobilien/", json={"name": "TEST-Lindenhof", "adresse": "TEST-Weg 12", "bundesland": "NW"}).json()["id"]
    e = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "TEST-WE1"}).json()["id"]
    m = client.post("/miete/mieter", json={"vorname": "TEST-Vorname", "nachname": "TEST-Becker"}).json()["id"]
    v = client.post("/miete/vertraege", json={"einheit_id": e, "mieter_id": m, "startdatum": "2025-01-01",
                                              "erste_kondition": {"kaltmiete": 800, "nk_vorauszahlung": 150}}).json()["id"]
    return o, e, v


def _zahlen(client, v, tag, monat):
    konto = client.get(f"/miete/vertraege/{v}/mietkonto").json()
    fs = [f for f in konto["forderungen"] if f["monat"] == monat]
    zid = client.post("/miete/zahlungen", json={"mietvertrag_id": v, "datum": tag, "betrag": 950, "art": "miete"}).json()["id"]
    r = client.post(f"/miete/zahlungen/{zid}/zuordnungen", json=[{"forderung_id": f["id"], "betrag": f["betrag"]} for f in fs])
    assert r.status_code == 201, r.text


def _csv(daten: bytes) -> list[list[str]]:
    return list(csv.reader(io.StringIO(daten.decode("utf-8-sig")), delimiter=";"))


def _summe(zeilen, bereich):
    return sum((Decimal(z[5].replace(",", ".")) for z in zeilen[1:] if z[1] == bereich and z[2] != "Summe"), Decimal(0))


def test_uebergabepaket_mit_belegen_und_summen(client):
    o, e, v = _stamm(client)
    r = client.post("/erwerbe", json={"datum": "2024-04-15", "kaufpreis": 300000, "nebenkosten": 30000, "einheit_ids": [e],
                                     "gebaeudeanteil_methode": "kaufvertrag", "gebaeudeanteil": 80, "afa_satz": 2, "baujahr": 1990})
    assert r.status_code == 201, r.text
    _zahlen(client, v, "2025-01-05", "2025-01-01")
    _zahlen(client, v, "2025-02-04", "2025-02-01")
    upload = client.post("/dokumente", data={"objekt_typ": "einheit", "objekt_id": e, "kategorie": "rechnung",
                                             "dokument_datum": "2025-05-20"},
                         files={"datei": ("TEST-Rechnung.pdf", BELEG, "application/pdf")})
    assert upload.status_code == 201, upload.text
    dok = upload.json()["id"]
    mit = client.post("/ausgaben", json={"datum": "2025-05-20", "bezahlt_am": "2025-05-28", "immobilie_id": o, "einheit_id": e,
                                         "lieferant": "TEST-Dachdecker", "rechnungsnummer": "TEST-R-1",
                                         "positionen": [{"kategorie": "instandhaltung", "betrag": 412.5}]})
    assert mit.status_code == 201, mit.text
    beleg = client.patch(f"/ausgaben/{mit.json()['id']}", json={"dokument_id": dok})
    assert beleg.status_code == 200, beleg.text
    ohne = client.post("/ausgaben", json={"datum": "2025-03-01", "bezahlt_am": "2025-03-01", "immobilie_id": o,
                                          "lieferant": "TEST-Gemeinde", "positionen": [
                                              {"kategorie": "grundsteuer", "betrag": 200}, {"kategorie": "weg_ruecklage", "betrag": 100}]})
    assert ohne.status_code == 201, ohne.text

    a = client.get("/steuer/aufstellung", params={"immobilie_id": o, "jahr": 2025}).json()
    antwort = client.get("/steuer/paket.zip", params={"immobilie_id": o, "jahr": 2025})
    assert antwort.status_code == 200, antwort.text
    assert antwort.headers["content-type"] == "application/zip"
    assert "uebergabe_2025_TEST" in antwort.headers["content-disposition"]
    z = zipfile.ZipFile(io.BytesIO(antwort.content))
    namen = set(z.namelist())
    assert {"aufstellung.pdf", "aufstellung.csv", "einzelposten.csv", "afa-verzeichnis.csv", "liesmich.txt"} <= namen
    belege = [n for n in namen if n.startswith("belege/")]
    assert len(belege) == 1, z.read("liesmich.txt").decode("utf-8")
    assert len(belege) == 1 and belege[0].startswith("belege/B0001_2025-05-28_") and belege[0].endswith("412,50.pdf")
    assert z.read(belege[0]) == BELEG
    assert z.read("aufstellung.pdf").startswith(b"%PDF")
    assert z.read("aufstellung.csv") == client.get("/steuer/aufstellung/csv", params={"immobilie_id": o, "jahr": 2025}).content

    posten = _csv(z.read("einzelposten.csv"))
    assert posten[0][:6] == ["Belegnr.", "Bereich", "Zeile der Aufstellung", "Gruppe", "Datum", "Betrag (EUR)"]
    assert _summe(posten, "Einnahmen") == Decimal(str(a["einnahmen_summe"]))
    assert _summe(posten, "Werbungskosten") == Decimal(str(a["werbungskosten_summe"]))
    assert _summe(posten, "Nicht abgezogen") == sum(Decimal(str(x["betrag"])) for x in a["nicht_abziehbar"])
    dach = next(p for p in posten if p[8] == "TEST-Dachdecker")
    assert dach[0] == "B0001" and dach[9] == "TEST-R-1" and dach[11] == belege[0] and dach[7] == "TEST-WE1"

    afa = _csv(z.read("afa-verzeichnis.csv"))
    assert afa[1][7] == "5280,00" and afa[-1][0] == "Summe"

    liesmich = z.read("liesmich.txt").decode("utf-8")
    assert "Übergabepaket Vermietung und Verpachtung 2025" in liesmich
    assert "Ohne hinterlegten Beleg (2 Posten" in liesmich and "TEST-Gemeinde" in liesmich

    # Keine Mieternamen im Paket
    for name in namen - {"aufstellung.pdf", "werte-anlage-v.pdf"} - set(belege):
        assert "TEST-Becker" not in z.read(name).decode("utf-8-sig")


def test_uebergabepaket_ohne_auswahl(client):
    assert client.get("/steuer/paket.zip", params={"jahr": 2025}).status_code == 422
    assert client.get("/steuer/paket.zip", params={"immobilie_id": 999999, "jahr": 2025}).status_code == 404


def _paket(client, **params):
    antwort = client.get("/steuer/paket.zip", params={"jahr": 2025, **params})
    assert antwort.status_code == 200, antwort.text
    return zipfile.ZipFile(io.BytesIO(antwort.content))


def _aufstellung(client, **params):
    antwort = client.get("/steuer/aufstellung", params={"jahr": 2025, **params})
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def _summen_passen(z, a):
    posten = _csv(z.read("einzelposten.csv"))
    assert _summe(posten, "Einnahmen") == Decimal(str(a["einnahmen_summe"]))
    assert _summe(posten, "Werbungskosten") == Decimal(str(a["werbungskosten_summe"]))
    assert _summe(posten, "Nicht abgezogen") == sum((Decimal(str(x["betrag"])) for x in a["nicht_abziehbar"]), Decimal(0))
    return posten


def test_aktenzeichen_mit_schluessel_und_ueber_zwei_objekte(client):
    o = client.post("/immobilien/", json={"name": "TEST-MFH", "adresse": "TEST-Weg 1"}).json()["id"]
    p = client.post("/immobilien/", json={"name": "TEST-Garagenhof", "adresse": "TEST-Weg 2"}).json()["id"]
    we = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "TEST-WE", "flaeche": 80,
                                          "grundsteuer_aktenzeichen": "TEST-AZ"}).json()["id"]
    client.post("/einheiten/", json={"immobilie_id": o, "typ": "Garage", "bezeichnung": "TEST-GA", "flaeche": 20,
                                     "grundsteuer_aktenzeichen": "TEST-AZ2"})
    sp = client.post("/einheiten/", json={"immobilie_id": p, "typ": "Stellplatz", "bezeichnung": "TEST-SP",
                                          "grundsteuer_aktenzeichen": "TEST-AZ"}).json()["id"]
    for objekt, einheit, betrag in ((o, we, 1000), (o, None, 500), (p, sp, 120)):
        r = client.post("/ausgaben", json={"datum": "2025-03-01", "bezahlt_am": "2025-03-01", "immobilie_id": objekt,
                                           "einheit_id": einheit, "lieferant": f"TEST-Firma {betrag}",
                                           "positionen": [{"kategorie": "instandhaltung", "betrag": betrag}]})
        assert r.status_code == 201, r.text

    # Ein Objekt, ein Aktenzeichen: gemeinsame Kosten nach Wohnfläche aufgeteilt (80 %)
    a = _aufstellung(client, immobilie_id=o, aktenzeichen="TEST-AZ")
    posten = _summen_passen(_paket(client, immobilie_id=o, aktenzeichen="TEST-AZ"), a)
    gemeinsam = next(z for z in posten if z[8] == "TEST-Firma 500")
    assert gemeinsam[5] == "400,00" and gemeinsam[7] == ""

    # Aktenzeichen über beide Objekte
    a = _aufstellung(client, aktenzeichen="TEST-AZ")
    posten = _summen_passen(_paket(client, aktenzeichen="TEST-AZ"), a)
    assert {z[6] for z in posten[1:] if z[2] != "Summe"} == {"TEST-MFH", "TEST-Garagenhof"}


def test_erwerbsnebenkosten_mit_beleg(client):
    o, e, _ = _stamm(client)
    erwerb = client.post("/erwerbe", json={"datum": "2024-12-01", "kaufpreis": 200000, "einheit_ids": [e]}).json()
    dok = client.post("/dokumente", data={"objekt_typ": "erwerb", "objekt_id": str(erwerb["id"]), "kategorie": "sonstiges"},
                      files={"datei": ("TEST-Notar.pdf", BELEG, "application/pdf")}).json()["id"]
    pos = [{"art": "notar_grundschuld", "betrag": 800, "bezahlt_am": "2025-01-20", "beleg_dokument_id": dok}]
    r = client.patch(f"/erwerbe/{erwerb['id']}", json={"nebenkosten_positionen": pos})
    assert r.status_code == 200, r.text
    assert r.json()["nebenkosten_positionen"][0]["steuer"] in ("finanzierung", "sofort")

    a = _aufstellung(client, immobilie_id=o)
    z = _paket(client, immobilie_id=o)
    posten = _summen_passen(z, a)
    notar = next(x for x in posten if x[2] == "Finanzierungs- und sofort abziehbare Kosten aus dem Erwerb")
    assert notar[5] == "800,00" and notar[0] == "B0001" and notar[11].startswith("belege/B0001_2025-01-20_")
    assert z.read(notar[11]) == BELEG


def _hochladen(client, objekt_typ, objekt_id, kategorie, datum, beschreibung=None, name="TEST-Schreiben.pdf"):
    daten = {"objekt_typ": objekt_typ, "objekt_id": str(objekt_id), "kategorie": kategorie, "dokument_datum": datum}
    if beschreibung:
        daten["beschreibung"] = beschreibung
    inhalt = BELEG.replace(b"%%EOF", f"% TEST-{objekt_typ}-{kategorie}-{datum}\n%%EOF".encode())  # je Upload eigene Datei
    r = client.post("/dokumente", data=daten, files={"datei": (name, inhalt, "application/pdf")})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_bescheinigungen_und_kontoauszug(client, db_session):
    from datetime import date, datetime

    from app.models_extensions import Bankkonto, BankImportLauf, BankUmsatz, BankZuordnung

    o, e, v = _stamm(client)
    zid = client.post("/miete/zahlungen", json={"mietvertrag_id": v, "datum": "2025-01-05", "betrag": 950, "art": "miete"}).json()["id"]
    aid = client.post("/ausgaben", json={"datum": "2025-05-20", "bezahlt_am": "2025-05-28", "immobilie_id": o, "einheit_id": e,
                                         "lieferant": "TEST-Dachdecker", "positionen": [{"kategorie": "instandhaltung", "betrag": 412.5}]})
    assert aid.status_code == 201, aid.text
    d = client.post("/finanzierung/darlehen", json={"immobilie_id": o, "kreditgeber": "TEST-Bank", "ursprungsbetrag": 100000})
    assert d.status_code in (200, 201), d.text
    darlehen = d.json()["id"]

    # Bescheinigungen: nach Datum (Folgejahr) oder Jahreszahl in der Beschreibung; andere Jahre und Mieterschreiben nicht
    _hochladen(client, "darlehen", darlehen, "zinsbescheinigung", "2026-02-10")
    _hochladen(client, "darlehen", darlehen, "zinsbescheinigung", "2025-02-10", "Zinsbescheinigung 2024")
    _hochladen(client, "immobilie", o, "abrechnung", "2026-12-01", "Hausgeldabrechnung 2025")
    _hochladen(client, "einheit", e, "betriebskosten", "2025-03-01")
    _hochladen(client, "mietvertrag", v, "betriebskosten", "2026-03-01", "Abrechnung 2025 an TEST-Becker")

    # Bankumsätze: Miete und Ausgabe zugeordnet, ein dritter Umsatz ohne Bezug zum Paket
    k = Bankkonto(name="TEST-Giro", iban="DE02120300000000202051", art="objekt", aktiv=True)
    db_session.add(k)
    db_session.commit()
    lauf = BankImportLauf(bankkonto_id=k.id, zeitpunkt=datetime(2026, 1, 2), sha256="x" * 64, groesse=1, profil_json="{}",
                          zeilen=3, importiert=3, dubletten=0, fehler=0, status="importiert")
    db_session.add(lauf)
    db_session.commit()

    def umsatz(nr, tag, betrag, gegenpartei, zweck):
        u = BankUmsatz(bankkonto_id=k.id, importlauf_id=lauf.id, quellzeile=nr, buchungstag=tag, betrag=Decimal(betrag),
                       waehrung="EUR", gegenpartei=gegenpartei, verwendungszweck=zweck, fingerprint=f"TEST-fp-{nr}", status="zugeordnet")
        db_session.add(u)
        db_session.commit()
        return u

    miete = umsatz(1, date(2025, 1, 5), "950", "TEST-Becker", "Miete Januar TEST-Becker")
    dach = umsatz(2, date(2025, 5, 28), "-412.50", "TEST-Dachdecker", "TEST-Rechnung 7")
    umsatz(3, date(2025, 6, 1), "-50", "TEST-Privat", "nicht im Paket")
    db_session.add_all([
        BankZuordnung(bankumsatz_id=miete.id, ziel="mietzahlung", betrag=Decimal("950"), zahlung_id=zid, mietvertrag_id=v,
                      status="bestaetigt", erstellt_am=datetime(2026, 1, 2)),
        BankZuordnung(bankumsatz_id=dach.id, ziel="ausgabe", betrag=Decimal("412.50"), ausgabe_id=aid.json()["id"],
                      status="bestaetigt", erstellt_am=datetime(2026, 1, 2)),
    ])
    db_session.commit()

    z = _paket(client, immobilie_id=o)
    namen = set(z.namelist())
    bescheinigungen = sorted(n for n in namen if n.startswith("bescheinigungen/"))
    assert bescheinigungen == ["bescheinigungen/S01_Zinsbescheinigung_2026-02-10.pdf",
                               "bescheinigungen/S02_Abrechnung_2026-12-01.pdf"], z.read("liesmich.txt").decode("utf-8")
    assert z.read(bescheinigungen[0]).startswith(b"%PDF") and b"TEST-darlehen-zinsbescheinigung-2026-02-10" in z.read(bescheinigungen[0])

    auszug = _csv(z.read("kontoauszug-auszug.csv"))
    assert auszug[0][:5] == ["Buchungstag", "Valuta", "Konto", "Betrag des Umsatzes (EUR)", "davon im Paket (EUR)"]
    assert len(auszug) == 3
    mietzeile, dachzeile = auszug[1], auszug[2]
    assert mietzeile[0] == "05.01.2025" and mietzeile[4] == "950,00"
    assert mietzeile[5] == f"Mietpartei (Vertrag Nr. {v})" and mietzeile[6] == ""
    assert dachzeile[3] == "-412,50" and dachzeile[4] == "-412,50" and dachzeile[5] == "TEST-Dachdecker"
    assert dachzeile[6] == "TEST-Rechnung 7" and "DE02 •••• 2051" in dachzeile[2]

    liesmich = z.read("liesmich.txt").decode("utf-8")
    assert "bescheinigungen/: 2 Bescheinigungen" in liesmich and "kontoauszug-auszug.csv: 2 Bankumsätze" in liesmich

    for name in namen - {"aufstellung.pdf", "werte-anlage-v.pdf"}:
        if not name.startswith(("belege/", "bescheinigungen/")):
            text = z.read(name).decode("utf-8-sig")
            assert "TEST-Becker" not in text and "TEST-Privat" not in text and "DE02120300000000202051" not in text


def test_bezugsjahr_von_schreiben():
    from datetime import date

    from app.reports.steuerpaket_anlagen import bezugsjahr_passt

    assert bezugsjahr_passt("Zinsbescheinigung 2025", date(2027, 1, 1), 2025) == "Jahr in der Beschreibung"
    assert bezugsjahr_passt("Hausgeld 2024 und 2025", None, 2025) == "Jahr in der Beschreibung"
    assert bezugsjahr_passt("Abrechnung 2024", date(2026, 1, 10), 2025) is None
    assert bezugsjahr_passt(None, date(2025, 12, 1), 2025) == "Datum des Schreibens"
    assert bezugsjahr_passt("", date(2026, 11, 30), 2025) == "Datum des Schreibens"
    assert bezugsjahr_passt(None, date(2025, 11, 30), 2025) is None
    assert bezugsjahr_passt(None, date(2026, 12, 1), 2025) is None
    assert bezugsjahr_passt("Rechnung Nr. 120251", date(2026, 3, 1), 2025) == "Datum des Schreibens"
    assert bezugsjahr_passt(None, None, 2025) is None
