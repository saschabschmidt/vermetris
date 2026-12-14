"""Explizite Titelbuchungen mit erfundenen Mietkonto-Daten."""
from datetime import date
from decimal import Decimal

from sqlalchemy import select

from app.models import Forderung, Mietvertrag, Zahlung, ZahlungZuordnung
from app.services import analytics, datev, mietkonto, uebersicht
from test_betriebskosten import _ausgleich, _daten, _entwurf, _steuer, _uebernahme, stamm  # noqa: F401
from test_mahnwesen_abgleich import _akte, _posten


TAG = "2026-01-20"
TITELDATUM = "2026-01-15"


def _konto(client, vid):
    return _daten(client.get(f"/miete/vertraege/{vid}/mietkonto"))


def _jan_kaltmiete(client, vid, db_session):
    f = next(f for f in _konto(client, vid)["forderungen"]
             if f["monat"] == "2026-01-01" and f["typ"] == "kaltmiete")
    db_session.get(Forderung, f["id"]).betrag = Decimal("500")
    db_session.commit()
    return f["id"]


def _aufteilung(konto, zahlung):
    z = next(z for z in konto["zahlungen"] if z["id"] == zahlung["id"])
    return {zu["typ"]: (zu["betrag"], zu["methode"]) for zu in z["zuordnungen"]}


def _titelzahlung(client, vid, vorgang, *, betrag=100, titelanteil=100, zuordnungen=()):
    z = _daten(client.post("/miete/zahlungen", json={
        "mietvertrag_id": vid, "datum": TAG, "betrag": betrag, "status": "bezahlt",
        "zuordnungen": [{"forderung_id": fid, "betrag": wert} for fid, wert in zuordnungen],
    }), 201)
    mahn = _daten(client.post(vorgang + "/zahlungen", json={
        "datum": TAG, "betrag": titelanteil, "zahlung_id": z["id"], "anrechnung": "gesetzlich",
    }), 201)
    return z, mahn


def _buchungspfad(mahn):
    return f"/mahnwesen/zahlungen/{mahn['id']}/buchen"


def _ist_januar(client):
    return _daten(client.get("/miete/uebersicht", params={"jahr": 2026, "monat": 1}))["summen"]["ist"]


def _steuerzeilen(client, immo):
    return {z["zeile"]: z["betrag"] for z in _steuer(client, immo, 2026)["einnahmen"]}


