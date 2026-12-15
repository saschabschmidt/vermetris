"""Synthetische E2-Referenzfälle für Belege über Objektgrenzen."""

import json
from datetime import date

import pytest

from app import security
from app.models import Ausgabe, KostenVorlage
from app.models_auth import BenutzerEigentuemer, Rolle
from app.models_extensions import Eigentuemer, EigentumsAnteil
from app.services import benutzer

TAG = "2025-03-01"
AZ = "TEST-E2-AZ-1"


def _post(client, pfad, daten, status=201):
    antwort = client.post(pfad, json=daten)
    assert antwort.status_code == status, antwort.text
    return antwort.json()


@pytest.fixture
def bestand(client):
    a = _post(client, "/immobilien/", {"name": "TEST-Objekt A", "adresse": "TEST-Adresse A"})["id"]
    s = _post(client, "/immobilien/", {"name": "TEST-Objekt S", "adresse": "TEST-Adresse S"})["id"]
    w = _post(client, "/einheiten/", {
        "immobilie_id": a, "bezeichnung": "TEST-W1", "typ": "Wohnung", "grundsteuer_aktenzeichen": AZ,
        "flaeche": 85, "mea_zaehler": 17, "mea_nenner": 100,
    })["id"]
    p = _post(client, "/einheiten/", {
        "immobilie_id": s, "bezeichnung": "TEST-P1", "typ": "Stellplatz", "grundsteuer_aktenzeichen": AZ,
        "flaeche": 15, "mea_zaehler": 3, "mea_nenner": 100,
    })["id"]
    return a, s, w, p


def _beleg(bestand, *, gesamt="400.00", feld="betrag", werte=("340.00", "60.00")):
    return {
        "bezeichnung": "TEST-Gemeinsamer Bescheid", "datum": TAG, "grundlage": "bescheid", "gesamtbetrag": gesamt,
        "teile": [{"einheit_id": eid, "kategorie": "grundsteuer", feld: wert, "umlagefaehig": i == 0}
                  for i, (eid, wert) in enumerate(zip(bestand[2:], werte, strict=True))],
    }


def _teile(client, gruppe):
    return {a["einheit_id"]: a for a in client.get("/ausgaben").json() if a["gruppe_id"] == gruppe}


def test_bescheid_und_anlage_v(client, bestand):
    a, s, w, p = bestand
    daten = _beleg(bestand) | {"bezahlt_am": TAG}
    gruppe = _post(client, "/ausgabengruppen", daten)
    teile = _teile(client, gruppe["id"])
    assert {eid: (t["immobilie_id"], t["summe"], t["positionen"][0]["umlagefaehig"]) for eid, t in teile.items()} == {
        w: (a, 340, True), p: (s, 60, False),
    }
    antwort = client.get("/steuer/aufstellung", params={"jahr": 2025, "aktenzeichen": AZ})
    assert antwort.status_code == 200, antwort.text
    assert [{k: p[k] for k in ("zeile", "betrag")} for p in antwort.json()["werbungskosten"][0]["posten"]] == [{"zeile": "Grundsteuer", "betrag": 400}]
    einzelpfad = f"/ausgaben/{teile[w]['id']}"
    aenderung = {"positionen": [{"kategorie": "grundsteuer", "betrag": 350}]}
    assert client.patch(einzelpfad, json=aenderung).status_code == 422
    assert client.patch(einzelpfad, json={"einheit_id": p}).status_code == 422
    assert client.delete(einzelpfad).status_code == 422
    gruppenpfad = f"/ausgabengruppen/{gruppe['id']}"
    antwort = client.put(gruppenpfad, json=_beleg(bestand, werte=("350.00", "50.00")) | {"bezahlt_am": TAG})
    assert antwort.status_code == 200, antwort.text
    teile_neu = _teile(client, gruppe["id"])
    assert (teile_neu[w]["id"], teile_neu[w]["summe"], teile_neu[p]["summe"]) == (teile[w]["id"], 350, 50)
    assert client.delete(gruppenpfad).status_code == 204
    assert not _teile(client, gruppe["id"])


