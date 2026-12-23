"""Digitale Grundrisse je Einheit: prüfen, importieren, anzeigen.

Vermetris bindet kein KI-Werkzeug ein. Der Grundriss entsteht außerhalb (KI-Werkzeug nach Wahl
mit dem Prompt zum Kopieren, oder von Hand) und wird hier als JSON eingefügt oder hochgeladen.
"""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import zeitbasis
from app.db import get_db
from app.models import Einheit
from app.models_grundriss import Grundriss
from app.schemas_grundriss import (
    VERSION, Flaechenabgleich, GrundrissCreate, GrundrissVergleich, GrundrissMassnahme, GrundrissKurz, GrundrissModell, GrundrissPruefen, GrundrissRead, GrundrissUpdate,
    Pruefbericht, json_schema,
)
from app.services import audit, grundriss_mengen, grundriss_svg, grundriss_vergleich, massnahme_raeume
from app.services import grundriss as dienst
from app.zugriff import nur_admin

router = APIRouter(tags=["grundrisse"], dependencies=[nur_admin])

PROMPT = Path(__file__).resolve().parents[1] / "daten" / "grundriss_prompt.txt"


class GrundrissPrompt(BaseModel):
    prompt: str


def _einheit(db: Session, einheit_id: int) -> Einheit:
    einheit = db.get(Einheit, einheit_id)
    if einheit is None:
        raise HTTPException(status_code=404, detail="Einheit nicht gefunden.")
    return einheit


def _fassung(db: Session, einheit_id: int, grundriss_id: int) -> Grundriss:
    fassung = db.get(Grundriss, grundriss_id)
    if fassung is None or fassung.einheit_id != einheit_id:
        raise HTTPException(status_code=404, detail="Grundriss nicht gefunden.")
    return fassung


def _faktor(wert: Decimal | str) -> str:
    return "0.5" if Decimal(str(wert)) == Decimal("0.5") else "0.25"


def _pruefen(einheit: Einheit, inhalt: str | dict, faktor: str) -> dienst.Ergebnis:
    return dienst.pruefen(inhalt, faktor, stammdaten_flaeche=einheit.flaeche, stammdaten_zimmer=einheit.zimmeranzahl)


def aktuelle_fassung(db: Session, einheit_id: int) -> Grundriss | None:
    """Die heute gültige Fassung: die jüngste mit `gueltig_ab` bis heute."""
    return db.scalars(select(Grundriss).where(Grundriss.einheit_id == einheit_id, Grundriss.gueltig_ab <= zeitbasis.heute())
                      .order_by(Grundriss.gueltig_ab.desc(), Grundriss.id.desc())).first()


def weicht_ab(berechnet: Decimal, einheit_flaeche: float | None) -> bool:
    """Mehr als 1 % und mindestens 0,5 m² Unterschied; ohne erfasste Fläche immer."""
    if not einheit_flaeche:
        return True
    differenz = abs(float(berechnet) - einheit_flaeche)
    return differenz >= 0.5 and differenz / einheit_flaeche > 0.01


def _gezeichnet(modell: dict) -> bool:
    return any(g.get("waende") or any("polygon" in r for r in g.get("raeume", [])) for g in modell.get("geschosse", []))


def _kurz(db: Session, f: Grundriss, einheit: Einheit | None = None, aktuell_id: int | None = None) -> GrundrissKurz:
    einheit = einheit or _einheit(db, f.einheit_id)
    if aktuell_id is None:
        aktuell = aktuelle_fassung(db, f.einheit_id)
        aktuell_id = aktuell.id if aktuell else 0
    offen = (f.id == aktuell_id and f.status == "geprueft" and f.flaechenabgleich is None
             and weicht_ab(f.wohnflaeche_berechnet, einheit.flaeche))
    return GrundrissKurz(
        id=f.id, einheit_id=f.einheit_id, gueltig_ab=f.gueltig_ab, bezeichnung=f.bezeichnung, status=f.status,  # type: ignore[arg-type]
        format_version=f.format_version, faktor_aussenflaechen=_faktor(f.faktor_aussenflaechen),  # type: ignore[arg-type]
        wohnflaeche_berechnet=f.wohnflaeche_berechnet, erstellt_am=f.erstellt_am, geaendert_am=f.geaendert_am,
        flaechenabgleich=f.flaechenabgleich, flaechenabgleich_am=f.flaechenabgleich_am,  # type: ignore[arg-type]
        gezeichnet=_gezeichnet(f.modell), abgleich_offen=offen,
    )


