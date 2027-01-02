"""Dokumentenablage (Plan-Schritt 2.6).

Dateien liegen in einer lesbaren Ordnerstruktur unter dem Ablageort
(VERMETRIS_DOCUMENTS_DIR, sonst data/dokumente), damit sie auch ohne Vermetris
auffindbar bleiben:

    <ablage>/vertraege/12-test-krueger-we-12/2026-03-01_mietvertrag_mietvertrag-test-kruger.pdf
    <ablage>/objekte/3-lindenhof-12/2026-11-21_protokoll_uebergabe.jpg
    <ablage>/_papierkorb/…   (gelöschte Dokumente, gleiche Struktur)

In der Datenbank steht der Pfad relativ zum Ablageort; der Ablageort kann also
umziehen. Jede Datei bekommt eine SHA-256-Prüfsumme: Sie erkennt doppelte
Uploads und stille Veränderungen.
"""
from __future__ import annotations

import io
from contextlib import contextmanager

import hashlib
import logging
import os
import re
import shutil
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import BinaryIO, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app import zeitbasis
from app.config import MAX_DOCUMENT_BYTES, documents_dir_is_custom, get_documents_dir
from app.models import Darlehen, Einheit, Erwerb, Immobilie, Massnahme, Mietvertrag
from app.models_extensions import Dokument

log = logging.getLogger("vermetris.dokumente")

PAPIERKORB = "_papierkorb"
TEMP = ".upload"

# Ziel eines Dokuments → Ordnername
OBJEKT_TYPEN = {
    "mietvertrag": "vertraege",
    "immobilie": "objekte",
    "einheit": "einheiten",
    "darlehen": "darlehen",
    "erwerb": "erwerbe",
    "massnahme": "massnahmen",
}

KATEGORIEN = {
    "mietvertrag": "Mietvertrag",
    "nachtrag": "Nachtrag",
    "mieterhoehung": "Mieterhöhung",
    "kuendigung": "Kündigung",
    "protokoll": "Protokoll",
    "wohnungsgeberbestaetigung": "Wohnungsgeberbestätigung",
    "korrespondenz": "Schriftverkehr",
    "abrechnung": "Abrechnung",
    "betriebskosten": "Betriebskostenabrechnung",
    "rechnung": "Rechnung",
    "angebot": "Angebot",
    "darlehensvertrag": "Darlehensvertrag",
    "zinsbescheinigung": "Zinsbescheinigung",
    "kaufvertrag": "Kaufvertrag",
    "foto": "Foto",
    "grundriss": "Grundriss",
    "wohnflaeche": "Wohnflächenberechnung",
    "grundbuch": "Grundbuchauszug",
    "teilungserklaerung": "Teilungserklärung, Aufteilungsplan",
    "weg_protokoll": "Protokoll der Eigentümerversammlung",
    "weg_abrechnung": "Jahresabrechnung der WEG",
    "wirtschaftsplan": "Wirtschaftsplan der WEG",
    "energieausweis": "Energieausweis",
    "flurkarte": "Flurkarte, Lageplan",
    "gebaeudeversicherung": "Gebäudeversicherung",
    "sonstiges": "Sonstiges",
}

# Erlaubte Dateitypen (PDF und Bilder), erkannt am Inhalt.
DATEITYPEN = {
    "application/pdf": (b"%PDF-", ".pdf"),
    "image/jpeg": (b"\xff\xd8\xff", ".jpg"),
    "image/png": (b"\x89PNG\r\n\x1a\n", ".png"),
}


class AblageNichtVerfuegbar(Exception):
    pass


@dataclass
class AblageStatus:
    pfad: str
    eigener_ort: bool
    verfuegbar: bool
    meldung: str


def ablage_pruefen(anlegen_wenn_standard: bool = True) -> AblageStatus:
    """Prüft, ob der Ablageort existiert und beschreibbar ist.

    Der Standardort wird bei Bedarf angelegt; ein eigener Ort (z. B. NAS) nie,
    denn ein fehlender eigener Ort bedeutet meist, dass die Freigabe nicht
    eingebunden ist.
    """
    ort = get_documents_dir()
    eigener = documents_dir_is_custom()
    try:
        if not ort.exists():
            if eigener or not anlegen_wenn_standard:
                return AblageStatus(str(ort), eigener, False, f"Der Ablageort {ort} existiert nicht. Ist die Freigabe eingebunden?")
            ort.mkdir(parents=True, exist_ok=True)
        if not ort.is_dir():
            return AblageStatus(str(ort), eigener, False, f"Der Ablageort {ort} ist kein Ordner.")
        probe = ort / f".schreibtest-{uuid.uuid4().hex}"
        probe.write_bytes(b"ok")
        probe.unlink()
    except OSError as fehler:
        return AblageStatus(str(ort), eigener, False, f"Der Ablageort {ort} ist nicht beschreibbar: {fehler.strerror or fehler}")
    return AblageStatus(str(ort), eigener, True, "Ablage bereit.")


