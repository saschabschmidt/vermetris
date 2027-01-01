"""Vom WEG-Beleg über die Berechnung und die PDFs bis zum Mietkonto."""

from copy import deepcopy
from datetime import date, timedelta
from decimal import Decimal
import hashlib
import json
from pathlib import Path

import pytest

from test_betriebskosten import BIS, VON, _beleg, _daten, _konto, _uebernahme, stamm  # noqa: F401
from test_ltv_wertbasis import _pdf_norm

REFERENZ = Path(__file__).parents[1] / "docs/testdaten/b7-referenz-2025.json"


def _eingabe(einheit, beleg, **felder):
    return {
        "von": VON, "bis": BIS, "heizung": "kein_vermieteraufwand",
        "waerme_pruefung": "Eigener Liefervertrag des Mieters.",
        "umlagegrundlage": "Gesamtwohnfläche nach Mietvertrag, Zeitanteil nach Nutzung.",
        "zahlungsabgleich": "Mit Konto und Belegen abgeglichen.",
        "absender": "Musterverwaltung\nWeg 1\n12345 Musterstadt",
        "empfaengeranschrift": "Weg 1\n12345 Musterstadt",
        "positionen": [{
            "einheit_id": einheit, "beleg_id": beleg, "belegzeile": "S. 2, Z. 1", "bezeichnung": "Grundsteuer",
            "kategorie": "grundsteuer", "quelle": "weg", "gesamt": "600.00", "umlagefaehig": True,
            "schluessel": "Wohnfläche", "zaehler": "70", "nenner": "200",
        }],
        **felder,
    }


def _vorschau(client, vid, daten):
    return client.post(f"/betriebskosten/vertraege/{vid}/vorschau", json=daten)


def _erstellen(client, vid, daten, vorschau=None, *, a=None):
    vorschau = vorschau or _daten(_vorschau(client, vid, daten))
    url = f"/betriebskosten/{a['id']}/neu-berechnen" if a else f"/betriebskosten/vertraege/{vid}/erstellen"
    return client.post(url, json={
        "eingabe": daten, "pruefsumme": vorschau["pruefsumme"],
        "erwartete_fassung_id": a["fassungen"][-1]["id"] if a else None,
    })


def _vertrag(client, vid):
    return _daten(client.get(f"/miete/vertraege/{vid}"))


def _zahlung(client, vid, f, betrag, *, datum="2024-01-06"):
    return _daten(client.post("/miete/zahlungen", json={
        "mietvertrag_id": vid, "datum": datum, "betrag": betrag, "art": "miete",
        "zuordnungen": [{"forderung_id": f["id"], "betrag": betrag}],
    }), 201)


def _quittieren(client, a, **aenderungen):
    letzte = a["fassungen"][-1]
    fassung = {k: v for k, v in letzte.items() if k not in {
        "id", "nummer", "erstellt_am", "uebernommen_am", "kondition_id", "abloesungen", "berechnung",
    }}
    fassung.update(zugegangen_am=letzte["abrechnungsdatum"], korrekturgrund="Zugang bestätigt",
                  verspaetungsgrund="Belegter Ausnahmefall des Beispiels.")
    fassung.update(aenderungen)
    return client.post(f"/betriebskosten/{a['id']}/fassungen", json=fassung)


