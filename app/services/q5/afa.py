"""Gemeinsame und individuelle AfA, Ergänzung und Abgang."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction

from sqlalchemy.orm import Session

from app.models import Einheit, Erwerb
from app.models_extensions import EigentumsAnteil
from app.models_q5 import SteuerAfAAbgang, SteuerAfATranche, SteuerBeteiligung, SteuerKreisEinheit
from app.services import steuer

from . import kreis as _kreis_mod
from . import quellen as _quellen_mod
from . import regeln as _regeln_mod
from .regeln import afa_satz_vorschlag, verteilen


def _gemeinsame_afa(db: Session, links: list[SteuerKreisEinheit], kreis, jahr: int,
                    beteiligte: dict[int, Fraction]) -> tuple[list[dict], list[str]]:
    """Nur explizit bestätigter gemeinsamer Erwerb und vorhandene lineare Erwerbs-AfA."""
    fehler = []
    posten = []
    je_erwerb = defaultdict(list)
    for l in links:
        einheit = db.get(Einheit, l.einheit_id)
        if l.selbstgenutzt:
            fehler.append("Selbstgenutzte/nicht vermietete Einheit: AfA nicht zugeordnet.")
            continue
        if l.afa_status == "keine":
            # Explizite Bestätigung; vorhandene positive Erwerbsbasis darf nicht übergangen werden.
            if einheit.erwerb is not None and (steuer.bemessungsgrundlage(einheit.erwerb) is None
                    or einheit.erwerb.afa_satz is None or steuer.afa_je_jahr(einheit.erwerb, jahr).get(jahr, Decimal(0)) != 0):
                fehler.append(f"Einheit {l.einheit_id}: Null-AfA widerspricht dem Erwerb oder dessen Angaben sind unvollständig.")
            continue
        if l.afa_status != "gemeinsam" or einheit.erwerb_id is None:
            fehler.append(f"Einheit {l.einheit_id}: individuelle AfA wird noch nicht unterstützt; gemeinsamer Erwerb/AfA nicht bestätigt.")
            continue
        # Bei direkt gehaltenen Einheiten muss eine abweichende bekannte Erwerbshistorie
        # die gemeinsame AfA ausschließen. Bei Gesellschaften zählt der Gesellschaftserwerb.
        if kreis.rechtsform in {"alleineigentum", "bruchteil", "ehegatten_bruchteil", "erbengemeinschaft"}:
            ea = [a for a in db.query(EigentumsAnteil).filter_by(einheit_id=l.einheit_id) if _kreis_mod.aktiv(a, jahr)]
            if ea and ({a.eigentuemer_id: _kreis_mod.bruch(a) for a in ea} != beteiligte or
                       any(a.erwerb_id is not None and a.erwerb_id != einheit.erwerb_id for a in ea)):
                fehler.append(f"Einheit {l.einheit_id}: abweichende Erwerbs-/Eigentumshistorie; individuelle AfA wird noch nicht unterstützt.")
                continue
        je_erwerb[einheit.erwerb_id].append(einheit)
    for eid, einheiten in sorted(je_erwerb.items()):
        e = db.get(Erwerb, eid)
        ids = {u.id for u in einheiten}
        alle_ids = {u.id for u in e.einheiten}
        if steuer.bemessungsgrundlage(e) is None or e.afa_satz is None:
            v = afa_satz_vorschlag(e.baujahr, any(u.typ.lower() == "wohnung" for u in einheiten))
            fehler.append(f"Erwerb {eid}: AfA-Daten fehlen." + (f" Vorschlag: {v} %; am Erwerb prüfen und ausdrücklich bestätigen." if v is not None and e.afa_satz is None else ""))
            continue
        if e.afa_satz not in (Decimal("2"), Decimal("2.5"), Decimal("3")) or e.art == "sonstiges" or (e.art in ("erbschaft", "schenkung") and (not steuer.fortfuehrung(e) or e.vorgaenger_afa_bisher is None)):
            fehler.append(f"Erwerb {eid}: AfA-Sonderfall/Fortführung; individuelle AfA wird noch nicht unterstützt.")
            continue
        # Erwerbe über mehrere Kreise brauchen individuelle Basisprüfung; kein Objekt-AfA × Quote.
        if ids != alle_ids:
            fehler.append(f"Erwerb {eid}: Erwerb umfasst weitere Einheiten; gemeinsame AfA nicht eindeutig.")
            continue
        betrag = _regeln_mod.cent(steuer.afa_je_jahr(e, jahr).get(jahr, Decimal(0)))
        posten.append({"quelle": "erwerb", "quelle_id": eid, "art": "afa", "betrag_cent": betrag,
                       "einheit_id": None, "datum": str(e.afa_beginn or e.datum)})
    return posten, fehler


def afa_jahr(t, jahr, abgang=None):
    """Lineare Monatsregel, Restwertdeckel; bereits anteilige Basis."""
    basis = _regeln_mod.cent_quelle(t.basis)
    rest = basis - _regeln_mod.cent_quelle(t.bisherige_afa or 0)
    betrag = 0
    for j in range(t.beginn.year, jahr + 1):
        if t.ende and j > t.ende.year:
            break
        monate = 13 - t.beginn.month if j == t.beginn.year else 12
        if t.ende and j == t.ende.year and abgang is not None:
            # R 7.4 Abs. 8 EStR: zeitanteilige AfA bis zum Abgang.
            # Erwerbsmonat voll; Abgangsmonat nach bestätigter Einzelfallwahl.
            monate = max(0, t.ende.month - (t.beginn.month if j == t.beginn.year else 1) + (abgang == "einschliesslich"))
        gerundet = _regeln_mod.anteil_cent(basis, Fraction(t.satz) * monate / 1200)
        betrag = min(rest, gerundet)
        rest -= betrag
        if j == jahr:
            return betrag, rest
    return 0, rest


def afa_anwenden(db, kreis, jahr, links, personen, daten, posten, fehler):
    """Individuelle Reihen liefern Direktposten; Ergänzung wird erst nach gemeinsamer AfA berechnet."""

    tranchen = [t for t in daten[2] if t.aktiv]
    individuell = {t.einheit_id for t in tranchen if not t.ergaenzung}
    if individuell and kreis.rechtsform in _regeln_mod.DIREKT:
        # Im direkten Besitz keine Mischung mit der gemeinsamen AfA desselben Kreises.
        if any((l.einheit_id in individuell and l.afa_status != "ungeklaert") or (l.einheit_id not in individuell and l.afa_status != "keine") for l in links):
            fehler.append("Individuelle AfA: je Einheit Tranchen oder ausdrücklich bestätigte Null-AfA; keine gemeinsame AfA.")
        gemeinsame_links = [l for l in links if l.einheit_id not in individuell and l.afa_status == "keine"]
    else:
        gemeinsame_links = links
    afa, offen = _gemeinsame_afa(db, gemeinsame_links, kreis, jahr, personen)
    posten.extend(afa)
    fehler.extend(offen)
    linkmap = {l.einheit_id: l for l in links}
    for uid in individuell:
        if {t.eigentuemer_id for t in tranchen if t.einheit_id == uid and not t.ergaenzung} != set(personen):
            fehler.append(f"Einheit {uid}: individuelle AfA nicht für alle Beteiligten geklärt.")
    # Überprüfen über alle aktiven entgeltlichen Reihen, nicht nur das aktuelle Jahr.
    erwerbe = {t.erwerb_id for t in tranchen if t.erwerb_id and t.art == "entgeltlich" and not t.ergaenzung}
    for eid in erwerbe:
        er = db.get(Erwerb, eid)
        basis = steuer.bemessungsgrundlage(er) if er else None
        alle = db.query(SteuerAfATranche).filter_by(erwerb_id=eid, art="entgeltlich", aktiv=True, ergaenzung=False).all()
        if basis is None or sum(_regeln_mod.cent_quelle(t.basis) for t in alle) > _regeln_mod.cent_quelle(basis):
            fehler.append(f"Erwerb {eid}: Summe der individuellen Basen überschreitet die Erwerbsbasis oder Basis fehlt.")
    ergaenzungen = []
    for t in tranchen:
        link = linkmap.get(t.einheit_id)
        if not link or link.selbstgenutzt or t.eigentuemer_id not in personen or not t.bestaetigt or not _quellen_mod.beleg_ok(db, t.dokument_id):
            fehler.append("AfA-Tranche nicht bestätigt, Beleg oder Zuordnung fehlt.")
            continue
        if kreis.rechtsform in _regeln_mod.DIREKT:
            bs = [b for b in db.query(SteuerBeteiligung).filter_by(kreis_id=kreis.id,eigentuemer_id=t.eigentuemer_id) if _kreis_mod.aktiv(b,jahr)]
            if any(not _kreis_mod.ganzjaehrig(b,jahr) for b in bs):
                if len(bs)!=1 or (bs[0].gueltig_ab.year == jahr and bs[0].gueltig_ab != date(jahr,1,1) and t.beginn != bs[0].gueltig_ab) or (bs[0].gueltig_bis and bs[0].gueltig_bis.year == jahr and bs[0].gueltig_bis != date(jahr,12,31) and t.ende != bs[0].gueltig_bis + timedelta(days=1)):
                    fehler.append("AfA-Tranchenbeginn/-abgang stimmt nicht mit Beteiligungsabschnitt überein.")
                    continue
        abgang = abgang_wahl(db,t) if t.ende else None
        if t.ende and t.ende.year == jahr and abgang is None:
            fehler.append("Abgangsmonat prüfen und ausdrücklich bestätigen.")
            continue
        if t.ergaenzung != (kreis.rechtsform in _regeln_mod.GESELLSCHAFTEN):
            fehler.append("AfA-Tranche passt nicht zur Rechtsform bzw. zum Ergänzungsbereich.")
            continue
        if t.gruppe:
            gruppe = [x for x in tranchen if x.eigentuemer_id == t.eigentuemer_id and x.einheit_id == t.einheit_id and x.gruppe == t.gruppe]
            if len(gruppe) != 2 or {x.art for x in gruppe} != {"entgeltlich", "fortgefuehrt"} or len({x.beginn for x in gruppe}) != 1 or len({x.ende for x in gruppe}) != 1:
                fehler.append("Teilentgeltliche Übertragung benötigt zwei bestätigte Tranchen derselben Gruppe.")
        c, rest = afa_jahr(t, jahr, abgang)
        if t.ergaenzung:
            if link.afa_status != "gemeinsam" or not afa:
                fehler.append("Ergänzung benötigt eine bestätigte gemeinsame AfA.")
                continue
            ergaenzungen.append((t, c, rest))
        else:
            posten.append(_quellen_mod._posten("afa_tranche", t.id, "afa_individuell", c, t.beginn, t.eigentuemer_id, einheit_id=t.einheit_id, restwert_cent=rest))
    # 2a-AfA-Posten umfassen ganze Erwerbe. Für den Ergänzungsbereich darf nur
    # der zugehörige, eindeutig einer Einheit zurechenbare Erwerb korrigiert werden.
    return ergaenzungen


def ergaenzung_anwenden(db, ergaenzungen, posten, quoten, fehler):
    gruppen = defaultdict(list)
    for t, c, rest in ergaenzungen:
        u = db.get(Einheit, t.einheit_id)
        gruppen[(t.eigentuemer_id, u.erwerb_id, u.id)].append((t, c, rest))
    for (pid, eid, uid), ts in gruppen.items():
        er = db.get(Erwerb, eid) if eid else None
        gemeinsame = [p for p in posten if p["quelle"] == "erwerb" and p["quelle_id"] == eid]
        if er is None or len(er.einheiten) != 1 or len(gemeinsame) != 1 or pid not in quoten:
            fehler.append("Ergänzungs-AfA über mehrere Einheiten/unklare Erwerbs-AfA nicht eindeutig; bitte prüfen.")
            continue
        gemeinsamer_anteil = verteilen(gemeinsame[0]["betrag_cent"], {i:q for i,q in quoten.items() if q>0}).get(pid,0)
        t = ts[0][0]
        delta = sum(c for _, c, _ in ts) - gemeinsamer_anteil
        # Positiver Korrekturbetrag ist Mehr-AfA und wird vom Ergebnis abgezogen.
        posten.append(_quellen_mod._posten("afa_ergaenzung", t.id, "ergaenzung", delta, t.beginn, pid, einheit_id=uid))


def tranchen_vorschlaege(db, kreis, jahr):

    result = []
    ls, ps = _kreis_mod.scope(db, kreis.id, jahr)
    if kreis.rechtsform not in _regeln_mod.DIREKT:
        return result
    for l in ls:
        if l.selbstgenutzt:
            continue
        u = db.get(Einheit, l.einheit_id)
        for p in ps:
            eigentum = [a for a in db.query(EigentumsAnteil).filter_by(einheit_id=u.id, eigentuemer_id=p.eigentuemer_id) if _kreis_mod.aktiv(a, jahr)]
            if len(eigentum) != 1 or not eigentum[0].erwerb_id:
                continue
            a = eigentum[0]
            e = db.get(Erwerb, a.erwerb_id)
            if e is None or len(e.einheiten) != 1:
                continue
            basis = steuer.bemessungsgrundlage(e)
            satz = e.afa_satz or afa_satz_vorschlag(e.baujahr, u.typ.lower() == "wohnung")
            if basis is None or satz not in (Decimal("2"), Decimal("2.5"), Decimal("3")):
                continue
            fort = steuer.fortfuehrung(e)
            if e.art not in {"kauf", "neubau", "erbschaft", "schenkung"} or (e.art in {"erbschaft", "schenkung"} and (not fort or e.vorgaenger_afa_bisher is None)):
                continue
            f = _kreis_mod.bruch(a)
            result.append({"einheit_id": u.id, "eigentuemer_id": p.eigentuemer_id, "erwerb_id": e.id,
                           "art": "fortgefuehrt" if fort else "entgeltlich", "basis": _regeln_mod.euro(_regeln_mod.anteil_cent(_regeln_mod.cent_quelle(basis), f)),
                           "satz": str(satz), "beginn": str(e.afa_beginn or e.datum),
                           "bisherige_afa": _regeln_mod.euro(_regeln_mod.anteil_cent(_regeln_mod.cent_quelle(e.vorgaenger_afa_bisher), f)) if fort else None,
                           "bestaetigt": False})
    return result


def abgang_wahl(db,t):
    if not t.ende:
        return None
    zeilen = db.query(SteuerAfAAbgang).filter_by(tranche_id=t.id,aktiv=True).all()
    if len(zeilen) != 1:
        return None
    z = zeilen[0]
    if z.ende != t.ende or not z.bestaetigt or not z.begruendung.strip() or (z.dokument_id and not _quellen_mod.beleg_ok(db,z.dokument_id)):
        return None
    if t.ende.day == 1 and z.wahl != "ausschliesslich":
        return None
    return z.wahl
