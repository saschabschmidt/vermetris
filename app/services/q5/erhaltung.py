"""Verteilung nach §82b, Restabzug und Erbfall."""
from __future__ import annotations

import json
from datetime import date, timedelta
from fractions import Fraction

from app.models import Ausgabe, Einheit
from app.models_q5 import (
    SteuerErhaltungsereignis,
    SteuerErhaltungsverteilung,
    SteuerSonderzuordnung,
    SteuerZurechnungskreis,
)

from . import fingerprint as _fingerprint_mod
from . import kreis as _kreis_mod
from . import quellen as _quellen_mod
from . import zurechnung as _zurechnung_mod
from .regeln import verteilen


ERBFALL = ("BFH IX R 31/19 (10.11.2020): Rest beim Erblasser im Todesjahr. "
           "R 21.1 Abs. 6 S. 2/3 EStR 2012: frühere Fortführung beim Rechtsnachfolger; "
           "in EStH 2025 als überholt gekennzeichnet (H 21.1). Fachlich prüfen.")


ALTHINWEIS = ("In der steuerlichen Zuordnung je Beteiligtem ist für diese Ausgabe eine Verteilung nach § 82b EStDV erfasst; "
              "die Bestandsaufstellung zieht den Betrag sofort ab.")


RESTHINWEIS = ("Restabzug nach § 82b Abs. 2 EStDV bzw. Erbfall (BFH IX R 31/19, Rest beim Erblasser "
               "im Todesjahr): Ereignis erfassen und bestätigen.")


def jahresbetrag(betrag_cent, jahre, index):
    """Technische Rundungsregel, keine gesetzliche Vorgabe: Restcent in frühe Jahre."""
    if not 0 <= index < jahre:
        return 0
    grund, rest = divmod(betrag_cent, jahre)
    return grund + (index < rest)


