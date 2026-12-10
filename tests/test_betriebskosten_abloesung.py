"""Wirksame Ablösung (06.12.2026): Zahlungszuordnung unabhängig von der Erfassungsreihenfolge.

Abgelöst wird nur, was bis zum Wirksamwerden der Abrechnung (Zugang) tatsächlich nicht
gezahlt war; eine Zahlung mit Datum ≤ wirksam_am ist eine echte Vorauszahlung, egal wann
sie erfasst wurde. „Saldo veraltet“-Hinweis bei nachträglich zugeordneten Vorauszahlungen.
"""
import pytest

from test_betriebskosten import _daten, _konto, _uebernahme

VON, BIS = "2023-01-01", "2023-12-31"
VON2, BIS2 = "2024-01-01", "2024-12-31"
ZUGANG = "2024-11-20"  # wirksam_am der Abrechnung 2023
ZUGANG2 = "2025-11-20"  # wirksam_am der Abrechnung 2024


@pytest.fixture()
def stamm(client):
    immo = _daten(client.post("/immobilien/", json={"name": "ABL", "adresse": "Weg 1", "bundesland": "NW"}), 201)
    einheit = _daten(client.post("/einheiten/", json={
        "immobilie_id": immo["id"], "typ": "Wohnung", "bezeichnung": "WE 1", "flaeche": 60,
    }), 201)
    mieter = _daten(client.post("/miete/mieter", json={"vorname": "A.", "nachname": "Test"}), 201)
    vertrag = _daten(client.post("/miete/vertraege", json={
        "einheit_id": einheit["id"], "mieter_id": mieter["id"], "startdatum": VON,
        "nebenkosten_art": "vorauszahlung", "erste_kondition": {"kaltmiete": 800, "nk_vorauszahlung": 100},
    }), 201)
    _daten(client.post(f"/miete/vertraege/{vertrag['id']}/sollstellung", params={"bis_monat": "2025-06-01"}))
    return immo["id"], vertrag["id"]


def _entwurf(client, vid, saldo, von=VON, bis=BIS, zugang=ZUGANG, **felder):
    inhalt = {"saldo": saldo, "zugegangen_am": zugang, "faellig_am": zugang,
              "fehlende_belege": "Historische PDF-Dateien fehlen.", **felder}
    return _daten(client.post(f"/betriebskosten/vertraege/{vid}", json={"von": von, "bis": bis, "fassung": inhalt}), 201)


def _abrechnung_uebernehmen(client, vid, saldo, von=VON, bis=BIS, zugang=ZUGANG):
    return _daten(_uebernahme(client, _entwurf(client, vid, saldo, von=von, bis=bis, zugang=zugang)))


def _zahlung(client, vid, datum, betrag, kommentar=None, vorschlag=False):
    return _daten(client.post("/miete/zahlungen", json={
        "mietvertrag_id": vid, "datum": datum, "betrag": betrag, "status": "bezahlt",
        "kommentar": kommentar, "nach_vorschlag_zuordnen": vorschlag,
    }), 201)


def _zuordnungen(client, vid, zahlung_id):
    z = next(z for z in _konto(client, vid)["zahlungen"] if z["id"] == zahlung_id)
    return {(x["monat"], x["typ"]): x["betrag"] for x in z["zuordnungen"]}, z["rest"]


def _neue_fassung_uebernehmen(client, a, saldo):
    letzte = a["fassungen"][-1]
    fassung = {k: v for k, v in letzte.items() if k not in {
        "id", "nummer", "erstellt_am", "uebernommen_am", "kondition_id", "abloesungen", "berechnung",
    }}
    fassung.update(saldo=saldo, korrekturgrund="Nachträglich zugeordnete Vorauszahlungen eingerechnet.")
    a = _daten(client.post(f"/betriebskosten/{a['id']}/fassungen", json=fassung), 201)
    return _daten(_uebernahme(client, a))


def _konto_feld(client, vid, monat, typ):
    return next(f for f in _konto(client, vid)["forderungen"] if f["monat"] == monat and f["typ"] == typ)


def _abrechnung(client, vid, index=0):
    liste = sorted(_daten(client.get(f"/betriebskosten/vertraege/{vid}")), key=lambda x: x["von"])
    return liste[index]


