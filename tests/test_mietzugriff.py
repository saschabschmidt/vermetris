"""Eigentumszeiträume, fremde Mietpositionen und belegte Nachläufe."""

import csv
import io
from datetime import date, datetime, timedelta
from decimal import Decimal

from app import security
from app.models import Einheit, Forderung, Forderungserlass, Immobilie, Mieter, Mietvertrag, Zahlung, ZahlungZuordnung
from app.models_auth import BenutzerEigentuemer, Rolle
from app.models_extensions import Dokument, Eigentuemer, EigentumsAnteil
from app.services import benutzer

PASSWORT = "TEST-Passwort-lang-genug-Mietzugriff"


def _anmelden(client, login, passwort=PASSWORT):
    antwort = client.post("/auth/login", json={"benutzername": login, "passwort": passwort})
    assert antwort.status_code == 200
    return {"X-Vermetris-CSRF": antwort.json()["csrf_token"]}


def _forderung(db, vertrag, einheit, von, bis, betrag, typ="kaltmiete"):
    f = Forderung(
        mietvertrag_id=vertrag.id, einheit_id=einheit.id, monat=von.replace(day=1), typ=typ,
        betrag=Decimal(betrag), faellig_am=von, von=von, bis=bis,
        tage=(bis - von).days + 1, tage_im_monat=30,
    )
    db.add(f)
    return f


def _mietbericht(c, von, bis, *, forderungen, zahlungsanteile):
    params = {"von": von, "bis": bis}
    summary = c.get("/kennzahlen/eigene-miete", params=params)
    assert summary.status_code == 200, summary.text
    assert summary.headers["cache-control"] == "no-store"
    assert summary.json() == {
        "von": von, "bis": bis, "umfang": "Freigegebene Mietkontopositionen",
        "forderungen_anzahl": forderungen[0], "forderungen_summe": forderungen[1],
        "zahlungsanteile_anzahl": zahlungsanteile[0], "zahlungsanteile_summe": zahlungsanteile[1],
    }
    export = c.get("/reports/eigene-miete.csv", params=params)
    assert export.status_code == 200, export.text
    assert export.headers["cache-control"] == "no-store"
    assert export.headers["content-disposition"] == 'attachment; filename="vermetris_mietauswertung.csv"'
    assert list(csv.reader(io.StringIO(export.content.decode("utf-8-sig")), delimiter=";")) == [
        ["Kennzahl", "Von", "Bis", "Anzahl", "Betrag (EUR)", "Umfang"],
        ["Mietforderungen nach Leistungszeitraum", von, bis, str(forderungen[0]),
         (forderungen[1] or "").replace(".", ","), "Freigegebene Mietkontopositionen"],
        ["Zahlungsanteile nach Buchungstag", von, bis, str(zahlungsanteile[0]),
         (zahlungsanteile[1] or "").replace(".", ","), "Freigegebene Mietkontopositionen"],
    ]


