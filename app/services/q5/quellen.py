"""Buchungsquellen, §11-Sicht und einzelpostengenaue Sicht."""
from __future__ import annotations

import json
from datetime import date

from app.models import Ausgabe, AusgabePosition, Darlehen, Einheit, Zahlung, ZahlungZuordnung
from app.models_extensions import DarlehensZahlung, Dokument
from app.models_q5 import SteuerJahreskorrektur, SteuerSonderposten
from app.services import ausgabe_zahlungen, betriebskosten, finanzierung, kategorien, steuer

from . import fingerprint as _fingerprint_mod
from . import kreis as _kreis_mod
from . import regeln as _regeln_mod


def beleg_ok(db, dokument_id):
    d = db.get(Dokument, dokument_id) if dokument_id else None
    return d is not None and d.geloescht_am is None


def abziehbar(kategorie):
    k = kategorien.grundkategorie(kategorie)
    return kategorie not in {"tilgung", "kaution"} and (k is None or k.werbungskosten)


def buchungsquelle(db, art, ident):
    """Snapshot der tatsächlichen Quelle; keine zweite Buchung."""
    if art == "ausgabe_position":
        p = db.get(AusgabePosition, ident) if ident else None
        if p is None:
            return None
        a = p.ausgabe
        plan = (a.beschreibung or "").startswith("Schuldzinsen laut Darlehensplan")
        nachweis = not plan
        if plan and a.darlehen_id and a.leistung_von and a.leistung_bis and a.bezahlt_am:
            zs = db.query(DarlehensZahlung).filter_by(darlehen_id=a.darlehen_id).all()
            zs = [z for z in zs if a.leistung_von <= z.datum <= a.leistung_bis and z.datum.year == a.bezahlt_am.year]
            nachweis = bool(zs) and all(z.zinsen is not None and z.aufteilung == "manuell" for z in zs)
            nachweis = nachweis and sum(_regeln_mod.cent_quelle(z.zinsen) for z in zs) == _regeln_mod.cent_quelle(p.betrag)
        mehrdeutig = {}
        datum = a.bezahlt_am
        if a.grundsteuerbescheid_id is not None:
            bank = ausgabe_zahlungen.bankanteile(db, [a.id])[a.id]
            abfluesse, offen = ausgabe_zahlungen.positionen_zum_stichtag(a, [p], bank, date.max)
            tage = {tag for _, tag, _ in abfluesse}
            # Die bestehenden Korrekturen adressieren eine Position mit einem Zahlungsdatum.
            # Eine Ratenausgabe mit mehreren Abflusstagen kann nicht als Ganzes verschoben werden.
            if len(tage) > 1:
                mehrdeutig = {"mehrdeutig": True}
            elif tage and not offen[p.id]:
                datum = next(iter(tage))
        return {**mehrdeutig, "betrag": _regeln_mod.cent_quelle(p.betrag), "kategorie": p.kategorie, "eigene_kategorie_id": p.eigene_kategorie_id,
                "abziehbar": abziehbar(p.kategorie), "datum": datum, "immobilie_id": a.immobilie_id,
                "einheit_id": a.einheit_id, "nachweis": nachweis, "darlehen_id": a.darlehen_id,
                "jahreswechsel": steuer.ausgabe_jahreswechsel(a, p.kategorie, datum)}
    z = db.get(Zahlung, ident) if ident else None
    if z is None:
        return None
    v = z.mietvertrag
    einheit = db.get(Einheit, v.einheit_id)
    posten = [p for p in steuer.einnahme_einzelposten(v, z.datum.year)
              if (p["quelle"] == "zahlung_zuordnung" and any(u.id == p["quelle_id"] for u in z.zuordnungen))
              or (p["quelle"] != "zahlung_zuordnung" and p["quelle_id"] == z.id)]
    return {"betrag": _regeln_mod.cent_quelle(z.betrag), "kategorie": z.art, "abziehbar": False, "datum": z.datum,
            "immobilie_id": einheit.immobilie_id, "einheit_id": einheit.id, "nachweis": True,
            "mehrdeutig": len(v.einheit_ids) != 1 or any(p["mehrdeutig"] or p["einheit_id"] != v.einheit_id for p in posten),
            "jahreswechsel": any(p["jahreswechsel"] for p in posten),
            "teile": sorted((p["quelle"], p["quelle_id"], p["einheit_id"], p["art"], _regeln_mod.cent_quelle(p["betrag"])) for p in posten)}


def quell_id(z):
    return z.ausgabe_position_id if z.quellart == "ausgabe_position" else z.zahlung_id