def test_fruehe_zahlung_nach_uebernahme_landet_im_eigenen_monat_mit_hinweis(client, stamm):
    _, vid = stamm
    a = _abrechnung_uebernehmen(client, vid, 480)
    nk23 = [f for f in _konto(client, vid)["forderungen"] if f["typ"] == "nk_vorauszahlung" and f["monat"].startswith("2023")]
    assert len(nk23) == 12 and all((f["offen"], f["abgeloest"]) == (0, 100) for f in nk23)
    assert a["saldo_veraltet"] is None

    # Zahlung mit Datum vor dem Zugang der Abrechnung, Verwendungszweck nennt März 2023
    z = _zahlung(client, vid, "2024-01-06", 900, kommentar="Miete März 2023", vorschlag=True)
    zu, rest = _zuordnungen(client, vid, z["id"])
    assert zu == {("2023-03-01", "kaltmiete"): 800, ("2023-03-01", "nk_vorauszahlung"): 100} and rest == 0

    # wirksame Ablösung des Monats ist kleiner geworden, Hinweis „Saldo veraltet“
    f = _konto_feld(client, vid, "2023-03-01", "nk_vorauszahlung")
    assert (f["offen"], f["abgeloest"]) == (0, 0)
    konto = _konto(client, vid)
    assert konto["saldo_veraltet"] == [{"abrechnung_id": a["id"], "jahr": 2023, "betrag": 100}]
    assert any("Saldo veraltet" in h for h in konto["hinweise"])
    assert _abrechnung(client, vid)["saldo_veraltet"] == {"jahr": 2023, "betrag": 100}


def test_spaete_zahlung_trifft_auf_abgeloest_mit_hinweisdaten(client, stamm):
    _, vid = stamm
    a = _abrechnung_uebernehmen(client, vid, 480)
    # Zahlung nach dem Zugang: NK-Anteil des genannten Monats ist abgelöst
    z = _zahlung(client, vid, "2025-03-06", 900, kommentar="Miete März 2023", vorschlag=True)
    zu, _ = _zuordnungen(client, vid, z["id"])
    assert zu.get(("2023-03-01", "nk_vorauszahlung")) is None
    f = _konto_feld(client, vid, "2023-03-01", "nk_vorauszahlung")
    assert (f["offen"], f["abgeloest"]) == (0, 100)
    konto = _konto(client, vid)
    assert konto["saldo_veraltet"] == []
    assert not any("Saldo veraltet" in h for h in konto["hinweise"])
    eintrag = next(e for e in konto["abgeloeste_nk"] if e["monat"] == "2023-03-01")
    assert (eintrag["abrechnung_id"], eintrag["jahr"], eintrag["wirksam_am"]) == (a["id"], 2023, ZUGANG)
    # manuelle Zuordnung in den abgelösten Monat schlägt fehl
    f_id = f["id"]
    antwort = client.post(f"/miete/zahlungen/{z['id']}/zuordnungen", json=[{"forderung_id": f_id, "betrag": 50}])
    assert antwort.status_code == 422


def test_neu_berechnen_und_uebernehmen_korrigiert_saldo_und_entfernt_hinweis(client, stamm):
    _, vid = stamm
    a = _abrechnung_uebernehmen(client, vid, 580)
    _zahlung(client, vid, "2024-01-06", 900, kommentar="Miete März 2023", vorschlag=True)
    assert _abrechnung(client, vid)["saldo_veraltet"] == {"jahr": 2023, "betrag": 100}

    # „Neu berechnen“: um die nachträglich zugeordneten 100 € korrigierter Saldo (Dokument: 480)
    a = _neue_fassung_uebernehmen(client, _abrechnung(client, vid), 480)
    assert a["saldo_veraltet"] is None
    assert a["offen"] == 480
    konto = _konto(client, vid)
    assert konto["saldo_veraltet"] == []
    assert not any("Saldo veraltet" in h for h in konto["hinweise"])
    # März 2023: alte Ablösung aufgehoben, keine neue – Zahlung bleibt zugeordnet
    f = _konto_feld(client, vid, "2023-03-01", "nk_vorauszahlung")
    assert (f["offen"], f["abgeloest"]) == (0, 0)
    # die übrigen 11 Monate sind wieder voll abgelöst
    uebrige = [f for f in konto["forderungen"] if f["typ"] == "nk_vorauszahlung"
               and f["monat"].startswith("2023") and f["monat"] != "2023-03-01"]
    assert len(uebrige) == 11 and all((f["offen"], f["abgeloest"]) == (0, 100) for f in uebrige)


def test_monat_aendern_legt_kaltmiete_und_nk_in_den_monat(client, stamm):
    _, vid = stamm
    _abrechnung_uebernehmen(client, vid, 480)
    z = _zahlung(client, vid, "2024-01-06", 900)
    antwort = client.post(f"/miete/zahlungen/{z['id']}/mietmonat", json={"mietmonat": "2023-03-01"})
    assert antwort.status_code == 200, antwort.text
    zu, rest = _zuordnungen(client, vid, z["id"])
    assert zu == {("2023-03-01", "kaltmiete"): 800, ("2023-03-01", "nk_vorauszahlung"): 100} and rest == 0

    # späte Zahlung: Kaltmiete geht in den Monat, der NK-Rest bleibt unzugeordnet
    z2 = _zahlung(client, vid, "2025-03-06", 900)
    antwort = client.post(f"/miete/zahlungen/{z2['id']}/mietmonat", json={"mietmonat": "2023-04-01"})
    assert antwort.status_code == 200, antwort.text
    zu2, rest2 = _zuordnungen(client, vid, z2["id"])
    assert zu2 == {("2023-04-01", "kaltmiete"): 800} and rest2 == 100
    f = _konto_feld(client, vid, "2023-04-01", "nk_vorauszahlung")
    assert (f["offen"], f["abgeloest"]) == (0, 100)


