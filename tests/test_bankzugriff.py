"""Nach Buchungstag belegte Kontoinhaber sehen den eigenen Bankbereich."""

from datetime import date, datetime
from decimal import Decimal

from app import security
from app.models import Einheit, Immobilie
from app.models_auth import BenutzerEigentuemer, Rolle
from app.models_extensions import BankImportLauf, Bankkonto, BankUmsatz, Eigentuemer, EigentumsAnteil
from app.services import benutzer


def test_belegter_kontoinhaber_sieht_rohdaten_und_zuordnungen(auth_unangemeldet, db_session):
    c, db = auth_unangemeldet, db_session
    passwort = "TEST-Passwort-lang-genug-Bankzugriff"

    def anmelden(login, passwort=passwort):
        r = c.post("/auth/login", json={"benutzername": login, "passwort": passwort})
        assert r.status_code == 200
        return {"X-Vermetris-CSRF": r.json()["csrf_token"]}

    a, b = Eigentuemer(name="TEST-Person A"), Eigentuemer(name="TEST-Person B")
    haus = Immobilie(name="TEST-Haus", adresse="TEST-Adresse")
    db.add_all([a, b, haus, Rolle(schluessel="eigentuemer")])
    db.flush()
    einheit = Einheit(immobilie_id=haus.id, typ="Wohnung")
    andere_einheit = Einheit(immobilie_id=haus.id, typ="Wohnung")
    bank = Bankkonto(name="TEST-Kontobezeichnung", art="gemischt", inhaber=[a, b])
    db.add_all([einheit, andere_einheit, bank])
    db.flush()
    for zugehoerige_einheit, eigentuemer in ((einheit, a), (andere_einheit, b)):
        db.add(EigentumsAnteil(einheit_id=zugehoerige_einheit.id, eigentuemer_id=eigentuemer.id,
                              gueltig_ab=date(2025, 1, 1), zaehler=1, nenner=1))
    for login, person in (("TEST-A", a), ("TEST-B", b)):
        konto = benutzer.anlegen(db, login, login, rolle="eigentuemer", passwort_hash=security.password_hash(passwort))
        db.add(BenutzerEigentuemer(benutzer_id=konto.id, eigentuemer_id=person.id, gueltig_ab=date.today()))
    importlauf = BankImportLauf(
        bankkonto_id=bank.id, zeitpunkt=datetime(2025, 3, 1), sha256="0" * 64, groesse=1,
        profil_json="{}", zeilen=3, importiert=3, dubletten=0, fehler=0, status="importiert",
    )
    db.add(importlauf)
    db.flush()
    alt = BankUmsatz(bankkonto_id=bank.id, importlauf_id=importlauf.id, quellzeile=1, buchungstag=date(2025, 1, 1),
                     betrag=Decimal("201"), verwendungszweck="TEST-Außerhalb", fingerprint="1" * 64)
    sammel = BankUmsatz(bankkonto_id=bank.id, importlauf_id=importlauf.id, quellzeile=2, buchungstag=date(2025, 2, 1),
                        betrag=Decimal("170"), verwendungszweck="TEST-Sammelzahlung", fingerprint="2" * 64)
    spaet = BankUmsatz(bankkonto_id=bank.id, importlauf_id=importlauf.id, quellzeile=3, buchungstag=date(2025, 3, 1),
                      betrag=Decimal("202"), verwendungszweck="TEST-Später-geschützt", fingerprint="3" * 64)
    db.add_all([alt, sammel, spaet])
    db.commit()
    scope = "/bankumsaetze/eigene"
    csv = "/bankumsaetze/export.csv"
    freigaben = f"/bankkonten/{bank.id}/inhaberschaften"

    csrf = anmelden("TEST-Admin", "TEST-Passwort-lang-genug-Admin")
    anteile = []
    for wohnung, betrag in ((einheit, 70), (andere_einheit, 50)):
        mieter = c.post("/miete/mieter", headers=csrf, json={"vorname": "TEST", "nachname": "TEST-Mieter"})
        assert mieter.status_code == 201, mieter.text
        vertrag = c.post("/miete/vertraege", headers=csrf, json={
            "einheit_id": wohnung.id, "mieter_id": mieter.json()["id"], "startdatum": "2025-02-01",
            "enddatum": "2025-02-28", "erste_kondition": {"kaltmiete": 100},
        })
        assert vertrag.status_code == 201, vertrag.text
        anteile.append({"ziel": "mietzahlung", "betrag": betrag, "mietvertrag_id": vertrag.json()["id"],
                        "mietmonat": "2025-02-01", "notiz": "TEST-Interne Vorgangsnotiz"})
    buchung = c.post(f"/bankumsaetze/{sammel.id}/zuordnungen", headers=csrf, json={"anteile": anteile})
    assert buchung.status_code == 201, buchung.text
    assert Decimal(str(buchung.json()["betrag"])) == Decimal(170)
    assert buchung.json()["status"] == "teilweise"
    assert [Decimal(str(z["betrag"])) for z in buchung.json()["zuordnungen"]] == [Decimal(70), Decimal(50)]
    assert {row["id"] for row in c.get("/bankumsaetze").json()} == {alt.id, sammel.id, spaet.id}
    assert "TEST-Außerhalb" in c.get(csv, params={"bankkonto_id": bank.id}).text
    freigabe = c.post(freigaben, headers=csrf, json={
        "eigentuemer_id": b.id, "von": "2025-02-01", "bis": "2025-02-28", "grundlage": "TEST-Kontovertrag",
    })
    assert freigabe.status_code == 201, freigabe.text

    anmelden("TEST-A")
    assert c.get("/bankkonten/eigene").json() == []
    assert c.get(scope).json() == []
    assert c.get(f"{scope}/{sammel.id}").status_code == 404
    assert c.get(csv, params={"bankkonto_id": bank.id}).status_code == 404
    mietkonto = c.get(f"/miete/eigene-mietkonten/{anteile[0]['mietvertrag_id']}")
    assert mietkonto.status_code == 200, mietkonto.text
    assert [z["betrag"] for z in mietkonto.json()["zahlungen"]] == ["70.00"]
    assert "TEST-Sammelzahlung" not in mietkonto.text
    assert c.get(f"/miete/eigene-mietkonten/{anteile[1]['mietvertrag_id']}").status_code == 404

    anmelden("TEST-B")
    assert c.get("/bankkonten/eigene").json() == [{
        "id": bank.id, "name": None, "umsaetze": 1, "offen": 0, "letzter_buchungstag": "2025-02-01",
    }]
    assert [u["id"] for u in c.get(scope, params={"limit": 1}).json()] == [sammel.id]
    assert c.get(scope, params={"skip": 1, "limit": 1}).json() == []
    assert c.get(scope, params={"skip": -1}).status_code == 422
    detail = c.get(f"{scope}/{sammel.id}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["betrag"] == "170.00"
    assert detail.json()["status"] == "teilweise"
    assert detail.json()["zuordnungen"] == [
        {"ziel": "mietzahlung", "betrag": betrag, "status": "bestaetigt"} for betrag in ("70.00", "50.00")
    ]
    assert "TEST-Interne Vorgangsnotiz" not in detail.text and "importlauf_id" not in detail.text
    assert c.get(f"{scope}/{alt.id}").status_code == 404
    assert c.get(f"{scope}/{spaet.id}").status_code == 404
    export = c.get(csv, params={"bankkonto_id": bank.id})
    assert export.status_code == 200
    assert "TEST-Sammelzahlung" in export.text and "TEST-Außerhalb" not in export.text
    assert "TEST-Später-geschützt" not in export.text
    assert "TEST-Kontobezeichnung" not in export.headers["Content-Disposition"]

    csrf = anmelden("TEST-Admin", "TEST-Passwort-lang-genug-Admin")
    assert c.post(f"{freigaben}/{freigabe.json()['id']}/widerrufen", headers=csrf).status_code == 204
    anmelden("TEST-B")
    assert c.get(f"{scope}/{sammel.id}").status_code == 404
    assert c.get(csv, params={"bankkonto_id": bank.id}).status_code == 404
