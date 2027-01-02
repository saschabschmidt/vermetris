"""Abgelegte Belege, die noch zu keiner Ausgabe gehören, zu einem Bankausgang wiederfinden.

Beträge und Rechnungsnummern eines Dokuments sind nicht erfasst. Verglichen werden deshalb Dateiname, Beschreibung
und Dokumentdatum mit dem Umsatz. Ein Vorschlag bucht nichts; Kategorie und Bestätigung bleiben beim Benutzer.
"""
from __future__ import annotations

import re
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.geld import auf_cent
from app.models import Ausgabe, AusgabeGruppe, ErwerbNebenkosten, Grundsteuerbescheid, MassnahmeAngebot
from app.models_extensions import BankUmsatz, Dokument
from app.models_weg import WegAbrechnung, Wirtschaftsplan
from app.services import ausgabe_abgleich
from app.services import bankzuordnung as bz

KATEGORIEN = ("rechnung", "abrechnung", "weg_abrechnung", "sonstiges")
MAX_TREFFER = 5


def _betrag_im_text(betrag: Decimal, text: str) -> bool:
    """Betrag mit Cent in deutscher oder technischer Schreibweise („1.234,56“, „1234,56“, „1234.56“)."""
    glatt = f"{betrag:.2f}"
    deutsch = f"{betrag:,.2f}".translate(str.maketrans(",.", ".,"))
    return any(re.search(rf"(?<!\d)(?<!\d[.,]){re.escape(s)}(?!\d)", text)
               for s in {glatt, glatt.replace(".", ","), deutsch})


def _nummern(zweck: str) -> list[str]:
    """Angaben im Verwendungszweck, die Rechnungs- oder Kundennummern sein können; Datumsangaben zählen nicht."""
    return [n for n in re.findall(r"[^\W_](?:[\w/.-]*[^\W_])?", zweck)
            if sum(z.isalnum() for z in n) >= 5 and any(z.isdigit() for z in n) and not ausgabe_abgleich.DATUMSANGABE.fullmatch(n)]


def vorschlaege(db: Session, u: BankUmsatz) -> list[dict]:
    from app.api.ausgaben import _beleg_objekte  # gleiche Regel wie beim Speichern der Ausgabe

    rest = abs(auf_cent(u.betrag)) - bz.zugeordnet(u, db)
    if u.betrag >= 0 or rest <= 0:
        return []
    name = {w for w in ausgabe_abgleich.namenskern(u.gegenpartei) if len(w) >= 5}
    nummern = _nummern(u.verwendungszweck or "")
    frueh = u.buchungstag - timedelta(days=ausgabe_abgleich.FENSTER_NACH)
    spaet = u.buchungstag + timedelta(days=ausgabe_abgleich.FENSTER_VOR)
    q = db.query(Dokument).filter(
        Dokument.geloescht_am.is_(None), Dokument.kategorie.in_(KATEGORIEN),
        or_(Dokument.dokument_datum.is_(None), Dokument.dokument_datum.between(frueh, spaet)))
    # Dokumente, die schon als Kostenbeleg, Angebot oder WEG-Unterlage dienen
    for spalte in (Ausgabe.dokument_id, AusgabeGruppe.dokument_id, Grundsteuerbescheid.dokument_id, ErwerbNebenkosten.beleg_dokument_id,
                   MassnahmeAngebot.dokument_id, WegAbrechnung.dokument_id, Wirtschaftsplan.dokument_id):
        q = q.filter(Dokument.id.not_in(select(spalte).where(spalte.isnot(None))))
    treffer: list[tuple[int, int, dict]] = []
    for d in q.order_by(Dokument.id.desc()):
        text = f"{d.dateiname} {d.beschreibung or ''}"
        g = []
        if _betrag_im_text(rest, text):
            g.append("Betrag im Beleg genannt")
        if any(ausgabe_abgleich.nummer_im_text(n, text) for n in nummern):
            g.append("Nummer aus dem Verwendungszweck im Beleg genannt")
        if name & set(ausgabe_abgleich.worte(text)):
            g.append("Name der Gegenseite im Beleg genannt")
            if len(g) == 1 and d.dokument_datum is None:
                continue  # der Name allein trifft jeden Beleg desselben Lieferanten
        if not g:
            continue
        objekte = _beleg_objekte(db, d)
        if len(objekte) != 1:
            continue
        abstand = abs((u.buchungstag - d.dokument_datum).days) if d.dokument_datum else ausgabe_abgleich.FENSTER_NACH
        treffer.append((-len(g), abstand, {
            "dokument_id": d.id, "dateiname": d.dateiname, "beschreibung": d.beschreibung, "dokument_datum": d.dokument_datum,
            "immobilie_id": next(iter(objekte)), "einheit_id": d.objekt_id if d.objekt_typ == "einheit" else None, "gruende": g}))
    treffer.sort(key=lambda t: t[:2])
    return [t for *_, t in treffer[:MAX_TREFFER]]
