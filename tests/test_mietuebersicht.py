"""Mietübersicht GET /miete/uebersicht auf Basis des Mietkontos."""
from datetime import date

import pytest

from app.models import Einheit, Immobilie, Mieter, Mietvertrag
from app.models_extensions import Mietkondition


@pytest.fixture()
def objekt(db_session):
    immo = Immobilie(name="Lindenhof 12", adresse="Lindenhof 12", bundesland="NW")
    db_session.add(immo)
    db_session.commit()
    return immo


def _vertrag(db, immo, name="TEST-Becker", start=date(2025, 1, 1), ende=None, kond=None, bezeichnung=None, typ="Wohnung", **v_extra):
    einheit = Einheit(immobilie_id=immo.id, typ=typ, flaeche=60.0, bezeichnung=bezeichnung)
    mieter = Mieter(vorname="M.", nachname=name)
    db.add_all([einheit, mieter])
    db.commit()
    v = Mietvertrag(einheit_id=einheit.id, mieter_id=mieter.id, startdatum=start, enddatum=ende, **v_extra)
    db.add(v)
    db.commit()
    for k in kond or []:
        db.add(Mietkondition(mietvertrag_id=v.id, **k))
    db.commit()
    return v


def _buchen(client, v, tag, betrag, art="miete", kommentar=None, zuordnen=True):
    """Zahlung buchen und – wie der Nutzer – den Vorschlag bestätigen."""
    r = client.post("/miete/zahlungen", json={"mietvertrag_id": v.id, "datum": tag, "betrag": betrag, "art": art, "kommentar": kommentar})
    assert r.status_code == 201, r.text
    zid = r.json()["id"]
    if zuordnen and art == "miete":
        # Im Test direkt mit SQLAlchemy angelegte Verträge werden ausdrücklich synchronisiert.
        assert client.post(f"/miete/zahlungen/{zid}/sollstellung").status_code == 200
        vorschlag = client.get(f"/miete/zahlungen/{zid}/vorschlag").json()
        if vorschlag:
            ok = client.post(f"/miete/zahlungen/{zid}/zuordnungen", params={"methode": "vorschlag"},
                             json=[{"forderung_id": x["forderung_id"], "betrag": x["betrag"]} for x in vorschlag])
            assert ok.status_code == 201, ok.text
    return zid


def _uebersicht(client, jahr=2026, monat=2, **params):
    # Test-Fixtures umgehen API-Schreibaktionen; GET bleibt rein lesend.
    assert client.post("/miete/sollstellungen", params={"bis_monat": f"{jahr}-{monat:02d}-01"}).status_code == 200
    r = client.get("/miete/uebersicht", params={"jahr": jahr, "monat": monat, **params})
    assert r.status_code == 200, r.text
    return r.json()


def _zeile(daten, vertrag):
    return next(z for z in daten["zeilen"] if z["mietvertrag_id"] == vertrag.id)


KOND_640 = {"gueltig_ab": date(2025, 1, 1), "kaltmiete": 500.0, "nk_vorauszahlung": 100.0, "stellplatzmiete": 40.0}


def test_leere_datenbank(client):
    daten = _uebersicht(client)
    assert daten["zeilen"] == []
    assert daten["summen"] == {
        "soll": 0.0,
        "ist": 0.0,
        "zufluss": 0.0,
        "rueckzahlungen": 0.0,
        "offen": 0.0,
        "rueckstand": 0.0,
        "rueckstand_nachzahlungen": 0.0,
        "rueckstand_titel": 0.0,
        "rueckstand_gesamt": 0.0,
        "guthaben": 0.0,
        "anzahl_vertraege": 0,
        "anzahl_je_status": {},
    }


