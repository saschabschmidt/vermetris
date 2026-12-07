"""Erwerb mit Art, Vertragsdatum, Abweichungen und Nebenkosten als Positionen."""
from datetime import date
from decimal import Decimal


from app.models import Erwerb
from app.services.steuer import afa_je_jahr, bemessungsgrundlage

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def _einheit(client):
    o = client.post("/immobilien/", json={"name": "Haus", "adresse": "Weg 1"}).json()["id"]
    return client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "WE 1"}).json()["id"]


POSITIONEN = [
    {"art": "grunderwerbsteuer", "betrag": 19500, "status": "rechnung", "traeger": "kaeufer"},
    {"art": "notar_kaufvertrag", "betrag": 3000, "status": "schaetzung", "traeger": "kaeufer", "schaetz_satz": 1.0},
    {"art": "notar_grundschuld", "betrag": 800, "status": "rechnung", "traeger": "kaeufer"},
    {"art": "makler", "status": "rechnung", "traeger": "verkaeufer"},
]


def test_erwerb_mit_positionen(client):
    we = _einheit(client)
    r = client.post("/erwerbe", json={"datum": "2024-04-01", "vertragsdatum": "2024-02-15", "mieten_ab": "2024-05-01",
                                      "kaufpreis": 300000, "einheit_ids": [we], "nebenkosten_positionen": POSITIONEN})
    assert r.status_code == 201, r.text
    e = r.json()
    assert e["art"] == "kauf"
    assert (e["vertragsdatum"], e["mieten_ab"], e["lasten_ab"]) == ("2024-02-15", "2024-05-01", None)
    assert e["nebenkosten"] == 22500.0  # GrESt + Notar (Schätzung); Grundschuld und Verkäuferkosten zählen nicht
    assert e["nebenkosten_finanzierung"] == 800.0
    steuer = {p["art"]: (p["steuer"], p["steuer_vorschlag"]) for p in e["nebenkosten_positionen"]}
    assert steuer["notar_grundschuld"] == ("finanzierung", "finanzierung")
    assert steuer["grunderwerbsteuer"] == ("anschaffung", "anschaffung")
    makler = next(p for p in e["nebenkosten_positionen"] if p["art"] == "makler")
    assert makler["traeger"] == "verkaeufer" and makler["betrag"] is None
    assert any("geschätzt" in h for h in e["hinweise"])


def test_kaeuferposition_ohne_betrag_abgelehnt(client, db_session):
    r = client.post("/erwerbe", json={"datum": "2024-04-01", "kaufpreis": 300000, "nebenkosten_positionen": [{"art": "notar_kaufvertrag"}]})
    assert r.status_code == 422
    assert "Betrag fehlt" in r.text
    assert db_session.query(Erwerb).count() == 0


def test_positionen_ersetzen(client):
    e = client.post("/erwerbe", json={"datum": "2024-04-01", "kaufpreis": 300000, "nebenkosten_positionen": POSITIONEN[:2]}).json()
    grest, notar = e["nebenkosten_positionen"]
    neu = [{**{k: v for k, v in notar.items() if k not in ("steuer_vorschlag",)}, "betrag": 3150, "status": "rechnung"},
           {"art": "gutachten", "betrag": 500}]
    r = client.patch(f"/erwerbe/{e['id']}", json={"nebenkosten_positionen": neu})
    assert r.status_code == 200, r.text
    pos = r.json()["nebenkosten_positionen"]
    assert [p["art"] for p in pos] == ["notar_kaufvertrag", "gutachten"]
    assert pos[0]["id"] == notar["id"] and pos[0]["betrag"] == 3150.0 and pos[0]["status"] == "rechnung"
    assert r.json()["nebenkosten"] == 3650.0
    assert not any("geschätzt" in h for h in r.json()["hinweise"])


def test_beleg_nur_aus_dem_eigenen_erwerb(client):
    e1 = client.post("/erwerbe", json={"datum": "2024-04-01", "kaufpreis": 300000}).json()
    e2 = client.post("/erwerbe", json={"datum": "2024-05-01", "kaufpreis": 100000}).json()
    dok = client.post("/dokumente", data={"objekt_typ": "erwerb", "objekt_id": str(e1["id"]), "kategorie": "sonstiges"},
                      files={"datei": ("Notarrechnung.pdf", PDF, "application/pdf")})
    assert dok.status_code == 201, dok.text
    pos = [{"art": "notar_kaufvertrag", "betrag": 3150, "beleg_dokument_id": dok.json()["id"]}]
    ok = client.patch(f"/erwerbe/{e1['id']}", json={"nebenkosten_positionen": pos})
    assert ok.status_code == 200, ok.text
    assert ok.json()["nebenkosten_positionen"][0]["beleg_dokument_id"] == dok.json()["id"]
    assert client.patch(f"/erwerbe/{e2['id']}", json={"nebenkosten_positionen": pos}).status_code == 422


def test_nebenkosten_als_summe_weiter_moeglich(client):
    e = client.post("/erwerbe", json={"datum": "2024-04-01", "kaufpreis": 300000, "nebenkosten": 21000}).json()
    assert e["nebenkosten"] == 21000.0
    assert e["nebenkosten_positionen"][0]["bezeichnung"] == "Nebenkosten (Summe)"


def test_unentgeltlicher_erwerb_fuehrt_afa_fort():
    # Rechtsvorgänger: Bemessungsgrundlage 200.000 €, davon 50.000 € bereits abgeschrieben.
    # 2 % = 4.000 € je Jahr; Übergang 1.7.2024 → 2024 sechs Monate = 2.000 €.
    e = Erwerb(datum=date(2024, 7, 1), art="erbschaft", kaufpreis=Decimal("0.00"), afa_satz=Decimal("2.00"),
               vorgaenger_afa_basis=Decimal("200000.00"), vorgaenger_afa_bisher=Decimal("50000.00"))
    e.nebenkosten_positionen = []
    assert bemessungsgrundlage(e) == Decimal("200000.00")
    plan = afa_je_jahr(e, 2025)
    assert plan[2024] == Decimal("2000.00")
    assert plan[2025] == Decimal("4000.00")


def test_unentgeltlicher_erwerb_ohne_vorgaengerwerte_gibt_hinweis(client):
    e = client.post("/erwerbe", json={"datum": "2024-04-01", "art": "schenkung", "kaufpreis": 0}).json()
    assert any("Rechtsvorgänger" in h for h in e["hinweise"])
