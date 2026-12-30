"""Zinsbescheinigung für private Darlehen.

Die Jahresbescheinigung stellt der Darlehensnehmer (Eigentümer in Vermetris) dem privaten
Darlehensgeber für dessen Steuererklärung aus. Sie bescheinigt Fakten; sie trifft keine Aussage
zum anzuwendenden Steuersatz.

- Nur für Darlehen mit kreditgeber_art = "privat" (sonst 422).
- Gezahlte Zinsen im Jahr = Summe DarlehensZahlung.zinsen mit Zahlungsdatum im Jahr (Zuflussprinzip).
- Restschuld zum 01.01. und 31.12. aus der vorhandenen Restschuld-/Planlogik, mit Quelle.
- Prüfungen sind Hinweise und blockieren nicht; Zahlungen ohne Aufteilung werden nicht geschätzt.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.geld import auf_cent
from app.models import Darlehen
from app.models_extensions import DarlehensZahlung, EigentumsAnteil, Eigentuemer
from app.services import darlehensplan, eigentum
from app.services.einheitsnamen import adressen
from app.services.finanzierung import darlehen_einheiten, finanzierte_objekte
from app.services.mietkonto import fmt_euro

NULL = Decimal("0.00")

HINWEIS_STEUERABZUG = (
    "Ein Steuerabzug (Kapitalertragsteuer, Solidaritätszuschlag, Kirchensteuer) wurde vom Darlehensnehmer "
    "nicht vorgenommen. Die Zinsen sind vom Darlehensgeber als inländische Kapitalerträge ohne Steuerabzug "
    "in der Anlage KAP anzugeben. Diese Bescheinigung ist keine Steuerberatung."
)

QUELLEN_TEXT = {"plan": "laut Plan", "bank": "laut Bankplan", "keiner": "gepflegt"}


def _privat(d: Darlehen) -> None:
    if (d.kreditgeber_art or "bank") != "privat":
        raise HTTPException(status_code=422, detail="Zinsbescheinigungen gibt es nur für private Darlehen (Kreditgeber-Art „privat“).")


def stichtag(d: Darlehen, jahr: int) -> date:
    """31.12. des Jahres, bzw. der letzte Tag des Darlehens (Ablösung vor Jahresende)."""
    ende = date(jahr, 12, 31)
    if d.abgeloest_am is not None and d.abgeloest_am < ende:
        return d.abgeloest_am
    return ende


def darlehensnehmer_ermitteln(db: Session, d: Darlehen, jahr: int) -> dict:
    """Eigentümer laut Darlehenszuordnung zum Stichtag, über den Eigentum-Service (taggenau aktiv)."""
    tag = stichtag(d, jahr)
    ids = {e.id for e in darlehen_einheiten(db, d)}
    anteile = db.query(EigentumsAnteil).filter(EigentumsAnteil.einheit_id.in_(ids)).all() if ids else []
    aktiv = sorted((a for a in anteile if a.gueltig_ab <= tag and (a.gueltig_bis is None or tag <= a.gueltig_bis)),
                   key=lambda a: (a.eigentuemer_id, a.gueltig_ab))
    eigentuemer = {e.id: e for e in db.query(Eigentuemer).filter(Eigentuemer.id.in_({a.eigentuemer_id for a in aktiv}))} if aktiv else {}
    je: dict[int, list] = {}
    for a in aktiv:
        je.setdefault(a.eigentuemer_id, []).append(eigentum.bruch_text(eigentum.bruch(a)))
    namen, anschriften = [], []
    for eid, anteile_text in je.items():
        e = eigentuemer[eid]
        namen.append(e.name)
        if e.kontakt and e.kontakt not in anschriften:
            anschriften.append(e.kontakt)
    return {
        "name": ", ".join(namen) if namen else None,
        "anschrift": "\n".join(anschriften) if anschriften else None,
        "stichtag": tag,
        "anteile": [{"eigentuemer_id": eid, "name": eigentuemer[eid].name, "anteil": ", ".join(t)} for eid, t in je.items()],
    }


def restschuld_jahresbeginn(d: Darlehen, jahr: int, plan: darlehensplan.Plan) -> Optional[Decimal]:
    """Restschuld zum 01.01. vor den Buchungen dieses Tages.

    Eine am 01.01. gezahlte Rate steht in der Zahlungsliste des Jahres und darf den Anfangsstand nicht schon mindern.
    Beginnt das Darlehen erst am 01.01., gibt es keinen Vortag und es gilt der Stand dieses Tages.
    """
    neujahr = date(jahr, 1, 1)
    vortag = neujahr - timedelta(days=1)
    beginn = darlehensplan.effektiver_beginn(d)
    return darlehensplan.stichtagssaldo(d, vortag if beginn is None or beginn <= vortag else neujahr, plan)


def auswertung(db: Session, d: Darlehen, jahr: int, darlehensnehmer: Optional[str] = None) -> dict:
    """Alle Fakten der Zinsbescheinigung für ein Darlehen und Kalenderjahr (nur privat)."""
    _privat(d)
    jahr = int(jahr)
    von, bis = date(jahr, 1, 1), date(jahr, 12, 31)
    plan = darlehensplan.berechnen(d, bis=bis)
    quelle = QUELLEN_TEXT.get(plan.quelle, "gepflegt")
    zahlungen = (db.query(DarlehensZahlung)
                 .filter(DarlehensZahlung.darlehen_id == d.id, DarlehensZahlung.datum >= von, DarlehensZahlung.datum <= bis)
                 .order_by(DarlehensZahlung.datum, DarlehensZahlung.id).all())
    summe_zinsen = sum((auf_cent(z.zinsen) for z in zahlungen if z.zinsen is not None), NULL)
    summe_tilgung = sum((auf_cent(z.tilgung) for z in zahlungen if z.tilgung is not None), NULL)
    summe_zahlungen = sum((auf_cent(z.betrag) for z in zahlungen), NULL)
    plan_zinsen = sum((z.zinsen for z in plan.zeilen if z.datum.year == jahr and z.art in ("rate", "bank")), NULL)
    zugeschlagen = sum((z.zinsen for z in plan.zeilen if z.datum.year == jahr and z.art == "aussetzung"), NULL)
    hinweise: list[str] = []
    if zugeschlagen > 0:  # Ratenaussetzung: UI-Hinweis, nicht im PDF
        hinweise.append(f"{fmt_euro(zugeschlagen)} Zinsen wurden zugeschlagen, nicht gezahlt.")
    ohne_aufteilung = sum(1 for z in zahlungen if z.zinsen is None)
    if ohne_aufteilung:
        hinweise.append(f"{ohne_aufteilung} Zahlungen ohne Aufteilung – Zinsen unvollständig. "
                       "Bitte die Aufteilung nachtragen oder „Aufteilung laut Plan übernehmen“ verwenden; es wird nichts geschätzt.")
    if not zahlungen:
        hinweise.append("keine Zahlungen erfasst")
    if zahlungen and abs(summe_zinsen - plan_zinsen) > Decimal("1.00"):
        hinweise.append(f"Die erfassten Ist-Zinsen ({fmt_euro(summe_zinsen)}) weichen um mehr als 1 € von den "
                        f"Planzinsen des Jahres ({fmt_euro(plan_zinsen)}) ab.")
    nehmer = darlehensnehmer_ermitteln(db, d, jahr)
    ueberschrieben = bool(darlehensnehmer and darlehensnehmer.strip())
    name = (darlehensnehmer or "").strip() or nehmer["name"]
    objekte = finanzierte_objekte(d)
    return {
        "darlehen_id": d.id,
        "jahr": jahr,
        "darlehensgeber": {"name": d.kreditgeber, "anschrift": d.glaeubiger_anschrift},
        "darlehensnehmer": {"name": name, "anschrift": nehmer["anschrift"], "stichtag": nehmer["stichtag"],
                            "ueberschrieben": ueberschrieben},
        "objekt": {"id": d.immobilie_id, "name": " + ".join(o.name for o in objekte),
                   "adresse": "; ".join(dict.fromkeys(filter(None, (
                       adressen([e for e in d.einheiten if e.immobilie_id == o.id]) or o.adresse for o in objekte))))},
        "vertragsdatum": d.vertragsdatum,
        "darlehensbetrag": float(auf_cent(d.ursprungsbetrag)),
        "zinssatz": d.zinssatz,
        "zahlungen": [{"datum": z.datum, "betrag": float(auf_cent(z.betrag)),
                       "zinsen": float(auf_cent(z.zinsen)) if z.zinsen is not None else None,
                       "tilgung": float(auf_cent(z.tilgung)) if z.tilgung is not None else None} for z in zahlungen],
        "summe_zinsen": float(summe_zinsen),
        "summe_tilgung": float(summe_tilgung),
        "summe_zahlungen": float(summe_zahlungen),
        "restschuld_01_01": {"wert": (float(r) if (r := restschuld_jahresbeginn(d, jahr, plan)) is not None else None),
                             "quelle": quelle},
        "restschuld_31_12": {"wert": (float(r) if (r := darlehensplan.stichtagssaldo(d, bis, plan)) is not None else None),
                             "quelle": quelle},
        "plan_zinsen": float(plan_zinsen),
        "hinweise": hinweise,
    }
