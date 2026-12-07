"""Bankzuordnung zu Erwerb, Darlehensauszahlung, Bankentgelten und Kapitalertrag (04.12.2026)."""
import json
from decimal import Decimal

import pytest

CSV = """Buchungstag;Betrag;Name;Verwendungszweck;Transaktions-ID
15.01.2026;-10000,00;Verkaufer GmbH;Kaufpreis;T-1
20.01.2026;-6450,00;Finanzamt;Grunderwerbsteuer Bescheid;T-2
25.01.2026;-1500,00;Notar Mueller;Notarrechnung Grundschuld;T-3
28.01.2026;500,00;Notar Mueller;Erstattung Notar;T-4
05.02.2026;100000,00;Kreditbank AG;Darlehensvaluta;T-5
10.02.2026;-9,90;Meine Bank AG;Kontofuehrung Januar;T-6
12.02.2026;-12,00;Meine Bank AG;Sollzinsen Dispo;T-7
14.02.2026;35,50;Meine Bank AG;Habenzinsen;T-8
16.01.2026;-100000,00;Verkaufer GmbH;Kaufpreis;T-11
"""


@pytest.fixture()
def stamm(client):
    immo = client.post("/immobilien/", json={"name": "Bankhaus", "adresse": "Weg 9", "bundesland": "NW"}).json()["id"]
    einheit = client.post("/einheiten/", json={"immobilie_id": immo, "typ": "Wohnung", "bezeichnung": "WE 1"}).json()["id"]
    return {"immobilie_id": immo, "einheit_id": einheit}


@pytest.fixture()
def erwerb(client, stamm):
    r = client.post("/erwerbe", json={
        "bezeichnung": "Kauf Bankhaus", "datum": "2026-01-10", "vertragsdatum": "2025-12-15", "art": "kauf",
        "kaufpreis": 100000, "einheit_ids": [stamm["einheit_id"]],
        "nebenkosten_positionen": [
            {"art": "grunderwerbsteuer", "betrag": 6500, "status": "schaetzung", "traeger": "kaeufer", "steuer": "anschaffung"},
            {"art": "notar_grundschuld", "betrag": 1500, "status": "rechnung", "traeger": "kaeufer", "steuer": "finanzierung"},
        ],
    })
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture()
def umsaetze(client):
    k = client.post("/bankkonten", json={"name": "Geschaeftskonto", "bank": "Meine Bank AG"}).json()["id"]
    files = {"datei": ("a.csv", CSV.encode(), "text/csv")}
    profil = client.post("/bankimporte/vorschau", data={"bankkonto_id": str(k)}, files=files).json()["profil"]
    assert client.post("/bankimporte", data={"bankkonto_id": str(k), "profil": json.dumps(profil)}, files=files).status_code == 201
    return {u["bank_id"]: u["id"] for u in client.get("/bankumsaetze", params={"bankkonto_id": k}).json()}


def _zuordnen(client, umsatz, *anteile):
    return client.post(f"/bankumsaetze/{umsatz}/zuordnungen", json={"anteile": list(anteile)})


def _position(client, erwerb_id, art):
    return next(p for p in client.get(f"/erwerbe/{erwerb_id}").json()["nebenkosten_positionen"] if p["art"] == art)


def test_erwerb_kaufpreis_und_position_voll_teilweise_erstattung(client, stamm, erwerb, umsaetze):
    # Kaufpreis voll
    d = _zuordnen(client, umsaetze["T-1"], {"ziel": "erwerb", "erwerb_id": erwerb["id"], "erwerb_kaufpreis": True}).json()
    assert d["status"] == "zugeordnet" and d["zuordnungen"][0]["erwerb_id"] == erwerb["id"]
    e = client.get(f"/erwerbe/{erwerb['id']}").json()
    assert e["kaufpreis_bank_gezahlt"] == 10000 and len(e["kaufpreis_bank_zuordnungen"]) == 1
    # Pflichtfelder: weder noch / beides -> 422
    assert _zuordnen(client, umsaetze["T-2"], {"ziel": "erwerb", "erwerb_id": erwerb["id"]}).status_code == 422
    assert _zuordnen(client, umsaetze["T-2"], {"ziel": "erwerb", "erwerb_id": erwerb["id"], "erwerb_kaufpreis": True,
                                               "erwerb_nebenkosten_id": _position(client, erwerb["id"], "grunderwerbsteuer")["id"]}).status_code == 422
    # Position teilweise (6.450 von 6.500 Schaetzung, ohne Uebernehmen)
    nk = _position(client, erwerb["id"], "grunderwerbsteuer")
    d = _zuordnen(client, umsaetze["T-2"], {"ziel": "erwerb", "erwerb_id": erwerb["id"], "erwerb_nebenkosten_id": nk["id"]}).json()
    assert d["status"] == "zugeordnet"
    p = _position(client, erwerb["id"], "grunderwerbsteuer")
    assert p["bank_bezahlt"] == 6450 and p["bezahlt_am"] is None  # nicht voll gedeckt
    # Erstattung (Eingang) reduziert die Summe
    _zuordnen(client, umsaetze["T-4"], {"ziel": "erwerb", "erwerb_id": erwerb["id"], "erwerb_nebenkosten_id": nk["id"]})
    p = _position(client, erwerb["id"], "grunderwerbsteuer")
    assert p["bank_bezahlt"] == 5950


