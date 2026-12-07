"""Vertragsparteien-API: POST mit parteien, Partei-Routen, Regeln a–d, Zugriff.

Fachliche Regeln: enddatum=null ist unbefristet, nicht „nicht übergeben“),
Beleg/Notiz getrennt je Ereignis: eintritt_* / austritt_*).
"""
from datetime import date
from decimal import Decimal

from app import security
from app.models import Einheit, Forderung, Immobilie, Mieter, Mietvertrag, MietvertragPartei
from app.models_auth import BenutzerEigentuemer, Rolle
from app.models_extensions import Dokument, Eigentuemer, EigentumsAnteil
from app.services import benutzer, vertragsparteien

PASSWORT = "TEST-Passwort-lang-genug-Parteien"


def _einheit(db) -> Einheit:
    immo = Immobilie(name="TEST-Haus WG", adresse="TEST-Straße 1")
    db.add(immo)
    db.commit()
    einheit = Einheit(immobilie_id=immo.id, typ="Wohnung", bezeichnung="TEST-WE 1")
    db.add(einheit)
    db.commit()
    return einheit


def _mieter(db, vorname: str, nachname: str) -> Mieter:
    m = Mieter(vorname=vorname, nachname=nachname)
    db.add(m)
    db.commit()
    return m


def _dokument(db, vertrag_id: int, name="TEST-Nachtrag.pdf") -> Dokument:
    dok = Dokument(objekt_typ="mietvertrag", objekt_id=vertrag_id, kategorie="nachtrag",
                   dateiname=name, pfad=f"TEST/vertraege/{name}", hochgeladen_am=date(2026, 6, 30))
    db.add(dok)
    db.commit()
    return dok


def _vertrag_anlegen(client, einheit_id: int, parteien: list[dict], startdatum="2026-01-01", enddatum="2026-12-31") -> dict:
    r = client.post("/miete/vertraege", json={
        "einheit_id": einheit_id, "startdatum": startdatum, "enddatum": enddatum, "parteien": parteien,
    })
    assert r.status_code == 201, r.text
    return r.json()


def test_fall_1_ehepaar_ueber_parteien(client, db_session):
    """Abnahmefall 1: Ehepaar TEST-Muster über parteien; mieter_id = erste Partei (Anna)."""
    einheit = _einheit(db_session)
    anna = _mieter(db_session, "TEST-Anna", "TEST-Muster")
    ben = _mieter(db_session, "TEST-Ben", "TEST-Muster")
    daten = _vertrag_anlegen(client, einheit.id, [{"mieter_id": anna.id}, {"mieter_id": ben.id}])
    assert daten["mieter_id"] == anna.id
    assert [(p["mieter_id"], p["reihenfolge"], p["name"], p["eintritt"], p["austritt"]) for p in daten["parteien"]] == [
        (anna.id, 1, "TEST-Anna TEST-Muster", None, None),
        (ben.id, 2, "TEST-Ben TEST-Muster", None, None),
    ]
    g = client.get(f"/miete/vertraege/{daten['id']}").json()
    assert [p["mieter_id"] for p in g["parteien"]] == [anna.id, ben.id]


def test_create_genau_eine_angabe(client, db_session):
    """POST /miete/vertraege: genau eine von mieter_id oder parteien."""
    einheit = _einheit(db_session)
    anna = _mieter(db_session, "TEST-Anna", "TEST-Muster")
    basis = {"einheit_id": einheit.id, "startdatum": "2026-01-01"}
    r = client.post("/miete/vertraege", json={**basis, "mieter_id": anna.id, "parteien": [{"mieter_id": anna.id}]})
    assert r.status_code == 422
    r = client.post("/miete/vertraege", json=basis)
    assert r.status_code == 422
    r = client.post("/miete/vertraege", json={**basis, "mieter_id": anna.id})
    assert r.status_code == 201, r.text
    assert [p["mieter_id"] for p in r.json()["parteien"]] == [anna.id]


