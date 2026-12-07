"""Kündigung eines Mietvertrags: festhalten, Erinnerung in der Mietübersicht, Vertragsende bleibt unberührt."""
from datetime import date

from app.models import Einheit, Forderung, Immobilie, Mieter


def _vertrag(client, db_session):
    immo = Immobilie(name="Haus", adresse="A", bundesland="NW")
    db_session.add(immo)
    db_session.commit()
    e, m = Einheit(immobilie_id=immo.id, typ="Wohnung", bezeichnung="WE 1"), Mieter(vorname="M.", nachname="TEST-Becker")
    db_session.add_all([e, m])
    db_session.commit()
    r = client.post("/miete/vertraege", json={"einheit_id": e.id, "mieter_id": m.id, "startdatum": "2025-01-01", "erste_kondition": {"kaltmiete": 500}})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _zeile(client, vid, jahr=2026, monat=2):
    client.post("/miete/sollstellungen", params={"bis_monat": f"{jahr}-{monat:02d}-01"})
    return next(z for z in client.get("/miete/uebersicht", params={"jahr": jahr, "monat": monat}).json()["zeilen"] if z["mietvertrag_id"] == vid)


def test_kuendigung_erfassen_und_erinnern(client, db_session):
    vid = _vertrag(client, db_session)
    r = client.patch(f"/miete/vertraege/{vid}", json={"kuendigung_zum": "2026-03-31", "kuendigung_eingang": "2025-12-20", "kuendigung_durch": "mieter"})
    assert r.status_code == 200, r.text
    v = r.json()
    assert (v["kuendigung_zum"], v["kuendigung_durch"], v["enddatum"]) == ("2026-03-31", "mieter", None)
    z = _zeile(client, vid)
    assert z["gekuendigt_zum"] == "2026-03-31"
    assert any("gekündigt durch den Mieter zum 31.03.2026" in h and "noch nicht" in h for h in z["hinweise"])
    # Vertragsende übernehmen: Hinweis zum Vertragsende entfällt
    client.patch(f"/miete/vertraege/{vid}", json={"enddatum": "2026-03-31"})
    assert not any("noch nicht" in h for h in _zeile(client, vid)["hinweise"])


def test_kuendigung_vor_beginn_abgelehnt_und_entfernen(client, db_session):
    vid = _vertrag(client, db_session)
    assert client.patch(f"/miete/vertraege/{vid}", json={"kuendigung_zum": "2024-12-31"}).status_code == 422
    assert client.patch(f"/miete/vertraege/{vid}", json={"kuendigung_durch": "nachbar"}).status_code == 422
    client.patch(f"/miete/vertraege/{vid}", json={"kuendigung_zum": "2026-06-30"})
    assert client.patch(f"/miete/vertraege/{vid}", json={"kuendigung_zum": None}).json()["kuendigung_zum"] is None


def test_kategorie_kuendigung_fuer_dokumente(client):
    assert "kuendigung" in client.get("/dokumente/kategorien").json()


def _stellplatzvertrag(client, db_session, start="2025-01-01"):
    immo = Immobilie(name="Haus S", adresse="A", bundesland="NW")
    db_session.add(immo)
    db_session.commit()
    e = Einheit(immobilie_id=immo.id, typ="Stellplatz", bezeichnung="P 1")
    m = Mieter(vorname="T.", nachname="Stellplatz")
    db_session.add_all([e, m])
    db_session.commit()
    r = client.post("/miete/vertraege", json={"einheit_id": e.id, "mieter_id": m.id, "startdatum": start,
                                               "erste_kondition": {"stellplatzmiete": 80}})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _monate(client, vid):
    return sorted(f["monat"] for f in client.get(f"/miete/vertraege/{vid}/mietkonto").json()["forderungen"])


def test_forderungen_nach_vertragsende_werden_entfernt(client, db_session):
    """Historischer Vertrag: Sollstellung lief über das später erfasste Vertragsende hinaus."""
    vid = _stellplatzvertrag(client, db_session)
    assert client.post("/miete/sollstellungen", params={"bis_monat": "2026-11-01"}).status_code == 200
    assert any(m > "2026-06-01" for m in _monate(client, vid))
    r = client.patch(f"/miete/vertraege/{vid}", json={"kuendigung_zum": "2026-06-30", "kuendigung_durch": "mieter",
                                                       "enddatum": "2026-06-30"})
    assert r.status_code == 200, r.text
    assert _monate(client, vid)[-1] == "2026-06-01"
    client.post("/miete/sollstellungen", params={"bis_monat": "2026-11-01"})
    konto = client.get(f"/miete/vertraege/{vid}/mietkonto").json()
    assert all(f["monat"] <= "2026-06-01" for f in konto["forderungen"])
    assert not any(f["offen"] > 0 for f in konto["forderungen"] if f["monat"] > "2026-06-01")