def test_erwerb_position_bezahlt_am_setzen_und_storno_zurueck(client, stamm, erwerb, umsaetze):
    nk = _position(client, erwerb["id"], "notar_grundschuld")  # 1.500, Rechnung
    _zuordnen(client, umsaetze["T-3"], {"ziel": "erwerb", "erwerb_id": erwerb["id"], "erwerb_nebenkosten_id": nk["id"]})
    p = _position(client, erwerb["id"], "notar_grundschuld")
    assert p["bank_bezahlt"] == 1500 and p["bezahlt_am"] == "2026-01-25"
    z = client.get(f"/bankumsaetze/{umsaetze['T-3']}").json()["zuordnungen"][0]
    s = client.post(f"/bankzuordnungen/{z['id']}/stornieren", json={"grund": "falsch"}).json()
    assert s["zuordnungen"][0]["status"] == "storniert"
    p = _position(client, erwerb["id"], "notar_grundschuld")
    assert p["bezahlt_am"] is None and p["bank_bezahlt"] == 0


def test_schaetzung_uebernehmen_nur_mit_checkbox(client, stamm, erwerb, umsaetze):
    nk = _position(client, erwerb["id"], "grunderwerbsteuer")  # Schaetzung 6.500
    # Ohne Checkbox bleibt der Betrag eine Schaetzung
    _zuordnen(client, umsaetze["T-2"], {"ziel": "erwerb", "erwerb_id": erwerb["id"], "erwerb_nebenkosten_id": nk["id"]})
    p = _position(client, erwerb["id"], "grunderwerbsteuer")
    assert p["status"] == "schaetzung" and p["betrag"] == 6500 and p["bezahlt_am"] is None
    z = client.get(f"/bankumsaetze/{umsaetze['T-2']}").json()["zuordnungen"][0]
    client.post(f"/bankzuordnungen/{z['id']}/stornieren", json={"grund": "neu zuordnen"})
    # Mit Checkbox: Betrag laut Bank uebernommen, Status Rechnung, bezahlt_am gesetzt
    _zuordnen(client, umsaetze["T-2"], {"ziel": "erwerb", "erwerb_id": erwerb["id"], "erwerb_nebenkosten_id": nk["id"],
                                        "erwerb_betrag_uebernehmen": True})
    p = _position(client, erwerb["id"], "grunderwerbsteuer")
    assert p["status"] == "rechnung" and p["betrag"] == 6450 and p["bezahlt_am"] == "2026-01-20"
    audit = client.get("/audit/ereignisse", params={"quelle": "erwerb_nebenkosten", "quelle_id": nk["id"]}).json()
    assert audit and "AfA-Bemessungsgrundlage" in audit[0]["begruendung"]


