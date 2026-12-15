"""Externe Abrechnung vom Vertragsbeleg bis zum Zahlungsjournal."""
import json
from datetime import date

import pytest

from app.services.betriebskosten import jahresfrist

VON, BIS = "2023-01-01", "2023-12-31"


def _daten(antwort, status=200):
    assert antwort.status_code == status, antwort.text
    return antwort.json()


@pytest.fixture()
def stamm(client):
    immo = _daten(client.post("/immobilien/", json={"name": "BK", "adresse": "Weg 1", "bundesland": "NW"}), 201)
    einheit = _daten(client.post("/einheiten/", json={
        "immobilie_id": immo["id"], "typ": "Wohnung", "bezeichnung": "WE 1", "flaeche": 60,
    }), 201)
    mieter = _daten(client.post("/miete/mieter", json={"vorname": "T.", "nachname": "Test"}), 201)
    vertrag = _daten(client.post("/miete/vertraege", json={
        "einheit_id": einheit["id"], "mieter_id": mieter["id"], "startdatum": VON, "konto_ab": "2023-12-01",
        "nebenkosten_art": "vorauszahlung", "erste_kondition": {"kaltmiete": 800, "nk_vorauszahlung": 100},
    }), 201)
    return immo["id"], vertrag["id"]


def _entwurf(client, vid, saldo, **felder):
    inhalt = {"saldo": saldo, "zugegangen_am": "2024-11-20", "faellig_am": "2024-12-01",
              "fehlende_belege": "Historische PDF-Dateien fehlen.", **felder}
    return _daten(client.post(f"/betriebskosten/vertraege/{vid}", json={"von": VON, "bis": BIS, "fassung": inhalt}), 201)


def _uebernahme(client, a):
    return client.post(f"/betriebskosten/{a['id']}/uebernehmen", json={
        "fassung_id": a["fassungen"][-1]["id"],
        "abloesungen": [{"forderung_id": f["id"], "betrag": f["betrag"]} for f in a["abloesbar"]],
    })


def _ausgleich(client, a, art, tag, betrag, **felder):
    return _daten(client.post(f"/betriebskosten/{a['id']}/ausgleiche", json={
        "art": art, "datum": tag, "betrag": betrag, **felder,
    }), 201)


def _konto(client, vid):
    return _daten(client.get(f"/miete/vertraege/{vid}/mietkonto"))


def _steuer(client, immo, jahr):
    return _daten(client.get("/steuer/aufstellung", params={"immobilie_id": immo, "jahr": jahr}))


def _beleg(client, vid, name, **metadaten):
    return _daten(client.post("/dokumente", data={
        "objekt_typ": "mietvertrag", "objekt_id": vid, "kategorie": "betriebskosten", **metadaten,
    }, files={"datei": (f"{name}.pdf", f"%PDF-1.4\n%{name}\n%%EOF\n".encode(), "application/pdf")}), 201)["id"]


def _bankumsatz(client, tag, betrag, konto=None):
    if konto is None:
        konto = _daten(client.post("/bankkonten", json={"name": "BK-Testkonto"}), 201)["id"]
    files = {"datei": ("b7.csv", (
        f"Buchungstag;Betrag;Name;Verwendungszweck;Transaktions-ID\n"
        f"{tag};{betrag},00;Mieter;Betriebskosten;BK-{tag}-{betrag}\n"
    ).encode(), "text/csv")}
    profil = _daten(client.post("/bankimporte/vorschau", data={"bankkonto_id": str(konto)}, files=files))["profil"]
    _daten(client.post("/bankimporte", data={"bankkonto_id": str(konto), "profil": json.dumps(profil)}, files=files), 201)
    u = next(u for u in _daten(client.get("/bankumsaetze", params={"bankkonto_id": konto})) if u["buchungstag"] == tag)
    return u["id"], konto


def _bankzuordnung(client, umsatz_id, a, ziel, **felder):
    return client.post(f"/bankumsaetze/{umsatz_id}/zuordnungen", json={
        "anteile": [{"ziel": ziel, "abrechnung_id": a["id"], **felder}],
    })


