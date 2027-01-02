"""Immobilienaufstellung für die Selbstauskunft: eine Zeile je Position mit Summe, dazu die Darlehen einzeln.

Umfasst den ganzen eigenen Bestand; mit einer Auswahl ist sie ein Auszug und als solcher bezeichnet.
Wert, Miete und Darlehen kommen aus Banktabelle 1. Nicht enthalten sind Einheiten, die nur angemietet sind
oder am Stichtag niemandem aus dem erfassten Eigentum gehören. Eine Summe bleibt leer, solange eine Angabe fehlt.
"""
from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.geld import auf_cent
from app.models import Einheit, Erwerb, Immobilie
from app.models_extensions import EigentumsAnteil
from app.services import anmietung, bankauswahl, kennzahlen
from app.services.bankauswahl import KeineEinheit
from app.services.banktabellen import _wohnen
from app.services.einheitsnamen import adressen, intern
from app.services.finanzierung import NULL, ltv_legende
from app.services.finanzierung_auswahl import bestand_der_objekte

SUMMEN = ("wohnflaeche", "verkehrswert", "kaltmiete", "kosten", "restschuld", "rate", "grundschuld")
MEHRZAHL = {"Wohnung": "Wohnungen", "Stellplatz": "Stellplätze", "Garage": "Garagen", "Gewerbe": "Gewerbeeinheiten"}


@dataclass
class Aufstellung:
    stichtag: date
    auszug: bool
    einheiten: int
    einheiten_gesamt: int
    kosten_jahr: int | None  # nur mit der Spalte „Nicht umlegbare Kosten“
    zeilen: list[dict] = field(default_factory=list)
    summe: dict = field(default_factory=dict)
    offen: list[dict] = field(default_factory=list)  # fehlende Angaben mit Ziel zum Nachtragen
    hinweise: list[str] = field(default_factory=list)  # nur für die Oberfläche
    fussnoten: list[str] = field(default_factory=list)  # auch in PDF und Excel


def _gleicher_wert[T](werte: list[T]) -> T | None:
    """Der gemeinsame Wert aller Erwerbe; ohne Angabe oder bei Widerspruch None."""
    vorhanden = {w for w in werte if w}
    return vorhanden.pop() if len(vorhanden) == 1 else None


def objektangaben(objekt: Immobilie, erwerbe: list[Erwerb]) -> tuple[int | None, Decimal | None]:
    """Baujahr und Grundstücksfläche des Hauses; fehlen sie dort, gelten die Angaben am Erwerb (AfA)."""
    baujahr = objekt.baujahr or _gleicher_wert([k.baujahr for k in erwerbe])
    flaeche = objekt.grundstuecksflaeche or _gleicher_wert(
        [json.loads(k.arbeitshilfe).get("grundstuecksflaeche") for k in erwerbe if k.arbeitshilfe])
    return baujahr, Decimal(str(flaeche)) if flaeche is not None else None


def objektart(einheiten: list[Einheit], bestand: dict[int, list[Einheit]]) -> str:
    """Art der Position: ganzes Haus, Eigentumswohnung oder die Einheiten nach Typ."""
    ids = {e.id for e in einheiten}
    typen = Counter(e.typ for e in einheiten)
    wohnungen = typen.pop("Wohnung", 0)
    weg = any(e.mea_zaehler is not None for e in einheiten if e.typ == "Wohnung")
    objekte = {e.immobilie_id for e in einheiten if e.typ == "Wohnung"}
    ganzes_haus = len(objekte) == 1 and all(e.id in ids for e in bestand[next(iter(objekte))])
    teile = []
    if wohnungen and weg:
        teile.append("Eigentumswohnung" if wohnungen == 1 else f"{wohnungen} Eigentumswohnungen")
    elif wohnungen > 1 and ganzes_haus:
        if typen.pop("Gewerbe", 0):
            teile.append("Wohn- und Geschäftshaus")
        else:
            teile.append("Zweifamilienhaus" if wohnungen == 2 else f"Mehrfamilienhaus ({wohnungen} Wohnungen)")
    elif wohnungen:
        teile.append("Wohnung" if wohnungen == 1 else f"{wohnungen} Wohnungen")
    teile += [typ if n == 1 else f"{n} {MEHRZAHL.get(typ, typ)}" for typ, n in sorted(typen.items())]
    return ", ".join(teile)


