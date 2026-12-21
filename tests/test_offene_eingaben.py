"""Offene Eingaben je Einheit nach Arbeitsschritt."""
from datetime import date

import pytest

from app import zeitbasis

PFAD = "/einheiten/offene-eingaben"


@pytest.fixture(autouse=True)
def stichtag(monkeypatch):
    monkeypatch.setattr(zeitbasis, "heute", lambda: date(2026, 12, 21))


def _post(client, pfad, daten):
    r = client.post(pfad, json=daten)
    assert r.status_code in (200, 201), r.text
    return r.json()


def _einheit(client, objekt=None, **felder):
    objekt = objekt or _post(client, "/immobilien/", {"name": "TEST-Haus", "adresse": "TEST-Weg 1", "bundesland": "NW"})["id"]
    return objekt, _post(client, "/einheiten/", {"immobilie_id": objekt, "typ": "Wohnung", **felder})["id"]


def _erwerb(client, einheit, datum="2024-03-01", **felder):
    return _post(client, "/erwerbe", {"datum": datum, "kaufpreis": 200000, "einheit_ids": [einheit], **felder})["id"]


def _vertrag(client, einheit, start="2025-01-01", **felder):
    mieter = _post(client, "/miete/mieter", {"vorname": "TEST", "nachname": "TEST-Mieter"})["id"]
    return _post(client, "/miete/vertraege", {"einheit_id": einheit, "mieter_id": mieter, "startdatum": start,
                                              "erste_kondition": {"kaltmiete": 700}, **felder})["id"]


def _schritte(client, einheit):
    r = client.get(PFAD, params={"einheit_id": einheit})
    assert r.status_code == 200, r.text
    eintrag, = r.json()
    assert eintrag["einheit_id"] == einheit
    assert eintrag["anzahl"] == sum(len(s["eingaben"]) for s in eintrag["schritte"])
    return {s["schluessel"]: s for s in eintrag["schritte"]}


def _punkte(schritt):
    return {p["schluessel"]: p for p in schritt["eingaben"]}


def test_leere_einheit_meldet_nur_was_sicher_fehlt(client):
    _, einheit = _einheit(client)
    s = _schritte(client, einheit)
    assert s["mietkonto"]["status"] == "entfaellt" and "Kein laufender Mietvertrag" in s["mietkonto"]["hinweis"]
    assert s["weg"]["status"] == "entfaellt"
    assert s["kanzlei"]["titel"] == "Kanzleipaket 2025"
    assert set(_punkte(s["kanzlei"])) == {"erwerb", "aktenzeichen"}


def test_mietkonto_vollstaendig_und_luecke_in_den_konditionen(client):
    _, einheit = _einheit(client)
    vertrag = _vertrag(client, einheit)
    assert _schritte(client, einheit)["mietkonto"]["status"] == "vollstaendig"

    kondition = client.get(f"/miete/vertraege/{vertrag}/konditionen").json()[0]["id"]
    r = client.patch(f"/miete/konditionen/{kondition}", json={"gueltig_bis": "2026-10-31"})
    assert r.status_code == 200, r.text
    punkt = _punkte(_schritte(client, einheit)["mietkonto"])[f"kondition_{vertrag}"]
    assert punkt["text"] == "Miete für 2 Monate ab 11/2026 ergänzen."
    assert (punkt["ziel"], punkt["ziel_id"]) == ("vertrag", vertrag)


def test_uebernommener_vertrag_braucht_kontobeginn(client):
    _, einheit = _einheit(client)
    _erwerb(client, einheit)
    vertrag = _vertrag(client, einheit, start="2020-01-01")
    assert f"kontobeginn_{vertrag}" in _punkte(_schritte(client, einheit)["mietkonto"])
    r = client.patch(f"/miete/vertraege/{vertrag}", json={"konto_ab": "2024-03-01", "anfangssaldo": 0})
    assert r.status_code == 200, r.text
    assert _schritte(client, einheit)["mietkonto"]["status"] == "vollstaendig"


def test_bundesland_nur_ohne_festen_faelligkeitstag(client):
    objekt = _post(client, "/immobilien/", {"name": "TEST-Haus", "adresse": "TEST-Weg 1"})["id"]
    _, einheit = _einheit(client, objekt)
    vertrag = _vertrag(client, einheit)
    assert set(_punkte(_schritte(client, einheit)["mietkonto"])) == {"bundesland"}
    assert client.patch(f"/miete/vertraege/{vertrag}", json={"faelligkeitstag": 3}).status_code == 200
    assert _schritte(client, einheit)["mietkonto"]["status"] == "vollstaendig"


