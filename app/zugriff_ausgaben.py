"""Bezahlte Ausgaben mit prüfbarem Einheits- oder Objektbezug."""

from datetime import date
from decimal import Decimal

from sqlalchemy import Select, String, and_, case, func, or_, select
from sqlalchemy.orm import Session, aliased

from app.models import Ausgabe, AusgabeGruppe, AusgabePosition, Einheit, Immobilie, KostenVorlage, Massnahme
from app.models_extensions import Dokument
from app.services.kategorien import GRUNDKATEGORIEN, GRUPPE_FINANZIERUNG
from app.zugriff_dokumente import sichtbare_dokumente
from app.zugriff_zeit import eigene_einheitsfenster, eigene_objektfenster, fenster_umfasst


# Darlehens- und Erwerbspositionen brauchen ihre eigenen fachlichen Projektionen.
_AUSGABENKATEGORIEN = tuple(k.schluessel for k in GRUNDKATEGORIEN if k.steuergruppe != GRUPPE_FINANZIERUNG)


def _zusatzbezug_passt(modell, bezug_id):
    einheitsbezug = and_(
        modell.immobilie_id == Ausgabe.immobilie_id,
        or_(modell.einheit_id.is_(None), modell.einheit_id == Ausgabe.einheit_id),
    )
    if modell is KostenVorlage:
        # Eine Gruppenvorlage kann über Objektgrenzen reichen. Der einzelne
        # Kostenanteil muss zur Einheit und zur Herkunft der Beleggruppe passen.
        herkunft = select(1).where(
            AusgabeGruppe.id == Ausgabe.gruppe_id, AusgabeGruppe.vorlage_gruppe_id == modell.gruppe_id,
            AusgabeGruppe.vorlage_termin == Ausgabe.vorlage_termin,
        ).correlate(Ausgabe, modell).exists()
        einheitsbezug = and_(einheitsbezug, or_(modell.gruppe_id.is_(None), herkunft))
    passend = select(1).select_from(modell).where(
        modell.id == bezug_id, einheitsbezug,
    ).correlate(Ausgabe).exists()
    return or_(bezug_id.is_(None), passend)


def _beleg_passt(db: Session, benutzer_id: int):
    belege = sichtbare_dokumente(db, benutzer_id).with_entities(Dokument.id)
    passend = belege.filter(
        Dokument.id == Ausgabe.dokument_id,
        or_(
            and_(Dokument.objekt_typ == "immobilie", Dokument.objekt_id == Ausgabe.immobilie_id),
            and_(Dokument.objekt_typ == "einheit", Dokument.objekt_id == Ausgabe.einheit_id),
        ),
    ).statement.correlate(Ausgabe).exists()
    # Der eigene Kostenanteil kann angezeigt werden, auch wenn der gemeinsame
    # Originalbeleg an einem anderen Objekt hängt. Dokumentzugriffe bleiben separat.
    gruppenbeleg = select(1).where(
        AusgabeGruppe.id == Ausgabe.gruppe_id, AusgabeGruppe.dokument_id == Ausgabe.dokument_id,
        AusgabeGruppe.ist_vorlage.is_(False),
    ).correlate(Ausgabe).exists()
    return or_(Ausgabe.dokument_id.is_(None), passend, gruppenbeleg)


