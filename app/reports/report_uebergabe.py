"""Übergabeprotokoll als PDF: zum Ausfüllen von Hand oder mit den erfassten Angaben.

Das Protokoll hält fest, was zu sehen war. Feststellungen, offene Fragen und verbindliche Vereinbarungen stehen getrennt,
weil ein Protokoll mit vereinbarten Arbeiten eher als abschließende Regelung gelesen wird (LG Essen, 10 S 147/23).
Es enthält keine Anerkenntnisse, Verzichte oder neuen Pflichten; beim Auszug bleiben weitere Ansprüche vorbehalten. Von der
Kaution ist nie die Rede, damit nichts als Zusage gelesen wird. Was vor Ort geschah, wird angekreuzt, weil eine
vorgedruckte Bestätigung wenig wert wäre (§ 309 Nr. 12 BGB). Interne Hinweise und Notizen stehen nie darin.
"""
from __future__ import annotations

from collections.abc import Sequence
from itertools import batched

from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import CondPageBreak, Flowable, HRFlowable, KeepTogether, LongTable, Spacer, Table, TableStyle

from app import zeitbasis
from app.reports import stil
from app.reports.brief import ABSATZ, BREITE, KLEIN, KOPF, TITEL, ZELLE, ZELLE_FETT, absatz, angaben, erzeugen
from app.schemas_uebergabe import OffenerPunkt, Raum, UebergabeRead
from app.services.mietkonto import fmt_datum
from app.services.uebergabe import OHNE_WANDZUSTAND, raumtext, zaehlertext

ABSCHNITT = ParagraphStyle("Abschnitt", parent=ZELLE_FETT, fontSize=10, leading=13, textColor=stil.AKZENT,
                           spaceBefore=4 * mm, spaceAfter=1.5 * mm)
BESCHRIFTUNG = 48  # mm
VERBINDLICH = " Verbindlich vereinbart ist nur, was unter „Vereinbarungen“ steht und dort unterschrieben ist."
BEDEUTUNG = {
    "einzug": "Dieses Protokoll hält fest, was bei der Begehung zu sehen war. Keine Seite erkennt damit Ansprüche an oder verzichtet auf "
              "sie. Nicht besichtigte Räume sind als solche genannt." + VERBINDLICH,
    "auszug": "Dieses Protokoll hält fest, was bei der Begehung festgestellt wurde. Es bewertet den Zustand nicht abschließend und sagt "
              "nicht, wer einen Schaden verursacht hat oder bezahlt. Keine Seite erkennt mit ihrer Unterschrift eine Zahlungspflicht an "
              "oder verzichtet auf Ansprüche. Mit der Rücknahme der Schlüssel bestätigt der Vermieter nicht, dass die Mietsache "
              "vertragsgemäß zurückgegeben wurde. Weitere Ansprüche bleiben vorbehalten, insbesondere wegen Schäden, die bei der "
              "Begehung nicht zu erkennen oder nicht zu prüfen waren." + VERBINDLICH,
}
UNTERSCHRIFT_TEXT = {"beide": "Beide Seiten haben das Protokoll unterschrieben.", "verweigert": "Eine Unterschrift wurde verweigert.",
                     "nicht_erschienen": "Zum Termin ist nur eine Seite erschienen."}
RAEUMUNG_TEXT = {"vollstaendig": "Vollständig geräumt", "nicht_vollstaendig": "Nicht vollständig geräumt"}
REINIGUNG_TEXT = {"besenrein": "besenrein", "nicht_besenrein": "nicht besenrein"}

type Zelle = str | Flowable | list[Flowable]


