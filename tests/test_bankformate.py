"""Bankumsatzimport: CAMT (XML, ZIP) und MT940 mit synthetischen Dateien."""
import pytest
import io
import json
import pathlib
import zipfile

TESTDATEN = pathlib.Path(__file__).resolve().parent.parent / "docs" / "testdaten"
CAMT053 = (TESTDATEN / "bankumsatz-beispiel-camt053-v02.xml").read_bytes()
CAMT052 = (TESTDATEN / "bankumsatz-beispiel-camt052-v08.xml").read_bytes()
MT940 = (TESTDATEN / "bankumsatz-beispiel-mt940.sta").read_bytes()


def _konto(client, **extra):
    return client.post("/bankkonten", json={"name": "Konto", **extra}).json()["id"]


def _vorschau(client, k, roh, name="auszug"):
    return client.post("/bankimporte/vorschau", data={"bankkonto_id": str(k)}, files={"datei": (name, roh, "application/octet-stream")})


def _import(client, k, roh, profil, **extra):
    data = {"bankkonto_id": str(k), "profil": json.dumps(profil), **{a: str(b).lower() for a, b in extra.items()}}
    return client.post("/bankimporte", data=data, files={"datei": ("auszug", roh, "application/octet-stream")})


def test_camt053_mit_saldo_und_vorgemerkt(client):
    k = _konto(client, iban="DE02 1203 0000 0000 2020 51")
    v = _vorschau(client, k, CAMT053).json()
    assert v["profil"]["format"] == "camt" and v["spalten"] == []
    assert (v["neu"], v["fehler"]) == (2, 0)
    assert any("vorgemerkte" in h for h in v["hinweise"])
    z = v["zeilen"]
    assert (z[0]["betrag"], z[0]["gegenpartei"], z[0]["gegen_iban"], z[0]["verwendungszweck"], z[0]["saldo"]) == \
        (850.0, "Mieter Beispiel A", "DE89370400440532013000", "Miete Januar 2026 WE 1", 1850.0)
    assert (z[1]["betrag"], z[1]["gegenpartei"], z[1]["saldo"]) == (-79.5, "Reparatur Beispiel GmbH", 1770.5)
    assert _import(client, k, CAMT053, v["profil"]).json()["importiert"] == 2
    # gleiche Datei erneut: Saldo erkennt die Dubletten
    v2 = _vorschau(client, k, CAMT053).json()
    assert (v2["neu"], v2["dubletten"]) == (0, 2)


def test_camt_falsches_konto(client):
    k = _konto(client, iban="DE89370400440532013000")
    r = _vorschau(client, k, CAMT053)
    assert r.status_code == 422 and "gehört zum Konto" in r.json()["detail"]


def test_camt052_v08_und_zip(client):
    k = _konto(client)
    v = _vorschau(client, k, CAMT052).json()
    assert v["zeilen"][0]["gegenpartei"] == "Mieter Beispiel D"  # v08: Dbtr/Pty/Nm
    assert v["fehler"] == 1 and "USD" in " ".join(v["zeilen"][1]["fehler"])
    assert any("IBAN am Bankkonto hinterlegen" in h for h in v["hinweise"])
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w") as z:
        z.writestr("tag1.xml", CAMT053)
        z.writestr("tag2.xml", CAMT052)
        z.writestr("liesmich.txt", "ignoriert")
    v = _vorschau(client, k, puffer.getvalue(), "auszug.zip").json()
    assert v["profil"]["format"] == "camt" and v["zeilen_gesamt"] == 4 and v["fehler"] == 1


def test_xml_mit_entitaeten_abgelehnt(client):
    k = _konto(client)
    boese = b'<?xml version="1.0"?><!DOCTYPE d [<!ENTITY a "aaaa">]><Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.02"><BkToCstmrStmt/></Document>'
    r = _vorschau(client, k, boese)
    assert r.status_code == 422 and "DOCTYPE" in r.json()["detail"]


