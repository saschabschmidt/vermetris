"""Bewertungsstichtag, Einheitsbezug und Datenminimierung für Eigentümer."""

from datetime import date, timedelta

from app import security
from app.models import Einheit, Immobilie
from app.models_auth import BenutzerEigentuemer, Rolle
from app.models_extensions import Bewertung, Eigentuemer, EigentumsAnteil
from app.services import benutzer


def test_bewertungen_nach_objekt_einheit_und_historie(client, db_session):
    db = db_session
    heute = date.today()

    def tag(tage):
        return heute - timedelta(days=tage)

    haus = Immobilie(name="TEST-Aktueller-Name", adresse="TEST-Adresse")
    fremd = Immobilie(name="TEST-Fremd", adresse="TEST-Andere-Adresse")
    a, b = Eigentuemer(name="TEST-Bewertung-A"), Eigentuemer(name="TEST-Bewertung-B")
    db.add_all([haus, fremd, a, b, Rolle(schluessel="eigentuemer")])
    db.flush()
    eins, zwei, drei = [Einheit(immobilie_id=h.id, typ="Wohnung", bezeichnung=f"TEST-Einheit-{i}")
                       for i, h in enumerate((haus, haus, fremd), 1)]
    db.add_all([eins, zwei, drei])
    db.flush()
    for person, einheit, von, bis in ((a, eins, tag(20), tag(16)), (a, eins, tag(12), tag(3)),
                                     (b, zwei, tag(8), None)):
        db.add(EigentumsAnteil(einheit_id=einheit.id, eigentuemer_id=person.id, zaehler=1, nenner=2,
                               gueltig_ab=von, gueltig_bis=bis))
    passwort = "TEST-Bewertung-Passwort-lang"
    for person in (a, b):
        konto = benutzer.anlegen(db, person.name, person.name, rolle="eigentuemer", passwort_hash=security.password_hash(passwort))
        db.add(BenutzerEigentuemer(benutzer_id=konto.id, eigentuemer_id=person.id, gueltig_ab=heute))

    def bewerten(tage, betrag, *, objekt=haus, einheit=None, methode="gutachten"):
        wert = Bewertung(immobilie_id=objekt.id, einheit_id=einheit.id if einheit else None,
                         datum=tag(tage), betrag=betrag, methode=methode,
                         quelle="TEST-Vertrauliche-Quelle", notizen="TEST-Vertrauliche-Notiz")
        db.add(wert)
        return wert

    historisch = bewerten(18, "219000.33")
    bewerten(14, 212000)  # Lücke
    gemeinsam = bewerten(6, 222000)
    eigene = bewerten(3, 104200, einheit=eins)  # einschließlich Ende des Eigentums
    andere = bewerten(5, 105200, einheit=zwei)
    bewerten(2, 107000, einheit=eins)
    legacy = bewerten(7, 221000, methode="TEST-Vertraulicher-Freitext")
    bewerten(5, 500000, objekt=fremd)
    bewerten(5, 501000, einheit=drei)  # widersprüchlicher Altbestand
    bewerten(-1, 225000)
    db.commit()

    route = "/bewertungen/eigene"
    zeitraum = {"von": tag(25), "bis": heute}
    admin = client.get("/bewertungen")
    assert admin.status_code == 200 and len(admin.json()) == 10
    assert next(w for w in admin.json() if w["id"] == legacy.id)["methode"] == "TEST-Vertraulicher-Freitext"
    assert next(w for w in admin.json() if w["id"] == historisch.id)["quelle"] == "TEST-Vertrauliche-Quelle"
    client.cookies.clear()
    assert client.get(route, params=zeitraum).status_code == 401

    def anmelden(person):
        client.cookies.clear()
        r = client.post("/auth/login", json={"benutzername": person.name, "passwort": passwort})
        assert r.status_code == 200
        client.headers["X-Vermetris-CSRF"] = r.json()["csrf_token"]

    anmelden(a)
    r = client.get(route, params=zeitraum)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert [w["id"] for w in r.json()] == [eigene.id, gemeinsam.id, legacy.id, historisch.id]
    assert r.json()[0] == {"id": eigene.id, "immobilie_id": haus.id, "einheit_id": eins.id, "datum": str(tag(3)),
                           "objekt": None, "einheit": None, "methode": "gutachten", "betrag": "104200.00"}
    assert r.json()[2]["methode"] is None and r.json()[3]["betrag"] == "219000.33"
    assert client.get(route, params=zeitraum | {"immobilie_id": fremd.id}).json() == []
    assert client.get(route, params=zeitraum | {"einheit_id": zwei.id}).json() == []
    assert client.get(route, params={"von": tag(6), "bis": tag(6)}).json() == [r.json()[1]]
    assert client.get(route, params={"von": heute, "bis": tag(-1)}).status_code == 422
    assert client.get(route, params={"von": heute, "bis": tag(1)}).status_code == 422
    assert client.get("/bewertungen").status_code == 403
    assert client.delete(f"/bewertungen/{eigene.id}").status_code == 403

    anmelden(b)
    r = client.get(route, params=zeitraum)
    assert [w["id"] for w in r.json()] == [andere.id, gemeinsam.id, legacy.id]
    assert r.json()[0]["objekt"] == haus.name and r.json()[0]["einheit"] == zwei.bezeichnung
    zuordnung = db.query(BenutzerEigentuemer).filter_by(eigentuemer_id=b.id).one()
    zuordnung.daten_ab = tag(5)
    db.commit()
    assert [w["id"] for w in client.get(route, params=zeitraum).json()] == [andere.id]
