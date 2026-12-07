"""Objekt- und Einheitsabfragen verwenden den Bestand des angemeldeten Kontos."""

import csv
import io
from datetime import date, timedelta

from app import security
from app.models import Einheit, Immobilie
from app.models_auth import BenutzerEigentuemer, BenutzerRolle, Rolle
from app.models_extensions import Eigentuemer, EigentumsAnteil
from app.services import benutzer

PASSWORT = "TEST-Passwort-lang-genug-Bestand"


def _konto(db, login: str, person: Eigentuemer, heute):
    konto = benutzer.anlegen(db, login, login, passwort_hash=security.password_hash(PASSWORT))
    db.flush()
    db.delete(db.get(BenutzerRolle, (konto.id, "admin")))
    db.add(BenutzerRolle(benutzer_id=konto.id, rolle="eigentuemer"))
    zuordnung = BenutzerEigentuemer(benutzer_id=konto.id, eigentuemer_id=person.id, gueltig_ab=heute)
    db.add(zuordnung)
    return zuordnung


def _anmelden(client, login, passwort=PASSWORT):
    antwort = client.post("/auth/login", json={"benutzername": login, "passwort": passwort})
    assert antwort.status_code == 200
    return {"X-Vermetris-CSRF": antwort.json()["csrf_token"]}


def _bestandsberichte(client, *, objekte: int, einheiten: int, admin: bool = False):
    zahlen = client.get("/kennzahlen/bestand")
    assert zahlen.status_code == 200
    assert zahlen.headers["cache-control"] == "no-store"
    assert zahlen.json() == {"objekte": objekte, "einheiten": einheiten}

    bericht = client.get("/reports/bestand.csv")
    assert bericht.status_code == 200
    assert bericht.headers["cache-control"] == "no-store"
    assert bericht.headers["content-disposition"] == 'attachment; filename="vermetris_bestand.csv"'
    zeilen = csv.DictReader(io.StringIO(bericht.content.decode("utf-8-sig")), delimiter=";")
    assert zeilen.fieldnames == ["Objekt-ID", "Objekt", "Adresse", "Einheit-ID", "Einheit", "Typ", "Umfang"]
    zeilen = list(zeilen)
    assert len({zeile["Objekt-ID"] for zeile in zeilen}) == objekte
    assert sum(bool(zeile["Einheit-ID"]) for zeile in zeilen) == einheiten
    assert all(zeile["Umfang"] == ("Gesamtbestand" if admin else "Freigegebener Bestand") for zeile in zeilen)
    return zeilen


