"""Kündigungsschwelle und Verzugszinsen im Mietkonto, mit erfundenen Werten."""
from datetime import date
from decimal import Decimal

import pytest

from app.geld import auf_cent
from app.services import basiszins
from test_betriebskosten import _daten

MONATE = ("2026-01-01", "2026-02-01", "2026-03-01", "2026-04-01", "2026-05-01")


@pytest.fixture
def vertrag(client):
    immo = _daten(client.post("/immobilien/", json={"name": "TEST Verzug", "adresse": "Testweg 1", "bundesland": "NW"}), 201)
    einheit = _daten(client.post("/einheiten/", json={
        "immobilie_id": immo["id"], "typ": "Wohnung", "bezeichnung": "TEST WE 1", "flaeche": 50,
    }), 201)
    mieter = _daten(client.post("/miete/mieter", json={"vorname": "T.", "nachname": "Testmieter"}), 201)
    v = _daten(client.post("/miete/vertraege", json={
        "einheit_id": einheit["id"], "mieter_id": mieter["id"], "startdatum": "2026-01-01",
        "nebenkosten_art": "vorauszahlung", "erste_kondition": {"kaltmiete": 500, "nk_vorauszahlung": 100},
    }), 201)
    return v["id"]


def _forderungen(client, vid):
    konto = _daten(client.get(f"/miete/vertraege/{vid}/mietkonto"))
    je_monat = {}
    for f in konto["forderungen"]:
        je_monat.setdefault(f["monat"], []).append(f)
    return je_monat


def _zahlen(client, vid, tag, monat, betrag, je_monat):
    """Zahlung, die den Monat bis zum Betrag tilgt (Kaltmiete zuerst)."""
    zuordnungen = []
    rest = Decimal(betrag)
    for f in sorted(je_monat[monat], key=lambda f: f["typ"] != "kaltmiete"):
        teil = min(rest, Decimal(str(f["offen"])))
        if teil > 0:
            zuordnungen.append({"forderung_id": f["id"], "betrag": str(teil)})
            rest -= teil
    _daten(client.post("/miete/zahlungen", json={
        "mietvertrag_id": vid, "datum": tag, "betrag": str(betrag), "status": "bezahlt", "zuordnungen": zuordnungen,
    }), 201)


def _termin(je_monat, monat):
    return je_monat[monat][0]["faellig_am"]


def _verzug(client, vid, stichtag, **parameter):
    return _daten(client.get(f"/miete/vertraege/{vid}/zahlungsverzug", params={"stichtag": stichtag, **parameter}))


def test_zwei_termine_vorwarnung_erreicht_und_ausgleich(client, vertrag):
    je_monat = _forderungen(client, vertrag)
    _zahlen(client, vertrag, _termin(je_monat, MONATE[0]), MONATE[0], 600, je_monat)

    vorwarnung = _verzug(client, vertrag, "2026-02-20")["kuendigungsschwelle"]
    assert vorwarnung["stand"] == "vorwarnung" and Decimal(vorwarnung["rueckstand"]) == 600

    s = _verzug(client, vertrag, "2026-03-20")["kuendigungsschwelle"]
    assert s["stand"] == "erreicht" and s["tatbestand"] == "zwei_termine"
    assert s["erreicht_am"] == _termin(je_monat, MONATE[2])
    assert Decimal(s["rueckstand"]) == 1200 and Decimal(s["monatsmiete"]) == 600
    assert "§ 543 Abs. 2 Satz 2 BGB" in s["hinweise"][0]

    _zahlen(client, vertrag, "2026-03-25", MONATE[1], 600, je_monat)
    # Eine Monatsmiete Rückstand: Die Schwelle ist nicht mehr erreicht, es bleibt die Vorwarnung.
    teilweise = _verzug(client, vertrag, "2026-03-26")["kuendigungsschwelle"]
    assert teilweise["stand"] == "vorwarnung" and Decimal(teilweise["rueckstand"]) == 600

    _zahlen(client, vertrag, "2026-04-01", MONATE[2], 600, je_monat)
    s = _verzug(client, vertrag, "2026-04-02")["kuendigungsschwelle"]
    assert s["stand"] == "ausgeglichen" and s["ausgeglichen_am"] == "2026-04-01"
    assert Decimal(s["rueckstand"]) == 0

    # Lange nach dem Ausgleich erscheint die alte Überschreitung nicht mehr.
    _zahlen(client, vertrag, _termin(je_monat, MONATE[3]), MONATE[3], 600, je_monat)
    _zahlen(client, vertrag, _termin(je_monat, MONATE[4]), MONATE[4], 600, je_monat)
    _zahlen(client, vertrag, _termin(je_monat, "2026-06-01"), "2026-06-01", 600, je_monat)
    spaeter = _verzug(client, vertrag, "2026-07-01")["kuendigungsschwelle"]
    assert spaeter["stand"] == "keiner" and not spaeter["hinweise"]