def test_titelbuchung_auswertungen_veraltet_und_rueckgaengig(client, stamm, db_session):
    immo, vid = stamm
    fid = _jan_kaltmiete(client, vid, db_session)
    vorgang, stufe = _akte(client, vid, art="vollstreckungsbescheid", tag=TITELDATUM)
    kosten = _posten(client, stufe, "Gerichtskosten", 38, art="kosten", kostenart="gerichtskosten")
    _posten(client, stufe, "Erfasste Zinsen", 12, art="zinsen")
    _posten(client, stufe, "Testmiete", 500, forderung_ids=[fid])
    ist_vorher = _ist_januar(client)
    steuer_miete = "Mieteinnahmen (Kaltmiete, Stellplätze)"
    steuer_vorher = _steuerzeilen(client, immo)[steuer_miete]
    z, mahn = _titelzahlung(client, vid, vorgang, zuordnungen=[(fid, 100)])
    assert _aufteilung(_konto(client, vid), z) == {"kaltmiete": (100, "buchung")}
    buchen = _buchungspfad(mahn)
    gebucht = _daten(client.post(buchen))
    assert gebucht["gebucht_am"] and not gebucht["buchung_veraltet"]
    assert Decimal(gebucht["gebucht_rest"]) == 0
    konto = _konto(client, vid)
    assert _aufteilung(konto, z) == {
        "titelkosten": (38, "mahnwesen"), "titelzinsen": (12, "mahnwesen"), "kaltmiete": (50, "mahnwesen"),
    }
    assert _ist_januar(client) - ist_vorher == 50
    steuer = _steuerzeilen(client, immo)
    assert float(steuer[steuer_miete]) - float(steuer_vorher) == 50
    assert float(steuer["Zinsen aus Mietforderungen (Zufluss)"]) == 12
    assert float(steuer["Erstattete Verfahrenskosten (Zufluss)"]) == 38
    assert "Steuerliche Zuordnung mit der Steuerberatung klären" in _steuer(client, immo, 2026)["hinweise"]
    immo_saldo = uebersicht.portfolio(db_session, 2026, date(2026, 1, 31), immo)
    assert immo_saldo["summe"]["einnahmen"]["miete"] == 50
    assert immo_saldo["summe"]["einnahmen"]["titel"] == 50
    analysen = analytics.miete_monate(db_session, date(2026, 1, 31), 1, immo)
    assert analysen["punkte"][0]["zufluss"] == 50
    erwartete_gruppen = {"miete": Decimal("50"), "titelkosten": Decimal("38"), "titelzinsen": Decimal("12")}
    assert datev._mietzahlung_aufteilen(db_session.get(Zahlung, z["id"]), Decimal("100")) == (erwartete_gruppen, 0)
    auszug = _daten(client.get(f"/miete/vertraege/{vid}/kontoauszug"))
    assert {"Zinsen laut Titel", "Kosten laut Titel"} <= {x["text"] for x in auszug["zeilen"]}
    quelle = next(x for x in konto["zahlungen"] if x["id"] == z["id"])
    assert quelle["mahnvorgaenge"][0]["bezeichnung"] == "Testakte"
    znr = quelle["zuordnungen"][0]["id"]
    assert client.delete(f"/miete/zuordnungen/{znr}").status_code == 409
    assert client.patch(f"/miete/zahlungen/{z['id']}", json={"datum": "2026-01-22"}).status_code == 409
    posten, _ = _daten(client.get(vorgang + "/forderungsaufstellung"))["posten"][-2:]
    assert Decimal(posten["mietkonto_zum_bescheid"]) == 500
    assert Decimal(posten["mietkonto_heute"]) == 450

    _daten(client.put(f"/mahnwesen/posten/{kosten['id']}", json={**kosten, "betrag": 40}))
    assert _daten(client.get(vorgang))["zahlungen"][0]["buchung_veraltet"] is True
    assert _daten(client.post(buchen))["buchung_veraltet"] is False
    assert _aufteilung(_konto(client, vid), z) == {
        "titelkosten": (40, "mahnwesen"), "titelzinsen": (12, "mahnwesen"), "kaltmiete": (48, "mahnwesen"),
    }
    assert client.delete(buchen).status_code == 204
    konto = _konto(client, vid)
    assert _aufteilung(konto, z) == {}
    assert not any(f["typ"] in mietkonto.TITELFORDERUNGEN for f in konto["forderungen"])
    assert _daten(client.get(vorgang))["zahlungen"][0]["gebucht_am"] is None


def test_sollstellung_und_konditionswechsel_lassen_titelforderungen(client, stamm, db_session):
    _, vid = stamm
    vorgang, stufe = _akte(client, vid, art="vollstreckungsbescheid", tag=TITELDATUM)
    _posten(client, stufe, "Gerichtskosten", 38, art="kosten", kostenart="gerichtskosten")
    _posten(client, stufe, "Erfasste Zinsen", 12, art="zinsen")
    _, mahn = _titelzahlung(client, vid, vorgang, betrag=50, titelanteil=50)
    _daten(client.post(vorgang + "/zahlungen/buchen"))
    q = select(Forderung).where(Forderung.mahnzahlung_id == mahn["id"])
    vorher = [(f.id, f.typ, f.betrag) for f in db_session.scalars(q)]
    assert len(vorher) == 2

    v = db_session.get(Mietvertrag, vid)
    v.konditionen[0].kaltmiete = Decimal("510.00")
    v.konditionen[0].gueltig_ab = date(2026, 1, 5)
    monat = date(2026, 1, 1)
    mietkonto.sollstellung(db_session, v, monat, ab_monat=monat)
    db_session.commit()

    for id_, _, _ in vorher:
        assert client.post(f"/miete/forderungen/{id_}/an-kondition-angleichen").status_code == 422
    forderungen = db_session.scalars(q).all()
    assert [(f.id, f.typ, f.betrag) for f in forderungen] == vorher
    for f in forderungen:
        assert f.kondition_id is None and f.monat == monat
        assert f.faellig_am == f.von == f.bis == date.fromisoformat(TAG)
        assert f.tage == f.tage_im_monat == 1