def test_historischer_mietkontoauszug_zeigt_nur_eigene_positionen_und_belegten_nachlauf(auth_unangemeldet, db_session):
    c, db = auth_unangemeldet, db_session
    for route in ("/kennzahlen/eigene-miete", "/reports/eigene-miete.csv"):
        assert c.get(route, params={"von": "2025-06-01", "bis": "2025-06-30"}).status_code == 401
    haus = Immobilie(name="TEST-Haus", adresse="TEST-Adresse")
    anderes_haus = Immobilie(name="TEST-Haus Stellplatz", adresse="TEST-Adresse Stellplatz")
    person_a, person_b = Eigentuemer(name="TEST-Eigentuemer A"), Eigentuemer(name="TEST-Eigentuemer B")
    mieter = Mieter(vorname="TEST-Mieter", nachname="TEST", kontakt_daten="TEST-Kontakt bleibt verborgen")
    db.add_all([haus, anderes_haus, person_a, person_b, mieter, Rolle(schluessel="eigentuemer")])
    db.flush()
    wohnung = Einheit(immobilie_id=haus.id, typ="Wohnung")
    stellplatz = Einheit(immobilie_id=anderes_haus.id, typ="Stellplatz")
    db.add_all([wohnung, stellplatz])
    db.flush()
    vertrag = Mietvertrag(einheit_id=wohnung.id, mieter_id=mieter.id, startdatum=date(2025, 1, 1))
    vertrag.weitere_einheiten.append(stellplatz)
    fremder_vertrag = Mietvertrag(einheit_id=stellplatz.id, mieter_id=mieter.id, startdatum=date(2025, 1, 1))
    db.add_all([vertrag, fremder_vertrag])
    db.flush()
    for person, einheit, ab, bis in (
        (person_a, wohnung, date(2025, 5, 1), date(2025, 5, 15)),
        (person_a, wohnung, date(2025, 5, 16), date(2025, 5, 31)),
        (person_a, wohnung, date(2025, 6, 1), date(2025, 6, 30)),
        (person_b, wohnung, date(2025, 7, 1), None),
        (person_b, stellplatz, date(2025, 1, 1), None),
    ):
        db.add(EigentumsAnteil(
            einheit_id=einheit.id, eigentuemer_id=person.id, zaehler=1, nenner=1, gueltig_ab=ab, gueltig_bis=bis,
        ))
    for login, person in (("TEST-A", person_a), ("TEST-B", person_b)):
        konto = benutzer.anlegen(db, login, login, rolle="eigentuemer", passwort_hash=security.password_hash(PASSWORT))
        db.add(BenutzerEigentuemer(benutzer_id=konto.id, eigentuemer_id=person.id, gueltig_ab=date.today()))

    mai = _forderung(db, vertrag, wohnung, date(2025, 5, 1), date(2025, 5, 31), "510")
    juni = _forderung(db, vertrag, wohnung, date(2025, 6, 1), date(2025, 6, 30), "600")
    juli = _forderung(db, vertrag, wohnung, date(2025, 7, 1), date(2025, 7, 31), "700")
    fremd = _forderung(db, vertrag, stellplatz, date(2025, 6, 1), date(2025, 6, 30), "500", "stellplatzmiete")
    _forderung(db, fremder_vertrag, stellplatz, date(2025, 6, 1), date(2025, 6, 30), "800")
    # Ein untrennbarer Zeitraum über den Eigentümerwechsel bleibt gesperrt.
    _forderung(db, vertrag, wohnung, date(2025, 6, 20), date(2025, 7, 10), "91", "nk_vorauszahlung")
    normal = Zahlung(mietvertrag_id=vertrag.id, datum=date(2025, 5, 10), betrag=Decimal(510))
    sammel = Zahlung(mietvertrag_id=vertrag.id, datum=date(2025, 7, 5), betrag=Decimal(1340),
                     kommentar="TEST-Verwendungszweck bleibt verborgen")
    beleg = Dokument(objekt_typ="mietvertrag", objekt_id=vertrag.id, kategorie="sonstiges",
                     dateiname="TEST-Beleg.pdf", pfad="TEST-Beleg.pdf")
    db.add_all([normal, sammel, beleg])
    db.flush()
    z = ZahlungZuordnung(zahlung_id=sammel.id, forderung_id=juni.id, betrag=Decimal(600), methode="manuell")
    db.add_all([
        z,
        ZahlungZuordnung(zahlung_id=sammel.id, forderung_id=fremd.id, betrag=Decimal(500), methode="manuell"),
        ZahlungZuordnung(zahlung_id=normal.id, forderung_id=mai.id, betrag=Decimal(510), methode="manuell"),
    ])
    db.commit()

    pfad = f"/miete/eigene-mietkonten/{vertrag.id}"
    _anmelden(c, "TEST-A")
    assert c.get("/miete/eigene-mietkonten").json() == [{"mietvertrag_id": vertrag.id, "einheit_id": wohnung.id}]
    auszug = c.get(pfad).json()
    assert {f["id"] for f in auszug["forderungen"]} == {mai.id, juni.id}
    assert {f["id"]: f["offen"] for f in auszug["forderungen"]} == {mai.id: "0.00", juni.id: "600.00"}
    assert {p["betrag"] for p in auszug["zahlungen"]} == {"510.00"}
    assert c.get(f"/miete/eigene-mietkonten/{fremder_vertrag.id}").status_code == 404
    assert c.get(f"/miete/vertraege/{vertrag.id}/mietkonto").status_code == 403
    _mietbericht(c, "2025-05-01", "2025-07-31", forderungen=(2, "1110.00"), zahlungsanteile=(1, "510.00"))
    _mietbericht(c, "2025-07-01", "2025-07-31", forderungen=(0, None), zahlungsanteile=(0, None))
    _mietbericht(c, "2025-06-02", "2025-06-30", forderungen=(0, None), zahlungsanteile=(0, None))
    for route in ("/kennzahlen/eigene-miete", "/reports/eigene-miete.csv"):
        assert c.get(route, params={"von": "2025-06-30", "bis": "2025-06-01"}).status_code == 422
        assert c.get(route, params={"von": "2025-06-01", "bis": date.today() + timedelta(days=1)}).status_code == 422

    headers = _anmelden(c, "TEST-Admin", "TEST-Passwort-lang-genug-Admin")
    freigabe = c.post(f"/miete/zuordnungen/{z.id}/nachlaeufe", headers=headers, json={
        "eigentuemer_id": person_a.id, "beleg_id": beleg.id, "betrag": "400",
    })
    assert freigabe.status_code == 201, freigabe.text
    assert c.post(f"/miete/zuordnungen/{z.id}/nachlaeufe", headers=headers, json={
        "eigentuemer_id": person_a.id, "beleg_id": beleg.id, "betrag": "201",
    }).status_code == 409
    admin_konto = c.get(f"/miete/vertraege/{vertrag.id}/mietkonto")
    assert admin_konto.status_code == 200
    assert any(p["betrag"] == 1340 for p in admin_konto.json()["zahlungen"])
    _mietbericht(c, "2025-05-01", "2025-07-31", forderungen=(6, "3201.00"), zahlungsanteile=(3, "1610.00"))

    _anmelden(c, "TEST-A")
    auszug = c.get(pfad)
    assert auszug.status_code == 200, auszug.text
    assert {p["betrag"] for p in auszug.json()["zahlungen"]} == {"510.00", "400.00"}
    assert {f["id"]: f["offen"] for f in auszug.json()["forderungen"]} == {mai.id: "0.00", juni.id: "200.00"}
    assert auszug.json()["sichtbare_zahlungen_summe"] == "910.00"
    assert "1340" not in auszug.text
    assert "TEST-Verwendungszweck" not in auszug.text
    assert "TEST-Kontakt" not in auszug.text
    export = c.get(pfad + "/csv")
    assert export.status_code == 200
    assert "400,00" in export.text and "510,00" in export.text
    assert "1340" not in export.text and "500,00" not in export.text
    assert "TEST-Verwendungszweck" not in export.text
    assert c.get(f"/miete/eigene-mietkonten/{fremder_vertrag.id}/csv").status_code == 404
    _mietbericht(c, "2025-05-01", "2025-07-31", forderungen=(2, "1110.00"), zahlungsanteile=(2, "910.00"))
    _mietbericht(c, "2025-06-01", "2025-06-30", forderungen=(1, "600.00"), zahlungsanteile=(0, None))
    _mietbericht(c, "2025-07-05", "2025-07-05", forderungen=(0, None), zahlungsanteile=(1, "400.00"))
    juni_zeitraum = {"von": "2025-06-01", "bis": "2025-06-30"}
    nachlauf_zeitraum = {"von": "2025-07-05", "bis": "2025-07-05"}
    juni_konto = c.get(pfad, params=juni_zeitraum)
    assert juni_konto.status_code == 200 and juni_konto.headers["cache-control"] == "no-store"
    assert [f["id"] for f in juni_konto.json()["forderungen"]] == [juni.id]
    assert juni_konto.json()["stichtag"] == "2025-06-30"
    assert juni_konto.json()["forderungen"][0]["offen"] == "600.00"
    assert juni_konto.json()["zahlungen"] == [] and juni_konto.json()["sichtbare_forderungen_summe"] == "600.00"
    nachlauf_konto = c.get(pfad, params=nachlauf_zeitraum).json()
    assert nachlauf_konto["forderungen"] == [] and nachlauf_konto["sichtbare_zahlungen_summe"] == "400.00"
    assert nachlauf_konto["zahlungen"] == [{"id": z.id, "forderung_id": juni.id, "datum": "2025-07-05",
                                            "betrag": "400.00", "bestaetigter_nachlauf": True}]
    export = c.get(pfad + "/csv", params=nachlauf_zeitraum)
    assert export.status_code == 200 and "no-store" in export.headers["cache-control"]
    assert list(csv.reader(io.StringIO(export.content.decode("utf-8-sig")), delimiter=";")) == [
        ["Eintrag", "Forderung", "Von", "Bis", "Datum", "Betrag (EUR)", "Erlassen (EUR)", "Abgelöst (EUR)", "Offen im Auszug (EUR)"],
        ["Bestätigter Nachlauf", str(juni.id), "", "", "2025-07-05", "400,00", "", "", ""],
    ]
    for zusatz in ("", "/csv"):
        assert c.get(pfad + zusatz, params={"von": "2025-06-01"}).status_code == 422
        assert c.get(pfad + zusatz, params={"von": "2025-06-30", "bis": "2025-06-01"}).status_code == 422
        assert c.get(pfad + zusatz, params={"von": "2025-06-01", "bis": str(date.today() + timedelta(days=1))}).status_code == 422
        assert c.get(f"/miete/eigene-mietkonten/{fremder_vertrag.id}" + zusatz, params=nachlauf_zeitraum).status_code == 404

    _anmelden(c, "TEST-B")
    auszug = c.get(pfad).json()
    assert {f["id"] for f in auszug["forderungen"]} == {fremd.id, juli.id}
    assert {p["betrag"] for p in auszug["zahlungen"]} == {"500.00"}
    _mietbericht(c, "2025-05-01", "2025-07-31", forderungen=(3, "2000.00"), zahlungsanteile=(1, "500.00"))

    headers = _anmelden(c, "TEST-Admin", "TEST-Passwort-lang-genug-Admin")
    assert c.post(f"/miete/nachlaeufe/{freigabe.json()['id']}/widerrufen", headers=headers).status_code == 204
    _anmelden(c, "TEST-A")
    assert {p["betrag"] for p in c.get(pfad).json()["zahlungen"]} == {"510.00"}
    leer = c.get(pfad, params=nachlauf_zeitraum).json()
    assert leer["forderungen"] == [] and leer["zahlungen"] == []
    _mietbericht(c, "2025-07-05", "2025-07-05", forderungen=(0, None), zahlungsanteile=(0, None))


