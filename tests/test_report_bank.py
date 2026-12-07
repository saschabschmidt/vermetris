import re
from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models import Base, Einheit, Immobilie, Darlehen
from app.models_extensions import Bewertung, Eigentuemer, EigentumsAnteil
from app.reports.report_bank import generate_bank_report


def make_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    return TestingSessionLocal()


def test_generate_bank_report_minimal():
    session = make_session()
    try:
        immo = Immobilie(
            name="Reporthaus",
            adresse="Reportweg 1"
        )
        session.add(immo)
        session.flush()

        # optionale Daten (nicht zwingend)
        owner = Eigentuemer(name="Max")
        session.add(owner)
        session.flush()
        einheit = Einheit(immobilie_id=immo.id, typ="Wohnung", bezeichnung="WE 1")
        session.add(einheit)
        session.flush()
        session.add(EigentumsAnteil(
            einheit_id=einheit.id,
            eigentuemer_id=owner.id,
            zaehler=1,
            nenner=1,
            gueltig_ab=date(2024, 1, 1)
        ))
        session.add(Bewertung(
            immobilie_id=immo.id,
            datum=date(2025, 1, 1),
            methode="gutachten",
            betrag=150000.0
        ))
        session.add(Darlehen(
            immobilie_id=immo.id,
            kreditgeber="Bank",
            ursprungsbetrag=100000.0,
            restschuld=80000.0
        ))
        session.commit()

        pdf = generate_bank_report(session, immo.id)
        assert isinstance(pdf, (bytes, bytearray))
        assert pdf[:4] == b"%PDF"  # einfacher Header-Check
    finally:
        session.close()


def test_beleihung_zeilen_je_einheit(monkeypatch):
    from reportlab import rl_config

    from app.reports.report_bank import beleihung_zeilen

    monkeypatch.setattr(rl_config, "pageCompression", 0)
    session = make_session()
    try:
        immo = Immobilie(name="TEST-WEG-Bericht", adresse="TEST-Weg 9")
        ohne_einheiten = Immobilie(name="TEST-Objekt ohne Einheiten", adresse="TEST-Weg 10")
        session.add_all([immo, ohne_einheiten])
        session.flush()
        we1 = Einheit(immobilie_id=immo.id, typ="Wohnung", bezeichnung="TEST-WE 1 <A> & B")
        we2 = Einheit(immobilie_id=immo.id, typ="Wohnung", bezeichnung="TEST-WE 2")
        session.add_all([we1, we2])
        session.flush()
        session.add(Bewertung(immobilie_id=immo.id, einheit_id=we1.id, datum=date(2025, 1, 1), methode="gutachten", betrag=150000.0))
        d = Darlehen(immobilie_id=immo.id, kreditgeber="TEST-Bank", ursprungsbetrag=100000.0, restschuld=80000.0)
        d.einheiten = [we1]
        session.add(d)
        d2 = Darlehen(immobilie_id=immo.id, kreditgeber="TEST-Bank 2 <unbekannt> &", ursprungsbetrag=50000.0, restschuld=50000.0)
        session.add(d2)  # ohne Zuordnung: anteilig auf beide Einheiten (Vorschlag)
        session.commit()

        zeilen = beleihung_zeilen(session, immo.id, date(2026, 11, 28))
        assert [z["name"] for z in zeilen] == [we1.bezeichnung, we2.bezeichnung]
        z1, z2 = zeilen
        assert z1["restschuld"] == 105000.0 and z1["wert_basis"] == 150000.0
        assert abs(z1["ltv"] - 0.7) < 1e-9 and z1["anteilig"] is True
        assert any("Vorschlag" in h for h in z1["hinweise"])
        assert z2["restschuld"] == 25000.0 and z2["wert_basis"] is None and z2["ltv"] is None and z2["anteilig"] is True

        pdf = generate_bank_report(session, immo.id)
        assert pdf[:4] == b"%PDF"
        assert b"Beleihung je Einheit" in pdf and b"Verschuldungsgrad" not in pdf
        assert b"TEST-WE 1" in pdf and b"105.000,00" in pdf and b"70,0%" in pdf
        assert beleihung_zeilen(session, ohne_einheiten.id) == []
        pdf_ohne = generate_bank_report(session, ohne_einheiten.id)
        assert b"Verschuldungsgrad" in pdf_ohne and b"Beleihung je Einheit" not in pdf_ohne

        d2.restschuld = None
        session.commit()
        unbekannt = beleihung_zeilen(session, immo.id, date(2026, 11, 28))
        assert all(z["restschuld"] is None and z["ltv"] is None for z in unbekannt)
        assert generate_bank_report(session, immo.id)[:4] == b"%PDF"
    finally:
        session.close()