class Kaestchen(Flowable):
    """Ankreuzfelder, die sich auf Papier gut treffen lassen. Ein Kasten steht immer in derselben Zeile wie sein Text."""
    SEITE, ZEILE, ABSTAND, GROESSE = 3.6 * mm, 5.4 * mm, 5 * mm, 8.5

    def __init__(self, *texte: str, vorn: str = ""):
        super().__init__()
        self.texte, self.vorn = texte, vorn
        self.plaetze: list[tuple[float, int, str]] = []

    def wrap(self, aW, aH):  # Namen wie in reportlab
        einzug = stringWidth(self.vorn, stil.SCHRIFT, self.GROESSE) + 3 * mm if self.vorn else 0
        x, zeile = einzug, 0
        self.plaetze = []
        for text in self.texte:
            breite = self.SEITE + 1.5 * mm + stringWidth(text, stil.SCHRIFT, self.GROESSE)
            if x > einzug and x + breite > aW:
                x, zeile = einzug, zeile + 1
            self.plaetze.append((x, zeile, text))
            x += breite + self.ABSTAND
        self.width, self.height = aW, (zeile + 1) * self.ZEILE
        return self.width, self.height

    def draw(self):
        c = self.canv
        c.setFont(stil.SCHRIFT, self.GROESSE)
        c.setFillColor(stil.BRIEF_TEXT)
        c.setStrokeColor(stil.BRIEF_TEXT)
        c.setLineWidth(stil.LINIE_STARK)
        if self.vorn:
            c.drawString(0, self.height - self.ZEILE + 1.7 * mm, self.vorn)
        for x, zeile, text in self.plaetze:
            y = self.height - (zeile + 1) * self.ZEILE + 0.9 * mm
            c.rect(x, y, self.SEITE, self.SEITE)
            c.drawString(x + self.SEITE + 1.5 * mm, y + 0.8 * mm, text)


class Schreiblinien(Flowable):
    """Linien mit genug Abstand für Handschrift."""

    def __init__(self, anzahl: int, hoehe: float = 8 * mm):
        super().__init__()
        self.anzahl, self.hoehe = anzahl, hoehe

    def wrap(self, aW, aH):
        self.width, self.height = aW, self.anzahl * self.hoehe
        return self.width, self.height

    def draw(self):
        self.canv.setStrokeColor(stil.BRIEF_GRAU)
        self.canv.setLineWidth(stil.LINIE_MITTEL)
        for n in range(self.anzahl):
            self.canv.line(0, n * self.hoehe, self.width, n * self.hoehe)


def _tabelle(kopf: Sequence[str], zeilen: list[Sequence[Zelle]], breiten: Sequence[float], *, hoehe: float | None = None,
             zwischen: Sequence[int] = ()) -> LongTable:
    """Breite 0 teilt den Rest gleichmäßig auf; ``hoehe`` lässt Platz zum Schreiben, ``zwischen`` sind Zeilen mit Zwischentitel."""
    rest = (BREITE - sum(breiten) * mm) / max(1, breiten.count(0))
    inhalt: list[Sequence[Zelle]] = [[absatz(k, KOPF) for k in kopf]]
    inhalt += [[absatz(c, ZELLE_FETT if i == 0 else ZELLE) if isinstance(c, str) else c for i, c in enumerate(z)] for z in zeilen]
    tabelle = LongTable(
        inhalt, colWidths=[b * mm if b else rest for b in breiten], repeatRows=1, hAlign="LEFT", splitInRow=1,
        # Lange Angaben brauchen mehr als zwei Zeilen und bestimmen die Höhe selbst.
        rowHeights=[None, *(None if n in zwischen or any(isinstance(c, str) and len(c) > 30 for c in z) else hoehe * mm
                            for n, z in enumerate(zeilen))] if hoehe else None)
    tabelle.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("BACKGROUND", (0, 0), (-1, 0), stil.FLAECHE_HELL),
        ("LINEBELOW", (0, 0), (-1, -1), stil.LINIE_DUENN, stil.LINIE_BLAUGRAU),
        ("LINEBELOW", (0, 0), (-1, 0), stil.LINIE_STARK, stil.AKZENT),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        *(("SPAN", (0, n + 1), (-1, n + 1)) for n in zwischen),
    ]))
    return tabelle


