"""Gemeinsame Finanzkennzahlen: Wertbasis, Restschuld und Beleihung (LTV).

Eine Funktion für Startseite, Finanzierungsseite und Bankbericht, damit alle
denselben Wert zeigen.

Wertbasis zum Stichtag: neueste Bewertung bis zum Stichtag, sonst Kaufpreis aus
den Erwerben (ohne Nebenkosten). LTV = Restschuld / Wertbasis.

Je Einheit: Eine ETW wird gekauft und beliehen, nicht das
Haus. Finanziert ein Darlehen mehrere Einheiten (nicht aufgeteiltes MFH,
Paketkauf), wird die Restschuld nach Kaufpreisanteil aufgeteilt, ersatzweise nach
Fläche, sonst zu gleichen Teilen – als Vorschlag gekennzeichnet.

Wertbasis des LTV: Die Einstellung kennzahl_einstellungen.ltv_wertbasis legt
fest, welche Wertbasis der LTV verwendet (Standard „bewertung“ = bisheriges Verhalten).
Nur der LTV ändert sich; Beleihung.wert_basis/quelle bleiben unverändert, damit
app/services/kennzahlen.py Renditen und Kaufpreisfaktor weiter korrekt rechnet (ein
Ertragswert dort wäre zirkulär). Zentrale Funktion: ltv_wert().
"""
from __future__ import annotations

from dataclasses import dataclass, field, fields
from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import zeitbasis
from app.geld import auf_cent
from app.models import Ausgabe, Darlehen, Einheit, Immobilie
from app.models_extensions import BankZuordnung, Bewertung, KennzahlEinstellung
from app.services import darlehensplan
from app.services.erwerbe import kauf_je_objekt

NULL = Decimal("0.00")

GUTACHTEN_VORRANG_JAHRE = 2  # Gutachten höchstens so alt, um als LTV-Wertbasis zu gewinnen
LTV_QUELLEN = ("ertragswert", "gutachten", "bewertung", "kaufpreis")
LTV_KUERZEL = {"ertragswert": "E", "gutachten": "G", "bewertung": "B", "kaufpreis": "K"}


def ltv_kuerzel(quelle: Optional[str]) -> Optional[str]:
    """Kürzel der LTV-Quelle an der einzelnen Zeile: E | G | B | K."""
    return LTV_KUERZEL.get(quelle) if quelle else None


def ltv_wertbasis(db: Session) -> str:
    """Eingestellte Wertbasis des LTV; Standard und Fallback: „bewertung“."""
    e = db.get(KennzahlEinstellung, 1)
    if e is not None and e.ltv_wertbasis in ("bewertung", "ertragswert"):
        return e.ltv_wertbasis
    return "bewertung"


def ltv_legende() -> str:
    return "LTV-Kürzel: E = Ertragswert, G = Gutachten, B = Bewertung, K = Kaufpreis"


def ltv_fussnote(db: Session) -> str:
    """Fußnote für Berichte und Exporte: eingestellte Wertbasis, Rangfolge und Kürzel."""
    if ltv_wertbasis(db) == "ertragswert":
        kopf = "LTV-Wertbasis: Ertragswert (Jahresnettokaltmiete × Faktor)"
        rang = (f"Rangfolge: Gutachten ≤ {GUTACHTEN_VORRANG_JAHRE} Jahre, sonst Ertragswert, "
                "sonst Bewertung, sonst Kaufpreis.")
    else:
        kopf = "LTV-Wertbasis: Bewertung, sonst Kaufpreis"
        rang = ("Rangfolge: Bewertung (neueste bis zum Stichtag; Gutachten als G gekennzeichnet), "
                "sonst Summe der Einheitenwerte, sonst Kaufpreis.")
    return f"{kopf} {rang} {ltv_legende()}"


def restschuld_zum(d: Darlehen, stichtag: date) -> Optional[Decimal]:
    """Restschuld zum Stichtag aus dem Darlehensplan, sonst der gepflegte Wert; None = unbekannt."""
    return darlehensplan.restschuld_zum(d, stichtag)