# --------- Layout-Prüfung: Textüberlauf in den PDF-Berichten ---------

_TOKEN = re.compile(rb"\((?:\\.|[^\\()])*\)|/[^\s\[\]<>/()]+|[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)|\[[^\]]*\]|[A-Za-z'\"*]+")
_NUMMER = re.compile(rb"[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)")


def _pdf_string(raw: bytes) -> str:
    out, i = [], 0
    while i < len(raw):
        if raw[i:i + 1] == b"\\" and i + 1 < len(raw):
            n = raw[i + 1:i + 2]
            simple = {b"n": "\n", b"r": "\r", b"t": "\t", b"b": "\b", b"f": "\f", b"(": "(", b")": ")", b"\\": "\\"}
            if n in simple:
                out.append(simple[n]); i += 2; continue
            m = re.match(rb"[0-7]{1,3}", raw[i + 1:])
            if m:
                out.append(bytes([int(m.group(0), 8)]).decode("cp1252")); i += 1 + len(m.group(0)); continue
            out.append(n.decode("cp1252")); i += 2; continue
        out.append(raw[i:i + 1].decode("cp1252")); i += 1
    return "".join(out)


def _mul(m, n):
    a1, b1, c1, d1, e1, f1 = m
    a2, b2, c2, d2, e2, f2 = n
    return (a1 * a2 + b1 * c2, a1 * b2 + b1 * d2, c1 * a2 + d1 * c2, c1 * b2 + d1 * d2,
            e1 * a2 + f1 * c2 + e2, e1 * b2 + f1 * d2 + f2)


