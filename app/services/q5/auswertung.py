"""Einzige steuerliche Auswertung je Zurechnungskreis."""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from fractions import Fraction

from sqlalchemy.orm import Session

from app.models import Ausgabe, Darlehen, EigeneKategorie, Einheit, Immobilie, Mietvertrag, ZahlungZuordnung
from app.models_extensions import DarlehensZahlung, Dokument, Eigentuemer, EigentumsAnteil
from app.models_q5 import (
    SteuerBeteiligung,
    SteuerJahresabschluss,
    SteuerJahresbestaetigung,
    SteuerObjektkostenschluessel,
    SteuerVerfahren,
    SteuerVerteilquote,
    SteuerVerteilregel,
    SteuerZurechnungskreis,
)
from app.services import ausgabe_zahlungen, finanzierung, steuer

from . import afa as _afa_mod
from . import daten as _daten_mod
from . import erhaltung as _erhaltung_mod
from . import fingerprint as _fingerprint_mod
from . import korrekturen as _korrekturen_mod
from . import kreis as _kreis_mod
from . import quellen as _quellen_mod
from . import regeln as _regeln_mod
from . import zurechnung as _zurechnung_mod
from .regeln import HINWEIS, SPERRE, deckt, ueberschneidet, verteilen
from .typen import Posten


