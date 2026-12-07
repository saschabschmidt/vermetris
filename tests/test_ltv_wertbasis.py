"""Wählbare Wertbasis für den LTV (Entscheidung 03.12.2026): Einstellung, ltv_wert(),
API-Felder und Fußnote im Bankbericht. Nur der LTV ändert sich; Rendite und
Kaufpreisfaktor (app/services/kennzahlen.py) bleiben in beiden Varianten unverändert.
"""
import io
import re
import zlib
from datetime import date, timedelta
from decimal import Decimal


def _objekt(client, name="TEST-Haus"):
    return client.post("/immobilien/", json={"name": name, "adresse": "TEST-Weg 1"}).json()["id"]


def _einheit(client, o, bez, flaeche=60):
    return client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung", "bezeichnung": bez, "flaeche": flaeche}).json()["id"]


def _darlehen(client, o, restschuld, **extra):
    r = client.post("/finanzierung/darlehen", json={"immobilie_id": o, "kreditgeber": "TEST-Bank", "ursprungsbetrag": restschuld,
                                                   "restschuld": restschuld, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def _erwerb(client, einheit_ids, kaufpreis=200000):
    r = client.post("/erwerbe", json={"datum": "2020-01-01", "kaufpreis": kaufpreis, "einheit_ids": einheit_ids})
    assert r.status_code in (200, 201), r.text
    return r.json()


def _vertrag(client, einheit, kaltmiete=1000):
    mieter = client.post("/miete/mieter", json={"vorname": "TEST", "nachname": "Mieter"}).json()["id"]
    r = client.post("/miete/vertraege", json={"einheit_id": einheit, "mieter_id": mieter, "startdatum": "2024-01-01",
                                              "erste_kondition": {"kaltmiete": kaltmiete}})
    assert r.status_code == 201, r.text
    return r.json()


def _bewertung(client, o, betrag, methode="gutachten", datum=None, einheit_id=None):
    datum = datum or date.today().isoformat()
    body = {"immobilie_id": o, "datum": datum, "methode": methode, "betrag": betrag}
    if einheit_id is not None:
        body["einheit_id"] = einheit_id
    r = client.post("/bewertungen", json=body)
    assert r.status_code in (200, 201), r.text
    return r.json()


def _ansatz_objekt(client, o, faktor="20"):
    r = client.put(f"/mietwert/objekte/{o}", json={"ort_id": None, "ansatz": {"art": "faktor", "wert": faktor}})
    assert r.status_code == 200, r.text


def _ansatz_einheit(client, einheit, faktor="20"):
    r = client.put(f"/mietwert/einheiten/{einheit}", json={"ansatz": {"art": "faktor", "wert": faktor}})
    assert r.status_code == 200, r.text


def _umstellen(client, wertbasis):
    r = client.put("/einstellungen/kennzahlen", json={"ltv_wertbasis": wertbasis})
    assert r.status_code == 200, r.text
    assert r.json()["ltv_wertbasis"] == wertbasis


def _einheiten_kpis(client):
    return {z["einheit_id"]: z for z in client.get("/finanzierung/kpis/einheiten").json()}


def _pro_objekt(client, o):
    return next(x for x in client.get("/finanzierung/kpis/portfolio").json()["pro_objekt"] if x["immobilie_id"] == o)


def _bestand_ertragswertfaehig(client):
    """Objekt mit Einheit (60 m², 1.000 € Kaltmiete), Erwerb 200.000 €, Darlehen 120.000 € Restschuld."""
    o = _objekt(client)
    we = _einheit(client, o, "TEST-WE1", 60)
    _erwerb(client, [we], 200000)
    _vertrag(client, we, 1000)
    _darlehen(client, o, 120000)
    return o, we


def test_einstellung_default_und_berechtigung(client):
    r = client.get("/einstellungen/kennzahlen")
    assert r.status_code == 200 and r.json()["ltv_wertbasis"] == "bewertung"  # Standard = bisheriges Verhalten
    assert client.put("/einstellungen/kennzahlen", json={"ltv_wertbasis": "unbekannt"}).status_code == 422
    client.cookies.clear()
    assert client.get("/einstellungen/kennzahlen").status_code == 401
    assert client.put("/einstellungen/kennzahlen", json={"ltv_wertbasis": "ertragswert"}).status_code == 401


def test_regression_variante_bewertung_ist_bisheriges_verhalten(client):
    o, we = _bestand_ertragswertfaehig(client)
    _ansatz_objekt(client, o, "20")  # Ertragswert 240.000 € – darf in der Standardvariante NICHT greifen
    vorher = _einheiten_kpis(client)[we]
    assert vorher["ltv"] == 0.6 and vorher["ltv_quelle"] == "kaufpreis" and vorher["quelle"] == "kaufpreis"
    assert vorher["ltv_details"]["art"] == "kaufpreis" and vorher["ltv_details"]["kaufdatum"] == "2020-01-01"
    p = _pro_objekt(client, o)
    assert p["ltv"] == 0.6 and p["ltv_quelle"] == "kaufpreis" and p["ltv_basis"] == 200000
    # Expliziter Vergleich: Umschalten auf ertragswert und zurück liefert dieselben LTV-Werte wie zuvor.
    _umstellen(client, "ertragswert")
    _umstellen(client, "bewertung")
    nachher = _einheiten_kpis(client)[we]
    assert nachher["ltv"] == vorher["ltv"] and nachher["ltv_quelle"] == vorher["ltv_quelle"] == "kaufpreis"


def test_variante_ertragswert_verwendet_ertragswert(client):
    o, we = _bestand_ertragswertfaehig(client)
    _ansatz_objekt(client, o, "20")  # 12.000 € Jahresnettokaltmiete × 20 = 240.000 €
    _umstellen(client, "ertragswert")
    k = _einheiten_kpis(client)[we]
    assert k["ltv_quelle"] == "ertragswert" and k["ltv"] == 0.5 and k["ltv_basis"] == 240000
    assert k["ltv_details"]["jahresnettokaltmiete"] == 12000 and k["ltv_details"]["faktor"] == 20
    assert k["ltv_details"]["ansatz_quelle"] == "objekt"
    assert "Ertragswert" in k["ltv_details"]["text"] and "240.000,00 €" in k["ltv_details"]["text"]
    p = _pro_objekt(client, o)
    assert p["ltv_quelle"] == "ertragswert" and p["ltv"] == 0.5


def test_gutachten_vorrang_bis_2_jahre(client):
    o, we = _bestand_ertragswertfaehig(client)
    _ansatz_objekt(client, o, "20")
    _umstellen(client, "ertragswert")
    # Gutachten 1,5 Jahre alt gewinnt vor dem Ertragswert (300.000 € statt 240.000 €).
    _bewertung(client, o, 300000, methode="gutachten", datum=(date.today() - timedelta(days=547)).isoformat())
    k = _einheiten_kpis(client)[we]
    assert k["ltv_quelle"] == "gutachten" and k["ltv"] == 0.4 and k["ltv_basis"] == 300000
    assert k["ltv_details"]["methode"] == "gutachten"
    # Gutachten 2,5 Jahre alt hat keinen Vorrang mehr.
    client.delete(f"/bewertungen/{_alle_bewertungen(client, o)[0]['id']}")
    _bewertung(client, o, 300000, methode="gutachten", datum=(date.today() - timedelta(days=913)).isoformat())
    k = _einheiten_kpis(client)[we]
    assert k["ltv_quelle"] == "ertragswert" and k["ltv"] == 0.5
    # Auch in der Variante „bewertung“ wird ein Gutachten als „gutachten“ (G) gekennzeichnet.
    _umstellen(client, "bewertung")
    assert _einheiten_kpis(client)[we]["ltv_quelle"] == "gutachten"


def _alle_bewertungen(client, o):
    return client.get(f"/bewertungen?immobilie_id={o}").json() if client.get(f"/bewertungen?immobilie_id={o}").status_code == 200 else client.get("/bewertungen").json()


def test_rueckfall_auf_kaufpreis_ohne_ansatz(client):
    o, we = _bestand_ertragswertfaehig(client)  # kein Bewertungsansatz hinterlegt
    _umstellen(client, "ertragswert")
    k = _einheiten_kpis(client)[we]
    assert k["ltv_quelle"] == "kaufpreis" and k["ltv"] == 0.6  # (c) Kette der Variante „bewertung“


def test_objekt_mit_einheit_ohne_ertragswert_faellt_als_ganzes_zurueck(client):
    o = _objekt(client)
    a, b = _einheit(client, o, "TEST-A", 50), _einheit(client, o, "TEST-B", 50)
    _erwerb(client, [a, b], 400000)
    _vertrag(client, a, 1000)
    _vertrag(client, b, 1000)
    _darlehen(client, o, 200000)
    # Nur Einheit A hat einen Ansatz; Einheit B nicht -> Objekt nie gemischt, sondern Kaufpreis.
    _ansatz_einheit(client, a, "20")
    _umstellen(client, "ertragswert")
    p = _pro_objekt(client, o)
    assert p["ltv_quelle"] == "kaufpreis" and p["ltv"] == 0.5
    # Beide Einheiten mit Ansatz: Objekt-Ertragswert = Summe (2 × 240.000 €).
    _ansatz_einheit(client, b, "20")
    p = _pro_objekt(client, o)
    assert p["ltv_quelle"] == "ertragswert" and p["ltv_basis"] == 480000 and p["ltv"] == 200000 / 480000


def test_kennzahlen_in_beiden_varianten_unveraendert(client):
    o, we = _bestand_ertragswertfaehig(client)
    _ansatz_objekt(client, o, "20")
    jahr = date.today().year
    vorher = client.get("/kennzahlen", params={"jahr": jahr}).json()
    _umstellen(client, "ertragswert")
    nachher = client.get("/kennzahlen", params={"jahr": jahr}).json()
    _umstellen(client, "bewertung")
    assert nachher == vorher  # Rendite und Kaufpreisfaktor hängen nicht von der LTV-Wertbasis ab
    assert any(x["immobilie_id"] == o for x in nachher["objekte"])


def test_e2e_einheiten_kuerzel_und_api_felder(client):
    from app.services.finanzierung import ltv_kuerzel

    o, we = _bestand_ertragswertfaehig(client)
    _ansatz_objekt(client, o, "20")
    k = _einheiten_kpis(client)[we]
    assert k["ltv_quelle"] == "kaufpreis" and ltv_kuerzel(k["ltv_quelle"]) == "K" and "ltv_details" in k
    _umstellen(client, "ertragswert")
    k = _einheiten_kpis(client)[we]
    assert k["ltv_quelle"] == "ertragswert" and ltv_kuerzel(k["ltv_quelle"]) == "E"
    _umstellen(client, "bewertung")
    k = _einheiten_kpis(client)[we]
    assert k["ltv_quelle"] == "kaufpreis" and ltv_kuerzel(k["ltv_quelle"]) == "K"


def _pdf_text(pdf: bytes) -> str:
    """Text aus den Tj-Chunks eines reportlab-PDF (ASCII85+Flate, WinAnsi/Octal-Escapes)."""
    import base64

    def _unescape(s: bytes) -> str:
        out = bytearray()
        i = 0
        while i < len(s):
            c = s[i:i + 1]
            if c == b"\\" and i + 1 < len(s):
                n = s[i + 1:i + 2]
                if n.isdigit():  # oktal, z. B. \374 = ü
                    j = i + 1
                    while j < len(s) and j < i + 4 and s[j:j + 1].isdigit():
                        j += 1
                    out += bytes([int(s[i + 1:j], 8)])
                    i = j
                    continue
                out += {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"(": b"(", b")": b")", b"\\": b"\\"}.get(n, n)
                i += 2
                continue
            out += c
            i += 1
        return out.decode("cp1252", errors="replace")

    roh_all = []
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", pdf, re.S):
        roh = m.group(1).strip()
        for dekodierer in (lambda b: zlib.decompress(base64.a85decode(b, adobe=True)), zlib.decompress):
            try:
                roh_all.append(dekodierer(roh))
                break
            except Exception:
                continue
    text = b"".join(roh_all).decode("latin-1")
    stuecke = re.findall(r"\((.*?)\)\s*Tj", text, re.S)
    return "".join(_unescape(s.encode("latin-1")) for s in stuecke)


def _pdf_norm(pdf: bytes) -> str:
    """PDF-Text ohne Leerraum – reportlab bricht Zeilen mitten im Wort um."""
    return re.sub(r"\s+", "", _pdf_text(pdf))


def test_bankbericht_mit_kuerzel_und_fussnote(client, db_session):
    o, we = _bestand_ertragswertfaehig(client)
    _ansatz_objekt(client, o, "20")
    _umstellen(client, "ertragswert")
    r = client.get(f"/reports/immobilien/{o}/bank")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    norm = _pdf_norm(r.content)
    # verständliche Fußnote mit Variante und Rangfolge
    assert "LTV-Wertbasis:Ertragswert(Jahresnettokaltmiete×Faktor)" in norm
    assert "2Jahre,sonstErtragswert,sonstBewertung,sonstKaufpreis" in norm  # Rangfolge (≤ wird im PDF als WinAnsi-Zeichen kodiert)
    # verwendeter Faktor je Einheit aus ltv_details („12.000,00 € × 20 = 240.000,00 €“)
    assert "TEST-WE1" in norm and "12.000,00€×20=240.000,00€" in norm
    _umstellen(client, "bewertung")
    norm = _pdf_norm(client.get(f"/reports/immobilien/{o}/bank").content)
    assert "LTV-Wertbasis:Bewertung,sonstKaufpreis" in norm


def test_portfoliobericht_mit_fussnote(client):
    o, we = _bestand_ertragswertfaehig(client)
    _umstellen(client, "ertragswert")
    r = client.get("/reports/portfolio/bank")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    assert "LTV-Wertbasis:Ertragswert(Jahresnettokaltmiete×Faktor)" in _pdf_norm(r.content)


def test_w1_restschuld_durch_ltv_basis_ergibt_ltv(client, db_session):
    """In der Variante Ertragswert gilt restschuld / ltv_basis == ltv (API und Bankbericht-Zeilen)."""
    o, we = _bestand_ertragswertfaehig(client)
    _ansatz_objekt(client, o, "20")
    _umstellen(client, "ertragswert")
    p = _pro_objekt(client, o)
    assert p["ltv_quelle"] == "ertragswert" and p["ltv_basis"] == 240000
    assert abs(p["restschuld"] / p["ltv_basis"] - p["ltv"]) < 1e-9
    k = _einheiten_kpis(client)[we]
    assert k["ltv_quelle"] == "ertragswert" and k["ltv_basis"] == 240000
    assert abs(k["restschuld"] / k["ltv_basis"] - k["ltv"]) < 1e-9
    # Bankbericht-Zeilen liefern ebenfalls ltv_basis passend zum LTV.
    from app.reports.report_bank import beleihung_zeilen

    zeilen = beleihung_zeilen(db_session, o)
    assert zeilen and float(zeilen[0]["ltv_basis"]) == 240000
    assert abs(float(zeilen[0]["restschuld"]) / float(zeilen[0]["ltv_basis"]) - zeilen[0]["ltv"]) < 1e-9


def test_w2_neuestes_gutachten_gewinnt_auch_ueber_neuere_schaetzung(client):
    """Neuestes Gutachten (≤ 2 Jahre) hat Vorrang, auch wenn eine neuere Bewertung anderer Methode vorliegt."""
    o, we = _bestand_ertragswertfaehig(client)
    _ansatz_objekt(client, o, "20")
    _umstellen(client, "ertragswert")
    # Gutachten vor 1 Jahr, danach eine neuere Schätzung (portal) – das Gutachten gewinnt.
    _bewertung(client, o, 300000, methode="gutachten", datum=(date.today() - timedelta(days=365)).isoformat())
    _bewertung(client, o, 999999, methode="portal", datum=date.today().isoformat())
    k = _einheiten_kpis(client)[we]
    assert k["ltv_quelle"] == "gutachten" and k["ltv_basis"] == 300000
    p = _pro_objekt(client, o)
    assert p["ltv_quelle"] == "gutachten" and p["ltv_basis"] == 300000
