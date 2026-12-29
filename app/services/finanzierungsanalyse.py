"""Lesende Finanzierungsanalyse; keine Änderung der Bankbericht-Methodik."""
from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session, selectinload

from app import zeitbasis
from app.geld import auf_cent
from app.models import Ausgabe, AusgabePosition, Darlehen, Einheit, Erwerb, Forderung, Immobilie, Mietvertrag, Zahlung, ZahlungZuordnung
from app.models_extensions import DarlehensZahlung, Sondertilgung
from app.services import analytics, darlehensplan as dp, finanzierung as fin, kategorien as K, tilgungsersatz
from app.services.mietkonto import TITELFORDERUNGEN, fmt_euro, mietzufluss

NULL = Decimal("0.00")
KALTMIETE = ("kaltmiete", "stellplatzmiete")
KOSTEN_UNBEKANNT = "Gemeinsame Kosten des Hauses lassen sich nicht aufteilen, weil Wohnflächen fehlen."
# Zwei umschaltbare Sichten, Sondertilgungen herausgerechnet.
KAPITALDIENST_TEXT = ("Kapitaldienst: erfasste Darlehenszahlungen (Ist), ohne Zahlungen, die einer erfassten Sondertilgung "
                      "nach Datum und Betrag entsprechen; nur, wenn jede erwartete Rate des Jahres erfasst ist. Keine Planersatzwerte.")
DSCR_ZAHLUNGSFLUSS = ("DSCR Zahlungsfluss = (alle erfassten Mietzahlungen und sonstigen Zahlungen der Mieter, einschließlich "
                      "Nebenkosten, minus alle bezahlten Ausgaben einschließlich umlagefähiger, ohne Finanzierungskosten) / Kapitaldienst. "
                      + KAPITALDIENST_TEXT)
DSCR_KALTMIETE = ("DSCR Nettokaltmiete = (gezahlte Kalt- und Stellplatzmiete, soweit Zahlungen diesen Forderungen zugeordnet "
                  "sind, minus bezahlte nicht umlagefähige Ausgaben ohne Finanzierungskosten) / Kapitaldienst. "
                  + KAPITALDIENST_TEXT)


def _monat(d):
    return d.replace(day=1)


def _ende(m):
    return dp.plus_monate(m, 1) - timedelta(days=1)


def _monate(von, bis):
    m = _monat(von)
    while m <= bis:
        yield m
        m = dp.plus_monate(m, 1)


def _summe(werte):
    return sum(werte, NULL)


def _vollstaendige_summe(werte):
    return _summe(werte) if werte and all(w is not None for w in werte) else None


def _quote(rest, wert):
    return rest / wert if rest is not None and wert is not None and wert > 0 else None


class _PlanIndex:
    """Sortierte Termine eines Plans für Abfragen per Binärsuche (lange Laufzeiten, viele Darlehen; Raspberry Pi)."""

    def __init__(self, d, plan):
        self.d, self.plan = d, plan
        self.daten = [z.datum for z in plan.zeilen]
        raten = [z for z in plan.zeilen if z.art in ("rate", "aussetzung")]  # Aussetzungstermine sind Ratentermine
        self.raten = [z.datum for z in raten]
        beginn = dp.effektiver_beginn(d)
        self.erste = d.erste_rate_am or (dp.plus_monate(beginn, 1) if beginn else None)
        self.bank = sorted(d.tilgungsplan, key=lambda z: (z.datum, z.id or 0)) if plan.quelle == "bank" else []
        self.bank_daten = [z.datum for z in self.bank]


