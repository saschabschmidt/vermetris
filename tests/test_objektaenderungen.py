"""Beleg, betroffene Personen und atomare Wirksamkeit einer Änderung."""

from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from app import security
from app.models import (
    Ausgabe, AusgabePosition, Darlehen, Einheit, Erwerb, ErwerbNebenkosten, Forderung, Immobilie,
    Mieter, Mietvertrag, Zahlung, ZahlungZuordnung,
)
from app.models_auth import BenutzerEigentuemer, Rolle
from app.models_extensions import Auszahlung, Eigentuemer, EigentumsAnteil, Zinsperiode
from app.services import benutzer

PASSWORT = "TEST-Passwort-lang-genug-AE"
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def _bestand(db):
    haus = Immobilie(name="TEST-Bisher", adresse="TEST-Adresse")
    fremd = Immobilie(name="TEST-Fremd", adresse="TEST-Andere-Adresse")
    personen = [Eigentuemer(name=f"TEST-Person-{x}") for x in "ABCD"]
    db.add_all([haus, fremd, *personen, Rolle(schluessel="eigentuemer")])
    db.flush()
    eins, zwei, drei = [Einheit(immobilie_id=o.id, typ="Wohnung") for o in (haus, haus, fremd)]
    db.add_all([eins, zwei, drei])
    db.flush()
    a, b, c, d = personen
    for einheit, person in ((eins, a), (zwei, a), (zwei, b), (eins, c), (drei, d)):
        db.add(EigentumsAnteil(
            einheit_id=einheit.id, eigentuemer_id=person.id, zaehler=1, nenner=2,
            gueltig_ab=date.today() - timedelta(days=2),
        ))
    for buchstabe, person in zip("ABCD", personen):
        konto = benutzer.anlegen(
            db, f"TEST-AE-{buchstabe}", "TEST-Eigentümer", rolle="eigentuemer",
            passwort_hash=security.password_hash(PASSWORT),
        )
        db.add(BenutzerEigentuemer(benutzer_id=konto.id, eigentuemer_id=person.id, gueltig_ab=date.today()))
    db.commit()
    return haus, fremd, a, b, c, d


def _sitzungswechsel(client):
    sitzungen = {"Admin": (client.cookies.get(security.COOKIE_NAME), client.headers["X-Vermetris-CSRF"])}

    def anmelden(rolle):
        client.cookies.clear()
        if rolle not in sitzungen:
            antwort = client.post("/auth/login", json={
                "benutzername": f"TEST-AE-{rolle}", "passwort": PASSWORT,
            })
            assert antwort.status_code == 200, antwort.text
            sitzungen[rolle] = (client.cookies.get(security.COOKIE_NAME), antwort.json()["csrf_token"])
        cookie, csrf = sitzungen[rolle]
        client.cookies.set(security.COOKIE_NAME, cookie)
        client.headers["X-Vermetris-CSRF"] = csrf

    return anmelden


def _upload(client, immobilie_id, kategorie, inhalt):
    r = client.post("/dokumente", data={
        "objekt_typ": "immobilie", "objekt_id": immobilie_id,
        "kategorie": kategorie, "dokument_datum": date.today().isoformat(),
    }, files={"datei": ("TEST-Beleg.pdf", inhalt, "application/pdf")})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _freigabe(client, beleg_id, **daten):
    heute = date.today().isoformat()
    return client.post(f"/dokumente/{beleg_id}/freigabe", json={
        "von": heute, "bis": heute, "grundlage": "TEST-Inhaltsprüfung", **daten,
    })


def _ablage(tmp_path, monkeypatch):
    pfad = tmp_path / "dokumente"
    pfad.mkdir()
    monkeypatch.setenv("VERMETRIS_DOCUMENTS_DIR", str(pfad))


def _bestaetigen(client, aenderung, person, **zusatz):
    return client.post(f"/objektaenderungen/{aenderung['id']}/bestaetigen", json={
        "version": aenderung["version"], "eigentuemer_id": person.id, **zusatz,
    })


def test_objektstammdaten_erst_nach_allen_bestaetigungen_wirksam(client, db_session, tmp_path, monkeypatch):
    from reportlab import rl_config

    _ablage(tmp_path, monkeypatch)
    monkeypatch.setattr(rl_config, "pageCompression", 0)
    haus, fremd, a, b, c, _ = _bestand(db_session)
    als = _sitzungswechsel(client)
    hp = f"/immobilien/{haus.id}"
    optionen = hp + "/aenderungsoptionen"
    beleg = _upload(client, haus.id, "protokoll", PDF)
    mietdatei = _upload(client, haus.id, "mietvertrag", PDF.replace(b"trailer", b"% TEST andere Datei\ntrailer"))
    assert _freigabe(client, mietdatei, objektweiter_inhalt_geprueft=True).status_code == 422
    assert _freigabe(client, beleg).status_code == 422
    assert client.patch(hp, json={"name": "TEST-Direkt"}).status_code == 409

    als("B")
    assert client.get(f"/dokumente/{beleg}/datei").status_code == 404
    assert client.get(optionen).json() == {
        "berechtigt": False, "vollstaendiges_eigentum": False, "personen": [],
        "belege": [], "einheit_ids": [], "erwerb_ids": [], "darlehen": [], "altdarlehen": [],
    }
    als("Admin")
    assert _freigabe(client, beleg, objektweiter_inhalt_geprueft=True).status_code == 201

    def vorschlag(person, **daten):
        return {"beleg_id": beleg, "eigentuemer_id": person.id, "daten": daten}

    als("B")
    assert client.get(f"/dokumente/{beleg}/datei").content == PDF
    assert client.post(f"{hp}/aenderungen", json=vorschlag(b, name="TEST-Neu")).status_code == 403
    als("A")
    angeboten = client.get(optionen).json()
    assert angeboten["berechtigt"] and angeboten["vollstaendiges_eigentum"]
    assert angeboten["personen"] == [{"id": a.id, "name": a.name}]
    assert [d["id"] for d in angeboten["belege"]] == [beleg]
    assert client.post(f"{hp}/aenderungen", json=vorschlag(a, name="TEST-Neu") | {"beleg_id": 999999}).status_code == 422
    assert client.post(f"/immobilien/{fremd.id}/aenderungen", json=vorschlag(a, name="TEST-Neu")).status_code == 403
    r = client.post(f"{hp}/aenderungen", json=vorschlag(a, name="TEST-Neu"))
    assert r.status_code == 201, r.text
    aenderung = r.json()
    assert aenderung["status"] == "offen"
    assert aenderung["darf_widerrufen"] is True
    assert "erforderliche_bestaetigungen" not in aenderung
    nur_eigene = {"nur_eigene_bestaetigungen": True, "limit": 1}
    assert client.get("/objektaenderungen", params=nur_eigene).json() == []
    assert client.post(f"{hp}/aenderungen", json=vorschlag(a, name="TEST-Neu")).json()["id"] == aenderung["id"]
    assert client.get(hp).json()["name"] == "TEST-Bisher"
    assert _bestaetigen(client, aenderung, a).status_code == 403
    als("Admin")
    assert _freigabe(client, beleg, objektweiter_inhalt_geprueft=True, nur_erstfreigabe=True).status_code == 409
    assert client.get("/objektaenderungen", params=nur_eigene).json() == []
    bericht = f"/reports/immobilien/{haus.id}/bank"
    pdf = client.get(bericht)
    assert pdf.status_code == 200
    assert b"unbest" in pdf.content and b"TEST-Bisher" in pdf.content
    assert b"TEST-Neu" not in pdf.content

    ap = f"/objektaenderungen/{aenderung['id']}"
    als("D")
    assert client.get(optionen).status_code == 404
    assert client.get(bericht).status_code == 404
    assert client.get("/objektaenderungen").json() == []
    assert client.get("/objektaenderungen", params=nur_eigene).json() == []
    assert client.get(ap).status_code == 404
    assert client.get(f"/dokumente/{beleg}/datei").status_code == 404
    assert _bestaetigen(client, aenderung, b).status_code == 403

    als("B")
    offene = client.get("/objektaenderungen").json()
    assert [o["id"] for o in offene] == [aenderung["id"]]
    assert offene[0]["eigene_offene_bestaetigungen"] == [b.id]
    assert offene[0]["darf_widerrufen"] is False
    assert "eigene_bestaetigende_personen" not in offene[0]
    assert client.get("/objektaenderungen", params=nur_eigene).json() == offene
    assert client.get(ap).json()["eigene_bestaetigende_personen"] == [{"id": b.id, "name": b.name}]
    pdf = client.get(bericht)
    assert pdf.status_code == 200 and b"unbest" in pdf.content
    assert b"TEST-Bisher" in pdf.content and b"TEST-Neu" not in pdf.content
    assert _bestaetigen(client, aenderung, c).status_code == 403
    assert _bestaetigen(client, aenderung, b, version="0" * 32).status_code == 409
    r = _bestaetigen(client, aenderung, b)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "offen"
    assert client.get("/objektaenderungen", params=nur_eigene).json() == []
    assert client.get(hp).json()["name"] == "TEST-Bisher"

    als("C")
    r = _bestaetigen(client, aenderung, c)
    assert r.status_code == 200 and r.json()["status"] == "wirksam", r.text
    assert client.get(hp).json()["name"] == "TEST-Neu"
    assert client.get("/objektaenderungen").json() == []
    assert _bestaetigen(client, aenderung, c).json()["status"] == "wirksam"
    pdf = client.get(bericht)
    assert pdf.status_code == 200 and b"unbest" not in pdf.content and b"TEST-Neu" in pdf.content

    als("Admin")
    pdf = client.get(bericht)
    assert pdf.status_code == 200
    assert b"unbest" not in pdf.content and b"TEST-Neu" in pdf.content
    assert client.post(f"/dokumente/{beleg}/freigabe/widerrufen").status_code == 204
    als("C")
    assert client.get(ap).status_code == 404
    assert _bestaetigen(client, aenderung, c).status_code == 403


