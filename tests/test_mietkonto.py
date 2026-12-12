"""Mietkonto: Fälligkeit, Feiertage, Zuordnung, Sammelzahlung (Entscheidungen 3.1 bis 3.3)."""
from datetime import date

import pytest

from app.services.feiertage import feiertage, nter_werktag, ostersonntag


@pytest.mark.parametrize(
    "jahr, monat, land, erwartet",
    [
        (2026, 2, "NW", date(2026, 2, 4)),   # 1.2. Sonntag
        (2026, 5, "NW", date(2026, 5, 6)),   # 1.5. Feiertag (Fr), Sa/So zählen nicht
        (2027, 1, "BY", date(2027, 1, 7)),   # Heilige Drei Könige in Bayern
        (2027, 1, "NW", date(2027, 1, 6)),   # nicht in NRW
        (2026, 4, None, date(2026, 4, 7)),   # Karfreitag 3.4., Ostermontag 6.4.
        (2025, 11, "SN", date(2025, 11, 5)),
    ],
)
def test_dritter_werktag(jahr, monat, land, erwartet):
    assert nter_werktag(jahr, monat, 3, land) == erwartet


def test_feiertage_nach_land():
    assert ostersonntag(2026) == date(2026, 4, 5)
    assert date(2026, 6, 4) in feiertage(2026, "NW")  # Fronleichnam
    assert date(2026, 6, 4) not in feiertage(2026, "NI")
    assert date(2026, 10, 31) in feiertage(2026, "NI")
    assert date(2026, 11, 18) in feiertage(2026, "SN")  # Buß- und Bettag
    assert date(2026, 3, 8) in feiertage(2026, "BE")


