"""Eigene Zahlungen für Verfahrenskosten und ihre Erstattungen als Ausgaben erfassen."""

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
from app.schemas_mahnwesen import (
    KostenerstattungEingabe, MahnausgabeAnsicht, MahnausgabeBankumsatz, MahnausgabeEingabe, MahnausgabeKandidat,
)
from app.services import bankzuordnung
from app.services.audit import protokollieren
from app.services.mietkonto import fmt_euro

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


def _kostenposten(vorgang: Mahnvorgang) -> list[Mahnposten | Vollstreckungskosten]:
    return [*(p for stufe in vorgang.stufen for p in stufe.posten),
            *(k for m in vorgang.vollstreckungsmassnahmen for k in m.kosten)]


def _summe(ausgabe: Ausgabe) -> Decimal:
    return sum((p.betrag for p in ausgabe.positionen), Decimal("0.00"))


def kandidaten(db: Session, vorgang: Mahnvorgang, *, gutschriften: bool = False) -> list[MahnausgabeKandidat]:
    """Ausgaben der Rechtsverfolgung derselben Immobilie; mit `gutschriften` nur Erstattungen (negativer Betrag)."""
    posten = _kostenposten(vorgang)
    verknuepft = {p.ausgabe_id for p in posten if p.ausgabe_id is not None}
    verknuepft.update(p.erstattung_ausgabe_id for p in posten if p.erstattung_ausgabe_id is not None)
    ausgaben = db.scalars(select(Ausgabe).where(
        Ausgabe.immobilie_id == vorgang.mietvertrag.einheit.immobilie_id,
        Ausgabe.positionen.any(AusgabePosition.kategorie == "rechtsverfolgung"),
    ).options(selectinload(Ausgabe.positionen)))
    ausgaben = [a for a in ausgaben if (_summe(a) < 0) == gutschriften]
    return [
        MahnausgabeKandidat(
            id=a.id, datum=a.datum, bezahlt_am=a.bezahlt_am, betrag=_summe(a),
            lieferant=a.lieferant, beschreibung=a.beschreibung, im_vorgang_verknuepft=a.id in verknuepft,
        )
        for a in sorted(ausgaben, key=lambda a: (a.id in verknuepft, a.datum, a.id), reverse=True)
    ]