def test_belegte_weg_abdeckung_pdf_fassungen_und_mietkonto(client, stamm):
    _, vid = stamm
    eid = _vertrag(client, vid)["einheit_id"]
    quelle = _beleg(client, vid, "WEG-Einzelabrechnung")
    rechnung = _beleg(client, vid, "Direktrechnung")
    daten = _eingabe(eid, quelle)
    daten["positionen"][0].update(gesamt="1200", zaehler="70", nenner="200")
    daten["positionen"].extend([
        {**daten["positionen"][0], "quelle": "direkt", "beleg_id": rechnung, "belegzeile": "1",
         "gesamt": "110", "abdeckung_weg_zeile": 1, "abdeckung_betrag": "60"},
        {**daten["positionen"][0], "belegzeile": "2", "bezeichnung": "Dachreparatur", "kategorie": "instandhaltung",
         "gesamt": "600", "umlagefaehig": False, "fachvermerk": "Erwerbsbezogene 15-%-Prüfung offen."},
    ])
    f = next(f for f in _konto(client, vid)["forderungen"] if f["typ"] == "nk_vorauszahlung" and f["monat"] == "2023-12-01")
    _zahlung(client, vid, f, 30)
    vorschau = _daten(_vorschau(client, vid, daten))
    e = vorschau["ergebnis"]
    assert (e["kosten"], e["voraus_ist"], e["saldo"]) == ("470.00", "30.00", "440.00")
    # Der Dialog zeigt denselben Betrag schon vor der Berechnung.
    assert _daten(client.get(f"/betriebskosten/vertraege/{vid}/vorauszahlungsvorschlag",
                             params={"von": VON, "bis": BIS}))["betrag"] == 30
    assert [(p["abgedeckt"], p["mieteranteil"]) for p in e["positionen"]] == [
        ("0.00", "420.00"), ("60", "50.00"), ("0.00", "0.00"),
    ]
    assert _daten(client.get(f"/betriebskosten/vertraege/{vid}")) == []
    a = _daten(_erstellen(client, vid, daten, vorschau), 201)
    assert (a["herkunft"], a["offen"], a["forderung_id"]) == ("vermetris", None, None)
    beleganzahl = len(_daten(client.get("/dokumente", params={"objekt_typ": "mietvertrag", "objekt_id": vid})))
    assert _erstellen(client, vid, daten, vorschau).status_code == 409
    assert len(_daten(client.get("/dokumente", params={"objekt_typ": "mietvertrag", "objekt_id": vid}))) == beleganzahl
    letzte = a["fassungen"][-1]
    for feld, sha in (("anschreiben_id", "anschreiben_sha256"), ("abrechnung_dokument_id", "abrechnungs_sha256")):
        antwort = client.get(f"/dokumente/{letzte[feld]}/datei")
        assert antwort.status_code == 200 and antwort.content.startswith(b"%PDF-")
        assert hashlib.sha256(antwort.content).hexdigest() == letzte["berechnung"][sha]
    assert client.delete(f"/dokumente/{quelle}").status_code == 409
    assert _quittieren(client, a, saldo=441, kosten=471).status_code == 422
    a = _daten(_quittieren(client, a), 201)
    assert a["fassungen"][-1]["berechnung"] == letzte["berechnung"]
    assert a["fassungen"][-1]["anschreiben_id"] == letzte["anschreiben_id"]
    with_saldo = _daten(_uebernahme(client, a))
    assert with_saldo["offen"] == 440
    assert [x["abgeloest"] for x in _konto(client, vid)["forderungen"] if x["id"] == f["id"]] == [70]

    korrektur = deepcopy(daten)
    korrektur["korrekturgrund"] = "Zusätzliche Gutschrift zur Grundsteuer."
    korrektur["positionen"][0]["gesamt"] = "1000"
    korrigiert = _daten(_erstellen(client, vid, korrektur, a=with_saldo), 201)
    assert korrigiert["offen"] == 440
    assert korrigiert["fassungen"][0]["berechnung"] == letzte["berechnung"]
    assert korrigiert["fassungen"][-1]["saldo"] == 370


def test_heizkosten_nur_mit_passender_anlage_und_belegter_vorauszahlung(client, stamm):
    _, vid = stamm
    eid = _vertrag(client, vid)["einheit_id"]
    beleg = _beleg(client, vid, "Verwaltung")
    heiz = _beleg(client, vid, "Messdienst")
    daten = _eingabe(eid, beleg, heizung="messdienst")
    assert _vorschau(client, vid, daten).status_code == 422
    zeile = {**daten["positionen"][0], "beleg_id": heiz, "belegzeile": "S. 3", "gesamt": "135.60",
             "quelle": "messdienst", "kategorie": "heizung_warmwasser", "bezeichnung": "Heizkosten",
             "zeitraum_von": VON, "zeitraum_bis": BIS, "schluessel": None, "nenner": None, "zaehler": None}
    daten["positionen"].append(zeile)
    daten["waerme_pruefung"] = "Messdienstanlage und CO₂-Ausweis geprüft."
    assert _vorschau(client, vid, {**daten, "gezahlt_extern": 150}).status_code == 422
    daten.update(gezahlt_extern=150, zahlungsnachweis_id=_beleg(client, vid, "Altzahlungen"))
    a = _daten(_erstellen(client, vid, daten), 201)
    assert a["fassungen"][0]["heizkosten_id"] == heiz
    assert a["fassungen"][0]["saldo"] == 195.60


def test_vorschau_und_uebernahme_erkennen_neu_zugeordnete_zahlungen(client, stamm):
    _, vid = stamm
    f = next(f for f in _konto(client, vid)["forderungen"] if f["typ"] == "nk_vorauszahlung" and f["monat"] == "2023-12-01")
    daten = _eingabe(_vertrag(client, vid)["einheit_id"], _beleg(client, vid, "WEG"))
    v = _daten(_vorschau(client, vid, daten))
    _zahlung(client, vid, f, 25)
    assert _erstellen(client, vid, daten, v).status_code == 409
    a = _daten(_erstellen(client, vid, daten), 201)
    a = _daten(_quittieren(client, a), 201)
    _zahlung(client, vid, f, 25)
    assert _uebernahme(client, a).status_code == 409