@dataclass
class Beleihung:
    immobilie_id: int
    stichtag: date
    ursprung: Decimal = NULL
    restschuld: Decimal = NULL
    wert_basis: Decimal = NULL
    quelle: Optional[str] = None  # bewertung | kaufpreis | None
    bewertung: Optional[Bewertung] = None
    kaufpreis: Optional[Decimal] = None
    erstes_kaufdatum: Optional[date] = None
    hinweise: list[str] = field(default_factory=list)
    restschuld_vollstaendig: bool = True
    # Wertbasis des LTV nach der eingestellten Wertbasis; wert_basis/quelle bleiben unverändert.
    ltv_basis: Optional[Decimal] = None
    ltv_quelle: Optional[str] = None  # ertragswert | gutachten | bewertung | kaufpreis | None
    ltv_details: dict = field(default_factory=dict)

    @property
    def restschuld_anzeige(self) -> Optional[Decimal]:
        """Keine scheinbar exakte Gesamtsumme, falls ein Darlehenssaldo unbekannt ist."""
        return self.restschuld if self.restschuld_vollstaendig else None

    @property
    def ltv(self) -> Optional[float]:
        basis = self.ltv_basis if self.ltv_basis is not None else self.wert_basis
        if not self.restschuld_vollstaendig or basis is None or basis <= 0:
            return None
        return float(self.restschuld / basis)


def neueste_bewertung(db: Session, immobilie_id: int, stichtag: date) -> Optional[Bewertung]:
    return (db.query(Bewertung).filter(Bewertung.immobilie_id == immobilie_id, Bewertung.einheit_id.is_(None),
                                       Bewertung.datum <= stichtag)
            .order_by(Bewertung.datum.desc(), Bewertung.id.desc()).first())


def neueste_bewertung_einheit(db: Session, einheit_id: int, stichtag: date) -> Optional[Bewertung]:
    return (db.query(Bewertung).filter(Bewertung.einheit_id == einheit_id, Bewertung.datum <= stichtag)
            .order_by(Bewertung.datum.desc(), Bewertung.id.desc()).first())


def neuestes_gutachten(db: Session, immobilie_id: int, stichtag: date) -> Optional[Bewertung]:
    """Neuestes Objektgutachten (Methode „gutachten“, einheit_id leer) bis zum Stichtag."""
    return (db.query(Bewertung).filter(Bewertung.immobilie_id == immobilie_id, Bewertung.einheit_id.is_(None),
                                       Bewertung.methode == "gutachten", Bewertung.datum <= stichtag)
            .order_by(Bewertung.datum.desc(), Bewertung.id.desc()).first())


def neuestes_gutachten_einheit(db: Session, einheit_id: int, stichtag: date) -> Optional[Bewertung]:
    """Neuestes Einheitengutachten (Methode „gutachten“) bis zum Stichtag."""
    return (db.query(Bewertung).filter(Bewertung.einheit_id == einheit_id, Bewertung.methode == "gutachten",
                                       Bewertung.datum <= stichtag)
            .order_by(Bewertung.datum.desc(), Bewertung.id.desc()).first())


def beleihung(db: Session, immobilie_id: int, stichtag: Optional[date] = None, kaeufe: Optional[dict] = None) -> Beleihung:
    stichtag = stichtag or zeitbasis.heute()
    kaeufe = kauf_je_objekt(db) if kaeufe is None else kaeufe
    b = Beleihung(immobilie_id=immobilie_id, stichtag=stichtag)
    for d in db.query(Darlehen).filter(am_objekt([immobilie_id])):
        b.ursprung += objekt_betrag(d, auf_cent(d.ursprungsbetrag or 0), immobilie_id)
        rest = restschuld_zum(d, stichtag)
        if rest is None:
            b.restschuld_vollstaendig = False
            b.hinweise.append(
                f"Für das Darlehen bei {d.kreditgeber} ist keine Restschuld bekannt. "
                "Gesamtrestschuld und Beleihungsgrad werden nicht berechnet."
            )
        else:
            b.restschuld += objekt_betrag(d, rest, immobilie_id)
    kauf = kaeufe.get(immobilie_id)
    if kauf:
        b.kaufpreis, b.erstes_kaufdatum = kauf.kaufpreis, kauf.erstes_kaufdatum
        b.hinweise.extend(kauf.hinweise)
    b.bewertung = neueste_bewertung(db, immobilie_id, stichtag)
    einheiten = db.query(Einheit).filter(Einheit.immobilie_id == immobilie_id).order_by(Einheit.id).all()
    if b.bewertung is not None:
        b.wert_basis, b.quelle = auf_cent(b.bewertung.betrag), "bewertung"
    elif any(neueste_bewertung_einheit(db, e.id, stichtag) for e in einheiten):
        # Einzelne Einheiten sind bewertet: Objektwert = Summe der Einheitenwerte.
        werte = [einheit_wert(db, e, stichtag, einheiten) for e in einheiten]
        if all(w.betrag is not None for w in werte):
            b.wert_basis, b.quelle = sum((w.betrag for w in werte), NULL), "bewertung"
        else:
            b.hinweise.append("Nicht alle Einheiten haben eine Bewertung oder einen Kaufpreis; der Objektwert ist unvollständig.")
            b.wert_basis, b.quelle = sum((w.betrag for w in werte if w.betrag is not None), NULL), "bewertung"
    elif b.kaufpreis:
        b.wert_basis, b.quelle = auf_cent(b.kaufpreis), "kaufpreis"
    if (b.restschuld > 0 or not b.restschuld_vollstaendig) and b.quelle is None:
        b.hinweise.append("Weder Bewertung noch Kaufpreis vorhanden; die Beleihung lässt sich nicht berechnen.")
    w = ltv_wert(db, stichtag, immobilie_id=immobilie_id, kaeufe=kaeufe)
    b.ltv_basis, b.ltv_quelle, b.ltv_details = w.betrag, w.quelle, w.details
    return b