def _lesen(db: Session, f: Grundriss) -> GrundrissRead:
    einheit = _einheit(db, f.einheit_id)
    ergebnis = _pruefen(einheit, f.modell, _faktor(f.faktor_aussenflaechen))
    return GrundrissRead(**_kurz(db, f, einheit).model_dump(), modell=f.modell, pruefbericht=ergebnis.bericht,
                         massnahmen=[GrundrissMassnahme(**m) for m in massnahme_raeume.massnahmen_der_fassung(db, f.id)],
                         mengen=grundriss_mengen.berechnen(GrundrissModell.model_validate(f.modell)))


def _fehlertext(bericht: Pruefbericht) -> str:
    fehler = [b.meldung for b in bericht.befunde if b.stufe == "fehler"]
    rest = f" (und {len(fehler) - 3} weitere)" if len(fehler) > 3 else ""
    return "Der Grundriss enthält Fehler: " + "; ".join(fehler[:3]) + rest


def _speichern(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Für dieses Datum gibt es schon eine Fassung des Grundrisses.")


@router.get("/grundrisse/schema", response_model=dict)
def schema_herunterladen():
    """JSON Schema des Formats vermetris-grundriss für KI-Werkzeuge."""
    return json_schema()


@router.get("/einheiten/{einheit_id}/grundrisse/prompt", response_model=GrundrissPrompt)
def prompt(einheit_id: int, faktor_aussenflaechen: str = "0.25", db: Session = Depends(get_db)):
    """Prompt zum Kopieren, mit den bekannten Angaben aus den Stammdaten und der letzten Fassung."""
    einheit = _einheit(db, einheit_id)
    angaben: list[str] = []
    if einheit.flaeche:
        angaben.append(f"- Wohnfläche laut Unterlagen: {einheit.flaeche:.2f} m²".replace(".", ","))
    if einheit.zimmeranzahl:
        angaben.append(f"- Zimmer: {einheit.zimmeranzahl:g}".replace(".", ","))
    letzte = db.scalars(select(Grundriss).where(Grundriss.einheit_id == einheit_id)
                        .order_by(Grundriss.gueltig_ab.desc())).first()
    if letzte is not None:
        namen = [r.get("name", "") for g in letzte.modell.get("geschosse", []) for r in g.get("raeume", [])]
        if namen:
            angaben.append("- Räume: " + ", ".join(n for n in namen if n))
    if not angaben:
        angaben.append("- (keine bekannt; Wohnfläche und Räume aus dem Plan lesen)")
    anteil = "zur Hälfte" if _faktor(faktor_aussenflaechen) == "0.5" else "zu einem Viertel"
    text = PROMPT.read_text(encoding="utf-8").replace("{bekannte_angaben}", "\n".join(angaben)).replace("{aussenanteil}", anteil)
    return GrundrissPrompt(prompt=text)


@router.post("/einheiten/{einheit_id}/grundrisse/pruefen", response_model=Pruefbericht)
def pruefen(einheit_id: int, payload: GrundrissPruefen, db: Session = Depends(get_db)):
    """Grundriss prüfen und die Flächen berechnen, ohne zu speichern."""
    return _pruefen(_einheit(db, einheit_id), payload.inhalt, payload.faktor_aussenflaechen).bericht


@router.get("/einheiten/{einheit_id}/grundrisse", response_model=list[GrundrissKurz])
def liste(einheit_id: int, db: Session = Depends(get_db)):
    einheit = _einheit(db, einheit_id)
    fassungen = db.scalars(select(Grundriss).where(Grundriss.einheit_id == einheit_id)
                           .order_by(Grundriss.gueltig_ab.desc(), Grundriss.id.desc())).all()
    aktuell = aktuelle_fassung(db, einheit_id)
    return [_kurz(db, f, einheit, aktuell.id if aktuell else 0) for f in fassungen]


@router.post("/einheiten/{einheit_id}/grundrisse", response_model=GrundrissRead, status_code=201)
def anlegen(einheit_id: int, payload: GrundrissCreate, db: Session = Depends(get_db)):
    einheit = _einheit(db, einheit_id)
    ergebnis = _pruefen(einheit, payload.inhalt, payload.faktor_aussenflaechen)
    if not ergebnis.bericht.gueltig or ergebnis.modell is None or ergebnis.bericht.berechnung is None:
        raise HTTPException(status_code=422, detail=_fehlertext(ergebnis.bericht))
    jetzt = zeitbasis.jetzt()
    fassung = Grundriss(
        einheit_id=einheit_id, gueltig_ab=payload.gueltig_ab,
        bezeichnung=(payload.bezeichnung or "").strip() or ergebnis.modell.bezeichnung,
        modell=ergebnis.normalisiert, format_version=VERSION,
        faktor_aussenflaechen=Decimal(payload.faktor_aussenflaechen),
        wohnflaeche_berechnet=ergebnis.bericht.berechnung.wohnflaeche,
        status="entwurf", erstellt_am=jetzt, geaendert_am=jetzt,
    )
    db.add(fassung)
    _speichern(db)
    db.refresh(fassung)
    return _lesen(db, fassung)


@router.get("/einheiten/{einheit_id}/grundrisse/{grundriss_id}", response_model=GrundrissRead)
def lesen(einheit_id: int, grundriss_id: int, db: Session = Depends(get_db)):
    return _lesen(db, _fassung(db, einheit_id, grundriss_id))


@router.patch("/einheiten/{einheit_id}/grundrisse/{grundriss_id}", response_model=GrundrissRead)
def aendern(einheit_id: int, grundriss_id: int, payload: GrundrissUpdate, db: Session = Depends(get_db)):
    fassung = _fassung(db, einheit_id, grundriss_id)
    daten = payload.model_dump(exclude_unset=True)
    if "gueltig_ab" in daten:
        if daten["gueltig_ab"] is None:
            raise HTTPException(status_code=422, detail="Bitte ein Datum für „gültig ab“ angeben.")
        fassung.gueltig_ab = daten["gueltig_ab"]
    if "bezeichnung" in daten:
        fassung.bezeichnung = (daten["bezeichnung"] or "").strip() or None
    if daten.get("status") is not None:
        fassung.status = daten["status"]
    if daten.get("faktor_aussenflaechen") is not None and Decimal(daten["faktor_aussenflaechen"]) != fassung.faktor_aussenflaechen:
        fassung.faktor_aussenflaechen = Decimal(daten["faktor_aussenflaechen"])
        fassung.flaechenabgleich = fassung.flaechenabgleich_am = None
    if daten.get("inhalt") is not None:
        ergebnis = _pruefen(_einheit(db, einheit_id), daten["inhalt"], _faktor(fassung.faktor_aussenflaechen))
        if not ergebnis.bericht.gueltig or ergebnis.modell is None:
            raise HTTPException(status_code=422, detail=_fehlertext(ergebnis.bericht))
        fehlend = sorted(massnahme_raeume.zugeordnete_raeume(db, fassung.id) - set(massnahme_raeume.raumnamen(ergebnis.normalisiert or {})))
        if fehlend:
            raise HTTPException(status_code=409, detail="Diesen Räumen sind Maßnahmen zugeordnet; sie müssen erhalten bleiben: "
                                + ", ".join(fehlend) + ". Ein Umbau wird als neue Fassung erfasst.")
        if ergebnis.normalisiert != fassung.modell:
            fassung.flaechenabgleich = fassung.flaechenabgleich_am = None
        fassung.modell = ergebnis.normalisiert
        fassung.format_version = VERSION
        # Inhaltliche Änderung: Die Fassung muss erneut geprüft werden.
        if daten.get("status") is None:
            fassung.status = "entwurf"
    modell = GrundrissModell.model_validate(fassung.modell)
    fassung.wohnflaeche_berechnet = dienst.berechnen(modell, _faktor(fassung.faktor_aussenflaechen)).wohnflaeche
    fassung.geaendert_am = zeitbasis.jetzt()
    _speichern(db)
    db.refresh(fassung)
    return _lesen(db, fassung)


@router.get("/einheiten/{einheit_id}/grundrisse/{grundriss_id}/zeichnung.svg", response_class=Response,
            responses={200: {"content": {"image/svg+xml": {}}}})
def zeichnung(einheit_id: int, grundriss_id: int, db: Session = Depends(get_db)):
    """Zeichnung der Fassung als SVG, aus dem Modell berechnet."""
    f = _fassung(db, einheit_id, grundriss_id)
    svg = grundriss_svg.zeichnen(GrundrissModell.model_validate(f.modell), _faktor(f.faktor_aussenflaechen))
    if svg is None:
        raise HTTPException(status_code=404, detail="Die Räume dieser Fassung haben keine Lage im Plan; es gibt keine Zeichnung.")
    return Response(content=svg, media_type="image/svg+xml", headers={
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
        "Cache-Control": "no-store",
    })


def _vergleich(db: Session, einheit_id: int, grundriss_id: int, mit: int) -> tuple[Grundriss, Grundriss, grundriss_vergleich.Ergebnis]:
    """(frühere, spätere Fassung, Ergebnis); die Reihenfolge ergibt sich aus „gültig ab“."""
    a, b = _fassung(db, einheit_id, mit), _fassung(db, einheit_id, grundriss_id)
    if a.id == b.id:
        raise HTTPException(status_code=422, detail="Bitte zwei verschiedene Fassungen wählen.")
    if (a.gueltig_ab, a.id) > (b.gueltig_ab, b.id):
        a, b = b, a
    ergebnis = grundriss_vergleich.vergleichen(GrundrissModell.model_validate(a.modell), GrundrissModell.model_validate(b.modell),
                                               _faktor(a.faktor_aussenflaechen), _faktor(b.faktor_aussenflaechen))
    return a, b, ergebnis


@router.get("/einheiten/{einheit_id}/grundrisse/{grundriss_id}/vergleich", response_model=GrundrissVergleich)
def vergleich(einheit_id: int, grundriss_id: int, mit: int, db: Session = Depends(get_db)):
    """Unterschiede zwischen zwei Fassungen: Räume, Flächen, Wände und Öffnungen.

    Verglichen wird immer die frühere mit der späteren Fassung, gleich in welcher Reihenfolge sie
    angegeben sind.
    """
    a, b, e = _vergleich(db, einheit_id, grundriss_id, mit)
    einheit = _einheit(db, einheit_id)
    aktuell = aktuelle_fassung(db, einheit_id)
    aktuell_id = aktuell.id if aktuell else 0
    return GrundrissVergleich(
        vorher=_kurz(db, a, einheit, aktuell_id), nachher=_kurz(db, b, einheit, aktuell_id),
        wohnflaeche_vorher=e.wohnflaeche_vorher, wohnflaeche=e.wohnflaeche, differenz=e.wohnflaeche - e.wohnflaeche_vorher,
        nutzflaeche_vorher=e.nutzflaeche_vorher, nutzflaeche=e.nutzflaeche, zimmer_vorher=e.zimmer_vorher, zimmer=e.zimmer,
        raeume=e.raeume, waende=e.waende, oeffnungen=e.oeffnungen, grob=e.grob, hinweise=e.hinweise,
        gezeichnet=_gezeichnet(b.modell),
    )


@router.get("/einheiten/{einheit_id}/grundrisse/{grundriss_id}/vergleich.svg", response_class=Response,
            responses={200: {"content": {"image/svg+xml": {}}}})
def vergleich_zeichnung(einheit_id: int, grundriss_id: int, mit: int, db: Session = Depends(get_db)):
    """Zeichnung der späteren Fassung mit markierten Änderungen gegenüber der früheren."""
    _, b, e = _vergleich(db, einheit_id, grundriss_id, mit)
    svg = grundriss_svg.zeichnen(GrundrissModell.model_validate(b.modell), _faktor(b.faktor_aussenflaechen), e.markierung)
    if svg is None:
        raise HTTPException(status_code=404, detail="Die Räume der späteren Fassung haben keine Lage im Plan; es gibt keine Zeichnung.")
    return Response(content=svg, media_type="image/svg+xml", headers={
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
        "Cache-Control": "no-store",
    })


@router.get("/einheiten/{einheit_id}/grundrisse/{grundriss_id}/mengen.csv", response_class=Response,
            responses={200: {"content": {"text/csv": {}}}})
def mengen_csv(einheit_id: int, grundriss_id: int, db: Session = Depends(get_db)):
    """Grobe Mengen je Raum als CSV (Semikolon, Dezimalkomma) für Angebote."""
    f = _fassung(db, einheit_id, grundriss_id)
    zeilen = grundriss_mengen.berechnen(GrundrissModell.model_validate(f.modell))
    name = f"mengen-grundriss-{einheit_id}-{f.gueltig_ab:%Y-%m-%d}.csv"
    return Response(content=grundriss_mengen.als_csv(zeilen), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.post("/einheiten/{einheit_id}/grundrisse/{grundriss_id}/flaeche", response_model=GrundrissRead)
def flaeche_abgleichen(einheit_id: int, grundriss_id: int, payload: Flaechenabgleich, db: Session = Depends(get_db)):
    """Berechnete Wohnfläche in die Einheit übernehmen oder die bisherige Fläche ausdrücklich behalten.

    Die Fläche der Einheit wird nie automatisch geändert. Sie gilt ohne Datum; eine Übernahme wirkt
    deshalb auch auf Auswertungen früherer Zeiträume, die die Fläche der Einheit nutzen.
    """
    fassung = _fassung(db, einheit_id, grundriss_id)
    einheit = _einheit(db, einheit_id)
    if payload.aktion != "offen" and fassung.status != "geprueft":
        raise HTTPException(status_code=409, detail="Bitte die Fassung zuerst als geprüft markieren.")
    vorher = einheit.flaeche
    if payload.aktion == "uebernehmen":
        einheit.flaeche = float(fassung.wohnflaeche_berechnet)
        grund = f"Wohnfläche aus dem Grundriss (gültig ab {fassung.gueltig_ab:%d.%m.%Y}) übernommen."
    elif payload.aktion == "behalten":
        grund = f"Bisherige Fläche der Einheit behalten, Grundriss (gültig ab {fassung.gueltig_ab:%d.%m.%Y}) ergibt {fassung.wohnflaeche_berechnet} m²."
    else:
        grund = "Entscheidung zur Fläche zurückgenommen."
    audit.protokollieren(db, fassung, f"flaeche_{payload.aktion}", grund, nachher={
        "einheit_id": einheit_id, "flaeche_vorher": vorher, "flaeche_nachher": einheit.flaeche,
        "wohnflaeche_berechnet": str(fassung.wohnflaeche_berechnet),
    })
    fassung.flaechenabgleich = {"uebernehmen": "uebernommen", "behalten": "behalten"}.get(payload.aktion)
    fassung.flaechenabgleich_am = zeitbasis.jetzt() if fassung.flaechenabgleich else None
    db.commit()
    db.refresh(fassung)
    return _lesen(db, fassung)


@router.delete("/einheiten/{einheit_id}/grundrisse/{grundriss_id}", status_code=204)
def loeschen(einheit_id: int, grundriss_id: int, db: Session = Depends(get_db)):
    fassung = _fassung(db, einheit_id, grundriss_id)
    if massnahme_raeume.hat_zuordnungen(db, grundriss_id=fassung.id):
        raise HTTPException(status_code=409, detail="Löschen nicht möglich: Räumen dieser Fassung sind Maßnahmen zugeordnet.")
    db.delete(fassung)
    db.commit()