def test_fall_2_wg_ueber_parteien_routen(client, db_session):
    """Abnahmefall 2 über die neuen Routen: C Austritt 30.06.2026, D Eintritt 01.07.2026."""
    einheit = _einheit(db_session)
    a = _mieter(db_session, "TEST-V", "TEST-A")
    b = _mieter(db_session, "TEST-V", "TEST-B")
    c = _mieter(db_session, "TEST-V", "TEST-C")
    d = _mieter(db_session, "TEST-V", "TEST-D")
    daten = _vertrag_anlegen(client, einheit.id, [{"mieter_id": x.id} for x in (a, b, c)])
    vid = daten["id"]
    partei_c = next(p for p in daten["parteien"] if p["mieter_id"] == c.id)
    r = client.post(f"/miete/vertraege/{vid}/parteien/{partei_c['id']}/austritt",
                    json={"austritt": "2026-06-30", "austritt_notiz": "TEST-Austritt C zum 30.06."})
    assert r.status_code == 200, r.text
    r = client.post(f"/miete/vertraege/{vid}/parteien",
                    json={"mieter_id": d.id, "eintritt": "2026-07-01", "eintritt_notiz": "TEST-Eintritt D zum 01.07."})
    assert r.status_code == 201, r.text
    g = client.get(f"/miete/vertraege/{vid}").json()
    parteien = {p["mieter_id"]: p for p in g["parteien"]}
    assert parteien[c.id]["austritt"] == "2026-06-30"
    assert parteien[d.id]["eintritt"] == "2026-07-01"
    assert parteien[d.id]["reihenfolge"] == 4
    db_session.expire_all()
    vertrag = db_session.get(Mietvertrag, vid)
    # namen_am liefert Vollnamen (Fachentscheidung 02.12.2026)
    assert vertragsparteien.namen_am(vertrag, date(2026, 3, 31)) == "TEST-V TEST-A / TEST-V TEST-B / TEST-V TEST-C"
    assert vertragsparteien.namen_am(vertrag, date(2026, 7, 31)) == "TEST-V TEST-A / TEST-V TEST-B / TEST-V TEST-D"


def test_fall_3_austritt_letzter_partei_vor_vertragsende_422(client, db_session):
    """Abnahmefall 3: Austritt der letzten Partei vor Vertragsende ohne Eintritt → 422 (Regel a)."""
    einheit = _einheit(db_session)
    a = _mieter(db_session, "TEST-V", "TEST-A")
    daten = _vertrag_anlegen(client, einheit.id, [{"mieter_id": a.id}])
    vid = daten["id"]
    r = client.post(f"/miete/vertraege/{vid}/parteien/{daten['parteien'][0]['id']}/austritt",
                    json={"austritt": "2026-06-30", "austritt_notiz": "TEST-letzte Partei zieht aus"})
    assert r.status_code == 422, r.text
    assert "keine Partei" in r.json()["detail"]
    g = client.get(f"/miete/vertraege/{vid}").json()
    assert g["parteien"][0]["austritt"] is None  # unverändert gespeichert


def test_ohne_beleg_ohne_notiz_422_mit_notiz_ok_mit_beleg_ohne_notiz_ok(client, db_session):
    """Vorläufige Regel (01.12.2026), je Ereignis getrennt: ohne Beleg nur mit Notiz (≥ 5 Zeichen)."""
    einheit = _einheit(db_session)
    a = _mieter(db_session, "TEST-A", "TEST-A")
    b = _mieter(db_session, "TEST-B", "TEST-B")
    daten = _vertrag_anlegen(client, einheit.id, [{"mieter_id": a.id}])
    vid = daten["id"]
    pid = daten["parteien"][0]["id"]
    # Eintritt ohne Beleg und ohne eintritt_notiz → 422; mit eintritt_notiz → 201
    r = client.post(f"/miete/vertraege/{vid}/parteien", json={"mieter_id": b.id, "eintritt": "2026-07-01"})
    assert r.status_code == 422
    assert "eintritt_notiz" in r.json()["detail"]
    r = client.post(f"/miete/vertraege/{vid}/parteien",
                    json={"mieter_id": b.id, "eintritt": "2026-07-01", "eintritt_notiz": "TEST-Eintritt mit Begründung"})
    assert r.status_code == 201, r.text
    # Austritt ohne Beleg und ohne austritt_notiz → 422; mit austritt_dokument_id, ohne Notiz → 200
    r = client.post(f"/miete/vertraege/{vid}/parteien/{pid}/austritt", json={"austritt": "2026-06-30"})
    assert r.status_code == 422
    assert "austritt_notiz" in r.json()["detail"]
    dok = _dokument(db_session, vid)
    r = client.post(f"/miete/vertraege/{vid}/parteien/{pid}/austritt",
                    json={"austritt": "2026-06-30", "austritt_dokument_id": dok.id})
    assert r.status_code == 200, r.text
    assert r.json()["parteien"][0]["austritt"] == "2026-06-30"