def test_teilzahlung_behaelt_rest_und_andere_buchung(client, stamm, db_session):
    immo, vid = stamm
    fid = _jan_kaltmiete(client, vid, db_session)
    vorgang, stufe = _akte(client, vid, tag=TITELDATUM)
    _posten(client, stufe, "Gerichtskosten", 38, art="kosten", kostenart="gerichtskosten")
    _posten(client, stufe, "Unverknüpfte Hauptforderung", 500)
    quelle, erster = _titelzahlung(client, vid, vorgang, betrag=150, titelanteil=50, zuordnungen=[(fid, 150)])
    zweiter = _daten(client.post(vorgang + "/zahlungen", json={
        "datum": TAG, "betrag": 20, "zahlung_id": quelle["id"],
    }), 201)
    ohne = "Mietzahlungen ohne Zuordnung"
    vorher = _steuerzeilen(client, immo)
    _daten(client.post(vorgang + "/zahlungen/buchen"))
    z = next(z for z in _konto(client, vid)["zahlungen"] if z["id"] == quelle["id"])
    # Der Hauptforderungsanteil ohne verknüpfte Forderung geht auf die bisherige Zuordnung zurück.
    assert z["rest"] == 0 and z["verfuegbarer_rest"] == 0
    assert all(Decimal(m["gebucht_rest"]) == 0 for m in _daten(client.get(vorgang))["zahlungen"])
    nachher = _steuerzeilen(client, immo)
    assert float(nachher.get(ohne, 0)) == float(vorher.get(ohne, 0))
    assert sum(float(v) for v in nachher.values()) == sum(float(v) for v in vorher.values())
    assert _aufteilung(_konto(client, vid), quelle) == {
        "titelkosten": (38, "mahnwesen"), "kaltmiete": (112, "buchung"),
    }
    assert client.delete(_buchungspfad(erster)).status_code == 204
    daten = _daten(client.get(vorgang))["zahlungen"]
    assert daten[1]["id"] == zweiter["id"] and daten[1]["gebucht_am"]
    z = next(z for z in _konto(client, vid)["zahlungen"] if z["id"] == quelle["id"])
    assert z["rest"] == 38 and z["verfuegbarer_rest"] == 38


def test_titelrest_ohne_verknuepfte_forderung_bleibt_stehen(client, stamm, db_session):
    """Eine Zahlung auf den Titel tilgt keine anderen Mieten von selbst (keine Aufrechnung ohne Erklärung)."""
    immo, vid = stamm
    fid = _jan_kaltmiete(client, vid, db_session)
    vorgang, stufe = _akte(client, vid, tag=TITELDATUM)
    _posten(client, stufe, "Gerichtskosten", 38, art="kosten", kostenart="gerichtskosten")
    _posten(client, stufe, "Unverknüpfte Hauptforderung", 500)
    ohne = "Mietzahlungen ohne Zuordnung"
    vorher = _steuerzeilen(client, immo)
    quelle, mahn = _titelzahlung(client, vid, vorgang, betrag=100, titelanteil=50)
    gebucht = _daten(client.post(_buchungspfad(mahn)))
    # 12 € tilgen die Hauptforderung des Titels, haben aber keine verknüpfte Mietkonto-Forderung.
    assert (Decimal(gebucht["gebucht_rest"]), Decimal(gebucht["gebucht_ueberzahlung"])) == (12, 0)
    z = next(z for z in _konto(client, vid)["zahlungen"] if z["id"] == quelle["id"])
    assert z["rest"] == 62 and z["verfuegbarer_rest"] == 50
    assert _aufteilung(_konto(client, vid), quelle) == {"titelkosten": (38, "mahnwesen")}
    januar = next(f for f in _konto(client, vid)["forderungen"] if f["id"] == fid)
    assert januar["offen"] == 500
    nachher = _steuerzeilen(client, immo)
    assert float(nachher.get(ohne, 0)) - float(vorher.get(ohne, 0)) == 62
    # Ohne Überzahlung gibt es nichts aufzurechnen.
    assert client.get(f"/mahnwesen/zahlungen/{mahn['id']}/aufrechnung-vorschlag",
                      params={"erklaert_am": "2026-02-01"}).status_code == 422
    assert client.delete(_buchungspfad(mahn)).status_code == 204
    z = next(z for z in _konto(client, vid)["zahlungen"] if z["id"] == quelle["id"])
    assert z["rest"] == 100


