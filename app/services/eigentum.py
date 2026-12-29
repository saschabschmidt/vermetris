"""Eigentum je Einheit.

- Anteile werden als Bruch gespeichert und je Einheit geprüft:
  Bruch über 0 bis 1, je Eigentümer und Einheit keine überlappenden Zeiträume,
  Summe zu keinem Zeitpunkt über 1. Unter 1 ist erlaubt (Erfassung in Schritten),
  ergibt aber einen Hinweis.
- Objektwerte: Haben alle Einheiten eines Objekts dieselben Eigentümer mit
  denselben Anteilen, gilt dieser Anteil für das Objekt (taggenau zeitgewichtet).
  Bei unterschiedlichem Eigentum je Einheit gewichten die Miteigentumsanteile (MEA)
  laut Teilungserklärung die Einheiten: Anteil am Objekt =
  Σ MEA der Einheit / Σ MEA aller Einheiten × Anteil an der Einheit. Fehlt bei einer
  Einheit die MEA, wird nichts verteilt und ein Hinweis ausgegeben.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from typing import Optional

from sqlalchemy.orm import Session

from app.models import Einheit, Immobilie
from app.models_extensions import EigentumsAnteil, Eigentuemer

TOLERANZ = Decimal("0.0001")
GEMISCHT = ("Die Einheiten haben unterschiedliche Eigentümer oder Anteile, aber nicht für alle Einheiten sind "
            "Miteigentumsanteile (MEA) erfasst. Ohne MEA lassen sich Objektwerte nicht verteilen; das Objekt ist "
            "hier deshalb nicht enthalten.")


class Regelverstoss(ValueError):
    pass


def bruch_parsen(text: str) -> Fraction:
    """„1/2“ oder „1“ → Bruch; sonst Regelverstoss."""
    roh = (text or "").replace(" ", "")
    try:
        if "/" in roh:
            z, n = roh.split("/", 1)
            f = Fraction(int(z), int(n))
        else:
            f = Fraction(int(roh))
    except (ValueError, ZeroDivisionError):
        raise Regelverstoss("Bitte den Anteil als Bruch angeben, z. B. 1/2 oder 1 für Alleineigentum.")
    if not (0 < f <= 1):
        raise Regelverstoss("Der Anteil muss über 0 und höchstens 1 sein, z. B. 1/2.")
    return f


def bruch(a: EigentumsAnteil) -> Fraction:
    return Fraction(a.zaehler, a.nenner)


def bruch_text(f: Fraction) -> str:
    return f"{f.numerator}/{f.denominator}"


def anteil_lesen(a: EigentumsAnteil) -> dict:
    return {
        "id": a.id, "einheit_id": a.einheit_id, "eigentuemer_id": a.eigentuemer_id,
        "zaehler": a.zaehler, "nenner": a.nenner, "anteil": f"{a.zaehler}/{a.nenner}",
        "prozent": round(100 * a.zaehler / a.nenner, 4), "gueltig_ab": a.gueltig_ab,
        "gueltig_bis": a.gueltig_bis, "erwerb_id": a.erwerb_id,
    }


def anteil_hinzufuegen(db: Session, einheit_id: int, eigentuemer_id: int, anteil: Fraction,
                      ab: date, bis: date | None, erwerb_id: int | None) -> EigentumsAnteil:
    pruefen(db, einheit_id, eigentuemer_id, anteil.numerator, anteil.denominator, ab, bis)
    zeile = EigentumsAnteil(
        einheit_id=einheit_id, eigentuemer_id=eigentuemer_id, zaehler=anteil.numerator, nenner=anteil.denominator,
        gueltig_ab=ab, gueltig_bis=bis, erwerb_id=erwerb_id,
    )
    db.add(zeile)
    return zeile


def _aktiv(a, tag: date) -> bool:
    return a.gueltig_ab <= tag and (a.gueltig_bis is None or tag <= a.gueltig_bis)


def _ueberlappen(a_ab: date, a_bis: Optional[date], b_ab: date, b_bis: Optional[date]) -> bool:
    return a_ab <= (b_bis or date.max) and b_ab <= (a_bis or date.max)


def pruefen(db: Session, einheit_id: int, eigentuemer_id: int, zaehler: int, nenner: int, ab: date, bis: Optional[date],
            ignorieren: Optional[int] = None) -> None:
    einheit = db.get(Einheit, einheit_id)
    if einheit is None:
        raise Regelverstoss("Einheit nicht gefunden.")
    if db.get(Eigentuemer, eigentuemer_id) is None:
        raise Regelverstoss("Eigentümer nicht gefunden.")
    if nenner <= 0 or not (0 < zaehler <= nenner):
        raise Regelverstoss("Der Anteil muss ein Bruch über 0 und höchstens 1 sein, z. B. 1/2.")
    if bis is not None and bis < ab:
        raise Regelverstoss("Das Ende liegt vor dem Beginn.")
    name = einheit.bezeichnung or einheit.typ
    andere = [a for a in db.query(EigentumsAnteil).filter(EigentumsAnteil.einheit_id == einheit_id) if a.id != ignorieren]
    for a in andere:
        if a.eigentuemer_id == eigentuemer_id and _ueberlappen(ab, bis, a.gueltig_ab, a.gueltig_bis):
            raise Regelverstoss(f"{name}: Für diesen Eigentümer gibt es im Zeitraum schon einen Anteil. Bitte den bestehenden beenden oder ändern.")
    neu = Fraction(zaehler, nenner)
    punkte = {ab} | {a.gueltig_ab for a in andere if _ueberlappen(ab, bis, a.gueltig_ab, a.gueltig_bis) and a.gueltig_ab >= ab}
    punkte |= {a.gueltig_bis + timedelta(days=1) for a in andere if a.gueltig_bis and ab <= a.gueltig_bis + timedelta(days=1) <= (bis or date.max)}
    for tag in sorted(punkte):
        summe = neu + sum((bruch(a) for a in andere if _aktiv(a, tag)), Fraction(0))
        if summe > 1:
            raise Regelverstoss(f"{name}: Am {tag:%d.%m.%Y} ergäben die Anteile zusammen {bruch_text(summe)}. Mehr als das Ganze ist nicht möglich.")


def summe_am(db: Session, einheit_id: int, tag: date) -> Fraction:
    return sum((bruch(a) for a in db.query(EigentumsAnteil).filter(EigentumsAnteil.einheit_id == einheit_id) if _aktiv(a, tag)), Fraction(0))


def einheiten_mit_eigentum_am(db: Session, einheit_ids: list[int], eigentuemer_ids: list[int], tag: date) -> set[int]:
    """Einheiten mit einem aktiven Anteil mindestens eines der angegebenen Eigentümer."""
    anteile = db.query(EigentumsAnteil).filter(
        EigentumsAnteil.einheit_id.in_(einheit_ids), EigentumsAnteil.eigentuemer_id.in_(eigentuemer_ids),
    )
    return {a.einheit_id for a in anteile if _aktiv(a, tag)}


def _einheit_im_jahr(anteile: list[EigentumsAnteil], jahr: int) -> dict[int, Fraction]:
    von, bis = date(jahr, 1, 1), date(jahr, 12, 31)
    tage_jahr = (bis - von).days + 1
    ergebnis: dict[int, Fraction] = {}
    for a in anteile:
        anf, ende = max(von, a.gueltig_ab), min(bis, a.gueltig_bis or bis)
        if anf > ende:
            continue
        ergebnis[a.eigentuemer_id] = ergebnis.get(a.eigentuemer_id, Fraction(0)) + bruch(a) * Fraction((ende - anf).days + 1, tage_jahr)
    return ergebnis


def _je_einheit_im_jahr(db: Session, einheiten: list[Einheit], jahr: int) -> list[dict[int, Fraction]]:
    alle = db.query(EigentumsAnteil).filter(EigentumsAnteil.einheit_id.in_([e.id for e in einheiten])).all()
    return [_einheit_im_jahr([a for a in alle if a.einheit_id == e.id], jahr) for e in einheiten]


def objekt_anteile_im_jahr(db: Session, immobilie_id: int, jahr: int,
                           einheit_ids: Optional[set[int]] = None) -> tuple[dict[int, Decimal], Optional[str]]:
    """Zeitanteiliger Anteil je Eigentümer am Objekt (0 bis 1), taggenau. Bei unterschiedlichem
    Eigentum je Einheit nach MEA gewichtet; ohne vollständige MEA leer und mit Hinweis.
    Mit `einheit_ids` nur für diese Einheiten (z. B. ein Aktenzeichen)."""
    einheiten = db.query(Einheit).filter(Einheit.immobilie_id == immobilie_id).order_by(Einheit.id).all()
    if einheit_ids is not None:
        einheiten = [e for e in einheiten if e.id in einheit_ids]
    if not einheiten:
        return {}, None
    je_einheit = _je_einheit_im_jahr(db, einheiten, jahr)
    if all(j == je_einheit[0] for j in je_einheit[1:]):
        gesamt = je_einheit[0]
    else:
        gewichte = mea_gewichte(einheiten)
        if gewichte is None:
            return {}, GEMISCHT
        gesamt = {}
        for e, j in zip(einheiten, je_einheit):
            for eid, f in j.items():
                gesamt[eid] = gesamt.get(eid, Fraction(0)) + gewichte[e.id] * f
    return {eid: Decimal(f.numerator) / Decimal(f.denominator) for eid, f in gesamt.items()}, None


def mea_gewichte(einheiten: list[Einheit]) -> Optional[dict[int, Fraction]]:
    """Gewicht jeder Einheit am Objekt nach MEA; None, wenn eine MEA fehlt."""
    if not einheiten or any(e.mea_zaehler is None or e.mea_nenner is None for e in einheiten):
        return None
    # Nachkommastellen (z. B. 4,888/1000) exakt: über Decimal in einen Bruch
    mea = {e.id: Fraction(Decimal(str(e.mea_zaehler))) / Fraction(Decimal(str(e.mea_nenner))) for e in einheiten}
    summe = sum(mea.values(), Fraction(0))
    if summe == 0:
        return None
    return {eid: f / summe for eid, f in mea.items()}


def anteile_im_jahr(db: Session, immobilie_id: int, jahr: int, einheit_ids: Optional[set[int]] = None) -> dict[int, Decimal]:
    return objekt_anteile_im_jahr(db, immobilie_id, jahr, einheit_ids)[0]


def aktuelle_eigentuemer(db: Session, immobilie_id: int, tag: date) -> list[tuple[str, str]]:
    """Heutige Eigentümer eines Objekts für Berichte: (Name, Anteil als Text)."""
    einheiten = db.query(Einheit).filter(Einheit.immobilie_id == immobilie_id).order_by(Einheit.id).all()
    je: dict[str, list[str]] = {}
    gleich = None
    for e in einheiten:
        aktiv = sorted(((a.eigentuemer.name, bruch(a)) for a in db.query(EigentumsAnteil).filter(EigentumsAnteil.einheit_id == e.id) if _aktiv(a, tag)))
        gleich = aktiv if gleich is None else (gleich if gleich == aktiv else False)
        for name, f in aktiv:
            je.setdefault(name, []).append(f"{e.bezeichnung or e.typ} {bruch_text(f)}")
    if gleich:
        return [(name, f"{bruch_text(f)} ({float(f) * 100:.2f} %)".replace(".", ",")) for name, f in gleich]
    return [(name, ", ".join(teile)) for name, teile in je.items()]


def _anteilig(wert, anteil: Decimal) -> Decimal:
    return (Decimal(str(wert)) * anteil).quantize(Decimal("0.01"))


def steuer_anteilig(a: dict, anteil: Decimal, name: str) -> dict:
    """Steueraufstellung eines Objekts auf den Anteil eines Eigentümers umrechnen."""
    from app.services.mietkonto import NULL

    neu = dict(a)
    neu["einnahmen"] = [{**x, "betrag": _anteilig(x["betrag"], anteil)} for x in a["einnahmen"]]
    neu["einnahmen_summe"] = sum((x["betrag"] for x in neu["einnahmen"]), NULL)
    neu["werbungskosten"] = []
    for g in a["werbungskosten"]:
        posten = [{**p, "betrag": _anteilig(p["betrag"], anteil)} for p in g["posten"]]
        neu["werbungskosten"].append({**g, "posten": posten, "summe": sum((p["betrag"] for p in posten), NULL)})
    neu["werbungskosten_summe"] = sum((g["summe"] for g in neu["werbungskosten"]), NULL)
    neu["afa"] = [{**z, "betrag": _anteilig(z["betrag"], anteil), "restwert": _anteilig(z["restwert"], anteil) if z["restwert"] is not None else None} for z in a["afa"]]
    neu["afa_summe"] = sum((z["betrag"] for z in neu["afa"]), NULL)
    neu["werbungskosten_gesamt"] = neu["werbungskosten_summe"] + neu["afa_summe"]
    neu["ergebnis"] = neu["einnahmen_summe"] - neu["werbungskosten_gesamt"]
    neu["nicht_abziehbar"] = [{**x, "betrag": _anteilig(x["betrag"], anteil)} for x in a["nicht_abziehbar"]]
    prozent = (anteil * 100).quantize(Decimal("0.01"))
    neu["name"] = f"{a['name']} – Anteil {name}"
    neu["hinweise"] = [
        f"Anteil von {name}: {str(prozent).replace('.', ',')} % (zeitanteilig, taggenau). Alle Beträge sind entsprechend umgerechnet.",
        "Nur rechnerische Modellverteilung des gesamten Jahresergebnisses. Dies ist keine "
        "steuerliche Einzelzuordnung von Einnahmen, Werbungskosten oder AfA. "
        "Insbesondere bei Eigentümerwechseln, individuellen Finanzierungskosten oder "
        "abweichenden wirtschaftlichen Zurechnungen darf dieser Wert nicht ungeprüft "
        "in eine Steuererklärung übernommen werden.",
    ] + list(a["hinweise"])
    return neu


WERTE = (("einnahmen", "summe"), ("ausgaben", "summe"), ("kapitaldienst", "summe"), ("cashflow", "nach_kapitaldienst"))


def _nach_einheiten(ue: dict, je_einheit: dict[int, dict[int, Decimal]], gemeinsam: dict[int, Decimal]) -> dict[int, dict[str, Decimal]]:
    """Werte je Eigentümer: Beträge einer Einheit mit dem Anteil an dieser Einheit, gemeinsame mit dem Anteil am Objekt."""
    teile = [(z, je_einheit[z["einheit_id"]]) for z in ue["einheiten"]] + [(ue["gemeinsam"], gemeinsam)]
    ergebnis: dict[int, dict[str, Decimal]] = {}
    for werte, anteile in teile:
        for eid, anteil in anteile.items():
            summe = ergebnis.setdefault(eid, {bereich: Decimal(0) for bereich, _ in WERTE})
            for bereich, feld in WERTE:
                summe[bereich] += Decimal(str(werte[bereich][feld])) * anteil
    return ergebnis


def _prozent(anteil: Decimal) -> str:
    return str((anteil * 100).quantize(Decimal("0.1"))).replace(".", ",")


def auswertung(db: Session, jahr: int, stichtag: date) -> dict:
    """Ergebnisse je Eigentümer und Objekt im Jahr (Bewirtschaftung und Steuer, anteilig)."""
    from app.services import steuer, uebersicht
    from app.services.q5 import alt_hinweis

    objekte = db.query(Immobilie).order_by(Immobilie.name).all()
    eigentuemer = {e.id: e for e in db.query(Eigentuemer).order_by(Eigentuemer.name)}
    je: dict[int, list] = {eid: [] for eid in eigentuemer}
    hinweise: list[str] = [
        "Die Werte je Eigentümer sind eine vereinfachte wirtschaftliche Modellverteilung "
        "(Jahressumme mal zeitgewichtetem Eigentumsanteil). Sie sind weder eine "
        "zahlungsbezogene Eigentümerabrechnung noch eine steuerlich belastbare "
        "Einkünftezurechnung. Bei Wechseln innerhalb des Jahres werden nicht "
        "die tatsächlichen Buchungszeitpunkte verteilt."
    ]
    for o in objekte:
        anteile, mea_fehlt = objekt_anteile_im_jahr(db, o.id, jahr)
        einheiten = db.query(Einheit).filter(Einheit.immobilie_id == o.id).order_by(Einheit.id).all()
        je_einheit = {e.id: {eid: Decimal(f.numerator) / Decimal(f.denominator) for eid, f in j.items()}
                      for e, j in zip(einheiten, _je_einheit_im_jahr(db, einheiten, jahr))} if einheiten else {}
        if not anteile and not mea_fehlt:
            if eigentuemer:
                hinweise.append(f"Für „{o.name}“ sind im Jahr {jahr} keine Eigentümer erfasst; das Objekt ist niemandem zugeordnet.")
            continue
        if mea_fehlt:
            for einheit in einheiten:
                an_einheit = sum(je_einheit[einheit.id].values(), Decimal(0))
                if an_einheit < 1 - TOLERANZ:
                    hinweise.append(f"Für „{o.name}“, {einheit.bezeichnung or einheit.typ} sind im Jahr {jahr} nur {_prozent(an_einheit)} % zugeordnet.")
        else:
            abgedeckt = sum(anteile.values(), Decimal(0))
            if abgedeckt < 1 - TOLERANZ:
                hinweise.append(f"Für „{o.name}“ sind im Jahr {jahr} nur {_prozent(abgedeckt)} % zugeordnet.")
        ue = uebersicht.objekt_uebersicht(db, o, jahr, stichtag)
        verteilt = _nach_einheiten(ue, je_einheit, anteile)
        if any(ue["tilgungsersatz"].values()):
            hinweise.append(f"„{o.name}“: Im Cashflow stecken auch Beiträge oder Auszahlungen eines Tilgungsersatzes; sie zählen nicht zum Kapitaldienst.")
        if mea_fehlt:
            offen = any(ue["gemeinsam"][bereich][feld] for bereich, feld in WERTE)
            hinweise.append(
                f"„{o.name}“: Die Einheiten haben unterschiedliche Eigentümer oder Anteile, aber nicht für alle Einheiten sind "
                "Miteigentumsanteile (MEA) erfasst. Enthalten sind nur die Beträge der einzelnen Einheiten; "
                + ("gemeinsame Beträge des Hauses und der steuerliche Modellwert fehlen." if offen else "der steuerliche Modellwert fehlt."))
        gesperrt, steuer_hinweis = alt_hinweis(db, o.id, jahr)
        if steuer_hinweis:
            hinweise.append(f"„{o.name}“: {steuer_hinweis}")
        st = None if gesperrt or mea_fehlt else steuer.aufstellung(db, o, jahr)
        for eid, werte in verteilt.items():
            anteil = anteile.get(eid)
            je[eid].append({
                "immobilie_id": o.id, "name": o.name, "anteil": None if anteil is None else float(anteil),
                **{bereich: float(_anteilig(wert, Decimal(1))) for bereich, wert in werte.items()},
                "steuer_ergebnis": None if st is None or anteil is None else float(_anteilig(st["ergebnis"], anteil)),
            })
    liste = []
    for eid, e in eigentuemer.items():
        zeilen = je[eid]
        liste.append({"eigentuemer_id": eid, "name": e.name, "objekte": zeilen,
                      **{f: round(sum(z[f] for z in zeilen), 2) for f in ("einnahmen", "ausgaben", "kapitaldienst", "cashflow")},
                      "steuer_ergebnis": None if any(z["steuer_ergebnis"] is None for z in zeilen) else round(sum(z["steuer_ergebnis"] for z in zeilen), 2)})
    return {"jahr": jahr, "eigentuemer": liste, "hinweise": hinweise}
