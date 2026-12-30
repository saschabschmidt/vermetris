"""Rendite-Kennzahlen je Einheit, Erwerb, Objekt und Portfolio.

Bezug auf die Anschaffungskosten einschließlich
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

Je Einheit und je Erwerb (auswahl_kennzahlen): Beträge mit Einheitsbezug zählen voll.
Ein Darlehen für mehrere Einheiten und Ausgaben zu einem Erwerb teilen sich nach
Kaufpreisanteil auf (wie die Beleihung je Einheit), gemeinsame Kosten des Hauses nach
Wohnfläche. Fehlt dafür eine Wohnfläche, bleiben die davon abhängigen Werte leer.
Alle Einheiten eines Objekts zusammen ergeben genau die Werte des Objekts.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session

from app.geld import auf_cent
from app.models import Darlehen, Einheit, Immobilie
from app.services import anmietung, darlehensplan, uebersicht
from app.services import kategorien as K
from app.services.banktabellen import erwerb_namen
from app.services.finanzierung import am_objekt, beleihung, gewicht, objekt_betrag
from app.services.ruecklagen import OHNE_FLAECHE
from app.services.steuer import kaufpreisanteile_vollstaendig, objekt_anteil

NULL = Decimal("0.00")
ERSATZ_HINWEIS = "Beiträge zum Tilgungsersatz mindern den Cashflow. Der DSCR rechnet nur mit Zins und Tilgung."
VERTEILT = ("einnahmen", "ausgaben", "bewirtschaftung", "ursprung", "zinsen", "zinsen_offen", "tilgung", "sondertilgung",
            "ersatz_beitraege", "ersatz_auszahlungen")


def anschaffungskosten_erwerb(e) -> tuple[Optional[Decimal], bool]:
    """Anschaffungskosten eines Erwerbs: Kaufpreis und Nebenkosten; bei Erbschaft oder Schenkung ohne Kaufpreis die
    AfA-Basis des Vorgängers (wie im Portfoliobericht). Zweiter Wert: True, wenn die Vorgänger-Basis gilt."""
    if (e.art or "kauf") in ("erbschaft", "schenkung") and not e.kaufpreis:
        return (auf_cent(e.vorgaenger_afa_basis) if e.vorgaenger_afa_basis is not None else None), True
    return auf_cent(e.kaufpreis) + auf_cent(e.nebenkosten or 0), False


def anschaffungskosten(db: Session, immobilie: Immobilie, stichtag: Optional[date] = None) -> tuple[Optional[Decimal], list[str]]:
    hinweise: list[str] = []
    # Erwerbe nach dem Stichtag zählen nicht (historische Kennzahlen ohne späteren Kaufpreis)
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


def anteil_der_auswahl(betroffen: tuple[int, ...] | None, gewaehlt: set[int], einheiten: list[Einheit]) -> tuple[Optional[Decimal], Optional[str]]:
    """Anteil der gewählten Einheiten an einem Betrag und die Grundlage (None = voll oder gar nicht).

    `betroffen`: Einheiten, zu denen der Betrag gehört; None = das ganze Haus mit allen `einheiten`."""
    ids = set(betroffen) if betroffen is not None else {e.id for e in einheiten}
    if not ids & gewaehlt:
        return Decimal(0), None
    if ids <= gewaehlt:
        return Decimal(1), None
    gruppe = [e for e in einheiten if e.id in ids]
    if betroffen is not None:
        anteile = [gewicht(e, gruppe) for e in gruppe if e.id in gewaehlt]
        return sum((a for a, _ in anteile), Decimal(0)), anteile[0][1]
    mit_flaeche = [e for e in gruppe if (e.typ or "").strip().lower() not in OHNE_FLAECHE]
    if not mit_flaeche:  # nur Stellplätze und Garagen
        return Decimal(len(ids & gewaehlt)) / len(ids), "gleichen Teilen"
    if any(not e.flaeche for e in mit_flaeche):
        return None, None
    gesamt = sum((Decimal(str(e.flaeche)) for e in mit_flaeche), Decimal(0))
    return sum((Decimal(str(e.flaeche)) for e in mit_flaeche if e.id in gewaehlt), Decimal(0)) / gesamt, "Wohnfläche"


def erwerbsanteil(erwerb, ids: set[int]) -> Optional[Decimal]:
    """Anteil der Einheiten am Kaufpreis ihres Erwerbs: alle Einheiten = 1, ein Teil nach Kaufpreisanteilen; None = Anteile fehlen."""
    eigene = [x for x in erwerb.einheiten if x.id in ids]
    if len(eigene) == len(erwerb.einheiten):
        return Decimal(1)
    if not kaufpreisanteile_vollstaendig(erwerb.einheiten):
        return None
    return sum((x.kaufpreisanteil or NULL for x in eigene), NULL) / sum((x.kaufpreisanteil or NULL for x in erwerb.einheiten), NULL)


def _anschaffungskosten_auswahl(einheiten: list[Einheit], bis: date) -> tuple[Optional[Decimal], list[str]]:
    """Anschaffungskosten der gewählten Einheiten: ganzer Erwerb voll, Teil eines Erwerbs nach Kaufpreisanteilen."""
    if any(e.erwerb is None or e.erwerb.datum > bis for e in einheiten):
        return None, ["Keine Anschaffungskosten bekannt; bitte einen Erwerb erfassen." if any(e.erwerb is None for e in einheiten)
                      else "Der Erwerb liegt nach dem gewählten Zeitraum."]
    ids = {e.id for e in einheiten}
    summe, hinweise = NULL, []
    for erwerb in {e.erwerb.id: e.erwerb for e in einheiten if e.erwerb is not None}.values():
        betrag, vorgaenger = anschaffungskosten_erwerb(erwerb)
        anteil = erwerbsanteil(erwerb, ids)
        if anteil is None:
            return None, ["Der Erwerb umfasst mehrere Einheiten, die Kaufpreisanteile fehlen; die Anschaffungskosten lassen sich nicht aufteilen."]
        summe += (betrag or 0) * anteil
        if vorgaenger:
            hinweise.append("Unentgeltlicher Erwerb: Es gelten die Anschaffungskosten des Vorgängers (AfA-Basis)"
                            + ("." if betrag is not None else "; sie sind nicht erfasst und zählen mit 0 €."))
        elif erwerb.nebenkosten is None:
            hinweise.append("Die Nebenkosten des Erwerbs fehlen; sie zählen mit 0 €.")
    return auf_cent(summe), hinweise


def auswahl_kennzahlen(einheiten: list[Einheit], uebersichten: dict[int, dict], bestand: dict[int, list[Einheit]],
                       jahr: int, stichtag: date) -> dict:
    """Kennzahlen einer Auswahl von Einheiten, auch aus mehreren Objekten.

    `uebersichten`: objekt_uebersicht je Objekt; `bestand`: alle Einheiten je Objekt.
    """
    bis = min(date(jahr, 12, 31), stichtag)
    voll = bis == date(jahr, 12, 31)
    gewaehlt = {e.id for e in einheiten}
    ak, hinweise = _anschaffungskosten_auswahl(einheiten, bis)
    werte = dict.fromkeys(VERTEILT, Decimal(0))
    soll = NULL
    unbekannt = False
    grundlagen: set[tuple[bool, str]] = set()
    for objekt_id in dict.fromkeys(e.immobilie_id for e in einheiten):
        ue = uebersichten[objekt_id]
        soll += sum((Decimal(str(z["einnahmen"]["soll_miete"])) for z in ue["einheiten"] if z["einheit_id"] in gewaehlt), NULL)
        for posten in ue["posten"]:
            if not any(getattr(posten, f) for f in VERTEILT):
                continue
            anteil, grundlage = anteil_der_auswahl(posten.einheiten, gewaehlt, bestand[objekt_id])
            if anteil is None:
                unbekannt = True
                continue
            if grundlage is not None:
                grundlagen.add((posten.einheiten is None, grundlage))
            for f in VERTEILT:
                werte[f] += getattr(posten, f) * anteil
    w = {f: auf_cent(x) for f, x in werte.items()}
    ertrag: list[str] = []  # Hinweise zu Einnahmen, Kosten und Kapitaldienst; die übrigen betreffen nur die Renditen
    for haus, grundlage in sorted(grundlagen):
        ertrag.append(f"Gemeinsame Kosten des Hauses sind anteilig nach {grundlage} enthalten." if haus
                        else f"Darlehen und Kosten für mehrere Einheiten sind anteilig nach {grundlage} enthalten (Vorschlag).")
    if unbekannt:
        ertrag.append("Gemeinsame Kosten des Hauses lassen sich nicht aufteilen, weil Wohnflächen fehlen. Kosten, Cashflow und die davon abhängigen Kennzahlen bleiben leer.")
    if not voll:
        ertrag.append("Laufendes Jahr: Die Werte reichen bis heute und sind nicht aufs Jahr hochgerechnet.")
    hinweise += ertrag
    unterjaehrig = any(e.erwerb is not None and date(jahr, 1, 1) < e.erwerb.datum <= bis for e in einheiten)
    if unterjaehrig:
        hinweise.append(f"Erwerb im Laufe des Jahres {jahr}: Die Renditen beziehen sich nur auf einen Teil des Jahres.")
    eigenkapital = ak - w["ursprung"] if ak is not None else None
    if eigenkapital is not None and eigenkapital <= 0:
        hinweise.append("Das Eigenkapital ist null oder negativ (Vollfinanzierung); eine Eigenkapitalrendite lässt sich nicht sinnvoll angeben.")
    ek = eigenkapital if eigenkapital is not None and eigenkapital > 0 else None
    if w["ersatz_beitraege"]:
        hinweise.append(ERSATZ_HINWEIS)
        ertrag.append(ERSATZ_HINWEIS)
    kapitaldienst = w["zinsen"] + w["tilgung"]
    bewirtschaftung = None if unbekannt else w["bewirtschaftung"]
    cashflow = None if unbekannt else w["einnahmen"] - w["ausgaben"] - w["zinsen_offen"] - w["tilgung"] - w["sondertilgung"] - w["ersatz_beitraege"] + w["ersatz_auszahlungen"]

    def zahl(x: Optional[Decimal]) -> Optional[float]:
        return float(x) if x is not None else None

    return {
        "grundlage": zahl(ak),
        "anschaffungskosten": zahl(ak),
        "eigenkapital": zahl(eigenkapital),
        "soll_kaltmiete": float(soll),
        "einnahmen": float(w["einnahmen"]),
        "bewirtschaftungskosten": zahl(bewirtschaftung),
        "kapitaldienst": float(kapitaldienst),
        "tilgung": float(w["tilgung"]),
        "tilgungsersatz": float(w["ersatz_beitraege"]),
        "cashflow": zahl(cashflow),
        "bruttorendite": _q(soll, ak),
        "nettorendite": _q(soll - bewirtschaftung, ak) if bewirtschaftung is not None else None,
        "kaufpreisfaktor": float(ak / soll) if voll and not unterjaehrig and ak and soll > 0 else None,
        "dscr": _q(w["einnahmen"] - bewirtschaftung, kapitaldienst) if bewirtschaftung is not None else None,
        "ek_rendite": _q(cashflow, ek) if cashflow is not None else None,
        "ek_rendite_mit_tilgung": _q(cashflow + w["tilgung"] + w["ersatz_beitraege"], ek) if cashflow is not None else None,
        "vollstaendiges_jahr": voll,
        "hinweise": list(dict.fromkeys(hinweise)),
        "hinweise_ertrag": ertrag,
    }


def _ist_daten(db: Session, objekte: dict[int, Immobilie]) -> tuple[Callable[[int, date], dict[int, dict]], dict[int, list[Einheit]]]:
    """Übersicht je Objekt für beliebige Jahre aus einmal geladenen Ist-Daten, dazu alle Einheiten je Objekt."""
    vorladen = uebersicht.vorladen_fuer(db, list(objekte))
    bestand: dict[int, list[Einheit]] = {i: [] for i in objekte}
    for e in vorladen["einheiten"]:
        bestand[e.immobilie_id].append(e)

    def uebersichten(jahr: int, stichtag: date) -> dict[int, dict]:
        return {i: uebersicht.objekt_uebersicht(db, o, jahr, stichtag, vorladen=vorladen) for i, o in objekte.items()}

    return uebersichten, bestand


def auswahl_je_jahr(db: Session, einheiten: list[Einheit], jahre: Iterable[int], stichtag: date) -> dict[int, dict]:
    """Kennzahlen einer Auswahl für mehrere Jahre; die Ist-Daten werden nur einmal geladen."""
    uebersichten, bestand = _ist_daten(db, {e.immobilie_id: e.immobilie for e in einheiten})
    return {jahr: auswahl_kennzahlen(einheiten, uebersichten(jahr, stichtag), bestand, jahr, stichtag) for jahr in jahre}


def gruppen_im_jahr(db: Session, gruppen: list[list[Einheit]], jahr: int, stichtag: date) -> list[dict]:
    """Kennzahlen mehrerer Auswahlen für ein Jahr; die Ist-Daten werden nur einmal geladen."""
    objekte = {e.immobilie_id: e.immobilie for gruppe in gruppen for e in gruppe}
    uebersichten, bestand = _ist_daten(db, objekte)
    werte = uebersichten(jahr, stichtag)
    return [auswahl_kennzahlen(gruppe, werte, bestand, jahr, stichtag) for gruppe in gruppen]


def je_einheit_und_erwerb(db: Session, uebersichten: dict[int, dict], einheiten: list[Einheit], jahr: int, stichtag: date) -> tuple[list[dict], list[dict]]:
    """Kennzahlen aller Einheiten und aller Erwerbe bis zum Stichtag; Erwerbe nach Datum."""
    bis = min(date(jahr, 12, 31), stichtag)
    bestand: dict[int, list[Einheit]] = {}
    for e in einheiten:
        bestand.setdefault(e.immobilie_id, []).append(e)
    angemietet = anmietung.Phasen(db, [e.id for e in einheiten])
    je_einheit = []
    for e in einheiten:
        nur_angemietet = angemietet.zeitraum_am(e.id, bis) is not None
        k = auswahl_kennzahlen([e], uebersichten, bestand, jahr, stichtag)
        if nur_angemietet:
            k["hinweise"] = ["Angemietet zur Untervermietung: keine Eigentumskennzahlen."]
        je_einheit.append({"einheit_id": e.id, "immobilie_id": e.immobilie_id, "erwerb_id": e.erwerb_id, "nur_angemietet": nur_angemietet, **k})
    erwerbe = {e.erwerb.id: e.erwerb for e in einheiten if e.erwerb is not None and e.erwerb.datum <= bis}
    namen = erwerb_namen(list(erwerbe.values()))
    je_erwerb = []
    for erwerb in sorted(erwerbe.values(), key=lambda x: (x.datum, x.id)):
        eigene = [e for e in einheiten if e.erwerb_id == erwerb.id]
        je_erwerb.append({"erwerb_id": erwerb.id, "name": namen[erwerb.id], "datum": erwerb.datum, "einheit_ids": [e.id for e in eigene],
                          **auswahl_kennzahlen(eigene, uebersichten, bestand, jahr, stichtag)})
    return je_einheit, je_erwerb


def objekt_kennzahlen(db: Session, immobilie: Immobilie, jahr: int, stichtag: date, basis: str = "anschaffung",
                      vorladen: dict | None = None, ue: dict | None = None) -> dict:
    bis = min(date(jahr, 12, 31), stichtag)
    if ue is None:
        ue = uebersicht.objekt_uebersicht(db, immobilie, jahr, stichtag, vorladen=vorladen)
    hinweise: list[str] = []
    nur_angemietet = anmietung.nur_angemietet(db, immobilie.id, bis)
    ak, h = anschaffungskosten(db, immobilie, bis)
    hinweise += ["Nur angemietet zur Untervermietung: keine Eigentumskennzahlen; nicht in den Portfolio-Renditen."] if nur_angemietet else h
    bel = beleihung(db, immobilie.id, bis)
    hinweise.extend(bel.hinweise)
    ursprung = sum((objekt_betrag(d, auf_cent(d.ursprungsbetrag or 0), immobilie.id)
                    for d in db.query(Darlehen).filter(am_objekt([immobilie.id]))), NULL)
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
    beitraege = Decimal(str(ue["tilgungsersatz"]["beitraege"]))
    if beitraege:
        hinweise.append(ERSATZ_HINWEIS)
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
        "tilgungsersatz": float(beitraege),
        "cashflow": float(cashflow),
        "bruttorendite": _q(soll, grundlage),
        "nettorendite": _q(soll - bewirtschaftung, grundlage),
        "kaufpreisfaktor": float(grundlage / soll) if (voll and grundlage and soll > 0) else None,
        "dscr": _q(einnahmen - bewirtschaftung, kapitaldienst),
        "ek_rendite": _q(cashflow, ek),
        "ek_rendite_mit_tilgung": _q(cashflow + kd.tilgung + beitraege, ek),
        "vollstaendiges_jahr": voll,
        "nur_angemietet": nur_angemietet,
        "hinweise": hinweise + [x for x in ue["hinweise"] if "ohne Zuordnung" in x],
    }


SUMMEN = ("grundlage", "anschaffungskosten", "eigenkapital", "soll_kaltmiete", "einnahmen", "bewirtschaftungskosten", "kapitaldienst", "tilgung", "tilgungsersatz", "cashflow")


def portfolio(db: Session, jahr: int, stichtag: date, basis: str = "anschaffung", mit_einheiten: bool = False) -> dict:
    """`mit_einheiten`: zusätzlich je Einheit und je Erwerb, immer bezogen auf die Anschaffungskosten."""
    immobilien = db.query(Immobilie).order_by(Immobilie.name).all()
    # Verträge und Ist-Daten einmal für alle Objekte laden, nicht je Objekt den ganzen Bestand.
    vorladen = uebersicht.vorladen_fuer(db, [i.id for i in immobilien])
    uebersichten = {i.id: uebersicht.objekt_uebersicht(db, i, jahr, stichtag, vorladen=vorladen) for i in immobilien}
    objekte = [objekt_kennzahlen(db, i, jahr, stichtag, basis, ue=uebersichten[i.id]) for i in immobilien]
    # Rein angemietete Objekte (Untervermietung) haben keine Eigentumsbasis und bleiben aus den Summen.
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
        ek_rendite_mit_tilgung=_q(D(s["cashflow"]) + D(s["tilgung"]) + D(s["tilgungsersatz"]), ek),
    )
    hinweise = [] if all(o["grundlage"] is not None for o in eigentum) else ["Bei mindestens einem Objekt fehlt die Basis; die Portfolio-Renditen sind nicht berechnet."]
    if len(eigentum) < len(objekte):
        hinweise.append("Nur angemietete Objekte (Untervermietung) sind in den Portfolio-Summen und -Renditen nicht enthalten.")
    ergebnis = {"jahr": jahr, "basis": basis, "stichtag": min(date(jahr, 12, 31), stichtag), "objekte": objekte, "summe": s, "hinweise": hinweise}
    if mit_einheiten:
        ergebnis["einheiten"], ergebnis["erwerbe"] = je_einheit_und_erwerb(db, uebersichten, vorladen["einheiten"], jahr, stichtag)
    return ergebnis
