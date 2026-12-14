"""Tilgungsbestimmung über Stufen hinweg und Mietkonto-Abgleich mit erfundenen Daten."""
from datetime import date
from decimal import Decimal

from app.models import Mietvertrag
from app.models_mahnwesen import Mahnposten, Mahnstufe, Mahnvorgang
from app.services import mahnakte, mietkonto
from test_betriebskosten import _daten, stamm  # noqa: F401
from test_mahnwesen_abgleich import _akte, _posten


def _ereignis(client, vorgang, zahlung_id, stichtag):
    a = _daten(client.get(vorgang + "/forderungsaufstellung", params={"stichtag": stichtag}))
    e = next(e for e in a["berichtigt"]["ereignisse"] if e["zahlung_id"] == zahlung_id)
    return {k: Decimal(b) for k, b in e["anrechnung"].items()}, a


def test_bestimmung_folgt_dem_posten_in_die_folgestufe(client, stamm):
    _, vid = stamm
    vorgang, mb = _akte(client, vid, tag="2026-06-19")
    mai = _posten(client, mb, "Miete Mai", 500, rang=1)
    juni = _posten(client, mb, "Miete Juni", 500, rang=2)
    neu = _daten(client.post(mb + "/folgestufe", json={"datum": "2026-07-10"}), 201)
    folge = {p["vorgaenger_id"]: p for p in neu["posten"]}
    assert set(folge) == {mai["id"], juni["id"]}
    # Nur die Herkunft verbindet die Posten: Bezeichnung geändert, keine Mietkonto-Forderungen.
    vb_juni = _daten(client.put(f"/mahnwesen/posten/{folge[juni['id']]['id']}",
                                json={**folge[juni["id"]], "bezeichnung": "Rückstand 06/2026"}))
    zahlung = _daten(client.post(vorgang + "/zahlungen", json={
        "datum": "2026-07-20", "betrag": 200, "anrechnung": "posten", "posten_id": juni["id"],
    }), 201)
    anrechnung, a = _ereignis(client, vorgang, zahlung["id"], "2026-07-31")
    assert anrechnung == {f"posten_{vb_juni['id']}": 200}
    assert any("gilt für den entsprechenden Posten „Rückstand 06/2026“" in h for h in a["hinweise"])
    assert not any("gehört zu einer anderen Stufe" in h for h in a["berichtigt"]["hinweise"])

    # Zwei gleich bezeichnete Posten ohne Herkunft: nicht eindeutig, also gesetzlich mit Hinweis.
    vorgang2, mahnung = _akte(client, vid, art="mahnung", tag="2026-05-05")
    alt = _posten(client, mahnung, "Miete Mai", 500)
    vb2 = _daten(client.post(vorgang2 + "/stufen", json={"art": "vollstreckungsbescheid", "datum": "2026-07-10"}), 201)
    for _ in range(2):
        _posten(client, f"/mahnwesen/stufen/{vb2['id']}", "Miete Mai", 250)
    z2 = _daten(client.post(vorgang2 + "/zahlungen", json={
        "datum": "2026-07-20", "betrag": 100, "anrechnung": "posten", "posten_id": alt["id"],
    }), 201)
    _, a = _ereignis(client, vorgang2, z2["id"], "2026-07-31")
    assert any("gehört zu einer anderen Stufe" in h for h in a["berichtigt"]["hinweise"])


def test_zahlung_vor_dem_bescheid_mit_bestimmung_und_mietkonto(client, stamm, db_session):
    _, vid = stamm
    vertrag = db_session.get(Mietvertrag, vid)
    januar = date(2026, 1, 1)
    mietkonto.sollstellung(db_session, vertrag, januar, ab_monat=januar)
    db_session.flush()
    kalt = next(f for f in vertrag.forderungen if f.monat == januar and f.typ == "kaltmiete")
    kalt.betrag = Decimal("500")
    db_session.commit()

    vorgang, mb = _akte(client, vid, tag="2026-01-19")
    _posten(client, mb, "Dezember", 300, rang=1)
    mb_januar = _posten(client, mb, "Januar", 500, rang=2, forderung_ids=[kalt.id])
    vb = _daten(client.post(vorgang + "/stufen", json={"art": "vollstreckungsbescheid", "datum": "2026-02-10"}), 201)
    vb_pfad = f"/mahnwesen/stufen/{vb['id']}"
    _posten(client, vb_pfad, "Rückstand Dezember", 300, rang=1)
    vb_januar = _posten(client, vb_pfad, "Miete 01/2026", 500, rang=2, forderung_ids=[kalt.id])

    # Zahlung mit Betreff Miete am 17.01., vor dem Mahnbescheid, im Mietkonto auf Januar
    miete = _daten(client.post("/miete/zahlungen", json={
        "mietvertrag_id": vid, "datum": "2026-01-17", "betrag": 500, "status": "bezahlt",
        "zuordnungen": [{"forderung_id": kalt.id, "betrag": 500}],
    }), 201)
    mahn = _daten(client.post(vorgang + "/zahlungen", json={
        "datum": "2026-01-17", "betrag": 500, "zahlung_id": miete["id"], "anrechnung": "posten",
        "posten_id": mb_januar["id"], "im_titel_beruecksichtigt": False,
    }), 201)

    def stand():
        anrechnung, a = _ereignis(client, vorgang, mahn["id"], "2026-02-28")
        zeile = next(p for p in a["posten"] if p["posten_id"] == vb_januar["id"])
        return anrechnung, Decimal(zeile["mietkonto_zum_bescheid"]), a["hinweise"]

    # Die Bestimmung findet den Januar im Vollstreckungsbescheid über die verknüpfte Forderung.
    anrechnung, zum_bescheid, hinweise = stand()
    assert anrechnung == {f"posten_{vb_januar['id']}": 500}
    # Die übersehene Zahlung mindert in „berichtigt“, also nicht noch einmal im Mietkonto-Stand.
    assert zum_bescheid == 500
    assert any("enthält 500,00 € der Zahlung vom 17.01.2026 nicht" in h for h in hinweise)

    # Die Titelbuchung ändert den Stand zum Bescheid nicht mehr.
    gebucht = _daten(client.post(f"/mahnwesen/zahlungen/{mahn['id']}/buchen"))
    assert Decimal(gebucht["gebucht_rest"]) == 0
    assert stand()[:2] == (anrechnung, 500)

    # Hat der Titel die Zahlung berücksichtigt, zählt sie im Mietkonto-Stand, auch als Titelbuchung.
    _daten(client.put(f"/mahnwesen/zahlungen/{mahn['id']}", json={
        "datum": "2026-01-17", "betrag": 500, "zahlung_id": miete["id"], "anrechnung": "posten",
        "posten_id": mb_januar["id"], "im_titel_beruecksichtigt": True,
    }))
    a = _daten(client.get(vorgang + "/forderungsaufstellung", params={"stichtag": "2026-02-28"}))
    zeile = next(p for p in a["posten"] if p["posten_id"] == vb_januar["id"])
    assert Decimal(zeile["mietkonto_zum_bescheid"]) == 0
    assert not any(e["zahlung_id"] == mahn["id"] for e in a["berichtigt"]["ereignisse"])


