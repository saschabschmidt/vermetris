"""Persistentes Änderungsprotokoll, auch wenn die Originalbuchung gelöscht wird.

Alle Änderungen am selben Session-Commit. Keine auditierbare Originalbuchung
darf durch Löschen spurlos verschwinden.
"""
import json
from decimal import Decimal
from contextvars import ContextVar
from datetime import date, datetime

from sqlalchemy.orm import Session

from app import zeitbasis
from app.models_extensions import AuditEreignis


akteur_benutzer_id: ContextVar[int | None] = ContextVar("akteur_benutzer_id", default=None)


def sicherheit_protokollieren(
    db: Session, aktion: str, *, ziel: int | None = None, akteur: int | None = None,
    details: str | None = None, quelle: str = "benutzer",
) -> None:
    db.add(AuditEreignis(
        quelle=quelle, quelle_id=ziel or 0, aktion=aktion,
        zeitpunkt=zeitbasis.jetzt(),
        vorher_json="{}",
        begruendung=aktion if details is None else f"{aktion} – {details}",
        akteur_benutzer_id=akteur,
    ))


def _snapshot(obj) -> dict:
    if obj.__tablename__ == "zahlungen":
        return {
            "id": obj.id, "mietvertrag_id": obj.mietvertrag_id,
            "datum": str(obj.datum), "betrag": str(obj.betrag),
            "art": obj.art, "status": obj.status, "kommentar": obj.kommentar,
            "zuordnungen": [{"id": z.id, "forderung_id": z.forderung_id,
                             "betrag": str(z.betrag), "methode": z.methode}
                            for z in obj.zuordnungen],
        }
    if obj.__tablename__ == "bank_umsaetze":
        return {"id": obj.id, "status": obj.status}
    if obj.__tablename__ == "ausgaben":
        return {
            "id": obj.id, "immobilie_id": obj.immobilie_id, "einheit_id": obj.einheit_id,
            "datum": str(obj.datum), "bezahlt_am": str(obj.bezahlt_am),
            "lieferant": obj.lieferant, "rechnungsnummer": obj.rechnungsnummer,
            "beschreibung": obj.beschreibung, "dokument_id": obj.dokument_id,
            "skonto": str(obj.skonto) if obj.skonto is not None else None,
            "positionen": [{"id": p.id, "kategorie": p.kategorie,
                             "betrag": str(p.betrag),
                             "rechnungsbetrag": str(p.rechnungsbetrag) if p.rechnungsbetrag is not None else None,
                             "umlagefaehig": p.umlagefaehig}
                            for p in obj.positionen],
        }
    if obj.__tablename__ == "kautionsbewegungen":
        return {"id": obj.id, "mietvertrag_id": obj.mietvertrag_id, "datum": str(obj.datum), "typ": obj.typ,
                "betrag": str(obj.betrag), "notiz": obj.notiz}
    if obj.__tablename__ == "darlehenszahlungen":
        return {"id": obj.id, "darlehen_id": obj.darlehen_id, "datum": str(obj.datum), "ratenmonat": str(obj.ratenmonat),
                "betrag": str(obj.betrag), "zinsen": str(obj.zinsen), "tilgung": str(obj.tilgung),
                "quelle": obj.quelle, "notiz": obj.notiz}
    if obj.__tablename__ == "forderungserlasse":
        return {"id": obj.id, "forderung_id": obj.forderung_id, "mietvertrag_id": obj.forderung.mietvertrag_id,
                "betrag": str(obj.betrag), "wirksam_am": str(obj.wirksam_am), "grund": obj.grund}
    if obj.__tablename__ in {"weg_abrechnungen", "wirtschaftsplaene"}:
        spalten = lambda o: {c.name: (str(w) if isinstance(w, (Decimal, date, datetime)) else w)  # noqa: E731
                             for c in o.__table__.columns if (w := getattr(o, c.name)) is not None}
        return {**spalten(obj), "positionen": [spalten(p) for p in obj.positionen]}
    if obj.__tablename__ == "darlehensgruppen":
        werte = lambda o: {c.name: (str(w) if isinstance(w, (Decimal, date, datetime)) else w)  # noqa: E731
                           for c in o.__table__.columns if (w := getattr(o, c.name)) is not None}
        return {**werte(obj), "mitglieder": [werte(m) for m in obj.mitglieder]}
    if obj.__tablename__ == "mahnposten_forderungen":
        return {"posten_id": obj.posten_id, "forderung_id": obj.forderung_id}
    if obj.__tablename__ in {
        "basiszinssaetze", "mahnvorgaenge", "mahnstufen", "mahnposten", "mahnzahlungen", "zahlung_zuordnungen",
        "vollstreckungsmassnahmen", "vollstreckungskosten", "mahnstufen_vollstreckungstilgungen",
        "bank_zuordnungen", "mietrueckzahlungen", "mietrueckzahlungsanteile", "mahnzahlung_aufrechnungen",
        "betriebskosten_fassungen", "betriebskosten_ausgleiche", "mietkonditionen", "forderungen",
        "anschaffungspruefungen", "anschaffungspruefung_positionen", "erwerb_nebenkosten", "grundrisse",
        "ruecklage_bewegungen", "tilgungsersatz", "tilgungsersatz_zahlungen", "tilgungsersatz_werte",
        "uebergaben", "uebergabe_fotos", "uebergabe_nachtraege",
    }:
        return {c.name: (str(wert) if isinstance(wert, (Decimal, date, datetime)) else wert)
                for c in obj.__table__.columns if (wert := getattr(obj, c.name)) is not None}
    raise ValueError("Nicht auditierbarer Buchungstyp")


def protokollieren(db: Session, obj, aktion: str, grund: str,
                  nachher: dict | None = None) -> AuditEreignis:
    if not grund.strip():
        raise ValueError("Korrekturgrund darf nicht leer sein.")
    e = AuditEreignis(
        quelle=obj.__tablename__,
        quelle_id=obj.posten_id if obj.__tablename__ == "mahnposten_forderungen" else obj.id,
        aktion=aktion, zeitpunkt=zeitbasis.jetzt(),
        vorher_json=json.dumps(_snapshot(obj), ensure_ascii=False, sort_keys=True),
        nachher_json=json.dumps(nachher, ensure_ascii=False, sort_keys=True, default=str)
                    if nachher is not None else None,
        begruendung=grund, akteur_benutzer_id=akteur_benutzer_id.get(),
    )
    db.add(e)
    return e
