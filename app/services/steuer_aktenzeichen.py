"""Vorschlag für eine Anlage V je Aktenzeichen über alle beteiligten Objekte."""
from collections import defaultdict

from sqlalchemy.orm import Session

from app.models import Einheit, Immobilie
from app.models_extensions import Eigentuemer
from app.services.anlage_v import anreichern
from app.services.eigentum import anteile_im_jahr, steuer_anteilig
from app.services.mietkonto import NULL
from app.services.q5 import alt_hinweis
from app.services.steuer import GRUPPEN_REIHENFOLGE, aufstellung, az


def _gruppen(db: Session, aktenzeichen: set[str]) -> dict[str, dict[Immobilie, set[int]]]:
    if not aktenzeichen:
        return {}
    gruppen = defaultdict(lambda: defaultdict(set))
    for einheit, objekt in (db.query(Einheit, Immobilie).join(Immobilie)
                            .filter(Einheit.grundsteuer_aktenzeichen.isnot(None))
                            .order_by(Immobilie.id, Einheit.id)):
        zeichen = az(einheit)
        if zeichen in aktenzeichen:
            gruppen[zeichen][objekt].add(einheit.id)
    return gruppen


def hinweise_je_objekt(db: Session, objekt: Immobilie, aktenzeichen: set[str]) -> list[str]:
    hinweise = []
    for zeichen, gruppe in sorted(_gruppen(db, aktenzeichen - {""}).items()):
        weitere = [f"„{o.name}“" for o in gruppe if o.id != objekt.id]
        if weitere:
            hinweise.append(f"Das Aktenzeichen {zeichen} kommt auch in {', '.join(weitere)} vor. "
                            "Die Aufstellung je Aktenzeichen fasst diese Objekte zusammen. "
                            "Bitte mit der Steuerberatung prüfen.")
    return hinweise


def _summiere_zeilen(zeilen):
    """Summiert gleichnamige Zeilen; „art“ bzw. „kategorie“ (Zuordnung zur Anlage V) bleiben erhalten."""
    betraege = defaultdict(lambda: NULL)
    merkmale: dict[str, dict] = {}
    for x in zeilen:
        betraege[x["zeile"]] += x["betrag"]
        merkmale.setdefault(x["zeile"], {k: x[k] for k in ("art", "kategorie") if k in x})
    return [{"zeile": name, "betrag": betrag, **merkmale[name]} for name, betrag in betraege.items()]


def _allgemein(teile: list[dict]) -> dict:
    flaechen = [t["allgemein"]["wohnflaeche"] for t in teile]
    erwerbe = {(e["uebergang"], e["vertragsdatum"]): e for t in teile for e in t["allgemein"]["erwerbe"]}
    return {"wohnflaeche": sum(flaechen) if flaechen and all(f is not None for f in flaechen) else None,
            "erwerbe": [erwerbe[k] for k in sorted(erwerbe, key=lambda k: (k[0], k[1] or k[0]))]}


def _afa_summieren(teile: list[dict]) -> list[dict]:
    je_erwerb = {}
    for teil in teile:
        for zeile in teil["afa"]:
            hinweise = [f"„{teil['objektname']}“: {h}" for h in zeile["hinweise"]]
            erwerb_id = zeile["erwerb_id"]
            if erwerb_id not in je_erwerb:
                je_erwerb[erwerb_id] = {**zeile, "hinweise": hinweise}
                continue
            gesamt = je_erwerb[erwerb_id]
            gesamt["betrag"] += zeile["betrag"]
            gesamt["hinweise"].extend(hinweise)
            for feld in ("anteil_objekt", "restwert"):
                links, rechts = gesamt[feld], zeile[feld]
                gesamt[feld] = links + rechts if links is not None and rechts is not None else None
    return list(je_erwerb.values())


