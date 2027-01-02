"""Übergabeprotokolle: Vorschlag, Nachtragen, Abschließen, Vergleich mit dem Einzug, Frist und PDF (nur TEST-Daten)."""
from __future__ import annotations

from datetime import date

import pytest

from app import zeitbasis
from app.models_extensions import AuditEreignis
from tests.test_wohnungsgeber import _eigentum, _einheit, _mieter, _vertrag, objekt  # noqa: F401
from tests.test_zinsbescheinigung import _pdf_hat, _pdf_text

HEUTE = date(2027, 1, 20)
PNG = b"\x89PNG\r\n\x1a\n" + b"TEST" * 20


@pytest.fixture(autouse=True)
def _heute(monkeypatch):
    monkeypatch.setattr(zeitbasis, "heute", lambda: HEUTE)


@pytest.fixture()
def wohnung(client, objekt):  # noqa: F811
    return _einheit(client, objekt, bezeichnung="TEST-intern 7", nummer_im_haus="12", zimmeranzahl=3)


@pytest.fixture()
def vertrag(client, wohnung):
    _eigentum(client, wohnung, "TEST-Vermieterin", "TEST-Weg 2\n12345 TESTstadt\n0123 456")
    return _vertrag(client, wohnung, _mieter(client, "TEST-Becker"), _mieter(client, "TEST-Krüger"), enddatum="2027-01-31")


def _neu(client, vertrag_id, art="einzug"):
    r = client.post(f"/miete/vertraege/{vertrag_id}/uebergaben", json={"art": art})
    assert r.status_code == 201, r.text
    return r.json()


def _body(u, **felder):
    return {**{k: u[k] for k in ("termin_am", "termin_uhrzeit", "uebergeben_am", "unterschrift", "unterschrift_notiz", "notiz", "inhalt")}, **felder}


def _speichern(client, u, **felder):
    r = client.put(f"/miete/uebergaben/{u['id']}", json=_body(u, **felder))
    assert r.status_code == 200, r.text
    return r.json()


def _abschliessen(client, u, am, **felder):
    for r in u["inhalt"]["raeume"]:
        if r["status"] == "offen":
            r["status"] = "nichts_aufgefallen"
    _speichern(client, u, uebergeben_am=am, unterschrift="beide", **felder)
    r = client.post(f"/miete/uebergaben/{u['id']}/abschliessen")
    assert r.status_code == 200, r.text
    return r.json()


def _hochladen(client, vertrag_id, kategorie="foto", inhalt=PNG, typ="mietvertrag"):
    r = client.post("/dokumente", data={"objekt_typ": typ, "objekt_id": vertrag_id, "kategorie": kategorie},
                    files={"datei": ("TEST.png", inhalt, "image/png")})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _pdf(client, u, **params):
    r = client.get(f"/miete/uebergaben/{u['id']}/protokoll.pdf", params=params)
    assert r.status_code == 200, r.text
    assert r.content.startswith(b"%PDF")
    return _pdf_text(r.content)


def _raum(u, name):
    return next(r for r in u["inhalt"]["raeume"] if r["name"] == name)


def test_vorschlag_richtet_sich_nach_wohnung_und_mietern(client, vertrag):
    u = _neu(client, vertrag)
    d = u["inhalt"]
    assert [r["name"] for r in d["raeume"]] == ["Flur", "Wohnzimmer", "Schlafzimmer", "Zimmer 3", "Küche", "Bad"]
    assert "Rauchwarnmelder" in _raum(u, "Schlafzimmer")["pruefen"] and "Fugen" in _raum(u, "Bad")["pruefen"]
    assert d["mieter"] == ["TEST-Anna TEST-Becker", "TEST-Anna TEST-Krüger"]
    assert d["vermieter"] == "TEST-Vermieterin\nTEST-Weg 2\n12345 TESTstadt"
    assert d["mietsache"] == "TEST-Straße 1, 12345 TESTstadt, Wohnung 12"  # interne Bezeichnung bleibt draußen
    assert [z["bezeichnung"] for z in d["zaehler"]] == ["Strom", "Kaltwasser", "Warmwasser", "Heizung"]
    assert u["status"] == "entwurf" and u["vergleich"] is None


