"""GENESIS-Abruf (Verbraucherpreisindex), Veröffentlichungsstand und Basisjahr-Umstellung."""
from datetime import date, datetime
from decimal import Decimal

import pytest

from app.models import Einheit, Immobilie, Mieter
from app.models_extensions import Verbraucherpreisindex, VpiAbruf
from app.services import geheim
from app.services import indexmiete as im
from app.services import vpi_genesis as g

SCHLUESSEL = "test-schluessel-fuer-die-geheimnisablage-0123456789"
TOKEN = "0123456789abcdef0123456789abcdef"

FFCSV = (
    "statistics_code;statistics_label;time_code;time_label;time;1_variable_code;1_variable_label;1_variable_attribute_code;"
    "1_variable_attribute_label;value;value_unit;value_variable_code;value_variable_label\n"
    "61111;Verbraucherpreisindex;JAHR;Jahr;2025;MONAT;Monate;MONAT01;Januar;120,3;2020=100;PREIS1;Verbraucherpreisindex\n"
    "61111;Verbraucherpreisindex;JAHR;Jahr;2025;MONAT;Monate;MONAT01;Januar;2,3;%;PREIS2;Veränderung zum Vorjahresmonat\n"
    "61111;Verbraucherpreisindex;JAHR;Jahr;2025;MONAT;Monate;MONAT02;Februar;120,8;2020=100;PREIS1;Verbraucherpreisindex\n"
    "61111;Verbraucherpreisindex;JAHR;Jahr;2025;MONAT;Monate;MONAT03;März;...;2020=100;PREIS1;Verbraucherpreisindex\n"
)
DATENCSV = (
    "Verbraucherpreisindex für Deutschland;\nDeutschland;\nVerbraucherpreisindex (2020=100);\n"
    "2025;Januar;120,3;2,3;\n2025;Februar;120,8;2,3;\n2025;März;...;...;\n"
)


@pytest.fixture()
def daten(tmp_path, monkeypatch):
    d = tmp_path / "daten"
    d.mkdir()
    monkeypatch.setenv("VERMETRIS_DATA_DIR", str(d))
    monkeypatch.setenv(geheim.SCHLUESSEL_ENV, SCHLUESSEL)
    return d


def test_auswerten_flatfile_und_tabelle():
    for text in (FFCSV, DATENCSV):
        a = g.auswerten(text)
        assert a.basisjahr == 2020 and a.werte == {date(2025, 1, 1): Decimal("120.3"), date(2025, 2, 1): Decimal("120.8")}
    with pytest.raises(g.GenesisFehler, match="Basisjahr"):
        g.auswerten(FFCSV.replace("2020=100", "Punkte"))
    with pytest.raises(g.GenesisFehler, match="nicht erkannt"):
        g.auswerten("a;b;c\n1;2;3\n(2020=100)")
    with pytest.raises(g.GenesisFehler, match="meldet"):
        g.entpacken(b'{"Status": {"Code": 15, "Content": "Benutzername oder Passwort falsch"}}')


def test_api_token_vorschau_uebernehmen(client, db_session, daten, monkeypatch):
    assert client.post("/index/genesis/vorschau").status_code == 409
    assert client.put("/index/genesis/token", json={"token": "mit leerzeichen 123"}).status_code == 422
    r = client.put("/index/genesis/token", json={"token": TOKEN})
    assert r.status_code == 200 and r.json()["token_hinterlegt"] is True and TOKEN not in r.text
    gesehen = {}

    def falsch_laden(tok, startjahr, zeitlimit=90, **kw):
        gesehen["tok"] = tok
        return FFCSV.encode("utf-8")
    monkeypatch.setattr(g, "herunterladen", falsch_laden)
    client.put("/index/vpi/2025-02-01", json={"wert": 120.7})  # abweichender Handwert
    v = client.post("/index/genesis/vorschau").json()
    assert gesehen["tok"] == TOKEN
    assert [x["monat"] for x in v["neu"]] == ["2025-01-01"] and v["abweichend"][0]["vorhanden"] == 120.7
    assert db_session.query(Verbraucherpreisindex).count() == 1  # Vorschau speichert nichts
    v = client.post("/index/genesis/uebernehmen").json()
    werte = {x["monat"]: (x["wert"], x["quelle"]) for x in client.get("/index/vpi").json()}
    assert werte == {"2025-01-01": (120.3, "genesis"), "2025-02-01": (120.7, "manuell")}  # nie überschrieben
    st = client.get("/index/genesis").json()
    assert st["abrufe"][0]["neue"] == 1 and st["abrufe"][0]["abweichungen"] == 1 and "Destatis" in st["quelle"]

    def kaputt(tok, startjahr, zeitlimit=90, **kw):
        raise g.GenesisFehler(f"GENESIS antwortet mit HTTP 401: Token {tok} ungültig")
    monkeypatch.setattr(g, "herunterladen", kaputt)
    r = client.post("/index/genesis/vorschau")
    assert r.status_code == 502 and TOKEN not in r.text
    assert TOKEN not in client.get("/index/genesis").text
    assert client.delete("/index/genesis/token").json()["token_hinterlegt"] is False


