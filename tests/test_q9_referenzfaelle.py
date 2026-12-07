"""Unabhängig festgelegte Referenzfälle, keine nachimplementierte Formel.

Erwartungswerte sind manuell vorab berechnet und in der Testdatei dokumentiert.
Hier wird nur die produktive Implementierung auf diese festen Zahlen geprüft.
"""
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from app.models import Erwerb, ErwerbNebenkosten, Einheit, Immobilie, Mietvertrag
from app.models_extensions import Mietkondition
from app.services.darlehensplan import tage_und_basis, zinsfaktor
from app.services.mietkonto import soll_berechnen
from app.services.steuer import afa_je_jahr, bemessungsgrundlage


def test_afa_unabhaengig_gebauedeanteil_nebenkosten_und_erster_monat():
    # Anschaffungskosten 330.000 €; davon 80 % Gebäude = 264.000 €.
    # 2 % p.a. = 5.280 €; April bis Dezember 9 Monate = 3.960 €.
    erwerb = Erwerb(
        datum=date(2024, 4, 15), kaufpreis=Decimal("300000.00"),
        gebaeudeanteil=Decimal("80.00"),
        afa_satz=Decimal("2.00"), afa_beginn=date(2024, 4, 15),
    )
    # Nebenkosten stehen als Positionen; Finanzierungskosten zählen nicht mit.
    erwerb.nebenkosten_positionen = [
        ErwerbNebenkosten(art="grunderwerbsteuer", betrag=Decimal("19500.00"), traeger="kaeufer", steuer="anschaffung", status="rechnung"),
        ErwerbNebenkosten(art="notar_kaufvertrag", betrag=Decimal("10500.00"), traeger="kaeufer", steuer="anschaffung", status="rechnung"),
        ErwerbNebenkosten(art="notar_grundschuld", betrag=Decimal("1200.00"), traeger="kaeufer", steuer="finanzierung", status="rechnung"),
        ErwerbNebenkosten(art="makler", betrag=None, traeger="verkaeufer", steuer="anschaffung", status="rechnung"),
    ]
    assert bemessungsgrundlage(erwerb) == Decimal("264000.00")
    plan = afa_je_jahr(erwerb, 2026)
    assert plan[2024] == Decimal("3960.00")
    assert plan[2025] == Decimal("5280.00")
    assert plan[2026] == Decimal("5280.00")


def test_mietbeginn_am_15_februar_im_schaltjahr():
    # 2024 hat Februar 29 Tage, 15.–29. sind 15 Tage.
    # 620,00 € x 15 / 29 = 320,68965... € -> 320,69 €.
    objekt = Immobilie(name="Objekt", adresse="A", bundesland="BW")
    unit = Einheit(immobilie=objekt, typ="Wohnung")
    vertrag = Mietvertrag(
        einheit=unit, startdatum=date(2024, 2, 15),
        faelligkeitstag=1
    )
    vertrag.konditionen = [Mietkondition(
        gueltig_ab=date(2024, 2, 15), kaltmiete=Decimal("620.00"),
        nk_vorauszahlung=None, stellplatzmiete=None,
    )]
    positionen, hinweise = soll_berechnen(vertrag, date(2024, 2, 1))
    assert not hinweise
    kalt = next(p for p in positionen if p.typ == "kaltmiete")
    assert kalt.tage == 15 and kalt.tage_im_monat == 29
    assert kalt.betrag == Decimal("320.69")
    assert kalt.faellig_am == date(2024, 2, 15)


def test_zinsmethoden_stichtag_unabhaengige_bankreferenz():
    # 01.01. (exkl.) bis 31.01. (inkl.): 30E/360 zählt den 31. als 30 -> 29 Tage; tatsächlich 30 Tage.
    assert tage_und_basis(date(2025, 1, 1), date(2025, 1, 31), "30/360") == (29, 360)
    assert tage_und_basis(date(2025, 1, 1), date(2025, 1, 31), "act/365") == (30, 365)
    assert zinsfaktor(date(2025, 1, 1), date(2025, 1, 31), "act/365") == Decimal(30) / Decimal(365)


def test_unbezahlte_rechnung_ist_keine_steuerliche_ausgabe(client):
    o = client.post("/immobilien/", json={"name": "Haus", "adresse": "A"}).json()["id"]
    r = client.post("/ausgaben", json={
        "immobilie_id": o, "datum": "2025-07-01",
        "positionen": [{"kategorie": "instandhaltung", "betrag": 800}]
    })
    assert r.status_code == 201, r.text
    d = client.get("/steuer/aufstellung", params={"immobilie_id": o, "jahr": 2025})
    assert d.status_code == 200
    assert d.json()["werbungskosten_summe"] == 0
    assert any("noch nicht bezahlt" in h for h in d.json()["hinweise"])


def test_steuerlich_nicht_abziehbare_weg_ruecklage(client):
    o = client.post("/immobilien/", json={"name": "Haus", "adresse": "A"}).json()["id"]
    r = client.post("/ausgaben", json={
        "immobilie_id": o, "datum": "2025-07-01", "bezahlt_am": "2025-07-01",
        "positionen": [{"kategorie": "weg_ruecklage", "betrag": 250}]
    })
    assert r.status_code == 201, r.text
    d = client.get("/steuer/aufstellung", params={"immobilie_id": o, "jahr": 2025})
    assert d.status_code == 200
    assert d.json()["werbungskosten_summe"] == 0
    assert d.json()["nicht_abziehbar"][0]["betrag"] == 250