def test_korrigieren_ohne_beleg_ohne_notiz_422_mit_notiz_ok(client, db_session):
    einheit = _einheit(db_session)
    a = _mieter(db_session, "TEST-A", "TEST-A")
    b = _mieter(db_session, "TEST-B", "TEST-B")
    daten = _vertrag_anlegen(client, einheit.id, [{"mieter_id": a.id}, {"mieter_id": b.id}])
    vid = daten["id"]
    pid_b = next(p["id"] for p in daten["parteien"] if p["mieter_id"] == b.id)
    r = client.patch(f"/miete/vertraege/{vid}/parteien/{pid_b}", json={"austritt": "2026-08-31"})
    assert r.status_code == 422
    assert "austritt_notiz" in r.json()["detail"]
    r = client.patch(f"/miete/vertraege/{vid}/parteien/{pid_b}",
                     json={"austritt": "2026-08-31", "austritt_notiz": "TEST-Korrektur mit Begründung"})
    assert r.status_code == 200, r.text
    assert r.json()["parteien"][1]["austritt"] == "2026-08-31"


def test_w2_eintritt_mit_beleg_dann_austritt_ohne_beleg_ohne_notiz_422(client, db_session):
    """Austritt ohne austritt_dokument_id braucht austritt_notiz – unabhängig vom Eintrittsbeleg."""
    einheit = _einheit(db_session)
    a = _mieter(db_session, "TEST-A", "TEST-A")
    b = _mieter(db_session, "TEST-B", "TEST-B")
    daten = _vertrag_anlegen(client, einheit.id, [{"mieter_id": a.id}])
    vid = daten["id"]
    dok_eintritt = _dokument(db_session, vid, "TEST-Eintrittsbeleg.pdf")
    r = client.post(f"/miete/vertraege/{vid}/parteien",
                    json={"mieter_id": b.id, "eintritt": "2026-03-01", "eintritt_dokument_id": dok_eintritt.id})
    assert r.status_code == 201, r.text
    pid_b = next(p["id"] for p in r.json()["parteien"] if p["mieter_id"] == b.id)
    # Austritt ohne Beleg und ohne Notiz → 422, auch wenn ein Eintrittsbeleg existiert
    r = client.post(f"/miete/vertraege/{vid}/parteien/{pid_b}/austritt", json={"austritt": "2026-06-30"})
    assert r.status_code == 422, r.text
    assert "austritt_notiz" in r.json()["detail"]


def test_w2_austritt_mit_notiz_eintrittsbeleg_bleibt(client, db_session):
    """Austritt mit Notiz (ohne Beleg) → 200; der Eintrittsbeleg bleibt gesetzt."""
    einheit = _einheit(db_session)
    a = _mieter(db_session, "TEST-A", "TEST-A")
    b = _mieter(db_session, "TEST-B", "TEST-B")
    daten = _vertrag_anlegen(client, einheit.id, [{"mieter_id": a.id}])
    vid = daten["id"]
    dok_eintritt = _dokument(db_session, vid, "TEST-Eintrittsbeleg.pdf")
    r = client.post(f"/miete/vertraege/{vid}/parteien",
                    json={"mieter_id": b.id, "eintritt": "2026-03-01", "eintritt_dokument_id": dok_eintritt.id})
    assert r.status_code == 201, r.text
    pid_b = next(p["id"] for p in r.json()["parteien"] if p["mieter_id"] == b.id)
    r = client.post(f"/miete/vertraege/{vid}/parteien/{pid_b}/austritt",
                    json={"austritt": "2026-06-30", "austritt_notiz": "TEST-Austritt mit Begründung"})
    assert r.status_code == 200, r.text
    partei_b = next(p for p in r.json()["parteien"] if p["mieter_id"] == b.id)
    assert partei_b["austritt"] == "2026-06-30"
    assert partei_b["austritt_notiz"] == "TEST-Austritt mit Begründung"
    assert partei_b["austritt_dokument_id"] is None
    assert partei_b["eintritt_dokument_id"] == dok_eintritt.id  # Eintrittsbeleg unverändert


