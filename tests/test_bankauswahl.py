"""Bankbericht und Portfoliobericht für gewählte Einheiten (nur erfundene TEST-Werte)."""
from datetime import date
from decimal import Decimal

import pytest
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Table

from app.services import bankauswahl

JAHR = date.today().year - 1


def _neu(client, pfad, **daten):
    r = client.post(pfad, json=daten)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _texte(teil) -> list[str]:
    if isinstance(teil, str):
        return [teil]
    if isinstance(teil, Table):
        return [t for zeile in teil._cellvalues for zelle in zeile for t in _texte(zelle)]
    if isinstance(teil, (list, tuple)):
        return [t for x in teil for t in _texte(x)]
    if isinstance(teil, KeepTogether):
        return _texte(teil._content)
    return [teil.getPlainText()] if isinstance(teil, Paragraph) else []


@pytest.fixture
def text(monkeypatch):
    """Text eines PDF-Berichts aus seinen Bausteinen (Absätze und Tabellenzellen in Lesereihenfolge)."""
    gelesen: list[str] = []
    bauen = SimpleDocTemplate.build

    def mitlesen(self, story, *args, **kw):
        gelesen[:] = _texte(list(story))
        return bauen(self, story, *args, **kw)

    monkeypatch.setattr(SimpleDocTemplate, "build", mitlesen)

    def lesen(antwort) -> str:
        assert antwort.status_code == 200, antwort.text
        assert antwort.content.startswith(b"%PDF")
        return " ".join(" ".join(gelesen).split())

    return lesen


def _miete(client, einheit, betrag, name, weitere=()):
    mieter = _neu(client, "/miete/mieter", vorname="TEST-Vorname", nachname=f"TEST-Mieter {name}")
    v = _neu(client, "/miete/vertraege", einheit_id=einheit, weitere_einheit_ids=list(weitere), mieter_id=mieter,
             startdatum=f"{JAHR}-01-01", erste_kondition={"kaltmiete": betrag})
    for f in client.get(f"/miete/vertraege/{v}/mietkonto").json()["forderungen"]:
        if f["monat"].startswith(str(JAHR)):
            z = _neu(client, "/miete/zahlungen", mietvertrag_id=v, datum=f["monat"][:8] + "05", betrag=f["betrag"], art="miete")
            client.post(f"/miete/zahlungen/{z}/zuordnungen", json=[{"forderung_id": f["id"], "betrag": f["betrag"]}])


@pytest.fixture
def haus(client):
    """Zwei Käufe im selben Haus; der erste umfasst auch einen Stellplatz auf einem eigenen Grundstück."""
    h = _neu(client, "/immobilien/", name="TEST-Haus", adresse="TEST-Weg 1")
    p = _neu(client, "/immobilien/", name="TEST-Parkplatz", adresse="TEST-Gasse 9")
    a = _neu(client, "/einheiten/", immobilie_id=h, typ="Wohnung", bezeichnung="TEST-A", flaeche=60)
    b = _neu(client, "/einheiten/", immobilie_id=h, typ="Wohnung", bezeichnung="TEST-B", flaeche=40)
    sp = _neu(client, "/einheiten/", immobilie_id=p, typ="Stellplatz", bezeichnung="TEST-SP")
    k1 = _neu(client, "/erwerbe", bezeichnung="TEST-Kauf 1", datum="2021-03-01", kaufpreis=200000, nebenkosten=20000, einheit_ids=[a, sp])
    k2 = _neu(client, "/erwerbe", bezeichnung="TEST-Kauf 2", datum="2022-03-01", kaufpreis=90000, nebenkosten=9000, einheit_ids=[b])
    for e, betrag in ((a, 180000), (sp, 20000)):
        assert client.patch(f"/einheiten/{e}", json={"kaufpreisanteil": betrag}).status_code == 200
    _neu(client, "/finanzierung/darlehen", immobilie_id=h, kreditgeber="TEST-Bank Eins", ursprungsbetrag=100000, restschuld=80000, rate=500, einheit_ids=[a, sp])
    _neu(client, "/finanzierung/darlehen", immobilie_id=h, kreditgeber="TEST-Bank Zwei", ursprungsbetrag=50000, restschuld=40000, rate=300, einheit_ids=[b])
    _miete(client, a, 700, "A", [sp])
    _miete(client, b, 400, "B")
    _neu(client, "/ausgaben", datum=f"{JAHR}-03-01", bezahlt_am=f"{JAHR}-03-01", immobilie_id=h, positionen=[{"kategorie": "verwaltung", "betrag": 500}])
    return dict(h=h, p=p, a=a, b=b, sp=sp, k1=k1, k2=k2)


