"""Bewirtschaftungsübersicht je Objekt, je Einheit und Portfolio.

Alles nach Zahlungsdatum im gewählten Jahr bis zum Stichtag (heute bzw.
Jahresende). Einnahmen kommen aus den Zuordnungen des Mietkontos; nicht
zugeordnete Mietzahlungen werden getrennt ausgewiesen und erscheinen einmal
beim Objekt (gemeinsam). Ausgaben und Maßnahmen folgen ihrer gespeicherten
Einheit, gemeinsame ohne Einheitsbezug erscheinen einmal beim Objekt. Der
Kapitaldienst kommt aus den Tilgungsplänen; bei eindeutiger Darlehenszuordnung
erscheint er bei der Einheit, sonst gemeinsam. Ausgaben zu einem Darlehen (etwa
übernommene Schuldzinsen) oder zu einem Erwerb folgen derselben Regel. Rücklagen
folgen ihrem Topf (Einheit oder objektweit). Frei verfügbar ist der Cashflow
abzüglich der geplanten Zuführungen und Einlagen zuzüglich der Entnahmen: Eine aus
der Rücklage bezahlte Rechnung steht schon bei den Ausgaben und darf das Ergebnis
nicht noch einmal mindern. Beiträge zum Tilgungsersatz eines Darlehens zählen mit den
tatsächlichen Zahlungen als Abfluss, seine Auszahlung als Zufluss; beide folgen dem Darlehen.

Dieselben Beträge stehen zusätzlich als „posten“ im Ergebnis, je mit den Einheiten,
die sie betreffen. Daraus rechnet kennzahlen.py die Werte je Einheit und je Erwerb.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session, selectinload

from app.geld import auf_cent
from app.models import (Ausgabe, Darlehen, Einheit, Forderung, Immobilie, Massnahme, Mietvertrag, Ruecklage,
                        Zahlung, ZahlungZuordnung)
from app.models_tilgungsersatz import Tilgungsersatz
from app.services import darlehensplan, tilgungsersatz
from app.services import kategorien as K
from app.services.finanzierung import am_objekt, darlehen_einheiten, objekt_anteile, objekt_betrag, objekt_kapitaldienst
from app.services.mietkonto import NULL, monatserster, naechster_monat, rest_vor_rueckzahlung, soll_berechnen, TITELFORDERUNGEN
from app.services.ruecklagen import bestand, bewegungen_im_zeitraum, flaeche_funktion, flaeche_hinweise, hinweise as ruecklage_hinweise, kaltmiete_funktion, satz_im_monat, zufuehrung_im_bestand

GRUPPEN = [K.GRUPPE_GRUNDSTEUER, K.GRUPPE_BETRIEB, K.GRUPPE_VERSICHERUNG, K.GRUPPE_ERHALTUNG, K.GRUPPE_VERWALTUNG,
           K.GRUPPE_FINANZIERUNG, K.GRUPPE_SONSTIGES, K.GRUPPE_UNTERVERMIETUNG, K.GRUPPE_NICHT]
DARLEHEN_LADEN = (selectinload(Darlehen.einheiten), selectinload(Darlehen.tilgungsersatz).selectinload(Tilgungsersatz.zahlungen))
OFFENE_STATUS = {"gemeldet", "beauftragt", "in_arbeit"}


@dataclass(frozen=True)
class Posten:
    """Betrag eines Objekts mit den Einheiten, die er betrifft; None = das ganze Haus."""
    einheiten: tuple[int, ...] | None
    einnahmen: Decimal = NULL
    ausgaben: Decimal = NULL
    bewirtschaftung: Decimal = NULL  # nicht umlagefähig, ohne Finanzierungskosten
    ursprung: Decimal = NULL  # Darlehensbetrag
    zinsen: Decimal = NULL  # alle Zinsen laut Plan
    zinsen_offen: Decimal = NULL  # davon noch nicht als Ausgabe übernommen
    tilgung: Decimal = NULL
    sondertilgung: Decimal = NULL
    ersatz_beitraege: Decimal = NULL  # Beiträge zum Tilgungsersatz, abzüglich Erstattungen
    ersatz_auszahlungen: Decimal = NULL


def _f(d: Decimal) -> float:
    return float(auf_cent(d))


def _leer() -> dict:
    return {
        "einnahmen": {"miete": NULL, "umlagen": NULL, "nicht_zugeordnet": NULL, "titel": NULL, "summe": NULL, "soll_miete": NULL, "soll_umlagen": NULL},
        "ausgaben": {"gruppen": defaultdict(lambda: NULL), "summe": NULL, "umlagefaehig": NULL, "offen": NULL, "offen_anzahl": 0},
        "kapitaldienst": {"zinsen": NULL, "tilgung": NULL, "summe": NULL},
        "tilgungsersatz": {"beitraege": NULL, "auszahlungen": NULL},
        "ruecklagen": {"toepfe": [], "zufuehrung": NULL, "entnahmen": NULL, "einlagen": NULL, "bestand": NULL},
        "massnahmen": {"offen": 0, "volumen": NULL},
        "cashflow": {"vor_kapitaldienst": NULL, "nach_kapitaldienst": NULL, "nach_ruecklagen": NULL},
    }


def _summieren(teile: list[dict]) -> dict:
    """Summiert die gleichen Posten aller Buckets (Einheiten + gemeinsam) zum Objekt."""
    gesamt = _leer()
    for t in teile:
        for bereich in ("einnahmen", "kapitaldienst", "tilgungsersatz", "ruecklagen", "cashflow"):
            for feld, wert in t[bereich].items():
                if isinstance(wert, list):
                    gesamt[bereich][feld].extend(wert)
                else:
                    gesamt[bereich][feld] += wert
        for g, betrag in t["ausgaben"]["gruppen"].items():
            gesamt["ausgaben"]["gruppen"][g] += betrag
        for feld in ("summe", "umlagefaehig", "offen", "offen_anzahl"):
            gesamt["ausgaben"][feld] += t["ausgaben"][feld]
        gesamt["massnahmen"]["offen"] += t["massnahmen"]["offen"]
        gesamt["massnahmen"]["volumen"] += t["massnahmen"]["volumen"]
    return gesamt


def _abschluss(b: dict) -> dict:
    """Bucket (Decimal) in die API-Form (float); Cashflow aus denselben Posten des Buckets."""
    e, a, kd, te, rl, m = b["einnahmen"], b["ausgaben"], b["kapitaldienst"], b["tilgungsersatz"], b["ruecklagen"], b["massnahmen"]
    summe = e["miete"] + e["umlagen"] + e["nicht_zugeordnet"] + e["titel"]
    kd_summe = kd["zinsen"] + kd["tilgung"]
    vor = summe - a["summe"]
    nach = vor - kd_summe - te["beitraege"] + te["auszahlungen"]
    return {
        "einnahmen": {"miete": _f(e["miete"]), "umlagen": _f(e["umlagen"]), "nicht_zugeordnet": _f(e["nicht_zugeordnet"]), "titel": _f(e["titel"]), "summe": _f(summe),
                      "soll_miete": _f(e["soll_miete"]), "soll_umlagen": _f(e["soll_umlagen"])},
        "ausgaben": {"gruppen": [{"gruppe": g, "betrag": _f(a["gruppen"][g])} for g in GRUPPEN if a["gruppen"].get(g)],
                     "summe": _f(a["summe"]), "umlagefaehig": _f(a["umlagefaehig"]), "offen": _f(a["offen"]), "offen_anzahl": a["offen_anzahl"]},
        "kapitaldienst": {"zinsen": _f(kd["zinsen"]), "tilgung": _f(kd["tilgung"]), "summe": _f(kd_summe)},
        "tilgungsersatz": {"beitraege": _f(te["beitraege"]), "auszahlungen": _f(te["auszahlungen"])},
        "ruecklagen": {"toepfe": rl["toepfe"], "zufuehrung": _f(rl["zufuehrung"]),
                       "entnahmen": _f(rl["entnahmen"]), "einlagen": _f(rl["einlagen"]), "bestand": _f(rl["bestand"])},
        "massnahmen": {"offen": m["offen"], "volumen": _f(m["volumen"])},
        "cashflow": {"vor_kapitaldienst": _f(vor), "nach_kapitaldienst": _f(nach),
                     "nach_ruecklagen": _f(nach - rl["zufuehrung"] - rl["einlagen"] + rl["entnahmen"])},
    }


def objekt_uebersicht(db: Session, immobilie: Immobilie, jahr: int, stichtag: date, vorladen: dict | None = None) -> dict:
    von, bis = date(jahr, 1, 1), min(date(jahr, 12, 31), stichtag)
    vor = vorladen or {}
    if "einheiten" in vor:
        einheiten_liste = [e for e in vor["einheiten"] if e.immobilie_id == immobilie.id]
        einheiten = {e.id for e in einheiten_liste}
        vertraege = [v for v in vor["vertraege"] if einheiten.intersection(v.einheit_ids)]
        ausgaben = vor["ausgaben"].get(immobilie.id, [])
        massnahmen = vor["massnahmen"].get(immobilie.id, [])
        ruecklagen = vor["ruecklagen"].get(immobilie.id, [])
        darlehen = vor["darlehen"].get(immobilie.id, [])
    else:
        einheiten_liste = db.query(Einheit).filter(Einheit.immobilie_id == immobilie.id).order_by(Einheit.id).all()
        einheiten = {e.id for e in einheiten_liste}
        # Alle Ist-Daten gebündelt laden (selectinload), damit die Übersicht nicht je Forderung
        # einzelne Zuordnungsabfragen auslöst.
        vertraege = db.query(Mietvertrag).options(
            selectinload(Mietvertrag.weitere_einheiten),
            selectinload(Mietvertrag.konditionen),
            selectinload(Mietvertrag.zahlungen).selectinload(Zahlung.zuordnungen), selectinload(Mietvertrag.rueckzahlungen),
            selectinload(Mietvertrag.forderungen).selectinload(Forderung.zuordnungen).selectinload(ZahlungZuordnung.zahlung),
        ).all()
        vertraege = [v for v in vertraege if einheiten.intersection(v.einheit_ids)]
        ausgaben = db.query(Ausgabe).options(selectinload(Ausgabe.positionen)).filter(Ausgabe.immobilie_id == immobilie.id).all()
        massnahmen = db.query(Massnahme).options(selectinload(Massnahme.angebote)).filter(Massnahme.immobilie_id == immobilie.id).all()
        ruecklagen = db.query(Ruecklage).options(selectinload(Ruecklage.bewegungen), selectinload(Ruecklage.stufen)).filter(Ruecklage.immobilie_id == immobilie.id).order_by(Ruecklage.id).all()
        darlehen = db.query(Darlehen).options(*DARLEHEN_LADEN).filter(am_objekt([immobilie.id])).all()
    buckets: dict[int | None, dict] = {e.id: _leer() for e in einheiten_liste}
    buckets[None] = _leer()  # gemeinsame Beträge erscheinen einmal beim Objekt
    hinweise: list[str] = []
    posten: list[Posten] = []
    # Finanzierte Einheiten je Darlehen und Einheiten je Erwerb in diesem Objekt
    finanziert = {d.id: tuple(e.id for e in darlehen_einheiten(db, d, einheiten_liste) if e.immobilie_id == immobilie.id) for d in darlehen}
    erworben: dict[int, tuple[int, ...]] = {}
    for e in einheiten_liste:
        if e.erwerb_id is not None:
            erworben[e.erwerb_id] = (*erworben.get(e.erwerb_id, ()), e.id)

    def eindeutig(betroffen: tuple[int, ...] | None) -> int | None:
        return betroffen[0] if betroffen is not None and len(betroffen) == 1 and betroffen[0] in einheiten else None

    # Einnahmen (Ist) über die Zuordnungen der Forderungen dieses Objekts; bei
    # Sammelzahlungen ist je Anteil die getilgte Forderung maßgeblich (auch wenn die
    # Zahlung an einem Vertrag eines anderen Objekts hängt).
    for v in vertraege:
        if v.einheit_id in einheiten:
            erstattet = sum((r.betrag for r in v.rueckzahlungen if von <= r.datum <= bis), NULL)
            buckets[v.einheit_id]["einnahmen"]["miete"] -= erstattet
            posten.append(Posten((v.einheit_id,), einnahmen=-erstattet))
        for z in v.zahlungen:
            if z.art != "miete" or not (von <= z.datum <= bis):
                continue
            if v.einheit_id in einheiten:
                rest = rest_vor_rueckzahlung(z)
                buckets[None]["einnahmen"]["nicht_zugeordnet"] += rest
                posten.append(Posten((v.einheit_id,), einnahmen=rest))
        for f in v.forderungen:
            for zu in f.zuordnungen:
                z = zu.zahlung
                if z.art != "miete" or not (von <= z.datum <= bis):
                    continue
                einheit = f.einheit_id if f.einheit_id is not None else v.einheit_id
                if einheit not in einheiten:
                    continue
                b = buckets[einheit]
                posten.append(Posten((einheit,), einnahmen=auf_cent(zu.betrag)))
                if f.typ in TITELFORDERUNGEN:
                    # Zinsen und Kosten laut Titel sind Geldeingang, aber keine Miete.
                    b["einnahmen"]["titel"] += auf_cent(zu.betrag)
                elif f.typ == "nk_vorauszahlung":
                    b["einnahmen"]["umlagen"] += auf_cent(zu.betrag)
                else:
                    b["einnahmen"]["miete"] += auf_cent(zu.betrag)
        m = von
        while m <= bis:
            positionen, _ = soll_berechnen(v, m)
            for p in positionen:
                einheit = p.einheit_id if p.einheit_id is not None else v.einheit_id
                if einheit not in einheiten:
                    continue
                b = buckets[einheit]
                if p.typ == "nk_vorauszahlung":
                    b["einnahmen"]["soll_umlagen"] += p.betrag
                else:
                    b["einnahmen"]["soll_miete"] += p.betrag
            m = naechster_monat(m)
    if buckets[None]["einnahmen"]["nicht_zugeordnet"] > 0:
        hinweise.append("Es gibt Mietzahlungen ohne Zuordnung; sie zählen zu den Einnahmen, aber nicht getrennt nach Miete und Umlagen.")

    # Ausgaben nach Gruppe (bezahlt), offene Rechnungen und Schuldzinsen ohne Darlehensbezug
    schuldzinsen = NULL
    for a in ausgaben:
        summe = sum((auf_cent(p.betrag) for p in a.positionen), NULL)
        betroffen: tuple[int, ...] | None
        if a.einheit_id in einheiten:
            betroffen = (a.einheit_id,)
        elif a.darlehen_id is not None:
            betroffen = finanziert.get(a.darlehen_id)
        else:
            betroffen = erworben.get(a.erwerb_id) if a.erwerb_id is not None else None
        b = buckets[eindeutig(betroffen)]
        if a.bezahlt_am is None:
            if a.datum <= bis:
                b["ausgaben"]["offen"] += summe
                b["ausgaben"]["offen_anzahl"] += 1
            continue
        if not (von <= a.bezahlt_am <= bis):
            continue
        bewirtschaftung = NULL
        for p in a.positionen:
            k = K.grundkategorie(p.kategorie)
            gruppe = k.steuergruppe if k else K.GRUPPE_SONSTIGES
            bewirtschaftung += (NULL if p.umlagefaehig else auf_cent(p.betrag)) - (auf_cent(p.betrag) if gruppe == K.GRUPPE_FINANZIERUNG else NULL)
            b["ausgaben"]["gruppen"][gruppe] += auf_cent(p.betrag)
            b["ausgaben"]["summe"] += auf_cent(p.betrag)
            if p.umlagefaehig:
                b["ausgaben"]["umlagefaehig"] += auf_cent(p.betrag)
            if p.kategorie == "schuldzinsen" and a.darlehen_id is None:
                schuldzinsen += auf_cent(p.betrag)
        posten.append(Posten(betroffen, ausgaben=summe, bewirtschaftung=bewirtschaftung))

    # Kapitaldienst aus dem Darlehensplan; übernommene Zinsen stecken schon in den Ausgaben.
    # Bei eindeutiger wirksamer Darlehenszuordnung (ausdrücklich oder über den Erwerb) je
    # Einheit, sonst gemeinsam (einmal je Objekt).
    zinsen_offen_gesamt = NULL
    for d in darlehen:
        kd = objekt_kapitaldienst(d, darlehensplan.kapitaldienst_darlehen(db, d, von, bis), immobilie.id)
        zinsen_offen_gesamt += kd.zinsen_offen
        b = buckets[eindeutig(finanziert[d.id])]
        b["kapitaldienst"]["zinsen"] += kd.zinsen_offen
        b["kapitaldienst"]["tilgung"] += kd.tilgung + kd.sondertilgung
        beitraege, auszahlungen = (objekt_betrag(d, betrag, immobilie.id) for betrag in tilgungsersatz.im_zeitraum(d, von, bis))
        b["tilgungsersatz"]["beitraege"] += beitraege
        b["tilgungsersatz"]["auszahlungen"] += auszahlungen
        posten.append(Posten(finanziert[d.id], ursprung=objekt_betrag(d, auf_cent(d.ursprungsbetrag or 0), immobilie.id), zinsen=kd.zinsen,
                             zinsen_offen=kd.zinsen_offen, tilgung=kd.tilgung, sondertilgung=kd.sondertilgung,
                             ersatz_beitraege=beitraege, ersatz_auszahlungen=auszahlungen))
    if zinsen_offen_gesamt:
        hinweise.append("Zinsen laut Darlehensplan sind noch nicht als Ausgabe übernommen; sie stehen beim Kapitaldienst. "
                        "Für Steuer und Werbungskosten bitte auf der Seite Finanzierung übernehmen.")
    if zinsen_offen_gesamt and schuldzinsen:
        hinweise.append("Es gibt Schuldzinsen als Ausgabe ohne Bezug zu einem Darlehen; falls sie dieselben Raten betreffen, zählen sie doppelt.")

    # Rücklagen (rechnerisch), Einheitstöpfe mit den Werten ihrer Einheit
    for r in sorted(ruecklagen, key=lambda x: x.id):
        kaltmiete = kaltmiete_funktion(db, immobilie.id, r.einheit_id, vertraege=vertraege)
        flaeche = flaeche_funktion(db, immobilie.id, r.einheit_id, einheiten_liste=einheiten_liste)
        zu = zufuehrung_im_bestand(r, von, bis, kaltmiete, flaeche)
        wert = bestand(r, bis, kaltmiete, flaeche)
        b = buckets[r.einheit_id if r.einheit_id in einheiten else None]
        entnahmen, einlagen = bewegungen_im_zeitraum(r, von, bis)
        b["ruecklagen"]["zufuehrung"] += zu
        b["ruecklagen"]["entnahmen"] += entnahmen
        b["ruecklagen"]["einlagen"] += einlagen
        b["ruecklagen"]["bestand"] += wert
        h = ruecklage_hinweise(r, wert)
        if satz_im_monat(r, bis)[0] == "flaeche":
            h = h + flaeche_hinweise(db, immobilie.id, monatserster(bis), r.einheit_id, einheiten_liste=einheiten_liste)
        b["ruecklagen"]["toepfe"].append({"id": r.id, "name": r.name, "zufuehrung": _f(zu), "bestand": _f(wert), "hinweise": h})

    # Offene Maßnahmen folgen ihrer gespeicherten Einheit, sonst gemeinsam
    for m in massnahmen:
        if m.status not in OFFENE_STATUS:
            continue
        b = buckets[m.einheit_id if m.einheit_id in einheiten else None]
        b["massnahmen"]["offen"] += 1
        angenommen = sum((auf_cent(a.betrag) for a in m.angebote if a.angenommen), NULL)
        b["massnahmen"]["volumen"] += angenommen or auf_cent(m.budget or 0)

    gesamt = _summieren(list(buckets.values()))
    return {
        **_abschluss(gesamt),
        "immobilie_id": immobilie.id,
        "name": immobilie.name,
        "hinweise": hinweise,
        "einheiten": [{"einheit_id": e.id, "bezeichnung": e.bezeichnung, **_abschluss(buckets[e.id])} for e in einheiten_liste],
        "gemeinsam": _abschluss(buckets[None]),
        "posten": posten,
    }


SUMMIERBAR = {
    "einnahmen": ["miete", "umlagen", "nicht_zugeordnet", "titel", "summe", "soll_miete", "soll_umlagen"],
    "ausgaben": ["summe", "umlagefaehig", "offen", "offen_anzahl"],
    "kapitaldienst": ["zinsen", "tilgung", "summe"],
    "tilgungsersatz": ["beitraege", "auszahlungen"],
    "ruecklagen": ["zufuehrung", "entnahmen", "einlagen", "bestand"],
    "massnahmen": ["offen", "volumen"],
    "cashflow": ["vor_kapitaldienst", "nach_kapitaldienst", "nach_ruecklagen"],
}


def vorladen_fuer(db: Session, ids: list[int]) -> dict:
    """Ist- und Stammdaten einmalig gebündelt für alle angegebenen Objekte (für objekt_uebersicht)."""
    vorladen: dict = {"einheiten": [], "vertraege": [], "ausgaben": {}, "massnahmen": {}, "ruecklagen": {}, "darlehen": {}}
    if ids:
        einheiten_liste = db.query(Einheit).filter(Einheit.immobilie_id.in_(ids)).order_by(Einheit.id).all()
        einheit_ids = {e.id for e in einheiten_liste}
        vertraege = db.query(Mietvertrag).options(
            selectinload(Mietvertrag.weitere_einheiten),
            selectinload(Mietvertrag.konditionen),
            selectinload(Mietvertrag.zahlungen).selectinload(Zahlung.zuordnungen), selectinload(Mietvertrag.rueckzahlungen),
            selectinload(Mietvertrag.forderungen).selectinload(Forderung.zuordnungen).selectinload(ZahlungZuordnung.zahlung),
        ).all()
        ausgaben = db.query(Ausgabe).options(selectinload(Ausgabe.positionen)).filter(Ausgabe.immobilie_id.in_(ids)).all()
        massnahmen = db.query(Massnahme).options(selectinload(Massnahme.angebote)).filter(Massnahme.immobilie_id.in_(ids)).all()
        ruecklagen = db.query(Ruecklage).options(selectinload(Ruecklage.bewegungen), selectinload(Ruecklage.stufen)).filter(Ruecklage.immobilie_id.in_(ids)).all()
        for d in db.query(Darlehen).options(*DARLEHEN_LADEN).filter(am_objekt(ids)):
            for immobilie_id in objekt_anteile(d):
                vorladen["darlehen"].setdefault(immobilie_id, []).append(d)
        for gruppe, liste in (("ausgaben", ausgaben), ("massnahmen", massnahmen), ("ruecklagen", ruecklagen)):
            for eintrag in liste:
                vorladen[gruppe].setdefault(eintrag.immobilie_id, []).append(eintrag)
        vorladen.update(einheiten=einheiten_liste,
                        vertraege=[v for v in vertraege if einheit_ids.intersection(v.einheit_ids)])
    return vorladen


def portfolio(db: Session, jahr: int, stichtag: date, immobilie_id: int | None = None) -> dict:
    q = db.query(Immobilie).order_by(Immobilie.name)
    if immobilie_id is not None:
        q = q.filter(Immobilie.id == immobilie_id)
    immobilien = q.all()
    # Ist- und Stammdaten einmalig gebündelt für ALLE ausgewählten Objekte laden (nicht pro
    # Objekt den gesamten Vertragsbestand erneut), dann je Objekt zuordnen.
    vorladen = vorladen_fuer(db, [i.id for i in immobilien])
    objekte = [objekt_uebersicht(db, i, jahr, stichtag, vorladen=vorladen) for i in immobilien]
    summe: dict = {}
    for bereich, felder in SUMMIERBAR.items():
        summe[bereich] = {f: round(sum(o[bereich][f] for o in objekte), 2) for f in felder}
    gruppen: dict[str, float] = defaultdict(float)
    for o in objekte:
        for g in o["ausgaben"]["gruppen"]:
            gruppen[g["gruppe"]] += g["betrag"]
    summe["ausgaben"]["gruppen"] = [{"gruppe": g, "betrag": round(gruppen[g], 2)} for g in GRUPPEN if gruppen.get(g)]
    summe["ruecklagen"]["toepfe"] = []
    summe["ausgaben"]["offen_anzahl"] = int(summe["ausgaben"]["offen_anzahl"])
    summe["massnahmen"]["offen"] = int(summe["massnahmen"]["offen"])
    return {"jahr": jahr, "stichtag": min(date(jahr, 12, 31), stichtag), "objekte": objekte, "summe": summe}