def test_w2_eintrittsbeleg_nach_austritt_nicht_loeschbar_409(client, db_session):
    """Löschen des Eintrittsbelegs nach dem Austritt → 409."""
    einheit = _einheit(db_session)
    a = _mieter(db_session, "TEST-A", "TEST-A")
    b = _mieter(db_session, "TEST-B", "TEST-B")
    daten = _vertrag_anlegen(client, einheit.id, [{"mieter_id": a.id}])
    vid = daten["id"]
    dok_eintritt = _dokument(db_session, vid, "TEST-Eintrittsbeleg.pdf")
    r = client.post(f"/miete/vertraege/{vid}/parteien",
                    json={"mieter_id": b.id, "eintritt": "2026-03-01", "eintritt_dokument_id": dok_eintritt.id})
    assert r.status_code == 201, r.text
    pid_b = next(p["id"] for p in r.json()["parteien"] if p["mieter_id"] == b.id)
    r = client.post(f"/miete/vertraege/{vid}/parteien/{pid_b}/austritt",
                    json={"austritt": "2026-06-30", "austritt_notiz": "TEST-Austritt mit Begründung"})
    assert r.status_code == 200, r.text
    r = client.delete(f"/dokumente/{dok_eintritt.id}")
    assert r.status_code == 409
    assert "Vertragspartei" in r.json()["detail"]
    assert client.get(f"/dokumente/{dok_eintritt.id}").status_code == 200  # nicht im Papierkorb


def test_w2_austrittsbeleg_nicht_loeschbar_409(client, db_session):
    """Löschen des Austrittsbelegs → 409; nach Abhängen an der Partei → 204."""
    einheit = _einheit(db_session)
    a = _mieter(db_session, "TEST-A", "TEST-A")
    b = _mieter(db_session, "TEST-B", "TEST-B")
    daten = _vertrag_anlegen(client, einheit.id, [{"mieter_id": a.id}, {"mieter_id": b.id}])
    vid = daten["id"]
    pid_a = next(p["id"] for p in daten["parteien"] if p["mieter_id"] == a.id)
    dok_austritt = _dokument(db_session, vid, "TEST-Austrittsbeleg.pdf")
    r = client.post(f"/miete/vertraege/{vid}/parteien/{pid_a}/austritt",
                    json={"austritt": "2026-06-30", "austritt_dokument_id": dok_austritt.id})
    assert r.status_code == 200, r.text
    r = client.delete(f"/dokumente/{dok_austritt.id}")
    assert r.status_code == 409
    assert "Vertragspartei" in r.json()["detail"]
    r = client.patch(f"/miete/vertraege/{vid}/parteien/{pid_a}", json={"austritt_dokument_id": None})
    assert r.status_code == 200, r.text
    assert client.delete(f"/dokumente/{dok_austritt.id}").status_code == 204


def test_doppelte_reihenfolge_422(client, db_session):
    """Reihenfolge je Vertrag eindeutig: Korrektur auf eine vergebene Reihenfolge → 422 (plus Unique-Constraint)."""
    einheit = _einheit(db_session)
    a = _mieter(db_session, "TEST-A", "TEST-A")
    b = _mieter(db_session, "TEST-B", "TEST-B")
    daten = _vertrag_anlegen(client, einheit.id, [{"mieter_id": a.id}, {"mieter_id": b.id}])
    vid = daten["id"]
    pid_b = next(p["id"] for p in daten["parteien"] if p["mieter_id"] == b.id)
    r = client.patch(f"/miete/vertraege/{vid}/parteien/{pid_b}", json={"reihenfolge": 1})
    assert r.status_code == 422
    assert "bereits vergeben" in r.json()["detail"]
    g = client.get(f"/miete/vertraege/{vid}").json()
    assert [p["reihenfolge"] for p in g["parteien"]] == [1, 2]  # unverändert
    r = client.patch(f"/miete/vertraege/{vid}/parteien/{pid_b}", json={"reihenfolge": 3})
    assert r.status_code == 200, r.text
    assert r.json()["parteien"][1]["reihenfolge"] == 3