def aufstellung_je_aktenzeichen(db: Session, jahr: int, aktenzeichen: str, schluessel: str = "flaeche",
                                eigentuemer_id: int | None = None, posten: list | None = None) -> dict:
    if posten is not None and eigentuemer_id is not None:
        raise ValueError("Einzelposten gibt es nur für die Aufstellung aller Beteiligten.")
    zeichen = aktenzeichen.strip()
    if not zeichen:
        raise ValueError("Für die Aufstellung über mehrere Objekte bitte ein Aktenzeichen wählen.")
    gruppe = _gruppen(db, {zeichen}).get(zeichen)
    if not gruppe:
        raise ValueError("Zu diesem Aktenzeichen gibt es im Bestand keine Einheit.")

    d12 = {}
    anteile = {}
    for objekt, einheiten in gruppe.items():
        gesperrt, hinweis = alt_hinweis(db, objekt.id, jahr, einheiten)
        if gesperrt:
            raise ValueError(f"„{objekt.name}“: {hinweis}")
        d12[objekt] = hinweis
        anteile[objekt] = anteile_im_jahr(db, objekt.id, jahr, einheiten)

    beteiligte = set.intersection(*(set(a) for a in anteile.values()))
    eigentuemer = None
    if eigentuemer_id is not None:
        eigentuemer = db.get(Eigentuemer, eigentuemer_id)
        for objekt, quoten in anteile.items():
            if eigentuemer is None or not quoten.get(eigentuemer_id):
                raise ValueError(f"„{objekt.name}“: Dieser Eigentümer ist im gewählten Jahr nicht an der "
                                 "Aufstellung dieses Aktenzeichens beteiligt.")

    objekte = [{"immobilie_id": o.id, "name": o.name} for o in gruppe]
    namen = ", ".join(f"„{o.name}“" for o in gruppe)
    hinweise = [f"Enthaltene Objekte: {namen}."]
    if len(gruppe) > 1:
        hinweise.append("Dieses Aktenzeichen umfasst Einheiten aus mehreren Objekten. "
                        "Bitte die gemeinsame Aufstellung mit der Steuerberatung prüfen.")
    teile = []
    for objekt in gruppe:
        teil = aufstellung(db, objekt, jahr, zeichen, schluessel, objektuebergreifend=True,
                           posten=posten)
        if d12[objekt]:
            teil["hinweise"].append(d12[objekt])
        if eigentuemer is not None:
            teil = steuer_anteilig(teil, anteile[objekt][eigentuemer.id], eigentuemer.name)
        hinweise.extend(f"„{objekt.name}“: {h}" for h in teil["hinweise"])
        teile.append({**teil, "objektname": objekt.name})

    einnahmen = _summiere_zeilen(x for teil in teile for x in teil["einnahmen"])
    kosten = defaultdict(list)
    for teil in teile:
        for g in teil["werbungskosten"]:
            kosten[g["gruppe"]].extend(g["posten"])
    werbungskosten = []
    for g in GRUPPEN_REIHENFOLGE:
        if g in kosten:
            posten = sorted(_summiere_zeilen(kosten[g]), key=lambda x: x["zeile"])
            werbungskosten.append({"gruppe": g, "posten": posten, "summe": sum((x["betrag"] for x in posten), NULL)})

    afa = _afa_summieren(teile)
    einnahmen_summe = sum((x["betrag"] for x in einnahmen), NULL)
    werbungskosten_summe = sum((g["summe"] for g in werbungskosten), NULL)
    afa_summe = sum((z["betrag"] for z in afa), NULL)
    werbungskosten_gesamt = werbungskosten_summe + afa_summe
    einheiten = [e for teil in teile for e in teil["auswahl_einheiten"]]
    name = f"Aktenzeichen {zeichen}"
    if eigentuemer is not None:
        name += f" – Anteil {eigentuemer.name}"
    return anreichern({
        "allgemein": _allgemein(teile),
        "immobilie_id": None,
        "name": name,
        "adresse": "",
        "jahr": jahr,
        "objekte": objekte,
        "eigentuemer_ids": sorted(beteiligte),
        "aktenzeichen": [{"aktenzeichen": zeichen, "einheiten": einheiten}],
        "auswahl_aktenzeichen": zeichen,
        "auswahl_einheiten": einheiten,
        "schluessel": schluessel if any(teil["schluessel"] for teil in teile) else None,
        "anteil_gemeinsame_kosten": None,
        "einnahmen": einnahmen,
        "einnahmen_summe": einnahmen_summe,
        "werbungskosten": werbungskosten,
        "werbungskosten_summe": werbungskosten_summe,
        "afa": afa,
        "afa_summe": afa_summe,
        "werbungskosten_gesamt": werbungskosten_gesamt,
        "ergebnis": einnahmen_summe - werbungskosten_gesamt,
        "nicht_abziehbar": _summiere_zeilen(x for teil in teile for x in teil["nicht_abziehbar"]),
        "hinweise": hinweise,
    })