def test_stellplatz_im_vertrag_der_wohnung_und_ohne_weg(client):
    objekt, wohnung = _einheit(client)
    _, stellplatz = _einheit(client, objekt, typ="Stellplatz", mea_zaehler=1, mea_nenner=40)
    _vertrag(client, wohnung, weitere_einheit_ids=[stellplatz])
    s = _schritte(client, stellplatz)
    assert s["mietkonto"]["status"] == "entfaellt" and "anderen Einheit" in s["mietkonto"]["hinweis"]
    # Bruchteil am Flurstück allein ist keine WEG
    assert s["weg"]["status"] == "entfaellt"


def _abrechnung(client, einheit, **mehr):
    return _post(client, "/weg-abrechnungen", {
        "einheit_id": einheit, "von": "2025-01-01", "bis": "2025-12-31", "vorschuesse_soll": "3000.00",
        "positionen": [{"kategorie": "verwaltung", "bezeichnung": "TEST-Verwaltung", "gesamt": "300.00", "anteil": "300.00"}], **mehr})


def test_weg_punkte_verschwinden_mit_den_eingaben(client):
    _, einheit = _einheit(client, mea_zaehler=85, mea_nenner=1000)
    punkte = _punkte(_schritte(client, einheit)["weg"])
    assert set(punkte) == {"flaeche", "wirtschaftsplan", "jahresabrechnung"}
    assert "2025 beendete Wirtschaftsjahr" in punkte["jahresabrechnung"]["text"]

    assert client.patch(f"/einheiten/{einheit}", json={"flaeche": 60}).status_code == 200
    _abrechnung(client, einheit, vorschuesse_soll=None)
    assert set(_punkte(_schritte(client, einheit)["weg"])) == {"wirtschaftsplan", "vorschuesse"}
    _post(client, "/wirtschaftsplaene", {"einheit_id": einheit, "gueltig_ab": "2026-01-01", "hausgeld_monat": "250.00", "ruecklage_jahr": "600.00",
                                         "lieferant": "TEST-WEG",
                                         "positionen": [{"kategorie": "verwaltung", "bezeichnung": "TEST-Verwaltung", "jahresbetrag": "300.00"}]})
    assert set(_punkte(_schritte(client, einheit)["weg"])) == {"vorschuesse"}


@pytest.mark.parametrize("heute, faellig", [(date(2026, 12, 31), False), (date(2027, 1, 1), True)])
def test_naechste_abrechnung_folgt_auf_die_letzte(client, monkeypatch, heute, faellig):
    _, einheit = _einheit(client, mea_zaehler=85, mea_nenner=1000)
    _abrechnung(client, einheit)
    monkeypatch.setattr(zeitbasis, "heute", lambda: heute)
    punkte = _punkte(_schritte(client, einheit)["weg"])
    assert ("jahresabrechnung" in punkte) is faellig
    if faellig:
        assert "01.01.2026 bis 31.12.2026" in punkte["jahresabrechnung"]["text"]


def test_keine_jahresabrechnung_vor_dem_erwerb(client):
    _, einheit = _einheit(client, mea_zaehler=85, mea_nenner=1000)
    _erwerb(client, einheit, datum="2026-02-01")
    s = _schritte(client, einheit)
    assert "jahresabrechnung" not in _punkte(s["weg"])
    assert s["kanzlei"]["titel"] == "Kanzleipaket 2026"


def test_kanzleipaket_uebernimmt_punkte_des_erwerbs_und_offene_zinsen(client):
    objekt, einheit = _einheit(client, grundsteuer_aktenzeichen="TEST-1")
    erwerb = _erwerb(client, einheit)
    d = _post(client, "/finanzierung/darlehen", {
        "immobilie_id": objekt, "kreditgeber": "TEST-Bank", "ursprungsbetrag": 100000, "art": "annuitaet", "zinssatz": 3,
        "laufzeit_beginn": "2024-03-01", "rate": 500, "einheit_ids": [einheit]})["id"]
    ohne_angaben = _post(client, "/finanzierung/darlehen", {
        "immobilie_id": objekt, "kreditgeber": "TEST-Kasse", "ursprungsbetrag": 5000, "einheit_ids": [einheit]})["id"]
    punkte = _punkte(_schritte(client, einheit)["kanzlei"])
    im_erwerb = client.get(f"/erwerbe/{erwerb}").json()["offene_punkte"]
    assert {f"erwerb_{p['schluessel']}" for p in im_erwerb} | {f"darlehen_{d}", f"darlehen_{ohne_angaben}"} == set(punkte)
    assert punkte["erwerb_afa"]["ziel_id"] == erwerb and punkte["erwerb_afa"]["schritt"] == 5
    assert "Zinsen 2025" in punkte[f"darlehen_{d}"]["text"]
    assert "ergänzen" in punkte[f"darlehen_{ohne_angaben}"]["text"]


