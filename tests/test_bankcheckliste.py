"""Checkliste der Unterlagen für die Bank und Energieausweis am Haus (nur erfundene TEST-Werte)."""
from datetime import date
from types import SimpleNamespace as NS

import pytest

from app.models import Massnahme
from app.models_bankunterlagen import Energieausweis, UnterlageAbwahl
from app.models_grundriss import Grundriss
from app.models_weg import WegAbrechnung, Wirtschaftsplan

STICHTAG = "2026-06-30"


@pytest.fixture(autouse=True)
def ablage(tmp_path, monkeypatch):
    ort = tmp_path / "ablage"
    ort.mkdir()
    monkeypatch.setenv("VERMETRIS_DOCUMENTS_DIR", str(ort))


def _neu(client, pfad, **daten):
    r = client.post(pfad, json=daten)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _datei(client, typ, ziel, kategorie, datum=None):
    _datei.nr = getattr(_datei, "nr", 0) + 1
    daten = {"objekt_typ": typ, "objekt_id": ziel, "kategorie": kategorie, **({"dokument_datum": datum} if datum else {})}
    r = client.post("/dokumente", data=daten, files={"datei": (f"TEST-{kategorie}-{_datei.nr}.pdf", b"%%PDF-1.4\n%%%d\n%%%%EOF\n" % _datei.nr, "application/pdf")})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _liste(client, *einheiten, stichtag=STICHTAG):
    r = client.get("/bankunterlagen/checkliste", params={"stichtag": stichtag, **({"einheit_ids": einheiten} if einheiten else {})})
    assert r.status_code == 200, r.text
    return r.json()


def _zeile(client, art, ort_id=None, **params):
    [z] = [z for z in _liste(client, **params)["zeilen"] if z["art"] == art and ort_id in (None, z["ort_id"])]
    return z


def _ids(zeile):
    return [d["id"] for d in zeile["dokumente"]]


@pytest.fixture
def weg(client):
    """Wohnung und Stellplatz einer WEG aus einem Kauf, die Wohnung vermietet."""
    haus = _neu(client, "/immobilien/", name="TEST-WEG", adresse="TEST-Allee 5")
    w = _neu(client, "/einheiten/", immobilie_id=haus, typ="Wohnung", bezeichnung="TEST-W1", flaeche=50, mea_zaehler=100, mea_nenner=1000)
    sp = _neu(client, "/einheiten/", immobilie_id=haus, typ="Stellplatz", bezeichnung="TEST-SP")
    kauf = _neu(client, "/erwerbe", bezeichnung="TEST-Kauf", datum="2021-03-01", kaufpreis=150000, nebenkosten=0, einheit_ids=[w, sp])
    mieter = _neu(client, "/miete/mieter", vorname="TEST", nachname="TEST-Partei")
    vertrag = _neu(client, "/miete/vertraege", einheit_id=w, weitere_einheit_ids=[sp], mieter_id=mieter, startdatum="2025-01-01", erste_kondition={"kaltmiete": 500})
    return NS(haus=haus, w=w, sp=sp, kauf=kauf, vertrag=vertrag)


def test_umfang_je_haus_erwerb_und_einheit(client, weg):
    haus = _neu(client, "/immobilien/", name="TEST-Haus", adresse="TEST-Weg 1")
    h1, h2 = (_neu(client, "/einheiten/", immobilie_id=haus, typ="Wohnung", bezeichnung=f"TEST-H{i}", flaeche=80) for i in (1, 2))
    liste = _liste(client)
    assert liste["fristen"] == {"grundbuch": 3, "gebaeudeversicherung": 12}
    assert {z["status"] for z in liste["zeilen"]} == {"fehlt"} and all(z["aktiv"] for z in liste["zeilen"])
    arten = {}
    for z in liste["zeilen"]:
        arten.setdefault((z["ort_typ"], z["ort_id"]), []).append(z["art"])
    am_haus = ["energieausweis", "flurkarte", "gebaeudeversicherung", "modernisierungen"]
    assert arten == {
        ("immobilie", weg.haus): ["teilungserklaerung", "weg_protokoll", *am_haus],
        ("erwerb", weg.kauf): ["kaufvertrag"],
        ("einheit", weg.w): ["grundbuch", "wohnflaeche", "grundriss", "wirtschaftsplan", "weg_abrechnung", "mietvertrag"],
        ("einheit", weg.sp): ["grundbuch"],
        # Ungeteiltes Haus: ein Grundbuch für alles, keine WEG-Unterlagen
        ("immobilie", haus): ["grundbuch", *am_haus],
        ("einheit", h1): ["wohnflaeche", "grundriss"], ("einheit", h2): ["wohnflaeche", "grundriss"],
    }
    assert [z["ort"] for z in _liste(client, h2)["zeilen"] if z["ort_typ"] == "einheit"] == ["TEST-H2"] * 2
    assert _zeile(client, "mietvertrag")["personenbezogen"] is True


