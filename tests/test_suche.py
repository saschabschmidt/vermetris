"""Bestandssuche unter denselben aktuellen Leserechten wie die Zielrouten."""

from datetime import date, timedelta

from app import security
from app.models import Darlehen, Einheit, Erwerb, Immobilie, Mieter, Mietvertrag, MietvertragPartei
from app.models_auth import BenutzerEigentuemer, Rolle
from app.models_extensions import Bankkonto, Eigentuemer, EigentumsAnteil
from app.services import benutzer

PASSWORT = "TEST-Passwort-lang-genug-Suche"


def test_suche_filtert_bestand_und_dokumente_vor_sortierung_und_pagination(client, db_session):
    heute = date.today()
    haus_a = Immobilie(name="TEST-Bestand Süd", adresse="TEST-Überweg 2")
    haus_b = Immobilie(name="TEST-Bestand Außen", adresse="TEST-Fremd-Adresse")
    a = Eigentuemer(name="TEST-Person A")
    b = Eigentuemer(name="TEST-Person B")
    db_session.add_all([haus_a, haus_b, a, b, Rolle(schluessel="eigentuemer")])
    db_session.flush()
    wohnung = Einheit(immobilie_id=haus_a.id, typ="Wohnung", bezeichnung="Erdgeschoss 10%_Test")
    nachbar = Einheit(immobilie_id=haus_a.id, typ="Wohnung", bezeichnung="TEST-Nachbar", grundsteuer_aktenzeichen="TEST-Intern")
    fremd = Einheit(immobilie_id=haus_b.id, typ="Wohnung", bezeichnung="TEST-Fremd-Einheit")
    mieter = Mieter(vorname="TEST-Mieter-Geheim", nachname="TEST-Mietname")
    bank = Bankkonto(name="TEST-Bank-Geheim")
    db_session.add_all([wohnung, nachbar, fremd, mieter, bank])
    db_session.flush()
    vertrag = Mietvertrag(einheit_id=nachbar.id, mieter_id=mieter.id, startdatum=heute - timedelta(days=40))
    zweiter = Mieter(vorname="TEST-Zweit", nachname="TEST-Mietname")
    frueher = Mietvertrag(
        einheit_id=wohnung.id, mieter_id=mieter.id, startdatum=heute - timedelta(days=400), enddatum=heute - timedelta(days=100),
    )
    erwerb = Erwerb(bezeichnung="TEST-Kaufpaket", datum=date(2024, 3, 9), kaufpreis=1000)
    darlehen = Darlehen(immobilie_id=haus_a.id, kreditgeber="TEST-Kreditgeber Überland", ursprungsbetrag=1000)
    db_session.add_all([vertrag, frueher, zweiter, erwerb, darlehen])
    db_session.flush()
    db_session.add(MietvertragPartei(mietvertrag_id=vertrag.id, mieter_id=zweiter.id, reihenfolge=2))
    for einheit, person in ((wohnung, a), (nachbar, b), (fremd, b)):
        db_session.add(EigentumsAnteil(
            einheit_id=einheit.id, eigentuemer_id=person.id, zaehler=1, nenner=1,
            gueltig_ab=heute - timedelta(days=14),
        ))
    zuordnungen = []
    for letter, person in (("A", a), ("B", b)):
        konto = benutzer.anlegen(db_session, f"TEST-Suche-{letter}", f"TEST-Suche-{letter}",
                                 rolle="eigentuemer", passwort_hash=security.password_hash(PASSWORT))
        zuordnung = BenutzerEigentuemer(benutzer_id=konto.id, eigentuemer_id=person.id, gueltig_ab=heute)
        db_session.add(zuordnung)
        zuordnungen.append(zuordnung)
    db_session.commit()

    def dokument(einheit, dateiname, datum, *, freigeben=True):
        hochgeladen = client.post("/dokumente", data={
            "objekt_typ": "einheit", "objekt_id": einheit.id, "kategorie": "protokoll",
            "dokument_datum": datum.isoformat(), "beschreibung": "TEST-geheime Beschreibung",
        }, files={"datei": (dateiname, b"%PDF-1.4\n" + dateiname.encode() + b"\n%%EOF\n", "application/pdf")})
        assert hochgeladen.status_code == 201, hochgeladen.text
        id_ = hochgeladen.json()["id"]
        if freigeben:
            freigabe = client.post(f"/dokumente/{id_}/freigabe", json={
                "von": datum.isoformat(), "bis": datum.isoformat(), "grundlage": "TEST-Belegprüfung",
            })
            assert freigabe.status_code == 201, freigabe.text
        return id_

    eigene_datei = dokument(wohnung, "TEST-Protokoll Eigene Einheit.pdf", heute - timedelta(days=7))
    nachbar_datei = dokument(nachbar, "TEST-Protokoll Nachbar.pdf", heute)
    alt_datei = dokument(wohnung, "TEST-Protokoll Vorbesitz.pdf", heute - timedelta(days=30))
    geheim = dokument(wohnung, "TEST-Protokoll Ohne Freigabe.pdf", heute, freigeben=False)

    def suche(text, **params):
        r = client.post("/suche", json={"text": text, **params})
        assert r.status_code == 200, r.text
        assert r.headers["cache-control"] == "no-store"
        return r.json()

    admin = (client.cookies.get(security.COOKIE_NAME), client.headers["X-Vermetris-CSRF"])
    assert client.get("/auth/status").json()["ist_admin"] is True
    assert {x["id"] for x in suche("TEST-Protokoll")} == {eigene_datei, nachbar_datei, alt_datei, geheim}
    # Verträge, Erwerbe und Darlehen findet nur die Verwaltung; ein Vertrag mit zwei Mietern erscheint einmal.
    laufend = {
        "art": "vertrag", "id": vertrag.id, "titel": "TEST-Mieter-Geheim TEST-Mietname, TEST-Zweit TEST-Mietname",
        "hinweis": "Mietvertrag · TEST-Nachbar · TEST-Bestand Süd",
    }
    assert suche("zweit mietname") == [laufend]
    assert {(t["art"], t["id"]) for t in suche("TEST-Mietname")} == {("vertrag", vertrag.id), ("vertrag", frueher.id)}
    assert [t["hinweis"].split(" · ")[0] for t in suche("TEST-Mietname") if t["id"] == frueher.id] == ["Früherer Mietvertrag"]
    assert suche("kaufpaket 09.03.2024") == [{
        "art": "erwerb", "id": erwerb.id, "titel": "TEST-Kaufpaket", "hinweis": "Erwerb · 09.03.2024",
    }]
    assert suche("überland") == [{
        "art": "darlehen", "id": darlehen.id, "titel": "TEST-Kreditgeber Überland", "hinweis": "Darlehen · TEST-Bestand Süd",
    }]

    def anmelden(letter):
        client.cookies.clear()
        login = client.post("/auth/login", json={"benutzername": f"TEST-Suche-{letter}", "passwort": PASSWORT})
        assert login.status_code == 200, login.text
        assert login.json()["ist_admin"] is False
        client.headers["X-Vermetris-CSRF"] = login.json()["csrf_token"]
        assert client.get("/auth/status").json()["ist_admin"] is False

    anmelden("A")
    a_sitzung = (client.cookies.get(security.COOKIE_NAME), client.headers["X-Vermetris-CSRF"])
    assert suche("TEST-Bestand", limit=1) == [{
        "art": "objekt", "id": haus_a.id, "titel": haus_a.name, "hinweis": haus_a.adresse,
    }]
    assert {x["id"] for x in suche("TEST-Bestand", offset=1)} == {wohnung.id, nachbar.id}
    assert suche("test-überweg süd")[0]["id"] == haus_a.id
    assert suche("10%_")[0]["id"] == wohnung.id
    assert suche("%%") == []
    assert suche("TEST-Fremd") == []
    for term in ("TEST-Mieter-Geheim", "TEST-Bank-Geheim", "TEST-Intern", "TEST-geheime Beschreibung",
                 "TEST-Mietname", "TEST-Kaufpaket", "TEST-Kreditgeber"):
        assert suche(term) == []
    assert suche("TEST-Protokoll") == [{
        "art": "dokument", "id": eigene_datei, "titel": "TEST-Protokoll Eigene Einheit.pdf",
        "hinweis": "protokoll",
    }]
    assert client.get(f"/dokumente/{eigene_datei}/datei").status_code == 200
    assert client.get(f"/dokumente/{nachbar_datei}/datei").status_code == 404
    assert client.get(f"/immobilien/{haus_b.id}").status_code == 404
    assert client.patch(f"/einheiten/{fremd.id}", json={"bezeichnung": "TEST-Änderung"}).status_code == 403
    assert client.post("/suche", json={"text": "TEST-Bestand", "limit": 51}).status_code == 422
    assert client.post("/suche", json={"text": "TEST-Bestand", "offset": 2**63}).status_code == 422

    anmelden("B")
    assert {t["id"] for t in suche("TEST-Bestand") if t["art"] == "objekt"} == {haus_a.id, haus_b.id}
    assert [t["id"] for t in suche("TEST-Protokoll")] == [nachbar_datei]

    def sitzung_setzen(sitzung):
        client.cookies.clear()
        client.cookies.set(security.COOKIE_NAME, sitzung[0])
        client.headers["X-Vermetris-CSRF"] = sitzung[1]

    sitzung_setzen(admin)
    assert client.post(f"/dokumente/{eigene_datei}/freigabe/widerrufen").status_code == 204
    sitzung_setzen(a_sitzung)
    assert suche("TEST-Protokoll") == []
    assert client.get(f"/dokumente/{eigene_datei}/datei").status_code == 404

    sitzung_setzen(admin)
    zuordnung = zuordnungen[0]
    assert client.post(f"/benutzer/{zuordnung.benutzer_id}/eigentuemer/{zuordnung.id}/widerrufen").status_code == 204
    sitzung_setzen(a_sitzung)
    assert client.post("/suche", json={"text": "TEST-Bestand"}).status_code == 401
    anmelden("A")
    assert suche("TEST-Bestand") == []
