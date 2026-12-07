"""Sonderposten, Jahreskorrekturen, Spiegelbezüge und Abschlüsse."""
from __future__ import annotations

import json
from collections import defaultdict
from fractions import Fraction

from app.models import Zahlung
from app.models_q5 import (
    SteuerBeteiligung,
    SteuerErhaltungsverteilung,
    SteuerJahresabschluss,
    SteuerKorrekturbezug,
    SteuerSonderzuordnung,
)

from . import fingerprint as _fingerprint_mod
from . import kreis as _kreis_mod
from . import quellen as _quellen_mod
from . import regeln as _regeln_mod
from . import zurechnung as _zurechnung_mod
from .regeln import verteilen


WECHSEL = "Korrektur für ausgeschiedenen Beteiligten wird noch nicht unterstützt."


ZINSHINWEIS = ("BFH IX R 2/24 bzw. IX R 3/24 (03.12.2024): Zinsen auf einen unentgeltlich "
               "übertragenen Anteil sind nicht abziehbar; Verwendung und wirtschaftliche Belastung prüfen.")


def sonderposten_anwenden(db, kreis, jahr, posten, daten, personen, objekte, verfahren, fehler, hinweise, korrekturmapping=None):
    korrekturmapping = korrekturmapping or {}
    sonder, zuordnungen, _, _ = daten
    for p in sonder:
        if not p.aktiv:
            continue
        if p.eigentuemer_id not in personen or not p.bestaetigt or not _quellen_mod.beleg_ok(db, p.dokument_id) or (verfahren and verfahren.status == "einzel"):
            fehler.append("Sonderposten nicht vollständig bestätigt oder Beteiligter/Beleg fehlt.")
            continue
        if p.rolle == "sonderwerbungskosten" and not _quellen_mod.abziehbar(p.kategorie):
            fehler.append("Sonderwerbungskosten sind nicht abziehbar.")
            continue
        if p.betrag < 0 and ("sonderposten", p.id) not in korrekturmapping:
            fehler.append("Negativer Sonderposten ohne bestätigten Korrekturbezug.")
            continue
        if _quellen_mod.dublette(db, p, objekte) and not p.keine_dublette:
            fehler.append("Mögliche Dublette beim Sonderposten; ausdrücklich prüfen.")
            continue
        if p.rolle == "sonderwerbungskosten" and p.kategorie == "schuldzinsen":
            hinweise.append(ZINSHINWEIS)
        posten.append(_quellen_mod._posten("sonderposten", p.id, p.rolle, _regeln_mod.cent_quelle(p.betrag), p.datum, p.eigentuemer_id, p.kategorie))
    for z in zuordnungen:
        if not z.aktiv:
            continue
        q = _quellen_mod.buchungsquelle(db, z.quellart, _quellen_mod.quell_id(z))
        if q is None or _fingerprint_mod.snapshot(q) != z.quelle_snapshot:
            fehler.append("Quelle geändert oder gelöscht; Sonderzuordnung erneut prüfen und bestätigen.")
            if q is not None:
                keys = {(a, i) for a, i, *_ in q.get("teile", [])} if z.quellart == "zahlung" else {("ausgabe_position", z.quell_id)}
                for p in posten:
                    if (p["quelle"], p["quelle_id"]) in keys:
                        p["offen"] = True
            continue
        if _quellen_mod.steuerjahr(db, z.quellart, z.quell_id, q) != jahr:
            fehler.append("Sonderzuordnung im falschen Steuerjahr; § 11-Korrektur prüfen.")
            continue
        if z.eigentuemer_id not in personen or not z.bestaetigt or not _quellen_mod.beleg_ok(db, z.dokument_id) or (verfahren and verfahren.status == "einzel"):
            fehler.append("Sonderzuordnung nicht vollständig bestätigt oder Beteiligter/Beleg fehlt.")
            continue
        if z.rolle == "sonderwerbungskosten" and (not q["abziehbar"] or not q["nachweis"]):
            fehler.append("Sonderzuordnung nicht abziehbar oder Zinsnachweis fehlt.")
            continue
        if z.quellart == "ausgabe_position":
            treffer = [p for p in posten if p["quelle"] == "ausgabe_position" and p["quelle_id"] == z.quell_id and not p.get("objektweiter_rest")]
        else:
            keys = {(a, i) for a, i, *_ in q["teile"]}
            treffer = [p for p in posten if (p["quelle"], p["quelle_id"]) in keys]
        c = _regeln_mod.cent_quelle(z.betrag)
        gesamt = sum(p["betrag_cent"] for p in treffer)
        if not treffer or any(p.get("offen") for p in treffer) or not gesamt or c * gesamt <= 0 or abs(c) > abs(gesamt):
            fehler.append("Sonderzuordnung überschreitet den verfügbaren Kreisanteil oder betrifft eine offene Quelle.")
            continue
        # Eine Zahlung kann Miete und Umlagen enthalten. Anteilig aus den vorhandenen
        # Teilpositionen entfernen, ohne eine zweite Einnahme zu erzeugen.
        if any(p["betrag_cent"] * gesamt < 0 for p in treffer):
            fehler.append("Gemischte Vorzeichen einer Zahlung; diese Korrektur wird noch nicht unterstützt.")
            continue
        treffer.sort(key=lambda p: (p["quelle"], p["quelle_id"]))
        teile = verteilen(c, {i: Fraction(p["betrag_cent"], gesamt) for i, p in enumerate(treffer) if p["betrag_cent"]})
        for i, p in enumerate(treffer):
            p["betrag_cent"] -= teile.get(i, 0)
        posten.append(_quellen_mod._posten("sonderzuordnung", z.id, z.rolle, c, q["datum"], z.eigentuemer_id, q["kategorie"], q["einheit_id"],
                              originalquelle=z.quellart, original_id=z.quell_id))
        if z.rolle == "sonderwerbungskosten" and q["kategorie"] == "schuldzinsen":
            hinweise.append(ZINSHINWEIS)


