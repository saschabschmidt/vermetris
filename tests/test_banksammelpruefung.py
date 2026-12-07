"""Sammelpruefung der Bankvorschlaege (03.12.2026): Gesamtmuster "wie zuletzt", Sammel-Endpunkte mit Savepoints."""
import json
from datetime import date, datetime
from decimal import Decimal

import pytest

from app.models import Ausgabe, AusgabeGruppe, AusgabePosition, Einheit, Immobilie, KostenVorlage, Mieter
from app.models_extensions import BankImportLauf, Bankkonto, BankUmsatz, BankZuordnung
from app.services import bankvorschlag as bv

KOPF = "Buchungstag;Betrag;Name;IBAN;Verwendungszweck;Saldo nach Buchung\n"


@pytest.fixture()
def stamm(db_session):
    immo = Immobilie(name="Sammelhaus", adresse="Weg 3", bundesland="NW")
    db_session.add(immo)
    db_session.commit()
    e = Einheit(immobilie_id=immo.id, typ="Wohnung", bezeichnung="WE 3")
    m = Mieter(vorname="Max", nachname="TEST-Becker")
    db_session.add_all([e, m])
    db_session.commit()
    return {"immobilie_id": immo.id, "einheit_id": e.id, "mieter_id": m.id}


def _konto(client):
    return client.post("/bankkonten", json={"name": "Mietkonto"}).json()["id"]


def _import(client, k, zeilen):
    roh = (KOPF + "".join(z + "\n" for z in zeilen)).encode()
    files = {"datei": ("a.csv", roh, "text/csv")}
    profil = client.post("/bankimporte/vorschau", data={"bankkonto_id": str(k)}, files=files).json()["profil"]
    r = client.post("/bankimporte", data={"bankkonto_id": str(k), "profil": json.dumps(profil)}, files=files)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _umsaetze(client, k):
    return {(u["buchungstag"], u["betrag"]): u for u in client.get("/bankumsaetze", params={"bankkonto_id": k}).json()}


def _vertrag(client, stamm):
    r = client.post("/miete/vertraege", json={"einheit_id": stamm["einheit_id"], "mieter_id": stamm["mieter_id"],
                                              "startdatum": "2026-01-01", "erste_kondition": {"kaltmiete": 850}})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_gesamtmuster_aufteilung_und_sicher(client, stamm):
    """Frueherer Umsatz 950 = Miete 850 + Kaution 100; neuer Umsatz 950 derselben IBAN -> ein sicherer Vorschlag mit beiden Anteilen."""
    v = _vertrag(client, stamm)
    k = _konto(client)
    _import(client, k, ["05.01.2026;950,00;Max TEST-Becker;DE89370400440532013000;Miete+Kaution;1.950,00",
                        "05.02.2026;950,00;M. B.;DE89370400440532013000;Dauerauftrag;2.900,00",
                        "06.02.2026;900,00;M. B.;DE89370400440532013000;Dauerauftrag;3.800,00"])
    u = _umsaetze(client, k)
    jan, feb, mrz = u[("2026-01-05", 950.0)]["id"], u[("2026-02-05", 950.0)]["id"], u[("2026-02-06", 900.0)]["id"]
    r = client.post(f"/bankumsaetze/{jan}/zuordnungen", json={"anteile": [
        {"ziel": "mietzahlung", "betrag": 850, "mietvertrag_id": v}, {"ziel": "kaution", "betrag": 100, "mietvertrag_id": v}]})
    assert r.status_code == 201, r.text
    vs = client.get(f"/bankumsaetze/{feb}/vorschlaege").json()
    assert vs[0]["sicher"] is True and len(vs[0]["anteile"]) == 2
    assert vs[0]["gruende"] == ["IBAN wie bei der Buchung vom 05.01.2026 (gleiche Aufteilung)"]
    assert [(a["ziel"], a["betrag"], a.get("mietvertrag_id")) for a in vs[0]["anteile"]] == [
        ("mietzahlung", 850.0, v), ("kaution", 100.0, v)]
    assert all(a.get("mietmonat") is None for a in vs[0]["anteile"])  # Standardermittlung von zuordnen
    # abweichender Betrag: kein Gesamtmuster, nur Einzelziel-Vorschlaege (ein Anteil, nicht sicher)
    vs = client.get(f"/bankumsaetze/{mrz}/vorschlaege").json()
    assert all(len(x["anteile"]) == 1 for x in vs) and not any(x["sicher"] for x in vs)
    assert vs[0]["mietvertrag_id"] == v  # bisheriges Einzelziel-Verhalten