def test_ein_kauf_ueber_zwei_objekte(client, db_session, haus, text):
    a = bankauswahl.laden(db_session, date.today(), [haus["a"], haus["sp"]])
    [p] = a.positionen
    assert p.name == "TEST-Kauf 1" and (p.kaufpreis, p.nebenkosten) == (Decimal(200000), Decimal(20000))
    assert p.wert == a.wert == Decimal(200000)  # Kaufpreisanteile beider Einheiten, nicht nur der ersten
    assert a.restschuld == Decimal(80000) and a.ltv == Decimal("0.4") and list(a.anteile.values()) == [1]
    k = a.kennzahlen(db_session, [JAHR])[JAHR]
    assert k["einnahmen"] == 8400 and k["bewirtschaftungskosten"] == 300  # 60 von 100 m²

    inhalt = text(client.get("/banktabellen/bericht.pdf", params={"einheit_ids": [haus["a"], haus["sp"]], "je_erwerb": True}))
    for teil in ("2 Einheiten in 2 Objekten", "TEST-Kauf 1", "TEST-Haus, TEST-Parkplatz", "200.000,00 €", "20.000,00 €", "TEST-Bank Eins", "40,0 % (K)",
                 "Gemeinsame Kosten des Hauses sind anteilig nach Wohnfläche enthalten."):
        assert teil in inhalt, teil
    for fremd in ("TEST-B ", "TEST-Bank Zwei", "TEST-Kauf 2", "TEST-Mieter", "¹"):
        assert fremd not in inhalt, fremd


def test_teil_eines_erwerbs_nennt_das_ganze_darlehen_als_fussnote(client, db_session, haus, text):
    a = bankauswahl.laden(db_session, date.today(), [haus["a"]], je_erwerb=False)
    [p] = a.positionen
    assert (p.kaufpreis, p.nebenkosten) == (Decimal(180000), Decimal(18000))
    assert a.restschuld == Decimal(72000) and a.wert == Decimal(180000)
    inhalt = text(client.get("/banktabellen/bericht.pdf", params={"einheit_ids": [haus["a"]]}))
    assert "Anteil 90,0 % am Darlehen über 100.000,00 € ¹" in inhalt
    assert ("¹ TEST-Bank Eins: Das Darlehen über 100.000,00 € (Restschuld 80.000,00 €) finanziert auch 1 Einheit, die nicht zu dieser "
            "Auswahl gehört. Die Beträge stehen anteilig nach Kaufpreisanteil.") in inhalt
    assert "TEST-SP" not in inhalt


def test_ganzes_haus_zeigt_dieselben_zahlen_wie_der_objektbericht(client, db_session, haus, text):
    """Auch mit Bewertung des Hauses und verschiedenen Käufen gelten Summen, Ertrag und Darlehen unverändert."""
    from app.models import Immobilie
    from app.reports import diagramme
    from app.services.finanzierung import beleihung
    from app.services.kennzahlen import objekt_kennzahlen

    client.post("/bewertungen", json={"immobilie_id": haus["h"], "datum": f"{JAHR}-01-01", "methode": "gutachten", "betrag": 333333.33})
    heute = date.today()
    ids = [haus["a"], haus["b"]]
    immo = db_session.get(Immobilie, haus["h"])
    b, k = beleihung(db_session, immo.id, heute), objekt_kennzahlen(db_session, immo, JAHR, heute)
    for je_erwerb, haeuser in ((True, []), (False, []), (False, [immo.id])):
        a = bankauswahl.laden(db_session, heute, ids, haeuser, je_erwerb)
        assert (a.restschuld, a.wert, a.wert_quelle, float(a.ltv)) == (b.restschuld, b.ltv_basis, b.ltv_quelle, pytest.approx(b.ltv))
        neu = a.kennzahlen(db_session, [JAHR])[JAHR]
        for f in ("anschaffungskosten", "soll_kaltmiete", "einnahmen", "bewirtschaftungskosten", "kapitaldienst", "cashflow", "dscr"):
            assert neu[f] == pytest.approx(k[f]), f
        alt, verlauf = (diagramme.daten_restschuld(db_session, *x) for x in (([immo.id], heute), (None, heute, a.anteile)))
        assert [p[1] for p in verlauf["punkte"]] == pytest.approx([p[1] for p in alt["punkte"]])
        assert verlauf["zinsbindungen"] == alt["zinsbindungen"] and verlauf["hinweise"] == alt["hinweise"]
        jahre = a.kennzahlen(db_session, list(range(JAHR - 4, JAHR + 1)))
        assert diagramme.daten_ertrag(db_session, None, JAHR, heute, jahre) == diagramme.daten_ertrag(db_session, immo)
    assert len(bankauswahl.laden(db_session, heute, ids, [immo.id], False).positionen) == 1

    objekt = text(client.get(f"/reports/immobilien/{immo.id}/bank"))
    auswahl = text(client.get("/banktabellen/bericht.pdf", params={"einheit_ids": ids, "haeuser": [immo.id]}))
    ertrag = objekt[objekt.index("Mieterträge und Cashflow"):objekt.index("Kapitaldienstdeckung (DSCR)") + 40]
    assert ertrag in auswahl and "333.333,33 €" in auswahl


