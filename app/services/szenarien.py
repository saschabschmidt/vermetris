"""Szenarien: drei Prognosen des Bestands nebeneinander (vorsichtig, Basis, günstig).

Je Kalenderjahr: Kaltmiete und Stellplatz abzüglich Mietausfall, nicht umlagefähige Kosten, geplante
Maßnahmen, Zins und Tilgung. Umlagefähige Kosten vermieteter Einheiten trägt der Mieter und erscheinen
nicht; bei Leerstand und Inklusivmiete trägt sie der Eigentümer. Das erste Prognosejahr ist das nächste
volle Kalenderjahr; bis dahin wird unsichtbar fortgeschrieben.

Fehlende Angaben ersetzt ein Richtwert oder eine Fortschreibung und stehen unter „angenommen“. Was sich
nicht annehmen lässt, steht unter „nicht enthalten“. Vergangene Zahlungen kommen nicht vor.
Rechnerische Übersicht auf Basis der Annahmen, keine Finanz- oder Steuerberatung. Ohne Schreibzugriffe.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app import zeitbasis
from app.geld import auf_cent
from app.models import Ausgabe, AusgabePosition, Darlehen, Einheit, Immobilie, KostenVorlage, Massnahme, Mietvertrag
from app.models_extensions import EigentumsAnteil
from app.schemas_szenarien import GemeinsameAnnahmen, SzenarienAnnahmen, SzenarioAnnahmen, SzenarioSchluessel
from app.services import anmietung, finanzierung, finanzierungsanalyse, indexmiete, mietwert
from app.services import szenarien_darlehen as darlehen_verlauf
from app.services import szenarien_miete as sm
from app.services.kostentermine import MONATE_JE_TURNUS, termine
from app.services.szenarien_miete import NULL, Zeitleiste, euro, monat_plus

SCHLUESSEL: tuple[SzenarioSchluessel, ...] = ("vorsichtig", "basis", "guenstig")

# Prognose der Bundesbank vom Dezember 2026 (HVPI), danach das Inflationsziel der EZB.
INFLATION = {2027: 3.2, 2028: 2.6, 2029: 2.1}
INFLATION_DANACH = 2.0
# Bewirtschaftungskosten nach Anlage 3 ImmoWertV, fortgeschrieben auf Stichtage im Jahr 2026.
RICHTWERT_JAHR = 2026
INSTANDHALTUNG_QM = 14.4
VERWALTUNG_EINHEIT = 439.0

KAPPUNG, KAPPUNG_ANGESPANNT = Decimal(20), Decimal(15)
OHNE_FLAECHE = {"stellplatz", "garage", "tiefgarage", "carport"}
VERWALTUNG_KATEGORIEN = {"verwaltung", "hausgeld_nicht_umlagefaehig"}
INSTANDHALTUNG_KATEGORIEN = {"instandhaltung", "weg_ruecklage"}
ERLEDIGT = {"erledigt", "verworfen"}


def vorgaben(heute: date | None = None) -> SzenarienAnnahmen:
    heute = heute or zeitbasis.heute()
    inflation = {jahr: satz for jahr, satz in INFLATION.items() if jahr > heute.year}

    def szenario(anschlusszins: float, miete: float, kosten: float, ausfall: float, leerstand: int, wert: float) -> SzenarioAnnahmen:
        return SzenarioAnnahmen(inflation=dict(inflation), inflation_danach=INFLATION_DANACH, anschlusszins=anschlusszins, tilgung=2,
                                mietsteigerung=miete, kosten_ueber_inflation=kosten, mietausfall=ausfall, leerstand_monate=leerstand,
                                wertentwicklung=wert)

    return SzenarienAnnahmen(
        gemeinsam=GemeinsameAnnahmen(angespannter_markt=False, indexbremse=False, freie_einheiten_vermieten=True,
                                     instandhaltung_qm=INSTANDHALTUNG_QM, verwaltung_einheit=VERWALTUNG_EINHEIT,
                                     massnahmen_jahr=heute.year + 1),
        vorsichtig=szenario(6, 0, 1, 4, 6, 0), basis=szenario(4.1, 1.5, 0, 2, 3, 1), guenstig=szenario(3, 2, 0, 1, 1, 2))


@dataclass
class Kosten:
    """Wiederkehrende Kosten mit dem Anteil jeder Einheit."""
    anteile: dict[int, Decimal]  # Einheit → Gewicht, Summe 1
    basisjahr: int  # Preisstand des Betrags
    eigentuemer: dict[int, Decimal]  # Monatsindex → fälliger, nicht umlagefähiger Betrag
    umlage: dict[int, Decimal]  # Monatsindex → umlagefähiger Betrag, auf die Monate verteilt


def _name(e: Einheit) -> str:
    return e.bezeichnung or f"{e.typ} {e.id}"


def _ist_stellplatz(e: Einheit) -> bool:
    return (e.typ or "").strip().casefold() in OHNE_FLAECHE


def _hausgewichte(einheiten: list[Einheit]) -> tuple[dict[int, Decimal], bool]:
    """Anteil je Einheit an Kosten des ganzen Hauses: nach Wohnfläche, ersatzweise zu gleichen Teilen."""
    gruppe = [e for e in einheiten if not _ist_stellplatz(e)] or einheiten
    flaechen = {e.id: Decimal(str(e.flaeche)) for e in gruppe if e.flaeche}
    vollstaendig = len(flaechen) == len(gruppe)
    gesamt = sum(flaechen.values(), Decimal(0))
    if vollstaendig and gesamt > 0:
        return {i: f / gesamt for i, f in flaechen.items()}, True
    return {e.id: Decimal(1) / len(gruppe) for e in gruppe}, len(gruppe) == 1


class Berechnung:
    """Lädt den Bestand einmal und rechnet daraus alle Szenarien."""

    def __init__(self, db: Session, jahre: int, immobilie_id: int | None, einheit_id: int | None, annahmen: SzenarienAnnahmen, heute: date):
        self.db, self.heute, self.annahmen = db, heute, annahmen
        self.erstes, self.letztes = heute.year + 1, heute.year + jahre
        self.ende = date(self.letztes, 12, 31)
        start = monat_plus(heute, 1)
        self.zeit = Zeitleiste(start, sm.monatsdifferenz(start, self.ende) + 1)
        self.jahre = range(self.erstes, self.letztes + 1)
        self.angenommen: list[dict] = []
        self.nicht_enthalten: list[dict] = []
        self.moeglich: list[dict] = []

        if einheit_id is not None:
            e = db.get(Einheit, einheit_id)
            if e is None or (immobilie_id is not None and e.immobilie_id != immobilie_id):
                raise LookupError("Einheit nicht gefunden.")
            immobilie_id = e.immobilie_id
        elif immobilie_id is not None and db.get(Immobilie, immobilie_id) is None:
            raise LookupError("Objekt nicht gefunden.")
        self.immobilie_id, self.einheit_id = immobilie_id, einheit_id
        q = select(Immobilie).order_by(Immobilie.name, Immobilie.id)
        if immobilie_id is not None:
            q = q.where(Immobilie.id == immobilie_id)
        self.objekte = {o.id: o for o in db.scalars(q)}
        self.einheiten: dict[int, list[Einheit]] = {i: [] for i in self.objekte}
        for e in db.scalars(select(Einheit).where(Einheit.immobilie_id.in_(self.objekte)).order_by(Einheit.id)
                            .options(selectinload(Einheit.erwerb))):
            self.einheiten[e.immobilie_id].append(e)
        self.alle = {e.id: e for gruppe in self.einheiten.values() for e in gruppe}
        self.gewaehlt = {einheit_id} if einheit_id is not None else set(self.alle)
        self.gewichte = {i: _hausgewichte(gruppe) for i, gruppe in self.einheiten.items() if gruppe}
        self._besitz_laden()
        self.straenge = self._straenge()
        serien = self._serien()
        self.hat_serien = bool(serien)
        self.kosten = serien + self._richtwerte()
        self.massnahmen = self._massnahmen()
        self.darlehen = self._darlehen()
        self.wert = self._wert()

    # --- Bestand ---

    def _titel(self, e: Einheit) -> str:
        return _name(e) if self.immobilie_id is not None else f"{self.objekte[e.immobilie_id].name} · {_name(e)}"

    def _besitz_laden(self) -> None:
        """Monate, in denen die Einheit dem Nutzer gehört oder angemietet ist."""
        self.nur_angemietet: set[int] = set()
        self.besitz: dict[int, list[bool]] = {}
        mietzeiten = defaultdict(list)
        for z in anmietung.zeitraeume(self.db, self.alle):
            mietzeiten[z.einheit.id].append(z)
        anteile = defaultdict(list)
        for a in self.db.scalars(select(EigentumsAnteil).where(EigentumsAnteil.einheit_id.in_(self.alle))):
            anteile[a.einheit_id].append(a.gueltig_bis)
        for e in self.alle.values():
            von, bis = None, None
            erworben = anmietung.erwerb_ab(e)
            if erworben is not None and erworben > self.heute and not mietzeiten[e.id]:
                von = erworben
            enden = [z.bis for z in mietzeiten[e.id]] if erworben is None and mietzeiten[e.id] else anteile[e.id]
            if erworben is None and mietzeiten[e.id]:
                self.nur_angemietet.add(e.id)
            if enden and all(d is not None for d in enden):
                bis = max(d for d in enden if d is not None)
                if e.id in self.gewaehlt and self.heute <= bis <= self.ende:
                    self.angenommen.append(dict(text=f"{self._titel(e)}: gerechnet bis zum {bis:%d.%m.%Y}, dem Ende von "
                                                f"{'Anmietung' if e.id in self.nur_angemietet else 'Eigentum'}.", ziel="einheit", ziel_id=e.id))
            self.besitz[e.id] = [(von is None or sm.monatsende(m) >= von) and (bis is None or m <= bis) for m in self.zeit.monate]

    def _straenge(self) -> list[sm.Strang]:
        je_haupt: dict[int, list[Mietvertrag]] = defaultdict(list)
        abgedeckt: set[int] = set()
        for v in self.db.scalars(select(Mietvertrag).where(Mietvertrag.einheit_id.in_(self.alle)).order_by(Mietvertrag.startdatum, Mietvertrag.id)
                                 .options(selectinload(Mietvertrag.konditionen), selectinload(Mietvertrag.weitere_einheiten))):
            je_haupt[v.einheit_id].append(v)
            ende = sm.vertragsende(v)
            if ende is None or ende >= self.heute:
                abgedeckt.update(v.weitere_einheit_ids)
        straenge = []
        for e in self.alle.values():
            if not any(self.besitz[e.id]):
                continue
            eigene: list[Mietvertrag] = []
            vergangen: list[Mietvertrag] = []
            for v in je_haupt[e.id]:
                ende = sm.vertragsende(v)
                (eigene if ende is None or ende >= self.heute else vergangen).append(v)
            if not eigene and e.id in abgedeckt:
                if e.id == self.einheit_id:
                    self.nicht_enthalten.append(dict(text=f"{self._titel(e)}: mitvermietet. Die Miete steht bei der Haupteinheit des Vertrags.",
                                                     ziel="einheit", ziel_id=e.id))
                continue
            vertraege = []
            for v in eigene:
                gelesen = sm.einlesen(v, self.zeit)
                if gelesen is None:
                    self._merken(e, self.nicht_enthalten, f"{self._titel(e)}: Am Vertrag ab {v.startdatum:%d.%m.%Y} ist keine Kaltmiete erfasst.",
                                 "vertrag", v.id)
                else:
                    vertraege.append(gelesen)
            if eigene and not vertraege:
                continue
            straenge.append(self._strang(e, vertraege, eigene or vergangen))
        return straenge

    def _merken(self, e: Einheit, liste: list[dict], text: str, ziel: str, ziel_id: int | None) -> None:
        if e.id in self.gewaehlt:
            liste.append(dict(text=text, ziel=ziel, ziel_id=ziel_id))

    def _strang(self, e: Einheit, vertraege: list[sm.Vertrag], bekannte: list[Mietvertrag]) -> sm.Strang:
        letzter = max(bekannte, key=lambda v: (sm.vertragsende(v) or date.max, v.startdatum), default=None)
        einheiten = letzter.einheit_ids if letzter is not None else [e.id]
        kondition = max((k for k in letzter.konditionen if k.kaltmiete is not None or k.stellplatzmiete is not None),
                        key=lambda k: k.gueltig_ab, default=None) if letzter is not None else None
        stellplatz = auf_cent(kondition.stellplatzmiete or 0) if kondition is not None else NULL
        # Marktmiete nur, wenn sie für alle mitvermieteten Wohn- und Nutzflächen bekannt ist
        flaechen = [self.alle[i] for i in einheiten if i in self.alle and not _ist_stellplatz(self.alle[i])]
        markt = [(x, mietwert.marktmiete_einheit(self.db, x).qm) for x in flaechen]
        strang = sm.Strang(e, self._titel(e), vertraege, None, "", einheiten, besitz=self.besitz[e.id],
                           neu_vermieten=self.annahmen.gemeinsam.freie_einheiten_vermieten)
        if markt and all(qm is not None and x.flaeche for x, qm in markt):
            strang.neu_miete = auf_cent(sum((Decimal(str(qm)) * Decimal(str(x.flaeche)) for x, qm in markt), Decimal(0))), stellplatz
            strang.neu_quelle = "markt"
        elif kondition is not None and letzter is not None:
            strang.neu_miete, strang.neu_quelle = (auf_cent(kondition.kaltmiete or 0), stellplatz), "letzte"
            strang.neu_inklusiv = letzter.nebenkosten_art == "inklusiv"
        if not vertraege and strang.neu_miete is None:
            self._merken(e, self.nicht_enthalten, f"{self._titel(e)}: Miete unbekannt. Die Einheit steht leer, es gibt weder eine frühere Miete "
                         "noch eine Marktmiete.", "einheit", e.id)
        elif not vertraege and strang.neu_vermieten:
            self._merken(e, self.angenommen, f"{self._titel(e)}: Steht leer und wird nach dem angenommenen Leerstand "
                         f"{'zur Marktmiete' if strang.neu_quelle == 'markt' else 'zur letzten Miete'} neu vermietet.", "einheit", e.id)
        elif not vertraege:
            self._merken(e, self.angenommen, f"{self._titel(e)}: Steht leer und bleibt leer.", "einheit", e.id)
        for v in vertraege:
            if v.index and v.ende is None and e.id in self.gewaehlt:
                offen = indexmiete.vorschlag(self.db, v.vertrag, self.heute)
                if offen["moeglich"] and offen["differenz"] > 0:
                    self.moeglich.append(dict(text=f"{self._titel(e)}: Indexmiete kann von {euro(Decimal(str(offen['miete_alt'])))} auf "
                                              f"{euro(Decimal(str(offen['miete_neu'])))} steigen.", ziel="vertrag", ziel_id=v.vertrag.id))
        return strang

    # --- Kosten ---

    def _anteile(self, immobilie_id: int, einheit_id: int | None) -> dict[int, Decimal]:
        if einheit_id is not None:
            return {einheit_id: Decimal(1)}
        return self.gewichte[immobilie_id][0] if immobilie_id in self.gewichte else {}

    def _serien(self) -> list[Kosten]:
        ergebnis: list[Kosten] = []
        mit_darlehen = {i for d in self.db.scalars(select(Darlehen).where(finanzierung.am_objekt(self.objekte)))
                        if d.abgeloest_am is None or d.abgeloest_am > self.heute for i in finanzierung.objekt_anteile(d)}
        self.verwaltet: set[int] = set()  # Einheiten mit erfassten Verwaltungskosten
        self.instandhaltung: dict[int, Decimal] = defaultdict(Decimal)  # erfasst je Einheit und Jahr
        bescheide: dict[tuple[int, int | None], KostenVorlage] = {}
        gemeinsam_ohne_flaeche: set[int] = set()
        for v in self.db.scalars(select(KostenVorlage).where(KostenVorlage.immobilie_id.in_(self.objekte)).order_by(KostenVorlage.id)
                                 .options(selectinload(KostenVorlage.positionen), selectinload(KostenVorlage.ausgaben))):
            anteile = self._anteile(v.immobilie_id, v.einheit_id)
            if not anteile:
                continue
            if v.turnus == "individuell":
                if v.grundsteuerbescheid is not None:
                    vorher = bescheide.get((v.immobilie_id, v.einheit_id))
                    if vorher is None or vorher.grundsteuerbescheid is None or vorher.grundsteuerbescheid.leistung_bis < v.grundsteuerbescheid.leistung_bis:
                        bescheide[v.immobilie_id, v.einheit_id] = v
                continue
            faellig = [t for t in termine(v, self.ende) if t >= self.zeit.start]
            positionen = [p for p in v.positionen if p.kategorie != "schuldzinsen" or v.immobilie_id not in mit_darlehen]
            selbst = sum((auf_cent(p.betrag) for p in positionen if not p.umlagefaehig), NULL)
            umlage = sum((auf_cent(p.betrag) for p in positionen if p.umlagefaehig), NULL)
            if not faellig or not (selbst or umlage):
                continue
            k = Kosten(anteile, max(self.heute.year, v.erster_termin.year), defaultdict(Decimal), defaultdict(Decimal))
            schritt = MONATE_JE_TURNUS[v.turnus]
            # Umlagefähige Kosten auf die Monate verteilen, damit ein Leerstand unabhängig vom Zahlungstag zählt
            for t in termine(v, self.ende):
                i = self.zeit.index(t)
                if i >= 0:
                    k.eigentuemer[i] += selbst
                for j in range(max(i, 0), min(i + schritt, self.zeit.anzahl)):
                    k.umlage[j] += umlage / schritt
            ergebnis.append(k)
            if v.einheit_id is None and not self.gewichte[v.immobilie_id][1]:
                gemeinsam_ohne_flaeche.add(v.immobilie_id)
            je_jahr = sum(1 for t in faellig if t.year == self.erstes)
            for p in positionen:
                if p.kategorie in VERWALTUNG_KATEGORIEN:
                    self.verwaltet.update(anteile)
                if p.kategorie in INSTANDHALTUNG_KATEGORIEN:
                    for i, a in anteile.items():
                        self.instandhaltung[i] += auf_cent(p.betrag) * je_jahr * a
        for (objekt, einheit), v in bescheide.items():
            # Bescheide gelten je Jahr; für die Prognose gilt der letzte weiter
            bescheid = v.grundsteuerbescheid
            if bescheid is None:
                continue
            monat = auf_cent(bescheid.jahresbetrag) / 12
            umlagefaehig = all(p.umlagefaehig for p in v.positionen)
            werte = {i: monat for i in range(self.zeit.anzahl)}
            ergebnis.append(Kosten(self._anteile(objekt, einheit), max(self.heute.year, bescheid.leistung_bis.year),
                                   {} if umlagefaehig else werte, werte if umlagefaehig else {}))
        if self.einheit_id is not None:
            for i in gemeinsam_ohne_flaeche:
                self.angenommen.append(dict(text="Gemeinsame Kosten des Hauses sind zu gleichen Teilen verteilt, weil Wohnflächen fehlen.", ziel="objekt", ziel_id=i))
        return ergebnis

    def _richtwerte(self) -> list[Kosten]:
        """Übliche Kosten für Wohnungen, zu denen nichts oder zu wenig erfasst ist."""
        g = self.annahmen.gemeinsam
        qm, je_wohnung = Decimal(str(g.instandhaltung_qm)), Decimal(str(g.verwaltung_einheit))
        ergebnis: list[Kosten] = []
        ohne_instandhaltung, ohne_verwaltung, ohne_flaeche = [], [], []

        def dazu(e: Einheit, jahresbetrag: Decimal) -> None:
            ergebnis.append(Kosten({e.id: Decimal(1)}, max(RICHTWERT_JAHR, self.heute.year),
                                   {i: jahresbetrag / 12 for i in range(self.zeit.anzahl)}, {}))

        for e in self.alle.values():
            if e.id in self.nur_angemietet or _ist_stellplatz(e) or not any(self.besitz[e.id]):
                continue
            if qm > 0:
                if e.flaeche:
                    fehlt = qm * Decimal(str(e.flaeche)) - self.instandhaltung[e.id]
                    if fehlt > 0:
                        dazu(e, fehlt)
                        ohne_instandhaltung.append(e)
                else:
                    ohne_flaeche.append(e)
            eigentumswohnung = e.mea_zaehler is not None and e.mea_nenner is not None and e.mea_zaehler != e.mea_nenner
            if je_wohnung > 0 and eigentumswohnung and e.id not in self.verwaltet:
                dazu(e, je_wohnung)
                ohne_verwaltung.append(e)

        def anzahl(liste: list[Einheit]) -> int:
            return sum(1 for e in liste if e.id in self.gewaehlt)

        def zahl(x: Decimal) -> str:
            return f"{x:.2f}".replace(".", ",")

        def einheiten(n: int) -> str:
            return "1 Einheit" if n == 1 else f"{n} Einheiten"

        if n := anzahl(ohne_instandhaltung):
            self.angenommen.append(dict(text=f"Instandhaltung für {einheiten(n)}: Richtwert {zahl(qm)} € je m² und Jahr, erfasste "
                                        "Instandhaltung und Zuführung zur WEG-Rücklage sind angerechnet.", ziel="kosten", ziel_id=None))
        if n := anzahl(ohne_verwaltung):
            self.angenommen.append(dict(text=f"Verwaltung für {einheiten(n)}: Richtwert {zahl(je_wohnung)} € je Eigentumswohnung und Jahr.",
                                        ziel="kosten", ziel_id=None))
        for e in ohne_flaeche:
            self._merken(e, self.nicht_enthalten, f"{self._titel(e)}: Instandhaltung, weil die Wohnfläche fehlt.", "einheit", e.id)
        return ergebnis

    def _massnahmen(self) -> list[tuple[str, Decimal]]:
        """Offene Maßnahmen: angenommene Angebote, sonst Budget, abzüglich schon bezahlter Rechnungen."""
        offen = list(self.db.scalars(select(Massnahme).where(Massnahme.immobilie_id.in_(self.objekte), Massnahme.status.not_in(ERLEDIGT))
                                     .order_by(Massnahme.id).options(selectinload(Massnahme.angebote))))
        bezahlt: dict[int, Decimal] = defaultdict(lambda: NULL)
        for massnahme_id, rechnung in self.db.execute(select(Ausgabe.massnahme_id, AusgabePosition.betrag).join(AusgabePosition).where(
                Ausgabe.massnahme_id.in_([m.id for m in offen]), Ausgabe.bezahlt_am.is_not(None))):
            if massnahme_id is not None:
                bezahlt[massnahme_id] += auf_cent(rechnung)
        ergebnis = []
        jahr = self.annahmen.gemeinsam.massnahmen_jahr
        for m in offen:
            anteil = sum((a for i, a in self._anteile(m.immobilie_id, m.einheit_id).items() if i in self.gewaehlt), Decimal(0))
            if self.einheit_id is None:
                anteil = Decimal(1)
            if not anteil:
                continue
            angenommen = [auf_cent(a.betrag) for a in m.angebote if a.angenommen]
            betrag: Decimal | None = auf_cent(m.budget) if m.budget is not None else None
            if angenommen:
                betrag = sum(angenommen, NULL)
            if betrag is None:
                self.nicht_enthalten.append(dict(text=f"Maßnahme „{m.titel}“: weder Budget noch angenommenes Angebot erfasst.", ziel="massnahmen", ziel_id=None))
                continue
            rest = auf_cent((betrag - bezahlt[m.id]) * anteil)
            if rest <= 0:
                continue
            if jahr is None or jahr not in self.jahre:
                self.nicht_enthalten.append(dict(text=f"Maßnahme „{m.titel}“ über {euro(rest)}.", ziel="massnahmen", ziel_id=None))
            else:
                ergebnis.append((m.titel, rest))
        return ergebnis

    # --- Darlehen und Wert ---

    def _darlehen(self) -> list[tuple[darlehen_verlauf.Grundlage, Decimal, str]]:
        ergebnis = []
        liste = list(self.db.scalars(select(Darlehen).where(finanzierung.am_objekt(self.objekte)).order_by(Darlehen.id)))
        namen = finanzierungsanalyse.bezeichnungen(self.db, liste)
        for d in liste:
            anteil = Decimal(1)
            if self.einheit_id is not None:
                gruppe = finanzierung.darlehen_einheiten(self.db, d, self.einheiten.get(d.immobilie_id))
                e = next((x for x in gruppe if x.id == self.einheit_id), None)
                if e is None:
                    continue
                anteil, art = finanzierung.gewicht(e, gruppe)
                if art == "gleichen Teilen":
                    self.angenommen.append(dict(text=f"{namen[d.id]}: zu gleichen Teilen auf die finanzierten Einheiten verteilt, "
                                                "weil Kaufpreisanteile und Flächen fehlen.", ziel="darlehen", ziel_id=d.id))
            elif self.immobilie_id is not None:
                anteil = finanzierung.objekt_anteile(d).get(self.immobilie_id, Decimal(0))
            if not anteil:
                continue
            g = darlehen_verlauf.grundlage(d, self.heute, self.ende, namen[d.id])
            if isinstance(g, str):
                self.nicht_enthalten.append(dict(text=g, ziel="darlehen", ziel_id=d.id))
            elif g is not None:
                self.angenommen += [dict(text=h, ziel="darlehen", ziel_id=d.id) for h in g.hinweise]
                ergebnis.append((g, anteil, namen[d.id]))
        return ergebnis

    def _wert(self) -> Decimal | None:
        """Heutiger Wert nach der eingestellten Wertbasis; None, wenn keiner bekannt ist."""
        if self.einheit_id is not None:
            if self.einheit_id in self.nur_angemietet:
                return None
            betrag = finanzierung.ltv_wert(self.db, self.heute, einheit=self.alle[self.einheit_id]).betrag
            if not betrag:
                self.nicht_enthalten.append(dict(text="Wert: weder Bewertung noch Kaufpreis erfasst.", ziel="einheit", ziel_id=self.einheit_id))
            return betrag or None
        summe, bekannt = NULL, False
        for o in self.objekte.values():
            einheiten = self.einheiten[o.id]
            if einheiten and all(e.id in self.nur_angemietet or not any(self.besitz[e.id]) for e in einheiten):
                continue
            betrag = finanzierung.ltv_wert(self.db, self.heute, immobilie_id=o.id).betrag
            if betrag:
                summe, bekannt = summe + betrag, True
            else:
                self.nicht_enthalten.append(dict(text=f"Wert von {o.name}: weder Bewertung noch Kaufpreis erfasst.", ziel="objekt", ziel_id=o.id))
        return summe if bekannt else None

    # --- Szenario ---

    def szenario(self, schluessel: SzenarioSchluessel) -> dict:
        a: SzenarioAnnahmen = getattr(self.annahmen, schluessel)
        g = self.annahmen.gemeinsam
        inflation = {j: Decimal(str(a.inflation.get(j, a.inflation_danach))) for j in range(self.heute.year, self.letztes + 2)}
        steigerung = sm.Steigerung(inflation, Decimal(str(a.mietsteigerung)), KAPPUNG_ANGESPANNT if g.angespannter_markt else KAPPUNG,
                                   g.indexbremse, a.leerstand_monate)
        monate = self.zeit.monate
        miete: dict[int, Decimal] = defaultdict(lambda: NULL)
        umlage: dict[int, list[Decimal]] = {i: [Decimal(0)] * len(monate) for i in self.alle}
        ereignisse: list[dict] = []
        for strang in self.straenge:
            v = sm.fortschreiben(strang, self.zeit, steigerung)
            for i, anteile in v.umlage.items():
                if i in umlage:
                    umlage[i] = [min(Decimal(1), x + y) for x, y in zip(umlage[i], anteile)]
            if strang.einheit.id not in self.gewaehlt:
                continue
            for m, betrag in zip(monate, v.miete):
                miete[m.year] += betrag
            ereignisse += [dict(monat=m, art=art, titel=strang.name, text=text) for m, art, text in v.ereignisse]

        # Preisstand je Jahr, bezogen auf heute
        preis = {self.heute.year: Decimal(1)}
        for j in range(self.heute.year + 1, self.letztes + 1):
            preis[j] = preis[j - 1] * (1 + (inflation[j] + Decimal(str(a.kosten_ueber_inflation))) / 100)
        kosten: dict[int, Decimal] = defaultdict(Decimal)
        for k in self.kosten:
            for i, anteil in k.anteile.items():
                if i not in self.gewaehlt:
                    continue
                besitz = self.besitz[i]
                for n, m in enumerate(monate):
                    if not besitz[n] or m.year < self.erstes:
                        continue
                    betrag = k.eigentuemer.get(n, NULL) + k.umlage.get(n, NULL) * (1 - umlage[i][n])
                    if betrag:
                        kosten[m.year] += betrag * anteil * preis[m.year] / preis[max(min(k.basisjahr, m.year), self.heute.year)]

        zins: dict[int, Decimal] = defaultdict(Decimal)
        tilgung: dict[int, Decimal] = defaultdict(Decimal)
        ersatz: dict[int, Decimal] = defaultdict(Decimal)
        restschuld: dict[int, Decimal] = defaultdict(Decimal)
        for grundlage, anteil, name in self.darlehen:
            verlauf = darlehen_verlauf.fortschreiben(grundlage, Decimal(str(a.anschlusszins)), Decimal(str(a.tilgung)), self.ende)
            for j in self.jahre:
                zins[j] += verlauf.zins.get(j, NULL) * anteil
                tilgung[j] += verlauf.tilgung.get(j, NULL) * anteil
                ersatz[j] += verlauf.ersatz.get(j, NULL) * anteil
                restschuld[j] += verlauf.restschuld.get(j, NULL) * anteil
            zusatz = "" if anteil == 1 else " (ganzes Darlehen)"
            ereignisse += [dict(monat=m, art="darlehen", titel=name, text=text + zusatz) for m, text in verlauf.ereignisse]

        massnahmen: dict[int, Decimal] = defaultdict(lambda: NULL)
        for titel, betrag in self.massnahmen:
            jahr = g.massnahmen_jahr or self.erstes
            massnahmen[jahr] += betrag
            ereignisse.append(dict(monat=date(jahr, 1, 1), art="massnahme", titel=titel, text=f"Geplante Maßnahme, {euro(betrag)}"))

        zeilen, summe, schwaechstes = [], NULL, (NULL, 0)
        for n, j in enumerate(self.jahre, start=1):
            m_netto = auf_cent(miete[j] * (1 - Decimal(str(a.mietausfall)) / 100))
            k_jahr, z_jahr, t_jahr, e_jahr = auf_cent(kosten[j]), auf_cent(zins[j]), auf_cent(tilgung[j]), auf_cent(ersatz[j])
            ueberschuss = m_netto - k_jahr - massnahmen[j] - z_jahr - t_jahr - e_jahr
            summe += ueberschuss
            if n == 1 or ueberschuss < schwaechstes[0]:
                schwaechstes = ueberschuss, j
            zeilen.append(dict(jahr=j, miete=m_netto, kosten=k_jahr, massnahmen=massnahmen[j], zins=z_jahr, tilgung=t_jahr, tilgungsersatz=e_jahr,
                               ueberschuss=ueberschuss, restschuld=auf_cent(restschuld[j]),
                               wert=auf_cent(self.wert * (1 + Decimal(str(a.wertentwicklung)) / 100) ** n) if self.wert is not None else None))
        return dict(schluessel=schluessel, jahre=zeilen, summe=summe, schwaechstes_jahr=schwaechstes[1],
                    ereignisse=sorted((e for e in ereignisse if e["monat"] <= self.ende), key=lambda e: (e["monat"], e["titel"])))


def _eindeutig(hinweise: list[dict]) -> list[dict]:
    return list({(h["text"], h["ziel"], h["ziel_id"]): h for h in hinweise}.values())


def berechnen(db: Session, *, jahre: int = 15, immobilie_id: int | None = None, einheit_id: int | None = None,
              annahmen: SzenarienAnnahmen | None = None, heute: date | None = None) -> dict:
    heute = heute or zeitbasis.heute()
    annahmen = annahmen or vorgaben(heute)
    b = Berechnung(db, jahre, immobilie_id, einheit_id, annahmen, heute)
    szenarien = [b.szenario(s) for s in SCHLUESSEL]
    ohne_miete = all(not zeile["miete"] for s in szenarien for zeile in s["jahre"])
    leer = ohne_miete and not b.darlehen and not b.hat_serien
    return dict(stichtag=heute, erstes_jahr=b.erstes, letztes_jahr=b.letztes, annahmen=annahmen, leer=leer, szenarien=szenarien,
                angenommen=_eindeutig(b.angenommen), nicht_enthalten=_eindeutig(b.nicht_enthalten), moeglich=b.moeglich)