def test_stellplatz_und_weitere_einheit(client, objekt, wohnung):  # noqa: F811
    platz = _einheit(client, objekt, typ="Stellplatz", nummer_im_haus="4")
    v = _vertrag(client, wohnung, _mieter(client, "TEST-Becker"), weitere_einheit_ids=[platz])
    d = _neu(client, v)["inhalt"]
    assert [(r["name"], r["nutzung"]) for r in d["raeume"] if r["einheit_id"] == platz] == [("Stellplatz", "stellplatz")]
    assert [s["bezeichnung"] for s in d["schluessel"] if s["einheit_id"] == platz] == ["Schlüssel oder Handsender"]
    assert not [z for z in d["zaehler"] if z["einheit_id"] == platz]
    assert d["mietsache"].endswith("Wohnung 12, Stellplatz 4")
    assert len({r["id"] for r in d["raeume"]}) == len(d["raeume"])


def test_raeume_aus_dem_grundriss(client, vertrag, wohnung, db_session):
    from decimal import Decimal

    from app.models_grundriss import Grundriss
    db_session.add(Grundriss(einheit_id=wohnung, gueltig_ab=date(2020, 1, 1), format_version="1.0", wohnflaeche_berechnet=Decimal("50"),
                             modell={"geschosse": [{"raeume": [{"id": "a", "name": "TEST-Salon", "nutzung": "wohnen"},
                                                               {"id": "b", "name": "TEST-Balkon", "nutzung": "balkon"}]}]}))
    db_session.commit()
    assert [(r["name"], r["nutzung"]) for r in _neu(client, vertrag)["inhalt"]["raeume"]] == [("TEST-Salon", "wohnen"), ("TEST-Balkon", "balkon")]


def test_abschliessen_verlangt_angabe_zu_jedem_raum(client, vertrag):
    u = _neu(client, vertrag)
    abschliessen = f"/miete/uebergaben/{u['id']}/abschliessen"
    r = client.post(abschliessen)
    assert r.status_code == 422
    for text in ("Tag der Schlüsselübergabe", "unterschrieben", "Räume ohne Angabe: Flur, Wohnzimmer"):
        assert text in r.json()["detail"]
    for raum in u["inhalt"]["raeume"]:
        raum["status"] = "nichts_aufgefallen"
    _raum(u, "Bad")["status"] = "feststellung"
    u = _speichern(client, u, uebergeben_am="2027-01-21", unterschrift="verweigert")
    assert u["offen"] == ["Der Tag der Schlüsselübergabe liegt in der Zukunft.",
                          "Notieren, wer den Zustand bezeugen kann oder warum eine Unterschrift fehlt.", "Feststellung beschreiben: Bad."]
    _raum(u, "Bad")["feststellung"] = "TEST-Fuge dunkel"
    u = _speichern(client, u, uebergeben_am="2026-02-01", unterschrift_notiz="TEST-Zeugin war dabei")
    assert u["offen"] == []
    assert client.post(abschliessen).json()["status"] == "abgeschlossen"


def test_abgeschlossen_ist_gesperrt_und_nimmt_nachtraege(client, vertrag, db_session):
    u = _neu(client, vertrag)
    nachtraege = f"/miete/uebergaben/{u['id']}/nachtraege"
    assert client.post(nachtraege, json={"text": "zu früh"}).status_code == 409
    u = _abschliessen(client, u, "2026-02-01")
    assert client.put(f"/miete/uebergaben/{u['id']}", json=_body(u)).status_code == 409
    assert client.post(f"/miete/uebergaben/{u['id']}/abschliessen").status_code == 409
    assert client.get(f"/miete/uebergaben/{u['id']}/protokoll.pdf", params={"zum_ausfuellen": True}).status_code == 409
    u = client.post(nachtraege, json={"text": "TEST-Kellerschlüssel nachgereicht"}).json()
    assert [n["text"] for n in u["nachtraege"]] == ["TEST-Kellerschlüssel nachgereicht"]
    assert _pdf_hat(_pdf(client, u), "TEST-Kellerschlüssel nachgereicht")
    # Löschen nur mit Begründung; das Änderungsprotokoll behält den Inhalt. Solange gibt es keine Löschung des Vertrags.
    assert client.delete(f"/miete/vertraege/{vertrag}").status_code == 409
    assert client.delete(f"/miete/uebergaben/{u['id']}").status_code == 422
    assert client.delete(f"/miete/uebergaben/{u['id']}", params={"grund": "TEST falscher Vertrag"}).status_code == 204
    quellen = {e.quelle for e in db_session.query(AuditEreignis).filter_by(begruendung="TEST falscher Vertrag")}
    assert quellen == {"uebergaben", "uebergabe_nachtraege"}


