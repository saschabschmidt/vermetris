"""Zinsbescheinigung für private Darlehen: Auswertung, Hinweise, PDF und Ablage.

Nur synthetische TEST-Daten.
"""
from __future__ import annotations

import base64
import re
import zlib

import pytest


@pytest.fixture()
def objekt(client):
    return client.post("/immobilien/", json={"name": "TEST-Zinsbescheinigung", "adresse": "TEST-Straße 1, 12345 TESTstadt"}).json()


@pytest.fixture()
def einheit(client, objekt):
    return client.post("/einheiten/", json={"immobilie_id": objekt["id"], "typ": "wohnung", "bezeichnung": "TEST-WE 1"}).json()


@pytest.fixture()
def eigentuemer(client):
    return client.post("/eigentum/eigentuemer", json={
        "name": "TEST-Eigentümer", "typ": "natuerliche_person", "kontakt": "TEST-Weg 2, 12345 TESTstadt",
    }).json()


@pytest.fixture()
def privat_darlehen(client, objekt, einheit, eigentuemer):
    d = client.post("/finanzierung/darlehen", json={
        "immobilie_id": objekt["id"], "kreditgeber": "TEST-Privatgeber", "kreditgeber_art": "privat",
        "glaeubiger_anschrift": "TEST-Gläubigerweg 3\n12345 TESTstadt", "vertragsdatum": "2025-06-01",
        "ursprungsbetrag": 50000, "zinssatz": 4.0, "art": "annuitaet", "rate": 500,
        "laufzeit_beginn": "2026-01-01", "zinsmethode": "30/360", "einheit_ids": [einheit["id"]],
    }).json()
    client.post("/eigentum/anteile", json={
        "eigentuemer_id": eigentuemer["id"], "einheit_ids": [einheit["id"]], "anteil": "1", "gueltig_ab": "2025-01-01",
    })
    return d


def _zahlung(client, darlehen_id, datum, betrag, zinsen=None, tilgung=None):
    return client.post(f"/finanzierung/darlehen/{darlehen_id}/ist-zahlungen", json={
        "datum": datum, "betrag": betrag, "zinsen": zinsen, "tilgung": tilgung,
    }).json()


def _pdf_text(pdf: bytes) -> str:
    """Text aus einem reportlab-PDF lesen (roh sowie aus Flate- und ASCII85+Flate-Streams)."""
    teile = [pdf]
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", pdf, re.S):
        daten = m.group(1)
        for dekodiert in (daten,):
            try:
                teile.append(zlib.decompress(dekodiert))
                break
            except zlib.error:
                try:
                    teile.append(zlib.decompress(base64.a85decode(dekodiert, adobe=True)))
                    break
                except Exception:
                    pass
    roh = b"\n".join(teile).decode("latin-1")
    texte = re.findall(r"\((?:[^()\\]|\\.)*\)", roh)

    def _unescape(s: str) -> str:
        s = re.sub(r"\\([0-7]{1,3})", lambda m: chr(int(m.group(1), 8)), s)
        return s.replace("\\(", "(").replace("\\)", ")").replace("\\\\", "\\")

    return "".join(_unescape(t[1:-1]) for t in texte)


def _pdf_hat(text: str, satz: str) -> bool:
    """Satz im PDF-Text finden; Leerzeichen im Satz matchen beliebige Wortabstände (Tj-Zerlegung)."""
    muster = r"\s*".join(re.escape(w) for w in satz.split())
    return re.search(muster, text) is not None


def test_zinsen_nach_zahlungsdatum(client, privat_darlehen):
    _zahlung(client, privat_darlehen["id"], "2025-12-31", 500, 300, 200)
    _zahlung(client, privat_darlehen["id"], "2026-01-02", 500, 250, 250)
    neu = client.get(f"/finanzierung/darlehen/{privat_darlehen['id']}/zinsbescheinigung", params={"jahr": 2026}).json()
    assert [z["datum"] for z in neu["zahlungen"]] == ["2026-01-02"]
    assert (neu["summe_zinsen"], neu["summe_tilgung"], neu["summe_zahlungen"]) == (250.0, 250.0, 500.0)
    alt = client.get(f"/finanzierung/darlehen/{privat_darlehen['id']}/zinsbescheinigung", params={"jahr": 2025}).json()
    assert (alt["summe_zinsen"], alt["summe_zahlungen"]) == (300.0, 500.0)


