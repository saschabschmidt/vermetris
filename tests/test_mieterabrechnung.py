"""Abrechnung des Titels für den Mieter mit erfundenen Daten."""
from datetime import date
from decimal import Decimal

from app.models_mahnwesen import Mahnvorgang
from app.services import mieterabrechnung
from test_betriebskosten import _daten, stamm  # noqa: F401
from test_mahnwesen_erstattung import _vollstreckung


def test_abrechnung_mit_erstattetem_vorschuss_und_ueberzahlung(client, stamm, db_session):
    _, vid = stamm
    vorgang, hf, kosten = _vollstreckung(client, vid)
    _daten(client.put(f"/mahnwesen/vollstreckung/kosten/{kosten['id']}/erstattung", json={
        "erstattet_am": "2026-07-01", "erstattet_betrag": 60,
    }))
    _daten(client.post(vorgang + "/zahlungen", json={"datum": "2026-06-20", "betrag": 600}), 201)

    akte = db_session.get(Mahnvorgang, int(vorgang.rsplit("/", 1)[1]))
    d = mieterabrechnung.berechnen(db_session, akte, date(2026, 7, 31))
    assert d.titel.startswith("Vollstreckungsbescheid vom 31.05.2026")
    assert [(p.betrag, p.erstattet, p.angesetzt) for p in d.vollstreckung] == [(100, 60, 40)]
    zahlung = next(b for b in d.buchungen if b.text == "Ihre Zahlung")
    assert (zahlung.zahlung, zahlung.auf_kosten, zahlung.auf_hauptforderung) == (600, 40, 500)
    assert any(b.text.startswith("Kosten entstanden") for b in d.buchungen)
    assert (d.offen, d.ueberzahlung, d.zu_erstatten) == (0, 60, 60)

    vorbelegung = _daten(client.get(vorgang + "/mieterabrechnung/vorbelegung", params={"stichtag": "2026-07-31"}))
    assert "vollständig beglichen" in vorbelegung["schlusstext"] and "60,00 €" in vorbelegung["schlusstext"]
    assert vorbelegung["empfaengeranschrift"]
    antwort = client.post(vorgang + "/mieterabrechnung.pdf", json={
        "stichtag": "2026-07-31", "absender": "Test-Vermieter\nTeststraße 1", "empfaengeranschrift": "Test-Mieter",
        "schlusstext": vorbelegung["schlusstext"],
    })
    assert antwort.status_code == 200 and antwort.headers["content-type"] == "application/pdf"
    assert antwort.content.startswith(b"%PDF")
    assert client.post(vorgang + "/mieterabrechnung.pdf", json={
        "stichtag": "2026-07-31", "absender": " ", "empfaengeranschrift": "Test-Mieter",
    }).status_code == 422


def test_schlusstext_bei_offener_forderung():
    d = mieterabrechnung.Mieterabrechnung(
        stichtag=date(2026, 7, 31), titel="Vollstreckungsbescheid vom 31.05.2026", eroeffnung_am=date(2026, 5, 31),
        zinsmethode="30/360", titelposten=[], vollstreckung=[], buchungen=[], offen=Decimal("123.45"),
        ueberzahlung=Decimal("0"), zurueckgezahlt=Decimal("0"),
    )
    assert mieterabrechnung.schlusstext(d) == ("Zum 31.07.2026 sind aus dem Titel noch 123,45 € offen. "
                                               "Bitte überweisen Sie diesen Betrag.")
