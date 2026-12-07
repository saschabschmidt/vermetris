# Unveränderte Referenz: app/services/steuer.py aus main c432f9a00d4a225e5afb8df0bd643510be901027.
# Nur für den Regressionstest der steuerlichen Zuordnung, niemals als Produktionsservice importieren.
"""Steuerliche Aufstellung je Objekt und Jahr nach Anlage V.

- Einnahmen nach Zufluss (§ 11 Abs. 1 EStG): Zahlungsdatum im Jahr; getrennt
  nach Miete (Kaltmiete, Stellplätze) und Umlagen über die Zuordnungen.
- Werbungskosten nach Abfluss (§ 11 Abs. 2 EStG): bezahlte Ausgaben im Jahr.
  Kategorien ohne Werbungskosten-Eigenschaft (WEG-Rücklage) werden getrennt
  ausgewiesen und nicht abgezogen.
- AfA linear je Erwerb: (Kaufpreis + Nebenkosten) × Gebäudeanteil × Satz,
  im ersten Jahr zeitanteilig ab dem Monat des AfA-Beginns, höchstens bis zum
  Restwert. Erwerbe über mehrere Objekte anteilig nach Kaufpreisanteilen.

Sonderfälle (10-Tage-Regel, noch nicht übernommene Zinsen aus dem Darlehensplan, fehlende Angaben)
werden als Hinweis gemeldet, nicht still eingerechnet.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

from sqlalchemy.orm import Session

from app.geld import auf_cent
from app.models import Ausgabe, EigeneKategorie, Einheit, Erwerb, Immobilie, Mietvertrag
from app.services import darlehensplan
from app.services import kategorien as K
from app.services.mietkonto import NULL, fmt_euro, rest_der_zahlung

CENT = Decimal("0.01")
BFH_HINWEIS = ("Maßgeblich ist grundsätzlich die Aufteilung im Kaufvertrag, sofern sie die realen Wertverhältnisse nicht "
               "grundlegend verfehlt. Die Arbeitshilfe des BMF ist für Finanzgerichte nicht bindend (BFH, Urteil vom "
               "21.07.2020, IX R 26/19).")
GRUPPEN_REIHENFOLGE = [K.GRUPPE_GRUNDSTEUER, K.GRUPPE_BETRIEB, K.GRUPPE_VERSICHERUNG, K.GRUPPE_ERHALTUNG,
                       K.GRUPPE_VERWALTUNG, K.GRUPPE_FINANZIERUNG, K.GRUPPE_SONSTIGES]


def _r(d: Decimal) -> Decimal:
    return d.quantize(CENT, rounding=ROUND_HALF_UP)


def _um_jahreswechsel(d: date) -> bool:
    """Innerhalb von 10 Tagen vor oder nach dem Jahreswechsel (22.12. bis 10.01.)."""
    return (d.month == 12 and d.day >= 22) or (d.month == 1 and d.day <= 10)


def fortfuehrung(e: Erwerb) -> bool:
    """Unentgeltlicher Erwerb mit Werten des Rechtsvorgängers: die AfA
    wird mit dessen Bemessungsgrundlage fortgeführt (vgl. § 11d EStDV). Nur Vorschlag."""
    return (e.art or "kauf") in ("erbschaft", "schenkung") and e.vorgaenger_afa_basis is not None


def bemessungsgrundlage(e: Erwerb) -> Decimal | None:
    if fortfuehrung(e):
        return auf_cent(e.vorgaenger_afa_basis)
    if e.gebaeudeanteil is None:
        return None
    return _r((auf_cent(e.kaufpreis) + auf_cent(e.nebenkosten or 0)) * auf_cent(e.gebaeudeanteil) / 100)


def afa_je_jahr(e: Erwerb, bis_jahr: int) -> dict[int, Decimal]:
    """AfA des ganzen Erwerbs je Jahr bis bis_jahr (linear, erstes Jahr zeitanteilig)."""
    bmg = bemessungsgrundlage(e)
    if bmg is None or e.afa_satz is None:
        return {}
    beginn = e.afa_beginn or e.datum
    jahresbetrag = bmg * auf_cent(e.afa_satz) / 100
    bisher = auf_cent(e.vorgaenger_afa_bisher or 0) if fortfuehrung(e) else NULL
    rest, plan = max(bmg - bisher, NULL), {}
    for jahr in range(beginn.year, bis_jahr + 1):
        monate = 13 - beginn.month if jahr == beginn.year else 12
        betrag = min(rest, _r(jahresbetrag * monate / 12))
        plan[jahr] = betrag
        rest -= betrag
    return plan


def objekt_anteil(e: Erwerb, immobilie_id: int) -> Decimal | None:
    """Anteil des Objekts am Erwerb (1 bei nur einem Objekt; sonst nach Kaufpreisanteilen)."""
    objekte = {x.immobilie_id for x in e.einheiten}
    if objekte == {immobilie_id}:
        return Decimal(1)
    eigene = [x.kaufpreisanteil for x in e.einheiten if x.immobilie_id == immobilie_id]
    alle = [x.kaufpreisanteil for x in e.einheiten]
    if any(a is None for a in alle) or not sum(alle, NULL):
        return None
    return sum(eigene, NULL) / sum(alle, NULL)


def az(e: Einheit) -> str:
    """Aktenzeichen laut Grundsteuermessbescheid; leer = nicht erfasst."""
    return (e.grundsteuer_aktenzeichen or "").strip()


SCHLUESSEL_TEXT = {"flaeche": "Wohnfläche", "kaufpreis": "Kaufpreisanteil"}


def _schluesselwert(e: Einheit, schluessel: str) -> Optional[Decimal]:
    if schluessel == "kaufpreis":
        from app.services.finanzierung import kaufpreis_einheit

        return kaufpreis_einheit(e)
    return Decimal(str(e.flaeche)) if e.flaeche else None


def gemeinsamer_anteil(gruppe: list[Einheit], alle: list[Einheit], schluessel: str) -> tuple[Optional[Decimal], Optional[str]]:
    """Anteil einer Aktenzeichen-Gruppe an Kosten ohne Einheitsbezug (S-1: Vorschlag nach m² oder Kaufpreisanteil)."""
    if len(gruppe) == len(alle):
        return Decimal(1), None
    werte = {e.id: _schluesselwert(e, schluessel) for e in alle}
    if any(w is None for w in werte.values()) or sum(werte.values(), Decimal(0)) <= 0:
        fehlt = ", ".join(e.bezeichnung or e.typ or f"Einheit {e.id}" for e in alle if werte[e.id] is None)
        return None, (f"Kosten ohne Einheitsbezug lassen sich nicht aufteilen: {SCHLUESSEL_TEXT[schluessel]} fehlt für {fehlt}. "
                      "Sie sind in dieser Aufstellung nicht enthalten.")
    anteil = sum((werte[e.id] for e in gruppe), Decimal(0)) / sum(werte.values(), Decimal(0))
    prozent = f"{anteil * 100:.2f}".replace(".", ",")
    return anteil, (f"Kosten ohne Einheitsbezug (z. B. Grundsteuer oder Versicherung des ganzen Hauses) sind zu {prozent} % enthalten, "
                    f"aufgeteilt nach {SCHLUESSEL_TEXT[schluessel]}. Vorschlag – bitte mit der Steuerberatung prüfen. "
                    "Bei Eigentumswohnungen teilt die Hausverwaltung das Hausgeld bereits je Einheit auf; es gehört an die Einheit.")


def _erwerb_gruppenanteil(e, immobilie_id: int, einheiten: set[int]) -> tuple[Optional[Decimal], Optional[str]]:
    eigene = [x for x in e.einheiten if x.immobilie_id == immobilie_id]
    drin = [x for x in eigene if x.id in einheiten]
    if len(drin) == len(eigene):
        return Decimal(1), None
    if all(x.kaufpreisanteil is not None for x in eigene) and sum((Decimal(x.kaufpreisanteil) for x in eigene), Decimal(0)) > 0:
        return (sum((Decimal(x.kaufpreisanteil) for x in drin), Decimal(0)) / sum((Decimal(x.kaufpreisanteil) for x in eigene), Decimal(0)),
                "AfA nach den Kaufpreisanteilen der Einheiten dieses Aktenzeichens.")
    if all(x.flaeche for x in eigene):
        return (sum((Decimal(str(x.flaeche)) for x in drin), Decimal(0)) / sum((Decimal(str(x.flaeche)) for x in eigene), Decimal(0)),
                "AfA nach Wohnfläche auf die Aktenzeichen aufgeteilt, weil Kaufpreisanteile fehlen. Vorschlag – bitte prüfen.")
    return None, "Der Erwerb umfasst Einheiten mehrerer Aktenzeichen; ohne Kaufpreisanteile oder Flächen ist die AfA nicht aufgeteilt."


def aufstellung(db: Session, immobilie: Immobilie, jahr: int, aktenzeichen: Optional[str] = None, schluessel: str = "flaeche") -> dict:
    """Anlage V je Objekt oder – mit `aktenzeichen` – je Aktenzeichen laut Grundsteuermessbescheid (leer = ohne Aktenzeichen)."""
    von, bis = date(jahr, 1, 1), date(jahr, 12, 31)
    alle_einheiten = db.query(Einheit).filter(Einheit.immobilie_id == immobilie.id).order_by(Einheit.id).all()
    gruppe = alle_einheiten if aktenzeichen is None else [e for e in alle_einheiten if az(e) == aktenzeichen.strip()]
    if aktenzeichen is not None and not gruppe:
        raise ValueError("Zu diesem Aktenzeichen gibt es im Objekt keine Einheit.")
    einheiten = {e.id for e in gruppe}
    faktor, faktor_hinweis = gemeinsamer_anteil(gruppe, alle_einheiten, schluessel)
    gemeinsam_ohne = NULL
    vertraege = [v for v in db.query(Mietvertrag).all() if einheiten.intersection(v.einheit_ids)]
    hinweise: list[str] = []
    pruefen_jahreswechsel: list[str] = []

    # --- Einnahmen ---
    miete = umlagen = ohne_zuordnung = sonstige = NULL
    for v in vertraege:
        for z in v.zahlungen:
            if not (von <= z.datum <= bis):
                continue
            if z.art == "sonstiges" and v.einheit_id in einheiten:
                sonstige += auf_cent(z.betrag)
                continue
            if z.art != "miete":
                continue
            for zu in z.zuordnungen:
                f = zu.forderung
                einheit = f.einheit_id if f.einheit_id is not None else v.einheit_id
                if einheit not in einheiten:
                    continue
                if f.typ == "nk_vorauszahlung":
                    umlagen += auf_cent(zu.betrag)
                else:
                    miete += auf_cent(zu.betrag)
                if _um_jahreswechsel(z.datum) and f.monat.year != z.datum.year:
                    pruefen_jahreswechsel.append(f"Mietzahlung vom {z.datum:%d.%m.%Y} für {f.monat:%m/%Y}")
            if v.einheit_id in einheiten:
                ohne_zuordnung += rest_der_zahlung(z)
    if ohne_zuordnung:
        hinweise.append(f"Mietzahlungen von {fmt_euro(ohne_zuordnung)} sind keiner Forderung zugeordnet; sie sind als Miete ausgewiesen, aber nicht nach Miete und Umlagen getrennt.")
    if sonstige:
        hinweise.append("Sonstige Zahlungen der Mieter (z. B. Nachzahlungen aus der Nebenkostenabrechnung) sind gesondert ausgewiesen; bitte zuordnen.")
    einnahmen = [
        {"zeile": "Mieteinnahmen (Kaltmiete, Stellplätze)", "betrag": miete},
        {"zeile": "Umlagen (Nebenkostenvorauszahlungen)", "betrag": umlagen},
    ]
    if ohne_zuordnung:
        einnahmen.append({"zeile": "Mietzahlungen ohne Zuordnung", "betrag": ohne_zuordnung})
    if sonstige:
        einnahmen.append({"zeile": "Sonstige Zahlungen der Mieter", "betrag": sonstige})
    einnahmen_summe = sum((x["betrag"] for x in einnahmen), NULL)

    # --- Werbungskosten ---
    eigene_namen = {k.id: k.name for k in db.query(EigeneKategorie)}
    je_kategorie: dict[tuple[str, str], Decimal] = defaultdict(lambda: NULL)
    nicht_abziehbar: dict[str, Decimal] = defaultdict(lambda: NULL)
    schuldzinsen_ohne_darlehen = False
    offen = NULL
    for a in db.query(Ausgabe).filter(Ausgabe.immobilie_id == immobilie.id):
        if a.einheit_id is not None:
            if a.einheit_id not in einheiten:
                continue
            f = Decimal(1)
        elif faktor is None:
            if a.bezahlt_am and von <= a.bezahlt_am <= bis:
                gemeinsam_ohne += sum((auf_cent(p.betrag) for p in a.positionen), NULL)
            continue
        else:
            f = faktor
        if a.bezahlt_am is None:
            if von <= a.datum <= bis:
                offen += sum((_r(auf_cent(p.betrag) * f) for p in a.positionen), NULL)
            continue
        if not (von <= a.bezahlt_am <= bis):
            continue
        if a.vorlage_termin and _um_jahreswechsel(a.bezahlt_am) and a.vorlage_termin.year != a.bezahlt_am.year:
            pruefen_jahreswechsel.append(f"Ausgabe {a.lieferant or ''} vom {a.bezahlt_am:%d.%m.%Y} für Termin {a.vorlage_termin:%d.%m.%Y}".replace("  ", " "))
        for p in a.positionen:
            k = K.grundkategorie(p.kategorie)
            name = (k.name if k else p.kategorie) + (f" · {eigene_namen[p.eigene_kategorie_id]}" if p.eigene_kategorie_id in eigene_namen else "")
            if k is not None and not k.werbungskosten:
                nicht_abziehbar[name] += _r(auf_cent(p.betrag) * f)
                continue
            je_kategorie[(k.steuergruppe if k else K.GRUPPE_SONSTIGES, name)] += _r(auf_cent(p.betrag) * f)
            schuldzinsen_ohne_darlehen |= p.kategorie == "schuldzinsen" and a.darlehen_id is None
    gruppen = []
    for g in GRUPPEN_REIHENFOLGE:
        posten = [{"zeile": name, "betrag": betrag} for (gg, name), betrag in sorted(je_kategorie.items()) if gg == g]
        if posten:
            gruppen.append({"gruppe": g, "posten": posten, "summe": sum((x["betrag"] for x in posten), NULL)})
    werbungskosten_summe = sum((g["summe"] for g in gruppen), NULL)
    if offen:
        hinweise.append(f"Im Jahr sind Rechnungen über {fmt_euro(offen)} noch nicht bezahlt; sie zählen erst im Jahr der Zahlung.")

    kd = darlehensplan.kapitaldienst(db, immobilie.id, von, bis)
    if kd.zinsen_offen:
        hinweise.append(f"Laut Darlehensplan sind Zinsen von {fmt_euro(kd.zinsen_offen)} noch nicht als Ausgabe übernommen und daher nicht enthalten. "
                        "Auf der Seite Finanzierung lassen sie sich je Darlehen übernehmen.")
    if kd.zinsen_offen and schuldzinsen_ohne_darlehen:
        hinweise.append("Es gibt Schuldzinsen als Ausgabe ohne Bezug zu einem Darlehen; bitte vor der Übernahme aus dem Plan prüfen, ob es dieselben Raten sind.")

    # --- AfA je Erwerb ---
    afa_zeilen, afa_summe = [], NULL
    erwerbe = {x.erwerb for x in gruppe if x.erwerb is not None}
    for e in sorted(erwerbe, key=lambda x: (x.datum, x.id)):
        zeile = {"erwerb_id": e.id, "bezeichnung": e.bezeichnung or f"Erwerb vom {e.datum:%d.%m.%Y}", "methode": e.gebaeudeanteil_methode,
                 "gebaeudeanteil": e.gebaeudeanteil, "bemessungsgrundlage": bemessungsgrundlage(e), "afa_satz": e.afa_satz,
                 "afa_beginn": e.afa_beginn or e.datum, "anteil_objekt": None, "betrag": NULL, "restwert": None, "hinweise": []}
        if zeile["bemessungsgrundlage"] is None or e.afa_satz is None:
            zeile["hinweise"].append("Gebäudeanteil oder AfA-Satz fehlt; die AfA ist nicht berechnet.")
        else:
            anteil = objekt_anteil(e, immobilie.id)
            g_anteil, g_hinweis = _erwerb_gruppenanteil(e, immobilie.id, einheiten)
            if g_hinweis:
                zeile["hinweise"].append(g_hinweis)
            if anteil is None:
                zeile["hinweise"].append("Der Erwerb umfasst mehrere Objekte, die Kaufpreisanteile fehlen; die AfA ist nicht aufgeteilt.")
            elif g_anteil is None:
                pass
            else:
                anteil = anteil * g_anteil
                plan = afa_je_jahr(e, jahr)
                betrag = _r(plan.get(jahr, NULL) * anteil)
                bisher = auf_cent(e.vorgaenger_afa_bisher or 0) if fortfuehrung(e) else NULL
                zeile.update(anteil_objekt=anteil, betrag=betrag,
                             restwert=_r((zeile["bemessungsgrundlage"] - bisher - sum(plan.values(), NULL)) * anteil))
                afa_summe += betrag
            if e.gebaeudeanteil_methode == "arbeitshilfe" and not fortfuehrung(e):
                zeile["hinweise"].append(BFH_HINWEIS)
            if fortfuehrung(e):
                zeile["hinweise"].append("Unentgeltlicher Erwerb: AfA mit Bemessungsgrundlage und bisheriger AfA des Rechtsvorgängers "
                                         "fortgeführt (vgl. § 11d EStDV). Vorschlag – bitte mit Steuerberatung prüfen.")
        afa_zeilen.append(zeile)
    from app.services.erwerbe import nebenkosten_finanzierung

    finanzierung = sum((nebenkosten_finanzierung(e) for e in erwerbe if e.datum.year == jahr), NULL)
    if finanzierung:
        hinweise.append(f"Finanzierungskosten aus dem Erwerb (z. B. Grundschuld) von {fmt_euro(finanzierung)} sind in dieser Aufstellung "
                        "nicht enthalten. Sie zählen in der Regel im Jahr der Zahlung als Werbungskosten; bitte als Ausgabe erfassen "
                        "oder mit der Steuerberatung klären.")
    if not erwerbe and gruppe:
        hinweise.append("Für dieses Objekt ist kein Erwerb angelegt; für die AfA bitte den Erwerb mit Gebäudeanteil erfassen.")

    if pruefen_jahreswechsel:
        hinweise.append("Zahlungen um den Jahreswechsel: Regelmäßig wiederkehrende Einnahmen und Ausgaben, die innerhalb von 10 Tagen "
                        "um den Jahreswechsel fließen und fällig sind, gehören nach § 11 EStG in das Jahr der wirtschaftlichen "
                        "Zugehörigkeit. Bitte prüfen: " + "; ".join(dict.fromkeys(pruefen_jahreswechsel)) + ".")
    if nicht_abziehbar:
        hinweise.append("Zuführungen zur WEG-Erhaltungsrücklage sind bei Zahlung nicht abziehbar; abziehbar ist erst die Verwendung für Erhaltungsaufwand laut Abrechnung.")

    # Anlage V wird je Grundstück abgegeben; Zeile 6 nennt das Aktenzeichen laut Grundsteuermessbescheid
    # (bisher Einheitswert-Aktenzeichen). Mit `aktenzeichen` gilt die Aufstellung nur für dessen Einheiten (S-1).
    gruppen_az: dict[str, list[str]] = defaultdict(list)
    ohne_az: list[str] = []
    for e in alle_einheiten:
        name = e.bezeichnung or e.typ or f"Einheit {e.id}"
        (gruppen_az[az(e)] if az(e) else ohne_az).append(name)
    if aktenzeichen is None and len(gruppen_az) > 1:
        hinweise.append("Die Einheiten dieses Objekts haben verschiedene Aktenzeichen laut Grundsteuermessbescheid ("
                        + "; ".join(f"{k}: {', '.join(n)}" for k, n in sorted(gruppen_az.items()))
                        + "). Für jedes Aktenzeichen ist in der Regel eine eigene Anlage V abzugeben: bitte oben das Aktenzeichen wählen. "
                        "Diese Aufstellung fasst das ganze Objekt zusammen.")
    if gruppen_az and ohne_az and aktenzeichen is None:
        hinweise.append("Für " + ", ".join(ohne_az) + " ist kein Aktenzeichen laut Grundsteuermessbescheid erfasst; bitte an der Einheit nachtragen.")
    if aktenzeichen is not None and faktor_hinweis:
        hinweise.append(faktor_hinweis)
    if gemeinsam_ohne:
        hinweise.append(f"Bezahlte Kosten ohne Einheitsbezug über {fmt_euro(gemeinsam_ohne)} sind nicht enthalten, weil der Aufteilungsschlüssel fehlt.")

    werbungskosten_gesamt = werbungskosten_summe + afa_summe
    return {
        "immobilie_id": immobilie.id,
        "name": immobilie.name,
        "adresse": immobilie.adresse,
        "jahr": jahr,
        "aktenzeichen": [{"aktenzeichen": k, "einheiten": n} for k, n in sorted(gruppen_az.items())]
                        + ([{"aktenzeichen": "", "einheiten": ohne_az}] if gruppen_az and ohne_az else []),
        "auswahl_aktenzeichen": aktenzeichen.strip() if aktenzeichen is not None else None,
        "auswahl_einheiten": [e.bezeichnung or e.typ or f"Einheit {e.id}" for e in gruppe] if aktenzeichen is not None else [],
        "schluessel": schluessel if aktenzeichen is not None and len(gruppe) < len(alle_einheiten) else None,
        "anteil_gemeinsame_kosten": float(faktor) if aktenzeichen is not None and faktor is not None and len(gruppe) < len(alle_einheiten) else None,
        "einnahmen": einnahmen,
        "einnahmen_summe": einnahmen_summe,
        "werbungskosten": gruppen,
        "werbungskosten_summe": werbungskosten_summe,
        "afa": afa_zeilen,
        "afa_summe": afa_summe,
        "werbungskosten_gesamt": werbungskosten_gesamt,
        "ergebnis": einnahmen_summe - werbungskosten_gesamt,
        "nicht_abziehbar": [{"zeile": n, "betrag": b} for n, b in sorted(nicht_abziehbar.items())],
        "hinweise": hinweise,
    }
