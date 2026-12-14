"""Kautionskonto je Mietvertrag (Entscheidung 3.5), getrennt vom Mietkonto.

§ 551 BGB: höchstens drei Monatsmieten ohne Betriebskostenvorauszahlungen;
Zahlung in drei gleichen Monatsraten möglich, die erste zu Beginn des
Mietverhältnisses, die weiteren mit den folgenden Mietzahlungen; Anlage getrennt
vom Vermögen des Vermieters. Vermetris weist auf Überschreitungen hin, entscheidet
aber nichts.
"""
from __future__ import annotations

from datetime import date
from decimal import ROUND_DOWN, Decimal

from fastapi import HTTPException

from app import zeitbasis
from app.geld import auf_cent
from app.models import Kautionsanteil, Mietvertrag
from app.services.mietkonto import NULL, faelligkeit, fmt_euro, monatserster, naechster_monat

TYPEN = {"zinsen": "Zinsen", "rueckzahlung": "Rückzahlung", "einbehalt": "Einbehalt"}


def anteil_fuer_zahlung(db, vertrag: Mietvertrag, anteil_id: int | None):
    """Kautionsanteil zu einer Kautionszahlung/-bewegung.

    Der Anteil muss zum Vertrag gehören (sonst 422); bei genau einem Anteil wird er
    automatisch gesetzt, bei mehreren ist die Angabe Pflicht (422); ohne Anteil leer.
    Wird von POST/PATCH /miete/zahlungen und der Bankzuordnung (kaution/kaution_rueckzahlung) genutzt.
    """
    if anteil_id is not None:
        anteil = db.get(Kautionsanteil, anteil_id)
        if anteil is None or anteil.mietvertrag_id != vertrag.id:
            raise HTTPException(status_code=422, detail="Der Kautionsanteil gehört nicht zu diesem Mietvertrag.")
        return anteil
    if len(vertrag.kautionsanteile) > 1:
        raise HTTPException(status_code=422, detail="Bitte den Kautionsanteil wählen (kautionsanteil_id).")
    return vertrag.kautionsanteile[0] if vertrag.kautionsanteile else None


def ratenplan(vertrag: Mietvertrag) -> list[tuple[date, Decimal]]:
    if len(vertrag.kautionsanteile) > 1:
        return []  # mehrere Anteile: kein gemeinsamer Ratenplan (Übersicht über Summen in kautionskonto)
    soll = auf_cent(vertrag.kaution) or NULL
    if soll <= 0:
        return []
    n = vertrag.kaution_raten or 1
    rate = (soll / n).quantize(Decimal("0.01"), rounding=ROUND_DOWN)
    raten = [rate] * n
    raten[-1] = soll - rate * (n - 1)  # Rundungsrest in die letzte Rate
    monat = monatserster(vertrag.startdatum)
    plan = []
    for i, betrag in enumerate(raten):
        if i == 0:
            plan.append((vertrag.startdatum, betrag))
        else:
            monat = naechster_monat(monat)
            plan.append((faelligkeit(vertrag, monat), betrag))
    return plan


def kautionskonto(vertrag: Mietvertrag, heute: date | None = None) -> dict:
    heute = heute or zeitbasis.heute()
    soll = auf_cent(vertrag.kaution) or NULL
    einzahlungen = sorted((z for z in vertrag.zahlungen if (z.art or "miete") == "kaution"), key=lambda z: (z.datum, z.id))
    eingezahlt = sum((auf_cent(z.betrag) for z in einzahlungen), NULL)
    summe = {t: sum((auf_cent(b.betrag) for b in vertrag.kautionsbewegungen if b.typ == t), NULL) for t in TYPEN}
    bestand = eingezahlt + summe["zinsen"] - summe["rueckzahlung"] - summe["einbehalt"]

    plan = []
    bezahlt_rest = eingezahlt
    for faellig, betrag in ratenplan(vertrag):
        gedeckt = min(betrag, max(bezahlt_rest, NULL))
        bezahlt_rest -= gedeckt
        status = "bezahlt" if gedeckt == betrag else ("ueberfaellig" if faellig < heute else ("teilweise" if gedeckt > 0 else "offen"))
        plan.append({"faellig_am": faellig, "betrag": betrag, "bezahlt": gedeckt, "status": status})

    hinweise: list[str] = []
    netto = netto_am_vertragsbeginn(vertrag)
    if soll > 0 and netto > 0 and soll > netto * 3:
        hinweise.append(
            f"Die Kaution von {fmt_euro(soll)} ist höher als drei Monatsmieten ohne Betriebskosten "
            f"(3 × {fmt_euro(netto)} = {fmt_euro(netto * 3)}, § 551 Abs. 1 BGB)."
        )
    if soll > 0 and not any(a.anlage for a in vertrag.kautionsanteile):
        hinweise.append("Noch keine Angaben zur Anlage der Kaution (getrennt vom eigenen Vermögen, § 551 Abs. 3 BGB).")
    if eingezahlt > soll > 0:
        hinweise.append(f"Es wurde {fmt_euro(eingezahlt - soll)} mehr Kaution eingezahlt als vereinbart.")

    if soll <= 0 and eingezahlt == 0:
        status = "keine"
    elif summe["rueckzahlung"] + summe["einbehalt"] > 0 and bestand == 0:
        status = "abgerechnet"
    elif eingezahlt >= soll:
        status = "vollstaendig"
    else:
        status = "offen"
    return {
        "mietvertrag_id": vertrag.id,
        "soll": soll,
        "raten": vertrag.kaution_raten or 1,
        "anlage": vertrag.kaution_anlage,
        "eingezahlt": eingezahlt,
        "zinsen": summe["zinsen"],
        "rueckzahlung": summe["rueckzahlung"],
        "einbehalt": summe["einbehalt"],
        "bestand": bestand,
        "offen": max(soll - eingezahlt, NULL),
        "status": status,
        "ratenplan": plan,
        "einzahlungen": [{"id": z.id, "datum": z.datum, "betrag": auf_cent(z.betrag), "kommentar": z.kommentar} for z in einzahlungen],
        "bewegungen": [{"id": b.id, "datum": b.datum, "typ": b.typ, "betrag": auf_cent(b.betrag), "notiz": b.notiz,
                        "kautionsanteil_id": b.kautionsanteil_id} for b in vertrag.kautionsbewegungen],
        "hinweise": hinweise,
    }