def jahresmapping(db, kreis, daten, fehler):
    result = {}
    for z in daten:
        if not z.aktiv:
            continue
        q = _quellen_mod.jahreskorrekturquelle(db, z.quellart, _quellen_mod.fk_id(z))
        if not _quellen_mod.jahreskorrektur_snapshot_passt(z, q):
            fehler.append("Quelle geändert oder gelöscht; § 11-Jahreskorrektur erneut prüfen.")
            continue
        if not z.bestaetigt or _quellen_mod.jahresfehler(q, z.zieljahr, z.faellig_am, z.regelmaessig_bestaetigt) or (z.dokument_id and not _quellen_mod.beleg_ok(db, z.dokument_id)):
            fehler.append("§ 11-Jahreskorrektur nicht vollständig bestätigt.")
            continue
        if z.quellart == "ausgabe_position" and db.query(SteuerErhaltungsverteilung).filter_by(ausgabe_position_id=z.quell_id, aktiv=True).first():
            fehler.append("§ 11 und § 82b derselben Quelle nicht gleichzeitig auswertbar.")
            continue
        scopes = [_zurechnung_mod.verteilungs_scope(db, q, j) for j in (z.zahlungsjahr, z.zieljahr)]
        if not scopes[0] or _fingerprint_mod.snapshot(scopes[0]) != _fingerprint_mod.snapshot(scopes[1]):
            # Steuerjahr und Person getrennt bestimmen: nur bei eindeutig
            # unverändertem Einheitskreis in beiden Jahren. Die direkte
            # Einzelpostenzurechnung klärt anschließend die betroffene Person.
            links = [[l for l in _kreis_mod.kreis_einheiten(db,j) if l.einheit_id == q.get("einheit_id")] for j in (z.zahlungsjahr,z.zieljahr)]
            if kreis.rechtsform not in _regeln_mod.DIREKT or q.get("einheit_id") is None or any(len(ls)!=1 or ls[0].kreis_id!=kreis.id or ls[0].selbstgenutzt or not _kreis_mod.ganzjaehrig(ls[0],j) for ls,j in zip(links,(z.zahlungsjahr,z.zieljahr))):
                fehler.append("§ 11: Kreis- oder Kostenschlüsselwechsel nicht eindeutig; bitte einzeln fachlich klären.")
                continue
            if not q.get("von") and z.quellart == "zahlung" and not q.get("faelligkeiten"):
                fehler.append("§ 11 bei Beteiligtenwechsel: Leistungszeitraum nicht eindeutig.")
                continue
        if db.query(SteuerSonderzuordnung).filter(SteuerSonderzuordnung.quellart == z.quellart, SteuerSonderzuordnung.quell_id == z.quell_id,
                SteuerSonderzuordnung.aktiv.is_(True), SteuerSonderzuordnung.jahr != z.zieljahr).first():
            fehler.append("Sonderzuordnung gehört in das bestätigte Zieljahr der § 11-Korrektur.")
            continue
        result[(z.quellart, z.quell_id)] = z
    return result


