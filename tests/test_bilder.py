"""Bilder und Grundrisse: Titelbild für Objekt und Einheit, Vorschau, Bankbericht mit Bildern."""
import io
from pathlib import Path

import pytest
from PIL import Image

from app.models import Einheit, Immobilie

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def _png(breite=1200, hoehe=800, farbe=(200, 120, 40)) -> bytes:
    puffer = io.BytesIO()
    Image.new("RGB", (breite, hoehe), farbe).save(puffer, format="PNG")
    return puffer.getvalue()


@pytest.fixture()
def ablage(tmp_path, monkeypatch) -> Path:
    ort = tmp_path / "nas"
    ort.mkdir()
    monkeypatch.setenv("VERMETRIS_DOCUMENTS_DIR", str(ort))
    return ort


@pytest.fixture()
def objekt(db_session):
    immo = Immobilie(name="Bilderhaus", adresse="Weg 7")
    db_session.add(immo)
    db_session.commit()
    a = Einheit(immobilie_id=immo.id, typ="Wohnung", bezeichnung="WE 1", flaeche=62.5, zimmeranzahl=3)
    b = Einheit(immobilie_id=immo.id, typ="Wohnung", bezeichnung="WE 2")
    db_session.add_all([a, b])
    db_session.commit()
    return {"immobilie": immo.id, "a": a.id, "b": b.id}


def _hoch(client, typ, ziel, kategorie, inhalt, name, mime):
    r = client.post("/dokumente", data={"objekt_typ": typ, "objekt_id": str(ziel), "kategorie": kategorie},
                    files={"datei": (name, inhalt, mime)})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_titelbild_vorschau_und_bankbericht(client, ablage, objekt):
    leer = client.get(f"/reports/immobilien/{objekt['immobilie']}/bank").content
    foto = _hoch(client, "einheit", objekt["a"], "foto", _png(), "wohnzimmer.png", "image/png")
    grundriss = _hoch(client, "einheit", objekt["a"], "grundriss", _png(900, 900, (250, 250, 250)), "grundriss.png", "image/png")
    pdf = _hoch(client, "einheit", objekt["b"], "grundriss", PDF, "grundriss-alt.pdf", "application/pdf")
    haus = _hoch(client, "immobilie", objekt["immobilie"], "foto", _png(1600, 900, (40, 90, 160)), "haus.png", "image/png")
    assert client.get("/dokumente/kategorien").json()["grundriss"] == "Grundriss"

    # Titelbild: nur Bilder dieser Einheit bzw. dieses Objekts
    assert client.patch(f"/einheiten/{objekt['b']}", json={"titelbild_dokument_id": foto}).status_code == 422
    assert client.patch(f"/einheiten/{objekt['b']}", json={"titelbild_dokument_id": pdf}).status_code == 422
    assert client.patch(f"/immobilien/{objekt['immobilie']}", json={"titelbild_dokument_id": foto}).status_code == 422
    r = client.patch(f"/einheiten/{objekt['a']}", json={"titelbild_dokument_id": foto})
    assert r.status_code == 200 and r.json()["titelbild_dokument_id"] == foto
    assert client.patch(f"/immobilien/{objekt['immobilie']}", json={"titelbild_dokument_id": haus}).json()["titelbild_dokument_id"] == haus

    # Vorschau: verkleinertes JPEG, nur für Bilder
    v = client.get(f"/dokumente/{foto}/vorschau", params={"breite": 300})
    assert v.status_code == 200 and v.headers["content-type"] == "image/jpeg"
    assert Image.open(io.BytesIO(v.content)).size == (300, 200)
    assert client.get(f"/dokumente/{pdf}/vorschau").status_code == 415

    # Bankbericht enthält jetzt Bilder (deutlich größer), keine Fehler bei PDF-Grundriss
    mit = client.get(f"/reports/immobilien/{objekt['immobilie']}/bank")
    assert mit.status_code == 200 and mit.content.startswith(b"%PDF") and len(mit.content) > len(leer) + 2000

    # Papierkorb: Titelbild wird gelöst, das Foto bleibt im Papierkorb erhalten
    assert client.delete(f"/dokumente/{foto}").status_code == 204
    assert client.get(f"/einheiten/{objekt['a']}").json()["titelbild_dokument_id"] is None
    assert grundriss


def test_bankbericht_digitaler_grundriss_neben_foto(client, ablage, objekt, monkeypatch):
    from reportlab import rl_config

    monkeypatch.setattr(rl_config, "pageCompression", 0)
    modell = (Path(__file__).parent / "fixtures" / "grundriss_test_wohnung.json").read_text(encoding="utf-8")
    _hoch(client, "einheit", objekt["a"], "foto", _png(), "wohnzimmer.png", "image/png")
    _hoch(client, "einheit", objekt["a"], "grundriss", PDF, "grundriss-alt.pdf", "application/pdf")
    gid = client.post(f"/einheiten/{objekt['a']}/grundrisse", json={"inhalt": modell, "gueltig_ab": "2025-01-01"}).json()["id"]
    assert client.patch(f"/einheiten/{objekt['a']}/grundrisse/{gid}", json={"status": "geprueft"}).status_code == 200

    pdf = client.get(f"/reports/immobilien/{objekt['immobilie']}/bank").content
    assert b"Digitaler Grundriss, g" in pdf and b"Wohnen/Kochen" in pdf
    assert b"/Subtype /Image" in pdf  # Foto bleibt neben der Zeichnung
    # Der hochgeladene PDF-Plan wird nicht mehr als Hinweis genannt, wenn es eine geprüfte Zeichnung gibt
    assert b"Grundriss liegt als PDF" not in pdf
