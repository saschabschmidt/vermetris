"""Dokumentenablage (Plan-Schritt 2.6)."""
from datetime import date, timedelta
from pathlib import Path

import pytest

from app.models import Einheit, Immobilie, Mieter, Mietvertrag
from app.models_extensions import Dokument

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


@pytest.fixture()
def ablage(tmp_path, monkeypatch) -> Path:
    """Eigener, konfigurierter Ablageort je Test (wie eine NAS-Freigabe)."""
    ort = tmp_path / "nas"
    ort.mkdir()
    monkeypatch.setenv("VERMETRIS_DOCUMENTS_DIR", str(ort))
    return ort


@pytest.fixture()
def vertrag(db_session):
    immo = Immobilie(name="Mühlenstraße 21", adresse="M")
    db_session.add(immo)
    db_session.commit()
    e = Einheit(immobilie_id=immo.id, typ="Wohnung", bezeichnung="WE 12")
    m = Mieter(vorname="A.", nachname="TEST-Krüger")
    db_session.add_all([e, m])
    db_session.commit()
    v = Mietvertrag(einheit_id=e.id, mieter_id=m.id, startdatum=date(2026, 1, 1))
    db_session.add(v)
    db_session.commit()
    return v


def _hochladen(client, ziel_id, inhalt=PDF, name="Mietvertrag TEST-Krüger.pdf", typ="mietvertrag", **felder):
    daten = {"objekt_typ": typ, "objekt_id": str(ziel_id), "kategorie": "mietvertrag", **felder}
    return client.post("/dokumente", data=daten, files={"datei": (name, inhalt, "application/pdf")})


def test_pdf_hochladen_anzeigen_und_lesbar_abgelegt(client, ablage, vertrag):
    r = _hochladen(client, vertrag.id, dokument_datum="2026-01-01")
    assert r.status_code == 201, r.text
    dok = r.json()
    assert dok["mime_typ"] == "application/pdf"
    assert dok["groesse"] == len(PDF)
    # Ordnername ohne Personennamen, nur Vertrags-ID + Einheitsbezeichnung (DSGVO T-11)
    assert dok["pfad"] == f"vertraege/{vertrag.id}-we-12/2026-01-01_mietvertrag_mietvertrag-test-kruger.pdf"
    assert (ablage / dok["pfad"]).read_bytes() == PDF

    liste = client.get("/dokumente", params={"objekt_typ": "mietvertrag", "objekt_id": vertrag.id}).json()
    assert [d["id"] for d in liste] == [dok["id"]]

    datei = client.get(f"/dokumente/{dok['id']}/datei")
    assert datei.status_code == 200
    assert datei.content == PDF
    assert datei.headers["content-type"] == "application/pdf"
    assert datei.headers["content-disposition"].startswith("inline")
    assert client.get(f"/dokumente/{dok['id']}/datei", params={"download": True}).headers["content-disposition"].startswith("attachment")


def test_bild_erlaubt(client, ablage, vertrag):
    r = _hochladen(client, vertrag.id, inhalt=PNG, name="uebergabe.png", kategorie="protokoll")
    assert r.status_code == 201, r.text
    assert r.json()["mime_typ"] == "image/png"
    assert r.json()["pfad"].endswith("_protokoll_uebergabe.png")


def test_doppelte_datei_ergibt_hinweis(client, ablage, vertrag):
    assert _hochladen(client, vertrag.id).status_code == 201
    r = _hochladen(client, vertrag.id, name="nochmal.pdf")
    assert r.status_code == 409
    assert "bereits abgelegt" in r.json()["detail"]
    assert len(list((ablage / "vertraege").rglob("*.pdf"))) == 1


@pytest.mark.parametrize(
    "inhalt, status",
    [(b"MZ\x90\x00 kein pdf", 415), (b"", 422), (b"<html><script>alert(1)</script>", 415)],
)
def test_nur_pdf_und_bilder(client, ablage, vertrag, inhalt, status):
    r = _hochladen(client, vertrag.id, inhalt=inhalt, name="trick.pdf")
    assert r.status_code == status
    # Keine Reste im Ablageort
    assert not [p for p in ablage.rglob("*") if p.is_file()]


def test_zu_grosse_datei(client, ablage, vertrag, monkeypatch):
    monkeypatch.setattr("app.services.dokumente.MAX_DOCUMENT_BYTES", 10)
    assert _hochladen(client, vertrag.id).status_code == 413
    assert not [p for p in ablage.rglob("*") if p.is_file()]