def _planstand(ix: _PlanIndex, tag):
    """Keine Bankplan-Lücke als Null, keine Restschuld nach einem abgebrochenen Plan erfinden."""
    d, plan = ix.d, ix.plan
    if d.abgeloest_am is not None and tag >= d.abgeloest_am:
        return NULL
    beginn = dp.effektiver_beginn(d)
    if beginn and tag < beginn:
        return NULL
    if plan.quelle == "bank":
        if dp.auszahlungen_von(d):
            # Mit Tranchen gilt der Bankstand nur bis zur nächsten Valuta – zentral in bankstand_am
            return dp.bankstand_am(d, tag)
        k = bisect_right(ix.bank_daten, tag) - 1
        if k < 0:
            return None
        letzte = ix.bank[k]
        if letzte.restschuld is None:
            return None
        if letzte.restschuld == 0:
            return NULL
        # Bankplan nur im dokumentierten Zeitraum, ohne über fehlende Monate zu interpolieren.
        if _monat(letzte.datum) != _monat(tag):
            return None
        return auf_cent(letzte.restschuld)
    if plan.quelle != "plan":
        return None
    if d.laufzeitende and tag > d.laufzeitende:
        return NULL if plan.zeilen and plan.zeilen[-1].restschuld == 0 else None
    k = bisect_right(ix.daten, tag) - 1
    letzte = plan.zeilen[k] if k >= 0 else None
    if letzte and letzte.restschuld == 0:
        return NULL
    # Eine Sondertilgung ersetzt nicht den nächsten regelmäßigen Ratentermin.
    r = bisect_right(ix.raten, tag) - 1
    naechste = dp.naechster_ratentermin(ix.d, ix.raten[r], ix.erste) if r >= 0 else ix.erste
    if naechste is None or naechste <= tag:
        return None
    # Wie Plan.restschuld_zum: letzte Planzeile bis zum Stichtag, sonst Anfangssaldo (0 bei Tranchen);
    # bei Zinsen zum Monatsende einschließlich der Zuschläge
    if plan.zuschlaege:
        return plan.restschuld_zum(tag, dp.anfangssaldo(d), None)
    return letzte.restschuld if letzte else dp.anfangssaldo(d)


def darlehen_verlauf(d, heute):
    plan = dp.berechnen(d, prognose=True)
    ix = _PlanIndex(d, plan)
    hinweise = list(plan.hinweise)
    punkte = []
    if plan.quelle == "keiner":
        rest = auf_cent(d.restschuld) if d.restschuld is not None else None
        if d.abgeloest_am is not None and heute >= d.abgeloest_am:
            rest = NULL
        elif d.laufzeit_beginn and d.laufzeit_beginn > heute:
            rest = NULL
        elif rest is not None:
            # Es gibt kein Feld für das tatsächliche Erfassungsdatum des Saldos.
            punkte.append(dict(datum=heute, restschuld=rest, art="gepflegt"))
            hinweise.append("Gepflegte Restschuld: Erfassungsdatum unbekannt, Einzelpunkt am Abrufstichtag (kein historischer Nachweis).")
    else:
        rest = _planstand(ix, heute)
        start = (dp.effektiver_beginn(d) if plan.quelle == "plan" else None) or (plan.zeilen[0].datum if plan.zeilen else None)
        ende = d.laufzeitende or (plan.zeilen[-1].datum if plan.zeilen else None)
        if plan.zeilen and plan.zeilen[-1].restschuld == 0 and plan.quelle == "plan":
            ende = plan.zeilen[-1].datum
        if d.abgeloest_am is not None:
            ende = min(ende, d.abgeloest_am) if ende is not None else d.abgeloest_am
        if start and ende:
            # Der bestehende Dienst begrenzt berechnete Pläne auf 600 Raten.
            # Nach einem verkürzten Plan keine riesige künstliche Reihe erzeugen.
            ende = min(ende, dp.plus_monate(start, dp.MAX_MONATE))
            for m in _monate(start, ende):
                tag = min(_ende(m), ende)
                if m <= heute <= tag:
                    tag = heute
                if tag < start or (d.abgeloest_am is not None and tag >= d.abgeloest_am):
                    continue
                punkte.append(dict(datum=tag, restschuld=_planstand(ix, tag),
                                   art="prognose" if tag > heute else "modell"))
        hinweise.append("Vergangenheit aus dem Plan ist modelliert, nicht als Ist-Restschuld bestätigt. Zukunft: bisheriger Zinssatz nach Bindungsende, sofern keine Zinsperiode erfasst ist.")
    if d.abgeloest_am is not None:
        punkte.append(dict(datum=d.abgeloest_am, restschuld=NULL, art="bestaetigt"))
    bindung = d.end_zinsbindung
    if rest is None:
        hinweise.append("Restschuld am Stichtag unbekannt.")
    bindungsrest = None
    if bindung and (plan.quelle != "keiner" or (d.abgeloest_am is not None and bindung >= d.abgeloest_am)):
        bindungsrest = _planstand(ix, bindung)
    if bindung and bindungsrest is None:
        hinweise.append("Restschuld zum Zinsbindungsende nicht aus einem vollständigen Plan ableitbar.")
    return dict(darlehen_id=d.id, immobilie_id=d.immobilie_id, kreditgeber=d.kreditgeber,
                beginn=d.laufzeit_beginn, beginn_fachlich=dp.effektiver_beginn(d),
                laufzeitende=d.laufzeitende, end_zinsbindung=bindung,
                abgeloest_am=d.abgeloest_am,
                zinssatz=d.zinssatz, restschuld=rest, restschuld_bindungsende=bindungsrest,
                quelle=plan.quelle, punkte=punkte, hinweise=hinweise), ix


