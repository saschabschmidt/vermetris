"""Vorschlag für eine Anlage V je Einheit, Erwerb oder Aktenzeichen, auch über mehrere Objekte."""
from collections import defaultdict

from sqlalchemy.orm import Session

from app.models import Einheit, Erwerb, Immobilie
from app.models_extensions import Eigentuemer
from app.services.anlage_v import anreichern
from app.services.eigentum import anteile_im_jahr, steuer_anteilig
from app.services.mietkonto import NULL
from app.services.q5 import alt_hinweis
from app.services.steuer import GRUPPEN_REIHENFOLGE, aufstellung, az, hinweise_aktenzeichen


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


def _afa_summieren(teile: list[dict], einzeln: bool = False) -> list[dict]:
    je_erwerb = {}
    for teil in teile:
        for zeile in teil["afa"]:
            hinweise = list(zeile["hinweise"]) if einzeln else [f"„{teil['objektname']}“: {h}" for h in zeile["hinweise"]]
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
    zeichen = aktenzeichen.strip()
    if not zeichen:
        raise ValueError("Für die Aufstellung über mehrere Objekte bitte ein Aktenzeichen wählen.")
    gruppe = _gruppen(db, {zeichen}).get(zeichen)
    if not gruppe:
        raise ValueError("Zu diesem Aktenzeichen gibt es im Bestand keine Einheit.")
    hinweise = [f"Enthaltene Objekte: {_objektnamen(gruppe)}."]
    if len(gruppe) > 1:
        hinweise.append("Dieses Aktenzeichen umfasst Einheiten aus mehreren Objekten. "
                        "Bitte die gemeinsame Aufstellung mit der Steuerberatung prüfen.")
    return _zusammenfassen(db, jahr, gruppe, f"Aktenzeichen {zeichen}", hinweise, schluessel, eigentuemer_id, posten,
                           aktenzeichen=zeichen)


def einheiten_auswahl(db: Session, einheit_id: int | None, erwerb_id: int | None) -> tuple[str, dict[Immobilie, set[int]]]:
    """Name und Einheiten je Objekt für die Aufstellung einer Einheit oder eines Erwerbs."""
    if einheit_id is not None:
        einheit = db.get(Einheit, einheit_id)
        if einheit is None:
            raise LookupError("Einheit nicht gefunden")
        return (f"{einheit.bezeichnung or einheit.typ or f'Einheit {einheit.id}'} · {einheit.immobilie.name}",
                {einheit.immobilie: {einheit.id}})
    erwerb = db.get(Erwerb, erwerb_id)
    if erwerb is None:
        raise LookupError("Erwerb nicht gefunden")
    if not erwerb.einheiten:
        raise ValueError("Diesem Erwerb ist noch keine Einheit zugeordnet.")
    gruppe: dict[Immobilie, set[int]] = {}
    for e in sorted(erwerb.einheiten, key=lambda e: (e.immobilie_id, e.id)):
        gruppe.setdefault(e.immobilie, set()).add(e.id)
    datum = f"{erwerb.datum:%d.%m.%Y}"
    return f"{erwerb.bezeichnung} · {datum}" if erwerb.bezeichnung else f"Erwerb vom {datum}", gruppe


def aufstellung_je_auswahl(db: Session, jahr: int, name: str, gruppe: dict[Immobilie, set[int]], schluessel: str = "flaeche",
                           eigentuemer_id: int | None = None, posten: list | None = None) -> dict:
    """Aufstellung für eine Einheit oder die Einheiten eines Erwerbs."""
    hinweise = [f"Enthaltene Objekte: {_objektnamen(gruppe)}."] if len(gruppe) > 1 else []
    hinweise += hinweise_aktenzeichen(db, set().union(*gruppe.values()))
    return _zusammenfassen(db, jahr, gruppe, name, hinweise, schluessel, eigentuemer_id, posten)


def _objektnamen(gruppe: dict[Immobilie, set[int]]) -> str:
    return ", ".join(f"„{o.name}“" for o in gruppe)


