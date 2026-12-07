"""Objektkostenschlüssel, individuelle Zurechnung und Jahrespool."""
from __future__ import annotations

from datetime import date
from fractions import Fraction

from sqlalchemy.orm import Session

from app.models import Einheit, Immobilie, Zahlung
from app.models_extensions import EigentumsAnteil
from app.models_q5 import (
    SteuerBeteiligung,
    SteuerKreisEinheit,
    SteuerObjektkostenschluessel,
    SteuerZurechnungskreis,
)

from . import fingerprint as _fingerprint_mod
from . import kreis as _kreis_mod
from . import quellen as _quellen_mod
from . import regeln as _regeln_mod
from .regeln import verteilen


POOLTEXT = "Jahrespool: Einzelposten sind rechnerische Darstellung, kein individueller Zufluss."


SAMMELTEXT = "Zahlungen im Leistungszeitraum an die jeweils Berechtigten zugeflossen bzw. von ihnen getragen – bestätigt"


def _gewichte(einheiten: list[Einheit], grundlage: str) -> dict[int, Fraction] | None:
    gewichte = {}
    for e in einheiten:
        if grundlage == "flaeche":
            if not e.flaeche or e.flaeche <= 0:
                return None
            wert = Fraction(str(e.flaeche))
        else:
            if e.mea_zaehler is None or e.mea_nenner is None or e.mea_zaehler <= 0 or e.mea_nenner <= 0:
                return None
            wert = Fraction(e.mea_zaehler) / Fraction(e.mea_nenner)
        gewichte[e.id] = wert
    return gewichte or None


def objektquoten(db: Session, objekt: Immobilie, jahr: int, links: list[SteuerKreisEinheit]) -> dict[int, Fraction]:
    """Ein gemeinsamer Schlüssel über alle Kreise des Objekts, inkl. nicht vermieteter Teile.

    Kein Schlüssel, widersprüchliche Grundlagen oder überbuchte Quoten => nichts verteilen.
    Der fehlende Anteil bleibt als Rest in verteilen().
    """
    ids = {u.id for u in objekt.einheiten}
    betroffene = [l for l in links if l.einheit_id in ids]
    if any(not _kreis_mod.ganzjaehrig(l, jahr) for l in betroffene) or len({l.einheit_id for l in betroffene}) != len(betroffene):
        return {}
    kreis_ids = {l.kreis_id for l in betroffene}
    schluessel = {x.kreis_id: x for x in db.query(SteuerObjektkostenschluessel).filter_by(immobilie_id=objekt.id, jahr=jahr)
                  if x.kreis_id in kreis_ids and x.bestaetigt}
    arten = {x.grundlage for x in schluessel.values()}
    if len(arten) != 1:
        return {}
    grundlage = arten.pop()
    quoten = {}
    if grundlage == "manuell":
        for kid, s in schluessel.items():
            vermietet = [l for l in betroffene if l.kreis_id == kid and not l.selbstgenutzt]
            if vermietet and s.zaehler:
                quoten[kid] = _kreis_mod.bruch(s)
    else:
        gewichte = _gewichte(objekt.einheiten, grundlage)
        if gewichte is None:
            return {}
        gesamt = sum(gewichte.values(), Fraction(0))
        for kid in schluessel:
            f = sum((gewichte[l.einheit_id] for l in betroffene if l.kreis_id == kid and not l.selbstgenutzt), Fraction(0)) / gesamt
            if f:
                quoten[kid] = f
    summe = sum(quoten.values(), Fraction(0))
    # Nicht vermietete oder nicht erfasste Einheiten dürfen auch über einen
    # manuellen Schlüssel nicht versehentlich vollständig verteilt werden.
    nicht_vermietet = ids - {l.einheit_id for l in betroffene if not l.selbstgenutzt}
    fehlende_kreise = {l.kreis_id for l in betroffene if not l.selbstgenutzt} - set(schluessel)
    if summe > 1 or ((nicht_vermietet or fehlende_kreise) and summe == 1):
        return {}
    return quoten


def kreisanteil(db, q, kreis_id, jahr):

    links, _ = _kreis_mod.scope(db, kreis_id, jahr)
    if q["einheit_id"] is not None:
        return q["betrag"] if any(x.einheit_id == q["einheit_id"] and not x.selbstgenutzt for x in links) else 0
    if not any(db.get(Einheit, x.einheit_id).immobilie_id == q["immobilie_id"] for x in links):
        return 0
    quoten = objektquoten(db, db.get(Immobilie, q["immobilie_id"]), jahr, _kreis_mod.kreis_einheiten(db, jahr))
    teile = verteilen(q["betrag"], quoten)
    return teile.get(kreis_id, 0)