def test_doppelter_mieter_ueberlappend_422(client, db_session):
    """Regel c: derselbe Mieter nicht zweimal mit überlappendem Zeitraum."""
    einheit = _einheit(db_session)
    a = _mieter(db_session, "TEST-A", "TEST-A")
    r = client.post("/miete/vertraege", json={
        "einheit_id": einheit.id, "startdatum": "2026-01-01", "enddatum": "2026-12-31",
        "parteien": [{"mieter_id": a.id}, {"mieter_id": a.id, "eintritt": "2026-06-01"}],
    })
    assert r.status_code == 422, r.text
    assert "zweimal" in r.json()["detail"]
    assert db_session.query(Mietvertrag).count() == 0


def test_eintritt_vor_vertragsbeginn_422(client, db_session):
    """Regel b: eintritt innerhalb der Laufzeit."""
    einheit = _einheit(db_session)
    a = _mieter(db_session, "TEST-A", "TEST-A")
    r = client.post("/miete/vertraege", json={
        "einheit_id": einheit.id, "startdatum": "2026-01-01",
        "parteien": [{"mieter_id": a.id, "eintritt": "2025-12-31"}],
    })
    assert r.status_code == 422
    assert "vor dem Vertragsbeginn" in r.json()["detail"]


def test_vertragsende_vorziehen_vor_eintritt_einer_partei_422(client, db_session):
    """Regel d: Vertragsende vor den Eintritt einer Partei vorziehen → 422."""
    einheit = _einheit(db_session)
    a = _mieter(db_session, "TEST-A", "TEST-A")
    d = _mieter(db_session, "TEST-D", "TEST-D")
    daten = _vertrag_anlegen(client, einheit.id, [{"mieter_id": a.id}, {"mieter_id": d.id, "eintritt": "2026-07-01"}])
    vid = daten["id"]
    r = client.patch(f"/miete/vertraege/{vid}", json={"enddatum": "2026-06-30"})
    assert r.status_code == 422, r.text
    g = client.get(f"/miete/vertraege/{vid}").json()
    assert g["enddatum"] == "2026-12-31"  # unverändert


def test_w1_enddatum_auf_unbefristet_mit_austritt_letzter_partei_422(client, db_session):
    """PATCH enddatum=null ist „unbefristet“, nicht „nicht übergeben“ → Regel a greift (Lücke ab 01.07.)."""
    einheit = _einheit(db_session)
    a = _mieter(db_session, "TEST-A", "TEST-A")
    daten = _vertrag_anlegen(client, einheit.id, [{"mieter_id": a.id}], startdatum="2026-01-01", enddatum="2026-06-30")
    vid = daten["id"]
    r = client.post(f"/miete/vertraege/{vid}/parteien/{daten['parteien'][0]['id']}/austritt",
                    json={"austritt": "2026-06-30", "austritt_notiz": "TEST-Austritt zum Vertragsende"})
    assert r.status_code == 200, r.text
    r = client.patch(f"/miete/vertraege/{vid}", json={"enddatum": None})
    assert r.status_code == 422, r.text
    assert "keine Partei" in r.json()["detail"]
    assert client.get(f"/miete/vertraege/{vid}").json()["enddatum"] == "2026-06-30"  # unverändert


def test_w1_enddatum_auf_unbefristet_ohne_austritt_200(client, db_session):
    """Gegenprobe: Partei ohne Austritt deckt unbefristet ab → enddatum=null ist erlaubt."""
    einheit = _einheit(db_session)
    a = _mieter(db_session, "TEST-A", "TEST-A")
    daten = _vertrag_anlegen(client, einheit.id, [{"mieter_id": a.id}], startdatum="2026-01-01", enddatum="2026-06-30")
    vid = daten["id"]
    r = client.patch(f"/miete/vertraege/{vid}", json={"enddatum": None})
    assert r.status_code == 200, r.text
    assert client.get(f"/miete/vertraege/{vid}").json()["enddatum"] is None


