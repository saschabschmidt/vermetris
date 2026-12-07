"""Rücklagenbewegungen nur im belegten Objektzeitraum und ohne Salden."""

from datetime import date, timedelta

from app import security
from app.models import Einheit, Immobilie, RuecklageBewegung
from app.models_auth import BenutzerEigentuemer, Rolle
from app.models_extensions import Eigentuemer, EigentumsAnteil
from app.services import benutzer


def test_ruecklagenbewegungen_behalten_objekt_und_rechnungsbezug(client, db_session):
    db = db_session
    heute = date.today()

    def tag(tage):
        return heute - timedelta(days=tage)

    haus = Immobilie(name="TEST-Ursprungshaus", adresse="TEST-Adresse")
    anderes_haus = Immobilie(name="TEST-Neues-Haus", adresse="TEST-Andere-Adresse")
    a, b = Eigentuemer(name="TEST-Rücklage-A"), Eigentuemer(name="TEST-Rücklage-B")
    db.add_all([haus, anderes_haus, a, b, Rolle(schluessel="eigentuemer")])
    db.flush()
    eins, zwei, drei = [Einheit(immobilie_id=h.id, typ="Wohnung") for h in (haus, haus, anderes_haus)]
    db.add_all([eins, zwei, drei])
    db.flush()
    for person, einheit, von, bis in ((a, eins, tag(12), tag(10)), (a, eins, tag(8), tag(4)),
                                     (b, zwei, tag(7), None), (b, drei, tag(3), None)):
        db.add(EigentumsAnteil(einheit_id=einheit.id, eigentuemer_id=person.id, zaehler=1, nenner=2,
                               gueltig_ab=von, gueltig_bis=bis))
    passwort = "TEST-Rücklagen-Passwort"
    for person in (a, b):
        konto = benutzer.anlegen(db, person.name, person.name, rolle="eigentuemer", passwort_hash=security.password_hash(passwort))
        db.add(BenutzerEigentuemer(benutzer_id=konto.id, eigentuemer_id=person.id, gueltig_ab=heute))
    db.commit()

    r_daten = {"immobilie_id": haus.id, "name": "TEST-Interner-Rücklagenname", "beginn": str(tag(15)),
               "anfangsbestand": 7500, "zufuehrung_wert": 80, "konto_bezeichnung": "TEST-Internes-Konto"}
    r = client.post("/ruecklagen", json=r_daten)
    assert r.status_code == 201, r.text
    ruecklage_id = r.json()["id"]
    rp = f"/ruecklagen/{ruecklage_id}"

    def bewegung(tage, typ, betrag, **felder):
        ans = client.post(f"{rp}/bewegungen", json={"datum": str(tag(tage)), "typ": typ, "betrag": betrag,
                                                   "notiz": "TEST-Interne-Notiz", **felder})
        assert ans.status_code == 201, ans.text
        return ans.json()["id"]

    frueh = bewegung(10, "einlage", 101.25)
    bewegung(9, "einlage", 909)
    gemeinsam = bewegung(4, "korrektur", -44.17)
    bewegung(-1, "einlage", 718)
    ausgabe = client.post("/ausgaben", json={"immobilie_id": haus.id, "einheit_id": eins.id, "datum": str(tag(5)),
                                             "positionen": [{"kategorie": "instandhaltung", "betrag": 681}]})
    assert ausgabe.status_code == 201, ausgabe.text
    ausgabe_id = ausgabe.json()["id"]
    verknuepft = bewegung(5, "entnahme", 681, ausgabe_id=ausgabe_id)
    db.add(RuecklageBewegung(ruecklage_id=ruecklage_id, datum=tag(5), typ="einlage", betrag=919))
    db.commit()

    route = "/ruecklagen/eigene-bewegungen"
    zeitraum = {"von": tag(15), "bis": heute}
    admin_antwort = client.get("/ruecklagen").json()[0]
    assert len(admin_antwort["bewegungen"]) == 6
    assert admin_antwort["anfangsbestand"] == 7500 and admin_antwort["konto_bezeichnung"] == "TEST-Internes-Konto"
    admin = (client.cookies.get(security.COOKIE_NAME), client.headers["X-Vermetris-CSRF"])
    client.cookies.clear()
    assert client.get(route, params=zeitraum).status_code == 401

    def anmelden(person):
        client.cookies.clear()
        ans = client.post("/auth/login", json={"benutzername": person.name, "passwort": passwort})
        assert ans.status_code == 200
        client.headers["X-Vermetris-CSRF"] = ans.json()["csrf_token"]

    anmelden(a)
    r = client.get(route, params=zeitraum)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert [z["id"] for z in r.json()] == [gemeinsam, frueh]
    assert r.json()[0] == {"id": gemeinsam, "ruecklage_id": ruecklage_id, "immobilie_id": haus.id, "objekt": None,
                           "einheit_id": None, "einheit": None,
                           "datum": str(tag(4)), "typ": "korrektur", "betrag": "-44.17"}
    assert r.json()[1]["betrag"] == "101.25"
    assert client.get(route, params={"von": tag(4), "bis": tag(4)}).json() == [r.json()[0]]
    assert client.get(route, params={"von": heute, "bis": tag(-1)}).status_code == 422
    assert client.get(route, params={"von": heute, "bis": tag(1)}).status_code == 422
    assert client.get("/ruecklagen").status_code == 403
    assert client.get("/bewirtschaftung/uebersicht").status_code == 403

    client.cookies.clear()
    client.cookies.set(security.COOKIE_NAME, admin[0])
    client.headers["X-Vermetris-CSRF"] = admin[1]
    assert client.delete(f"/ausgaben/{ausgabe_id}").status_code == 204
    alt = db.get(RuecklageBewegung, verknuepft)
    assert alt.ausgabe_id is None and alt.ursprungsausgabe_id == ausgabe_id
    assert client.put(rp, json=r_daten | {"immobilie_id": anderes_haus.id}).status_code == 200
    neu = bewegung(1, "entnahme", 35.6)
    anmelden(b)
    r = client.get(route, params=zeitraum)
    assert [(z["id"], z["immobilie_id"], z["objekt"]) for z in r.json()] == [
        (neu, anderes_haus.id, anderes_haus.name), (gemeinsam, haus.id, haus.name),
    ]
    assert [z["id"] for z in client.get(route, params=zeitraum | {"immobilie_id": anderes_haus.id}).json()] == [neu]
    anmelden(a)
    assert [z["id"] for z in client.get(route, params=zeitraum).json()] == [gemeinsam, frueh]
    assert client.get(route, params=zeitraum | {"immobilie_id": anderes_haus.id}).json() == []