ERWERBSART = {"kauf": "Kauf", "erbschaft": "Erbschaft", "schenkung": "Schenkung", "neubau": "Neubau", "sonstiges": "Erwerb"}


def _zweck(db: Session, d: Darlehen, erwerbe: dict[int, Erwerb]) -> str:
    """Wofür das Darlehen ist: der finanzierte Erwerb (Bezeichnung, sonst Art und Einheiten),
    ohne Erwerb das Objekt mit ausdrücklich zugeordneten Einheiten. Ersetzt die laufende Nummer."""
    erwerb_id = d.erwerb_id
    if erwerb_id is None and d.einheiten and len({e.erwerb_id for e in d.einheiten}) == 1:
        erwerb_id = d.einheiten[0].erwerb_id
    e = erwerbe.get(erwerb_id) if erwerb_id is not None else None
    if e is None and erwerb_id is not None:
        e = erwerbe[erwerb_id] = db.get(Erwerb, erwerb_id)
    if e is not None:
        if e.bezeichnung and e.bezeichnung.strip():
            return e.bezeichnung.strip()
        art = ERWERBSART.get(e.art or "kauf", "Erwerb")
        namen = [x.bezeichnung or x.typ for x in sorted(e.einheiten, key=lambda x: x.id) if x.immobilie_id in fin.objekt_anteile(d)]
        if namen:
            return f"{art} {', '.join(namen[:2])}{' u. a.' if len(namen) > 2 else ''}"
        return f"{art} {e.datum:%m/%Y}"
    objekt = d.immobilie.name if d.immobilie else ""
    namen = [x.bezeichnung or x.typ for x in d.einheiten]
    return " ".join(filter(None, [objekt, ", ".join(namen[:2]) + (" u. a." if len(namen) > 2 else "") if namen else ""])) or "ohne Zuordnung"


def bezeichnungen(db: Session, darlehen: list[Darlehen]) -> dict[int, str]:
    """„Kreditgeber · Zweck“; bei Gleichstand mit Ursprungsbetrag, notfalls mit Nummer."""
    erwerbe: dict[int, Erwerb] = {}
    namen = {d.id: f"{d.kreditgeber} · {_zweck(db, d, erwerbe)}" for d in darlehen}
    for stufe in ("betrag", "nummer"):
        zaehler: dict[str, int] = defaultdict(int)
        for n in namen.values():
            zaehler[n] += 1
        for d in darlehen:
            if zaehler[namen[d.id]] > 1:
                namen[d.id] += f" · {fmt_euro(auf_cent(d.ursprungsbetrag))}" if stufe == "betrag" else f" · Nr. {d.id}"
    return namen


def _bewertung(b, heute):
    return dict(bewertung_id=b.id, einheit_id=b.einheit_id, datum=b.datum, methode=b.methode,
                betrag=auf_cent(b.betrag), veraltet=dp.plus_monate(b.datum, 36) < heute)