def _ablage_oder_503() -> Path:
    status = ablage_pruefen()
    if not status.verfuegbar:
        raise HTTPException(status_code=503, detail="Dokumentenablage nicht erreichbar. Mount und Serverprotokoll prüfen.")
    return Path(status.pfad)


def _slug(text: str, max_laenge: int = 50) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower()
    return (text[:max_laenge].rstrip("-")) or "dokument"


def ziel_oder_404(db: Session, objekt_typ: str, objekt_id: int) -> tuple[object, str]:
    """Liefert das Zielobjekt und einen lesbaren Ordnernamen."""
    if objekt_typ not in OBJEKT_TYPEN:
        raise HTTPException(status_code=422, detail=f"Unbekannter Zieltyp „{objekt_typ}“.")
    if objekt_typ == "mietvertrag":
        v = db.get(Mietvertrag, objekt_id)
        if v is None:
            raise HTTPException(status_code=404, detail="Mietvertrag nicht gefunden")
        # Datenschutz: Ordnername ohne Personennamen, nur Vertrags-ID und Einheitsbezeichnung;
        # bestehende Dokumente behalten ihren gespeicherten pfad (nichts wird verschoben)
        bezeichnung = v.einheit.bezeichnung if v.einheit and v.einheit.bezeichnung else ""
        return v, f"{v.id}-{_slug(bezeichnung)}" if bezeichnung else f"{v.id}"
    if objekt_typ == "immobilie":
        i = db.get(Immobilie, objekt_id)
        if i is None:
            raise HTTPException(status_code=404, detail="Objekt nicht gefunden")
        return i, f"{i.id}-{_slug(i.name)}"
    if objekt_typ == "einheit":
        e = db.get(Einheit, objekt_id)
        if e is None:
            raise HTTPException(status_code=404, detail="Einheit nicht gefunden")
        return e, f"{e.id}-{_slug(e.bezeichnung or e.typ)}"
    if objekt_typ == "massnahme":
        mn = db.get(Massnahme, objekt_id)
        if mn is None:
            raise HTTPException(status_code=404, detail="Maßnahme nicht gefunden")
        return mn, f"{mn.id}-{_slug(mn.titel)}"
    if objekt_typ == "erwerb":
        k = db.get(Erwerb, objekt_id)
        if k is None:
            raise HTTPException(status_code=404, detail="Erwerb nicht gefunden")
        return k, f"{k.id}-{_slug(k.bezeichnung or k.datum.isoformat())}"
    d = db.get(Darlehen, objekt_id)
    if d is None:
        raise HTTPException(status_code=404, detail="Darlehen nicht gefunden")
    return d, f"{d.id}-darlehen"


def _freier_pfad(ordner: Path, name: str) -> Path:
    ziel = ordner / name
    stamm, endung = os.path.splitext(name)
    n = 2
    while ziel.exists():
        ziel = ordner / f"{stamm}-{n}{endung}"
        n += 1
    return ziel


def speichern(
    db: Session,
    datei: BinaryIO,
    originalname: str,
    objekt_typ: str,
    objekt_id: int,
    kategorie: str,
    dokument_datum: Optional[date],
    beschreibung: Optional[str],
) -> Dokument:
    with datei_ablegen(db, datei, originalname, objekt_typ, objekt_id, kategorie, dokument_datum, beschreibung) as dok:
        try:
            db.commit()
        except Exception:
            db.rollback()
            raise
    db.refresh(dok)
    log.info("Dokument %s abgelegt: %s", dok.id, dok.pfad)
    return dok