def test_token_nur_fuer_diesen_abruf(client, db_session, monkeypatch):
    """Ohne Geheimnisablage (z. B. lokal ohne Schlüssel): Token für einen Abruf nutzen, nichts speichern."""
    monkeypatch.delenv(geheim.SCHLUESSEL_ENV, raising=False)
    gesehen = []
    jahre = []
    monkeypatch.setattr(g, "herunterladen", lambda tok, startjahr, zeitlimit=90, **kw: jahre.append(startjahr) or gesehen.append(tok) or FFCSV.encode("utf-8"))
    assert client.post("/index/genesis/vorschau").status_code == 409
    assert client.put("/index/genesis/token", json={"token": TOKEN}).status_code == 409  # speichern geht nicht
    assert client.post("/index/genesis/vorschau", json={"token": "kein gültiger token!"}).status_code == 422
    v = client.post("/index/genesis/vorschau", json={"token": TOKEN})
    assert v.status_code == 200 and len(v.json()["neu"]) == 2 and TOKEN not in v.text
    r = client.post("/index/genesis/uebernehmen", json={"token": TOKEN, "startjahr": 1995})
    assert r.status_code == 200 and gesehen == [TOKEN, TOKEN] and jahre == [2010, 1995]  # Standard ab 2010
    assert client.post("/index/genesis/vorschau", json={"token": TOKEN, "startjahr": 1980}).status_code == 422
    assert db_session.query(Verbraucherpreisindex).count() == 2
    st = client.get("/index/genesis").json()
    assert st["token_hinterlegt"] is False and TOKEN not in str(st)

    def kaputt(tok, startjahr, zeitlimit=90, **kw):
        raise g.GenesisFehler(f"HTTP 401 für {tok}")
    monkeypatch.setattr(g, "herunterladen", kaputt)
    r = client.post("/index/genesis/vorschau", json={"token": TOKEN})
    assert r.status_code == 502 and TOKEN not in r.text
    assert all(TOKEN not in (a.meldung or "") for a in db_session.query(VpiAbruf).all())


def test_zeitraum_jahresweise_wenn_kein_datenquader(monkeypatch):
    """GENESIS Code 7000 für den Gesamtzeitraum: Jahr für Jahr abrufen und zusammensetzen."""
    monkeypatch.setattr(g.zeitbasis, "heute", lambda: date(2026, 12, 21))
    aufrufe = []

    def laden(tok, startjahr, zeitlimit=90, endjahr=None, zeitscheiben=None, **kw):
        aufrufe.append((startjahr, endjahr))
        if endjahr is None or startjahr == 2011:
            return b'{"Status": {"Code": 7000, "Content": "Es wurde kein Datenquader gefunden!"}}'
        return FFCSV.replace("2025;MONAT", f"{startjahr};MONAT").encode("utf-8")
    monkeypatch.setattr(g, "herunterladen", laden)
    a, fehlend = g.laden(TOKEN, 2010)
    jahre = sorted({m.year for m in a.werte})
    assert aufrufe[0] == (2010, None) and (2012, 2012) in aufrufe and fehlend[0] == 2011
    assert 2010 in jahre and 2012 in jahre and 2011 not in jahre and a.basisjahr == 2020
    monkeypatch.setattr(g, "herunterladen", lambda tok, startjahr, zeitlimit=90, endjahr=None, zeitscheiben=None, **kw:
                        b'{"Status": {"Code": 7000, "Content": "kein Datenquader"}}')
    with pytest.raises(g.GenesisFehler, match="Alle Abrufvarianten"):
        g.laden(TOKEN, 2024)

    # timeslices hilft: kein Jahresabruf nötig, Werte vor dem Startjahr werden verworfen
    varianten = []

    def nur_timeslices(tok, startjahr, zeitlimit=90, endjahr=None, zeitscheiben=None, **kw):
        varianten.append((startjahr, endjahr, zeitscheiben))
        if zeitscheiben is None:
            return b'{"Status": {"Code": 7000, "Content": "kein Datenquader"}}'
        return (FFCSV + FFCSV.splitlines()[1].replace("2025;MONAT", "2019;MONAT") + "\n").encode("utf-8")
    monkeypatch.setattr(g, "herunterladen", nur_timeslices)
    a, fehlend = g.laden(TOKEN, 2024)
    assert varianten == [(2024, None, None), (2024, None, None), (None, None, 3)] and fehlend == []
    assert sorted({m.year for m in a.werte}) == [2025]