def test_einheitstoepfe_historie_nur_im_eigentumsfenster_der_einheit(client, db_session):
    """Einheitstöpfe: Bewegungen nur im belegten Eigentumsfenster der Einheit am Bewegungsdatum."""
    db = db_session
    heute = date.today()

    def tag(tage):
        return heute - timedelta(days=tage)

    haus = Immobilie(name="TEST-Einheit-Haus", adresse="TEST-Adresse")
    a, b, frueherer = (Eigentuemer(name="TEST-Einheit-A"), Eigentuemer(name="TEST-Einheit-B"), Eigentuemer(name="TEST-Einheit-alt"))
    db.add_all([haus, a, b, frueherer, Rolle(schluessel="eigentuemer")])
    db.flush()
    we1, we2 = Einheit(immobilie_id=haus.id, typ="Wohnung", bezeichnung="WE 1"), Einheit(immobilie_id=haus.id, typ="Wohnung", bezeichnung="WE 2")
    db.add_all([we1, we2])
    db.flush()
    # A ist Eigentümer von WE 1 (aktuell), B von WE 2 (aktuell), frueherer war Eigentümer von WE 1 bis vor 30 Tagen
    db.add_all([
        EigentumsAnteil(einheit_id=we1.id, eigentuemer_id=a.id, zaehler=1, nenner=2, gueltig_ab=tag(20)),
        EigentumsAnteil(einheit_id=we2.id, eigentuemer_id=b.id, zaehler=1, nenner=2, gueltig_ab=tag(100)),
        EigentumsAnteil(einheit_id=we1.id, eigentuemer_id=frueherer.id, zaehler=1, nenner=2, gueltig_ab=tag(200), gueltig_bis=tag(30)),
    ])
    passwort = "TEST-Einheit-Passwort"
    for person in (a, b, frueherer):
        konto = benutzer.anlegen(db, person.name, person.name, rolle="eigentuemer", passwort_hash=security.password_hash(passwort))
        db.add(BenutzerEigentuemer(benutzer_id=konto.id, eigentuemer_id=person.id, gueltig_ab=heute))
    db.commit()

    # Topf der WE 1 und objektweiter Topf, je eine Bewegung im Fenster von A bzw. au00dferhalb
    r_e = client.post("/ruecklagen", json={"immobilie_id": haus.id, "einheit_id": we1.id, "name": "TEST-WE1-Topf", "beginn": str(tag(50))}).json()["id"]
    r_o = client.post("/ruecklagen", json={"immobilie_id": haus.id, "name": "TEST-Objekttopf", "beginn": str(tag(50))}).json()["id"]
    b_e_in = client.post(f"/ruecklagen/{r_e}/bewegungen", json={"datum": str(tag(10)), "typ": "einlage", "betrag": 100}).json()["id"]
    b_e_ausserhalb = client.post(f"/ruecklagen/{r_e}/bewegungen", json={"datum": str(tag(40)), "typ": "einlage", "betrag": 200}).json()["id"]
    b_o = client.post(f"/ruecklagen/{r_o}/bewegungen", json={"datum": str(tag(10)), "typ": "einlage", "betrag": 300}).json()["id"]

    route = "/ruecklagen/eigene-bewegungen"
    zeitraum = {"von": tag(100), "bis": heute}

    def anmelden(person):
        client.cookies.clear()
        ans = client.post("/auth/login", json={"benutzername": person.name, "passwort": passwort})
        assert ans.status_code == 200
        client.headers["X-Vermetris-CSRF"] = ans.json()["csrf_token"]

    client.cookies.clear()
    assert client.get(route, params=zeitraum).status_code == 401  # unberechtigter Direktaufruf

    anmelden(b)  # Eigentümer der WE 2 sieht keine Bewegungen aus dem Topf der WE 1, aber objektweite Altbewegungen seines Objekts
    assert [z["id"] for z in client.get(route, params=zeitraum).json()] == [b_o]
    assert client.get(route, params=zeitraum | {"einheit_id": we1.id}).json() == []

    anmelden(a)  # Eigentümer der WE 1 sieht nur die Bewegung in seinem Eigentumsfenster
    r = client.get(route, params=zeitraum).json()
    assert [z["id"] for z in r] == [b_o, b_e_in]
    assert r[1]["einheit_id"] == we1.id and r[1]["einheit"] == "WE 1" and r[1]["immobilie_id"] == haus.id
    assert r[0]["einheit_id"] is None and r[0]["einheit"] is None
    assert [z["id"] for z in client.get(route, params=zeitraum | {"einheit_id": we1.id}).json()] == [b_e_in]

    anmelden(frueherer)  # früherer Eigentümer: nur Bewegungen aus seinem Fenster (tag(40) liegt vor seinem Ende tag(30))
    assert [z["id"] for z in client.get(route, params=zeitraum).json()] == [b_e_ausserhalb]
    assert client.get(route, params=zeitraum | {"einheit_id": we2.id}).json() == []