def netto_am_vertragsbeginn(vertrag: Mietvertrag) -> Decimal:
    """Nettokaltmiete (Kaltmiete + Stellplatzmiete) der ersten Kondition am Vertragsbeginn."""
    start_kondition = next((k for k in sorted(vertrag.konditionen, key=lambda k: k.gueltig_ab) if k.gueltig_ab <= vertrag.startdatum), None) \
        or (min(vertrag.konditionen, key=lambda k: k.gueltig_ab) if vertrag.konditionen else None)
    if not start_kondition:
        return NULL
    return (auf_cent(start_kondition.kaltmiete) or NULL) + (auf_cent(start_kondition.stellplatzmiete) or NULL)


def anteile_hinweise(vertrag: Mietvertrag) -> list[str]:
    """Hinweise zu den Kautionsanteilen; Höchstgrenze § 551 Abs. 1 über die Summe aller Anteile – nur Hinweis, keine Sperre."""
    hinweise: list[str] = []
    soll = auf_cent(vertrag.kaution) or NULL  # Summe der Anteile (abgeleitet)
    netto = netto_am_vertragsbeginn(vertrag)
    if soll > 0 and netto > 0 and soll > netto * 3:
        hinweise.append(
            f"Die Kautionsanteile ({fmt_euro(soll)}) sind höher als drei Monatsmieten ohne Betriebskosten "
            f"(3 × {fmt_euro(netto)} = {fmt_euro(netto * 3)}, § 551 Abs. 1 BGB)."
        )
    if soll > 0 and not any(a.anlage for a in vertrag.kautionsanteile):
        hinweise.append("Noch keine Angaben zur Anlage der Kaution (getrennt vom eigenen Vermögen, § 551 Abs. 3 BGB).")
    return hinweise


def anteil_eingezahlt(vertrag: Mietvertrag, anteil) -> Decimal:
    """Kautionseingänge (Zahlungen mit Art „kaution“) dieses Anteils."""
    return sum((auf_cent(z.betrag) for z in vertrag.zahlungen
                if (z.art or "miete") == "kaution" and z.kautionsanteil_id == anteil.id), NULL)


def anteil_bestand(vertrag: Mietvertrag, anteil) -> Decimal:
    """Bestand des Anteils: Einzahlungen + Zinsen − Rückzahlung − Einbehalt (nur seine Bewegungen)."""
    summe = {t: sum((auf_cent(b.betrag) for b in anteil.bewegungen if b.typ == t), NULL) for t in TYPEN}
    return anteil_eingezahlt(vertrag, anteil) + summe["zinsen"] - summe["rueckzahlung"] - summe["einbehalt"]


def rueckzahlung_vorschlag(anteil) -> dict:
    """Vorschlag des Rückzahlungsempfängers; bei Abtretung an den Dritten der Dritte (keine Buchung)."""
    if (anteil.rueckzahlung_an or "mieter") == "dritter":
        return {"an": "dritter", "name": anteil.rueckzahlung_name or "Dritter"}
    return {"an": "mieter", "name": anteil.partei.name if anteil.partei is not None else "gemeinsam"}


def verrechnungs_vorschlag(vertrag: Mietvertrag, betrag) -> list[dict]:
    """Verrechnung bei Vertragsende als Vorschlag (nie automatisch gebucht): anteilig nach Anteilshöhe, Rundung nach dem größten Rest."""
    from fractions import Fraction

    from app.services.q5.regeln import verteilen

    anteile = [a for a in vertrag.kautionsanteile if a.betrag is not None and a.betrag > 0]
    total_cent = sum((int(auf_cent(a.betrag) * 100) for a in anteile), 0)
    if not anteile or total_cent <= 0:
        return []
    cent = int((auf_cent(betrag) or NULL) * 100)
    quoten = {a.id: Fraction(int(auf_cent(a.betrag) * 100), total_cent) for a in anteile}
    teile = verteilen(cent, quoten)
    return [{"kautionsanteil_id": k, "betrag": float(Decimal(teile[k]) / 100)} for k in sorted(teile)]
