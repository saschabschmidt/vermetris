"""Referenzfälle für die Aufstellung über Objektgrenzen (E1)."""
import csv
import io

import pytest

PFAD = "/steuer/aufstellung"
JAHR = 2025
AZ = "TEST-AZ-1"
PARAMS = {"jahr": JAHR, "aktenzeichen": AZ}
EXPORTE = ("", "/csv", "/pdf")


def _post(client, pfad, daten, status=201):
    r = client.post(pfad, json=daten)
    assert r.status_code == status, r.text
    return r.json()


def _einheit(client, objekt, bezeichnung, zeichen, **daten):
    return _post(client, "/einheiten/", {"immobilie_id": objekt, "typ": "Wohnung",
                 "bezeichnung": bezeichnung, "grundsteuer_aktenzeichen": zeichen, **daten})["id"]


@pytest.fixture
def bestand(client):
    a = _post(client, "/immobilien/", {"name": "TEST-Objekt A", "adresse": "TEST-Adresse A"})["id"]
    s = _post(client, "/immobilien/", {"name": "TEST-Objekt S", "adresse": "TEST-Adresse S"})["id"]
    w = _einheit(client, a, "TEST-W1", AZ, flaeche=80, kaufpreisanteil=80000)
    p = _einheit(client, s, "TEST-P1", f" {AZ} ", typ="Stellplatz", mea_zaehler=1, mea_nenner=40, kaufpreisanteil=20000)
    return a, s, w, p


def _vertrag(client, w, p):
    mieter = _post(client, "/miete/mieter", {"vorname": "TEST-Vorname", "nachname": "TEST-Mieter"})["id"]
    return _post(client, "/miete/vertraege", {
        "einheit_id": w, "weitere_einheit_ids": [p], "mieter_id": mieter, "startdatum": f"{JAHR}-01-01",
        "erste_kondition": {"kaltmiete": 700, "stellplatzmiete": 40},
    })["id"]


def _mieten(client, w, p):
    vertrag = _vertrag(client, w, p)
    konto = client.get(f"/miete/vertraege/{vertrag}/mietkonto").json()
    for monat in range(1, 13):
        prefix = f"{JAHR}-{monat:02d}"
        forderungen = [f for f in konto["forderungen"] if f["monat"] == prefix + "-01"]
        assert {f["einheit_id"]: f["betrag"] for f in forderungen} == {w: 700, p: 40}
        zahlung = _post(client, "/miete/zahlungen", {
            "mietvertrag_id": vertrag, "datum": prefix + "-15", "betrag": 740, "art": "miete",
        })["id"]
        _post(client, f"/miete/zahlungen/{zahlung}/zuordnungen", [
            {"forderung_id": f["id"], "betrag": f["betrag"]} for f in forderungen
        ])
    return vertrag


def _grundsteuer(client, objekt, einheit, betrag):
    _post(client, "/ausgaben", {"datum": f"{JAHR}-03-01", "bezahlt_am": f"{JAHR}-03-01",
          "immobilie_id": objekt, "einheit_id": einheit,
          "positionen": [{"kategorie": "grundsteuer", "betrag": betrag}]})


def _aufstellung(client, **params):
    r = client.get(PFAD, params={**PARAMS, **params})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize("betrag_a,betrag_s", [(400, 0), (340, 60)])