def _scope_signatur(db, kreis_id, jahr, q):

    ls, ps = _kreis_mod.scope(db, kreis_id, jahr)
    ids = {x.einheit_id for x in ls if not x.selbstgenutzt and db.get(Einheit, x.einheit_id).immobilie_id == q["immobilie_id"]}
    if q["einheit_id"] is not None:
        ids &= {q["einheit_id"]}
    k = db.get(SteuerZurechnungskreis, kreis_id)
    ganz = bool(k and _kreis_mod.ganzjaehrig(k, jahr) and all(_kreis_mod.ganzjaehrig(x, jahr) for x in [*ls, *ps]))
    eigentum = [a for a in db.query(EigentumsAnteil).filter(EigentumsAnteil.einheit_id.in_(ids)) if _kreis_mod.aktiv(a, jahr)]
    ganz = ganz and all(_kreis_mod.ganzjaehrig(a, jahr) for a in eigentum)
    return {"einheiten": sorted(ids), "beteiligte": sorted((p.eigentuemer_id, str(_kreis_mod.bruch(p))) for p in ps),
            "eigentum": sorted((a.einheit_id, a.eigentuemer_id, str(_kreis_mod.bruch(a))) for a in eigentum),
            "ganzjaehrig": ganz, "rechtsform": k.rechtsform if k else None}


def verteilungs_scope(db, q, jahr):
    """Quelljahresanteile und steuerlicher Scope als bestätigter Schnappschuss."""

    ls = _kreis_mod.kreis_einheiten(db, jahr)
    if q["einheit_id"] is not None:
        links = [l for l in ls if l.einheit_id == q["einheit_id"] and not l.selbstgenutzt and _kreis_mod.ganzjaehrig(l, jahr)]
        teile = {links[0].kreis_id: q["betrag"]} if len(links) == 1 else {}
    else:
        quoten = objektquoten(db, db.get(Immobilie, q["immobilie_id"]), jahr, ls)
        teile = verteilen(q["betrag"], quoten) if sum(quoten.values(), Fraction(0)) == 1 else {}
    result = {}
    for kid, c in sorted(teile.items()):
        signatur = _scope_signatur(db, kid, jahr, q)
        if not signatur["ganzjaehrig"] or not signatur["beteiligte"] or not signatur["einheiten"]:
            return {}
        result[str(kid)] = {"cent": c, "scope": signatur}
    return result


def abschnittsvorschlag(q, abschnitte):
    if not q or not q.get("von") or not q.get("bis") or q.get("einheit_id") is None or q.get("mehrdeutig"):
        return None
    return next((a for a,b,qs in abschnitte if sum(qs.values(), Fraction(0)) == 1
                 and a <= q["von"] <= q["bis"] <= b and a <= q["datum"] <= b), None)


def person_historisch(db, kreis, q, pid, jahr):
    # Einbehaltene Altansprüche nur bei historischer Beteiligung desselben
    # Kreises; keine stillschweigende Zurechnung über Kreisgrenzen.
    if not q or not q.get("von") or not q.get("bis"):
        return False
    if q.get("einheit_id") is not None and not any(l.gueltig_ab <= q["von"] <= q["bis"] <= (l.gueltig_bis or date.max) for l in db.query(SteuerKreisEinheit).filter_by(kreis_id=kreis.id,einheit_id=q["einheit_id"])):
        return False
    return any(b.eigentuemer_id == pid and b.gueltig_ab <= q["von"] <= q["bis"] <= (b.gueltig_bis or date.max)
               for b in db.query(SteuerBeteiligung).filter_by(kreis_id=kreis.id))


def person_bei_zahlung(db,kreis,q,pid):
    return bool(q and q.get("datum") and any(b.eigentuemer_id == pid and b.gueltig_ab <= q["datum"] <= (b.gueltig_bis or date.max) for b in db.query(SteuerBeteiligung).filter_by(kreis_id=kreis.id)))


