"""Belegte Mietforderungen und Zahlungsanteile im eigenen Eigentumszeitraum."""

from collections import defaultdict
from datetime import date
from decimal import Decimal

from sqlalchemy import case, func, literal, or_, select, union_all
from sqlalchemy.orm import Session

from app import zeitbasis
from app.models import Einheit, Forderung, Forderungserlass, Mietvertrag, Zahlung, ZahlungZuordnung
from app.models_auth import MietNachlaufFreigabe
from app.models_betriebskosten import BetriebskostenAbloesung, BetriebskostenAbrechnung, BetriebskostenFassung
from app.models_extensions import Dokument
from app.services.betriebskosten import umfasst
from app.services.mietkonto import NK_NACHFORDERUNG
from app.zugriff_zeit import eigene_einheitsfenster, fenster_umfasst


def _forderungen(zeitfenster):
    q = select(
        Forderung.id, Forderung.mietvertrag_id, Forderung.einheit_id,
        Forderung.von, Forderung.bis, Forderung.betrag, Forderung.typ, Forderung.faellig_am,
    ).where(Forderung.einheit_id.is_not(None), Forderung.bis <= zeitbasis.heute())
    if zeitfenster is not None:
        # Abrechnungen können mehrere Einheiten umfassen und haben einen eigenen, strengeren Geltungsbereich.
        q = q.where(Forderung.typ != NK_NACHFORDERUNG,
                    fenster_umfasst(zeitfenster, Forderung.einheit_id, Forderung.von, Forderung.bis))
    return q


def belegte_mietkonten(db: Session, benutzer_id: int | None):
    zeitfenster = eigene_einheitsfenster(db, benutzer_id) if benutzer_id is not None else None
    forderungen = _forderungen(zeitfenster).subquery()
    q = select(forderungen.c.mietvertrag_id, forderungen.c.einheit_id).distinct()
    return db.execute(q.order_by(forderungen.c.mietvertrag_id, forderungen.c.einheit_id)).mappings().all()


def _mietkonto_quellen(
    db: Session, benutzer_id: int | None, vertrag_id: int | None = None, *, immobilie_id: int | None = None,
    zahlungszeitraum: tuple[date, date] | None = None,
):
    zeitfenster = eigene_einheitsfenster(db, benutzer_id) if benutzer_id is not None else None
    basis = _forderungen(zeitfenster)
    if vertrag_id is not None:
        basis = basis.where(Forderung.mietvertrag_id == vertrag_id)
    if immobilie_id is not None:
        einheiten = select(Einheit.id).where(Einheit.immobilie_id == immobilie_id)
        basis = basis.where(Forderung.einheit_id.in_(einheiten))
    forderungen = basis.cte()

    zuordnung, zahlung = ZahlungZuordnung, Zahlung
    zahlungen = (
        select(zuordnung.id, forderungen.c.id.label("forderung_id"), zahlung.datum, zuordnung.betrag)
        .select_from(zuordnung)
        .join(forderungen, forderungen.c.id == zuordnung.forderung_id)
        .join(zahlung, zahlung.id == zuordnung.zahlung_id)
        .where(zahlung.art == "miete", zahlung.datum <= zeitbasis.heute(), zuordnung.betrag > 0)
    )
    if zahlungszeitraum is not None:
        zahlungen = zahlungen.where(zahlung.datum.between(*zahlungszeitraum))
    if zeitfenster is None:
        return forderungen, zahlungen, None

    # Der Buchungstag und die vollständige Leistungszeit liegen im selben Fenster.
    von = case((zahlung.datum < forderungen.c.von, zahlung.datum), else_=forderungen.c.von)
    bis = case((zahlung.datum > forderungen.c.bis, zahlung.datum), else_=forderungen.c.bis)
    normal_sichtbar = fenster_umfasst(zeitfenster, forderungen.c.einheit_id, von, bis)
    freigabe = MietNachlaufFreigabe
    personenfenster = eigene_einheitsfenster(db, benutzer_id, je_eigentuemer=True)
    nachlauf = (
        zahlungen.with_only_columns(
            zuordnung.id, forderungen.c.id.label("forderung_id"), zahlung.datum,
            func.sum(freigabe.betrag).label("betrag"),
        )
        .join(freigabe, freigabe.zuordnung_id == zuordnung.id)
        .join(Dokument, Dokument.id == freigabe.beleg_id)
        .where(
            ~normal_sichtbar, Dokument.geloescht_am.is_(None), freigabe.widerrufen_am.is_(None),
            Dokument.objekt_typ == "mietvertrag", Dokument.objekt_id == forderungen.c.mietvertrag_id,
            fenster_umfasst(personenfenster, forderungen.c.einheit_id, forderungen.c.von, forderungen.c.bis,
                            eigentuemer_id=freigabe.eigentuemer_id),
        )
        .group_by(zuordnung.id, forderungen.c.id, zahlung.datum)
        .having(func.sum(freigabe.betrag) <= func.max(zuordnung.betrag))
    )
    return forderungen, zahlungen.where(normal_sichtbar), nachlauf