def test_soll_aus_kondition_nicht_aus_miete_brutto(client, db_session, objekt):
    v = _vertrag(db_session, objekt, kond=[KOND_640], miete_brutto=999.0, bezeichnung="WE 3")
    z = _zeile(_uebersicht(client), v)
    assert z["soll"] == 640.0
    assert [p["typ"] for p in z["soll_positionen"]] == ["kaltmiete", "nk_vorauszahlung", "stellplatzmiete"]
    assert z["einheit"] == "WE 3 (Wohnung)"
    assert z["faellig_am"] == "2026-02-04"  # 2.2.2026 Mo, 3.2. Di, 4.2. Mi = 3. Werktag


def test_teilzahlung_ergibt_teilweise_vor_faelligkeit(client, db_session, objekt):
    v = _vertrag(db_session, objekt, kond=[KOND_640])
    _buchen(client, v, "2026-02-02", 400.0, kommentar="Miete 02/2026")
    z = _zeile(_uebersicht(client, 2026, 2), v)
    assert (z["ist"], z["offen"]) == (400.0, 240.0)
    assert z["status"] in {"teilweise", "ueberfaellig"}  # abhängig vom heutigen Datum


def test_rundungsfall_647_60_ist_bezahlt(client, db_session, objekt):
    v = _vertrag(db_session, objekt, kond=[{"gueltig_ab": date(2025, 1, 1), "kaltmiete": 512.30, "nk_vorauszahlung": 95.10, "stellplatzmiete": 40.20}])
    # Vorschlag nimmt älteste offene zuerst – daher Monat im Verwendungszweck nennen
    _buchen(client, v, "2026-02-03", 647.60, kommentar="Miete Februar 2026")
    z = _zeile(_uebersicht(client), v)
    assert (z["soll"], z["offen"], z["status"]) == (647.6, 0.0, "bezahlt")


def test_nachzahlung_zaehlt_fuer_den_zugeordneten_monat(client, db_session, objekt):
    """Kernpunkt von 3.3: Eine Oktoberzahlung im November gehört zum Oktober."""
    v = _vertrag(db_session, objekt, start=date(2026, 10, 1), kond=[{"gueltig_ab": date(2026, 10, 1), "kaltmiete": 600.0}])
    _buchen(client, v, "2026-11-03", 1200.0)
    okt, nov = _zeile(_uebersicht(client, 2026, 10), v), _zeile(_uebersicht(client, 2026, 11), v)
    assert (okt["ist"], okt["status"]) == (600.0, "bezahlt")
    assert (nov["ist"], nov["status"]) == (600.0, "bezahlt")


def test_zahlung_auf_vertrag_a_veraendert_vertrag_b_nicht(client, db_session, objekt):
    a = _vertrag(db_session, objekt, name="A", kond=[KOND_640])
    b = _vertrag(db_session, objekt, name="B", kond=[KOND_640])
    _buchen(client, a, "2026-02-03", 640.0, kommentar="02/2026")
    daten = _uebersicht(client)
    assert _zeile(daten, a)["status"] == "bezahlt"
    assert _zeile(daten, b)["ist"] == 0.0


def test_kaution_zaehlt_nicht_als_miete(client, db_session, objekt):
    v = _vertrag(db_session, objekt, kond=[KOND_640], kaution=1920.0)
    _buchen(client, v, "2026-02-01", 1920.0, art="kaution")
    z = _zeile(_uebersicht(client), v)
    assert (z["ist"], z["kaution_eingang"]) == (0.0, 1920.0)
    assert any("Kaution" in h for h in z["hinweise"])


def test_nicht_zugeordnete_zahlung_erscheint_als_hinweis(client, db_session, objekt):
    v = _vertrag(db_session, objekt, kond=[KOND_640])
    _buchen(client, v, "2026-02-03", 640.0, zuordnen=False)
    z = _zeile(_uebersicht(client), v)
    assert (z["ist"], z["unzugeordnet"], z["guthaben"]) == (0.0, 640.0, 640.0)
    assert any("noch keiner Forderung zugeordnet" in h for h in z["hinweise"])