# --- je Einheit ---

def kaufpreis_einheit(e: Einheit) -> Optional[Decimal]:
    """Kaufpreis der Einheit: Kaufpreisanteil, bei einem Erwerb mit nur dieser Einheit der Kaufpreis."""
    if e.kaufpreisanteil is not None:
        return auf_cent(e.kaufpreisanteil)
    if e.erwerb is not None and len(e.erwerb.einheiten) == 1:
        return auf_cent(e.erwerb.kaufpreis)
    return None


def gewicht(e: Einheit, gruppe: list[Einheit]) -> tuple[Decimal, Optional[str]]:
    """Anteil der Einheit an einer Gruppe und die Grundlage (None = nur diese eine Einheit)."""
    if len(gruppe) <= 1:
        return Decimal(1), None
    preise = [kaufpreis_einheit(x) for x in gruppe]
    if all(p is not None for p in preise) and sum(preise, NULL) > 0:
        return (kaufpreis_einheit(e) or NULL) / sum(preise, NULL), "Kaufpreisanteil"
    flaechen = [x.flaeche for x in gruppe]
    if all(f for f in flaechen):
        return Decimal(str(e.flaeche)) / sum((Decimal(str(f)) for f in flaechen), Decimal(0)), "Fläche"
    return Decimal(1) / len(gruppe), "gleichen Teilen"


def darlehen_einheiten(db: Session, d: Darlehen, objekt_einheiten: list[Einheit] | None = None) -> list[Einheit]:
    """Ausdrücklich zugeordnete Einheiten, sonst die des Erwerbs im Objekt, sonst alle des Objekts.

    `objekt_einheiten`: schon geladene Einheiten des Objekts, spart bei Listen eine Abfrage je Darlehen.
    """
    if d.einheiten:
        return list(d.einheiten)
    alle = objekt_einheiten
    if alle is None:
        alle = db.query(Einheit).filter(Einheit.immobilie_id == d.immobilie_id).order_by(Einheit.id).all()
    if d.erwerb_id is not None:
        aus_erwerb = [e for e in alle if e.erwerb_id == d.erwerb_id]
        if aus_erwerb:
            return aus_erwerb
    return alle


# --- Darlehen über mehrere Objekte ---
# Finanziert ein Darlehen einen Kauf mit Einheiten in mehreren Objekten, bleibt `immobilie_id` das führende
# Objekt; die übrigen ergeben sich aus den ausdrücklich zugeordneten Einheiten. Auswertungen je Objekt zählen
# nur dessen Anteil (nach Kaufpreisanteilen, sonst wie `gewicht`).

def am_objekt(immobilie_ids):
    """SQL-Bedingung: Darlehen, die mindestens eines der Objekte finanzieren."""
    ids = list(immobilie_ids)
    return or_(Darlehen.immobilie_id.in_(ids), Darlehen.einheiten.any(Einheit.immobilie_id.in_(ids)))


def objekt_anteile(d: Darlehen) -> dict[int, Decimal]:
    """Anteil jedes finanzierten Objekts am Darlehen; das führende Objekt steht zuerst."""
    gruppe = list(d.einheiten)
    if len({e.immobilie_id for e in gruppe}) <= 1:
        return {d.immobilie_id: Decimal(1)}
    anteile = {d.immobilie_id: Decimal(0)}
    for e in gruppe:
        anteile[e.immobilie_id] = anteile.get(e.immobilie_id, Decimal(0)) + gewicht(e, gruppe)[0]
    return anteile


def objekt_betraege(d: Darlehen, betrag: Decimal) -> dict[int, Decimal]:
    """Betrag centgenau auf die finanzierten Objekte verteilt; die Rundung trägt das führende Objekt."""
    anteile = objekt_anteile(d)
    teile = {i: auf_cent(betrag * a) for i, a in anteile.items()}
    teile[d.immobilie_id] += betrag - sum(teile.values(), NULL)
    return teile