def test_forderung_mit_zahlung_nach_vertragsende_bleibt_mit_hinweis(client, db_session):
    """Zahlungen/Erlasse schützen vor dem Löschen; die Sollstellung meldet den Hinweis."""
    vid = _stellplatzvertrag(client, db_session)
    client.post("/miete/sollstellungen", params={"bis_monat": "2026-11-01"})
    konto = client.get(f"/miete/vertraege/{vid}/mietkonto").json()
    sep = next(f for f in konto["forderungen"] if f["monat"] == "2026-09-01")
    zid = client.post("/miete/zahlungen", json={"mietvertrag_id": vid, "datum": "2026-09-05", "betrag": 40}).json()["id"]
    assert client.post(f"/miete/zahlungen/{zid}/zuordnungen", json=[{"forderung_id": sep["id"], "betrag": 40}]).status_code == 201
    client.patch(f"/miete/vertraege/{vid}", json={"enddatum": "2026-06-30"})
    r = client.post(f"/miete/vertraege/{vid}/sollstellung", params={"bis_monat": "2026-11-01"})
    assert r.status_code == 200, r.text
    assert any("09/2026" in h and "liegt nach dem Vertragsende" in h for h in r.json()["hinweise"])
    monate = _monate(client, vid)
    assert "2026-09-01" in monate and "2026-07-01" not in monate and "2026-11-01" not in monate
    konto = client.get(f"/miete/vertraege/{vid}/mietkonto").json()
    assert next(f for f in konto["forderungen"] if f["monat"] == "2026-09-01")["offen"] == 40


def test_teilsynchronisation_ohne_vertragsende_laesst_zukuenftige_forderungen(client, db_session):
    """Synchronisation nur bis bis_monat: Monate danach bleiben ohne Vertragsende erhalten."""
    vid = _stellplatzvertrag(client, db_session)
    client.post("/miete/sollstellungen", params={"bis_monat": "2026-11-01"})
    client.post("/miete/sollstellungen", params={"bis_monat": "2026-06-01"})
    # Datumsunabhängig: Das Anlegen des Vertrags stellt bis zum aktuellen Monat soll (ab 12/2026 also auch Dezember).
    # Geprüft wird, dass die Monate nach bis_monat erhalten bleiben.
    assert {"2026-07-01", "2026-08-01", "2026-09-01", "2026-10-01", "2026-11-01"} <= set(_monate(client, vid))


def test_mietkonto_get_bleibt_lesend_und_zeigt_vertragsende_hinweis(client, db_session):
    """GET /mietkonto: Zuordnung und Erlass nach Vertragsende bleiben mit unveränderten
    offenen Beträgen erhalten und erzeugen den Hinweis mit Datum; das GET mutiert nichts."""
    vid = _stellplatzvertrag(client, db_session)
    client.post("/miete/sollstellungen", params={"bis_monat": "2026-11-01"})
    konto = client.get(f"/miete/vertraege/{vid}/mietkonto").json()
    sep = next(f for f in konto["forderungen"] if f["monat"] == "2026-09-01")
    okt = next(f for f in konto["forderungen"] if f["monat"] == "2026-10-01")
    zid = client.post("/miete/zahlungen", json={"mietvertrag_id": vid, "datum": "2026-09-05", "betrag": 40}).json()["id"]
    assert client.post(f"/miete/zahlungen/{zid}/zuordnungen", json=[{"forderung_id": sep["id"], "betrag": 40}]).status_code == 201
    r = client.post(f"/miete/forderungen/{okt['id']}/erlasse", json={"betrag": 80, "grund": "Stellplatz nicht nutzbar"})
    assert r.status_code == 201, r.text
    client.patch(f"/miete/vertraege/{vid}", json={"enddatum": "2026-06-30"})

    anzahl_vorher = db_session.query(Forderung).filter_by(mietvertrag_id=vid).count()
    erster = client.get(f"/miete/vertraege/{vid}/mietkonto")
    zweiter = client.get(f"/miete/vertraege/{vid}/mietkonto")
    assert erster.status_code == 200 and zweiter.status_code == 200
    assert erster.json() == zweiter.json()
    assert db_session.query(Forderung).filter_by(mietvertrag_id=vid).count() == anzahl_vorher

    konto = zweiter.json()
    monate = sorted(f["monat"] for f in konto["forderungen"])
    assert monate[-1] == "2026-10-01" and "2026-07-01" not in monate and "2026-11-01" not in monate
    sep_n = next(f for f in konto["forderungen"] if f["monat"] == "2026-09-01")
    okt_n = next(f for f in konto["forderungen"] if f["monat"] == "2026-10-01")
    assert (sep_n["betrag"], sep_n["offen"]) == (80.0, 40.0)
    assert (okt_n["betrag"], okt_n["offen"]) == (80.0, 0.0)
    assert sum(z["betrag"] for z in konto["zahlungen"]) == 40.0
    for monat in ("09/2026", "10/2026"):
        assert any(f"{monat}: liegt nach dem Vertragsende (30.06.2026)" in h for h in konto["hinweise"])