def test_alte_ueberschreitung_mit_kleinem_rest_warnt_nicht(client, vertrag):
    je_monat = _forderungen(client, vertrag)
    _zahlen(client, vertrag, _termin(je_monat, MONATE[0]), MONATE[0], 600, je_monat)
    s = _verzug(client, vertrag, "2026-03-20")["kuendigungsschwelle"]
    assert s["stand"] == "erreicht"
    # Februar ganz, März bis auf 50 € bezahlt, danach pünktlich: Rest 50 € bleibt offen.
    _zahlen(client, vertrag, "2026-03-25", MONATE[1], 600, je_monat)
    _zahlen(client, vertrag, "2026-03-25", MONATE[2], 550, je_monat)
    for monat in MONATE[3:]:
        _zahlen(client, vertrag, _termin(je_monat, monat), monat, 600, je_monat)
    s = _verzug(client, vertrag, "2026-05-20")["kuendigungsschwelle"]
    assert s["stand"] == "unterschritten" and Decimal(s["rueckstand"]) == 50
    assert "nicht mehr" in s["hinweise"][0]


def test_rueckstand_ueber_mehr_als_zwei_termine(client, vertrag):
    je_monat = _forderungen(client, vertrag)
    _zahlen(client, vertrag, _termin(je_monat, MONATE[0]), MONATE[0], 600, je_monat)
    for monat, betrag in zip(MONATE[1:], (50, 550, 50, 550)):
        _zahlen(client, vertrag, _termin(je_monat, monat), monat, betrag, je_monat)
    vor = _verzug(client, vertrag, _termin(je_monat, MONATE[3]))["kuendigungsschwelle"]
    assert vor["stand"] == "vorwarnung" and Decimal(vor["rueckstand"]) == 1150
    s = _verzug(client, vertrag, _termin(je_monat, MONATE[4]))["kuendigungsschwelle"]
    assert s["stand"] == "erreicht" and s["tatbestand"] == "mehrere_termine"
    assert Decimal(s["rueckstand"]) == 1200


def test_verzugszinsen_ab_dem_tag_nach_faelligkeit(client, vertrag, db_session):
    assert "Basiszinssatz" in _verzug(client, vertrag, "2026-04-01")["verzugszinsen"]["fehler"]
    basiszins.ergaenzen(db_session)
    je_monat = _forderungen(client, vertrag)
    _zahlen(client, vertrag, _termin(je_monat, MONATE[0]), MONATE[0], 600, je_monat)
    _zahlen(client, vertrag, "2026-04-01", MONATE[1], 600, je_monat)
    ergebnis = _verzug(client, vertrag, "2026-04-01")
    z = ergebnis["verzugszinsen"]
    assert Decimal(ergebnis["standard_aufschlag"]) == 5 and Decimal(z["aufschlag"]) == 5
    termin = date.fromisoformat(_termin(je_monat, MONATE[1]))
    tage = (date(2026, 4, 1) - termin).days - 1
    satz = next(e.satz for e in basiszins.liste(db_session) if e.gueltig_ab == date(2026, 1, 1)) + 5
    # Der Februar ist bezahlt und steht getrennt; die Summe enthält nur offene Forderungen.
    assert not any(zeile["faellig_am"] == termin.isoformat() for zeile in z["zeilen"])
    februar = [zeile for zeile in z["frueher"] if zeile["faellig_am"] == termin.isoformat()]
    assert {zeile["zinstage"] for zeile in februar} == {tage}
    erwartet = auf_cent(Decimal(500) * satz * tage / 36500) + auf_cent(Decimal(100) * satz * tage / 36500)
    assert sum(Decimal(zeile["zinsen"]) for zeile in februar) == erwartet
    assert all(Decimal(zeile["offen"]) == 0 for zeile in februar)
    # Der März ist am Stichtag noch offen und verzinst sich bis einschließlich Stichtag.
    maerz = [zeile for zeile in z["zeilen"] if zeile["faellig_am"] == _termin(je_monat, MONATE[2])]
    assert maerz and all(Decimal(zeile["offen"]) > 0 for zeile in maerz)
    assert Decimal(z["summe"]) == sum(Decimal(zeile["zinsen"]) for zeile in z["zeilen"])

    gewerbe = _verzug(client, vertrag, "2026-04-01", aufschlag=9)["verzugszinsen"]
    assert Decimal(gewerbe["summe"]) > Decimal(z["summe"])