def test_eigentuemer_sieht_keine_parteien(auth_unangemeldet, db_session):
    """Abnahmefall 5: Eigentümer sehen weder Partei- noch Mieternamen (nur Admin-Routen liefern sie)."""
    c, db = auth_unangemeldet, db_session
    db.add(Rolle(schluessel="eigentuemer"))
    eigentuemer = Eigentuemer(name="TEST-Eigentuemer")
    db.add(eigentuemer)
    db.flush()
    einheit = _einheit(db)
    anna = _mieter(db, "TEST-Anna", "TEST-ParteiA")
    ben = _mieter(db, "TEST-Ben", "TEST-ParteiB")
    vertrag = Mietvertrag(einheit_id=einheit.id, mieter_id=anna.id, startdatum=date(2026, 1, 1))
    vertrag.parteien.append(MietvertragPartei(mieter_id=ben.id, reihenfolge=2))
    db.add(vertrag)
    db.flush()
    db.add(EigentumsAnteil(einheit_id=einheit.id, eigentuemer_id=eigentuemer.id, zaehler=1, nenner=1,
                           gueltig_ab=date(2026, 11, 1)))
    db.add(Forderung(mietvertrag_id=vertrag.id, einheit_id=einheit.id, monat=date(2026, 11, 1), typ="kaltmiete",
                     betrag=Decimal("600"), faellig_am=date(2026, 11, 5), von=date(2026, 11, 1), bis=date(2026, 11, 30),
                     tage=30, tage_im_monat=30))
    konto = benutzer.anlegen(db, "TEST-Parteien-Eigentuemer", "TEST", rolle="eigentuemer",
                             passwort_hash=security.password_hash(PASSWORT))
    db.add(BenutzerEigentuemer(benutzer_id=konto.id, eigentuemer_id=eigentuemer.id, gueltig_ab=date(2026, 11, 1)))
    db.commit()
    login = c.post("/auth/login", json={"benutzername": "TEST-Parteien-Eigentuemer", "passwort": PASSWORT})
    assert login.status_code == 200
    c.headers["X-Vermetris-CSRF"] = login.json()["csrf_token"]
    # Vertrags-API ist für Eigentümer gesperrt
    assert c.get("/miete/vertraege").status_code == 403
    assert c.get(f"/miete/vertraege/{vertrag.id}").status_code == 403
    assert c.post(f"/miete/vertraege/{vertrag.id}/parteien", json={"mieter_id": ben.id, "eintritt": "2026-11-02"}).status_code == 403
    # Kautionsanteile sind ebenfalls nur admin
    assert c.get(f"/miete/vertraege/{vertrag.id}/kautionsanteile").status_code == 403
    assert c.get(f"/miete/vertraege/{vertrag.id}/kaution").status_code == 403
    assert c.get(f"/miete/vertraege/{vertrag.id}/kaution/verrechnung", params={"betrag": 100}).status_code == 403
    assert c.patch("/miete/kautionsanteile/1", json={"betrag": 100}).status_code == 403
    konten = c.get("/miete/eigene-mietkonten")
    assert konten.status_code == 200, konten.text
    assert [k["mietvertrag_id"] for k in konten.json()] == [vertrag.id]
    assert set(konten.json()[0].keys()) == {"mietvertrag_id", "einheit_id"}
    auszug = c.get(f"/miete/eigene-mietkonten/{vertrag.id}")
    assert auszug.status_code == 200, auszug.text
    for verboten in ("parteien", "TEST-ParteiA", "TEST-ParteiB", "TEST-Anna", "TEST-Ben"):
        assert verboten not in auszug.text
    export = c.get(f"/miete/eigene-mietkonten/{vertrag.id}/csv")
    assert export.status_code == 200
    for verboten in ("TEST-ParteiA", "TEST-ParteiB", "TEST-Anna", "TEST-Ben"):
        assert verboten not in export.text