def test_unbekanntes_ziel_und_kategorie(client, ablage, vertrag):
    assert _hochladen(client, 999).status_code == 404
    assert _hochladen(client, vertrag.id, typ="auto").status_code == 422
    assert _hochladen(client, vertrag.id, kategorie="geheim").status_code == 422


def test_nicht_erreichbarer_speicherort_ergibt_verstaendliche_meldung(client, tmp_path, monkeypatch, vertrag):
    fehlt = tmp_path / "nas-nicht-eingebunden"
    monkeypatch.setenv("VERMETRIS_DOCUMENTS_DIR", str(fehlt))
    status = client.get("/dokumente/ablage").json()
    assert status["verfuegbar"] is False and status["eigener_ort"] is True
    assert "existiert nicht" in status["meldung"]
    assert "pfad" not in status
    assert str(fehlt) not in status["meldung"]
    r = _hochladen(client, vertrag.id)
    assert r.status_code == 503
    assert "nicht erreichbar" in r.json()["detail"]
    assert str(fehlt) not in r.json()["detail"]
    # Ein eigener Ort wird nie automatisch angelegt
    assert not fehlt.exists()


def test_zweites_konfiguriertes_verzeichnis(client, tmp_path, monkeypatch, vertrag):
    erstes, zweites = tmp_path / "a", tmp_path / "b"
    erstes.mkdir()
    zweites.mkdir()
    monkeypatch.setenv("VERMETRIS_DOCUMENTS_DIR", str(erstes))
    assert _hochladen(client, vertrag.id).status_code == 201
    monkeypatch.setenv("VERMETRIS_DOCUMENTS_DIR", str(zweites))
    assert _hochladen(client, vertrag.id, inhalt=PNG, name="foto.png").status_code == 201
    assert len(list(erstes.rglob("*.pdf"))) == 1
    assert len(list(zweites.rglob("*.png"))) == 1


def test_loeschen_verschiebt_in_papierkorb_und_wiederherstellen(client, ablage, vertrag, db_session):
    dok = _hochladen(client, vertrag.id).json()
    assert client.delete(f"/dokumente/{dok['id']}").status_code == 204
    assert client.get("/dokumente", params={"objekt_typ": "mietvertrag", "objekt_id": vertrag.id}).json() == []
    papierkorb = client.get("/dokumente", params={"papierkorb": True}).json()
    assert [d["id"] for d in papierkorb] == [dok["id"]]
    assert papierkorb[0]["pfad"].startswith("_papierkorb/vertraege/")
    assert (ablage / papierkorb[0]["pfad"]).exists()
    assert not (ablage / dok["pfad"]).exists()

    # Gelöscht = dieselbe Datei darf erneut hochgeladen werden? Nein: erst wiederherstellen.
    wieder = client.post(f"/dokumente/{dok['id']}/wiederherstellen")
    assert wieder.status_code == 200
    assert wieder.json()["pfad"] == dok["pfad"]
    assert (ablage / dok["pfad"]).exists()


def test_pruefsumme_erkennt_stille_veraenderung(client, ablage, vertrag):
    dok = _hochladen(client, vertrag.id).json()
    assert client.post(f"/dokumente/{dok['id']}/pruefen").json()["unveraendert"] is True
    (ablage / dok["pfad"]).write_bytes(PDF + b"manipuliert")
    assert client.post(f"/dokumente/{dok['id']}/pruefen").json()["unveraendert"] is False


def test_fehlende_datei_ergibt_410(client, ablage, vertrag):
    dok = _hochladen(client, vertrag.id).json()
    (ablage / dok["pfad"]).unlink()
    r = client.get(f"/dokumente/{dok['id']}/datei")
    assert r.status_code == 410
    assert "fehlt" in r.json()["detail"]


def test_metadaten_aendern(client, ablage, vertrag):
    dok = _hochladen(client, vertrag.id).json()
    r = client.patch(f"/dokumente/{dok['id']}", json={"kategorie": "nachtrag", "beschreibung": "1. Nachtrag"})
    assert r.status_code == 200
    assert (r.json()["kategorie"], r.json()["beschreibung"]) == ("nachtrag", "1. Nachtrag")
    assert client.patch(f"/dokumente/{dok['id']}", json={"kategorie": "x"}).status_code == 422