@pytest.mark.parametrize(("seg_von", "seg_bis", "anteil", "tage"), [
    ("2025-01-01", "2025-06-30", "104.14", 181), ("2025-07-01", "2025-12-31", "105.86", 184),
    ("2025-04-01", "2025-06-30", "52.36", 91),
])
def test_referenzdatensatz_zeitanteil_und_centgenaue_verteilung(seg_von, seg_bis, anteil, tage):
    from datetime import date

    from app.services.betriebskosten_berechnung import _anteil

    daten = json.loads(REFERENZ.read_bytes())
    periode = daten["abrechnungszeitraum"]
    gesamt = Decimal(daten["kosten"]["betrag_eur"])
    nenner = Decimal(daten["gesamt_flaeche_qm"])
    einheitenkosten = [gesamt * Decimal(e["flaeche_qm"]) / nenner for e in daten["einheiten"]]
    assert einheitenkosten == [Decimal("150"), Decimal("210"), Decimal("240")]
    assert _anteil(einheitenkosten[1], *map(date.fromisoformat, (periode["von"], periode["bis"], seg_von, seg_bis))) == (
        Decimal(anteil), tage,
    )


def test_nk03_mieterwechsel_mit_sechs_gezahlten_vorauszahlungen_je_vertrag(client):
    referenz = json.loads(REFERENZ.read_bytes())
    periode = referenz["abrechnungszeitraum"]
    wohnung = referenz["einheiten"][1]
    objekt = _daten(client.post("/immobilien/", json={"name": "WEG NK-03", "adresse": "Weg 3"}), 201)
    einheit = _daten(client.post("/einheiten/", json={
        "immobilie_id": objekt["id"], "typ": "Wohnung", "bezeichnung": wohnung["bezeichnung"],
    }), 201)
    beleg = _beleg(client, einheit["id"], "WEG-NK-03", objekt_typ="einheit")
    eingabe = _eingabe(einheit["id"], beleg, von=periode["von"], bis=periode["bis"])
    eingabe["positionen"][0].update(
        gesamt=referenz["kosten"]["betrag_eur"],
        zaehler=wohnung["flaeche_qm"],
        nenner=referenz["gesamt_flaeche_qm"],
    )

    for segment in referenz["we2_mieterwechsel"]["segmente"]:
        mieter = _daten(client.post("/miete/mieter", json={"vorname": segment["mieter"], "nachname": "NK-03"}), 201)
        vertrag = _daten(client.post("/miete/vertraege", json={
            "einheit_id": einheit["id"], "mieter_id": mieter["id"],
            "startdatum": segment["von"], "enddatum": segment["bis"],
            "nebenkosten_art": "vorauszahlung", "erste_kondition": {"kaltmiete": 800, "nk_vorauszahlung": 25},
        }), 201)
        vid = vertrag["id"]
        vorauszahlungen = [f for f in _konto(client, vid)["forderungen"] if f["typ"] == "nk_vorauszahlung"]
        assert len(vorauszahlungen) == 6
        for f in vorauszahlungen:
            _zahlung(client, vid, f, 25, datum=f["monat"])

        vorschau = _daten(_vorschau(client, vid, eingabe))
        ergebnis = vorschau["ergebnis"]
        ist = segment["nachweislich_gezahlte_nk_vorauszahlungen_eur"]
        assert (ergebnis["nutzung_von"], ergebnis["nutzung_bis"]) == (segment["von"], segment["bis"])
        assert ergebnis["positionen"][0]["tage"] == segment["tage"]
        assert ergebnis["kosten"] == segment["kosten_eur"]
        assert ergebnis["voraus_soll"] == ergebnis["voraus_ist"] == ergebnis["anrechnung"] == ist
        assert len(ergebnis["zahlungszuordnungen"]) == 6
        saldo = -Decimal(segment["guthaben_eur"])
        assert Decimal(ergebnis["saldo"]) == saldo

        entwurf = _daten(_erstellen(client, vid, eingabe, vorschau), 201)
        zugestellt = _daten(_quittieren(client, entwurf), 201)
        bestaetigt = _daten(_uebernahme(client, zugestellt))
        assert bestaetigt["forderung_id"] is None
        assert bestaetigt["abloesbar"] == []
        assert Decimal(str(bestaetigt["offen"])) == saldo


def test_glasfaser_deckel_und_kabel_uebergangsfrist(client, stamm):
    _, vid = stamm
    daten = _eingabe(_vertrag(client, vid)["einheit_id"], _beleg(client, vid, "Glasfaser"))
    p = daten["positionen"][0]
    p.update(
        kategorie="glasfaser_bereitstellung", quelle="direkt", gesamt=72, fachvermerk="Betreiberrechnung geprüft.",
        telekommunikation={
            "errichtet_am": "2023-01-01", "erhebung_von": "2023-01-01", "erhebung_bis": "2027-12-31",
            "betrag_jahr": 72, "betrag_gesamt": 300, "faser_und_anbieterwahl": True,
        },
    )
    assert _vorschau(client, vid, daten).status_code == 422
    p["gesamt"], p["telekommunikation"]["betrag_jahr"] = 60, 60
    assert _daten(_vorschau(client, vid, daten))["ergebnis"]["kosten"] == "60.00"
    p["telekommunikation"]["modernisierungserhoehung"] = True
    assert _vorschau(client, vid, daten).status_code == 422

    daten["positionen"][0].update(kategorie="kabel_grundgebuehren")
    assert _vorschau(client, vid, daten).status_code == 422