def test_loeschen_mit_aktiver_bankzuordnung_409(client, stamm, erwerb, umsaetze):
    nk = _position(client, erwerb["id"], "grunderwerbsteuer")
    _zuordnen(client, umsaetze["T-2"], {"ziel": "erwerb", "erwerb_id": erwerb["id"], "erwerb_nebenkosten_id": nk["id"]})
    # Position ueber positionen_abgleichen entfernen -> 409
    r = client.patch(f"/erwerbe/{erwerb['id']}", json={"nebenkosten_positionen": [
        {"id": _position(client, erwerb["id"], "notar_grundschuld")["id"], "art": "notar_grundschuld", "betrag": 1500,
         "status": "rechnung", "traeger": "kaeufer", "steuer": "finanzierung"}]})
    assert r.status_code == 409 and "Bankzuordnung stornieren" in r.json()["detail"]
    # Erwerb loeschen -> 409 (Einheiten primeroehlen, daher ohne Einheiten testen wir loeschen_verhindern direkt)
    z = client.get(f"/bankumsaetze/{umsaetze['T-2']}").json()["zuordnungen"][0]
    client.post(f"/bankzuordnungen/{z['id']}/stornieren", json={"grund": "ok"})
    # Jetzt darf die Position entfernt werden
    r = client.patch(f"/erwerbe/{erwerb['id']}", json={"nebenkosten_positionen": [
        {"id": _position(client, erwerb["id"], "notar_grundschuld")["id"], "art": "notar_grundschuld", "betrag": 1500,
         "status": "rechnung", "traeger": "kaeufer", "steuer": "finanzierung"}]})
    assert r.status_code == 200, r.text


def test_darlehen_auszahlung_ohne_planaenderung(client, stamm, erwerb, umsaetze):
    d = client.post("/finanzierung/darlehen", json={"immobilie_id": stamm["immobilie_id"], "kreditgeber": "Kreditbank AG",
                                                    "ursprungsbetrag": 100000, "erwerb_id": erwerb["id"]}).json()
    auszahlungen_vorher = client.get(f"/finanzierung/darlehen/{d['id']}/auszahlungen").json()
    r = _zuordnen(client, umsaetze["T-5"], {"ziel": "darlehen_auszahlung", "darlehen_id": d["id"]})
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "zugeordnet"
    assert client.get(f"/finanzierung/darlehen/{d['id']}/auszahlungen").json() == auszahlungen_vorher  # Plan unveraendert
    detail = client.get(f"/finanzierung/darlehen/{d['id']}").json()
    assert detail["ausgezahlt_laut_bank"] == 100000 and len(detail["auszahlungen_laut_bank"]) == 1
    # ohne darlehen_id -> 422
    assert _zuordnen(client, umsaetze["T-8"], {"ziel": "darlehen_auszahlung"}).status_code == 422


def test_vorschlaege_erwerb_und_darlehen_nie_sicher(client, stamm, erwerb, umsaetze):
    v = client.get(f"/bankumsaetze/{umsaetze['T-3']}/vorschlaege").json()
    v_erwerb = next(x for x in v if x["ziel"] == "erwerb")
    assert v_erwerb["erwerb_id"] == erwerb["id"] and v_erwerb["erwerb_nebenkosten_id"] == _position(client, erwerb["id"], "notar_grundschuld")["id"]
    assert v_erwerb["sicher"] is False
    assert any("Notar" in g for g in v_erwerb["gruende"])
    v = client.get(f"/bankumsaetze/{umsaetze['T-11']}/vorschlaege").json()
    v_kp = next(x for x in v if x["ziel"] == "erwerb")
    assert v_kp["erwerb_kaufpreis"] is True and v_kp["sicher"] is False
    d = client.post("/finanzierung/darlehen", json={"immobilie_id": stamm["immobilie_id"], "kreditgeber": "Kreditbank AG",
                                                    "ursprungsbetrag": 100000}).json()
    v = client.get(f"/bankumsaetze/{umsaetze['T-5']}/vorschlaege").json()
    v_darlehen = next(x for x in v if x["ziel"] == "darlehen_auszahlung")
    assert v_darlehen["darlehen_id"] == d["id"] and v_darlehen["sicher"] is False


