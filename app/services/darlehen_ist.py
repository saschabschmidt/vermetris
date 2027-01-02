"""Tatsächlich gezahlte Darlehensraten (Ist) und Vergleich mit dem Plan.

- Ist ist nicht Plan: Der Plan rechnet Zins und Tilgung aus den Konditionen; die Ist-Zahlung ist der beobachtete
  Abfluss (aus der Bank oder von Hand). Zins und Tilgung einer Ist-Zahlung bleiben leer, bis sie eingetragen
  oder die Aufteilung des Plans ausdrücklich übernommen wird.
- Für die Steuer zählen weiterhin die als Ausgabe übernommenen Schuldzinsen. Der Vergleich weist auf
  Abweichungen zu erfassten Ist-Zinsen hin, ohne etwas umzubuchen (keine Doppelzählung).
"""
from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session

from app import zeitbasis
from app.geld import auf_cent
from app.models import Ausgabe, Darlehen
from app.models_extensions import DarlehensZahlung
from app.services import darlehensplan

NULL = Decimal("0.00")


def monat_der(z: DarlehensZahlung) -> date:
    """Ratenmonat der Zahlung als Monatserster; ohne Ratenmonat der Monat von datum."""
    tag = z.ratenmonat or z.datum
    return date(tag.year, tag.month, 1)


def stichtag(z: DarlehensZahlung) -> date:
    """Tag für den Abgleich mit einer Ablösung: gewählter Ratenmonat, sonst das Zahlungsdatum.

    Ohne gewählten Ratenmonat zählt das Zahlungsdatum: Eine Zahlung am Ablösetag hat
    keine Planrate, auch wenn im selben Monat vorher noch eine Rate lag."""
    return z.ratenmonat or z.datum


def plan_monat(d: Darlehen, monat: date, plan: Optional[darlehensplan.Plan] = None, tag: Optional[date] = None) -> Optional[dict]:
    """Plan-Rate, -Zinsen und -Tilgung des Monats (ohne Sondertilgungen); None ohne Plan.

    `tag`: Bezugstag für die Ablösung (stichtag der Zahlung); ohne Angabe der Monatserste."""
    if d.abgeloest_am is not None and (tag or monat) >= d.abgeloest_am:
        return None
    plan = plan or darlehensplan.berechnen(d, bis=date(monat.year, monat.month, calendar.monthrange(monat.year, monat.month)[1]))
    if plan.quelle == "keiner":
        return None
    zeilen = [z for z in plan.zeilen if z.art in ("rate", "bank") and z.datum.year == monat.year and z.datum.month == monat.month]
    if not zeilen:
        return None
    return {"rate": sum((z.zahlung for z in zeilen), NULL), "zinsen": sum((z.zinsen for z in zeilen), NULL),
            "tilgung": sum((z.tilgung for z in zeilen), NULL)}


def aufteilung_veraltet(dz: DarlehensZahlung, plan: Optional[dict]) -> bool:
    """Aus dem Plan übernommene Aufteilung, die der heutige Plan so nicht mehr ergibt.

    Die Übernahme speichert die Werte; geänderte Konditionen (Zinsmethode, Zinssatz, Sondertilgung …) ändern
    danach nur den Plan. Von Hand eingetragene Aufteilungen dürfen abweichen und gelten nie als veraltet."""
    if dz.aufteilung != "plan":
        return False
    return plan is None or (auf_cent(dz.zinsen), auf_cent(dz.tilgung)) != (auf_cent(plan["zinsen"]), auf_cent(plan["tilgung"]))


def zahlung_lesen(dz: DarlehensZahlung, plan: Optional[dict]) -> dict:
    return {
        "id": dz.id, "darlehen_id": dz.darlehen_id, "datum": dz.datum, "ratenmonat": dz.ratenmonat, "betrag": float(dz.betrag),
        "zinsen": float(dz.zinsen) if dz.zinsen is not None else None,
        "tilgung": float(dz.tilgung) if dz.tilgung is not None else None,
        "aufteilung": dz.aufteilung, "quelle": dz.quelle, "bank_zuordnung_id": dz.bank_zuordnung_id,
        "gruppenbuchung": dz.gruppenbuchung, "notiz": dz.notiz,
        "plan_rate": float(plan["rate"]) if plan else None,
        "plan_zinsen": float(plan["zinsen"]) if plan else None,
        "plan_tilgung": float(plan["tilgung"]) if plan else None,
        "aufteilung_veraltet": aufteilung_veraltet(dz, plan),
    }