def test_quote_rundung_mischung_und_vorschlaege(client, bestand):
    _, _, w, p = bestand
    daten = _beleg(bestand, gesamt="100.01", feld="quote", werte=("85", "15"))
    daten["teile"].reverse()
    gruppe = _post(client, "/ausgabengruppen", daten)
    assert [(t["einheit_id"], t["betrag"], t["quote"]) for t in gruppe["teile"]] == [(w, "85.01", "85"), (p, "15.00", "15")]
    for grundlage, erwartet in (("mea", ("85.01", "15.00")), ("flaeche", ("85.01", "15.00")), ("gleich", ("50.01", "50.00"))):
        assert _post(client, "/ausgabengruppen/vorschlag", {
            "gesamtbetrag": "100.01", "grundlage": grundlage, "einheit_ids": [p, w],
        }, status=200) == dict(zip((str(w), str(p)), erwartet))
    assert client.post("/ausgabengruppen", json=daten | {"grundlage": "schaetzung", "begruendung": " "}).status_code == 422
    _post(client, "/ausgabengruppen", daten | {"grundlage": "schaetzung", "begruendung": "TEST-Begründung"})
    assert client.post("/ausgabengruppen", json=daten | {"teile": [daten["teile"][0]] * 2}).status_code == 422
    gemischt = _beleg(bestand)
    gemischt["teile"][1].pop("betrag")
    gemischt["teile"][1]["quote"] = "15"
    assert [t["betrag"] for t in _post(client, "/ausgabengruppen", gemischt)["teile"]] == ["340.00", "60.00"]
    nullanteil = _post(client, "/ausgabengruppen", _beleg(bestand, werte=("400.00", "0.00")))
    assert [t["betrag"] for t in nullanteil["teile"]] == ["400.00", "0.00"]
    gleichstand = _beleg(bestand, gesamt="1.01", feld="quote", werte=("50", "50"))
    gleichstand["teile"].reverse()
    assert [t["betrag"] for t in _post(client, "/ausgabengruppen", gleichstand)["teile"]] == ["0.51", "0.50"]


def _bankumsaetze(client):
    konto = _post(client, "/bankkonten", {"name": "TEST-Gruppenkonto"})["id"]
    csv = (
        "Buchungstag;Betrag;Name;Verwendungszweck;Transaktions-ID\n"
        "01.03.2025;-100,00;TEST-Gemeinde;TEST-Grundsteuer März;TEST-E2-R1\n"
        "01.06.2025;-100,00;TEST-Gemeinde;TEST-Grundsteuer Juni;TEST-E2-R2\n"
    )
    files = {"datei": ("TEST-Ausgaben.csv", csv.encode(), "text/csv")}
    profil = client.post("/bankimporte/vorschau", data={"bankkonto_id": konto}, files=files).json()["profil"]
    importiert = client.post("/bankimporte", data={"bankkonto_id": konto, "profil": json.dumps(profil)}, files=files)
    assert importiert.status_code == 201, importiert.text
    return {u["bank_id"]: u["id"] for u in client.get("/bankumsaetze", params={"bankkonto_id": konto}).json()}


def test_vierteljaehrliche_bankanteile_und_storno(client, bestand):
    daten = _beleg(bestand)
    gruppe = _post(client, "/ausgabengruppen", daten)["id"]
    teil = next(iter(_teile(client, gruppe).values()))
    umsaetze = _bankumsaetze(client)

    def zuordnen(nr, **ziel):
        return client.post(f"/bankumsaetze/{umsaetze[nr]}/zuordnungen", json={"anteile": [{"ziel": "ausgabe", **ziel}]})

    assert zuordnen("TEST-E2-R1", ausgabe_id=teil["id"]).status_code == 422
    storniert = []
    for nr in ("TEST-E2-R1", "TEST-E2-R2"):
        antwort = zuordnen(nr, ausgabe_gruppe_id=gruppe)
        assert antwort.status_code == 201, antwort.text
        buchung = antwort.json()["zuordnungen"]
        assert [z["betrag"] for z in buchung] == [85, 15]
        assert len({z["gruppenbuchung"] for z in buchung}) == 1
        assert buchung[0]["gruppenbuchung"]
        storniert.append(buchung[1]["id"])
    assert client.get("/ausgabengruppen").json()[0]["bankrest"] == "200.00"
    assert client.delete(f"/ausgabengruppen/{gruppe}").status_code == 409
    assert client.put(f"/ausgabengruppen/{gruppe}", json=daten).status_code == 409
    for z, danach in zip(storniert, ["2025-06-01", None], strict=True):
        antwort = _post(client, f"/bankzuordnungen/{z}/stornieren", {"grund": "TEST-Buchung stornieren"}, status=200)
        assert antwort["status"] == "offen"
        assert [b["status"] for b in antwort["zuordnungen"]] == ["storniert", "storniert"]
        assert {a["bezahlt_am"] for a in _teile(client, gruppe).values()} == {danach}
    assert client.delete(f"/ausgabengruppen/{gruppe}").status_code == 204