def test_abrechnung_zeigt_nummer_im_haus_statt_eigener_bezeichnung(client, stamm):
    _, vid = stamm
    eid = _vertrag(client, vid)["einheit_id"]
    bezeichnung = client.get(f"/einheiten/{eid}").json()["bezeichnung"]
    daten = _eingabe(eid, _beleg(client, vid, "WEG-Einzelabrechnung"))
    ohne = _daten(_vorschau(client, vid, daten))["ergebnis"]["positionen"][0]["einheit"]
    assert ohne == "Wohnung" and ohne != bezeichnung
    assert client.patch(f"/einheiten/{eid}", json={"nummer_im_haus": "Whg. 7"}).status_code == 200
    assert _daten(_vorschau(client, vid, daten))["ergebnis"]["positionen"][0]["einheit"] == "Whg. 7"
    a = None
    for nummer, text_einheit in (("Whg. 7", "Whg. 7"), ("12", "Wohnung 12")):
        assert client.patch(f"/einheiten/{eid}", json={"nummer_im_haus": nummer}).status_code == 200
        a = _daten(_erstellen(client, vid, {**daten, "korrekturgrund": "TEST Nummer" if a else None}, a=a), 201)
        f = a["fassungen"][-1]
        for feld in ("anschreiben_id", "abrechnung_dokument_id"):
            text = _pdf_norm(client.get(f"/dokumente/{f[feld]}/datei").content)
            assert "Weg1," + text_einheit.replace(" ", "") in text and bezeichnung.replace(" ", "") not in text
            assert "Nr." not in text and f"{vid}/1" not in text


def test_schreiben_nennen_die_eigene_adresse_der_einheit(client, stamm):
    _, vid = stamm
    eid = _vertrag(client, vid)["einheit_id"]
    assert client.patch(f"/einheiten/{eid}", json={"adresse": "TEST-Allee 14, 12345 TEST-Ort", "nummer_im_haus": "Whg. 7"}).status_code == 200
    f = _daten(_erstellen(client, vid, _eingabe(eid, _beleg(client, vid, "WEG-Einzelabrechnung"))), 201)["fassungen"][0]
    for feld in ("anschreiben_id", "abrechnung_dokument_id"):
        text = _pdf_norm(client.get(f"/dokumente/{f[feld]}/datei").content)
        assert "TEST-Allee14,12345TEST-Ort,Whg.7" in text and "Weg1,Whg.7" not in text


@pytest.mark.parametrize("anschrift", ["TEST Einzug\nTEST-Weg 2\n12345 TEST-Stadt", "TEST-Weg 2\n12345 TEST-Stadt"])
def test_schreiben_nennen_den_mieter_in_der_anschrift_einmal(client, anschrift):
    vid, daten = _heizung_bei_spaeterem_einzug(client)
    daten["empfaengeranschrift"] = anschrift
    f = _daten(_erstellen(client, vid, daten), 201)["fassungen"][0]
    brief, abrechnung = (_pdf_norm(client.get(f"/dokumente/{f[feld]}/datei").content)
                         for feld in ("anschreiben_id", "abrechnung_dokument_id"))
    # Im Brief Anschrift und Anrede, in der Abrechnung nur die Angabe „Mieter“
    assert (brief.count("TESTEinzug"), abrechnung.count("TESTEinzug")) == (2, 1)
    assert "Nachzahlung" in brief and "434,39" in brief and "Seite1von1" in brief


def test_anschreiben_mit_langer_begruendung_der_vorauszahlung_bleibt_einseitig(client):
    vid, daten = _heizung_bei_spaeterem_einzug(client)
    anfang = "Ergebnis der Abrechnung 41,67 € je Monat; durch weitere Kostenänderungen voraussichtlich 10,00 € je Monat mehr"
    daten.update(vorschuss_neu="52.00", vorschuss_ab="2099-02-01", vorschuss_grund=((anfang + " (TEST-Grundsteuer bisher 120,00 €, künftig 240,00 € im Jahr); ") * 5)[:500].strip(),
                 zahlungsfrist_tage=14)
    konto = _daten(client.post("/bankkonten", json={"name": "TEST-Mietkonto", "iban": "DE02120300000000202051"}), 201)["id"]
    _daten(client.post(f"/miete/vertraege/{vid}/empfangskonten", json={"bankkonto_id": konto, "gueltig_ab": "2023-07-01"}), 201)
    f = _daten(_erstellen(client, vid, daten), 201)["fassungen"][0]
    brief = _pdf_norm(client.get(f"/dokumente/{f['anschreiben_id']}/datei").content)
    assert "Abdem01.02.2099" in brief and "52,00€.Grundlage:ErgebnisderAbrechnung41,67€" in brief
    assert "DE02120300000000202051" in brief and "innerhalbvon14Tagen" in brief
    assert "MitfreundlichenGrüßen" in brief and "Seite1von1" in brief


