"""Orientierende Bewertung aus der vertraglichen Monatsmiete am Bewertungsdatum.

Je Einheit: Bewertungsansatz und geschätzte Marktmiete (EUR je m² und Monat)
werden von der Einheit über das Objekt bis zum Bewertungsort vererbt. Bei Leerstand fließt die
geschätzte Marktmiete × Wohnfläche ein und ist als geschätzt gekennzeichnet. Ein mitvermieteter
Stellplatz zählt nur beim Vertrag seiner Haupteinheit.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import zeitbasis
from app.geld import auf_cent
from app.models import Darlehen, Einheit, Mietvertrag, mietvertrag_einheiten
from app.models_extensions import EinheitBankangaben, MietwertObjekt, MietwertOrt
from app.services import darlehensplan
from app.services.finanzierung import NULL, am_objekt, beleihung, beleihung_je_einheit, objekt_betrag
from app.services.indexmiete import kondition_am


@dataclass
class Ansatz:
    art: str | None = None
    wert: Decimal | None = None
    quelle: str | None = None  # einheit | objekt | ort


@dataclass
class Marktmiete:
    qm: Decimal | None = None
    quelle: str | None = None  # einheit | objekt | ort


@dataclass
class Jahresmiete:
    """betrag None: nicht bestimmbar. hinweise erklären fehlende oder geschätzte Werte."""
    betrag: Decimal | None
    geschaetzt: bool = False
    leerstand: bool = False
    mitvermietet: bool = False
    hinweise: list[str] = field(default_factory=list)


def _objekt_und_ort(db: Session, immobilie_id: int) -> tuple[MietwertObjekt | None, MietwertOrt | None]:
    objekt = db.get(MietwertObjekt, immobilie_id)
    ort = db.get(MietwertOrt, objekt.ort_id) if objekt is not None and objekt.ort_id is not None else None
    return objekt, ort


def ansatz_objekt(db: Session, immobilie_id: int) -> Ansatz:
    objekt, ort = _objekt_und_ort(db, immobilie_id)
    if objekt is not None and objekt.art is not None:
        return Ansatz(objekt.art, objekt.wert, "objekt")
    if ort is not None:
        return Ansatz(ort.art, ort.wert, "ort")
    return Ansatz()


def ansatz_einheit(db: Session, einheit: Einheit) -> Ansatz:
    eigene = db.get(EinheitBankangaben, einheit.id)
    if eigene is not None and eigene.art is not None:
        return Ansatz(eigene.art, eigene.wert, "einheit")
    return ansatz_objekt(db, einheit.immobilie_id)


def marktmiete_einheit(db: Session, einheit: Einheit) -> Marktmiete:
    eigene = db.get(EinheitBankangaben, einheit.id)
    if eigene is not None and eigene.marktmiete_qm is not None:
        return Marktmiete(eigene.marktmiete_qm, "einheit")
    objekt, ort = _objekt_und_ort(db, einheit.immobilie_id)
    if objekt is not None and objekt.marktmiete_qm is not None:
        return Marktmiete(objekt.marktmiete_qm, "objekt")
    if ort is not None and ort.marktmiete_qm is not None:
        return Marktmiete(ort.marktmiete_qm, "ort")
    return Marktmiete()


def _laufend(tag: date):
    return (Mietvertrag.startdatum <= tag, or_(Mietvertrag.enddatum.is_(None), Mietvertrag.enddatum >= tag))


def _name(e: Einheit) -> str:
    return e.bezeichnung or f"{e.typ} #{e.id}"


def jahresmiete_einheit(db: Session, einheit: Einheit, tag: date) -> Jahresmiete:
    """Zwölf Monatsnettokaltmieten am Stichtag, einschließlich separat erfasster Stellplatzmiete."""
    haupt = db.scalars(select(Mietvertrag).where(Mietvertrag.einheit_id == einheit.id, *_laufend(tag))
                       .order_by(Mietvertrag.id)).all()
    mit = db.scalars(select(Mietvertrag).join(mietvertrag_einheiten, mietvertrag_einheiten.c.mietvertrag_id == Mietvertrag.id)
                     .where(mietvertrag_einheiten.c.einheit_id == einheit.id, *_laufend(tag)).order_by(Mietvertrag.id)).all()
    if len(haupt) + len(mit) > 1:
        return Jahresmiete(None, hinweise=[f"{_name(einheit)}: Mehrere laufende Verträge betreffen diese Einheit."])
    if mit:
        hauptname = _name(mit[0].einheit) if mit[0].einheit is not None else "der Haupteinheit"
        return Jahresmiete(NULL, mitvermietet=True,
                           hinweise=[f"{_name(einheit)}: mitvermietet, Miete beim Vertrag von {hauptname} berücksichtigt."])
    if haupt:
        vertrag = haupt[0]
        if vertrag.nebenkosten_art == "inklusiv":
            return Jahresmiete(None, hinweise=[f"{_name(einheit)}: Bei Inklusivmiete ist die Nettokaltmiete nicht separat ausgewiesen."])
        k = kondition_am(db, vertrag, tag)
        stellplatz = (einheit.typ or "").casefold() in {"stellplatz", "garage"}
        if k is None or (k.kaltmiete is None and (not stellplatz or k.stellplatzmiete is None)):
            return Jahresmiete(None, hinweise=[f"{_name(einheit)}: Die Nettokaltmiete am Stichtag fehlt."])
        return Jahresmiete(auf_cent(((k.kaltmiete or NULL) + (k.stellplatzmiete or NULL)) * 12))
    if (einheit.typ or "").casefold() in {"stellplatz", "garage"}:
        return Jahresmiete(NULL, leerstand=True,
                           hinweise=[f"{_name(einheit)}: ohne Vertrag am Stichtag, nicht in der Jahresmiete enthalten."])
    markt = marktmiete_einheit(db, einheit)
    if markt.qm is None or not einheit.flaeche:
        fehlt = "keine geschätzte Marktmiete" if markt.qm is None else "keine Wohnfläche"
        return Jahresmiete(None, leerstand=True,
                           hinweise=[f"{_name(einheit)}: Am Stichtag kein laufender Mietvertrag und {fehlt} hinterlegt."])
    betrag = auf_cent(markt.qm * Decimal(str(einheit.flaeche)) * 12)
    qm_text = f"{markt.qm:.2f}".replace(".", ",")
    flaeche_text = f"{einheit.flaeche:g}".replace(".", ",")
    return Jahresmiete(betrag, geschaetzt=True, leerstand=True, hinweise=[
        f"{_name(einheit)}: Leerstand am Stichtag, geschätzte Marktmiete {qm_text} €/m² × {flaeche_text} m².",
    ])


def jahresnettokaltmiete(db: Session, immobilie_id: int, tag: date) -> tuple[Decimal | None, list[str], bool]:
    """Summe der Einheiten eines Objekts. Liefert Betrag, Hinweise und ob geschätzte Anteile enthalten sind."""
    einheiten = db.scalars(select(Einheit).where(Einheit.immobilie_id == immobilie_id).order_by(Einheit.id)).all()
    if not einheiten:
        return None, ["Für das Objekt sind keine Einheiten erfasst."], False
    summe, hinweise, geschaetzt, offen = NULL, [], False, False
    for e in einheiten:
        m = jahresmiete_einheit(db, e, tag)
        if not m.mitvermietet:
            hinweise.extend(m.hinweise)
        if m.betrag is None:
            offen = True
            continue
        summe += m.betrag
        geschaetzt = geschaetzt or m.geschaetzt
    return (None if offen else summe), list(dict.fromkeys(hinweise)), geschaetzt


def _bewerten(jahresmiete: Decimal | None, ansatz: Ansatz) -> tuple[Decimal | None, Decimal | None, Decimal | None]:
    marktwert = faktor = rendite = None
    if ansatz.wert is not None:
        wert = Decimal(ansatz.wert)
        faktor, rendite = (wert, 100 / wert) if ansatz.art == "faktor" else (100 / wert, wert)
        if jahresmiete is not None and jahresmiete > 0:
            # Bei Rendite-Eingabe direkt dividieren und erst den Geldbetrag auf Cent runden.
            marktwert = auf_cent(jahresmiete * wert if ansatz.art == "faktor" else jahresmiete * 100 / wert)
    return marktwert, faktor, rendite


def schaetzung(db: Session, immobilie_id: int, tag: date, art: str | None, wert: Decimal | None) -> dict:
    jahresmiete, hinweise, geschaetzt = jahresnettokaltmiete(db, immobilie_id, tag)
    restschuld = restschuld_am(db, immobilie_id, tag)
    marktwert, faktor, rendite = _bewerten(jahresmiete, Ansatz(art, wert))
    if restschuld is None:
        hinweise.append("Mindestens eine Restschuld zum Bewertungsdatum ist unbekannt.")
    return dict(
        stichtag=tag,
        jahresnettokaltmiete=jahresmiete,
        miete_geschaetzt=geschaetzt,
        marktwert=marktwert,
        restschuld=restschuld,
        verschuldungsgrad=restschuld / marktwert if restschuld is not None and marktwert else None,
        faktor=faktor,
        rendite_prozent=rendite,
        hinweise=hinweise,
    )


def schaetzung_einheit(db: Session, einheit: Einheit, tag: date) -> dict:
    """Bewertung einer Einheit; Restschuld aus der Beleihung je Einheit (gemeinsame Darlehen ggf. als Vorschlag)."""
    ansatz = ansatz_einheit(db, einheit)
    markt = marktmiete_einheit(db, einheit)
    miete = jahresmiete_einheit(db, einheit, tag)
    marktwert, faktor, rendite = _bewerten(miete.betrag, ansatz)
    hinweise = list(miete.hinweise)
    beleihung_einheit = next((b for b in beleihung_je_einheit(db, tag) if b.einheit_id == einheit.id), None)
    restschuld = anteilig = None
    if beleihung_einheit is not None and beleihung_einheit.darlehen:
        anteilig = beleihung_einheit.anteilig
        restschuld = beleihung_einheit.restschuld if beleihung_einheit.restschuld_vollstaendig else None
        hinweise.extend(h for h in beleihung_einheit.hinweise if "Bewertung" not in h and "Wert anteilig" not in h)
    elif beleihung_einheit is not None:
        restschuld = NULL
    if restschuld is None:
        hinweise.append("Mindestens eine Restschuld zum Bewertungsdatum ist unbekannt.")
    if ansatz.wert is None:
        hinweise.append("Für diese Einheit, ihr Objekt und den Bewertungsort ist kein Bewertungsansatz hinterlegt.")
    return dict(
        stichtag=tag,
        quelle_ansatz=ansatz.quelle,
        marktmiete_qm=markt.qm,
        quelle_marktmiete=markt.quelle,
        jahresnettokaltmiete=miete.betrag,
        miete_geschaetzt=miete.geschaetzt,
        leerstand=miete.leerstand,
        marktwert=marktwert,
        restschuld=restschuld,
        restschuld_anteilig=bool(anteilig),
        verschuldungsgrad=restschuld / marktwert if restschuld is not None and marktwert else None,
        faktor=faktor,
        rendite_prozent=rendite,
        hinweise=list(dict.fromkeys(hinweise)),
    )


def restschuld_am(db: Session, immobilie_id: int, tag: date) -> Decimal | None:
    if tag == zeitbasis.heute():
        return beleihung(db, immobilie_id, tag).restschuld_anzeige

    summe = NULL
    for darlehen in db.scalars(select(Darlehen).where(am_objekt([immobilie_id]))):
        beginn = darlehensplan.effektiver_beginn(darlehen)
        if (beginn and tag < beginn) or (darlehen.abgeloest_am and tag >= darlehen.abgeloest_am):
            continue
        plan = darlehensplan.berechnen(darlehen, bis=tag)
        if plan.quelle == "plan":
            saldo = darlehensplan.stichtagssaldo(darlehen, tag, plan)
        else:
            # Ein gepflegter Saldo ohne Standdatum ist kein historischer Nachweis.
            saldo = darlehensplan.bankstand_am(darlehen, tag)
        if saldo is None:
            return None
        summe += objekt_betrag(darlehen, saldo, immobilie_id)
    return summe