def test_vorlagengruppe_termine_erfassen(client, bestand, db_session):
    _, s, w, p = bestand
    daten = _beleg(bestand, gesamt="100.00", feld="quote", werte=("85", "15"))
    daten.pop("datum")
    daten |= {"turnus": "vierteljaehrlich", "erster_termin": TAG}
    vg = _post(client, "/vorlagengruppen", daten)["id"]
    params = {"von": TAG, "bis": TAG}
    before = client.get("/vorlagen/termine", params=params | {"immobilie_id": s}).json()
    assert len(before) == 1 and before[0]["gruppe_id"] == vg and before[0]["ausgabe_gruppe_id"] is None
    assert client.get("/vorlagen").json() == []
    vorlage = db_session.query(KostenVorlage).filter_by(gruppe_id=vg, einheit_id=w).one()
    assert client.put(f"/vorlagen/{vorlage.id}", json={
        "bezeichnung": "TEST-Einzeln", "immobilie_id": vorlage.immobilie_id, "turnus": "monatlich",
        "erster_termin": TAG, "positionen": [{"kategorie": "grundsteuer", "betrag": 85}],
    }).status_code == 422
    erfassen = f"/vorlagengruppen/{vg}/erfassen"
    assert client.post(erfassen, json={"termin": "2025-04-01"}).status_code == 422
    g = _post(client, erfassen, {"termin": TAG})["id"]
    assert client.post(erfassen, json={"termin": TAG}).status_code == 409
    assert {eid: a["summe"] for eid, a in _teile(client, g).items()} == {w: 85, p: 15}
    termine = client.get("/vorlagen/termine", params=params).json()
    assert len(termine) == 1 and termine[0]["ausgabe_gruppe_id"] == g
    assert client.delete(f"/ausgabengruppen/{g}").status_code == 204
    assert client.get("/vorlagen/termine", params=params).json()[0]["ausgabe_gruppe_id"] is None
    g = _post(client, erfassen, {"termin": TAG})["id"]
    assert client.delete(f"/vorlagengruppen/{vg}").status_code == 204
    assert all(a.vorlage_id is None for a in db_session.query(Ausgabe).filter_by(gruppe_id=g))


def test_eigentuemer_sieht_nur_seinen_teil_und_keinen_gemeinsamen_beleg(client, bestand, db_session):
    _, _, w, p = bestand
    upload = client.post("/dokumente", data={
        "objekt_typ": "einheit", "objekt_id": p, "kategorie": "rechnung", "dokument_datum": TAG,
    }, files={"datei": ("TEST-Gruppenbeleg.pdf", b"%PDF-1.4\nTEST-Gruppenbeleg\n%%EOF\n", "application/pdf")})
    assert upload.status_code == 201, upload.text
    dok = upload.json()["id"]
    daten = _beleg(bestand) | {"bezahlt_am": TAG, "dokument_id": dok}
    g = _post(client, "/ausgabengruppen", daten)["id"]
    assert client.delete(f"/ausgabengruppen/{g}").status_code == 409
    assert client.delete(f"/dokumente/{dok}").status_code == 409
    assert client.post(f"/dokumente/{dok}/freigabe", json={"von": TAG, "bis": TAG, "grundlage": "TEST-Freigabe"}).status_code == 409
    db_session.add(Rolle(schluessel="eigentuemer"))
    a = Eigentuemer(name="TEST-E2-Eigentümer A")
    db_session.add(a)
    db_session.flush()
    passwort = "TEST-E2-Eigentümer-A-Passwort"
    konto = benutzer.anlegen(db_session, a.name, a.name, rolle="eigentuemer", passwort_hash=security.password_hash(passwort))
    db_session.add_all([
        BenutzerEigentuemer(benutzer_id=konto.id, eigentuemer_id=a.id, gueltig_ab=date.today()),
        EigentumsAnteil(einheit_id=w, eigentuemer_id=a.id, zaehler=1, nenner=1, gueltig_ab=date(2025, 1, 1)),
    ])
    db_session.commit()
    client.cookies.clear()
    _post(client, "/auth/login", {"benutzername": a.name, "passwort": passwort}, status=200)
    antwort = client.get("/ausgaben/eigene-positionen", params={"von": TAG, "bis": TAG})
    assert antwort.status_code == 200, antwort.text
    zeile, = antwort.json()
    assert (zeile["einheit_id"], zeile["betrag"], zeile["gruppenhinweis"]) == (w, "340.00", "Teil eines Belegs über 2 Einheiten")
    assert set(zeile) == {"id", "immobilie_id", "einheit_id", "objekt", "einheit", "bezahlt_am", "leistung_von",
                          "leistung_bis", "grundkategorie", "betrag", "gruppenhinweis"}
    assert client.get(f"/ausgabengruppen/{g}").status_code == 403
    assert client.get(f"/dokumente/{dok}/datei").status_code == 404
    assert client.get("/ausgaben/eigene-positionen", params={"von": "2025-01-01", "bis": "2025-02-28"}).json() == []