def test_ohne_kondition_status_statt_soll_null(client, db_session, objekt):
    v = _vertrag(db_session, objekt)
    z = _zeile(_uebersicht(client), v)
    assert (z["soll"], z["status"]) == (None, "kondition_fehlt")


def test_teilmonat_taggenau(client, db_session, objekt):
    """3.1: Einzug am 15.02.2026 → 14 von 28 Tagen."""
    v = _vertrag(db_session, objekt, start=date(2026, 2, 15), kond=[{"gueltig_ab": date(2026, 2, 15), "kaltmiete": 700.0, "nk_vorauszahlung": 150.0}])
    z = _zeile(_uebersicht(client), v)
    assert [p["betrag"] for p in z["soll_positionen"]] == [350.0, 75.0]
    assert (z["soll"], z["faellig_am"]) == (425.0, "2026-02-15")
    assert any("14 von 28" in h for h in z["hinweise"])


def test_schaltjahr_und_rundung_je_position(client, db_session, objekt):
    """Auszug 10.02.2028: 10 von 29 Tagen; 333,33 × 10/29 = 114,94."""
    v = _vertrag(db_session, objekt, start=date(2027, 1, 1), ende=date(2028, 2, 10), kond=[{"gueltig_ab": date(2027, 1, 1), "kaltmiete": 333.33, "nk_vorauszahlung": 66.67}])
    z = _zeile(_uebersicht(client, 2028, 2), v)
    assert [p["betrag"] for p in z["soll_positionen"]] == [114.94, 22.99]
    assert z["soll"] == 137.93


def test_konditionswechsel_im_monat(client, db_session, objekt):
    v = _vertrag(db_session, objekt, kond=[{"gueltig_ab": date(2025, 1, 1), "gueltig_bis": date(2026, 4, 15), "kaltmiete": 600.0},
                                           {"gueltig_ab": date(2026, 4, 16), "kaltmiete": 660.0}])
    z = _zeile(_uebersicht(client, 2026, 4), v)
    assert [p["betrag"] for p in z["soll_positionen"]] == [300.0, 330.0]  # 15/30 und 15/30
    assert z["faellig_am"] == "2026-04-07"  # Karfreitag 3.4., Ostermontag 6.4.


def test_luecke_ohne_kondition(client, db_session, objekt):
    v = _vertrag(db_session, objekt, kond=[{**KOND_640, "gueltig_ab": date(2026, 2, 10)}], start=date(2025, 1, 1))
    z = _zeile(_uebersicht(client), v)
    assert any("9 Tage" in h for h in z["hinweise"])


def test_vertraege_ausserhalb_des_monats_fehlen(client, db_session, objekt):
    _vertrag(db_session, objekt, start=date(2026, 3, 1), kond=[{"gueltig_ab": date(2026, 3, 1), "kaltmiete": 1.0}])
    _vertrag(db_session, objekt, start=date(2025, 1, 1), ende=date(2026, 1, 31), kond=[KOND_640])
    assert _uebersicht(client)["zeilen"] == []


def test_summen_gleich_summe_der_zeilen(client, db_session, objekt):
    a = _vertrag(db_session, objekt, name="A", kond=[KOND_640])
    b = _vertrag(db_session, objekt, name="B", kond=[{"gueltig_ab": date(2025, 1, 1), "kaltmiete": 885.0}])
    _vertrag(db_session, objekt, name="C")
    _buchen(client, a, "2026-02-03", 640.0, kommentar="Februar 2026")
    _buchen(client, b, "2026-02-03", 400.0, kommentar="Februar 2026")
    daten = _uebersicht(client)
    zeilen, s = daten["zeilen"], daten["summen"]
    assert s["soll"] == sum(z["soll"] for z in zeilen if z["soll"] is not None) == 1525.0
    assert s["ist"] == sum(z["ist"] for z in zeilen) == 1040.0
    assert s["offen"] == 485.0