def test_objektbericht_filtert_je_objekt_einheit_und_zeitfenster(client, db_session, tmp_path, monkeypatch):
    from reportlab import rl_config

    _ablage(tmp_path, monkeypatch)
    monkeypatch.setattr(rl_config, "pageCompression", 0)
    db = db_session
    haus, fremd, _, b, _, _ = _bestand(db)
    eins, zwei, drei = db.query(Einheit).order_by(Einheit.id).all()
    jahr = date.today().year - 1
    juni = date(jahr, 6, 1)
    for anteil in db.query(EigentumsAnteil).all():
        anteil.gueltig_ab = juni
    # B sieht auch das andere Objekt, dessen Positionen dürfen aber nicht in den ersten Bericht gelangen.
    db.add(EigentumsAnteil(einheit_id=drei.id, eigentuemer_id=b.id, zaehler=1, nenner=2, gueltig_ab=juni))
    mieter = Mieter(vorname="TEST-Mieter-geheim", nachname="TEST-Nachname")
    db.add(mieter)
    db.flush()
    for einheit, monat, betrag in ((zwei, 6, "422.75"), (eins, 6, "778.12"), (drei, 6, "966.90"), (zwei, 5, "812.60")):
        von, bis = date(jahr, monat, 1), date(jahr, monat, 30)
        vertrag = Mietvertrag(einheit_id=einheit.id, mieter_id=mieter.id, startdatum=von)
        db.add(vertrag)
        db.flush()
        forderung = Forderung(mietvertrag_id=vertrag.id, einheit_id=einheit.id, monat=von, typ="kaltmiete",
                              betrag=Decimal(betrag), faellig_am=von, von=von, bis=bis, tage=30, tage_im_monat=30)
        zahlung = Zahlung(mietvertrag_id=vertrag.id, datum=von, betrag=Decimal(betrag), kommentar="TEST-Rohtext")
        db.add_all([forderung, zahlung])
        db.flush()
        db.add(ZahlungZuordnung(zahlung_id=zahlung.id, forderung_id=forderung.id, betrag=Decimal(betrag), methode="manuell"))
    for objekt, einheit, tag, betrag in (
        (haus, zwei, juni, "73.25"), (haus, None, juni, "20"), (haus, eins, juni, "331.99"),
        (fremd, drei, juni, "688.65"), (haus, zwei, date(jahr, 5, 1), "207.50"),
    ):
        db.add(Ausgabe(immobilie_id=objekt.id, einheit_id=einheit.id if einheit else None, datum=tag, bezahlt_am=tag,
                       positionen=[AusgabePosition(kategorie="instandhaltung", betrag=Decimal(betrag))]))
    db.add(Darlehen(immobilie_id=haus.id, kreditgeber="TEST-Bankname-geheim", ursprungsbetrag=45678))
    db.commit()

    als = _sitzungswechsel(client)
    bericht = f"/reports/immobilien/{haus.id}/bank"
    client.cookies.clear()
    assert client.get(bericht).status_code == 401

    als("Admin")
    assert b"TEST-Bankname-geheim" in client.get(bericht).content
    beleg = _upload(client, haus.id, "protokoll", PDF)
    assert _freigabe(client, beleg, objektweiter_inhalt_geprueft=True).status_code == 201
    assert client.post(f"/immobilien/{haus.id}/aenderungen", json={
        "beleg_id": beleg, "daten": {"name": "TEST-Entwurf-geheim"},
    }).status_code == 201

    als("B")
    pdf = client.get(bericht)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert pdf.headers["cache-control"] == "no-store"
    assert pdf.headers["content-disposition"] == "inline; filename=vermetris_objektbericht.pdf"
    assert pdf.content.count(b"422,75") == 2
    for text in (b"TEST-Bisher", b"Freigegebener Ausschnitt", b"93,25", b"unbest", str(jahr).encode()):
        assert text in pdf.content
    for text in (b"778,12", b"966,90", b"812,60", b"331,99", b"688,65", b"207,50", b"TEST-Mieter-geheim",
                 b"TEST-Rohtext", b"TEST-Bankname-geheim", b"TEST-Entwurf-geheim", b"TEST-Beleg.pdf"):
        assert text not in pdf.content

    als("D")
    assert client.get(bericht).json() == client.get("/reports/immobilien/99999/bank").json()
    assert client.get(bericht).status_code == 404
    fremdbericht = client.get(f"/reports/immobilien/{fremd.id}/bank")
    assert fremdbericht.status_code == 200 and b"966,90" in fremdbericht.content and b"unbest" not in fremdbericht.content

    als("Admin")
    assert client.post(f"/dokumente/{beleg}/freigabe/widerrufen").status_code == 204
    als("B")
    assert b"unbest" not in client.get(bericht).content
    anteil = db.query(EigentumsAnteil).filter_by(einheit_id=zwei.id, eigentuemer_id=b.id).one()
    anteil.gueltig_bis = date(jahr, 12, 31)
    db.commit()
    assert client.get(bericht).status_code == 404


def test_admin_vorschlag_braucht_alle_und_veraltet_nach_anteilswechsel(client, db_session, tmp_path, monkeypatch):
    _ablage(tmp_path, monkeypatch)
    haus, _, a, b, c, _ = _bestand(db_session)
    als = _sitzungswechsel(client)
    hp = f"/immobilien/{haus.id}"
    beleg = _upload(client, haus.id, "protokoll", PDF)
    assert _freigabe(client, beleg, objektweiter_inhalt_geprueft=True).status_code == 201
    r = client.post(f"{hp}/aenderungen", json={"beleg_id": beleg, "daten": {"adresse": "TEST-Neue-Adresse"}})
    assert r.status_code == 201, r.text
    aenderung = r.json()
    assert aenderung["erforderliche_bestaetigungen"] == 3
    assert _bestaetigen(client, aenderung, a).status_code == 403
    als("A")
    assert _bestaetigen(client, aenderung, a).json()["status"] == "offen"
    assert client.get(hp).json()["adresse"] == "TEST-Adresse"

    anteil = db_session.query(EigentumsAnteil).filter_by(eigentuemer_id=c.id).one()
    anteil.gueltig_bis = date.today() - timedelta(days=1)
    db_session.commit()
    als("B")
    assert _bestaetigen(client, aenderung, b).status_code == 409
    assert client.get(hp).json()["adresse"] == "TEST-Adresse"
    als("Admin")
    ap = f"/objektaenderungen/{aenderung['id']}"
    zustand = client.get(ap).json()
    assert zustand["status"] == "veraltet" and zustand["bestaetigt"] == 1
    ersatz = client.post(f"{hp}/aenderungen", json={"beleg_id": beleg, "daten": {"adresse": "TEST-Neue-Adresse"}})
    assert ersatz.status_code == 201, ersatz.text
    assert ersatz.json()["version"] != aenderung["version"]
    assert ersatz.json()["bestaetigt"] == 0
    als("A")
    assert _bestaetigen(client, ersatz.json(), a).json()["status"] == "offen"
    als("B")
    assert _bestaetigen(client, ersatz.json(), b).json()["status"] == "wirksam"
    assert client.get(hp).json()["adresse"] == "TEST-Neue-Adresse"

    als("Admin")
    zweiter_vorschlag = {"beleg_id": beleg, "daten": {"flurstueck": "TEST-Flurstück"}}
    neu = client.post(f"{hp}/aenderungen", json=zweiter_vorschlag).json()
    np = f"/objektaenderungen/{neu['id']}"
    als("A")
    assert client.post(np + "/widerrufen").status_code == 403
    als("Admin")
    assert client.post(f"/dokumente/{beleg}/freigabe/widerrufen").status_code == 204
    als("A")
    assert client.get(np).status_code == 404
    als("Admin")
    assert _freigabe(client, beleg, objektweiter_inhalt_geprueft=True).status_code == 201
    als("A")
    assert _bestaetigen(client, neu, a).status_code == 409
    assert client.get(hp).json()["flurstueck"] is None
    als("Admin")
    assert client.get(np).json()["status"] == "veraltet"
    aufgehoben = client.post(f"{hp}/aenderungen", json=zweiter_vorschlag).json()
    wp = f"/objektaenderungen/{aufgehoben['id']}"
    assert client.post(wp + "/widerrufen").status_code == 204
    assert client.get(wp).json()["status"] == "widerrufen"
    als("B")
    assert _bestaetigen(client, aufgehoben, b).status_code == 409
    assert client.get(hp).json()["flurstueck"] is None