def _nach_einheit[Z](u: UebergabeRead, eintraege: Sequence[Z], zeile) -> tuple[list[Sequence[Zelle]], list[int]]:
    """Zeilen je Einheit mit Zwischentitel, sobald das Protokoll mehrere Einheiten umfasst."""
    zeilen: list[Sequence[Zelle]] = []
    titel: list[int] = []
    for einheit in u.einheiten:
        eigene = [zeile(e) for e in eintraege if getattr(e, "einheit_id") == einheit.id]
        if eigene and len(u.einheiten) > 1:
            titel.append(len(zeilen))
            zeilen.append([absatz(einheit.name, KOPF), *[""] * (len(eigene[0]) - 1)])
        zeilen += eigene
    return zeilen, titel


def _abschnitt(titel: str, tabelle: LongTable) -> list[Flowable]:
    """Überschrift mit Tabelle, die über Seiten laufen darf; am Seitenende beginnt der Abschnitt auf der nächsten Seite."""
    return [CondPageBreak(45 * mm), absatz(titel, ABSCHNITT), tabelle]


# --- Kopf ---

def _begehung(u: UebergabeRead) -> str:
    """Wann und mit wem begangen wurde. Ohne eigenen Termin gilt der Tag der Übergabe."""
    tag = u.termin_am or (None if u.nachgetragen else u.uebergeben_am)
    termin = " ".join(filter(None, (fmt_datum(tag) if tag else "", f"{u.termin_uhrzeit} Uhr" if u.termin_uhrzeit else "")))
    if not termin or u.nachgetragen:
        return termin
    return f"{termin}, {'nur eine Seite anwesend' if u.unterschrift == 'nicht_erschienen' else 'gemeinsam'}"


def _kopfdaten(u: UebergabeRead) -> Table:
    d, v = u.inhalt, u.vergleich
    auszug = u.art == "auszug"
    paare = [
        ("Mietsache", d.mietsache), ("Mieter", ", ".join(d.mieter)), ("Mietvertrag", d.mietvertrag),
        ("Einzug", f"Übergabe am {fmt_datum(v.uebergeben_am)}" if v is not None else ""),
        ("Rückgabetag (mit Schlüsseln)" if auszug else "Übergabe der Schlüssel", fmt_datum(u.uebergeben_am) if u.uebergeben_am else ""),
        ("Schlüsselrückgabe", d.schluesselrueckgabe), ("Begehung", _begehung(u)), ("In Vertretung des Vermieters", d.vertretung),
        ("Zeugen", ", ".join(d.zeugen)), ("Weitere Anwesende", d.anwesende), ("Neue Anschrift des Mieters", d.neue_anschrift),
    ]
    return angaben([(k, w) for k, w in paare if w], BREITE, BESCHRIFTUNG)


def _kopfdaten_leer(u: UebergabeRead) -> Table:
    """Bekannte Angaben gedruckt, alles andere mit Schreiblinie oder zum Ankreuzen."""
    d, v = u.inhalt, u.vergleich
    linie = Schreiblinien(1, 7 * mm)
    termin = f"{fmt_datum(u.termin_am) if u.termin_am else 'am ' + '_' * 16}{'' if u.termin_uhrzeit else ', um ' + '_' * 10 + ' Uhr'}" \
             f"{f', {u.termin_uhrzeit} Uhr' if u.termin_uhrzeit else ''}"
    zeilen: list[tuple[str, list[Flowable]]] = [
        (k, [absatz(w, ZELLE)]) for k, w in (
            ("Mietsache", d.mietsache), ("Mieter", ", ".join(d.mieter)), ("Mietvertrag", d.mietvertrag),
            ("Einzug", f"Übergabe am {fmt_datum(v.uebergeben_am)}" if v is not None else "")) if w]
    begehung: list[Flowable] = [absatz(termin, ZELLE), Kaestchen("gemeinsam", "nur Vermieterseite", "nur Mieterseite"),
                                Kaestchen("eine Seite trotz Termin nicht erschienen")]
    if u.art == "auszug":
        zeilen += [
            ("Rückgabetag (mit Schlüsseln)", [Kaestchen("noch nicht zurückgegeben", vorn="am " + "_" * 18 + ", um " + "_" * 8 + " Uhr")]),
            ("Schlüsselrückgabe", [Kaestchen("bei der Begehung", "Briefkasten", "anders: " + "_" * 26),
                                   absatz("entgegengenommen von: " + "_" * 36, ZELLE)]),
            ("Begehung", begehung),
        ]
    else:
        zeilen += [("Übergabe der Schlüssel", [linie]), ("Begehung", begehung)]
    zeilen += [(k, [absatz(w, ZELLE)]) for k, w in (("In Vertretung des Vermieters", d.vertretung), ("Zeugen", ", ".join(d.zeugen))) if w]
    zeilen.append(("Weitere Anwesende (Name, Funktion)", [absatz(d.anwesende, ZELLE)] if d.anwesende else [linie]))
    if u.art == "auszug":  # Mitmieter ziehen oft an verschiedene Orte
        zeilen += [("Neue Anschrift" + (f" von {n}" if len(d.mieter) > 1 else ""), [Schreiblinien(2)]) for n in d.mieter or [""]] \
            if not d.neue_anschrift else [("Neue Anschrift des Mieters", [absatz(d.neue_anschrift, ZELLE)])]
    tabelle = Table([[absatz(k, KLEIN), w] for k, w in zeilen], colWidths=[BESCHRIFTUNG * mm, BREITE - BESCHRIFTUNG * mm], hAlign="LEFT")
    tabelle.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    return tabelle