def _objekt(db, immo, darlehen, heute):
    # Objektbewertung hat Vorrang; alternativ ausschließlich vollständige Einheitenbewertungen
    # (Kennzeichen „veraltet“ bleibt). Der LTV verwendet die zentrale ltv_wert()
    # mit der eingestellten Wertbasis, inklusive Kaufpreisersatz.
    b = fin.neueste_bewertung(db, immo.id, heute)
    einheiten = db.query(Einheit).filter(Einheit.immobilie_id == immo.id).all()
    if b is not None:
        bewertungen = [_bewertung(b, heute)]
    else:
        einzel = [fin.neueste_bewertung_einheit(db, e.id, heute) for e in einheiten]
        bewertungen = [_bewertung(w, heute) for w in einzel if w is not None]
    lw = fin.ltv_wert(db, heute, immobilie_id=immo.id)
    wert = lw.betrag
    if wert is not None and wert <= 0:
        wert = None
    rest = _vollstaendige_summe([d["restschuld"] for d in darlehen]) if darlehen else NULL
    hinweise = []
    if wert is None:
        hinweise.append("Weder Bewertung noch Ertragswert noch Kaufpreis vorhanden; LTV nicht berechenbar.")
    if rest is None:
        hinweise.append("Mindestens eine Restschuld ist unbekannt; LTV nicht berechenbar.")
    return _ltv(immo.id, immo.name, rest, wert, bewertungen, hinweise, lw.quelle, lw.details)


def _ltv(id_, name, rest, wert, bewertungen, hinweise, ltv_quelle=None, ltv_details=None):
    return dict(immobilie_id=id_, name=name, restschuld=rest, wert=wert, ltv=_quote(rest, wert),
                ltv_quelle=ltv_quelle, ltv_details=ltv_details or {},
                bewertungen=bewertungen, bewertungsdatum=min((b["datum"] for b in bewertungen), default=None),
                veraltet=any(b["veraltet"] for b in bewertungen), hinweise=hinweise)


def _kapitaldienst(ix: _PlanIndex, raten, sonder, von, bis):
    """Ist-Kapitaldienst nur bei abgedeckten erwarteten Ratenmonaten; Sondertilgungen herausgerechnet.

    Rückgabe: (Kapitaldienst oder None, herausgerechnete Sondertilgungen, Kapitaldienst mit Planraten
    für nicht erfasste Monate oder None)."""
    d, plan = ix.d, ix.plan
    beginn = dp.effektiver_beginn(d)
    if beginn and beginn > bis:
        return NULL, NULL, NULL
    # Ratenabdeckung nach Ratenmonat (leer = Monat des Zahlungsdatums); der Geldfluss
    # selbst bleibt in _dscr nach Zahlungsdatum.
    rmonat = lambda r: _monat(r.ratenmonat) if r.ratenmonat is not None else _monat(r.datum)  # noqa: E731
    aktuell = [r for r in raten if von <= rmonat(r) <= bis]
    regulaer = [r for r in aktuell if (r.datum, auf_cent(r.betrag)) not in sonder]
    herausgerechnet = _summe([r.betrag for r in aktuell if (r.datum, auf_cent(r.betrag)) in sonder])
    # Erwartet sind nur regelmäßige Raten; Sondertilgungszeilen des Plans begründen keine Ratenpflicht.
    k0, k1 = bisect_right(ix.daten, von - timedelta(days=1)), bisect_right(ix.daten, bis)
    planraten: dict[date, Decimal] = defaultdict(lambda: NULL)
    for z in plan.zeilen[k0:k1]:
        if z.art in ("rate", "bank") and z.zahlung > 0:
            planraten[_monat(z.datum)] += z.zahlung
    erwartet = set(planraten)
    # Auch bei einem abgebrochenen/fehlenden Plan darf keine bestätigte Null entstehen.
    for m in _monate(von, bis):
        tag = min(_ende(m), bis)
        if beginn and tag < beginn:
            continue
        if d.abgeloest_am is not None:
            if m >= d.abgeloest_am:
                continue
            tag = min(tag, d.abgeloest_am - timedelta(days=1))
        if plan.quelle == "keiner" or _planstand(ix, tag) is None:
            erwartet.add(m)
    ist = _summe([z.betrag for z in regulaer])
    fehlend = erwartet - {rmonat(z) for z in regulaer}
    if fehlend:
        return None, herausgerechnet, ist + _summe([planraten[m] for m in fehlend]) if fehlend <= planraten.keys() else None
    return ist, herausgerechnet, ist


