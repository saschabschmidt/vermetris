"""Mietüberzahlung als Guthaben; Verrechnung nur auf ausdrückliche Wahl (06.12.2026).

Fachliche Entscheidung: Ein Mieteingang deckt den Zielmonat; ein Überschuss bleibt standardmäßig
als offenes Guthaben. Mit offenen Rückständen wird nur verrechnet, wenn der Nutzer das ausdrücklich
wählt und nach einer Vorschau bestätigt (§ 366 Abs. 2 BGB: fällige vor nicht fälligen, älteste zuerst).
Das ersetzt die frühere automatische Restverteilung.
"""
import json
from datetime import date

import pytest

CSV = """Buchungstag;Betrag;Name;Verwendungszweck;Transaktions-ID
05.02.2026;850,00;Guthaben;Miete Februar 2026;T-G1
06.02.2026;1200,00;Guthaben;Miete Februar 2026;T-G2
07.02.2026;850,00;Guthaben;Miete Februar 2026;T-G3
"""


@pytest.fixture()
def stamm(db_session):
    from app.models import Einheit, Immobilie, Mieter
    immo = Immobilie(name="Guthabenhaus", adresse="Weg 7", bundesland="NW")
    db_session.add(immo)
    db_session.commit()
    e = Einheit(immobilie_id=immo.id, typ="Wohnung", bezeichnung="WE G")
    m = Mieter(vorname="G.", nachname="Guthaben")
    db_session.add_all([e, m])
    db_session.commit()
    return {"e": e.id, "m": m.id}


def _vertrag(client, stamm, kalt=800):
    r = client.post("/miete/vertraege", json={"einheit_id": stamm["e"], "mieter_id": stamm["m"], "startdatum": "2026-01-01",
                                              "erste_kondition": {"kaltmiete": kalt}})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _sollstellung(client, bis="2026-03-01"):
    assert client.post("/miete/sollstellungen", params={"bis_monat": bis}).status_code == 200


def _januar_30_offen(client, v):
    """Januar-Soll 800 €; 770 € fest zugeordnet -> 30 € Rückstand aus dem Vormonat."""
    _sollstellung(client)
    konto = client.get(f"/miete/vertraege/{v}/mietkonto").json()
    jan = next(f for f in konto["forderungen"] if f["monat"] == "2026-01-01")
    r = client.post("/miete/zahlungen", json={"mietvertrag_id": v, "datum": "2026-01-05", "betrag": 770.0, "art": "miete",
                                              "zuordnungen": [{"forderung_id": jan["id"], "betrag": 770.0}]})
    assert r.status_code == 201, r.text
    return jan["id"]


def _konto(client, v):
    return client.get(f"/miete/vertraege/{v}/mietkonto").json()


def _umsaetze(client):
    k = client.post("/bankkonten", json={"name": "Guthabenkonto"}).json()["id"]
    files = {"datei": ("g.csv", CSV.encode(), "text/csv")}
    profil = client.post("/bankimporte/vorschau", data={"bankkonto_id": str(k)}, files=files).json()["profil"]
    assert client.post("/bankimporte", data={"bankkonto_id": str(k), "profil": json.dumps(profil)}, files=files).status_code == 201
    umsaetze = {u["bank_id"]: u["id"] for u in client.get("/bankumsaetze", params={"bankkonto_id": k}).json()}
    return k, umsaetze


def _vorschau(client, v, betrag=850.0, buchungstag="2026-02-05", mietmonat="2026-02-01", verwendungszweck="Miete Februar 2026"):
    r = client.post("/bank/mietzahlung/vorschau", json={
        "mietvertrag_id": v, "betrag": betrag, "buchungstag": buchungstag,
        "mietmonat": mietmonat, "verwendungszweck": verwendungszweck})
    assert r.status_code == 200, r.text
    return r.json()