def objekt_betrag(d: Darlehen, betrag: Decimal, immobilie_id: int | None) -> Decimal:
    """Teil des Betrags für ein Objekt; ohne Objekt (Portfolio) der volle Betrag."""
    if immobilie_id is None or not d.einheiten:
        return betrag
    return objekt_betraege(d, betrag).get(immobilie_id, NULL)


def finanzierte_objekte(d: Darlehen) -> list[Immobilie]:
    """Alle finanzierten Objekte, das führende zuerst."""
    weitere = {e.immobilie_id: e.immobilie for e in d.einheiten if e.immobilie_id != d.immobilie_id}
    return [d.immobilie, *(weitere[i] for i in sorted(weitere))]


def objekt_anteile_text(db: Session, d: Darlehen) -> str:
    """„Haus A 90 %, Haus B 10 %“; leer, wenn das Darlehen nur ein Objekt finanziert."""
    anteile = objekt_anteile(d)
    if len(anteile) < 2:
        return ""
    namen = dict(db.execute(select(Immobilie.id, Immobilie.name).where(Immobilie.id.in_(anteile))).all())
    return ", ".join(f"{namen.get(i, '–')} {_dez((a * 100).quantize(Decimal('0.1')))} %" for i, a in anteile.items() if a)


def ungeteilte_zinsen(db: Session, d: Darlehen, ab_jahr: int = 0) -> list[Ausgabe]:
    """Aus dem Plan übernommene Zinsen, die noch vollständig beim führenden Objekt stehen.

    Entsteht, wenn ein Darlehen erst nach der Übernahme weitere Objekte zugeordnet bekommt.
    Ausgaben mit bestätigter Bankzuordnung bleiben unberührt, ihr Betrag ist belegt.
    """
    if len(objekt_anteile(d)) < 2:
        return []
    gebucht = select(BankZuordnung.ausgabe_id).where(BankZuordnung.ausgabe_id.isnot(None), BankZuordnung.status == "bestaetigt")
    ausgaben = [a for a in db.query(Ausgabe).filter(Ausgabe.darlehen_id == d.id, Ausgabe.id.not_in(gebucht)).order_by(Ausgabe.datum, Ausgabe.id)
                if (a.beschreibung or "").startswith("Schuldzinsen laut Darlehensplan")]
    geteilt = {(a.leistung_von, a.leistung_bis) for a in ausgaben if a.immobilie_id != d.immobilie_id}
    return [a for a in ausgaben if a.immobilie_id == d.immobilie_id and a.einheit_id is None and len(a.positionen) == 1
            and (a.leistung_von, a.leistung_bis) not in geteilt and (a.bezahlt_am or a.datum).year >= ab_jahr]


def objekt_kapitaldienst(d: Darlehen, k: darlehensplan.Kapitaldienst, immobilie_id: int) -> darlehensplan.Kapitaldienst:
    return darlehensplan.Kapitaldienst(**{f.name: objekt_betrag(d, getattr(k, f.name), immobilie_id) for f in fields(k)})


@dataclass
class Wert:
    betrag: Optional[Decimal]
    quelle: Optional[str]  # bewertung | kaufpreis | None
    hinweis: Optional[str] = None


def einheit_wert(db: Session, e: Einheit, stichtag: date, objekt_einheiten: list[Einheit]) -> Wert:
    eigene = neueste_bewertung_einheit(db, e.id, stichtag)
    if eigene is not None:
        return Wert(auf_cent(eigene.betrag), "bewertung")
    objekt = neueste_bewertung(db, e.immobilie_id, stichtag)
    if objekt is not None:
        g, grundlage = gewicht(e, objekt_einheiten)
        hinweis = None if grundlage is None else f"Wert anteilig aus der Objektbewertung nach {grundlage} (Vorschlag)."
        return Wert(auf_cent(Decimal(objekt.betrag) * g), "bewertung", hinweis)
    preis = kaufpreis_einheit(e)
    if preis:
        return Wert(preis, "kaufpreis")
    return Wert(None, None)


@dataclass
class EinheitBeleihung:
    einheit_id: int
    immobilie_id: int
    ursprung: Decimal = NULL
    restschuld: Decimal = NULL
    restschuld_vollstaendig: bool = True
    wert_basis: Optional[Decimal] = None
    quelle: Optional[str] = None
    anteilig: bool = False
    darlehen: int = 0
    hinweise: list[str] = field(default_factory=list)
    # Wertbasis des LTV nach der eingestellten Wertbasis; wert_basis/quelle bleiben unverändert.
    ltv_basis: Optional[Decimal] = None
    ltv_quelle: Optional[str] = None  # ertragswert | gutachten | bewertung | kaufpreis | None
    ltv_details: dict = field(default_factory=dict)

    @property
    def ltv(self) -> Optional[float]:
        basis = self.ltv_basis if self.ltv_basis is not None else self.wert_basis
        if not self.restschuld_vollstaendig or not basis or basis <= 0:
            return None
        return float(self.restschuld / basis)


