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
                                               "Bitte überweisen Sie den offenen Betrag.")


def _abrechnung(**werte):
    basis = dict(stichtag=date(2026, 7, 31), titel="Vollstreckungsbescheid vom 31.05.2026", eroeffnung_am=date(2026, 5, 31),
                 zinsmethode="30/360", titelposten=[], vollstreckung=[], buchungen=[], offen=Decimal("0"),
                 ueberzahlung=Decimal("0"), zurueckgezahlt=Decimal("0"))
    return mieterabrechnung.Mieterabrechnung(**{**basis, **werte})


def test_schlusstext_mit_rueckzahlung_und_aufrechnung():
    aufrechnung = [mieterabrechnung.Aufrechnung(date(2026, 7, 10), "Kaltmiete 07/2026", Decimal("20"))]
    d = _abrechnung(ueberzahlung=Decimal("30"), zurueckgezahlt=Decimal("50"), aufrechnungen=aufrechnung)
    assert mieterabrechnung.schlusstext(d) == (
        "Die Forderung aus dem Titel ist vollständig beglichen. Insgesamt haben Sie 80,00 € mehr gezahlt als "
        "geschuldet. An Sie zurückgezahlt habe ich bereits 50,00 €. Mit 20,00 € habe ich am 10.07.2026 gegen "
        "Kaltmiete 07/2026 aufgerechnet. Den verbleibenden Betrag von 10,00 € erstatte ich Ihnen.")
    # Rückzahlung bei noch offenem Titel wird ebenfalls genannt.
    d = _abrechnung(offen=Decimal("15"), zurueckgezahlt=Decimal("50"))
    assert mieterabrechnung.schlusstext(d) == (
        "Zum 31.07.2026 sind aus dem Titel noch 15,00 € offen. An Sie zurückgezahlt habe ich bereits 50,00 €. "
        "Bitte überweisen Sie den offenen Betrag.")


def test_pdf_mit_sonderzeichen():
    from app.reports.mieterabrechnung import pdf_bytes

    d = _abrechnung(
        titelposten=[mieterabrechnung.Titelposten("Miete <Mai> & Juni", "hauptforderung", Decimal("500"), Decimal("500"))],
        vollstreckung=[mieterabrechnung.Vollstreckungsposten("Vorschuss <GV> & Co", date(2026, 6, 10), Decimal("100"),
                                                             Decimal("60"), date(2026, 7, 1), Decimal("40"), Decimal("40"))],
    )
    inhalt = pdf_bytes(d, absender="A & B <Test>", anschrift="C <D>", datum=date(2026, 8, 1), schlusstext="x < y & z")
    assert inhalt.startswith(b"%PDF")


def test_vorab_bezahlte_vollstreckungskosten_und_grenzen_der_api(client, stamm, db_session):
    _, vid = stamm
    vorgang, hf, kosten = _vollstreckung(client, vid)
    _daten(client.post(vorgang + "/zahlungen", json={"datum": "2026-06-20", "betrag": 100}), 201)
    stufe_id = next(s["id"] for s in _daten(client.get(vorgang))["stufen"])
    _daten(client.post(f"/mahnwesen/stufen/{stufe_id}/folgestufe", json={"art": "urteil", "datum": "2026-07-01"}), 201)
    _daten(client.put(f"/mahnwesen/vollstreckung/kosten/{kosten['id']}/erstattung", json={
        "erstattet_am": "2026-07-05", "erstattet_betrag": 60,
    }))
    akte = db_session.get(Mahnvorgang, int(vorgang.rsplit("/", 1)[1]))
    d = mieterabrechnung.berechnen(db_session, akte, date(2026, 7, 31))
    # 100 € vor dem neuen Titel auf den Vorschuss gezahlt; verlangt sind nach Erstattung 40 €, also 40 € vorher bezahlt.
    assert [(p.betrag, p.erstattet, p.angesetzt, p.vorher_bezahlt) for p in d.vollstreckung] == [(100, 60, 40, 40)]
    assert any(b.text.startswith("Überschuss vorab getilgter") for b in d.buchungen)

    assert client.get(vorgang + "/mieterabrechnung/vorbelegung", params={"stichtag": "2026-05-01"}).status_code == 422
    eingabe = {"stichtag": "2026-05-01", "absender": "Test-Vermieter", "empfaengeranschrift": "Test-Mieter"}
    assert client.post(vorgang + "/mieterabrechnung.pdf", json=eingabe).status_code == 422
    antwort = client.post(vorgang + "/mieterabrechnung.pdf", json={**eingabe, "stichtag": "2026-07-31"})
    assert antwort.status_code == 200 and "no-store" in antwort.headers["cache-control"]
    assert "absender" in _daten(client.get(vorgang + "/mieterabrechnung/vorbelegung", params={"stichtag": "2026-07-31"}))