def test_grundsteuer_und_gemeinsamer_mietvertrag(client, bestand, betrag_a, betrag_s):
    a, s, w, p = bestand
    _mieten(client, w, p)
    _grundsteuer(client, a, w, betrag_a)
    if betrag_s:
        _grundsteuer(client, s, p, betrag_s)

    gesamt = _aufstellung(client)
    assert gesamt["immobilie_id"] is None
    assert gesamt["objekte"] == [
        {"immobilie_id": a, "name": "TEST-Objekt A"}, {"immobilie_id": s, "name": "TEST-Objekt S"},
    ]
    assert gesamt["auswahl_einheiten"] == ["TEST-W1", "TEST-P1"]
    # 12 × (700 € + 40 €) und unabhängig von der Buchung 400 € Grundsteuer.
    assert {k: gesamt["einnahmen"][0][k] for k in ("zeile", "betrag")} == {"zeile": "Mieteinnahmen (Kaltmiete, Stellplätze)", "betrag": 8880}
    assert gesamt["einnahmen"][0]["vordruck"]["zeile"] == "13" and gesamt["einnahmen"][0]["vordruck"]["kz"] == "01"
    assert gesamt["einnahmen_summe"] == 8880
    assert [{k: p[k] for k in ("zeile", "betrag")} for p in gesamt["werbungskosten"][0]["posten"]] == [{"zeile": "Grundsteuer", "betrag": 400}]
    assert gesamt["werbungskosten_summe"] == 400
    assert gesamt["ergebnis"] == 8480
    assert any("mehreren Objekten" in h and "mit der Steuerberatung prüfen" in h for h in gesamt["hinweise"])

    objekt = client.get(PFAD, params={"jahr": JAHR, "immobilie_id": a}).json()
    assert objekt["einnahmen_summe"] == 8400
    assert "objekte" not in objekt
    assert any(AZ in h and "TEST-Objekt S" in h for h in objekt["hinweise"])
    assert _aufstellung(client, immobilie_id=s)["einnahmen_summe"] == 480

    antwort = client.get(PFAD + "/csv", params=PARAMS)
    assert antwort.status_code == 200
    zeilen = list(csv.reader(io.StringIO(antwort.content.decode("utf-8-sig")), delimiter=";"))
    assert ["Einnahmen", "", "Mieteinnahmen (Kaltmiete, Stellplätze)", "8880,00"] in [z[:4] for z in zeilen]
    assert ["Ergebnis", "", "Überschuss (+) / Verlust (−)", "8480,00"] in [z[:4] for z in zeilen]
    assert any(z[0] == "Hinweis" and "TEST-Objekt A" in z[2] and "TEST-Objekt S" in z[2] for z in zeilen)
    pdf = client.get(PFAD + "/pdf", params=PARAMS)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")


@pytest.mark.parametrize("schluessel,betrag", [("flaeche", 80), ("kaufpreis", 160)])
def test_kosten_ohne_einheit_pro_objekt_aufteilen(client, bestand, schluessel, betrag):
    a, s, _, _ = bestand
    _einheit(client, a, "TEST-W2", "TEST-AZ-2", flaeche=60, kaufpreisanteil=10000)
    _einheit(client, a, "TEST-W3", "TEST-AZ-3", flaeche=60, kaufpreisanteil=10000)
    _grundsteuer(client, a, None, 200)
    _grundsteuer(client, s, None, 50)
    gesamt = _aufstellung(client, schluessel=schluessel)
    # A: 80/200 der Wohnfläche oder 80.000/100.000 des Kaufpreises. S: 100 %.
    assert gesamt["werbungskosten_summe"] == betrag + 50
    assert gesamt["schluessel"] == schluessel and gesamt["anteil_gemeinsame_kosten"] is None
    assert any(h.startswith("„TEST-Objekt A“") and "Vorschlag" in h for h in gesamt["hinweise"])


def test_mehrdeutige_zahlungen_einmal_an_der_haupteinheit(client, bestand):
    a, _, w, p = bestand
    vertrag = _vertrag(client, w, p)
    _post(client, "/miete/zahlungen", {"mietvertrag_id": vertrag, "datum": f"{JAHR}-03-15",
                                     "betrag": 37, "art": "miete"})
    gesamt = _aufstellung(client)
    assert gesamt["einnahmen_summe"] == 37
    assert {"zeile": "Mietzahlungen ohne Zuordnung", "betrag": 37} in [{k: x[k] for k in ("zeile", "betrag")} for x in gesamt["einnahmen"]]
    assert any(h.startswith("„TEST-Objekt A“") and "keinen eindeutigen Einheitsbezug" in h for h in gesamt["hinweise"])
    assert not any("keinen eindeutigen Einheitsbezug" in h for h in _aufstellung(client, immobilie_id=a)["hinweise"])


