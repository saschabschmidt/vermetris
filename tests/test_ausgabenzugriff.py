"""Freigegebene Ausgabenpositionen vor Summenbildung und CSV filtern."""

import csv
import io
from datetime import date, timedelta
from decimal import Decimal

from app import security
from app.models import Ausgabe, AusgabePosition, Darlehen, EigeneKategorie, Einheit, Erwerb, Immobilie, KostenVorlage, Massnahme
from app.models_auth import BenutzerEigentuemer, Rolle
from app.models_extensions import Eigentuemer, EigentumsAnteil
from app.services import benutzer

PASSWORT = "TEST-Passwort-lang-genug-Ausgabenzugriff"
VON = date(2025, 6, 1)
BIS = date(2025, 6, 30)
TAG = date(2025, 6, 18)
KENNZAHLEN = "/kennzahlen/eigene-ausgaben"
CSV = "/reports/eigene-ausgaben.csv"
POSITIONEN = "/ausgaben/eigene-positionen"


def _pruefe_auswertung(client, anzahl, summe, *, von=VON, bis=BIS, admin=False):
    umfang = "Bezahlte Ausgabenpositionen" if admin else "Freigegebene bezahlte Ausgabenpositionen"
    bericht = client.get(KENNZAHLEN, params={"von": von, "bis": bis})
    assert bericht.status_code == 200, bericht.text
    assert bericht.headers["cache-control"] == "no-store"
    assert bericht.json() == {
        "von": str(von), "bis": str(bis), "umfang": umfang, "ausgaben_anzahl": anzahl, "ausgaben_summe": summe,
    }
    export = client.get(CSV, params={"von": von, "bis": bis})
    assert export.status_code == 200, export.text
    assert export.headers["cache-control"] == "no-store"
    assert export.headers["content-disposition"] == 'attachment; filename="vermetris_ausgabenauswertung.csv"'
    assert list(csv.reader(io.StringIO(export.content.decode("utf-8-sig")), delimiter=";")) == [
        ["Kennzahl", "Von", "Bis", "Anzahl", "Betrag (EUR)", "Umfang"],
        ["Bezahlte Ausgabenpositionen nach Zahlungsdatum", str(von), str(bis), str(anzahl),
         (summe or "").replace(".", ","), umfang],
    ]
    positionen = client.get(POSITIONEN, params={"von": von, "bis": bis})
    assert positionen.status_code == 200 and positionen.headers["cache-control"] == "no-store"
    zeilen = positionen.json()
    assert len(zeilen) == anzahl
    assert (str(sum((Decimal(z["betrag"]) for z in zeilen), Decimal("0.00"))) if zeilen else None) == summe
    return zeilen


