"""Erfasste Ausgabenabflüsse und offene Beträge aus derselben Zahlungshistorie."""

from collections import defaultdict
from datetime import date
from decimal import Decimal
from itertools import groupby

from sqlalchemy import select
from sqlalchemy.orm import Query, Session

from app.geld import auf_cent
from app.models import Ausgabe, AusgabePosition, KostenVorlage
from app.models_extensions import BankUmsatz, BankZuordnung

NULL = Decimal("0.00")
IST_GRUNDSTEUERRATE = Ausgabe.vorlage.has(KostenVorlage.turnus == "individuell")


def bankanteile(db: Session, ausgabe_ids):
    q = select(BankZuordnung, BankUmsatz.buchungstag).join(
        BankUmsatz, BankUmsatz.id == BankZuordnung.bankumsatz_id,
    ).where(BankZuordnung.ausgabe_id.in_(ausgabe_ids), BankZuordnung.status == "bestaetigt").order_by(
        BankUmsatz.buchungstag, BankZuordnung.id,
    )
    je_ausgabe = defaultdict(list)
    for z, tag in db.execute(q):
        je_ausgabe[z.ausgabe_id].append((z, tag))
    return je_ausgabe


def positionen_zum_stichtag(a: Ausgabe, ps: list[AusgabePosition], teile: list, stichtag: date):
    """Verteilt jeden Bankanteil centgenau. Salden beziehen sich auf denselben Stichtag."""
    salden = {p.id: p.betrag for p in ps}
    gesamt = sum(salden.values(), NULL)
    ist = []
    if gesamt > 0 and teile and (
        a.bezahlt_am is None or any(z.ausgabe_bezahlt_gesetzt for z, _ in teile)
        or (a.grundsteuerbescheid_id is not None and sum(z.betrag for z, _ in teile) >= gesamt)
    ):
        kumuliert = NULL
        for z, tag in teile:
            if tag > stichtag:
                break
            positionssumme, voriger_anteil = NULL, NULL
            for p in ps:
                positionssumme += p.betrag
                anteil = (auf_cent(positionssumme * (kumuliert + z.betrag) / gesamt)
                          - auf_cent(positionssumme * kumuliert / gesamt))
                betrag = anteil - voriger_anteil
                salden[p.id] -= betrag
                if betrag:
                    ist.append((p, tag, betrag))
                voriger_anteil = anteil
            kumuliert += z.betrag
    elif a.bezahlt_am is not None and a.bezahlt_am <= stichtag:
        for p in ps:
            ist.append((p, a.bezahlt_am, p.betrag))
            salden[p.id] = NULL
    return ist, salden


def mit_bankanteilen(db: Session, abfrage: Query, bis: date):
    """Erwartet eine Abfrage mit den Spalten Ausgabe und AusgabePosition."""
    zeilen = abfrage.order_by(Ausgabe.id, AusgabePosition.id).all()
    bank = bankanteile(db, {a.id for a, _ in zeilen}) if zeilen else {}
    for a, gruppe in groupby(zeilen, key=lambda ap: ap[0]):
        positionen = [p for _, p in gruppe]
        ist, salden = positionen_zum_stichtag(a, positionen, bank.get(a.id, []), bis)
        yield a, positionen, ist, salden


def grundsteuerabfluesse(db: Session, objekt_ids):
    q = db.query(Ausgabe, AusgabePosition).join(AusgabePosition).filter(
        IST_GRUNDSTEUERRATE, Ausgabe.immobilie_id.in_(objekt_ids),
    )
    return {a.id: ist for a, _, ist, _ in mit_bankanteilen(db, q, date.max)}