def _pdf_text_extents(pdf: bytes) -> list[tuple[int, float, float, str]]:
    """(Seite, x0, x1, Text) aller Tj/TJ-Operationen; erwartet unkomprimierte Streams (pageCompression=0)."""
    from reportlab.pdfbase.pdfmetrics import stringWidth

    objs = {int(m.group(1)): m.group(2) for m in re.finditer(rb"(\d+) 0 obj(.*?)endobj", pdf, re.S)}
    streams = {}
    for num, body in objs.items():
        sm = re.search(rb"stream\r?\n(.*?)endstream", body, re.S)
        if sm:
            streams[num] = sm.group(1)
    basefont = {}
    for num, body in objs.items():
        m = re.search(rb"/BaseFont\s*/([A-Za-z0-9\-+]+)", body)
        if m:
            basefont[num] = m.group(1).decode()
    fontmap = {}
    for num, body in objs.items():
        if re.search(rb"/BaseFont", body) is None and b" 0 R" in body:
            fontmap.update({name.decode(): int(ref) for name, ref in re.findall(rb"/(F\d+)\s+(\d+) 0 R", body)})
    seiten = []
    for num, body in sorted(objs.items()):
        if re.search(rb"/Type\s*/Page[^s]", body):
            cont = re.search(rb"/Contents\s+(\d+) 0 R", body)
            box = re.search(rb"/MediaBox\s*\[\s*0\s+0\s+([\d.]+)\s+([\d.]+)\s*\]", body)
            if cont and box:
                seiten.append((int(cont.group(1)), float(box.group(1)), float(box.group(2))))
    treffer = []
    for seite, (content, breite, _hoehe) in enumerate(seiten, 1):
        stream = streams.get(content, b"")
        ctm, stack = (1, 0, 0, 1, 0, 0), []
        tm = tlm = (1, 0, 0, 1, 0, 0)
        font, size, leading = "Helvetica", 10.0, 0.0
        operand = []
        for tok in _TOKEN.finditer(stream):
            t = tok.group(0)
            if t.startswith((b"(", b"/", b"[")) or _NUMMER.fullmatch(t):
                operand.append(t)
                continue
            op = t.decode()
            nums = [float(x) for x in operand if _NUMMER.fullmatch(x)]
            if op == "q":
                stack.append(ctm)
            elif op == "Q" and stack:
                ctm = stack.pop()
            elif op == "cm" and len(nums) == 6:
                ctm = _mul(tuple(nums), ctm)
            elif op == "BT":
                tm = tlm = (1, 0, 0, 1, 0, 0)
            elif op == "Tm" and len(nums) == 6:
                tm = tlm = tuple(nums)
            elif op in ("Td", "TD") and len(nums) == 2:
                if op == "TD":
                    leading = -nums[1]
                tlm = _mul((1, 0, 0, 1, nums[0], nums[1]), tlm)
                tm = tlm
            elif op == "T*":
                tlm = _mul((1, 0, 0, 1, 0, -leading), tlm)
                tm = tlm
            elif op == "TL" and nums:
                leading = nums[0]
            elif op == "Tf" and len(operand) >= 2:
                font = basefont.get(fontmap.get(operand[-2][1:].decode(), -1), "Helvetica")
                size = float(operand[-1])
            elif op in ("Tj", "TJ", "'", '"'):
                strings = [x for x in operand if x.startswith(b"(")]
                if strings:
                    text = "".join(_pdf_string(s[1:-1]) for s in strings)
                    m = _mul(ctm, tm)
                    x0 = m[4]
                    x1 = x0 + stringWidth(text, font, size) * tm[0]
                    treffer.append((seite, x0, x1, text))
            operand = []
    return treffer


def _assert_im_rahmen(pdf: bytes, marge_pt: float):
    """Jede Textposition jeder Seite muss im Satzspiegel liegen (kein Überlauf über den Seitenrand)."""
    import re as _re

    breite = max(float(m.group(1)) for m in _re.finditer(rb"/MediaBox\s*\[\s*0\s+0\s+([\d.]+)", pdf))
    extents = _pdf_text_extents(pdf)
    assert extents, "keine Textpositionen gefunden"
    for seite, x0, x1, text in extents:
        assert x0 >= marge_pt - 0.5 and x1 <= breite - marge_pt + 0.5, (
            f"Text überragt den Seitenrand (Seite {seite}, x0={x0:.1f}, x1={x1:.1f}, "
            f"Rahmen {marge_pt:.1f}..{breite - marge_pt:.1f}): {text[:60]!r}")
    return extents


