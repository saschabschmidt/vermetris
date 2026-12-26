"""WEG-Jahresabrechnung je Einheit und Wirtschaftsjahr."""
from decimal import Decimal

PFAD = "/weg-abrechnungen"


def _stamm(client):
    objekt = client.post("/immobilien/", json={"name": "TEST-WEG-Haus", "adresse": "TEST-Weg 1", "bundesland": "NW"}).json()["id"]
    einheit = client.post("/einheiten/", json={"immobilie_id": objekt, "typ": "Wohnung"}).json()["id"]
    return objekt, einheit


def _beleg(client, typ, ziel, inhalt=b"TEST-WEG"):
    r = client.post("/dokumente", data={"objekt_typ": typ, "objekt_id": ziel, "kategorie": "abrechnung"},
                    files={"datei": ("TEST-Jahresabrechnung.pdf", b"%PDF-1.4\n%" + inhalt + b"\n%%EOF\n", "application/pdf")})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _daten(einheit, **mehr):
    return {
        "einheit_id": einheit, "von": "2025-01-01", "bis": "2025-12-31", "beschluss_am": "2026-05-20",
        "vorschuesse_soll": "3000.00", "ruecklage_zufuehrung": "600.00", "ruecklage_entnahme_erhaltung": "250.00",
        "positionen": [
            {"kategorie": "allgemeinstrom", "bezeichnung": "Allgemeinstrom", "belegstelle": "S. 2, Nr. 1",
             "gesamt": "1200.00", "schluessel": "MEA", "zaehler": "85", "nenner": "1000", "umlagefaehig": True},
            {"kategorie": "verwaltung", "bezeichnung": "Verwaltervergütung", "belegstelle": "S. 2, Nr. 2",
             "gesamt": "4800.00", "schluessel": "Einheiten", "zaehler": "1", "nenner": "12"},
            {"kategorie": "heizung_warmwasser", "bezeichnung": "Heizkosten laut Messdienst", "belegstelle": "S. 3",
             "gesamt": "30000.00", "anteil": "1350.55", "umlagefaehig": True},
        ],
        **mehr,
    }


def test_anlegen_mit_anteilen_und_summen(client):
    _, einheit = _stamm(client)
    beleg = _beleg(client, "einheit", einheit)
    r = client.post(PFAD, json=_daten(einheit, dokument_id=beleg))
    assert r.status_code == 201, r.text
    a = r.json()
    assert [Decimal(p["anteil"]) for p in a["positionen"]] == [Decimal("102.00"), Decimal("400.00"), Decimal("1350.55")]
    assert [p["nummer"] for p in a["positionen"]] == [1, 2, 3]
    assert Decimal(a["kosten"]) == Decimal("1852.55")
    assert Decimal(a["umlagefaehig"]) == Decimal("1452.55")
    assert Decimal(a["nicht_umlagefaehig"]) == Decimal("400.00")
    # Kostenzeilen 1.852,55 − Vorschüsse 3.000 = Erstattung 1.147,45; Zuführung und Entnahme wirken nicht auf die Spitze.
    assert Decimal(a["abrechnungsspitze"]) == Decimal("-1147.45")
    assert [x["id"] for x in client.get(PFAD, params={"einheit_id": einheit}).json()] == [a["id"]]


def test_zufuehrung_zaehlt_je_nach_verwaltung_zur_spitze(client):
    _, einheit = _stamm(client)
    a = client.post(PFAD, json=_daten(einheit)).json()
    assert a["zufuehrung_in_spitze"] is False
    r = client.put(f"{PFAD}/{a['id']}", json=_daten(einheit, zufuehrung_in_spitze=True))
    assert r.status_code == 200, r.text
    # Kostenzeilen 1.852,55 + Zuführung 600 − Vorschüsse 3.000; die Entnahme von 250 wirkt weiter nicht.
    assert r.json()["zufuehrung_in_spitze"] is True
    assert Decimal(r.json()["abrechnungsspitze"]) == Decimal("-547.45")
    # Die Zuführung ist keine Kostenposition: Kosten der Einheit und Umlage bleiben gleich.
    assert (r.json()["kosten"], r.json()["umlagefaehig"]) == (a["kosten"], a["umlagefaehig"])
    r = client.put(f"{PFAD}/{a['id']}", json=_daten(einheit, zufuehrung_in_spitze=True, ruecklage_zufuehrung=None))
    assert r.status_code == 422 and "Zuführung zur Rücklage" in r.text, r.text