def test_einheit_mit_ruecklagenhistorie_nicht_loeschbar(client, db_session):
    """P1: Löschen einer Einheit mit historischem Bewegungsbezug ist gesperrt (RESTRICT + 409),
    die Sichtbarkeit darf sich dadurch nicht erweitern."""
    db = db_session
    heute = date.today()

    def tag(tage):
        return heute - timedelta(days=tage)

    haus = Immobilie(name="TEST-Loesch-Haus", adresse="TEST-Adresse")
    a, b = Eigentuemer(name="TEST-Loesch-A"), Eigentuemer(name="TEST-Loesch-B")
    db.add_all([haus, a, b, Rolle(schluessel="eigentuemer")])
    db.flush()
    we1, we2 = Einheit(immobilie_id=haus.id, typ="Wohnung", bezeichnung="WE 1"), Einheit(immobilie_id=haus.id, typ="Wohnung", bezeichnung="WE 2")
    db.add_all([we1, we2])
    db.flush()
    db.add_all([
        EigentumsAnteil(einheit_id=we1.id, eigentuemer_id=a.id, zaehler=1, nenner=2, gueltig_ab=tag(100)),
        EigentumsAnteil(einheit_id=we2.id, eigentuemer_id=b.id, zaehler=1, nenner=2, gueltig_ab=tag(100)),
    ])
    passwort = "TEST-Loesch-Passwort"
    for person in (a, b):
        konto = benutzer.anlegen(db, person.name, person.name, rolle="eigentuemer", passwort_hash=security.password_hash(passwort))
        db.add(BenutzerEigentuemer(benutzer_id=konto.id, eigentuemer_id=person.id, gueltig_ab=heute))
    db.commit()

    admin = (client.cookies.get(security.COOKIE_NAME), client.headers["X-Vermetris-CSRF"])
    r_e = client.post("/ruecklagen", json={"immobilie_id": haus.id, "einheit_id": we1.id, "name": "TEST-WE1", "beginn": str(tag(50))}).json()["id"]
    bewegung_id = client.post(f"/ruecklagen/{r_e}/bewegungen", json={"datum": str(tag(10)), "typ": "einlage", "betrag": 100}).json()["id"]
    we3 = client.post("/einheiten/", json={"immobilie_id": haus.id, "typ": "Wohnung", "bezeichnung": "WE 3"}).json()["id"]

    # Löschen der Einheit mit Topf oder Bewegungshistorie → 409, nichts wird NULL gesetzt
    assert client.delete(f"/einheiten/{we1.id}").status_code == 409
    assert db.get(RuecklageBewegung, bewegung_id).ursprungseinheit_id == we1.id

    def anmelden(person):
        client.cookies.clear()
        ans = client.post("/auth/login", json={"benutzername": person.name, "passwort": passwort})
        assert ans.status_code == 200
        client.headers["X-Vermetris-CSRF"] = ans.json()["csrf_token"]

    route = "/ruecklagen/eigene-bewegungen"
    zeitraum = {"von": tag(100), "bis": heute}
    anmelden(b)  # Eigentümer der WE 2 sieht weiterhin nichts aus dem WE-1-Topf
    assert client.get(route, params=zeitraum).json() == []
    anmelden(a)
    assert [z["id"] for z in client.get(route, params=zeitraum).json()] == [bewegung_id]

    # Einheit ohne Rücklagen-Bezüge bleibt löschbar (wieder als Admin)
    client.cookies.clear()
    client.cookies.set(security.COOKIE_NAME, admin[0])
    client.headers["X-Vermetris-CSRF"] = admin[1]
    assert client.delete(f"/einheiten/{we3}").status_code == 204