def test_vorschau_zeigt_deckung_ueberschuss_und_verrechnung(client, stamm):
    """Abnahme: Soll 800 €, Zahlung 850 €, Vormonat 30 € offen – die Vorschau zeigt genau das."""
    v = _vertrag(client, stamm)
    jan_id = _januar_30_offen(client, v)
    vor = _vorschau(client, v)
    assert vor["zielmonat"] == "2026-02-01"
    assert [(d["monat"], d["soll"], d["offen"], d["vorgesehen"]) for d in vor["deckung"]] == [("2026-02-01", 800.0, 800.0, 800.0)]
    assert vor["ueberschuss"] == 50.0
    assert [(x["forderung_id"], x["monat"], x["betrag"]) for x in vor["verrechnung"]] == [(jan_id, "2026-01-01", 30.0)]
    assert vor["guthaben_nach_verrechnung"] == 20.0
    # rein lesend: nichts gespeichert
    konto = _konto(client, v)
    assert konto["zahlungen"] == [z for z in konto["zahlungen"] if z["betrag"] == 770.0]
    assert konto["summen"]["guthaben"] == 0.0


def test_standardbuchung_ueberschuss_bleibt_guthaben_rueckstand_bleibt(client, stamm):
    """Abnahme: Standardbuchung ohne verrechnung – 800 € decken Februar, 50 € Guthaben, 30 € Rückstand bleibt."""
    v = _vertrag(client, stamm)
    _januar_30_offen(client, v)
    konto_id, umsaetze = _umsaetze(client)
    r = client.post(f"/bankumsaetze/{umsaetze['T-G1']}/zuordnungen", json={"anteile": [
        {"ziel": "mietzahlung", "betrag": 850, "mietvertrag_id": v, "mietmonat": "2026-02-01"}]})
    assert r.status_code == 201, r.text
    z0 = r.json()["zuordnungen"][0]
    assert z0["mietmonate"] == ["2026-02-01"] and z0["mietguthaben"] == 50.0
    konto = _konto(client, v)
    offen = {f["monat"]: f["offen"] for f in konto["forderungen"]}
    assert offen["2026-01-01"] == 30.0  # Rückstand bleibt (keine automatische Verrechnung)
    assert offen["2026-02-01"] == 0.0
    assert konto["summen"]["guthaben"] == 50.0


def test_buchung_mit_bestaetigter_verrechnung(client, stamm):
    """Abnahme: mit bestätigter Verrechnung – 30 € auf den Rückstand, 20 € Guthaben."""
    v = _vertrag(client, stamm)
    jan_id = _januar_30_offen(client, v)
    konto_id, umsaetze = _umsaetze(client)
    vor = _vorschau(client, v)
    r = client.post(f"/bankumsaetze/{umsaetze['T-G1']}/zuordnungen", json={"anteile": [
        {"ziel": "mietzahlung", "betrag": 850, "mietvertrag_id": v, "mietmonat": "2026-02-01",
         "verrechnung": [{"forderung_id": x["forderung_id"], "betrag": x["betrag"]} for x in vor["verrechnung"]]}]})
    assert r.status_code == 201, r.text
    z0 = r.json()["zuordnungen"][0]
    assert sorted(z0["mietmonate"]) == ["2026-01-01", "2026-02-01"] and z0["mietguthaben"] == 20.0
    konto = _konto(client, v)
    offen = {f["monat"]: f["offen"] for f in konto["forderungen"]}
    assert offen["2026-01-01"] == 0.0 and offen["2026-02-01"] == 0.0
    assert konto["summen"]["guthaben"] == 20.0


def test_zweite_zahlung_fuer_bezahlten_monat_vollstaendig_guthaben(client, stamm):
    """Abnahme: Ist der Zielmonat schon bezahlt, bleibt die zweite Zahlung vollständig Guthaben."""
    v = _vertrag(client, stamm)
    _sollstellung(client)
    konto_id, umsaetze = _umsaetze(client)
    for tid in ("T-G1", "T-G3"):  # zwei Zahlungen à 850 € mit Zielmonat Februar
        r = client.post(f"/bankumsaetze/{umsaetze[tid]}/zuordnungen", json={"anteile": [
            {"ziel": "mietzahlung", "betrag": 850, "mietvertrag_id": v, "mietmonat": "2026-02-01"}]})
        assert r.status_code == 201, r.text
    z3 = client.get(f"/bankumsaetze/{umsaetze['T-G3']}").json()["zuordnungen"][0]
    assert z3["mietmonate"] == [] and z3["mietguthaben"] == 850.0  # Februar war schon bezahlt
    assert _konto(client, v)["summen"]["guthaben"] == 900.0  # 50 € + 850 €


