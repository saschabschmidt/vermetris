"""Kautionsanteile je Person: Abnahmefälle 6 und 7, alte Kautionsrouten, Bank, Verrechnung."""
import json
from datetime import date

from app.models import Kautionsbewegung, Zahlung

CSV = """Buchungstag;Betrag;Name;Verwendungszweck;Transaktions-ID
10.01.2026;200,00;Kaution;Kaution;T-9
11.01.2026;-300,00;Kaution;Kautionsrueckzahlung;T-8
"""


def _mieter(client, nachname: str) -> int:
    return client.post("/miete/mieter", json={"vorname": "TEST-V", "nachname": nachname}).json()["id"]


def _vertrag(client, parteien=None, kaution=None, kaltmiete=600, start="2026-01-15") -> dict:
    o = client.post("/immobilien/", json={"name": "TEST-Haus", "adresse": "TEST-Adresse", "bundesland": "NW"}).json()["id"]
    e = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung"}).json()["id"]
    body = {"einheit_id": e, "startdatum": start, "erste_kondition": {"kaltmiete": kaltmiete, "nk_vorauszahlung": 150}}
    if parteien is not None:
        body["parteien"] = parteien
    else:
        body["mieter_id"] = _mieter(client, "TEST-Muster")
    if kaution is not None:
        body["kaution"] = kaution
    r = client.post("/miete/vertraege", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _anteil_anlegen(client, vid, partei_id, betrag, **extra) -> int:
    r = client.post(f"/miete/vertraege/{vid}/kautionsanteile", json={"partei_id": partei_id, "betrag": betrag, **extra})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_fall_6_hoechstgrenze_hinweis_und_rueckzahlung_an_dritten(client, db_session):
    """Abnahmefall 6: 600 € Nettokaltmiete, Anteile 600+600+700 = 1.900 € > 1.800 € → Hinweis; Abtretung → Vorschlag an TEST-Jobcenter."""
    a, b, c = _mieter(client, "TEST-A"), _mieter(client, "TEST-B"), _mieter(client, "TEST-C")
    vid = _vertrag(client, parteien=[{"mieter_id": a}, {"mieter_id": b}, {"mieter_id": c}])["id"]
    aid_a = _anteil_anlegen(client, vid, a, 600, zahler_art="dritter", zahler_name="TEST-Jobcenter",
                           rueckzahlung_an="dritter", rueckzahlung_name="TEST-Jobcenter",
                           abtretung_angezeigt_am="2026-03-01")
    _anteil_anlegen(client, vid, b, 600)
    _anteil_anlegen(client, vid, c, 700)
    g = client.get(f"/miete/vertraege/{vid}/kautionsanteile").json()
    # Höchstgrenze als Hinweis, keine Sperre (§ 551 Abs. 1 über die Summe aller Anteile)
    assert any("§ 551 Abs. 1" in h and "1.800,00 €" in h for h in g["hinweise"])
    assert len(g["anteile"]) == 3
    anteil_a = next(x for x in g["anteile"] if x["id"] == aid_a)
    # Rückzahlungsvorschlag an den Dritten (Abtretung), keine Buchung
    assert anteil_a["rueckzahlung_vorschlag"] == {"an": "dritter", "name": "TEST-Jobcenter"}
    assert anteil_a["abtretung_angezeigt_am"] == "2026-03-01"


def test_fall_7_uebernahme_ohne_geldbewegung(client, db_session):
    """Abnahmefall 7: TEST-C tritt aus, TEST-D übernimmt den Anteil laut Vereinbarung – ohne Geldbewegung."""
    a, b, c, d = _mieter(client, "TEST-A"), _mieter(client, "TEST-B"), _mieter(client, "TEST-C"), _mieter(client, "TEST-D")
    vid = _vertrag(client, parteien=[{"mieter_id": a}, {"mieter_id": b}, {"mieter_id": c}])["id"]
    aid = _anteil_anlegen(client, vid, c, 700)
    zahlungen_vorher = db_session.query(Zahlung).count()
    # TEST-D tritt ein (Austritt C ginge über die Partei-Routen; hier nur Eintritt D)
    r = client.post(f"/miete/vertraege/{vid}/parteien", json={"mieter_id": d, "eintritt": "2026-07-01", "eintritt_notiz": "TEST-Eintritt D"})
    assert r.status_code == 201, r.text
    # ohne Übernahme bleibt der Anteil bei C (Austritt löst nichts automatisch aus)
    g = client.get(f"/miete/vertraege/{vid}/kautionsanteile").json()
    assert next(x for x in g["anteile"] if x["id"] == aid)["partei_id"] == c
    # Übernahme ohne Beleg und ohne Notiz → 422
    r = client.patch(f"/miete/kautionsanteile/{aid}", json={"partei_id": d})
    assert r.status_code == 422
    assert "Notiz" in r.json()["detail"]
    # mit Notiz → 200, partei_id = D, keine Geldbewegung
    r = client.patch(f"/miete/kautionsanteile/{aid}", json={"partei_id": d, "notiz": "TEST-Übernahme durch D laut Vereinbarung"})
    assert r.status_code == 200, r.text
    assert r.json()["partei_id"] == d
    assert db_session.query(Kautionsbewegung).filter_by(kautionsanteil_id=aid).count() == 0
    assert db_session.query(Zahlung).count() == zahlungen_vorher


def test_alte_kautionsroute_ein_anteil_wirkt_auf_ihn(client, db_session):
    """Alte Kautionsrouten bei genau einem Anteil: wirken auf ihn (Bewegung bekommt kautionsanteil_id)."""
    vid = _vertrag(client, kaution=1800)["id"]  # legt über den Setter einen Anteil „gemeinsam“ an
    k = client.get(f"/miete/vertraege/{vid}/kaution").json()
    assert k["soll"] == 1800.0 and k["status"] == "offen"
    r = client.post(f"/miete/vertraege/{vid}/kaution/bewegungen", json={"datum": "2026-02-01", "typ": "zinsen", "betrag": 10})
    assert r.status_code == 201, r.text
    assert r.json()["bewegungen"][0]["kautionsanteil_id"] is not None
    anteil_id = r.json()["bewegungen"][0]["kautionsanteil_id"]
    # Bewegung je Anteil über die neue Route
    r = client.post(f"/miete/kautionsanteile/{anteil_id}/bewegungen", json={"datum": "2026-03-01", "typ": "zinsen", "betrag": 5})
    assert r.status_code == 201, r.text
    assert r.json()["kautionsanteil_id"] == anteil_id


def test_get_kaution_mehrere_anteile_zusammenfassung(client, db_session):
    """Fachentscheidung Frage 2: GET …/kaution liefert bei mehreren Anteilen eine zusammengefasste Übersicht (200),
    die schreibende alte Route bleibt bei 422."""
    a, b = _mieter(client, "TEST-A"), _mieter(client, "TEST-B")
    vid = _vertrag(client, parteien=[{"mieter_id": a}, {"mieter_id": b}], kaltmiete=600)["id"]
    aid_a = _anteil_anlegen(client, vid, a, 1000)
    aid_b = _anteil_anlegen(client, vid, b, 900)
    client.post(f"/miete/kautionsanteile/{aid_a}/bewegungen", json={"datum": "2026-02-01", "typ": "zinsen", "betrag": 3})
    client.post("/miete/zahlungen", json={"mietvertrag_id": vid, "datum": "2026-01-15", "betrag": 600, "art": "kaution", "kautionsanteil_id": aid_a})
    k = client.get(f"/miete/vertraege/{vid}/kaution")
    assert k.status_code == 200, k.text
    d = k.json()
    assert d["soll"] == 1900.0  # Summe über alle Anteile
    assert d["eingezahlt"] == 600.0
    assert d["zinsen"] == 3.0
    assert d["bestand"] == 603.0
    assert {m["kautionsanteil_id"] for m in d["bewegungen"]} == {aid_a}
    assert any("§ 551 Abs. 1" in h and "1.800,00 €" in h for h in d["hinweise"])  # 1.900 > 3 × 600
    # schreibende alte Route bleibt bei mehreren Anteilen 422
    r = client.post(f"/miete/vertraege/{vid}/kaution/bewegungen", json={"datum": "2026-03-01", "typ": "zinsen", "betrag": 5})
    assert r.status_code == 422


def test_w2_zahlungen_kautionsanteil(client, db_session):
    """POST/PATCH /miete/zahlungen mit art="kaution“ – Anteil zum Vertrag, automatisch bei einem, Pflicht bei mehreren."""
    a, b = _mieter(client, "TEST-A"), _mieter(client, "TEST-B")
    vid = _vertrag(client, parteien=[{"mieter_id": a}, {"mieter_id": b}])["id"]
    aid_a = _anteil_anlegen(client, vid, a, 600)
    aid_b = _anteil_anlegen(client, vid, b, 600)
    # mehrere Anteile, ohne Angabe → 422
    r = client.post("/miete/zahlungen", json={"mietvertrag_id": vid, "datum": "2026-01-15", "betrag": 100, "art": "kaution"})
    assert r.status_code == 422
    assert "kautionsanteil_id" in r.json()["detail"]
    # mit Angabe → 201 und verknüpft
    r = client.post("/miete/zahlungen", json={"mietvertrag_id": vid, "datum": "2026-01-15", "betrag": 100, "art": "kaution", "kautionsanteil_id": aid_b})
    assert r.status_code == 201, r.text
    assert r.json()["kautionsanteil_id"] == aid_b
    # fremder Anteil → 422
    vid2 = _vertrag(client)["id"]
    aid2 = _anteil_anlegen(client, vid2, None, 500)
    r = client.post("/miete/zahlungen", json={"mietvertrag_id": vid, "datum": "2026-01-16", "betrag": 50, "art": "kaution", "kautionsanteil_id": aid2})
    assert r.status_code == 422
    # art="miete“ mit kautionsanteil_id → 422
    r = client.post("/miete/zahlungen", json={"mietvertrag_id": vid, "datum": "2026-01-16", "betrag": 50, "art": "miete", "kautionsanteil_id": aid_a})
    assert r.status_code == 422
    # PATCH: bei genau einem Anteil automatisch (auch bei explizitem null)
    z = client.post("/miete/zahlungen", json={"mietvertrag_id": vid2, "datum": "2026-01-15", "betrag": 200, "art": "kaution"}).json()
    assert z["kautionsanteil_id"] == aid2  # einziger Anteil automatisch
    r = client.patch(f"/miete/zahlungen/{z['id']}", json={"kautionsanteil_id": None})
    assert r.status_code == 200, r.text
    assert r.json()["kautionsanteil_id"] == aid2  # bleibt automatisch gesetzt
    r = client.patch(f"/miete/zahlungen/{z['id']}", json={"art": "miete", "kautionsanteil_id": aid2})
    assert r.status_code == 422
    # PATCH art kaution→miete räumt den Anteil
    r = client.patch(f"/miete/zahlungen/{z['id']}", json={"art": "miete"})
    assert r.status_code == 200, r.text
    assert r.json()["kautionsanteil_id"] is None


def test_w3_abtretungsbeleg_nicht_loeschbar_409(client, db_session):
    """Kautionsanteile.abtretung_dokument_id in der Dokument-Löschsperre (409)."""
    from app.models_extensions import Dokument

    vid = _vertrag(client)["id"]
    aid = _anteil_anlegen(client, vid, None, 600)
    dok = Dokument(objekt_typ="mietvertrag", objekt_id=vid, kategorie="abtretung",
                   dateiname="TEST-Abtretung.pdf", pfad="TEST/vertraege/TEST-Abtretung.pdf", hochgeladen_am=date(2026, 3, 1))
    db_session.add(dok)
    db_session.commit()
    r = client.patch(f"/miete/kautionsanteile/{aid}", json={"abtretung_dokument_id": dok.id, "abtretung_angezeigt_am": "2026-03-01"})
    assert r.status_code == 200, r.text
    r = client.delete(f"/dokumente/{dok.id}")
    assert r.status_code == 409
    assert "Kautionsabtretung" in r.json()["detail"]
    assert client.get(f"/dokumente/{dok.id}").status_code == 200  # nicht im Papierkorb
    # nach Abhängen löschbar
    r = client.patch(f"/miete/kautionsanteile/{aid}", json={"abtretung_dokument_id": None})
    assert r.status_code == 200, r.text
    assert client.delete(f"/dokumente/{dok.id}").status_code == 204


def test_anteil_aufloesen_nur_ohne_buchungen(client, db_session):
    vid = _vertrag(client, kaution=1800)["id"]
    g = client.get(f"/miete/vertraege/{vid}/kautionsanteile").json()
    aid = g["anteile"][0]["id"]
    assert client.delete(f"/miete/kautionsanteile/{aid}").status_code == 204
    # mit Bewegung → 409
    aid2 = _anteil_anlegen(client, vid, None, 500)
    client.post(f"/miete/kautionsanteile/{aid2}/bewegungen", json={"datum": "2026-02-01", "typ": "zinsen", "betrag": 1})
    assert client.delete(f"/miete/kautionsanteile/{aid2}").status_code == 409


def test_verrechnungs_vorschlag_anteilig_d09(client, db_session):
    """Verrechnung bei Vertragsende als Vorschlag, anteilig nach Anteilshöhe mit Rundung nach dem größten Rest: 100,01 € auf 600/600 → 50,01/50,00."""
    a, b = _mieter(client, "TEST-A"), _mieter(client, "TEST-B")
    vid = _vertrag(client, parteien=[{"mieter_id": a}, {"mieter_id": b}])["id"]
    aid_a = _anteil_anlegen(client, vid, a, 600)
    aid_b = _anteil_anlegen(client, vid, b, 600)
    r = client.get(f"/miete/vertraege/{vid}/kaution/verrechnung", params={"betrag": 100.01})
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["betrag"] == 100.01
    teile = {x["kautionsanteil_id"]: x["betrag"] for x in v["anteile"]}
    assert teile == {aid_a: 50.01, aid_b: 50.0}  # Cent an die kleinere id
    assert round(sum(teile.values()), 2) == 100.01


def _bankkonto_mit_umsaetzen(client) -> dict:
    k = client.post("/bankkonten", json={"name": "TEST-Mietkonto"}).json()["id"]
    files = {"datei": ("a.csv", CSV.encode(), "text/csv")}
    profil = client.post("/bankimporte/vorschau", data={"bankkonto_id": str(k)}, files=files).json()["profil"]
    assert client.post("/bankimporte", data={"bankkonto_id": str(k), "profil": json.dumps(profil)}, files=files).status_code == 201
    return {u["bank_id"]: u["id"] for u in client.get("/bankumsaetze", params={"bankkonto_id": k}).json()}


def test_bankzuordnung_kaution_mit_anteil(client, db_session):
    """Bankziele „kaution“/„kaution_rueckzahlung“: Anteil Pflicht bei mehreren, sonst automatisch der einzige."""
    a, b = _mieter(client, "TEST-A"), _mieter(client, "TEST-B")
    vid = _vertrag(client, parteien=[{"mieter_id": a}, {"mieter_id": b}])["id"]
    aid_a = _anteil_anlegen(client, vid, a, 600)
    aid_b = _anteil_anlegen(client, vid, b, 600)
    umsaetze = _bankkonto_mit_umsaetzen(client)
    # mehrere Anteile, ohne Auswahl → 422
    r = client.post(f"/bankumsaetze/{umsaetze['T-9']}/zuordnungen", json={"anteile": [{"ziel": "kaution", "mietvertrag_id": vid}]})
    assert r.status_code == 422, r.text
    assert "kautionsanteil_id" in r.json()["detail"]
    # mit Auswahl → 201, Zahlung hängt am Anteil
    r = client.post(f"/bankumsaetze/{umsaetze['T-9']}/zuordnungen",
                    json={"anteile": [{"ziel": "kaution", "mietvertrag_id": vid, "kautionsanteil_id": aid_a}]})
    assert r.status_code == 201, r.text
    g = client.get(f"/miete/vertraege/{vid}/kautionsanteile").json()
    assert next(x for x in g["anteile"] if x["id"] == aid_a)["eingezahlt"] == 200.0
    assert next(x for x in g["anteile"] if x["id"] == aid_b)["eingezahlt"] == 0.0
    # Rückzahlung aus Bankumsatz ohne Auswahl → 422; mit Auswahl → 201, Bewegung am Anteil
    r = client.post(f"/bankumsaetze/{umsaetze['T-8']}/zuordnungen", json={"anteile": [{"ziel": "kaution_rueckzahlung", "mietvertrag_id": vid}]})
    assert r.status_code == 422
    r = client.post(f"/bankumsaetze/{umsaetze['T-8']}/zuordnungen",
                    json={"anteile": [{"ziel": "kaution_rueckzahlung", "mietvertrag_id": vid, "kautionsanteil_id": aid_b}]})
    assert r.status_code == 201, r.text
    assert db_session.query(Kautionsbewegung).filter_by(kautionsanteil_id=aid_b, typ="rueckzahlung").count() == 1
    # Storno wie bisher
    zid = r.json()["zuordnungen"][0]["id"]
    assert client.post(f"/bankzuordnungen/{zid}/stornieren", json={"grund": "TEST-Storno"}).status_code == 200
    assert db_session.query(Kautionsbewegung).filter_by(kautionsanteil_id=aid_b).count() == 0
    # ein Anteil → automatisch der einzige (ohne Auswahl)
    vid1 = _vertrag(client, kaution=1800)["id"]
    r = client.post(f"/bankumsaetze/{umsaetze['T-9']}/zuordnungen", json={"anteile": [{"ziel": "kaution", "mietvertrag_id": vid1}]})
    assert r.status_code == 409  # T-9 bereits voll zugeordnet
    umsaetze2 = _bankkonto_mit_umsaetzen(client)
    r = client.post(f"/bankumsaetze/{umsaetze2['T-9']}/zuordnungen", json={"anteile": [{"ziel": "kaution", "mietvertrag_id": vid1}]})
    assert r.status_code == 201, r.text
    g = client.get(f"/miete/vertraege/{vid1}/kautionsanteile").json()
    assert g["anteile"][0]["eingezahlt"] == 200.0


def test_mm4_patch_zahlung_neuer_vertrag_anteil_neu(client, db_session):
    """PATCH /miete/zahlungen/{id} mit geändertem mietvertrag_id bei
    einer Kautionszahlung bestimmt den Anteil über den neuen Vertrag neu (anteil_fuer_zahlung) bzw. 422."""
    a, b = _mieter(client, "TEST-A"), _mieter(client, "TEST-B")
    vid1 = _vertrag(client, parteien=[{"mieter_id": a}, {"mieter_id": b}])["id"]
    aid_a = _anteil_anlegen(client, vid1, a, 600)
    _anteil_anlegen(client, vid1, b, 600)
    z = client.post("/miete/zahlungen", json={
        "mietvertrag_id": vid1, "datum": "2026-01-15", "betrag": 100, "art": "kaution", "kautionsanteil_id": aid_a,
    }).json()
    assert z["kautionsanteil_id"] == aid_a
    # neuer Vertrag mit genau einem Anteil: wird automatisch neu gesetzt (alter Anteil würde nicht passen)
    vid2 = _vertrag(client)["id"]
    aid2 = _anteil_anlegen(client, vid2, None, 500)
    r = client.patch(f"/miete/zahlungen/{z['id']}", json={"mietvertrag_id": vid2})
    assert r.status_code == 200, r.text
    assert r.json()["mietvertrag_id"] == vid2
    assert r.json()["kautionsanteil_id"] == aid2
    # fremder Anteil zum neuen Vertrag mitgegeben → 422 mit Hinweis
    r = client.patch(f"/miete/zahlungen/{z['id']}", json={"mietvertrag_id": vid1, "kautionsanteil_id": aid2})
    assert r.status_code == 422
    assert "gehört nicht zu diesem Mietvertrag" in r.json()["detail"]
    # neuer Vertrag mit mehreren Anteilen und ohne Angabe → 422
    vid3 = _vertrag(client, parteien=[{"mieter_id": a}, {"mieter_id": b}])["id"]
    _anteil_anlegen(client, vid3, None, 300)
    _anteil_anlegen(client, vid3, None, 300)
    r = client.patch(f"/miete/zahlungen/{z['id']}", json={"mietvertrag_id": vid3})
    assert r.status_code == 422
    assert "kautionsanteil_id" in r.json()["detail"]
