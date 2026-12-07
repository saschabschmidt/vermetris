"""Erwerbe und Kaufpreise je Objekt (Entscheidung 3.7).

Ein Erwerb hängt über seine Einheiten an Objekten. Liegen alle Einheiten in einem
Objekt, zählt der volle Kaufpreis für dieses Objekt. Umfasst ein Erwerb mehrere
Objekte, wird der Kaufpreis nach den Kaufpreisanteilen der Einheiten aufgeteilt;
fehlen Anteile, wird nichts verteilt, sondern ein Hinweis ausgegeben.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session, selectinload

from app.geld import auf_cent
from app.models import Erwerb, ErwerbNebenkosten
from app.models_extensions import Dokument

UNENTGELTLICH = ("erbschaft", "schenkung")

# Steuerlicher Vorschlag je Art. Nur ein Vorschlag: Kosten der Grundschuld und
# der Finanzierungsvermittlung gehören in der Regel zu den Finanzierungskosten, nicht
# zu den Anschaffungskosten. Die Einordnung bleibt änderbar und ist zu prüfen.
STEUER_VORSCHLAG = {
    "notar_grundschuld": "finanzierung",
    "grundbuch_grundschuld": "finanzierung",
    "finanzierungsvermittlung": "finanzierung",
}
NEBENKOSTEN_TEXT = {
    "grunderwerbsteuer": "Grunderwerbsteuer",
    "notar_kaufvertrag": "Notar (Kaufvertrag)",
    "grundbuch_eigentum": "Grundbuch (Eigentumsumschreibung)",
    "makler": "Makler",
    "gutachten": "Gutachten",
    "notar_grundschuld": "Notar (Grundschuld)",
    "grundbuch_grundschuld": "Grundbuch (Grundschuld)",
    "finanzierungsvermittlung": "Finanzierungsvermittlung",
    "sonstiges": "Sonstiges",
}


def steuer_vorschlag(art: str) -> str:
    return STEUER_VORSCHLAG.get(art, "anschaffung")


def position_lesen(p: ErwerbNebenkosten) -> dict:
    return {"id": p.id, "art": p.art, "bezeichnung": p.bezeichnung, "betrag": None if p.betrag is None else float(p.betrag),
            "status": p.status, "traeger": p.traeger, "steuer": p.steuer, "steuer_vorschlag": steuer_vorschlag(p.art),
            "schaetz_satz": None if p.schaetz_satz is None else float(p.schaetz_satz),
            "beleg_dokument_id": p.beleg_dokument_id, "darlehen_id": p.darlehen_id, "bezahlt_am": p.bezahlt_am, "notiz": p.notiz}


def nebenkosten_finanzierung(erwerb: Erwerb) -> Decimal:
    return sum((p.betrag for p in erwerb.nebenkosten_positionen
                if p.traeger == "kaeufer" and p.steuer == "finanzierung" and p.betrag is not None), Decimal("0.00"))


def positionen_darlehen_zuordnen(liste: list[dict], neue_darlehen_ids: list[int], gewaehlte_ids: set[int]) -> list[dict]:
    """Nur Erwerbs-Assistent: löst darlehen_neu_index auf darlehen_id auf und prüft die Zuordnung.

    Eine Position kann höchstens einem Darlehen zugeordnet sein; die Zuordnung ist nur
    bei der steuerlichen Einordnung „Finanzierung“ zulässig. neue_darlehen_ids enthält die
    Ids der in dieser Anfrage neu angelegten Darlehen in Reihenfolge von darlehen_neu.
    """
    ergebnis: list[dict] = []
    for nr, daten in enumerate(liste, start=1):
        daten = dict(daten)
        index = daten.pop("darlehen_neu_index", None)
        darlehen_id = daten.get("darlehen_id")
        name = daten.get("bezeichnung") or NEBENKOSTEN_TEXT.get(daten["art"], daten["art"])
        if index is not None and darlehen_id is not None:
            raise HTTPException(status_code=422, detail=f"Position {nr} ({name}): darlehen_id und darlehen_neu_index sind gleichzeitig gesetzt; bitte nur eines von beiden angeben.")
        steuer = daten.get("steuer") or steuer_vorschlag(daten["art"])
        if (index is not None or darlehen_id is not None) and steuer != "finanzierung":
            raise HTTPException(status_code=422, detail=f"Position {nr} ({name}): Eine Zuordnung zu einem Darlehen ist nur bei der steuerlichen Einordnung „Finanzierungskosten“ möglich.")
        if index is not None:
            if not neue_darlehen_ids:
                raise HTTPException(status_code=422, detail=f"Position {nr} ({name}): darlehen_neu_index {index} ist ungültig; die Anfrage enthält keine neuen Darlehen.")
            if not (0 <= index < len(neue_darlehen_ids)):
                raise HTTPException(status_code=422, detail=f"Position {nr} ({name}): darlehen_neu_index {index} ist ungültig; gültige Indizes sind 0 bis {len(neue_darlehen_ids) - 1}.")
            daten["darlehen_id"] = neue_darlehen_ids[index]
            darlehen_id = daten["darlehen_id"]
        if darlehen_id is not None and darlehen_id not in gewaehlte_ids:
            raise HTTPException(status_code=422, detail=f"Position {nr} ({name}): Das Darlehen {darlehen_id} gehört nicht zu den in diesem Ablauf gewählten Darlehen.")
        ergebnis.append(daten)
    return ergebnis


def positionen_abgleichen(db: Session, erwerb: Erwerb, liste: list[dict]) -> None:
    """Ersetzt die Nebenkostenpositionen: mit id ändern, ohne id anlegen, fehlende entfernen."""
    vorhanden = {p.id: p for p in erwerb.nebenkosten_positionen}
    behalten: set[int] = set()
    for nr, daten in enumerate(liste, start=1):
        daten = dict(daten)
        pid = daten.pop("id", None)
        daten.pop("bank_bezahlt", None)  # nur Lesefelder der Read-Antwort
        daten.pop("bank_zuordnungen", None)
        if daten.pop("darlehen_neu_index", None) is not None:
            raise HTTPException(status_code=422, detail=f"Position {nr}: darlehen_neu_index ist nur im Erwerbs-Assistenten zulässig.")
        name = daten.get("bezeichnung") or NEBENKOSTEN_TEXT.get(daten["art"], daten["art"])
        if daten.get("traeger", "kaeufer") == "kaeufer" and daten.get("betrag") is None:
            raise HTTPException(status_code=422, detail=f"Position {nr} ({name}): Betrag fehlt. Nur bei Kostenträger Verkäufer ist er optional.")
        if not daten.get("steuer"):
            daten["steuer"] = steuer_vorschlag(daten["art"])
        beleg = daten.get("beleg_dokument_id")
        if beleg is not None:
            dok = db.get(Dokument, beleg)
            if dok is None or dok.geloescht_am is not None or dok.objekt_typ != "erwerb" or dok.objekt_id != erwerb.id:
                raise HTTPException(status_code=422, detail=f"Position {nr} ({name}): Der Beleg muss ein Dokument dieses Erwerbs sein.")
        darlehen_id = daten.get("darlehen_id")
        if darlehen_id is not None:
            from app.models import Darlehen

            d = db.get(Darlehen, darlehen_id)
            objekte = {e.immobilie_id for e in erwerb.einheiten}
            if d is None or not (d.erwerb_id == erwerb.id or d.immobilie_id in objekte):
                raise HTTPException(status_code=422, detail=f"Position {nr} ({name}): Das Darlehen gehört nicht zu diesem Erwerb oder seinen Objekten.")
        if "betrag" in daten and daten["betrag"] is not None:
            daten["betrag"] = auf_cent(daten["betrag"])
        if pid is None:
            p = ErwerbNebenkosten(**daten)
            erwerb.nebenkosten_positionen.append(p)
        else:
            p = vorhanden.get(pid)
            if p is None:
                raise HTTPException(status_code=422, detail=f"Position {nr}: Die Position {pid} gehört nicht zu diesem Erwerb.")
            for feld, wert in daten.items():
                setattr(p, feld, wert)
            behalten.add(pid)
    from app.models_extensions import BankZuordnung
    from app.services.bankzuordnung import loeschen_verhindern

    for pid, p in vorhanden.items():
        if pid not in behalten:
            loeschen_verhindern(db, erwerb_nebenkosten_id=pid)  # 409, solange eine aktive Bankzuordnung existiert
            # Historie bleibt erhalten, der FK wird geloest (SET NULL), damit die Position entfernt werden darf
            db.query(BankZuordnung).filter(BankZuordnung.erwerb_nebenkosten_id == pid).update({"erwerb_nebenkosten_id": None})
            erwerb.nebenkosten_positionen.remove(p)


def _text_euro(d: Decimal) -> str:
    return f"{d:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def erwerb_hinweise(erwerb: Erwerb) -> list[str]:
    hinweise: list[str] = []
    geschaetzt = [p for p in erwerb.nebenkosten_positionen if p.status == "schaetzung" and p.traeger == "kaeufer"]
    if geschaetzt:
        n = len(geschaetzt)
        hinweise.append(f"{n} Nebenkostenposition{'en sind' if n > 1 else ' ist'} geschätzt; bitte den Rechnungsbetrag eintragen und die Rechnung hinterlegen.")
    if erwerb.art in UNENTGELTLICH and erwerb.vorgaenger_afa_basis is None:
        hinweise.append("Unentgeltlicher Erwerb: Für die Fortführung der AfA die Werte des Rechtsvorgängers eintragen (Vorschlag, bitte mit Steuerberatung prüfen).")
    if erwerb.art == "neubau":
        hinweise.append("Neubau: Herstellungskosten bitte vorerst als Betrag eintragen; das Sammeln aus Ausgaben folgt später.")
    if erwerb.vertragsdatum and erwerb.vertragsdatum > erwerb.datum:
        hinweise.append("Der Übergang von Nutzen und Lasten liegt vor dem Vertragsdatum; bitte prüfen.")
    einheiten = erwerb.einheiten
    if not einheiten:
        hinweise.append("Diesem Erwerb ist noch keine Einheit zugeordnet.")
        return hinweise
    objekte = {e.immobilie_id for e in einheiten}
    anteile = [e.kaufpreisanteil for e in einheiten]
    if len(objekte) > 1:
        if any(a is None for a in anteile):
            hinweise.append("Der Erwerb umfasst mehrere Objekte: Bitte Kaufpreisanteile je Einheit eintragen, damit Kaufpreis und LTV je Objekt berechnet werden können.")
        elif sum(anteile) != erwerb.kaufpreis:
            hinweise.append(f"Die Kaufpreisanteile ergeben {_text_euro(sum(anteile))}, der Kaufpreis beträgt {_text_euro(erwerb.kaufpreis)}.")
    elif all(a is not None for a in anteile) and sum(anteile) != erwerb.kaufpreis:
        hinweise.append(f"Die Kaufpreisanteile ergeben {_text_euro(sum(anteile))}, der Kaufpreis beträgt {_text_euro(erwerb.kaufpreis)}.")
    return hinweise


@dataclass
class ObjektKauf:
    kaufpreis: Optional[Decimal] = Decimal("0.00")  # None = Aufteilung fehlt
    erstes_kaufdatum: Optional[date] = None
    hinweise: list[str] = field(default_factory=list)


def kauf_je_objekt(db: Session) -> dict[int, ObjektKauf]:
    """Kaufpreis-Summe und erstes Kaufdatum je Objekt aus den Erwerben."""
    ergebnis: dict[int, ObjektKauf] = {}
    erwerbe = db.query(Erwerb).options(selectinload(Erwerb.einheiten)).all()
    for erwerb in erwerbe:
        objekte = sorted({e.immobilie_id for e in erwerb.einheiten})
        for objekt_id in objekte:
            kauf = ergebnis.setdefault(objekt_id, ObjektKauf())
            kauf.erstes_kaufdatum = min(filter(None, [kauf.erstes_kaufdatum, erwerb.datum]))
            if len(objekte) == 1:
                anteil: Optional[Decimal] = erwerb.kaufpreis
            else:
                eigene = [e.kaufpreisanteil for e in erwerb.einheiten if e.immobilie_id == objekt_id]
                anteil = None if any(a is None for a in eigene) else sum(eigene, Decimal("0.00"))
                if anteil is None:
                    kauf.hinweise.append(f"Kaufpreisaufteilung für „{erwerb.bezeichnung or erwerb.datum}“ fehlt.")
            kauf.kaufpreis = None if (kauf.kaufpreis is None or anteil is None) else kauf.kaufpreis + anteil

    return ergebnis
