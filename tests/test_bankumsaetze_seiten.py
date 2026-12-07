"""GET /bankumsaetze: Umblaettern (skip), Suche (Text und deutscher Betrag), Status offen_teilweise (04.12.2026)."""
import json

from app.models_extensions import BankUmsatz


def _konto(client, name="Seitenkonto"):
    r = client.post("/bankkonten", json={"name": name})
    assert r.status_code == 201, r.text
    return r.json()


def _csv(zeilen):
    kopf = "Buchungstag;Valuta;Betrag;Waehrung;Name;IBAN;Verwendungszweck;Transaktions-ID"
    return "\n".join([kopf, *zeilen]).encode()


def _importieren(client, konto, roh):
    v = client.post("/bankimporte/vorschau", data={"bankkonto_id": str(konto["id"])}, files={"datei": ("auszug.csv", roh, "text/csv")})
    assert v.status_code == 200, v.text
    profil = json.dumps(v.json()["profil"])
    r = client.post("/bankimporte", data={"bankkonto_id": str(konto["id"]), "profil": profil}, files={"datei": ("auszug.csv", roh, "text/csv")})
    assert r.status_code == 201, r.text
    return r.json()


def _zeilen(anzahl, buchungstag="15.01.2026", start=1):
    return [f"{buchungstag};{buchungstag};{i},00;EUR;Gegenpartei {i};;Verwendungszweck {i};TEST-SEITEN-{i:04d}"
            for i in range(start, start + anzahl)]


def _liste(client, konto, **params):
    r = client.get("/bankumsaetze", params={"bankkonto_id": konto["id"], **params})
    assert r.status_code == 200, r.text
    return r.json()


def test_skip_und_stabile_sortierung_ueber_seiten(client):
    k = _konto(client)
    _importieren(client, k, _csv(_zeilen(12)))  # alle gleicher Buchungstag: id desc entscheidet
    alle = _liste(client, k, limit=500)
    assert len(alle) == 12
    ids_alle = [u["id"] for u in alle]
    assert ids_alle == sorted(ids_alle, reverse=True)
    seite1 = _liste(client, k, limit=5, skip=0)
    seite2 = _liste(client, k, limit=5, skip=5)
    seite3 = _liste(client, k, limit=5, skip=10)
    assert [u["id"] for u in seite1 + seite2 + seite3] == ids_alle  # lueckenlos, stabil ueber Seitengrenzen
    assert len(seite3) == 2
    assert _liste(client, k, limit=5, skip=12) == []
    assert client.get("/bankumsaetze", params={"bankkonto_id": k["id"], "skip": -1}).status_code == 422


def test_suche_text_gross_klein_und_umlaut(client):
    k = _konto(client)
    _importieren(client, k, _csv([
        "05.01.2026;05.01.2026;850,00;EUR;Mieter Beispiel A;;Miete Januar;TEST-SUCHE-1",
        "06.01.2026;06.01.2026;-79,50;EUR;Reparatur Beispiel GmbH;;Reparatur R-1;TEST-SUCHE-2",
        "07.01.2026;07.01.2026;-23,90;EUR;Privater Einkauf;DE99 1234 5678;Privater Vorgang;TEST-SUCHE-3",
        "08.01.2026;08.01.2026;10,00;EUR;TEST-Müller;DE11 2222;Überweisung TEST-Müller;TEST-SUCHE-4",
    ]))
    treffer = _liste(client, k, suche="miete")
    assert [u["bank_id"] for u in treffer] == ["TEST-SUCHE-1"]
    treffer = _liste(client, k, suche="REPARATUR BEISPIEL")  # Grossschreibung im Suchbegriff
    assert [u["bank_id"] for u in treffer] == ["TEST-SUCHE-2"]
    treffer = _liste(client, k, suche="de99")  # IBAN der Gegenseite (wird ohne Leerzeichen gespeichert)
    assert [u["bank_id"] for u in treffer] == ["TEST-SUCHE-3"]
    treffer = _liste(client, k, suche="müller")  # Umlaut im Suchbegriff gegen Grossbuchstabe in den Daten
    assert [u["bank_id"] for u in treffer] == ["TEST-SUCHE-4"]
    assert _liste(client, k, suche="gibts nicht") == []
    assert client.get("/bankumsaetze", params={"bankkonto_id": k["id"], "suche": "x" * 101}).status_code == 422


def test_suche_deutscher_betrag_und_absolutbetrag(client):
    k = _konto(client)
    _importieren(client, k, _csv([
        "05.01.2026;05.01.2026;1234,56;EUR;Kaution Beispiel;;Kaution;TEST-BETRAG-1",
        "06.01.2026;06.01.2026;-89,90;EUR;Ruecklastschrift;;Ruecklastschrift;TEST-BETRAG-2",
        "07.01.2026;07.01.2026;89,90;EUR;Gutschrift;;Gutschrift;TEST-BETRAG-3",
        "08.01.2026;08.01.2026;100,00;EUR;Sonstiges;;Sonstiges;TEST-BETRAG-4",
    ]))
    treffer = _liste(client, k, suche="1.234,56")
    assert [u["bank_id"] for u in treffer] == ["TEST-BETRAG-1"]
    treffer = _liste(client, k, suche="-89,90")  # negativer Betrag: Treffer auf Betrag und Absolutbetrag
    assert sorted(u["bank_id"] for u in treffer) == ["TEST-BETRAG-2", "TEST-BETRAG-3"]
    treffer = _liste(client, k, suche="89,90")
    assert sorted(u["bank_id"] for u in treffer) == ["TEST-BETRAG-2", "TEST-BETRAG-3"]
    treffer = _liste(client, k, suche="100")  # auch ohne Dezimalstellen als Betrag lesbar
    assert [u["bank_id"] for u in treffer] == ["TEST-BETRAG-4"]
    treffer = _liste(client, k, suche="kaution")  # Texttreffer weiterhin allein, wenn kein Betrag lesbar
    assert [u["bank_id"] for u in treffer] == ["TEST-BETRAG-1"]


def test_status_offen_teilweise(client, db_session):
    k = _konto(client)
    _importieren(client, k, _csv(_zeilen(6)))
    umsaetze = db_session.query(BankUmsatz).order_by(BankUmsatz.id).all()
    umsaetze[0].status = "teilweise"
    umsaetze[1].status = "zugeordnet"
    db_session.commit()
    offen_teilweise = _liste(client, k, status="offen_teilweise")
    assert sorted(u["status"] for u in offen_teilweise) == ["offen"] * 4 + ["teilweise"]
    assert sorted(u["id"] for u in _liste(client, k, status="offen")) == sorted(u["id"] for u in offen_teilweise if u["status"] == "offen")
    assert [u["status"] for u in _liste(client, k, status="zugeordnet")] == ["zugeordnet"]
    assert len(_liste(client, k)) == 6  # ohne Status weiterhin alle (bestehende Aufrufer)
    assert len(_liste(client, k, status="offen_teilweise", skip=2, limit=2)) == 2


def test_suche_und_skip_kombiniert(client):
    k = _konto(client)
    _importieren(client, k, _csv(_zeilen(10) + ["16.01.2026;16.01.2026;7,00;EUR;Sonderfall;;Sonderfall extra;TEST-KOMBI-1"]))
    treffer = _liste(client, k, suche="gegenpartei", limit=4, skip=4)
    assert len(treffer) == 4  # 11 Treffer insgesamt, Seite 2 der Suche
    assert all("Gegenpartei" in (u["gegenpartei"] or "") for u in treffer)