def test_sammel_endpunkte_und_uebernehmen(client, stamm):
    """GET sammelvorschlaege liefert offene Umsaetze mit bestem Vorschlag und Hash; POST bucht nur bei passendem Hash, je Umsatz eigener Savepoint."""
    v = _vertrag(client, stamm)
    k = _konto(client)
    lauf = _import(client, k, ["05.01.2026;850,00;Max TEST-Becker;;Miete WE 3;850,00",
                               "06.01.2026;850,00;Max TEST-Becker;;Miete WE 3;1.700,00",
                               "07.01.2026;50,00;Unbekannt;;Sonstiges;1.750,00"])
    eintraege = client.get("/bankumsaetze/sammelvorschlaege", params={"bankkonto_id": k}).json()
    assert len(eintraege) == 3 and all(e["vorschlag_hash"] for e in eintraege if e["vorschlag"])
    nach_lauf = client.get("/bankumsaetze/sammelvorschlaege", params={"bankkonto_id": k, "importlauf_id": lauf}).json()
    assert [e["umsatz"]["id"] for e in nach_lauf] == [e["umsatz"]["id"] for e in eintraege]
    by_rest = {e["rest"]: e for e in eintraege}
    # 850 mit Name + Monats-Soll + Einheit: hoch mit drei Gruenden -> sicher
    sicher = by_rest[850.0]
    assert sicher["vorschlag"]["sicher"] is True and sicher["vorschlag"]["ziel"] == "mietzahlung"
    assert sicher["vorschlag"]["mietvertrag_id"] == v and len(sicher["vorschlag"]["anteile"]) == 1
    andere = by_rest[50.0]
    assert andere["vorschlag"] is None and andere["vorschlag_hash"] is None
    # Uebernehmen: zwei gebucht, einer veraltet (Hash manipuliert), einer Fehler (unbekannte ID) – bricht die anderen nicht ab
    r = client.post("/bankumsaetze/sammelvorschlaege/uebernehmen", json=[
        {"umsatz_id": sicher["umsatz"]["id"], "vorschlag_hash": sicher["vorschlag_hash"]},
        {"umsatz_id": 999999, "vorschlag_hash": "0" * 64},
        {"umsatz_id": andere["umsatz"]["id"], "vorschlag_hash": "0" * 64},
    ])
    assert r.status_code == 200, r.text
    erg = {e["umsatz_id"]: e["ergebnis"] for e in r.json()["ergebnisse"]}
    assert erg[sicher["umsatz"]["id"]] == "gebucht" and erg[999999] == "fehler" and erg[andere["umsatz"]["id"]] == "veraltet"
    # nach der Buchung ist der Umsatz zugeordnet und taucht nicht mehr in der Sammelpruefung auf
    assert client.get(f"/bankumsaetze/{sicher['umsatz']['id']}").json()["status"] == "zugeordnet"
    assert sicher["umsatz"]["id"] not in {e["umsatz"]["id"] for e in
                                          client.get("/bankumsaetze/sammelvorschlaege", params={"bankkonto_id": k}).json()}
    # nochmal mit dem alten Hash: jetzt veraltet, nichts wird doppelt gebucht
    r = client.post("/bankumsaetze/sammelvorschlaege/uebernehmen", json=[
        {"umsatz_id": sicher["umsatz"]["id"], "vorschlag_hash": sicher["vorschlag_hash"]}])
    assert r.json()["ergebnisse"][0]["ergebnis"] == "veraltet"