def test_ueberzahlung_bleibt_guthaben_bis_zur_aufrechnung(client, stamm, db_session):
    _, vid = stamm
    fid = _jan_kaltmiete(client, vid, db_session)
    vorgang, stufe = _akte(client, vid, art="vollstreckungsbescheid", tag=TITELDATUM)
    _posten(client, stufe, "Testkosten", 100, art="kosten", kostenart="gerichtskosten")
    quelle, mahn = _titelzahlung(client, vid, vorgang, betrag=150, titelanteil=150)
    gebucht = _daten(client.post(_buchungspfad(mahn)))
    assert (Decimal(gebucht["gebucht_rest"]), Decimal(gebucht["gebucht_ueberzahlung"])) == (50, 50)
    assert next(f for f in _konto(client, vid)["forderungen"] if f["id"] == fid)["offen"] == 500

    pfad = f"/mahnwesen/zahlungen/{mahn['id']}"
    vorschlag = _daten(client.get(pfad + "/aufrechnung-vorschlag", params={"erklaert_am": "2026-02-01"}))
    assert sum(Decimal(v["vorschlag"]) for v in vorschlag) == 50
    assert [v["faellig_am"] for v in vorschlag] == sorted(v["faellig_am"] for v in vorschlag)
    assert client.post(pfad + "/aufrechnungen", json={
        "erklaert_am": "2026-01-10", "positionen": [{"forderung_id": fid, "betrag": 50}],
    }).status_code == 422  # vor der Zahlung
    assert client.post(pfad + "/aufrechnungen", json={
        "erklaert_am": "2026-02-01", "positionen": [{"forderung_id": fid, "betrag": 51}],
    }).status_code == 422  # mehr als die Überzahlung
    daten = _daten(client.post(pfad + "/aufrechnungen", json={
        "erklaert_am": "2026-02-01", "positionen": [{"forderung_id": fid, "betrag": 50}],
    }), 201)
    assert Decimal(daten["gebucht_rest"]) == 0
    assert [(a["forderung_id"], Decimal(a["betrag"]), a["erklaert_am"]) for a in daten["aufrechnungen"]] == [
        (fid, 50, "2026-02-01")]
    assert _aufteilung(_konto(client, vid), quelle) == {"titelkosten": (100, "mahnwesen"), "kaltmiete": (50, "aufrechnung")}
    zuordnung = next(zu for zu in next(z for z in _konto(client, vid)["zahlungen"] if z["id"] == quelle["id"])["zuordnungen"]
                     if zu["methode"] == "aufrechnung")
    assert client.delete(f"/miete/zuordnungen/{zuordnung['id']}").status_code == 409
    # Neu buchen behält die erklärte Aufrechnung.
    assert Decimal(_daten(client.post(_buchungspfad(mahn)))["gebucht_rest"]) == 0
    assert client.delete(f"/mahnwesen/aufrechnungen/{daten['aufrechnungen'][0]['id']}").status_code == 204
    assert Decimal(_daten(client.get(pfad))["gebucht_rest"]) == 50
    assert _aufteilung(_konto(client, vid), quelle) == {"titelkosten": (100, "mahnwesen")}


def test_nicht_gedeckte_titelbuchung_nennt_zahlung_und_bindung(client, stamm, db_session):
    _, vid = stamm
    fid = _jan_kaltmiete(client, vid, db_session)
    nk = next(f for f in _konto(client, vid)["forderungen"]
              if f["monat"] == "2026-01-01" and f["typ"] != "kaltmiete")
    vorgang, stufe = _akte(client, vid, art="vollstreckungsbescheid", tag=TITELDATUM)
    _posten(client, stufe, "Testmiete", 500, forderung_ids=[fid])
    z, mahn = _titelzahlung(client, vid, vorgang, zuordnungen=[(fid, 60)])
    db_session.add(ZahlungZuordnung(zahlung_id=z["id"], forderung_id=nk["id"], betrag=Decimal("40"),
                                    methode="betriebskosten"))
    db_session.commit()
    antwort = client.post(_buchungspfad(mahn))
    assert antwort.status_code == 409
    meldung = antwort.json()["detail"]
    assert "Zahlung vom 20.01.2026" in meldung and "nur 60,00 € frei" in meldung
    assert "aus einer Betriebskostenabrechnung" in meldung
    # Mit verringertem Betrag lässt sich buchen; die Zuordnung der Abrechnung bleibt.
    _daten(client.put(f"/mahnwesen/zahlungen/{mahn['id']}", json={
        "datum": TAG, "betrag": 60, "zahlung_id": z["id"], "anrechnung": "gesetzlich"}))
    _daten(client.post(_buchungspfad(mahn)))
    assert _aufteilung(_konto(client, vid), z)[nk["typ"]] == (40, "betriebskosten")