def test_filter_nach_immobilie(client, db_session, objekt):
    anderes = Immobilie(name="Am Kanal 4", adresse="Am Kanal 4")
    db_session.add(anderes)
    db_session.commit()
    a = _vertrag(db_session, objekt, kond=[KOND_640])
    _vertrag(db_session, anderes, kond=[KOND_640])
    assert [z["mietvertrag_id"] for z in _uebersicht(client, immobilie_id=objekt.id)["zeilen"]] == [a.id]


def test_ungueltiger_monat(client):
    assert client.get("/miete/uebersicht", params={"jahr": 2026, "monat": 13}).status_code == 422


def test_abnahmeszenario_ueber_die_api(client):
    immo = client.post("/immobilien/", json={"name": "Mühlenstraße 21", "adresse": "Mühlenstraße 21", "bundesland": "NW"}).json()
    einheit = client.post("/einheiten/", json={"immobilie_id": immo["id"], "typ": "Wohnung", "bezeichnung": "WE 12", "flaeche": 58.5}).json()
    mieter = client.post("/miete/mieter", json={"vorname": "A.", "nachname": "TEST-Krüger"}).json()
    vid = client.post("/miete/vertraege", json={"einheit_id": einheit["id"], "mieter_id": mieter["id"], "startdatum": "2026-01-01", "kaution": 1800,
                                                "erste_kondition": {"kaltmiete": 512.30, "nk_vorauszahlung": 95.10, "stellplatzmiete": 40.20}}).json()["id"]
    feb = client.get("/miete/uebersicht", params={"jahr": 2026, "monat": 2}).json()["zeilen"][0]
    # Buchen wie in der Oberfläche: direkt den Forderungen des angezeigten Monats zuordnen
    zuordnungen = [{"forderung_id": p["forderung_id"], "betrag": p["offen"]} for p in feb["soll_positionen"]]
    r = client.post("/miete/zahlungen", json={"mietvertrag_id": vid, "datum": "2026-02-03", "betrag": 647.60, "zuordnungen": zuordnungen})
    assert r.status_code == 201, r.text
    feb = client.get("/miete/uebersicht", params={"jahr": 2026, "monat": 2}).json()["zeilen"][0]
    assert (feb["ist"], feb["offen"], feb["status"]) == (647.6, 0.0, "bezahlt")
    jan = client.get("/miete/uebersicht", params={"jahr": 2026, "monat": 1}).json()["zeilen"][0]
    assert jan["ist"] == 0.0


# --- Rückstand aus Vormonaten (Pi-Test 22.11.2026) ---

def _monat_bezahlen(client, v, zeile, tag):
    """Wie die Monatszeile der Oberfläche: Zahlung fest dem angezeigten Monat zuordnen."""
    r = client.post("/miete/zahlungen", json={
        "mietvertrag_id": v.id, "datum": tag, "betrag": zeile["soll"], "art": "miete",
        "zuordnungen": [{"forderung_id": p["forderung_id"], "betrag": p["offen"]} for p in zeile["soll_positionen"]],
    })
    assert r.status_code == 201, r.text


def test_rueckstand_vormonate_trotz_bezahltem_monat(client, db_session, objekt):
    v = _vertrag(db_session, objekt, kond=[KOND_640])
    _monat_bezahlen(client, v, _zeile(_uebersicht(client), v), "2026-02-02")
    daten = _uebersicht(client)
    z = _zeile(daten, v)
    assert z["status"] == "bezahlt"  # der Monat selbst
    assert z["rueckstand"] == 13 * 640.0  # 01/2025 bis 01/2026
    assert z["rueckstand_monate"] == 13
    assert z["rueckstand_seit"] == "2025-01-01"
    assert any(h.startswith("Rückstand aus früheren Monaten: 8.320,00") for h in z["hinweise"])
    assert daten["summen"]["rueckstand"] == 13 * 640.0