def test_eintritt_mit_neuer_mieter_legt_mieter_und_partei_an(client, db_session):
    """POST .../parteien mit neuer_mieter legt Mieter und Partei in derselben Transaktion an."""
    einheit = _einheit(db_session)
    a = _mieter(db_session, "TEST-A", "TEST-A")
    daten = _vertrag_anlegen(client, einheit.id, [{"mieter_id": a.id}])
    vid = daten["id"]
    r = client.post(f"/miete/vertraege/{vid}/parteien", json={
        "neuer_mieter": {"vorname": "  TEST-Neu  ", "nachname": "TEST-Mieter", "kontakt_daten": "TEST-Email neu@example.de"},
        "eintritt": "2026-07-01",
        "eintritt_notiz": "TEST-Eintritt neuer Mieter",
    })
    assert r.status_code == 201, r.text
    partei_neu = next(p for p in r.json()["parteien"] if p["name"] == "TEST-Neu TEST-Mieter")
    assert partei_neu["eintritt"] == "2026-07-01"
    assert partei_neu["reihenfolge"] == 2
    mieter = client.get("/miete/mieter", params={"limit": 1000}).json()
    neu = next(m for m in mieter if m["vorname"] == "TEST-Neu" and m["nachname"] == "TEST-Mieter")
    assert neu["kontakt_daten"] == "TEST-Email neu@example.de"
    assert partei_neu["mieter_id"] == neu["id"]


def test_eintritt_mieter_id_und_neuer_mieter_oder_keines_422(client, db_session):
    """Genau eine Angabe (mieter_id oder neuer_mieter), sonst 422 mit Hinweis."""
    einheit = _einheit(db_session)
    a = _mieter(db_session, "TEST-A", "TEST-A")
    daten = _vertrag_anlegen(client, einheit.id, [{"mieter_id": a.id}])
    vid = daten["id"]
    basis = {"eintritt": "2026-07-01", "eintritt_notiz": "TEST-Eintritt mit Begründung"}
    r = client.post(f"/miete/vertraege/{vid}/parteien", json={**basis, "mieter_id": a.id,
                                                              "neuer_mieter": {"vorname": "TEST-X", "nachname": "TEST-Y"}})
    assert r.status_code == 422
    assert "mieter_id oder neuer_mieter" in r.json()["detail"][0]["msg"] or "mieter_id oder neuer_mieter" in str(r.json()["detail"])
    r = client.post(f"/miete/vertraege/{vid}/parteien", json=basis)
    assert r.status_code == 422
    assert "mieter_id oder neuer_mieter" in str(r.json()["detail"])
    # Vor- oder Nachname leer (nach Trim) -> 422
    r = client.post(f"/miete/vertraege/{vid}/parteien", json={**basis, "neuer_mieter": {"vorname": "   ", "nachname": "TEST-Y"}})
    assert r.status_code == 422


def test_eintritt_neuer_mieter_abgewiesen_legt_keinen_mieter_an(client, db_session):
    """Wird der Eintritt abgewiesen (Regelverletzung), bleibt die Mieteranzahl unverändert."""
    einheit = _einheit(db_session)
    a = _mieter(db_session, "TEST-A", "TEST-A")
    daten = _vertrag_anlegen(client, einheit.id, [{"mieter_id": a.id}])  # Laufzeit bis 2026-12-31
    vid = daten["id"]
    anzahl_vorher = db_session.query(Mieter).count()
    # Eintritt außerhalb der Vertragslaufzeit -> Regel b -> 422, kein Mieter
    r = client.post(f"/miete/vertraege/{vid}/parteien", json={
        "neuer_mieter": {"vorname": "TEST-Abgewiesen", "nachname": "TEST-Mieter"},
        "eintritt": "2027-01-05",
        "eintritt_notiz": "TEST-Eintritt außerhalb der Laufzeit",
    })
    assert r.status_code == 422, r.text
    db_session.expire_all()
    assert db_session.query(Mieter).count() == anzahl_vorher
    assert not any(m.vorname == "TEST-Abgewiesen" for m in db_session.query(Mieter).all())
    g = client.get(f"/miete/vertraege/{vid}").json()
    assert len(g["parteien"]) == 1