def test_grundbuch_am_erwerb_gilt_fuer_alle_einheiten_und_veraltet(client, weg):
    alt = _datei(client, "einheit", weg.w, "grundbuch", "2025-01-10")
    z = _zeile(client, "grundbuch", weg.w)
    assert (z["status"], z["datum"], _ids(z)) == ("veraltet", "2025-01-10", [alt])
    assert [o["typ"] for o in z["ablageorte"]] == ["einheit", "erwerb"]
    neu = _datei(client, "erwerb", weg.kauf, "grundbuch", "2026-03-30")
    for einheit in (weg.w, weg.sp):
        z = _zeile(client, "grundbuch", einheit)
        assert (z["status"], z["datum"], _ids(z)) == ("vorhanden", "2026-03-30", [neu]), einheit
    assert _zeile(client, "grundbuch", weg.w, stichtag="2026-07-01")["status"] == "veraltet"
    assert client.put("/bankunterlagen/fristen/grundbuch", json={"monate": 6}).status_code == 204
    assert _zeile(client, "grundbuch", weg.w, stichtag="2026-07-01")["status"] == "vorhanden"
    assert client.put("/bankunterlagen/fristen/grundbuch", json={"monate": 0}).status_code == 422
    assert client.put("/bankunterlagen/fristen/kaufvertrag", json={"monate": 6}).status_code == 404


def test_ohne_datum_ist_das_alter_unbekannt(client, weg):
    dok = _datei(client, "immobilie", weg.haus, "sonstiges")
    assert _zeile(client, "gebaeudeversicherung")["status"] == "fehlt"
    assert client.patch(f"/dokumente/{dok}", json={"kategorie": "gebaeudeversicherung"}).status_code == 200
    z = _zeile(client, "gebaeudeversicherung")
    assert (z["status"], z["text"]) == ("veraltet", "Datum des Dokuments fehlt, das Alter ist unbekannt")
    assert client.patch(f"/dokumente/{dok}", json={"dokument_datum": "2025-06-30"}).status_code == 200
    assert _zeile(client, "gebaeudeversicherung")["status"] == "vorhanden"
    assert client.delete(f"/dokumente/{dok}").status_code == 204
    assert _zeile(client, "gebaeudeversicherung")["status"] == "fehlt"


def test_weg_unterlagen_aus_der_erfassung(client, db_session, weg):
    plan_datei = _datei(client, "einheit", weg.w, "abrechnung")  # ältere Uploads tragen die allgemeine Kategorie
    plan = Wirtschaftsplan(einheit_id=weg.w, gueltig_ab=date(2026, 1, 1), hausgeld_monat=250, ruecklage_jahr=0)
    abrechnung = WegAbrechnung(einheit_id=weg.w, von=date(2024, 1, 1), bis=date(2024, 12, 31))
    db_session.add_all([plan, abrechnung, Wirtschaftsplan(einheit_id=weg.w, gueltig_ab=date(2026, 12, 1), hausgeld_monat=260, ruecklage_jahr=0)])
    db_session.commit()
    z = _zeile(client, "wirtschaftsplan")
    assert (z["status"], z["datum"], z["text"]) == ("fehlt", "2026-01-01", "Plan ab 01.01.2026 erfasst, Dokument fehlt")
    plan.dokument_id = plan_datei
    db_session.commit()
    assert (_zeile(client, "wirtschaftsplan")["status"], _ids(_zeile(client, "wirtschaftsplan"))) == ("vorhanden", [plan_datei])
    datei = _datei(client, "einheit", weg.w, "weg_abrechnung")
    z = _zeile(client, "weg_abrechnung")
    assert (z["status"], z["text"], _ids(z)) == ("vorhanden", "Abrechnung bis 31.12.2024", [datei])
    abrechnung.von, abrechnung.bis = date(2023, 1, 1), date(2023, 12, 31)
    db_session.commit()
    assert _zeile(client, "weg_abrechnung")["status"] == "veraltet"

    protokolle = [_datei(client, "immobilie", weg.haus, "weg_protokoll", f"{jahr}-05-10") for jahr in (2022, 2023, 2024, 2025)]
    z = _zeile(client, "weg_protokoll")
    assert (z["status"], _ids(z)) == ("vorhanden", protokolle[:0:-1])


def test_digitaler_grundriss_und_modernisierungen(client, db_session, weg):
    db_session.add_all([
        Grundriss(einheit_id=weg.w, gueltig_ab=date(2025, 1, 1), modell={}, format_version="1", wohnflaeche_berechnet=50, status="geprueft"),
        Massnahme(titel="TEST-Heizung erneuert", immobilie_id=weg.haus, status="erledigt", gemeldet_am=date(2024, 1, 1), erledigt_am=date(2024, 5, 1)),
        Massnahme(titel="TEST-Bad saniert", immobilie_id=weg.haus, einheit_id=weg.w, status="erledigt", gemeldet_am=date(2025, 1, 1), erledigt_am=date(2025, 5, 1)),
        Massnahme(titel="TEST-Dach offen", immobilie_id=weg.haus, status="beauftragt", gemeldet_am=date(2025, 1, 1)),
    ])
    db_session.commit()
    z = _zeile(client, "grundriss")
    assert (z["status"], z["text"], z["dokumente"]) == ("vorhanden", "Geprüfte digitale Fassung", [])
    z = _zeile(client, "modernisierungen")
    assert (z["status"], z["text"], z["ablageorte"]) == ("vorhanden", "2025: TEST-Bad saniert; 2024: TEST-Heizung erneuert", [])


