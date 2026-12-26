"""Zuständiger Vermieter der Betriebskostenabrechnung bei Eigentumswechsel und Miteigentum."""

import pytest

from test_betriebskosten import _beleg, _daten, _entwurf, _uebernahme
from test_betriebskosten_berechnung import _eingabe, _erstellen, _quittieren, _vertrag

VON, BIS = "2023-01-01", "2023-12-31"


@pytest.fixture()
def wohnung(client):
    """Mietvertrag seit 2022 (Zeitraum 2023) und eine Funktion zum Erfassen der Eigentumsanteile."""
    immo = _daten(client.post("/immobilien/", json={"name": "TEST-Haus", "adresse": "TEST-Weg 1", "bundesland": "NW"}), 201)
    einheit = _daten(client.post("/einheiten/", json={
        "immobilie_id": immo["id"], "typ": "Wohnung", "bezeichnung": "TEST-WE 1", "flaeche": 60}), 201)["id"]
    mieter = _daten(client.post("/miete/mieter", json={"vorname": "TEST", "nachname": "Mieter"}), 201)["id"]
    personen: dict[str, int] = {}

    def vertrag(start="2022-01-01", ende=None):
        return _daten(client.post("/miete/vertraege", json={
            "einheit_id": einheit, "mieter_id": mieter, "startdatum": start, "enddatum": ende,
            "konto_ab": "2023-08-01" if ende else "2023-12-01",
            "nebenkosten_art": "vorauszahlung", "erste_kondition": {"kaltmiete": 800, "nk_vorauszahlung": 100},
        }), 201)["id"]

    def eigentum(*anteile):
        for name, anteil, ab, bis in anteile:
            if name not in personen:
                personen[name] = _daten(client.post("/eigentum/eigentuemer", json={"name": name}))["id"]
            _daten(client.post("/eigentum/anteile", json={
                "eigentuemer_id": personen[name], "einheit_ids": [einheit], "anteil": anteil,
                "gueltig_ab": ab, "gueltig_bis": bis}), 201)
        return personen

    return vertrag, eigentum


@pytest.mark.parametrize("anteile,start,ende,vermieter", [
    # Kein Eigentum erfasst: nichts zu prüfen
    ([], "2022-01-01", None, []),
    # Erwerb im Zeitraum, der frühere Eigentümer ist erfasst oder nicht
    ([("TEST-A", "1", "2010-01-01", "2023-06-30"), ("TEST-B", "1", "2023-07-01", None)], "2022-01-01", None, ["TEST-B"]),
    ([("TEST-B", "1", "2023-07-01", None)], "2022-01-01", None, ["TEST-B"]),
    # Mietvertrag erst nach dem Erwerb geschlossen
    ([("TEST-B", "1", "2023-03-01", None)], "2023-05-01", None, ["TEST-B"]),
    # Miteigentum erworben; Eintritt eines Miteigentümers; nur die Brüche ändern sich
    ([("TEST-B", "1/2", "2023-07-01", None), ("TEST-C", "1/2", "2023-07-01", None)], "2022-01-01", None, ["TEST-B", "TEST-C"]),
    ([("TEST-B", "1", "2010-01-01", "2023-06-30"), ("TEST-B", "1/2", "2023-07-01", None),
      ("TEST-C", "1/2", "2023-07-01", None)], "2022-01-01", None, ["TEST-B", "TEST-C"]),
    ([("TEST-B", "1/2", "2010-01-01", "2024-01-31"), ("TEST-C", "1/2", "2010-01-01", "2024-01-31"),
      ("TEST-B", "1/4", "2024-02-01", None), ("TEST-C", "3/4", "2024-02-01", None)], "2022-01-01", None, ["TEST-B", "TEST-C"]),
    # Miteigentümer vor Vertragsbeginn ausgeschieden
    ([("TEST-B", "1/2", "2010-01-01", "2023-03-31"), ("TEST-C", "1/2", "2010-01-01", "2023-03-31"),
      ("TEST-B", "1", "2023-04-01", None)], "2023-05-01", None, ["TEST-B"]),
    # Nach dem Zeitraum tritt jemand hinzu, der Zuständige bleibt Eigentümer
    ([("TEST-B", "1", "2010-01-01", "2024-01-31"), ("TEST-B", "1/2", "2024-02-01", None),
      ("TEST-C", "1/2", "2024-02-01", None)], "2022-01-01", None, ["TEST-B"]),
    # Wechsel erst nach dem Zugang der Abrechnung
    ([("TEST-A", "1", "2010-01-01", "2024-11-30"), ("TEST-B", "1", "2024-12-01", None)], "2022-01-01", None, ["TEST-A"]),
])
def test_eindeutiger_vermieter_blockiert_nicht(client, wohnung, anteile, start, ende, vermieter):
    vertrag, eigentum = wohnung
    eigentum(*anteile)
    a = _entwurf(client, vertrag(start, ende), 200)
    assert a["zustaendigkeit"]["vermieter"] == vermieter
    assert a["zustaendigkeit"]["klaerung"] is None
    fertig = _daten(_uebernahme(client, a))
    assert fertig["wirksame_fassung_id"] and fertig["zustaendigkeit"] is None