def test_angemietete_einheit(client):
    _, einheit = _einheit(client)
    _post(client, "/anmietungen", {"hauptvermieter": "TEST-Vermieter", "beginn": "2025-01-01",
                                   "einheiten": [{"einheit_id": einheit}]})
    s = _schritte(client, einheit)
    assert s["weg"]["status"] == s["kanzlei"]["status"] == "entfaellt"


def test_liste_aller_einheiten_und_unbekannte_einheit(client):
    objekt, erste = _einheit(client)
    _, zweite = _einheit(client, objekt)
    assert [x["einheit_id"] for x in client.get(PFAD).json()] == [erste, zweite]
    assert client.get(PFAD, params={"einheit_id": 999}).status_code == 404


def _darlehen(client, objekt, **felder):
    return _post(client, "/finanzierung/darlehen", {
        "immobilie_id": objekt, "kreditgeber": "TEST-Bank", "ursprungsbetrag": 100000, "art": "annuitaet", "zinssatz": 3,
        "laufzeit_beginn": "2024-03-01", "rate": 500, **felder})["id"]


def test_fehlender_zinssatz_und_abloesung_zum_jahresbeginn(client):
    objekt, einheit = _einheit(client)
    ohne = _darlehen(client, objekt, zinssatz=None)
    punkte = _punkte(_schritte(client, einheit)["kanzlei"])
    assert "Zinssatz ab 01.04.2024 ergänzen" in punkte[f"darlehen_{ohne}"]["text"]


def test_gemeinsames_darlehen_ist_gekennzeichnet(client):
    objekt, erste = _einheit(client)
    _, zweite = _einheit(client, objekt)
    d = _darlehen(client, objekt)
    for einheit in (erste, zweite):
        assert "gemeinsam für 2 Einheiten" in _punkte(_schritte(client, einheit)["kanzlei"])[f"darlehen_{d}"]["text"]


def test_am_ersten_januar_abgeloestes_darlehen_zaehlt_nicht(client, db_session):
    from app.models import Darlehen

    objekt, einheit = _einheit(client)
    d = _darlehen(client, objekt, zinssatz=None)
    db_session.get(Darlehen, d).abgeloest_am = date(2025, 1, 1)
    db_session.commit()
    assert f"darlehen_{d}" not in _punkte(_schritte(client, einheit)["kanzlei"])


def test_kuenftiger_vertrag_und_kuendigung_ohne_vertragsende(client):
    _, einheit = _einheit(client)
    vertrag = _vertrag(client, einheit, start="2027-01-15")
    s = _schritte(client, einheit)["mietkonto"]
    assert s["status"] == "entfaellt" and "15.01.2027" in s["hinweis"]

    _, zweite = _einheit(client)
    vertrag = _vertrag(client, zweite)
    kondition = client.get(f"/miete/vertraege/{vertrag}/konditionen").json()[0]["id"]
    assert client.patch(f"/miete/konditionen/{kondition}", json={"gueltig_bis": "2026-01-31"}).status_code == 200
    assert client.patch(f"/miete/vertraege/{vertrag}", json={"kuendigung_zum": "2026-01-31"}).status_code == 200
    assert set(_punkte(_schritte(client, zweite)["mietkonto"])) == {f"vertragsende_{vertrag}"}
    assert client.patch(f"/miete/vertraege/{vertrag}", json={"enddatum": "2026-01-31"}).status_code == 200
    assert _schritte(client, zweite)["mietkonto"]["status"] == "entfaellt"


def test_uebergang_mitten_im_monat(client, db_session):
    from app.models import Forderung

    _, einheit = _einheit(client)
    _erwerb(client, einheit, datum="2024-03-15")
    vertrag = _vertrag(client, einheit, start="2024-03-01")
    konto = client.get(f"/miete/vertraege/{vertrag}/mietkonto")
    assert konto.status_code == 200, konto.text
    schluessel = f"uebergangsmonat_{vertrag}"
    assert schluessel in _punkte(_schritte(client, einheit)["mietkonto"])
    forderung = db_session.query(Forderung).filter_by(mietvertrag_id=vertrag, monat=date(2024, 3, 1)).one().id
    r = client.post(f"/miete/forderungen/{forderung}/erlasse", json={"betrag": 316.13, "wirksam_am": "2024-03-15", "grund": "TEST-Anteil Verkäufer"})
    assert r.status_code == 201, r.text
    assert schluessel not in _punkte(_schritte(client, einheit)["mietkonto"])