def test_auswertung_fakten_und_darlehensnehmer(client, privat_darlehen):
    v = client.get(f"/finanzierung/darlehen/{privat_darlehen['id']}/zinsbescheinigung", params={"jahr": 2026}).json()
    assert v["darlehensgeber"] == {"name": "TEST-Privatgeber", "anschrift": "TEST-Gläubigerweg 3\n12345 TESTstadt"}
    assert v["darlehensnehmer"]["name"] == "TEST-Eigentümer"
    assert v["darlehensnehmer"]["anschrift"] == "TEST-Weg 2, 12345 TESTstadt"
    assert v["darlehensnehmer"]["stichtag"] == "2026-12-31" and not v["darlehensnehmer"]["ueberschrieben"]
    assert v["objekt"]["name"] == "TEST-Zinsbescheinigung"
    assert v["vertragsdatum"] == "2025-06-01" and v["darlehensbetrag"] == 50000.0 and v["zinssatz"] == 4.0
    assert any("keine Zahlungen erfasst" in h for h in v["hinweise"])


def test_fehlende_aufteilung_hinweis_keine_schaetzung(client, privat_darlehen):
    _zahlung(client, privat_darlehen["id"], "2026-03-01", 500)
    v = client.get(f"/finanzierung/darlehen/{privat_darlehen['id']}/zinsbescheinigung", params={"jahr": 2026}).json()
    assert v["summe_zinsen"] == 0.0  # keine Schätzung
    assert any("1 Zahlungen ohne Aufteilung – Zinsen unvollständig" in h and "Aufteilung laut Plan übernehmen" in h
               for h in v["hinweise"])


def test_restschuld_stichtage(client, privat_darlehen):
    v = client.get(f"/finanzierung/darlehen/{privat_darlehen['id']}/zinsbescheinigung", params={"jahr": 2026}).json()
    assert v["restschuld_01_01"] == {"wert": 50000.0, "quelle": "laut Plan"}
    assert v["restschuld_31_12"]["quelle"] == "laut Plan"
    assert v["restschuld_31_12"]["wert"] < 50000.0
    assert v["plan_zinsen"] > 0


def test_restschuld_gepflegt_ohne_plan(client, objekt):
    d = client.post("/finanzierung/darlehen", json={
        "immobilie_id": objekt["id"], "kreditgeber": "TEST-Privatgeber 2", "kreditgeber_art": "privat",
        "ursprungsbetrag": 10000, "restschuld": 4321.50,
    }).json()
    v = client.get(f"/finanzierung/darlehen/{d['id']}/zinsbescheinigung", params={"jahr": 2026}).json()
    assert v["restschuld_01_01"] == {"wert": 4321.50, "quelle": "gepflegt"}
    assert v["restschuld_31_12"] == {"wert": 4321.50, "quelle": "gepflegt"}


def test_restschuld_jahresbeginn_vor_der_rate_am_neujahrstag(client, objekt, einheit):
    """Die Rate vom 01.01. steht in der Zahlungsliste; Anfangsstand minus Tilgung ergibt den Endstand."""
    d = client.post("/finanzierung/darlehen", json={
        "immobilie_id": objekt["id"], "kreditgeber": "TEST-Privatgeber 3", "kreditgeber_art": "privat",
        "ursprungsbetrag": 50000, "zinssatz": 4.0, "art": "annuitaet", "rate": 500, "laufzeit_beginn": "2025-01-01",
        "erste_rate_am": "2025-02-01", "zinsmethode": "30/360", "einheit_ids": [einheit["id"]],
    }).json()
    v = client.get(f"/finanzierung/darlehen/{d['id']}/zinsbescheinigung", params={"jahr": 2026}).json()
    tilgung_laut_plan = 12 * 500 - v["plan_zinsen"]
    assert v["restschuld_01_01"]["wert"] - v["restschuld_31_12"]["wert"] == pytest.approx(tilgung_laut_plan, abs=0.005)