def beleihung_je_einheit(db: Session, stichtag: Optional[date] = None) -> list[EinheitBeleihung]:
    stichtag = stichtag or zeitbasis.heute()
    einheiten = db.query(Einheit).order_by(Einheit.immobilie_id, Einheit.id).all()
    je_objekt: dict[int, list[Einheit]] = {}
    for e in einheiten:
        je_objekt.setdefault(e.immobilie_id, []).append(e)
    ergebnis = {e.id: EinheitBeleihung(einheit_id=e.id, immobilie_id=e.immobilie_id) for e in einheiten}
    for d in db.query(Darlehen).order_by(Darlehen.id):
        gruppe = darlehen_einheiten(db, d)
        rest = restschuld_zum(d, stichtag)
        for e in gruppe:
            b = ergebnis[e.id]
            g, grundlage = gewicht(e, gruppe)
            b.darlehen += 1
            b.ursprung += auf_cent(Decimal(d.ursprungsbetrag or 0) * g)
            if grundlage is not None:
                b.anteilig = True
                b.hinweise.append(f"Darlehen bei {d.kreditgeber} finanziert {len(gruppe)} Einheiten; Anteil nach "
                                  f"{grundlage} (Vorschlag).")
                if not d.einheiten and aufgeteilt(db, d.immobilie_id):
                    b.hinweise.append("Aufgeteiltes Objekt: Bitte am Darlehen die finanzierten Einheiten wählen.")
            if rest is None:
                b.restschuld_vollstaendig = False
                b.hinweise.append(f"Für das Darlehen bei {d.kreditgeber} ist keine Restschuld bekannt.")
            else:
                b.restschuld += auf_cent(rest * g)
    for e in einheiten:
        b = ergebnis[e.id]
        w = einheit_wert(db, e, stichtag, je_objekt[e.immobilie_id])
        b.wert_basis, b.quelle = w.betrag, w.quelle
        lw = ltv_wert(db, stichtag, einheit=e)
        b.ltv_basis, b.ltv_quelle, b.ltv_details = lw.betrag, lw.quelle, lw.details
        if w.hinweis:
            b.anteilig = True
            b.hinweise.append(w.hinweis)
        if b.darlehen and w.betrag is None:
            b.hinweise.append("Weder Bewertung noch Kaufpreis der Einheit vorhanden; die Beleihung lässt sich nicht berechnen.")
    return [ergebnis[e.id] for e in einheiten]



def aufgeteilt(db: Session, immobilie_id: int) -> bool:
    """Objekt nach WEG aufgeteilt: mindestens zwei Einheiten mit Miteigentumsanteil (Teilungserklärung)."""
    return db.query(Einheit).filter(Einheit.immobilie_id == immobilie_id, Einheit.mea_zaehler.isnot(None)).count() >= 2


def darlehen_hinweise(db: Session, d: Darlehen) -> list[str]:
    """Hinweise zur Zuordnung der finanzierten Einheiten."""
    if len({e.immobilie_id for e in d.einheiten}) > 1:
        if any(kaufpreis_einheit(e) is None for e in d.einheiten):
            return ["Das Darlehen finanziert Einheiten in mehreren Objekten, aber die Kaufpreisanteile sind nicht vollständig. "
                    "Die Aufteilung auf die Objekte ist bis dahin nur ein Vorschlag; bitte die Kaufpreisanteile am Erwerb ergänzen."]
        return []
    if not d.einheiten and d.erwerb_id is not None and db.query(Einheit.id).filter(
            Einheit.erwerb_id == d.erwerb_id, Einheit.immobilie_id != d.immobilie_id).first():
        from app.models_darlehensgruppe import DarlehensgruppeMitglied  # lokaler Import: Modul lädt die Modelle nach

        if db.query(DarlehensgruppeMitglied.id).filter(DarlehensgruppeMitglied.darlehen_id == d.id).first() is None:
            return ["Der Erwerb umfasst auch Einheiten in anderen Objekten. Das Darlehen zählt bisher nur für dieses Objekt. "
                    "Finanziert es den ganzen Kauf, bitte beim Darlehen alle finanzierten Einheiten wählen."]
    if d.einheiten or not aufgeteilt(db, d.immobilie_id):
        return []
    if len(darlehen_einheiten(db, d)) <= 1:
        return []
    return ["Das Objekt ist in Eigentumswohnungen aufgeteilt (Miteigentumsanteile erfasst). Darlehen werden dann in der Regel je "
            "Einheit vergeben. Bitte die finanzierten Einheiten wählen; bis dahin wird die Restschuld nur als Vorschlag aufgeteilt."]


