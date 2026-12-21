"""Vom Gerichtsvollzieher einbehaltene Vollstreckungskosten direkt verrechnen.

Zieht der Gerichtsvollzieher Geld beim Mieter ein und behält seine Kosten davon ein, hat der Mieter den vollen
Betrag gezahlt, beim Vermieter kommt aber nur der Rest an. Der einbehaltene Teil wird in einem Schritt erfasst:
als Mietkonto-Zahlung ohne Bankumsatz, als Mahnzahlung im Vorgang und als bezahlte Ausgabe für die Kosten.
"""
from sqlalchemy.orm import Session

from fastapi import HTTPException

from app.models import Ausgabe, Zahlung
from app.models_mahnwesen import Mahnvorgang, Mahnzahlung, Vollstreckungskosten, Vollstreckungsmassnahme, jetzt
from app.schemas_mahnwesen import EinbehaltAnsicht, EinbehaltEingabe, MahnausgabeEingabe
from app.services import mahnausgaben, mietkonto, titelbuchung
from app.services.audit import protokollieren

NULL = mietkonto.NULL


def lesen(kosten: Vollstreckungskosten) -> EinbehaltAnsicht | None:
    z = kosten.einbehalt_mahnzahlung
    if z is None:
        return None
    return EinbehaltAnsicht(mahnzahlung_id=z.id, zahlung_id=z.zahlung_id, datum=z.datum, betrag=z.betrag,
                            ausgabe_angelegt=kosten.einbehalt_ausgabe)


def _text(massnahme: Vollstreckungsmassnahme) -> str:
    text = "Vom Gerichtsvollzieher einbehaltene Kosten"
    if massnahme.aktenzeichen:
        text += f", Az. {massnahme.aktenzeichen}"
    return text


def erfassen(db: Session, vorgang: Mahnvorgang, massnahme: Vollstreckungsmassnahme, kosten: Vollstreckungskosten,
             eingabe: EinbehaltEingabe) -> None:
    if kosten.einbehalt_mahnzahlung_id is not None:
        raise HTTPException(409, "Für diese Kosten ist bereits ein Einbehalt erfasst.")
    if kosten.ausgabe_id is not None:
        raise HTTPException(409, "Für diese Kosten ist bereits eine Ausgabe verknüpft. Ein Einbehalt deckt nur Kosten, "
                                 "die noch nicht bezahlt sind. Bitte die Verknüpfung zuerst trennen.")
    tatsaechlich = kosten.betrag - (kosten.erstattet_betrag or NULL)
    if eingabe.betrag > tatsaechlich:
        raise HTTPException(422, f"Der Einbehalt darf die Kosten von {mietkonto.fmt_euro(tatsaechlich)} nicht übersteigen.")
    if eingabe.datum < kosten.entstanden_am:
        raise HTTPException(422, "Der Einbehalt kann nicht vor der Entstehung der Kosten liegen.")
    text = _text(massnahme)
    with db.begin_nested():
        zahlung = Zahlung(mietvertrag_id=vorgang.mietvertrag_id, datum=eingabe.datum, betrag=eingabe.betrag,
                          status="bezahlt", art="miete", kommentar=f"{text} (ohne Bankumsatz)")
        db.add(zahlung)
        db.flush()
        protokollieren(db, zahlung, "angelegt", "Einbehalt des Gerichtsvollziehers als Zahlung des Mieters erfasst.")
        mahnzahlung = Mahnzahlung(vorgang_id=vorgang.id, datum=eingabe.datum, betrag=eingabe.betrag,
                                  anrechnung="gesetzlich", zahlung_id=zahlung.id, bemerkung=text)
        db.add(mahnzahlung)
        db.flush()
        protokollieren(db, mahnzahlung, "angelegt", "Einbehalt des Gerichtsvollziehers als Mahnzahlung erfasst.")
        if eingabe.lieferant:
            ausgabe = MahnausgabeEingabe(bezahlt_am=eingabe.datum, betrag=eingabe.betrag, lieferant=eingabe.lieferant)
        else:
            ausgabe = MahnausgabeEingabe(bezahlt_am=eingabe.datum, betrag=eingabe.betrag)
        mahnausgaben.erfassen(db, vorgang, kosten, ausgabe, massnahme.aktenzeichen, massnahme.dokument_id,
                              belegdatum=kosten.entstanden_am, stelle=massnahme.stelle)
        daten = {"einbehalt_mahnzahlung_id": mahnzahlung.id, "einbehalt_ausgabe": True}
        protokollieren(db, kosten, "geaendert", "Einbehalt des Gerichtsvollziehers erfasst.", daten)
        kosten.einbehalt_mahnzahlung_id = mahnzahlung.id
        kosten.einbehalt_ausgabe = True
        db.flush()
        db.refresh(vorgang)
        titelbuchung.buchen(db, vorgang, mahnzahlung)
    vorgang.geaendert_am = jetzt()


