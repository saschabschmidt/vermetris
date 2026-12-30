"""Erfasste Zahlungsflüsse und bedingte Prognose, ohne Schreibzugriffe."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session, selectinload

from app import zeitbasis
from app.geld import auf_cent
from app.models import Ausgabe, Darlehen, Einheit, Immobilie, KostenVorlage, Mietvertrag, mietvertrag_einheiten
from app.models_extensions import DarlehensZahlung
from app.models_tilgungsersatz import Tilgungsersatz
from app.services import analytics, ausgabe_zahlungen, darlehensplan as dp, finanzierungsanalyse, mietkonto, tilgungsersatz
from app.services.finanzierung import am_objekt, objekt_anteile, objekt_betrag
from app.services.kategorien import ausgabengruppe
from app.services.kostentermine import termine

NULL = Decimal("0.00")
FELDER = ("einnahmen", "ausgaben", "zins", "tilgung", "kapitaldienst_unaufgeteilt", "tilgungsersatz")


@dataclass
class Werte:
    einnahmen: Decimal = NULL
    ausgaben: Decimal = NULL
    faellige_serienausgaben: Decimal = NULL
    zins: Decimal = NULL
    tilgung: Decimal = NULL
    kapitaldienst_unaufgeteilt: Decimal = NULL
    tilgungsersatz: Decimal = NULL  # Beiträge abzüglich Erstattungen und Auszahlungen
    beobachtet: bool = False
    planersatz: bool = False
    aufteilung_fehlt: bool = False
    einnahmen_fehlen: bool = False
    ausgaben_fehlen: bool = False
    kapitaldienst_fehlt: bool = False
    ausgaben_je_gruppe: dict[str, Decimal] = field(default_factory=dict)

    def ausgabe(self, kategorie: str, betrag: Decimal) -> None:
        gruppe = ausgabengruppe(kategorie)
        self.ausgaben += betrag
        self.ausgaben_je_gruppe[gruppe] = self.ausgaben_je_gruppe.get(gruppe, NULL) + betrag

    def addieren(self, andere: Werte) -> None:
        for feld in (*FELDER, "faellige_serienausgaben"):
            setattr(self, feld, getattr(self, feld) + getattr(andere, feld))
        for feld in ("beobachtet", "planersatz", "aufteilung_fehlt", "einnahmen_fehlen", "ausgaben_fehlen", "kapitaldienst_fehlt"):
            setattr(self, feld, getattr(self, feld) or getattr(andere, feld))
        for gruppe, betrag in andere.ausgaben_je_gruppe.items():
            self.ausgaben_je_gruppe[gruppe] = self.ausgaben_je_gruppe.get(gruppe, NULL) + betrag

    def lesen(self, prognose: bool) -> dict:
        quelle = "prognose" if prognose else "ist_mit_planwerten" if self.planersatz else "ist"
        metadaten = {"planersatz": self.planersatz, "quelle": quelle,
                      "faellige_serienausgaben": None if prognose else self.faellige_serienausgaben,
                      "ausgaben_je_gruppe": dict(self.ausgaben_je_gruppe)}
        if not prognose and not self.beobachtet and not self.planersatz:
            return {**dict.fromkeys((*FELDER, "kapitaldienst_gesamt", "netto", "kumuliert", "kumuliert_prognose")), **metadaten}
        werte = {f: getattr(self, f) for f in FELDER}
        werte.update(metadaten)
        netto = self.einnahmen - self.ausgaben - self.zins - self.tilgung - self.kapitaldienst_unaufgeteilt - self.tilgungsersatz
        if self.einnahmen_fehlen:
            werte["einnahmen"] = None
        if self.ausgaben_fehlen:
            werte["ausgaben"] = None
        if self.kapitaldienst_fehlt or self.aufteilung_fehlt:
            werte["zins"] = werte["tilgung"] = None
        if self.kapitaldienst_fehlt:
            werte["kapitaldienst_unaufgeteilt"] = None
        werte["kapitaldienst_gesamt"] = None if self.kapitaldienst_fehlt else self.zins + self.tilgung + self.kapitaldienst_unaufgeteilt
        werte["netto"] = None if self.einnahmen_fehlen or self.ausgaben_fehlen or self.kapitaldienst_fehlt else netto
        werte["kumuliert"] = werte["kumuliert_prognose"] = None
        return werte


def _monat(d: date) -> date:
    return d.replace(day=1)


def _monate(von: date, bis: date):
    while von <= bis:
        yield von
        von = dp.plus_monate(von, 1)


def _jahre_seit(von: date, datum: date) -> int:
    return max(0, ((datum.year - von.year) * 12 + datum.month - von.month) // 12)


def _monatsende(m: date) -> date:
    return dp.plus_monate(m, 1) - timedelta(days=1)


def _scope(db, ebene, immobilie_id, einheit_id):
    if ebene == "portfolio" and immobilie_id is None and einheit_id is None:
        return None
    if ebene == "objekt" and einheit_id is None and immobilie_id is not None and db.get(Immobilie, immobilie_id):
        return immobilie_id
    if ebene == "einheit" and einheit_id is not None:
        e = db.get(Einheit, einheit_id)
        if e is not None and (immobilie_id is None or immobilie_id == e.immobilie_id):
            return e.immobilie_id
    raise ValueError("Ebene und Objekt-/Einheitsauswahl passen nicht zusammen.")


def _zinskopie(a: Ausgabe) -> bool:
    return (a.beschreibung or "").startswith("Schuldzinsen laut Darlehensplan")


def _zins_abgrenzung(a, p, darlehen, raten, ersatzmonate=None, *, zahlungstag=None, zinssumme=None):
    """Entscheidung: enthalten, sicher neutralisiert oder unklar (keine Nettozahl).

    Auch periodenübergreifende Planübernahmen werden mit allen Raten abgeglichen,
    nicht nur mit den Raten des gerade ausgewählten Berichtszeitraums. `zinssumme`: bei einem
    Darlehen über mehrere Objekte die Schuldzinsen aller Teilausgaben, sonst der Betrag der Position.
    """
    if p.kategorie != "schuldzinsen":
        return "enthalten"
    if a.darlehen_id is None:
        return "unklar" if any(a.immobilie_id in objekt_anteile(d) for d in darlehen.values()) else "enthalten"
    zahlungstag = zahlungstag or a.bezahlt_am
    betrag = p.betrag if zinssumme is None else zinssumme
    zs = raten.get(a.darlehen_id, [])
    if a.leistung_von and a.leistung_bis:
        von, bis = a.leistung_von, a.leistung_bis
    else:
        von, bis = _monat(zahlungstag), _monatsende(zahlungstag)
    treffer = [z for z in zs if von <= z.datum <= bis]
    # Die Ersatzliste enthält ausschließlich tatsächlich in diesem Bericht
    # eingesetzte Zeilen; außerhalb des Ausschnitts nichts als abgedeckt annehmen.
    ersatz = (ersatzmonate or {}).get(a.darlehen_id, {})
    zeitraum = set(_monate(_monat(von), _monat(bis))) if ersatz else set()
    ersetzt = zeitraum.intersection(ersatz)
    if ersetzt:
        if zeitraum <= ersetzt:
            return "neutralisiert_planersatz"
        if _zinskopie(a):
            d = darlehen.get(a.darlehen_id)
            plan = dp.berechnen(d, bis=bis) if d else None
            erwartet = {_monat(z.datum) for z in plan.zeilen
                        if dp.zinsereignis(z) and von <= z.datum <= bis} if plan else set()
            abgedeckt = {_monat(z.datum) for z in treffer} | ersetzt
            if erwartet and erwartet <= abgedeckt:
                return "neutralisiert_planersatz"
            return "unklar"
        # Manuelle Sammelausgabe: der Ersatzmonat ist abgedeckt, die echten
        # Raten müssen wie zuvor eine bekannte, betragsmäßig passende Aufteilung
        # haben. Ohne auflösbaren Gesamtzins keine Schätzung der Teilbeträge.
        if zeitraum - ersetzt <= {_monat(z.datum) for z in treffer}:
            planzeilen = [(z, bekannt) for m in ersetzt for z, bekannt in ersatz[m] if von <= z.datum <= bis]
            if (planzeilen and all(bekannt for _, bekannt in planzeilen)
                    and treffer and all(z.zinsen is not None for z in treffer)
                    and sum((z.zinsen for z in treffer), NULL)
                    + sum((z.zinsen for z, _ in planzeilen), NULL) == betrag):
                return "neutralisiert_planersatz"
        return "unklar"
    if _zinskopie(a):
        # Zusammengefasste Übernahme: jede Monatsrate muss tatsächlich erfasst sein.
        # Leistungsbeginn kann vor dem ersten Ratentermin liegen; maßgeblich ist der Plan.
        d = darlehen.get(a.darlehen_id)
        plan = dp.berechnen(d, bis=bis) if d else None
        erwartet = {_monat(z.datum) for z in plan.zeilen if dp.zinsereignis(z) and von <= z.datum <= bis} if plan else set()
        if erwartet and erwartet <= {_monat(z.datum) for z in treffer}:
            if not treffer:
                return "unklar"
            if all(z.zinsen is None for z in treffer):
                return "neutralisiert"  # vollständig unaufgeteilt: bisherige Monatsregel
            # Sonst belegt die Monatsübereinstimmung allein keine Zinsdeckung: bei explizit
            # aufgeteilten Zahlungen muss die Zinssumme exakt passen. Gemischte
            # Fälle liegen in der Spanne [bekannter Zinsanteil, bekannt + unaufgeteilte Beträge];
            # außerhalb der Spanne ist die Zuordnung unmöglich, innerhalb fehlt die eindeutige
            # Zuordnung – beides unklar.
            if any(z.zinsen is None for z in treffer):
                return "unklar"
            return "neutralisiert" if sum((z.zinsen for z in treffer), NULL) == betrag else "unklar"
        return "unklar"
    # Ohne Leistungszeitraum nur ein exakter Zahlungstag, nicht der gesamte Monat.
    manuelle_treffer = treffer if a.leistung_von and a.leistung_bis else [z for z in treffer if z.datum == zahlungstag]
    if manuelle_treffer and all(z.zinsen is not None for z in manuelle_treffer) and sum((z.zinsen for z in manuelle_treffer), NULL) == betrag:
        return "neutralisiert"
    # Ohne eindeutige Zuordnung kann es sich um eine Kopie oder zusätzliche Zinsen handeln.
    return "unklar" if zs else "enthalten"


def _zinssummen(db: Session, darlehen: dict[int, Darlehen]) -> dict[tuple, Decimal]:
    """Schuldzinsen der Teilausgaben je Zeitraum für Darlehen über mehrere Objekte.

    Jedes Objekt hat dort seine eigene Ausgabe; mit den Raten des ganzen Darlehens
    lässt sich nur die Summe vergleichen.
    """
    geteilt = [d.id for d in darlehen.values() if len(objekt_anteile(d)) > 1]
    summen: dict[tuple, Decimal] = defaultdict(lambda: NULL)
    if geteilt:
        for a in db.query(Ausgabe).filter(Ausgabe.darlehen_id.in_(geteilt), Ausgabe.bezahlt_am.isnot(None)):
            summen[_zinsschluessel(a)] += sum((p.betrag for p in a.positionen if p.kategorie == "schuldzinsen"), NULL)
    return summen


def _zinsschluessel(a: Ausgabe) -> tuple:
    return (a.darlehen_id, a.leistung_von, a.leistung_bis, a.bezahlt_am)


def _planersatz_zeilen(d: Darlehen, plan: dp.Plan, heute: date) -> dict:
    """Bankplan bewahrt im ORM die fehlende Aufteilung, PlanZeile allein nicht.

    bankplan() sortiert nach Datum und ersetzt fehlende Anteile durch 0.
    Deshalb mit den gleich sortierten Originalzeilen abgleichen, ohne den
    bestehenden Planservice oder seine Verbraucher zu verändern.
    """
    bank = sorted(d.tilgungsplan, key=lambda t: t.datum) if plan.quelle == "bank" else []
    ergebnis = defaultdict(list)
    for i, z in enumerate(plan.zeilen):
        if z.art not in ("rate", "bank", "sondertilgung") or z.datum > heute:
            continue
        bekannt = z.zinsen is not None and z.tilgung is not None and z.zinsen + z.tilgung == z.zahlung
        if plan.quelle == "bank":
            bekannt = bekannt and i < len(bank) and bank[i].zinsanteil is not None and bank[i].tilgungsanteil is not None
        ergebnis[_monat(z.datum)].append((z, bekannt))
    return ergebnis


def _fehlende_sondertilgungen(plan: dp.Plan, zahlungen: list, monat: date, heute: date) -> list:
    """Sondertilgungen eines Monats mit erfasster Rate, zu denen keine Zahlung erfasst ist.

    Als erfasst gilt eine Zahlung über denselben Betrag oder eine Monatssumme, die Rate und
    Sondertilgung zusammen abdeckt (gemeinsame Abbuchung; 5 % Spielraum, weil Raten vom Plan abweichen).
    """
    zeilen = [z for z in plan.zeilen if _monat(z.datum) == monat and z.datum <= heute and z.zahlung > 0]
    sonder = [z for z in zeilen if z.art == "sondertilgung"]
    if not sonder or sum((z.betrag for z in zahlungen), NULL) >= Decimal("0.95") * sum((z.zahlung for z in zeilen), NULL):
        return []
    betraege = [auf_cent(z.betrag) for z in zahlungen]
    fehlend = []
    for z in sonder:
        if auf_cent(z.zahlung) in betraege:
            betraege.remove(auf_cent(z.zahlung))
        else:
            fehlend.append(z)
    return fehlend


def _plan(d, ende, anschlusszins):
    """Nur belastbare berechnete Pläne; Bankplan mit fehlenden Aufteilungen nicht zu Null machen."""
    if dp.fehlende_angaben(d):
        return None
    return dp.berechnen(d, bis=ende, anschlusszins=anschlusszins, prognose=True)


def _serienbetraege(db: Session, objekt: int | None, heute: date) -> tuple[list, dict]:
    """Bankanteile nach Buchungstag, offene Positionen nach Fälligkeit."""
    q = analytics.zahlungsfluss_ausgaben(db, objekt).filter(
        Ausgabe.vorlage_id.isnot(None), Ausgabe.vorlage_termin.isnot(None),
    )
    ist, offen = [], defaultdict(list)
    for a, ps, teile, salden in ausgabe_zahlungen.mit_bankanteilen(db, q, heute):
        ist.extend((a, p, tag, betrag) for p, tag, betrag in teile)
        offen[a.vorlage_id, a.vorlage_termin].extend((p, salden[p.id], a.einheit_id) for p in ps)
    return ist, offen


def berechnen(db: Session, von: date, ebene: str = "portfolio", immobilie_id: Optional[int] = None,
              einheit_id: Optional[int] = None, prognose_jahre: int = 0, inflation: Decimal = NULL,
              kostensteigerung: Decimal = NULL, anschlusszins: Optional[Decimal] = None,
              planersatz: bool = False, *, heute: Optional[date] = None) -> dict:
    heute = heute or zeitbasis.heute()
    aktuell = _monat(heute)
    analytics.anzahl_monate(von, aktuell)
    if not 0 <= prognose_jahre <= 30:
        raise ValueError("Prognosehorizont muss zwischen 0 und 30 Jahren liegen.")
    for wert in (inflation, kostensteigerung, anschlusszins):
        if wert is not None and not Decimal(str(wert)).is_finite():
            raise ValueError("Annahmen müssen endliche Zahlen sein.")
    inflation, kostensteigerung = Decimal(str(inflation)), Decimal(str(kostensteigerung))
    anschlusszins = Decimal(str(anschlusszins)) if anschlusszins is not None else None
    if not (-99 <= inflation <= 100 and -99 <= kostensteigerung <= 100) or (anschlusszins is not None and not 0 <= anschlusszins <= 100):
        raise ValueError("Annahmen außerhalb des zulässigen Prozentbereichs.")
    objekt = _scope(db, ebene, immobilie_id, einheit_id)
    start = dp.plus_monate(aktuell, 1)
    ende = dp.plus_monate(start, 12 * prognose_jahre) - timedelta(days=1)
    monate = list(_monate(von, aktuell))
    zukunft = list(_monate(start, ende))
    daten = {m: Werte() for m in monate + zukunft}
    gemeinsam = {m: Werte() for m in monate + zukunft}
    hinweise = {
        "Ist: erfasste Zahlungsflüsse bis zum Stichtag, nicht zwingend bankabgeglichen. Monate ohne erfasste Bewegung sind Lücken.",
        "Keine Kautionen, Anfangsguthaben, AfA oder Steuern; keine ungeklärten Bankumsätze oder Verteilungsschlüssel.",
        "Zinskopien aus dem Plan werden nicht als zusätzlicher Abfluss gezählt; unklare Überschneidungen ergeben eine Lücke.",
        "Prognose: laufende Verträge und bekannte Konditionen, keine Neuvermietung; Kosten nur aus Vorlagen. Indexannahme nur auf Kaltmiete, Steigerungen jährlich ab Prognosebeginn.",
        "Fällige offene Serienausgaben stehen beim Termin. Bestätigte Bankanteile fließen am Buchungstag in die Ist-Ausgaben ein.",
        "Darlehensprognose aus dem bestehenden Plan (modellierter, nicht bestätigter Restschuldverlauf); Rate bleibt ohne erfasste Änderung bestehen. Nach Zinsbindung: Anschlusszins als Annahme, sonst bisheriger Zins; vertraglich erfasste Zinsperioden haben Vorrang.",
        "Kumuliert ab gewähltem Ist-Beginn; nach einer unbekannten Periode ist auch die Gesamtsumme unbekannt. Prognose kumuliert ab Prognosebeginn wird separat ausgewiesen.",
    }
    if planersatz:
        hinweise.discard("Ist: erfasste Zahlungsflüsse bis zum Stichtag, nicht zwingend bankabgeglichen. Monate ohne erfasste Bewegung sind Lücken.")
        hinweise.add("Ist: erfasste Zahlungsflüsse bis zum Stichtag, nicht zwingend bankabgeglichen. Monate ohne erfasste Bewegung und ohne Planersatz bleiben Lücken.")
        hinweise.add("Fehlende Ist-Raten durch Planwerte ersetzt (gekennzeichnet); keine bestätigten Zahlungen.")
        hinweise.add("In Monaten mit Planersatz ohne andere erfasste Bewegungen sind Einnahmen und Ausgaben erfasste Nullsummen, keine bestätigte Kontovollständigkeit.")
    if ebene == "einheit":
        hinweise.add("Objektebene, nicht auf Einheiten verteilt: gemeinsame Kosten, nicht ausschließlich einer Einheit zugeordnete "
                     "Darlehen und Mietverträge über mehrere Einheiten (z. B. Wohnung mit Stellplatz), separat und nicht im Einheitsnetto.")
    # Verträge über mehrere Einheiten: ohne Verteilungsschlüssel nicht vollständig der Haupteinheit zurechnen.
    mehrere_einheiten = {r[0] for r in db.query(mietvertrag_einheiten.c.mietvertrag_id).distinct()} if ebene == "einheit" else set()

    def vertrag_einheit(vertrag_id, haupteinheit_id):
        return None if vertrag_id in mehrere_einheiten else haupteinheit_id

    def topf(m, zuordnung):
        if ebene != "einheit" or zuordnung == einheit_id:
            return daten[m]
        if zuordnung is None:
            return gemeinsam[m]
        return None

    dq = db.query(Darlehen).options(selectinload(Darlehen.tilgungsersatz).selectinload(Tilgungsersatz.zahlungen))
    if objekt is not None:
        dq = dq.filter(am_objekt([objekt]))
    darlehen = {d.id: d for d in dq}
    zinssummen = _zinssummen(db, darlehen)
    raten = defaultdict(list)
    if darlehen:
        for z in db.query(DarlehensZahlung).filter(DarlehensZahlung.darlehen_id.in_(darlehen), DarlehensZahlung.datum <= heute):
            raten[z.darlehen_id].append(z)
    def darlehen_einheit(d):
        return d.einheit_ids[0] if len(d.einheit_ids) == 1 else None

    # Der Cashflow zeigt den gesamten Geldeingang. Die Mietstatistik gliedert Titelanteile als sonstige Einnahmen.
    for z, eid in analytics.zahlungsfluss_einnahmen(db, von, heute, objekt):
        w = topf(_monat(z.datum), vertrag_einheit(z.mietvertrag_id, eid))
        if w is not None:
            w.einnahmen += z.betrag
            w.beobachtet = True
    ersatzmonate = defaultdict(dict)
    ohne_rate: dict[int, list[date]] = {}
    for d in darlehen.values():
        eid = darlehen_einheit(d)

        def anteil(betrag, d=d):
            """Auf Objekt- und Einheitsebene nur der Anteil des Objekts."""
            return objekt_betrag(d, betrag, objekt)

        for t in d.tilgungsersatz:
            for tz in t.zahlungen:
                w = topf(_monat(tz.datum), eid) if von <= tz.datum <= heute else None
                if w is not None:
                    beitrag, auszahlung = tilgungsersatz.geldfluss(tz)
                    w.tilgungsersatz += anteil(beitrag) - anteil(auszahlung)
                    w.beobachtet = True
            if zukunft and d.abgeloest_am is None:
                fluss = [(termin, auf_cent(t.beitrag)) for termin in tilgungsersatz.beitragstermine(t, start, ende)]
                if (erwartet_am := tilgungsersatz.erwartete_auszahlung(t, start)) is not None:
                    fluss.append((erwartet_am[0], -erwartet_am[1]))
                for tag, betrag in fluss:
                    w = topf(_monat(tag), eid) if tag <= ende else None
                    if w is not None:
                        w.tilgungsersatz += anteil(betrag)

        ist_monate = set()
        for z in raten[d.id]:
            if not von <= z.datum <= heute:
                continue
            m = _monat(z.datum)
            w = topf(m, eid)
            if w is None:
                continue
            ist_monate.add(m)
            w.beobachtet = True
            if z.zinsen is None or z.tilgung is None or z.zinsen + z.tilgung != z.betrag:
                w.kapitaldienst_unaufgeteilt += anteil(z.betrag)
                w.aufteilung_fehlt = True
            else:
                w.zins += anteil(z.zinsen)
                w.tilgung += anteil(z.zinsen + z.tilgung) - anteil(z.zinsen)
        # Erwartete, aber nicht erfasste Raten sind keine bestätigten Nullen.
        plan_ist = dp.berechnen(d, bis=heute)
        erwartet = {_monat(z.datum) for z in plan_ist.zeilen if z.zahlung > 0 and z.datum <= heute}
        if plan_ist.quelle == "keiner" or not plan_ist.zeilen and dp.fehlende_angaben(d):
            erwartet |= {m for m in monate if (not d.laufzeit_beginn or _monatsende(m) >= d.laufzeit_beginn)
                          and (not d.laufzeitende or m <= d.laufzeitende)}
        elif plan_ist.zeilen and ((plan_ist.zeilen[-1].restschuld is not None and plan_ist.zeilen[-1].restschuld > 0)
                                   or plan_ist.quelle == "bank"):
            # Nächster Ratentermin aus dem Ratenkalender, nicht aus einer Auszahlungszeile; ohne Ratenzeile
            # erster vereinbarter bzw. aus dem effektiven Beginn abgeleiteter Termin – nie die Valuta
            letzte = max((z.datum for z in plan_ist.zeilen if z.art in ("rate", "bank", "aussetzung")), default=None)
            if letzte is not None:
                naechste = dp.naechster_ratentermin(d, letzte, letzte)
            else:
                beginn = dp.effektiver_beginn(d)
                naechste = d.erste_rate_am or (dp.plus_monate(beginn, 1) if beginn else None)
            # Ohne durchgehenden Plan nach dem letzten bekannten Ratentermin keine Null behaupten.
            if naechste is not None:
                erwartet |= {m for m in monate if m >= _monat(naechste) and
                             naechste <= heute and
                             (not d.laufzeitende or m <= d.laufzeitende)}
        elif not plan_ist.zeilen and plan_ist.hinweise:
            erwartet |= {m for m in monate if (not d.laufzeit_beginn or _monatsende(m) >= d.laufzeit_beginn)}
        if planersatz:
            for m in ist_monate:
                w = topf(m, eid)
                for z in _fehlende_sondertilgungen(plan_ist, [r for r in raten[d.id] if _monat(r.datum) == m], m, heute) if w else ():
                    w.zins += anteil(z.zinsen)
                    w.tilgung += anteil(z.zinsen + z.tilgung) - anteil(z.zinsen)
                    w.planersatz = True
        zeilen = _planersatz_zeilen(d, plan_ist, heute) if planersatz and plan_ist.quelle != "keiner" else {}
        for m in erwartet.intersection(monate) - ist_monate:
            if d.abgeloest_am is not None and m >= d.abgeloest_am:
                continue
            w = topf(m, eid)
            if w is None:
                continue
            if zeilen.get(m):
                for z, bekannt in zeilen[m]:
                    if bekannt:
                        w.zins += anteil(z.zinsen)
                        w.tilgung += anteil(z.zinsen + z.tilgung) - anteil(z.zinsen)
                    else:
                        w.kapitaldienst_unaufgeteilt += anteil(z.zahlung)
                        w.aufteilung_fehlt = True
                w.planersatz = True
                ersatzmonate[d.id][m] = zeilen[m]
            else:
                w.kapitaldienst_fehlt = True
                ohne_rate.setdefault(d.id, []).append(m)
                hinweise.add(f"Darlehen {d.id}: erwartete oder nicht prüfbare Ist-Raten fehlen; kein Planwert als Ist eingesetzt.")
        prognosemonate = [m for m in zukunft if d.abgeloest_am is None or m < d.abgeloest_am]
        if not prognosemonate or all(topf(m, eid) is None for m in prognosemonate):
            continue
        plan = _plan(d, ende, anschlusszins)
        if plan is None:
            hinweise.add(f"Darlehen {d.id}: vollständige Planangaben fehlen; Prognosekapitaldienst unbekannt.")
            for m in prognosemonate:
                w = topf(m, eid)
                if w is not None and (not d.laufzeit_beginn or _monatsende(m) >= d.laufzeit_beginn):
                    w.kapitaldienst_fehlt = True
            continue
        for h in plan.hinweise:
            hinweise.add(f"Darlehen {d.id}: {h}")
        for z in plan.zeilen:
            if z.art in ("auszahlung", "belastung", "aussetzung"):
                # Auszahlungen und Belastungen am Darlehenskonto sind weder Zins noch Tilgung im Cashflow;
                # zugeschlagene Zinsen einer Ratenaussetzung fließen nicht ab (Fachentscheidung)
                continue
            if start <= z.datum <= ende:
                w = topf(_monat(z.datum), eid)
                if w is not None:
                    w.zins += anteil(z.zinsen)
                    w.tilgung += anteil(z.zinsen + z.tilgung) - anteil(z.zinsen)
        # A truncated plan with remaining debt must not imply debt-free years.
        # Auszahlungszeilen dürfen den nächsten erwarteten Ratentermin nicht verschieben
        letzte = max((z.datum for z in plan.zeilen if z.art in ("rate", "bank", "aussetzung")), default=None)
        if not plan.zeilen or (plan.zeilen[-1].restschuld is not None and plan.zeilen[-1].restschuld > 0):
            # If the plan covers the horizon normally, the last scheduled rate can precede the month end.
            beginn = dp.effektiver_beginn(d)
            naechste = dp.naechster_ratentermin(d, letzte, letzte) if letzte else (d.erste_rate_am or (dp.plus_monate(beginn, 1) if beginn else None))
            if naechste is None:
                continue
            grenze = _monat(naechste)
            if d.laufzeitende and d.laufzeitende <= ende:
                grenze = min(grenze, _monat(d.laufzeitende))
            if grenze <= _monat(ende) and (d.abgeloest_am is None or any(m >= grenze for m in prognosemonate)):
                hinweise.add(f"Darlehen {d.id}: Restschuld am Planende nicht getilgt oder Plan abgebrochen; anschließender Kapitaldienst unbekannt.")
                for m in prognosemonate:
                    w = topf(m, eid)
                    if w is not None and m >= grenze:
                        w.kapitaldienst_fehlt = True

    serien_ist, serien_offen = _serienbetraege(db, objekt, heute)
    manuelle_ausgaben = analytics.zahlungsfluss_ausgaben(db, objekt).filter(
        (Ausgabe.vorlage_id.is_(None) | Ausgabe.vorlage_termin.is_(None)),
        Ausgabe.bezahlt_am >= von, Ausgabe.bezahlt_am <= heute,
    )

    def ist_ausgaben():
        yield from ((a, p, a.bezahlt_am, p.betrag) for a, p in manuelle_ausgaben)
        yield from ((a, p, tag, betrag) for a, p, tag, betrag in serien_ist if tag >= von)

    for a, p, tag, betrag in ist_ausgaben():
        w = topf(_monat(tag), a.einheit_id)
        if w is None:
            continue
        abgrenzung = _zins_abgrenzung(a, p, darlehen, raten, ersatzmonate, zahlungstag=tag, zinssumme=zinssummen.get(_zinsschluessel(a)))
        if abgrenzung == "neutralisiert_planersatz":
            hinweise.add(f"Schuldzinsen aus Ausgabe {a.id} durch Planersatz abgedeckt.")
            continue
        if abgrenzung == "neutralisiert":
            continue
        w.beobachtet = True
        if abgrenzung == "unklar":
            w.ausgaben_fehlen = True
            hinweise.add(f"Schuldzinsen aus Ausgabe {a.id}: Abgrenzung zur Ist-Rate nicht eindeutig; Netto der betroffenen Periode fehlt.")
        else:
            w.ausgabe(p.kategorie, betrag)

    if zukunft:
        vq = db.query(Mietvertrag).join(Einheit, Einheit.id == Mietvertrag.einheit_id).filter(
            Mietvertrag.startdatum <= heute, (Mietvertrag.enddatum.is_(None) | (Mietvertrag.enddatum >= heute)))
        if objekt is not None:
            vq = vq.filter(Einheit.immobilie_id == objekt)
        for v in vq:
            # Einzelvertrag: Haupteinheit; Vertrag über mehrere Einheiten: Objektebene (kein Verteilungsschlüssel).
            for m in zukunft:
                w = topf(m, vertrag_einheit(v.id, v.einheit_id))
                if w is None:
                    continue
                positionen, warnungen = mietkonto.soll_berechnen(v, m)
                if warnungen:
                    w.einnahmen_fehlen = True
                    hinweise.add(f"Vertrag {v.id}: Mietkonditionen in der Prognose nicht lückenlos.")
                faktor = (1 + inflation / 100) ** _jahre_seit(start, m)
                for p in positionen:
                    w.einnahmen += auf_cent(p.betrag * faktor) if v.mietart == "index" and p.typ == "kaltmiete" else p.betrag

    vq = db.query(KostenVorlage)
    if objekt is not None:
        vq = vq.filter(KostenVorlage.immobilie_id == objekt)
    for v in vq:
        for termin in termine(v, ende if zukunft else heute):
            if termin < von or heute < termin < start:
                continue
            bestand = serien_offen.get((v.id, termin))
            positionen = bestand if bestand is not None else [(p, p.betrag, v.einheit_id) for p in v.positionen]
            for p, betrag, eid in positionen:
                w = topf(_monat(termin), eid)
                if w is None or not betrag:
                    continue
                if termin <= heute:
                    w.faellige_serienausgaben += betrag
                elif p.kategorie == "schuldzinsen" and any(v.immobilie_id in objekt_anteile(d) for d in darlehen.values()):
                    w.ausgaben_fehlen = True
                    hinweise.add(f"Kostenvorlage {v.id}: Schuldzinsen nicht zusätzlich zum Plan gezählt; Zuordnung unklar.")
                elif bestand is not None:
                    w.ausgabe(p.kategorie, betrag)
                else:
                    faktor = (1 + kostensteigerung / 100) ** _jahre_seit(start, termin)
                    w.ausgabe(p.kategorie, auf_cent(betrag * faktor))

    punkte = []
    kumuliert, kumuliert_gemeinsam = NULL, NULL
    prognose_kum, prognose_kum_gemeinsam = NULL, NULL
    def punkt(ms, prognose):
        nonlocal kumuliert, kumuliert_gemeinsam, prognose_kum, prognose_kum_gemeinsam
        def werte(topf_daten, kum, p_kum):
            w = Werte()
            for m in ms:
                w.addieren(topf_daten[m])
            erg = w.lesen(prognose)
            kum = kum + erg["netto"] if kum is not None and erg["netto"] is not None else None
            erg["kumuliert"] = kum
            if prognose:
                p_kum = p_kum + erg["netto"] if p_kum is not None and erg["netto"] is not None else None
                erg["kumuliert_prognose"] = p_kum
            return erg, kum, p_kum
        erg, kumuliert, prognose_kum = werte(daten, kumuliert, prognose_kum)
        if ebene == "einheit":
            erg["objektebene"], kumuliert_gemeinsam, prognose_kum_gemeinsam = werte(gemeinsam, kumuliert_gemeinsam, prognose_kum_gemeinsam)
        erg.update(periode=f"{ms[0].year:04d}" if prognose else f"{ms[0]:%Y-%m}",
                   art="prognose" if prognose else "ist", von=ms[0],
                   bis=_monatsende(ms[-1]) if prognose else min(_monatsende(ms[-1]), heute))
        return erg
    for m in monate:
        punkte.append(punkt([m], False))
    jahre = defaultdict(list)
    for m in zukunft:
        jahre[m.year].append(m)
    for ms in jahre.values():
        punkte.append(punkt(ms, True))
    namen = finanzierungsanalyse.bezeichnungen(db, [darlehen[i] for i in ohne_rate])
    return {"definition_version": "cashflow-v1", "einheit": "EUR", "ebene": ebene, "immobilie_id": objekt,
            "einheit_id": einheit_id, "annahmen": {"prognose_jahre": prognose_jahre, "inflation": inflation,
                "kostensteigerung": kostensteigerung, "anschlusszins": anschlusszins,
                "anschlusszins_standard": "Bisheriger Zins je Darlehen", "stichtag": heute, "planersatz": planersatz},
            "punkte": punkte, "hinweise": sorted(hinweise),
            "darlehen_ohne_rate": [{"darlehen_id": i, "bezeichnung": namen[i], "monate": sorted(ms)}
                                   for i, ms in ohne_rate.items()]}
