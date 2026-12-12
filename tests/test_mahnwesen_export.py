"""Aufstellung und Berichtswege mit synthetischen Testposten."""
from csv import reader
from io import StringIO

from test_betriebskosten import _daten, stamm  # noqa: F401
from test_mahnwesen_api import _stufe, _vorgang


def test_forderungsaufstellung_exportiert_beide_staende_und_ausgewaehlte_ereignisse(client, stamm):
    _, vertrag_id = stamm
    vorgang = _vorgang(client, vertrag_id)
    stufe = _stufe(client, vorgang["id"])
    _daten(client.post(f"/mahnwesen/stufen/{stufe['id']}/posten", json={
        "art": "hauptforderung", "bezeichnung": "=4+1", "betrag": "100.00",
        "berechtigt_betrag": "80.00", "berechtigt_begruendung": "Testbegründung",
    }), 201)
    pfad = f"/mahnwesen/vorgaenge/{vorgang['id']}/forderungsaufstellung"
    parameter = {"stichtag": "2026-07-31", "variante": "laut_titel"}
    csv = client.get(pfad + ".csv", params=parameter)
    assert csv.status_code == 200 and csv.headers["content-type"].startswith("text/csv")
    zeilen = list(reader(StringIO(csv.content.decode("utf-8-sig")), delimiter=";"))
    posten = next(z for z in zeilen if z and z[0].startswith("'=4+1"))
    assert posten[1:] == ["100,00", "80,00", "20,00", "100,00", "80,00", "20,00", "20,00"]
    assert ["Ereignisse", "Laut Titel"] in zeilen
    assert zeilen[-1][0].startswith("Berechnung ohne Gewähr; ersetzt keine Rechtsberatung. Grundlage: Zinsmethode 30/360")
    pdf = client.get(pfad + ".pdf", params=parameter)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert "attachment" in pdf.headers["content-disposition"]
    assert pdf.headers["cache-control"].endswith("no-store")