def test_fehlende_angaben_bleiben_leer_mit_grund(client, db_session, haus, text):
    client.patch(f"/einheiten/{haus['sp']}", json={"kaufpreisanteil": None})
    client.patch(f"/einheiten/{haus['b']}", json={"flaeche": None})
    a = bankauswahl.laden(db_session, date.today(), [haus["a"]], je_erwerb=False)
    [p] = a.positionen
    assert p.kaufpreis is None and p.nebenkosten is None and "Kaufpreisanteile fehlen" in p.hinweise[0]
    k = a.kennzahlen(db_session, [JAHR])[JAHR]
    assert k["cashflow"] is None and k["dscr"] is None
    inhalt = text(client.get("/banktabellen/bericht.pdf", params={"einheit_ids": [haus["a"]]}))
    assert "Kaufpreisanteile fehlen" in inhalt and "weil Wohnflächen fehlen" in inhalt


def test_ganzer_erwerb_ohne_kaufpreisanteile_nutzt_seinen_kaufpreis(client, db_session):
    h = _neu(client, "/immobilien/", name="TEST-Doppel", adresse="TEST-Weg 2")
    x, y = (_neu(client, "/einheiten/", immobilie_id=h, typ="Wohnung", bezeichnung=n) for n in ("TEST-X", "TEST-Y"))
    _neu(client, "/erwerbe", datum="2023-01-01", kaufpreis=150000, einheit_ids=[x, y])
    a = bankauswahl.laden(db_session, date.today(), [x, y])
    assert a.positionen[0].wert == Decimal(150000) and a.wert_quelle == "kaufpreis"
    assert a.positionen[0].nebenkosten is None


def test_unterschiedliche_eigentuemer_je_einheit(client, db_session, haus):
    from app.models_extensions import Eigentuemer, EigentumsAnteil

    for name, einheit in (("TEST-Person 1", haus["a"]), ("TEST-Person 2", haus["b"])):
        person = Eigentuemer(name=name)
        db_session.add(person)
        db_session.flush()
        db_session.add(EigentumsAnteil(einheit_id=einheit, eigentuemer_id=person.id, zaehler=1, nenner=1, gueltig_ab=date(2021, 1, 1)))
    db_session.commit()
    [p] = bankauswahl.laden(db_session, date.today(), [haus["a"], haus["b"]], [haus["h"]], False).positionen
    assert [n for n, _ in p.eigentuemer] == ["TEST-A", "TEST-B"] and "TEST-Person 2" in p.eigentuemer[1][1]
    [p] = bankauswahl.laden(db_session, date.today(), [haus["a"]]).positionen
    assert [n for n, _ in p.eigentuemer] == [None]


def test_portfoliobericht_als_auszug(client, haus, text):
    ganz = text(client.get("/reports/portfolio/bank"))
    assert "Auszug" not in ganz and "TEST-Bank Zwei" in ganz
    inhalt = text(client.get("/reports/portfolio/bank", params={"einheit_ids": [haus["a"]]}))
    assert "Auszug: 1 von 3 Einheiten des Bestands." in inhalt and "Anteil 90,0 % am Darlehen über 100.000,00 € ¹" in inhalt
    assert "TEST-Bank Zwei" not in inhalt and "TEST-Kauf 2" not in inhalt and "72.000,00 €" in inhalt
    assert "198.000,00 €" in inhalt and "220.000,00 €" not in inhalt  # Anschaffungskosten nur der gewählten Einheit
    # Alle Einheiten ausdrücklich gewählt: dieselben Kennzahlen wie der ganze Bestand
    alle = text(client.get("/reports/portfolio/bank", params={"einheit_ids": [haus["a"], haus["b"], haus["sp"]]}))
    kopf = lambda t: t[t.index("Anschaffungskosten"):t.index("Erwerbe")]  # noqa: E731
    assert kopf(ganz) in alle


def test_vorschlag_mitvermieteter_stellplatz_und_gruppen(client, haus):
    v = client.get("/banktabellen/vorschau", params={"einheit_ids": [haus["a"]]}).json()
    e = {x["id"]: x for x in v["einheiten"]}
    assert e[haus["sp"]]["gemeinsam_vermietet_mit"] == haus["a"] and e[haus["sp"]]["mitvermietet_bei"] is None
    assert e[haus["sp"]]["ausgewaehlt"] is False and (e[haus["a"]]["erwerb_id"], e[haus["a"]]["erwerb"]) == (haus["k1"], "TEST-Kauf 1")
    assert e[haus["a"]]["eigentuemer"] is None


def test_stichtag_und_leere_auswahl(client, haus, text):
    assert client.get("/banktabellen/bericht.pdf", params={"einheit_ids": [999999]}).status_code == 422
    assert client.get("/reports/portfolio/bank", params={"einheit_ids": [999999]}).status_code == 422
    zukunft = {"stichtag": f"{date.today().year + 1}-01-01"}
    assert client.get("/banktabellen/bericht.pdf", params=zukunft).status_code == 422
    assert client.get("/reports/portfolio/bank", params=zukunft).status_code == 422
    r = client.get("/banktabellen/bericht.pdf", params={"stichtag": f"{JAHR}-06-30"})
    assert r.headers["content-disposition"] == f'attachment; filename="bankbericht_{JAHR}-06-30.pdf"'
    assert f"Stand 30.06.{JAHR}" in text(r)