def test_neues_basisjahr_wird_gemeldet(db_session, daten):
    db_session.add(Verbraucherpreisindex(monat=date(2022, 12, 1), basisjahr=2015, wert=Decimal("130.0"), quelle="manuell", erfasst_am=datetime.now()))
    db_session.commit()
    v = g.vergleichen(db_session, g.Auswertung(basisjahr=2020, werte={date(2025, 1, 1): Decimal("120.3")}))
    assert any("Neues Basisjahr 2020" in h for h in v["hinweise"])


def test_abruf_faellig(db_session, daten):
    assert g.abruf_faellig(db_session, datetime(2026, 11, 20, 8, 0)) is False  # ohne Token
    geheim.setzen(TOKEN, "genesis", "token")
    assert g.abruf_faellig(db_session, datetime(2026, 11, 15, 8, 0)) is False  # vor dem 16.
    assert g.abruf_faellig(db_session, datetime(2026, 11, 16, 8, 0)) is True
    db_session.add(VpiAbruf(zeitpunkt=datetime(2026, 11, 16, 8, 0), ausloeser="plan", status="fehler", meldung="x"))
    db_session.commit()
    assert g.abruf_faellig(db_session, datetime(2026, 11, 16, 20, 0)) is False  # heute schon versucht
    assert g.abruf_faellig(db_session, datetime(2026, 11, 17, 8, 0)) is True
    db_session.add(Verbraucherpreisindex(monat=date(2026, 10, 1), basisjahr=2020, wert=Decimal("125.0"), quelle="genesis", erfasst_am=datetime.now()))
    db_session.commit()
    assert g.abruf_faellig(db_session, datetime(2026, 11, 18, 8, 0)) is False  # Vormonat liegt vor


def test_veroeffentlichung_faustregel():
    assert im.veroeffentlicht(date(2025, 10, 25)) == (date(2025, 9, 1), date(2025, 9, 1))
    assert im.veroeffentlicht(date(2025, 10, 5)) == (date(2025, 8, 1), date(2025, 8, 1))
    assert im.veroeffentlicht(date(2025, 10, 15)) == (date(2025, 8, 1), date(2025, 9, 1))
    assert im.veroeffentlicht(date(2026, 1, 3)) == (date(2025, 11, 1), date(2025, 11, 1))


@pytest.fixture()
def wohnung(db_session):
    immo = Immobilie(name="Basishaus", adresse="Weg 9")
    db_session.add(immo)
    db_session.commit()
    e = Einheit(immobilie_id=immo.id, typ="Wohnung", bezeichnung="WE B")
    m = Mieter(vorname="Bea", nachname="Basis")
    db_session.add_all([e, m])
    db_session.commit()
    return e.id, m.id


def test_umstellung_basisjahr(client, wohnung):
    e, m = wohnung
    v = client.post("/miete/vertraege", json={"einheit_id": e, "mieter_id": m, "startdatum": "2021-01-01", "erste_kondition": {"kaltmiete": 1000},
                                             "mietart": "index", "index_basis_monat": "2020-10-01", "index_basis_wert": 105.9,
                                             "index_basisjahr": 2015, "abschluss_am": "2020-12-01"}).json()
    client.put("/index/vpi/2025-09-01", json={"wert": 122.6, "basisjahr": 2020})
    vs = client.get(f"/miete/vertraege/{v['id']}/indexanpassung/vorschlag", params={"zugang": "2025-10-25"}).json()
    assert vs["moeglich"] is False and any("fehlt der Wert für 10/2020 auf Basis 2020" in h for h in vs["hinweise"])
    client.put("/index/vpi/2020-10-01", json={"wert": 99.5, "basisjahr": 2020})
    vs = client.get(f"/miete/vertraege/{v['id']}/indexanpassung/vorschlag", params={"zugang": "2025-10-25"}).json()
    assert vs["moeglich"] is True and vs["basisjahr"] == 2020 and vs["index_alt_wert"] == 99.5 and vs["vertrag_basisjahr"] == 2015
    assert vs["miete_neu"] == 1232.16  # 1000 × 122,6 / 99,5
    assert any("Basisjahr umgestellt" in h for h in vs["hinweise"])
    assert "frühere Basis 2015 = 100" in vs["erklaerung_text"] and "Basis 2020 = 100" in vs["erklaerung_text"]