def leistung_abweichend(db, kreis, q, abschnitte):
    if not q or not q.get("von") or not q.get("bis"):
        return False
    if abschnittsvorschlag(q, abschnitte):
        return False
    if q["von"].year == q["datum"].year and q["bis"].year == q["datum"].year:
        return False
    historische = {b.eigentuemer_id: _kreis_mod.bruch(b) for b in db.query(SteuerBeteiligung).filter_by(kreis_id=kreis.id)
                   if b.gueltig_ab <= q["von"] <= q["bis"] <= (b.gueltig_bis or date.max)}
    aktuelle = {b.eigentuemer_id:_kreis_mod.bruch(b) for b in db.query(SteuerBeteiligung).filter_by(kreis_id=kreis.id) if b.gueltig_ab <= q["datum"] <= (b.gueltig_bis or date.max)}
    # Bei §11 ist der betrachtete Abschnitt das wirtschaftliche Zieljahr.
    ziel = next((qs for a,b,qs in abschnitte if a <= q["von"] <= q["bis"] <= b), {})
    return bool(historische and historische != aktuelle) or bool(ziel and ziel != aktuelle)


def zahlungswechsel(db,kreis,q,abschnitte):
    if not q or not q.get("datum"):
        return True
    aktuell = {p.eigentuemer_id:_kreis_mod.bruch(p) for p in db.query(SteuerBeteiligung).filter_by(kreis_id=kreis.id) if p.gueltig_ab <= q["datum"] <= (p.gueltig_bis or date.max)}
    return len(abschnitte)!=1 or aktuell != abschnitte[0][2]


def pool_regel(db, kreis, jahr, personen, daten, fehler):
    aktiv = [p for p in daten[2] if p.aktiv]
    if not aktiv:
        return None
    p = aktiv[-1]
    quoten = {x.eigentuemer_id: _kreis_mod.bruch(x) for x in daten[3] if x.pool_id == p.id}
    if (len(aktiv) != 1 or kreis.rechtsform not in _regeln_mod.GESELLSCHAFTEN or not p.bestaetigt or not p.begruendung.strip()
            or p.vereinbart_am >= date(jahr,1,1) or not _quellen_mod.beleg_ok(db,p.dokument_id)
            or set(quoten) != set(personen) or sum(quoten.values(), Fraction(0)) != 1):
        fehler.append("Jahrespool nicht vollständig belegt oder nicht vor Jahresbeginn vereinbart.")
        return {}
    return quoten


def pool_verteilen(c, quoten):
    # verteilen() bleibt unverändert: Nullquoten im Jahrespool explizit ergänzen.
    return verteilen(c, {pid: q for pid,q in quoten.items() if q > 0}) | {pid: 0 for pid,q in quoten.items() if q == 0}


def pool_ergebnis(posten, quoten):
    gemeinsam = sum(p["betrag_cent"] * (1 if p["art"] == "einnahmen" else -1)
                   for p in posten if not p.get("offen") and not p.get("objektweiter_rest")
                   and "direkt" not in p and "teile" not in p and p["art"] in {"einnahmen","werbungskosten","afa"})
    return pool_verteilen(gemeinsam, quoten)