def _eigentuemer(client, name):
    return _post(client, "/eigentum/eigentuemer", {"name": name}, status=200)["id"]


def _anteil(client, person, einheit, anteil):
    _post(client, "/eigentum/anteile", {"einheit_ids": [einheit], "eigentuemer_id": person,
          "anteil": anteil, "gueltig_ab": f"{JAHR}-01-01"})


def test_eigentuemeranteile_und_afa_je_objekt(client, bestand):
    a, s, w, p = bestand
    _mieten(client, w, p)
    _grundsteuer(client, a, w, 340)
    _grundsteuer(client, s, p, 60)
    erwerb = _post(client, "/erwerbe", {"datum": "2024-01-01", "kaufpreis": 100000,
                   "einheit_ids": [w, p], "gebaeudeanteil": 50, "afa_satz": 2})["id"]
    person = _eigentuemer(client, "TEST-Eigentümer")
    andere = _eigentuemer(client, "TEST-Nur-Wohnung")
    _anteil(client, person, w, "1/2")
    _anteil(client, person, p, "1/4")
    _anteil(client, andere, w, "1/2")

    assert _aufstellung(client)["afa_summe"] == 1000  # 100.000 € × 50 % × 2 %
    gesamt = _aufstellung(client, eigentuemer_id=person)
    assert gesamt["eigentuemer_ids"] == [person]
    assert gesamt["einnahmen_summe"] == 4320  # 8.400 € / 2 + 480 € / 4
    assert gesamt["werbungskosten_summe"] == 185  # 340 € / 2 + 60 € / 4
    assert [(z["erwerb_id"], z["betrag"]) for z in gesamt["afa"]] == [(erwerb, 450)]  # 800 € / 2 + 200 € / 4
    assert gesamt["ergebnis"] == 3685
    assert any(h.startswith("„TEST-Objekt A“") and "50,00 %" in h for h in gesamt["hinweise"])
    assert any(h.startswith("„TEST-Objekt S“") and "25,00 %" in h for h in gesamt["hinweise"])
    assert any(h.startswith("„TEST-Objekt A“") and "Zuordnung nicht geklärt" in h for h in gesamt["hinweise"])
    r = client.get(PFAD, params={**PARAMS, "eigentuemer_id": andere})
    assert r.status_code == 422 and "TEST-Objekt S" in r.json()["detail"]


@pytest.mark.parametrize("rechtsform,niessbrauch", [("gmbh", False), ("alleineigentum", True)])
def test_d12_sperre_eines_objekts_gilt_fuer_alle_exporte(client, bestand, rechtsform, niessbrauch):
    a, _, _, p = bestand
    person = _eigentuemer(client, "TEST-Eigentümer")
    ab = f"{JAHR}-01-01"
    kreis = {"name": "TEST-Kreis", "rechtsform": rechtsform, "auswertbar": niessbrauch, "gueltig_ab": ab,
             "einheiten": [{"einheit_id": p, "gueltig_ab": ab, "afa_status": "keine" if niessbrauch else "ungeklaert"}],
             "beteiligte": [{"eigentuemer_id": person, "gueltig_ab": ab, "zaehler": 1, "nenner": 1, "rolle": "miteigentuemer"}]}
    if niessbrauch:
        kreis.update(niessbrauch_ab=ab, niessbrauch_notiz="TEST-Nießbrauch")
    _post(client, "/steuer/q5/kreise", kreis)
    assert _aufstellung(client, immobilie_id=a)["immobilie_id"] == a
    for endung in EXPORTE:
        r = client.get(PFAD + endung, params=PARAMS)
        assert r.status_code == 422
        assert "TEST-Objekt S" in r.json()["detail"] and "keine steuerliche Auswertung" in r.json()["detail"]


@pytest.mark.parametrize("params", [{}, {"aktenzeichen": " "}, {"aktenzeichen": "TEST-Unbekannt"}])
def test_ohne_auswertbare_auswahl_422(client, params):
    for endung in EXPORTE:
        assert client.get(PFAD + endung, params=params).status_code == 422