def test_vorauszahlungsvorschlag_aus_zuordnungen_zum_nutzungszeitraum(client, stamm):
    _, vid = stamm
    _daten(client.post(f"/miete/vertraege/{vid}/sollstellung", params={"bis_monat": "2024-01-01"}))
    forderungen = {(f["monat"], f["typ"]): f["id"] for f in _konto(client, vid)["forderungen"]}
    _daten(client.post("/miete/zahlungen", json={
        "mietvertrag_id": vid, "datum": "2024-01-06", "betrag": 975, "status": "bezahlt",
        "zuordnungen": [
            {"forderung_id": forderungen["2023-12-01", "kaltmiete"], "betrag": 800},
            {"forderung_id": forderungen["2023-12-01", "nk_vorauszahlung"], "betrag": 50},
            {"forderung_id": forderungen["2024-01-01", "nk_vorauszahlung"], "betrag": 100},
        ],
    }), 201)
    vorher = _konto(client, vid)

    def vorschlag(**parameter):
        return _daten(client.get(f"/betriebskosten/vertraege/{vid}/vorauszahlungsvorschlag",
                               params={"von": VON, "bis": BIS, **parameter}))

    assert vorschlag()["betrag"] == 50
    assert "beginnt innerhalb" in vorschlag()["hinweis"]
    assert vorschlag(nutzung_von="2023-12-01") == {"betrag": 50, "hinweis": None}
    assert vorschlag(abrechnungsdatum="2024-01-06")["betrag"] == 50
    assert vorschlag(abrechnungsdatum="2024-01-05")["betrag"] == 0
    for ergebnis in (
        vorschlag(umfang="heizkosten"), vorschlag(umfang="betriebskosten"),
        vorschlag(bis="2023-11-30"), vorschlag(nutzung_von="2023-12-02"),
    ):
        assert ergebnis["betrag"] is None and ergebnis["hinweis"]
    assert _konto(client, vid) == vorher


@pytest.mark.parametrize("kosten,vorauszahlungen,saldo", [(580, 100, 480), (99.99, 100, -0.01), (100, 100, 0)])
def test_externe_fassung_berechnet_saldo(client, stamm, kosten, vorauszahlungen, saldo):
    _, vid = stamm
    pfad = f"/betriebskosten/vertraege/{vid}"
    fassung = {"kosten": kosten, "vorauszahlungen": vorauszahlungen, "fehlende_belege": "Historischer Fall"}
    for eingabe in ({"saldo": saldo + 1}, {"vorauszahlungen": None}):
        assert client.post(pfad, json={"von": VON, "bis": BIS, "fassung": fassung | eingabe}).status_code == 422
    a = _daten(client.post(pfad, json={"von": VON, "bis": BIS, "fassung": fassung}), 201)
    assert a["fassungen"][0]["saldo"] == saldo


def test_nachzahlung_abloesung_und_zufluss_ueber_jahreswechsel(client, stamm):
    immo, vid = stamm
    _konto(client, vid)
    a = _entwurf(client, vid, 480)
    assert a["offen"] is None
    assert [f["betrag"] for f in a["abloesbar"]] == [100]
    assert client.post(f"/betriebskosten/{a['id']}/uebernehmen", json={"fassung_id": a["fassungen"][0]["id"]}).status_code == 422
    a = _daten(_uebernahme(client, a))
    assert _daten(_uebernahme(client, a))["forderung_id"] == a["forderung_id"]
    f = next(f for f in _konto(client, vid)["forderungen"] if f["monat"] == "2023-12-01" and f["typ"] == "nk_vorauszahlung")
    assert (f["offen"], f["abgeloest"]) == (0, 100)
    assert _steuer(client, immo, 2024)["einnahmen_summe"] == 0

    a = _ausgleich(client, a, "nachzahlung", "2024-12-28", 180)
    assert a["offen"] == 300
    altersabfrage = {"stichtag": "2024-12-31", "immobilie_id": immo}
    _offen_am_jahresende = _daten(client.get("/analytics/forderungen-alter", params=altersabfrage))["summe"]
    a = _ausgleich(client, a, "nachzahlung", "2025-01-03", 300)
    assert a["offen"] == 0
    assert _daten(client.get("/analytics/forderungen-alter", params=altersabfrage))["summe"] == _offen_am_jahresende
    journal = _daten(client.get("/buchungen", params={"von": "2024-12-01", "bis": "2025-02-01", "immobilie_id": immo}))
    assert [(z["art"], z["betrag"]) for z in journal] == [("nk_nachzahlung", 180), ("nk_nachzahlung", 300)]
    assert client.post(f"/betriebskosten/{a['id']}/ausgleiche", json={
        "art": "nachzahlung", "datum": "2025-01-03", "betrag": 300,
    }).status_code == 422
    for jahr, erwartet in [(2024, 180), (2025, 300)]:
        steuer = _steuer(client, immo, jahr)
        assert steuer["einnahmen_summe"] == erwartet
        assert {"zeile": "Nachzahlungen aus Betriebskostenabrechnungen", "betrag": erwartet} in [{k: x[k] for k in ("zeile", "betrag")} for x in steuer["einnahmen"]]