def test_gesamtmuster_einzelanteil_miete_sicher(client, stamm):
    """Miete 850 von derselben IBAN wie im Vormonat -> bester Vorschlag sicher (gleicher Betrag)."""
    v = _vertrag(client, stamm)
    k = _konto(client)
    _import(client, k, ["05.01.2026;850,00;Max TEST-Becker;DE89370400440532013000;Miete WE 3;850,00",
                        "05.02.2026;850,00;M. B.;DE89370400440532013000;Dauerauftrag;1.700,00",
                        "05.03.2026;900,00;M. B.;DE89370400440532013000;Dauerauftrag;2.600,00"])
    u = _umsaetze(client, k)
    jan, feb, mrz = u[("2026-01-05", 850.0)]["id"], u[("2026-02-05", 850.0)]["id"], u[("2026-03-05", 900.0)]["id"]
    r = client.post(f"/bankumsaetze/{jan}/zuordnungen", json={"anteile": [{"ziel": "mietzahlung", "mietvertrag_id": v}]})
    assert r.status_code == 201, r.text
    vs = client.get(f"/bankumsaetze/{feb}/vorschlaege").json()
    assert vs[0]["sicher"] is True and vs[0]["mietvertrag_id"] == v and len(vs[0]["anteile"]) == 1
    assert vs[0]["anteile"][0]["betrag"] == 850.0 and "(gleicher Betrag)" in vs[0]["gruende"][0]
    vs = client.get(f"/bankumsaetze/{mrz}/vorschlaege").json()  # abweichender Betrag: nicht sicher
    assert not any(x["sicher"] for x in vs)


def test_bankvorschlag_mietmonat_laufender_monat(client, stamm):
    """03.12.2026: Bankvorschlag/Sammelprüfung liefern mietmonat (laufender Monat) und buchen in diesen Monat."""
    v = _vertrag(client, stamm)
    client.get(f"/miete/vertraege/{v}/mietkonto")  # Sollstellung bis heute
    k = _konto(client)
    _import(client, k, ["05.12.2026;850,00;Max TEST-Becker;;Miete WE 3;850,00"])
    u = _umsaetze(client, k)
    uid = u[("2026-12-05", 850.0)]["id"]
    vs = client.get(f"/bankumsaetze/{uid}/vorschlaege").json()
    mv = next(x for x in vs if x["ziel"] == "mietzahlung")
    assert mv["mietmonat"] == "2026-12-01" and mv["anteile"][0]["mietmonat"] == "2026-12-01"
    eintraege = client.get("/bankumsaetze/sammelvorschlaege", params={"bankkonto_id": k}).json()
    e = next(x for x in eintraege if x["umsatz"]["id"] == uid)
    assert e["vorschlag"]["mietmonat"] == "2026-12-01" and e["vorschlag_hash"]
    r = client.post("/bankumsaetze/sammelvorschlaege/uebernehmen", json=[{"umsatz_id": uid, "vorschlag_hash": e["vorschlag_hash"]}])
    assert r.json()["ergebnisse"][0]["ergebnis"] == "gebucht"
    assert client.get(f"/bankumsaetze/{uid}").json()["zuordnungen"][0]["mietmonate"] == ["2026-12-01"]


def _nur_maerz_dez_januar_offen(client, db_session, v):
    """Nur März 2026, Dezember 2026 und Januar 2027 als Forderungen offen."""
    assert client.post("/miete/sollstellungen", params={"bis_monat": "2027-01-01"}).status_code in (200, 204)
    from app.models import Forderung
    for f in db_session.query(Forderung).filter(Forderung.mietvertrag_id == v,
                                                Forderung.monat.notin_([date(2026, 3, 1), date(2026, 12, 1), date(2027, 1, 1)])):
        db_session.delete(f)
    db_session.commit()