def test_sammelpruefung_nie_automatische_verrechnung(client, stamm):
    """Abnahme: Sammelprüfung (sammel_uebernehmen) ordnet nur den Zielmonat zu, nie automatisch verrechnen."""
    v = _vertrag(client, stamm)
    _januar_30_offen(client, v)
    konto_id, umsaetze = _umsaetze(client)
    # Sammelvorschlag für T-G2 (1.200 €): Hash holen und übernehmen
    eintraege = client.get("/bankumsaetze/sammelvorschlaege", params={"bankkonto_id": konto_id}).json()
    e = next(x for x in eintraege if x["umsatz"]["id"] == umsaetze["T-G2"])
    assert e["vorschlag"]["mietmonat"] == "2026-02-01"  # Zielmonat geht in den vorschlag_hash ein
    r = client.post("/bankumsaetze/sammelvorschlaege/uebernehmen", json=[{"umsatz_id": e["umsatz"]["id"], "vorschlag_hash": e["vorschlag_hash"]}])
    assert r.json()["ergebnisse"][0]["ergebnis"] == "gebucht"
    z0 = client.get(f"/bankumsaetze/{umsaetze['T-G2']}").json()["zuordnungen"][0]
    assert z0["mietmonate"] == ["2026-02-01"] and z0["mietguthaben"] == 400.0
    offen = {f["monat"]: f["offen"] for f in _konto(client, v)["forderungen"]}
    assert offen["2026-01-01"] == 30.0  # Rückstand bleibt – keine automatische Verrechnung


def test_manuelle_erfassung_nur_zielmonat(client, stamm):
    """Abnahme: manuelle Zahlungserfassung (nach_vorschlag_zuordnen) – nur Zielmonat, Rest Guthaben."""
    v = _vertrag(client, stamm)
    _januar_30_offen(client, v)
    r = client.post("/miete/zahlungen", json={"mietvertrag_id": v, "datum": "2026-02-05", "betrag": 1200.0, "art": "miete",
                                              "kommentar": "Miete Februar 2026", "nach_vorschlag_zuordnen": True})
    assert r.status_code == 201, r.text
    konto = _konto(client, v)
    offen = {f["monat"]: f["offen"] for f in konto["forderungen"]}
    assert offen["2026-02-01"] == 0.0 and offen["2026-01-01"] == 30.0
    assert konto["summen"]["guthaben"] == 400.0


def test_veraltete_verrechnung_409_nichts_gespeichert(client, stamm):
    """Abnahme: Forderung inzwischen anderweitig bezahlt -> 409, nichts wird gespeichert."""
    v = _vertrag(client, stamm)
    jan_id = _januar_30_offen(client, v)
    konto_id, umsaetze = _umsaetze(client)
    vor = _vorschau(client, v)
    assert any(x["forderung_id"] == jan_id for x in vor["verrechnung"])
    # Rückstand zwischenzeitlich anderweitig getilgt
    r = client.post("/miete/zahlungen", json={"mietvertrag_id": v, "datum": "2026-02-04", "betrag": 30.0, "art": "miete",
                                              "zuordnungen": [{"forderung_id": jan_id, "betrag": 30.0}]})
    assert r.status_code == 201, r.text
    r = client.post(f"/bankumsaetze/{umsaetze['T-G1']}/zuordnungen", json={"anteile": [
        {"ziel": "mietzahlung", "betrag": 850, "mietvertrag_id": v, "mietmonat": "2026-02-01",
         "verrechnung": [{"forderung_id": jan_id, "betrag": 30.0}]}]})
    assert r.status_code == 409, r.text
    assert "anderweitig" in r.json()["detail"]
    # nichts gespeichert: Umsatz weiterhin offen, keine Zahlung angelegt
    assert client.get(f"/bankumsaetze/{umsaetze['T-G1']}").json()["status"] == "offen"
    assert len(_konto(client, v)["zahlungen"]) == 2  # nur die beiden manuellen Zahlungen