def test_gesamtrueckstand_mit_nachzahlung_und_titelkosten(client, db_session, objekt):
    """14.12.2026: Offene, fällige Nachzahlungen und Titelkosten zählen zum Rückstand, auch wenn die Miete bezahlt ist."""
    from datetime import timedelta

    from app.models import Forderung
    from app.services import mietkonto

    v = _vertrag(db_session, objekt, start=date(2026, 2, 1), kond=[KOND_640 | {"gueltig_ab": date(2026, 2, 1)}])
    _monat_bezahlen(client, v, _zeile(_uebersicht(client), v), "2026-02-02")
    tag = date.today()

    def forderung(typ, betrag, faellig):
        db_session.add(Forderung(mietvertrag_id=v.id, monat=faellig.replace(day=1), typ=typ, betrag=betrag, faellig_am=faellig,
                                 von=faellig, bis=faellig, tage=1, tage_im_monat=1))

    forderung(mietkonto.NK_NACHFORDERUNG, 120, tag - timedelta(days=10))
    forderung(mietkonto.NK_NACHFORDERUNG, 80, tag + timedelta(days=20))  # noch nicht fällig
    forderung(mietkonto.TITELKOSTEN, 35.5, tag - timedelta(days=3))
    db_session.commit()

    daten = _uebersicht(client)
    z = _zeile(daten, v)
    assert z["rueckstand"] == 0.0 and z["rueckstand_nachzahlungen"] == 120.0 and z["rueckstand_titel"] == 35.5
    assert z["rueckstand_gesamt"] == 155.5
    assert any(h.startswith("Offene Nachzahlung aus Betriebskostenabrechnungen: 120,00") for h in z["hinweise"])
    assert daten["summen"]["rueckstand_gesamt"] == 155.5 and daten["summen"]["rueckstand"] == 0.0


def test_kein_rueckstand_im_ersten_monat(client, db_session, objekt):
    v = _vertrag(db_session, objekt, kond=[KOND_640])
    z = _zeile(_uebersicht(client, jahr=2025, monat=1), v)
    assert z["rueckstand"] == 0.0
    assert z["rueckstand_monate"] == 0
    assert z["rueckstand_seit"] is None


def test_buchen_nach_vorschlag_tilgt_laufenden_monat(client, db_session, objekt):
    """03.12.2026: Zahlung am 02.02.2026 tilgt den laufenden Monat (Februar 2026), nicht den ältesten Rückstand (§ 366 Abs. 1 BGB)."""
    v = _vertrag(db_session, objekt, kond=[KOND_640])
    _uebersicht(client)
    r = client.post("/miete/zahlungen", json={"mietvertrag_id": v.id, "datum": "2026-02-02", "betrag": 640.0, "art": "miete", "nach_vorschlag_zuordnen": True})
    assert r.status_code == 201, r.text
    feb = _zeile(_uebersicht(client), v)
    assert feb["status"] == "bezahlt" and feb["ist"] == 640.0
    jan25 = _zeile(_uebersicht(client, jahr=2025, monat=1), v)
    assert jan25["ist"] == 0.0 and jan25["offen"] == 640.0


def test_buchen_nach_vorschlag_beachtet_verwendungszweck(client, db_session, objekt):
    v = _vertrag(db_session, objekt, kond=[KOND_640])
    _uebersicht(client)
    r = client.post("/miete/zahlungen", json={"mietvertrag_id": v.id, "datum": "2026-02-02", "betrag": 640.0, "art": "miete",
                                              "kommentar": "Miete 02/2026", "nach_vorschlag_zuordnen": True})
    assert r.status_code == 201, r.text
    assert _zeile(_uebersicht(client), v)["status"] == "bezahlt"


def test_buchen_feste_und_vorschlag_zuordnung_zugleich_abgelehnt(client, db_session, objekt):
    v = _vertrag(db_session, objekt, kond=[KOND_640])
    z = _zeile(_uebersicht(client), v)
    r = client.post("/miete/zahlungen", json={
        "mietvertrag_id": v.id, "datum": "2026-02-02", "betrag": 640.0, "art": "miete", "nach_vorschlag_zuordnen": True,
        "zuordnungen": [{"forderung_id": z["soll_positionen"][0]["forderung_id"], "betrag": 500.0}],
    })
    assert r.status_code == 422