def test_bankpfad_w1_dezember_bezahlt_zahlung_20_12_bleibt_guthaben(client, db_session, stamm):
    """Dezember bezahlt, Januar + März offen, Bankumsatz 20.12.
    -> kein Zielmonat (laufender Monat bezahlt, keiner genannt) -> die ganzen 850 € bleiben Guthaben;
    keine automatische Verteilung auf März."""
    v = _vertrag(client, stamm)
    _nur_maerz_dez_januar_offen(client, db_session, v)
    z = client.post("/miete/zahlungen", json={"mietvertrag_id": v, "datum": "2026-12-03", "betrag": 850, "art": "miete",
                                               "status": "bezahlt", "nach_vorschlag_zuordnen": True})
    assert z.status_code in (200, 201), z.text
    k = _konto(client)
    _import(client, k, ["20.12.2026;850,00;Max TEST-Becker;;Miete WE 3;850,00"])
    u = _umsaetze(client, k)
    uid = u[("2026-12-20", 850.0)]["id"]
    vs = client.get(f"/bankumsaetze/{uid}/vorschlaege").json()
    mv = next(x for x in vs if x["ziel"] == "mietzahlung")
    assert mv.get("mietmonat") is None  # laufender Monat (Dezember) ist bezahlt
    r = client.post(f"/bankumsaetze/{uid}/zuordnungen", json={"anteile": [
        {"ziel": "mietzahlung", "betrag": 850, "mietvertrag_id": v, **({"mietmonat": mv["mietmonat"]} if mv.get("mietmonat") else {})}]})
    assert r.status_code == 201, r.text
    z0 = client.get(f"/bankumsaetze/{uid}").json()["zuordnungen"][0]
    assert z0["mietmonate"] == [] and z0["mietguthaben"] == 850.0


def test_bankpfad_w2_ueberzahlung_bleibt_guthaben(client, db_session, stamm):
    """1.200 € mit mietmonat Dezember -> 850 € decken Dezember,
    350 € bleiben als offenes Guthaben (keine automatische Verrechnung auf März; die geht nur auf
    ausdrückliche Wahl mit verrechnung, siehe test_mietguthaben.py)."""
    v = _vertrag(client, stamm)
    client.get(f"/miete/vertraege/{v}/mietkonto")  # Sollstellung bis heute
    from app.models import Forderung
    for f in db_session.query(Forderung).filter(Forderung.mietvertrag_id == v,
                                                Forderung.monat.notin_([date(2026, 3, 1), date(2026, 12, 1)])):
        db_session.delete(f)
    db_session.commit()
    k = _konto(client)
    _import(client, k, ["01.12.2026;1200,00;Max TEST-Becker;;Miete WE 3;1.200,00"])
    u = _umsaetze(client, k)
    uid = u[("2026-12-01", 1200.0)]["id"]
    vs = client.get(f"/bankumsaetze/{uid}/vorschlaege").json()
    mv = next(x for x in vs if x["ziel"] == "mietzahlung")
    assert mv["mietmonat"] == "2026-12-01"
    r = client.post(f"/bankumsaetze/{uid}/zuordnungen", json={"anteile": [
        {"ziel": "mietzahlung", "betrag": 1200, "mietvertrag_id": v, "mietmonat": mv["mietmonat"]}]})
    assert r.status_code == 201, r.text
    z0 = client.get(f"/bankumsaetze/{uid}").json()["zuordnungen"][0]
    assert z0["mietmonate"] == ["2026-12-01"] and z0["mietguthaben"] == 350.0


# --- Gesamtmuster direkt auf Modellebene: Vorlagen-Ausgabe, Vorlagengruppe, nicht uebertragbare Einzelrechnung ---

def _konto_und_lauf(db_session):
    k = Bankkonto(name="Giro", art="objekt", aktiv=True)
    db_session.add(k)
    db_session.commit()
    lauf = BankImportLauf(bankkonto_id=k.id, zeitpunkt=datetime(2026, 2, 1), sha256="x" * 64, groesse=1,
                          profil_json="{}", zeilen=1, importiert=1, dubletten=0, fehler=0, status="importiert")
    db_session.add(lauf)
    db_session.commit()
    return k, lauf


def _umsatz(db_session, lauf, k, tag, betrag, gegenpartei="TEST-Lieferant", gegen_iban=None, quellzeile=1):
    u = BankUmsatz(bankkonto_id=k.id, importlauf_id=lauf.id, quellzeile=quellzeile, buchungstag=tag, betrag=Decimal(str(betrag)),
                   waehrung="EUR", gegenpartei=gegenpartei, gegen_iban=gegen_iban, fingerprint=f"fp-{quellzeile}", status="offen")
    db_session.add(u)
    db_session.commit()
    return u