def test_sammelueberweisung_mit_miete_und_betriebskostennachzahlung(client, stamm):
    immo, vid = stamm
    a = _daten(_uebernahme(client, _entwurf(client, vid, 480)))
    umsatz_id, _ = _bankumsatz(client, "2025-01-08", 1200)
    pfad = f"/bankumsaetze/{umsatz_id}/zuordnungen"
    miete = {"ziel": "mietzahlung", "mietvertrag_id": vid, "mietmonat": "2025-01-01", "betrag": 900}
    nachzahlung = {"ziel": "nk_nachzahlung", "mietvertrag_id": vid, "abrechnung_id": a["id"]}

    # Ein unzulässiger zweiter Teil darf auch den ersten Teil nicht buchen.
    ungueltig = client.post(pfad, json={"anteile": [miete | {"betrag": 700}, nachzahlung]})
    assert ungueltig.status_code == 422, ungueltig.text
    assert _konto(client, vid)["zahlungen"] == []
    assert _daten(client.get(f"/bankumsaetze/{umsatz_id}"))["rest"] == 1200

    payload = {"anteile": [miete, nachzahlung]}
    d = _daten(client.post(pfad, json=payload), 201)
    assert d["status"] == "zugeordnet" and d["rest"] == 0
    assert [(z["ziel"], z["betrag"]) for z in d["zuordnungen"]] == [("mietzahlung", 900), ("nk_nachzahlung", 300)]
    assert client.post(pfad, json=payload).status_code == 409

    konto = _konto(client, vid)
    januar = [(f["typ"], f["offen"]) for f in konto["forderungen"] if f["monat"] == "2025-01-01"]
    assert set(januar) == {("kaltmiete", 0), ("nk_vorauszahlung", 0)}
    abrechnung, = _daten(client.get(f"/betriebskosten/vertraege/{vid}"))
    assert abrechnung["offen"] == 180
    assert [z["betrag"] for z in abrechnung["ausgleiche"]] == [300]

    steuer = _steuer(client, immo, 2025)
    assert steuer["einnahmen_summe"] == 1200
    assert [{k: x[k] for k in ("zeile", "betrag")} for x in steuer["einnahmen"]] == [
        {"zeile": "Mieteinnahmen (Kaltmiete, Stellplätze)", "betrag": 800},
        {"zeile": "Umlagen (Nebenkostenvorauszahlungen)", "betrag": 100},
        {"zeile": "Nachzahlungen aus Betriebskostenabrechnungen", "betrag": 300},
    ]
    journal = _daten(client.get("/buchungen", params={"von": "2025-01-08", "bis": "2025-01-08"}))
    assert [(z["art"], z["betrag"]) for z in journal] == [("miete", 900), ("nk_nachzahlung", 300)]


@pytest.mark.parametrize("beginn,land,ende", [
    (date(2023, 12, 14), "NW", date(2024, 12, 16)),  # Samstag
    (date(2022, 12, 31), "NW", date(2024, 1, 2)),    # Sonntag, gefolgt von Neujahr
    (date(2024, 2, 29), "NW", date(2025, 2, 28)),    # fehlender Kalendertag
    (date(2024, 11, 1), "NW", date(2025, 11, 3)),    # Wochenende und regionaler Feiertag
    (date(2023, 11, 1), "NW", date(2024, 11, 4)),    # regionaler Feiertag am Freitag
    (date(2023, 11, 1), "BE", date(2024, 11, 1)),    # Werktag in Berlin
])
def test_jahresfrist_nach_186_bis_193_bgb(beginn, land, ende):
    assert jahresfrist(beginn, land) == ende


@pytest.mark.parametrize("zugang, erwarteter_status", [("2024-12-16", 200), ("2024-12-17", 422)])
def test_uebernahme_prueft_abrechnungsfrist_bis_zum_naechsten_werktag(client, stamm, zugang, erwarteter_status):
    _, vid = stamm
    a = _daten(client.post(f"/betriebskosten/vertraege/{vid}", json={
        "von": VON, "bis": "2023-12-14",
        "fassung": {"saldo": 200, "zugegangen_am": zugang, "fehlende_belege": "Historische PDF-Dateien fehlen."},
    }), 201)
    assert a["frist_am"] == "2024-12-16"
    antwort = _uebernahme(client, a)
    assert antwort.status_code == erwarteter_status, antwort.text


