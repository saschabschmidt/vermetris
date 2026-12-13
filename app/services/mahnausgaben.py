"""Eigene Zahlungen für Verfahrenskosten als Ausgaben erfassen."""

from datetime import date
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload
from sqlalchemy.orm import Session

from app.models import Ausgabe, AusgabePosition
from app.models_mahnwesen import Mahnposten, Mahnvorgang, Vollstreckungskosten
from app.models_extensions import Bankkonto, BankUmsatz, BankZuordnung
from app.schemas import BankAnteilIn
from app.schemas_mahnwesen import MahnausgabeAnsicht, MahnausgabeBankumsatz, MahnausgabeEingabe, MahnausgabeKandidat
from app.services import bankzuordnung
from app.services.audit import protokollieren

_LIEFERANTEN = {
    "gerichtskosten": "Gerichtskasse",
    "anwaltskosten": "Rechtsanwalt",
    "auslagen": "Gerichtsvollzieher",
}


def lesen(ausgabe: Ausgabe | None) -> MahnausgabeAnsicht | None:
    if ausgabe is None:
        return None
    return MahnausgabeAnsicht(id=ausgabe.id, bezahlt_am=ausgabe.bezahlt_am,
                             betrag=sum(p.betrag for p in ausgabe.positionen))


def kandidaten(db: Session, vorgang: Mahnvorgang) -> list[MahnausgabeKandidat]:
    verknuepft = {p.ausgabe_id for stufe in vorgang.stufen for p in stufe.posten if p.ausgabe_id is not None}
    verknuepft.update(k.ausgabe_id for m in vorgang.vollstreckungsmassnahmen for k in m.kosten if k.ausgabe_id is not None)
    ausgaben = db.scalars(select(Ausgabe).where(
        Ausgabe.immobilie_id == vorgang.mietvertrag.einheit.immobilie_id,
        Ausgabe.positionen.any(AusgabePosition.kategorie == "rechtsverfolgung"),
    ).options(selectinload(Ausgabe.positionen)))
    return [
        MahnausgabeKandidat(
            id=a.id, datum=a.datum, bezahlt_am=a.bezahlt_am, betrag=sum(p.betrag for p in a.positionen),
            lieferant=a.lieferant, beschreibung=a.beschreibung, im_vorgang_verknuepft=a.id in verknuepft,
        )
        for a in sorted(ausgaben, key=lambda a: (a.id in verknuepft, a.datum, a.id), reverse=True)
    ]


def bankumsaetze(db: Session, betrag: Decimal, datum: date) -> list[MahnausgabeBankumsatz]:
    von = date.fromordinal(max(date.min.toordinal(), datum.toordinal() - 90))
    bis = date.fromordinal(min(date.max.toordinal(), datum.toordinal() + 90))
    anteile = select(BankZuordnung.bankumsatz_id.label("umsatz_id"), func.sum(BankZuordnung.betrag).label("summe")) \
        .where(BankZuordnung.status == "bestaetigt").group_by(BankZuordnung.bankumsatz_id).subquery()
    abfrage = (select(BankUmsatz, anteile.c.summe)
        .join(Bankkonto, Bankkonto.id == BankUmsatz.bankkonto_id)
        .outerjoin(anteile, anteile.c.umsatz_id == BankUmsatz.id)
        .where(BankUmsatz.status.in_(("offen", "teilweise")), BankUmsatz.betrag < 0,
               BankUmsatz.waehrung == "EUR", BankUmsatz.buchungstag.between(von, bis),
               or_(Bankkonto.abgeglichen_bis.is_(None), BankUmsatz.buchungstag > Bankkonto.abgeglichen_bis)))
    treffer = []
    for umsatz, summe in db.execute(abfrage):
        rest = abs(umsatz.betrag) - (summe or 0)
        abweichung = abs(rest - betrag)
        if rest > 0 and abweichung <= betrag * Decimal("0.05"):
            treffer.append((abweichung, abs((umsatz.buchungstag - datum).days), umsatz.id, umsatz, rest))
    return [
        MahnausgabeBankumsatz(id=u.id, buchungstag=u.buchungstag, betrag=u.betrag, rest=rest,
                            gegenpartei=u.gegenpartei, verwendungszweck=u.verwendungszweck)
        for _, _, _, u, rest in sorted(treffer)[:20]
    ]