def _stamm(client, bundesland="NW", start="2026-01-01", kaltmiete=600, faelligkeitstag=None, nachname="TEST-Becker"):
    o = client.post("/immobilien/", json={"name": f"Haus {nachname}", "adresse": "A", "bundesland": bundesland}).json()["id"]
    e = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "WE 1"}).json()["id"]
    m = client.post("/miete/mieter", json={"vorname": "M.", "nachname": nachname}).json()["id"]
    body = {"einheit_id": e, "mieter_id": m, "startdatum": start, "erste_kondition": {"kaltmiete": kaltmiete}}
    if faelligkeitstag:
        body["faelligkeitstag"] = faelligkeitstag
    r = client.post("/miete/vertraege", json=body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _zahlung(client, vid, tag, betrag, kommentar=None, art="miete"):
    r = client.post("/miete/zahlungen", json={"mietvertrag_id": vid, "datum": tag, "betrag": betrag, "kommentar": kommentar, "art": art})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_abweichender_faelligkeitstag(client):
    vid = _stamm(client, faelligkeitstag=1)
    konto = client.get(f"/miete/vertraege/{vid}/mietkonto").json()
    jan = next(f for f in konto["forderungen"] if f["monat"] == "2026-01-01")
    assert jan["faellig_am"] == "2026-01-01"
    assert client.post("/miete/vertraege", json={"einheit_id": 1, "mieter_id": 1, "startdatum": "2026-01-01", "faelligkeitstag": 31}).status_code == 422


def test_vorschlag_laufender_monat_und_genannter_monat(client):
    """03.12.2026: § 366 Abs. 1 BGB – laufender Monat vor ältestem Rückstand; Verwendungszweck schlägt alles."""
    vid = _stamm(client)
    zid = _zahlung(client, vid, "2026-03-04", 600)
    assert [x["monat"] for x in client.get(f"/miete/zahlungen/{zid}/vorschlag").json()] == ["2026-03-01"]
    zid2 = _zahlung(client, vid, "2026-03-04", 600, kommentar="Miete März 2026")
    assert [x["monat"] for x in client.get(f"/miete/zahlungen/{zid2}/vorschlag").json()] == ["2026-03-01"]
    zid3 = _zahlung(client, vid, "2026-03-04", 900, kommentar="02/2026 und Rest")
    v3 = client.get(f"/miete/zahlungen/{zid3}/vorschlag").json()
    # 06.12.2026: Zielmonat ist der genannte Februar (600 €); der Rest geht als Verrechnungsvorschlag
    # nach § 366 Abs. 2 BGB auf die fällige älteste Forderung (Januar, fällig 06.01.) – März ist am
    # 04.03. noch nicht fällig und käme erst danach.
    assert [(x["monat"], x["betrag"]) for x in v3][:2] == [("2026-02-01", 600.0), ("2026-01-01", 300.0)]


def test_vorschlag_speichert_nichts(client):
    vid = _stamm(client)
    zid = _zahlung(client, vid, "2026-01-05", 600)
    client.get(f"/miete/zahlungen/{zid}/vorschlag")
    assert client.get(f"/miete/vertraege/{vid}/mietkonto").json()["summen"]["guthaben"] == 600.0


def test_resterlass_mindert_nur_die_forderung(client):
    vid = _stamm(client)
    konto_pfad = f"/miete/vertraege/{vid}/mietkonto"
    zuerst = client.get(konto_pfad).json()
    jan = next(f for f in zuerst["forderungen"] if f["monat"] == "2026-01-01")
    zid = _zahlung(client, vid, "2026-01-05", 597)
    zuordnungen = f"/miete/zahlungen/{zid}/zuordnungen"
    assert client.post(zuordnungen, json=[{"forderung_id": jan["id"], "betrag": 597}]).status_code == 201

    erlasse = f"/miete/forderungen/{jan['id']}/erlasse"
    assert client.post(erlasse, json={"betrag": 3.01}).status_code == 422
    r = client.post(erlasse, json={"betrag": 3, "wirksam_am": "2026-02-15", "grund": "Kleinbetrag"})
    assert r.status_code == 201, r.text
    erlass = r.json()
    assert client.post(erlasse, json={"betrag": 3}).status_code == 422

    assert client.post(f"/miete/vertraege/{vid}/sollstellung").status_code == 200
    konto = client.get(konto_pfad).json()
    assert konto["summen"]["zugeordnet"] == 597
    assert konto["summen"]["erlassen"] == 3
    assert [z["betrag"] for z in konto["zahlungen"]] == [597]
    f = next(f for f in konto["forderungen"] if f["id"] == jan["id"])
    assert (f["betrag"], f["offen"], f["erlasse"]) == (600, 0, [erlass])

    jan_uebersicht = client.get("/miete/uebersicht", params={"jahr": 2026, "monat": 1}).json()["zeilen"][0]
    assert (jan_uebersicht["offen"], jan_uebersicht["ist"], jan_uebersicht["status"]) == (0, 597, "ausgeglichen")
    feb_uebersicht = client.get("/miete/uebersicht", params={"jahr": 2026, "monat": 2}).json()["zeilen"][0]
    assert feb_uebersicht["rueckstand"] == 0
    for stichtag, rest in (("2026-01-31", 3), ("2026-02-14", 603), ("2026-02-15", 600)):
        assert client.get("/analytics/forderungen-alter", params={"stichtag": stichtag}).json()["summe"] == rest
    # Das Chart zeigt den heutigen Ausgleich der Januar-Forderung, auch bei einem Erlass im Februar.
    miete = client.get("/analytics/miete-monate", params={"bis": "2026-01-31", "monate": 1}).json()["punkte"][0]
    assert (miete["zufluss"], miete["erfuellt"], miete["offen"]) == (597, 597, 0)

    weiterer_zid = _zahlung(client, vid, "2026-02-05", 3)
    vorschlag = client.get(f"/miete/zahlungen/{weiterer_zid}/vorschlag").json()
    assert vorschlag[0]["monat"] == "2026-02-01"
    storno = f"/miete/erlasse/{erlass['id']}/stornieren"
    for payload in ({}, {"grund": "Irrt"}, {"grund": " x   "}):
        assert client.post(storno, json=payload).status_code == 422
    assert client.get(konto_pfad).json()["summen"]["erlassen"] == 3
    assert client.post(storno, json={"grund": "  Erlass versehentlich erfasst  "}).status_code == 204
    assert client.post(storno, json={"grund": "Wiederholte Anfrage"}).status_code == 404
    konto = client.get(konto_pfad).json()
    assert next(f for f in konto["forderungen"] if f["id"] == jan["id"])["offen"] == 3
    audit = client.get("/audit/ereignisse", params={"quelle": "forderungserlasse", "quelle_id": erlass["id"]}).json()
    assert len(audit) == 1
    assert (audit[0]["aktion"], audit[0]["begruendung"]) == ("storniert", "Erlass versehentlich erfasst")
    assert audit[0]["vorher"]["betrag"] == "3.00"

    teil = client.post(erlasse, json={"betrag": "1.25"})
    assert teil.status_code == 201, teil.text
    assert teil.json()["id"] != erlass["id"]
    konto = client.get(konto_pfad).json()
    assert next(f for f in konto["forderungen"] if f["id"] == jan["id"])["offen"] == 1.75


def test_zuordnung_pruefungen(client):
    vid = _stamm(client)
    konto = client.get(f"/miete/vertraege/{vid}/mietkonto").json()
    jan = next(f for f in konto["forderungen"] if f["monat"] == "2026-01-01")["id"]
    zid = _zahlung(client, vid, "2026-01-05", 500)
    assert client.post(f"/miete/zahlungen/{zid}/zuordnungen", json=[{"forderung_id": jan, "betrag": 600}]).status_code == 422  # mehr als Zahlung
    assert client.post(f"/miete/zahlungen/{zid}/zuordnungen", json=[{"forderung_id": jan, "betrag": 0}]).status_code == 422
    assert client.post(f"/miete/zahlungen/{zid}/zuordnungen", json=[{"forderung_id": 9999, "betrag": 1}]).status_code == 422
    assert client.post(f"/miete/zahlungen/{zid}/zuordnungen", json=[{"forderung_id": jan, "betrag": 500}]).status_code == 201
    zid2 = _zahlung(client, vid, "2026-01-06", 200)
    r = client.post(f"/miete/zahlungen/{zid2}/zuordnungen", json=[{"forderung_id": jan, "betrag": 200}])
    assert r.status_code == 422 and "100,00 €" in r.json()["detail"]  # nur noch 100 offen
    kaution = _zahlung(client, vid, "2026-01-06", 1800, art="kaution")
    assert client.post(f"/miete/zahlungen/{kaution}/zuordnungen", json=[{"forderung_id": jan, "betrag": 100}]).status_code == 422


def test_sammelzahlung_ueber_zwei_vertraege(client):
    wohnung = _stamm(client, kaltmiete=600, nachname="TEST-Hoffmann")
    stellplatz = _stamm(client, kaltmiete=50, nachname="TEST-Hoffmann2")
    f_w = next(f for f in client.get(f"/miete/vertraege/{wohnung}/mietkonto").json()["forderungen"] if f["monat"] == "2026-01-01")["id"]
    f_s = next(f for f in client.get(f"/miete/vertraege/{stellplatz}/mietkonto").json()["forderungen"] if f["monat"] == "2026-01-01")["id"]
    zid = _zahlung(client, wohnung, "2026-01-05", 650)
    r = client.post(f"/miete/zahlungen/{zid}/zuordnungen", json=[{"forderung_id": f_w, "betrag": 600}, {"forderung_id": f_s, "betrag": 50}])
    assert r.status_code == 201, r.text
    s_konto = client.get(f"/miete/vertraege/{stellplatz}/mietkonto").json()
    jan = next(f for f in s_konto["forderungen"] if f["monat"] == "2026-01-01")
    assert jan["offen"] == 0.0
    assert any(z["id"] == zid for z in s_konto["zahlungen"])  # Sammelzahlung erscheint auch hier


def test_zuordnung_loesen_und_zahlung_schuetzen(client):
    vid = _stamm(client)
    zid = _zahlung(client, vid, "2026-01-05", 600)
    vorschlag = client.get(f"/miete/zahlungen/{zid}/vorschlag").json()
    client.post(f"/miete/zahlungen/{zid}/zuordnungen", json=[{"forderung_id": x["forderung_id"], "betrag": x["betrag"]} for x in vorschlag])
    assert client.patch(f"/miete/zahlungen/{zid}", json={"betrag": 100}).status_code == 409
    assert client.patch(f"/miete/zahlungen/{zid}", json={"kommentar": "ok"}).status_code == 200
    konto = client.get(f"/miete/vertraege/{vid}/mietkonto").json()
    zuordnung = next(z for z in konto["zahlungen"] if z["id"] == zid)["zuordnungen"][0]["id"]
    assert client.delete(f"/miete/zuordnungen/{zuordnung}").status_code == 204
    assert client.patch(f"/miete/zahlungen/{zid}", json={"betrag": 100}).status_code == 200
    assert client.delete(f"/miete/zahlungen/{zid}").status_code == 204


def test_kondition_mit_zugeordneter_forderung_nicht_loeschbar(client):
    vid = _stamm(client)
    k = client.get(f"/miete/vertraege/{vid}/konditionen").json()[0]["id"]
    zid = _zahlung(client, vid, "2026-01-05", 600)
    vorschlag = client.get(f"/miete/zahlungen/{zid}/vorschlag").json()
    client.post(f"/miete/zahlungen/{zid}/zuordnungen", json=[{"forderung_id": x["forderung_id"], "betrag": x["betrag"]} for x in vorschlag])
    r = client.delete(f"/miete/konditionen/{k}")
    assert r.status_code == 409 and "Gültig bis" in r.json()["detail"]


def test_konditionsaenderung_passt_offene_forderungen_an_und_meldet_zugeordnete(client):
    vid = _stamm(client)
    zid = _zahlung(client, vid, "2026-01-05", 600, kommentar="Januar 2026")
    vorschlag = client.get(f"/miete/zahlungen/{zid}/vorschlag").json()
    client.post(f"/miete/zahlungen/{zid}/zuordnungen", json=[{"forderung_id": x["forderung_id"], "betrag": x["betrag"]} for x in vorschlag])
    k = client.get(f"/miete/vertraege/{vid}/konditionen").json()[0]["id"]
    assert client.patch(f"/miete/konditionen/{k}", json={"kaltmiete": 650}).status_code == 200
    konto = client.get(f"/miete/vertraege/{vid}/mietkonto").json()
    feb = next(f for f in konto["forderungen"] if f["monat"] == "2026-02-01")
    jan = next(f for f in konto["forderungen"] if f["monat"] == "2026-01-01")
    assert (feb["betrag"], jan["betrag"]) == (650.0, 600.0)
    assert any("01/2026" in h for h in konto["hinweise"])


def test_offene_zahlungen_und_saldo(client):
    vid = _stamm(client)
    _zahlung(client, vid, "2026-01-05", 250)
    offen = client.get("/miete/zahlungen/offen").json()
    assert [z["betrag"] for z in offen] == [250.0]
    s = client.get(f"/miete/vertraege/{vid}/mietkonto").json()["summen"]
    assert s["guthaben"] == 250.0 and s["saldo"] == s["offen_faellig"] - 250.0


def test_sollstellung_aller_vertraege_laedt_gebuendelt(client, db_session):
    """06.12.2026: POST /miete/sollstellungen läuft bei jeder Mietübersicht. Forderungen samt
    Zuordnungen und Ablösungen werden gebündelt geladen, nicht je Forderung einzeln."""
    from sqlalchemy import event

    from app.models import Forderung

    vertraege = [_stamm(client, start="2024-01-01", nachname=f"TEST-Menge{i}") for i in range(3)]
    assert client.post("/miete/sollstellungen", params={"bis_monat": "2026-12-01"}).status_code == 200
    for vid in vertraege:
        _zahlung(client, vid, "2024-02-03", 600)
    anzahl = db_session.query(Forderung).count()
    assert anzahl >= 90

    zaehler = {"select": 0}

    def vor_cursor(_conn, _cursor, statement, *_args, **_kwargs):
        if statement.lstrip().upper().startswith("SELECT"):
            zaehler["select"] += 1

    bind = db_session.get_bind()
    event.listen(bind, "before_cursor_execute", vor_cursor)
    try:
        r = client.post("/miete/sollstellungen", params={"bis_monat": "2026-12-01"})
        assert r.status_code == 200, r.text
    finally:
        event.remove(bind, "before_cursor_execute", vor_cursor)
    # Unabhängig von der Zahl der Forderungen; vorher mindestens zwei Abfragen je Forderung.
    assert zaehler["select"] < 40, (zaehler["select"], anzahl)


# --- Kondition verschoben: keine doppelten Forderungen (12.12.2026) ---

def _kondition(client, vid, ab, kaltmiete):
    r = client.post("/miete/kondition", params={"vorherige_beenden": True},
                    json={"mietvertrag_id": vid, "gueltig_ab": ab, "kaltmiete": kaltmiete})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _feb(client, vid):
    konto = client.get(f"/miete/vertraege/{vid}/mietkonto").json()
    return [f for f in konto["forderungen"] if f["monat"] == "2026-02-01" and f["typ"] == "kaltmiete"]


def test_kondition_spaeter_beginnen_haengt_bezahlten_monat_um(client):
    vid = _stamm(client)
    k1 = client.get(f"/miete/vertraege/{vid}/konditionen").json()[0]["id"]
    k2 = _kondition(client, vid, "2026-02-01", 650)
    z = client.post("/miete/zahlungen", json={"mietvertrag_id": vid, "datum": "2026-02-03", "betrag": 650, "mietmonat": "2026-02-01"})
    assert z.status_code == 201, z.text
    # Kondition 2 erst ab März: Februar gehört wieder zu Kondition 1
    assert client.patch(f"/miete/konditionen/{k2}", json={"gueltig_ab": "2026-03-01"}).status_code == 200
    assert client.patch(f"/miete/konditionen/{k1}", json={"gueltig_bis": "2026-02-28"}).status_code == 200
    feb = _feb(client, vid)
    assert len(feb) == 1, feb  # nicht doppelt
    assert (feb[0]["betrag"], feb[0]["offen"], feb[0]["laut_kondition"]) == (650.0, 0.0, 600.0)
    # Angleichen würde unter die bereits gezahlten 650 € gehen
    r = client.post(f"/miete/forderungen/{feb[0]['id']}/an-kondition-angleichen")
    assert r.status_code == 422 and "gezahlt" in r.text
    auszug = client.get(f"/miete/vertraege/{vid}/kontoauszug").json()
    zeile = next(x for x in auszug["zeilen"] if x["text"] == "Kaltmiete 02/2026")
    assert zeile["markierung"] == "kondition" and any("laut Kondition 600,00" in d for d in zeile["details"])


def test_kondition_frueher_beginnen_und_angleichen(client):
    vid = _stamm(client)
    k1 = client.get(f"/miete/vertraege/{vid}/konditionen").json()[0]["id"]
    k2 = _kondition(client, vid, "2026-03-01", 650)
    z = client.post("/miete/zahlungen", json={"mietvertrag_id": vid, "datum": "2026-02-03", "betrag": 600, "mietmonat": "2026-02-01"})
    assert z.status_code == 201, z.text
    assert client.patch(f"/miete/konditionen/{k1}", json={"gueltig_bis": "2026-01-31"}).status_code == 200
    assert client.patch(f"/miete/konditionen/{k2}", json={"gueltig_ab": "2026-02-01"}).status_code == 200
    feb = _feb(client, vid)
    assert len(feb) == 1 and (feb[0]["betrag"], feb[0]["laut_kondition"]) == (600.0, 650.0)
    assert client.post(f"/miete/forderungen/{feb[0]['id']}/an-kondition-angleichen").status_code == 204
    feb = _feb(client, vid)
    assert (feb[0]["betrag"], feb[0]["offen"], feb[0].get("laut_kondition")) == (650.0, 50.0, None)
    assert feb[0]["passt_zur_kondition"] is True


def test_altes_unbelegtes_duplikat_wird_beim_umhaengen_entfernt(client, db_session):
    from app.models import Forderung

    vid = _stamm(client)
    k1 = client.get(f"/miete/vertraege/{vid}/konditionen").json()[0]["id"]
    k2 = _kondition(client, vid, "2026-02-01", 650)
    assert client.post("/miete/zahlungen", json={"mietvertrag_id": vid, "datum": "2026-02-03", "betrag": 650,
                                                 "mietmonat": "2026-02-01"}).status_code == 201
    assert client.patch(f"/miete/konditionen/{k2}", json={"gueltig_ab": "2026-03-01"}).status_code == 200
    # Zustand aus früheren Versionen: zusätzlich eine leere Februar-Forderung zur Kondition 1
    alt = db_session.query(Forderung).filter_by(mietvertrag_id=vid, typ="kaltmiete", kondition_id=k2,
                                                monat=date(2026, 2, 1)).one()
    db_session.add(Forderung(mietvertrag_id=vid, monat=alt.monat, typ="kaltmiete", kondition_id=k1, betrag=600,
                             faellig_am=alt.faellig_am, von=alt.von, bis=alt.bis, tage=alt.tage,
                             tage_im_monat=alt.tage_im_monat, einheit_id=alt.einheit_id))
    db_session.commit()
    assert client.patch(f"/miete/konditionen/{k1}", json={"gueltig_bis": "2026-02-28"}).status_code == 200
    feb = _feb(client, vid)
    assert len(feb) == 1 and (feb[0]["betrag"], feb[0]["offen"]) == (650.0, 0.0)


def test_erlass_haengt_ebenfalls_um(client):
    vid = _stamm(client)
    k1 = client.get(f"/miete/vertraege/{vid}/konditionen").json()[0]["id"]
    k2 = _kondition(client, vid, "2026-02-01", 650)
    feb = _feb(client, vid)[0]
    assert client.post(f"/miete/forderungen/{feb['id']}/erlasse", json={"betrag": 650, "grund": "Wasserschaden"}).status_code == 201
    assert client.patch(f"/miete/konditionen/{k2}", json={"gueltig_ab": "2026-03-01"}).status_code == 200
    assert client.patch(f"/miete/konditionen/{k1}", json={"gueltig_bis": "2026-02-28"}).status_code == 200
    feb = _feb(client, vid)
    assert len(feb) == 1 and feb[0]["offen"] == 0.0 and feb[0]["erlasse"][0]["grund"] == "Wasserschaden"