def _eigentuemerfilter(db: Session, benutzer_id: int):
    a = Ausgabe
    leistung_von = func.coalesce(a.leistung_von, a.datum)
    leistung_bis = func.coalesce(a.leistung_bis, a.datum)
    von = case((a.bezahlt_am < leistung_von, a.bezahlt_am), else_=leistung_von)
    bis = case((a.bezahlt_am > leistung_bis, a.bezahlt_am), else_=leistung_bis)

    einheitsfenster = eigene_einheitsfenster(db, benutzer_id)
    einheit_passt = select(1).where(
        Einheit.id == a.einheit_id, Einheit.immobilie_id == a.immobilie_id,
    ).correlate(a).exists()
    eigene_einheit = and_(
        einheit_passt, fenster_umfasst(einheitsfenster, a.einheit_id, von, bis),
    )

    objektfenster = eigene_objektfenster(db, benutzer_id)
    eigenes_objekt = and_(
        a.einheit_id.is_(None),
        select(1).where(
            objektfenster.c.immobilie_id == a.immobilie_id,
            objektfenster.c.von <= von, objektfenster.c.bis >= bis,
        ).correlate(a).exists(),
    )
    return (
        or_(
            and_(a.leistung_von.is_(None), a.leistung_bis.is_(None)),
            and_(a.leistung_von.is_not(None), a.leistung_bis.is_not(None), a.leistung_von <= a.leistung_bis),
        ),
        or_(eigene_einheit, eigenes_objekt),
        a.erwerb_id.is_(None), a.darlehen_id.is_(None),
        _zusatzbezug_passt(Massnahme, a.massnahme_id),
        _zusatzbezug_passt(KostenVorlage, a.vorlage_id),
        _beleg_passt(db, benutzer_id),
        AusgabePosition.kategorie.in_(_AUSGABENKATEGORIEN),
    )


def _berechtigte_positionen(
    db: Session, benutzer_id: int | None, von: date, bis: date, *, immobilie_id: int | None = None,
) -> Select[tuple[Decimal]]:
    abfrage = select(AusgabePosition.betrag).join(Ausgabe).where(Ausgabe.bezahlt_am.between(von, bis))
    if immobilie_id is not None:
        abfrage = abfrage.where(Ausgabe.immobilie_id == immobilie_id)
    if benutzer_id is not None:
        abfrage = abfrage.where(*_eigentuemerfilter(db, benutzer_id))

    return abfrage


def ausgabenpositionen(
    db: Session, benutzer_id: int | None, aktuelle_objekt_ids: Select[tuple[int]] | None,
    von: date, bis: date, skip: int, limit: int,
):
    a, p = Ausgabe, AusgabePosition
    name, bezeichnung = Immobilie.name, Einheit.bezeichnung
    if aktuelle_objekt_ids is not None:
        heute_sichtbar = a.immobilie_id.in_(aktuelle_objekt_ids)
        name = case((heute_sichtbar, name))
        bezeichnung = case((heute_sichtbar, bezeichnung))
    kategorie = case({k.schluessel: k.name for k in GRUNDKATEGORIEN}, value=p.kategorie)
    teil = aliased(Ausgabe)
    anzahl = select(func.count(teil.id)).where(teil.gruppe_id == a.gruppe_id).correlate(a).scalar_subquery()
    q = (
        _berechtigte_positionen(db, benutzer_id, von, bis)
        .with_only_columns(
            p.id, a.immobilie_id, a.einheit_id, name.label("objekt"), bezeichnung.label("einheit"),
            a.bezahlt_am, func.coalesce(a.leistung_von, a.datum).label("leistung_von"),
            func.coalesce(a.leistung_bis, a.datum).label("leistung_bis"),
            kategorie.label("grundkategorie"), p.betrag,
            case((a.gruppe_id.is_not(None), "Teil eines Belegs über " + anzahl.cast(String) + " Einheiten"))
            .label("gruppenhinweis"),
        )
        .outerjoin(Immobilie, Immobilie.id == a.immobilie_id)
        .outerjoin(Einheit, and_(Einheit.id == a.einheit_id, Einheit.immobilie_id == a.immobilie_id))
        .order_by(a.bezahlt_am.desc(), p.id.desc()).offset(skip).limit(limit)
    )
    return db.execute(q).mappings().all()


def ausgaben_kennzahlen(
    db: Session, benutzer_id: int | None, von: date, bis: date, *, immobilie_id: int | None = None,
) -> dict:
    abfrage = _berechtigte_positionen(db, benutzer_id, von, bis, immobilie_id=immobilie_id)
    anzahl = 0
    summe = Decimal("0.00")
    for betrag in db.scalars(abfrage).yield_per(1000):
        anzahl += 1
        summe += betrag
    return {
        "von": von, "bis": bis,
        "umfang": "Bezahlte Ausgabenpositionen" if benutzer_id is None else "Freigegebene bezahlte Ausgabenpositionen",
        "ausgaben_anzahl": anzahl,
        "ausgaben_summe": summe if anzahl else None,
    }
