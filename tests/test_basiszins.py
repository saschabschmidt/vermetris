from datetime import date
from decimal import Decimal

from sqlalchemy import select

from app.models_extensions import AuditEreignis
from app.models_mahnwesen import Basiszinssatz
from app.services import basiszins

JANUAR = date(2026, 1, 1)
JULI = date(2026, 7, 1)


def sdmx(*werte):
    spalten = "DATAFLOW;BBK_STD_FREQ;BBK_STD_AREA;BBK_IRCBR_REF_SEC;BBK_IRCBR_CATEGORY;BBK_STD_CURRENCY;BBK_IRCBR_SUFFIX;TIME_PERIOD;OBS_VALUE;TIME_FORMAT;BBK_DECIMALS;BBK_ID"
    zeilen = [f"BBK:BBIN1(1.0);M;DE;BBK;BBKBAS2;EUR;ME;{monat};{satz};P1M;2;{basiszins.ZEITREIHE}" for monat, satz in werte]
    return ("\r\n".join([spalten, *zeilen]) + "\r\n").encode("utf-8-sig")


def test_start_ergaenzt_nur_fehlende_saetze(db_session):
    basiszins.manuell_speichern(db_session, JANUAR, Decimal("8.75"))
    db_session.add(Basiszinssatz(gueltig_ab=JULI, satz=Decimal("-1.50"), quelle="bundesbank"))
    db_session.commit()
    basiszins.ergaenzen(db_session)
    anz = db_session.query(AuditEreignis).count()
    basiszins.ergaenzen(db_session)
    saetze = {s.gueltig_ab: s for s in basiszins.liste(db_session)}
    assert saetze[JANUAR].satz == Decimal("8.75")
    assert saetze[JULI].satz == Decimal("-1.50")
    assert saetze[date(2015, 1, 1)].quelle == "mitgeliefert"
    assert db_session.query(AuditEreignis).count() == anz


def test_abruf_aktualisiert_mitgelieferte_werte_und_meldet_abweichungen(client, db_session, monkeypatch):
    basiszins.ergaenzen(db_session)
    assert client.post("/zinsen/basiszins", json={"gueltig_ab": "2026-07-01", "satz": "-4.50"}).status_code == 200
    monkeypatch.setattr(basiszins, "herunterladen", lambda: sdmx(("2026-01", "2.00"), ("2026-02", "8.00"), ("2026-07", "3.00")))
    antwort = client.post("/zinsen/basiszins/abrufen")
    assert antwort.status_code == 200, antwort.text
    assert antwort.json()["uebernommen"] == 1
    assert [a["uebernommen"] for a in antwort.json()["abweichungen"]] == [True, False]
    saetze = {s["gueltig_ab"]: s for s in client.get("/zinsen/basiszins").json()}
    assert saetze["2026-01-01"]["quelle"] == "bundesbank"
    assert Decimal(saetze["2026-01-01"]["satz"]) == 2
    assert Decimal(saetze["2026-07-01"]["satz"]) == Decimal("-4.50")
    assert "2026-02-01" not in saetze
    assert client.delete("/zinsen/basiszins/2026-01-01").status_code == 422
    assert client.delete("/zinsen/basiszins/2026-07-01").status_code == 204
    assert db_session.scalar(select(AuditEreignis.id).filter_by(quelle="basiszinssaetze", aktion="geloescht"))


def test_falscher_beginn_und_fehler_beim_abruf(client, monkeypatch):
    assert client.post("/zinsen/basiszins", json={"gueltig_ab": "2026-02-01", "satz": "1.00"}).status_code == 422
    monkeypatch.setattr(basiszins, "herunterladen", lambda: b"fehlerhaft")
    antwort = client.post("/zinsen/basiszins/abrufen")
    assert antwort.status_code == 502
    assert "Bundesbank" in antwort.json()["detail"]
