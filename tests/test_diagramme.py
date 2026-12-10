"""Diagramme in Bank- und Portfoliobericht mit synthetischen TEST-Werten (siehe tests/TESTDATEN.md)."""
from datetime import date, timedelta

from app.models import Immobilie
from app.reports import diagramme


def _post(client, pfad, daten):
    antwort = client.post(pfad, json=daten)
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def _bestand(client):
    vorjahr = date.today().year - 1
    o = _post(client, "/immobilien/", {"name": "TEST-Haus", "adresse": "TEST-Weg 1"})
    e = _post(client, "/einheiten/", {"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "TEST-WE1"})
    m = _post(client, "/miete/mieter", {"vorname": "TEST", "nachname": "Mieter"})
    v = _post(client, "/miete/vertraege", {"einheit_id": e, "mieter_id": m, "startdatum": f"{vorjahr}-01-01",
                                          "erste_kondition": {"kaltmiete": 1000}})
    _post(client, "/miete/zahlungen", {"mietvertrag_id": v, "datum": f"{vorjahr}-06-15", "betrag": 12000, "status": "bezahlt"})
    ende = (date.today() + timedelta(days=5 * 365)).replace(day=1)
    d = _post(client, "/finanzierung/darlehen", {"immobilie_id": o, "kreditgeber": "TEST-Bank", "ursprungsbetrag": 100000,
                                                 "zinssatz": 3.0, "laufzeit_beginn": "2024-01-01", "art": "annuitaet",
                                                 "rate": 500, "end_zinsbindung": ende.isoformat()})
    return o, d, ende


def test_diagrammdaten(client, db_session):
    o, d, ende = _bestand(client)
    leer = _post(client, "/immobilien/", {"name": "TEST-Leer", "adresse": "TEST-Weg 2"})
    immo = db_session.get(Immobilie, o)

    jahre = diagramme.daten_ertrag(db_session, immo)
    assert jahre and jahre[-1]["jahr"] == date.today().year - 1 and jahre[-1]["ertrag"] == 12000
    assert diagramme.ertrag_kapitaldienst(jahre, 170) is not None
    assert diagramme.ertrag_kapitaldienst([], 170) is None

    verlauf = diagramme.daten_restschuld(db_session, [o])
    werte = [y for _, y in verlauf["punkte"]]
    heute = client.get(f"/finanzierung/darlehen/{d}/plan").json()
    assert werte[0] > 0 and werte == sorted(werte, reverse=True)  # fällt bis zur vollständigen Tilgung
    assert werte[-1] == 0 or len(werte) == diagramme.HORIZONT_JAHRE + 1
    assert [z[1] for z in verlauf["zinsbindungen"]] == [ende]
    assert heute["restschuld_zinsbindungsende"] is not None
    assert diagramme.restschuld_verlauf(verlauf, 150000.0, 170) is not None
    assert diagramme.restschuld_verlauf(diagramme.daten_restschuld(db_session, [leer]), None, 170) is None


def test_berichte_mit_diagrammen(client):
    o, _, _ = _bestand(client)
    bank = client.get(f"/reports/immobilien/{o}/bank")
    assert bank.status_code == 200 and bank.content.startswith(b"%PDF")
    portfolio = client.get("/reports/portfolio/bank")
    assert portfolio.status_code == 200 and portfolio.content.startswith(b"%PDF")


def _texte(zeichnung):
    from reportlab.graphics.shapes import Group, String

    gefunden, offen = [], list(zeichnung.contents)
    while offen:
        x = offen.pop()
        if isinstance(x, String):
            gefunden.append(x.text)
        elif isinstance(x, Group):
            offen.extend(x.contents)
    return gefunden


def test_achsenbeschriftung_und_luecken():
    assert diagramme._tausend(2_500_000) == "2,5 Mio. €"
    assert diagramme._tausend(48_000) == "48 T€"
    assert diagramme._achsenformat(3000)(1500) == "1.500 €"
    leer = {"einnahmen": 0, "bewirtschaftungskosten": 0, "kapitaldienst": 0}
    voll = {"einnahmen": 9000, "bewirtschaftungskosten": 1000, "kapitaldienst": 6000}
    negativ = {"einnahmen": 1000, "bewirtschaftungskosten": 4000, "kapitaldienst": 6000}
    jahre = diagramme.daten_ertrag(None, bis_jahr=2025, vorhanden={2021: leer, 2022: voll, 2023: leer, 2024: negativ, 2025: leer})
    assert [j["jahr"] for j in jahre] == [2022, 2023, 2024]  # Lücke 2023 bleibt, Ränder entfallen
    zeichnung = diagramme.ertrag_kapitaldienst(jahre, 120)
    assert "DSCR -0,50" in _texte(zeichnung)


def test_zinsbindung_ausserhalb_des_zeitraums():
    daten = {"punkte": [(2026.9, 100000.0), (2027, 99000.0), (2056, 60000.0)],
             "zinsbindungen": [(2030.0, date(2030, 1, 1)), (2030.1, date(2030, 2, 1)), (2058.9, date(2058, 12, 1))],
             "hinweise": []}
    texte = _texte(diagramme.restschuld_verlauf(daten, None, 170))
    assert "Zinsbindung 01/2030" in texte and "Zinsbindung 02/2030" in texte
    assert "Zinsbindung 12/2058" not in texte