def test_reihenfolgeunabhaengig_zwei_jahre(client):
    def neuer_vertrag(name):
        immo = _daten(client.post("/immobilien/", json={"name": f"R{name}", "adresse": "Weg 1", "bundesland": "NW"}), 201)
        einheit = _daten(client.post("/einheiten/", json={
            "immobilie_id": immo["id"], "typ": "Wohnung", "bezeichnung": f"WE {name}", "flaeche": 60,
        }), 201)
        mieter = _daten(client.post("/miete/mieter", json={"vorname": name, "nachname": "Test"}), 201)
        vertrag = _daten(client.post("/miete/vertraege", json={
            "einheit_id": einheit["id"], "mieter_id": mieter["id"], "startdatum": VON,
            "nebenkosten_art": "vorauszahlung", "erste_kondition": {"kaltmiete": 800, "nk_vorauszahlung": 100},
        }), 201)
        _daten(client.post(f"/miete/vertraege/{vertrag['id']}/sollstellung", params={"bis_monat": "2025-06-01"}))
        return vertrag["id"]

    v_chrono, v_nach = neuer_vertrag("C"), neuer_vertrag("N")

    # chronologisch: erst Zahlung 2023, dann Abrechnung 2023, dann Zahlung 2024, dann Abrechnung 2024
    _zahlung(client, v_chrono, "2023-06-05", 900, kommentar="Miete Juni 2023", vorschlag=True)
    _abrechnung_uebernehmen(client, v_chrono, 480)
    _zahlung(client, v_chrono, "2024-06-05", 900, kommentar="Miete Juni 2024", vorschlag=True)
    _abrechnung_uebernehmen(client, v_chrono, 480, von=VON2, bis=BIS2, zugang=ZUGANG2)

    # nachträglich: erst beide Abrechnungen, dann alle Zahlungen, dann neu berechnen
    _abrechnung_uebernehmen(client, v_nach, 480)
    _abrechnung_uebernehmen(client, v_nach, 480, von=VON2, bis=BIS2, zugang=ZUGANG2)
    _zahlung(client, v_nach, "2023-06-05", 900, kommentar="Miete Juni 2023", vorschlag=True)
    _zahlung(client, v_nach, "2024-06-05", 900, kommentar="Miete Juni 2024", vorschlag=True)
    assert _abrechnung(client, v_nach, 0)["saldo_veraltet"] == {"jahr": 2023, "betrag": 100}
    assert _abrechnung(client, v_nach, 1)["saldo_veraltet"] == {"jahr": 2024, "betrag": 100}
    a1 = _neue_fassung_uebernehmen(client, _abrechnung(client, v_nach, 0), 480)
    a2 = _neue_fassung_uebernehmen(client, _abrechnung(client, v_nach, 1), 480)
    assert a1["saldo_veraltet"] is None and a2["saldo_veraltet"] is None

    def zustand(vid):
        konto = _konto(client, vid)
        return (
            {(f["monat"], f["typ"]): (f["offen"], f["abgeloest"]) for f in konto["forderungen"]},
            [(z["datum"], {(x["monat"], x["typ"]): x["betrag"] for x in z["zuordnungen"]}) for z in konto["zahlungen"]],
            [(x["von"], x["offen"]) for x in _daten(client.get(f"/betriebskosten/vertraege/{vid}"))],
        )

    assert zustand(v_chrono) == zustand(v_nach)


# --- Nachpflegen in der Mietübersicht und erfasste Abrechnungen (09.12.2026) ---

def _zeile(client, vid, jahr, monat):
    zeilen = _daten(client.get("/miete/uebersicht", params={"jahr": jahr, "monat": monat}))["zeilen"]
    return next(z for z in zeilen if z["mietvertrag_id"] == vid)