def test_auszug_vergleicht_mit_dem_einzug(client, vertrag):
    ein = _neu(client, vertrag)
    bad, strom, haustuer = _raum(ein, "Bad"), ein["inhalt"]["zaehler"][0], ein["inhalt"]["schluessel"][0]
    bad.update(name="Bad oben", status="feststellung", waende="renovierungsbeduerftig", feststellung="TEST-Riss in einer Fliese.")
    strom.update(nummer="TEST-4711", stand="12.408")
    haustuer.update(anzahl=3)
    ein = _abschliessen(client, ein, "2026-02-01")
    assert any("VIII ZR 185/14" in h for h in ein["hinweise"])

    aus = _neu(client, vertrag, "auszug")
    assert aus["termin_am"] == "2027-01-31"
    neues_bad = _raum(aus, "Bad oben")
    assert (neues_bad["status"], neues_bad["waende"], neues_bad["feststellung"]) == ("offen", None, "")
    v = aus["vergleich"]
    assert v["uebergeben_am"] == "2026-02-01"
    assert v["raeume"][neues_bad["id"]] == "Wände renovierungsbedürftig. TEST-Riss in einer Fliese"
    assert "zaehler" not in v and v["schluessel"] == {"s1": "3"}
    assert aus["inhalt"]["zaehler"][0]["nummer"] == "TEST-4711" and aus["inhalt"]["zaehler"][0]["stand"] == ""
    # Der Zählerstand vom Einzug steht auch nicht im Ausdruck; die Nummer lässt sich dort korrigieren.
    text = _pdf(client, aus, zum_ausfuellen=True)
    assert _pdf_hat(text, "TEST-4711") and _pdf_hat(text, "Nummer, falls anders") and not _pdf_hat(text, "12.408")


def test_neuer_mieter_uebernimmt_raeume_und_zaehler_ohne_befunde(client, vertrag, wohnung):
    alt = _neu(client, vertrag, "auszug")
    _raum(alt, "Bad").update(name="TEST-Bad", status="feststellung", feststellung="TEST-Schaden")
    alt["inhalt"]["zaehler"][0].update(nummer="TEST-4711", stand="1", bemerkung="TEST-Becker liest ab")
    _abschliessen(client, alt, "2027-01-15")
    neu = _neu(client, _vertrag(client, wohnung, _mieter(client, "TEST-Neu"), startdatum="2027-02-01"))
    assert _raum(neu, "TEST-Bad")["feststellung"] == "" and neu["vergleich"] is None
    assert (neu["inhalt"]["zaehler"][0]["nummer"], neu["inhalt"]["zaehler"][0]["stand"]) == ("TEST-4711", "")
    assert "TEST-Becker" not in str(neu["inhalt"])


def test_frist_und_hinweise_beim_auszug(client, vertrag, monkeypatch):
    u = _neu(client, vertrag, "auszug")
    assert any("kein abgeschlossenes Einzugsprotokoll" in h for h in u["hinweise"])
    assert any("§ 9b HeizkostenV" in h for h in u["hinweise"])
    assert client.put(f"/miete/uebergaben/{u['id']}/frist", json={"erledigt": True}).status_code == 409
    u = _abschliessen(client, u, "2026-08-31")
    assert u["frist_bis"] == "2027-02-28"  # letzter Tag des kürzeren Monats
    assert any("Miete läuft in der Regel bis zum Vertragsende" in h for h in u["hinweise"])
    fristen = client.get("/miete/uebergabe-fristen").json()
    assert [(f["uebergabe_id"], f["frist_bis"], f["mieter"]) for f in fristen] == [
        (u["id"], "2027-02-28", "TEST-Anna TEST-Becker / TEST-Anna TEST-Krüger")]
    monkeypatch.setattr(zeitbasis, "heute", lambda: date(2027, 3, 1))
    assert client.get("/miete/uebergabe-fristen").json() == []
    monkeypatch.setattr(zeitbasis, "heute", lambda: date(2026, 12, 1))
    assert client.get("/miete/uebergabe-fristen").json() == []
    monkeypatch.setattr(zeitbasis, "heute", lambda: date(2027, 2, 28))
    assert len(client.get("/miete/uebergabe-fristen").json()) == 1
    u = client.put(f"/miete/uebergaben/{u['id']}/frist", json={"erledigt": True}).json()
    assert u["frist_erledigt_am"] == "2027-02-28" and not any("verjähren" in h for h in u["hinweise"])
    assert client.get("/miete/uebergabe-fristen").json() == []