def erhaltungen_anwenden(db, kreis, jahr, posten, daten, fehler, hinweise):

    for v in daten[3]:
        if not v.aktiv:
            continue
        q = _quellen_mod.buchungsquelle(db, "ausgabe_position", v.ausgabe_position_id)
        gespeichert = json.loads(v.kreis_snapshot)
        original = gespeichert.get(str(kreis.id))
        ereignis = restereignis(db,v)
        gueltig = ereignis_ok(db,v,ereignis)
        if original is None and gueltig and ereignis.datum.year <= jahr and not (ereignis.art == "erbfall" and ereignis.erbfall_wahl == "fortfuehrung"):
            # Keine Weiterführung beim Erwerber nach bestätigtem Restabzug.
            if q is None or _fingerprint_mod.snapshot(q) != v.quelle_snapshot:
                fehler.append("§ 82b: Originalquelle nach Restabzug geändert.")
            continue
        if original is None and gueltig and ereignis.art == "erbfall" and ereignis.erbfall_wahl == "fortfuehrung" and ereignis.datum.year <= jahr and kreis.id == ereignis.nachfolger_kreis_id:
            hinweise.append(ERBFALL)
            if q is None or _fingerprint_mod.snapshot(q) != v.quelle_snapshot or not v.bestaetigt or not v.wohnzwecke_bestaetigt or (v.dokument_id and not _quellen_mod.beleg_ok(db,v.dokument_id)):
                fehler.append("§ 82b: Originalquelle oder Beleg der historischen Fortführung geändert.")
                continue
            teile = fortfuehrungsanteil(db,v,ereignis,kreis,jahr)
            if teile is None:
                fehler.append("Historische Fortführung: Rechtsnachfolge nicht eindeutig.")
            elif teile:
                posten.append({"quelle":"verteilung_82b","quelle_id":v.quell_id,"datum":str(ereignis.datum),"art":"werbungskosten",
                               "kategorie":"instandhaltung","einheit_id":q["einheit_id"],"betrag_cent":sum(teile.values()),"teile":teile,"verteilung_id":v.id,"restereignis_id":ereignis.id})
            continue
        if original is None:
            links, _ = _kreis_mod.scope(db, kreis.id, jahr)
            if any(db.get(Einheit, x.einheit_id).immobilie_id == v.immobilie_id and (v.einheit_id is None or x.einheit_id == v.einheit_id) for x in links):
                fehler.append(RESTHINWEIS if gespeichert else "§ 82b: ursprünglicher Kreisanteil nicht bestätigt.")
            continue
        ids0 = original["scope"]["einheiten"]
        if q is None or _fingerprint_mod.snapshot(q) != v.quelle_snapshot:
            fehler.append("Quelle geändert oder gelöscht; § 82b-Verteilung erneut prüfen und bestätigen.")
            if q is not None:
                for p in posten:
                    if p["quelle"] == "ausgabe_position" and p["quelle_id"] == v.quell_id:
                        p["offen"] = True
            continue
        if not v.bestaetigt or not v.wohnzwecke_bestaetigt or (v.dokument_id and not _quellen_mod.beleg_ok(db, v.dokument_id)):
            fehler.append("§ 82b-Verteilung nicht vollständig bestätigt.")
            continue
        if any(z.aktiv for z in db.query(SteuerSonderzuordnung).filter_by(ausgabe_position_id=v.ausgabe_position_id)):
            fehler.append("Sonderzuordnung und § 82b-Verteilung derselben Quelle nicht gleichzeitig auswertbar.")
            continue
        if q["jahreswechsel"]:
            fehler.append("§ 82b-Zahlungsjahr um Jahreswechsel prüfen; wird noch nicht automatisch unterstützt.")
            continue
        # Ursprüngliche Kreisanteile einmal in Cent bestimmen, anschließend je
        # Anteil auf die Jahre verteilen. Kein wiederholter Abzug des Gesamtbetrags.
        if _fingerprint_mod.snapshot(_zurechnung_mod.verteilungs_scope(db, q, v.erstes_jahr)) != v.kreis_snapshot:
            fehler.append("§ 82b: ursprünglicher Kreisanteil oder Beteiligung geändert; bitte erneut prüfen.")
            fehler.append(RESTHINWEIS)
            continue
        c = original["cent"]
        if ereignis and ereignis.datum.year <= jahr and not gueltig:
            fehler.append("§ 82b-Ereignis unbestätigt oder Anteilsveräußerung nicht unterstützt.")
            if ereignis.art == "erbfall":
                hinweise.append(ERBFALL)
            continue
        if gueltig and ereignis.art == "erbfall":
            hinweise.append(ERBFALL)
        fortfuehrung = bool(gueltig and ereignis.art == "erbfall" and ereignis.erbfall_wahl == "fortfuehrung" and ereignis.datum.year <= jahr)
        if gueltig and ereignis.datum.year < jahr:
            continue
        restabzug = bool(gueltig and ereignis.datum.year == jahr)
        for j in range(v.erstes_jahr, jahr + (0 if restabzug else 1)):
            if _fingerprint_mod.snapshot(_zurechnung_mod._scope_signatur(db, kreis.id, j, q)) != _fingerprint_mod.snapshot(original["scope"]):
                fehler.append(RESTHINWEIS)
                break
        else:
            teile = None
            if fortfuehrung:
                teile = fortfuehrungsanteil(db,v,ereignis,kreis,jahr)
                if teile is None:
                    fehler.append("Historische Fortführung: Rechtsnachfolge nicht eindeutig.")
                    continue
                betrag = sum(teile.values())
            else:
                betrag = restbetrag(v,c,jahr) if restabzug else jahresbetrag(c, v.jahre, jahr - v.erstes_jahr)
                if restabzug:
                    teile = verteilen(betrag,{int(pid):Fraction(quote) for pid,quote in original["scope"]["beteiligte"]})
            if jahr == v.erstes_jahr:
                treffer = [p for p in posten if p["quelle"] == "ausgabe_position" and p["quelle_id"] == v.quell_id and not p.get("objektweiter_rest")]
                if c == 0 and not treffer:
                    continue
                if len(treffer) != 1 or treffer[0].get("offen") or treffer[0]["betrag_cent"] != c:
                    fehler.append("§ 82b: bezahlte Quellposition nicht eindeutig verfügbar.")
                    continue
                posten.remove(treffer[0])
            posten.append({"quelle": "verteilung_82b", "quelle_id": v.quell_id, "datum": str(q["datum"]),
                           "art": "werbungskosten", "kategorie": "instandhaltung", "einheit_id": q["einheit_id"],
                           "betrag_cent": betrag, "verteilung_id": v.id, "originalbetrag_cent": q["betrag"],
                           **({"teile": teile, "restereignis_id":ereignis.id} if teile is not None else {})})
            for uid in ids0:
                u = db.get(Einheit, uid)
                if u.erwerb and 0 <= (q["datum"] - u.erwerb.datum).days < 3 * 366:
                    hinweise.append("Anschaffungsnahe Herstellungskosten prüfen (§ 6 Abs. 1 Nr. 1a i. V. m. § 9 Abs. 5 EStG).")
                    break


def historischer_82b_fall(db, kreis, jahr):
    """Auch nach Ende des Kreises eine offene Restverteilung melden."""
    for v in db.query(SteuerErhaltungsverteilung).filter_by(aktiv=True):
        z = restereignis(db,v)
        if ereignis_ok(db,v,z) and z.datum.year < jahr:
            continue
        if not v.erstes_jahr <= jahr < v.erstes_jahr + v.jahre:
            continue
        if str(kreis.id) in json.loads(v.kreis_snapshot):
            return True
    return False