def _zuordnung(db_session, u, ziel, betrag, **kw):
    kw.setdefault("ausgabe_erstellt", False)
    kw.setdefault("ausgabe_bezahlt_gesetzt", False)
    z = BankZuordnung(bankumsatz_id=u.id, ziel=ziel, betrag=Decimal(str(betrag)), status="bestaetigt",
                      erstellt_am=datetime(2026, 1, 1), **kw)
    db_session.add(z)
    db_session.commit()
    return z


def _ausgabe(db_session, stamm, betrag, vorlage_id=None, vorlage_termin=None, gruppe_id=None, datum=date(2026, 1, 5)):
    a = Ausgabe(datum=datum, immobilie_id=stamm["immobilie_id"], einheit_id=stamm["einheit_id"], gruppe_id=gruppe_id,
                vorlage_id=vorlage_id, vorlage_termin=vorlage_termin,
                positionen=[AusgabePosition(kategorie="grundsteuer", betrag=Decimal(str(betrag)))])
    db_session.add(a)
    db_session.commit()
    return a


def _gruppe(db_session, betrag, vorlage_gruppe_id=None, vorlage_termin=None, bezeichnung="TEST-Gruppe"):
    g = AusgabeGruppe(bezeichnung=bezeichnung, gesamtbetrag=Decimal(str(betrag)), quoten={}, grundlage="test",
                      ist_vorlage=False, vorlage_gruppe_id=vorlage_gruppe_id, vorlage_termin=vorlage_termin,
                      erstellt_am=datetime(2026, 1, 1), aktualisiert_am=datetime(2026, 1, 1))
    db_session.add(g)
    db_session.commit()
    return g


def test_muster_vorlagen_ausgabe_naechster_termin(db_session, stamm):
    """Vorlagen-Ausgabe: die noch nicht bankzugeordnete Ausgabe derselben Vorlage mit gleichem Betrag, Termin dem Buchungstag am naechsten (+/-45 Tage)."""
    from app.models import Darlehen

    k, lauf = _konto_und_lauf(db_session)
    vorlage = KostenVorlage(bezeichnung="TEST-Grundsteuer", immobilie_id=stamm["immobilie_id"], einheit_id=stamm["einheit_id"],
                            turnus="jaehrlich", erster_termin=date(2026, 1, 1))
    db_session.add(vorlage)
    db_session.commit()
    alt_ausgabe = _ausgabe(db_session, stamm, 100, vorlage_id=vorlage.id, vorlage_termin=date(2026, 1, 15))
    nah = _ausgabe(db_session, stamm, 100, vorlage_id=vorlage.id, vorlage_termin=date(2026, 2, 25))      # 5 Tage nach Buchung
    weiter = _ausgabe(db_session, stamm, 100, vorlage_id=vorlage.id, vorlage_termin=date(2026, 2, 10))   # 10 Tage vor Buchung
    zu_weit = _ausgabe(db_session, stamm, 100, vorlage_id=vorlage.id, vorlage_termin=date(2026, 4, 20))  # 59 Tage: ausserhalb
    darlehen = Darlehen(immobilie_id=stamm["immobilie_id"], kreditgeber="TEST-Bank", ursprungsbetrag=Decimal("10000"))
    db_session.add(darlehen)
    db_session.commit()
    alt = _umsatz(db_session, lauf, k, date(2026, 1, 20), -200, quellzeile=1)
    _zuordnung(db_session, alt, "ausgabe", 100, ausgabe_id=alt_ausgabe.id)
    _zuordnung(db_session, alt, "darlehensrate", 100, darlehen_id=darlehen.id)
    neu = _umsatz(db_session, lauf, k, date(2026, 2, 20), -200, quellzeile=2)
    vs = bv.vorschlaege(db_session, neu)
    assert vs[0]["sicher"] is True and len(vs[0]["anteile"]) == 2
    anteile = {a["ziel"]: a for a in vs[0]["anteile"]}
    assert anteile["ausgabe"]["ausgabe_id"] == nah.id  # naechster Termin, nicht weiter/zu_weit
    assert anteile["darlehensrate"]["darlehen_id"] == darlehen.id
    assert vs[0]["gruende"] == ["Name wie bei der Buchung vom 20.01.2026 (gleiche Aufteilung)"]
    # nur noch die Ausgabe ausserhalb des Fensters offen: kein Gesamtmuster
    db_session.delete(nah)
    db_session.delete(weiter)
    db_session.commit()
    vs = bv.vorschlaege(db_session, neu)
    assert all(len(x["anteile"]) == 1 for x in vs) and not any(x["sicher"] for x in vs)