@contextmanager
def datei_ablegen(
    db: Session,
    datei: BinaryIO,
    originalname: str,
    objekt_typ: str,
    objekt_id: int,
    kategorie: str,
    dokument_datum: Optional[date],
    beschreibung: Optional[str],
):
    """Datei und Dokumentzeile für eine gemeinsame Transaktion vorbereiten.

    Der Aufrufer committet innerhalb des Kontextes. Scheitert die Transaktion,
    wird auch die bereits abgelegte Datei entfernt.
    """
    if kategorie not in KATEGORIEN:
        raise HTTPException(status_code=422, detail=f"Unbekannte Kategorie „{kategorie}“.")
    _, ordnername = ziel_oder_404(db, objekt_typ, objekt_id)
    ablage = _ablage_oder_503()

    temp_ordner = ablage / TEMP
    temp_ordner.mkdir(exist_ok=True)
    temp = temp_ordner / uuid.uuid4().hex
    sha = hashlib.sha256()
    groesse = 0
    kopf = b""
    try:
        with temp.open("wb") as ziel:
            while True:
                block = datei.read(1024 * 1024)
                if not block:
                    break
                groesse += len(block)
                if groesse > MAX_DOCUMENT_BYTES:
                    raise HTTPException(status_code=413, detail=f"Die Datei ist größer als {MAX_DOCUMENT_BYTES // (1024 * 1024)} MB.")
                if len(kopf) < 16:
                    kopf += block[: 16 - len(kopf)]
                sha.update(block)
                ziel.write(block)
        if groesse == 0:
            raise HTTPException(status_code=422, detail="Die Datei ist leer.")
        mime = next((m for m, (magie, _) in DATEITYPEN.items() if kopf.startswith(magie)), None)
        if mime is None:
            raise HTTPException(status_code=415, detail="Nur PDF-, JPG- und PNG-Dateien sind erlaubt.")
        pruefsumme = sha.hexdigest()

        vorhanden = (
            db.query(Dokument)
            .filter(Dokument.sha256 == pruefsumme, Dokument.geloescht_am.is_(None))
            .first()
        )
        if vorhanden is not None:
            raise HTTPException(
                status_code=409,
                detail=f"Diese Datei ist bereits abgelegt: „{vorhanden.dateiname}“ (Dokument {vorhanden.id}).",
            )

        endung = DATEITYPEN[mime][1]
        stamm = _slug(os.path.splitext(originalname)[0] or "dokument")
        tag = (dokument_datum or zeitbasis.heute()).isoformat()
        ordner = ablage / OBJEKT_TYPEN[objekt_typ] / ordnername
        ordner.mkdir(parents=True, exist_ok=True)
        ziel = _freier_pfad(ordner, f"{tag}_{kategorie}_{stamm}{endung}")
        os.replace(temp, ziel)
    finally:
        if temp.exists():
            temp.unlink()

    dok = Dokument(
        objekt_typ=objekt_typ,
        objekt_id=objekt_id,
        kategorie=kategorie,
        dateiname=originalname or ziel.name,
        pfad=ziel.relative_to(ablage).as_posix(),
        sha256=pruefsumme,
        hochgeladen_am=zeitbasis.heute(),
        beschreibung=beschreibung,
        groesse=groesse,
        mime_typ=mime,
        dokument_datum=dokument_datum,
    )
    try:
        db.add(dok)
        db.flush()
        yield dok
    except BaseException:
        ziel.unlink(missing_ok=True)
        raise


def dokument_oder_404(db: Session, dokument_id: int, auch_geloeschte: bool = False) -> Dokument:
    dok = db.get(Dokument, dokument_id)
    if dok is None or (dok.geloescht_am is not None and not auch_geloeschte):
        raise HTTPException(status_code=404, detail="Dokument nicht gefunden")
    return dok


def datei_pfad(dok: Dokument) -> Path:
    ablage = _ablage_oder_503()
    pfad = (ablage / dok.pfad).resolve()
    if ablage.resolve() not in pfad.parents:
        raise HTTPException(status_code=400, detail="Ungültiger Dateipfad.")
    if not pfad.is_file():
        raise HTTPException(status_code=410, detail=f"Die Datei fehlt im Ablageort ({dok.pfad}).")
    return pfad


def pruefsumme_pruefen(dok: Dokument) -> dict:
    pfad = datei_pfad(dok)
    sha = hashlib.sha256()
    with pfad.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            sha.update(block)
    aktuell = sha.hexdigest()
    return {"unveraendert": aktuell == dok.sha256, "sha256_gespeichert": dok.sha256, "sha256_aktuell": aktuell}


def _verschieben(dok: Dokument, nach_papierkorb: bool) -> None:
    ablage = _ablage_oder_503()
    alt = ablage / dok.pfad
    relativ = Path(dok.pfad)
    if nach_papierkorb:
        neu_relativ = Path(PAPIERKORB) / relativ
    else:
        neu_relativ = Path(*relativ.parts[1:]) if relativ.parts and relativ.parts[0] == PAPIERKORB else relativ
    neu = ablage / neu_relativ
    if alt.exists():
        neu.parent.mkdir(parents=True, exist_ok=True)
        neu = _freier_pfad(neu.parent, neu.name)
        shutil.move(str(alt), str(neu))
    dok.pfad = neu.relative_to(ablage).as_posix()


def in_papierkorb(db: Session, dok: Dokument) -> None:
    """Löschen verschiebt die Datei in den Papierkorb; nichts geht verloren."""
    _verschieben(dok, nach_papierkorb=True)
    dok.geloescht_am = zeitbasis.jetzt()
    titelbild_loesen(db, dok.id)
    db.commit()


# --- Bilder und Grundrisse ---

def titelbild_loesen(db: Session, dokument_id: int) -> None:
    """Ein Dokument im Papierkorb ist kein Titelbild mehr."""
    from app.models import Einheit, Immobilie

    for modell in (Immobilie, Einheit):
        for obj in db.query(modell).filter(modell.titelbild_dokument_id == dokument_id):
            obj.titelbild_dokument_id = None


