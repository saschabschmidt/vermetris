"""MEA je Einheit und wirtschaftliche Abrechnung je Eigentümer nach Leistungszeitraum."""
import pytest


def _stamm(client):
    o = client.post("/immobilien/", json={"name": "Lindenhof", "adresse": "A"}).json()["id"]
    we1 = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "WE 1", "mea_zaehler": 600, "mea_nenner": 1000}).json()["id"]
    we2 = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "WE 2", "mea_zaehler": 400, "mea_nenner": 1000}).json()["id"]
    a = client.post("/eigentum/eigentuemer", json={"name": "Anna"}).json()["id"]
    b = client.post("/eigentum/eigentuemer", json={"name": "Ben"}).json()["id"]
    return o, we1, we2, a, b


def _anteil(client, einheiten, eid, anteil, ab, erwerb_id=None):
    r = client.post("/eigentum/anteile", json={"einheit_ids": einheiten, "eigentuemer_id": eid, "anteil": anteil, "gueltig_ab": ab, "erwerb_id": erwerb_id})
    assert r.status_code == 201, r.text


def _miete_bezahlt(client, einheit, jahr=2025, kalt=1000):
    m = client.post("/miete/mieter", json={"vorname": "M.", "nachname": f"Mieter {einheit}"}).json()["id"]
    v = client.post("/miete/vertraege", json={"einheit_id": einheit, "mieter_id": m, "startdatum": f"{jahr}-01-01", "erste_kondition": {"kaltmiete": kalt}}).json()["id"]
    for f in [f for f in client.get(f"/miete/vertraege/{v}/mietkonto").json()["forderungen"] if f["monat"].startswith(str(jahr))]:
        r = client.post("/miete/zahlungen", json={"mietvertrag_id": v, "datum": f["monat"][:8] + "05", "betrag": f["betrag"], "art": "miete",
                                                  "zuordnungen": [{"forderung_id": f["id"], "betrag": f["betrag"]}]})
        assert r.status_code == 201, r.text
    return v


def _ausgabe(client, objekt, betrag, einheit=None, von="2025-01-01", bis="2025-12-31"):
    r = client.post("/ausgaben", json={"datum": von, "bezahlt_am": von, "immobilie_id": objekt, "einheit_id": einheit,
                                       "leistung_von": von, "leistung_bis": bis, "positionen": [{"kategorie": "instandhaltung", "betrag": betrag}]})
    assert r.status_code == 201, r.text


def _je(daten):
    return {e["name"]: e for e in daten["eigentuemer"]}


def test_mea_pruefung(client):
    o = client.post("/immobilien/", json={"name": "H", "adresse": "A"}).json()["id"]
    assert client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung", "mea_zaehler": 100}).status_code == 422
    assert client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung", "mea_zaehler": 1001, "mea_nenner": 1000}).status_code == 422
    e = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung", "mea_zaehler": 125, "mea_nenner": 1000}).json()
    assert (e["mea_zaehler"], e["mea_nenner"]) == (125, 1000)


def test_gemischtes_eigentum_nach_mea(client):
    o, we1, we2, a, b = _stamm(client)
    _anteil(client, [we1], a, "1", "2025-01-01")
    _anteil(client, [we2], a, "1/2", "2025-01-01")
    _anteil(client, [we2], b, "1/2", "2025-01-01")
    _miete_bezahlt(client, we1)
    _ausgabe(client, o, 1000)  # ohne Einheitsbezug: nach MEA
    _ausgabe(client, o, 300, einheit=we2)  # mit Einheitsbezug

    d = client.get("/eigentum/abrechnung", params={"jahr": 2025}).json()
    je = _je(d)
    assert je["Anna"]["miete"] == 12000.0
    assert je["Anna"]["ausgaben"] == pytest.approx(600 + 200 + 150)
    assert je["Ben"]["ausgaben"] == pytest.approx(200 + 150)
    assert je["Ben"]["miete"] == 0.0
    assert d["nicht_verteilt"] == {"einnahmen": 0.0, "ausgaben": 0.0}

    # Modellverteilung je Objekt nutzt dieselbe Gewichtung: Anna 0,6 + 0,2, Ben 0,2
    m = {e["name"]: e for e in client.get("/eigentum/eigentuemer-auswertung", params={"jahr": 2025}).json()["eigentuemer"]}
    assert m["Anna"]["objekte"][0]["anteil"] == pytest.approx(0.8)
    assert m["Ben"]["objekte"][0]["anteil"] == pytest.approx(0.2)