def _zusammenfassen(db: Session, jahr: int, gruppe: dict[Immobilie, set[int]], name: str, hinweise: list[str], schluessel: str,
                    eigentuemer_id: int | None, posten: list | None, aktenzeichen: str | None = None) -> dict:
    if posten is not None and eigentuemer_id is not None:
        raise ValueError("Einzelposten gibt es nur für die Aufstellung aller Beteiligten.")

    def zu(objekt: Immobilie, text: str) -> str:
        return f"„{objekt.name}“: {text}" if aktenzeichen is not None or len(gruppe) > 1 else text

    d12 = {}
    anteile = {}
    for objekt, einheiten in gruppe.items():
        gesperrt, hinweis = alt_hinweis(db, objekt.id, jahr, einheiten)
        if gesperrt:
            raise ValueError(zu(objekt, hinweis or ""))
        d12[objekt] = hinweis
        anteile[objekt] = anteile_im_jahr(db, objekt.id, jahr, einheiten)

    beteiligte = set.intersection(*(set(a) for a in anteile.values()))
    eigentuemer = None
    if eigentuemer_id is not None:
        eigentuemer = db.get(Eigentuemer, eigentuemer_id)
        for objekt, quoten in anteile.items():
            if eigentuemer is None or not quoten.get(eigentuemer_id):
                raise ValueError(zu(objekt, "Dieser Eigentümer ist im gewählten Jahr nicht an der "
                                    f"{'Aufstellung dieses Aktenzeichens' if aktenzeichen is not None else 'gewählten Aufstellung'} beteiligt."))

    objekte = [{"immobilie_id": o.id, "name": o.name} for o in gruppe]
    hinweise = list(hinweise)
    teile = []
    for objekt, einheiten in gruppe.items():
        teil = aufstellung(db, objekt, jahr, aktenzeichen, schluessel, einheit_ids=None if aktenzeichen is not None else einheiten,
                           objektuebergreifend=True, posten=posten)
        if d12[objekt]:
            teil["hinweise"].append(d12[objekt])
        if eigentuemer is not None:
            teil = steuer_anteilig(teil, anteile[objekt][eigentuemer.id], eigentuemer.name)
        hinweise.extend(zu(objekt, h) for h in teil["hinweise"])
        teile.append({**teil, "objektname": objekt.name})

    einnahmen = _summiere_zeilen(x for teil in teile for x in teil["einnahmen"])
    kosten = defaultdict(list)
    for teil in teile:
        for g in teil["werbungskosten"]:
            kosten[g["gruppe"]].extend(g["posten"])
    werbungskosten = []
    for g in GRUPPEN_REIHENFOLGE:
        if g in kosten:
            zeilen = sorted(_summiere_zeilen(kosten[g]), key=lambda x: x["zeile"])
            werbungskosten.append({"gruppe": g, "posten": zeilen, "summe": sum((x["betrag"] for x in zeilen), NULL)})

    afa = _afa_summieren(teile, einzeln=aktenzeichen is None and len(teile) == 1)
    einnahmen_summe = sum((x["betrag"] for x in einnahmen), NULL)
    werbungskosten_summe = sum((g["summe"] for g in werbungskosten), NULL)
    afa_summe = sum((z["betrag"] for z in afa), NULL)
    werbungskosten_gesamt = werbungskosten_summe + afa_summe
    einheiten_namen = [e for teil in teile for e in teil["auswahl_einheiten"]]
    je_zeichen = defaultdict(list)
    for teil in teile:
        for z in teil["aktenzeichen"]:
            je_zeichen[z["aktenzeichen"]].extend(z["einheiten"])
    if eigentuemer is not None:
        name += f" – Anteil {eigentuemer.name}"
    return anreichern({
        "allgemein": _allgemein(teile),
        "immobilie_id": None,
        "name": name,
        "adresse": "; ".join(dict.fromkeys(teil["adresse"] for teil in teile if teil["adresse"])) if aktenzeichen is None else "",
        "jahr": jahr,
        "objekte": objekte,
        "eigentuemer_ids": sorted(beteiligte),
        "aktenzeichen": [{"aktenzeichen": aktenzeichen, "einheiten": einheiten_namen}] if aktenzeichen is not None
                        else [{"aktenzeichen": z, "einheiten": n} for z, n in sorted(je_zeichen.items(), key=lambda x: (not x[0], x[0]))],
        "auswahl_aktenzeichen": aktenzeichen,
        "auswahl_einheiten": einheiten_namen,
        "schluessel": schluessel if any(teil["schluessel"] for teil in teile) else None,
        "anteil_gemeinsame_kosten": teile[0]["anteil_gemeinsame_kosten"] if aktenzeichen is None and len(teile) == 1 else None,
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
