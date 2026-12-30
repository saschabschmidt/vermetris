"""ZIP-Paket für die Bank (nur erfundene TEST-Werte)."""
import io
import zipfile
from datetime import date
from types import SimpleNamespace as NS

import pytest

from app.models import Massnahme
from app.models_extensions import AuditEreignis, Dokument
from tests.test_bankcheckliste import STICHTAG, _datei, _neu, ablage, weg  # noqa: F401 - Fixtures

PFAD = "/bankunterlagen/paket"


def _inhalt(client, **params):
    r = client.get(PFAD, params={"stichtag": STICHTAG, **params})
    assert r.status_code == 200, r.text
    return r.json()


def _paket(client, dateien, **daten):
    r = client.post(PFAD, json={"stichtag": STICHTAG, "dateien": dateien, **daten})
    assert r.status_code == 200, r.text
    assert r.headers["content-disposition"] == f'attachment; filename="unterlagen_bank_{STICHTAG}.zip"'
    return zipfile.ZipFile(io.BytesIO(r.content))


@pytest.fixture
def dokumente(client, weg):  # noqa: F811
    return NS(grundbuch=_datei(client, "erwerb", weg.kauf, "grundbuch", "2026-05-02"), alt=_datei(client, "immobilie", weg.haus, "gebaeudeversicherung", "2024-01-01"),
              vertrag=_datei(client, "mietvertrag", weg.vertrag, "mietvertrag", "2025-01-01"), kauf=_datei(client, "erwerb", weg.kauf, "kaufvertrag"),
              kauf2=_datei(client, "erwerb", weg.kauf, "kaufvertrag"), fremd=_datei(client, "immobilie", weg.haus, "sonstiges"))


def test_dateiliste_mit_vorauswahl(client, weg, dokumente):  # noqa: F811
    inhalt = _inhalt(client)
    liste = {d["schluessel"]: d for d in inhalt["dateien"]}
    assert [d["pfad"] for d in inhalt["dateien"] if not d["original"]] == [
        "01_Bankbericht.pdf", "02_Immobilienaufstellung.pdf", "03_Mietaufstellung.pdf", "04_Banktabellen.xlsx"]
    # Ein Dokument am Erwerb gilt für beide Einheiten und liegt nur einmal im Paket.
    grundbuch = liste[f"dokument-{dokumente.grundbuch}"]
    assert (grundbuch["titel"], grundbuch["pfad"], grundbuch["vorausgewaehlt"]) == (
        "Grundbuchauszug, TEST-W1, TEST-SP", "Unterlagen/TEST-WEG/Grundbuchauszug_TEST-W1,_TEST-SP_2026-05-02.pdf", True)
    assert {liste[f"dokument-{i}"]["pfad"] for i in (dokumente.kauf, dokumente.kauf2)} == {
        "Unterlagen/TEST-WEG/Kaufvertrag_Erwerb_2021-03-01.pdf", "Unterlagen/TEST-WEG/Kaufvertrag_Erwerb_2021-03-01_2.pdf"}
    alt, vertrag = liste[f"dokument-{dokumente.alt}"], liste[f"dokument-{dokumente.vertrag}"]
    assert (alt["hinweis"], alt["vorausgewaehlt"], alt["personenbezogen"]) == ("veraltet", False, False)
    assert (vertrag["vorausgewaehlt"], vertrag["personenbezogen"]) == (False, True)
    assert f"dokument-{dokumente.fremd}" not in liste
    assert (liste["mietaufstellung"]["vorausgewaehlt"], liste["banktabellen"]["vorausgewaehlt"]) == (True, False)
    assert inhalt["hinweise"] == ["8 Unterlagen der Checkliste fehlen noch."]
    mit_namen = {d["schluessel"]: d for d in _inhalt(client, mieter_namen=True)["dateien"]}["mietaufstellung"]
    assert (mit_namen["personenbezogen"], mit_namen["vorausgewaehlt"], mit_namen["hinweis"]) == (True, False, "Mit Mieternamen")


