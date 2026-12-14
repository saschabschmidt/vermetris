"""Ausdrückliche Buchung der berichtigten Anrechnung im Mietkonto."""
import json
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import zeitbasis
from app.models import Forderung, Zahlung, ZahlungZuordnung
from app.models_mahnwesen import Mahnvorgang, Mahnzahlung, MahnzahlungAufrechnung, jetzt
from app.services import mahnakte, mahnwesen, mietkonto
from app.services.audit import protokollieren

NULL = mietkonto.NULL
AUFRECHNUNG = "aufrechnung"


@dataclass(frozen=True)
class Anrechnung:
    zinsen: Decimal
    kosten: Decimal
    hauptforderungen: tuple[tuple[Decimal, tuple[int, ...]], ...]
    vollstreckungskosten: tuple[mahnwesen.Posten, ...] = ()
    # Teil der Zahlung, der den Titel übersteigt; er tilgt nichts im Mietkonto (nicht im Fingerabdruck,
    # weil er sich nur mit den übrigen Anteilen ändert).
    ueberzahlung: Decimal = NULL

    def fingerabdruck(self) -> str:
        daten = [self.zinsen, self.kosten, self.hauptforderungen]
        if self.vollstreckungskosten:
            daten.append([
                (p.id, p.entstanden_am.isoformat(), p.betrag, p.berechtigt_betrag)
                for p in self.vollstreckungskosten if p.entstanden_am is not None
            ])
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
    vollstreckungskosten = tuple(sorted(
        (p for p in mahnakte.vollstreckungsposten(vorgang) if p.entstanden_am and p.entstanden_am <= z.datum),
        key=lambda p: p.id,
    ))
    return Anrechnung(zinsen, kosten, tuple(hauptforderungen), vollstreckungskosten, e.ueberzahlung)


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
                          vertrag_id: int) -> list[tuple[Forderung, Decimal, str]]:
    """Löst bisherige Zuordnungen bis zum Betrag und gibt sie zurück, damit ein nicht verbuchter Rest
    wieder auf sie zurückgehen kann."""
    ersetzt: list[tuple[Forderung, Decimal, str]] = []
    kandidaten = sorted((zu for zu in zahlung.zuordnungen if zu.methode not in {"mahnwesen", "betriebskosten", AUFRECHNUNG}
                         and zu.forderung.mietvertrag_id == vertrag_id),
                        key=lambda zu: (zu.forderung_id not in ziel_ids, zu.id))
    for zu in kandidaten:
        if betrag <= 0:
            break
        teil = min(betrag, zu.betrag)
        ersetzt.append((zu.forderung, teil, zu.methode))
        if teil == zu.betrag:
            _loese(db, zu, "Bisherige Zuordnung durch Titelbuchung ersetzt.")
        else:
            verbleibend = zu.betrag - teil
            protokollieren(db, zu, "geaendert", "Zuordnung um den Titelanteil gekürzt.", {"betrag": verbleibend})
            zu.betrag = verbleibend
        betrag -= teil
    db.flush()
    return ersetzt


def _zuruecklegen(db: Session, zahlung: Zahlung, ersetzt: list[tuple[Forderung, Decimal, str]],
                  rest: Decimal) -> Decimal:
    """Legt einen Rest, der keiner verknüpften Forderung zugeordnet werden konnte, auf die vorher ersetzten
    Zuordnungen zurück. Gibt zurück, was danach noch übrig ist."""
    for f, teil, methode in reversed(ersetzt):
        if rest <= 0:
            break
        zurueck = min(rest, teil, max(mietkonto.offen_fuer_zahlung(f, zahlung.datum), NULL))
        if zurueck <= 0:
            continue
        grund = "Bisherige Zuordnung wiederhergestellt, weil der Titelanteil keiner verknüpften Forderung zugeordnet werden konnte."
        zu = next((zu for zu in zahlung.zuordnungen if zu.forderung_id == f.id and zu.methode == methode
                   and zu.mahnzahlung_id is None), None)
        if zu is not None:
            protokollieren(db, zu, "geaendert", grund, {"betrag": zu.betrag + zurueck})
            zu.betrag += zurueck
        else:
            zu = ZahlungZuordnung(zahlung=zahlung, forderung=f, betrag=zurueck, methode=methode, erstellt_am=jetzt())
            db.add(zu)
            db.flush()
            protokollieren(db, zu, "angelegt", grund)
        db.flush()
        rest -= zurueck
    return rest


