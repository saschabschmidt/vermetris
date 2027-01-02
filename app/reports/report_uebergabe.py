"""Übergabeprotokoll als PDF: zum Ausfüllen von Hand oder mit den erfassten Angaben.

Das Protokoll hält nur fest, was zu sehen war. Es enthält keine Anerkenntnisse, Verzichte oder neuen Pflichten; beim
Auszug behält sich der Vermieter seine Ansprüche vor. Von der Kaution ist nie die Rede, damit nichts als Zusage gelesen
wird. Ob beide Seiten bei der Begehung waren, wird vor Ort angekreuzt, weil eine vorgedruckte Bestätigung wenig wert
wäre (§ 309 Nr. 12 BGB). Interne Hinweise und Notizen stehen nie darin.
"""
from __future__ import annotations

from collections.abc import Sequence

from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import CondPageBreak, Flowable, HRFlowable, KeepTogether, LongTable, Paragraph, Spacer, Table, TableStyle

from app import zeitbasis
from app.reports import stil
from app.reports.brief import ABSATZ, BREITE, KLEIN, KOPF, TITEL, ZELLE, ZELLE_FETT, absatz, angaben, erzeugen
from app.schemas_uebergabe import Raum, UebergabeRead
from app.services.mietkonto import fmt_datum
from app.services.uebergabe import OHNE_WANDZUSTAND, raumtext, zaehlertext

ABSCHNITT = ParagraphStyle("Abschnitt", parent=ZELLE_FETT, fontSize=10, leading=13, textColor=stil.AKZENT,
                           spaceBefore=4 * mm, spaceAfter=1.5 * mm)
KASTEN = "□" if stil.UNICODE else "[ ]"
STRICH = "–" if stil.UNICODE else "-"
BEDEUTUNG = {
    "einzug": "Dieses Protokoll hält fest, was bei der Begehung zu sehen war. Keine Seite erkennt damit Ansprüche an oder verzichtet auf sie. "
              "Nicht besichtigte Räume sind als solche genannt.",
    "auszug": "Dieses Protokoll hält den Zustand bei der Rückgabe fest. Die Unterschriften bestätigen die Feststellungen, aber nicht, wer einen "
              "Schaden verursacht hat oder bezahlt. Mit der Rücknahme der Schlüssel erkennt der Vermieter den Zustand nicht als vertragsgemäß an. "
              "Er behält sich alle Ansprüche aus dem Mietverhältnis vor, auch wegen Schäden, die bei der Begehung nicht zu erkennen waren.",
}
UNTERSCHRIFT_TEXT = {"beide": "Beide Seiten haben das Protokoll unterschrieben.", "verweigert": "Eine Unterschrift wurde verweigert.",
                     "nicht_erschienen": "Zum Termin ist nur eine Seite erschienen."}

type Zelle = str | Paragraph | list[Paragraph]


def _kaesten(*texte: str) -> str:
    """Ankreuzfelder, deren Kasten nie von seinem Text getrennt wird."""
    return "\u00a0\u00a0 ".join(f"{KASTEN} {t}".replace(" ", "\u00a0") for t in texte)