def test_scan_und_fotos(client, vertrag, wohnung):
    u = _neu(client, vertrag)
    basis = f"/miete/uebergaben/{u['id']}"
    bad = _raum(u, "Bad")["id"]
    foto, scan = _hochladen(client, vertrag), _hochladen(client, vertrag, "protokoll", PNG + b"2")
    fremd = _hochladen(client, wohnung, inhalt=PNG + b"3", typ="einheit")
    assert client.post(f"{basis}/fotos", json={"dokument_id": fremd}).status_code == 422
    assert client.post(f"{basis}/fotos", json={"dokument_id": foto, "raum_id": "gibtsnicht"}).status_code == 422
    u = client.post(f"{basis}/fotos", json={"dokument_id": foto, "raum_id": bad}).json()
    assert [(f["dokument_id"], f["raum_id"]) for f in u["fotos"]] == [(foto, bad)]
    assert client.post(f"{basis}/fotos", json={"dokument_id": foto}).status_code == 409
    assert client.delete(f"/dokumente/{foto}").status_code == 409
    # Wird der Raum entfernt, bleibt das Foto als allgemeines Foto erhalten.
    u["inhalt"]["raeume"] = [r for r in u["inhalt"]["raeume"] if r["id"] != bad]
    u = _speichern(client, u)
    assert u["fotos"][0]["raum_id"] is None
    u = client.delete(f"{basis}/fotos/{u['fotos'][0]['id']}").json()
    assert u["fotos"] == [] and client.get(f"/dokumente/{foto}").json()["geloescht_am"]

    u = _abschliessen(client, u, "2026-02-01")
    assert any("noch nicht hinterlegt" in h for h in u["hinweise"])
    u = client.put(f"{basis}/scan", json={"dokument_id": scan}).json()
    assert u["protokoll_dokument_id"] == scan and u["hinweise"] == []
    assert client.put(f"{basis}/scan", json={"dokument_id": None}).status_code == 409
    assert client.delete(f"/dokumente/{scan}").status_code == 409


@pytest.mark.parametrize("fertig", [False, True])
def test_foto_umordnen_und_loeschen(client, vertrag, db_session, fertig):
    u = _neu(client, vertrag)
    bad, flur = _raum(u, "Bad")["id"], _raum(u, "Flur")["id"]
    if fertig:
        u = _abschliessen(client, u, "2026-02-01")
    foto, eigenes = _hochladen(client, vertrag), _hochladen(client, vertrag, inhalt=PNG + b"2")
    client.patch(f"/dokumente/{foto}", json={"beschreibung": "Übergabe zum Einzug, Bad"})
    client.patch(f"/dokumente/{eigenes}", json={"beschreibung": "TEST-Riss am Fenster"})
    fotos = f"/miete/uebergaben/{u['id']}/fotos"
    for dokument in (foto, eigenes):
        u = client.post(fotos, json={"dokument_id": dokument, "raum_id": bad}).json()
    erstes, zweites = (f"{fotos}/{f['id']}" for f in u["fotos"])

    assert client.put(erstes, json={"raum_id": "gibtsnicht"}).status_code == 422
    assert client.put(f"{fotos}/999", json={"raum_id": flur}).status_code == 404
    assert client.put(erstes, json={"raum_id": flur}).json()["fotos"][0]["raum_id"] == flur
    u = client.put(zweites, json={"raum_id": None}).json()
    assert [f["raum_id"] for f in u["fotos"]] == [flur, None]
    assert client.get(f"/dokumente/{foto}").json()["beschreibung"] == "Übergabe zum Einzug, Flur"
    assert client.get(f"/dokumente/{eigenes}").json()["beschreibung"] == "TEST-Riss am Fenster"

    if fertig:
        assert client.delete(erstes).status_code == 422
    u = client.delete(erstes, params={"grund": "TEST-falsches Bild"}).json()
    assert [f["dokument_id"] for f in u["fotos"]] == [eigenes]
    assert client.get(f"/dokumente/{foto}").json()["geloescht_am"]
    # Dieselbe Datei lässt sich danach wieder hochladen und zuordnen.
    assert client.post(fotos, json={"dokument_id": _hochladen(client, vertrag), "raum_id": bad}).status_code == 201
    aktionen = [e.aktion for e in db_session.query(AuditEreignis).filter_by(quelle="uebergabe_fotos").order_by(AuditEreignis.id)]
    assert aktionen == (["geaendert", "geaendert", "geloescht"] if fertig else [])