@pytest.mark.parametrize("roh", [
    # UTF-16 umgeht einen Bytevergleich auf "<!DOCTYPE".
    '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE d [<!ENTITY a "aaaa">]><d>&a;</d>'.encode("utf-16"),
    # Ein langer Kommentar schiebt die Deklaration hinter die ersten 64 KiB.
    b'<?xml version="1.0"?><!--' + b"x" * 70000 + b'--><!DOCTYPE d [<!ENTITY a "aaaa">]><d>&a;</d>',
    # Externe DTD ohne internen Teil: auch ohne ENTITY-Deklaration abgelehnt, nichts wird nachgeladen.
    b'<?xml version="1.0"?><!DOCTYPE d SYSTEM "http://beispiel.invalid/d.dtd"><d/>',
    b'<?xml version="1.0"?><!DOCTYPE d PUBLIC "-//TEST//DTD//DE" "datei:///etc/passwd"><d/>',
], ids=["utf-16", "langer-prolog", "externe-dtd-system", "externe-dtd-public"])
def test_dtd_wird_im_parser_abgelehnt(roh):
    from app.services import bankformate

    with pytest.raises(bankformate.FormatFehler, match="DOCTYPE"):
        bankformate._xml_parsen(roh)


def test_xml_ohne_dtd_wird_gelesen():
    from app.services import bankformate

    assert bankformate._xml_parsen('<?xml version="1.0" encoding="UTF-16"?><d><e>ä</e></d>'.encode("utf-16")).find("e").text == "ä"


def test_mt940_saldo_unterscheidet_gleiche_umsaetze(client):
    k = _konto(client)
    v = _vorschau(client, k, MT940).json()
    assert v["profil"]["format"] == "mt940" and (v["neu"], v["fehler"]) == (4, 0)
    z = v["zeilen"]
    assert [x["betrag"] for x in z] == [850.0, 500.0, 500.0, -79.5]
    assert [x["saldo"] for x in z] == [1850.0, 2350.0, 2850.0, 2770.5]
    assert z[0]["gegenpartei"] == "Mieter Beispiel A" and z[0]["gegen_iban"] == "DE89370400440532013000"
    assert z[1]["hinweis"] is None and z[2]["hinweis"] is None  # durch den Saldo eindeutig
    assert _import(client, k, MT940, v["profil"]).json()["importiert"] == 4
    assert _vorschau(client, k, MT940).json()["dubletten"] == 4


def test_mt940_erkennt_dubletten_aus_csv_import(client):
    """CSV und MT940 schreiben Namen und Zweck unterschiedlich: Buchungstag und Betrag reichen zur Erkennung (07.12.2026)."""
    k = _konto(client)
    csv = "\n".join([
        "Buchungstag;Betrag;Name;Verwendungszweck",
        "05.01.2026;850,00;MIETER BEISPIEL A;Miete Januar 2026 WE 1",
        "07.01.2026;500,00;Mieter Beispiel D;Miete Januar 2026 WE2",
        "07.01.2026;500,00;Mieter Beispiel D;Miete Januar 2026 WE2",
    ]).encode("utf-8")
    v = _vorschau(client, k, csv, name="umsaetze.csv").json()
    assert v["neu"] == 3, v
    assert _import(client, k, csv, v["profil"]).json()["importiert"] == 3
    m = _vorschau(client, k, MT940).json()
    status = [(z["betrag"], z["status"]) for z in m["zeilen"]]
    # Die Lastschrift über 79,50 fehlte im CSV und bleibt neu; jede 500er-Gutschrift wird nur einmal verbraucht.
    assert status == [(850.0, "dublette"), (500.0, "dublette"), (500.0, "dublette"), (-79.5, "neu")]
    assert "anderes Dateiformat" in m["zeilen"][0]["hinweis"] or "anderem Format" in m["zeilen"][0]["hinweis"]


def test_formatuebergreifend_nur_so_oft_wie_vorhanden(client):
    k = _konto(client)
    csv = "Buchungstag;Betrag;Name\n07.01.2026;500,00;Mieter Beispiel D\n".encode("utf-8")
    v = _vorschau(client, k, csv, name="umsaetze.csv").json()
    assert _import(client, k, csv, v["profil"]).json()["importiert"] == 1
    m = _vorschau(client, k, MT940).json()
    assert [z["status"] for z in m["zeilen"]] == ["neu", "dublette", "neu", "neu"]
