"""Offene Eingaben je Einheit nach Arbeitsschritt: laufendes Mietkonto, nächste WEG-Abrechnung, Kanzleipaket.

Reine Auswertung vorhandener Daten, es wird nichts gespeichert. Gemeldet wird nur, was der jeweilige
Arbeitsschritt tatsächlich braucht; ob eine Einheit leer steht oder selbst genutzt wird, weiß Vermetris
nicht und meldet es deshalb nur als Hinweis.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from datetime import date, timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.models import Darlehen, Einheit, Erwerb, KostenVorlage, Mietvertrag
from app.models_extensions import EigentumsAnteil
from app.models_weg import WegAbrechnung, Wirtschaftsplan
from app.schemas_eingaben import Arbeitsschritt, EinheitEingaben, OffeneEingabe
from app.services import anmietung, darlehensplan, erwerbsstand, mietkonto, steuer
from app.services.finanzierung import am_objekt, darlehen_einheiten
from app.services.mietkonto import STELLPLATZ_TYPEN, fmt_datum, fmt_euro, kontobeginn, monatserster, naechster_monat, soll_berechnen
from app.services.wirtschaftsplan import HAUSGELD_SERIE


MIETPOSITIONEN = {feld for feld, _ in mietkonto.POSITIONEN}


def _ist_stellplatz(e: Einheit) -> bool:
    return (e.typ or "").lower() in STELLPLATZ_TYPEN


def hat_teileigentum(e: Einheit) -> bool:
    """Miteigentumsanteil erfasst, der nicht das ganze Haus umfasst."""
    return e.mea_zaehler is not None and e.mea_nenner is not None and e.mea_zaehler != e.mea_nenner


def _schritt(schluessel, titel: str, eingaben: list[OffeneEingabe], hinweis: str | None = None) -> Arbeitsschritt:
    return Arbeitsschritt(schluessel=schluessel, titel=titel, status="offen" if eingaben else "vollstaendig", hinweis=hinweis, eingaben=eingaben)


def _entfaellt(schluessel, titel: str, hinweis: str) -> Arbeitsschritt:
    return Arbeitsschritt(schluessel=schluessel, titel=titel, status="entfaellt", hinweis=hinweis)


# --- Laufendes Mietkonto ---

def _vertragsende(v: Mietvertrag) -> date | None:
    return min((d for d in (v.enddatum, v.kuendigung_zum) if d is not None), default=None)


def _monate_ohne_kondition(v: Mietvertrag, heute: date) -> list[date]:
    ende = min(heute, _vertragsende(v) or heute)
    monat, fehlend = kontobeginn(v), []
    while monat <= ende:
        if soll_berechnen(v, monat)[1]:
            fehlend.append(monat)
        monat = naechster_monat(monat)
    return fehlend


def _vertragspunkte(e: Einheit, v: Mietvertrag, heute: date, vorher_angemietet: bool) -> list[OffeneEingabe]:
    punkte = []

    def punkt(schluessel: str, text: str) -> None:
        punkte.append(OffeneEingabe(schluessel=f"{schluessel}_{v.id}", text=text, ziel="vertrag", ziel_id=v.id))

    if not v.parteien:
        punkt("mieter", "Mieter im Vertrag eintragen.")
    fehlend = _monate_ohne_kondition(v, heute)
    if fehlend:
        punkt("kondition", f"Miete für {fehlend[0]:%m/%Y} ergänzen." if len(fehlend) == 1
              else f"Miete für {len(fehlend)} Monate ab {fehlend[0]:%m/%Y} ergänzen.")
    if v.kuendigung_zum is not None and v.enddatum != v.kuendigung_zum:
        punkt("vertragsende", f"Vertragsende auf den {fmt_datum(v.kuendigung_zum)} setzen (gekündigt); sonst entstehen weiter Forderungen.")
    ab = anmietung.erwerb_ab(e)
    if ab is None or vorher_angemietet or v.startdatum >= ab or ab > heute:
        return punkte
    # Mieten vor dem Übergang stehen dem Verkäufer zu; ohne Stichtag würden sie als Rückstand geführt.
    if kontobeginn(v) < monatserster(ab):
        if v.konto_ab is None:
            punkt("kontobeginn", f"Beginn des Mietkontos festlegen: Der Vertrag läuft seit {fmt_datum(v.startdatum)}, "
                                 f"die Mieten stehen dir ab {fmt_datum(ab)} zu.")
    elif ab.day > 1 and kontobeginn(v) == monatserster(ab):
        # Das Mietkonto beginnt immer am Monatsersten; der Anteil des Verkäufers lässt sich nur erlassen.
        if any(f.monat == monatserster(ab) and f.typ in MIETPOSITIONEN and not f.erlasse and mietkonto.offen(f) > 0 for f in v.forderungen):
            punkt("uebergangsmonat", f"Miete für {ab:%m/%Y} prüfen: Sie steht dir erst ab {fmt_datum(ab)} zu. "
                                     "Den Anteil davor kannst du im Mietkonto erlassen.")
    return punkte


def _mietkonto(e: Einheit, vertraege: Sequence[Mietvertrag], heute: date, vorher_angemietet: bool) -> Arbeitsschritt:
    titel = "Laufendes Mietkonto"
    offen = [v for v in vertraege if v.startdatum <= heute and (v.enddatum is None or v.enddatum >= heute)]
    if not offen:
        kuenftig = min((v.startdatum for v in vertraege if v.startdatum > heute), default=None)
        return _entfaellt("mietkonto", titel, f"Der nächste Mietvertrag beginnt am {fmt_datum(kuenftig)}." if kuenftig
                          else "Kein laufender Mietvertrag. Ist die Einheit vermietet, lege den Vertrag unter „Mietverträge“ an.")
    eigene = [v for v in offen if v.einheit_id == e.id]
    if not eigene:
        return _entfaellt("mietkonto", titel, "Die Miete läuft über den Vertrag einer anderen Einheit; offene Angaben stehen dort.")
    eingaben = [p for v in eigene for p in _vertragspunkte(e, v, heute, vorher_angemietet)]
    if e.immobilie.bundesland is None and any(v.faelligkeitstag is None for v in eigene):
        eingaben.append(OffeneEingabe(schluessel="bundesland", text="Bundesland des Objekts ergänzen (Feiertage für die Fälligkeit der Miete).",
                                      ziel="objekt", ziel_id=e.immobilie_id))
    return _schritt("mietkonto", titel, eingaben)


# --- Nächste WEG-Abrechnung ---

def _weg(e: Einheit, abrechnungen: Sequence[WegAbrechnung], hat_plan: bool, serien: Sequence[KostenVorlage],
         nur_stellplaetze: bool, heute: date) -> Arbeitsschritt:
    """`serien`: Hausgeld-Serien der Einheit und des Objekts; `nur_stellplaetze`: Das Objekt hat keine andere Einheit."""
    titel = "Nächste WEG-Abrechnung"
    eigene_serie = any(s.einheit_id == e.id for s in serien)
    hat_mea = e.mea_zaehler is not None and e.mea_nenner is not None
    # Ein Stellplatz kann Bruchteil an einem Flurstück ohne eigene WEG sein; der Anteil allein genügt dort nicht.
    # Hausgeld am Objekt gehört zur Wohnung, außer das Objekt besteht nur aus Stellplätzen.
    if _ist_stellplatz(e):
        teil_einer_weg = bool(serien) and nur_stellplaetze
    else:
        teil_einer_weg = bool(serien) or hat_teileigentum(e)
    if not (abrechnungen or hat_plan or eigene_serie or teil_einer_weg):
        return _entfaellt("weg", titel, "Das Hausgeld ist am Objekt erfasst; offene Angaben stehen bei der Wohnung." if serien
                          else "Keine Angaben zu einer WEG erfasst. Bei einer Eigentumswohnung trage den Miteigentumsanteil ein.")

    eingaben = []

    def punkt(schluessel: str, text: str, ziel="weg") -> None:
        eingaben.append(OffeneEingabe(schluessel=schluessel, text=text, ziel=ziel, ziel_id=e.id))

    if not hat_mea:
        punkt("mea", "Miteigentumsanteil ergänzen (Schlüssel der meisten Kosten).", "einheit")
    if not e.flaeche and not _ist_stellplatz(e):
        punkt("flaeche", "Wohnfläche ergänzen (Schlüssel nach Fläche).", "einheit")
    if not hat_plan and not any(s.erster_termin <= heute and (s.letzter_termin is None or s.letzter_termin >= heute) for s in serien):
        punkt("wirtschaftsplan", "Wirtschaftsplan mit monatlichem Hausgeld erfassen (Grundlage der Vorschüsse).")
    letzte = max(abrechnungen, key=lambda a: a.bis, default=None)
    if letzte is not None and letzte.vorschuesse_soll is None:
        punkt("vorschuesse", f"Vorschüsse in der Jahresabrechnung bis {fmt_datum(letzte.bis)} ergänzen; ohne sie fehlt die Abrechnungsspitze.")
    if letzte is None:
        # Beginn des Wirtschaftsjahres unbekannt, deshalb nur das Jahr nennen. Die Hausverwaltung rechnet auch bei
        # einem Kauf im Lauf des Jahres über das ganze Wirtschaftsjahr ab.
        bis = date(heute.year - 1, 12, 31)
        zeitraum = f"für das {bis.year} beendete Wirtschaftsjahr"
    else:
        von = letzte.bis + timedelta(days=1)
        bis = darlehensplan.plus_monate(von, 12) - timedelta(days=1)
        zeitraum = f"{fmt_datum(von)} bis {fmt_datum(bis)}"
    ab = (e.erwerb.lasten_ab or e.erwerb.datum) if e.erwerb is not None else None
    if bis < heute and (ab is None or ab <= bis):
        punkt("jahresabrechnung", f"Jahresabrechnung {zeitraum} erfassen, sobald sie vorliegt.")
    return _schritt("weg", titel, eingaben)


# --- Kanzleipaket ---

def _kanzleijahr(e: Einheit, heute: date) -> int:
    """Vorjahr wie in der Steueraufstellung; nach einem späteren Erwerb das Jahr des Erwerbs."""
    return max(heute.year - 1, e.erwerb.datum.year) if e.erwerb is not None else heute.year - 1


def _darlehenspunkte(db: Session, d: Darlehen, jahr: int, heute: date, anzahl_einheiten: int) -> list[OffeneEingabe]:
    von, bis = date(jahr, 1, 1), min(date(jahr, 12, 31), heute)
    if bis < von or (d.abgeloest_am is not None and d.abgeloest_am <= von):
        return []
    gemeinsam = f" (gemeinsam für {anzahl_einheiten} Einheiten)" if anzahl_einheiten > 1 else ""
    name = f"Darlehen {d.kreditgeber}{gemeinsam}"
    fehlt = darlehensplan.fehlende_angaben(d)
    # Der Plan kann trotz fehlender Angaben vorliegen (Tilgungsplan der Bank) oder mangels Zinssatz vorzeitig enden.
    plan = darlehensplan.berechnen(d, bis=bis) if fehlt or d.zinssatz is None else None
    if plan is not None and plan.quelle == "keiner":
        text = f"{name}: {', '.join(fehlt)} ergänzen, damit Vermetris die Zinsen berechnet."
    elif plan is not None and plan.zinssatz_fehlt_am is not None:
        text = f"{name}: Zinssatz ab {fmt_datum(plan.zinssatz_fehlt_am)} ergänzen, damit Vermetris die Zinsen berechnet."
    else:
        zinsen = darlehensplan.kapitaldienst_darlehen(db, d, von, bis).zinsen_offen
        if zinsen <= 0:
            return []
        text = f"{name}: Zinsen {jahr} von {fmt_euro(zinsen)} als Ausgabe übernehmen."
    return [OffeneEingabe(schluessel=f"darlehen_{d.id}", text=text, ziel="finanzierung", ziel_id=d.id)]


def _kanzlei(db: Session, e: Einheit, erwerbspunkte: dict, darlehen: Sequence[tuple[Darlehen, int]], heute: date,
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
    for d, anzahl in darlehen:
        # Ein Darlehen für mehrere Einheiten nur einmal durchrechnen.
        if (d.id, jahr) not in berechnet:
            berechnet[d.id, jahr] = _darlehenspunkte(db, d, jahr, heute, anzahl)
        eingaben += berechnet[d.id, jahr]
    return _schritt("kanzlei", f"Kanzleipaket {jahr}", eingaben)


def ermitteln(db: Session, einheiten: Sequence[Einheit], heute: date) -> list[EinheitEingaben]:
    ids = {e.id for e in einheiten}
    objekte = {e.immobilie_id for e in einheiten}
    if not ids:
        return []
    # Alle Einheiten der Objekte samt Objekt und Erwerb vorab laden, damit unten keine Abfragen je Einheit entstehen.
    objekt_einheiten = defaultdict(list)
    for x in db.scalars(select(Einheit).where(Einheit.immobilie_id.in_(objekte)).order_by(Einheit.id).options(
            selectinload(Einheit.immobilie), selectinload(Einheit.erwerb).selectinload(Erwerb.nebenkosten_positionen),
            selectinload(Einheit.erwerb).selectinload(Erwerb.einheiten))):
        objekt_einheiten[x.immobilie_id].append(x)
    vertraege = defaultdict(list)
    for v in db.scalars(select(Mietvertrag).where(
            or_(Mietvertrag.einheit_id.in_(ids), Mietvertrag.weitere_einheiten.any(Einheit.id.in_(ids)))).options(
            selectinload(Mietvertrag.weitere_einheiten), selectinload(Mietvertrag.konditionen), selectinload(Mietvertrag.parteien),
    ).order_by(Mietvertrag.startdatum, Mietvertrag.id)):
        for einheit_id in ids.intersection(v.einheit_ids):
            vertraege[einheit_id].append(v)
    abrechnungen = defaultdict(list)
    for a in db.scalars(select(WegAbrechnung).where(WegAbrechnung.einheit_id.in_(ids))):
        abrechnungen[a.einheit_id].append(a)
    mit_plan = set(db.scalars(select(Wirtschaftsplan.einheit_id).where(Wirtschaftsplan.einheit_id.in_(ids), Wirtschaftsplan.gueltig_ab <= heute)))
    serien = defaultdict(list)
    for s in db.scalars(select(KostenVorlage).where(KostenVorlage.immobilie_id.in_(objekte)).options(selectinload(KostenVorlage.positionen))):
        if any(p.kategorie in HAUSGELD_SERIE for p in s.positionen):
            serien[s.immobilie_id].append(s)
    darlehen = defaultdict(list)
    for d in db.scalars(select(Darlehen).where(am_objekt(objekte)).order_by(Darlehen.id).options(
            selectinload(Darlehen.einheiten), selectinload(Darlehen.tilgungsplan), selectinload(Darlehen.zinsperioden),
            selectinload(Darlehen.sondertilgungen), selectinload(Darlehen.belastungen), selectinload(Darlehen.auszahlungen),
            selectinload(Darlehen.ratenaenderungen))):
        zugeordnet = darlehen_einheiten(db, d, objekt_einheiten[d.immobilie_id])
        for x in zugeordnet:
            darlehen[x.id].append((d, len(zugeordnet)))
    anteile = defaultdict(list)
    for anteil in db.scalars(select(EigentumsAnteil).where(EigentumsAnteil.einheit_id.in_(ids))):
        anteile[anteil.einheit_id].append(anteil)
    mietzeiten = defaultdict(list)
    for z in anmietung.zeitraeume(db, ids):
        mietzeiten[z.einheit.id].append(z)
    erwerbe = {e.erwerb.id: e.erwerb for e in einheiten if e.erwerb is not None}
    erwerbspunkte = erwerbsstand.offene_punkte(db, list(erwerbe.values()))

    berechnet: dict[tuple[int, int], list[OffeneEingabe]] = {}
    ergebnis = []
    for e in einheiten:
        # Bis zum Kauf untervermietet: Auch die Mieten davor standen dem Nutzer zu.
        schritte = [_mietkonto(e, vertraege[e.id], heute, any(z.durch_erwerb for z in mietzeiten[e.id]))]
        if e.erwerb is None and mietzeiten[e.id]:
            beendet = all(z.bis is not None and z.bis < heute for z in mietzeiten[e.id])
            grund = "Die Anmietung ist beendet. Hast du die Einheit gekauft, erfasse den Erwerb." if beendet else "Die Einheit ist nur angemietet."
            schritte += [
                _entfaellt("weg", "Nächste WEG-Abrechnung", grund),
                _entfaellt("kanzlei", "Kanzleipaket", grund + " Untervermietung steht in einer eigenen Aufstellung unter Steuer."),
            ]
        else:
            if anteile[e.id] and all(a.gueltig_bis is not None and a.gueltig_bis < heute for a in anteile[e.id]):
                schritte.append(_entfaellt("weg", "Nächste WEG-Abrechnung", "Das erfasste Eigentum an der Einheit ist beendet."))
            else:
                passende = [s for s in serien[e.immobilie_id] if s.einheit_id in (None, e.id)]
                schritte.append(_weg(e, abrechnungen[e.id], e.id in mit_plan, passende,
                                     all(_ist_stellplatz(x) for x in objekt_einheiten[e.immobilie_id]), heute))
            schritte.append(_kanzlei(db, e, erwerbspunkte, darlehen[e.id], heute, berechnet))
        ergebnis.append(EinheitEingaben(einheit_id=e.id, anzahl=sum(len(s.eingaben) for s in schritte), schritte=schritte))
    return ergebnis