def test_abweichung_ist_plan_zinsen_hinweis(client, privat_darlehen):
    _zahlung(client, privat_darlehen["id"], "2026-02-01", 500, 10, 490)
    v = client.get(f"/finanzierung/darlehen/{privat_darlehen['id']}/zinsbescheinigung", params={"jahr": 2026}).json()
    plan_text = f"{v['plan_zinsen']:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    assert any("weich" in h.lower() and "10,00" in h and plan_text in h for h in v["hinweise"])


def test_bankdarlehen_422(client, objekt):
    d = client.post("/finanzierung/darlehen", json={
        "immobilie_id": objekt["id"], "kreditgeber": "TEST-Bank", "ursprungsbetrag": 100000, "zinssatz": 3.0,
    }).json()
    assert d["kreditgeber_art"] == "bank"
    for suffix in ("", ".pdf"):
        r = client.get(f"/finanzierung/darlehen/{d['id']}/zinsbescheinigung{suffix}", params={"jahr": 2026})
        assert r.status_code == 422
    assert client.post(f"/finanzierung/darlehen/{d['id']}/zinsbescheinigung/ablegen", params={"jahr": 2026}).status_code == 422


def test_pdf_erzeugt_mit_zinssumme_und_hinweistext(client, privat_darlehen):
    _zahlung(client, privat_darlehen["id"], "2026-02-01", 500, 250, 250)
    _zahlung(client, privat_darlehen["id"], "2026-08-01", 500, 240, 260)
    r = client.get(f"/finanzierung/darlehen/{privat_darlehen['id']}/zinsbescheinigung.pdf", params={"jahr": 2026})
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/pdf")
    assert r.content[:4] == b"%PDF"
    text = _pdf_text(r.content)
    assert _pdf_hat(text, "Bescheinigung über gezahlte Darlehenszinsen 2026")
    assert _pdf_hat(text, "490,00")  # Zinssumme 250 + 240
    assert _pdf_hat(text, "Ein Steuerabzug (Kapitalertragsteuer, Solidaritätszuschlag, Kirchensteuer) wurde vom Darlehensnehmer nicht vorgenommen.")
    assert _pdf_hat(text, "TEST-Privatgeber") and _pdf_hat(text, "TEST-Eigentümer")


def _seiten(pdf: bytes) -> int:
    return len(re.findall(rb"/Type /Page\b", pdf))


def test_pdf_jahr_mit_monatlichen_raten_passt_auf_eine_seite(client, privat_darlehen):
    for monat in range(1, 13):
        _zahlung(client, privat_darlehen["id"], f"2026-{monat:02d}-01", 500, 150, 350)
    _zahlung(client, privat_darlehen["id"], "2026-12-15", 1000, 0, 1000)
    r = client.get(f"/finanzierung/darlehen/{privat_darlehen['id']}/zinsbescheinigung.pdf", params={"jahr": 2026})
    text = _pdf_text(r.content)
    assert _seiten(r.content) == 1 and _pdf_hat(text, "Seite 1 von 1")
    assert _pdf_hat(text, "15.12.2026") and _pdf_hat(text, "1.800,00") and _pdf_hat(text, "Unterschrift Darlehensnehmer")
    assert _pdf_hat(text, "4,00 % p. a.")


def test_pdf_viele_zahlungen_brechen_mit_unterschrift_um(client, privat_darlehen):
    for monat in range(1, 13):
        for tag in (1, 10, 20):
            _zahlung(client, privat_darlehen["id"], f"2026-{monat:02d}-{tag:02d}", 100, 10, 90)
    r = client.get(f"/finanzierung/darlehen/{privat_darlehen['id']}/zinsbescheinigung.pdf", params={"jahr": 2026})
    text = _pdf_text(r.content)
    assert _seiten(r.content) == 2
    assert text.count("20.12.2026") == 1 and _pdf_hat(text, "3.600,00") and _pdf_hat(text, "Unterschrift Darlehensnehmer")