def test_ohne_vorschuesse_keine_abrechnungsspitze(client):
    _, einheit = _stamm(client)
    r = client.post(PFAD, json=_daten(einheit, vorschuesse_soll=None))
    assert r.status_code == 201, r.text
    assert r.json()["abrechnungsspitze"] is None


def test_belegstelle_ohne_angabe_ist_die_positionsnummer(client):
    _, einheit = _stamm(client)
    d = _daten(einheit)
    for p in d["positionen"][1:]:
        del p["belegstelle"]
    r = client.post(PFAD, json=d)
    assert r.status_code == 201, r.text
    assert [p["belegstelle"] for p in r.json()["positionen"]] == ["S. 2, Nr. 1", "Pos. 2", "Pos. 3"]
    # Eine eingetragene Stelle darf nicht mit der vergebenen Positionsnummer zusammenfallen.
    d["positionen"][0]["belegstelle"] = "pos. 2"
    r = client.put(f"{PFAD}/{r.json()['id']}", json=d)
    assert r.status_code == 422 and "schon vergeben" in r.text, r.text


def test_reihenfolge_aendern(client):
    _, einheit = _stamm(client)
    d = _daten(einheit)
    del d["positionen"][0]["belegstelle"]
    a = client.post(PFAD, json=d).json()
    assert a["positionen"][0]["belegstelle"] == "Pos. 1"
    d["positionen"] = [d["positionen"][i] for i in (2, 0, 1)]
    r = client.put(f"{PFAD}/{a['id']}", json=d)
    assert r.status_code == 200, r.text
    neu = client.get(f"{PFAD}/{a['id']}").json()
    # Positionen ohne eigene Belegstelle tragen die Nummer der neuen Reihenfolge.
    assert [(p["nummer"], p["bezeichnung"], p["belegstelle"]) for p in neu["positionen"]] == [
        (1, "Heizkosten laut Messdienst", "S. 3"), (2, "Allgemeinstrom", "Pos. 2"), (3, "Verwaltervergütung", "S. 2, Nr. 2")]
    assert (neu["kosten"], neu["abrechnungsspitze"]) == (a["kosten"], a["abrechnungsspitze"])


def test_pruefungen(client):
    objekt, einheit = _stamm(client)
    anderes = client.post("/immobilien/", json={"name": "TEST-Anderes", "adresse": "TEST-Weg 2", "bundesland": "NW"}).json()["id"]
    fremder_beleg = _beleg(client, "immobilie", anderes, b"TEST-fremd")

    def fehler(daten, text):
        r = client.post(PFAD, json=daten)
        assert r.status_code == 422, r.text
        assert text in r.text, r.text

    def mit_position(**aenderung):
        d = _daten(einheit)
        d["positionen"][0] = {**d["positionen"][0], **aenderung}
        return d

    fehler(_daten(einheit, dokument_id=fremder_beleg), "Einheit oder ihrem Objekt")
    fehler(_daten(einheit, bis="2024-12-31"), "endet vor")
    fehler(mit_position(kategorie="verwaltung"), "nicht auf Mieter umlegbar")
    fehler(mit_position(kategorie="hausgeld_umlagefaehig", umlagefaehig=False), "keine Kostenpositionen")
    fehler(mit_position(kategorie="gibtsnicht"), "Unbekannte Kostenart")
    fehler(mit_position(schluessel=None), "Schlüssel mit Zähler")
    fehler(mit_position(nenner=None), "Zähler und Nenner zusammen")
    fehler(mit_position(zaehler="1001"), "größer als der Nenner")
    fehler(mit_position(belegstelle="s. 2,  nr. 2"), "schon vergeben")
    fehler(mit_position(zaehler=None, nenner=None, schluessel=None, umlagefaehig=False), "Anteil der Einheit")
    fehler(mit_position(kategorie="kabel_grundgebuehren"), "Telekommunikationskosten")
    fehler(mit_position(zaehler=None, nenner=None, schluessel=None, anteil="1000.00"), "direkt der Einheit zugeordnet")

    assert client.post(PFAD, json=_daten(einheit, dokument_id=_beleg(client, "immobilie", objekt))).status_code == 201
    fehler(_daten(einheit, von="2025-07-01", bis="2026-06-30"), "überschneidet")


