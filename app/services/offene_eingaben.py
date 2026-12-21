"""Offene Eingaben je Einheit nach Arbeitsschritt: laufendes Mietkonto, nächste WEG-Abrechnung, Kanzleipaket.

Reine Auswertung vorhandener Daten, es wird nichts gespeichert. Gemeldet wird nur, was der jeweilige
Arbeitsschritt tatsächlich braucht; ob eine Einheit leer steht oder selbst genutzt wird, weiß Vermetris
nicht und meldet es deshalb nur als Hinweis.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Darlehen, Einheit, KostenVorlage, Mietvertrag
from app.models_extensions import EigentumsAnteil
from app.models_weg import WegAbrechnung, Wirtschaftsplan
from app.schemas_eingaben import Arbeitsschritt, EinheitEingaben, OffeneEingabe
from app.services import anmietung, darlehensplan, erwerbsstand, steuer
from app.services.finanzierung import darlehen_einheiten
from app.services.mietkonto import STELLPLATZ_TYPEN, fmt_datum, fmt_euro, kontobeginn, monatserster, naechster_monat, soll_berechnen
from app.services.wirtschaftsplan import HAUSGELD_SERIE


def _ist_stellplatz(e: Einheit) -> bool:
    return (e.typ or "").lower() in STELLPLATZ_TYPEN


def _schritt(schluessel, titel: str, eingaben: list[OffeneEingabe], hinweis: str | None = None) -> Arbeitsschritt:
    return Arbeitsschritt(schluessel=schluessel, titel=titel, status="offen" if eingaben else "vollstaendig", hinweis=hinweis, eingaben=eingaben)


def _entfaellt(schluessel, titel: str, hinweis: str) -> Arbeitsschritt:
    return Arbeitsschritt(schluessel=schluessel, titel=titel, status="entfaellt", hinweis=hinweis)


# --- Laufendes Mietkonto ---

def _monate_ohne_kondition(v: Mietvertrag, heute: date) -> list[date]:
    monat, ende = kontobeginn(v), max(monatserster(heute), monatserster(v.startdatum))
    fehlend = []
    while monat <= ende:
        if soll_berechnen(v, monat)[1]:
            fehlend.append(monat)
        monat = naechster_monat(monat)
    return fehlend


def _vertragspunkte(e: Einheit, v: Mietvertrag, heute: date, angemietet: bool) -> list[OffeneEingabe]:
    punkte = []

    def punkt(schluessel: str, text: str) -> None:
        punkte.append(OffeneEingabe(schluessel=f"{schluessel}_{v.id}", text=text, ziel="vertrag", ziel_id=v.id))

    if not v.parteien:
        punkt("mieter", "Mieter im Vertrag eintragen.")
    fehlend = _monate_ohne_kondition(v, heute)
    if fehlend:
        punkt("kondition", f"Miete für {fehlend[0]:%m/%Y} ergänzen." if len(fehlend) == 1
              else f"Miete für {len(fehlend)} Monate ab {fehlend[0]:%m/%Y} ergänzen.")
    ab = anmietung.erwerb_ab(e)
    if ab is not None and not angemietet and v.konto_ab is None and monatserster(v.startdatum) < monatserster(ab):
        # Mieten vor dem Übergang stehen dem Verkäufer zu; ohne Stichtag würden sie als Rückstand geführt.
        punkt("kontobeginn", f"Beginn des Mietkontos festlegen: Der Vertrag läuft seit {fmt_datum(v.startdatum)}, "
                             f"die Mieten stehen dir ab {fmt_datum(ab)} zu.")
    return punkte


def _mietkonto(e: Einheit, vertraege: Sequence[Mietvertrag], heute: date, angemietet: bool) -> Arbeitsschritt:
    titel = "Laufendes Mietkonto"
    offen = [v for v in vertraege if v.enddatum is None or v.enddatum >= heute]
    if not offen:
        return _entfaellt("mietkonto", titel, "Kein laufender Mietvertrag. Ist die Einheit vermietet, lege den Vertrag unter „Mietverträge“ an.")
    eigene = [v for v in offen if v.einheit_id == e.id]
    if not eigene:
        return _entfaellt("mietkonto", titel, "Die Miete läuft über den Vertrag einer anderen Einheit; offene Angaben stehen dort.")
    eingaben = [p for v in eigene for p in _vertragspunkte(e, v, heute, angemietet)]
    if e.immobilie.bundesland is None and any(v.faelligkeitstag is None for v in eigene):
        eingaben.append(OffeneEingabe(schluessel="bundesland", text="Bundesland des Objekts ergänzen (Feiertage für die Fälligkeit der Miete).",
                                      ziel="objekt", ziel_id=e.immobilie_id))
    return _schritt("mietkonto", titel, eingaben)


# --- Nächste WEG-Abrechnung ---

def _naechstes_wirtschaftsjahr(letzte: WegAbrechnung | None, heute: date) -> tuple[date, date]:
    if letzte is None:
        return date(heute.year - 1, 1, 1), date(heute.year - 1, 12, 31)
    von = letzte.bis + timedelta(days=1)
    return von, darlehensplan.plus_monate(von, 12) - timedelta(days=1)


def _weg(e: Einheit, abrechnungen: Sequence[WegAbrechnung], hat_plan: bool, serien: Sequence[KostenVorlage], heute: date) -> Arbeitsschritt:
    titel = "Nächste WEG-Abrechnung"
    eigene_serie = any(s.einheit_id == e.id for s in serien)
    hat_mea = e.mea_zaehler is not None and e.mea_nenner is not None
    # Ein Stellplatz kann Bruchteil an einem Flurstück ohne eigene WEG sein; dort zählt nur erfasstes Hausgeld.
    teil_einer_weg = not _ist_stellplatz(e) and (bool(serien) or (hat_mea and e.mea_zaehler != e.mea_nenner))
    if not (abrechnungen or hat_plan or eigene_serie or teil_einer_weg):
        return _entfaellt("weg", titel, "Keine Angaben zu einer WEG erfasst. Bei einer Eigentumswohnung trage den Miteigentumsanteil ein.")

    eingaben = []

    def punkt(schluessel: str, text: str, ziel="weg") -> None:
        eingaben.append(OffeneEingabe(schluessel=schluessel, text=text, ziel=ziel, ziel_id=e.id))

    if not hat_mea:
        punkt("mea", "Miteigentumsanteil ergänzen (Schlüssel der meisten Kosten).", "einheit")
    if not e.flaeche and not _ist_stellplatz(e):
        punkt("flaeche", "Wohnfläche ergänzen (Schlüssel nach Fläche).", "einheit")
    if not hat_plan and not any(s.letzter_termin is None or s.letzter_termin >= heute for s in serien):
        punkt("wirtschaftsplan", "Wirtschaftsplan mit monatlichem Hausgeld erfassen (Grundlage der Vorschüsse).")
    letzte = max(abrechnungen, key=lambda a: a.bis, default=None)
    if letzte is not None and letzte.vorschuesse_soll is None:
        punkt("vorschuesse", f"Vorschüsse in der Jahresabrechnung bis {fmt_datum(letzte.bis)} ergänzen; ohne sie fehlt die Abrechnungsspitze.")
    von, bis = _naechstes_wirtschaftsjahr(letzte, heute)
    ab = (e.erwerb.lasten_ab or e.erwerb.datum) if e.erwerb is not None else None
    if bis < heute and (ab is None or ab <= bis):
        punkt("jahresabrechnung", f"Jahresabrechnung {fmt_datum(von)} bis {fmt_datum(bis)} erfassen, sobald sie vorliegt.")
    return _schritt("weg", titel, eingaben)


# --- Kanzleipaket ---

def _kanzleijahr(e: Einheit, heute: date) -> int:
    """Vorjahr wie in der Steueraufstellung; nach einem späteren Erwerb das Jahr des Erwerbs."""
    return max(heute.year - 1, e.erwerb.datum.year) if e.erwerb is not None else heute.year - 1


def _darlehenspunkte(db: Session, d: Darlehen, jahr: int, heute: date) -> list[OffeneEingabe]:
    von, bis = date(jahr, 1, 1), min(date(jahr, 12, 31), heute)
    if bis < von or (d.abgeloest_am is not None and d.abgeloest_am < von):
        return []
    fehlt = darlehensplan.fehlende_angaben(d)
    if fehlt:
        text = f"Darlehen {d.kreditgeber}: {', '.join(fehlt)} ergänzen, damit Vermetris die Zinsen berechnet."
    else:
        zinsen = darlehensplan.kapitaldienst_darlehen(db, d, von, bis).zinsen_offen
        if zinsen <= 0:
            return []
        text = f"Darlehen {d.kreditgeber}: Zinsen {jahr} von {fmt_euro(zinsen)} als Ausgabe übernehmen."
    return [OffeneEingabe(schluessel=f"darlehen_{d.id}", text=text, ziel="finanzierung", ziel_id=d.id)]


def _kanzlei(db: Session, e: Einheit, erwerbspunkte: dict, darlehen: Sequence[Darlehen], heute: date,
             berechnet: dict[tuple[int, int], list[OffeneEingabe]]) -> Arbeitsschritt:
    jahr = _kanzleijahr(e, heute)
    eingaben = []
    if e.erwerb is None:
        eingaben.append(OffeneEingabe(schluessel="erwerb", text="Erwerb erfassen (Grundlage der AfA).", ziel="erwerb_neu"))
    if not steuer.az(e):
        eingaben.append(OffeneEingabe(schluessel="aktenzeichen", text="Aktenzeichen laut Grundsteuermessbescheid ergänzen.", ziel="einheit", ziel_id=e.id))
    if e.erwerb is not None:
        eingaben += [OffeneEingabe(schluessel=f"erwerb_{p.schluessel}", text=p.text, ziel="erwerb", ziel_id=e.erwerb.id, schritt=p.schritt)
                     for p in erwerbspunkte[e.erwerb.id]]
    for d in darlehen:
        # Ein Darlehen für mehrere Einheiten nur einmal durchrechnen.
        if (d.id, jahr) not in berechnet:
            berechnet[d.id, jahr] = _darlehenspunkte(db, d, jahr, heute)
        eingaben += berechnet[d.id, jahr]
    return _schritt("kanzlei", f"Kanzleipaket {jahr}", eingaben)


def ermitteln(db: Session, einheiten: Sequence[Einheit], heute: date) -> list[EinheitEingaben]:
    ids = {e.id for e in einheiten}
    objekte = {e.immobilie_id for e in einheiten}
    if not ids:
        return []
    vertraege = defaultdict(list)
    for v in db.scalars(select(Mietvertrag).options(
            selectinload(Mietvertrag.weitere_einheiten), selectinload(Mietvertrag.konditionen), selectinload(Mietvertrag.parteien),
    ).order_by(Mietvertrag.startdatum, Mietvertrag.id)):
        for einheit_id in ids.intersection(v.einheit_ids):
            vertraege[einheit_id].append(v)
    abrechnungen = defaultdict(list)
    for a in db.scalars(select(WegAbrechnung).where(WegAbrechnung.einheit_id.in_(ids))):
        abrechnungen[a.einheit_id].append(a)
    mit_plan = set(db.scalars(select(Wirtschaftsplan.einheit_id).where(Wirtschaftsplan.einheit_id.in_(ids))))
    serien = defaultdict(list)
    for s in db.scalars(select(KostenVorlage).where(KostenVorlage.immobilie_id.in_(objekte)).options(selectinload(KostenVorlage.positionen))):
        if any(p.kategorie in HAUSGELD_SERIE for p in s.positionen):
            serien[s.immobilie_id].append(s)
    darlehen = defaultdict(list)
    for d in db.scalars(select(Darlehen).where(Darlehen.immobilie_id.in_(objekte)).order_by(Darlehen.id)):
        for x in darlehen_einheiten(db, d):
            darlehen[x.id].append(d)
    anteile = defaultdict(list)
    for anteil in db.scalars(select(EigentumsAnteil).where(EigentumsAnteil.einheit_id.in_(ids))):
        anteile[anteil.einheit_id].append(anteil)
    angemietet = {z.einheit.id for z in anmietung.zeitraeume(db, ids)}
    erwerbe = {e.erwerb.id: e.erwerb for e in einheiten if e.erwerb is not None}
    erwerbspunkte = erwerbsstand.offene_punkte(db, list(erwerbe.values()))

    berechnet: dict[tuple[int, int], list[OffeneEingabe]] = {}
    ergebnis = []
    for e in einheiten:
        schritte = [_mietkonto(e, vertraege[e.id], heute, e.id in angemietet)]
        if e.erwerb is None and e.id in angemietet:
            schritte += [
                _entfaellt("weg", "Nächste WEG-Abrechnung", "Die Einheit ist nur angemietet."),
                _entfaellt("kanzlei", "Kanzleipaket", "Die Einheit ist nur angemietet; Untervermietung steht in einer eigenen Aufstellung unter Steuer."),
            ]
        else:
            if anteile[e.id] and all(a.gueltig_bis is not None and a.gueltig_bis < heute for a in anteile[e.id]):
                schritte.append(_entfaellt("weg", "Nächste WEG-Abrechnung", "Das erfasste Eigentum an der Einheit ist beendet."))
            else:
                passende = [s for s in serien[e.immobilie_id] if s.einheit_id in (None, e.id)]
                schritte.append(_weg(e, abrechnungen[e.id], e.id in mit_plan, passende, heute))
            schritte.append(_kanzlei(db, e, erwerbspunkte, darlehen[e.id], heute, berechnet))
        ergebnis.append(EinheitEingaben(einheit_id=e.id, anzahl=sum(len(s.eingaben) for s in schritte), schritte=schritte))
    return ergebnis