def original(db, abschluss_id, art, ident):
    a = db.get(SteuerJahresabschluss, abschluss_id) if abschluss_id else None
    if not a:
        return None, []
    rows = json.loads(a.daten)["pruefliste"]
    # Zahlung ist die typisierte Quelle, auch bei mehreren Forderungsanteilen.
    if art == "zahlung":
        rows = [p for p in rows if p.get("zahlung_id") == ident or
                (p["quelle"] in {"zahlung", "zahlung_rest"} and p["quelle_id"] == ident) or
                (p.get("originalquelle") == art and p.get("original_id") == ident)]
    else:
        rows = [p for p in rows if (p["quelle"] == art and p["quelle_id"] == ident) or
                (p.get("originalquelle") == art and p.get("original_id") == ident)]
    return a, [p for p in rows if not p.get("objektweiter_rest") and _regeln_mod.cent_quelle(p["betrag"]) != 0]


def originalteile(rows):
    teile = defaultdict(int)
    for p in rows:
        for z in p["zuordnungen"]:
            teile[z["eigentuemer_id"]] += _regeln_mod.cent_quelle(z["betrag"])
    return dict(teile)


def korrekturfehler(db, z, q, ignorieren=None):
    if not q or q["betrag"] >= 0 or not q["datum"] or q["datum"].year != z.jahr or q.get("mehrdeutig") or q.get("jahreswechsel") or not q.get("nachweis", True):
        return "Nur eindeutige negative Quellen im Zahlungsjahr mit tatsächlichem Nachweis."
    if z.quellart == "zahlung" and (q["kategorie"] not in {"miete", "sonstiges"} or sum(x[-1] for x in q["teile"]) != q["betrag"] or any(x[-1] > 0 for x in q["teile"])):
        return "Negative Zahlung muss eindeutig und ohne gemischte Vorzeichen aufgeteilt sein."
    if z.quellart != "sonderposten":
        if _zurechnung_mod.kreisanteil(db, q, z.kreis_id, z.jahr) != q["betrag"]:
            return "Korrektur einer Quelle über mehrere Kreise nicht eindeutig; bitte prüfen."
        if _quellen_mod.jahreskorrekturzeile(db, z.quellart, z.quell_id) or db.query(SteuerSonderzuordnung).filter_by(quellart=z.quellart, quell_id=z.quell_id, aktiv=True).first():
            return "Korrekturbezug nicht mit § 11 oder Sonderzuordnung derselben Quelle kombinierbar."
    elif q["kreis_id"] != z.kreis_id:
        return "Sonderposten gehört nicht zum Kreis."
    if z.verteilung == "aktuell":
        return None if z.quellart != "sonderposten" else "Negative Sonderposten nur mit Originalbezug."
    a, rows = original(db, z.original_abschluss_id, z.original_quelle, z.original_quelle_id)
    if not a or a.kreis_id != z.kreis_id or a.jahr > z.jahr or not rows or z.original_quelle != z.quellart:
        return "Originalquelle nicht im bestätigten Abschluss desselben Kreises vorhanden."
    if any(_regeln_mod.cent_quelle(p["betrag"]) <= 0 or p.get("kategorie") != q["kategorie"] for p in rows if z.quellart != "zahlung"):
        return "Originalbetrag oder Kategorie passt nicht zur negativen Quelle."
    if z.quellart == "zahlung" and any(p["art"] != "einnahmen" for p in rows):
        return "Original enthält Sonderzuordnungen; Korrektur dieser Kombination nicht freigegeben."
    if len({p["art"] for p in rows}) != 1:
        return "Original umfasst unterschiedliche Ergebnisarten; Korrektur nicht eindeutig."
    if z.quellart == "ausgabe_position":
        erwartet = "werbungskosten" if q["abziehbar"] else "nicht_abziehbar"
        if rows[0]["art"] != erwartet:
            return "Original enthält Sonderzuordnungen oder abweichende Abziehbarkeit."
    if z.quellart == "sonderposten":
        if rows[0]["art"] != ("sondereinnahmen" if q["rolle"] == "sondereinnahme" else q["rolle"]):
            return "Sonderpostenrolle passt nicht zum Original."
        if set(originalteile(rows)) != {q["eigentuemer_id"]}:
            return "Negative Sonderposten nur zur Erstattung derselben Person."
    teile = originalteile(rows)
    if not teile or None in teile or any(c <= 0 for c in teile.values()):
        return "Originalzuordnung nicht vollständig positiv."
    total = sum(teile.values())
    bisher = 0
    for k in db.query(SteuerKorrekturbezug).filter_by(original_quelle=z.original_quelle, original_quelle_id=z.original_quelle_id, aktiv=True):
        if k.id == ignorieren:
            continue
        alt = db.get(SteuerJahresabschluss, k.original_abschluss_id)
        if alt and alt.kreis_id == a.kreis_id and alt.jahr == a.jahr:
            bisher += abs(json.loads(k.quelle_snapshot)["betrag"])
    if abs(q["betrag"]) + bisher > total:
        return "Korrekturbeträge überschreiten den bestätigten Originalbetrag."
    # Mehrere Teilstornos können durch unabhängige Rundung trotz vollständiger
    # Rückzahlung einen Personencent offenlassen. Keine unfreigegebene Rundungskorrektur.
    if bisher and abs(q["betrag"]) + bisher == total:
        quoten = {pid: Fraction(w, total) for pid, w in teile.items()}
        summen = verteilen(q["betrag"], quoten)
        for k in db.query(SteuerKorrekturbezug).filter_by(original_quelle=z.original_quelle, original_quelle_id=z.original_quelle_id, aktiv=True):
            if k.id == ignorieren:
                continue
            alt = db.get(SteuerJahresabschluss, k.original_abschluss_id)
            if alt and alt.kreis_id == a.kreis_id and alt.jahr == a.jahr:
                if alt.version != a.version:
                    return "Mehrere Korrekturen zu unterschiedlichen Abschlussversionen: bitte prüfen."
                for pid, c in verteilen(json.loads(k.quelle_snapshot)["betrag"], quoten).items():
                    summen[pid] = summen.get(pid, 0) + c
        if any(summen[pid] != -w for pid, w in teile.items()):
            return "Mehrere Teilstornos ergeben einen personenspezifischen Centrest; Rundungsregel nicht freigegeben."
    return None