def test_guthaben_bankstorno_und_wiederzuordnung(client, stamm):
    immo, vid = stamm
    a = _daten(_uebernahme(client, _entwurf(client, vid, -160, zugegangen_am="2025-01-10", faellig_am=None)))
    assert _konto(client, vid)["summen"]["erstattung_offen"] == 160
    a = _ausgleich(client, a, "erstattung", "2025-02-03", 60)
    u, _ = _bankumsatz(client, "2025-02-03", -60)
    z = _daten(_bankzuordnung(client, u, a, "nk_erstattung",
                              vorhandene_zahlung_id=a["ausgleiche"][0]["zahlung_id"]), 201)["zuordnungen"][0]
    assert z["abrechnung_id"] == a["id"]
    assert [(z["art"], z["betrag"]) for z in _konto(client, vid)["zahlungen"]] == [("nk_erstattung", -60)]
    assert _steuer(client, immo, 2025)["einnahmen_summe"] == -60
    assert _steuer(client, immo, 2025)["werbungskosten_summe"] == 0
    journal = _daten(client.get("/buchungen", params={"von": "2025-01-01", "bis": "2025-12-31"}))
    assert [(j["art"], j["betrag"]) for j in journal] == [("nk_erstattung", -60)]
    _daten(client.post(f"/bankzuordnungen/{z['id']}/stornieren", json={"grund": "Bankbezug getrennt"}))
    assert _konto(client, vid)["summen"]["erstattung_offen"] == 100
    a = _daten(client.post(f"/betriebskosten/ausgleiche/{a['ausgleiche'][0]['id']}/stornieren",
                          json={"grund": "Fehleingabe korrigiert"}))
    assert a["offen"] == -160
    assert _steuer(client, immo, 2025)["einnahmen_summe"] == 0
    _daten(_bankzuordnung(client, u, a, "nk_erstattung"), 201)
    assert _konto(client, vid)["summen"]["erstattung_offen"] == 100


def test_ruecklastschrift_bucht_am_tatsaechlichen_tag(client, stamm):
    immo, vid = stamm
    a = _daten(_uebernahme(client, _entwurf(client, vid, 200)))
    u, konto = _bankumsatz(client, "2024-12-30", 200)
    _daten(_bankzuordnung(client, u, a, "nk_nachzahlung"), 201)
    rueck, _ = _bankumsatz(client, "2025-01-02", -200, konto=konto)
    _daten(_bankzuordnung(client, rueck, a, "nk_ruecklastschrift", bezug_umsatz_id=u), 201)
    liste = _daten(client.get(f"/betriebskosten/vertraege/{vid}"))
    assert liste[0]["offen"] == 200
    assert _steuer(client, immo, 2024)["einnahmen_summe"] == 200
    assert _steuer(client, immo, 2025)["einnahmen_summe"] == -200


def test_frist_dokumentrollen_fassungen_und_vorauszahlung(client, stamm):
    _, vid = stamm
    d1, d2, d3 = [_beleg(client, vid, name) for name in ("anschreiben", "abrechnung", "heizkosten")]
    a = _entwurf(client, vid, 200, zugegangen_am="2025-01-02", faellig_am="2025-01-12",
                 anschreiben_id=d1, abrechnung_dokument_id=d2, heizkosten_id=d3, fehlende_belege=None)
    assert "nach der Abrechnungsfrist" in " ".join(a["hinweise"])
    assert _uebernahme(client, a).status_code == 422
    assert client.delete(f"/dokumente/{d3}").status_code == 409
    neu = _daten(client.post(f"/betriebskosten/{a['id']}/fassungen", json={
        "saldo": 200, "zugegangen_am": "2025-01-02", "faellig_am": "2025-01-12",
        "korrekturgrund": "Unterlagen zum Zugang ergänzt", "verspaetungsgrund": "Belegte Ausnahme geprüft",
        "anschreiben_id": d1, "abrechnung_dokument_id": d2, "heizkosten_id": d3,
        "vorschuss_neu": 140, "vorschuss_ab": "2025-02-01", "vorschuss_grund": "Schreiben mit begründetem Kostenansatz",
    }), 201)
    a = _daten(_uebernahme(client, neu))
    a = _daten(client.post(f"/betriebskosten/{a['id']}/vorauszahlung", json={"fassung_id": a["wirksame_fassung_id"]}))
    assert [(f["nummer"], f["heizkosten_id"]) for f in a["fassungen"]] == [(1, d3), (2, d3)]
    assert a["fassungen"][1]["kondition_id"] is not None
    f = next(f for f in _konto(client, vid)["forderungen"] if f["monat"] == "2025-02-01" and f["typ"] == "nk_vorauszahlung")
    assert f["betrag"] == 140


