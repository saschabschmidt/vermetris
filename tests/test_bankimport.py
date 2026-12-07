"""Bankumsatzimport: Lesen, Prüfen, Dubletten und Fehlerfälle."""
import json
import pathlib

from app.services import bankimport as bi

TESTDATEN = pathlib.Path(__file__).resolve().parent.parent / "docs" / "testdaten"
KONTO_A = (TESTDATEN / "bankumsatz-beispiel-konto-a.csv").read_bytes()
UNGUELTIG = (TESTDATEN / "bankumsatz-ungueltig.csv").read_bytes()


def _konto(client, name="Mietkonto", **extra):
    r = client.post("/bankkonten", json={"name": name, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def _vorschau(client, konto, roh, profil=None):
    data = {"bankkonto_id": str(konto)}
    if profil:
        data["profil"] = json.dumps(profil)
    return client.post("/bankimporte/vorschau", data=data, files={"datei": ("auszug.csv", roh, "text/csv")})


def _import(client, konto, roh, profil, **extra):
    data = {"bankkonto_id": str(konto), "profil": json.dumps(profil), **{k: (json.dumps(v) if isinstance(v, list) else str(v).lower() if isinstance(v, bool) else str(v)) for k, v in extra.items()}}
    return client.post("/bankimporte", data=data, files={"datei": ("auszug.csv", roh, "text/csv")})


def test_konto_iban_maskiert_und_loeschschutz(client):
    k = _konto(client, iban="DE02 1203 0000 0000 2020 51", bank="TEST-Volksbank Beispiel", art="gemischt")
    assert k["iban_maskiert"] == "DE02 •••• 2051" and k["art"] == "gemischt" and k["aktiv"] is True
    assert "iban" not in k
    assert client.patch(f"/bankkonten/{k['id']}", json={"aktiv": False}).json()["aktiv"] is False
    assert client.post("/bankkonten", json={"name": "x", "passwort": "geheim"}).status_code == 422  # keine Zugangsdaten
    v = _vorschau(client, k["id"], KONTO_A).json()
    _import(client, k["id"], KONTO_A, v["profil"])
    assert client.delete(f"/bankkonten/{k['id']}").status_code == 409


def test_vorschau_erkennt_format_und_spalten(client):
    k = _konto(client)
    r = _vorschau(client, k["id"], KONTO_A)
    assert r.status_code == 200, r.text
    v = r.json()
    p = v["profil"]
    assert p["trennzeichen"] == ";" and p["datumsformat"] == "TT.MM.JJJJ" and p["dezimal"] == "komma" and p["kopfzeile"] == 0
    assert p["spalten"] == {"buchungstag": "Buchungstag", "valuta": "Valuta", "betrag": "Betrag", "waehrung": "Waehrung",
                            "gegenpartei": "Name", "gegen_iban": "IBAN", "verwendungszweck": "Verwendungszweck",
                            "bank_id": "Transaktions-ID"}
    assert (v["zeilen_gesamt"], v["neu"], v["dubletten"], v["fehler"]) == (10, 10, 0, 0)
    assert v["eingang"] == 4050.0 and v["ausgang"] == -2353.4
    assert (v["von"], v["bis"]) == ("2026-01-05", "2026-01-13")
    assert v["datei_bereits_importiert"] is False
    # Zwei echte gleiche Zahlungen ohne Bank-ID bleiben beide erhalten, mit Prüfhinweis
    gleiche = [z for z in v["zeilen"] if z["verwendungszweck"] == "Miete Januar 2026 WE2"]
    assert [z["status"] for z in gleiche] == ["neu", "neu"] and all("mehrfach" in z["hinweis"] for z in gleiche)
    # nichts gespeichert
    assert client.get("/bankumsaetze", params={"bankkonto_id": k["id"]}).json() == []


def test_import_und_wiederholung(client):
    k = _konto(client)
    profil = _vorschau(client, k["id"], KONTO_A).json()["profil"]
    r = _import(client, k["id"], KONTO_A, profil)
    assert r.status_code == 201, r.text
    lauf = r.json()
    assert (lauf["importiert"], lauf["dubletten"], lauf["fehler"], lauf["status"]) == (10, 0, 0, "importiert")
    umsaetze = client.get("/bankumsaetze", params={"bankkonto_id": k["id"]}).json()
    assert len(umsaetze) == 10 and all(u["status"] == "offen" for u in umsaetze)
    miete = next(u for u in umsaetze if u["bank_id"] == "BANK-A-0001")
    assert (miete["betrag"], miete["buchungstag"], miete["gegenpartei"]) == (850.0, "2026-01-05", "Mieter Beispiel A")
    assert next(u for u in umsaetze if u["bank_id"] == "BANK-A-0010")["betrag"] == -23.9
    # Dieselbe Datei noch einmal → 0 neue Umsätze
    v2 = _vorschau(client, k["id"], KONTO_A).json()
    assert v2["datei_bereits_importiert"] is True and v2["neu"] == 0 and v2["dubletten"] == 10
    lauf2 = _import(client, k["id"], KONTO_A, profil).json()
    assert (lauf2["importiert"], lauf2["dubletten"], lauf2["status"]) == (0, 10, "wiederholung")
    assert len(client.get("/bankumsaetze", params={"bankkonto_id": k["id"]}).json()) == 10
    assert len(client.get("/bankimporte", params={"bankkonto_id": k["id"]}).json()) == 2
    konto = next(x for x in client.get("/bankkonten").json() if x["id"] == k["id"])
    assert (konto["umsaetze"], konto["offen"], konto["letzter_buchungstag"]) == (10, 10, "2026-01-13")


def test_dublette_ohne_id_nur_ausdruecklich(client):
    k = _konto(client)
    kopf = "Buchungstag;Betrag;Name;Verwendungszweck\n"
    erste = (kopf + "01.02.2026;500,00;Mieter D;Miete Februar\n").encode()
    profil = _vorschau(client, k["id"], erste).json()["profil"]
    assert _import(client, k["id"], erste, profil).json()["importiert"] == 1
    # überlappender Auszug: gleicher Umsatz erneut plus ein zweiter gleicher
    zweite = (kopf + "01.02.2026;500,00;Mieter D;Miete Februar\n01.02.2026;500,00;Mieter D;Miete Februar\n").encode()
    v = _vorschau(client, k["id"], zweite, profil).json()
    assert [z["status"] for z in v["zeilen"]] == ["dublette", "neu"]
    lauf = _import(client, k["id"], zweite, profil).json()
    assert lauf["importiert"] == 1
    # ausdrücklich übernehmen
    dritte = (kopf + "01.02.2026;500,00;Mieter D;Miete Februar\n").encode()
    assert _import(client, k["id"], dritte, profil, dubletten_uebernehmen=[99]).status_code == 422
    lauf3 = _import(client, k["id"], dritte, profil, dubletten_uebernehmen=[2]).json()
    assert lauf3["importiert"] == 1
    u = client.get("/bankumsaetze", params={"bankkonto_id": k["id"]}).json()
    assert len(u) == 3 and any("ausdrücklich übernommen" in (x["hinweis"] or "") for x in u)


def test_fehlerhafte_zeilen_brechen_ab(client):
    # Ungültiger Betrag und Fremdwährung
    k = _konto(client)
    v = _vorschau(client, k["id"], UNGUELTIG).json()
    assert v["fehler"] == 2 and v["neu"] == 0
    fehler = {z["quellzeile"]: " ".join(z["fehler"]) for z in v["zeilen"]}
    assert "1.2.3,45" in fehler[2] and "USD" in fehler[3]
    r = _import(client, k["id"], UNGUELTIG, v["profil"])
    assert r.status_code == 422 and "fehlerhaft" in r.json()["detail"]
    assert client.get("/bankumsaetze", params={"bankkonto_id": k["id"]}).json() == []
    lauf = _import(client, k["id"], UNGUELTIG, v["profil"], fehlerhafte_auslassen=True).json()
    assert (lauf["importiert"], lauf["fehler"]) == (0, 2)


def test_soll_haben_cp1252_und_formel_als_text(client):
    k = _konto(client)
    text = ("Kontoauszug Beispiel\n\nBuchungsdatum,Empfänger,Verwendungszweck,Soll,Haben\n"
            "2026-03-01,Hausverwaltung TEST-Müller,=HYPERLINK(\"http://x\"),\"1,234.50\",\n"
            "2026-03-02,Mieterin Ölberg,Miete März,,850.00\n")
    roh = text.encode("cp1252")
    v = _vorschau(client, k["id"], roh).json()
    p = v["profil"]
    assert (p["zeichensatz"], p["trennzeichen"], p["kopfzeile"], p["datumsformat"], p["dezimal"]) == ("cp1252", ",", 2, "JJJJ-MM-TT", "punkt")
    assert p["spalten"]["soll"] == "Soll" and p["spalten"]["haben"] == "Haben"
    betraege = [z["betrag"] for z in v["zeilen"]]
    assert betraege == [-1234.5, 850.0]
    assert v["zeilen"][0]["gegenpartei"] == "Hausverwaltung TEST-Müller"
    assert v["zeilen"][0]["verwendungszweck"].startswith("=HYPERLINK")  # nur Text, keine Auswertung


def test_profil_fehlende_spalte(client):
    k = _konto(client)
    profil = _vorschau(client, k["id"], KONTO_A).json()["profil"]
    profil["spalten"]["betrag"] = "Gibt es nicht"
    r = _vorschau(client, k["id"], KONTO_A, profil)
    assert r.status_code == 422 and "Gibt es nicht" in r.json()["detail"]


def test_grenzen(client):
    k = _konto(client)
    zu_gross = b"Buchungstag;Betrag\n" + b"01.01.2026;1,00\n" * (bi.MAX_BYTES // 16 + 1)
    assert _vorschau(client, k["id"], zu_gross).status_code == 413
    lang = ("Buchungstag;Betrag;Verwendungszweck\n01.01.2026;1,00;" + "x" * (bi.MAX_FELD + 1) + "\n").encode()
    v = _vorschau(client, k["id"], lang).json()
    assert v["fehler"] == 1


def test_betrag_streng():
    assert str(bi.betrag_lesen("1.234,56", "komma")) == "1234.56"
    assert str(bi.betrag_lesen("-79,50", "komma")) == "-79.50"
    assert str(bi.betrag_lesen("123,45-", "komma")) == "-123.45"
    assert str(bi.betrag_lesen("1,234.56", "punkt")) == "1234.56"
    for falsch, fmt in (("1.2.3,45", "komma"), ("12,345", "komma"), ("1.234,56", "punkt"), ("abc", "komma"), ("", "komma")):
        try:
            bi.betrag_lesen(falsch, fmt)
        except ValueError:
            continue
        raise AssertionError(f"{falsch} hätte abgelehnt werden müssen")


def test_typische_bankexporte_ohne_falsche_zuordnung(client):
    """Synthetische Dateien im typischen Aufbau (TEST-TEST-Sparkasse „CSV-CAMT“, TEST-Volksbank/TEST-TEST-GLS); nicht von der Bank verifiziert.

    „Lastschrift Ursprungsbetrag“ darf nicht als Betrag gelten, und Mandats-/End-to-End-Referenzen
    sind keine Transaktions-IDs: Sonst würden monatliche Lastschriften als Dubletten verworfen.
    """
    k = _konto(client)
    for datei, iban_spalte, gegen_spalte in (("bankumsatz-beispiel-csv-camt.csv", "Kontonummer/IBAN", "Beguenstigter/Zahlungspflichtiger"),
                                             ("bankumsatz-beispiel-kopfzeile.csv", "IBAN Zahlungsbeteiligter", "Name Zahlungsbeteiligter")):
        v = _vorschau(client, k["id"], (TESTDATEN / datei).read_bytes()).json()
        sp = v["profil"]["spalten"]
        assert sp["betrag"] == "Betrag" and sp["verwendungszweck"] == "Verwendungszweck" and "bank_id" not in sp
        assert sp["gegen_iban"] == iban_spalte and sp["gegenpartei"] == gegen_spalte and sp["valuta"] == "Valutadatum"
        assert v["fehler"] == 0 and v["dubletten"] == 0
        assert [z["betrag"] for z in v["zeilen"]][:2] == [-250.0, -250.0]


def test_kontoinhaber(client):
    """Kontoinhaber sind meist die Eigentümer der Einheiten, aber frei wählbar; auch Gemeinschaftskonten."""
    a = client.post("/eigentum/eigentuemer", json={"name": "Anna"}).json()["id"]
    b = client.post("/eigentum/eigentuemer", json={"name": "Ben"}).json()["id"]
    k = _konto(client, inhaber_ids=[b, a])
    assert sorted(k["inhaber_ids"]) == sorted([a, b]) and k["inhaber"] == ["Anna", "Ben"]
    assert client.patch(f"/bankkonten/{k['id']}", json={"inhaber_ids": [a]}).json()["inhaber"] == ["Anna"]
    assert client.patch(f"/bankkonten/{k['id']}", json={"inhaber_ids": [9999]}).status_code == 422
    assert client.patch(f"/bankkonten/{k['id']}", json={"inhaber_ids": []}).json()["inhaber"] == []
    assert _konto(client, "Ohne Inhaber")["inhaber"] == []


def test_volksbank_saldo_unterscheidet_gleiche_umsaetze(client):
    """TEST-Volksbank-Kopfzeile (Fachentscheidung vom 23.11.2026): ohne Transaktions-ID, aber mit „Saldo nach Buchung“."""
    k = _konto(client)
    kopf = (TESTDATEN / "bankumsatz-beispiel-kopfzeile.csv").read_text(encoding="utf-8").splitlines()[0]
    zeile = lambda saldo: f"Mietkonto;DE00;X;Bank;07.01.2026;07.01.2026;Mieter D;DE01;X;Gutschrift;Miete Januar;500,00;EUR;{saldo};;;;"
    erste = ("\n".join([kopf, zeile("1.500,00"), zeile("2.000,00")]) + "\n").encode()
    v = _vorschau(client, k["id"], erste).json()
    assert v["profil"]["spalten"]["saldo"] == "Saldo nach Buchung"
    assert [(z["status"], z["hinweis"]) for z in v["zeilen"]] == [("neu", None), ("neu", None)]
    assert _import(client, k["id"], erste, v["profil"]).json()["importiert"] == 2
    # überlappender Auszug: die zweite Zahlung ist schon da, eine dritte gleiche kommt dazu
    zweite = ("\n".join([kopf, zeile("2.000,00"), zeile("2.500,00")]) + "\n").encode()
    v2 = _vorschau(client, k["id"], zweite, v["profil"]).json()
    assert [z["status"] for z in v2["zeilen"]] == ["dublette", "neu"]
    assert _import(client, k["id"], zweite, v["profil"]).json()["importiert"] == 1
    salden = sorted(u["saldo"] for u in client.get("/bankumsaetze", params={"bankkonto_id": k["id"]}).json())
    assert salden == [1500.0, 2000.0, 2500.0]