def test_altes_protokoll_nur_als_scan(client, vertrag):
    u = _neu(client, vertrag)
    u["inhalt"].update(raeume=[], schluessel=[], zaehler=[])
    u = _speichern(client, u, uebergeben_am="2026-02-01", unterschrift="beide")
    assert u["offen"] == ["Räume erfassen oder das unterschriebene Protokoll hinterlegen."]
    client.put(f"/miete/uebergaben/{u['id']}/scan", json={"dokument_id": _hochladen(client, vertrag, "protokoll")})
    u = client.post(f"/miete/uebergaben/{u['id']}/abschliessen").json()
    assert u["status"] == "abgeschlossen" and _pdf_hat(_pdf(client, u), "Abschrift")


def test_pdf_zum_ausfuellen_und_mit_angaben(client, vertrag):
    u = _neu(client, vertrag, "auszug")
    _raum(u, "Küche").update(status="feststellung", feststellung="TEST-Brandfleck")
    _raum(u, "Bad").update(status="nicht_besichtigt")
    u["inhalt"]["offene_punkte"] = [{"id": "p1", "was": "TEST-Schlüssel suchen", "wer": "Mieterin", "bis": "2027-01-31", "vereinbarung": True},
                                    {"id": "p2", "was": "TEST-Kostenvoranschlag"}]
    u["inhalt"] |= {"abweichende_ansichten": "TEST-Ansicht", "zurueckgelassen": "TEST-Sofa im Keller"}
    u = _speichern(client, u, notiz="TEST-intern geheim", termin_uhrzeit="14:00")
    leer, voll = _pdf(client, u, zum_ausfuellen=True), _pdf(client, u)
    for text in ("zum Auszug", "TEST-Becker", "nicht besichtigt", "stark abgenutzt", "Mietbeginn 01.02.2026", "ckgabetag", "nur Vermieterseite",
                 "Mietende 31.01.2027", "Weitere Anspr", "Noch zu kl", "Vereinbarungen", "noch nicht zur"):
        assert _pdf_hat(leer, text), text
    assert not _pdf_hat(leer, "TEST-Brandfleck") and not _pdf_hat(leer, "TEST-Ansicht") and not _pdf_hat(leer, "TEST-Sofa") and not _pdf_hat(leer, "Schaden vom Einzug") and not _pdf_hat(leer, "Abweichende Ansichten")
    for text in ("TEST-Brandfleck", "Nicht besichtigt", "TEST-Ansicht", "TEST-Sofa", "31.01.2027 14:00 Uhr, gemeinsam", "(Vermieter)"):
        assert _pdf_hat(voll, text), text
    for text in (leer, voll):  # Interne Notizen und Hinweise stehen nie im Protokoll.
        for intern in ("TEST-intern", "548", "HeizkostenV", "Kaution"):
            assert not _pdf_hat(text, intern), intern
    fertig = _pdf(client, _abschliessen(client, u, "2027-01-15"))
    assert _pdf_hat(fertig, "Abschrift der erfassten Angaben") and not _pdf_hat(fertig, "(Vermieter)")


def test_begehung_und_bedeutung_richten_sich_nach_art_und_teilnahme(client, vertrag):
    u = _neu(client, vertrag, "auszug")
    u = _speichern(client, u, termin_am=None, uebergeben_am="2027-01-15", unterschrift="nicht_erschienen", unterschrift_notiz="TEST")
    assert _pdf_hat(_pdf(client, u), "15.01.2027, nur eine Seite anwesend")
    ein = _pdf(client, _neu(client, vertrag), zum_ausfuellen=True)
    assert _pdf_hat(ein, "Keine Seite erkennt") and not _pdf_hat(ein, "vertragsgem") and not _pdf_hat(ein, "besenrein")