def test_forderungen_im_mahnvorgang_ohne_verzugszinsen(client, vertrag, db_session):
    basiszins.ergaenzen(db_session)
    je_monat = _forderungen(client, vertrag)
    februar = [f["id"] for f in je_monat[MONATE[1]]]
    vorgang = _daten(client.post(f"/miete/vertraege/{vertrag}/mahnvorgaenge", json={"bezeichnung": "TEST Akte"}), 201)
    stufe = _daten(client.post(f"/mahnwesen/vorgaenge/{vorgang['id']}/stufen",
                               json={"art": "mahnung", "datum": "2026-03-01"}), 201)
    _daten(client.post(f"/mahnwesen/stufen/{stufe['id']}/posten", json={
        "art": "hauptforderung", "bezeichnung": "TEST Februar", "betrag": 600, "forderung_ids": februar}), 201)
    z = _verzug(client, vertrag, "2026-03-31")["verzugszinsen"]
    assert not any(zeile["forderung_id"] in februar for zeile in z["zeilen"])
    assert any("Mahnvorgang" in h for h in z["hinweise"])


def _alles_puenktlich_ausser(client, vid, je_monat, ausgenommen=()):
    for monat in je_monat:
        if monat not in ausgenommen:
            _zahlen(client, vid, _termin(je_monat, monat), monat, 600, je_monat)


def test_ohne_offene_forderung_keine_summe(client, vertrag, db_session):
    basiszins.ergaenzen(db_session)
    je_monat = _forderungen(client, vertrag)
    _alles_puenktlich_ausser(client, vertrag, je_monat, [MONATE[1]])
    _zahlen(client, vertrag, "2026-03-20", MONATE[1], 600, je_monat)
    z = _verzug(client, vertrag, "2026-04-30")["verzugszinsen"]
    assert z["zeilen"] == [] and Decimal(z["summe"]) == 0 and z["fehler"] is None
    assert {zeile["faellig_am"] for zeile in z["frueher"]} == {_termin(je_monat, MONATE[1])}
    assert all(Decimal(zeile["offen"]) == 0 and Decimal(zeile["zinsen"]) > 0 for zeile in z["frueher"])


def _ohne_zuordnung_zahlen(client, vid, tag, betrag):
    _daten(client.post("/miete/zahlungen", json={
        "mietvertrag_id": vid, "datum": tag, "betrag": str(betrag), "status": "bezahlt", "zuordnungen": [],
    }), 201)


def test_nicht_zugeordnete_zahlung_loest_keine_zinsen_aus(client, vertrag, db_session):
    basiszins.ergaenzen(db_session)
    je_monat = _forderungen(client, vertrag)
    _alles_puenktlich_ausser(client, vertrag, je_monat, [MONATE[1]])
    _ohne_zuordnung_zahlen(client, vertrag, _termin(je_monat, MONATE[1]), 600)
    z = _verzug(client, vertrag, "2026-04-30")["verzugszinsen"]
    assert z["zeilen"] == [] and z["frueher"] == [] and Decimal(z["guthaben_angerechnet"]) == 600
    # Vor dem Zahlungstag zählt die Zahlung nicht.
    assert Decimal(_verzug(client, vertrag, "2026-02-01")["verzugszinsen"]["guthaben_angerechnet"]) == 0


def test_nicht_zugeordnete_zahlungen_zaehlen_fuer_die_kuendigungsschwelle(client, vertrag):
    je_monat = _forderungen(client, vertrag)
    _zahlen(client, vertrag, _termin(je_monat, MONATE[0]), MONATE[0], 600, je_monat)
    assert _verzug(client, vertrag, "2026-03-20")["kuendigungsschwelle"]["stand"] == "erreicht"
    # Pünktlich gezahlt, aber nicht zugeordnet: kein Rückstand, auch nicht rückblickend.
    _ohne_zuordnung_zahlen(client, vertrag, _termin(je_monat, MONATE[1]), 600)
    _ohne_zuordnung_zahlen(client, vertrag, _termin(je_monat, MONATE[2]), 600)
    s = _verzug(client, vertrag, "2026-03-20")["kuendigungsschwelle"]
    assert s["stand"] == "keiner" and Decimal(s["rueckstand"]) == 0 and Decimal(s["guthaben_angerechnet"]) == 1200


def test_nicht_zugeordnete_teilzahlung_laesst_echten_rueckstand_stehen(client, vertrag):
    je_monat = _forderungen(client, vertrag)
    _zahlen(client, vertrag, _termin(je_monat, MONATE[0]), MONATE[0], 600, je_monat)
    _ohne_zuordnung_zahlen(client, vertrag, "2026-03-10", 500)
    s = _verzug(client, vertrag, "2026-03-20")["kuendigungsschwelle"]
    assert s["stand"] == "erreicht" and Decimal(s["rueckstand"]) == 700
    _ohne_zuordnung_zahlen(client, vertrag, "2026-03-15", 200)
    s = _verzug(client, vertrag, "2026-03-20")["kuendigungsschwelle"]
    assert s["stand"] == "unterschritten" and Decimal(s["rueckstand"]) == 500