def test_bankentgelt_eine_einheit_storno_kategorie(client, stamm, umsaetze):
    # Konto mit einer Einheit verknüpfen
    konto = client.get("/bankkonten").json()[0]
    r = client.patch(f"/bankkonten/{konto['id']}", json={"einheit_ids": [stamm["einheit_id"]]})
    assert r.status_code == 200 and r.json()["einheit_ids"] == [stamm["einheit_id"]]
    assert r.json()["entgelt_grundlage"] == "gleich"
    assert r.json()["einheiten"] == [{"id": stamm["einheit_id"], "name": "WE 1", "objektname": "Bankhaus"}]
    # Kontofuehrung: eine bezahlte Ausgabe mit Kategorie kontofuehrung
    d = _zuordnen(client, umsaetze["T-6"], {"ziel": "bankentgelt", "bankentgelt_art": "kontofuehrung"})
    assert d.status_code == 201, d.text
    z = d.json()["zuordnungen"][0]
    assert z["bankentgelt_art"] == "kontofuehrung" and z["ausgabe_erstellt"] is True
    a = client.get(f"/ausgaben/{z['ausgabe_id']}").json()
    assert a["bezahlt_am"] == "2026-02-10" and a["positionen"][0]["kategorie"] == "kontofuehrung" and a["summe"] == 9.9
    assert a["lieferant"] == "Meine Bank AG"
    assert (a["immobilie_id"], a["einheit_id"], a["gruppe_id"]) == (stamm["immobilie_id"], stamm["einheit_id"], None)
    # Storno entfernt die Ausgabe
    client.post(f"/bankzuordnungen/{z['id']}/stornieren", json={"grund": "doppelt"})
    assert client.get(f"/ausgaben/{z['ausgabe_id']}").status_code == 404
    # Sollzinsen landen in der Grundkategorie Schuldzinsen
    d = _zuordnen(client, umsaetze["T-7"], {"ziel": "bankentgelt", "bankentgelt_art": "sollzinsen"}).json()
    a = client.get(f"/ausgaben/{d['zuordnungen'][0]['ausgabe_id']}").json()
    assert a["positionen"][0]["kategorie"] == "schuldzinsen"
    # Kapitalertrag: reine Einordnung ohne Buchung
    anzahl = len(client.get("/ausgaben").json())
    d = _zuordnen(client, umsaetze["T-8"], {"ziel": "kapitalertrag"}).json()
    assert d["status"] == "zugeordnet" and len(client.get("/ausgaben").json()) == anzahl


@pytest.mark.parametrize(("grundlage", "quote", "betraege", "anderes_objekt"), [
    ("gleich", (50, 50), ("4.96", "4.95"), False),
    ("flaeche", (25, 75), ("2.48", "7.43"), False),
    ("mea", (40, 60), ("3.96", "5.95"), True),
    ("gleich", (50, 50), ("0.01", "0.00"), False),
])
def test_bankentgelt_gruppe_je_einheit_centgenau(client, stamm, umsaetze, grundlage, quote, betraege, anderes_objekt):
    objekt1, e1 = stamm["immobilie_id"], stamm["einheit_id"]
    objekt2 = objekt1
    if anderes_objekt:
        objekt2 = client.post("/immobilien/", json={"name": "Zweites Haus", "adresse": "Weg 10"}).json()["id"]
    assert client.patch(f"/einheiten/{e1}", json={"flaeche": 50, "mea_zaehler": 20, "mea_nenner": 100}).status_code == 200
    e2 = client.post("/einheiten/", json={
        "immobilie_id": objekt2, "typ": "Wohnung", "bezeichnung": "WE 2", "flaeche": 150,
        "mea_zaehler": 15, "mea_nenner": 50,
    }).json()["id"]
    konto = client.get("/bankkonten").json()[0]
    assert client.patch(f"/bankkonten/{konto['id']}", json={
        "einheit_ids": [e2, e1], "entgelt_grundlage": grundlage,
    }).status_code == 200

    gesamt = sum(map(Decimal, betraege))
    antwort = _zuordnen(client, umsaetze["T-7"], {"ziel": "bankentgelt", "bankentgelt_art": "sollzinsen", "betrag": float(gesamt)})
    assert antwort.status_code == 201, antwort.text
    d = antwort.json()
    assert Decimal(str(d["rest"])) == 12 - gesamt
    assert len(d["zuordnungen"]) == 2
    assert len({z["gruppenbuchung"] for z in d["zuordnungen"]}) == 1
    ausgaben = [client.get(f"/ausgaben/{z['ausgabe_id']}").json() for z in d["zuordnungen"]]
    assert [(a["immobilie_id"], a["einheit_id"]) for a in ausgaben] == [(objekt1, e1), (objekt2, e2)]
    assert [Decimal(str(a["summe"])) for a in ausgaben] == list(map(Decimal, betraege))
    assert all(a["bezahlt_am"] == "2026-02-12" and a["positionen"][0]["kategorie"] == "schuldzinsen" for a in ausgaben)

    gruppe_id = ausgaben[0]["gruppe_id"]
    uebersicht, = client.get("/ausgabengruppen").json()
    assert (uebersicht["id"], uebersicht["einheiten_anzahl"], Decimal(uebersicht["bankrest"])) == (gruppe_id, 2, 0)
    gruppe = client.get(f"/ausgabengruppen/{gruppe_id}").json()
    assert gruppe["grundlage"] == grundlage and gruppe["bezeichnung"] == "Bankentgelt sollzinsen · 12.02.2026"
    assert Decimal(gruppe["gesamtbetrag"]) == gesamt
    assert [t["einheit_id"] for t in gruppe["teile"]] == [e1, e2]
    assert [Decimal(t["quote"]) for t in gruppe["teile"]] == list(quote)
    assert [Decimal(t["betrag"]) for t in gruppe["teile"]] == list(map(Decimal, betraege))

    storno = client.post(f"/bankzuordnungen/{d['zuordnungen'][0]['id']}/stornieren", json={"grund": "Neue Aufteilung"})
    assert storno.status_code == 200, storno.text
    assert storno.json()["status"] == "offen"
    assert client.get("/ausgabengruppen").json() == []
    assert client.get(f"/ausgabengruppen/{gruppe_id}").status_code == 404
    assert all(client.get(f"/ausgaben/{a['id']}").status_code == 404 for a in ausgaben)