def zurechnungen(db, kreis, jahr, abschnitte, posten, daten, personen, wechsel, fehler):
    """Direkte Formen: nur explizite Einzelentscheidung oder bestätigter Sammelvorschlag."""
    zeilen = [z for z in daten[0] if z.aktiv]
    mapping = {(z.quellart,z.quell_id): z for z in zeilen}
    kandidaten = []
    automatisch = []
    gesehen = set()
    for p in posten:
        art, ident = _quellen_mod.post_key(p)
        if art not in {"zahlung","zahlung_rest","zahlung_zuordnung","ausgabe_position"} or p.get("objektweiter_rest"):
            continue
        q = _quellen_mod.einzelpostenquelle(db, art, ident)
        z = mapping.get((art,ident))
        if not (wechsel or z or leistung_abweichend(db,kreis,q,abschnitte) or (p.get("jahreskorrektur_id") and zahlungswechsel(db,kreis,q,abschnitte))):
            continue
        gesehen.add((art,ident))
        # §11/Korrektur/Sonderzuordnung mit Wechsel bleibt ohne bestätigte
        # kombinierte Regel offen. Eine Quellenzuordnung hebt keine andere Sperre auf.
        if not z and ("teile" in p or "direkt" in p):
            # Bereits explizit zugeordnet (z. B. bestätigter Spiegelbezug).
            continue
        if p.get("offen") or p.get("korrekturbezug_id") or "teile" in p or "direkt" in p or (q and q.get("mehrdeutig")):
            fehler.append(_quellen_mod.grundsteuer_pruefhinweis(q)
                          or "Postenzurechnung: weitere offene Quellenprüfung oder komplexe Korrektur.")
            continue
        a = abschnittsvorschlag(q, abschnitte) if not p.get("jahreskorrektur_id") else None
        kandidaten.append({"quellart":art,"quell_id":ident,"datum":p["datum"],"betrag":_regeln_mod.euro(p["betrag_cent"]),
                           "kategorie":p.get("kategorie"),"einheit_id":p.get("einheit_id"),
                           "leistung_von":str(q["von"]) if q and q.get("von") else None,
                           "leistung_bis":str(q["bis"]) if q and q.get("bis") else None,
                           "abschnitt_vorschlag":str(a) if a else None,"zurechnung_id":z.id if z else None})
        if z:
            if not q or not _quellen_mod.quell_fk(z) or _fingerprint_mod.snapshot(q) != z.quelle_snapshot:
                p["offen"] = True
                fehler.append("Quelle der Postenzurechnung geändert oder gelöscht.")
                continue
            if not z.bestaetigt or z.art == "offen" or not z.begruendung.strip() or (z.dokument_id and not _quellen_mod.beleg_ok(db,z.dokument_id)):
                p["offen"] = True
                fehler.append("Einzelpostenzurechnung noch offen.")
                continue
            if z.art == "abschnitt":
                if a != z.abschnitt_beginn:
                    p["offen"] = True
                    fehler.append("Zahlung und Leistung nicht im gewählten Abschnitt.")
                else:
                    qs = next(qs for von,_,qs in abschnitte if von == a)
                    p["teile"] = verteilen(p["betrag_cent"], qs)
            else:
                pid = z.eigentuemer_id
                historisch = person_historisch(db,kreis,q,pid,jahr)
                if (pid not in personen and not historisch and not person_bei_zahlung(db,kreis,q,pid)) or (not historisch and not _quellen_mod.beleg_ok(db,z.dokument_id)):
                    p["offen"] = True
                    fehler.append("Person oder erforderlicher Beleg für Anspruchsübergang fehlt.")
                else:
                    personen.setdefault(pid,Fraction(0))
                    p["direkt"] = pid
            continue
        if a:
            automatisch.append((p,a,q))
        else:
            p["offen"] = True
            fehler.append("Zahlung/Leistung nicht im selben Abschnitt oder Leistungszeitraum fehlt: einzeln zuordnen.")
    for key in mapping.keys()-gesehen:
        fehler.append("Quelle einer aktiven Einzelpostenzurechnung fehlt oder gehört nicht mehr zum Kreisjahr.")
    automatisch.sort(key=lambda x:_quellen_mod.post_key(x[0]))
    kandidaten.sort(key=lambda x:(x["datum"],x["quellart"],x["quell_id"]))
    version = _fingerprint_mod._fingerprint(_kreis_mod.abschnitt_daten(abschnitte), [(_quellen_mod.post_key(p),_fingerprint_mod.snapshot(q),p["betrag_cent"]) for p,a,q in automatisch])
    bs = [b for b in daten[1] if b.aktiv]
    ok = len(bs) == 1 and bs[0].bestaetigt and bs[0].version == version
    for p,a,q in automatisch:
        if ok:
            p["teile"] = verteilen(p["betrag_cent"], next(qs for von,_,qs in abschnitte if von == a))
        else:
            p["offen"] = True
            fehler.append("Abschnittsvorschläge noch nicht gemeinsam bestätigt.")
    # Vorjahresberechtigte bei ausdrücklich geklärter Nachzahlung auch bei 0 zeigen.
    for z in zeilen:
        if z.art != "person" or not z.bestaetigt:
            continue
        q = _quellen_mod.einzelpostenquelle(db,z.quellart,_quellen_mod.quell_fk(z))
        if q and q.get("von") and q["von"].year < jahr:
            for b in db.query(SteuerBeteiligung).filter_by(kreis_id=kreis.id):
                if person_historisch(db,kreis,q,b.eigentuemer_id,jahr):
                    personen.setdefault(b.eigentuemer_id,Fraction(0))
    return {"posten":kandidaten,"version":version,"bestaetigt":ok,"anzahl_vorschlaege":len(automatisch)}