def auswertung(db: Session, kreis: SteuerZurechnungskreis, jahr: int) -> dict:
    """Einzige Berechnung; Ergebnisfelder bei Sperren null.

    1. Kreis, Verfahren, Beteiligte, Zeitabschnitte und Verteilregel prüfen.
    2. Tatsächliche Quellen einschließlich §11 und Korrekturbezügen sammeln;
       ungeklärte Einheiten, Zeiträume, Selbstnutzung und Zinsen bleiben offen.
    3. Objektkosten, §82b, Sonderposten und Spiegelkorrekturen verarbeiten.
    4. AfA und Ergänzung, danach Einzelpostenzurechnung und Jahrespool.
       Unbestätigte Zuordnung oder fehlende Daten verhindern fertige Ergebnisse.
    5. Centbeträge verteilen und Prüfliste aufbauen (offene Posten unbestimmt).
    6. Fingerabdruck, Abweichungen und Jahresbestätigung prüfen.
    7. Nur vollständige bestätigte Ergebnisse aggregieren; Pooldelta ausweisen.
    """
    hinweise = [HINWEIS]
    fehler = []
    result = {"kreis_id": kreis.id, "jahr": jahr, "methode": "steuerlich_zugeordnet",
              "status": "ungeklaert", "hinweise": hinweise, "verfahren": None,
              "version": None, "bestaetigt_am": None, "bestaetigbar": False,
              "pruefliste": [], "beteiligte": [], "gemeinsam": None, "ergebnis": None, "abweichungen": []}
    if _kreis_mod.gesperrt(kreis, jahr):
        result["status"] = "nicht_unterstuetzt"
        hinweise.append(SPERRE)
        return result
    if not kreis.auswertbar or not _kreis_mod.aktiv(kreis, jahr):
        if _erhaltung_mod.historischer_82b_fall(db, kreis, jahr):
            result["status"] = "unvollstaendig"
            hinweise.append(_erhaltung_mod.RESTHINWEIS)
        else:
            hinweise.append("Rechtsform und steuerliche Auswertbarkeit sind nicht bestätigt.")
        return result
    alle_links = _kreis_mod.kreis_einheiten(db, jahr)
    links = [x for x in alle_links if x.kreis_id == kreis.id]
    # Hinweis: bezahlte Finanzierungs-/Sofortpositionen eines Erwerbs sind in der
    # Aufstellung je Objekt (Anlage V) enthalten, in der Zuordnung je Beteiligtem noch nicht.
    _ids = {l.einheit_id for l in links}
    if _ids:
        from app.models import Erwerb

        von_j, bis_j = date(jahr, 1, 1), date(jahr, 12, 31)
        for e in db.query(Erwerb).all():
            if not any(x.erwerb_id == e.id for x in db.query(Einheit).filter(Einheit.id.in_(_ids))):
                continue
            if any(p.traeger == "kaeufer" and p.steuer in ("finanzierung", "sofort") and p.bezahlt_am
                   and von_j <= p.bezahlt_am <= bis_j for p in e.nebenkosten_positionen):
                hinweise.append("Bezahlte Finanzierungs- und sofort abziehbare Erwerbsnebenkosten sind in der Aufstellung je "
                                "Objekt (Anlage V) enthalten, hier noch nicht.")
                break
    personen = [x for x in db.query(SteuerBeteiligung).filter_by(kreis_id=kreis.id).order_by(SteuerBeteiligung.id) if _kreis_mod.aktiv(x, jahr)]
    verfahren = _kreis_mod.jahreszeile(db, SteuerVerfahren, kreis.id, jahr)
    regel = _kreis_mod.jahreszeile(db, SteuerVerteilregel, kreis.id, jahr)
    result["verfahren"] = verfahren.status if verfahren else "ungeklaert"
    if kreis.rechtsform == "vv_kg" and not (verfahren and verfahren.kg_verlustbeschraenkung_nicht_relevant):
        result["status"] = "nicht_unterstuetzt"
        hinweise.append("Bei der KG muss die Nichtrelevanz der §§ 15a/15b EStG bestätigt werden.")
        return result
    if kreis.dokument_id is not None:
        beleg = db.get(Dokument, kreis.dokument_id)
        if beleg is None or beleg.geloescht_am is not None:
            fehler.append("Beleg des Zurechnungskreises nicht mehr verfügbar.")
    if not verfahren or verfahren.status == "ungeklaert":
        fehler.append("Feststellungsverfahren nicht geklärt.")
    if verfahren and verfahren.status == "entbehrlich_bestaetigt" and not (verfahren.begruendung or "").strip():
        fehler.append("Begründung für den Verzicht auf Feststellung fehlt.")
    if any(p.beschraenkt_steuerpflichtig for p in personen):
        hinweise.append("Beschränkt steuerpflichtige Beteiligte: Verfahren nach § 180 Abs. 3 Satz 1 Nr. 1 AO und ESt 1 C prüfen lassen.")
    if not links or not personen:
        fehler.append("Einheiten oder Beteiligte fehlen.")
    wechsel = (not _kreis_mod.ganzjaehrig(kreis, jahr) or any(not _kreis_mod.ganzjaehrig(x, jahr) for x in [*links, *personen])
               or len({x.einheit_id for x in links}) != len(links)
               or len({p.eigentuemer_id for p in personen}) != len(personen))
    # Auch eine bekannte abweichende Eigentumshistorie darf nicht durch eine statische
    # Eingabe als ganzjährig konstante Beteiligung erscheinen.
    ids = {l.einheit_id for l in links}
    eigentum = [a for a in db.query(EigentumsAnteil).filter(EigentumsAnteil.einheit_id.in_(ids)) if _kreis_mod.aktiv(a, jahr)]
    if any(not _kreis_mod.ganzjaehrig(a, jahr) for a in eigentum):
        wechsel = True
    abschnitte = _kreis_mod.abschnitte(kreis, personen, jahr)
    result["abschnitte"] = _kreis_mod.abschnitt_daten(abschnitte)
    # Kreis-/Einheitswechsel über mehrere Kreise bleiben ohne eindeutigen Scope offen.
    kreis_ab, kreis_bis = max(kreis.gueltig_ab, date(jahr,1,1)), min(kreis.gueltig_bis or date(jahr,12,31), date(jahr,12,31))
    kreiswechsel_ids = {x.einheit_id for x in alle_links if x.kreis_id != kreis.id and x.einheit_id in ids}
    if len({x.einheit_id for x in links}) != len(links) or any(not deckt(x.gueltig_ab,x.gueltig_bis,kreis_ab,kreis_bis) for x in links):
        fehler.append("Einheitswechsel innerhalb des Kreises nicht eindeutig; bitte prüfen.")
    if any(sum(qs.values(), Fraction(0)) != 1 for _,_,qs in abschnitte) and wechsel:
        fehler.append("Beteiligungsanteile in mindestens einem Abschnitt nicht vollständig.")
    if wechsel and not abschnitte:
        fehler.append("Wechsel im Jahr: keine Beteiligungsabschnitte.")
    if wechsel and kreis.rechtsform in _regeln_mod.DIREKT:
        # Eine bekannte abweichende Eigentumshistorie darf nicht durch
        # statische Beteiligungen übergangen werden.
        for von,bis,qs in abschnitte:
            for l in links:
                ea = [a for a in eigentum if a.einheit_id == l.einheit_id and ueberschneidet(a.gueltig_ab,a.gueltig_bis,von,bis)]
                if ea and (any(not deckt(a.gueltig_ab,a.gueltig_bis,von,bis) for a in ea) or {a.eigentuemer_id:_kreis_mod.bruch(a) for a in ea} != qs):
                    fehler.append("Eigentumshistorie und steuerliche Abschnitte weichen ab; bitte prüfen.")
    beteiligte = {p.eigentuemer_id: _kreis_mod.bruch(p) for p in personen}
    daten_2b = _daten_mod.erweiterungsdaten(db, kreis, jahr, links)
    daten_2d = _daten_mod.wechseldaten(db, kreis, jahr, daten_2b)
    pool = _zurechnung_mod.pool_regel(db,kreis,jahr,beteiligte,daten_2d,fehler)
    if wechsel and kreis.rechtsform in _regeln_mod.GESELLSCHAFTEN and pool is None:
        fehler.append("Gesellschafterwechsel im Jahr: bestätigter Jahrespool erforderlich.")
    if wechsel:
        hinweise.append("Wechsel im Jahr: keine Verteilung nach Tagesquote.")
    if any(db.get(Eigentuemer, p.eigentuemer_id).typ == "gesellschaft" for p in personen):
        result["status"] = "nicht_unterstuetzt"
        hinweise.append("Beteiligte Gesellschaften/mehrstufige Beteiligungen werden nicht ausgewertet.")
        return result
    if kreis.rechtsform == "alleineigentum" and not wechsel and (len(beteiligte) != 1 or sum(beteiligte.values(), Fraction(0)) != 1):
        fehler.append("Alleineigentum erfordert genau eine Person mit 100 %.")
    if verfahren and verfahren.status == "einzel" and len(beteiligte) != 1 and not (wechsel and kreis.rechtsform == "alleineigentum"):
        fehler.append("Bei mehreren Beteiligten Verfahren Feststellung oder bestätigte Entbehrlichkeit wählen.")
    if not wechsel and sum(beteiligte.values(), Fraction(0)) != 1:
        fehler.append("Beteiligungsanteile sind nicht vollständig.")
    for l in links:
        ea = {a.eigentuemer_id: _kreis_mod.bruch(a) for a in eigentum if a.einheit_id == l.einheit_id}
        if not wechsel and ea and ea != beteiligte and kreis.rechtsform in {"alleineigentum", "bruchteil", "ehegatten_bruchteil", "erbengemeinschaft"}:
            hinweise.append(f"Einheit {l.einheit_id}: steuerliche Beteiligung weicht vom erfassten Eigentum ab; bitte prüfen.")
    quoten = {} if wechsel else dict(beteiligte)
    regelzeilen = []
    if not regel or not regel.bestaetigt:
        fehler.append("Verteilregel nicht bestätigt.")
        quoten = {}
    elif regel.art == "vereinbart":
        if wechsel:
            fehler.append("Abweichende feste Verteilung im Wechseljahr nicht zulässig; Abschnitte oder Jahrespool wählen.")
        if kreis.rechtsform in {"bruchteil", "ehegatten_bruchteil", "erbengemeinschaft"}:
            hinweise.append("Abweichende Verteilung bei Bruchteils-/Erbengemeinschaft: keine Übertragung der GbR-Rechtsprechung ohne Einzelfallprüfung; § 42 AO beachten.")
        regelzeilen = db.query(SteuerVerteilquote).filter_by(regel_id=regel.id).order_by(SteuerVerteilquote.id).all()
        quoten = {x.eigentuemer_id: _kreis_mod.bruch(x) for x in regelzeilen}
        beleg = db.get(Dokument, regel.dokument_id) if regel.dokument_id else None
        if (set(quoten) != set(beteiligte) or sum(quoten.values(), Fraction(0)) != 1
                or not regel.vereinbart_am or regel.vereinbart_am >= date(jahr, 1, 1)
                or beleg is None or beleg.geloescht_am is not None or not (regel.begruendung or "").strip()):
            fehler.append("Abweichende Verteilung nicht vollständig, nicht belegt oder nicht vor Jahresbeginn vereinbart.")
            quoten = {}
    if pool is not None:
        if regel and regel.art != "beteiligungsquote":
            fehler.append("Jahrespool und abweichende Einzelverteilung schließen sich aus.")
        if any(z.aktiv for z in daten_2d[0]):
            fehler.append("Jahrespool und Einzelpostenzurechnung schließen sich aus.")
        quoten = pool
        hinweise.append(_zurechnung_mod.POOLTEXT)
    if sum(quoten.values(), Fraction(0)) > 1:
        fehler.append("Verteilquoten überschreiten 100 %.")
        quoten = {}
    einheiten = {u.id: u for u in db.query(Einheit).filter(Einheit.id.in_(ids))}
    objekte = {u.immobilie_id for u in einheiten.values()}
    selbst = {x.einheit_id for x in links if x.selbstgenutzt}
    posten: list[Posten] = []
    daten_2c = _daten_mod.korrekturdaten(db, kreis, jahr, ids, objekte)
    jahresmapping = _korrekturen_mod.jahresmapping(db, kreis, daten_2c[0], fehler)
    korrektur_personen = dict(beteiligte)
    korrekturmapping = _korrekturen_mod.korrekturmapping(db, daten_2c[1], korrektur_personen, fehler)
    # Jahreswechsel-Fälle aus Nachbarjahren ebenfalls prüfen (keine automatische Verschiebung).
    for v in db.query(Mietvertrag).order_by(Mietvertrag.id):
        if not ids.intersection(v.einheit_ids):
            continue
        for nachbar in (jahr - 1, jahr, jahr + 1):
            for p in steuer.einnahme_einzelposten(v, nachbar):
                if not p["betrag"]:
                    continue
                key = _quellen_mod.quellart_id(p, db)
                jk = jahresmapping.get(key)
                if jk and jk.zieljahr != jahr:
                    continue
                if not jk and nachbar != jahr:
                    if p["jahreswechsel"] and p["einheit_id"] in ids and p["jahreswechsel"].endswith(f"/{jahr}"):
                        fehler.append("Möglicher Zu-/Abfluss um den Jahreswechsel: ggf. § 11-Jahreskorrektur erfassen.")
                    continue
                if p["einheit_id"] not in ids and not p["mehrdeutig"]:
                    continue
                offen = p["mehrdeutig"] or p["einheit_id"] in selbst or (p["jahreswechsel"] is not None and not jk) or (p["betrag"] < 0 and p["art"] != "betriebskosten_erstattung" and key not in korrekturmapping)
                if offen:
                    fehler.append("Einnahme mit ungeklärter Einheit, Selbstnutzung, Jahreswechsel oder Korrektur; bitte prüfen.")
                if p["art"] in steuer.TITELFORDERUNGEN:
                    fehler.append(steuer.TITELSTEUER_HINWEIS)
                posten.append(_quellen_mod.markieren({**p, "datum": str(p["datum"]), "art": "einnahmen",
                               "betrag_cent": _regeln_mod.cent(p["betrag"]), "offen": offen, "kategorie": p["art"]}, jk, *key))
    eigene = {x.id: x.name for x in db.query(EigeneKategorie)}
    objquoten = {oid: _zurechnung_mod.objektquoten(db, db.get(Immobilie, oid), jahr, alle_links) for oid in objekte}
    # Darlehenszahlungen sind ausschließlich Belege, keine zweite Einnahme-/Ausgabenquelle.
    zins_belege = db.query(DarlehensZahlung).join(Darlehen, Darlehen.id == DarlehensZahlung.darlehen_id).filter(
        finanzierung.am_objekt(objekte)).order_by(DarlehensZahlung.id).all()
    # Darlehen über mehrere Objekte: Die Zinsen stehen je Objekt in einer eigenen Ausgabe, der Nachweis gilt für alle zusammen.
    geteilte_zinsen: dict[tuple, int] = defaultdict(int)
    geteilt = [d.id for d in db.query(Darlehen).filter(finanzierung.am_objekt(objekte)) if len(finanzierung.objekt_anteile(d)) > 1]
    if geteilt:
        for a in db.query(Ausgabe).filter(Ausgabe.darlehen_id.in_(geteilt), Ausgabe.bezahlt_am.isnot(None)):
            geteilte_zinsen[a.darlehen_id, a.leistung_von, a.leistung_bis, a.bezahlt_am] += sum(
                _regeln_mod.cent(x.betrag) for x in a.positionen if x.kategorie == "schuldzinsen")
    zinsen_erfasst = defaultdict(int)
    grundsteuer = ausgabe_zahlungen.grundsteuerabfluesse(db, objekte)
    for a in db.query(Ausgabe).filter(Ausgabe.immobilie_id.in_(objekte)).order_by(Ausgabe.id):
        if a.id not in grundsteuer and not a.bezahlt_am:
            continue
        if a.einheit_id is not None and a.einheit_id not in ids:
            continue
        for p in steuer.ausgabe_einzelposten(a, eigene, grundsteuer.get(a.id)):
            c = _regeln_mod.cent(p["betrag"])
            if not c:
                continue
            art = "werbungskosten" if p["abziehbar"] and p["kategorie"] != "tilgung" else "nicht_abziehbar"
            key = ("ausgabe_position", p["quelle_id"])
            jk = jahresmapping.get(key)
            offen = a.einheit_id in selbst or (p["jahreswechsel"] and not jk) or (c < 0 and key not in korrekturmapping)
            if p["kategorie"] == "schuldzinsen" and a.darlehen_id and (a.bezahlt_am.year == jahr or (jk and jk.zieljahr == jahr)):
                if a.bezahlt_am.year == jahr:
                    zinsen_erfasst[a.darlehen_id] += c
                if (a.beschreibung or "").startswith("Schuldzinsen laut Darlehensplan"):
                    passende = [z for z in zins_belege if z.darlehen_id == a.darlehen_id and a.leistung_von and a.leistung_bis
                                and a.leistung_von <= z.datum <= a.leistung_bis and z.datum.year == a.bezahlt_am.year]
                    nachgewiesen = bool(passende) and all(z.zinsen is not None and z.aufteilung == "manuell" for z in passende)
                    if not nachgewiesen or sum(_regeln_mod.cent(z.zinsen) for z in passende if z.zinsen is not None) != geteilte_zinsen.get(
                            (a.darlehen_id, a.leistung_von, a.leistung_bis, a.bezahlt_am), c):
                        offen = True
                        fehler.append("Schuldzinsen aus dem Plan ohne passenden tatsächlichen Zinsnachweis; bitte prüfen.")
            if jk and jk.zieljahr != jahr:
                continue
            if not jk and p["datum"].year != jahr:
                bezug = steuer.ausgabe_jahresbezug(a, p["kategorie"])
                if bezug and bezug.year == jahr and p["jahreswechsel"]:
                    fehler.append("Möglicher Abfluss um den Jahreswechsel: ggf. § 11-Jahreskorrektur erfassen.")
                continue
            if a.einheit_id is None:
                # In einem direkten Wechselkreis mit sämtlichen vermieteten Einheiten
                # darf der ganze Objektposten einzeln geprüft werden; bei
                # mehreren Kreisen ist ein bestätigter Verteilungsschlüssel zwingend.
                objekt_ids = {u.id for u in db.get(Immobilie,a.immobilie_id).einheiten}
                allein = wechsel and kreis.rechtsform in _regeln_mod.DIREKT and objekt_ids <= ids and not (objekt_ids & selbst) and not (objekt_ids & kreiswechsel_ids)
                teile = {kreis.id:c} if allein else verteilen(c, objquoten[a.immobilie_id])
                rest = teile.get(None, 0)
                if None in teile:
                    fehler.append("Objektkosten ohne vollständigen bestätigten Schlüssel oder nicht vermieteter Anteil: unbestimmt.")
                # Der Rest gehört keinem Kreis. In jeder betroffenen Prüfliste nur als
                # objektweiter Hinweis, nicht erneut als Kreisanteil summieren.
                if rest:
                    posten.append({**p, "datum": str(p["datum"]), "art": art,
                                   "betrag_cent": rest, "offen": True, "objektweiter_rest": True})
                c = teile.get(kreis.id, 0)
            if offen:
                fehler.append("Ausgabe mit Selbstnutzung, Jahreswechsel oder Korrektur; bitte prüfen.")
            if c:
                posten.append(_quellen_mod.markieren({**p, "datum": str(p["datum"]), "art": art, "betrag_cent": c, "offen": offen}, jk, *key))
    zinsen_ist = defaultdict(int)
    for z in zins_belege:
        if z.datum.year != jahr:
            continue
        if z.zinsen is None or z.aufteilung != "manuell":
            fehler.append("Darlehenszahlung mit ungeklärter tatsächlicher Zinsaufteilung; bitte prüfen.")
        else:
            zinsen_ist[z.darlehen_id] += _regeln_mod.cent(z.zinsen)
    for did in geteilt:
        zinsen_erfasst[did] = sum(betrag for (d_id, _, _, bezahlt), betrag in geteilte_zinsen.items() if d_id == did and bezahlt.year == jahr)
    if any(wert != zinsen_erfasst[did] for did, wert in zinsen_ist.items()):
        fehler.append("Tatsächliche Zinsen und zugehörige bezahlte Ausgaben stimmen nicht überein; keine Doppelzählung.")
    if kreiswechsel_ids and any(p.get("einheit_id") in kreiswechsel_ids or p.get("einheit_id") is None for p in posten):
        fehler.append("Einheit im Steuerjahr mehreren Kreisen zugeordnet; kreisübergreifende laufende Quellen nicht automatisch verteilt.")
    _erhaltung_mod.erhaltungen_anwenden(db, kreis, jahr, posten, daten_2b, fehler, hinweise)
    _korrekturen_mod.sonderposten_anwenden(db, kreis, jahr, posten, daten_2b, beteiligte, objekte, verfahren, fehler, hinweise, korrekturmapping)
    _korrekturen_mod.korrekturen_anwenden(db, posten, korrekturmapping, fehler)
    ergaenzungen = _afa_mod.afa_anwenden(db, kreis, jahr, links, beteiligte, daten_2b, posten, fehler)
    _afa_mod.ergaenzung_anwenden(db, ergaenzungen, posten, quoten, fehler)
    for pid in korrektur_personen:
        beteiligte.setdefault(pid,Fraction(0))
    if kreis.rechtsform in _regeln_mod.DIREKT:
        result["abschnittspruefung"] = _zurechnung_mod.zurechnungen(db,kreis,jahr,abschnitte,posten,daten_2d,beteiligte,wechsel,fehler)
        if wechsel:
            for p in posten:
                if "direkt" not in p and "teile" not in p and not p.get("objektweiter_rest"):
                    p["offen"] = True
                    fehler.append("Gemeinsamer Posten im Wechseljahr nicht individuell zugeordnet.")
    elif wechsel and pool is None:
        for p in posten:
            if "direkt" not in p and "teile" not in p:
                p["offen"] = True
    pool_werte = _zurechnung_mod.pool_ergebnis(posten,pool) if pool else None
    if any(pid not in beteiligte for p in posten for pid in p.get("teile",{}) if pid is not None):
        fehler.append("Zurechnung enthält ausgeschiedene Person; historische Berechtigung prüfen.")
    # Ein selbstgenutzter Teil ist nicht als Null-AfA/Null-Einkünfte geklärt.
    if selbst:
        fehler.append("Nicht vermietete Einheiten werden nicht steuerlich zugeordnet.")
    # Hinweis ohne automatische Steuerkorrektur: größere Erhaltungsaufwendungen, § 82b EStDV.
    if any(p.get("kategorie") == "instandhaltung" and p["quelle"] == "ausgabe_position" and not any(v.aktiv and v.quell_id == p["quelle_id"] for v in daten_2b[3]) for p in posten):
        hinweise.append("Verteilung nach § 82b EStDV möglich, falls gewählt.")
    summen = defaultdict(int)
    je_person = defaultdict(lambda: defaultdict(int))
    pool_anzeige = defaultdict(int)
    liste = []
    for p in sorted(posten, key=lambda p: (p["quelle"], p["quelle_id"], p.get("objektweiter_rest", False))):
        art, c = p["art"], p["betrag_cent"]
        teile = ({None: c} if p.get("offen") else p["teile"] if "teile" in p else {p["direkt"]: c} if "direkt" in p else _zurechnung_mod.pool_verteilen(c, quoten) if pool is not None else verteilen(c, quoten))
        if None in teile:
            fehler.append("Mindestens ein Einzelposten ist nicht vollständig zugeordnet.")
        if not p.get("objektweiter_rest"):
            summen[art] += c
            for pid, wert in teile.items():
                if pid is not None:
                    je_person[pid][art] += wert
                    if pool_werte is not None and "direkt" not in p and "teile" not in p and art in {"einnahmen","werbungskosten","afa"}:
                        pool_anzeige[pid] += wert * (1 if art == "einnahmen" else -1)
        liste.append({"quelle": p["quelle"], "quelle_id": p["quelle_id"], "datum": p["datum"], "art": art,
                      "kategorie": p.get("kategorie"), "einheit_id": p.get("einheit_id"),
                      "betrag": _regeln_mod.euro(c), "objektweiter_rest": bool(p.get("objektweiter_rest")),
                      "zuordnungen": [{"eigentuemer_id": pid, "betrag": _regeln_mod.euro(w)} for pid, w in teile.items()],
                      **({"restwert": _regeln_mod.euro(p["restwert_cent"])} if "restwert_cent" in p else {}),
                      **({k: p[k] for k in ("originalquelle", "original_id", "verteilung_id", "jahreskorrektur_id", "korrekturbezug_id", "restereignis_id") if k in p})})
    result["pruefliste"] = liste
    schluessel = [x for x in db.query(SteuerObjektkostenschluessel).filter(SteuerObjektkostenschluessel.immobilie_id.in_(objekte),
                    SteuerObjektkostenschluessel.jahr == jahr).order_by(SteuerObjektkostenschluessel.id)]
    version = _fingerprint_mod._fingerprint(_fingerprint_mod._daten(kreis), [_fingerprint_mod._daten(l) for l in links], [_fingerprint_mod._daten(p) for p in personen],
                           _fingerprint_mod._daten(verfahren), _fingerprint_mod._daten(regel), [_fingerprint_mod._daten(z) for z in regelzeilen],
                           [_fingerprint_mod._daten(s) for s in schluessel], [_fingerprint_mod._daten(a) for a in sorted(eigentum, key=lambda a: a.id)],
                           liste, [_fingerprint_mod._daten(z) for z in zins_belege], sorted(set(fehler)), hinweise)
    if any(daten_2b):
        version = _fingerprint_mod._fingerprint(version, [[_fingerprint_mod._daten(x) for x in zeilen] for zeilen in daten_2b])
    if any(daten_2c):
        # Historie ist kein Input der eigenen Abschlussversion (sonst Zirkelschluss).
        # Ein referenzierter Originalabschluss ist dagegen Rechengrundlage.
        originale = [db.get(SteuerJahresabschluss, z.original_abschluss_id) for z in daten_2c[1] if z.original_abschluss_id]
        version = _fingerprint_mod._fingerprint(version, [[_fingerprint_mod._daten(x) for x in zeilen] for zeilen in daten_2c],
                               [(a.id, a.version, a.daten) for a in originale if a])
    if any(daten_2d) or wechsel or result.get("abschnittspruefung",{}).get("posten"):
        version = _fingerprint_mod._fingerprint(version, [[_fingerprint_mod._daten(x) for x in zeilen] for zeilen in daten_2d], result["abschnitte"], result.get("abschnittspruefung"))
    result["version"] = version
    # Für die Oberfläche den typisierten Zahlungsbezug auch bei Forderungsanteilen angeben.
    for zeile in liste:
        if zeile["quelle"] == "zahlung_zuordnung":
            z = db.get(ZahlungZuordnung, zeile["quelle_id"])
            zeile["zahlung_id"] = z.zahlung_id if z else None
        elif zeile["quelle"] in {"zahlung", "zahlung_rest"}:
            zeile["zahlung_id"] = zeile["quelle_id"]
    for zeile in liste:
        if zeile.get("jahreskorrektur_id"):
            zeile["original_teilquelle"] = zeile["quelle"]
            zeile["quelle"] = "jahreskorrektur_11"
    result["abweichungen"] = _korrekturen_mod.abweichungen(db, kreis.id, jahr, version, liste)
    bestaetigung = _kreis_mod.jahreszeile(db, SteuerJahresbestaetigung, kreis.id, jahr)
    result["bestaetigbar"] = not fehler
    if not bestaetigung or bestaetigung.version != version:
        fehler.append("Jahresvollständigkeit noch nicht bestätigt oder Daten seit Bestätigung geändert.")
    else:
        result["bestaetigt_am"] = str(bestaetigung.bestaetigt_am)
    if fehler:
        result["status"] = "unvollstaendig"
        hinweise.extend(dict.fromkeys(fehler))
        return result
    def werte(s):
        return {k: _regeln_mod.euro(s[k]) for k in ("einnahmen", "werbungskosten", "nicht_abziehbar", "afa", "sondereinnahmen", "sonderwerbungskosten", "afa_individuell", "ergaenzung")} | {
            "ergebnis": _regeln_mod.euro(s["einnahmen"] - s["werbungskosten"] - s["afa"] + s["sondereinnahmen"] - s["sonderwerbungskosten"] - s["afa_individuell"] - s["ergaenzung"])}
    result["status"] = "vollstaendig_zur_pruefung"
    result["gemeinsam"] = werte(summen)
    result["ergebnis"] = result["gemeinsam"]["ergebnis"]
    result["beteiligte"] = [{"eigentuemer_id": pid, "name": db.get(Eigentuemer, pid).name,
                             "orientierung": "Anteil für Anlage V-Sonstige" if verfahren.status == "feststellung" else "Anlage V",
                             **werte(je_person[pid])} for pid in sorted(beteiligte)]
    if pool_werte is not None:
        for p in result["beteiligte"]:
            pid = p["eigentuemer_id"]
            # Jahresüberschuss einmal verteilen; per Posten nur rechnerische
            # Darstellung. Rundungsdifferenz ausdrücklich ausweisen.
            netto_anzeige = pool_anzeige[pid]
            netto_pool = pool_werte.get(pid,0)
            delta = netto_pool - netto_anzeige
            p["pool_rundung"] = _regeln_mod.euro(delta)
            p["ergebnis"] = _regeln_mod.euro(_regeln_mod.cent(p["ergebnis"]) + delta)
        result["jahrespool"] = True
    return result