def test_wert_beim_vertragsschluss_noch_nicht_veroeffentlicht(client, wohnung):
    e, m = wohnung
    v = client.post("/miete/vertraege", json={"einheit_id": e, "mieter_id": m, "startdatum": "2025-12-01", "erste_kondition": {"kaltmiete": 800},
                                             "mietart": "index", "index_basis_monat": "2025-10-01", "index_basis_wert": 123.0,
                                             "index_basisjahr": 2020, "abschluss_am": "2025-11-05"}).json()
    h = client.get(f"/miete/vertraege/{v['id']}/mietart").json()["hinweise"]
    assert any("voraussichtlich noch nicht veröffentlicht" in x and "09/2025" in x for x in h)
    client.patch(f"/miete/vertraege/{v['id']}", json={"index_basis_monat": "2025-09-01"})
    h = client.get(f"/miete/vertraege/{v['id']}/mietart").json()["hinweise"]
    assert not any("noch nicht veröffentlicht" in x for x in h)
    # Für eine Erklärung zählt nur, was zum Zugang veröffentlicht war
    client.put("/index/vpi/2026-10-01", json={"wert": 126.0})
    client.put("/index/vpi/2026-08-01", json={"wert": 125.0})
    vs = client.get(f"/miete/vertraege/{v['id']}/indexanpassung/vorschlag", params={"zugang": "2026-10-05"}).json()
    assert vs["index_neu_monat"] == "2026-08-01"
    vs = client.get(f"/miete/vertraege/{v['id']}/indexanpassung/vorschlag", params={"zugang": "2026-10-05", "index_monat": "2026-10-01"}).json()
    assert vs["moeglich"] is False and any("noch nicht veröffentlicht" in x for x in vs["hinweise"])


def test_anfrage_ohne_compress_und_transpose(monkeypatch):
    """Mit compress/transpose meldete GENESIS Code 7000; die Anfrage enthält beide Felder nicht mehr."""
    import urllib.parse
    gesendet = {}

    class Antwort:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n=-1):
            return FFCSV.encode("utf-8")

    def urlopen(anfrage, timeout=None):
        gesendet.update(urllib.parse.parse_qs(anfrage.data.decode()))
        gesendet["kopf_token"] = anfrage.get_header("Username")
        return Antwort()

    monkeypatch.setattr(g.urllib.request, "urlopen", urlopen)
    assert g.herunterladen(TOKEN, 2010) == FFCSV.encode("utf-8")
    assert "compress" not in gesendet and "transpose" not in gesendet
    assert gesendet["startyear"] == ["2010"] and gesendet["format"] == ["ffcsv"] and gesendet["name"] == [g.TABELLE]
    assert gesendet["kopf_token"] == TOKEN


class _Uhr:
    """Künstliche Uhr: jede Anfrage „kostet“ `schritt` Sekunden."""

    def __init__(self, schritt):
        self.jetzt, self.schritt = 0.0, schritt

    def __call__(self):
        return self.jetzt


def test_zeitrahmen_bricht_ausweichversuche_mit_klarer_meldung_ab(monkeypatch):
    uhr = _Uhr(30)
    zeitlimits = []

    def immer_7000(tok, startjahr, zeitlimit=90, **kw):
        zeitlimits.append(zeitlimit)
        uhr.jetzt += uhr.schritt
        raise g.GenesisFehler("GENESIS meldet: kein Datenquader gefunden! (Code 7000)")

    monkeypatch.setattr(g, "_uhr", uhr)
    monkeypatch.setattr(g, "herunterladen", immer_7000)
    with pytest.raises(g.GenesisFehler, match="abgebrochen"):
        g.laden(TOKEN, 2010)
    # 100 s Rahmen: Versuche bei 0, 30, 60 s, danach (Rest 10 s) noch einer, dann Schluss – nicht 17 Jahre einzeln.
    assert len(zeitlimits) <= 4 and all(z <= g.EINZELZEIT for z in zeitlimits)
    assert uhr.jetzt <= g.GESAMTZEIT + uhr.schritt


def test_zeitrahmen_liefert_teilergebnis_mit_hinweis(monkeypatch):
    uhr = _Uhr(15)
    heute = date.today().year

    def nur_jahresweise(tok, startjahr, zeitlimit=90, endjahr=None, **kw):
        uhr.jetzt += uhr.schritt
        if endjahr is None:
            raise g.GenesisFehler("GENESIS meldet: kein Datenquader gefunden! (Code 7000)")
        return FFCSV.replace("2025", str(startjahr)).encode("utf-8")

    monkeypatch.setattr(g, "_uhr", uhr)
    monkeypatch.setattr(g, "herunterladen", nur_jahresweise)
    a, fehlend = g.laden(TOKEN, 2010)
    assert fehlend == [] and a.werte
    assert a.nicht_abgerufen and a.nicht_abgerufen[-1] == heute
    assert min(m.year for m in a.werte) == 2010 and max(m.year for m in a.werte) < a.nicht_abgerufen[0]