def test_lange_kostentabelle_beginnt_auf_der_ersten_seite(client, stamm):
    _, vid = stamm
    daten = _eingabe(_vertrag(client, vid)["einheit_id"], _beleg(client, vid, "WEG-Einzelabrechnung"))
    daten["positionen"] = [{**daten["positionen"][0], "belegzeile": str(i), "bezeichnung": f"TEST-Position {i}",
                            "kategorie": "versicherung"} for i in range(40)]
    f = _daten(_erstellen(client, vid, daten), 201)["fassungen"][0]
    text = _pdf_norm(client.get(f"/dokumente/{f['abrechnung_dokument_id']}/datei").content)
    assert text.index("TEST-Position0") < text.index("Seite1von") < text.index("TEST-Position39")


def test_anschreiben_nennt_frist_und_empfangskonto_nur_mit_iban(client, stamm):
    _, vid = stamm
    daten = _eingabe(_vertrag(client, vid)["einheit_id"], _beleg(client, vid, "WEG-Einzelabrechnung"), zahlungsfrist_tage=14)

    def brief(a):
        text = _pdf_norm(client.get(f"/dokumente/{a['fassungen'][-1]['anschreiben_id']}/datei").content)
        assert "innerhalbvon14TagennachErhalt" in text
        return text

    assert _daten(_vorschau(client, vid, daten))["ergebnis"]["zahlungskonto"] is None
    a = _daten(_erstellen(client, vid, daten), 201)
    text = brief(a)
    assert "aufdasSieauchIhreMietezahlen" in text and "IBAN" not in text

    # Konto ohne IBAN: weiterhin der Verweis, kein Platzhalter
    konto = _daten(client.post("/bankkonten", json={"name": "TEST-Mietkonto"}), 201)["id"]
    _daten(client.post(f"/miete/vertraege/{vid}/empfangskonten", json={"bankkonto_id": konto, "gueltig_ab": VON}), 201)
    assert _daten(_vorschau(client, vid, daten))["ergebnis"]["zahlungskonto"] is None

    assert client.patch(f"/bankkonten/{konto}", json={"iban": "DE02120300000000202051"}).status_code == 200
    assert _daten(_vorschau(client, vid, daten))["ergebnis"]["zahlungskonto"] == "DE…2051"
    a = _daten(_erstellen(client, vid, {**daten, "korrekturgrund": "TEST Konto ergänzt"}, a=a), 201)
    text = brief(a)
    assert "DE02120300000000202051" in text and "Verwendungszweck" in text and "IhreMietezahlen" not in text

    assert "teilenSie" not in text

    # Bei einem Guthaben fragt der Brief nach dem Konto und nennt weder Frist noch eigene IBAN
    daten.update(gezahlt_extern=900, zahlungsnachweis_id=_beleg(client, vid, "TEST-Zahlungen"), korrekturgrund="TEST Guthaben")
    assert _daten(_vorschau(client, vid, daten))["ergebnis"]["zahlungskonto"] is None
    for absender, satz in (
        ("TEST Vermieterin\nWeg 2", "BitteteilenSiemirschriftlichmit,aufwelchesKontoichdenBetragüberweisendarf."),
        ("Anna TEST und Bernd TEST\nWeg 2", "BitteteilenSieunsschriftlichmit,aufwelchesKontowirdenBetragüberweisendürfen."),
    ):
        a = _daten(_erstellen(client, vid, {**daten, "absender": absender}, a=a), 201)
        text = _pdf_norm(client.get(f"/dokumente/{a['fassungen'][-1]['anschreiben_id']}/datei").content)
        assert satz in text and "IBAN" not in text and "verrechnet" not in text and "nachErhalt" not in text


def test_nachforderung_wird_erst_nach_der_zahlungsfrist_faellig(client, stamm):
    _, vid = stamm
    daten = _eingabe(_vertrag(client, vid)["einheit_id"], _beleg(client, vid, "WEG-Einzelabrechnung"), zahlungsfrist_tage=14)
    a = _daten(_erstellen(client, vid, daten), 201)
    a = _daten(_quittieren(client, a), 201)
    zugang = date.fromisoformat(a["fassungen"][-1]["zugegangen_am"])
    _daten(_uebernahme(client, a))
    f = next(f for f in _konto(client, vid)["forderungen"] if f["typ"] == "nk_nachforderung")
    assert date.fromisoformat(f["faellig_am"]) == zugang + timedelta(days=14)