def test_pdf_texte_bleiben_im_seitenrahmen(monkeypatch):
    """Layoutfehler cea33e9: lange Adresse, Eigentümername mit &, langer Kreditgeber, mehrere Einheiten, Seitenwechsel."""
    from reportlab import rl_config

    from app.reports.report_portfolio import portfolio_pdf

    monkeypatch.setattr(rl_config, "pageCompression", 0)
    session = make_session()
    try:
        lange_adresse = ("Sehr Lange Objektstraße mit Hausnummer 123a und einem besonders langen "
                         "Ortsteilnamen namens Niederunterbachhausen an der Oberen Mühle 45, 12345 Musterstadt")
        langer_eigentuemer = "Dr. Maximilian Friedrich von und zu Hochstein-Grundberg & Co. Verwaltungs-KG i. Gr."
        langer_kreditgeber = ("Bayerische Vereins- und Landesbank für Wohnungsbau und Standortentwicklung "
                              "München eG (sehr lange Bezeichnung)")
        immos = []
        for i in range(3):
            immo = Immobilie(name=f"Testobjekt {i + 1} mit sehr langem Namen",
                             adresse=lange_adresse if i == 0 else f"Kurzweg {i + 1}")
            session.add(immo)
            session.flush()
            immos.append(immo)
            owner = Eigentuemer(name=langer_eigentuemer if i == 0 else f"Eigentümer {i + 1} & Co. KG")
            session.add(owner)
            session.flush()
            for j in range(3):
                einheit = Einheit(immobilie_id=immo.id, typ="Wohnung", bezeichnung=f"WE {i + 1}-{j + 1}")
                session.add(einheit)
                session.flush()
                session.add(EigentumsAnteil(einheit_id=einheit.id, eigentuemer_id=owner.id,
                                            zaehler=1, nenner=3, gueltig_ab=date(2024, 1, 1)))
            session.add(Bewertung(immobilie_id=immo.id, datum=date(2025, 1, 1), methode="gutachten", betrag=1_500_000.0 + i))
            for k in range(8):  # genug Darlehen für einen Seitenwechsel der Darlehenstabelle
                session.add(Darlehen(immobilie_id=immo.id,
                                     kreditgeber=langer_kreditgeber if (i == 0 and k == 0) else f"Bank {i + 1}-{k + 1} & Partner",
                                     ursprungsbetrag=1_000_000.0 + k, restschuld=800_000.0 + k,
                                     zinssatz=2.5, end_zinsbindung=date(2030, 12, 31)))
        session.commit()

        # Objektbericht (A4 hoch, 20 mm Rand): mehrere Seiten, kein Text außerhalb des Satzspiegels
        pdf_obj = generate_bank_report(session, immos[0].id)
        assert pdf_obj[:4] == b"%PDF"
        seiten_obj = len(re.findall(rb"/Type\s*/Page[^s]", pdf_obj))
        assert seiten_obj >= 2, "Seitenwechsel im Objektbericht erwartet"
        extents_obj = _assert_im_rahmen(pdf_obj, 20 * 72 / 25.4)
        # Umbrüche innerhalb langer Wörter entfernen, damit Teilstrings prüfbar bleiben
        text_obj = "".join("".join(t.split()) for *_, t in extents_obj)
        assert "Niederunterbachhausen" in text_obj and "Musterstadt" in text_obj  # lange Adresse vollständig
        assert "Hochstein-Grundberg&Co." in text_obj  # Eigentümername mit & maskiert und vollständig
        assert "Standortentwicklung" in text_obj and "Bezeichnung" in text_obj  # langer Kreditgeber vollständig
        assert "1.000.000,00" in text_obj  # Beträge vollständig

        # Portfolio-Bericht (A4 quer, 15 mm Rand): Darlehenstabelle über Seitenwechsel mit wiederholtem Kopf
        pdf_port = portfolio_pdf(session, date.today().year - 1, date.today())
        assert pdf_port[:4] == b"%PDF"
        seiten_port = len(re.findall(rb"/Type\s*/Page[^s]", pdf_port))
        assert seiten_port >= 2, "Seitenwechsel im Portfolio-Bericht erwartet"
        extents_port = _assert_im_rahmen(pdf_port, 15 * 72 / 25.4)
        seiten_text = {}
        for s, *_ , t in extents_port:
            seiten_text[s] = seiten_text.get(s, "") + "".join(t.split())
        kopf_seiten = {s for s, text in seiten_text.items() if "RestZinsbindung" in text}
        assert len(kopf_seiten) >= 2, "Tabellenkopf der Darlehenstabelle muss sich bei Seitenwechsel wiederholen"
        text_port = "".join("".join(t.split()) for *_, t in extents_port)
        assert "Standortentwicklung" in text_port and "1.000.000,00" in text_port
    finally:
        session.close()