def test_objektweites_darlehen_finanzierungsdaten_bleiben_bis_zur_bestaetigung_wirksam(client, db_session, tmp_path, monkeypatch):
    from reportlab import rl_config

    _ablage(tmp_path, monkeypatch)
    monkeypatch.setattr(rl_config, "pageCompression", 0)
    haus, fremd, a, b, c, _ = _bestand(db_session)
    als = _sitzungswechsel(client)
    beleg = _upload(client, haus.id, "protokoll", PDF)
    assert _freigabe(client, beleg, objektweiter_inhalt_geprueft=True).status_code == 201

    base = "/finanzierung/darlehen"

    def darlehen(objekt, einheiten):
        d = Darlehen(immobilie_id=objekt.id, kreditgeber="TEST-Kreditgeber",
                     ursprungsbetrag=273496, zinssatz=4.1, rate=650, einheiten=einheiten, laufzeit_beginn=date.today())
        db_session.add(d)
        db_session.flush()
        return f"{base}/{d.id}", d.id

    gemeinsam, darlehen_id = darlehen(haus, list(haus.einheiten))
    teil, _ = darlehen(haus, [haus.einheiten[0]])
    legacy, _ = darlehen(haus, [])
    anders, _ = darlehen(fremd, list(fremd.einheiten))
    heute = date.today()
    vergangen = Zinsperiode(darlehen_id=darlehen_id, beginn=heute - timedelta(days=20),
                            ende=heute - timedelta(days=1), zinssatz=8.75)
    laufend = Zinsperiode(darlehen_id=darlehen_id, beginn=heute, ende=heute + timedelta(days=60), zinssatz=4.1, rate=650)
    db_session.add_all([vergangen, laufend])
    db_session.commit()
    admin_vorschlag = {"beleg_id": beleg, "daten": {"zinssatz": 3.8, "rate": 888.77, "end_zinsbindung": "2034-12-31"}}
    assert client.post(teil + "/aenderungen", json=admin_vorschlag).status_code == 422
    assert client.post(legacy + "/aenderungen", json=admin_vorschlag).status_code == 422
    assert client.patch(gemeinsam, json={"zinssatz": 3.8}).status_code == 409
    assert client.patch(gemeinsam, json={"einheit_ids": []}).status_code == 409
    assert client.delete(gemeinsam).status_code == 409
    assert client.patch(teil, json={"zinssatz": 3.8}).status_code == 200

    als("B")
    assert client.post(gemeinsam + "/aenderungen", json=admin_vorschlag | {"eigentuemer_id": b.id}).status_code == 403
    als("A")
    optionen = client.get(f"/immobilien/{haus.id}/aenderungsoptionen")
    assert optionen.headers["cache-control"] == "no-store"
    assert optionen.json()["darlehen"] == [{
        "id": darlehen_id, "zinssatz": 4.1, "rate": 650.0, "laufzeitende": None, "end_zinsbindung": None,
        "auszahlungen": [],
        "zinsperioden": [{"id": laufend.id, "beginn": heute.isoformat(), "ende": laufend.ende.isoformat(),
                         "zinssatz": 4.1, "rate": 650.0}],
    }]
    vorschlag = admin_vorschlag | {"eigentuemer_id": a.id}
    assert client.post(anders + "/aenderungen", json=vorschlag).status_code == 403
    assert client.post(legacy + "/aenderungen", json=vorschlag).status_code == 403
    r = client.post(gemeinsam + "/aenderungen", json=vorschlag)
    assert r.status_code == 201, r.text
    aenderung = r.json()
    assert aenderung["status"] == "offen" and aenderung["ziel_typ"] == "darlehen"
    assert aenderung["darlehen_id"] == darlehen_id
    assert aenderung["vorschlag"] == {"zinssatz": 3.8, "rate": 888.77, "end_zinsbindung": "2034-12-31"}
    assert aenderung["bisher"]["zinssatz"] == 4.1
    assert "kreditgeber" not in aenderung["bisher"] and "273496" not in r.text

    als("D")
    assert client.get(f"/objektaenderungen/{aenderung['id']}").status_code == 404
    assert _bestaetigen(client, aenderung, b).status_code == 403

    als("B")
    assert client.get(gemeinsam).status_code == 403
    assert client.get("/objektaenderungen").json()[0]["eigene_offene_bestaetigungen"] == [b.id]
    r = _bestaetigen(client, aenderung, b)
    assert r.status_code == 200 and r.json()["status"] == "offen", r.text

    als("Admin")
    assert client.get(gemeinsam).json()["zinssatz"] == 4.1
    bericht = f"/reports/immobilien/{haus.id}/bank"
    r = client.get(bericht)
    assert r.status_code == 200 and b"Darlehenskonditionen unbest" in r.content
    assert b"888,77" not in r.content

    als("C")
    r = _bestaetigen(client, aenderung, c)
    assert r.status_code == 200 and r.json()["status"] == "wirksam", r.text
    als("Admin")
    stand = client.get(gemeinsam).json()
    assert (stand["zinssatz"], stand["rate"], stand["end_zinsbindung"]) == (3.8, 888.77, "2034-12-31")
    assert b"Darlehenskonditionen unbest" not in client.get(bericht).content

    r = client.post(gemeinsam + "/aenderungen", json=admin_vorschlag | {"daten": {"zinssatz": 4.2}})
    assert r.status_code == 201, r.text
    v2 = r.json()
    assert v2["erforderliche_bestaetigungen"] == 3 and _bestaetigen(client, v2, a).status_code == 403
    assert client.patch(gemeinsam, json={"restschuld": 1000}).status_code == 200
    als("A")
    assert _bestaetigen(client, v2, a).status_code == 409
    als("Admin")
    assert client.get(f"/objektaenderungen/{v2['id']}").json()["status"] == "veraltet"
    assert client.get(gemeinsam).json()["zinssatz"] == 3.8

    r = client.post(gemeinsam + "/aenderungen", json=admin_vorschlag | {"daten": {"zinssatz": 4.2}})
    assert r.status_code == 201, r.text
    v3 = r.json()
    db_session.add(Einheit(immobilie_id=haus.id, typ="Wohnung", bezeichnung="TEST-Neue-Einheit"))
    db_session.commit()
    als("B")
    assert client.get(f"/objektaenderungen/{v3['id']}").status_code == 404
    assert client.get("/objektaenderungen").json() == []
    assert _bestaetigen(client, v3, b).status_code == 403
    als("Admin")
    assert client.patch(gemeinsam, json={"zinssatz": 4.2}).status_code == 409
    assert client.post(f"/objektaenderungen/{v3['id']}/widerrufen").status_code == 204


def test_zinsperioden_bestaetigen_ohne_vergangene_konditionen_zu_ueberschreiben(client, db_session, tmp_path, monkeypatch):
    from app.models import Darlehen
    from app.models_extensions import Zinsperiode

    _ablage(tmp_path, monkeypatch)
    haus, _, a, b, c, _ = _bestand(db_session)
    als = _sitzungswechsel(client)
    darlehen = Darlehen(immobilie_id=haus.id, kreditgeber="TEST-Bank", ursprungsbetrag=100000)
    darlehen.einheiten = list(haus.einheiten)
    db_session.add(darlehen)
    db_session.flush()

    heute = date.today()

    def tag(tage):
        return heute + timedelta(days=tage)

    def periode(von, bis, zins):
        return Zinsperiode(darlehen_id=darlehen.id, beginn=tag(von), ende=tag(bis), zinssatz=zins)

    vergangen = periode(-90, -31, 6.1234)
    laufend = periode(-30, 90, 4.1)
    spaeter = periode(91, 300, 3.9)
    db_session.add_all([vergangen, laufend, spaeter])
    db_session.flush()
    darlehen_id, alt_id, aktuell_id, spaeter_id = darlehen.id, vergangen.id, laufend.id, spaeter.id
    db_session.commit()

    beleg = _upload(client, haus.id, "protokoll", PDF)
    assert _freigabe(client, beleg, objektweiter_inhalt_geprueft=True).status_code == 201
    base = f"/finanzierung/darlehen/{darlehen_id}"
    zins = f"{base}/zinsperioden"
    vorg = f"{base}/aenderungen"

    def zeile(von, bis, zinssatz, id=None, rate=None):
        return {"id": id, "beginn": tag(von).isoformat(), "ende": tag(bis).isoformat(), "zinssatz": zinssatz, "rate": rate}

    def vorschlagen(perioden):
        return client.post(vorg, json={"beleg_id": beleg, "daten": {"zinsperioden": perioden}})

    altplan = client.get(zins).json()
    assert [zeile["id"] for zeile in altplan] == [alt_id, aktuell_id, spaeter_id]
    roh = zeile(302, 400, 3.1) | {"darlehen_id": darlehen_id}
    roh.pop("id")
    assert client.post(zins, json=roh).status_code == 409
    assert client.patch(f"/finanzierung/zinsperioden/{aktuell_id}", json={"zinssatz": 1.5}).status_code == 409
    assert client.patch(f"/finanzierung/zinsperioden/{alt_id}", json={"ende": tag(1).isoformat()}).status_code == 409
    assert client.delete(f"/finanzierung/zinsperioden/{spaeter_id}").status_code == 409

    neu = zeile(31, 365, 3.25, rate=765.4)
    laufend_neu = zeile(-30, 30, 4.1, aktuell_id)
    assert vorschlagen([neu]).status_code == 422
    assert vorschlagen([laufend_neu | {"zinssatz": 1.5}, neu]).status_code == 422
    assert vorschlagen([laufend_neu, zeile(30, 365, 3.25)]).status_code == 422
    assert vorschlagen([laufend_neu, neu | {"id": alt_id}]).status_code == 422

    antwort = vorschlagen([neu, laufend_neu])
    assert antwort.status_code == 201, antwort.text
    aenderung = antwort.json()
    assert [z["id"] for z in aenderung["bisher"]["zinsperioden"]] == [aktuell_id, spaeter_id]
    assert [z["beginn"] for z in aenderung["vorschlag"]["zinsperioden"]] == [tag(-30).isoformat(), tag(31).isoformat()]

    als("A")
    r = client.get(f"/objektaenderungen/{aenderung['id']}")
    assert r.status_code == 200 and "6.1234" not in r.text
    assert client.get(zins).status_code == 403
    r = _bestaetigen(client, aenderung, a)
    assert r.status_code == 200 and r.json()["status"] == "offen", r.text
    als("B")
    assert _bestaetigen(client, aenderung, b).json()["status"] == "offen"
    als("Admin")
    assert client.get(zins).json() == altplan
    als("C")
    r = _bestaetigen(client, aenderung, c)
    assert r.status_code == 200 and r.json()["status"] == "wirksam", r.text
    als("Admin")
    plan = client.get(zins).json()
    assert plan[0] == altplan[0]
    assert plan[1] == altplan[1] | {"ende": tag(30).isoformat()}
    assert plan[2]["beginn"] == tag(31).isoformat() and plan[2]["rate"] == 765.4
    assert plan[2]["id"] != spaeter_id

    spaet = plan[2] | {"zinssatz": 2.8}
    spaet.pop("darlehen_id")
    aenderung = vorschlagen([laufend_neu, spaet]).json()
    assert aenderung["status"] == "offen"
    assert client.patch(f"/finanzierung/zinsperioden/{alt_id}", json={"zinssatz": 5.5}).status_code == 200
    als("B")
    assert _bestaetigen(client, aenderung, b).status_code == 409
    als("Admin")
    assert client.get(f"/objektaenderungen/{aenderung['id']}").json()["status"] == "veraltet"
    assert client.get(zins).json()[2]["zinssatz"] == 3.25

    from app.services import objektaenderungen

    r = vorschlagen([laufend_neu | {"ende": tag(0).isoformat()}, spaet | {"beginn": tag(1).isoformat()}])
    assert r.status_code == 201, r.text
    aenderung = r.json()

    class ZweiTageSpaeter(date):
        @classmethod
        def today(cls):
            return tag(2)

    als("A")
    assert _bestaetigen(client, aenderung, a).json()["status"] == "offen"
    als("B")
    with monkeypatch.context() as m:
        m.setattr(objektaenderungen, "date", ZweiTageSpaeter)
        assert _bestaetigen(client, aenderung, b).status_code == 409
    als("Admin")
    assert client.get(f"/objektaenderungen/{aenderung['id']}").json()["status"] == "veraltet"
    assert client.get(zins).json()[1]["ende"] == tag(30).isoformat()