def test_zwanzig_positionen_mit_umrechnung_passen_auf_eine_seite(client):
    vid, daten = _heizung_bei_spaeterem_einzug(client)
    heizung = daten["positionen"][0]
    daten["positionen"] = [{
        "einheit_id": heizung["einheit_id"], "beleg_id": heizung["beleg_id"], "belegzeile": f"TEST {i}",
        "bezeichnung": f"TEST-Position {i}", "kategorie": "versicherung", "quelle": "weg", "gesamt": "12500.00",
        "umlagefaehig": True, "schluessel": "Miteigentumsanteile", "zaehler": "123.45", "nenner": "10000",
    } for i in range(19)] + [heizung]
    f = _daten(_erstellen(client, vid, daten), 201)["fassungen"][0]
    text = _pdf_norm(client.get(f"/dokumente/{f['abrechnung_dokument_id']}/datei").content)
    assert "Miteigentumsanteile123,45/10.000" in text and "×184/365TageIhrerMietzeit" in text
    assert "Seite1von1" in text


@pytest.mark.parametrize("einzug, auszug, mietzeit", [
    ("2023-07-01", None, "01.07.2023 bis 31.12.2023"),
    ("2022-01-01", "2023-06-30", "01.01.2023 bis 30.06.2023"),
    ("2022-01-01", None, None),
])
def test_anschreiben_nennt_bei_ein_oder_auszug_nur_den_mietzeitraum(client, einzug, auszug, mietzeit):
    vid, daten = _heizung_bei_spaeterem_einzug(client, einzug=einzug, auszug=auszug)
    if mietzeit is None:
        daten["positionen"][0].pop("umrechnung")
    f = _daten(_erstellen(client, vid, daten), 201)["fassungen"][0]
    anschreiben, abrechnung = (
        _pdf_norm(client.get(f"/dokumente/{f[feld]}/datei").content) for feld in ("anschreiben_id", "abrechnung_dokument_id"))
    jahr = "01.01.2023bis31.12.2023"
    # Die Abrechnung nennt immer den Abrechnungszeitraum, bei kürzerer Mietzeit zusätzlich diese
    assert "Abrechnungszeitraum" in abrechnung and jahr in abrechnung
    if mietzeit is None:
        assert f"Abrechnungszeitraum{jahr}" in anschreiben and "Mietzeit" not in anschreiben + abrechnung
    else:
        mietzeit = mietzeit.replace(" ", "")
        assert f"Mietzeitraum{mietzeit}" in anschreiben and "IhreMietzeit" in abrechnung and mietzeit in abrechnung
        assert "Abrechnungszeitraum" not in anschreiben and jahr not in anschreiben


def test_namen_in_der_anschrift_erkennen():
    from app.reports.report_betriebskosten import _empfaenger

    namen, nachnamen = ["Tina TEST-Müller", "Tom Weber"], ["TEST-Müller", "Weber"]
    assert _empfaenger("Tina TEST-Müller / Tom Weber\nTestweg 1", namen, nachnamen) == "Tina TEST-Müller\nTom Weber\nTestweg 1"
    assert _empfaenger("Eheleute Weber\nTestweg 1", namen, nachnamen) == "Eheleute Weber\nTestweg 1"
    # Ein Name nur in der Straße ist keine Namenszeile
    assert _empfaenger("Weber-Straße 1\n12345 Teststadt", namen, nachnamen).startswith("Tina TEST-Müller\nTom Weber\nWeber-")


def test_gradtagszahlen_volles_jahr_und_centgenaue_nachbarzeitraeume():
    from app.services import gradtage

    assert gradtage.summe(date(2025, 1, 1), date(2025, 12, 31)) == 1000
    assert gradtage.summe(date(2024, 1, 1), date(2024, 12, 31)) == 1000
    assert gradtage.summe(date(2025, 6, 1), date(2025, 8, 31)) == 40
    assert gradtage.summe(date(2024, 2, 1), date(2024, 2, 29)) == 150
    zeitraum = date(2025, 3, 15), date(2025, 12, 31)
    teile = [gradtage.anteil(Decimal("733.33"), *zeitraum, *map(date.fromisoformat, t)) for t in (
        ("2025-03-15", "2025-06-10"), ("2025-06-11", "2025-10-02"), ("2025-10-03", "2025-12-31"),
    )]
    assert sum(teile) == Decimal("733.33") and all(t > 0 for t in teile)