def test_hinweis_auf_fehlende_neue_anschrift(client, vertrag):
    u = _abschliessen(client, _neu(client, vertrag, "auszug"), "2027-01-15")
    assert any("neue Anschrift" in h for h in u["hinweise"])
    u = _neu(client, vertrag, "auszug")
    u["inhalt"]["neue_anschrift"] = "TEST-Platz 9, 12345 TESTstadt"
    assert not any("neue Anschrift" in h for h in _abschliessen(client, u, "2027-01-15")["hinweise"])


def test_schaden_vom_einzug_braucht_beim_auszug_eine_angabe(client, vertrag):
    ein = _neu(client, vertrag)
    _raum(ein, "Bad").update(status="feststellung", feststellung="TEST-Riss")
    _raum(ein, "Flur").update(status="nichts_aufgefallen", waende="gebraucht")
    ein["inhalt"]["schluessel"][0].update(anzahl=3)
    _abschliessen(client, ein, "2026-02-01")
    u = _neu(client, vertrag, "auszug")
    bad = _raum(u, "Bad")
    assert u["vergleich"]["vorschaeden"] == [bad["id"]]
    assert _pdf_hat(_pdf(client, u, zum_ausfuellen=True), "Schaden vom Einzug:")
    for r in u["inhalt"]["raeume"]:
        r["status"] = "nichts_aufgefallen"
    u["inhalt"]["schluessel"][0].update(anzahl=1)
    u = _speichern(client, u, uebergeben_am="2027-01-15", unterschrift="beide")
    assert u["offen"] == ["Angeben, was aus dem Schaden vom Einzug wurde: Bad."]
    assert any("fehlen Schlüssel: Haustür (2)" in h for h in u["hinweise"])
    assert client.post(f"/miete/uebergaben/{u['id']}/abschliessen").status_code == 422
    _raum(u, "Bad")["vorschaden"] = "verschlimmert"
    assert _speichern(client, u)["offen"] == ["Feststellung beschreiben: Bad."]
    _raum(u, "Bad")["vorschaden"] = "unveraendert"
    u = _speichern(client, u)
    assert u["offen"] == [] and _pdf_hat(_pdf(client, u), "Keine neuen Auff")
    fertig = _pdf(client, client.post(f"/miete/uebergaben/{u['id']}/abschliessen").json())
    assert not _pdf_hat(fertig, "Bedeutung dieses Protokolls")  # maßgeblich ist der Wortlaut des Originals


def test_hinweis_auf_schluessel_ohne_raum(client, vertrag):
    u = _neu(client, vertrag)
    assert any("fehlt ein Raum im Protokoll: Keller." in h for h in u["hinweise"])
    u["inhalt"]["raeume"].append({"id": "r9", "einheit_id": u["inhalt"]["raeume"][0]["einheit_id"], "name": "Kellerabteil 4"})
    assert not any("fehlt ein Raum" in h for h in _speichern(client, u)["hinweise"])


def test_ausdruck_haelt_lange_angaben_und_mehrere_einheiten_aus(client, objekt, wohnung):  # noqa: F811
    platz = _einheit(client, objekt, typ="Garage", nummer_im_haus="4")
    mieter = [_mieter(client, f"TEST-{'Lang' * 20}-{n}") for n in range(4)]
    u = _neu(client, _vertrag(client, wohnung, *mieter, weitere_einheit_ids=[platz]))
    u["inhalt"]["raeume"][0].update(name="TEST-Raum " * 19, pruefen="TEST-Stichwort, " * 100, status="feststellung", feststellung="TEST-Schaden " * 150)
    u = _abschliessen(client, u, "2026-02-01")
    aus = _neu(client, u["mietvertrag_id"], "auszug")
    assert _pdf_hat(_pdf(client, aus, zum_ausfuellen=True), "TEST-Schaden") and _pdf_hat(_pdf(client, aus), "TEST-Raum")


def test_eingaben_werden_geprueft(client, vertrag, objekt):  # noqa: F811
    u = _neu(client, vertrag)
    url = f"/miete/uebergaben/{u['id']}"
    fremd = _einheit(client, objekt)
    u["inhalt"]["raeume"][0]["einheit_id"] = fremd
    assert client.put(url, json=_body(u)).status_code == 422
    u = _neu(client, vertrag)
    u["inhalt"]["raeume"][1]["id"] = u["inhalt"]["raeume"][0]["id"]
    assert client.put(url, json=_body(u)).status_code == 422
    assert client.put(url, json=_body(_neu(client, vertrag), termin_uhrzeit="25:00")).status_code == 422
    assert client.post("/miete/vertraege/999/uebergaben", json={"art": "einzug"}).status_code == 404