def test_gemeinsame_neuanlage_erst_nach_letzter_zustimmung(client, db_session, tmp_path, monkeypatch):
    from reportlab import rl_config

    _ablage(tmp_path, monkeypatch)
    monkeypatch.setattr(rl_config, "pageCompression", 0)
    haus, _, a, b, c, _ = _bestand(db_session)
    als = _sitzungswechsel(client)
    beleg = _upload(client, haus.id, "protokoll", PDF)
    assert _freigabe(client, beleg, objektweiter_inhalt_geprueft=True).status_code == 201
    darlehen = "/finanzierung/darlehen"
    route = darlehen + "/vorschlaege"
    ids = sorted(e.id for e in haus.einheiten)
    daten = {
        "immobilie_id": haus.id, "einheit_ids": ids, "kreditgeber": "TEST-Vorgeschlagene-Bank",
        "ursprungsbetrag": 152847, "zinssatz": 3.75, "rate": 675, "laufzeit_beginn": date.today().isoformat(),
    }
    assert client.post(darlehen, json=daten).status_code == 409
    assert client.post(darlehen, json=daten | {"einheit_ids": []}).status_code == 409
    teil = client.post(darlehen, json=daten | {"einheit_ids": ids[:1]})
    assert teil.status_code == 201, teil.text
    teilpfad = f"{darlehen}/{teil.json()['id']}"
    assert client.patch(teilpfad, json={"einheit_ids": ids}).status_code == 409
    assert client.patch(teilpfad, json={"einheit_ids": []}).status_code == 409
    assert client.delete(teilpfad).status_code == 204
    assert client.post("/erwerbe/assistent", json={
        "erwerb": {"datum": date.today().isoformat(), "kaufpreis": 250000},
        "objekte": [{"id": haus.id, "einheiten": [{"id": id_} for id_ in ids]}],
        "darlehen_neu": [{"objekt_index": 0, "kreditgeber": "TEST-Assistent", "ursprungsbetrag": 50000}],
    }).status_code == 409
    assert db_session.query(Erwerb).count() == 0
    assert client.get(darlehen).json() == []

    payload = {"beleg_id": beleg, "anfrage_id": str(uuid4()), "daten": daten}
    assert client.post(route, json=payload | {"daten": daten | {"einheit_ids": ids[:1]}}).status_code == 422
    assert client.post(route, json=payload | {"daten": daten | {"erwerb_id": 999}}).status_code == 422
    assert client.post(route, json=payload | {"beleg_id": 999}).status_code == 422
    als("B")
    assert client.post(route, json=payload | {"eigentuemer_id": b.id}).status_code == 403
    als("Admin")
    r = client.post(route, json=payload)
    assert r.status_code == 201, r.text
    offen = r.json()
    detail = f"/objektaenderungen/{offen['id']}"
    assert offen["status"] == "offen" and offen["darlehen_id"] is None and offen["bisher"] is None
    assert offen["ziel_typ"] == "darlehen_anlegen" and offen["erforderliche_bestaetigungen"] == 3
    assert client.post(route, json=payload | {"daten": daten | {"einheit_ids": list(reversed(ids))}}).json() == offen
    assert client.post(route, json=payload | {"daten": daten | {"rate": 674}}).status_code == 409

    bankbericht = f"/reports/immobilien/{haus.id}/bank"
    bank = client.get(bankbericht)
    assert bank.status_code == 200
    assert b"Neuanlage eines Darlehens unbest" in bank.content and b"152.847" not in bank.content
    assert client.get(darlehen).json() == []
    als("D")
    assert client.get(detail).status_code == 404
    assert client.get("/objektaenderungen", params={"limit": 1}).json() == []
    als("B")
    assert client.get(detail).json()["eigene_offene_bestaetigungen"] == [b.id]
    assert _bestaetigen(client, offen, b, version="0" * 32).status_code == 409
    assert _bestaetigen(client, offen, b).json()["status"] == "offen"
    als("C")
    assert _bestaetigen(client, offen, c).json()["darlehen_id"] is None
    als("Admin")
    assert client.get(darlehen).json() == []

    als("A")
    wirksam = _bestaetigen(client, offen, a).json()
    assert wirksam["status"] == "wirksam" and wirksam["darlehen_id"] is not None
    assert wirksam["vorschlag"]["einheit_ids"] == ids
    assert _bestaetigen(client, offen, a).json() == wirksam
    als("Admin")
    assert client.post(route, json=payload).json()["darlehen_id"] == wirksam["darlehen_id"]
    bestand = client.get(darlehen).json()
    assert [(d["id"], d["einheit_ids"], d["ursprungsbetrag"]) for d in bestand] == [
        (wirksam["darlehen_id"], ids, 152847),
    ]
    assert b"Neuanlage eines Darlehens unbest" not in client.get(bankbericht).content


def test_neuanlage_veraltete_zuordnung_und_widerruf(client, db_session, tmp_path, monkeypatch):
    _ablage(tmp_path, monkeypatch)
    haus, fremd, a, b, _, _ = _bestand(db_session)
    als = _sitzungswechsel(client)
    beleg = _upload(client, haus.id, "protokoll", PDF)
    assert _freigabe(client, beleg, objektweiter_inhalt_geprueft=True).status_code == 201
    daten = {"immobilie_id": haus.id, "einheit_ids": [e.id for e in haus.einheiten],
             "kreditgeber": "TEST-Bank", "ursprungsbetrag": 100000}
    route = "/finanzierung/darlehen/vorschlaege"
    als("A")
    payload = {"beleg_id": beleg, "anfrage_id": str(uuid4()), "daten": daten, "eigentuemer_id": a.id}
    r = client.post(route, json=payload)
    assert r.status_code == 201, r.text
    widerrufen = r.json()
    assert client.post(f"/objektaenderungen/{widerrufen['id']}/widerrufen").status_code == 204
    assert client.post(route, json=payload).json()["status"] == "widerrufen"

    r = client.post(route, json=payload | {"anfrage_id": str(uuid4())})
    assert r.status_code == 201, r.text
    offen = r.json()
    db_session.get(Einheit, daten["einheit_ids"][0]).immobilie_id = fremd.id
    db_session.commit()
    als("B")
    detail = f"/objektaenderungen/{offen['id']}"
    assert client.get(detail).status_code == 404
    assert client.get("/objektaenderungen").json() == []
    r = _bestaetigen(client, offen, b)
    assert r.status_code == 409, r.text
    als("Admin")
    assert client.get(detail).json()["status"] == "veraltet"
    assert client.get("/finanzierung/darlehen").json() == []

