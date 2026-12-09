"""Übergabepaket für die Steuerberatung mit synthetischen TEST-Werten (siehe tests/TESTDATEN.md)."""
import csv
import io
import zipfile
from decimal import Decimal

from test_kostenserien import stamm  # noqa: F401  (Fixture für den Grundsteuerbescheid)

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
    for name in namen - {"aufstellung.pdf"} - set(belege):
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


def test_grundsteuerrate_mit_bescheid_als_beleg(client, stamm):
    from test_grundsteuer import PFAD, bescheiddaten
    from test_grundsteuer_abgleich import _beleg
    from test_kostenserien import importieren, post

    werte = stamm
    immo, einheit, _, konto, _ = werte
    bank = importieren(client, konto, ("15.02.2026", "-490,00", "TEST-Stadtkasse"))[0]
    detail = post(client, f"/bankumsaetze/{bank['id']}/zuordnungen", {
        "anteile": [{"ziel": "ausgabe", "ausgabe_neu": {"immobilie_id": immo, "einheit_id": einheit, "kategorie": "grundsteuer"}}],
    })
    ausgabe = detail["zuordnungen"][0]["ausgabe_id"]
    bescheid_beleg = _beleg(client, "immobilie", immo, "TEST-Bescheid")
    post(client, PFAD, bescheiddaten(werte, dokument_id=bescheid_beleg,
                                     auswahl=[{"termin": "2026-02-15", "ausgabe_id": ausgabe}]))
    assert client.get(f"/ausgaben/{ausgabe}").json()["dokument_id"] is None  # Rate ohne eigenen Beleg

    z = _paket(client, immobilie_id=immo, jahr=2026)
    posten = _csv(z.read("einzelposten.csv"))
    rate = next(p for p in posten if p[10] == f"ausgabe:{ausgabe}")
    assert rate[0] == "B0001" and rate[11].startswith("belege/B0001_2026-02-15_")
    assert z.read(rate[11]).startswith(b"%PDF-1.4\n%TEST-Bescheid")
