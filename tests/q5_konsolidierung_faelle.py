"""Synthetische, jahresübergreifende Szenarien der steuerlichen Zuordnung für Golden- und Integrationstests."""
from datetime import date
from decimal import Decimal

from test_q5_stufe_2a import _ausgabe, _kreis, _stamm, P
from test_q5_stufe_2b import _beleg, _bestaetigen_jahr, _jahresregeln, _mehrjahreskreis, _post, _verteilung


def erbfall(client, db, wahl):
    """10.000 EUR in fünf Jahren; vollständige Rechtsnachfolge am 01.07.2027.

    BFH: 2.000 + 2.000 + 6.000 beim Vorgänger, danach nichts.
    Historische Auffassung: 181/365 des dritten Jahresanteils beim Vorgänger
    (991,78), 184/365 beim Nachfolger (1.008,22), danach je 2.000.
    """
    o, es, ps = _stamm(db)
    aus = _ausgabe(db, o, es[0], [("instandhaltung", 10000)])
    d = _beleg(db, o)
    alt = _mehrjahreskreis(es, ps[:1], form="alleineigentum")
    for z in [alt, *alt["einheiten"], *alt["beteiligte"]]:
        z["gueltig_bis"] = "2027-06-30"
    neu = _mehrjahreskreis(es, ps[1:], form="alleineigentum")
    for z in [neu, *neu["einheiten"], *neu["beteiligte"]]:
        z["gueltig_ab"] = "2027-07-01"
    k1 = _kreis(client, alt)
    k2 = _kreis(client, neu)
    for k, jahre in ((k1, range(2025, 2028)), (k2, range(2027, 2030))):
        for j in jahre:
            _jahresregeln(client, k, j)
    v = _post(client, "/erhaltungsverteilungen", _verteilung(aus.positionen[0].id))
    payload = {"verteilung_id": v["id"], "datum": str(date(2027, 7, 1)), "art": "erbfall",
               "erbfall_wahl": wahl, "begruendung": "TEST-vollständige Rechtsnachfolge",
               "dokument_id": d, "bestaetigt": True}
    if wahl == "fortfuehrung":
        payload["nachfolger_kreis_id"] = k2
    _post(client, "/erhaltungsereignisse", payload)
    # Nur aktive Kreisjahre bestätigen. Inaktive Kreisjahre werden zusätzlich
    # darauf geprüft, dass kein fertiger Restabzug und kein §82b-Posten auftaucht.
    werte = {}
    for k, jahre in ((k1, range(2025, 2028)), (k2, range(2027, 2030))):
        for j in jahre:
            a = _bestaetigen_jahr(client, k, j)
            werte[k, j] = Decimal(a["gemeinsam"]["werbungskosten"])
            assert Decimal(a["ergebnis"]) == -werte[k, j]
    for k, jahre in ((k1, (2028, 2029)), (k2, (2025, 2026))):
        for j in jahre:
            r = client.get(P + "/aufstellung", params={"kreis_id": k, "jahr": j})
            assert r.status_code == 200, r.text
            a = r.json()
            assert a["ergebnis"] is None
            assert not any(p["quelle"] == "verteilung_82b" for p in a["pruefliste"])
    soll_alt, soll_neu = (["2000", "2000", "6000"], ["0", "0", "0"]) if wahl == "bfh" else (
        ["2000", "2000", "991.78"], ["1008.22", "2000", "2000"])
    assert [werte[k1, j] for j in range(2025, 2028)] == list(map(Decimal, soll_alt))
    assert [werte[k2, j] for j in range(2027, 2030)] == list(map(Decimal, soll_neu))
    assert sum(werte.values()) == Decimal("10000.00")
