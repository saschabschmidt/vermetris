"""Zinsszenarien zum Ende der Zinsbindung (Anschlussfinanzierung).

Je laufendem Darlehen: Restschuld am Ende der Zinsbindung und Anschlussrate bei angenommenen
Zinssätzen. Die Anschlussrate ist eine Annuität aus Restschuld × (Zinssatz + anfängliche
Tilgung) / 12, wie Banken sie für Anschlussangebote üblicherweise ansetzen.

Kapitaldienstdeckung (DSCR) je Objekt und Portfolio: Ertrag des letzten vollen Jahres (beide
Sichten der Finanzierungsanalyse: Zahlungsfluss und Nettokaltmiete) geteilt durch den
Jahreskapitaldienst aus den Monatsraten (× 12). Im Szenario werden alle Darlehen mit
Zinsbindungsende gleichzeitig auf die Anschlussrate gesetzt (ungünstigster Fall).
Rechnerische Übersicht, keine Finanzierungsberatung.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app import zeitbasis
from app.geld import auf_cent
from app.models import Darlehen, Immobilie
from app.services import darlehensplan as dp
from app.services import finanzierung, finanzierungsanalyse

NULL = Decimal("0.00")
STANDARD_ZINSSAETZE = [Decimal(3), Decimal(4), Decimal(5), Decimal(6)]
STANDARD_TILGUNG = Decimal(2)


@dataclass
class Ergebnis:
    stichtag: date
    zinssaetze: list[Decimal]
    tilgung: Decimal
    basisjahr: int
    darlehen: list[dict] = field(default_factory=list)
    objekte: list[dict] = field(default_factory=list)
    portfolio: dict | None = None
    hinweise: list[str] = field(default_factory=list)


def _euro(betrag: Decimal) -> str:
    return f"{betrag:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def anschlussrate(restschuld: Decimal, zinssatz: Decimal, tilgung: Decimal) -> Decimal:
    """Monatsrate einer Annuität: Restschuld × (Zins + Tilgung) / 100 / 12, auf Cent gerundet."""
    return auf_cent(restschuld * (zinssatz + tilgung) / Decimal(1200))


def _laufend(d: Darlehen, heute: date) -> bool:
    beginn = dp.effektiver_beginn(d)
    if beginn is not None and beginn > heute:
        return False
    return d.abgeloest_am is None or d.abgeloest_am > heute


def _darlehen(db: Session, d: Darlehen, heute: date, zinssaetze: list[Decimal], tilgung: Decimal, bezeichnung: str) -> dict:
    plan = dp.berechnen(d)
    hinweise: list[str] = []
    rate = dp.rate_am(d, heute, plan) if plan.quelle == "plan" else (auf_cent(d.rate) if d.rate is not None else None)
    # Für den Kapitaldienst zählt in einer Ratenaussetzung die reguläre Rate, sonst wäre die DSCR zu günstig.
    rate_kapitaldienst = rate
    if rate is not None and rate == 0 and plan.quelle == "plan" and plan.rate:
        rate_kapitaldienst = auf_cent(plan.rate)
        hinweise.append("Ratenaussetzung: Die Rate ist derzeit 0 €; der Kapitaldienst rechnet mit der regulären Rate "
                        f"von {_euro(rate_kapitaldienst)}. Ausgesetzte Zinsen werden der Restschuld zugeschlagen.")
    perioden = sorted(getattr(d, "zinsperioden", []) or [], key=lambda p: p.beginn)
    aktuell = next((p for p in perioden if p.beginn <= heute <= p.ende), None)
    zins = Decimal(str(aktuell.zinssatz)) if aktuell else (Decimal(str(d.zinssatz)) if d.zinssatz is not None else None)
    # Zinsbindungsende wie in der Planansicht; nur wenn es abgelaufen ist und schon eine neue Zinsperiode
    # läuft, gilt deren Ende (die Anschlusskondition ist dann die laufende Periode).
    bindung = d.end_zinsbindung
    if aktuell is not None and (bindung is None or bindung < heute):
        bindung = aktuell.ende
        hinweise.append(f"Zinsbindungsende aus der laufenden Zinsperiode ({aktuell.beginn:%d.%m.%Y} bis {aktuell.ende:%d.%m.%Y}).")
    zeile = dict(darlehen_id=d.id, immobilie_id=d.immobilie_id, immobilie_ids=list(finanzierung.objekt_anteile(d)), bezeichnung=bezeichnung, end_zinsbindung=bindung,
                 zinssatz=zins, rate_heute=rate, restschuld_zinsbindungsende=None, im_szenario=False,
                 szenarien=[], hinweise=hinweise, _rate_kapitaldienst=rate_kapitaldienst, _darlehen=d)
    if aufteilung := finanzierung.objekt_anteile_text(db, d):
        hinweise.append(f"Finanziert Einheiten in mehreren Objekten: {aufteilung}. Im Kapitaldienst je Objekt zählt der Anteil.")
    if rate is None:
        hinweise.append("Die aktuelle Rate ist unbekannt.")
    if bindung is None:
        hinweise.append("Kein Ende der Zinsbindung erfasst; das Darlehen bleibt im Szenario unverändert.")
        return zeile
    # Eine Zinsperiode, die über das Bindungsende hinausreicht, ist eine schon vereinbarte Anschlusskondition
    # (auch wenn sie überlappt oder mit einer Lücke beginnt).
    folge = next((p for p in perioden if p.ende > bindung), None)
    if folge is not None:
        hinweise.append(f"Anschlusskondition ab {max(folge.beginn, bindung):%d.%m.%Y} bereits erfasst "
                        f"({str(Decimal(str(folge.zinssatz)).normalize()).replace('.', ',')} %); im Szenario unverändert.")
        return zeile
    stichtag = bindung
    if bindung < heute:
        hinweise.append(f"Die Zinsbindung endete am {bindung:%d.%m.%Y}; bitte die Anschlusskondition erfassen. "
                        "Grundlage ist die heutige Restschuld.")
        stichtag = heute
    if plan.quelle == "keiner" and stichtag != heute:
        hinweise.append("Ohne Tilgungsplan ist die Restschuld am Ende der Zinsbindung unbekannt.")
        return zeile
    if d.laufzeitende is not None and d.laufzeitende <= bindung:
        hinweise.append("Die Laufzeit endet spätestens mit der Zinsbindung; keine Anschlussfinanzierung nötig.")
        return zeile
    rest = dp.stichtagssaldo(d, stichtag, plan)
    zeile["restschuld_zinsbindungsende"] = rest
    if rest is None:
        hinweise.append("Die Restschuld am Ende der Zinsbindung ist unbekannt.")
        return zeile
    if rest <= 0:
        hinweise.append("Zum Ende der Zinsbindung getilgt.")
        return zeile
    if (d.art or "annuitaet") == "endfaellig":
        hinweise.append("Endfälliges Darlehen: Das Szenario rechnet trotzdem mit der angegebenen Tilgung.")
    zeile["im_szenario"] = True
    for z in zinssaetze:
        neu = anschlussrate(rest, z, tilgung)
        zeile["szenarien"].append(dict(zinssatz=z, rate=neu,
                                       differenz=neu - rate_kapitaldienst if rate_kapitaldienst is not None else None))
    return zeile


def _ertrag(db: Session, immobilie_id: int | None, jahr: int, heute: date) -> tuple[Decimal | None, Decimal | None, list[str]]:
    analyse = finanzierungsanalyse.berechnen(db, immobilie_id, heute=heute)
    eintrag = next((e for e in analyse["dscr"] if e["jahr"] == jahr), None)
    if eintrag is None or eintrag["einnahmen_zahlungsfluss"] is None:
        return None, None, [f"Für {jahr} sind keine Miet- oder Bewirtschaftungsbewegungen erfasst; DSCR nicht berechenbar."]
    fluss = eintrag["einnahmen_zahlungsfluss"] - eintrag["ausgaben_zahlungsfluss"]
    kalt = (eintrag["einnahmen_kaltmiete"] - eintrag["ausgaben_kaltmiete"]) if eintrag["einnahmen_kaltmiete"] is not None else None
    hinweise = [h for h in eintrag["hinweise"] if h.startswith("Nettokaltmiete:")]
    return fluss, kalt, hinweise


def _quote(ertrag: Decimal | None, kapitaldienst: Decimal | None) -> Decimal | None:
    if ertrag is None or kapitaldienst is None or kapitaldienst <= 0:
        return None
    return (ertrag / kapitaldienst).quantize(Decimal("0.01"))


def _kapitaldienst(db: Session, name: str, immobilie_id: int | None, zeilen: list[dict], zinssaetze: list[Decimal],
                   jahr: int, heute: date) -> dict:
    def anteil(z: dict, betrag: Decimal) -> Decimal:
        return finanzierung.objekt_betrag(z["_darlehen"], betrag, immobilie_id)

    fluss, kalt, hinweise = _ertrag(db, immobilie_id, jahr, heute)
    raten = [None if z["_rate_kapitaldienst"] is None else anteil(z, z["_rate_kapitaldienst"]) for z in zeilen]
    bekannt = [r for r in raten if r is not None]
    heute_jahr = sum(bekannt, NULL) * 12 if len(bekannt) == len(raten) else None
    if heute_jahr is None:
        hinweise.append("Mindestens eine aktuelle Rate ist unbekannt; der Kapitaldienst fehlt.")
    szenarien = []
    for i, zins in enumerate(zinssaetze):
        if heute_jahr is None:
            kd = None
        else:
            kd = sum((anteil(z, z["szenarien"][i]["rate"] if z["im_szenario"] else z["_rate_kapitaldienst"]) for z in zeilen), NULL) * 12
        szenarien.append(dict(zinssatz=zins, kapitaldienst=kd, dscr_zahlungsfluss=_quote(fluss, kd), dscr_kaltmiete=_quote(kalt, kd)))
    return dict(immobilie_id=immobilie_id, name=name, kapitaldienst_heute=heute_jahr, ertrag_zahlungsfluss=fluss,
                ertrag_kaltmiete=kalt, dscr_zahlungsfluss_heute=_quote(fluss, heute_jahr),
                dscr_kaltmiete_heute=_quote(kalt, heute_jahr), szenarien=szenarien, hinweise=hinweise)


def berechnen(db: Session, *, immobilie_id: int | None = None, zinssaetze: list[Decimal] | None = None,
              tilgung: Decimal | None = None, heute: date | None = None) -> Ergebnis:
    heute = heute or zeitbasis.heute()
    zinssaetze = sorted(set(zinssaetze or STANDARD_ZINSSAETZE))
    tilgung = STANDARD_TILGUNG if tilgung is None else tilgung
    ergebnis = Ergebnis(stichtag=heute, zinssaetze=zinssaetze, tilgung=tilgung, basisjahr=heute.year - 1)
    q = db.query(Darlehen)
    if immobilie_id is not None:
        q = q.filter(finanzierung.am_objekt([immobilie_id]))
    darlehen = [d for d in q.order_by(Darlehen.id) if _laufend(d, heute)]
    namen = finanzierungsanalyse._bezeichnungen(db, darlehen)
    ergebnis.darlehen = [_darlehen(db, d, heute, zinssaetze, tilgung, namen[d.id]) for d in darlehen]
    ergebnis.darlehen.sort(key=lambda z: (z["end_zinsbindung"] is None, z["end_zinsbindung"] or date.max, z["darlehen_id"]))
    objekt_ids = sorted({i for z in ergebnis.darlehen for i in z["immobilie_ids"]} if immobilie_id is None
                        else {immobilie_id} if ergebnis.darlehen else set())
    immobilien = {i.id: i for i in db.query(Immobilie).filter(Immobilie.id.in_(objekt_ids))} if objekt_ids else {}
    for oid in objekt_ids:
        zeilen = [z for z in ergebnis.darlehen if oid in z["immobilie_ids"]]
        ergebnis.objekte.append(_kapitaldienst(db, immobilien[oid].name, oid, zeilen, zinssaetze, ergebnis.basisjahr, heute))
    ergebnis.objekte.sort(key=lambda o: o["name"])
    if immobilie_id is None and ergebnis.darlehen:
        ergebnis.portfolio = _kapitaldienst(db, "Portfolio", None, ergebnis.darlehen, zinssaetze, ergebnis.basisjahr, heute)
    ergebnis.hinweise = [
        f"Anschlussrate = Restschuld am Ende der Zinsbindung × (Zinssatz + {str(tilgung.normalize()).replace('.', ',')} % "
        "anfängliche Tilgung) / 12.",
        "Im Szenario enden alle Zinsbindungen gleichzeitig (ungünstigster Fall); Darlehen ohne Zinsbindungsende "
        "oder mit bereits erfasster Anschlusskondition bleiben unverändert.",
        f"DSCR = Ertrag {ergebnis.basisjahr} (Zahlungsfluss bzw. Nettokaltmiete wie in der Finanzierungsanalyse) / "
        "Jahreskapitaldienst aus den Monatsraten × 12 (planbasiert; die DSCR der Finanzierungsanalyse nutzt die "
        "tatsächlich gezahlten Raten und kann abweichen).",
        "Im Portfolio zählt der Ertrag aller Objekte, auch der Objekte ohne Darlehen.",
        "Rechnerische Übersicht aus erfassten Daten – keine Finanzierungsberatung; Bankberechnungen können abweichen.",
    ]
    return ergebnis