def ist_plan(db: Session, d: Darlehen, jahr: int, heute: Optional[date] = None) -> dict:
    heute = heute or zeitbasis.heute()
    plan = darlehensplan.berechnen(d, bis=date(jahr, 12, 31))
    zahlungen = db.query(DarlehensZahlung).filter(DarlehensZahlung.darlehen_id == d.id).order_by(DarlehensZahlung.datum, DarlehensZahlung.id).all()
    je_monat: dict[int, list[DarlehensZahlung]] = defaultdict(list)
    for z in zahlungen:
        # Soll/Ist gruppiert nach Ratenmonat (leer = Monat von datum), nicht nach Zahlungsdatum
        monat = monat_der(z)
        if monat.year == jahr:
            je_monat[monat.month].append(z)
    erste = zahlungen[0].datum if zahlungen else None
    monate = []
    hinweise: list[str] = []
    fehlend: list[str] = []
    for m in range(1, 13):
        monat = date(jahr, m, 1)
        p = plan_monat(d, monat, plan)
        ist = sum((auf_cent(z.betrag) for z in je_monat[m]), NULL)
        ist_zinsen = [auf_cent(z.zinsen) for z in je_monat[m] if z.zinsen is not None]
        monate.append({
            "monat": monat, "plan_rate": float(p["rate"]) if p else None, "ist": float(ist), "anzahl": len(je_monat[m]),
            "differenz": float(ist - p["rate"]) if p else None,
            "ist_zinsen": float(sum(ist_zinsen, NULL)) if ist_zinsen else None,
        })
        if p and p["rate"] > 0 and not je_monat[m] and erste and erste <= monat and monat <= heute.replace(day=1):
            fehlend.append(f"{m:02d}/{jahr}")
    if fehlend:
        hinweise.append("Keine Ist-Zahlung erfasst für " + ", ".join(fehlend) + ". Fehlt ein Kontoauszug, oder wurde die Rate anders zugeordnet?")
    abweichend = [x for x in monate if x["differenz"] not in (None, 0) and x["anzahl"]]
    if abweichend:
        hinweise.append(f"In {len(abweichend)} Monat(en) weicht die gezahlte Rate vom Plan ab (z. B. Zinsänderung oder Sondertilgung). Bitte Plan oder Konditionen prüfen.")
    ohne_aufteilung = sum(1 for z in zahlungen if monat_der(z).year == jahr and z.zinsen is None)
    if ohne_aufteilung:
        hinweise.append(f"{ohne_aufteilung} Ist-Zahlung(en) ohne Aufteilung in Zins und Tilgung.")
    # Steuerlich zählen die als Ausgabe übernommenen Schuldzinsen; Abweichung nur melden.
    uebernommen = NULL
    for a in db.query(Ausgabe).filter(Ausgabe.darlehen_id == d.id):
        tag = a.bezahlt_am or a.datum
        if tag.year == jahr:
            uebernommen += sum((auf_cent(p.betrag) for p in a.positionen if p.kategorie == "schuldzinsen"), NULL)
    ist_zinsen_jahr = sum((auf_cent(z.zinsen) for z in zahlungen if monat_der(z).year == jahr and z.zinsen is not None), NULL)
    if ist_zinsen_jahr and uebernommen and ist_zinsen_jahr != uebernommen and not ohne_aufteilung:
        euro = lambda x: f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        hinweise.append(f"Erfasste Ist-Zinsen ({euro(ist_zinsen_jahr)} €) weichen von den als Ausgabe übernommenen Schuldzinsen "
                        f"({euro(uebernommen)} €) ab. Für die Steuer zählen die Ausgaben; bitte prüfen.")
    summe_plan = sum((Decimal(str(x["plan_rate"])) for x in monate if x["plan_rate"] is not None), NULL)
    summe_ist = sum((Decimal(str(x["ist"])) for x in monate), NULL)
    return {"darlehen_id": d.id, "jahr": jahr, "plan_quelle": plan.quelle, "monate": monate, "summe_plan": float(summe_plan),
            "summe_ist": float(summe_ist), "ist_zinsen": float(ist_zinsen_jahr), "uebernommene_zinsen": float(uebernommen),
            "hinweise": hinweise}