def test_ausgleich_mit_verknuepfter_mahnzahlung_laesst_sich_nicht_still_stornieren(client, stamm):
    _, vid = stamm
    a = _daten(_uebernahme(client, _entwurf(client, vid, 200)))
    a = _ausgleich(client, a, "nachzahlung", "2024-12-10", 150)
    ausgleich = a["ausgleiche"][0]
    vorgang, _ = _akte(client, vid, tag="2024-11-01")
    _daten(client.post(vorgang + "/zahlungen", json={
        "datum": "2024-12-10", "betrag": 150, "zahlung_id": ausgleich["zahlung_id"], "anrechnung": "gesetzlich",
    }), 201)
    antwort = client.post(f"/betriebskosten/ausgleiche/{ausgleich['id']}/stornieren", json={"grund": "Fehleingabe korrigiert"})
    assert antwort.status_code == 409
    assert "Mahnvorgang „Testakte“" in antwort.json()["detail"]



def test_nachforderung_zeigt_titeltilgung_und_offenen_rest(client, stamm):
    _, vid = stamm
    a = _daten(_uebernahme(client, _entwurf(client, vid, 300)))
    vorgang, stufe = _akte(client, vid, art="vollstreckungsbescheid", tag=TITELDATUM)
    _posten(client, stufe, "Betriebskosten", 300, forderung_ids=[a["forderung_id"]])
    _, mahn = _titelzahlung(client, vid, vorgang, betrag=300, titelanteil=300)
    _daten(client.post(_buchungspfad(mahn)))

    def abrechnung():
        return _daten(client.get(f"/betriebskosten/vertraege/{vid}"))[0]

    stand = abrechnung()
    assert stand["offen"] == stand["eingang_buchbar"] == 0
    assert stand["ausgleiche"] == []
    akte = _daten(client.get(vorgang))
    assert stand["titeltilgungen"] == [{"vorgang_id": akte["id"], "bezeichnung": akte["bezeichnung"],
                                      "betrag": 300, "zuletzt_am": TAG}]

    assert client.delete(_buchungspfad(mahn)).status_code == 204
    stand = abrechnung()
    assert stand["offen"] == stand["eingang_buchbar"] == 300
    assert stand["titeltilgungen"] == []
    assert client.delete(f"/mahnwesen/zahlungen/{mahn['id']}").status_code == 204

    for tag in (TAG, "2026-01-21"):
        z = _daten(client.post("/miete/zahlungen", json={
            "mietvertrag_id": vid, "datum": tag, "betrag": 100, "status": "bezahlt", "zuordnungen": [],
        }), 201)
        mahn = _daten(client.post(vorgang + "/zahlungen", json={"datum": tag, "betrag": 100, "zahlung_id": z["id"]}), 201)
        _daten(client.post(_buchungspfad(mahn)))
    stand = abrechnung()
    assert stand["offen"] == stand["eingang_buchbar"] == 100
    assert stand["titeltilgungen"] == [{"vorgang_id": akte["id"], "bezeichnung": akte["bezeichnung"],
                                      "betrag": 200, "zuletzt_am": "2026-01-21"}]


def test_eigene_gerichtskosten_ausgabe_und_erstattung(client, stamm, db_session):
    immo, vid = stamm
    vorgang, stufe = _akte(client, vid, art="vollstreckungsbescheid", tag=TITELDATUM)
    posten = _posten(client, stufe, "Gerichtskosten", 38, art="kosten", kostenart="gerichtskosten")
    postenpfad = f"/mahnwesen/posten/{posten['id']}"
    pfad = postenpfad + "/ausgabe"
    steuer_vorher = _steuer(client, immo, 2026)["werbungskosten_summe"]
    aufstellung_vorher = _daten(client.get(vorgang + "/forderungsaufstellung", params={"stichtag": TAG}))

    bezahlt = {"bezahlt_am": "2026-02-01"}
    assert client.post(pfad, json={}).status_code == 422
    erfassung = _daten(client.post(pfad, json=bezahlt), 201)
    ausgabe_id = erfassung["ausgabe_id"]
    assert Decimal(erfassung["ausgabe"]["betrag"]) == 38
    assert erfassung["ausgabe"]["bezahlt_am"] == "2026-02-01"
    ausgabe = _daten(client.get(f"/ausgaben/{ausgabe_id}"))
    assert ausgabe["immobilie_id"] == immo
    assert ausgabe["einheit_id"] == db_session.get(Mietvertrag, vid).einheit_id
    assert ausgabe["lieferant"] == "Gerichtskasse"
    assert ausgabe["summe"] == 38
    assert [(p["kategorie"], p["umlagefaehig"]) for p in ausgabe["positionen"]] == [("rechtsverfolgung", False)]
    assert client.post(pfad, json=bezahlt).status_code == 409
    assert _daten(client.get(vorgang + "/forderungsaufstellung", params={"stichtag": TAG})) == aufstellung_vorher
    assert _steuer(client, immo, 2026)["werbungskosten_summe"] - steuer_vorher == 38

    _, mahn = _titelzahlung(client, vid, vorgang, betrag=38, titelanteil=38)
    _daten(client.post(_buchungspfad(mahn)))
    assert _steuerzeilen(client, immo)["Erstattete Verfahrenskosten (Zufluss)"] == 38

    assert client.delete(pfad).status_code == 204
    assert _daten(client.get(postenpfad))["ausgabe_id"] is None
    assert client.get(f"/ausgaben/{ausgabe_id}").status_code == 200
    assert client.delete(f"/ausgaben/{ausgabe_id}").status_code == 204

    ausgabe_id = _daten(client.post(pfad, json=bezahlt), 201)["ausgabe_id"]
    assert client.delete(f"/ausgaben/{ausgabe_id}").status_code == 204
    assert _daten(client.get(postenpfad))["ausgabe_id"] is None