def dublette(db, p, objekte):
    grundsteuer = ausgabe_zahlungen.grundsteuerabfluesse(db, objekte)
    for a in db.query(Ausgabe).filter(Ausgabe.immobilie_id.in_(objekte)):
        if a.id in grundsteuer:
            if any(abs((tag - p.datum).days) <= 3 and abs(_regeln_mod.cent_quelle(betrag)) == abs(_regeln_mod.cent_quelle(p.betrag))
                   for _, tag, betrag in grundsteuer[a.id]):
                return True
            continue
        if a.bezahlt_am and abs((a.bezahlt_am - p.datum).days) <= 3:
            if any(abs(_regeln_mod.cent_quelle(x.betrag)) == abs(_regeln_mod.cent_quelle(p.betrag)) for x in a.positionen):
                return True
    for z in db.query(DarlehensZahlung).join(Darlehen, Darlehen.id == DarlehensZahlung.darlehen_id).filter(finanzierung.am_objekt(objekte)):
        if abs((z.datum - p.datum).days) <= 3 and any(v is not None and abs(_regeln_mod.cent_quelle(v)) == abs(_regeln_mod.cent_quelle(p.betrag)) for v in (z.betrag, z.zinsen)):
            return True
    return False


def _posten(quelle_art, ident, art, c, datum, pid, kategorie=None, einheit_id=None, **extra):
    return {"quelle": quelle_art, "quelle_id": ident, "art": "sondereinnahmen" if art == "sondereinnahme" else art, "betrag_cent": c,
            "datum": str(datum), "einheit_id": einheit_id, "kategorie": kategorie,
            "direkt": pid, **extra}


def quellart_id(p, db):
    if p["quelle"] == "zahlung_zuordnung":
        z = db.get(ZahlungZuordnung, p["quelle_id"])
        return "zahlung", z.zahlung_id if z else None
    if p["quelle"] in {"zahlung", "zahlung_rest"}:
        return "zahlung", p["quelle_id"]
    return p["quelle"], p["quelle_id"]


def jahreskorrekturquelle(db, art, ident):
    """Buchungsquelle mit zusätzlichem §11-/Korrekturkontext; eigener Snapshot."""
    if art == "sonderposten":
        p = db.get(SteuerSonderposten, ident) if ident else None
        if not p or not p.aktiv:
            return None
        return {"betrag": _regeln_mod.cent_quelle(p.betrag), "datum": p.datum, "kategorie": p.kategorie,
                "rolle": p.rolle, "kreis_id": p.kreis_id, "eigentuemer_id": p.eigentuemer_id,
                "begruendung": p.begruendung, "dokument_id": p.dokument_id, "bestaetigt": p.bestaetigt}
    if art == "zahlung":
        z = db.get(Zahlung, ident) if ident else None
        if not z or z.art not in {"miete", "sonstiges"}:
            return None
    q = buchungsquelle(db, art, ident)
    if q is None:
        return None
    if art == "zahlung":
        z = db.get(Zahlung, ident)
        q["faelligkeiten"] = sorted((u.id, str(u.forderung.faellig_am), str(u.forderung.monat),
                                     str(u.forderung.von), str(u.forderung.bis)) for u in z.zuordnungen)
        q["status"] = z.status
    else:
        a = db.get(AusgabePosition, ident).ausgabe
        q["vorlage_termin"] = a.vorlage_termin
        q["leistung_von"] = a.leistung_von
        q["leistung_bis"] = a.leistung_bis
    return q


def fenster(d):
    if not d or not steuer._um_jahreswechsel(d):
        return None
    return d.year if d.month == 12 else d.year - 1


def grundsteuer_pruefhinweis(q):
    # Bei Grundsteuerausgaben kennzeichnet „mehrdeutig“ mehrere Buchungstage derselben Rate.
    if q and q.get("kategorie") == "grundsteuer" and q.get("mehrdeutig"):
        return ("Die Grundsteuerrate wurde an mehreren Buchungstagen bezahlt. "
                "Für die Zurechnung der gesamten Rate braucht die steuerliche Zuordnung einen eindeutigen Buchungstag.")
    return None