def test_erwerbswechsel_aendert_nur_den_belegten_bezug(client, db_session, tmp_path, monkeypatch):
    from reportlab import rl_config

    _ablage(tmp_path, monkeypatch)
    monkeypatch.setattr(rl_config, "pageCompression", 0)
    haus, fremd, a, b, c, _ = _bestand(db_session)
    als = _sitzungswechsel(client)
    beleg = _upload(client, haus.id, "protokoll", PDF)
    assert _freigabe(client, beleg, objektweiter_inhalt_geprueft=True).status_code == 201
    alt = Erwerb(datum=date.today(), kaufpreis=180000)
    ziel = Erwerb(datum=date.today(), kaufpreis=258931)
    anders = Erwerb(datum=date.today(), kaufpreis=15000)
    db_session.add_all([alt, ziel, anders])
    db_session.flush()
    darlehen = Darlehen(
        immobilie_id=haus.id, erwerb_id=alt.id, kreditgeber="TEST-Kreditgeber",
        ursprungsbetrag=245000, zinssatz=3.4, einheiten=list(haus.einheiten),
    )
    db_session.add(darlehen)
    db_session.flush()
    kosten = ErwerbNebenkosten(
        erwerb_id=alt.id, darlehen_id=darlehen.id, art="notar_grundschuld", betrag=1250, steuer="finanzierung",
    )
    db_session.add(kosten)
    haus.einheiten[0].erwerb_id = ziel.id
    fremd.einheiten[0].erwerb_id = anders.id
    db_session.commit()

    darlehenspfad = f"/finanzierung/darlehen/{darlehen.id}"
    vorschlag = darlehenspfad + "/aenderungen"
    payload = {"beleg_id": beleg, "daten": {"erwerb_id": ziel.id}}
    assert client.post(vorschlag, json=payload).status_code == 422  # Der Zielerwerb deckt erst eine Einheit.
    assert client.post(vorschlag, json=payload | {"daten": {"erwerb_id": anders.id}}).status_code == 422
    ids = [e.id for e in haus.einheiten]
    erwerbspfad = f"/erwerbe/{ziel.id}"
    assert client.patch(erwerbspfad, json={"einheit_ids": ids + [fremd.einheiten[0].id]}).status_code == 200
    assert client.post(vorschlag, json=payload).status_code == 422
    assert client.patch(erwerbspfad, json={"einheit_ids": ids}).status_code == 200
    assert client.patch(darlehenspfad, json={"erwerb_id": ziel.id}).status_code == 409
    assert client.post(vorschlag, json=payload | {"daten": payload["daten"] | {"rate": 950}}).status_code == 422
    als("B")
    assert client.post(vorschlag, json=payload | {"eigentuemer_id": b.id}).status_code == 403
    als("A")
    r = client.post(vorschlag, json=payload | {"eigentuemer_id": a.id})
    assert r.status_code == 201, r.text
    offen = r.json()
    detail = f"/objektaenderungen/{offen['id']}"
    assert offen["vorschlag"] == {"erwerb_id": ziel.id} and offen["bisher"] is None

    als("D")
    assert client.get(detail).status_code == 404
    assert client.get("/objektaenderungen").json() == []
    als("Admin")
    assert client.get(detail).json()["bisher"] == {"erwerb_id": alt.id}
    assert client.post(vorschlag, json=payload | {"daten": {"rate": 950}}).status_code == 409
    vorher = client.get(darlehenspfad).json()
    bericht = f"/reports/immobilien/{haus.id}/bank"
    assert b"Darlehenszuordnung unbest" in client.get(bericht).content
    als("B")
    assert client.get(detail).json()["eigene_offene_bestaetigungen"] == [b.id]
    assert _bestaetigen(client, offen, b).json()["status"] == "offen"
    als("Admin")
    assert client.get(darlehenspfad).json() == vorher

    als("C")
    r = _bestaetigen(client, offen, c)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "wirksam"
    assert _bestaetigen(client, offen, c).json() == r.json()
    als("Admin")
    assert client.get(darlehenspfad).json() == vorher | {"erwerb_id": ziel.id}
    db_session.refresh(kosten)
    assert (kosten.erwerb_id, kosten.darlehen_id) == (alt.id, darlehen.id)
    assert b"Darlehenszuordnung unbest" not in client.get(bericht).content
    assert client.patch(erwerbspfad, json={"einheit_ids": ids + [fremd.einheiten[0].id]}).status_code == 200
    als("C")
    assert client.get(detail).status_code == 404
    assert _bestaetigen(client, offen, c).status_code == 403


def test_erwerbswechsel_veraltet_bei_geaendertem_zielerwerb(client, db_session, tmp_path, monkeypatch):
    _ablage(tmp_path, monkeypatch)
    haus, fremd, _, b, _, _ = _bestand(db_session)
    als = _sitzungswechsel(client)
    beleg = _upload(client, haus.id, "protokoll", PDF)
    assert _freigabe(client, beleg, objektweiter_inhalt_geprueft=True).status_code == 201
    ziel = Erwerb(datum=date.today(), kaufpreis=285000, einheiten=list(haus.einheiten))
    darlehen = Darlehen(immobilie_id=haus.id, kreditgeber="TEST-Bank", ursprungsbetrag=100000,
                        einheiten=list(haus.einheiten))
    db_session.add_all([ziel, darlehen])
    db_session.commit()
    darlehenspfad = f"/finanzierung/darlehen/{darlehen.id}"
    payload = {"beleg_id": beleg, "daten": {"erwerb_id": ziel.id}}
    erwerbspfad = f"/erwerbe/{ziel.id}"

    r = client.post(darlehenspfad + "/aenderungen", json=payload)
    assert r.status_code == 201, r.text
    assert client.patch(erwerbspfad, json={"kaufpreis": 310000}).status_code == 200
    als("B")
    assert _bestaetigen(client, r.json(), b).status_code == 409
    als("Admin")
    assert client.get(f"/objektaenderungen/{r.json()['id']}").json()["status"] == "veraltet"
    assert client.get(darlehenspfad).json()["erwerb_id"] is None

    r = client.post(darlehenspfad + "/aenderungen", json=payload)
    assert r.status_code == 201, r.text
    assert client.patch(erwerbspfad, json={
        "einheit_ids": [e.id for e in haus.einheiten] + [fremd.einheiten[0].id],
    }).status_code == 200
    als("B")
    assert client.get(f"/objektaenderungen/{r.json()['id']}").status_code == 404
    assert client.get("/objektaenderungen").json() == []
    assert _bestaetigen(client, r.json(), b).status_code == 409
    als("Admin")
    assert client.get(f"/objektaenderungen/{r.json()['id']}").json()["status"] == "veraltet"
    assert client.get(darlehenspfad).json()["erwerb_id"] is None


@pytest.mark.parametrize("mit_tranchen", [False, True])
def test_belegte_darlehensabloesung_beendet_den_plan_und_erhaelt_ist_daten(
    client, db_session, tmp_path, monkeypatch, mit_tranchen,
):
    from reportlab import rl_config

    from app.services import darlehensplan

    _ablage(tmp_path, monkeypatch)
    monkeypatch.setattr(rl_config, "pageCompression", 0)
    haus, _, a, b, c, d = _bestand(db_session)
    als = _sitzungswechsel(client)
    beleg = _upload(client, haus.id, "protokoll", PDF)
    assert _freigabe(client, beleg, objektweiter_inhalt_geprueft=True).status_code == 201
    heute = date.today()
    ablosetag = heute - timedelta(days=50)
    vorher = ablosetag - timedelta(days=1)
    start = ablosetag - timedelta(days=200)
    darlehen = Darlehen(immobilie_id=haus.id, kreditgeber="TEST-Bank", ursprungsbetrag=100000,
                        einheiten=list(haus.einheiten), laufzeit_beginn=start, art="annuitaet",
                        zinssatz=3.5, rate=730, end_zinsbindung=heute + timedelta(days=365))
    db_session.add(darlehen)
    if mit_tranchen:
        db_session.add_all([
            Auszahlung(darlehen=darlehen, datum=start, betrag=60000),
            Auszahlung(darlehen=darlehen, datum=start + timedelta(days=40), betrag=40000),
        ])
    db_session.commit()
    pfad = f"/finanzierung/darlehen/{darlehen.id}"
    route = pfad + "/aenderungen"
    planpfad = pfad + "/plan"
    bericht = f"/reports/immobilien/{haus.id}/bank"
    altplan = client.get(planpfad).json()
    historische_restschuld = darlehensplan.restschuld_zum(darlehen, vorher)
    assert historische_restschuld > 0
    assert altplan["zeilen"][-1]["datum"] > ablosetag.isoformat()

    bankdaten = [
        {"datum": vorher.isoformat(), "rate": 730, "restschuld": 92000},
        {"datum": heute.isoformat(), "rate": 730, "restschuld": 91270},
    ]
    assert client.put(pfad + "/bankplan", json=bankdaten).status_code == 200
    bankplan_vorher = client.get(pfad + "/bankplan").json()
    ist_route = pfad + "/ist-zahlungen"
    ist = client.post(ist_route, json={"datum": start.isoformat(), "betrag": 140, "zinsen": 70, "tilgung": 70})
    assert ist.status_code == 201, ist.text
    zinsen = client.post(pfad + "/zinsen", json={"von": start.isoformat(), "bis": vorher.isoformat()})
    assert zinsen.status_code == 201 and zinsen.json()["angelegt"] > 0
    ist_vorher = client.get(ist_route).json()
    kosten_vorher = client.get(pfad + "/zinsen", params={"von": start.isoformat(), "bis": vorher.isoformat()}).json()

    datum = ablosetag.isoformat()
    payload = {"beleg_id": beleg, "daten": {"abgeloest_am": datum}}
    for ungueltig in (heute + timedelta(days=1), start - timedelta(days=1)):
        assert client.post(route, json=payload | {"daten": {"abgeloest_am": ungueltig.isoformat()}}).status_code == 422
    assert client.patch(pfad, json=payload["daten"]).status_code == 422
    assert client.delete(pfad).status_code == 409
    als("B")
    assert client.post(route, json=payload | {"eigentuemer_id": b.id}).status_code == 403
    als("Admin")
    r = client.post(route, json=payload)
    assert r.status_code == 201, r.text
    offen = r.json()
    detail = f"/objektaenderungen/{offen['id']}"
    assert offen["vorschlag"] == {"abgeloest_am": datum} and offen["bisher"] is None
    assert offen["status"] == "offen" and offen["erforderliche_bestaetigungen"] == 3
    assert b"Darlehensabl" in client.get(bericht).content and b"unbest" in client.get(bericht).content
    assert client.get(pfad).json()["abgeloest_am"] is None
    assert client.post(route, json=payload | {"daten": {"rate": 750}}).status_code == 409

    eigener_abruf = f"/finanzierung/eigene-darlehen/{darlehen.id}"
    als("D")
    assert client.get(detail).status_code == 404
    assert _bestaetigen(client, offen, d).status_code == 403
    als("A")
    assert client.get(eigener_abruf).json()["rate_basis"] == "730.00"
    assert _bestaetigen(client, offen, a).json()["status"] == "offen"
    als("B")
    assert _bestaetigen(client, offen, b, version="0" * 32).status_code == 409
    assert _bestaetigen(client, offen, b).json()["status"] == "offen"
    als("Admin")
    assert client.get(pfad).json()["restschuld_aktuell"] > 0
    als("C")
    r = _bestaetigen(client, offen, c)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "wirksam"
    assert _bestaetigen(client, offen, c).json() == r.json()
    als("A")
    assert client.get(eigener_abruf).status_code == 404

    als("Admin")
    ergebnis = client.get(pfad).json()
    assert ergebnis["abgeloest_am"] == datum
    assert ergebnis["restschuld_aktuell"] == 0 and ergebnis["rate_aktuell"] is None
    assert client.get(pfad + "/bankplan").json() == bankplan_vorher
    assert client.get(ist_route).json() == ist_vorher
    assert client.get(pfad + "/zinsen", params={"von": start.isoformat(), "bis": vorher.isoformat()}).json() == kosten_vorher
    assert client.get(pfad + "/zinsen", params={"von": datum, "bis": heute.isoformat()}).json() == []
    assert client.post(pfad + "/zinsen", json={"von": datum, "bis": heute.isoformat()}).json()["angelegt"] == 0
    plan = client.get(planpfad).json()
    assert plan["zeilen"] == [z for z in altplan["zeilen"] if z["datum"] < datum]
    assert plan["getilgt_am"] == datum and plan["restschuld_heute"] == 0
    assert plan["restschuld_zinsbindungsende"] == 0
    assert client.patch(pfad, json={"rate": 950}).status_code == 409
    assert client.delete(pfad).status_code == 409
    assert client.post(route, json=payload).status_code == 409
    folgezahlung = client.post(ist_route, json={"datum": datum, "betrag": 730})
    assert folgezahlung.status_code == 201 and folgezahlung.json()["plan_rate"] is None
    assert client.patch(f"/finanzierung/ist-zahlungen/{folgezahlung.json()['id']}",
                        json={"aus_plan": True}).status_code == 422
    pdf = client.get(bericht).content
    assert b"Darlehensabl" not in pdf and b"Abgel" in pdf
    db_session.refresh(darlehen)
    assert darlehensplan.restschuld_zum(darlehen, vorher) == historische_restschuld