def test_verrechnung_uebersteigt_ueberschuss_409(client, stamm):
    v = _vertrag(client, stamm)
    jan_id = _januar_30_offen(client, v)
    konto_id, umsaetze = _umsaetze(client)
    r = client.post(f"/bankumsaetze/{umsaetze['T-G1']}/zuordnungen", json={"anteile": [
        {"ziel": "mietzahlung", "betrag": 850, "mietvertrag_id": v, "mietmonat": "2026-02-01",
         "verrechnung": [{"forderung_id": jan_id, "betrag": 100.0}]}]})  # > Überschuss 50 €
    assert r.status_code == 409, r.text
    assert client.get(f"/bankumsaetze/{umsaetze['T-G1']}").json()["status"] == "offen"


def test_mietuebersicht_guthaben_neben_rueckstand_und_summe(client, stamm):
    """Abnahme: Mietübersicht zeigt Guthaben und Rückstand je Vertrag nebeneinander; Summe stimmt."""
    v = _vertrag(client, stamm)
    _januar_30_offen(client, v)
    konto_id, umsaetze = _umsaetze(client)
    r = client.post(f"/bankumsaetze/{umsaetze['T-G1']}/zuordnungen", json={"anteile": [
        {"ziel": "mietzahlung", "betrag": 850, "mietvertrag_id": v, "mietmonat": "2026-02-01"}]})
    assert r.status_code == 201, r.text
    daten = client.get("/miete/uebersicht", params={"jahr": 2026, "monat": 2}).json()
    z = next(z for z in daten["zeilen"] if z["mietvertrag_id"] == v)
    assert z["rueckstand"] == 30.0 and z["guthaben"] == 50.0  # beides gleichzeitig sichtbar
    assert daten["summen"]["rueckstand"] == 30.0 and daten["summen"]["guthaben"] == 50.0


def test_mietmonat_aendern_setzt_ueberschuss_auf_guthaben(client, stamm):
    """Altbestand (Punkt 5): „Mietmonat ändern“ reicht zur Korrektur – der Überschuss wird wieder Guthaben."""
    v = _vertrag(client, stamm)
    jan_id = _januar_30_offen(client, v)
    konto_id, umsaetze = _umsaetze(client)
    vor = _vorschau(client, v)
    r = client.post(f"/bankumsaetze/{umsaetze['T-G2']}/zuordnungen", json={"anteile": [
        {"ziel": "mietzahlung", "betrag": 1200, "mietvertrag_id": v, "mietmonat": "2026-02-01",
         "verrechnung": [{"forderung_id": x["forderung_id"], "betrag": x["betrag"]} for x in vor["verrechnung"]]}]})
    assert r.status_code == 201, r.text
    z0 = r.json()["zuordnungen"][0]
    assert sorted(z0["mietmonate"]) == ["2026-01-01", "2026-02-01"] and z0["mietguthaben"] == 370.0
    # Korrektur: alles auf März legen -> März 800 €, Rest 400 € wird wieder Guthaben, Januar offen 30 €
    r = client.post(f"/bankzuordnungen/{z0['id']}/mietmonat", json={"mietmonat": "2026-03-01"})
    assert r.status_code == 200, r.text
    neu = r.json()["zuordnungen"][0]
    assert neu["mietmonate"] == ["2026-03-01"] and neu["mietguthaben"] == 400.0
    offen = {f["monat"]: f["offen"] for f in _konto(client, v)["forderungen"]}
    assert offen["2026-01-01"] == 30.0 and offen["2026-02-01"] == 800.0 and offen["2026-03-01"] == 0.0