def test_uebersicht_abfragen_unabhaengig_von_vertragszahl(client, db_session, objekt):
    """06.12.2026: Die Mietübersicht lädt Forderungen, Zahlungen und Zuordnungen gebündelt.
    Mehr Verträge dürfen die Zahl der SELECTs nicht erhöhen (vorher je Vertrag und Forderung)."""
    from sqlalchemy import event

    def anlegen(von, bis):
        for i in range(von, bis):
            v = _vertrag(db_session, objekt, name=f"TEST-Menge{i}", start=date(2025, 1, 1), kond=[KOND_640])
            _buchen(client, v, "2026-01-03", 640)
            _buchen(client, v, "2026-02-03", 700)

    def zaehlen():
        assert client.post("/miete/sollstellungen", params={"bis_monat": "2026-02-01"}).status_code == 200
        zaehler = {"select": 0}

        def vor_cursor(_conn, _cursor, statement, *_args, **_kwargs):
            if statement.lstrip().upper().startswith("SELECT"):
                zaehler["select"] += 1

        bind = db_session.get_bind()
        event.listen(bind, "before_cursor_execute", vor_cursor)
        try:
            r = client.get("/miete/uebersicht", params={"jahr": 2026, "monat": 2})
            assert r.status_code == 200, r.text
        finally:
            event.remove(bind, "before_cursor_execute", vor_cursor)
        return zaehler["select"], len(r.json()["zeilen"])

    anlegen(0, 2)
    wenige, zeilen_wenige = zaehlen()
    anlegen(2, 6)
    viele, zeilen_viele = zaehlen()
    assert (zeilen_wenige, zeilen_viele) == (2, 6)
    assert viele <= wenige + 2, (wenige, viele)


def test_beendete_salden(client, db_session, objekt):
    """14.12.2026: Beendete Verträge mit offenem Rückstand oder Guthaben; laufende und ausgeglichene nicht."""
    offen = _vertrag(db_session, objekt, name="TEST-Alt", ende=date(2025, 2, 28), kond=[KOND_640])
    ueberzahlt = _vertrag(db_session, objekt, name="TEST-Ueber", ende=date(2025, 1, 31), kond=[KOND_640])
    laufend = _vertrag(db_session, objekt, name="TEST-Laufend", kond=[KOND_640])
    ohne = _vertrag(db_session, objekt, name="TEST-Ohne", ende=date(2025, 1, 31))
    januar = _zeile(_uebersicht(client, 2025, 1), ueberzahlt)
    r = client.post("/miete/zahlungen", json={
        "mietvertrag_id": ueberzahlt.id, "datum": "2025-01-03", "betrag": 700, "art": "miete",
        "zuordnungen": [{"forderung_id": p["forderung_id"], "betrag": p["offen"]} for p in januar["soll_positionen"]],
    })
    assert r.status_code == 201, r.text
    _uebersicht(client)  # Sollstellungen bis 02/2026

    r = client.get("/miete/beendete-salden")
    assert r.status_code == 200, r.text
    salden = {s["mietvertrag_id"]: s for s in r.json()}
    assert set(salden) == {offen.id, ueberzahlt.id}, salden
    assert laufend.id not in salden and ohne.id not in salden
    a, b = salden[offen.id], salden[ueberzahlt.id]
    assert a["rueckstand"] == 1280.0 and a["guthaben"] == 0.0 and a["vertragsende"] == "2025-02-28"
    assert a["einheit_ids"] == [offen.einheit_id] and "TEST-Alt" in a["mieter"]
    assert b["rueckstand"] == 0.0 and b["guthaben"] == 60.0
    assert [s["mietvertrag_id"] for s in r.json()] == [offen.id, ueberzahlt.id]  # jüngstes Vertragsende zuerst