# --- Wertbasis des LTV nach Einstellung ---

@dataclass
class LtvWert:
    """Wertbasis des LTV an einer Stelle: Betrag, Quelle und erklaerende Details."""
    betrag: Optional[Decimal]
    quelle: Optional[str]  # ertragswert | gutachten | bewertung | kaufpreis | None
    details: dict = field(default_factory=dict)


def _eur(wert: Optional[Decimal]) -> str:
    if wert is None:
        return "–"
    return f"{wert:,.2f} €".replace(",", "_").replace(".", ",").replace("_", ".")


def _dez(wert: Decimal) -> str:
    return f"{wert.normalize():f}".replace(".", ",")


def _gutachten_vorrang(b: Optional[Bewertung], stichtag: date) -> bool:
    """Methode „gutachten“ und am Stichtag höchstens GUTACHTEN_VORRANG_JAHRE alt."""
    if b is None or (b.methode or "") != "gutachten" or b.datum > stichtag:
        return False
    try:
        grenze = b.datum.replace(year=b.datum.year + GUTACHTEN_VORRANG_JAHRE)
    except ValueError:  # 29.02.
        grenze = b.datum.replace(year=b.datum.year + GUTACHTEN_VORRANG_JAHRE, day=28)
    return stichtag <= grenze


def _bewertung_ltv(b: Bewertung, betrag: Decimal, quelle: str, stichtag: date, anteilig: Optional[str] = None) -> LtvWert:
    betrag = auf_cent(betrag)
    details = {
        "art": quelle,
        "betrag": float(betrag),
        "datum": b.datum.isoformat(),
        "methode": b.methode,
        "quelle_text": b.quelle,
        "stichtag": stichtag.isoformat(),
    }
    name = "Gutachten" if quelle == "gutachten" else "Bewertung"
    text = f"{name} vom {b.datum:%d.%m.%Y}, Methode „{b.methode}“"
    if b.quelle:
        text += f", Quelle: {b.quelle}"
    text += f", Betrag {_eur(betrag)}"
    if anteilig:
        text += f" ({anteilig})"
    details["text"] = text
    return LtvWert(betrag, quelle, details)


def _kaufpreis_ltv(preis: Decimal, kaufdatum: Optional[date], stichtag: date) -> LtvWert:
    preis = auf_cent(preis)
    details = {
        "art": "kaufpreis",
        "betrag": float(preis),
        "kaufdatum": kaufdatum.isoformat() if kaufdatum else None,
        "stichtag": stichtag.isoformat(),
    }
    text = f"Kaufpreis {_eur(preis)}"
    if kaufdatum:
        text += f" vom {kaufdatum:%d.%m.%Y}"
    details["text"] = text
    return LtvWert(preis, "kaufpreis", details)


def _ertragswert_einheit(db: Session, e: Einheit, stichtag: date) -> Optional[LtvWert]:
    """Ertragswert einer Einheit aus mietwert (Jahresnettokaltmiete × Faktor bzw. ÷ Rendite)."""
    from app.services import mietwert  # lokaler Import: mietwert importiert finanzierung (Zirkel vermeiden)

    ansatz = mietwert.ansatz_einheit(db, e)
    miete = mietwert.jahresmiete_einheit(db, e, stichtag)
    marktwert, faktor, rendite = mietwert._bewerten(miete.betrag, ansatz)
    if marktwert is None:
        return None
    details = {
        "art": "ertragswert",
        "betrag": float(marktwert),
        "einheit_id": e.id,
        "jahresnettokaltmiete": float(miete.betrag) if miete.betrag is not None else None,
        "faktor": float(faktor) if faktor is not None else None,
        "rendite_prozent": float(rendite) if rendite is not None else None,
        "ansatz_art": ansatz.art,
        "ansatz_quelle": ansatz.quelle,  # einheit | objekt | ort
        "geschaetzt": miete.geschaetzt,
        "leerstand": miete.leerstand,
        "stichtag": stichtag.isoformat(),
    }
    quelle_ansatz = {"einheit": "der Einheit", "objekt": "des Objekts", "ort": "des Bewertungsorts"}.get(ansatz.quelle, "–")
    if faktor is not None:
        rechnung = f"{_eur(miete.betrag)} × {_dez(faktor)}"
    else:
        rechnung = f"{_eur(miete.betrag)} ÷ {_dez(rendite)} %"
    text = f"Ertragswert: {rechnung} = {_eur(marktwert)}, Ansatz von {quelle_ansatz}, Stichtag {stichtag:%d.%m.%Y}"
    if miete.leerstand:
        text += ", Leerstand geschätzt" if miete.geschaetzt else ", Leerstand"
    elif miete.geschaetzt:
        text += ", geschätzt"
    details["text"] = text
    return LtvWert(marktwert, "ertragswert", details)