# --- Räume ---

def _laut_einzug(u: UebergabeRead) -> str:
    return f"Laut Einzugsprotokoll vom {fmt_datum(u.vergleich.uebergeben_am)}" if u.vergleich is not None else ""


def _raeume(u: UebergabeRead) -> LongTable:
    nummern: dict[str | None, list[int]] = {}
    for nummer, foto in enumerate(u.fotos, 1):
        nummern.setdefault(foto.raum_id, []).append(nummer)
    frueher = u.vergleich.raeume if u.vergleich is not None else None
    zeilen, zwischen = _nach_einheit(u, u.inhalt.raeume, lambda r: [
        r.name, *([frueher.get(r.id, "Keine Angabe")] if frueher is not None else []), raumtext(r), ", ".join(map(str, nummern.get(r.id, [])))])
    kopf = ["Raum", *([_laut_einzug(u)] if frueher is not None else []), "Heute festgestellt" if u.status == "entwurf" else "Festgestellt", "Fotos"]
    return _tabelle(kopf, zeilen, [36, *([48] if frueher is not None else []), 0, 18], zwischen=zwischen)


def _raum_leer(u: UebergabeRead, r: Raum | None) -> Table:
    """Ein Raum zum Ausfüllen: bekannte Angaben, wenige Kästchen und Schreiblinien. Bleibt auf einer Seite zusammen."""
    v = u.vergleich
    teile: list[list[Flowable]] = [[absatz(r.name if r else "Weiterer Raum: " + "_" * 30, ZELLE_FETT)]]
    if r is not None and r.pruefen:
        teile[0].append(absatz(f"Prüfen: {r.pruefen}", KLEIN))
    if r is not None and v is not None:
        teile.append([absatz(f"{_laut_einzug(u)}: {v.raeume.get(r.id, 'keine Angabe')}", ZELLE)])
    if r is not None and v is not None and r.id in v.vorschaeden:
        teile.append([Kaestchen("unverändert", "verschlimmert", "beseitigt", vorn="Schaden vom Einzug:")])
    teile.append([Kaestchen("keine neuen Auffälligkeiten" if v is not None else "nichts aufgefallen", "nur teilweise besichtigt", "nicht besichtigt")])
    if r is None or r.nutzung not in OHNE_WANDZUSTAND:
        teile.append([Kaestchen("frisch gestrichen", "Gebrauchsspuren", "stark abgenutzt oder beschädigt", vorn="Wände:")])
    teile.append([absatz("Feststellungen mit Ort und Größe, Nummern der Fotos:", KLEIN), Schreiblinien(3, 7.5 * mm)])
    tabelle = Table([[t] for t in teile], colWidths=[BREITE], hAlign="LEFT", splitInRow=1)
    tabelle.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), stil.FLAECHE_HELL), ("LINEBELOW", (0, 0), (-1, 0), stil.LINIE_STARK, stil.AKZENT),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, -1), (-1, -1), 3 * mm)]))
    return tabelle