def eigene_einheiten(db: Session, tag: date) -> tuple[list[int], list[str]]:
    """Einheiten im Eigentum am Stichtag und die Gründe, warum andere fehlen. Ohne erfasstes Eigentum zählt die Einheit mit."""
    alle = db.scalars(select(Einheit).options(selectinload(Einheit.erwerb)).order_by(Einheit.immobilie_id, Einheit.id)).all()
    angemietet = anmietung.Phasen(db, [e.id for e in alle])
    eigentum: dict[int, bool] = {}
    for a in db.scalars(select(EigentumsAnteil)):
        gilt = a.gueltig_ab <= tag and (a.gueltig_bis is None or a.gueltig_bis >= tag)
        eigentum[a.einheit_id] = eigentum.get(a.einheit_id, False) or gilt
    ids: list[int] = []
    gruende: dict[str, list[str]] = {}
    for e in alle:
        if angemietet.zeitraum_am(e.id, tag) is not None:
            gruende.setdefault("angemietet zur Untervermietung", []).append(intern(e))
        elif not eigentum.get(e.id, True):
            gruende.setdefault("am Stichtag kein Eigentum erfasst", []).append(intern(e))
        elif e.erwerb is not None and e.erwerb.datum > tag:
            gruende.setdefault("erst nach dem Stichtag erworben", []).append(intern(e))
        else:
            ids.append(e.id)
    return ids, [f"Nicht enthalten, weil {grund}: {', '.join(namen)}." for grund, namen in gruende.items()]


def _summe(werte: list[Decimal | None]) -> Decimal | None:
    return None if any(w is None for w in werte) else sum((w for w in werte if w is not None), NULL)


def _objekte_der_position(einheiten: list[Einheit]) -> list[Immobilie]:
    """Häuser, deren Baujahr und Grundstück zählen; ein Stellplatz auf eigenem Grundstück nur, wenn er allein steht."""
    wohnen = [e.immobilie for e in einheiten if _wohnen(e)]
    return list(dict.fromkeys(wohnen or [e.immobilie for e in einheiten]))