def test_aendern_loeschen_und_sperren(client):
    objekt, einheit = _stamm(client)
    beleg = _beleg(client, "immobilie", objekt)
    a = client.post(PFAD, json=_daten(einheit, dokument_id=beleg)).json()
    pfad = f"{PFAD}/{a['id']}"

    neu = _daten(einheit, dokument_id=beleg)
    neu["positionen"] = neu["positionen"][:1]
    r = client.put(pfad, json=neu)
    assert r.status_code == 200, r.text
    assert len(r.json()["positionen"]) == 1 and Decimal(r.json()["kosten"]) == Decimal("102.00")

    # Beleg und Einheit lassen sich nicht löschen, solange die Abrechnung sie nutzt.
    assert client.delete(f"/dokumente/{beleg}").status_code == 409
    r = client.delete(f"/einheiten/{einheit}")
    assert r.status_code == 409 and "WEG-Jahresabrechnungen" in r.text

    assert client.delete(pfad).status_code == 204
    assert client.get(pfad).status_code == 404
    assert client.get(PFAD, params={"einheit_id": einheit}).json() == []
    assert client.delete(f"/dokumente/{beleg}").status_code == 204


def test_liste_braucht_einheiten(client):
    assert client.get(PFAD).status_code == 422


def test_steueraufstellung_weist_ruecklagenentnahme_als_hinweis_aus(client):
    objekt, einheit = _stamm(client)
    assert client.post(PFAD, json=_daten(einheit)).status_code == 201
    aufstellung = client.get("/steuer/aufstellung", params={"immobilie_id": objekt, "jahr": 2025}).json()
    hinweis = next(h for h in aufstellung["hinweise"] if "Erhaltungsrücklage" in h)
    assert "250,00" in hinweis and "Steuerberatung" in hinweis
    vorjahr = client.get("/steuer/aufstellung", params={"immobilie_id": objekt, "jahr": 2024}).json()
    assert not any("Erhaltungsrücklage" in h for h in vorjahr["hinweise"])


def test_direkt_zugeordnet_und_abweichender_anteil(client):
    _, einheit = _stamm(client)
    d = _daten(einheit)
    d["positionen"][0] = {"kategorie": "muell_strassenreinigung", "bezeichnung": "Müll direkt", "belegstelle": "S. 5, Nr. 3",
                          "gesamt": "180.00", "anteil": "180.00", "umlagefaehig": True}
    d["positionen"][1]["anteil"] = "400.01"  # Anteil laut Einzelabrechnung, weicht um einen Cent von 4.800 × 1/12 ab
    d["positionen"].append({"kategorie": "sonstiges", "bezeichnung": "Zinserträge", "belegstelle": "S. 4",
                            "gesamt": "-120.00", "schluessel": "MEA", "zaehler": "85", "nenner": "1000"})
    r = client.post(PFAD, json=d)
    assert r.status_code == 201, r.text
    anteile = [Decimal(p["anteil"]) for p in r.json()["positionen"]]
    assert anteile == [Decimal("180.00"), Decimal("400.01"), Decimal("1350.55"), Decimal("-10.20")]
    assert Decimal(r.json()["umlagefaehig"]) == Decimal("1530.55")
