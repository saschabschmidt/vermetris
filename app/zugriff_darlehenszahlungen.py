"""Belegte Darlehenszahlungen ohne Rückgabe von Konto- oder Plandetails."""

import json
from datetime import date

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, joinedload

from app import zeitbasis
from app.models import Darlehen, darlehen_einheiten
from app.models_auth import DarlehenszahlungFreigabe
from app.models_extensions import BankUmsatz, BankZuordnung, DarlehensZahlung
from app.zugriff_finanzierung import ausdruecklich_finanzierte_einheiten, eindeutige_zuordnung
from app.zugriff_zeit import eigene_einheitsfenster, fenster_umfasst


def zahlungsbindung(zahlung: DarlehensZahlung, darlehen: Darlehen) -> str:
    return json.dumps([
        zahlung.id, darlehen.id, darlehen.immobilie_id, darlehen.erwerb_id, darlehen.einheit_ids,
        zahlung.datum.isoformat(), str(zahlung.betrag), zahlung.erstellt_am.isoformat(),
        zahlung.quelle, zahlung.bank_zuordnung_id,
    ], separators=(",", ":"))


def eindeutig_gebuchte_zahlungen(heute: date):
    z = DarlehensZahlung
    bankanteil = select(1).select_from(BankZuordnung).join(BankUmsatz, BankUmsatz.id == BankZuordnung.bankumsatz_id).where(
        BankZuordnung.id == z.bank_zuordnung_id, BankZuordnung.ziel == "darlehensrate",
        BankZuordnung.status == "bestaetigt", BankZuordnung.darlehen_id == z.darlehen_id,
        BankZuordnung.betrag == z.betrag, BankUmsatz.buchungstag == z.datum, BankUmsatz.waehrung == "EUR",
    ).correlate(z).exists()
    return (
        select(z, Darlehen).join(Darlehen, Darlehen.id == z.darlehen_id)
        .options(joinedload(Darlehen.einheiten))
        .where(
            z.datum <= heute, z.betrag > 0, eindeutige_zuordnung(),
            or_(and_(z.quelle == "manuell", z.bank_zuordnung_id.is_(None)), and_(z.quelle == "bank", bankanteil)),
        )
    )


def sichtbare_zahlungen(db: Session, benutzer_id: int | None, von: date, bis: date):
    z, f = DarlehensZahlung, DarlehenszahlungFreigabe
    q = (
        eindeutig_gebuchte_zahlungen(zeitbasis.heute()).add_columns(f.bindung)
        .join(f, f.zahlung_id == z.id).where(f.widerrufen_am.is_(None), z.datum.between(von, bis))
        .order_by(z.datum.desc(), z.id.desc())
    )
    if benutzer_id is not None:
        fenster = eigene_einheitsfenster(db, benutzer_id)
        unberechtigt = ausdruecklich_finanzierte_einheiten().correlate(Darlehen, z).where(
            ~fenster_umfasst(fenster, darlehen_einheiten.c.einheit_id, z.datum, z.datum)
        )
        q = q.where(~unberechtigt.exists())
    for zahlung, darlehen, bindung in db.execute(q).unique():
        if bindung == zahlungsbindung(zahlung, darlehen):
            yield {"darlehen_id": darlehen.id, "datum": zahlung.datum, "betrag": zahlung.betrag}