@dataclass
class Ertrag:
    """Einnahmen und bezahlte Ausgaben ohne Finanzierung je Kalenderjahr, Grundlage beider DSCR-Sichten."""
    einnahmen: dict[int, Decimal] = field(default_factory=lambda: defaultdict(lambda: NULL))  # Miet- und sonstige Zahlungen der Mieter
    miete_offen: dict[int, Decimal] = field(default_factory=lambda: defaultdict(lambda: NULL))  # Mietzahlungen ohne Forderung
    kalt: dict[int, Decimal] = field(default_factory=lambda: defaultdict(lambda: NULL))  # Kalt- und Stellplatzmiete laut Zuordnung
    ausgaben: dict[int, Decimal] = field(default_factory=lambda: defaultdict(lambda: NULL))  # Sicht Zahlungsfluss: alle
    ausgaben_nu: dict[int, Decimal] = field(default_factory=lambda: defaultdict(lambda: NULL))  # Sicht Nettokaltmiete: nicht umlagefähige
    jahre: set[int] = field(default_factory=set)  # Jahre mit erfasster Bewegung
    kosten_unbekannt: set[int] = field(default_factory=set)  # Jahre mit Kosten, die sich nicht aufteilen lassen

    def ausgabe(self, a: Ausgabe, p: AusgabePosition, anteil: Decimal = Decimal(1)) -> None:
        jahr = a.bezahlt_am.year if a.bezahlt_am else a.datum.year
        self.jahre.add(jahr)
        kategorie = K.grundkategorie(p.kategorie)
        if kategorie is not None and kategorie.steuergruppe == K.GRUPPE_FINANZIERUNG:
            return
        self.ausgaben[jahr] += p.betrag * anteil
        if not p.umlagefaehig:
            self.ausgaben_nu[jahr] += p.betrag * anteil


def ertrag_im_bestand(db: Session, heute: date, immobilie_id: int | None) -> Ertrag:
    """Ertrag des ganzen Bestands oder eines Objekts."""
    e = Ertrag()
    for a, p in analytics.zahlungsfluss_ausgaben(db, immobilie_id).filter(Ausgabe.bezahlt_am <= heute):
        e.ausgabe(a, p)
    zahlungen = analytics.zahlungsfluss_einnahmen(db, date(1, 1, 1), heute, immobilie_id).options(
        selectinload(Zahlung.zuordnungen).joinedload(ZahlungZuordnung.forderung))
    for z, _ in zahlungen:
        e.jahre.add(z.datum.year)
        e.einnahmen[z.datum.year] += z.betrag
        if z.art == "miete":
            e.miete_offen[z.datum.year] += mietzufluss(z)
    # Nettokaltmiete: Zahlungsanteile, die Kalt- oder Stellplatzmiet-Forderungen zugeordnet sind (nach Zahlungsdatum).
    zq = (db.query(Zahlung.datum, Forderung.typ, ZahlungZuordnung.betrag)
          .join(ZahlungZuordnung, ZahlungZuordnung.zahlung_id == Zahlung.id)
          .join(Forderung, Forderung.id == ZahlungZuordnung.forderung_id)
          .join(Mietvertrag, Mietvertrag.id == Zahlung.mietvertrag_id)
          .join(Einheit, Einheit.id == Mietvertrag.einheit_id)
          .filter(Zahlung.art == "miete", Zahlung.datum <= heute, Forderung.typ.not_in(TITELFORDERUNGEN)))
    if immobilie_id is not None:
        zq = zq.filter(Einheit.immobilie_id == immobilie_id)
    for datum, typ, betrag in zq:
        e.miete_offen[datum.year] -= betrag
        if typ in KALTMIETE:
            e.kalt[datum.year] += betrag
    return e


