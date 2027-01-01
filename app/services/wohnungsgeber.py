"""Vorbelegung der Wohnungsgeberbestätigung nach § 19 Abs. 3 BMG aus dem Mietvertrag.

Pflichtangaben sind Name und Anschrift des Wohnungsgebers, der Name des Eigentümers, wenn der
Wohnungsgeber nicht Eigentümer ist, das Einzugsdatum, die Anschrift der Wohnung und die Namen der
meldepflichtigen Personen.

- Wohnungsgeber ist der Vermieter, also wer am Einzugstag Eigentümer ist. Bei einer angemieteten
  Wohnung ist es der Hauptmieter; als Eigentümer wird der Hauptvermieter vorgeschlagen.
- Mieter, die erst später in den Vertrag eintreten, ziehen an einem anderen Tag ein und brauchen
  eine eigene Bestätigung. Deshalb gibt es einen Vorschlag je Eintrittstag.
- Mitziehende Personen ohne Mietvertrag (Kinder, Partner) kennt Vermetris nicht; sie werden nur für
  das PDF eingegeben und nicht gespeichert.
"""
from __future__ import annotations

import re
from datetime import date

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Einheit, Mietvertrag
from app.models_betriebskosten import BetriebskostenAbrechnung
from app.models_extensions import Eigentuemer, EigentumsAnteil
from app.schemas_wohnungsgeber import Einzug, WohnungsgeberEntwurf
from app.services import anmietung

KEINE_WOHNUNG = ("stellplatz", "garage", "gewerbe")
POSTLEITZAHL = re.compile(r"\b\d{5}\s+[^\W\d]")


def wohnung(vertrag: Mietvertrag) -> Einheit:
    """Die Wohnung des Vertrags; sie kann auch eine weitere Einheit neben einem Stellplatz sein."""
    einheiten = [vertrag.einheit, *vertrag.weitere_einheiten]
    moegliche = [e for e in einheiten if (e.typ or "").casefold() not in KEINE_WOHNUNG]
    if not moegliche:
        raise HTTPException(422, "Der Vertrag umfasst keine Wohnung. Eine Wohnungsgeberbestätigung gibt es nur für Wohnungen.")
    return next((e for e in moegliche if (e.typ or "").casefold().startswith("wohnung")), moegliche[0])


def einzuege(vertrag: Mietvertrag) -> list[Einzug]:
    je_tag: dict[date, list[str]] = {}
    for partei in vertrag.parteien:
        if partei.name:
            je_tag.setdefault(partei.eintritt or vertrag.startdatum, []).append(partei.name)
    return [Einzug(datum=tag, personen=namen) for tag, namen in sorted(je_tag.items())]


def postanschrift(kontakt: str | None) -> str:
    """Anschrift aus dem freien Kontaktfeld bis zur Zeile mit Postleitzahl und Ort; Telefon und E-Mail danach entfallen."""
    zeilen = [z.strip() for z in (kontakt or "").splitlines() if z.strip()]
    for nummer, zeile in enumerate(zeilen, 1):
        if POSTLEITZAHL.search(zeile):
            return "\n".join(zeilen[:nummer])
    return ""


def eigentuemer_am(db: Session, einheit: Einheit, tag: date) -> list[Eigentuemer]:
    anteile = db.scalars(select(EigentumsAnteil).where(
        EigentumsAnteil.einheit_id == einheit.id, EigentumsAnteil.gueltig_ab <= tag,
        (EigentumsAnteil.gueltig_bis.is_(None)) | (EigentumsAnteil.gueltig_bis >= tag),
    ).order_by(EigentumsAnteil.id))
    return list({a.eigentuemer_id: a.eigentuemer for a in anteile}.values())


def letzter_absender(db: Session, einheit: Einheit) -> tuple[str, str]:
    """Name und Anschrift des Absenders der letzten in Vermetris erstellten Betriebskostenabrechnung der Wohnung."""
    abrechnungen = db.scalars(select(BetriebskostenAbrechnung).where(BetriebskostenAbrechnung.einheit_id == einheit.id)
                              .order_by(BetriebskostenAbrechnung.bis.desc(), BetriebskostenAbrechnung.id.desc()))
    for abrechnung in abrechnungen:
        for fassung in reversed(abrechnung.fassungen):
            absender = ((fassung.berechnung or {}).get("eingabe") or {}).get("absender") or ""
            if absender.strip():
                name, _, anschrift = absender.replace("\r", "").strip().partition("\n")
                return name.strip(), anschrift.strip()
    return "", ""


def vermieter_am(db: Session, einheit: Einheit, tag: date) -> tuple[str, str, str | None]:
    """Name und Anschrift des Vermieters am Tag; bei einer angemieteten Einheit zusätzlich der Hauptvermieter."""
    absender, absenderanschrift = letzter_absender(db, einheit)
    gemietet = next((z.anmietung for z in anmietung.zeitraeume(db, [einheit.id])
                     if z.von <= tag and (z.bis is None or z.bis >= tag)), None)
    if gemietet is not None:
        return absender, absenderanschrift, gemietet.hauptvermieter
    personen = eigentuemer_am(db, einheit, tag)
    if personen and all(p.name in absender for p in personen):
        return absender, absenderanschrift, None
    anschrift = "\n".join(dict.fromkeys(filter(None, (postanschrift(p.kontakt) for p in personen))))
    return " und ".join(p.name for p in personen), anschrift, None


def entwurf(db: Session, vertrag: Mietvertrag) -> WohnungsgeberEntwurf:
    einheit = wohnung(vertrag)
    tage = einzuege(vertrag)
    einzug = tage[-1].datum if tage else vertrag.startdatum
    nummer = (einheit.nummer_im_haus or "").strip()
    hinweise: list[str] = []
    name, anschrift, eigentuemer = vermieter_am(db, einheit, einzug)
    if eigentuemer is not None:
        hinweise.append("Die Wohnung ist angemietet. Wohnungsgeber bist du als Hauptmieter. Als Eigentümer ist der "
                        "Hauptvermieter eingetragen; prüfe, ob ihm die Wohnung gehört.")
    elif not name:
        hinweise.append(f"Am {einzug:%d.%m.%Y} ist für die Wohnung kein Eigentümer erfasst. Trage den Wohnungsgeber ein.")
    return WohnungsgeberEntwurf(
        einzuege=tage, wohnung=einheit.anschrift,
        lage=f"{einheit.typ} {nummer}" if nummer[:1].isdigit() else nummer,
        wohnungsgeber=name, wohnungsgeber_anschrift=anschrift, eigentuemer=eigentuemer, hinweise=hinweise,
    )
