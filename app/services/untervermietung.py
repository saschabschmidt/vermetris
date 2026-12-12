"""Aufstellung Untervermietung (Anlage V-Sonstige) je Hauptmietvertrag und Jahr (Punkt 11, 07.12.2026).

Gegenstück zur Anlage V (steuer.aufstellung): Dieselbe Anteilsrechnung (anmietung.Phasen) entscheidet,
welcher Teil einer Zahlung in die Anmietungsphase fällt; so erscheint jede Zahlung genau einmal.
- Steuerjahr nach Zahlungsdatum (§ 11 EStG), Phase nach Leistungsmonat (Mieten taggenau) bzw.
  Leistungsdatum der Ausgabe.
- Einnahmen: Untermiete, Umlagen, Nachzahlungen/Erstattungen und sonstige Zahlungen der Untermieter.
- Werbungskosten: Ausgaben der angemieteten Einheiten in der Phase, Miete an den Hauptvermieter
  (Kategorie „hauptmiete“) immer; Ausgaben auf Objektebene nur, wenn alle Einheiten des Objekts
  angemietet sind. Keine AfA.
Keine Steuerberatung.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.geld import auf_cent
from app.models import Anmietung, Ausgabe, EigeneKategorie, Einheit, Mietvertrag
from app.services import anmietung as A
from app.services import kategorien as K
from app.services import steuer
from app.services.ausgabe_zahlungen import grundsteuerabfluesse
from app.services.mietkonto import NULL, fmt_euro

ZEILE = "Anlage V-Sonstige, Zeile 31 „Einkünfte aus Untervermietung von gemieteten Räumen“ (Einkommensteuer 2026; Zeilennummer je Steuerjahr prüfen)"
EINNAHME_ZEILEN = {"miete": "Untermiete", "umlagen": "Umlagen (Nebenkostenvorauszahlungen)",
                   "betriebskosten_nachzahlung": "Nachzahlungen aus Betriebskostenabrechnungen",
                   "betriebskosten_erstattung": "Erstattungen aus Betriebskostenabrechnungen",
                   "ohne_zuordnung": "Mietzahlungen ohne Zuordnung", "sonstige": "Sonstige Zahlungen der Untermieter"}


def aufstellung(db: Session, jahr: int) -> dict:
    von, bis = date(jahr, 1, 1), date(jahr, 12, 31)
    phasen = A.Phasen(db)
    if not phasen.je_einheit:
        return {"jahr": jahr, "zeile": ZEILE, "anmietungen": [], "ergebnis": NULL, "hinweise": []}
    eigene_namen = {k.id: k.name for k in db.query(EigeneKategorie)}
    einnahmen: dict[int, dict[str, Decimal]] = defaultdict(lambda: defaultdict(lambda: NULL))
    kosten: dict[int, dict[str, Decimal]] = defaultdict(lambda: defaultdict(lambda: NULL))
    hinweise: dict[int, list[str]] = defaultdict(list)
    ids = set(phasen.je_einheit)

    # --- Einnahmen (gleiche Einzelposten wie die Anlage V) ---
    for v in db.query(Mietvertrag).all():
        if not ids.intersection(v.einheit_ids):
            continue
        for p in steuer.einnahme_einzelposten(v, jahr):
            anteil, z = phasen.anteil(p["einheit_id"], p["leistung"], p["monatlich"])
            if anteil and z is not None:
                einnahmen[z.anmietung.id][p["art"]] += steuer._r(p["betrag"] * anteil)

    # --- Werbungskosten ---
    objekte = {e.immobilie_id for e in db.query(Einheit).filter(Einheit.id.in_(ids))}
    alle_je_objekt: dict[int, list[int]] = defaultdict(list)
    for e in db.query(Einheit).filter(Einheit.immobilie_id.in_(objekte)).order_by(Einheit.id):
        alle_je_objekt[e.immobilie_id].append(e.id)
    grundsteuer = grundsteuerabfluesse(db, list(objekte))
    for a in db.query(Ausgabe).filter(Ausgabe.immobilie_id.in_(objekte)):
        if a.einheit_id is not None and a.einheit_id not in ids:
            continue
        posten = [p for p in steuer.ausgabe_einzelposten(a, eigene_namen, grundsteuer.get(a.id))
                  if p["datum"] and von <= p["datum"] <= bis and p["abziehbar"]]
        if not posten:
            continue
        if a.einheit_id is not None:
            z = phasen.zeitraum_am(a.einheit_id, a.datum)
            ohne_phase = z is None
            if z is None and any(p["kategorie"] == "hauptmiete" for p in posten):
                zr = phasen.je_einheit[a.einheit_id]
                z = zr[0] if len({x.anmietung.id for x in zr}) == 1 else None
        else:
            z = phasen.ganz_angemietet(alle_je_objekt[a.immobilie_id], a.datum)
            ohne_phase = False
        for p in posten:
            if z is None:
                if p["kategorie"] == "hauptmiete":
                    hinweise[0].append(f"Miete an Hauptvermieter vom {a.datum:%d.%m.%Y} ({fmt_euro(p['betrag'])}) "
                                       "passt zu keiner Anmietung; bitte Einheit und Datum prüfen.")
                continue
            if ohne_phase and p["kategorie"] != "hauptmiete":
                continue
            if ohne_phase:
                hinweise[z.anmietung.id].append(f"Miete an Hauptvermieter vom {a.datum:%d.%m.%Y} liegt außerhalb der Anmietung; "
                                                "sie ist hier enthalten, bitte prüfen.")
            kosten[z.anmietung.id][p["bezeichnung"]] += auf_cent(p["betrag"])

    # --- je Hauptmietvertrag ---
    ergebnis_gesamt = NULL
    zeilen = []
    for a in db.query(Anmietung).filter(Anmietung.id.in_(set(einnahmen) | set(kosten) | {
            z.anmietung.id for zr in phasen.je_einheit.values() for z in zr
            if z.von <= bis and (z.bis is None or z.bis >= von)})).order_by(Anmietung.beginn, Anmietung.id):
        e_zeilen = [{"zeile": EINNAHME_ZEILEN.get(art, steuer.EINNAHME_ZEILEN.get(art, art)), "betrag": b} for art, b in einnahmen[a.id].items() if b]
        k_zeilen = [{"zeile": name, "betrag": b} for name, b in sorted(kosten[a.id].items()) if b]
        e_summe = sum((x["betrag"] for x in e_zeilen), NULL)
        k_summe = sum((x["betrag"] for x in k_zeilen), NULL)
        h = list(dict.fromkeys(hinweise[a.id]))
        if any(art in steuer.TITELFORDERUNGEN for art in einnahmen[a.id]):
            h.append(steuer.TITELSTEUER_HINWEIS)
        miete = einnahmen[a.id].get("miete", NULL)
        wohnungen = [x.einheit for x in a.einheiten if (x.einheit.typ or "").lower().startswith("wohnung")]
        if a.ortsuebliche_miete and wohnungen and miete:
            tage = 0
            for x in a.einheiten:
                z = A.zeitraum(x)
                if z is None or x.einheit not in wohnungen:
                    continue
                tage = max(tage, (min(z.bis or bis, bis) - max(z.von, von)).days + 1)
            monate = Decimal(tage) / Decimal("30.4375") if tage > 0 else None
            if monate and miete / monate < auf_cent(a.ortsuebliche_miete) * Decimal("0.66"):
                h.append("Die Untermiete liegt unter 66 % der erfassten ortsüblichen Miete; bei Wohnungen gilt dann "
                         "§ 21 Abs. 2 EStG (verbilligte Vermietung). Bitte mit der Steuerberatung prüfen.")
        ergebnis = e_summe - k_summe
        ergebnis_gesamt += ergebnis
        zeilen.append({"anmietung_id": a.id, "hauptvermieter": a.hauptvermieter,
                       "einheiten": [x.einheit.bezeichnung or x.einheit.typ for x in a.einheiten],
                       "einnahmen": e_zeilen, "einnahmen_summe": e_summe, "werbungskosten": k_zeilen,
                       "werbungskosten_summe": k_summe, "ergebnis": ergebnis, "hinweise": h})
    allgemein = list(dict.fromkeys(hinweise[0]))
    if zeilen:
        allgemein.append("Zahlungen zählen im Jahr der Zahlung; zur Untervermietung gehört, was auf Monate der Anmietung entfällt. "
                         "Keine AfA, solange die Einheiten nicht gekauft sind. Vorschlag, keine Steuerberatung.")
    return {"jahr": jahr, "zeile": ZEILE, "anmietungen": zeilen, "ergebnis": ergebnis_gesamt, "hinweise": allgemein}