def test_vertrag_mit_dokument_nicht_loeschbar(client, ablage, vertrag):
    _hochladen(client, vertrag.id)
    r = client.delete(f"/miete/vertraege/{vertrag.id}")
    assert r.status_code == 409
    assert "Dokument" in r.json()["detail"]


def test_kondition_verweist_auf_beleg(client, ablage, vertrag, db_session):
    dok = _hochladen(client, vertrag.id, kategorie="mieterhoehung", name="erhoehung.pdf").json()
    r = client.post("/miete/kondition", json={"mietvertrag_id": vertrag.id, "gueltig_ab": "2026-01-01", "kaltmiete": 600, "dokument_id": dok["id"]})
    assert r.status_code == 201, r.text
    assert r.json()["dokument_id"] == dok["id"]

    # Beleg eines anderen Ziels wird abgelehnt
    immo_id = db_session.query(Immobilie).first().id
    fremd = _hochladen(client, immo_id, typ="immobilie", inhalt=PNG, name="haus.png", kategorie="sonstiges").json()
    r = client.patch(f"/miete/konditionen/{r.json()['id']}", json={"dokument_id": fremd["id"]})
    assert r.status_code == 422
    assert "Beleg" in r.json()["detail"]


def test_dateiname_im_ablageort_bleibt_im_ablageort(client, ablage, vertrag, db_session):
    dok = _hochladen(client, vertrag.id).json()
    eintrag = db_session.get(Dokument, dok["id"])
    eintrag.pfad = "../../etc/passwd"
    db_session.commit()
    assert client.get(f"/dokumente/{dok['id']}/datei").status_code == 400


