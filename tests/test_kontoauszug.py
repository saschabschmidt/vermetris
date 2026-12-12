"""Kontoauszug zum Mietkonto: zeitliche Reihenfolge, laufender Saldo, gleicher Endsaldo wie das Mietkonto (11.12.2026)."""
from test_betriebskosten import _ausgleich, _beleg, _daten, _entwurf, _konto, _uebernahme, stamm  # noqa: F401


def _auszug(client, vid, **query):
    return _daten(client.get(f"/miete/vertraege/{vid}/kontoauszug", params=query))


def _zahlen(client, vid, tag, betrag, kommentar=None):
    return _daten(client.post("/miete/zahlungen", json={
        "mietvertrag_id": vid, "datum": tag, "betrag": betrag, "status": "bezahlt",
        "nach_vorschlag_zuordnen": True, "kommentar": kommentar,
    }), 201)


def _pruefen(client, vid, auszug):
    konto = _konto(client, vid)
    assert auszug["summen"]["saldo"] == konto["summen"]["saldo"]
    assert not any(h.startswith("Der Saldo") for h in auszug["hinweise"])
    daten = [z["datum"] for z in auszug["zeilen"]]
    assert daten == sorted(daten)
    saldo = 0.0
    for z in auszug["zeilen"]:
        if z["art"] == "vortrag":
            saldo = z["saldo"]
            continue
        saldo = round(saldo + z["soll"] - z["haben"], 2)
        assert z["saldo"] == saldo


def test_teilzahlungen_nachzahlung_und_erlass(client, stamm):
    _, vid = stamm
    _zahlen(client, vid, "2023-12-04", 900, "Miete 12/2023")
    _zahlen(client, vid, "2024-01-05", 500, "Miete 01/2024")
    _zahlen(client, vid, "2024-03-20", 1300)
    jan = next(f for f in _konto(client, vid)["forderungen"] if f["monat"] == "2024-02-01" and f["typ"] == "kaltmiete")
    assert client.post(f"/miete/forderungen/{jan['id']}/erlasse", json={"betrag": 50, "grund": "Heizungsausfall"}).status_code == 201
    a = _daten(_uebernahme(client, _entwurf(client, vid, 180)))
    _ausgleich(client, a, "nachzahlung", "2024-12-28", 100)
    _zahlen(client, vid, "2025-01-10", 2000)  # Überzahlung bleibt als Guthaben stehen

    auszug = _auszug(client, vid)
    _pruefen(client, vid, auszug)
    texte = [z["text"] for z in auszug["zeilen"]]
    assert "Kaltmiete 12/2023" in texte and "Betriebskostennachforderung" in texte
    assert any(t.startswith("Erlass: Kaltmiete 02/2024") for t in texte)
    teil = next(z for z in auszug["zeilen"] if z["art"] == "zahlung" and z["haben"] == 500)
    assert "Miete 01/2024" in teil["details"][0] and any(d.startswith("→ ") for d in teil["details"])


def test_zeitraum_mit_saldovortrag_und_exporte(client, stamm):
    _, vid = stamm
    _zahlen(client, vid, "2023-12-04", 900)
    _zahlen(client, vid, "2024-02-10", 400)
    gesamt = _auszug(client, vid)
    teil = _auszug(client, vid, von="2024-02-01", bis="2024-06-30")
    assert teil["zeilen"][0]["art"] == "vortrag"
    vorher = [z for z in gesamt["zeilen"] if z["datum"] < "2024-02-01"][-1]["saldo"]
    assert teil["zeilen"][0]["saldo"] == vorher
    assert all("2024-02-01" <= z["datum"] <= "2024-06-30" for z in teil["zeilen"][1:])
    assert client.get(f"/miete/vertraege/{vid}/kontoauszug", params={"von": "2024-03-01", "bis": "2024-02-01"}).status_code == 422

    csv = client.get(f"/miete/vertraege/{vid}/kontoauszug.csv")
    assert csv.status_code == 200 and csv.headers["content-type"].startswith("text/csv")
    assert csv.content.decode("utf-8-sig").splitlines()[0].startswith("Datum;Vorgang;Soll")
    pdf = client.get(f"/miete/vertraege/{vid}/kontoauszug.pdf", params={"von": "2024-01-01"})
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")


def test_guthaben_erstattung_und_aufrechnung(client, stamm):
    _, vid = stamm
    a = _daten(_uebernahme(client, _entwurf(client, vid, -160, zugegangen_am="2025-01-10", faellig_am=None)))
    _ausgleich(client, a, "erstattung", "2025-02-03", 60)
    fa = next(f for f in _konto(client, vid)["forderungen"] if f["monat"] == "2025-03-01" and f["typ"] == "kaltmiete")
    _ausgleich(client, a, "aufrechnung", "2025-03-07", 100, gegen_forderung_id=fa["id"], beleg_id=_beleg(client, vid, "auf"),
               notiz="Aufrechnungserklärung und Gegenforderung geprüft.", aufrechnungslage_am="2025-03-06")
    auszug = _auszug(client, vid)
    _pruefen(client, vid, auszug)
    arten = {(z["art"], z["text"].split(" (")[0]) for z in auszug["zeilen"] if z["art"] in ("guthaben", "ausgleich")}
    assert arten == {("guthaben", "Guthaben aus Betriebskostenabrechnung 2023"), ("ausgleich", "Auszahlung Guthaben"),
                     ("ausgleich", "Guthaben aufgerechnet")}


def test_zahlung_fuer_spaetere_monate_und_stichtag_in_der_vergangenheit(client, stamm):
    _, vid = stamm
    _zahlen(client, vid, "2023-12-04", 900)
    z = _daten(client.post("/miete/zahlungen", json={
        "mietvertrag_id": vid, "datum": "2023-12-20", "betrag": 900, "status": "bezahlt", "mietmonat": "2024-02-01",
    }), 201)
    frueh = _auszug(client, vid, bis="2023-12-31")
    zeile = next(x for x in frueh["zeilen"] if x["art"] == "zahlung" and x["datum"] == "2023-12-20")
    assert zeile["haben"] == 0 and any("noch nicht fällig" in d for d in zeile["details"])
    assert all(x["datum"] <= "2023-12-31" for x in frueh["zeilen"])
    assert not any(h.startswith("Der Saldo") for h in frueh["hinweise"])  # kein Abgleich mit dem heutigen Mietkonto
    assert z["id"] and _pruefen(client, vid, _auszug(client, vid)) is None


def test_stornierter_ausgleich_und_summen_mit_vortrag(client, stamm):
    _, vid = stamm
    a = _daten(_uebernahme(client, _entwurf(client, vid, -160, zugegangen_am="2025-01-10", faellig_am=None)))
    a = _ausgleich(client, a, "erstattung", "2025-02-03", 60)
    _daten(client.post(f"/betriebskosten/ausgleiche/{a['ausgleiche'][0]['id']}/stornieren", json={"grund": "irrtümlich erfasst"}))
    auszug = _auszug(client, vid)
    _pruefen(client, vid, auszug)
    assert not any(z["art"] == "ausgleich" for z in auszug["zeilen"])
    teil = _auszug(client, vid, von="2025-01-01")
    s = teil["summen"]
    assert round(s["vortrag"] + s["soll"] - s["haben"], 2) == s["saldo"] == auszug["summen"]["saldo"]


def test_unbekannter_vertrag(client):
    assert client.get("/miete/vertraege/9999/kontoauszug").status_code == 404
