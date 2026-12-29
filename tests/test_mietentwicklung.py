"""Ausschließlich synthetische Miet- und Indexdaten."""
from datetime import date, datetime

from app.models import Einheit, Immobilie, Mieter, Mietvertrag, MietvertragPartei
from app.models_extensions import Indexanpassung, Mietkondition, Verbraucherpreisindex


def d(iso):
    return date.fromisoformat(iso)


def einheit(db, flaeche, immo=None):
    if immo is None:
        immo = Immobilie(name="Testobjekt", adresse="Testweg 1")
        db.add(immo)
        db.flush()
    e = Einheit(immobilie_id=immo.id, typ="Wohnung", flaeche=flaeche)
    db.add(e)
    db.flush()
    return e


def vertrag(db, e, ab, bis=None, mietart="standard"):
    m = Mieter(vorname="Test", nachname="Mieter")
    db.add(m)
    db.flush()
    v = Mietvertrag(einheit_id=e.id, mieter_id=m.id, startdatum=d(ab),
                    enddatum=d(bis) if bis else None, mietart=mietart)
    db.add(v)
    db.flush()
    return v


def kondition(db, v, ab, kalt, bis=None):
    k = Mietkondition(mietvertrag_id=v.id, gueltig_ab=d(ab), kaltmiete=kalt,
                      gueltig_bis=d(bis) if bis else None)
    db.add(k)
    db.flush()
    return k


def vpi(db, monat, basis, wert):
    db.add(Verbraucherpreisindex(monat=d(monat), basisjahr=basis, wert=wert,
                                quelle="manuell", erfasst_am=datetime(2026, 1, 1)))