def test_auszahlungen_erst_nach_bestaetigung_und_mit_belegtem_historischem_stand(client, db_session, tmp_path, monkeypatch):
    from reportlab import rl_config

    _ablage(tmp_path, monkeypatch)
    monkeypatch.setattr(rl_config, "pageCompression", 0)
    haus, fremd, a, b, c, _ = _bestand(db_session)
    heute = date.today()
    frueher = heute - timedelta(days=2)
    db_session.add(EigentumsAnteil(einheit_id=haus.einheiten[0].id, eigentuemer_id=b.id,
                                   zaehler=1, nenner=3, gueltig_ab=frueher))
    darlehen = Darlehen(immobilie_id=haus.id, kreditgeber="TEST-Bank", ursprungsbetrag=100000,
                        einheiten=list(haus.einheiten), laufzeit_beginn=heute - timedelta(days=10),
                        erste_rate_am=heute + timedelta(days=10), art="annuitaet", zinssatz=4, rate=800)
    anderes = Darlehen(immobilie_id=fremd.id, kreditgeber="TEST-Andere-Bank", ursprungsbetrag=100000)
    spaetes_darlehen = Darlehen(immobilie_id=haus.id, kreditgeber="TEST-Spätere-Bank", ursprungsbetrag=100000,
                               einheiten=list(haus.einheiten), laufzeit_beginn=heute)
    db_session.add_all([darlehen, anderes, spaetes_darlehen])
    db_session.commit()
    als = _sitzungswechsel(client)
    beleg = _upload(client, haus.id, "protokoll", PDF)
    assert _freigabe(client, beleg, objektweiter_inhalt_geprueft=True).status_code == 201
    pfad = f"/finanzierung/darlehen/{darlehen.id}"
    liste, route, plan = pfad + "/auszahlungen", pfad + "/aenderungen", pfad + "/plan"
    bericht = f"/reports/immobilien/{haus.id}/bank"
    valuta = frueher.isoformat()
    alt = {"datum": valuta, "betrag": 20000, "notiz": "TEST-interner-Vermerk"}
    spaeter = {"datum": (heute + timedelta(days=2)).isoformat(), "betrag": 15000}
    assert client.post(liste, json={**alt, "darlehen_id": darlehen.id}).status_code == 409
    altplan = client.get(plan).json()
    assert altplan["restschuld_heute"] == 100000
    vorschlag = {"beleg_id": beleg, "daten": {"auszahlungen": [alt, spaeter]}}
    assert client.post(route, json=vorschlag | {"beleg_id": 9999}).status_code == 422
    assert client.post(route, json={"beleg_id": beleg, "daten": {"auszahlungen": [alt | {"betrag": 100000.01}]}}).status_code == 422
    neu = client.post(route, json=vorschlag)
    assert neu.status_code == 201 and neu.json()["status"] == "offen"
    aenderung = neu.json()
    assert client.get(plan).json() == altplan
    pdf = client.get(bericht).content
    assert b"Darlehensauszahlungen unbest" in pdf
    assert b"100.000,00" in pdf and b"20.000,00" not in pdf

    als("D")
    assert client.get(liste).status_code == client.get("/finanzierung/darlehen/999999/auszahlungen").status_code == 404
    assert client.post(liste, json={**alt, "darlehen_id": darlehen.id}).status_code == 403
    als("A")
    assert client.get(liste).json() == []
    assert client.get(pfad + "/zinsen/abweichungen").status_code == 403
    assert "TEST-interner-Vermerk" not in client.get(f"/objektaenderungen/{aenderung['id']}").text
    assert _bestaetigen(client, aenderung, a).json()["status"] == "offen"
    als("B")
    assert _bestaetigen(client, aenderung, b).json()["status"] == "offen"
    als("C")
    assert client.get(liste).status_code == 404
    historische_bestaetigung = security.utc_now() - timedelta(days=1)
    with monkeypatch.context() as m:
        m.setattr(security, "utc_now", lambda: historische_bestaetigung)
        assert _bestaetigen(client, aenderung, c).json()["status"] == "wirksam"

    als("Admin")
    bestaetigt = client.get(liste).json()
    auszahlung_id = bestaetigt[0]["id"]
    assert bestaetigt[0]["notiz"] == alt["notiz"]
    assert client.get(plan).json()["restschuld_heute"] == 20000
    pdf = client.get(bericht).content
    assert b"Darlehensauszahlungen unbest" not in pdf and b"20.000,00" in pdf
    kindpfad = f"/finanzierung/auszahlungen/{auszahlung_id}"
    assert client.patch(kindpfad, json={"betrag": 25000}).status_code == 409
    assert client.delete(kindpfad).status_code == 409
    assert client.patch("/finanzierung/auszahlungen/999999", json={"betrag": 23000}).status_code == 404

    for anteil in db_session.query(EigentumsAnteil).filter_by(eigentuemer_id=b.id):
        anteil.gueltig_bis = heute - timedelta(days=1)
    db_session.commit()
    als("A")
    assert client.get(liste).json() == [{"datum": valuta, "betrag": "20000.00"}]
    assert client.get(f"/finanzierung/darlehen/{anderes.id}/auszahlungen").status_code == 404
    assert client.patch(kindpfad, json={"betrag": 25000}).status_code == 403
    assert client.delete(kindpfad).status_code == 403
    optionen = client.get(f"/immobilien/{haus.id}/aenderungsoptionen").json()
    assert optionen["darlehen"][0]["auszahlungen"] == [{"id": auszahlung_id, "datum": valuta, "betrag": 20000.0, "notiz": None}]
    neu = client.post(route, json={"beleg_id": beleg, "eigentuemer_id": a.id, "daten": {
        "auszahlungen": [{"id": auszahlung_id, "datum": valuta, "betrag": 25000}],
    }})
    assert neu.status_code == 201 and neu.json()["status"] == "offen"
    assert client.get(liste).json()[0]["betrag"] == "20000.00"
    als("C")
    assert _bestaetigen(client, neu.json(), c).json()["status"] == "wirksam"
    als("A")
    assert client.get(liste).json() == [{"datum": valuta, "betrag": "25000.00"}]
    als("B")
    assert client.get(liste).json() == [{"datum": valuta, "betrag": "20000.00"}]
    assert client.get(f"/finanzierung/darlehen/{spaetes_darlehen.id}/auszahlungen").status_code == 404
    als("Admin")
    assert client.get(plan).json()["restschuld_heute"] == 25000
    assert [zeile["betrag"] for zeile in client.get(liste).json()] == [25000, 15000]
    assert client.get(liste).json()[0]["notiz"] == alt["notiz"]