def test_pdf_gepflegte_restschuld_ohne_stichtag(client, objekt):
    """Ohne Plan ist nicht bekannt, zu welchem Tag die Restschuld gilt; das PDF schreibt sie keinem Stichtag zu."""
    d = client.post("/finanzierung/darlehen", json={
        "immobilie_id": objekt["id"], "kreditgeber": "TEST-Privatgeber 2", "kreditgeber_art": "privat",
        "ursprungsbetrag": 10000, "restschuld": 4321.50,
    }).json()
    text = _pdf_text(client.get(f"/finanzierung/darlehen/{d['id']}/zinsbescheinigung.pdf", params={"jahr": 2026}).content)
    assert _pdf_hat(text, "Restschuld, zuletzt erfasst") and _pdf_hat(text, "4.321,50")
    assert not _pdf_hat(text, "Restschuld 31.12.2026")


def test_pdf_anschriften_mit_plz_und_ort_in_eigener_zeile(client, privat_darlehen):
    r = client.patch(f"/finanzierung/darlehen/{privat_darlehen['id']}", json={"glaeubiger_anschrift": "TEST-Gläubigerweg 3, 12345 TESTstadt"})
    assert r.status_code == 200, r.text
    text = _pdf_text(client.get(f"/finanzierung/darlehen/{privat_darlehen['id']}/zinsbescheinigung.pdf", params={"jahr": 2026}).content)
    assert _pdf_hat(text, "TEST-Gläubigerweg 3 12345 TESTstadt") and not _pdf_hat(text, "TEST-Gläubigerweg 3,")
    assert _pdf_hat(text, "TEST-Weg 2 · 12345 TESTstadt")  # Absender im Briefkopf


def test_pdf_darlehensnehmer_ueberschreibbar(client, privat_darlehen):
    r = client.get(f"/finanzierung/darlehen/{privat_darlehen['id']}/zinsbescheinigung.pdf",
                   params={"jahr": 2026, "darlehensnehmer": "TEST-Anderer Nehmer"})
    assert r.status_code == 200
    assert _pdf_hat(_pdf_text(r.content), "TEST-Anderer Nehmer")


def test_ablegen_erzeugt_dokument_und_audit(client, privat_darlehen):
    _zahlung(client, privat_darlehen["id"], "2026-02-01", 500, 250, 250)
    r = client.post(f"/finanzierung/darlehen/{privat_darlehen['id']}/zinsbescheinigung/ablegen", params={"jahr": 2026})
    assert r.status_code == 201, r.text
    dok = r.json()
    assert dok["kategorie"] == "zinsbescheinigung" and dok["objekt_typ"] == "darlehen" and dok["objekt_id"] == privat_darlehen["id"]
    assert dok["mime_typ"] == "application/pdf"
    dokumente = client.get("/dokumente", params={"objekt_typ": "darlehen", "objekt_id": privat_darlehen["id"]}).json()
    assert any(d["id"] == dok["id"] for d in dokumente)
    audit = client.get("/audit/ereignisse", params={"quelle": "darlehen", "quelle_id": privat_darlehen["id"]}).json()
    assert any(e["aktion"] == "zinsbescheinigung_abgelegt" for e in audit)


def test_ablegen_mit_darlehensnehmer_und_datum_nicht_in_zukunft(client, privat_darlehen):
    """Das abgelegte PDF trägt den überschriebenen Darlehensnehmer; das Dokumentdatum liegt nie in der Zukunft."""
    from datetime import date

    _zahlung(client, privat_darlehen["id"], "2026-02-01", 500, 250, 250)
    jahr = date.today().year
    r = client.post(f"/finanzierung/darlehen/{privat_darlehen['id']}/zinsbescheinigung/ablegen",
                    params={"jahr": jahr, "darlehensnehmer": "TEST Darlehensnehmer Ueberschrieben"})
    assert r.status_code == 201, r.text
    dok = r.json()
    assert date.fromisoformat(dok["dokument_datum"]) <= date.today()
    inhalt = client.get(f"/dokumente/{dok['id']}/datei")
    assert inhalt.status_code == 200
    assert _pdf_hat(_pdf_text(inhalt.content), "TEST Darlehensnehmer Ueberschrieben")