def _raeume_leer(u: UebergabeRead) -> list[Flowable]:
    teile: list[Flowable] = []
    vorher: list[Flowable] = [absatz("Räume", ABSCHNITT)]  # Überschriften bleiben beim nächsten Raum
    for einheit in u.einheiten:
        eigene = [r for r in u.inhalt.raeume if r.einheit_id == einheit.id]
        if eigene and len(u.einheiten) > 1:
            vorher.append(absatz(einheit.name, KOPF))
        for r in eigene:
            teile.append(KeepTogether([*vorher, _raum_leer(u, r)]))
            vorher = []
    return [*teile, KeepTogether([*vorher, _raum_leer(u, None)])]


# --- Räumung, Schlüssel, Zähler ---

def _raeumung(u: UebergabeRead, leer: bool) -> list[Flowable]:
    if u.art != "auszug":
        return []
    d = u.inhalt
    if leer:
        return [KeepTogether([
            absatz("Räumung", ABSCHNITT), Kaestchen("vollständig geräumt", "nicht vollständig geräumt"), Kaestchen("besenrein", "nicht besenrein"),
            absatz("Zurückgelassene Sachen und Müll (was, wo, wie viel):", KLEIN), Schreiblinien(2), Spacer(1, 2 * mm),
            absatz("Einbauten und Veränderungen des Mieters, die noch da sind:", KLEIN), Schreiblinien(2)])]
    paare = [
        ("Zustand", ", ".join(filter(None, (RAEUMUNG_TEXT.get(d.raeumung or ""), REINIGUNG_TEXT.get(d.reinigung or ""))))),
        ("Zurückgelassene Sachen und Müll", d.zurueckgelassen), ("Einbauten und Veränderungen des Mieters", d.einbauten),
    ]
    paare = [(k, w) for k, w in paare if w]
    return [CondPageBreak(30 * mm), absatz("Räumung", ABSCHNITT), angaben(paare, BREITE, BESCHRIFTUNG)] if paare else []


def _schluessel(u: UebergabeRead, leer: bool) -> list[Flowable]:
    frueher = u.vergleich.schluessel if u.vergleich is not None else None
    zeilen, zwischen = _nach_einheit(u, u.inhalt.schluessel, lambda s: [
        s.bezeichnung, *([frueher.get(s.id, "Keine Angabe")] if frueher is not None else []),
        "" if leer or s.anzahl is None else str(s.anzahl), "" if leer else s.bemerkung])
    if leer:
        zeilen.append([""] * (4 if frueher is not None else 3))
    auszug = u.art == "auszug"
    kopf = ["Schlüssel", *([_laut_einzug(u)] if frueher is not None else []), "Anzahl zurück" if auszug else "Anzahl",
            "Nummer, Verbleib fehlender Schlüssel" if auszug else "Nummer, Anmerkung"]
    teile = _abschnitt("Schlüssel", _tabelle(kopf, zeilen, [46, *([40] if frueher is not None else []), 20, 0], hoehe=8 if leer else None,
                                             zwischen=zwischen))
    text = "Nach Angabe des Mieters gibt es keine weiteren Schlüssel und keine Nachschlüssel."
    if auszug and leer:
        return [KeepTogether([*teile[1:], Spacer(1, 1 * mm), Kaestchen(text)])]
    elif u.inhalt.keine_weiteren_schluessel:
        teile += [Spacer(1, 1 * mm), absatz(text, ZELLE)]
    return teile


