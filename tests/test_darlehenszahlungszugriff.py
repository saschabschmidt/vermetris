"""Belegte Ist-Zahlungen je Konto, Buchungstag und vollständiger Einheitszuordnung."""

from datetime import date, datetime, timedelta

from app import security
from app.models import Darlehen, Einheit, Immobilie
from app.models_auth import BenutzerEigentuemer, DarlehenszahlungFreigabe, Rolle
from app.models_extensions import BankImportLauf, Bankkonto, BankUmsatz, Eigentuemer, EigentumsAnteil
from app.services import benutzer


def test_darlehenszahlungen_brauchen_beleg_und_alle_einheiten_am_zahlungstag(client, db_session):
    db = db_session
    heute = date.today()

    def tag(tage):
        return heute - timedelta(days=tage)

    objekt = Immobilie(name="TEST-Darlehensobjekt", adresse="TEST-Adresse")
    a, b = Eigentuemer(name="TEST-Person-A"), Eigentuemer(name="TEST-Person-B")
    db.add_all([objekt, a, b, Rolle(schluessel="eigentuemer")])
    db.flush()
    eins, zwei = [Einheit(immobilie_id=objekt.id, typ="Wohnung") for _ in range(2)]
    db.add_all([eins, zwei])
    db.flush()
    ganz = Darlehen(immobilie_id=objekt.id, kreditgeber="TEST-Gemeinsam", ursprungsbetrag=90000, einheiten=[eins, zwei])
    einzeln = Darlehen(immobilie_id=objekt.id, kreditgeber="TEST-Einzeln", ursprungsbetrag=60000, einheiten=[eins])
    alt = Darlehen(immobilie_id=objekt.id, kreditgeber="TEST-Alt", ursprungsbetrag=40000)
    bank = Bankkonto(name="TEST-Bankkonto", art="gemischt")
    db.add_all([ganz, einzeln, alt, bank])
    db.flush()
    importlauf = BankImportLauf(bankkonto_id=bank.id, zeitpunkt=datetime.now(), groesse=1, sha256="0" * 64,
                               profil_json="{}", zeilen=1, importiert=1, dubletten=0, fehler=0, status="importiert")
    db.add(importlauf)
    db.flush()
    umsatz = BankUmsatz(bankkonto_id=bank.id, importlauf_id=importlauf.id, quellzeile=1, buchungstag=tag(29),
                        betrag=-1000, fingerprint="0" * 64, verwendungszweck="TEST-Interner-Rohtext")
    db.add(umsatz)
    for person, einheit, von, bis in ((a, eins, tag(60), tag(10)), (a, zwei, tag(55), tag(28)),
                                     (a, zwei, tag(26), tag(10)), (b, eins, tag(60), None)):
        db.add(EigentumsAnteil(einheit_id=einheit.id, eigentuemer_id=person.id, zaehler=1, nenner=2,
                               gueltig_ab=von, gueltig_bis=bis))
    passwort = "TEST-Darlehenszahlung-Passwort"
    for person in (a, b):
        konto = benutzer.anlegen(db, person.name, person.name, rolle="eigentuemer", passwort_hash=security.password_hash(passwort))
        db.add(BenutzerEigentuemer(benutzer_id=konto.id, eigentuemer_id=person.id, gueltig_ab=heute))
    db.commit()

    def buchen(darlehen, datum, betrag):
        r = client.post(f"/finanzierung/darlehen/{darlehen.id}/ist-zahlungen",
                        json={"datum": str(datum), "betrag": betrag, "notiz": "TEST-Interne-Notiz"})
        assert r.status_code == 201, r.text
        return r.json()["id"]

    def freigabe(zahlung_id, *einheiten):
        return client.post(f"/finanzierung/ist-zahlungen/{zahlung_id}/eigentuemer-freigabe",
                           json={"grundlage": "TEST-Beleg-geprüft", "einheit_ids": [e.id for e in einheiten]})

    manuell = buchen(ganz, tag(30), 91.25)
    luecke = buchen(ganz, tag(27), 87)
    danach = buchen(ganz, tag(26), 63.4)
    davor = buchen(ganz, tag(61), 55)
    buchen(ganz, tag(25), 39)  # unbelegte Altbuchung
    assert freigabe(buchen(alt, tag(30), 72), eins).status_code == 422
    assert freigabe(manuell, eins).status_code == 422
    assert freigabe(manuell, zwei, eins).status_code == 204
    assert freigabe(manuell, eins, zwei).status_code == 204  # Wiederholung
    assert freigabe(luecke, eins, zwei).status_code == 204
    assert freigabe(danach, eins, zwei).status_code == 204
    assert freigabe(davor, eins, zwei).status_code == 204
    r = client.post(f"/bankumsaetze/{umsatz.id}/zuordnungen", json={"anteile": [
        {"ziel": "darlehensrate", "darlehen_id": ganz.id, "betrag": 302.10},
        {"ziel": "darlehensrate", "darlehen_id": einzeln.id, "betrag": 501.55},
    ]})
    assert r.status_code == 201, r.text
    zuordnung = r.json()["zuordnungen"][0]["id"]
    for darlehen, einheiten in ((ganz, [eins, zwei]), (einzeln, [eins])):
        zahlung = next(z for z in client.get(f"/finanzierung/darlehen/{darlehen.id}/ist-zahlungen").json() if z["quelle"] == "bank")
        assert freigabe(zahlung["id"], *einheiten).status_code == 204
        if darlehen is ganz:
            bankzahlung_id = zahlung["id"]

    route = "/finanzierung/eigene-darlehenszahlungen"
    params = {"von": tag(70), "bis": heute}
    admin = (client.cookies.get(security.COOKIE_NAME), client.headers["X-Vermetris-CSRF"])
    client.cookies.clear()
    assert client.get(route, params=params).status_code == 401

    def anmelden(person):
        client.cookies.clear()
        r = client.post("/auth/login", json={"benutzername": person.name, "passwort": passwort})
        assert r.status_code == 200
        client.headers["X-Vermetris-CSRF"] = r.json()["csrf_token"]

    einzeln_sichtbar = {"darlehen_id": einzeln.id, "datum": str(tag(29)), "betrag": "501.55"}
    gemeinsam_sichtbar = {"darlehen_id": ganz.id, "datum": str(tag(29)), "betrag": "302.10"}
    anmelden(a)  # früherer Eigentümer
    antwort = client.get(route, params=params)
    assert antwort.status_code == 200 and antwort.headers["cache-control"] == "no-store"
    assert antwort.json() == [{"darlehen_id": ganz.id, "datum": str(tag(26)), "betrag": "63.40"},
                              einzeln_sichtbar, gemeinsam_sichtbar,
                              {"darlehen_id": ganz.id, "datum": str(tag(30)), "betrag": "91.25"}]
    assert client.get(route, params={"von": tag(29), "bis": tag(29)}).json() == [einzeln_sichtbar, gemeinsam_sichtbar]
    assert client.get(route, params={"von": heute, "bis": tag(1)}).status_code == 422
    assert freigabe(manuell, eins, zwei).status_code == 403
    assert client.get(f"/finanzierung/darlehen/{ganz.id}/ist-zahlungen").status_code == 403
    assert client.get("/bankumsaetze/eigene").json() == []
    anmelden(b)
    assert client.get(route, params=params).json() == [einzeln_sichtbar]

    client.cookies.clear()
    client.cookies.set(security.COOKIE_NAME, admin[0])
    client.headers["X-Vermetris-CSRF"] = admin[1]
    widerruf = f"/finanzierung/ist-zahlungen/{manuell}/eigentuemer-freigabe/widerrufen"
    assert client.post(widerruf).status_code == 204
    assert client.post(widerruf).status_code == 204
    assert client.post(f"/bankzuordnungen/{zuordnung}/stornieren", json={"grund": "TEST-Falschzuordnung"}).status_code == 200
    assert db.get(DarlehenszahlungFreigabe, bankzahlung_id) is None
    ganz.einheiten = [eins]
    db.commit()
    anmelden(a)
    # Betreffende Freigaben für zwei Einheiten berechtigen keine Zuordnung zur verbleibenden Einheit.
    assert client.get(route, params=params).json() == [einzeln_sichtbar]