def test_bankentgelt_braucht_einheiten_und_verwendet_auswahl_vor_kontovorgabe(client, stamm, umsaetze):
    ziel = {"ziel": "bankentgelt", "bankentgelt_art": "kontofuehrung"}
    antwort = _zuordnen(client, umsaetze["T-6"], ziel)
    assert antwort.status_code == 422
    assert antwort.json()["detail"] == "Bankentgelt: bitte Einheit(en) wählen oder am Konto hinterlegen."
    e1 = stamm["einheit_id"]
    antwort = _zuordnen(client, umsaetze["T-6"], {**ziel, "einheit_ids": [e1], "bankentgelt_einheiten_merken": True})
    assert antwort.status_code == 201, antwort.text
    konto, = client.get("/bankkonten").json()
    assert konto["einheit_ids"] == [e1]

    e2 = client.post("/einheiten/", json={
        "immobilie_id": stamm["immobilie_id"], "typ": "Wohnung", "bezeichnung": "WE 2",
    }).json()["id"]
    antwort = _zuordnen(client, umsaetze["T-7"], {**ziel, "einheit_ids": [e2]})
    ausgabe = client.get(f"/ausgaben/{antwort.json()['zuordnungen'][0]['ausgabe_id']}").json()
    assert ausgabe["einheit_id"] == e2
    assert client.get("/bankkonten").json()[0]["einheit_ids"] == [e1]


@pytest.mark.parametrize(("grundlage", "fehlend"), [("flaeche", "Fläche"), ("mea", "MEA")])
def test_bankentgelt_fehlender_wert_nennt_einheit(client, stamm, umsaetze, grundlage, fehlend):
    e1 = stamm["einheit_id"]
    client.patch(f"/einheiten/{e1}", json={"flaeche": 50, "mea_zaehler": 20, "mea_nenner": 100})
    e2 = client.post("/einheiten/", json={
        "immobilie_id": stamm["immobilie_id"], "typ": "Wohnung", "bezeichnung": "WE ohne Aufteilungswert",
    }).json()["id"]
    konto, = client.get("/bankkonten").json()
    client.patch(f"/bankkonten/{konto['id']}", json={"entgelt_grundlage": grundlage})
    antwort = _zuordnen(client, umsaetze["T-6"], {
        "ziel": "bankentgelt", "bankentgelt_art": "kontofuehrung", "einheit_ids": [e1, e2], "bankentgelt_einheiten_merken": True,
    })
    assert antwort.status_code == 422
    assert "WE ohne Aufteilungswert" in antwort.json()["detail"] and fehlend in antwort.json()["detail"]
    assert client.get("/ausgaben").json() == []
    assert client.get("/ausgabengruppen").json() == []
    assert client.get("/bankkonten").json()[0]["einheit_ids"] == []