def _altes_protokoll(client, vertrag_id):
    r = client.post(f"/miete/vertraege/{vertrag_id}/uebergaben", json={"art": "einzug", "nachgetragen": True})
    assert r.status_code == 201, r.text
    return r.json()


def test_altes_einzugsprotokoll_nachtragen_und_auszug_darauf_aufbauen(client, vertrag):
    auszug = _neu(client, vertrag, "auszug")  # schon vorbereitet, bevor das alte Protokoll gefunden wurde
    ein = _altes_protokoll(client, vertrag)
    assert ein["nachgetragen"] and ein["uebergeben_am"] == "2026-02-01" and ein["termin_am"] is None
    assert {r["status"] for r in ein["inhalt"]["raeume"]} == {"nicht_erwaehnt"}
    ein = _speichern(client, ein, unterschrift="beide")
    assert ein["offen"] == ["Das alte Protokoll hochladen oder den Zustand mindestens eines Raums übertragen."]
    client.put(f"/miete/uebergaben/{ein['id']}/scan", json={"dokument_id": _hochladen(client, vertrag, "protokoll")})
    _raum(ein, "Bad").update(name="TEST-Duschbad", status="feststellung", feststellung="TEST-Riss im Becken")
    ein["inhalt"]["zaehler"][0].update(nummer="TEST-1", stand="100")
    assert _speichern(client, ein)["offen"] == []
    assert client.post(f"/miete/uebergaben/{ein['id']}/abschliessen").status_code == 200

    hinweis = next(h for h in _speichern(client, auszug)["hinweise"] if "nennt außerdem" in h)
    assert "TEST-Duschbad." in hinweis
    neu = _neu(client, vertrag, "auszug")
    assert {r["status"] for r in neu["inhalt"]["raeume"]} == {"offen"} and not any("nennt außerdem" in h for h in neu["hinweise"])
    assert neu["vergleich"]["raeume"][_raum(neu, "TEST-Duschbad")["id"]] == "TEST-Riss im Becken"
    assert neu["vergleich"]["raeume"][_raum(neu, "Flur")["id"]] == "Im Protokoll nicht erwähnt"
    # „Nicht erwähnt“ ersetzt bei einem neuen Protokoll keine Besichtigung.
    _raum(neu, "Flur")["status"] = "nicht_erwaehnt"
    assert client.put(f"/miete/uebergaben/{neu['id']}", json=_body(neu)).status_code == 422


def test_zaehler_der_einheit_bestimmen_das_protokoll(client, vertrag, wohnung, objekt):  # noqa: F811
    url = f"/einheiten/{wohnung}/zaehler"
    d = client.get(url).json()
    assert d["zaehler"] is None and [z["bezeichnung"] for z in d["vorschlag"]] == ["Strom", "Kaltwasser", "Warmwasser", "Heizung"]
    liste = [{"bezeichnung": "Strom", "nummer": "", "ort": "TEST-Keller", "masseinheit": "kWh"},
             {"bezeichnung": "Heizkostenverteiler", "nummer": "", "ort": "Bad", "masseinheit": ""},
             {"bezeichnung": "Heizkostenverteiler", "nummer": "", "ort": "Küche", "masseinheit": ""}]
    assert client.put(url, json={"zaehler": liste}).json()["zaehler"] == liste

    ein = _neu(client, vertrag)
    felder = ("bezeichnung", "nummer", "ort", "masseinheit")
    assert [{f: z[f] for f in felder} for z in ein["inhalt"]["zaehler"]] == liste
    for z, (nummer, stand) in zip(ein["inhalt"]["zaehler"], [("", "100"), ("", "7"), ("", "9")]):
        z.update(nummer=nummer, stand=stand)
    ein["inhalt"]["zaehler"].append({**ein["inhalt"]["zaehler"][0], "id": "z9", "bezeichnung": "Gas", "nummer": "TEST-G1", "ort": "", "stand": "5"})
    _abschliessen(client, ein, "2026-02-01")
    d = client.get(url).json()  # Was das Protokoll zusätzlich kennt, wird nur vorgeschlagen.
    assert d["zaehler"] == liste and [z["nummer"] for z in d["vorschlag"]] == ["TEST-G1"] and d["protokoll_vom"] == "2026-02-01"

    # Fehlt in der Liste die Nummer, kommt sie aus dem Protokoll.
    client.put(url, json={"zaehler": [{**liste[0], "bezeichnung": "Gas", "ort": ""}]})
    aus = _neu(client, vertrag, "auszug")
    assert aus["inhalt"]["zaehler"][0]["nummer"] == "TEST-G1"

    liste[0]["nummer"] = "TEST-S1"  # Nummer erst nach dem Einzug hinterlegt
    client.put(url, json={"zaehler": liste})
    aus = _neu(client, vertrag, "auszug")
    assert _pdf_hat(_pdf(client, aus, zum_ausfuellen=True), "TEST-S1, TEST-Keller")

    client.put(url, json={"zaehler": []})  # ausdrücklich keine eigenen Zähler
    assert client.get(url).json()["zaehler"] == [] and _neu(client, vertrag, "auszug")["inhalt"]["zaehler"] == []
    assert client.get("/einheiten/999/zaehler").status_code == 404
    platz = _einheit(client, objekt, typ="Garage")
    client.put(f"/einheiten/{platz}/zaehler", json={"zaehler": liste[:1]})
    assert client.delete(f"/einheiten/{platz}").status_code == 204


