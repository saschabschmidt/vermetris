"""Bankdaten aus nachgewiesener Kontoinhaberschaft, unabhängig vom Objektbestand."""


from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import zeitbasis
from app.models_auth import BankkontoInhaberschaft, BenutzerEigentuemer
from app.models_extensions import BankUmsatz
from app.zugriff_zeit import aktive_zuordnung


def bankkonto_sichtbar(benutzer_id: int, bankkonto_id, buchungstag):
    zuordnung, inhaber = BenutzerEigentuemer, BankkontoInhaberschaft
    return (
        select(1).select_from(inhaber)
        .join(zuordnung, zuordnung.eigentuemer_id == inhaber.eigentuemer_id)
        .where(
            *aktive_zuordnung(benutzer_id, zeitbasis.heute()),
            inhaber.bankkonto_id == bankkonto_id,
            inhaber.widerrufen_am.is_(None), inhaber.von <= buchungstag,
            or_(inhaber.bis.is_(None), inhaber.bis >= buchungstag),
            or_(zuordnung.daten_ab.is_(None), zuordnung.daten_ab <= buchungstag),
            or_(zuordnung.daten_bis.is_(None), zuordnung.daten_bis >= buchungstag),
            buchungstag <= zeitbasis.heute(),
        )
        .correlate_except(inhaber, zuordnung).exists()
    )


def sichtbare_umsaetze(db: Session, benutzer_id: int | None):
    q = db.query(BankUmsatz)
    if benutzer_id is not None:
        q = q.filter(bankkonto_sichtbar(benutzer_id, BankUmsatz.bankkonto_id, BankUmsatz.buchungstag))
    return q