def test_beendete_anmietung_nennt_den_erwerb(client):
    _, einheit = _einheit(client)
    _post(client, "/anmietungen", {"hauptvermieter": "TEST-Vermieter", "beginn": "2020-01-01", "ende": "2020-12-31",
                                   "einheiten": [{"einheit_id": einheit}]})
    s = _schritte(client, einheit)
    assert s["kanzlei"]["status"] == "entfaellt" and "erfasse den Erwerb" in s["kanzlei"]["hinweis"]


def test_kuenftiger_wirtschaftsplan_zaehlt_noch_nicht(client):
    _, einheit = _einheit(client, mea_zaehler=85, mea_nenner=1000)
    _post(client, "/wirtschaftsplaene", {"einheit_id": einheit, "gueltig_ab": "2027-01-01", "hausgeld_monat": "250.00", "lieferant": "TEST-WEG",
                                         "positionen": [{"kategorie": "verwaltung", "bezeichnung": "TEST-Verwaltung", "jahresbetrag": "300.00"}]})
    assert "wirtschaftsplan" in _punkte(_schritte(client, einheit)["weg"])


def _objektserie(db_session, objekt):
    from app.models import KostenVorlage, KostenVorlagePosition

    db_session.add(KostenVorlage(bezeichnung="TEST-Hausgeld", immobilie_id=objekt, turnus="monatlich", erster_termin=date(2025, 1, 1),
                                 positionen=[KostenVorlagePosition(kategorie="hausgeld_umlagefaehig", betrag=100, umlagefaehig=True)]))
    db_session.commit()


def test_hausgeld_am_objekt_und_stellplatz(client, db_session):
    objekt, stellplatz = _einheit(client, typ="Stellplatz")
    _objektserie(db_session, objekt)
    assert set(_punkte(_schritte(client, stellplatz)["weg"])) == {"mea", "jahresabrechnung"}
    _, wohnung = _einheit(client, objekt)
    s = _schritte(client, stellplatz)["weg"]
    assert s["status"] == "entfaellt" and "bei der Wohnung" in s["hinweis"]
    assert set(_punkte(_schritte(client, wohnung)["weg"])) == {"mea", "flaeche", "jahresabrechnung"}


def test_nebenkosten_ohne_zahlungsdatum(client):
    _, einheit = _einheit(client)
    position = {"art": "sonstiges", "betrag": 100, "status": "rechnung", "steuer": "finanzierung"}
    erwerb = _erwerb(client, einheit, nebenkosten_positionen=[position])
    punkt = _punkte(_schritte(client, einheit)["kanzlei"])["erwerb_nebenkosten_ohne_datum"]
    assert punkt["schritt"] == 4
    r = client.patch(f"/erwerbe/{erwerb}", json={"nebenkosten_positionen": [{**position, "bezahlt_am": "2024-04-01"}]})
    assert r.status_code == 200, r.text
    assert "erwerb_nebenkosten_ohne_datum" not in _punkte(_schritte(client, einheit)["kanzlei"])


def test_abfragen_wachsen_kaum_mit_der_zahl_der_einheiten(client, db_session):
    from sqlalchemy import event

    from app.models import Einheit
    from app.services import offene_eingaben

    def messen():
        db_session.expire_all()
        einheiten = db_session.query(Einheit).order_by(Einheit.id).all()
        zahl = [0]

        def zaehlen(*_):
            zahl[0] += 1

        event.listen(db_session.get_bind(), "before_cursor_execute", zaehlen)
        try:
            offene_eingaben.ermitteln(db_session, einheiten, date(2026, 12, 21))
        finally:
            event.remove(db_session.get_bind(), "before_cursor_execute", zaehlen)
        return zahl[0]

    def bestand(anzahl):
        for _ in range(anzahl):
            objekt, einheit = _einheit(client)
            _erwerb(client, einheit)
            _vertrag(client, einheit)
            _darlehen(client, objekt)

    bestand(2)
    wenige = messen()
    bestand(8)
    # Je Darlehen bleibt eine Abfrage für die schon übernommenen Zinsen samt Positionen.
    assert messen() - wenige <= 2 * 8
