"""Datenbankabfragen und Verknüpfungen zu erfassten Mahnvorgängen."""
from collections import defaultdict
from datetime import date
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models_mahnwesen import Mahnposten, MahnpostenForderung, Mahnstufe, Mahnvorgang, Mahnzahlung
from app.services import basiszins, mahnwesen


def titulierte_forderungen(db: Session, vertrag_id: int) -> dict[int, list[dict]]:
    abfrage = (select(MahnpostenForderung.forderung_id, Mahnvorgang.id, Mahnvorgang.bezeichnung)
               .join(Mahnposten, Mahnposten.id == MahnpostenForderung.posten_id)
               .join(Mahnstufe, Mahnstufe.id == Mahnposten.stufe_id)
               .join(Mahnvorgang, Mahnvorgang.id == Mahnstufe.vorgang_id)
               .where(Mahnvorgang.mietvertrag_id == vertrag_id, Mahnposten.art == "hauptforderung")
               .distinct().order_by(Mahnvorgang.id))
    verweise = defaultdict(list)
    for forderung_id, vorgang_id, bezeichnung in db.execute(abfrage):
        verweise[forderung_id].append({"id": vorgang_id, "bezeichnung": bezeichnung})
    return dict(verweise)


def zahlungsanteile(db: Session, zahlung_id: int, ausgenommen: int | None = None) -> Decimal:
    abfrage = select(func.sum(Mahnzahlung.betrag)).where(Mahnzahlung.zahlung_id == zahlung_id)
    if ausgenommen is not None:
        abfrage = abfrage.where(Mahnzahlung.id != ausgenommen)
    return db.scalar(abfrage) or mahnwesen.NULL


def aufstellung(db: Session, vorgang: Mahnvorgang, stichtag: date | None) -> mahnwesen.Aufstellung:
    stufen = [mahnwesen.Stufe(s.id, s.art, s.datum, s.zinsen_berechnet_bis, [
        mahnwesen.Posten(p.id, p.art, p.bezeichnung, p.betrag, p.rang, p.zins_art, p.zins_wert,
                        p.zinsen_ab, p.berechtigt_betrag, p.berechtigt_begruendung) for p in s.posten
    ]) for s in vorgang.stufen]
    zahlungen = [mahnwesen.Zahlung(z.id, z.datum, z.betrag, z.anrechnung, z.posten_id, z.im_titel_beruecksichtigt)
                 for z in vorgang.zahlungen]
    saetze = {e.gueltig_ab: basiszins.Satz(e.satz, e.quelle) for e in basiszins.liste(db)}
    try:
        return mahnwesen.forderungsaufstellung(mahnwesen.massgebliche_stufe(stufen), zahlungen,
                                             stichtag or date.today(), vorgang.zinsmethode, saetze)
    except (mahnwesen.MahnwesenFehler, basiszins.BasiszinsFehler) as exc:
        raise HTTPException(422, str(exc)) from exc