def _ertragswert_objekt(db: Session, immobilie_id: int, stichtag: date) -> Optional[LtvWert]:
    """Summe der Einheiten-Ertragswerte; nur wenn ALLE Einheiten einen haben, nie gemischt."""
    einheiten = db.query(Einheit).filter(Einheit.immobilie_id == immobilie_id).order_by(Einheit.id).all()
    if not einheiten:
        return None
    werte = [_ertragswert_einheit(db, e, stichtag) for e in einheiten]
    if any(w is None for w in werte):
        return None
    betrag = sum((w.betrag for w in werte), NULL)
    miete_summe = sum((Decimal(str(w.details["jahresnettokaltmiete"])) for w in werte
                       if w.details.get("jahresnettokaltmiete") is not None), NULL)
    details = {
        "art": "ertragswert",
        "betrag": float(auf_cent(betrag)),
        "immobilie_id": immobilie_id,
        "jahresnettokaltmiete": float(auf_cent(miete_summe)),
        "geschaetzt": any(w.details.get("geschaetzt") for w in werte),
        "leerstand": any(w.details.get("leerstand") for w in werte),
        "stichtag": stichtag.isoformat(),
        "einheiten": [w.details for w in werte],
    }
    faktoren = sorted({_dez(Decimal(str(w.details["faktor"]))) for w in werte if w.details.get("faktor") is not None})
    text = (f"Ertragswert (Summe von {len(werte)} Einheiten): Jahresnettokaltmiete {_eur(auf_cent(miete_summe))}"
            + (f", Faktor {' / '.join(faktoren)}" if faktoren else "")
            + f", Stichtag {stichtag:%d.%m.%Y}")
    if details["leerstand"]:
        text += ", Leerstand geschätzt" if details["geschaetzt"] else ", Leerstand"
    details["text"] = text
    return LtvWert(auf_cent(betrag), "ertragswert", details)


def _gutachten_vorrang_objekt(db: Session, immobilie_id: int, stichtag: date) -> Optional[LtvWert]:
    # das neueste GUTACHTEN bis zum Stichtag, nicht die neueste Bewertung.
    return _bewertung_ltv_gutachten(neuestes_gutachten(db, immobilie_id, stichtag), stichtag)


def _gutachten_vorrang_einheit(db: Session, e: Einheit, stichtag: date, objekt_einheiten: list[Einheit]) -> Optional[LtvWert]:
    eigene = neuestes_gutachten_einheit(db, e.id, stichtag)
    if _gutachten_vorrang(eigene, stichtag):
        return _bewertung_ltv(eigene, eigene.betrag, "gutachten", stichtag)
    objekt = neuestes_gutachten(db, e.immobilie_id, stichtag)
    if _gutachten_vorrang(objekt, stichtag):
        g, grundlage = gewicht(e, objekt_einheiten)
        anteilig = f"anteilig aus dem Objektgutachten nach {grundlage}" if grundlage else None
        return _bewertung_ltv(objekt, Decimal(objekt.betrag) * g, "gutachten", stichtag, anteilig=anteilig)
    return None


def _bewertung_ltv_gutachten(b: Optional[Bewertung], stichtag: date) -> Optional[LtvWert]:
    if _gutachten_vorrang(b, stichtag):
        return _bewertung_ltv(b, b.betrag, "gutachten", stichtag)
    return None


