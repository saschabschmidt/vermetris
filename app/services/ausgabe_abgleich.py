"""Gemeinsamer Abgleich Bankumsatz ↔ Ausgabe (02.12.2026).

Wann passt ein Ausgangsumsatz zu einer Rechnung? dieselbe Prüfung wie im Bankabgleich
(app/services/bankvorschlag.py, Block „Offene Ausgaben“), hier als gemeinsame Funktion,
damit Vorschläge schon beim Erfassen einer Ausgabe gemacht werden können.

Annahmeregel: mindestens 2 Gründe, oder ein Nicht-Betrags-Grund und die Ausgabe ist
mindestens so hoch wie der offene Umsatz (Betrag allein ist zu schwach).
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session

from app.geld import auf_cent
from app.models_extensions import BankUmsatz, BankZuordnung, Bankkonto
from app.services import bankzuordnung as bz

NULL = Decimal("0.00")
BETRAG_GRUND = "Betrag entspricht der Rechnung"
SKONTO_MAX_PROZENT = Decimal("0.05")
FENSTER_VOR = 7       # Buchungstag höchstens 7 Tage vor Rechnungsdatum
FENSTER_NACH = 120   # Buchungstag höchstens 120 Tage nach Rechnungsdatum
MAX_TREFFER = 5


def _norm(t: Optional[str]) -> str:
    return " ".join((t or "").split()).casefold()


def _enthaelt(text: str, wort: Optional[str]) -> bool:
    w = _norm(wort)
    return len(w) >= 3 and w in text


def name_passt(a: Optional[str], b: Optional[str]) -> bool:
    return _enthaelt(_norm(a), b) or _enthaelt(_norm(b), a)


def _passt_name(lieferant: Optional[str], rechnungsnummer: Optional[str], u: BankUmsatz) -> bool:
    """Lieferant in der Gegenseite oder Rechnungsnummer im Verwendungszweck."""
    text = _norm(f"{u.gegenpartei or ''} {u.verwendungszweck or ''}")
    return (name_passt(lieferant, u.gegenpartei)
            or rechnungsnummer is not None and _enthaelt(text, rechnungsnummer))


def gruende(zahlbetrag: Decimal, lieferant: Optional[str], rechnungsnummer: Optional[str],
            umsatz: BankUmsatz, rest: Decimal) -> list[str] | None:
    """Gründe, warum der Umsatz zur Rechnung passt; None, wenn die Annahmeregel nicht greift."""
    g: list[str] = []
    text = _norm(f"{umsatz.gegenpartei or ''} {umsatz.verwendungszweck or ''}")
    if auf_cent(zahlbetrag) == rest:
        g.append(BETRAG_GRUND)
    if name_passt(lieferant, umsatz.gegenpartei):
        g.append("Gegenseite entspricht dem Lieferanten")
    if rechnungsnummer and _enthaelt(text, rechnungsnummer):
        g.append("Rechnungsnummer im Verwendungszweck")
    if auf_cent(zahlbetrag) >= rest and (len(g) >= 2 or (g and g[0] != BETRAG_GRUND)):
        return g
    return None


def bankvorschlaege(db: Session, datum: date, zahlbetrag: Decimal, lieferant: Optional[str] = None,
                    rechnungsnummer: Optional[str] = None, ausgabe_id: Optional[int] = None) -> list[dict]:
    """Passende nicht voll zugeordnete Ausgangsumsätze im Fenster [datum-7, datum+120].

    Umsätze, die schon dieser Ausgabe zugeordnet sind, bleiben außen vor.
    """
    zahlbetrag = auf_cent(zahlbetrag)
    if zahlbetrag <= 0:
        return []
    schon = ({z.bankumsatz_id for z in db.query(BankZuordnung).filter(
        BankZuordnung.status == "bestaetigt", BankZuordnung.ausgabe_id == ausgabe_id)} if ausgabe_id is not None else set())
    q = (db.query(BankUmsatz).filter(BankUmsatz.betrag < 0, BankUmsatz.buchungstag >= datum - timedelta(days=FENSTER_VOR),
                                     BankUmsatz.buchungstag <= datum + timedelta(days=FENSTER_NACH))
         .order_by(BankUmsatz.buchungstag.desc(), BankUmsatz.id.desc()))
    kontonamen = {k.id: k.name for k in db.query(Bankkonto).all()}
    treffer: list[dict] = []
    for u in q.all():
        if u.id in schon:
            continue
        rest = abs(auf_cent(u.betrag)) - bz.zugeordnet(u, db)
        if rest <= 0:
            continue
        g = gruende(zahlbetrag, lieferant, rechnungsnummer, u, rest)
        if g is None:
            continue
        skonto_differenz = None
        if rest < zahlbetrag and _passt_name(lieferant, rechnungsnummer, u):
            differenz = zahlbetrag - rest
            if differenz <= zahlbetrag * SKONTO_MAX_PROZENT:
                skonto_differenz = float(differenz)
        treffer.append({
            "umsatz_id": u.id, "buchungstag": u.buchungstag, "betrag": float(abs(auf_cent(u.betrag))), "rest": float(rest),
            "gegenpartei": u.gegenpartei, "verwendungszweck": (u.verwendungszweck or "")[:120],
            "kontoname": kontonamen.get(u.bankkonto_id, ""),
            "gruende": g, "skonto_differenz": skonto_differenz,
            "_tage": abs((u.buchungstag - datum).days),
        })
    treffer.sort(key=lambda t: (-len(t["gruende"]), t["_tage"], t["umsatz_id"]))
    for t in treffer:
        t.pop("_tage")
    return treffer[:MAX_TREFFER]