def test_ohne_mea_wird_objektkosten_nicht_verteilt(client):
    o, we1, we2, a, b = _stamm(client)
    client.patch(f"/einheiten/{we2}", json={"mea_zaehler": None, "mea_nenner": None})
    _anteil(client, [we1], a, "1", "2025-01-01")
    _anteil(client, [we2], b, "1", "2025-01-01")
    _ausgabe(client, o, 1000)
    _ausgabe(client, o, 300, einheit=we2)
    d = client.get("/eigentum/abrechnung", params={"jahr": 2025}).json()
    assert _je(d)["Ben"]["ausgaben"] == 300.0
    assert d["nicht_verteilt"]["ausgaben"] == 1000.0
    assert any("Miteigentumsanteile (MEA)" in h for h in d["hinweise"])


def test_mieten_nach_leistungsmonat_und_mieten_ab(client):
    o, we1, we2, a, b = _stamm(client)
    # Anna verkauft WE 1 an Ben: Übergang 16.06.2025, Mieten laut Notarvertrag erst ab 01.07.2025
    _anteil(client, [we1], a, "1", "2025-01-01")
    client.patch("/eigentum/anteile/" + str(client.get(f"/eigentum/immobilien/{o}/anteile").json()[0]["id"]), json={"gueltig_bis": "2025-06-15"})
    erwerb = client.post("/erwerbe", json={"datum": "2025-06-16", "mieten_ab": "2025-07-01", "kaufpreis": 200000, "einheit_ids": [we1]}).json()["id"]
    _anteil(client, [we1], b, "1", "2025-06-16", erwerb_id=erwerb)
    _miete_bezahlt(client, we1)
    d = client.get("/eigentum/abrechnung", params={"jahr": 2025}).json()
    je = _je(d)
    assert je["Anna"]["miete"] == pytest.approx(5000 + 1000 * 15 / 30, abs=0.01)  # Jan–Mai + 15 Juni-Tage
    assert je["Ben"]["miete"] == 6000.0  # Juli–Dezember
    assert d["nicht_verteilt"]["einnahmen"] == pytest.approx(500, abs=0.01)  # 16.–30.06.: niemandem zugeordnet


def test_mea_mit_nachkommastellen(client):
    """23.11.2026: MEA wie 4,888/1000 aus einer Teilungserklärung."""
    from decimal import Decimal
    from fractions import Fraction
    from types import SimpleNamespace

    from app.services.eigentum import mea_gewichte

    o = client.post("/immobilien/", json={"name": "Dezimalhaus", "adresse": "A"}).json()["id"]
    r = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "WE 3", "mea_zaehler": 4.888, "mea_nenner": 1000})
    assert r.status_code == 201, r.text
    assert (r.json()["mea_zaehler"], r.json()["mea_nenner"]) == (4.888, 1000.0)
    e = client.get(f"/einheiten/{r.json()['id']}").json()
    assert e["mea_zaehler"] == 4.888
    assert client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung", "mea_zaehler": 4.8881234, "mea_nenner": 1000}).status_code == 422
    g = mea_gewichte([SimpleNamespace(id=1, mea_zaehler=Decimal("4.888"), mea_nenner=Decimal("1000")),
                      SimpleNamespace(id=2, mea_zaehler=Decimal("995.112"), mea_nenner=Decimal("1000"))])
    assert g == {1: Fraction(4888, 1000000), 2: Fraction(995112, 1000000)}