def restereignis(db,v):
    zeilen = db.query(SteuerErhaltungsereignis).filter_by(verteilung_id=v.id,aktiv=True).all()
    return zeilen[0] if len(zeilen) == 1 else None


def ereignis_ok(db,v,z):
    return bool(z and z.bestaetigt and z.begruendung.strip() and _quellen_mod.beleg_ok(db,z.dokument_id)
                and z.verteilung_snapshot == verteilung_snapshot(v)
                and v.erstes_jahr <= z.datum.year < v.erstes_jahr + v.jahre
                and z.art != "anteilsveraeusserung" and (z.art != "erbfall" or z.erbfall_wahl in {"bfh","fortfuehrung"}))


def verteilung_snapshot(v):
    return _fingerprint_mod.snapshot({k:getattr(v,k) for k in ("quell_id","quelle_snapshot","kreis_snapshot","erstes_jahr","jahre","aktiv","bestaetigt")})


def fortfuehrungsdaten(db,v,z):
    """Historische R 21.1 Abs. 6 S. 2/3: nur eindeutig vollständige Rechtsnachfolge.
    Keine pauschale Tagesquote für Einnahmen; Besitzdauer betrifft nur den
    Jahresanteil des verteilten Erhaltungsaufwands.
    """
    original = json.loads(v.kreis_snapshot)
    if len(original) != 1 or not z.nachfolger_kreis_id:
        return None
    kid, alt = next(iter(original.items()))
    vorg = db.get(SteuerZurechnungskreis,int(kid))
    nach = db.get(SteuerZurechnungskreis,z.nachfolger_kreis_id)
    if not vorg or not nach or vorg.id == nach.id or nach.gueltig_ab != z.datum or vorg.gueltig_bis != z.datum - timedelta(days=1):
        return None
    if not nach.auswertbar or _kreis_mod.gesperrt(nach,z.datum.year) or not vorg.auswertbar:
        return None
    ids = set(alt["scope"]["einheiten"])
    for k in (vorg,nach):
        links, ps = _kreis_mod.scope(db,k.id,z.datum.year)
        if k == vorg and z.datum.month == 1 and z.datum.day == 1:
            links,ps = _kreis_mod.scope(db,k.id,z.datum.year-1)
        if not links or {l.einheit_id for l in links} != ids or any(l.selbstgenutzt for l in links):
            return None
        if len({p.eigentuemer_id for p in ps}) != len(ps) or sum((_kreis_mod.bruch(p) for p in ps),Fraction(0)) != 1:
            return None
        if k == vorg and {p.eigentuemer_id:_kreis_mod.bruch(p) for p in ps} != {int(pid):Fraction(quote) for pid,quote in alt["scope"]["beteiligte"]}:
            return None
    return vorg,nach,alt


def fortfuehrungsanteil(db,v,z,kreis,jahr):
    daten = fortfuehrungsdaten(db,v,z)
    if daten is None:
        return None
    vorg,nach,alt = daten
    if kreis.id not in (vorg.id,nach.id):
        return None
    c = jahresbetrag(alt["cent"],v.jahre,jahr-v.erstes_jahr)
    if jahr == z.datum.year:
        start,ende = _kreis_mod.jahresgrenzen(jahr)
        tage = (ende-start).days+1
        altquote = Fraction((z.datum-start).days,tage)
        teile = verteilen(c,{vorg.id:altquote,nach.id:1-altquote} if 0<altquote<1 else {nach.id:Fraction(1)})
        c = teile.get(kreis.id,0)
    elif jahr > z.datum.year:
        c = c if kreis.id == nach.id else 0
    else:
        c = c if kreis.id == vorg.id else 0
    links,ps = _kreis_mod.scope(db,kreis.id,jahr)
    if not c:
        return {}
    if {l.einheit_id for l in links} != set(alt["scope"]["einheiten"]) or any(l.selbstgenutzt for l in links):
        return None
    ab = max(kreis.gueltig_ab,date(jahr,1,1))
    bis = min(kreis.gueltig_bis or date(jahr,12,31),date(jahr,12,31))
    if any(not (l.gueltig_ab<=ab and (l.gueltig_bis or date.max)>=bis) for l in links) or any(not (p.gueltig_ab<=ab and (p.gueltig_bis or date.max)>=bis) for p in ps):
        return None
    quoten = {p.eigentuemer_id:_kreis_mod.bruch(p) for p in ps}
    if kreis.id == nach.id and jahr > z.datum.year:
        _, urspr = _kreis_mod.scope(db,nach.id,z.datum.year)
        if quoten != {p.eigentuemer_id:_kreis_mod.bruch(p) for p in urspr}:
            return None
    if sum(quoten.values(),Fraction(0)) != 1:
        return None
    return verteilen(c,quoten)


def restbetrag(v, c, jahr):
    return c - sum(jahresbetrag(c,v.jahre,i) for i in range(jahr-v.erstes_jahr))