def test_bankentgelt_hinweis_zum_eigentum_am_buchungstag(client, stamm, umsaetze):
    e1 = stamm["einheit_id"]
    inhaber = client.post("/eigentum/eigentuemer", json={"name": "Kontoinhaber"}).json()["id"]
    assert client.post("/eigentum/anteile", json={
        "einheit_ids": [e1], "eigentuemer_id": inhaber, "anteil": "1", "gueltig_ab": "2026-02-11",
    }).status_code == 201
    konto, = client.get("/bankkonten").json()
    konto = client.patch(f"/bankkonten/{konto['id']}", json={"inhaber_ids": [inhaber], "einheit_ids": [e1]}).json()
    assert konto["entgelt_hinweise"] == []
    url = f"/bankkonten/{konto['id']}/entgelt-hinweise"
    warnung = "Einheit WE 1 gehört nicht den Kontoinhabern – bitte prüfen."
    assert client.get(url, params={"einheit_ids": [e1], "stichtag": "2026-02-10"}).json() == [warnung]
    assert client.get(url, params={"einheit_ids": [e1], "stichtag": "2026-02-11"}).json() == []
    assert _zuordnen(client, umsaetze["T-6"], {"ziel": "bankentgelt", "bankentgelt_art": "kontofuehrung"}).status_code == 201


def test_bankentgelt_sicher_erst_ab_zwei_vorgaengern(client, stamm, umsaetze):
    konto, = client.get("/bankkonten").json()
    e2 = client.post("/einheiten/", json={
        "immobilie_id": stamm["immobilie_id"], "typ": "Wohnung", "bezeichnung": "WE 2",
    }).json()["id"]
    ids = [stamm["einheit_id"], e2]
    client.patch(f"/bankkonten/{konto['id']}", json={"einheit_ids": ids})
    # Erster Entgelt-Umsatz: Vorschlag nicht sicher
    v = client.get(f"/bankumsaetze/{umsaetze['T-6']}/vorschlaege").json()
    assert next(x for x in v if x["ziel"] == "bankentgelt")["sicher"] is False
    _zuordnen(client, umsaetze["T-6"], {"ziel": "bankentgelt", "bankentgelt_art": "kontofuehrung"})
    # Zweiter Entgelt-Umsatz (gleicher Kontoauszug hat nur einen; wir pruefen die Sammellogik ueber einen weiteren Umsatz)
    # -> wir legen einen weiteren Umsatz an und pruefen nach der zweiten best. Zuordnung
    files = {"datei": ("b.csv", "Buchungstag;Betrag;Name;Verwendungszweck;Transaktions-ID\n11.03.2026;-9,90;Meine Bank AG;Kontofuehrung Februar;T-9\n"
                             "12.03.2026;-9,90;Meine Bank AG;Kontofuehrung Maerz;T-10\n".encode(), "text/csv")}
    profil = client.post("/bankimporte/vorschau", data={"bankkonto_id": str(konto["id"])}, files=files).json()["profil"]
    client.post("/bankimporte", data={"bankkonto_id": str(konto["id"]), "profil": json.dumps(profil)}, files=files)
    ums = {u["bank_id"]: u["id"] for u in client.get("/bankumsaetze", params={"bankkonto_id": konto["id"]}).json()}
    v = client.get(f"/bankumsaetze/{ums['T-9']}/vorschlaege").json()
    v_entgelt, = [x for x in v if x["ziel"] == "bankentgelt"]
    assert v_entgelt["sicher"] is False  # Die zwei Teilausgaben stammen aus einem Umsatz.
    assert v_entgelt["einheit_ids"] == ids
    assert len(v_entgelt["anteile"]) == 1
    assert v_entgelt["anteile"][0]["einheit_ids"] == ids
    assert v_entgelt["anteile"][0]["betrag"] == 9.9
    assert any("gleicher Betrag" in grund for grund in v_entgelt["gruende"])
    _zuordnen(client, ums["T-9"], {"ziel": "bankentgelt", "bankentgelt_art": "kontofuehrung"})
    v = client.get(f"/bankumsaetze/{ums['T-10']}/vorschlaege").json()
    assert next(x for x in v if x["ziel"] == "bankentgelt")["sicher"] is True  # 2 Vorgaenger
    sammel = client.get("/bankumsaetze/sammelvorschlaege", params={"bankkonto_id": konto["id"]}).json()
    eintrag = next(e for e in sammel if e["umsatz"]["id"] == ums["T-10"])
    assert eintrag["vorschlag"]["einheit_ids"] == ids
    client.patch(f"/bankkonten/{konto['id']}", json={"einheit_ids": [e2]})
    antwort = client.post("/bankumsaetze/sammelvorschlaege/uebernehmen", json=[
        {"umsatz_id": ums["T-10"], "vorschlag_hash": eintrag["vorschlag_hash"]},
    ])
    assert antwort.status_code == 200, antwort.text
    assert antwort.json()["ergebnisse"][0]["ergebnis"] == "veraltet"