def _forderungen_im_zeitraum(forderungen, von: date, bis: date):
    return forderungen.c.von >= von, forderungen.c.bis <= bis


def _sichtbare_erlasse(db: Session, benutzer_id: int | None, forderungen, stichtag: date) -> dict[int, Decimal]:
    erlass = Forderungserlass
    q = (select(erlass.forderung_id, func.sum(erlass.betrag))
         .join(forderungen, forderungen.c.id == erlass.forderung_id)
         .where(erlass.wirksam_am <= stichtag)
         .group_by(erlass.forderung_id))
    if benutzer_id is not None:
        fenster = eigene_einheitsfenster(db, benutzer_id)
        von = case((erlass.wirksam_am < forderungen.c.von, erlass.wirksam_am), else_=forderungen.c.von)
        bis = case((erlass.wirksam_am > forderungen.c.bis, erlass.wirksam_am), else_=forderungen.c.bis)
        q = q.where(fenster_umfasst(fenster, forderungen.c.einheit_id, von, bis))
    return dict(db.execute(q).tuples().all())


def _sichtbare_abloesungen(db: Session, benutzer_id: int | None, forderungen, stichtag: date) -> dict[int, Decimal]:
    abloesung = BetriebskostenAbloesung
    fassung = BetriebskostenFassung
    abrechnung = BetriebskostenAbrechnung
    q = (select(abloesung, fassung, Mietvertrag)
         .join(forderungen, forderungen.c.id == abloesung.forderung_id)
         .join(fassung, fassung.id == abloesung.fassung_id)
         .join(abrechnung, abrechnung.id == fassung.abrechnung_id)
         .join(Mietvertrag, Mietvertrag.id == abrechnung.mietvertrag_id)
         .where(abloesung.wirksam_am <= stichtag,
                or_(abloesung.aufgehoben_am.is_(None), abloesung.aufgehoben_am > stichtag)))
    summen: dict[int, Decimal] = defaultdict(Decimal)
    freigegeben: dict[int, bool] = {}
    for position, version, vertrag in db.execute(q):
        if benutzer_id is not None and version.id not in freigegeben:
            einheiten = sorted(set(version.einheiten_ids) | set(vertrag.einheit_ids))
            freigegeben[version.id] = umfasst(db, benutzer_id, einheiten, version.nutzung_von, version.nutzung_bis)
        if benutzer_id is None or freigegeben[version.id]:
            summen[position.forderung_id] += position.betrag
    return summen