def _heizung_bei_spaeterem_einzug(client, *, einzug="2023-07-01", auszug=None):
    immo = _daten(client.post("/immobilien/", json={"name": "TEST-Heizung", "adresse": "TEST-Weg 2", "bundesland": "NW"}), 201)
    einheit = _daten(client.post("/einheiten/", json={
        "immobilie_id": immo["id"], "typ": "Wohnung", "bezeichnung": "TEST-WE", "flaeche": 60}), 201)
    mieter = _daten(client.post("/miete/mieter", json={"vorname": "TEST", "nachname": "Einzug"}), 201)
    vid = _daten(client.post("/miete/vertraege", json={
        "einheit_id": einheit["id"], "mieter_id": mieter["id"], "startdatum": einzug, "enddatum": auszug, "konto_ab": einzug,
        "nebenkosten_art": "vorauszahlung", "erste_kondition": {"kaltmiete": 800, "nk_vorauszahlung": 100},
    }), 201)["id"]
    zeile = {
        "einheit_id": einheit["id"], "beleg_id": _beleg(client, vid, "TEST-Messdienst"), "belegzeile": "S. 1",
        "bezeichnung": "Heizkosten", "kategorie": "heizung_warmwasser", "quelle": "messdienst", "umlagefaehig": True,
        "gesamt": "1000.00", "zeitraum_von": VON, "zeitraum_bis": BIS,
        "umrechnung": {"warmwasser": "200.00", "grund": "TEST Zählerstand nicht verwertbar.", "verbrauch_geschaetzt": True},
    }
    return vid, _eingabe(einheit["id"], zeile["beleg_id"], heizung="messdienst", positionen=[zeile])


def test_heizkosten_bei_spaeterem_einzug_nach_gradtagszahlen(client):
    vid, daten = _heizung_bei_spaeterem_einzug(client)
    p = _daten(_vorschau(client, vid, daten))["ergebnis"]["positionen"][0]
    # Juli bis Dezember: 40 * 62/92 + 30 + 80 + 120 + 160 = 416,96 Promille; Warmwasser 184 von 365 Tagen
    assert p["umrechnung"] == {
        "heizung": "800.00", "heizung_anteil": "333.57", "gradtage": "416.96", "gradtage_gesamt": "1000.00",
        "warmwasser": "200.00", "warmwasser_anteil": "100.82", "tage": 184, "gesamttage": 365,
        "grund": "TEST Zählerstand nicht verwertbar.", "verbrauch_geschaetzt": True, "nutzerwechsel": True,
    }
    assert (p["mieteranteil"], p["rest_einheit"]) == ("434.39", "565.61")

    a = _daten(_erstellen(client, vid, daten), 201)
    pdf = client.get(f"/dokumente/{a['fassungen'][0]['abrechnung_dokument_id']}/datei")
    text = _pdf_norm(pdf.content)
    for teil in ("§ 9b Abs. 3", "416,96/1000,00 Gradtagszahlen", "184/365 Tage", "333,57", "100,82",
                 "TEST Zählerstand nicht verwertbar.", "hat der Messdienst geschätzt"):
        assert teil.replace(" ", "") in text, teil
    assert text.count("geschätzt") == 1 and "Schätzung" not in text


def test_heizkostenabrechnung_seit_uebernahme_vor_dem_abrechnungszeitraum(client):
    vid, daten = _heizung_bei_spaeterem_einzug(client, einzug="2023-03-01")
    daten["positionen"][0]["zeitraum_von"] = "2022-11-01"
    u = _daten(_vorschau(client, vid, daten))["ergebnis"]["positionen"][0]["umrechnung"]
    # Nov./Dez. 2022 (280) + 2023 (1000); Mietzeit ohne Januar und Februar (680)
    assert (u["gradtage"], u["gradtage_gesamt"], u["heizung_anteil"]) == ("680.00", "1280.00", "425.00")
    assert (u["tage"], u["gesamttage"], u["nutzerwechsel"]) == (306, 426, False)
    a = _daten(_erstellen(client, vid, daten), 201)
    text = _pdf_norm(client.get(f"/dokumente/{a['fassungen'][0]['abrechnung_dokument_id']}/datei").content)
    assert "§9b" not in text and "680,00/1280,00Gradtagszahlen" in text


@pytest.mark.parametrize(("aenderung", "meldung"), [
    ({"umrechnung": None}, "umrechnen"),
    ({"zeitraum_von": "2023-08-01"}, "ganze Mietzeit"),
    ({"zeitraum_bis": "2023-11-30"}, "ganze Mietzeit"),
    ({"zeitraum_von": "2023-07-01"}, "nicht nötig"),
    ({"zeitraum_von": "2013-01-01"}, "zwei Jahre"),
    ({"gesamt": "100.00"}, "Warmwasseranteil"),
    ({"quelle": "direkt"}, "Messdienst"),
])
def test_umrechnung_lehnt_unpassende_angaben_ab(client, aenderung, meldung):
    vid, daten = _heizung_bei_spaeterem_einzug(client)
    daten["positionen"][0].update(aenderung)
    antwort = _vorschau(client, vid, daten)
    assert antwort.status_code == 422 and meldung in antwort.text