def test_steuer_anlage_v_finanzierungskosten_im_zahlungsjahr(client, stamm, erwerb, umsaetze):
    # Notar Grundschuld (finanzierung) wird bezahlt; Makler (sofort) bleibt ohne Zahlungsdatum
    client.patch(f"/erwerbe/{erwerb['id']}", json={"nebenkosten_positionen": [
        {"id": _position(client, erwerb["id"], "grunderwerbsteuer")["id"], "art": "grunderwerbsteuer", "betrag": 6500,
         "status": "schaetzung", "traeger": "kaeufer", "steuer": "anschaffung"},
        {"id": _position(client, erwerb["id"], "notar_grundschuld")["id"], "art": "notar_grundschuld", "betrag": 1500,
         "status": "rechnung", "traeger": "kaeufer", "steuer": "finanzierung"},
        {"art": "makler", "betrag": 3000, "status": "rechnung", "traeger": "kaeufer", "steuer": "sofort"},
    ]})
    nk = _position(client, erwerb["id"], "notar_grundschuld")
    _zuordnen(client, umsaetze["T-3"], {"ziel": "erwerb", "erwerb_id": erwerb["id"], "erwerb_nebenkosten_id": nk["id"]})
    a = client.get("/steuer/aufstellung", params={"immobilie_id": stamm["immobilie_id"], "jahr": 2026}).json()
    zeilen = {p["zeile"]: p["betrag"] for g in a["werbungskosten"] for p in g["posten"]}
    assert zeilen.get("Finanzierungs- und sofort abziehbare Kosten aus dem Erwerb") == 1500
    assert any("Doppelerfassung" in h for h in a["hinweise"])
    # Grunderwerbsteuer (anschaffung) nicht doppelt als Werbungskosten
    assert "Grunderwerbsteuer" not in zeilen
    # B3a: Hinweis "ohne Zahlungsdatum" nur im Jahr des Vertragsdatums (2025), nicht in anderen Jahren
    a = client.get("/steuer/aufstellung", params={"immobilie_id": stamm["immobilie_id"], "jahr": 2025}).json()
    assert any("ohne Zahlungsdatum" in h for h in a["hinweise"])
    for jahr in (2026, 2027):
        a = client.get("/steuer/aufstellung", params={"immobilie_id": stamm["immobilie_id"], "jahr": jahr}).json()
        assert not any("ohne Zahlungsdatum" in h for h in a["hinweise"])
    # B3b: Doppelerfassungs-Hinweis nur in Jahren mit tatsaechlichem Ansatz (2026), nicht 2027
    a = client.get("/steuer/aufstellung", params={"immobilie_id": stamm["immobilie_id"], "jahr": 2027}).json()
    assert not any("Doppelerfassung" in h for h in a["hinweise"])