def korrekturmapping(db, daten, personen, fehler):
    result = {}
    for z in daten:
        if not z.aktiv:
            continue
        q = _quellen_mod.jahreskorrekturquelle(db, z.quellart, _quellen_mod.fk_id(z))
        if not q or _fingerprint_mod.snapshot(q) != z.quelle_snapshot:
            fehler.append("Quelle geändert oder gelöscht; Korrekturbezug erneut prüfen.")
            continue
        problem = korrekturfehler(db, z, q, z.id)
        if not z.bestaetigt or problem:
            fehler.append(problem or "Korrekturbezug nicht bestätigt.")
            continue
        if z.verteilung == "spiegeln":
            _, rows = original(db, z.original_abschluss_id, z.original_quelle, z.original_quelle_id)
            fehlend = set(originalteile(rows)) - set(personen)
            if fehlend:
                ab = db.get(SteuerJahresabschluss,z.original_abschluss_id)
                historisch = {b.eigentuemer_id for b in db.query(SteuerBeteiligung).filter_by(kreis_id=z.kreis_id) if _kreis_mod.aktiv(b,ab.jahr)} if ab else set()
                if not fehlend <= historisch:
                    fehler.append("Korrektur für ausgeschiedenen Beteiligten ohne eindeutige historische Zugehörigkeit.")
                    continue
                for pid in fehlend:
                    personen[pid] = Fraction(0)
        result[(z.quellart, z.quell_id)] = z
    return result