@pytest.mark.parametrize(("sammelerwerb", "teilzuordnung"), [(False, False), (True, False), (False, True), (True, True)])
def test_altdarlehen_erstzuordnung_erhaelt_erwerb_bankrate_und_plan_bis_bestaetigung(
    client, db_session, tmp_path, monkeypatch, sammelerwerb, teilzuordnung,
):
    from app.models_extensions import BankImportLauf, Bankkonto, BankUmsatz, BankZuordnung, DarlehensZahlung
    from app.reports.report_bank import beleihung_zeilen

    _ablage(tmp_path, monkeypatch)
    haus, fremd, a, b, c, _ = _bestand(db_session)
    heute = date.today()
    jetzt = security.utc_now()
    erwerb = Erwerb(datum=heute - timedelta(days=20), kaufpreis=150000)
    konto = Bankkonto(name="TEST-Bankkonto")
    db_session.add_all([erwerb, konto])
    db_session.flush()
    einheiten = sorted(e.id for e in haus.einheiten)
    for einheit in [*haus.einheiten, *(fremd.einheiten if sammelerwerb else [])]:
        einheit.erwerb_id = erwerb.id
    if teilzuordnung:
        weitere_einheit = Einheit(immobilie_id=haus.id, typ="Wohnung")
        db_session.add(weitere_einheit)
    auswahl = einheiten[:1] if teilzuordnung else einheiten
    darlehen = Darlehen(immobilie_id=haus.id, erwerb_id=erwerb.id, kreditgeber="TEST-Altdarlehen",
                        ursprungsbetrag=100000, laufzeit_beginn=heute - timedelta(days=10),
                        erste_rate_am=heute + timedelta(days=10), art="annuitaet", zinssatz=4, rate=800)
    lauf = BankImportLauf(bankkonto_id=konto.id, zeitpunkt=jetzt, sha256="0" * 64, groesse=1, profil_json="{}",
                         zeilen=1, importiert=1, dubletten=0, fehler=0, status="importiert")
    db_session.add_all([darlehen, lauf])
    db_session.flush()
    umsatz = BankUmsatz(bankkonto_id=konto.id, importlauf_id=lauf.id, quellzeile=1, buchungstag=heute,
                        betrag=-800, fingerprint="1" * 64, status="zugeordnet")
    db_session.add(umsatz)
    db_session.flush()
    zuordnung = BankZuordnung(bankumsatz_id=umsatz.id, darlehen_id=darlehen.id, ziel="darlehensrate", betrag=800, erstellt_am=jetzt)
    db_session.add(zuordnung)
    db_session.flush()
    rate = DarlehensZahlung(darlehen_id=darlehen.id, datum=heute, betrag=800, zinsen=300, tilgung=500, quelle="bank",
                            bank_zuordnung_id=zuordnung.id, aufteilung="manuell", erstellt_am=jetzt)
    db_session.add(rate)
    db_session.commit()

    als = _sitzungswechsel(client)
    pfad = f"/finanzierung/darlehen/{darlehen.id}"
    optionen = f"/immobilien/{haus.id}/aenderungsoptionen"
    kpis = "/finanzierung/kpis/einheiten"

    def beleihungsstand():
        antwort = client.get(kpis)
        assert antwort.status_code == 200
        daten = {z["einheit_id"]: (z["restschuld"], z["anteilig"]) for z in antwort.json()
                 if z["immobilie_id"] == haus.id}
        bericht = {z["einheit_id"]: (z["restschuld"], z["anteilig"])
                   for z in beleihung_zeilen(db_session, haus.id, heute)}
        assert bericht == daten
        return daten

    beleg = _upload(client, haus.id, "protokoll", PDF)
    assert _freigabe(client, beleg, objektweiter_inhalt_geprueft=True).status_code == 201
    assert client.get(pfad).json()["einheit_ids"] == []
    optionen_admin = client.get(optionen).json()
    assert [d["id"] for d in optionen_admin["altdarlehen"]] == [darlehen.id]
    assert [e["id"] for e in optionen_admin["altdarlehen"][0]["finanzierbare_einheiten"]] == einheiten
    assert optionen_admin["vollstaendiges_eigentum"] is not teilzuordnung
    assert client.delete(pfad).status_code == 409
    altplan = client.get(pfad + "/plan").json()
    altbeleihung = beleihungsstand()
    assert [altbeleihung[e] for e in einheiten] == [(50000, True), (50000, True)]
    alt_rate = client.get(pfad + "/ist-zahlungen").json()[0]
    ausz = {"datum": heute.isoformat(), "betrag": 30000, "notiz": "TEST-interne-Notiz"}
    daten = {"einheit_ids": auswahl, "auszahlungen": [ausz]}
    payload = {"beleg_id": beleg, "daten": daten}
    ungueltig = [[], auswahl + auswahl, [fremd.einheiten[0].id]]
    if teilzuordnung:
        ungueltig.append([weitere_einheit.id])
    for ids in ungueltig:
        assert client.post(pfad + "/aenderungen", json=payload | {"daten": daten | {"einheit_ids": ids}}).status_code == 422
    als("A")
    assert client.get(optionen).json()["altdarlehen"] == []
    assert client.get(kpis).status_code == 403
    assert client.post(pfad + "/aenderungen", json=payload | {"eigentuemer_id": a.id}).status_code == 403
    als("Admin")
    antwort = client.post(pfad + "/aenderungen", json=payload)
    assert antwort.status_code == 201, antwort.text
    vorschlag = antwort.json()
    assert vorschlag["status"] == "offen" and vorschlag["erforderliche_bestaetigungen"] == 3
    assert client.get(pfad + "/plan").json() == altplan
    assert beleihungsstand() == altbeleihung
    assert client.get(pfad).json()["einheit_ids"] == []
    assert client.get(pfad + "/auszahlungen").json() == []
    assert _bestaetigen(client, vorschlag, a).status_code == 403

    ansehen = f"/objektaenderungen/{vorschlag['id']}"
    als("D")
    assert client.get(ansehen).status_code == 404
    als("A")
    detail = client.get(ansehen)
    assert detail.status_code == 200, detail.text
    assert detail.json()["vorschlag"]["einheit_ids"] == auswahl
    assert detail.json()["vorschlag"]["auszahlungen"] == ([] if sammelerwerb else [ausz | {"id": None, "notiz": None}])
    assert client.get(pfad + "/auszahlungen").status_code == 404
    assert _bestaetigen(client, vorschlag, a).json()["status"] == "offen"
    als("B")
    # Eine bislang mitbetroffene Person bleibt an der Freigabe beteiligt. Ihr Konto sieht
    # die Beträge für eine ausschließlich andere Einheit dabei nicht.
    if teilzuordnung:
        assert client.get(ansehen).json()["vorschlag"]["auszahlungen"] == []
    assert _bestaetigen(client, vorschlag, b).json()["status"] == "offen"
    als("Admin")
    assert client.get(pfad + "/plan").json() == altplan
    assert beleihungsstand() == altbeleihung
    als("C")
    r = _bestaetigen(client, vorschlag, c)
    assert r.status_code == 200 and r.json()["status"] == "wirksam", r.text
    als("Admin")
    stand = client.get(pfad).json()
    assert (stand["id"], stand["erwerb_id"], stand["einheit_ids"]) == (darlehen.id, erwerb.id, auswahl)
    assert stand["auszahlungen_direkt_bearbeitbar"] is teilzuordnung
    assert client.get(pfad + "/plan").json()["restschuld_heute"] == 30000
    db_session.expire_all()
    neue_beleihung = beleihungsstand()
    soll = [(30000, False), (0, False)] if teilzuordnung else [(15000, True), (15000, True)]
    assert [neue_beleihung[e] for e in einheiten] == soll
    if teilzuordnung:
        assert neue_beleihung[weitere_einheit.id] == (0, False)
    ist = client.get(pfad + "/ist-zahlungen").json()[0]
    for feld in ("id", "darlehen_id", "datum", "betrag", "zinsen", "tilgung", "aufteilung", "quelle"):
        assert ist[feld] == alt_rate[feld]
    db_session.expire_all()
    assert rate.bank_zuordnung_id == zuordnung.id and zuordnung.status == "bestaetigt"
    als("A")
    assert client.get(ansehen).status_code == 200
    eigentuemer = client.get(pfad + "/auszahlungen")
    if sammelerwerb:
        assert eigentuemer.status_code == 404
    else:
        assert eigentuemer.json() == [{"datum": heute.isoformat(), "betrag": "30000.00"}]
    if teilzuordnung:
        als("B")
        assert client.get(pfad + "/auszahlungen").status_code == 404
        als("Admin")
        assert client.patch(pfad, json={"einheit_ids": einheiten[1:]}).status_code == 200
        als("A")
        assert client.get(ansehen).status_code == 404
        assert _bestaetigen(client, vorschlag, a).status_code == 403