def _zaehler(u: UebergabeRead, leer: bool) -> list[Flowable]:
    if leer:
        zeilen, zwischen = _nach_einheit(u, u.inhalt.zaehler, lambda z: [
            z.bezeichnung, ", ".join(filter(None, (z.nummer, z.ort))), "", absatz(f"in {z.masseinheit}" if z.masseinheit else "Einheit?", KLEIN),
            z.bemerkung])
        zeilen.append([""] * 5)
        return _abschnitt("Zählerstände", _tabelle(
            ["Zähler", "Nummer, Ort", "Nummer, falls anders", "Stand", "Foto-Nr., nicht ablesbar"], zeilen, [30, 38, 34, 32, 0], hoehe=10,
            zwischen=zwischen))
    zeilen, zwischen = _nach_einheit(u, u.inhalt.zaehler, lambda z: [
        z.bezeichnung, ", ".join(filter(None, (z.nummer, z.ort))), zaehlertext(z)])
    return _abschnitt("Zählerstände", _tabelle(["Zähler", "Nummer, Ort", "Stand"], zeilen, [44, 66, 0], zwischen=zwischen))


# --- Offene Fragen, Vereinbarungen, Unterschriften ---

def _punkt(p: OffenerPunkt) -> str:
    zusatz = ", ".join(filter(None, (p.wer, f"bis {fmt_datum(p.bis)}" if p.bis else "")))
    return p.was + (f" ({zusatz})" if zusatz else "")


def _zu_klaeren(u: UebergabeRead, leer: bool) -> list[Flowable]:
    punkte = [_punkt(p) for p in u.inhalt.offene_punkte if not p.vereinbarung]
    if not punkte and not leer:
        return []
    return [KeepTogether([
        absatz("Noch zu klären", ABSCHNITT), absatz("Nur festgehalten. Daraus folgt für keine Seite eine Verpflichtung.", KLEIN),
        *(absatz(f"- {p}", ZELLE) for p in punkte), *([Schreiblinien(3)] if leer else [])])]


def _vereinbarungen(u: UebergabeRead, leer: bool) -> list[Flowable]:
    zeilen: list[Sequence[Zelle]] = [[p.was, p.wer, fmt_datum(p.bis) if p.bis else ""] for p in u.inhalt.offene_punkte if p.vereinbarung]
    if not zeilen and not leer:
        return []
    teile = [absatz("Vereinbarungen", ABSCHNITT)]
    if u.status == "entwurf":
        teile.append(absatz(("Nur ausfüllen, wenn beide Seiten etwas verbindlich vereinbaren. " if leer else "")
                            + "Gilt nur mit den Unterschriften unter dieser Tabelle.", KLEIN))
    if leer:
        zeilen += [[""] * 3] * max(1, 3 - len(zeilen))
    teile += [Spacer(1, 1 * mm), _tabelle(["Was", "Wer", "Bis"], zeilen, [0, 40, 28], hoehe=9 if leer else None)]
    if u.status == "entwurf":
        teile.append(_felder([[absatz(f"Unterschrift {wer}", KLEIN)] for wer in ("Mieter", "Vermieter")]))
    return [KeepTogether(teile)]