def mietkonto_auszug(
    db: Session, benutzer_id: int | None, vertrag_id: int, *, zeitraum: tuple[date, date] | None = None,
) -> dict | None:
    forderungen, normal, nachlauf = _mietkonto_quellen(db, benutzer_id, vertrag_id)
    stichtag = zeitraum[1] if zeitraum is not None else zeitbasis.heute()
    q = select(forderungen)
    if zeitraum is not None:
        q = q.where(*_forderungen_im_zeitraum(forderungen, *zeitraum))
    sichtbare_forderungen = q.subquery()
    zeilen = db.execute(q.order_by(forderungen.c.von.desc(), forderungen.c.id)).mappings().all()
    if not zeilen and (zeitraum is None or db.scalar(select(forderungen.c.id).limit(1)) is None):
        return None

    zahlungen = []
    getilgt: dict[int, Decimal] = defaultdict(Decimal)
    for abfrage, bestaetigt in ((normal, False), (nachlauf, True)):
        if abfrage is None:
            continue
        eintraege = db.execute(abfrage.where(Zahlung.datum <= stichtag)
                               .order_by(Zahlung.datum.desc(), ZahlungZuordnung.id)).mappings()
        for eintrag in eintraege:
            getilgt[eintrag["forderung_id"]] += eintrag["betrag"]
            if zeitraum is None or eintrag["datum"] >= zeitraum[0]:
                zahlungen.append({**eintrag, "bestaetigter_nachlauf": bestaetigt})
    erlasse = _sichtbare_erlasse(db, benutzer_id, sichtbare_forderungen, stichtag) if zeilen else {}
    abloesungen = _sichtbare_abloesungen(db, benutzer_id, sichtbare_forderungen, stichtag) if zeilen else {}
    null = Decimal("0.00")
    details = []
    for forderung in zeilen:
        ident = forderung["id"]
        erlassen = erlasse.get(ident, null)
        abgeloest = abloesungen.get(ident, null)
        details.append({**forderung, "erlassen": erlassen, "abgeloest": abgeloest,
                        "offen": max(null, forderung["betrag"] - getilgt[ident] - erlassen - abgeloest)})
    return {
        "mietvertrag_id": vertrag_id,
        "stichtag": stichtag,
        "forderungen": details,
        "zahlungen": zahlungen,
        "sichtbare_forderungen_summe": sum((f["betrag"] for f in zeilen), Decimal(0)),
        "sichtbare_zahlungen_summe": sum((p["betrag"] for p in zahlungen), Decimal(0)),
    }


def mietkonto_kennzahlen(
    db: Session, benutzer_id: int | None, von: date, bis: date, *, immobilie_id: int | None = None,
) -> dict:
    """Summiert nur die vom Mietkonto freigegebenen Positionen."""
    forderungen, normal, nachlauf = _mietkonto_quellen(
        db, benutzer_id, immobilie_id=immobilie_id, zahlungszeitraum=(von, bis),
    )
    quellen = [select(literal("forderungen"), forderungen.c.betrag).where(
        *_forderungen_im_zeitraum(forderungen, von, bis),
    )]
    for abfrage in (normal, nachlauf):
        if abfrage is not None:
            zahlungen = abfrage.subquery()
            quellen.append(select(literal("zahlungsanteile"), zahlungen.c.betrag))

    anzahl = {"forderungen": 0, "zahlungsanteile": 0}
    summen = {"forderungen": Decimal("0.00"), "zahlungsanteile": Decimal("0.00")}
    for art, betrag in db.execute(union_all(*quellen)).yield_per(1000):
        anzahl[art] += 1
        summen[art] += betrag
    return {
        "von": von, "bis": bis, "umfang": "Freigegebene Mietkontopositionen",
        "forderungen_anzahl": anzahl["forderungen"],
        "forderungen_summe": summen["forderungen"] if anzahl["forderungen"] else None,
        "zahlungsanteile_anzahl": anzahl["zahlungsanteile"],
        "zahlungsanteile_summe": summen["zahlungsanteile"] if anzahl["zahlungsanteile"] else None,
    }
