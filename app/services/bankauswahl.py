"""Auswahl von Einheiten für Unterlagen an die Bank: Positionen, Kaufpreis, Wert, Darlehen und Ertrag.

Ausgangspunkt sind gewählte Einheiten, auch aus mehreren Objekten. Positionen, Wert und Miete kommen aus
Banktabelle 1, damit Bericht und Tabellen dieselben Zahlen zeigen. Regeln:
- Kaufpreis: ganzer Erwerb voll, ein Teil nach Kaufpreisanteilen; fehlen sie, bleibt das Feld leer.
- Darlehen: nur solche, die mindestens eine gewählte Einheit finanzieren, je mit deren Anteil.
- Sind nur ganze Häuser gewählt, gelten für Restschuld und Wert dieselben Summen wie im Objektbericht.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.geld import auf_cent
from app.models import Darlehen, Einheit, Erwerb, Immobilie
from app.services import anmietung, banktabellen, kennzahlen
from app.services.einheitsnamen import intern
from app.services.finanzierung import NULL, ltv_wert, restschuld_zum
from app.services.finanzierung_auswahl import bestand_der_objekte, darlehen_der_einheiten


class KeineEinheit(ValueError):
    """Die Auswahl enthält keine vorhandene Einheit."""


@dataclass
class Position:
    name: str
    einheiten: list[Einheit]
    tabelle: dict  # Zeile aus Banktabelle 1
    erwerbe: list[Erwerb]
    kaufpreis: Decimal | None
    nebenkosten: Decimal | None
    vorgaengerbasis: Decimal | None  # unentgeltlicher Erwerb ohne Kaufpreis
    eigentuemer: list[tuple[str | None, str]]  # (Einheit, Eigentümer); Einheit nur bei Abweichungen
    hinweise: list[str] = field(default_factory=list)

    @property
    def wert(self) -> Decimal | None:
        betrag = (self.tabelle.get("ltv_details") or {}).get("betrag")
        return auf_cent(Decimal(str(betrag))) if betrag is not None else None


@dataclass
class Auswahl:
    stichtag: date
    einheiten: list[Einheit]
    objekte: list[Immobilie]
    bank: banktabellen.Ergebnis
    positionen: list[Position]
    darlehen: dict[int, tuple[Darlehen, Decimal, str | None]]
    restschuld: Decimal | None
    wert: Decimal | None
    wert_quelle: str | None  # nur, wenn alle Positionen dieselbe Grundlage haben

    @property
    def anteile(self) -> dict[int, Decimal]:
        return {i: anteil for i, (_, anteil, _) in self.darlehen.items()}

    @property
    def ltv(self) -> Decimal | None:
        return self.restschuld / self.wert if self.restschuld is not None and self.wert else None

    @property
    def jahresmiete(self) -> Decimal | None:
        werte = [p.tabelle["jahresnettokaltmiete"] for p in self.positionen]
        return None if any(w is None for w in werte) else sum(werte, NULL)

    def kennzahlen(self, db: Session, jahre: list[int]) -> dict[int, dict]:
        return kennzahlen.auswahl_je_jahr(db, self.einheiten, jahre, self.stichtag)


def _kauf(einheiten: list[Einheit], angemietet: anmietung.Phasen, stichtag: date) -> dict:
    ids = {e.id for e in einheiten}
    erwerbe = sorted({e.erwerb.id: e.erwerb for e in einheiten if e.erwerb is not None}.values(), key=lambda x: (x.datum, x.id))
    hinweise: list[str] = []
    kaufpreis: Decimal | None = NULL if erwerbe else None
    nebenkosten: Decimal | None = NULL if erwerbe else None
    vorgaenger: Decimal | None = None
    for e in einheiten:
        if e.erwerb is None:
            kaufpreis = nebenkosten = None
            hinweise.append(f"{intern(e)}: " + ("angemietet zur Untervermietung, kein Eigentum." if angemietet.zeitraum_am(e.id, stichtag) is not None
                                                else "Es ist kein Erwerb erfasst; der Kaufpreis fehlt."))
    for erwerb in erwerbe:
        anteil = kennzahlen.erwerbsanteil(erwerb, ids)
        if anteil is None:
            kaufpreis = nebenkosten = None
            hinweise.append(f"Der Erwerb vom {erwerb.datum:%d.%m.%Y} umfasst weitere Einheiten, die Kaufpreisanteile fehlen; der Kaufpreis lässt sich nicht aufteilen.")
            continue
        betrag, ist_vorgaenger = kennzahlen.anschaffungskosten_erwerb(erwerb)
        if ist_vorgaenger:
            if betrag is not None:
                vorgaenger = (vorgaenger or NULL) + auf_cent(betrag * anteil)
            continue
        if kaufpreis is not None:
            kaufpreis += auf_cent(Decimal(erwerb.kaufpreis or 0) * anteil)
        if erwerb.nebenkosten is None:
            nebenkosten = None
        elif nebenkosten is not None:
            nebenkosten += auf_cent(Decimal(erwerb.nebenkosten) * anteil)
    return dict(erwerbe=erwerbe, kaufpreis=kaufpreis, nebenkosten=nebenkosten, vorgaengerbasis=vorgaenger, hinweise=hinweise)


def _eigentuemer(db: Session, einheiten: list[Einheit], tag: date) -> list[tuple[str | None, str]]:
    je = [(intern(e), banktabellen._eigentuemer(db, e, tag) or "nicht erfasst") for e in einheiten]
    if len({text for _, text in je}) == 1:
        return [(None, je[0][1])]
    return list(je)


def laden(db: Session, stichtag: date, einheit_ids: list[int] | None = None, haeuser: list[int] | None = None,
          je_erwerb: bool = True) -> Auswahl:
    bank = banktabellen.berechnen(db, stichtag, einheit_ids, haeuser, je_erwerb=je_erwerb)
    ids = [e["id"] for e in bank.einheiten if e["ausgewaehlt"]]
    if not ids:
        raise KeineEinheit("Es ist keine Einheit ausgewählt.")
    alle = {e.id: e for e in db.query(Einheit).filter(Einheit.id.in_(ids))}
    einheiten = [alle[i] for i in ids]
    objekte = list(dict.fromkeys(e.immobilie for e in einheiten))
    angemietet = anmietung.Phasen(db, ids)

    positionen = []
    for z in bank.finanzierung:
        eigene = [alle[i] for i in z["einheit_ids"]]
        positionen.append(Position(name=z["kuerzel"] or intern(eigene[0]), einheiten=eigene, tabelle=z,
                                   eigentuemer=_eigentuemer(db, eigene, stichtag), **_kauf(eigene, angemietet, stichtag)))

    bestand = bestand_der_objekte(db, {o.id for o in objekte})
    # Vor dem Stichtag abgelöste Darlehen betreffen die Bank nicht mehr; ihre Raten stehen noch im Ertrag des Vorjahres.
    darlehen = {i: x for i, x in darlehen_der_einheiten(db, einheiten, bestand).items()
                if x[0].abgeloest_am is None or x[0].abgeloest_am > stichtag}

    restschuld: Decimal | None = None
    if all(z["restschuld"] is not None for z in bank.finanzierung):
        offen = [((restschuld_zum(d, stichtag) or NULL), anteil) for d, anteil, _ in darlehen.values()]
        restschuld = sum((rest if anteil == 1 else auf_cent(rest * anteil) for rest, anteil in offen), NULL)

    quellen = {p.tabelle["ltv_quelle"] for p in positionen}
    if all({e.id for e in bestand[o.id]} <= set(ids) for o in objekte):  # nur ganze Häuser: wie im Objektbericht
        werte = [ltv_wert(db, stichtag, immobilie_id=o.id) for o in objekte]
        betraege, quellen = [w.betrag for w in werte], {w.quelle for w in werte}
    else:
        betraege = [p.wert for p in positionen]
    wert = None if any(b is None for b in betraege) else sum((b for b in betraege if b is not None), NULL)
    return Auswahl(stichtag, einheiten, objekte, bank, positionen, darlehen, restschuld, wert, quellen.pop() if len(quellen) == 1 else None)