def titelbild_pruefen(db: Session, objekt_typ: str, objekt_id: int, dokument_id: Optional[int]) -> None:
    """Titelbild muss ein Bild (JPG/PNG) aus den Dokumenten genau dieses Objekts bzw. dieser Einheit sein."""
    if dokument_id is None:
        return
    dok = db.get(Dokument, dokument_id)
    if dok is None or dok.geloescht_am is not None or dok.objekt_typ != objekt_typ or dok.objekt_id != objekt_id:
        raise HTTPException(status_code=422, detail="Das Titelbild muss ein Dokument dieses Objekts bzw. dieser Einheit sein.")
    if not (dok.mime_typ or "").startswith("image/"):
        raise HTTPException(status_code=422, detail="Als Titelbild eignen sich nur Bilder (JPG oder PNG).")


VORSCHAU_MAX = 1600


def vorschau(dok: Dokument, breite: int, *, inhalt: bytes | None = None) -> bytes:
    """Verkleinertes JPEG eines Bildes (z. B. für Galerie und Bankbericht); das Original bleibt unverändert."""
    if not (dok.mime_typ or "").startswith("image/"):
        raise HTTPException(status_code=415, detail="Eine Vorschau gibt es nur für Bilder.")
    from PIL import Image, ImageOps  # Pillow kommt mit reportlab

    breite = max(64, min(breite, VORSCHAU_MAX))
    try:
        quelle = io.BytesIO(inhalt) if inhalt is not None else datei_pfad(dok)
        with Image.open(quelle) as bild:
            bild = ImageOps.exif_transpose(bild)
            bild.thumbnail((breite, breite * 2))
            if bild.mode not in ("RGB", "L"):
                hintergrund = Image.new("RGB", bild.size, (255, 255, 255))
                hintergrund.paste(bild, mask=bild.convert("RGBA").split()[-1])
                bild = hintergrund
            puffer = io.BytesIO()
            bild.save(puffer, format="JPEG", quality=82, optimize=True)
            return puffer.getvalue()
    except (OSError, Image.DecompressionBombError) as exc:
        raise HTTPException(status_code=422, detail="Das Bild lässt sich nicht lesen.") from exc


def wiederherstellen(db: Session, dok: Dokument) -> Dokument:
    doppelt = (
        db.query(Dokument)
        .filter(Dokument.sha256 == dok.sha256, Dokument.geloescht_am.is_(None), Dokument.id != dok.id)
        .first()
    )
    if doppelt is not None:
        raise HTTPException(status_code=409, detail=f"Dieselbe Datei ist bereits abgelegt (Dokument {doppelt.id}).")
    _verschieben(dok, nach_papierkorb=False)
    dok.geloescht_am = None
    db.commit()
    db.refresh(dok)
    return dok


def anzahl_aktiver(db: Session, objekt_typ: str, objekt_id: int) -> int:
    return (
        db.query(Dokument)
        .filter(Dokument.objekt_typ == objekt_typ, Dokument.objekt_id == objekt_id, Dokument.geloescht_am.is_(None))
        .count()
    )


def loeschen_verhindern_wenn_dokumente(db: Session, objekt_typ: str, objekt_id: int) -> None:
    """Datensätze mit Dokumenten werden nicht gelöscht, damit keine Dokumente verwaisen."""
    n = anzahl_aktiver(db, objekt_typ, objekt_id)
    if n:
        raise HTTPException(
            status_code=409,
            detail=f"Löschen nicht möglich: Es {'ist' if n == 1 else 'sind'} noch {n} Dokument{'' if n == 1 else 'e'} zugeordnet. Bitte zuerst {'es' if n == 1 else 'diese'} löschen.",
        )


def partei_beleg_in_verwendung(db: Session, dokument_id: int) -> bool:
    """True, wenn das Dokument als Beleg an einer Vertragspartei hängt (eintritt_dokument_id oder austritt_dokument_id)."""
    from sqlalchemy import or_, select
    from app.models import MietvertragPartei

    return db.scalar(select(MietvertragPartei.id).where(or_(
        MietvertragPartei.eintritt_dokument_id == dokument_id,
        MietvertragPartei.austritt_dokument_id == dokument_id,
    )).limit(1)) is not None


def kautionsanteil_beleg_in_verwendung(db: Session, dokument_id: int) -> bool:
    """True, wenn das Dokument als Abtretungsbeleg an einem Kautionsanteil hängt (abtretung_dokument_id)."""
    from sqlalchemy import select
    from app.models import Kautionsanteil

    return db.scalar(select(Kautionsanteil.id).where(Kautionsanteil.abtretung_dokument_id == dokument_id).limit(1)) is not None