def test_aufrechnung_ohne_geldbewegung(client, stamm):
    immo, vid = stamm
    a = _daten(_uebernahme(client, _entwurf(client, vid, -120)))
    fa = next(f for f in _konto(client, vid)["forderungen"] if f["monat"] == "2025-01-01" and f["typ"] == "kaltmiete")
    beleg = _beleg(client, vid, "aufrechnung")
    a = _ausgleich(client, a, "aufrechnung", "2025-01-07", 120, gegen_forderung_id=fa["id"], beleg_id=beleg,
                   notiz="Aufrechnungserklärung und Gegenforderung geprüft.", aufrechnungslage_am="2025-01-06")
    assert a["offen"] == 0
    assert next(f for f in _konto(client, vid)["forderungen"] if f["id"] == fa["id"])["offen"] == 680
    a = _daten(client.post(f"/betriebskosten/ausgleiche/{a['ausgleiche'][0]['id']}/stornieren",
                          json={"grund": "Aufrechnung irrtümlich erfasst"}))
    assert a["offen"] == -120
    assert next(f for f in _konto(client, vid)["forderungen"] if f["id"] == fa["id"])["offen"] == 800
    assert _steuer(client, immo, 2025)["einnahmen_summe"] == 0


def test_glasfasergrenzen_am_beleg(client, stamm):
    _, vid = stamm
    beleg = _beleg(client, vid, "glasfaser")
    a = _entwurf(client, vid, 72, glasfaser_beleg_id=beleg, glasfaser={
        "betrag_jahr": 72, "betrag_gesamt": 600, "erhebung_von": "2028-01-01", "erhebung_bis": "2037-12-31",
        "errichtet_am": "2028-01-01", "schon_umgelegt": True, "modernisierungserhoehung": True,
    })
    for text in ("60 €", "540 €", "neun Jahre", "Errichtungsdatum", "Modernisierungsmieterhöhung"):
        assert text in " ".join(a["hinweise"])
    assert _uebernahme(client, a).status_code == 422


def test_historischer_zufluss_ohne_erneute_forderung(client, stamm):
    immo, vid = stamm
    a = _entwurf(client, vid, 480, zugegangen_am=None, faellig_am=None, nur_zahlungshistorie=True,
                 pruefvermerk="Nachträgliche Erfassung des nachgewiesenen Eingangs, Zugang nicht belegbar.")
    a = _daten(_uebernahme(client, a))
    assert (a["offen"], a["forderung_id"], a["eingang_buchbar"]) == (0, None, 480)
    assert client.post(f"/betriebskosten/{a['id']}/ausgleiche", json={
        "art": "nachzahlung", "datum": "2025-01-03", "betrag": 180,
    }).status_code == 422
    a = _ausgleich(client, a, "nachzahlung", "2025-01-03", 180, beleg_id=_beleg(client, vid, "altzahlung"))
    assert (a["offen"], a["eingang_buchbar"]) == (0, 300)
    assert next(f for f in _konto(client, vid)["forderungen"] if f["id"] == a["forderung_id"])["offen"] == 0
    assert _steuer(client, immo, 2025)["einnahmen_summe"] == 180