def _ltv_bewertung_kette(db: Session, stichtag: date, *, immobilie_id: Optional[int] = None,
                         einheit: Optional[Einheit] = None, kaeufe: Optional[dict] = None) -> LtvWert:
    """Kette der Variante „bewertung“: exakt das bisherige Verhalten (Objektbewertung →
    Summe der Einheitenwerte → Kaufpreis; je Einheit einheit_wert)."""
    if einheit is not None:
        objekt_einheiten = db.query(Einheit).filter(Einheit.immobilie_id == einheit.immobilie_id).order_by(Einheit.id).all()
        eigene = neueste_bewertung_einheit(db, einheit.id, stichtag)
        if eigene is not None:
            quelle = "gutachten" if eigene.methode == "gutachten" else "bewertung"
            return _bewertung_ltv(eigene, eigene.betrag, quelle, stichtag)
        objekt = neueste_bewertung(db, einheit.immobilie_id, stichtag)
        if objekt is not None:
            g, grundlage = gewicht(einheit, objekt_einheiten)
            quelle = "gutachten" if objekt.methode == "gutachten" else "bewertung"
            anteilig = f"anteilig aus der Objektbewertung nach {grundlage}" if grundlage else None
            return _bewertung_ltv(objekt, Decimal(objekt.betrag) * g, quelle, stichtag, anteilig=anteilig)
        preis = kaufpreis_einheit(einheit)
        if preis:
            kaufdatum = einheit.erwerb.datum if einheit.erwerb is not None else None
            return _kaufpreis_ltv(preis, kaufdatum, stichtag)
        return LtvWert(None, None, {"art": None, "stichtag": stichtag.isoformat()})
    b = neueste_bewertung(db, immobilie_id, stichtag)
    if b is not None:
        quelle = "gutachten" if b.methode == "gutachten" else "bewertung"
        return _bewertung_ltv(b, b.betrag, quelle, stichtag)
    einheiten = db.query(Einheit).filter(Einheit.immobilie_id == immobilie_id).order_by(Einheit.id).all()
    if any(neueste_bewertung_einheit(db, e.id, stichtag) for e in einheiten):
        werte = [einheit_wert(db, e, stichtag, einheiten) for e in einheiten]
        betrag = sum((w.betrag for w in werte if w.betrag is not None), NULL)
        used = [neueste_bewertung_einheit(db, e.id, stichtag) for e in einheiten]
        quelle = "gutachten" if all(u is not None and u.methode == "gutachten" for u in used) else "bewertung"
        details = {
            "art": quelle,
            "betrag": float(auf_cent(betrag)),
            "stichtag": stichtag.isoformat(),
            "einheiten": [{"einheit_id": e.id,
                           "datum": u.datum.isoformat() if u else None,
                           "methode": u.methode if u else None,
                           "betrag": float(w.betrag) if w.betrag is not None else None}
                          for e, u, w in zip(einheiten, used, werte)],
            "text": f"Summe der Einheitenwerte ({quelle}) zum Stichtag {stichtag:%d.%m.%Y}, Betrag {_eur(auf_cent(betrag))}",
        }
        return LtvWert(auf_cent(betrag), quelle, details)
    kaeufe = kauf_je_objekt(db) if kaeufe is None else kaeufe
    kauf = kaeufe.get(immobilie_id)
    if kauf and kauf.kaufpreis:
        return _kaufpreis_ltv(kauf.kaufpreis, kauf.erstes_kaufdatum, stichtag)
    return LtvWert(None, None, {"art": None, "stichtag": stichtag.isoformat()})


def ltv_wert(db: Session, stichtag: date, *, immobilie_id: Optional[int] = None,
             einheit: Optional[Einheit] = None, kaeufe: Optional[dict] = None) -> LtvWert:
    """Zentrale Wertbasis des LTV mit Quelle und Details.

    Variante „bewertung“ (Standard): exakt die bisherige Kette (Objektbewertung → Summe
    der Einheitenwerte → Kaufpreis; je Einheit einheit_wert). Quelle „gutachten“, wenn
    die verwendete Bewertung die Methode „gutachten“ hat, sonst „bewertung“.
    Variante „ertragswert“: (a) Gutachten ≤ GUTACHTEN_VORRANG_JAHRE hat Vorrang (Objekt:
    Objektgutachten; Einheit: Einheitengutachten, sonst anteilig aus dem Objektgutachten),
    (b) sonst Ertragswert aus mietwert (Einheit: marktwert; Objekt: Summe der
    Einheiten-Ertragswerte, nur wenn alle Einheiten einen haben – nie gemischt),
    (c) sonst die Kette der Variante „bewertung“.
    """
    if (immobilie_id is None) == (einheit is None):
        raise ValueError("Genau eines von immobilie_id oder einheit angeben.")
    if ltv_wertbasis(db) == "ertragswert":
        if einheit is not None:
            objekt_einheiten = db.query(Einheit).filter(Einheit.immobilie_id == einheit.immobilie_id).order_by(Einheit.id).all()
            g = _gutachten_vorrang_einheit(db, einheit, stichtag, objekt_einheiten)
            if g is not None:
                return g
            w = _ertragswert_einheit(db, einheit, stichtag)
            if w is not None:
                return w
        else:
            g = _gutachten_vorrang_objekt(db, immobilie_id, stichtag)
            if g is not None:
                return g
            w = _ertragswert_objekt(db, immobilie_id, stichtag)
            if w is not None:
                return w
    return _ltv_bewertung_kette(db, stichtag, immobilie_id=immobilie_id, einheit=einheit, kaeufe=kaeufe)