def test_muster_vorlagengruppe_naechster_termin(db_session, stamm):
    """Vorlagengruppe: die noch nicht bankzugeordnete Gruppe derselben Vorlagengruppe mit gleichem Gesamtbetrag, Termin am naechsten (+/-45 Tage)."""
    from app.models import Darlehen

    k, lauf = _konto_und_lauf(db_session)
    vg = _gruppe(db_session, 150, bezeichnung="TEST-Vorlagengruppe")
    vg.ist_vorlage = True
    db_session.commit()
    alt_gruppe = _gruppe(db_session, 150, vorlage_gruppe_id=vg.id, vorlage_termin=date(2026, 1, 10))
    alt_teil = _ausgabe(db_session, stamm, 150, gruppe_id=alt_gruppe.id)
    nah = _gruppe(db_session, 150, vorlage_gruppe_id=vg.id, vorlage_termin=date(2026, 2, 18), bezeichnung="TEST-Gruppe Februar")
    zu_weit = _gruppe(db_session, 150, vorlage_gruppe_id=vg.id, vorlage_termin=date(2026, 5, 1), bezeichnung="TEST-Gruppe Mai")
    darlehen = Darlehen(immobilie_id=stamm["immobilie_id"], kreditgeber="TEST-Bank", ursprungsbetrag=Decimal("10000"))
    db_session.add(darlehen)
    db_session.commit()
    alt = _umsatz(db_session, lauf, k, date(2026, 1, 20), -250, quellzeile=1)
    _zuordnung(db_session, alt, "ausgabe", 150, ausgabe_id=alt_teil.id, gruppenbuchung="abc123")
    _zuordnung(db_session, alt, "darlehensrate", 100, darlehen_id=darlehen.id)
    neu = _umsatz(db_session, lauf, k, date(2026, 2, 20), -250, quellzeile=2)
    vs = bv.vorschlaege(db_session, neu)
    assert vs[0]["sicher"] is True
    anteile = {a["ziel"]: a for a in vs[0]["anteile"]}
    assert anteile["ausgabe"]["ausgabe_gruppe_id"] == nah.id and anteile["ausgabe"]["betrag"] == 150.0
    assert zu_weit.id not in {a.get("ausgabe_gruppe_id") for a in vs[0]["anteile"]}


def test_gesamtmuster_darlehensrate_einzelanteil_sicher(db_session, stamm):
    """Darlehensrate in gleicher Höhe von derselben Gegenseite -> sicher (gleicher Betrag)."""
    from app.models import Darlehen

    k, lauf = _konto_und_lauf(db_session)
    darlehen = Darlehen(immobilie_id=stamm["immobilie_id"], kreditgeber="TEST-Bank", ursprungsbetrag=Decimal("10000"))
    db_session.add(darlehen)
    db_session.commit()
    alt = _umsatz(db_session, lauf, k, date(2026, 1, 30), -512, gegenpartei="TEST-Bank", quellzeile=1)
    _zuordnung(db_session, alt, "darlehensrate", 512, darlehen_id=darlehen.id)
    neu = _umsatz(db_session, lauf, k, date(2026, 2, 28), -512, gegenpartei="TEST-Bank", quellzeile=2)
    vs = bv.vorschlaege(db_session, neu)
    assert vs[0]["sicher"] is True and vs[0]["darlehen_id"] == darlehen.id
    assert len(vs[0]["anteile"]) == 1 and "(gleicher Betrag)" in vs[0]["gruende"][0]