def test_abwahl_gilt_je_ort_und_verschwindet_mit_der_einheit(client, db_session, weg):
    bedarf = dict(art="grundbuch", ort_typ="einheit", ort_id=weg.sp, benoetigt=False)
    for _ in range(2):
        assert client.put("/bankunterlagen/bedarf", json=bedarf).status_code == 204
    assert (_zeile(client, "grundbuch", weg.sp)["aktiv"], _zeile(client, "grundbuch", weg.w)["aktiv"]) == (False, True)
    assert client.put("/bankunterlagen/bedarf", json=bedarf | {"benoetigt": True}).status_code == 204
    assert _zeile(client, "grundbuch", weg.sp)["aktiv"] is True
    assert client.put("/bankunterlagen/bedarf", json=bedarf | {"art": "gibtsnicht"}).status_code == 422
    assert client.put("/bankunterlagen/bedarf", json=bedarf | {"ort_id": 9999}).status_code == 404

    haus = _neu(client, "/immobilien/", name="TEST-Leer", adresse="TEST-Weg 9")
    einheit = _neu(client, "/einheiten/", immobilie_id=haus, typ="Wohnung", bezeichnung="TEST-L")
    assert client.put("/bankunterlagen/bedarf", json=bedarf | {"ort_id": einheit}).status_code == 204
    assert client.put(f"/immobilien/{haus}/energieausweis", json={"klasse": "C"}).status_code == 200
    assert client.delete(f"/einheiten/{einheit}").status_code == 204
    assert client.delete(f"/immobilien/{haus}").status_code == 204
    assert (db_session.query(UnterlageAbwahl).count(), db_session.query(Energieausweis).count()) == (0, 0)


def test_energieausweis_erfassen_und_ablauf(client, weg, pdf_text):
    pfad = f"/immobilien/{weg.haus}/energieausweis"
    leer = dict.fromkeys(("art", "kennwert", "klasse", "energietraeger", "ausgestellt_am", "gueltig_bis"))
    assert client.get(pfad).json() == leer
    datei = _datei(client, "immobilie", weg.haus, "energieausweis")
    assert _zeile(client, "energieausweis")["text"] == "„Gültig bis“ am Objekt eintragen, damit der Ablauf auffällt"
    daten = {"art": "bedarf", "kennwert": 95.5, "klasse": "C", "energietraeger": "TEST-Gas", "ausgestellt_am": "2016-07-01", "gueltig_bis": "2026-06-30"}
    assert client.put(pfad, json=daten).json() == daten | {"kennwert": "95.50"}
    z = _zeile(client, "energieausweis")
    text = "Klasse C, 95,5 kWh/(m²·a), Bedarfsausweis, TEST-Gas, ausgestellt am 01.07.2016, gültig bis 30.06.2026"
    assert (z["status"], z["datum"], z["text"], _ids(z)) == ("vorhanden", "2016-07-01", text, [datei])
    assert _zeile(client, "energieausweis", stichtag="2026-07-01")["status"] == "veraltet"
    for falsch in ({"klasse": "I"}, {"kennwert": 0}, {"ausgestellt_am": "2026-01-02", "gueltig_bis": "2026-01-01"}):
        assert client.put(pfad, json=falsch).status_code == 422, falsch

    bericht = pdf_text(client.get("/banktabellen/bericht.pdf", params={"stichtag": STICHTAG, "einheit_ids": [weg.w, weg.sp], "je_erwerb": True}))
    assert "Energieausweis" in bericht and "Klasse C, 95,5 kWh" in bericht
    assert "Energieausweis" not in pdf_text(client.get("/banktabellen/bericht.pdf", params={"stichtag": STICHTAG, "einheit_ids": [weg.sp]}))

    assert client.put(pfad, json={"energietraeger": " "}).json() == leer
    assert client.put("/immobilien/9999/energieausweis", json={}).status_code == 404


def test_nur_mit_anmeldung(client, weg):
    client.headers.pop("X-Vermetris-CSRF")
    client.cookies.clear()
    for pfad in ("/bankunterlagen/checkliste", f"/immobilien/{weg.haus}/energieausweis"):
        assert client.get(pfad).status_code == 401, pfad


def test_fremde_einheiten_werden_genannt(client, weg):
    _neu(client, "/erwerbe", bezeichnung="TEST-Später", datum="2026-08-01", kaufpreis=1000, nebenkosten=0,
         einheit_ids=[spaeter := _neu(client, "/einheiten/", immobilie_id=weg.haus, typ="Wohnung", bezeichnung="TEST-W9")])
    liste = _liste(client, spaeter)
    assert (liste["zeilen"], liste["hinweise"]) == ([], ["Ohne Unterlagen, weil am Stichtag nicht im eigenen Bestand: TEST-W9."])
