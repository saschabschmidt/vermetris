"""Ausdrückliche Buchung der berichtigten Anrechnung im Mietkonto."""
import json
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Forderung, Zahlung, ZahlungZuordnung
from app.models_mahnwesen import Mahnvorgang, Mahnzahlung, jetzt
from app.services import mahnakte, mahnwesen, mietkonto
from app.services.audit import protokollieren

NULL = mietkonto.NULL


@dataclass(frozen=True)
class Anrechnung:
    zinsen: Decimal
    kosten: Decimal
    hauptforderungen: tuple[tuple[Decimal, tuple[int, ...]], ...]

    def fingerabdruck(self) -> str:
        daten = (self.zinsen, self.kosten, self.hauptforderungen)
        return sha256(json.dumps(daten, default=lambda wert: format(wert, ".2f")).encode()).hexdigest()


def anrechnung(db: Session, vorgang: Mahnvorgang, z: Mahnzahlung) -> Anrechnung:
    stufe = mahnakte._massgeblich(vorgang)
    if z.datum < stufe.datum and (stufe.aus_vorstufe or z.im_titel_beruecksichtigt):
        # Im Eröffnungsstand enthaltene Zahlungen werden nach der damaligen Stufe verbucht.
        damals = [s for s in vorgang.stufen if s.datum <= z.datum]
        if not damals:
            return Anrechnung(NULL, NULL, ())
        stufe = mahnwesen.massgebliche_stufe(damals)
    a = mahnakte.aufstellung_stufe(db, vorgang, stufe, max(z.datum, stufe.datum, stufe.zinsen_berechnet_bis or stufe.datum))
    e = next((e for e in a.berichtigt.ereignisse if e.zahlung_id == z.id), None)
    if e is None:
        return Anrechnung(NULL, NULL, ())
    posten = {p.schluessel: p for p in a.posten}
    verknuepft = {p.id: tuple(f.forderung_id for f in p.forderungen) for p in stufe.posten}
    zinsen = kosten = NULL
    hauptforderungen = []
    for schluessel, betrag in e.anrechnung.items():
        p = posten[schluessel]
        if p.art == "zinsen":
            zinsen += betrag
        elif p.art in ("kosten", "sonstiges"):
            kosten += betrag
        else:
            hauptforderungen.append((betrag, verknuepft[p.posten_id]))
    return Anrechnung(zinsen, kosten, tuple(hauptforderungen))


def buchung_veraltet(db: Session, vorgang: Mahnvorgang, z: Mahnzahlung) -> bool:
    if z.gebucht_fingerabdruck is None:
        return False
    try:
        return z.gebucht_fingerabdruck != anrechnung(db, vorgang, z).fingerabdruck()
    except HTTPException as exc:
        if exc.status_code != 422:
            raise
        return True


def _loese(db: Session, zuordnung: ZahlungZuordnung, grund: str) -> None:
    protokollieren(db, zuordnung, "geloescht", grund)
    zahlungszuordnungen = zuordnung.zahlung.zuordnungen
    forderungszuordnungen = zuordnung.forderung.zuordnungen
    zahlungszuordnungen.remove(zuordnung)
    forderungszuordnungen.remove(zuordnung)
    db.delete(zuordnung)


def _abbauen(db: Session, z: Mahnzahlung, grund: str) -> None:
    eigene_forderungen = db.scalars(select(Forderung).filter_by(mahnzahlung_id=z.id)).all()
    for zu in list(z.zahlung.zuordnungen):
        if zu.mahnzahlung_id == z.id:
            _loese(db, zu, grund)
    db.flush()
    for f in eigene_forderungen:
        protokollieren(db, f, "geloescht", grund)
        db.delete(f)
    db.flush()


def _alte_anteile_ersetzen(db: Session, zahlung: Zahlung, betrag: Decimal, ziel_ids: set[int],
                          vertrag_id: int) -> None:
    kandidaten = sorted((zu for zu in zahlung.zuordnungen if zu.methode not in {"mahnwesen", "betriebskosten"}
                         and zu.forderung.mietvertrag_id == vertrag_id),
                        key=lambda zu: (zu.forderung_id not in ziel_ids, zu.id))
    for zu in kandidaten:
        if betrag <= 0:
            break
        teil = min(betrag, zu.betrag)
        if teil == zu.betrag:
            _loese(db, zu, "Bisherige Zuordnung durch Titelbuchung ersetzt.")
        else:
            verbleibend = zu.betrag - teil
            protokollieren(db, zu, "geaendert", "Zuordnung um den Titelanteil gekürzt.", {"betrag": verbleibend})
            zu.betrag = verbleibend
        betrag -= teil
    db.flush()


def _titel_forderung(db: Session, vorgang: Mahnvorgang, z: Mahnzahlung, typ: str, betrag: Decimal) -> Forderung:
    f = Forderung(mietvertrag_id=vorgang.mietvertrag_id, einheit_id=vorgang.mietvertrag.einheit_id,
                  mahnzahlung_id=z.id, typ=typ, betrag=betrag, monat=mietkonto.monatserster(z.datum),
                  faellig_am=z.datum, von=z.datum, bis=z.datum, tage=1, tage_im_monat=1, erstellt_am=jetzt())
    db.add(f)
    db.flush()
    protokollieren(db, f, "angelegt", "Forderung für Titelbuchung angelegt.")
    return f