def entfernen(db: Session, vorgang: Mahnvorgang, kosten: Vollstreckungskosten) -> None:
    mahnzahlung = kosten.einbehalt_mahnzahlung
    if mahnzahlung is None:
        raise HTTPException(404, "Für diese Kosten ist kein Einbehalt erfasst.")
    zahlung = mahnzahlung.zahlung
    if zahlung is not None and zahlung.rueckzahlungsanteile:
        raise HTTPException(409, "Aus dem Einbehalt wurde bereits etwas an den Mieter zurückgezahlt. "
                                 "Bitte zuerst die Rückzahlung entfernen.")
    if mahnzahlung.aufrechnungen:
        raise HTTPException(409, "Zum Einbehalt ist eine Aufrechnung erklärt. Bitte zuerst die Aufrechnung entfernen.")
    titelbuchung.rueckgaengig(db, mahnzahlung)
    db.flush()
    if zahlung is not None and zahlung.zuordnungen:
        raise HTTPException(409, "Die Zahlung zum Einbehalt ist im Mietkonto weiteren Forderungen zugeordnet. "
                                 "Bitte zuerst diese Zuordnungen lösen.")
    ausgabe_id = kosten.ausgabe_id if kosten.einbehalt_ausgabe else None
    protokollieren(db, kosten, "geaendert", "Einbehalt des Gerichtsvollziehers entfernt.",
                   {"einbehalt_mahnzahlung_id": None, "einbehalt_ausgabe": False})
    kosten.einbehalt_mahnzahlung_id = None
    kosten.einbehalt_ausgabe = False
    protokollieren(db, mahnzahlung, "geloescht", "Mahnzahlung des Einbehalts entfernt.")
    db.delete(mahnzahlung)
    db.flush()
    if zahlung is not None:
        protokollieren(db, zahlung, "geloescht", "Zahlung des Einbehalts entfernt.")
        db.delete(zahlung)
    if ausgabe_id is not None:
        ausgabe = db.get(Ausgabe, ausgabe_id, with_for_update=True)
        if ausgabe is not None:
            from app.api.ausgaben import _loeschen
            _loeschen(db, ausgabe)
    db.flush()
    vorgang.geaendert_am = jetzt()


def sperren(kosten: Vollstreckungskosten, betrag=None, entstanden_am=None) -> None:
    """Bearbeiten und Löschen der Kosten müssen zum erfassten Einbehalt passen."""
    z = kosten.einbehalt_mahnzahlung
    if z is None:
        return
    if betrag is None:
        raise HTTPException(409, "Für diese Kosten ist ein Einbehalt erfasst. Bitte zuerst den Einbehalt entfernen.")
    if betrag - (kosten.erstattet_betrag or NULL) < z.betrag or entstanden_am > z.datum:
        raise HTTPException(422, "Betrag und Entstehungstag müssen zum erfassten Einbehalt passen.")