def test_ausgabenauswertung_filtert_zeitraum_einheiten_und_zusatzbezuege(client, db_session):
    db = db_session
    haus = Immobilie(name="TEST-Haus", adresse="TEST-Adresse")
    fremd = Immobilie(name="TEST-Fremdes Haus", adresse="TEST-Fremde Adresse")
    a, b = Eigentuemer(name="TEST-A"), Eigentuemer(name="TEST-B")
    db.add_all([haus, fremd, a, b, Rolle(schluessel="eigentuemer")])
    db.flush()
    eins = Einheit(immobilie_id=haus.id, typ="Wohnung", bezeichnung="TEST-Einheit A")
    zwei = Einheit(immobilie_id=haus.id, typ="Stellplatz")
    drei = Einheit(immobilie_id=fremd.id, typ="Wohnung")
    db.add_all([eins, zwei, drei])
    db.flush()
    for person, einheit, ab, bis in (
        (a, eins, VON, BIS), (a, eins, date(2025, 8, 1), None),
        (b, zwei, date(2025, 1, 1), None), (b, drei, date(2025, 1, 1), None),
    ):
        db.add(EigentumsAnteil(einheit_id=einheit.id, eigentuemer_id=person.id, zaehler=1, nenner=1,
                               gueltig_ab=ab, gueltig_bis=bis))
    for buchstabe, person in (("A", a), ("B", b)):
        konto = benutzer.anlegen(db, f"TEST-Ausgaben-{buchstabe}", person.name, rolle="eigentuemer",
                                 passwort_hash=security.password_hash(PASSWORT))
        db.add(BenutzerEigentuemer(benutzer_id=konto.id, eigentuemer_id=person.id, gueltig_ab=date.today()))
    vorlage = KostenVorlage(bezeichnung="TEST-Vorlage", immobilie_id=haus.id, einheit_id=eins.id,
                            turnus="monatlich", erster_termin=VON)
    massnahme = Massnahme(immobilie_id=haus.id, einheit_id=zwei.id, titel="TEST-Maßnahme", gemeldet_am=VON)
    darlehen = Darlehen(immobilie_id=haus.id, kreditgeber="TEST-Kreditgeber", ursprungsbetrag=5000)
    erwerb = Erwerb(datum=VON, kaufpreis=10000)
    privat = EigeneKategorie(grundkategorie="instandhaltung", name="TEST-Vertrauliche-Unterkategorie")
    db.add_all([vorlage, massnahme, darlehen, erwerb, privat])
    db.commit()

    def beleg(einheit, titel, *, freigeben):
        r = client.post("/dokumente", data={
            "objekt_typ": "einheit", "objekt_id": einheit.id, "kategorie": "rechnung", "dokument_datum": str(TAG),
        }, files={"datei": (titel + ".pdf", b"%PDF-1.4\n" + titel.encode() + b"\n%%EOF\n", "application/pdf")})
        assert r.status_code == 201, r.text
        id_ = r.json()["id"]
        if freigeben:
            r = client.post(f"/dokumente/{id_}/freigabe", json={
                "von": str(TAG), "bis": str(TAG), "grundlage": "TEST-Kostenbeleg",
            })
            assert r.status_code == 201, r.text
        return id_

    freier_beleg = beleg(eins, "TEST-Rechnung-freigegeben", freigeben=True)
    gesperrter_beleg = beleg(eins, "TEST-Rechnung-gesperrt", freigeben=False)
    fremder_beleg = beleg(zwei, "TEST-Fremdrechnung", freigeben=True)

    def ausgabe(*positionen, **felder):
        werte = {"immobilie_id": haus.id, "einheit_id": eins.id, "datum": TAG, "bezahlt_am": TAG}
        werte.update(felder)
        db.add(Ausgabe(
            **werte, lieferant="TEST-Lieferant", beschreibung="TEST-Interner Text", rechnungsnummer="TEST-Rechnungsnummer",
            positionen=[AusgabePosition(kategorie=kategorie, betrag=Decimal(betrag), text="TEST-Positionsnotiz",
                                        eigene_kategorie_id=privat.id if kategorie == "instandhaltung" else None)
                        for kategorie, betrag in positionen],
        ))

    def kosten(betrag, **felder):
        ausgabe(("instandhaltung", betrag), **felder)

    ausgabe(("instandhaltung", "100.25"), ("instandhaltung", "-10.00"), ("schuldzinsen", "97.00"))
    kosten("40", einheit_id=None)
    kosten("19.75", dokument_id=freier_beleg, vorlage_id=vorlage.id, leistung_von=VON, leistung_bis=BIS)
    kosten("73", einheit_id=zwei.id)
    kosten("82", immobilie_id=fremd.id, einheit_id=drei.id)
    kosten("33", leistung_von=date(2025, 5, 31), leistung_bis=BIS)
    kosten("34", leistung_von=VON, leistung_bis=BIS, bezahlt_am=date(2025, 7, 2))
    kosten("35", leistung_von=VON, leistung_bis=BIS, bezahlt_am=date(2025, 8, 3))
    kosten("36", leistung_von=VON)
    kosten("37", leistung_von=BIS, leistung_bis=VON)
    kosten("38", bezahlt_am=None)
    kosten("39", dokument_id=gesperrter_beleg)
    kosten("40", dokument_id=fremder_beleg)
    kosten("41", darlehen_id=darlehen.id)
    kosten("42", erwerb_id=erwerb.id)
    kosten("43", einheit_id=None, massnahme_id=massnahme.id)
    kosten("44", einheit_id=zwei.id, vorlage_id=vorlage.id)
    db.commit()

    admin = (client.cookies.get(security.COOKIE_NAME), client.headers["X-Vermetris-CSRF"])
    _pruefe_auswertung(client, 16, "757.00", admin=True)
    client.cookies.clear()
    for route in (KENNZAHLEN, CSV, POSITIONEN):
        assert client.get(route, params={"von": VON, "bis": BIS}).status_code == 401

    def anmelden(person):
        client.cookies.clear()
        r = client.post("/auth/login", json={"benutzername": f"TEST-Ausgaben-{person}", "passwort": PASSWORT})
        assert r.status_code == 200, r.text
        client.headers["X-Vermetris-CSRF"] = r.json()["csrf_token"]

    anmelden("A")
    zeilen = _pruefe_auswertung(client, 4, "150.00")
    assert [z["betrag"] for z in zeilen] == ["19.75", "40.00", "-10.00", "100.25"]
    assert zeilen[0] == {
        "id": zeilen[0]["id"], "immobilie_id": haus.id, "einheit_id": eins.id, "objekt": haus.name,
        "einheit": eins.bezeichnung, "bezahlt_am": str(TAG), "leistung_von": str(VON), "leistung_bis": str(BIS),
        "grundkategorie": "Instandhaltung und Reparaturen", "betrag": "19.75", "gruppenhinweis": None,
    }
    assert zeilen[1]["einheit_id"] is None and zeilen[1]["leistung_von"] == zeilen[1]["leistung_bis"] == str(TAG)
    params = {"von": VON, "bis": BIS}
    for skip in range(4):
        assert client.get(POSITIONEN, params=params | {"skip": skip, "limit": 1}).json() == [zeilen[skip]]
    assert client.get(POSITIONEN, params=params | {"skip": 4, "limit": 1}).json() == []
    assert client.get(POSITIONEN, params=params | {"limit": 101}).status_code == 422
    assert client.get(POSITIONEN, params=params | {"skip": -1}).status_code == 422
    _pruefe_auswertung(client, 0, None, von=date(2025, 7, 1), bis=date(2025, 8, 31))
    for route in (KENNZAHLEN, CSV, POSITIONEN):
        assert client.get(route, params={"von": BIS, "bis": VON}).status_code == 422
        assert client.get(route, params={"von": VON, "bis": date.today() + timedelta(days=1)}).status_code == 422
    assert client.get("/ausgaben").status_code == 403
    assert client.get("/kennzahlen").status_code == 403

    anmelden("B")
    _pruefe_auswertung(client, 3, "195.00")

    client.cookies.clear()
    client.cookies.set(security.COOKIE_NAME, admin[0])
    client.headers["X-Vermetris-CSRF"] = admin[1]
    assert client.post(f"/dokumente/{freier_beleg}/freigabe/widerrufen").status_code == 204
    anmelden("A")
    zeilen = _pruefe_auswertung(client, 3, "130.25")
    assert "19.75" not in {z["betrag"] for z in zeilen}
    zuordnung = db.query(BenutzerEigentuemer).filter_by(eigentuemer_id=a.id).one()
    zuordnung.daten_bis = BIS
    db.commit()
    assert all(z["objekt"] is None and z["einheit"] is None for z in _pruefe_auswertung(client, 3, "130.25"))