def test_eigentuemer_auszug_zeigt_erlasse_und_rest_zum_stichtag(auth_unangemeldet, db_session):
    c, db = auth_unangemeldet, db_session
    eigentuemer = Eigentuemer(name="TEST-Eigentuemer")
    einheit = Einheit(typ="Wohnung", immobilie=Immobilie(name="TEST-Haus", adresse="TEST-Adresse"))
    mieter = Mieter(vorname="TEST", nachname="Mieter")
    db.add(mieter)
    db.flush()
    vertrag = Mietvertrag(einheit=einheit, mieter_id=mieter.id, startdatum=date(2025, 1, 1))
    db.add_all([Rolle(schluessel="eigentuemer"), eigentuemer, vertrag])
    db.flush()
    db.add(EigentumsAnteil(einheit_id=einheit.id, eigentuemer_id=eigentuemer.id, zaehler=1, nenner=1,
                           gueltig_ab=date(2025, 1, 1), gueltig_bis=date(2025, 7, 31)))
    konto = benutzer.anlegen(db, "TEST-Erlass", "TEST", rolle="eigentuemer", passwort_hash=security.password_hash(PASSWORT))
    db.add(BenutzerEigentuemer(benutzer_id=konto.id, eigentuemer_id=eigentuemer.id, gueltig_ab=date.today()))
    f = _forderung(db, vertrag, einheit, date(2025, 6, 1), date(2025, 6, 30), "600")
    vorauszahlung = Zahlung(mietvertrag_id=vertrag.id, datum=date(2025, 5, 30), betrag=Decimal("400"))
    db.add(vorauszahlung)
    db.flush()
    db.add(ZahlungZuordnung(zahlung_id=vorauszahlung.id, forderung_id=f.id, betrag=Decimal("400"), methode="manuell"))
    for tag, betrag in ((date(2025, 6, 28), "50"), (date(2025, 7, 2), "30"), (date(2025, 8, 2), "17")):
        db.add(Forderungserlass(forderung_id=f.id, betrag=Decimal(betrag), wirksam_am=tag, erstellt_am=datetime(2025, 8, 5),
                               grund="TEST-Erlassgrund"))
    db.commit()

    _anmelden(c, "TEST-Erlass")
    pfad = f"/miete/eigene-mietkonten/{vertrag.id}"
    juni = {"von": "2025-06-01", "bis": "2025-06-30"}
    antwort = c.get(pfad, params=juni)
    assert antwort.status_code == 200, antwort.text
    auszug = antwort.json()
    assert auszug["stichtag"] == "2025-06-30"
    assert auszug["zahlungen"] == []
    forderung = auszug["forderungen"][0]
    assert (forderung["betrag"], forderung["erlassen"], forderung["offen"]) == ("600.00", "50.00", "150.00")
    aktuell = c.get(pfad)
    assert aktuell.status_code == 200, aktuell.text
    forderung = aktuell.json()["forderungen"][0]
    assert (forderung["erlassen"], forderung["offen"]) == ("80.00", "120.00")
    assert "TEST-Erlassgrund" not in aktuell.text
    export = c.get(pfad + "/csv", params=juni)
    assert export.status_code == 200, export.text
    assert list(csv.reader(io.StringIO(export.content.decode("utf-8-sig")), delimiter=";"))[1] == [
        "Forderung", str(f.id), "2025-06-01", "2025-06-30", "2025-06-01", "600,00", "50,00", "0,00", "150,00",
    ]