def test_objekt_mitbeteiligung_fremde_ids_und_aktuelles_recht(auth_unangemeldet, db_session):
    heute = date.today()
    gestern = heute - timedelta(days=1)
    morgen = heute + timedelta(days=1)
    c = auth_unangemeldet
    assert c.get("/kennzahlen/bestand").status_code == 401
    assert c.get("/reports/bestand.csv").status_code == 401
    haus_b = Immobilie(name="TEST-Haus B", adresse="TEST-Adresse B")
    haus_a = Immobilie(name="TEST-Haus A", adresse="TEST-Adresse A", titelbild_dokument_id=9384)
    ehemaliges_haus = Immobilie(name="TEST-Haus früher", adresse="TEST-Adresse früher")
    zukunft_haus = Immobilie(name="TEST-Haus künftig", adresse="TEST-Adresse künftig")
    person_a = Eigentuemer(name="TEST-Person A")
    person_b = Eigentuemer(name="TEST-Person B")
    person_c = Eigentuemer(name="TEST-Person C")
    db_session.add_all([
        haus_b, haus_a, ehemaliges_haus, zukunft_haus, person_a, person_b, person_c, Rolle(schluessel="eigentuemer"),
    ])
    db_session.flush()
    wohnung_a = Einheit(immobilie_id=haus_a.id, typ="Wohnung", bezeichnung="TEST-A")
    stellplatz_a = Einheit(immobilie_id=haus_a.id, typ="Stellplatz", grundsteuer_aktenzeichen="TEST-Aktenzeichen A")
    wohnung_b = Einheit(immobilie_id=haus_b.id, typ="Wohnung", bezeichnung="TEST-B")
    wohnung_alt = Einheit(immobilie_id=ehemaliges_haus.id, typ="Wohnung")
    wohnung_neu = Einheit(immobilie_id=zukunft_haus.id, typ="Wohnung")
    db_session.add_all([wohnung_a, stellplatz_a, wohnung_b, wohnung_alt, wohnung_neu])
    db_session.flush()

    for einheit, person, ab, bis in (
        (wohnung_a, person_a, gestern, heute),
        (stellplatz_a, person_c, gestern, None),
        (wohnung_b, person_b, gestern, None),
        (wohnung_alt, person_a, gestern, gestern),
        (wohnung_neu, person_a, morgen, None),
    ):
        db_session.add(EigentumsAnteil(
            einheit_id=einheit.id, eigentuemer_id=person.id, zaehler=1, nenner=2, gueltig_ab=ab, gueltig_bis=bis,
        ))
    zuordnung_a = _konto(db_session, "TEST-A", person_a, heute)
    _konto(db_session, "TEST-B", person_b, heute)
    # A ist auch Person B zugeordnet, aber nur für historische Daten.
    db_session.add(BenutzerEigentuemer(
        benutzer_id=zuordnung_a.benutzer_id, eigentuemer_id=person_b.id, gueltig_ab=heute, daten_bis=gestern,
    ))
    db_session.commit()

    csrf_a = _anmelden(c, "TEST-A")
    assert [objekt["id"] for objekt in c.get("/immobilien/?limit=1").json()] == [haus_a.id]
    assert c.get(f"/immobilien/{haus_a.id}").json()["titelbild_dokument_id"] is None
    assert c.get(f"/immobilien/{haus_b.id}").status_code == 404
    assert c.get(f"/immobilien/{ehemaliges_haus.id}").status_code == 404
    assert c.get(f"/immobilien/{zukunft_haus.id}").status_code == 404
    assert {einheit["id"] for einheit in c.get("/einheiten/").json()} == {wohnung_a.id, stellplatz_a.id}
    assert c.get(f"/einheiten/{stellplatz_a.id}").json()["grundsteuer_aktenzeichen"] is None
    assert c.get(f"/einheiten/?immobilie_id={haus_b.id}").json() == []
    assert c.get(f"/einheiten/{wohnung_b.id}").status_code == 404
    assert c.patch(f"/einheiten/{wohnung_b.id}", json={"bezeichnung": "TEST-verboten"}, headers=csrf_a).status_code == 403
    assert c.get("/kennzahlen").status_code == 403
    assert c.get("/reports/portfolio/bank").status_code == 403
    zeilen_a = _bestandsberichte(c, objekte=1, einheiten=2)
    assert {int(z["Objekt-ID"]) for z in zeilen_a} == {haus_a.id}
    assert {int(z["Einheit-ID"]) for z in zeilen_a} == {wohnung_a.id, stellplatz_a.id}

    _anmelden(c, "TEST-B")
    assert [objekt["id"] for objekt in c.get("/immobilien/").json()] == [haus_b.id]
    assert {einheit["id"] for einheit in c.get("/einheiten/").json()} == {wohnung_b.id}
    assert c.get(f"/immobilien/{haus_a.id}").status_code == 404
    assert c.get(f"/einheiten/{wohnung_a.id}").status_code == 404
    assert c.get(f"/einheiten/{wohnung_b.id}").status_code == 200
    zeilen_b = _bestandsberichte(c, objekte=1, einheiten=1)
    assert {(int(z["Objekt-ID"]), int(z["Einheit-ID"])) for z in zeilen_b} == {(haus_b.id, wohnung_b.id)}

    _anmelden(c, "TEST-A")
    zuordnung_a.widerrufen_am = security.utc_now()
    db_session.commit()
    assert c.get("/immobilien/").json() == []
    assert c.get("/einheiten/").json() == []
    assert _bestandsberichte(c, objekte=0, einheiten=0) == []
    assert c.get(f"/einheiten/{wohnung_a.id}").status_code == 404

    _anmelden(c, "TEST-Admin", "TEST-Passwort-lang-genug-Admin")
    assert len(c.get("/immobilien/").json()) == 4
    _bestandsberichte(c, objekte=4, einheiten=5, admin=True)
    assert c.get(f"/immobilien/{haus_a.id}").json()["titelbild_dokument_id"] == 9384
    assert c.get(f"/einheiten/{stellplatz_a.id}").json()["grundsteuer_aktenzeichen"] == "TEST-Aktenzeichen A"

def test_bestandsberichte_zaehlen_alle_seiten_und_sichern_csv_freitext(auth_unangemeldet, db_session):
    heute = date.today()
    person = Eigentuemer(name="TEST-Bestand")
    haeuser = [Immobilie(name=f"TEST-Haus {i}", adresse="TEST-Adresse") for i in range(101)]
    leer = Immobilie(name="TEST-Leeres Objekt", adresse="TEST-Leere Adresse")
    haeuser[0].name = " \t=TEST-Formel"
    haeuser[0].adresse = "+TEST-Straße"
    db_session.add_all([person, leer, *haeuser, Rolle(schluessel="eigentuemer")])
    db_session.flush()
    einheiten = [Einheit(immobilie_id=haus.id, typ="Wohnung") for haus in haeuser]
    zusatz = Einheit(immobilie_id=haeuser[0].id, bezeichnung="-TEST-Einheit", typ="@TEST-Typ")
    db_session.add_all([*einheiten, zusatz])
    db_session.flush()
    db_session.add_all(EigentumsAnteil(
        einheit_id=e.id, eigentuemer_id=person.id, zaehler=1, nenner=1, gueltig_ab=heute,
    ) for e in (*einheiten, zusatz))
    _konto(db_session, "TEST-Bestand", person, heute)
    db_session.commit()

    c = auth_unangemeldet
    _anmelden(c, "TEST-Bestand")
    erste_seite = c.get("/immobilien/").json()
    zweite_seite = c.get("/immobilien/?skip=100").json()
    assert len(erste_seite) == 100 and len(zweite_seite) == 1
    zeilen = _bestandsberichte(c, objekte=101, einheiten=102)
    assert {int(z["Objekt-ID"]) for z in zeilen} == {o["id"] for o in erste_seite + zweite_seite}
    formel = next(z for z in zeilen if z["Einheit-ID"] == str(zusatz.id))
    assert formel["Objekt"] == "' \t=TEST-Formel"
    assert formel["Adresse"] == "'+TEST-Straße"
    assert formel["Einheit"] == "'-TEST-Einheit"
    assert formel["Typ"] == "'@TEST-Typ"

    _anmelden(c, "TEST-Admin", "TEST-Passwort-lang-genug-Admin")
    zeilen_admin = _bestandsberichte(c, objekte=102, einheiten=102, admin=True)
    assert next(z for z in zeilen_admin if z["Objekt-ID"] == str(leer.id))["Einheit-ID"] == ""