def _aufrechnen(db: Session, zahlung: Zahlung, z: Mahnzahlung, rest: Decimal) -> Decimal:
    """Bucht erklärte Aufrechnungen aus dem verbliebenen Rest. Ohne Erklärung bleibt der Rest Guthaben:
    Eine Zahlung auf den Titel tilgt keine anderen Forderungen von selbst."""
    for a in z.aufrechnungen:
        if rest <= 0:
            break
        teil = min(rest, a.betrag, max(mietkonto.offen_fuer_zahlung(a.forderung, zahlung.datum), NULL))
        if teil <= 0:
            continue
        for zu in mietkonto.zuordnen(db, zahlung, [(a.forderung_id, teil)], AUFRECHNUNG, mahnzahlung_id=z.id):
            db.flush()
            protokollieren(db, zu, "angelegt", f"Aufrechnung vom {a.erklaert_am:%d.%m.%Y} mit der Überzahlung "
                                               "auf den Titel gebucht.")
        rest -= teil
    return rest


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
    if z.gebucht_am is not None:
        _abbauen(db, z, "Zuordnung für erneute Titelbuchung entfernt.")
    # Nur so viel umbuchen, wie nicht ohnehin frei ist.
    zurueckgezahlt = mietkonto.zurueckgezahlter_titelrest(zahlung, z.id)
    buchbar = z.betrag - zurueckgezahlt
    fehlt = buchbar - mietkonto.verfuegbarer_rest(zahlung, ausgenommen=z.id)
    ersetzt = _alte_anteile_ersetzen(db, zahlung, fehlt, ids, vorgang.mietvertrag_id) if fehlt > 0 else []
    frei = mietkonto.verfuegbarer_rest(zahlung, ausgenommen=z.id)
    if frei < buchbar:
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
    anrechenbar = sum(betraege.values(), NULL)
    if anrechenbar > buchbar:
        raise HTTPException(409, "Die neue Titelanrechnung würde bereits zurückgezahltes Mietguthaben verwenden.")
    neu = mietkonto.zuordnen(db, zahlung, ((fid, b) for fid, b in betraege.items() if b), "mahnwesen",
                            mahnzahlung_id=z.id)
    db.flush()
    for zu in neu:
        protokollieren(db, zu, "angelegt", "Anrechnung der Mahnzahlung im Mietkonto gebucht.")
    rest = _zuruecklegen(db, zahlung, ersetzt, buchbar - anrechenbar)
    rest = _aufrechnen(db, zahlung, z, rest)
    daten = dict(gebucht_fingerabdruck=plan.fingerabdruck(), gebucht_am=jetzt(), gebucht_rest=rest + zurueckgezahlt,
                 gebucht_ueberzahlung=min(plan.ueberzahlung, rest + zurueckgezahlt))
    protokollieren(db, z, "gebucht", "Berichtigte Anrechnung im Mietkonto gebucht.", daten)
    for name, wert in daten.items():
        setattr(z, name, wert)


def rueckgaengig(db: Session, z: Mahnzahlung) -> None:
    if z.gebucht_am is None:
        return
    mietkonto.zahlung_sperren(db, z.zahlung)
    mietkonto.forderungen_sperren(db, (zu.forderung_id for zu in z.zahlung.zuordnungen if zu.mahnzahlung_id == z.id))
    _abbauen(db, z, "Titelbuchung im Mietkonto rückgängig gemacht.")
    daten = dict(gebucht_fingerabdruck=None, gebucht_am=None, gebucht_rest=None, gebucht_ueberzahlung=None)
    protokollieren(db, z, "buchung_rueckgaengig", "Titelbuchung im Mietkonto rückgängig gemacht.", daten)
    z.gebucht_fingerabdruck = z.gebucht_am = z.gebucht_rest = z.gebucht_ueberzahlung = None


def _forderung_text(f: Forderung) -> str:
    from app.services.kontoauszug import forderung_text

    return forderung_text(f)


def _buchung_aktuell(db: Session, vorgang: Mahnvorgang, z: Mahnzahlung) -> None:
    if z.zahlung is None or z.gebucht_am is None:
        raise HTTPException(409, "Aufrechnen lässt sich nur eine im Mietkonto gebuchte Titelzahlung.")
    if buchung_veraltet(db, vorgang, z):
        raise HTTPException(409, "Die Buchung ist veraltet. Bitte zuerst neu buchen.")