def korrekturen_anwenden(db, posten, mapping, fehler):
    for key, z in mapping.items():
        treffer = [p for p in posten if _quellen_mod.quellart_id(p, db) == key and not p.get("objektweiter_rest")]
        if not treffer or any(p.get("offen") or p["betrag_cent"] > 0 for p in treffer):
            fehler.append("Korrekturquelle nicht eindeutig verfügbar.")
            continue
        c = sum(p["betrag_cent"] for p in treffer)
        if c != json.loads(z.quelle_snapshot)["betrag"]:
            fehler.append("Korrekturquelle nicht vollständig verfügbar.")
            continue
        if z.verteilung == "aktuell":
            continue
        _, rows = original(db, z.original_abschluss_id, z.original_quelle, z.original_quelle_id)
        teile = originalteile(rows)
        q = {pid: Fraction(w, sum(teile.values())) for pid, w in teile.items()}
        # Originalbeträge spiegeln; bei Teilkorrektur Rundung nach dem größten Rest mit Originalquoten.
        p = dict(treffer[0], betrag_cent=c, teile=verteilen(c, q), korrekturbezug_id=z.id)
        p.pop("direkt", None)
        p["originalquelle"], p["original_id"] = z.original_quelle, z.original_quelle_id
        for alt in treffer:
            posten.remove(alt)
        posten.append(p)


def abschluss_speichern(db, a, jetzt):
    for z in db.query(SteuerJahresabschluss).filter_by(kreis_id=a["kreis_id"], jahr=a["jahr"], ersetzt_am=None):
        z.ersetzt_am = jetzt
    # Nur die bestätigte, fertige Auswertung ablegen; nie später ändern.
    daten = {k: a[k] for k in ("pruefliste", "gemeinsam", "beteiligte", "hinweise", "ergebnis", "methode", "status", "verfahren")}
    db.add(SteuerJahresabschluss(kreis_id=a["kreis_id"], jahr=a["jahr"], version=a["version"],
                               bestaetigt_am=jetzt, daten=_fingerprint_mod.snapshot(daten)))
    db.flush()


def abweichungen(db, kreis_id, jahr, version, liste):
    alt = db.query(SteuerJahresabschluss).filter_by(kreis_id=kreis_id, jahr=jahr).order_by(SteuerJahresabschluss.id.desc()).first()
    if not alt or alt.version == version:
        return []
    def mappe(rows):
        m = defaultdict(int)
        for p in rows:
            if p.get("objektweiter_rest"):
                continue
            for z in p["zuordnungen"]:
                k = (p["quelle"], p["quelle_id"], p["art"], z["eigentuemer_id"])
                m[k] += _regeln_mod.cent_quelle(z["betrag"])
        return m
    vorher, aktuell = mappe(json.loads(alt.daten)["pruefliste"]), mappe(liste)
    return [{"quelle": k[0], "quelle_id": k[1], "art": k[2], "eigentuemer_id": k[3],
             "bestaetigt": _regeln_mod.euro(vorher[k]), "aktuell": _regeln_mod.euro(aktuell[k]), "differenz": _regeln_mod.euro(aktuell[k] - vorher[k])}
            for k in sorted(vorher.keys() | aktuell.keys(), key=lambda k: (k[0], k[1], k[2], k[3] is None, k[3] or 0)) if vorher[k] != aktuell[k]]