def test_b2_sicher_nur_bei_gleichem_muster(client, stamm, umsaetze):
    """'sicher' zaehlt nur gleiche Gegenseite + gleiches Stichwort, und nur ohne/eigene Bank."""
    konto = client.get("/bankkonten").json()[0]
    client.patch(f"/bankkonten/{konto['id']}", json={"einheit_ids": [stamm["einheit_id"]]})
    # Zwei Konto fuehrungs-Umsaetze OHNE Gegenseite (gleiche Bank)
    for zeile in ("10.03.2026;-9,90;;Kontofuehrung Maerz;T-20\n", "10.04.2026;-9,90;;Kontofuehrung April;T-21\n"):
        csv = "Buchungstag;Betrag;Name;Verwendungszweck;Transaktions-ID\n" + zeile
        files = {"datei": ("b.csv", csv.encode(), "text/csv")}
        profil = client.post("/bankimporte/vorschau", data={"bankkonto_id": str(konto["id"])}, files=files).json()["profil"]
        assert client.post("/bankimporte", data={"bankkonto_id": str(konto["id"]), "profil": json.dumps(profil)}, files=files).status_code == 201
    ums = {u["bank_id"]: u["id"] for u in client.get("/bankumsaetze", params={"bankkonto_id": konto["id"]}).json()}
    for tid in ("T-20", "T-21"):
        assert _zuordnen(client, ums[tid], {"ziel": "bankentgelt", "bankentgelt_art": "kontofuehrung"}).status_code == 201
    # "Entgelt Hausverwaltung" MIT Gegenseite: Vorschlag ja, aber nie 'sicher'
    csv = ("Buchungstag;Betrag;Name;Verwendungszweck;Transaktions-ID\n"
           "11.05.2026;-50,00;Hausverwaltung XY;Entgelt Hausverwaltung;T-22\n")
    files = {"datei": ("c.csv", csv.encode(), "text/csv")}
    profil = client.post("/bankimporte/vorschau", data={"bankkonto_id": str(konto["id"])}, files=files).json()["profil"]
    client.post("/bankimporte", data={"bankkonto_id": str(konto["id"]), "profil": json.dumps(profil)}, files=files)
    ums = {u["bank_id"]: u["id"] for u in client.get("/bankumsaetze", params={"bankkonto_id": konto["id"]}).json()}
    v = client.get(f"/bankumsaetze/{ums['T-22']}/vorschlaege").json()
    v_entgelt = [x for x in v if x["ziel"] == "bankentgelt"]
    assert v_entgelt and v_entgelt[0]["sicher"] is False
    # Dritter gleichartiger Umsatz ohne Gegenseite: 'sicher'
    csv = ("Buchungstag;Betrag;Name;Verwendungszweck;Transaktions-ID\n"
           "10.05.2026;-9,90;;Kontofuehrung Mai;T-23\n")
    files = {"datei": ("d.csv", csv.encode(), "text/csv")}
    profil = client.post("/bankimporte/vorschau", data={"bankkonto_id": str(konto["id"])}, files=files).json()["profil"]
    client.post("/bankimporte", data={"bankkonto_id": str(konto["id"]), "profil": json.dumps(profil)}, files=files)
    ums = {u["bank_id"]: u["id"] for u in client.get("/bankumsaetze", params={"bankkonto_id": konto["id"]}).json()}
    v = client.get(f"/bankumsaetze/{ums['T-23']}/vorschlaege").json()
    assert next(x for x in v if x["ziel"] == "bankentgelt")["sicher"] is True


def test_b3c_erwerb_ohne_kaufpreisanteile_hinweis(client, stamm, erwerb, umsaetze):
    """Mehrere Objekte ohne Kaufpreisanteile -> Finanzierungskosten fallen nicht stillschweigend weg."""
    immo2 = client.post("/immobilien/", json={"name": "Zweites Haus", "adresse": "Weg 10", "bundesland": "NW"}).json()["id"]
    e2 = client.post("/einheiten/", json={"immobilie_id": immo2, "typ": "Wohnung", "bezeichnung": "WE 2"}).json()["id"]
    client.patch(f"/erwerbe/{erwerb['id']}", json={"einheit_ids": [stamm["einheit_id"], e2]})
    nk = _position(client, erwerb["id"], "notar_grundschuld")
    _zuordnen(client, umsaetze["T-3"], {"ziel": "erwerb", "erwerb_id": erwerb["id"], "erwerb_nebenkosten_id": nk["id"]})
    a = client.get("/steuer/aufstellung", params={"immobilie_id": stamm["immobilie_id"], "jahr": 2026}).json()
    assert any("nicht aufgeteilt" in h for h in a["hinweise"])
    zeilen = {p["zeile"]: p["betrag"] for g in a["werbungskosten"] for p in g["posten"]}
    assert "Finanzierungs- und sofort abziehbare Kosten aus dem Erwerb" not in zeilen


def test_b3d_doppelerfassung_mit_geldbeschaffung(client, stamm, erwerb, umsaetze):
    """Geldbeschaffungskosten als Ausgabe UND Finanzierungskosten aus dem Erwerb im selben Jahr -> Hinweis."""
    nk = _position(client, erwerb["id"], "notar_grundschuld")
    _zuordnen(client, umsaetze["T-3"], {"ziel": "erwerb", "erwerb_id": erwerb["id"], "erwerb_nebenkosten_id": nk["id"]})
    client.post("/ausgaben", json={"datum": "2026-01-30", "bezahlt_am": "2026-01-30", "lieferant": "Bank",
                                   "immobilie_id": stamm["immobilie_id"],
                                   "positionen": [{"kategorie": "geldbeschaffung", "betrag": 1500}]})
    a = client.get("/steuer/aufstellung", params={"immobilie_id": stamm["immobilie_id"], "jahr": 2026}).json()
    assert any("doppelt erfasst" in h for h in a["hinweise"])