def verknuepfen(db: Session, vorgang: Mahnvorgang, posten: Mahnposten | Vollstreckungskosten, ausgabe_id: int) -> None:
    if posten.ausgabe_id is not None and posten.ausgabe_id != ausgabe_id:
        raise HTTPException(409, "Für diesen Kostenposten ist bereits eine andere Ausgabe verknüpft.")
    ausgabe = db.get(Ausgabe, ausgabe_id, with_for_update=True)
    if ausgabe is None or ausgabe.immobilie_id != vorgang.mietvertrag.einheit.immobilie_id:
        raise HTTPException(422, "Bitte eine Ausgabe der Immobilie des Mietvertrags wählen.")
    _verknuepfen(db, posten, ausgabe.id, "Vorhandene Ausgabe mit dem Kostenposten verknüpft.")


def erfassen(db: Session, vorgang: Mahnvorgang, posten: Mahnposten | Vollstreckungskosten, eingabe: MahnausgabeEingabe,
             aktenzeichen: str | None, dokument_id: int | None, *, belegdatum: date | None = None,
             stelle: str | None = None) -> None:
    if posten.ausgabe_id is not None:
        raise HTTPException(409, "Für diesen Kostenposten ist bereits eine Ausgabe verknüpft.")
    betrag = posten.betrag if eingabe.betrag is None else eingabe.betrag
    if betrag <= 0:
        raise HTTPException(422, "Der Ausgabenbetrag muss größer als null sein.")
    lieferant = eingabe.lieferant
    if "lieferant" not in eingabe.model_fields_set:
        lieferant = _LIEFERANTEN.get(posten.kostenart) or stelle
    einheit = vorgang.mietvertrag.einheit
    beschreibung = f"{posten.bezeichnung} – Mahnvorgang {vorgang.bezeichnung}"
    if aktenzeichen:
        beschreibung += f", Az. {aktenzeichen}"
    umsatz = None
    bezahlt_am = eingabe.bezahlt_am
    if eingabe.bankumsatz_id is not None:
        umsatz = db.get(BankUmsatz, eingabe.bankumsatz_id, with_for_update=True, populate_existing=True)
        if umsatz is None or umsatz.betrag >= 0 or umsatz.waehrung != "EUR":
            raise HTTPException(422, "Bitte einen EUR-Ausgangsumsatz wählen.")
        bankzuordnung.abgleich_pruefen(db.get(Bankkonto, umsatz.bankkonto_id), umsatz)
        bezahlt_am = umsatz.buchungstag
    ausgabe = Ausgabe(
        datum=belegdatum or bezahlt_am, bezahlt_am=bezahlt_am, lieferant=lieferant,
        beschreibung=beschreibung, immobilie_id=einheit.immobilie_id, einheit_id=einheit.id,
        dokument_id=dokument_id,
        positionen=[AusgabePosition(kategorie="rechtsverfolgung", betrag=betrag, umlagefaehig=False)],
    )
    with db.begin_nested():
        db.add(ausgabe)
        db.flush()
        protokollieren(db, ausgabe, "angelegt", "Eigene Kosten des Mahnvorgangs als Ausgabe erfasst.")
        if umsatz is not None:
            rest = abs(umsatz.betrag) - bankzuordnung.zugeordnet(umsatz, db)
            status = "zugeordnet" if betrag == rest else "teilweise"
            if umsatz.status != status:
                protokollieren(db, umsatz, "geaendert", "Status nach Zuordnung zur Mahnausgabe.", {"status": status})
            for zuordnung in bankzuordnung.zuordnen(db, umsatz, [
                BankAnteilIn(ziel="ausgabe", ausgabe_id=ausgabe.id, betrag=float(betrag)),
            ]):
                protokollieren(db, zuordnung, "angelegt", "Bankumsatz der neuen Mahnausgabe zugeordnet.")
        _verknuepfen(db, posten, ausgabe.id, "Ausgabe mit dem Kostenposten verknüpft.")


def _verknuepfen(db: Session, posten: Mahnposten | Vollstreckungskosten, ausgabe_id: int | None, grund: str) -> None:
    if posten.ausgabe_id != ausgabe_id:
        protokollieren(db, posten, "geaendert", grund, {"ausgabe_id": ausgabe_id})
        posten.ausgabe_id = ausgabe_id


def trennen(db: Session, posten: Mahnposten | Vollstreckungskosten) -> None:
    _verknuepfen(db, posten, None, "Ausgabe vom Kostenposten getrennt.")


def geloeschte_ausgabe_protokollieren(db: Session, ausgabe_id: int) -> None:
    """Die Datenbank entfernt den Verweis beim Löschen der Ausgabe."""
    for modell in (Mahnposten, Vollstreckungskosten):
        for posten in db.scalars(select(modell).filter_by(ausgabe_id=ausgabe_id).with_for_update()):
            protokollieren(db, posten, "geaendert", "Verknüpfte Ausgabe gelöscht.", {"ausgabe_id": None})