def jahresfehler(q, ziel, faellig, regelmaessig):
    # § 11 Abs. 1 S. 2 und Abs. 2 S. 2 EStG; BFH X R 2/21 (16.02.2022):
    # sowohl Fälligkeit als auch Zahlung in derselben kurzen Zeit (10 Tage).
    if not q or not q["datum"] or q.get("mehrdeutig") or not q["betrag"] or not q.get("nachweis", True):
        return grundsteuer_pruefhinweis(q) or "Quelle fehlt, ist mehrdeutig oder nicht tatsächlich bezahlt."
    d = q["datum"]
    w = fenster(d)
    if w is None or fenster(faellig) != w or ziel not in (w, w + 1) or ziel == d.year:
        return "Zahlung und Fälligkeit müssen im selben Fenster 22.12.–10.01. liegen; Zieljahr ist das andere Jahr."
    if not regelmaessig:
        return "Regelmäßig wiederkehrenden Posten ausdrücklich bestätigen."
    if q["betrag"] < 0 or q["kategorie"] == "kaution":
        return "Kautionen und negative Korrekturen sind nicht als § 11-Jahreskorrektur freigegeben."
    # Wirtschaftliche Zugehörigkeit: Ein vollständig in einem Jahr liegender
    # Leistungszeitraum einer Ausgabe muss dem Zieljahr entsprechen.
    von, bis = q.get("leistung_von"), q.get("leistung_bis")
    if von and bis and von.year == bis.year and von.year != ziel:
        return "Leistungszeitraum der Ausgabe gehört wirtschaftlich nicht zum Zieljahr."
    if q.get("faelligkeiten"):
        # Bei einer gemischten Zahlung darf nicht die gesamte Quelle verschoben werden.
        if any(int(x[2][:4]) != ziel for x in q["faelligkeiten"]):
            return "Wirtschaftliche Zuordnung der Forderungsanteile nicht einheitlich im Zieljahr."
    if q.get("teile") is not None and (not q["teile"] or sum(x[-1] for x in q["teile"]) != q["betrag"] or any(x[-1] < 0 for x in q["teile"])):
        return "Zahlung nicht eindeutig in Teilposten aufgeteilt."
    return None


def fk_id(z):
    return getattr(z, {"zahlung": "zahlung_id", "ausgabe_position": "ausgabe_position_id", "sonderposten": "sonderposten_id"}[z.quellart])


def jahreskorrekturzeile(db, art, ident):
    return db.query(SteuerJahreskorrektur).filter_by(quellart=art, quell_id=ident, aktiv=True).one_or_none()


def jahreskorrektur_snapshot_passt(z, q):
    if not q:
        return False
    snapshot = _fingerprint_mod.snapshot(q)
    if snapshot == z.quelle_snapshot:
        return True
    if z.quellart != "ausgabe_position" or q.get("kategorie") != "grundsteuer":
        return False
    alt, aktuell = json.loads(z.quelle_snapshot), json.loads(snapshot)
    # Das Jahreswechselmerkmal ist abgeleitet. Ein neu gespeicherter
    # Ratentermin darf die bestätigte Fälligkeit und das bestätigte Zieljahr belegen.
    alt.pop("jahreswechsel", None)
    aktuell.pop("jahreswechsel", None)
    if alt.get("vorlage_termin") is None and q.get("vorlage_termin") == z.faellig_am:
        aktuell["vorlage_termin"] = None
        von, bis = q.get("leistung_von"), q.get("leistung_bis")
        if alt.get("leistung_von") is None and alt.get("leistung_bis") is None and von and bis and von.year == bis.year == z.zieljahr:
            aktuell.update(leistung_von=None, leistung_bis=None)
    return aktuell == alt


def steuerjahr(db, art, ident, q):
    z = jahreskorrekturzeile(db, art, ident)
    aktuell = jahreskorrekturquelle(db, art, ident) if z else None
    if (z and z.bestaetigt and fk_id(z) and jahreskorrektur_snapshot_passt(z, aktuell)
            and not jahresfehler(aktuell, z.zieljahr, z.faellig_am, z.regelmaessig_bestaetigt)
            and (not z.dokument_id or beleg_ok(db, z.dokument_id))):
        return z.zieljahr
    return q["datum"].year if q and q["datum"] else None


def passt(q, ids, objekte):
    return bool(q and (q.get("einheit_id") in ids or (q.get("einheit_id") is None and q.get("immobilie_id") in objekte)))


def markieren(p, z, art, ident):
    if z:
        p["jahreskorrektur_id"] = z.id
        p["originalquelle"] = art
        p["original_id"] = ident
    return p