def laden(client, e=None, von="2025-01-01", bis="2025-04-01", **filter):
    params = dict(von=von, bis=bis, **filter)
    if e is not None:
        params["einheit_id"] = e.id
    r = client.get("/analytics/mietentwicklung", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def test_staffel(client, db_session):
    db = db_session
    e = einheit(db, 50)
    v = vertrag(db, e, "2024-03-01", mietart="staffel")
    kondition(db, v, "2024-03-01", 500, "2025-02-28")
    kondition(db, v, "2025-03-01", 550)
    db.commit()
    p = laden(client, e)["einheiten"][0]["punkte"]
    assert [x["kaltmiete"] for x in p] == [500, 500, 550, 550]
    assert [x["eur_je_qm"] for x in p] == [10, 10, 11, 11]
    assert p[2]["ereignis"] == "staffel"
    assert p[2]["aenderung_prozent"] == 10
    assert p[2]["miete_index"] == 110
    assert p[3]["ereignis"] is None


def test_indexanpassung(client, db_session):
    db = db_session
    e = einheit(db, 80)
    v = vertrag(db, e, "2024-01-01", mietart="index")
    kondition(db, v, "2024-01-01", 1000, "2025-02-28")
    k = kondition(db, v, "2025-03-01", 1032)
    db.add(Indexanpassung(mietvertrag_id=v.id, zugang_am=d("2025-01-15"), wirksam_ab=d("2025-03-01"),
                         basisjahr=2020, index_alt_monat=d("2023-11-01"), index_alt_wert=100,
                         index_neu_monat=d("2024-12-01"), index_neu_wert=103.2,
                         miete_alt=1000, miete_neu=1032, kondition_id=k.id, erstellt_am=datetime(2025, 1, 15)))
    db.commit()
    p = laden(client, e)["einheiten"][0]["punkte"]
    assert p[2]["ereignis"] == "indexanpassung"
    assert p[2]["aenderung_prozent"] == 3.2
    assert p[2]["mietart"] == "index"
    assert p[2]["kaltmiete"] == 1032
    assert p[3]["ereignis"] is None


def test_mieterwechsel_und_leerstand(client, db_session):
    db = db_session
    e = einheit(db, 50)
    v1 = vertrag(db, e, "2025-01-01", "2025-01-31")
    v2 = vertrag(db, e, "2025-03-12")
    kondition(db, v1, "2025-01-01", 500, "2025-01-31")
    kondition(db, v2, "2025-03-12", 600)
    db.commit()
    p = laden(client, e)["einheiten"][0]["punkte"]
    assert p[0]["ereignis"] == "neuvertrag"
    assert p[1]["kaltmiete"] is None and p[1]["eur_je_qm"] is None
    assert p[1]["vertrag_id"] is None and p[1]["vpi_index"] is None
    assert p[2]["vertrag_id"] == v2.id and p[2]["ereignis"] == "mieterwechsel"
    assert p[2]["kaltmiete"] == 600 and p[2]["miete_index"] == 100


def test_vpi_umbasierung_und_luecke(client, db_session):
    db = db_session
    e = einheit(db, 50)
    v = vertrag(db, e, "2024-01-01")
    kondition(db, v, "2024-01-01", 500)
    # Neue und alte Basis sind nicht direkt vergleichbar; der Startmonat liegt auf beiden Basen vor.
    for monat, basis, wert in [("2024-01-01", 2015, 120), ("2024-01-01", 2020, 100),
                               ("2025-01-01", 2015, 126), ("2025-02-01", 2020, 110),
                               ("2025-04-01", 2025, 100)]:
        vpi(db, monat, basis, wert)
    db.commit()
    r = laden(client, e)
    p = r["einheiten"][0]["punkte"]
    assert [x["vpi_index"] for x in p] == [105, 110, None, None]
    assert [x["miete_index"] for x in p] == [100] * 4
    assert any("VPI fehlt" in h for h in r["hinweise"])


def test_portfolio_gewichtet_und_fehlende_flaeche(client, db_session):
    db = db_session
    immo = Immobilie(name="Test", adresse="Testweg")
    db.add(immo)
    db.flush()
    e1, e2, e3, e4 = [einheit(db, f, immo) for f in (50, 100, None, 0)]
    for e, kalt in [(e1, 500), (e2, 1500), (e3, 900), (e4, 100)]:
        v = vertrag(db, e, "2025-01-01", "2025-01-31" if e is e2 else None)
        kondition(db, v, "2025-01-01", kalt)
    db.commit()
    r = laden(client, immobilie_id=immo.id)
    assert r["portfolio"][0]["eur_je_qm"] == 13.33
    assert r["portfolio"][0]["anzahl_einheiten"] == 2
    assert r["portfolio"][1]["eur_je_qm"] == 10
    assert r["portfolio"][1]["anzahl_einheiten"] == 1
    assert r["einheiten"][2]["punkte"][0]["kaltmiete"] == 900
    assert r["einheiten"][2]["punkte"][0]["eur_je_qm"] is None
    assert r["einheiten"][3]["punkte"][0]["eur_je_qm"] is None
    assert any("Fläche" in h for h in r["hinweise"])
    assert laden(client, e1)["portfolio"][0]["eur_je_qm"] == 10
    assert laden(client, e1, immobilie_id=immo.id + 999)["einheiten"] == []


def test_echte_null_und_ungueltige_grenzen(client, db_session):
    db = db_session
    e = einheit(db, 50)
    v = vertrag(db, e, "2025-02-01")
    kondition(db, v, "2025-02-01", 0, "2025-02-28")
    db.commit()
    p = laden(client, e)["einheiten"][0]["punkte"]
    assert [x["kaltmiete"] for x in p] == [None, 0, None, None]
    assert p[1]["miete_index"] is None
    for von, bis in [("2025-01-02", "2025-02-01"), ("2025-03-01", "2025-02-01"),
                     ("2000-01-01", "2025-02-01")]:
        assert client.get("/analytics/mietentwicklung", params=dict(von=von, bis=bis)).status_code == 422


def test_manuelle_aenderung_und_index_ohne_anpassung(client, db_session):
    """Kaltmietänderung ohne Indexanpassung ist „aenderung“ – auch beim Indexvertrag; kein vorgetäuschter Indexsprung."""
    db = db_session
    for mietart in ("standard", "index"):
        e = einheit(db, 50)
        v = vertrag(db, e, "2024-01-01", mietart=mietart)
        kondition(db, v, "2024-01-01", 500, "2025-02-28")
        kondition(db, v, "2025-03-01", 540)
        db.commit()
        p = laden(client, e)["einheiten"][0]["punkte"]
        assert p[2]["ereignis"] == "aenderung" and p[2]["aenderung_prozent"] == 8
        assert p[3]["ereignis"] is None


def test_bezug_erste_kondition_wenn_beginn_fehlt(client, db_session):
    """Vertrag seit 2020, Konditionen erst ab 2025-01: Miet- und VPI-Index beziehen sich auf 01/2025, nicht auf Lücken."""
    db = db_session
    e = einheit(db, 50)
    v = vertrag(db, e, "2020-05-01")
    kondition(db, v, "2025-01-01", 500, "2025-02-28")
    kondition(db, v, "2025-03-01", 550)
    for monat, wert in [("2020-05-01", 90), ("2025-01-01", 100), ("2025-03-01", 104)]:
        vpi(db, monat, 2020, wert)
    db.commit()
    r = laden(client, e)
    p = r["einheiten"][0]["punkte"]
    assert [x["miete_index"] for x in p] == [100, 100, 110, 110]
    assert p[0]["vpi_index"] == 100 and p[2]["vpi_index"] == 104
    assert any("erste erfasste Kondition" in h for h in r["hinweise"])


def test_vertrag_ueber_mehrere_einheiten(client, db_session):
    """Wohnung mit Stellplatz in einem Vertrag: absolute Miete bei der Haupteinheit, kein €/m² und nicht im Portfolio;
    der Stellplatz ist vermietet (Vertrag gesetzt), aber ohne eigene Miete – kein Leerstand."""
    db = db_session
    immo = Immobilie(name="Test", adresse="Testweg")
    db.add(immo)
    db.flush()
    wohnung, stellplatz = einheit(db, 50, immo), einheit(db, 12, immo)
    v = vertrag(db, wohnung, "2025-01-01")
    v.weitere_einheiten = [stellplatz]
    kondition(db, v, "2025-01-01", 600)
    db.commit()
    r = laden(client, immobilie_id=immo.id)
    w, s = r["einheiten"]
    assert w["punkte"][0]["kaltmiete"] == 600 and w["punkte"][0]["eur_je_qm"] is None
    assert s["punkte"][0]["vertrag_id"] == v.id and s["punkte"][0]["kaltmiete"] is None
    assert r["portfolio"][0]["anzahl_einheiten"] == 0 and r["portfolio"][0]["eur_je_qm"] is None
    assert any("mehrere Einheiten" in h for h in r["hinweise"])
    assert any("weitere Einheit" in h for h in r["hinweise"])


def test_portfolio_erst_ab_erwerb(client, db_session):
    """Übernommener Mietvertrag läuft seit 2024; erworben mit Mieten ab 15.02.2025: Portfolio erst ab Februar."""
    from app.models import Erwerb
    db = db_session
    erw = Erwerb(datum=d("2025-03-01"), mieten_ab=d("2025-02-15"), kaufpreis=100000)
    db.add(erw)
    db.flush()
    e = einheit(db, 50)
    e.erwerb_id = erw.id
    v = vertrag(db, e, "2024-01-01")
    kondition(db, v, "2024-01-01", 500)
    db.commit()
    r = laden(client, e)
    assert [x["kaltmiete"] for x in r["einheiten"][0]["punkte"]] == [500] * 4
    assert [x["anzahl_einheiten"] for x in r["portfolio"]] == [0, 1, 1, 1]
    assert any("vor dem Erwerb" in h for h in r["hinweise"])


def test_mm4_ereignis_nach_parteienmenge(client, db_session):
    """„mieterwechsel“, wenn die Menge der Mieter-IDs am Beginn des neuen Vertrags von der
    Menge am Ende des Vorgängervertrags abweicht, sonst „neuvertrag“."""
    db = db_session
    m1 = Mieter(vorname="Test", nachname="Mieter Eins")
    m2 = Mieter(vorname="Test", nachname="Mieter Zwei")
    db.add_all([m1, m2])
    db.flush()
    # Einheit 1: Vorgänger mit zwei Parteien {m1, m2}, Folgevertrag nur {m1} → mieterwechsel
    e1 = einheit(db, 50)
    v1 = Mietvertrag(einheit_id=e1.id, mieter_id=m1.id, startdatum=d("2025-01-01"), enddatum=d("2025-01-31"))
    db.add(v1)
    db.flush()
    db.add(MietvertragPartei(mietvertrag_id=v1.id, mieter_id=m2.id, reihenfolge=2))
    kondition(db, v1, "2025-01-01", 500, "2025-01-31")
    v2 = Mietvertrag(einheit_id=e1.id, mieter_id=m1.id, startdatum=d("2025-03-12"))
    db.add(v2)
    db.flush()
    kondition(db, v2, "2025-03-12", 600)
    # Einheit 2: gleiche Partei {m1} in beiden Verträgen → neuvertrag
    e2 = einheit(db, 40)
    v3 = Mietvertrag(einheit_id=e2.id, mieter_id=m1.id, startdatum=d("2025-01-01"), enddatum=d("2025-01-31"))
    db.add(v3)
    db.flush()
    kondition(db, v3, "2025-01-01", 500, "2025-01-31")
    v4 = Mietvertrag(einheit_id=e2.id, mieter_id=m1.id, startdatum=d("2025-03-12"))
    db.add(v4)
    db.flush()
    kondition(db, v4, "2025-03-12", 600)
    db.commit()
    p1 = laden(client, e1)["einheiten"][0]["punkte"]
    p2 = laden(client, e2)["einheiten"][0]["punkte"]
    assert next(p for p in p1 if p["vertrag_id"] == v2.id)["ereignis"] == "mieterwechsel"
    assert next(p for p in p2 if p["vertrag_id"] == v4.id)["ereignis"] == "neuvertrag"


def test_portfolio_mit_inflation(client, db_session):
    """Je Vertrag die Ausgangsmiete mit dem VPI seit Vertragsbeginn, flächengewichtet; neuer Vertrag beginnt neu."""
    db = db_session
    immo = Immobilie(name="Test", adresse="Testweg")
    db.add(immo)
    db.flush()
    e1, e2 = einheit(db, 50, immo), einheit(db, 100, immo)
    v1 = vertrag(db, e1, "2024-01-01")
    kondition(db, v1, "2024-01-01", 500, "2025-01-31")
    kondition(db, v1, "2025-02-01", 520)
    v2 = vertrag(db, e2, "2025-01-01", "2025-02-28")
    kondition(db, v2, "2025-01-01", 1500)
    v3 = vertrag(db, e2, "2025-03-01")
    kondition(db, v3, "2025-03-01", 1800)
    for monat, wert in [("2024-01-01", 100), ("2025-01-01", 105), ("2025-02-01", 105), ("2025-03-01", 110)]:
        vpi(db, monat, 2020, wert)
    db.commit()
    p = laden(client, immobilie_id=immo.id)["portfolio"]
    assert [x["eur_je_qm"] for x in p] == [13.33, 13.47, 15.47, 15.47]
    # Januar und Februar: (500 × 1,05 + 1500) / 150; März: (500 × 1,1 + 1800) / 150; April ohne veröffentlichten VPI
    assert [x["eur_je_qm_inflation"] for x in p] == [13.5, 13.5, 15.67, None]


def test_portfolio_inflation_ohne_vpi_zum_vertragsbeginn(client, db_session):
    """Fehlt der VPI für einen Vertragsbeginn, gibt es keinen Teilwert, und der Hinweis nennt den Monat."""
    db = db_session
    immo = Immobilie(name="Test", adresse="Testweg")
    db.add(immo)
    db.flush()
    for ab, bis in [("2024-01-01", None), ("2023-06-01", "2025-01-31")]:
        kondition(db, vertrag(db, einheit(db, 50, immo), ab, bis), ab, 500)
    for monat in ("2024-01-01", "2025-01-01", "2025-02-01"):
        vpi(db, monat, 2020, 100)
    db.commit()
    r = laden(client, immobilie_id=immo.id)
    assert [x["eur_je_qm_inflation"] for x in r["portfolio"]] == [None, 10, None, None]
    assert any("bleiben leer: 06/2023." in h for h in r["hinweise"])