def test_nicht_zugeordnete_teilzahlung_mindert_ab_dem_zahlungstag(client, vertrag, db_session):
    basiszins.ergaenzen(db_session)
    je_monat = _forderungen(client, vertrag)
    _alles_puenktlich_ausser(client, vertrag, je_monat, [MONATE[1]])
    ohne = _verzug(client, vertrag, "2026-04-30")["verzugszinsen"]
    _ohne_zuordnung_zahlen(client, vertrag, "2026-03-20", 200)
    z = _verzug(client, vertrag, "2026-04-30")["verzugszinsen"]
    assert sum(Decimal(zeile["offen"]) for zeile in z["zeilen"] + z["frueher"]) == 400
    assert Decimal(z["guthaben_angerechnet"]) == 200
    assert 0 < Decimal(z["summe"]) < Decimal(ohne["summe"])


def test_faelligkeit_am_wochenende_verschiebt_den_zinsbeginn(client, vertrag, db_session):
    basiszins.ergaenzen(db_session)
    _daten(client.patch(f"/miete/vertraege/{vertrag}", json={"faelligkeitstag": 1}))
    je_monat = _forderungen(client, vertrag)
    # Der 1. August 2026 ist ein Samstag, nächster Werktag ist Montag, der 3. August.
    august = "2026-08-01"
    assert _termin(je_monat, august) == august
    _alles_puenktlich_ausser(client, vertrag, je_monat, [august])

    def tage(stichtag):
        return {zeile["zinstage"] for zeile in _verzug(client, vertrag, stichtag)["verzugszinsen"]["zeilen"]}

    assert tage("2026-08-03") == set()
    assert tage("2026-08-04") == {1}
    _zahlen(client, vertrag, "2026-08-05", august, 600, je_monat)
    frueher = _verzug(client, vertrag, "2026-08-31")["verzugszinsen"]["frueher"]
    assert {zeile["zinstage"] for zeile in frueher} == {1}


def test_fehlende_basiszinssaetze_nur_bei_offener_forderung(client, vertrag):
    je_monat = _forderungen(client, vertrag)
    _alles_puenktlich_ausser(client, vertrag, je_monat, [MONATE[1]])
    offen = _verzug(client, vertrag, "2026-04-30")["verzugszinsen"]
    assert "Basiszinssätze" in offen["fehler"] and offen["zeilen"] == []
    _zahlen(client, vertrag, "2026-03-20", MONATE[1], 600, je_monat)
    assert _verzug(client, vertrag, "2026-04-30")["verzugszinsen"]["fehler"] is None


def test_rueckstandswarnungen_fuer_die_startseite(client, vertrag):
    warnungen = _daten(client.get("/mahnwesen/rueckstandswarnungen"))
    eigene = [w for w in warnungen if w["mietvertrag_id"] == vertrag]
    # Ohne Zahlungen ist der Rückstand seit Jahresbeginn weit über zwei Monatsmieten.
    assert eigene and eigene[0]["stand"] == "erreicht"
    # Zahlungen in Höhe aller Mieten, keiner Forderung zugeordnet: Die Startseite warnt nicht mehr.
    je_monat = _forderungen(client, vertrag)
    _ohne_zuordnung_zahlen(client, vertrag, _termin(je_monat, MONATE[0]), 600 * len(je_monat))
    warnungen = _daten(client.get("/mahnwesen/rueckstandswarnungen"))
    assert not [w for w in warnungen if w["mietvertrag_id"] == vertrag]


def test_rueckstandswarnungen_laden_forderungen_gebuendelt(client, vertrag, db_session):
    """Die Startseite wartet auf diese Warnungen; früher fragte jede Forderung die Datenbank mehrfach."""
    from sqlalchemy import event

    _daten(client.post(f"/miete/vertraege/{vertrag}/sollstellung", params={"bis_monat": "2026-12-01"}))
    forderungen = sum(len(f) for f in _forderungen(client, vertrag).values())
    assert forderungen >= 24
    je_tabelle = {"zahlung_zuordnungen": 0, "betriebskosten_abloesungen": 0}

    def vor_cursor(_conn, _cursor, statement, *_args, **_kwargs):
        for tabelle in je_tabelle:
            je_tabelle[tabelle] += f"FROM {tabelle}" in statement

    bind = db_session.get_bind()
    db_session.expire_all()
    event.listen(bind, "before_cursor_execute", vor_cursor)
    try:
        assert _daten(client.get("/mahnwesen/rueckstandswarnungen"))
    finally:
        event.remove(bind, "before_cursor_execute", vor_cursor)
    assert je_tabelle == {"zahlung_zuordnungen": 1, "betriebskosten_abloesungen": 1}