def dscr_je_jahr(db: Session, darlehen: list[Darlehen], indizes: dict[int, _PlanIndex], heute: date, ertrag: Ertrag,
                 anteilig: Callable[[Darlehen, Decimal], Decimal]) -> list[dict]:
    """Beide DSCR-Sichten je Kalenderjahr. `anteilig` gibt den Teil eines Darlehensbetrags zurück, der hier zählt."""
    raten = defaultdict(list)
    sonder = defaultdict(set)
    ids = [d.id for d in darlehen]
    if ids:
        for r in db.query(DarlehensZahlung).filter(DarlehensZahlung.darlehen_id.in_(ids), DarlehensZahlung.datum <= heute):
            raten[r.darlehen_id].append(r)
        for s in db.query(Sondertilgung).filter(Sondertilgung.darlehen_id.in_(ids)):
            sonder[s.darlehen_id].add((s.datum, auf_cent(s.betrag)))
    # Berichtsjahre ab der ersten erfassten Bewegung bzw. dem ersten Darlehensbeginn; mindestens Vorjahr und laufendes Jahr.
    jahre = [heute.year - 1, *ertrag.jahre]
    jahre += [d.laufzeit_beginn.year for d in darlehen if d.laufzeit_beginn and d.laufzeit_beginn <= heute]
    jahre += [r.datum.year for rs in raten.values() for r in rs]
    ergebnis = []
    for jahr in range(min(jahre), heute.year + 1):
        von, bis = date(jahr, 1, 1), min(date(jahr, 12, 31), heute)
        teile = [_kapitaldienst(indizes[d.id], raten[d.id], sonder[d.id], von, bis) for d in darlehen]
        teile = [tuple(None if x is None else anteilig(d, x) for x in t) for d, t in zip(darlehen, teile)]
        kd = _vollstaendige_summe([k for k, _, _ in teile]) if darlehen else NULL
        kd_plan = _vollstaendige_summe([p for _, _, p in teile]) if darlehen else NULL
        herausgerechnet = _summe([s for _, s, _ in teile])
        hinweise = []
        if kd is None or kd <= 0:
            hinweise.append("Kapitaldienst unbekannt, unvollständig oder null; DSCR nicht berechenbar.")
        if herausgerechnet:
            hinweise.append(f"Sondertilgungen herausgerechnet: {fmt_euro(herausgerechnet)}.")
        beitraege = _summe([anteilig(d, tilgungsersatz.im_zeitraum(d, von, bis)[0]) for d in darlehen])
        if beitraege:
            hinweise.append(f"Beiträge zum Tilgungsersatz ({fmt_euro(beitraege)}) zählen nicht zum Kapitaldienst.")
        bekannt = jahr in ertrag.jahre
        if not bekannt:
            hinweise.append("Keine erfassten Miet-/Bewirtschaftungsbewegungen; Ertrag unbekannt.")
        offen = ertrag.miete_offen[jahr]
        if bekannt and offen > 0:
            hinweise.append(f"Nettokaltmiete: {fmt_euro(offen)} Mietzahlungen ohne Zuordnung zu Forderungen sind nicht enthalten.")
        kosten_bekannt = bekannt and jahr not in ertrag.kosten_unbekannt
        if bekannt and not kosten_bekannt:
            hinweise.append(KOSTEN_UNBEKANNT)
        if jahr == heute.year:
            hinweise.append("Laufendes Jahr bis zum Stichtag, nicht hochgerechnet.")
        einnahmen, kalt = ertrag.einnahmen[jahr], ertrag.kalt[jahr]
        ausgaben, ausgaben_nu = auf_cent(ertrag.ausgaben[jahr]), auf_cent(ertrag.ausgaben_nu[jahr])
        fluss = einnahmen - ausgaben if kosten_bekannt else None
        netto = kalt - ausgaben_nu if kosten_bekannt else None
        ergebnis.append(dict(jahr=jahr, bis=bis, vollstaendiges_jahr=bis == date(jahr, 12, 31), kapitaldienst=kd,
                             kapitaldienst_mit_plan=kd_plan,
                             dscr_zahlungsfluss_mit_plan=_quote(fluss, kd_plan),
                             dscr_kaltmiete_mit_plan=_quote(netto, kd_plan),
                             sondertilgungen=herausgerechnet,
                             einnahmen_zahlungsfluss=einnahmen if bekannt else None,
                             ausgaben_zahlungsfluss=ausgaben if kosten_bekannt else None,
                             dscr_zahlungsfluss=_quote(fluss, kd),
                             einnahmen_kaltmiete=kalt if bekannt else None,
                             ausgaben_kaltmiete=ausgaben_nu if kosten_bekannt else None,
                             dscr_kaltmiete=_quote(netto, kd), hinweise=hinweise))
    return ergebnis