def berechnen(db: Session, stichtag: date, einheit_ids: list[int] | None = None, haeuser: list[int] | None = None,
              je_erwerb: bool = True, mit_kosten: bool = False) -> Aufstellung:
    from app.reports.report_bankauswahl import anteil_fussnoten

    eigene, hinweise = eigene_einheiten(db, stichtag)
    ids = eigene if einheit_ids is None else [i for i in eigene if i in set(einheit_ids)]
    if not ids:
        raise KeineEinheit("Es ist keine eigene Einheit ausgewählt.")
    a = bankauswahl.laden(db, stichtag, ids, haeuser, je_erwerb)
    bestand = bestand_der_objekte(db, [o.id for o in a.objekte])
    e = Aufstellung(stichtag, auszug=len(ids) < len(eigene), einheiten=len(ids), einheiten_gesamt=len(eigene),
                    kosten_jahr=stichtag.year - 1 if mit_kosten else None, hinweise=hinweise)
    angaben = {o.id: objektangaben(o, list({x.erwerb.id: x.erwerb for x in bestand[o.id] if x.erwerb is not None}.values()))
               for o in a.objekte}
    kosten = (kennzahlen.gruppen_im_jahr(db, [p.einheiten for p in a.positionen], stichtag.year - 1, stichtag)
              if mit_kosten else [{}] * len(a.positionen))

    def fehlt(feld: str, name: str, art: str, ziel_id: int) -> None:
        eintrag = dict(feld=feld, name=name, ziel=art, ziel_id=ziel_id)
        if eintrag not in e.offen:
            e.offen.append(eintrag)

    for p, k in zip(a.positionen, kosten):
        t = p.tabelle
        objekte = _objekte_der_position(p.einheiten)
        for o in objekte:
            if angaben[o.id][0] is None and any(_wohnen(x) for x in p.einheiten):
                fehlt("Baujahr", o.name, "objekt", o.id)
            if angaben[o.id][1] is None:
                fehlt("Grundstücksfläche", o.name, "objekt", o.id)
        if p.wert is None:
            fehlt("Verkehrswert", p.name, "einheit", p.einheiten[0].id)
        darlehen = [{**d, "auch_andere": a.anteile.get(d["darlehen_id"], Decimal(1)) != 1} for d in t["darlehen"] if d["restschuld"] != 0]  # getilgt: für die Bank erledigt
        for d in darlehen:
            for feld, name in (("restschuld", "Restschuld"), ("rate", "Rate"), ("zinssatz", "Zinssatz"), ("grundschuld", "Grundschuld")):
                if d[feld] is None:
                    fehlt(name, f"Darlehen {d['kreditgeber']}", "darlehen", d["darlehen_id"])
        bemerkung = []
        if t["miete_geschaetzt"]:
            bemerkung.append("Miete teils geschätzt (Leerstand)")
        if any(d["anteil"] != 1 for d in darlehen):
            bemerkung.append("Darlehen anteilig")
        miete = t["jahresnettokaltmiete"]
        nicht_umlegbar = k.get("bewirtschaftungskosten")
        if mit_kosten and all(x.erwerb is not None and x.erwerb.datum.year >= stichtag.year for x in p.einheiten):
            nicht_umlegbar = None
            bemerkung.append(f"Kosten {stichtag.year - 1}: erst {stichtag.year} erworben")
        e.zeilen.append(dict(
            name=p.name, einheit_ids=[x.id for x in p.einheiten], anschrift=adressen(p.einheiten),
            eigentuemer="; ".join(text if einheit is None else f"{einheit}: {text}" for einheit, text in p.eigentuemer),
            objektart=objektart(p.einheiten, bestand),
            baujahr=" / ".join(dict.fromkeys(str(angaben[o.id][0]) for o in objekte if angaben[o.id][0])) or None,
            wohnflaeche=None if t["wohnflaeche"] is None else auf_cent(t["wohnflaeche"]), grundstueck=_summe([angaben[o.id][1] for o in objekte]),
            verkehrswert=p.wert, wert_quelle=t["ltv_quelle"],
            kaltmiete=None if miete is None else auf_cent(miete / 12), miete_geschaetzt=t["miete_geschaetzt"],
            kosten=None if nicht_umlegbar is None else auf_cent(Decimal(str(nicht_umlegbar))),
            darlehen=darlehen,
            restschuld=_summe([d["restschuld"] for d in darlehen]), rate=_summe([d["rate"] for d in darlehen]),
            grundschuld=_summe([d["grundschuld"] for d in darlehen]),
            bemerkung="; ".join(bemerkung) or None,
        ))
    e.summe = {s: _summe([z[s] for z in e.zeilen]) for s in SUMMEN}
    # Stellplätze haben keine Wohnfläche; sie machen die Summe nicht unvollständig.
    e.summe["wohnflaeche"] = _summe([z["wohnflaeche"] for z in e.zeilen if any(_wohnen(x) for x in a.einheiten if x.id in z["einheit_ids"])])
    e.summe["jahresnettokaltmiete"] = a.jahresmiete
    fehlend = [name for s, name in (("verkehrswert", "Verkehrswert"), ("kaltmiete", "Nettokaltmiete"), ("restschuld", "Restschuld"),
                                    ("rate", "Rate"), ("grundschuld", "Grundschuld")) if e.summe[s] is None]
    if fehlend:
        e.hinweise.append(f"Ohne Summe, weil Angaben fehlen: {', '.join(fehlend)}.")
    e.hinweise += a.bank.hinweise
    e.fussnoten = [
        "Beträge gelten für die ganze Position, unabhängig vom Eigentumsanteil. Grundstück: ganzes Grundstück; zu einer Eigentumswohnung "
        "gehört davon nur der Miteigentumsanteil.",
        f"Grundlage des Verkehrswerts in Klammern: {ltv_legende().split(": ", 1)[1]}.",
        *(["Nicht umlegbare Kosten: im Jahr bezahlte Bewirtschaftungskosten ohne Finanzierung, bei Eigentumswohnungen einschließlich der Zuführung zur Erhaltungsrücklage."] if mit_kosten else []),
        *anteil_fussnoten(db, a),
    ]
    return e