def _aufrechenbar(vorgang: Mahnvorgang, erklaert_am) -> list[Forderung]:
    """Fällige eigene Forderungen des Vertrags außerhalb des Titels; NK-Nachforderungen gleicht die Abrechnung aus."""
    return sorted((f for f in vorgang.mietvertrag.forderungen
                   if f.typ not in mietkonto.TITELFORDERUNGEN and f.typ != mietkonto.NK_NACHFORDERUNG
                   and f.faellig_am <= erklaert_am),
                  key=lambda f: (f.faellig_am, f.monat, f.id))


def _aufrechenbarer_rest(db: Session, vorgang: Mahnvorgang, z: Mahnzahlung) -> Decimal:
    """Nur die Überzahlung auf den Titel; ein Hauptforderungsanteil ohne offene Forderung gehört zum Titel."""
    _buchung_aktuell(db, vorgang, z)
    rest = min(mietkonto.offener_titelrest(z), z.gebucht_ueberzahlung or NULL)
    if rest <= 0:
        raise HTTPException(422, "Diese Zahlung hat keine Überzahlung auf den Titel. Eine ältere Buchung bitte "
                                 "einmal neu buchen.")
    return rest


def aufrechnung_vorschlag(db: Session, vorgang: Mahnvorgang, z: Mahnzahlung, erklaert_am) -> list[dict]:
    """Offene fällige Forderungen, älteste zuerst (§ 396 Abs. 1 S. 2 mit § 366 Abs. 2 BGB), bis zur Überzahlung."""
    rest = _aufrechenbarer_rest(db, vorgang, z)
    zeilen = []
    for f in _aufrechenbar(vorgang, erklaert_am):
        offen = max(mietkonto.offen_fuer_zahlung(f, z.zahlung.datum), NULL)
        if offen <= 0:
            continue
        vorschlag = min(offen, max(rest, NULL))
        rest -= vorschlag
        zeilen.append(dict(forderung_id=f.id, forderung=_forderung_text(f), faellig_am=f.faellig_am,
                           offen=offen, vorschlag=vorschlag))
    return zeilen


def aufrechnen(db: Session, vorgang: Mahnvorgang, z: Mahnzahlung, erklaert_am, positionen) -> None:
    """Erklärte Aufrechnung speichern und die Titelbuchung damit neu aufbauen."""
    grenze = _aufrechenbarer_rest(db, vorgang, z)
    if erklaert_am < z.datum or erklaert_am > zeitbasis.heute():
        raise HTTPException(422, "Die Aufrechnung kann frühestens am Zahlungstag und höchstens heute erklärt werden.")
    betraege: dict[int, Decimal] = defaultdict(lambda: NULL)
    for p in positionen:
        betraege[p.forderung_id] += p.betrag
    if sum(betraege.values(), NULL) > grenze:
        raise HTTPException(422, "Aufgerechnet werden kann höchstens die verbliebene Überzahlung auf den Titel "
                                 f"({mietkonto.fmt_euro(grenze)}).")
    erlaubt = {f.id: f for f in _aufrechenbar(vorgang, erklaert_am)}
    for fid, betrag in betraege.items():
        f = erlaubt.get(fid)
        if f is None:
            raise HTTPException(422, "Aufrechnen lässt sich nur mit fälligen Forderungen dieses Mietvertrags "
                                     "außerhalb des Titels.")
        if betrag > mietkonto.offen_fuer_zahlung(f, z.zahlung.datum):
            raise HTTPException(422, f"{_forderung_text(f)}: Es ist weniger offen als aufgerechnet werden soll.")
        a = MahnzahlungAufrechnung(mahnzahlung=z, forderung_id=fid, betrag=betrag, erklaert_am=erklaert_am)
        db.add(a)
        db.flush()
        protokollieren(db, a, "angelegt", "Aufrechnung mit der Überzahlung auf den Titel erklärt.")
    db.refresh(z, ["aufrechnungen"])
    buchen(db, vorgang, z)


def aufrechnung_entfernen(db: Session, vorgang: Mahnvorgang, a: MahnzahlungAufrechnung) -> None:
    z = a.mahnzahlung
    protokollieren(db, a, "geloescht", "Erklärte Aufrechnung entfernt.")
    z.aufrechnungen.remove(a)
    db.flush()
    if z.gebucht_am is not None:
        buchen(db, vorgang, z)


def aufrechnungen_lesen(z: Mahnzahlung) -> list[dict]:
    return [dict(id=a.id, forderung_id=a.forderung_id, forderung=_forderung_text(a.forderung), betrag=a.betrag,
                 erklaert_am=a.erklaert_am) for a in z.aufrechnungen]