def test_teilzuordnung_veraltet_wenn_erwerbseinheiten_wechseln(client, db_session, tmp_path, monkeypatch):
    _ablage(tmp_path, monkeypatch)
    haus, _, a, _, _, _ = _bestand(db_session)
    heute = date.today()
    erwerb = Erwerb(datum=heute, kaufpreis=150000)
    db_session.add(erwerb)
    db_session.flush()
    gewaehlt, andere = sorted(haus.einheiten, key=lambda e: e.id)
    gewaehlt.erwerb_id = andere.erwerb_id = erwerb.id
    darlehen = Darlehen(immobilie_id=haus.id, erwerb_id=erwerb.id, kreditgeber="TEST-Teilzuordnung", ursprungsbetrag=100000)
    db_session.add(darlehen)
    db_session.commit()
    als = _sitzungswechsel(client)
    beleg = _upload(client, haus.id, "protokoll", PDF)
    assert _freigabe(client, beleg, objektweiter_inhalt_geprueft=True).status_code == 201
    pfad = f"/finanzierung/darlehen/{darlehen.id}"
    r = client.post(pfad + "/aenderungen", json={
        "beleg_id": beleg, "daten": {"einheit_ids": [gewaehlt.id], "auszahlungen": [{"datum": heute.isoformat(), "betrag": 10000}]},
    })
    assert r.status_code == 201, r.text
    vorschlag = r.json()
    ansehen = f"/objektaenderungen/{vorschlag['id']}"
    als("A")
    assert client.get(ansehen).status_code == 200
    gewaehlt.erwerb_id = None
    db_session.commit()
    assert client.get(ansehen).status_code == 404
    assert _bestaetigen(client, vorschlag, a).status_code == 409
    als("Admin")
    assert client.get(ansehen).json()["status"] == "veraltet"
    assert client.get(pfad).json()["einheit_ids"] == []
    assert client.get(pfad + "/auszahlungen").json() == []


def test_belegwiderruf_verhindert_darlehensabloesung(
    client, db_session, tmp_path, monkeypatch,
):
    _ablage(tmp_path, monkeypatch)
    haus, _, _, b, _, _ = _bestand(db_session)
    als = _sitzungswechsel(client)
    darlehen = Darlehen(immobilie_id=haus.id, kreditgeber="TEST-Ablösung", ursprungsbetrag=100000,
                        restschuld=42000, einheiten=list(haus.einheiten))
    db_session.add(darlehen)
    db_session.commit()
    route = f"/finanzierung/darlehen/{darlehen.id}"
    beleg = _upload(client, haus.id, "protokoll", PDF)
    assert _freigabe(client, beleg, objektweiter_inhalt_geprueft=True).status_code == 201
    r = client.post(route + "/aenderungen", json={"beleg_id": beleg, "daten": {"abgeloest_am": date.today().isoformat()}})
    assert r.status_code == 201, r.text
    offen = r.json()
    assert client.post(f"/dokumente/{beleg}/freigabe/widerrufen").status_code == 204
    als("B")
    assert client.get(f"/objektaenderungen/{offen['id']}").status_code == 404
    assert _bestaetigen(client, offen, b).status_code == 409
    als("Admin")
    assert client.get(f"/objektaenderungen/{offen['id']}").json()["status"] == "veraltet"
    result = client.get(route).json()
    assert result["abgeloest_am"] is None and result["restschuld_aktuell"] == 42000


def test_originalbeleg_wiedervorlage_vor_eigentumsbeginn(client, db_session, tmp_path, monkeypatch):
    _ablage(tmp_path, monkeypatch)
    haus, _, a, b, c, d = _bestand(db_session)
    als = _sitzungswechsel(client)
    heute = date.today()
    belegtag = (heute - timedelta(days=90)).isoformat()
    erwerb = Erwerb(datum=heute - timedelta(days=2), kaufpreis=100000)
    andere_einheit = Einheit(immobilie_id=haus.id, typ="Wohnung", bezeichnung="TEST-Nicht finanziert")
    finanzierbare = list(haus.einheiten)
    db_session.add_all([erwerb, andere_einheit])
    db_session.flush()
    for einheit in finanzierbare:
        einheit.erwerb_id = erwerb.id
    darlehen = Darlehen(immobilie_id=haus.id, erwerb_id=erwerb.id, kreditgeber="TEST-Originalbeleg", ursprungsbetrag=100000)
    db_session.add_all([darlehen, EigentumsAnteil(einheit_id=andere_einheit.id, eigentuemer_id=d.id,
                                                 zaehler=1, nenner=1, gueltig_ab=heute)])
    db_session.commit()
    r = client.post("/dokumente", data={
        "objekt_typ": "immobilie", "objekt_id": haus.id, "kategorie": "darlehensvertrag", "dokument_datum": belegtag,
    }, files={"datei": ("TEST-Original.pdf", PDF, "application/pdf")})
    assert r.status_code == 201, r.text
    beleg = r.json()["id"]
    assert _freigabe(client, beleg, von=belegtag, bis=belegtag, objektweiter_inhalt_geprueft=True).status_code == 201
    pfad = f"/finanzierung/darlehen/{darlehen.id}"
    optionen = pfad + "/originalbelege?erstzuordnung=true"
    daten = {"einheit_ids": [finanzierbare[0].id], "auszahlungen": [{"datum": heute.isoformat(), "betrag": 15000}]}
    r = client.post(pfad + "/aenderungen", json={"beleg_id": beleg, "daten": daten})
    assert r.status_code == 201, r.text
    bisher = r.json()
    alt = f"/objektaenderungen/{bisher['id']}"
    assert {p["id"] for p in client.get(alt).json()["wiedervorlage_personen"]} == {a.id, b.id, c.id}
    v = client.get(optionen).json()
    assert [d["id"] for d in v["belege"]] == [beleg]
    personen = [p["id"] for p in v["personen"]]
    assert set(personen) == {a.id, b.id, c.id}
    freigabe = {"grundlage": "TEST-Freigabe für Bestätigende", "inhalt_geprueft": True, "personen": personen}
    wiedervorlage = {"version": bisher["version"], "originalbeleg": freigabe}
    datei = f"/dokumente/{beleg}/datei"
    als("A")
    assert client.get(alt).status_code == client.get(datei).status_code == 404
    assert client.get(optionen).status_code == 403
    assert client.post(alt + "/erneut-vorlegen", json=wiedervorlage).status_code == 403
    als("Admin")
    r = client.post(alt + "/erneut-vorlegen", json=wiedervorlage | {"originalbeleg": freigabe | {"personen": [a.id]}})
    assert r.status_code == 409
    assert client.get(alt).json()["status"] == "offen"
    r = client.post(alt + "/erneut-vorlegen", json=wiedervorlage)
    assert r.status_code == 201, r.text
    neu = r.json()
    assert neu["vorschlag"] == bisher["vorschlag"] and neu["version"] != bisher["version"]
    assert neu["beleg_id"] == beleg and neu["originalbeleg"] is True
    assert client.get(alt).json()["status"] == "widerrufen"
    assert client.get(pfad + "/auszahlungen").json() == []
    detail = f"/objektaenderungen/{neu['id']}"
    original = detail + "/originalbeleg"
    als("D")
    assert client.get(f"/immobilien/{haus.id}").status_code == 200
    assert client.get(original, params={"version": neu["version"]}).status_code == 404
    for konto, person in (("A", a), ("B", b), ("C", c)):
        als(konto)
        assert client.get(datei).status_code == 404
        assert client.get("/dokumente/eigene").json() == []
        assert [z["id"] for z in client.get("/objektaenderungen?nur_eigene_bestaetigungen=true").json()] == [neu["id"]]
        assert client.get(original, params={"version": bisher["version"]}).status_code == 404
        r = client.get(original, params={"version": neu["version"]})
        assert r.status_code == 200 and r.content == PDF and "no-store" in r.headers["Cache-Control"]
        r = _bestaetigen(client, neu, person)
        assert r.status_code == 200, r.text
    assert r.json()["status"] == "wirksam" and r.json()["beleg_id"] is None
    als("A")
    assert client.get(original, params={"version": neu["version"]}).status_code == 404
    assert client.get(detail).json()["beleg_id"] is None
    als("Admin")
    assert client.get(pfad + "/auszahlungen").json()[0]["betrag"] == 15000.0


def test_originalbeleg_verliert_zugriff_bei_geaendertem_beteiligtenkreis(client, db_session, tmp_path, monkeypatch):
    _ablage(tmp_path, monkeypatch)
    haus, _, a, b, c, _ = _bestand(db_session)
    als = _sitzungswechsel(client)
    darlehen = Darlehen(immobilie_id=haus.id, kreditgeber="TEST-Originalbeleg", ursprungsbetrag=100000,
                        einheiten=list(haus.einheiten))
    db_session.add(darlehen)
    db_session.commit()
    beleg = _upload(client, haus.id, "protokoll", PDF)
    pfad = f"/finanzierung/darlehen/{darlehen.id}/aenderungen"
    daten = {"beleg_id": beleg, "daten": {"auszahlungen": [{"datum": date.today().isoformat(), "betrag": 10000}]},
             "originalbeleg": {"grundlage": "TEST-Nachweis", "personen": [a.id, b.id, c.id], "inhalt_geprueft": True}}
    als("A")
    assert client.post(pfad, json=daten | {"eigentuemer_id": a.id}).status_code == 403
    als("Admin")
    r = client.post(pfad, json=daten)
    assert r.status_code == 201, r.text
    stand = r.json()
    assert client.post(pfad, json=daten).json()["id"] == stand["id"]
    url = f"/objektaenderungen/{stand['id']}/originalbeleg"
    als("A")
    assert client.get(url, params={"version": stand["version"]}).status_code == 200
    anteil = db_session.query(EigentumsAnteil).filter_by(eigentuemer_id=b.id).one()
    anteil.gueltig_bis = date.today() - timedelta(days=1)
    db_session.commit()
    assert client.get(url, params={"version": stand["version"]}).status_code == 404
    assert _bestaetigen(client, stand, a).status_code == 409