def jahresvorschlag(q):
    if not q or not q["datum"]:
        return None
    if "faelligkeiten" in q:
        faellig = {x[1] for x in q["faelligkeiten"]}
        jahre = {int(x[2][:4]) for x in q["faelligkeiten"]}
        if len(faellig) != 1 or len(jahre) != 1:
            return None
        f, j = date.fromisoformat(next(iter(faellig))), next(iter(jahre))
    else:
        f = q.get("vorlage_termin")
        von, bis = q.get("leistung_von"), q.get("leistung_bis")
        j = von.year if von and bis and von.year == bis.year else f.year if f else None
    if not f or j is None or jahresfehler(q, j, f, True):
        return None
    return {"faellig_am": str(f), "zieljahr": j, "bestaetigt": False}


def quellen(db, kreis, jahr):
    links, _ = _kreis_mod.scope(db, kreis.id, jahr)
    ids = {l.einheit_id for l in links}
    objekte = {db.get(Einheit, i).immobilie_id for i in ids}
    result = []
    for art, zeilen in (("zahlung", db.query(Zahlung).order_by(Zahlung.id)), ("ausgabe_position", db.query(AusgabePosition).join(Ausgabe).filter(Ausgabe.immobilie_id.in_(objekte)).order_by(AusgabePosition.id))):
        for z in zeilen:
            q = jahreskorrekturquelle(db, art, z.id)
            if not q or not q["datum"] or not passt(q, ids, objekte) or q.get("mehrdeutig") or q["kategorie"] == "kaution":
                continue
            d = q["datum"]
            if d.year != jahr and not (abs(d.year - jahr) == 1 and fenster(d) == min(d.year, jahr)):
                continue
            u = db.get(Einheit, q["einheit_id"]) if q["einheit_id"] else None
            name = (u.bezeichnung or u.typ) if u else "Objektkosten"
            betrag = _regeln_mod.euro(q["betrag"])
            result.append({"quellart": art, "quell_id": z.id, "datum": str(d), "zahlungsjahr": d.year,
                           "steuerjahr": steuerjahr(db, art, z.id, q), "betrag": betrag, "kategorie": q["kategorie"],
                           "label": f"{d:%d.%m.%Y} · {q['kategorie']} · {betrag.replace('.', ',')} € · {name}",
                           "vorschlag": jahresvorschlag(q)})
    for p in db.query(SteuerSonderposten).filter_by(kreis_id=kreis.id, jahr=jahr, aktiv=True):
        result.append({"quellart": "sonderposten", "quell_id": p.id, "datum": str(p.datum), "zahlungsjahr": jahr,
                       "steuerjahr": jahr, "betrag": _regeln_mod.euro(_regeln_mod.cent_quelle(p.betrag)), "kategorie": p.kategorie,
                       "label": f"{p.datum:%d.%m.%Y} · Sonderposten · {_regeln_mod.euro(_regeln_mod.cent_quelle(p.betrag))} €", "vorschlag": None})
    return result


def einzelpostenquelle(db, art, ident):
    """Exakte steuerliche Einzelposition, nicht die gesamte Zahlung bei Forderungsanteilen."""
    if art == "ausgabe_position":
        x = db.get(AusgabePosition, ident) if ident else None
        if x is None or not x.ausgabe.bezahlt_am:
            return None
        a = x.ausgabe
        q = jahreskorrekturquelle(db, art, ident)
        return q | {"zahlung_id": None, "zahlung_zuordnung_id": None, "von": a.leistung_von, "bis": a.leistung_bis}
    u = db.get(ZahlungZuordnung, ident) if art == "zahlung_zuordnung" and ident else None
    z = u.zahlung if u is not None else db.get(Zahlung, ident) if art in {"zahlung", "zahlung_rest"} and ident else None
    if z is None or z.art not in betriebskosten.STEUERARTEN:
        return None
    p = next((p for p in steuer.einnahme_einzelposten(z.mietvertrag, z.datum.year)
              if p["quelle"] == art and p["quelle_id"] == ident), None)
    if not p:
        return None
    f = u.forderung if u else None
    e = db.get(Einheit, p["einheit_id"])
    if e is None:
        return None
    return {"betrag": _regeln_mod.cent_quelle(p["betrag"]), "datum": p["datum"], "kategorie": p["art"],
            "einheit_id": e.id, "immobilie_id": e.immobilie_id, "mehrdeutig": p["mehrdeutig"],
            "zahlung_id": z.id, "zahlung_zuordnung_id": u.id if u else None,
            "von": f.von if f else None, "bis": f.bis if f else None}


def quell_fk(z):
    return getattr(z, {"zahlung": "zahlung_id", "zahlung_rest": "zahlung_id",
                       "zahlung_zuordnung": "zahlung_zuordnung_id", "ausgabe_position": "ausgabe_position_id"}[z.quellart])


def post_key(p):
    return p["quelle"], p["quelle_id"]