def test_eigentuemer_lesen_nur_vollstaendige_eigentumszeitraeume(client, stamm, db_session):
    from datetime import date

    from app import security
    from app.models import Mietvertrag
    from app.models_auth import BenutzerEigentuemer, Rolle
    from app.models_extensions import Eigentuemer, EigentumsAnteil
    from app.services import benutzer

    _, vid = stamm
    einheit_id = db_session.get(Mietvertrag, vid).einheit_id
    d = _beleg(client, vid, "freigabe", dokument_datum=BIS)
    a = _daten(_uebernahme(client, _entwurf(client, vid, 200, abrechnung_dokument_id=d)))
    freigabe_url = f"/dokumente/{d}/freigabe"
    assert client.post(freigabe_url, json={"von": BIS, "bis": BIS, "grundlage": "Testfreigabe"}).status_code == 422
    freigabe = client.post(freigabe_url, json={"von": VON, "bis": BIS, "grundlage": "Belegzeitraum geprüft"})
    assert freigabe.status_code in (200, 201), freigabe.text
    voller_eigentuemer = Eigentuemer(name="A")
    teil_eigentuemer = Eigentuemer(name="B")
    db_session.add_all([Rolle(schluessel="eigentuemer"), voller_eigentuemer, teil_eigentuemer])
    db_session.flush()
    passwort = "TEST-BK-Passwort-lang-genug"
    passwort_hash = security.password_hash(passwort)
    for person, ab in ((voller_eigentuemer, date(2022, 1, 1)), (teil_eigentuemer, date(2023, 6, 15))):
        db_session.add(EigentumsAnteil(eigentuemer_id=person.id, einheit_id=einheit_id, gueltig_ab=ab,
                                       zaehler=1, nenner=2))
        konto = benutzer.anlegen(db_session, f"TEST-BK-{person.name}", person.name,
                                 rolle="eigentuemer", passwort_hash=passwort_hash)
        db_session.add(BenutzerEigentuemer(benutzer_id=konto.id, eigentuemer_id=person.id, gueltig_ab=date.today()))
    db_session.commit()

    for name, erwartet in (("B", []), ("A", [{"id": a["id"], "von": VON, "bis": BIS,
                                          "umfang": "gesamt", "saldo": 200, "beleg_ids": [d]}])):
        login = _daten(client.post("/auth/login", json={"benutzername": f"TEST-BK-{name}", "passwort": passwort}))
        client.headers["X-Vermetris-CSRF"] = login["csrf_token"]
        assert _daten(client.get("/betriebskosten/eigene", params={"vertrag_id": vid})) == erwartet
        auszug = _daten(client.get(f"/miete/eigene-mietkonten/{vid}"))
        vorauszahlung = next(f for f in auszug["forderungen"] if f["typ"] == "nk_vorauszahlung" and f["von"] == "2023-12-01")
        assert (vorauszahlung["abgeloest"], vorauszahlung["offen"]) == (("100.00", "0.00") if name == "A" else ("0.00", "100.00"))
        assert client.get(f"/dokumente/{d}/datei").status_code == (200 if name == "A" else 404)
        assert client.get(f"/betriebskosten/vertraege/{vid}").status_code == 403
        assert client.post(f"/betriebskosten/{a['id']}/ausgleiche",
                           json={"art": "nachzahlung", "datum": "2025-01-03", "betrag": 100}).status_code == 403


def test_korrigierte_fassung_mit_vorzeichenwechsel_liest_bisherige_zahlung_ein(client, stamm):
    immo, vid = stamm
    a = _daten(_uebernahme(client, _entwurf(client, vid, 200)))
    a = _ausgleich(client, a, "nachzahlung", "2024-12-10", 150)
    fassung = _daten(client.post(f"/betriebskosten/{a['id']}/fassungen", json={
        "saldo": -30, "zugegangen_am": "2025-02-02", "korrekturgrund": "Korrigierte Abrechnung eingegangen",
        "fehlende_belege": "Nachweise werden historisch nachgepflegt",
    }), 201)
    assert fassung["offen"] == 50
    a = _daten(_uebernahme(client, fassung))
    assert a["offen"] == -180
    assert len(a["fassungen"]) == 2
    a = _ausgleich(client, a, "erstattung", "2025-02-07", 180)
    assert a["offen"] == 0
    assert _steuer(client, immo, 2024)["einnahmen_summe"] == 150
    assert _steuer(client, immo, 2025)["einnahmen_summe"] == -180


def test_einheitsnamen_intern_und_extern():
    from types import SimpleNamespace as NS
    from app.services import einheitsnamen

    e = NS(id=3, bezeichnung="ETW3", typ="Wohnung", nummer_im_haus="Whg. 7")
    assert (einheitsnamen.intern(e), einheitsnamen.extern(e)) == ("ETW3", "Whg. 7")
    # Ohne Nummer im Haus erscheint im Schreiben nur der Typ, nie die eigene Nummerierung
    e.nummer_im_haus = " "
    assert einheitsnamen.extern(e) == "Wohnung"
