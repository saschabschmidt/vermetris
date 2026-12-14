"""Rendite-Kennzahlen je Objekt und Portfolio (5.4).

Entscheidung vom 21.11.2026: Bezug auf die Anschaffungskosten einschließlich
Nebenkosten; Eigenkapital = Anschaffungskosten minus Darlehen. Die Basis
"wert" (neueste Bewertung, Eigenkapital = Wert minus Restschuld) ist schon
eingebaut und lässt sich später zuschalten.

Definitionen (Zeitraum: gewähltes Jahr bis zum Stichtag, im laufenden Jahr
also nicht hochgerechnet):
- Soll-Kaltmiete: Kaltmiete und Stellplatzmiete laut Konditionen.
- Bewirtschaftungskosten: bezahlte, nicht umlagefähige Ausgaben ohne
  Finanzierungskosten (also auch WEG-Rücklage, Verwaltung, Instandhaltung).
- Bruttomietrendite = Soll-Kaltmiete / Basis.
- Nettomietrendite = (Soll-Kaltmiete − Bewirtschaftungskosten) / Basis.
- Kaufpreisfaktor = Basis / Soll-Kaltmiete (nur für volle Jahre).
- Kapitaldienst = Zinsen + planmäßige Tilgung laut Darlehensplan (ohne Sondertilgungen).
- Kapitaldienstdeckung (DSCR) = (Ist-Einnahmen − Bewirtschaftungskosten) / Kapitaldienst.
- Eigenkapitalrendite = Cashflow nach Kapitaldienst / Eigenkapital;
  zusätzlich einschließlich Tilgung (Vermögenszuwachs durch Tilgung).
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session

from app.geld import auf_cent
from app.models import Darlehen, Einheit, Immobilie
from app.services import anmietung, darlehensplan, uebersicht
from app.services import kategorien as K
from app.services.finanzierung import beleihung
from app.services.steuer import objekt_anteil

NULL = Decimal("0.00")


def anschaffungskosten_erwerb(e) -> tuple[Optional[Decimal], bool]:
    """Anschaffungskosten eines Erwerbs: Kaufpreis und Nebenkosten; bei Erbschaft oder Schenkung ohne Kaufpreis die
    AfA-Basis des Vorgängers (14.12.2026, wie im Portfoliobericht). Zweiter Wert: True, wenn die Vorgänger-Basis gilt."""
    if (e.art or "kauf") in ("erbschaft", "schenkung") and not e.kaufpreis:
        return (auf_cent(e.vorgaenger_afa_basis) if e.vorgaenger_afa_basis is not None else None), True
    return auf_cent(e.kaufpreis) + auf_cent(e.nebenkosten or 0), False


def anschaffungskosten(db: Session, immobilie: Immobilie, stichtag: Optional[date] = None) -> tuple[Optional[Decimal], list[str]]:
    hinweise: list[str] = []
    # Erwerbe nach dem Stichtag zählen nicht (Punkt 11, 07.12.2026: historische Kennzahlen ohne späteren Kaufpreis)
    erwerbe = {e.erwerb for e in db.query(Einheit).filter(Einheit.immobilie_id == immobilie.id)
               if e.erwerb is not None and (stichtag is None or e.erwerb.datum <= stichtag)}
    if not erwerbe:
        return None, ["Keine Anschaffungskosten bekannt; bitte einen Erwerb erfassen."]
    summe = NULL
    for e in erwerbe:
        anteil = objekt_anteil(e, immobilie.id)
        if anteil is None:
            return None, ["Ein Erwerb umfasst mehrere Objekte, die Kaufpreisanteile fehlen; die Anschaffungskosten lassen sich nicht aufteilen."]
        betrag, vorgaenger = anschaffungskosten_erwerb(e)
        summe += (betrag or 0) * anteil
        if e.nebenkosten is None and not vorgaenger:
            hinweise.append("Bei mindestens einem Erwerb fehlen die Nebenkosten; sie zählen mit 0 €.")
        if vorgaenger:
            hinweise.append("Unentgeltlicher Erwerb: Anschaffungskosten des Vorgängers (AfA-Basis)"
                            + ("" if betrag is not None else ", nicht erfasst; sie zählen mit 0 €")
                            + ". Renditen darauf sind nur eingeschränkt aussagekräftig.")
        elif (e.art or "kauf") in ("erbschaft", "schenkung"):
            hinweise.append("Unentgeltlicher Erwerb: Renditen auf die Anschaffungskosten sind hier wenig aussagekräftig.")
    return auf_cent(summe), list(dict.fromkeys(hinweise))


def _q(zaehler: Decimal, nenner: Optional[Decimal]) -> Optional[float]:
    return float(zaehler / nenner) if nenner and nenner > 0 else None


def objekt_kennzahlen(db: Session, immobilie: Immobilie, jahr: int, stichtag: date, basis: str = "anschaffung",
                      vorladen: dict | None = None) -> dict:
    bis = min(date(jahr, 12, 31), stichtag)
    ue = uebersicht.objekt_uebersicht(db, immobilie, jahr, stichtag, vorladen=vorladen)
    hinweise: list[str] = []
    nur_angemietet = anmietung.nur_angemietet(db, immobilie.id, bis)
    ak, h = anschaffungskosten(db, immobilie, bis)
    hinweise += ["Nur angemietet zur Untervermietung: keine Eigentumskennzahlen; nicht in den Portfolio-Renditen."] if nur_angemietet else h
    bel = beleihung(db, immobilie.id, bis)
    hinweise.extend(bel.hinweise)
    darlehen = list(db.query(Darlehen).filter(Darlehen.immobilie_id == immobilie.id))
    ursprung = sum((auf_cent(d.ursprungsbetrag or 0) for d in darlehen), NULL)
    if basis == "wert":
        grundlage = bel.wert_basis if bel.quelle else None
        eigenkapital = (grundlage - bel.restschuld_anzeige) if grundlage is not None and bel.restschuld_anzeige is not None else None
    else:
        grundlage = ak
        eigenkapital = (ak - ursprung) if ak is not None else None

    soll = Decimal(str(ue["einnahmen"]["soll_miete"]))
    gruppen = {g["gruppe"]: Decimal(str(g["betrag"])) for g in ue["ausgaben"]["gruppen"]}
    nicht_umlagefaehig = Decimal(str(ue["ausgaben"]["summe"])) - Decimal(str(ue["ausgaben"]["umlagefaehig"]))
    bewirtschaftung = nicht_umlagefaehig - gruppen.get(K.GRUPPE_FINANZIERUNG, NULL)
    kd = darlehensplan.kapitaldienst(db, immobilie.id, date(jahr, 1, 1), bis)
    kapitaldienst = kd.zinsen + kd.tilgung
    einnahmen = Decimal(str(ue["einnahmen"]["summe"]))
    cashflow = Decimal(str(ue["cashflow"]["nach_kapitaldienst"]))
    voll = bis == date(jahr, 12, 31)
    if not voll:
        hinweise.append("Laufendes Jahr: Die Werte reichen bis heute und sind nicht aufs Jahr hochgerechnet.")
    if eigenkapital is not None and eigenkapital <= 0:
        hinweise.append("Das Eigenkapital ist null oder negativ (Vollfinanzierung); eine Eigenkapitalrendite lässt sich nicht sinnvoll angeben.")
    ek = eigenkapital if eigenkapital is not None and eigenkapital > 0 else None
    return {
        "immobilie_id": immobilie.id,
        "name": immobilie.name,
        "basis": basis,
        "grundlage": float(grundlage) if grundlage is not None else None,
        "anschaffungskosten": float(ak) if ak is not None else None,
        "eigenkapital": float(eigenkapital) if eigenkapital is not None else None,
        "soll_kaltmiete": float(soll),
        "einnahmen": float(einnahmen),
        "bewirtschaftungskosten": float(bewirtschaftung),
        "kapitaldienst": float(kapitaldienst),
        "tilgung": float(kd.tilgung),
        "cashflow": float(cashflow),
        "bruttorendite": _q(soll, grundlage),
        "nettorendite": _q(soll - bewirtschaftung, grundlage),
        "kaufpreisfaktor": float(grundlage / soll) if (voll and grundlage and soll > 0) else None,
        "dscr": _q(einnahmen - bewirtschaftung, kapitaldienst),
        "ek_rendite": _q(cashflow, ek),
        "ek_rendite_mit_tilgung": _q(cashflow + kd.tilgung, ek),
        "vollstaendiges_jahr": voll,
        "nur_angemietet": nur_angemietet,
        "hinweise": hinweise + [x for x in ue["hinweise"] if "ohne Zuordnung" in x],
    }


SUMMEN = ("grundlage", "anschaffungskosten", "eigenkapital", "soll_kaltmiete", "einnahmen", "bewirtschaftungskosten", "kapitaldienst", "tilgung", "cashflow")


def portfolio(db: Session, jahr: int, stichtag: date, basis: str = "anschaffung") -> dict:
    immobilien = db.query(Immobilie).order_by(Immobilie.name).all()
    # 06.12.2026: Verträge und Ist-Daten einmal für alle Objekte laden, nicht je Objekt den ganzen Bestand.
    vorladen = uebersicht.vorladen_fuer(db, [i.id for i in immobilien])
    objekte = [objekt_kennzahlen(db, i, jahr, stichtag, basis, vorladen=vorladen) for i in immobilien]
    # Rein angemietete Objekte (Untervermietung) haben keine Eigentumsbasis und bleiben aus den Summen (Punkt 11).
    eigentum = [o for o in objekte if not o["nur_angemietet"]]
    s: dict = {}
    for f in SUMMEN:
        werte = [o[f] for o in eigentum]
        s[f] = None if any(w is None for w in werte) and f in ("grundlage", "anschaffungskosten", "eigenkapital") else round(sum(w or 0 for w in werte), 2)
    D = lambda x: Decimal(str(x)) if x is not None else None  # noqa: E731
    g, ek = D(s["grundlage"]), D(s["eigenkapital"])
    ek = ek if ek is not None and ek > 0 else None
    voll = all(o["vollstaendiges_jahr"] for o in eigentum) if eigentum else True
    s.update(
        bruttorendite=_q(D(s["soll_kaltmiete"]), g),
        nettorendite=_q(D(s["soll_kaltmiete"]) - D(s["bewirtschaftungskosten"]), g),
        kaufpreisfaktor=float(g / D(s["soll_kaltmiete"])) if (voll and g and s["soll_kaltmiete"] > 0) else None,
        dscr=_q(D(s["einnahmen"]) - D(s["bewirtschaftungskosten"]), D(s["kapitaldienst"])),
        ek_rendite=_q(D(s["cashflow"]), ek),
        ek_rendite_mit_tilgung=_q(D(s["cashflow"]) + D(s["tilgung"]), ek),
    )
    hinweise = [] if all(o["grundlage"] is not None for o in eigentum) else ["Bei mindestens einem Objekt fehlt die Basis; die Portfolio-Renditen sind nicht berechnet."]
    if len(eigentum) < len(objekte):
        hinweise.append("Nur angemietete Objekte (Untervermietung) sind in den Portfolio-Summen und -Renditen nicht enthalten.")
    return {"jahr": jahr, "basis": basis, "stichtag": min(date(jahr, 12, 31), stichtag), "objekte": objekte, "summe": s, "hinweise": hinweise}