def _felder(beschriftungen: list[list[Flowable]]) -> Table:
    """Unterschriftslinien, zwei nebeneinander."""
    felder: list[list[Flowable]] = [[
        Spacer(1, 13 * mm), HRFlowable(width=76 * mm, thickness=stil.LINIE_MITTEL, color=stil.BRIEF_TEXT, hAlign="LEFT", spaceBefore=0,
                                       spaceAfter=1 * mm), *b] for b in beschriftungen]
    if len(felder) % 2:
        felder.append([Spacer(1, 1)])
    return Table([list(paar) for paar in batched(felder, 2)], colWidths=[BREITE / 2] * 2,
                 style=[("LEFTPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "TOP")])


def _unterschriften(u: UebergabeRead, leer: bool) -> Table:
    """Je Mieter, für den Vermieter und für Zeugen ein Feld; im Ausdruck lassen sich Vertretung und Ablehnung ankreuzen."""
    d = u.inhalt
    vermieter = d.vermieter.split("\n")[0]
    vertretung = "in Vertretung: " + "_" * 24

    def feld(text: str, *kaestchen: str) -> list[Flowable]:
        return [absatz(f"Ort, Datum, {text}", KLEIN), *(Kaestchen(k) for k in kaestchen if leer)]

    felder = [feld(f"{n} (Mieter)" if n else "Mieter", vertretung, "Unterschrift abgelehnt") for n in d.mieter or [""]]
    if d.vertretung:
        felder.append(feld(f"{d.vertretung}\nin Vertretung " + (f"für {vermieter} (Vermieter)" if vermieter else "des Vermieters")))
    else:
        felder.append(feld(f"{vermieter} (Vermieter)" if vermieter else "Vermieter", vertretung))
    felder += [feld(f"{n} (Zeuge oder Zeugin)") for n in d.zeugen]
    if leer and not d.zeugen:
        felder.append([absatz("Ort, Datum, Zeuge oder Zeugin, falls dabei", KLEIN), absatz("Name, Anschrift:", KLEIN), Schreiblinien(1, 6 * mm)])
    return _felder(felder)


def _schluss(u: UebergabeRead, leer: bool) -> list[Flowable]:
    d = u.inhalt
    teile: list[Flowable] = []
    if u.status == "entwurf":  # Nach dem Abschließen gilt der Wortlaut des unterschriebenen Originals.
        teile += [absatz("Bedeutung dieses Protokolls", ABSCHNITT), absatz(BEDEUTUNG[u.art], ABSATZ)]
    if d.abweichende_ansichten and not leer:
        teile.append(absatz(f"Abweichende Ansichten: {d.abweichende_ansichten}", ABSATZ))
    kopie = "Der Mieter hat eine Kopie oder Fotos dieses Protokolls erhalten."
    if leer:
        teile += [Kaestchen("Fotos, Anzahl: " + "_" * 8, "weitere Blätter, Anzahl: " + "_" * 8, vorn="Anlagen:"), Kaestchen(kopie)]
    elif d.kopie_erhalten:
        teile.append(absatz(kopie, ABSATZ))
    if u.status == "entwurf":
        teile.append(_unterschriften(u, leer))
    else:
        teile.append(absatz(" ".join(filter(None, (UNTERSCHRIFT_TEXT.get(u.unterschrift), u.unterschrift_notiz))), ABSATZ))
    return teile


def pdf(u: UebergabeRead, *, leer: bool) -> bytes:
    d = u.inhalt
    name = "Übergabeprotokoll zum " + ("Auszug" if u.art == "auszug" else "Einzug")
    inhalt: list[Flowable] = [absatz(name, TITEL)]
    if u.status == "abgeschlossen":
        inhalt += [absatz("Abschrift der erfassten Angaben. Maßgeblich ist das unterschriebene Original." if u.unterschrift == "beide"
                          else "Abschrift der erfassten Angaben.", KLEIN), Spacer(1, 3 * mm)]
    inhalt.append(_kopfdaten_leer(u) if leer else _kopfdaten(u))
    if leer:
        inhalt += _raeume_leer(u)
    elif d.raeume:
        inhalt += _abschnitt("Räume", _raeume(u))
    inhalt += _raeumung(u, leer)
    if d.schluessel or leer:
        inhalt += _schluessel(u, leer)
    if d.zaehler:
        inhalt += _zaehler(u, leer)
    inhalt += [*_zu_klaeren(u, leer), *_vereinbarungen(u, leer), KeepTogether(_schluss(u, leer))]
    if u.nachtraege:
        inhalt += [absatz("Nachträge", ABSCHNITT), *(
            absatz(f"{fmt_datum(zeitbasis.ortszeit(n.erstellt_am).date())}: {n.text}", ABSATZ) for n in u.nachtraege)]
    if u.fotos and not leer:
        raum = {r.id: r.name for r in d.raeume}
        inhalt += [absatz(f"Fotos ({len(u.fotos)})", ABSCHNITT), absatz("\n".join(
            f"{n}. {raum.get(f.raum_id or '', 'Allgemein')}: {f.dateiname}" for n, f in enumerate(u.fotos, 1)), KLEIN)]
    ort = d.mietsache.split("\n")[0]
    return erzeugen(name, f"{name} Nr. {u.id} · {ort if len(ort) <= 75 else ort[:74] + '…'}", d.vermieter or "Vermieter", inhalt, brief=False)