def _nicht_gedeckt(zahlung: Zahlung, z: Mahnzahlung, vertrag_id: int, frei: Decimal) -> str:
    """Nennt die Zahlung und die Zuordnungen, die eine Titelbuchung nicht ersetzen darf."""
    from app.services.kontoauszug import forderung_text

    gebunden = []
    for zu in zahlung.zuordnungen:
        if zu.mahnzahlung_id == z.id:
            continue
        if zu.methode == "betriebskosten":
            grund = "aus einer Betriebskostenabrechnung"
        elif zu.methode == "mahnwesen":
            grund = "aus einer anderen Titelbuchung"
        elif zu.forderung.mietvertrag_id != vertrag_id:
            grund = "für einen anderen Mietvertrag"
        else:
            continue
        gebunden.append(f"{forderung_text(zu.forderung)} {mietkonto.fmt_euro(zu.betrag)} {grund}")
    reserviert = mietkonto.titelrest(zahlung, ausgenommen=z.id)
    if reserviert:
        gebunden.append(f"{mietkonto.fmt_euro(reserviert)} Rest einer anderen Titelbuchung")
    text = (f"Zahlung vom {zahlung.datum:%d.%m.%Y} über {mietkonto.fmt_euro(zahlung.betrag)}: Für die Titelbuchung "
            f"von {mietkonto.fmt_euro(z.betrag)} sind nur {mietkonto.fmt_euro(max(frei, mietkonto.NULL))} frei.")
    if gebunden:
        text += " Gebunden sind: " + "; ".join(gebunden) + "."
    return text + (" Den Betrag der Mahnzahlung entsprechend verringern oder die Zuordnung im Mietkonto lösen.")


def buchen(db: Session, vorgang: Mahnvorgang, z: Mahnzahlung) -> None:
    zahlung = z.zahlung
    if zahlung is None:
        raise HTTPException(422, "Bitte die Mahnzahlung mit einer Mietkonto-Zahlung verknüpfen.")
    mietkonto.zahlung_sperren(db, zahlung)
    if zahlung.art != "miete" or zahlung.datum != z.datum:
        raise HTTPException(422, "Die Titelbuchung erfordert eine verknüpfte Mietzahlung mit demselben Zahlungsdatum.")
    plan = anrechnung(db, vorgang, z)
    ids = {fid for _, forderung_ids in plan.hauptforderungen for fid in forderung_ids}
    forderungen = mietkonto.forderungen_sperren(db, ids | {zu.forderung_id for zu in zahlung.zuordnungen})
    if z.gebucht_am is None:
        _alte_anteile_ersetzen(db, zahlung, z.betrag, ids, vorgang.mietvertrag_id)
    else:
        _abbauen(db, z, "Zuordnung für erneute Titelbuchung entfernt.")
    frei = mietkonto.verfuegbarer_rest(zahlung, ausgenommen=z.id)
    if frei < z.betrag:
        raise HTTPException(409, _nicht_gedeckt(zahlung, z, vorgang.mietvertrag_id, frei))

    betraege: dict[int, Decimal] = defaultdict(lambda: NULL)
    for betrag, ziel_ids in plan.hauptforderungen:
        kandidaten = sorted((forderungen[fid] for fid in ziel_ids if fid in forderungen),
                            key=lambda f: (f.faellig_am, f.monat, f.id))
        for f in kandidaten:
            if f.typ in mietkonto.TITELFORDERUNGEN or f.mietvertrag_id != vorgang.mietvertrag_id:
                continue
            frei = mietkonto.offen_fuer_zahlung(f, zahlung.datum) - betraege[f.id]
            teil = min(betrag, max(frei, NULL))
            if teil:
                betraege[f.id] += teil
                betrag -= teil
            if not betrag:
                break
    for typ, betrag in ((mietkonto.TITELZINSEN, plan.zinsen), (mietkonto.TITELKOSTEN, plan.kosten)):
        if betrag:
            f = _titel_forderung(db, vorgang, z, typ, betrag)
            betraege[f.id] = betrag
    neu = mietkonto.zuordnen(db, zahlung, ((fid, b) for fid, b in betraege.items() if b), "mahnwesen",
                            mahnzahlung_id=z.id)
    db.flush()
    for zu in neu:
        protokollieren(db, zu, "angelegt", "Anrechnung der Mahnzahlung im Mietkonto gebucht.")
    daten = dict(gebucht_fingerabdruck=plan.fingerabdruck(), gebucht_am=jetzt(),
                 gebucht_rest=z.betrag - sum(betraege.values(), NULL))
    protokollieren(db, z, "gebucht", "Berichtigte Anrechnung im Mietkonto gebucht.", daten)
    for name, wert in daten.items():
        setattr(z, name, wert)


def rueckgaengig(db: Session, z: Mahnzahlung) -> None:
    if z.gebucht_am is None:
        return
    mietkonto.zahlung_sperren(db, z.zahlung)
    mietkonto.forderungen_sperren(db, (zu.forderung_id for zu in z.zahlung.zuordnungen if zu.mahnzahlung_id == z.id))
    _abbauen(db, z, "Titelbuchung im Mietkonto rückgängig gemacht.")
    daten = dict(gebucht_fingerabdruck=None, gebucht_am=None, gebucht_rest=None)
    protokollieren(db, z, "buchung_rueckgaengig", "Titelbuchung im Mietkonto rückgängig gemacht.", daten)
    z.gebucht_fingerabdruck = z.gebucht_am = z.gebucht_rest = None