def test_rest_geht_auf_die_eigene_bisherige_zuordnung_zurueck(client, stamm, db_session):
    _, vid = stamm
    fid = _jan_kaltmiete(client, vid, db_session)
    vorgang, stufe = _akte(client, vid, art="vollstreckungsbescheid", tag=TITELDATUM)
    _posten(client, stufe, "Testkosten", 100, art="kosten", kostenart="gerichtskosten")
    quelle, mahn = _titelzahlung(client, vid, vorgang, betrag=150, titelanteil=150, zuordnungen=[(fid, 150)])
    gebucht = _daten(client.post(_buchungspfad(mahn)))
    # Der Titel braucht 100 €; die übrigen 50 € bleiben bei der Kaltmiete, der der Nutzer die Zahlung zugeordnet hatte.
    assert (Decimal(gebucht["gebucht_rest"]), Decimal(gebucht["gebucht_ueberzahlung"])) == (0, 0)
    aufteilung = _aufteilung(_konto(client, vid), quelle)
    assert aufteilung["titelkosten"] == (100, "mahnwesen") and aufteilung["kaltmiete"][0] == 50
    assert client.get(f"/mahnwesen/zahlungen/{mahn['id']}/aufrechnung-vorschlag",
                      params={"erklaert_am": "2026-02-01"}).status_code == 422


def test_aufrechnung_weitere_grenzen(client, stamm, db_session):
    _, vid = stamm
    fid = _jan_kaltmiete(client, vid, db_session)
    februar = next(f["id"] for f in _konto(client, vid)["forderungen"]
                   if f["monat"] == "2026-02-01" and f["typ"] == "kaltmiete")
    vorgang, stufe = _akte(client, vid, art="vollstreckungsbescheid", tag=TITELDATUM)
    _posten(client, stufe, "Testkosten", 100, art="kosten", kostenart="gerichtskosten")
    _, mahn = _titelzahlung(client, vid, vorgang, betrag=300, titelanteil=300)
    gebucht = _daten(client.post(_buchungspfad(mahn)))
    assert Decimal(gebucht["gebucht_ueberzahlung"]) == 200
    pfad = f"/mahnwesen/zahlungen/{mahn['id']}/aufrechnungen"

    def erklaeren(tag, *positionen):
        return client.post(pfad, json={"erklaert_am": tag, "positionen": [
            {"forderung_id": f, "betrag": b} for f, b in positionen]}).status_code

    assert erklaeren(date.fromordinal(date.today().toordinal() + 1).isoformat(), (fid, 50)) == 422  # Zukunft
    assert erklaeren(TAG, (februar, 50)) == 422  # am Erklärungstag noch nicht fällig
    assert erklaeren("2026-02-01", (999999, 50)) == 422  # keine Forderung dieses Vertrags
    assert erklaeren("2026-02-01", (fid, 120), (fid, 90)) == 422  # zusammen mehr als die Überzahlung
    assert erklaeren("2026-02-01", (fid, 120), (fid, 80)) == 201
    gebucht = _daten(client.get(f"/mahnwesen/zahlungen/{mahn['id']}"))
    assert Decimal(gebucht["gebucht_rest"]) == 0
    assert [Decimal(a["betrag"]) for a in gebucht["aufrechnungen"]] == [200]