def _tabelle(kopf: Sequence[str], zeilen: list[Sequence[Zelle]], breiten: Sequence[float], *, hoehe: float | None = None,
             zwischen: Sequence[int] = ()) -> LongTable:
    """Breite 0 teilt den Rest gleichmäßig auf; ``hoehe`` lässt Platz zum Schreiben, ``zwischen`` sind Zeilen mit Zwischentitel."""
    rest = (BREITE - sum(breiten) * mm) / max(1, breiten.count(0))
    inhalt: list[Sequence[Zelle]] = [[absatz(k, KOPF) for k in kopf]]
    inhalt += [[absatz(c, ZELLE_FETT if i == 0 else ZELLE) if isinstance(c, str) else c for i, c in enumerate(z)] for z in zeilen]
    tabelle = LongTable(
        inhalt, colWidths=[b * mm if b else rest for b in breiten], repeatRows=1, hAlign="LEFT",
        # Lange Angaben brauchen mehr als zwei Zeilen und bestimmen die Höhe selbst.
        rowHeights=[None, *(None if n in zwischen or any(isinstance(c, str) and len(c) > 40 for c in z) else hoehe * mm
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


def _begehung(u: UebergabeRead, leer: bool) -> str:
    """Wann und mit wem begangen wurde. Ohne eigenen Termin gilt der Tag der Übergabe."""
    tag = u.termin_am or (None if leer or u.nachgetragen else u.uebergeben_am)
    termin = " ".join(filter(None, (fmt_datum(tag) if tag else "", f"{u.termin_uhrzeit} Uhr" if u.termin_uhrzeit else "")))
    if leer:
        return f"{termin or 'am ' + '_' * 24}\n{_kaesten('gemeinsam', 'nur eine Seite anwesend')}"
    if not termin or u.nachgetragen:
        return termin
    return f"{termin}, {'nur eine Seite anwesend' if u.unterschrift == 'nicht_erschienen' else 'gemeinsam'}"


def _kopfdaten(u: UebergabeRead, leer: bool) -> Table:
    d, v = u.inhalt, u.vergleich
    auszug = u.art == "auszug"
    paare = [("Mietsache", d.mietsache), ("Mieter", ", ".join(d.mieter)), ("Mietvertrag", d.mietvertrag)]
    if v is not None:
        paare.append(("Einzug", f"Übergabe am {fmt_datum(v.uebergeben_am)}"))
    paare += [
        ("Rückgabetag (mit Schlüsseln)" if auszug else "Übergabe der Schlüssel", fmt_datum(u.uebergeben_am) if u.uebergeben_am and not leer else ""),
        ("Begehung", _begehung(u, leer)),
        *([("In Vertretung des Vermieters", d.vertretung)] if d.vertretung else []), *([("Zeugen", ", ".join(d.zeugen))] if d.zeugen else []),
        ("Weitere Anwesende", "" if leer else d.anwesende),
    ]
    if auszug:
        paare.append(("Neue Anschrift des Mieters (für die Abrechnung)", "" if leer else d.neue_anschrift))
    if not leer:
        paare = [(k, w) for k, w in paare if w]
    tabelle = angaben(paare, BREITE, 48)
    if leer:  # Schreiblinien für offene Angaben
        tabelle.setStyle(TableStyle([b for n, (_, w) in enumerate(paare) if not w for b in (
            ("LINEBELOW", (1, n), (1, n), stil.LINIE_MITTEL, stil.BRIEF_GRAU), ("TOPPADDING", (0, n), (-1, n), 9))]))
    return tabelle


def _raeume(u: UebergabeRead, leer: bool) -> LongTable:
    nummern: dict[str | None, list[int]] = {}
    for nummer, foto in enumerate(u.fotos, 1):
        nummern.setdefault(foto.raum_id, []).append(nummer)
    frueher = u.vergleich.raeume if u.vergleich is not None else None

    def zeile(r: Raum) -> Sequence[Zelle]:
        name = [absatz(r.name, ZELLE_FETT), *([absatz(r.pruefen, KLEIN)] if leer and r.pruefen else [])]
        if leer:
            felder = [absatz(_kaesten("nichts aufgefallen", "nicht besichtigt"), KLEIN)]
            if r.nutzung not in OHNE_WANDZUSTAND:
                felder.append(absatz("Wände: " + _kaesten("frisch gestrichen", "gebraucht", "renovierungsbedürftig"), KLEIN))
            heute: Zelle = [*felder, absatz("\n\n\n", ZELLE)]
        else:
            heute = raumtext(r)
        fotos = "" if leer else ", ".join(map(str, nummern.get(r.id, [])))
        return [name, *([frueher.get(r.id, STRICH)] if frueher is not None else []), heute, fotos]

    zeilen, zwischen = _nach_einheit(u, u.inhalt.raeume, zeile)
    if leer:  # für Räume, an die vorher niemand gedacht hat
        zeilen += [["", *([""] if frueher is not None else []), absatz("\n\n\n", ZELLE), ""]] * 2
    spalte = "Heute festgestellt" if u.status == "entwurf" else "Festgestellt"
    kopf = ["Raum", *(["Beim Einzug festgehalten"] if frueher is not None else []), spalte, "Fotos"]
    return _tabelle(kopf, zeilen, [38, *([48] if frueher is not None else []), 0, 14], zwischen=zwischen)


def _schluessel(u: UebergabeRead, leer: bool) -> LongTable:
    frueher = u.vergleich.schluessel if u.vergleich is not None else None
    zeilen, zwischen = _nach_einheit(u, u.inhalt.schluessel, lambda s: [
        s.bezeichnung, *([frueher.get(s.id, STRICH)] if frueher is not None else []),
        "" if leer or s.anzahl is None else str(s.anzahl), "" if leer else s.bemerkung])
    if leer:
        zeilen += [[""] * (4 if frueher is not None else 3)] * 2
    kopf = ["Schlüssel", *(["Beim Einzug"] if frueher is not None else []), "Anzahl zurück" if u.art == "auszug" else "Anzahl", "Anmerkung"]
    return _tabelle(kopf, zeilen, [50, *([32] if frueher is not None else []), 20, 0], hoehe=8 if leer else None, zwischen=zwischen)


def _zaehler(u: UebergabeRead, leer: bool) -> LongTable:
    zeilen, zwischen = _nach_einheit(u, u.inhalt.zaehler, lambda z: [
        z.bezeichnung, ", ".join(filter(None, (z.nummer, z.ort))), *([""] if leer else []),
        " · ".join(filter(None, (z.masseinheit and f"in {z.masseinheit}", z.bemerkung))) if leer else zaehlertext(z)])
    if leer:
        zeilen.append([""] * 4)
    kopf = ["Zähler", "Nummer, Ort", *(["Nummer, falls anders"] if leer else []), "Stand"]
    return _tabelle(kopf, zeilen, [34, 46, 42, 0] if leer else [44, 66, 0], hoehe=9 if leer else None, zwischen=zwischen)


def _zurueckgelassen(u: UebergabeRead, leer: bool) -> list[Flowable]:
    if u.art != "auszug" or not (leer or u.inhalt.zurueckgelassen):
        return []
    inhalt = [absatz(_kaesten("nichts, vollständig geräumt", "folgende Sachen:"), ABSATZ), Spacer(1, 16 * mm)] if leer else [
        absatz(u.inhalt.zurueckgelassen, ABSATZ)]
    return [KeepTogether([absatz("Zurückgelassene Sachen und Müll", ABSCHNITT), *inhalt])]


def _unterschriften(u: UebergabeRead, leer: bool) -> Table:
    """Je Mieter, für den Vermieter und für Zeugen ein Feld; im Ausdruck lässt sich eine Vertretung von Hand eintragen."""
    d = u.inhalt
    vermieter = d.vermieter.split("\n")[0]
    name = "Name: " + "_" * 24
    vertretung = f"\n{KASTEN} in Vertretung, {name}" if leer else ""
    texte = [f"{n} (Mieter){vertretung}" if d.mieter else f"Mieter{vertretung}" for n in d.mieter or [""]]
    if d.vertretung:
        texte.append(f"{d.vertretung}\nin Vertretung " + (f"für {vermieter} (Vermieter)" if vermieter else "des Vermieters"))
    else:
        texte.append((f"{vermieter} (Vermieter)" if vermieter else "Vermieter") + vertretung)
    texte += [f"{n} (Zeuge oder Zeugin)" for n in d.zeugen]
    if leer and not d.zeugen:
        texte.append(f"Zeuge oder Zeugin, falls dabei\n{name}")
    felder = [[Spacer(1, 13 * mm), HRFlowable(width=70 * mm, thickness=stil.LINIE_MITTEL, color=stil.BRIEF_TEXT, hAlign="LEFT",
                                              spaceBefore=0, spaceAfter=1 * mm), absatz(f"Ort, Datum, {t}", KLEIN)] for t in texte]
    if len(felder) % 2:
        felder.append([Spacer(1, 1)])
    return Table([felder[i:i + 2] for i in range(0, len(felder), 2)], colWidths=[BREITE / 2] * 2,
                 style=[("LEFTPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "TOP")])


def _schluss(u: UebergabeRead, leer: bool) -> list[Flowable]:
    d = u.inhalt
    punkte: list[Sequence[Zelle]] = [[p.was, p.wer, fmt_datum(p.bis) if p.bis else ""] for p in d.offene_punkte]
    if leer:
        punkte += [[""] * 3] * (2 if punkte else 3)
    teile: list[Flowable] = []
    if punkte:
        teile += [absatz("Offene Punkte", ABSCHNITT), _tabelle(["Was", "Wer", "Bis"], punkte, [0, 34, 26], hoehe=9 if leer else None)]
    teile += [absatz("Bedeutung dieses Protokolls", ABSCHNITT), absatz(BEDEUTUNG[u.art], ABSATZ)]
    if leer:  # Platz für handschriftliche Zusätze, ohne zu Einwänden einzuladen
        teile.append(Spacer(1, 12 * mm))
    elif d.abweichende_ansichten:
        teile.append(absatz(f"Abweichende Ansichten: {d.abweichende_ansichten}", ABSATZ))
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
    inhalt.append(_kopfdaten(u, leer))
    if d.raeume or leer:
        inhalt += _abschnitt("Räume", _raeume(u, leer))
    inhalt += _zurueckgelassen(u, leer)
    if d.schluessel or leer:
        inhalt += _abschnitt("Schlüssel", _schluessel(u, leer))
    if d.zaehler:
        inhalt += _abschnitt("Zählerstände", _zaehler(u, leer))
    inhalt.append(KeepTogether(_schluss(u, leer)))
    if u.nachtraege:
        inhalt += [absatz("Nachträge", ABSCHNITT), *(
            absatz(f"{fmt_datum(zeitbasis.ortszeit(n.erstellt_am).date())}: {n.text}", ABSATZ) for n in u.nachtraege)]
    if u.fotos and not leer:
        raum = {r.id: r.name for r in d.raeume}
        inhalt += [absatz("Fotos", ABSCHNITT), absatz("\n".join(
            f"{n}. {raum.get(f.raum_id or '', 'Allgemein')}: {f.dateiname}" for n, f in enumerate(u.fotos, 1)), KLEIN)]
    ort = d.mietsache.split("\n")[0]
    return erzeugen(name, f"{name} · {ort if len(ort) <= 80 else ort[:79] + '…'}", d.vermieter or "Vermieter", inhalt, brief=False)