def test_gesamtmuster_vorlagengruppe_ein_anteil_sicher(db_session, stamm):
    """Hausgeld auf die nächste Vorlagengruppe (ein Anteil) -> sicher mit ausgabe_gruppe_id."""
    k, lauf = _konto_und_lauf(db_session)
    vg = _gruppe(db_session, 150, bezeichnung="TEST-Vorlagengruppe Hausgeld")
    vg.ist_vorlage = True
    db_session.commit()
    alt_gruppe = _gruppe(db_session, 150, vorlage_gruppe_id=vg.id, vorlage_termin=date(2026, 1, 10), bezeichnung="TEST-Hausgeld Januar")
    alt_teil = _ausgabe(db_session, stamm, 150, gruppe_id=alt_gruppe.id)
    nah = _gruppe(db_session, 150, vorlage_gruppe_id=vg.id, vorlage_termin=date(2026, 2, 18), bezeichnung="TEST-Hausgeld Februar")
    _gruppe(db_session, 150, vorlage_gruppe_id=vg.id, vorlage_termin=date(2026, 5, 1), bezeichnung="TEST-Hausgeld Mai")
    alt = _umsatz(db_session, lauf, k, date(2026, 1, 20), -150, quellzeile=1)
    _zuordnung(db_session, alt, "ausgabe", 150, ausgabe_id=alt_teil.id, gruppenbuchung="hg1")
    neu = _umsatz(db_session, lauf, k, date(2026, 2, 20), -150, quellzeile=2)
    vs = bv.vorschlaege(db_session, neu)
    assert vs[0]["sicher"] is True and len(vs[0]["anteile"]) == 1
    assert vs[0]["anteile"][0]["ausgabe_gruppe_id"] == nah.id and vs[0]["anteile"][0]["betrag"] == 150.0
    assert "(gleicher Betrag)" in vs[0]["gruende"][0]


def test_muster_nicht_uebertragbare_einzelrechnung(db_session, stamm):
    """Bestimmte Einzelrechnung ohne Vorlage laesst sich nicht uebertragen: kein Gesamtvorschlag."""
    from app.models import Darlehen

    k, lauf = _konto_und_lauf(db_session)
    alt_ausgabe = _ausgabe(db_session, stamm, 120)  # keine Vorlage
    darlehen = Darlehen(immobilie_id=stamm["immobilie_id"], kreditgeber="TEST-Bank", ursprungsbetrag=Decimal("10000"))
    db_session.add(darlehen)
    db_session.commit()
    alt = _umsatz(db_session, lauf, k, date(2026, 1, 20), -200, quellzeile=1)
    _zuordnung(db_session, alt, "ausgabe", 120, ausgabe_id=alt_ausgabe.id)
    _zuordnung(db_session, alt, "darlehensrate", 80, darlehen_id=darlehen.id)
    neu = _umsatz(db_session, lauf, k, date(2026, 2, 20), -200, quellzeile=2)
    vs = bv.vorschlaege(db_session, neu)
    assert all(len(x["anteile"]) == 1 for x in vs) and not any(x["sicher"] for x in vs)


def test_muster_neu_angelegte_ausgabe(db_session, stamm):
    """Neu angelegte Ausgabe (ausgabe_erstellt): Muster mit ausgabe_neu (Objekt, Einheit, Kategorie wie damals)."""
    k, lauf = _konto_und_lauf(db_session)
    from app.models import Darlehen

    darlehen = Darlehen(immobilie_id=stamm["immobilie_id"], kreditgeber="TEST-Bank", ursprungsbetrag=Decimal("10000"))
    db_session.add(darlehen)
    db_session.commit()
    alt = _umsatz(db_session, lauf, k, date(2026, 1, 20), -300, quellzeile=1)
    neu_ausgabe = _ausgabe(db_session, stamm, 200)
    _zuordnung(db_session, alt, "ausgabe", 200, ausgabe_id=neu_ausgabe.id, ausgabe_erstellt=True)
    _zuordnung(db_session, alt, "darlehensrate", 100, darlehen_id=darlehen.id)
    neu = _umsatz(db_session, lauf, k, date(2026, 2, 20), -300, quellzeile=2)
    vs = bv.vorschlaege(db_session, neu)
    assert vs[0]["sicher"] is True
    anteile = {a["ziel"]: a for a in vs[0]["anteile"]}
    assert anteile["ausgabe"]["ausgabe_neu"] == {"immobilie_id": stamm["immobilie_id"], "einheit_id": stamm["einheit_id"],
                                                 "kategorie": "grundsteuer"}
