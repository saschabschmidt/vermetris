"""Nur aktuelle, vollständig zugeordnete Darlehensbasisdaten für Eigentümer."""

from datetime import date, timedelta

from app import security
from app.models import Darlehen, Einheit, Erwerb, Immobilie
from app.models_auth import BenutzerEigentuemer, Rolle
from app.models_extensions import Eigentuemer, EigentumsAnteil
from app.services import benutzer


def test_darlehenszugriff_filtert_alle_finanzierten_einheiten_und_den_stichtag(client, db_session):
    db = db_session
    heute = date.today()
    gestern, morgen = heute - timedelta(days=1), heute + timedelta(days=1)
    haus = Immobilie(name="TEST-Haus", adresse="TEST-Adresse")
    anderes_haus = Immobilie(name="TEST-Anderes-Haus", adresse="TEST-Andere-Adresse")
    erwerb = Erwerb(datum=gestern, kaufpreis=72000)
    paket = Erwerb(datum=gestern, kaufpreis=98000)
    personen = [Eigentuemer(name=f"TEST-Person-{kennung}") for kennung in "ABC"]
    db.add_all([haus, anderes_haus, erwerb, paket, *personen, Rolle(schluessel="eigentuemer")])
    db.flush()
    eins = Einheit(immobilie_id=haus.id, typ="Wohnung", erwerb_id=erwerb.id)
    zwei = Einheit(immobilie_id=haus.id, typ="Stellplatz", erwerb_id=paket.id)
    drei = Einheit(immobilie_id=anderes_haus.id, typ="Wohnung", erwerb_id=paket.id)
    db.add_all([eins, zwei, drei])
    db.flush()

    passwort = "TEST-Finanzierung-Passwort"
    zuordnungen = {}
    for kennung, person, einheiten in zip("ABC", personen, ([eins], [zwei, drei], [eins, zwei])):
        konto = benutzer.anlegen(db, f"TEST-Finanzierung-{kennung}", person.name, rolle="eigentuemer",
                                 passwort_hash=security.password_hash(passwort))
        zuordnung = BenutzerEigentuemer(benutzer_id=konto.id, eigentuemer_id=person.id, gueltig_ab=gestern, daten_bis=heute)
        zuordnungen[kennung] = zuordnung
        db.add(zuordnung)
        for einheit in einheiten:
            db.add(EigentumsAnteil(eigentuemer_id=person.id, einheit_id=einheit.id, zaehler=1, nenner=2, gueltig_ab=gestern))

    def darlehen(einheiten, *, objekt=haus, **felder):
        daten = {"laufzeit_beginn": gestern, "rate": "123.45", "zinssatz": 3.25, "end_zinsbindung": morgen}
        daten.update(felder)
        obj = Darlehen(immobilie_id=objekt.id, einheiten=einheiten, kreditgeber="TEST-Kreditgeber-geheim",
                       ursprungsbetrag=120000, restschuld=100000, **daten)
        db.add(obj)
        return obj

    a = darlehen([eins], erwerb_id=erwerb.id, laufzeitende=heute)
    b = darlehen([zwei], rate=None, zinssatz=None)
    gemeinsam = darlehen([eins, zwei])
    fremd = darlehen([drei], objekt=anderes_haus)
    gesperrt = [
        darlehen([]), darlehen([eins, drei]), darlehen([eins], erwerb_id=paket.id),
        darlehen([zwei], erwerb_id=paket.id), darlehen([eins], laufzeit_beginn=None),
        darlehen([eins], laufzeit_beginn=morgen), darlehen([eins], laufzeitende=gestern),
        darlehen([eins], abgeloest_am=heute),
    ]
    db.commit()

    pfad = "/finanzierung/eigene-darlehen"
    detail = f"{pfad}/{a.id}"
    admin = client.get(f"/finanzierung/darlehen/{gesperrt[0].id}")
    assert admin.status_code == 200 and admin.json()["kreditgeber"] == "TEST-Kreditgeber-geheim"
    client.cookies.clear()
    assert client.get(pfad).status_code == client.get(detail).status_code == 401

    def anmelden(kennung):
        client.cookies.clear()
        r = client.post("/auth/login", json={"benutzername": f"TEST-Finanzierung-{kennung}", "passwort": passwort})
        assert r.status_code == 200
        client.headers["X-Vermetris-CSRF"] = r.json()["csrf_token"]

    anmelden("A")
    antwort = client.get(pfad)
    assert antwort.status_code == 200 and antwort.headers["cache-control"] == "no-store"
    assert antwort.json() == [{
        "id": a.id, "immobilie_id": haus.id, "objekt": haus.name, "zinssatz_basis": 3.25, "rate_basis": "123.45",
        "end_zinsbindung": morgen.isoformat(), "laufzeitende": heute.isoformat(),
    }]
    assert client.get(detail).json() == antwort.json()[0]
    assert client.get(pfad, params={"immobilie_id": anderes_haus.id}).json() == []
    unbekannt = client.get(f"{pfad}/99999")
    for loan in [b, gemeinsam, fremd, *gesperrt]:
        r = client.get(f"{pfad}/{loan.id}")
        assert r.status_code == unbekannt.status_code == 404 and r.json() == unbekannt.json()
    assert client.get("/finanzierung/darlehen").status_code == 403
    assert client.get(f"/finanzierung/darlehen/{a.id}/bankplan").status_code == 403
    assert client.patch(f"/finanzierung/darlehen/{a.id}", json={"rate": 100}).status_code == 403

    anmelden("B")
    assert [d["id"] for d in client.get(pfad).json()] == [b.id, fremd.id]
    assert client.get(f"{pfad}/{b.id}").json()["rate_basis"] is None

    anmelden("C")
    assert [d["id"] for d in client.get(pfad).json()] == [a.id, b.id, gemeinsam.id]
    zuordnungen["C"].daten_bis = gestern
    db.commit()
    assert client.get(pfad).json() == []
    assert client.get(detail).status_code == 404