def _januar(db_session, vid, kalt_betrag="500", nk_betrag="100"):
    vertrag = db_session.get(Mietvertrag, vid)
    januar = date(2026, 1, 1)
    mietkonto.sollstellung(db_session, vertrag, januar, ab_monat=januar)
    db_session.flush()
    kalt, nk = sorted((f for f in vertrag.forderungen if f.monat == januar), key=lambda f: f.typ)
    kalt.betrag, nk.betrag = Decimal(kalt_betrag), Decimal(nk_betrag)
    db_session.commit()
    return kalt.id, nk.id


def _mietzahlung(client, vid, tag, betrag, forderung_id):
    return _daten(client.post("/miete/zahlungen", json={
        "mietvertrag_id": vid, "datum": tag, "betrag": betrag, "status": "bezahlt",
        "zuordnungen": [{"forderung_id": forderung_id, "betrag": betrag}],
    }), 201)


def test_aufgeteilte_zahlung_und_zahlung_am_bescheidtag(client, stamm, db_session):
    _, vid = stamm
    kalt, nk = _januar(db_session, vid)
    vorgang, mb = _akte(client, vid, tag="2026-01-19")
    januar = _posten(client, mb, "Januar", 500, forderung_ids=[kalt])
    nebenkosten = _posten(client, mb, "NK Januar", 100, forderung_ids=[nk])
    miete = _mietzahlung(client, vid, "2026-01-17", 500, kalt)
    for betrag, beruecksichtigt in ((300, True), (200, False)):
        _daten(client.post(vorgang + "/zahlungen", json={
            "datum": "2026-01-17", "betrag": betrag, "zahlung_id": miete["id"],
            "im_titel_beruecksichtigt": beruecksichtigt,
        }), 201)
    _mietzahlung(client, vid, "2026-01-19", 100, nk)
    a = _daten(client.get(vorgang + "/forderungsaufstellung", params={"stichtag": "2026-01-31"}))
    stand = {p["posten_id"]: Decimal(p["mietkonto_zum_bescheid"]) for p in a["posten"]
             if p["posten_id"] in (januar["id"], nebenkosten["id"])}
    # Nur die 200 € „nicht berücksichtigt“ fehlen im Mietkonto-Stand; die 300 € zählen.
    assert stand[januar["id"]] == 200
    # Die Zahlung am Tag des Bescheids gilt wie in der Rechnung als danach.
    assert stand[nebenkosten["id"]] == 100
    assert any("enthält 200,00 € der Zahlung vom 17.01.2026 nicht" in h for h in a["hinweise"])


def test_zuordnung_mehrdeutig_und_herkunft_mit_zyklus(client, stamm, db_session):
    _, vid = stamm
    kalt, _ = _januar(db_session, vid)
    vorgang, mb = _akte(client, vid, tag="2026-01-19")
    mb_januar = _posten(client, mb, "Januar", 500, forderung_ids=[kalt])
    vb = _daten(client.post(vorgang + "/stufen", json={"art": "vollstreckungsbescheid", "datum": "2026-02-10"}), 201)
    a = _posten(client, f"/mahnwesen/stufen/{vb['id']}", "Teil A", 250, forderung_ids=[kalt])
    b = _posten(client, f"/mahnwesen/stufen/{vb['id']}", "Teil B", 250, forderung_ids=[kalt])
    akte = db_session.get(Mahnvorgang, int(vorgang.rsplit("/", 1)[1]))
    # Gleiche Forderungen an zwei Posten: nicht eindeutig
    assert mahnakte.entsprechender_posten(akte, db_session.get(Mahnstufe, vb["id"]), mb_januar["id"]) is None
    # Ein Zyklus in der Herkunft bricht ab; die Forderung findet den Posten des Mahnbescheids.
    db_session.get(Mahnposten, a["id"]).vorgaenger_id = b["id"]
    db_session.get(Mahnposten, b["id"]).vorgaenger_id = a["id"]
    db_session.commit()
    stufe = db_session.get(Mahnstufe, int(mb.rsplit("/", 1)[1]))
    assert mahnakte.entsprechender_posten(akte, stufe, a["id"]).id == mb_januar["id"]