def test_mietuebersicht_bucht_monat_auch_bei_abgeloester_vorauszahlung(client, stamm):
    _, vid = stamm
    _abrechnung_uebernehmen(client, vid, 480)
    zeile = _zeile(client, vid, 2023, 3)
    nk = next(p for p in zeile["soll_positionen"] if p["typ"] == "nk_vorauszahlung")
    assert (nk["offen"], nk["abgeloest"], nk["abgeloest_bis"]) == (0, 100, ZUGANG)

    # Zahlung vor dem Zugang: Kaltmiete und NK-Vorauszahlung landen im Monat
    z = _daten(client.post("/miete/zahlungen", json={
        "mietvertrag_id": vid, "datum": "2023-03-01", "betrag": 900, "status": "bezahlt", "mietmonat": "2023-03-01",
    }), 201)
    zu, rest = _zuordnungen(client, vid, z["id"])
    assert zu == {("2023-03-01", "kaltmiete"): 800, ("2023-03-01", "nk_vorauszahlung"): 100} and rest == 0

    # Zahlung nach dem Zugang: der NK-Anteil bleibt Guthaben
    z2 = _daten(client.post("/miete/zahlungen", json={
        "mietvertrag_id": vid, "datum": "2025-04-01", "betrag": 900, "status": "bezahlt", "mietmonat": "2023-04-01",
    }), 201)
    zu2, rest2 = _zuordnungen(client, vid, z2["id"])
    assert zu2 == {("2023-04-01", "kaltmiete"): 800} and rest2 == 100


def test_mietmonat_nur_allein_und_nur_fuer_miete(client, stamm):
    _, vid = stamm
    basis = {"mietvertrag_id": vid, "datum": "2023-03-01", "betrag": 900, "status": "bezahlt", "mietmonat": "2023-03-01"}
    assert client.post("/miete/zahlungen", json={**basis, "nach_vorschlag_zuordnen": True}).status_code == 422
    assert client.post("/miete/zahlungen", json={**basis, "art": "sonstiges"}).status_code == 422


def test_erfasste_abrechnung_ohne_fehlalarm_wenn_vorauszahlungen_laut_dokument(client, stamm):
    _, vid = stamm
    # Dokument rechnet alle 12 Vorauszahlungen an, im Mietkonto ist noch nichts gebucht
    a = _daten(_uebernahme(client, _entwurf(client, vid, 480, kosten=1680, vorauszahlungen=1200)))
    _zahlung(client, vid, "2023-03-01", 900, kommentar="Miete März 2023", vorschlag=True)
    assert _abrechnung(client, vid)["saldo_veraltet"] is None
    konto = _konto(client, vid)
    assert konto["saldo_veraltet"] == [] and not any("Saldo veraltet" in h for h in konto["hinweise"])
    assert _abrechnung(client, vid)["offen"] == a["offen"] == 480


def test_erfasste_abrechnung_mit_zu_wenig_angerechneten_vorauszahlungen_korrigieren(client, stamm):
    _, vid = stamm
    # Beim Erfassen war das Mietkonto leer: 0 € angerechnet, Saldo zu hoch
    _daten(_uebernahme(client, _entwurf(client, vid, 1680, kosten=1680, vorauszahlungen=0)))
    _zahlung(client, vid, "2023-03-01", 900, kommentar="Miete März 2023", vorschlag=True)
    assert _abrechnung(client, vid)["saldo_veraltet"] == {"jahr": 2023, "betrag": 100}

    a = _abrechnung(client, vid)
    letzte = a["fassungen"][-1]
    fassung = {k: v for k, v in letzte.items() if k not in {
        "id", "nummer", "erstellt_am", "uebernommen_am", "kondition_id", "abloesungen", "berechnung",
    }}
    fassung.update(saldo=1580, vorauszahlungen=100, korrekturgrund="Nachträglich gebuchte Vorauszahlungen eingerechnet.")
    a = _daten(client.post(f"/betriebskosten/{a['id']}/fassungen", json=fassung), 201)
    a = _daten(_uebernahme(client, a))
    assert a["saldo_veraltet"] is None and a["offen"] == 1580


def test_mietmonat_fehlerfaelle_und_monat_ohne_offene_forderung(client, stamm):
    _, vid = stamm
    basis = {"mietvertrag_id": vid, "datum": "2023-03-01", "betrag": 900, "status": "bezahlt"}
    # außerhalb des Mietkontos, kein Monatserster, zusammen mit festen Zuordnungen
    assert client.post("/miete/zahlungen", json={**basis, "mietmonat": "2022-06-01"}).status_code == 422
    assert client.post("/miete/zahlungen", json={**basis, "mietmonat": "2023-03-15"}).status_code == 422
    forderung = _konto(client, vid)["forderungen"][0]["id"]
    assert client.post("/miete/zahlungen", json={
        **basis, "mietmonat": "2023-03-01", "zuordnungen": [{"forderung_id": forderung, "betrag": 100}],
    }).status_code == 422
    # Monat bereits bezahlt: Buchung klappt, der Betrag bleibt Guthaben
    _daten(client.post("/miete/zahlungen", json={**basis, "mietmonat": "2023-03-01"}), 201)
    z = _daten(client.post("/miete/zahlungen", json={**basis, "mietmonat": "2023-03-01"}), 201)
    assert _zuordnungen(client, vid, z["id"]) == ({}, 900)