def test_geaenderte_zaehlernummer_kommt_in_die_liste_der_einheit(client, vertrag, wohnung):
    url = f"/einheiten/{wohnung}/zaehler"
    zeile = {"bezeichnung": "Strom", "nummer": "TEST-1", "ort": "", "masseinheit": "kWh"}
    verteiler = [{"bezeichnung": "Heizkostenverteiler", "nummer": n, "ort": "", "masseinheit": ""} for n in ("TEST-7", "TEST-8")]
    client.put(url, json={"zaehler": [zeile, *verteiler]})
    alt = _altes_protokoll(client, vertrag)
    alt["inhalt"]["zaehler"][0].update(nummer="TEST-0", stand="1")
    _raum(alt, "Bad")["status"] = "nichts_aufgefallen"
    _abschliessen(client, alt, "2026-02-01")
    assert client.get(url).json()["zaehler"][0]["nummer"] == "TEST-1"  # Ein altes Protokoll sagt nichts über den heutigen Zähler.

    aus = _neu(client, vertrag, "auszug")
    assert aus["inhalt"]["zaehler"][0]["nummer"] == "TEST-1"
    aus["inhalt"]["zaehler"][0].update(nummer="TEST-2", stand="9")
    aus["inhalt"]["zaehler"][1].update(nummer="TEST-9")
    _abschliessen(client, aus, "2027-01-15")
    # Zwei gleich benannte Verteiler ohne Ort sind nicht eindeutig und bleiben, wie sie sind.
    assert client.get(url).json()["zaehler"] == [{**zeile, "nummer": "TEST-2"}, *verteiler]


def test_vertretung_und_zeugen(client, vertrag):
    u = _neu(client, vertrag, "auszug")
    assert u["inhalt"]["vertretung"] == "" and u["inhalt"]["zeugen"] == []
    leer = _pdf(client, u, zum_ausfuellen=True)
    assert _pdf_hat(leer, "in Vertretung:") and _pdf_hat(leer, "Zeuge oder Zeugin, falls dabei")
    u["inhalt"].update(vertretung="TEST-Verwalterin", zeugen=["TEST-Nachbar"])
    u = _speichern(client, u, unterschrift="verweigert", uebergeben_am="2027-01-15")
    assert not any("bezeugen" in o for o in u["offen"])
    for text in (_pdf(client, u, zum_ausfuellen=True), _pdf(client, u)):
        assert _pdf_hat(text, "TEST-Verwalterin") and _pdf_hat(text, "in Vertretung für TEST-Vermieterin (Vermieter)")
        assert _pdf_hat(text, "TEST-Nachbar (Zeuge oder Zeugin)") and not _pdf_hat(text, "falls dabei")
    fertig = _pdf(client, _abschliessen(client, u, "2027-01-15"))
    assert _pdf_hat(fertig, "TEST-Verwalterin") and _pdf_hat(fertig, "TEST-Nachbar")
    # Ein neues Protokoll übernimmt keine Namen aus dem letzten.
    assert "TEST-Nachbar" not in str(_neu(client, vertrag, "auszug")["inhalt"])