def berechnen(db: Session, immobilie_id: int | None = None, *, heute: date | None = None):
    heute = heute or zeitbasis.heute()
    iq = db.query(Immobilie)
    dq = db.query(Darlehen)
    if immobilie_id is not None:
        iq = iq.filter(Immobilie.id == immobilie_id)
        dq = dq.filter(fin.am_objekt([immobilie_id]))
    darlehen = dq.order_by(Darlehen.id).all()
    daten, indizes = [], {}
    namen_je_darlehen = bezeichnungen(db, darlehen)
    for d in darlehen:
        row, ix = darlehen_verlauf(d, heute)
        row["bezeichnung"] = namen_je_darlehen[d.id]
        row["immobilie_ids"] = list(fin.objekt_anteile(d))
        row["anteil"] = Decimal(1)  # hier steht immer das ganze Darlehen
        if aufteilung := fin.objekt_anteile_text(db, d):
            row["hinweise"].append(f"Finanziert Einheiten in mehreren Objekten: {aufteilung}. Hier steht das ganze Darlehen, je Objekt zählt der Anteil.")
        daten.append(row)
        indizes[d.id] = ix
    daten.sort(key=lambda d: (d["end_zinsbindung"] is None, d["end_zinsbindung"] or date.max, d["darlehen_id"]))
    je_id = {d.id: d for d in darlehen}

    def anteilig(objekt_id: int) -> list[dict]:
        return [{**x, "restschuld": None if x["restschuld"] is None else fin.objekt_betrag(je_id[x["darlehen_id"]], x["restschuld"], objekt_id)}
                for x in daten if objekt_id in x["immobilie_ids"]]

    objekte = [_objekt(db, i, anteilig(i.id), heute)
               for i in iq.order_by(Immobilie.id)]
    rest = _vollstaendige_summe([o["restschuld"] for o in objekte])
    wert = _vollstaendige_summe([o["wert"] for o in objekte])
    gesamt = _ltv(None, "Portfolio" if immobilie_id is None else "Ausgewähltes Objekt", rest, wert,
                  [b for o in objekte for b in o["bewertungen"]],
                  ["Mindestens ein Objekt hat keine vollständige Restschuld oder Wertbasis."] if rest is None or wert is None else [],
                  next((o["ltv_quelle"] for o in objekte if o["ltv_quelle"]), None),
                  next((o["ltv_details"] for o in objekte if o["ltv_details"]), None))
    naechste = next((d["end_zinsbindung"] for d in daten if d["end_zinsbindung"] and d["end_zinsbindung"] >= heute
                      and (d["abgeloest_am"] is None or d["end_zinsbindung"] < d["abgeloest_am"])
                    and d["restschuld"] != 0), None)
    return dict(definition_version="finanzierung-v1", stichtag=heute, immobilie_id=immobilie_id,
                darlehen=daten, objekte=objekte, gesamt=gesamt, naechste_zinsbindung=naechste,
                dscr=dscr_je_jahr(db, darlehen, indizes, heute, ertrag_im_bestand(db, heute, immobilie_id),
                                  # Auf Objektebene zählt nur der Anteil des Objekts am Darlehen.
                                  lambda d, betrag: fin.objekt_betrag(d, betrag, immobilie_id)),
                definition_zahlungsfluss=DSCR_ZAHLUNGSFLUSS, definition_kaltmiete=DSCR_KALTMIETE, dscr_status="abgestimmt",
                hinweise=["Rechnerische Übersicht aus erfassten Daten – keine Finanzierungsberatung; Bankberechnungen können abweichen.",
                          "Bewertungsdatum bei mehreren Bewertungen: ältestes verwendetes Datum. LTV gemäß eingestellter Wertbasis (ltv_wert), inklusive Kaufpreisersatz.",
                          "DSCR: Erfasste Zahlungen sind nicht zwingend bankabgeglichen; monatliche Ratenabdeckung beweist keine vollständige Zahlungshistorie.",
                          "Der Bankbericht verwendet weiterhin seine planbasierte Kapitaldienstdeckung; Abweichungen zu dieser Ist-Sicht sind möglich."])