@pytest.mark.parametrize("anteile,ende,text", [
    ([("TEST-A", "1", "2010-01-01", "2024-01-31"), ("TEST-B", "1", "2024-02-01", None)], None,
     "am 01.02.2024 gewechselt, nach dem Ende des Abrechnungszeitraums (31.12.2023). "
     "Die Abrechnung ist deshalb grundsätzlich noch Sache von TEST-A."),
    ([("TEST-A", "1", "2010-01-01", "2023-09-30"), ("TEST-B", "1", "2023-10-01", None)], "2023-08-31",
     "am 01.10.2023 gewechselt, nach dem Ende des Mietvertrags (31.08.2023)"),
    ([("TEST-B", "1", "2024-02-01", None)], None, "ist am 31.12.2023 kein Eigentümer erfasst"),
    ([("TEST-B", "1/2", "2010-01-01", "2023-06-30"), ("TEST-C", "1/2", "2010-01-01", "2023-06-30"),
      ("TEST-B", "1", "2023-07-01", None)], None, "am 01.07.2023 ein Miteigentümer ausgeschieden"),
])
def test_zweifelsfall_fragt_nach_und_nimmt_die_angabe_an(client, wohnung, anteile, ende, text):
    vertrag, eigentum = wohnung
    personen = eigentum(*anteile)
    a = _entwurf(client, vertrag(ende=ende), 200)
    meldung = a["zustaendigkeit"]["klaerung"]
    assert text in meldung
    assert "„Neue Fassung“ im Abschnitt „Prüfvermerke und Eigentumswechsel“" in meldung
    antwort = _uebernahme(client, a)
    assert (antwort.status_code, antwort.json()["detail"]) == (422, meldung)

    fassung = {"saldo": 200, "zugegangen_am": "2024-11-20", "fehlende_belege": "TEST-Belege fehlen.",
               "korrekturgrund": "TEST-Vermieter eingetragen", "vermieter_id": personen["TEST-B"]}
    ohne_grund = _daten(client.post(f"/betriebskosten/{a['id']}/fassungen", json=fassung), 201)
    assert "fehlt die Grundlage" in ohne_grund["zustaendigkeit"]["klaerung"]
    assert _uebernahme(client, ohne_grund).status_code == 422
    geklaert = _daten(client.post(f"/betriebskosten/{a['id']}/fassungen",
                                  json={**fassung, "pruefvermerk": "TEST laut Kaufvertrag"}), 201)
    assert geklaert["zustaendigkeit"] == {"vermieter": ["TEST-B"], "hinweis": None, "klaerung": None}
    _daten(_uebernahme(client, geklaert))


@pytest.mark.parametrize("uebergang,offen", [("2023-10-15", False), ("2024-02-15", True)])
def test_spaetere_umschreibung_im_grundbuch(client, wohnung, uebergang, offen):
    vertrag, eigentum = wohnung
    eigentum(("TEST-A", "1", "2010-01-01", "2023-09-30"), ("TEST-B", "1", "2023-10-01", None))
    a = _entwurf(client, vertrag(), 200, eigentumsuebergang=uebergang)
    assert "am 01.10.2023 gewechselt" in a["zustaendigkeit"]["hinweis"]
    assert bool(a["zustaendigkeit"]["klaerung"]) is offen
    assert _uebernahme(client, a).status_code == (422 if offen else 200)


def test_unvollstaendige_anteile_sind_nur_ein_hinweis(client, wohnung):
    vertrag, eigentum = wohnung
    eigentum(("TEST-B", "1/2", "2010-01-01", None))
    a = _entwurf(client, vertrag(), 200)
    assert "nicht vollständig erfasst" in a["zustaendigkeit"]["hinweis"]
    _daten(_uebernahme(client, a))


def test_erzeugte_abrechnung_behaelt_den_eingetragenen_vermieter(client, wohnung):
    vertrag, eigentum = wohnung
    personen = eigentum(("TEST-A", "1", "2010-01-01", "2024-01-31"), ("TEST-B", "1", "2024-02-01", None))
    vid = vertrag()
    daten = _eingabe(_vertrag(client, vid)["einheit_id"], _beleg(client, vid, "TEST-WEG"))
    a = _daten(_erstellen(client, vid, daten), 201)
    assert "„Versand und Zugang erfassen“" in a["zustaendigkeit"]["klaerung"]
    a = _daten(_quittieren(client, a, vermieter_id=personen["TEST-B"]), 201)
    a = _daten(_erstellen(client, vid, {**daten, "korrekturgrund": "TEST neu berechnet"}, a=a), 201)
    assert a["zustaendigkeit"]["vermieter"] == ["TEST-B"] and a["zustaendigkeit"]["klaerung"] is None
