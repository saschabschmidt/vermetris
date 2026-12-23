"""Gemeinsamer Abgleich Bankumsatz ↔ Ausgabe.

Wann passt ein Ausgangsumsatz zu einer Rechnung? dieselbe Prüfung wie im Bankabgleich
(app/services/bankvorschlag.py, Block „Offene Ausgaben“), hier als gemeinsame Funktion,
damit Vorschläge schon beim Erfassen einer Ausgabe gemacht werden können.

Annahmeregel: mindestens 2 Gründe, oder ein Nicht-Betrags-Grund und die Ausgabe ist
mindestens so hoch wie der offene Umsatz (Betrag allein ist zu schwach).
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import Decimal
from functools import lru_cache
from typing import Optional

from sqlalchemy.orm import Session

from app.geld import auf_cent
from app.models_extensions import BankUmsatz, BankZuordnung, Bankkonto
from app.services import bankzuordnung as bz

NULL = Decimal("0.00")
BETRAG_GRUND = "Betrag entspricht der Rechnung"
NAME_GRUND = "Gegenseite entspricht dem Lieferanten"
NUMMER_GRUND = "Rechnungsnummer im Verwendungszweck"
SKONTO_MAX_PROZENT = Decimal("0.05")
FENSTER_VOR = 7       # Buchungstag höchstens 7 Tage vor Rechnungsdatum
FENSTER_NACH = 120   # Buchungstag höchstens 120 Tage nach Rechnungsdatum
MAX_TREFFER = 5

UMSCHRIFT = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue"})  # „ß“ wird schon durch casefold zu „ss“
RECHTSFORMEN = {"gmbh", "mbh", "ggmbh", "ag", "kg", "ohg", "gbr", "ug", "se", "eg", "ev", "ek", "kgaa", "co", "inh",
                "haftungsbeschraenkt"}
# Folgt eines dieser Wörter, ist der Name Teil einer Anschrift („TEST-Schneider-Weg 5“)
ANSCHRIFT = {"weg", "strasse", "str", "platz", "allee", "ring", "gasse", "ufer", "damm", "hof"}
DATUMSANGABE = re.compile(r"\d{1,2}[./-]\d{1,2}[./-]\d{2,4}|\d{1,2}[./-]\d{4}|\d{4}[./-]\d{1,2}([./-]\d{1,2})?")


def _norm(t: Optional[str]) -> str:
    return " ".join((t or "").split()).casefold()


def _enthaelt(text: str, wort: Optional[str]) -> bool:
    w = _norm(wort)
    return len(w) >= 3 and w in text


@lru_cache(maxsize=4096)  # die Sammelprüfung vergleicht dieselben Texte sehr oft
def worte(t: Optional[str]) -> tuple[str, ...]:
    """Wörter in einheitlicher Schreibweise: ohne Satzzeichen, Umlaute umschrieben („Müller“ = „MUELLER“)."""
    text = re.sub(r"\be\.\s*([vkg])\b\.?", r"e\1", _norm(t))  # „e.V.“, „e. K.“, „e.G.“
    return tuple(re.findall(r"[^\W_]+", text.translate(UMSCHRIFT)))


@lru_cache(maxsize=4096)
def namenskern(t: Optional[str]) -> tuple[str, ...]:
    """Wörter eines Namens ohne Rechtsform."""
    return tuple(w for w in worte(t) if w not in RECHTSFORMEN)


def _wortfolge_in(folge: tuple[str, ...], text: tuple[str, ...], ohne_anschrift: bool = False) -> bool:
    """Ganze Wörter in derselben Reihenfolge; sehr kurze Namen zählen nicht."""
    n = len(folge)
    return sum(map(len, folge)) >= 4 and any(
        text[i:i + n] == folge and not (ohne_anschrift and text[i + n:i + n + 1] and text[i + n] in ANSCHRIFT)
        for i in range(len(text) - n + 1))


def name_passt(a: Optional[str], b: Optional[str]) -> bool:
    """Ein Name enthält den anderen; Satzzeichen, Umschrift der Umlaute und eine fehlende Rechtsform sind unerheblich.

    Nennen beide eine Rechtsform und ist es nicht dieselbe, sind es verschiedene Unternehmen.
    """
    if _enthaelt(_norm(a), b) or _enthaelt(_norm(b), a):
        return True
    form_a, form_b = ({w for w in worte(t) if w in RECHTSFORMEN} for t in (a, b))
    if form_a and form_b and not form_a & form_b:
        return False
    kern_a, kern_b = namenskern(a), namenskern(b)
    return _wortfolge_in(kern_a, kern_b) or _wortfolge_in(kern_b, kern_a)


def nummer_im_text(nummer: Optional[str], text: Optional[str]) -> bool:
    """Rechnungsnummer im Text, auch mit anderen Trennzeichen („RE-2026/101“ = „RE 2026 101“).

    Zahlen unter vier Stellen und Jahreszahlen sind zu unspezifisch. Eine Nummer, die wie ein Datum aussieht („03/2026“),
    muss genau so und nicht als Teil eines Datums dastehen.
    """
    roh = _norm(nummer)
    teile = worte(nummer)
    laenge = sum(map(len, teile))
    if laenge < 3 or re.fullmatch(r"\d{3}|(19|20)\d\d", "".join(teile)):
        return False
    datum = DATUMSANGABE.fullmatch(roh) is not None
    davor, danach = (r"(?<!\d)(?<!\d[./-])", r"(?![./-]?\d)") if datum else (r"(?<!\d)", r"(?!\d)")
    if re.search(davor + re.escape(roh) + danach, _norm(text)):
        return True
    if datum or laenge < 5 or not any(z.isdigit() for t in teile for z in t):
        return False
    muster = r"(?<![^\W_])" + r"[\W_]*".join(map(re.escape, teile)) + r"(?![^\W_])"
    return re.search(muster, _norm(text).translate(UMSCHRIFT)) is not None


def _passt_name(lieferant: Optional[str], rechnungsnummer: Optional[str], u: BankUmsatz) -> bool:
    """Lieferant in der Gegenseite oder Rechnungsnummer im Verwendungszweck."""
    return (name_passt(lieferant, u.gegenpartei)
            or nummer_im_text(rechnungsnummer, f"{u.gegenpartei or ''} {u.verwendungszweck or ''}"))


def gruende(zahlbetrag: Decimal, lieferant: Optional[str], rechnungsnummer: Optional[str],
            umsatz: BankUmsatz, rest: Decimal) -> list[str] | None:
    """Gründe, warum der Umsatz zur Rechnung passt; None, wenn die Annahmeregel nicht greift."""
    g: list[str] = []
    if auf_cent(zahlbetrag) == rest:
        g.append(BETRAG_GRUND)
    if name_passt(lieferant, umsatz.gegenpartei):
        g.append(NAME_GRUND)
    elif g and _wortfolge_in(namenskern(lieferant), worte(umsatz.verwendungszweck), ohne_anschrift=True):
        # z. B. Zahlungsdienst als Gegenseite; zählt nur zusammen mit dem Betrag
        g.append("Lieferant im Verwendungszweck genannt")
    if nummer_im_text(rechnungsnummer, f"{umsatz.gegenpartei or ''} {umsatz.verwendungszweck or ''}"):
        g.append(NUMMER_GRUND)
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
