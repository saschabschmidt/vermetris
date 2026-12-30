"""Drei Banktabellen je Position zu einem Stichtag.

1. Finanzierung und Marktwert, 2. Eigentum und Mietkonditionen, 3. Adressen und Mieter.
Kürzel ist die Bezeichnung der Einheit. Fehlt sie oder ist sie doppelt, sperrt die Vorschau den Export.
Ein mitvermieteter Stellplatz gehört zur Position seiner Haupteinheit. Ein ganz erworbenes Haus kann
für Tabelle 1 ausdrücklich als eine Position gewählt werden; Tabellen 2 und 3 bleiben je Einheit.
Je Erwerb: Tabelle 1 fasst die Einheiten eines Erwerbs zu einer Position zusammen (Finanzierung
und Wert hängen am Erwerb); Einheiten ohne Erwerb bleiben eigene Positionen. Tabellen 2 und 3 bleiben je
Einheit, sind nach Erwerb geordnet und nennen ihn.
Gemeinsame Darlehen werden nach dem bestehenden Aufteilungsvorschlag verteilt und als anteilig markiert.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app import zeitbasis
from app.geld import auf_cent
from app.models import Darlehen, Einheit, Erwerb, Immobilie, Mietvertrag, mietvertrag_einheiten
from app.models_extensions import EigentumsAnteil, MietvertragEmpfangskonto
from app.services import darlehensplan
from app.services.eigentum import bruch, bruch_text
from app.services.finanzierung import NULL, darlehen_einheiten, gewicht, kaufpreis_ltv, ltv_wert, restschuld_zum
from app.services import vertragsparteien
from app.services.indexmiete import kondition_am
from app.services.mietwert import _bewerten, ansatz_einheit, jahresmiete_einheit

NICHT_WOHNEN = {"stellplatz", "garage"}
OHNE_ANSATZ = "Kein Bewertungsansatz hinterlegt."  # betrifft nur den geschätzten Marktwert


@dataclass
class Position:
    kuerzel: str | None
    einheiten: list[Einheit]
    haus: Immobilie | None = None
    erwerb: Erwerb | None = None


@dataclass
class Darlehenswerte:
    ursprung: Decimal
    rest: Decimal | None
    rate: Decimal | None
    gruppe: list[Einheit]
    kreditgeber: str
    zinsbindung: date | None
    zinssatz: Decimal | None
    darlehen: Darlehen
    hinweis: str | None = None


@dataclass
class Ergebnis:
    stichtag: date
    finanzierung: list[dict] = field(default_factory=list)
    eigentum: list[dict] = field(default_factory=list)
    adressen: list[dict] = field(default_factory=list)
    fehler: list[str] = field(default_factory=list)
    hinweise: list[str] = field(default_factory=list)
    einheiten: list[dict] = field(default_factory=list)
    faktor_einheitlich: Decimal | None = None
    ltv_fussnote: str = ""  # eingestellte LTV-Wertebasis und Rangfolge für Exporte/Bericht
    je_erwerb: bool = False


def _name(e: Einheit) -> str:
    return e.bezeichnung or f"{e.typ} #{e.id}"


def _wohnen(e: Einheit) -> bool:
    return (e.typ or "").casefold() not in NICHT_WOHNEN


def _laufend(tag: date):
    return (Mietvertrag.startdatum <= tag, or_(Mietvertrag.enddatum.is_(None), Mietvertrag.enddatum >= tag))


def iban_anzeige(iban: str | None, voll: bool) -> str | None:
    if not iban:
        return None
    iban = iban.replace(" ", "").upper()
    if voll:
        return " ".join(iban[i:i + 4] for i in range(0, len(iban), 4))
    return f"{iban[:2]}…{iban[-4:]}" if len(iban) > 6 else "…"


def _hauptvertrag(db: Session, e: Einheit, tag: date) -> Mietvertrag | None:
    return db.scalar(select(Mietvertrag).where(Mietvertrag.einheit_id == e.id, *_laufend(tag)).order_by(Mietvertrag.id).limit(1))


def _eigentuemer(db: Session, e: Einheit, tag: date) -> str:
    anteile = db.scalars(select(EigentumsAnteil).where(
        EigentumsAnteil.einheit_id == e.id, EigentumsAnteil.gueltig_ab <= tag,
        or_(EigentumsAnteil.gueltig_bis.is_(None), EigentumsAnteil.gueltig_bis >= tag),
    ).order_by(EigentumsAnteil.id)).all()
    return ", ".join(f"{a.eigentuemer.name} ({bruch_text(bruch(a))})" for a in anteile)


def _eigentuemer_je_einheit(db: Session, tag: date) -> dict[int, str]:
    """Namen der Eigentümer am Stichtag je Einheit, ohne Anteile (zum Gruppieren)."""
    namen: dict[int, list[str]] = {}
    for a in db.scalars(select(EigentumsAnteil).options(selectinload(EigentumsAnteil.eigentuemer)).where(
        EigentumsAnteil.gueltig_ab <= tag, or_(EigentumsAnteil.gueltig_bis.is_(None), EigentumsAnteil.gueltig_bis >= tag),
    )):
        namen.setdefault(a.einheit_id, []).append(a.eigentuemer.name)
    return {i: ", ".join(sorted(set(n), key=str.casefold)) for i, n in namen.items()}


def _zinssatz_am(d: Darlehen, tag: date, plan: darlehensplan.Plan) -> Decimal | None:
    """Zinssatz am Stichtag: Zinsperiode, sonst letzte Planzeile, sonst der Satz am Darlehen."""
    satz = next((z.zinssatz for z in d.zinsperioden if z.beginn <= tag <= z.ende), None)
    if satz is None:
        satz = next((z.zinssatz for z in reversed(plan.zeilen) if z.datum <= tag and z.zinssatz is not None), d.zinssatz)
    return Decimal(str(satz)) if satz is not None else None


def _darlehenswerte(db: Session, tag: date, heute: date) -> list[Darlehenswerte]:
    werte = []
    for d in db.scalars(select(Darlehen).options(selectinload(Darlehen.einheiten)).order_by(Darlehen.id)):
        beginn = darlehensplan.effektiver_beginn(d)
        if (beginn and tag < beginn) or (d.abgeloest_am is not None and tag >= d.abgeloest_am):
            continue
        plan = darlehensplan.berechnen(d, bis=tag)
        # Rate laut Plan zum Stichtag; in einer Aussetzung 0 bzw. nur der Zins
        rate = darlehensplan.rate_am(d, tag, plan) if plan.quelle == "plan" else (auf_cent(d.rate) if d.rate is not None else None)
        rest, hinweis = restschuld_zum(d, tag), None
        if plan.quelle == "keiner" and tag < heute and rest is not None:
            # Gepflegte Restschuld ohne Standdatum: für einen früheren Stichtag nicht belegt (Abnahmefall 3).
            rest = None
            hinweis = (f"{d.kreditgeber}: Die gepflegte Restschuld hat kein Standdatum und wird für den "
                       f"Stichtag {tag:%d.%m.%Y} nicht verwendet.")
        werte.append(Darlehenswerte(auf_cent(Decimal(str(d.ursprungsbetrag or 0))), rest, rate, darlehen_einheiten(db, d),
                                    d.kreditgeber, d.end_zinsbindung, _zinssatz_am(d, tag, plan), d, hinweis))
    return werte


def erwerb_namen(erwerbe: list[Erwerb]) -> dict[int, str]:
    """Eindeutige Anzeigenamen: Bezeichnung, sonst „Erwerb MM/JJJJ“; bei Gleichheit mit Datum bzw. Nummer."""
    roh = {e.id: (e.bezeichnung or "").strip() or f"Erwerb {e.datum:%m/%Y}" for e in erwerbe}
    zaehler: dict[str, int] = {}
    for name in roh.values():
        zaehler[name.casefold()] = zaehler.get(name.casefold(), 0) + 1
    namen = {}
    for e in erwerbe:
        name = roh[e.id]
        if zaehler[name.casefold()] > 1:
            name = f"{name} ({e.datum:%d.%m.%Y})"
        namen[e.id] = name
    if len({n.casefold() for n in namen.values()}) < len(namen):
        namen = {i: f"{n} #{i}" for i, n in namen.items()}
    return namen


def _nach_erwerb(einzeln: list[Position], namen: dict[int, str]) -> list[Position]:
    """Tabelle 1 je Erwerb: Einheiten eines Erwerbs bilden eine Position, Einheiten ohne Erwerb bleiben bei ihrer Position."""
    gruppen: dict[object, Position] = {}
    reihenfolge: list[Position] = []
    for p in einzeln:
        for e in p.einheiten:
            schluessel = ("erwerb", e.erwerb_id) if e.erwerb_id is not None else ("position", id(p))
            if schluessel not in gruppen:
                gruppen[schluessel] = (Position(namen[e.erwerb_id], [], erwerb=e.erwerb) if e.erwerb_id is not None
                                       else Position(p.kuerzel, []))
                reihenfolge.append(gruppen[schluessel])
            gruppen[schluessel].einheiten.append(e)
    return reihenfolge


def positionen(db: Session, tag: date, auswahl: list[int] | None, haeuser: list[int],
               je_erwerb: bool = False) -> tuple[list[Position], list[Position], list[dict]]:
    """Positionen für Tabelle 1 und je Einheit (Tabellen 2 und 3) sowie die Auswahlliste für die Oberfläche."""
    alle = db.scalars(select(Einheit).options(selectinload(Einheit.immobilie), selectinload(Einheit.bankangaben))
                      .order_by(Einheit.immobilie_id, Einheit.id)).all()
    auswahl_ids = None if auswahl is None else set(auswahl)
    gewaehlt = [e for e in alle if auswahl_ids is None or e.id in auswahl_ids]
    ids = {e.id for e in gewaehlt}
    # Haupteinheit des laufenden Vertrags je mitvermieteter Einheit, unabhängig von der Auswahl
    gemeinsam = {e: h for e, h in db.execute(
        select(mietvertrag_einheiten.c.einheit_id, Mietvertrag.einheit_id)
        .join(Mietvertrag, mietvertrag_einheiten.c.mietvertrag_id == Mietvertrag.id)
        .where(*_laufend(tag)).order_by(Mietvertrag.id.desc())).all() if e != h}
    haupt = {e: h for e, h in gemeinsam.items() if e in ids and h in ids}
    je_einheit: dict[int, Position] = {}
    for e in gewaehlt:
        if e.id not in haupt:
            je_einheit[e.id] = Position(e.bezeichnung, [e])
    for e in gewaehlt:
        if e.id in haupt:
            je_einheit[haupt[e.id]].einheiten.append(e)
    einzeln = list(je_einheit.values())
    alle_namen = erwerb_namen(list({e.erwerb.id: e.erwerb for e in alle if e.erwerb is not None}.values()))
    personen = _eigentuemer_je_einheit(db, tag)
    liste = [dict(id=e.id, kuerzel=e.bezeichnung, typ=e.typ, objekt_id=e.immobilie_id, objekt=e.immobilie.name,
                  erwerb_id=e.erwerb_id, erwerb=alle_namen.get(e.erwerb_id) if e.erwerb_id is not None else None,
                  eigentuemer=personen.get(e.id), gemeinsam_vermietet_mit=gemeinsam.get(e.id),
                  mitvermietet_bei=haupt.get(e.id), ausgewaehlt=e.id in ids) for e in alle]
    if je_erwerb:
        namen = erwerb_namen(list({e.erwerb.id: e.erwerb for e in gewaehlt if e.erwerb is not None}.values()))
        einzeln.sort(key=lambda p: (p.einheiten[0].erwerb is None, p.einheiten[0].erwerb.datum if p.einheiten[0].erwerb else date.min,
                                    p.einheiten[0].erwerb_id or 0))
        return _nach_erwerb(einzeln, namen), einzeln, liste
    gruppen: dict[int, Position] = {}
    tabelle1: list[Position] = []
    for p in einzeln:
        objekt = p.einheiten[0].immobilie
        if objekt.id in haeuser:
            if objekt.id not in gruppen:
                gruppen[objekt.id] = Position(objekt.name, [], haus=objekt)
                tabelle1.append(gruppen[objekt.id])
            gruppen[objekt.id].einheiten.extend(p.einheiten)
        else:
            tabelle1.append(p)
    return tabelle1, einzeln, liste


def _kuerzel_pruefen(positionen_: list[Position], tabelle: str) -> list[str]:
    fehler, gesehen = [], {}
    for p in positionen_:
        if not (p.kuerzel or "").strip():
            fehler.append(f"{tabelle}: {_name(p.einheiten[0])} in {p.einheiten[0].immobilie.name} hat keine Bezeichnung (Kürzel).")
            continue
        schluessel = " ".join(p.kuerzel.casefold().split())
        if schluessel in gesehen:
            fehler.append(f"{tabelle}: Das Kürzel „{p.kuerzel.strip()}“ kommt mehrfach vor. Bitte die Bezeichnungen eindeutig machen.")
        gesehen[schluessel] = True
    return list(dict.fromkeys(fehler))


def _faktor_text(faktor: Decimal) -> str:
    return f"Faktor {faktor.normalize():f}".replace(".", ",")


def berechnen(db: Session, tag: date, auswahl: list[int] | None = None, haeuser: list[int] | None = None,
              iban_voll: bool = False, *, heute: date | None = None, je_erwerb: bool = False) -> Ergebnis:
    haeuser = list(haeuser or [])
    t1, einzeln, liste = positionen(db, tag, auswahl, haeuser, je_erwerb)
    ergebnis = Ergebnis(stichtag=tag, einheiten=liste, je_erwerb=je_erwerb)
    erwerbsnamen = erwerb_namen(list({e.erwerb.id: e.erwerb for p in einzeln for e in p.einheiten if e.erwerb is not None}.values()))
    ergebnis.fehler = list(dict.fromkeys(_kuerzel_pruefen(t1, "Tabelle 1") + _kuerzel_pruefen(einzeln, "Tabellen 2 und 3")))
    darlehen = _darlehenswerte(db, tag, heute or zeitbasis.heute())
    faktoren: set[Decimal] = set()

    for p in t1:
        ids = {e.id for e in p.einheiten}
        hinweise, auto = [], []
        # offen: Jahresmiete unbekannt; wert_offen: Marktwert unbekannt (auch bei bekannter Miete ohne Ansatz)
        jahresmiete, marktwert, offen, wert_offen, geschaetzt = NULL, NULL, False, False, False
        p_faktoren: set[Decimal] = set()
        for e in p.einheiten:
            m = jahresmiete_einheit(db, e, tag)
            if m.mitvermietet:
                continue
            hinweise.extend(m.hinweise)
            if m.betrag is None:
                offen = True
                continue
            jahresmiete += m.betrag
            geschaetzt = geschaetzt or m.geschaetzt
            if m.betrag > 0:
                wert, faktor, _ = _bewerten(m.betrag, ansatz_einheit(db, e))
                if wert is None:
                    wert_offen = True
                    hinweise.append(f"{_name(e)}: {OHNE_ANSATZ}")
                else:
                    marktwert += wert
                    p_faktoren.add(faktor.quantize(Decimal("0.01")))
        if geschaetzt:
            auto.append("Miete teils geschätzt (Leerstand)")
        ursprung, rest, rate, vollstaendig, rate_bekannt, anteilig = NULL, NULL, NULL, True, True, False
        bindungen: list[str] = []
        einzelne: list[dict] = []
        for d in darlehen:
            gruppe_ids = {e.id for e in d.gruppe}
            teil = [e for e in d.gruppe if e.id in ids]
            if not teil:
                continue
            g = sum((gewicht(e, d.gruppe)[0] for e in teil), Decimal(0))
            if gruppe_ids - ids:
                anteilig = True
            ursprung += auf_cent(d.ursprung * g)
            if d.rest is None:
                vollstaendig = False
                if d.hinweis:
                    hinweise.append(d.hinweis)
            else:
                rest += auf_cent(d.rest * g)
            if d.rate is None:
                rate_bekannt = False
            else:
                rate += auf_cent(d.rate * g)
            einzelne.append(dict(
                darlehen_id=d.darlehen.id, kreditgeber=d.kreditgeber, anteil=g if gruppe_ids - ids else Decimal(1), gesamt=d.ursprung,
                ursprung=auf_cent(d.ursprung * g), restschuld=None if d.rest is None else auf_cent(d.rest * g),
                rate=None if d.rate is None else auf_cent(d.rate * g), zinssatz=d.zinssatz, zinsbindung=d.zinsbindung,
                grundschuld=None if d.darlehen.grundschuld is None else auf_cent(d.darlehen.grundschuld * g)))
            if d.zinsbindung:
                bindungen.append(f"{d.zinsbindung:%d.%m.%Y} ({d.kreditgeber})")
        if anteilig:
            auto.append("Darlehen anteilig nach Aufteilungsvorschlag")
        if len(p_faktoren) == 1:
            faktoren |= p_faktoren
        elif len(p_faktoren) > 1:
            auto.append("unterschiedliche Faktoren: " + ", ".join(_faktor_text(f) for f in sorted(p_faktoren)))
            faktoren |= p_faktoren
        wert = None if offen or wert_offen else marktwert
        restschuld = rest if vollstaendig else None
        # LTV nach der eingestellten Wertbasis; Haus-Positionen objektweise,
        # sonst Summe ueber die Einheiten der Position (z. B. mitvermieteter Stellplatz).
        # Fehlen in einer Haus-Position Einheiten des Objekts, gilt wie bei der Restschuld
        # nur der Wert der gewählten Einheiten, sonst stünde der Teilschuld der Wert des
        # ganzen Hauses gegenüber (Quote zu niedrig).
        objektweise = p.haus is not None and set(db.scalars(
            select(Einheit.id).where(Einheit.immobilie_id == p.haus.id))) <= ids
        if p.haus is not None and not objektweise:
            auto.append("Teilposition: nicht alle Einheiten des Objekts gewählt, LTV aus den gewählten Einheiten")
        if objektweise:
            lw = ltv_wert(db, tag, immobilie_id=p.haus.id)
            ltv_basis = lw.betrag
        else:
            werte = [ltv_wert(db, tag, einheit=e) for e in p.einheiten]
            lw = werte[0]
            ltv_basis = sum((w.betrag for w in werte if w.betrag is not None), NULL) or None
            if ltv_basis is None and p.erwerb is not None and p.erwerb.kaufpreis and {e.id for e in p.erwerb.einheiten} <= ids:
                # Ganzer Erwerb ohne Bewertung und ohne Kaufpreisanteile: Der Kaufpreis des Erwerbs ist trotzdem bekannt.
                werte = [lw := kaufpreis_ltv(p.erwerb.kaufpreis, p.erwerb.datum, tag)]
                ltv_basis = lw.betrag
        details = lw.details if objektweise else {"art": lw.quelle, "betrag": float(ltv_basis) if ltv_basis else None,
                                                  "einheiten": [w.details for w in werte], **lw.details}
        if not objektweise:
            details["betrag"] = float(ltv_basis) if ltv_basis else None
            if len(werte) > 1:  # Grundlage jeder Einheit nennen, nicht nur die der ersten
                details["text"] = "; ".join(f"{_name(e)}: {w.details['text']}" for e, w in zip(p.einheiten, werte) if w.details.get("text"))
        ltv = (restschuld / ltv_basis) if restschuld is not None and ltv_basis else None
        besonderheiten = [e.besonderheit for e in p.einheiten if e.besonderheit]
        if p.erwerb is not None:
            besonderheiten.insert(0, "Einheiten: " + ", ".join(_name(e) for e in p.einheiten))
            # Mitvermietet mit einer Einheit eines anderen Erwerbs: Miete steht dort (Review)
            haupt = {e["id"]: e["mitvermietet_bei"] for e in ergebnis.einheiten if e["mitvermietet_bei"]}
            namen_alle = {e["id"]: e["kuerzel"] for e in ergebnis.einheiten}
            ausserhalb = [(e, haupt[e.id]) for e in p.einheiten if e.id in haupt and haupt[e.id] not in ids]
            besonderheiten += [f"{_name(e)} mitvermietet mit {namen_alle.get(h) or h}; Miete dort enthalten" for e, h in ausserhalb]
        ergebnis.finanzierung.append(dict(
            kuerzel=(p.kuerzel or "").strip() or None,
            erwerb_id=p.erwerb.id if p.erwerb is not None else None,
            erwerb=erwerbsnamen.get(p.erwerb.id) if p.erwerb is not None else None,
            einheit_ids=sorted(ids),
            marktwert=wert if wert else None,
            faktor=next(iter(p_faktoren)) if len(p_faktoren) == 1 else None,
            wohnflaeche=_flaeche(p.einheiten),
            darlehen_gesamt=ursprung,
            restschuld=restschuld,
            ltv=ltv,
            ltv_quelle=lw.quelle if objektweise else (lw.quelle if all(w.quelle == lw.quelle for w in werte) else None),
            ltv_details=details,
            zinsbindung=sorted(set(bindungen)),
            monatsrate=rate if rate_bekannt else None,
            jahresnettokaltmiete=None if offen else jahresmiete,
            miete_geschaetzt=geschaetzt,
            darlehen_anteilig=anteilig,
            darlehen=einzelne,
            besonderheit="; ".join(besonderheiten + auto) or None,
        ))
        ergebnis.hinweise.extend(hinweise)
        if not vollstaendig:
            ergebnis.hinweise.append(f"{(p.kuerzel or _name(p.einheiten[0])).strip()}: Mindestens eine Restschuld zum Stichtag ist unbekannt.")
        if not rate_bekannt:
            ergebnis.hinweise.append(f"{(p.kuerzel or _name(p.einheiten[0])).strip()}: Mindestens eine Monatsrate ist unbekannt.")

    for p in einzeln:
        e = p.einheiten[0]
        vertrag = _hauptvertrag(db, e, tag)
        kalt = warm = stellplatz = None
        iban = None
        mieter = None
        status = []
        if vertrag is None:
            status.append("Leerstand" if _wohnen(e) else "ohne Vertrag")
        else:
            mieter = vertragsparteien.namen_vertrag(vertrag, tag) or None  # alle Parteien am Stichtag
            konto = db.scalar(select(MietvertragEmpfangskonto).where(
                MietvertragEmpfangskonto.mietvertrag_id == vertrag.id, MietvertragEmpfangskonto.gueltig_ab <= tag,
                or_(MietvertragEmpfangskonto.gueltig_bis.is_(None), MietvertragEmpfangskonto.gueltig_bis >= tag)))
            iban = iban_anzeige(konto.bankkonto.iban, iban_voll) if konto is not None else None
            k = kondition_am(db, vertrag, tag)
            if k is not None:
                if vertrag.nebenkosten_art == "inklusiv":
                    warm = auf_cent(k.kaltmiete) if k.kaltmiete is not None else None
                    status.append("Inklusivmiete")
                else:
                    kalt = auf_cent(k.kaltmiete) if k.kaltmiete is not None else None
                    stellplatz = auf_cent(k.stellplatzmiete) if k.stellplatzmiete is not None else None
                    warm = auf_cent((k.kaltmiete or NULL) + (k.stellplatzmiete or NULL) + (k.nk_vorauszahlung or NULL))
            else:
                status.append("Kondition fehlt")
        besonderheiten = [x.besonderheit for x in p.einheiten if x.besonderheit] + status
        mit = [_name(x) for x in p.einheiten[1:]]
        if mit:
            besonderheiten.append("mitvermietet: " + ", ".join(mit))
        kuerzel = (p.kuerzel or "").strip() or None
        erwerb = erwerbsnamen.get(e.erwerb_id) if e.erwerb_id is not None else None
        ergebnis.eigentum.append(dict(
            kuerzel=kuerzel, einheit_id=e.id, erwerb=erwerb, eigentuemer=_eigentuemer(db, e, tag) or None,
            wohnflaeche=_flaeche(p.einheiten), iban=iban, kaltmiete=kalt, warmmiete=warm, stellplatz=stellplatz,
            besonderheit="; ".join(besonderheiten) or None,
        ))
        ergebnis.adressen.append(dict(kuerzel=kuerzel, einheit_id=e.id, erwerb=erwerb, adresse=e.anschrift, mieter=mieter))

    if len(faktoren) == 1:
        ergebnis.faktor_einheitlich = next(iter(faktoren))
    ergebnis.hinweise = list(dict.fromkeys(ergebnis.hinweise))
    from app.services.finanzierung import ltv_fussnote
    ergebnis.ltv_fussnote = ltv_fussnote(db)
    return ergebnis


def _flaeche(einheiten: list[Einheit]) -> Decimal | None:
    werte = [Decimal(str(e.flaeche)) for e in einheiten if _wohnen(e) and e.flaeche]
    return sum(werte, Decimal(0)) if werte else None