@pytest.mark.parametrize("anzahl", [7, 8, 12, 28])
def test_portfolio_viele_darlehen_kein_layoutfehler(monkeypatch, anzahl):
    """Bis 28 Darlehen (langem Kreditgeber-Namenszusatz) an einer Einheit dürfen
    den Portfolio-Export nicht mit LayoutError abbrechen; lange Zinsbindungslisten werden bei
    regulärer Schrift über Seiten fortgesetzt (splitInRow) mit wiederholtem Tabellenkopf;
    Spaltenköpfe der Darlehenstabelle dürfen nicht mitten im Wort umbrechen."""
    from reportlab import rl_config

    from app.reports.report_portfolio import portfolio_pdf

    monkeypatch.setattr(rl_config, "pageCompression", 0)
    session = make_session()
    try:
        immo = Immobilie(name="Objekt", adresse="Weg 1")
        session.add(immo)
        session.flush()
        einheit = Einheit(immobilie_id=immo.id, typ="Wohnung", bezeichnung="WE 1")
        session.add(einheit)
        session.flush()
        for k in range(anzahl):
            d = Darlehen(immobilie_id=immo.id,
                         kreditgeber=f"Bank {k + 1:02d} Bayerische Vereins- und Landesbank für Wohnungsbau und Standortentwicklung München eG Niederlassung Süd",
                         ursprungsbetrag=100000.0, restschuld=80000.0, zinssatz=2.5, end_zinsbindung=date(2030, 12, 31))
            d.einheiten = [einheit]
            session.add(d)
        session.commit()

        pdf = portfolio_pdf(session, date.today().year - 1, date.today())
        assert pdf[:4] == b"%PDF"
        extents = _assert_im_rahmen(pdf, 15 * 72 / 25.4)
        zeilen_texte = {t.strip() for *_, t in extents}
        for wort in ("Zinssatz", "Zinsbindung", "Zinsbindungsende", "Kreditgeber", "Restschuld"):
            assert wort in zeilen_texte, f"Kopfwort {wort!r} fehlt oder bricht mitten im Wort um"
        text = "".join("".join(t.split()) for *_, t in extents)
        # alle Kreditgeber und Zinsbindungstermine vollständig enthalten
        for k in range(1, anzahl + 1):
            assert f"Bank{k:02d}" in text
        assert text.count("31.12.2030") >= anzahl
        # Abschnittsüberschrift steht mit Tabellenkopf und erster Zeile auf derselben Seite
        seiten_text = {}
        for pg, *_ , t in extents:
            seiten_text[pg] = seiten_text.get(pg, "") + "".join(t.split())
        kopf_seiten = {pg for pg, t in seiten_text.items() if "FinanzierungundMarktwert" in t}
        assert any("Kürzel" in seiten_text.get(pg, "") for pg in kopf_seiten), "Überschrift ohne Tabellenkopf auf eigener Seite"
    finally:
        session.close()


@pytest.mark.parametrize("anzahl", [7, 8, 12, 20, 28, 30])
def test_api_portfolio_bank_viele_darlehen_kein_500(client, db_session, anzahl):
    """Nachprüfungsauftrag: GET /reports/portfolio/bank liefert auch mit bis zu 30 Darlehen
    (langem Kreditgeber-Namenszusatz) an einer Einheit HTTP 200 mit PDF, nicht HTTP 500."""
    from app.models import Einheit, Immobilie

    o = client.post("/immobilien/", json={"name": "TEST-Haus", "adresse": "TEST-Weg 12, TEST-Ort"})
    assert o.status_code == 201, o.text
    we = client.post("/einheiten/", json={"immobilie_id": o.json()["id"], "typ": "Wohnung", "bezeichnung": "TEST-ETW1"})
    assert we.status_code == 201, we.text
    for k in range(anzahl):
        r = client.post("/finanzierung/darlehen", json={
            "immobilie_id": o.json()["id"],
            "kreditgeber": f"Bank {k + 1:02d} Bayerische Vereins- und Landesbank für Wohnungsbau und Standortentwicklung München eG Niederlassung Süd",
            "ursprungsbetrag": 100000, "restschuld": 80000, "zinssatz": 2.5,
            "end_zinsbindung": "2030-12-31", "einheit_ids": [we.json()["id"]],
        })
        assert r.status_code == 201, r.text
    antwort = client.get("/reports/portfolio/bank", params={"jahr": 2025, "stichtag": "2026-12-06"})
    assert antwort.status_code == 200, antwort.text[:200]
    assert antwort.content[:4] == b"%PDF"