def test_paket_enthaelt_nur_gewaehltes_und_steht_im_journal(client, db_session, weg, dokumente):  # noqa: F811
    db_session.add(Massnahme(titel="TEST-Heizung erneuert", immobilie_id=weg.haus, status="erledigt", gemeldet_am=date(2024, 1, 1), erledigt_am=date(2024, 5, 1)))
    db_session.commit()
    gewaehlt = ["bankbericht", "immobilienaufstellung", "mietaufstellung", "modernisierungen", f"dokument-{dokumente.grundbuch}"]
    z = _paket(client, gewaehlt, einheit_ids=[weg.w])
    dateien = ["01_Bankbericht.pdf", "02_Immobilienaufstellung.pdf", "03_Mietaufstellung.pdf", "05_Modernisierungen.pdf",
               "Unterlagen/TEST-WEG/Grundbuchauszug_TEST-W1_2026-05-02.pdf"]
    assert z.namelist() == ["00_Inhaltsverzeichnis.pdf", *dateien]
    assert all(z.read(n).startswith(b"%PDF-") for n in z.namelist())
    assert z.read(dateien[-1]) == client.get(f"/dokumente/{dokumente.grundbuch}/datei").content

    [paket] = client.get("/bankunterlagen/pakete").json()
    assert (paket["stichtag"], paket["einheiten"], paket["dateien"]) == (STICHTAG, ["TEST-W1"], dateien)
    [ereignis] = db_session.query(AuditEreignis).filter_by(quelle="bankunterlagen").all()
    assert (ereignis.aktion, ereignis.begruendung) == ("paket_erstellt", "Paket für die Bank mit 5 Dateien erstellt")
    assert ereignis.akteur_benutzer_id is not None and "TEST-Partei" not in ereignis.nachher_json


def test_ungueltige_auswahl(client, db_session, weg, dokumente):  # noqa: F811
    for falsch in ([], None):
        assert client.post(PFAD, json={"stichtag": STICHTAG, "dateien": falsch}).status_code == 422
    assert client.post(PFAD, json={"stichtag": STICHTAG, "dateien": [f"dokument-{dokumente.fremd}"]}).status_code == 409
    assert client.post(PFAD, json={"stichtag": STICHTAG, "einheit_ids": [], "dateien": ["bankbericht"]}).status_code == 422
    # Abgewählte Unterlagen und verschwundene Dateien kommen nicht ins Paket.
    bedarf = dict(art="gebaeudeversicherung", ort_typ="immobilie", ort_id=weg.haus, benoetigt=False)
    assert client.put("/bankunterlagen/bedarf", json=bedarf).status_code == 204
    db_session.get(Dokument, dokumente.grundbuch).pfad = "erwerbe/TEST-weg.pdf"
    db_session.commit()
    liste = {d["schluessel"]: d for d in _inhalt(client)["dateien"]}
    assert f"dokument-{dokumente.alt}" not in liste
    assert (liste[f"dokument-{dokumente.grundbuch}"]["verfuegbar"], liste[f"dokument-{dokumente.grundbuch}"]["hinweis"]) == (False, "Datei fehlt im Ablageort")
    assert client.post(PFAD, json={"stichtag": STICHTAG, "dateien": [f"dokument-{dokumente.grundbuch}"]}).status_code == 409
    assert client.get("/bankunterlagen/pakete").json() == []


def test_inhaltsverzeichnis_und_modernisierungen(db_session, weg, pdf_text):  # noqa: F811
    from app.models import Einheit
    from app.reports import bankpaket as ausgabe
    from app.services.bankpaket import Datei

    einheiten = [db_session.get(Einheit, i) for i in (weg.w, weg.sp)]
    text = pdf_text(NS(status_code=200, text="", content=ausgabe.inhaltsverzeichnis_pdf([Datei("x", "TEST-Grundbuch", "Unterlagen/TEST/a.pdf", datum=date(2026, 5, 2))], einheiten, date(2026, 6, 30))))
    assert all(t in text for t in ("Stand 30.06.2026", "TEST-W1, TEST-SP", "TEST-Allee 5", "TEST-Grundbuch", "02.05.2026"))
    massnahme = Massnahme(titel="TEST-Bad saniert", immobilie_id=weg.haus, einheit_id=weg.w, erledigt_am=date(2025, 5, 1))
    text = pdf_text(NS(status_code=200, text="", content=ausgabe.modernisierungen_pdf([massnahme], einheiten, date(2026, 6, 30))))
    assert all(t in text for t in ("TEST-Bad saniert", "05/2025", "TEST-WEG", "TEST-W1"))