def bankumsaetze(db: Session, betrag: Decimal, datum: date, *, eingang: bool = False) -> list[MahnausgabeBankumsatz]:
    """Offene Bankumsätze um das Datum, deren freier Rest bis 5 % vom Betrag abweicht: Ausgänge oder Eingänge."""
    von = date.fromordinal(max(date.min.toordinal(), datum.toordinal() - 90))
    bis = date.fromordinal(min(date.max.toordinal(), datum.toordinal() + 90))
    anteile = select(BankZuordnung.bankumsatz_id.label("umsatz_id"), func.sum(BankZuordnung.betrag).label("summe")) \
        .where(BankZuordnung.status == "bestaetigt").group_by(BankZuordnung.bankumsatz_id).subquery()
    abfrage = (select(BankUmsatz, anteile.c.summe)
        .join(Bankkonto, Bankkonto.id == BankUmsatz.bankkonto_id)
        .outerjoin(anteile, anteile.c.umsatz_id == BankUmsatz.id)
        .where(BankUmsatz.status.in_(("offen", "teilweise")), BankUmsatz.betrag > 0 if eingang else BankUmsatz.betrag < 0,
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
        umsatz = _bankumsatz(db, eingabe.bankumsatz_id, eingang=False)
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
            _bank_zuordnen(db, umsatz, ausgabe, betrag, "Bankumsatz der neuen Mahnausgabe zugeordnet.")
        _verknuepfen(db, posten, ausgabe.id, "Ausgabe mit dem Kostenposten verknüpft.")


def _bankumsatz(db: Session, umsatz_id: int, *, eingang: bool) -> BankUmsatz:
    umsatz = db.get(BankUmsatz, umsatz_id, with_for_update=True, populate_existing=True)
    if umsatz is None or (umsatz.betrag > 0) != eingang or umsatz.betrag == 0 or umsatz.waehrung != "EUR":
        raise HTTPException(422, f"Bitte einen EUR-{'Eingangs' if eingang else 'Ausgangs'}umsatz wählen.")
    bankzuordnung.abgleich_pruefen(db.get(Bankkonto, umsatz.bankkonto_id), umsatz)
    return umsatz


def _bank_zuordnen(db: Session, umsatz: BankUmsatz, ausgabe: Ausgabe, betrag: Decimal, grund: str) -> None:
    rest = abs(umsatz.betrag) - bankzuordnung.zugeordnet(umsatz, db)
    status = "zugeordnet" if betrag == rest else "teilweise"
    if umsatz.status != status:
        protokollieren(db, umsatz, "geaendert", "Status nach Zuordnung zur Mahnausgabe.", {"status": status})
    for zuordnung in bankzuordnung.zuordnen(db, umsatz, [
        BankAnteilIn(ziel="ausgabe", ausgabe_id=ausgabe.id, betrag=float(betrag)),
    ]):
        protokollieren(db, zuordnung, "angelegt", grund)


def erstattung_setzen(db: Session, vorgang: Mahnvorgang, posten: Mahnposten | Vollstreckungskosten,
                      eingabe: KostenerstattungEingabe, aktenzeichen: str | None, *, stelle: str | None = None) -> None:
    """Erstattung eintragen und auf Wunsch als Gutschrift (Ausgabe mit negativem Betrag) erfassen."""
    if eingabe.erstattet_betrag > posten.betrag:
        raise HTTPException(422, "Die Erstattung darf die Kosten nicht übersteigen.")
    entstanden = getattr(posten, "entstanden_am", None)
    if entstanden is not None and eingabe.erstattet_am < entstanden:
        raise HTTPException(422, "Die Erstattung kann nicht vor dem Entstehen der Kosten liegen.")
    if eingabe.gutschrift != "keine" and posten.erstattung_ausgabe_id is not None:
        raise HTTPException(409, "Für diese Erstattung ist bereits eine Gutschrift verknüpft.")
    daten = {"erstattet_betrag": eingabe.erstattet_betrag, "erstattet_am": eingabe.erstattet_am}
    if any(getattr(posten, name) != wert for name, wert in daten.items()):
        protokollieren(db, posten, "geaendert", "Erstattung der Kosten erfasst.", daten)
        for name, wert in daten.items():
            setattr(posten, name, wert)
    if eingabe.gutschrift == "verknuepfen":
        ausgabe = db.get(Ausgabe, eingabe.ausgabe_id, with_for_update=True)
        if ausgabe is None or ausgabe.immobilie_id != vorgang.mietvertrag.einheit.immobilie_id or _summe(ausgabe) >= 0:
            raise HTTPException(422, "Bitte eine Gutschrift (negativer Betrag) der Immobilie des Mietvertrags wählen.")
        _erstattung_verknuepfen(db, posten, ausgabe.id, "Vorhandene Gutschrift mit der Erstattung verknüpft.")
    if posten.erstattung_ausgabe_id is not None and eingabe.gutschrift != "anlegen":
        _gutschrift_deckt(db, posten.erstattung_ausgabe_id)
    elif eingabe.gutschrift == "anlegen":
        umsatz = None if eingabe.bankumsatz_id is None else _bankumsatz(db, eingabe.bankumsatz_id, eingang=True)
        lieferant = eingabe.lieferant
        if lieferant is None:
            lieferant = (posten.ausgabe.lieferant if posten.ausgabe is not None else None) \
                or _LIEFERANTEN.get(posten.kostenart) or stelle
        beschreibung = f"Erstattung {posten.bezeichnung} – Mahnvorgang {vorgang.bezeichnung}"
        if aktenzeichen:
            beschreibung += f", Az. {aktenzeichen}"
        tag = umsatz.buchungstag if umsatz is not None else eingabe.erstattet_am
        einheit = vorgang.mietvertrag.einheit
        ausgabe = Ausgabe(
            datum=eingabe.erstattet_am, bezahlt_am=tag, lieferant=lieferant, beschreibung=beschreibung,
            immobilie_id=einheit.immobilie_id, einheit_id=einheit.id,
            positionen=[AusgabePosition(kategorie="rechtsverfolgung", betrag=-eingabe.erstattet_betrag,
                                        umlagefaehig=False)],
        )
        with db.begin_nested():
            db.add(ausgabe)
            db.flush()
            protokollieren(db, ausgabe, "angelegt", "Erstattung von Kosten des Mahnvorgangs als Gutschrift erfasst.")
            if umsatz is not None:
                _bank_zuordnen(db, umsatz, ausgabe, eingabe.erstattet_betrag, "Bankumsatz der Gutschrift zugeordnet.")
            _erstattung_verknuepfen(db, posten, ausgabe.id, "Gutschrift mit der Erstattung verknüpft.")


def _gutschrift_deckt(db: Session, ausgabe_id: int) -> None:
    """Eine Gutschrift kann mehrere Erstattungen decken, zusammen aber nicht mehr als ihren Betrag."""
    db.flush()
    ausgabe = db.get(Ausgabe, ausgabe_id)
    verknuepft = sum((db.scalar(select(func.sum(modell.erstattet_betrag)).where(
        modell.erstattung_ausgabe_id == ausgabe_id)) or Decimal("0.00")
        for modell in (Mahnposten, Vollstreckungskosten)), Decimal("0.00"))
    if verknuepft > -_summe(ausgabe):
        raise HTTPException(422, "Die verknüpften Erstattungen übersteigen den Betrag der Gutschrift "
                                 f"({fmt_euro(-_summe(ausgabe))}).")


def erstattung_entfernen(db: Session, posten: Mahnposten | Vollstreckungskosten) -> None:
    """Erstattung austragen; eine verknüpfte Gutschrift bleibt als Ausgabe bestehen."""
    daten = {"erstattet_betrag": None, "erstattet_am": None, "erstattung_ausgabe_id": None}
    if any(getattr(posten, name) is not None for name in daten):
        protokollieren(db, posten, "geaendert", "Erstattung der Kosten entfernt.", daten)
        for name, wert in daten.items():
            setattr(posten, name, wert)


def _erstattung_verknuepfen(db: Session, posten: Mahnposten | Vollstreckungskosten, ausgabe_id: int, grund: str) -> None:
    protokollieren(db, posten, "geaendert", grund, {"erstattung_ausgabe_id": ausgabe_id})
    posten.erstattung_ausgabe_id = ausgabe_id


def _verknuepfen(db: Session, posten: Mahnposten | Vollstreckungskosten, ausgabe_id: int | None, grund: str) -> None:
    if posten.ausgabe_id != ausgabe_id:
        protokollieren(db, posten, "geaendert", grund, {"ausgabe_id": ausgabe_id})
        posten.ausgabe_id = ausgabe_id


def trennen(db: Session, posten: Mahnposten | Vollstreckungskosten) -> None:
    _verknuepfen(db, posten, None, "Ausgabe vom Kostenposten getrennt.")


def geloeschte_ausgabe_protokollieren(db: Session, ausgabe_id: int) -> None:
    """Die Datenbank entfernt den Verweis beim Löschen der Ausgabe."""
    for modell in (Mahnposten, Vollstreckungskosten):
        for spalte, text in (("ausgabe_id", "Verknüpfte Ausgabe gelöscht."),
                             ("erstattung_ausgabe_id", "Verknüpfte Gutschrift gelöscht.")):
            for posten in db.scalars(select(modell).filter_by(**{spalte: ausgabe_id}).with_for_update()):
                protokollieren(db, posten, "geaendert", text, {spalte: None})