def test_eigentuemer_dokumente_datei_und_vorschau_haben_denselben_zeitbezug(auth_unangemeldet, ablage, vertrag, db_session):
    from io import BytesIO

    from PIL import Image

    from app import security
    from app.models_auth import BenutzerEigentuemer, Rolle
    from app.models_extensions import Eigentuemer, EigentumsAnteil
    from app.services import benutzer

    c, db = auth_unangemeldet, db_session
    heute = date.today()
    passwort = "TEST-Passwort-lang-genug-Dokumente"

    def anmelden(login, passwort=passwort):
        ergebnis = c.post("/auth/login", json={"benutzername": login, "passwort": passwort})
        assert ergebnis.status_code == 200
        return {"X-Vermetris-CSRF": ergebnis.json()["csrf_token"]}

    anderes_haus = Immobilie(name="TEST-Haus Stellplatz", adresse="TEST-Adresse Stellplatz")
    db.add(anderes_haus)
    db.flush()
    weitere = Einheit(immobilie_id=anderes_haus.id, typ="Stellplatz", bezeichnung="TEST-Stellplatz")
    person_a, person_b = Eigentuemer(name="TEST-Person A"), Eigentuemer(name="TEST-Person B")
    db.add_all([weitere, person_a, person_b, Rolle(schluessel="eigentuemer")])
    db.flush()
    for login, person in (("TEST-A", person_a), ("TEST-B", person_b)):
        konto = benutzer.anlegen(db, login, login, rolle="eigentuemer", passwort_hash=security.password_hash(passwort))
        db.add(BenutzerEigentuemer(benutzer_id=konto.id, eigentuemer_id=person.id, gueltig_ab=date.today()))
    db.add_all([
        EigentumsAnteil(einheit_id=vertrag.einheit_id, eigentuemer_id=person_a.id, zaehler=1, nenner=1,
                        gueltig_ab=date(2026, 1, 1), gueltig_bis=date(2026, 2, 28)),
        EigentumsAnteil(einheit_id=vertrag.einheit_id, eigentuemer_id=person_b.id, zaehler=1, nenner=1,
                        gueltig_ab=date(2026, 3, 1), gueltig_bis=heute - timedelta(days=1)),
        EigentumsAnteil(einheit_id=vertrag.einheit_id, eigentuemer_id=person_a.id, zaehler=1, nenner=1,
                        gueltig_ab=heute),
        EigentumsAnteil(einheit_id=weitere.id, eigentuemer_id=person_b.id, zaehler=1, nenner=1,
                        gueltig_ab=date(2026, 1, 1)),
    ])
    db.commit()

    admin_csrf = anmelden("TEST-Admin", "TEST-Passwort-lang-genug-Admin")
    c.headers.update(admin_csrf)
    puffer = BytesIO()
    Image.new("RGB", (128, 96), "green").save(puffer, format="PNG")
    bild = _hochladen(c, vertrag.id, inhalt=puffer.getvalue(), name="TEST-Bild.png", dokument_datum="2026-01-15")
    assert bild.status_code == 201, bild.text
    dok = bild.json()
    pfad = f"/dokumente/{dok['id']}"
    pdf = _hochladen(c, vertrag.id, name="TEST-Undatiert.pdf")
    assert pdf.status_code == 201
    neutral = {"von": "2026-01-01", "bis": "2026-01-31", "grundlage": "TEST-Inhaltszeitraum geprüft"}
    assert c.post(f"/dokumente/{pdf.json()['id']}/freigabe", json=neutral).status_code == 422
    assert c.post(f"{pfad}/freigabe", json={**neutral, "weitere_einheiten": [weitere.id]}).status_code == 201

    def kein_zugriff():
        assert c.get("/dokumente/eigene").json() == []
        assert c.get(f"/dokumente/eigene/{dok['id']}").status_code == 404
        assert c.get(pfad + "/datei").status_code == 404
        assert c.get(pfad + "/vorschau").status_code == 404

    anmelden("TEST-A")
    kein_zugriff()
    anmelden("TEST-B")
    kein_zugriff()

    admin_csrf = anmelden("TEST-Admin", "TEST-Passwort-lang-genug-Admin")
    c.headers.update(admin_csrf)
    assert c.post(f"{pfad}/freigabe", json=neutral).status_code == 201
    anmelden("TEST-A")
    eigenes = c.get(f"/dokumente/eigene/{dok['id']}")
    assert eigenes.status_code == 200, eigenes.text
    assert c.get("/dokumente/eigene").json() == [eigenes.json()]
    assert "pfad" not in eigenes.json() and "sha256" not in eigenes.json()
    assert c.get(pfad + "/datei").content == puffer.getvalue()
    assert c.get(pfad + "/datei").headers["Cache-Control"] == "no-store"
    assert c.get(pfad + "/vorschau").headers["content-type"] == "image/jpeg"
    dateipfad = ablage / dok["pfad"]
    dateipfad.write_bytes(puffer.getvalue() + b"TEST-geaendert")
    assert c.get(pfad + "/datei").status_code == 404
    assert c.get(pfad + "/vorschau").status_code == 404
    dateipfad.write_bytes(puffer.getvalue())

    # Auch ein nach Freigabe erweiterter Vertragsbezug bleibt geschützt.
    vertrag.weitere_einheiten.append(weitere)
    db.commit()
    csrf_a = anmelden("TEST-A")
    assert c.get(f"/einheiten/{vertrag.einheit_id}").status_code == 200
    assert c.get(f"/einheiten/{weitere.id}").status_code == 404
    assert c.patch(f"/miete/vertraege/{vertrag.id}", json={"weitere_einheit_ids": []}, headers=csrf_a).status_code == 403
    kein_zugriff()
    vertrag.weitere_einheiten.remove(weitere)
    db.commit()
    admin_csrf = anmelden("TEST-Admin", "TEST-Passwort-lang-genug-Admin")
    c.headers.update(admin_csrf)
    assert c.patch(pfad, json={"beschreibung": "TEST-Metadaten bearbeitet"}).status_code == 200
    assert c.get(pfad + "/datei").status_code == 200
    anmelden("TEST-A")
    kein_zugriff()


def test_mm4_mietvertrag_ordner_ohne_personennamen(client, ablage, db_session):
    """Datenschutz: Ordnername des Vertrags nur aus Vertrags-ID und Einheitsbezeichnung –
    kein Personenname im Pfad. Bestehende Dokumente behalten ihren gespeicherten Pfad."""
    immo = Immobilie(name="TEST-Haus MM4", adresse="TEST-Weg 1")
    db_session.add(immo)
    db_session.commit()
    e = Einheit(immobilie_id=immo.id, typ="Wohnung", bezeichnung="TEST-WE 9")
    m = Mieter(vorname="TEST", nachname="TEST-Becker")
    db_session.add_all([e, m])
    db_session.commit()
    v = Mietvertrag(einheit_id=e.id, mieter_id=m.id, startdatum=date(2026, 1, 1))
    db_session.add(v)
    db_session.commit()
    r = _hochladen(client, v.id, name="TEST-Beleg.pdf")
    assert r.status_code == 201, r.text
    pfad = r.json()["pfad"]
    assert pfad.startswith(f"vertraege/{v.id}-test-we-9/")
    assert "becker" not in pfad.lower()
    assert (ablage / pfad).read_bytes() == PDF