def test_heizkostenabrechnung_mit_kaltwasser_nutzerwechsel_und_co2_anteil(client):
    """Zeitraum gleich der Mietzeit: Beträge des Mieters wie auf dem Papier, Abzüge getrennt."""
    vid, daten = _heizung_bei_spaeterem_einzug(client)
    p = daten["positionen"][0]
    p.update(zeitraum_von="2023-07-01", umrechnung=None, gesamt="1000.00", heizkosten={
        "kaltwasser": "150.00", "nicht_umlagefaehig": "35.00", "nicht_umlagefaehig_grund": "TEST Nutzerwechsel",
        "co2_vermieter": "40.00", "co2_abgezogen": False,
    })
    zeile = _daten(_vorschau(client, vid, daten))["ergebnis"]["positionen"][0]
    assert (zeile["gesamt"], zeile["einheitsanteil"], zeile["mieteranteil"], zeile["rest_einheit"]) == (
        "1000.00", "925.00", "925.00", "0.00")
    assert (zeile["heizkosten"]["heizkosten"], zeile["heizkosten"]["kaltwasser_anteil"]) == ("775.00", "150.00")
    a = _daten(_erstellen(client, vid, daten), 201)
    assert a["fassungen"][0]["kosten"] == 925
    assert a["fassungen"][0]["berechnung"]["eingabe"]["positionen"][0]["heizkosten"]["kaltwasser"] == "150.00"
    text = _pdf_norm(client.get(f"/dokumente/{a['fassungen'][0]['abrechnung_dokument_id']}/datei").content)
    for teil in ("Kaltwasser", "TEST Nutzerwechsel", "getragene Kosten 35,00", "Vermieteranteil an den CO2-Kosten 40,00", "775,00", "150,00"):
        assert teil.replace(" ", "") in text, teil

    # Schon abgezogener CO₂-Anteil wird nur ausgewiesen, nicht ein zweites Mal abgezogen
    p["heizkosten"]["co2_abgezogen"] = True
    assert _daten(_vorschau(client, vid, daten))["ergebnis"]["kosten"] == "965.00"
    b = _daten(_erstellen(client, vid, {**daten, "korrekturgrund": "TEST CO2-Ausweis"}, a=a), 201)
    text = _pdf_norm(client.get(f"/dokumente/{b['fassungen'][-1]['abrechnung_dokument_id']}/datei").content)
    assert "imGesamtbetragbereitsabgezogen" in text and "abzüglichKaltwasser150,00€undvom" in text


def test_umrechnung_mit_kaltwasser_nutzerwechsel_und_co2_anteil(client):
    vid, daten = _heizung_bei_spaeterem_einzug(client)
    # 1.235 € auf dem Papier = 800 Heizung + 200 Warmwasser + 200 Kaltwasser + 35 Nutzerwechsel; davon 50 € CO₂-Anteil
    daten["positionen"][0].update(gesamt="1235.00", heizkosten={
        "kaltwasser": "200.00", "nicht_umlagefaehig": "35.00", "nicht_umlagefaehig_grund": "TEST Nutzerwechsel",
        "co2_vermieter": "50.00",
    })
    p = _daten(_vorschau(client, vid, daten))["ergebnis"]["positionen"][0]
    u, h = p["umrechnung"], p["heizkosten"]
    # CO₂-Anteil im Verhältnis 800 : 200, danach 416,96 Promille und 184 von 365 Tagen
    assert (h["co2_heizung"], h["co2_warmwasser"], u["heizung"], u["warmwasser"]) == ("40.00", "10.00", "760.00", "190.00")
    assert (u["heizung_anteil"], u["warmwasser_anteil"], h["kaltwasser_anteil"]) == ("316.89", "95.78", "100.82")
    assert (h["heizkosten_anteil"], p["mieteranteil"], p["einheitsanteil"]) == ("412.67", "513.49", "1150.00")
    a = _daten(_erstellen(client, vid, daten), 201)
    text = _pdf_norm(client.get(f"/dokumente/{a['fassungen'][0]['abrechnung_dokument_id']}/datei").content)
    for teil in ("Heizung 40,00 €, Warmwasser 10,00 €", "316,89", "95,78", "412,67", "100,82"):
        assert teil.replace(" ", "") in text, teil

    # Ohne die neuen Angaben bleibt die Rechnung unverändert
    daten["positionen"][0].update(gesamt="1000.00", heizkosten=None)
    p = _daten(_vorschau(client, vid, daten))["ergebnis"]["positionen"][0]
    assert (p["mieteranteil"], p["heizkosten"]) == ("434.39", None)


@pytest.mark.parametrize(("aenderung", "heizkosten", "meldung"), [
    ({}, {"nicht_umlagefaehig": "35.00"}, "wofür"),
    ({}, {"kaltwasser": "900.00", "co2_vermieter": "101.00"}, "übersteigen zusammen"),
    ({}, {"kaltwasser": "900.00"}, "Warmwasseranteil"),
    ({"quelle": "direkt", "umrechnung": None}, {"kaltwasser": "10.00"}, "Messdienstes"),
])
def test_heizkostenaufteilung_lehnt_unpassende_angaben_ab(client, aenderung, heizkosten, meldung):
    vid, daten = _heizung_bei_spaeterem_einzug(client)
    daten["positionen"][0].update(aenderung, heizkosten=heizkosten)
    antwort = _vorschau(client, vid, daten)
    assert antwort.status_code == 422 and meldung in antwort.text
