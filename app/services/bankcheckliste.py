"""Checkliste der Unterlagen, die Banken üblicherweise verlangen: vorhanden, veraltet oder fehlt.

Gesucht wird an der Einheit, am Erwerb und am Haus; ein Dokument am Haus gilt für alle seine Einheiten. Bei
Unterlagen mit Frist zählen alle Fundstellen, sonst die erste. Wirtschaftsplan und Jahresabrechnung der WEG
kommen auch aus der Erfassung, Modernisierungen aus den erledigten Maßnahmen.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Einheit, Erwerb, Immobilie, KostenVorlage, Massnahme, Mietvertrag
from app.models_bankunterlagen import Energieausweis, UnterlageAbwahl, UnterlageFrist
from app.models_extensions import Dokument
from app.models_grundriss import Grundriss
from app.models_weg import WegAbrechnung, Wirtschaftsplan
from app.services.darlehensplan import plus_monate
from app.services.einheitsnamen import intern
from app.services.immobilienaufstellung import eigene_einheiten
from app.services.mietkonto import STELLPLATZ_TYPEN, fmt_datum
from app.services.offene_eingaben import hat_teileigentum
from app.services.wirtschaftsplan import HAUSGELD_SERIE

HAUS, ERWERB, EINHEIT, VERTRAG = "immobilie", "erwerb", "einheit", "mietvertrag"
Ort = tuple[str, int]


@dataclass(frozen=True)
class Art:
    titel: str
    kategorie: str | None  # Dokumentkategorie; None = nichts zum Hochladen
    frist: int | None = None  # Monate, einstellbar
    personenbezogen: bool = False


ARTEN: dict[str, Art] = {
    "grundbuch": Art("Grundbuchauszug", "grundbuch", 3),
    "kaufvertrag": Art("Kaufvertrag", "kaufvertrag"),
    "teilungserklaerung": Art("Teilungserklärung, Aufteilungsplan, Nachträge", "teilungserklaerung"),
    "weg_protokoll": Art("Protokolle der Eigentümerversammlung (die letzten drei)", "weg_protokoll"),
    "energieausweis": Art("Energieausweis", "energieausweis"),
    "flurkarte": Art("Flurkarte oder Lageplan", "flurkarte"),
    "gebaeudeversicherung": Art("Nachweis der Gebäudeversicherung", "gebaeudeversicherung", 12),
    "modernisierungen": Art("Modernisierungen", None),
    "wohnflaeche": Art("Wohnflächenberechnung", "wohnflaeche"),
    "grundriss": Art("Grundriss", "grundriss"),
    "wirtschaftsplan": Art("Wirtschaftsplan der WEG", "wirtschaftsplan"),
    "weg_abrechnung": Art("Jahresabrechnung der WEG", "weg_abrechnung"),
    "mietvertrag": Art("Mietvertrag", "mietvertrag", personenbezogen=True),
}
MIT_FRIST = {k: a.frist for k, a in ARTEN.items() if a.frist is not None}
# Protokolle werden jährlich fällig, Jahresabrechnungen liegen oft erst im Laufe des Folgejahres vor.
PROTOKOLL_MONATE = 24
PROTOKOLLE = 3


@dataclass
class Unterlage:
    art: str
    titel: str
    ort_typ: str
    ort_id: int
    ort: str
    immobilie_id: int  # Haus, bei dem die Zeile steht
    objekt: str
    status: str  # vorhanden | veraltet | fehlt
    aktiv: bool  # False = abgewählt, wird nicht gebraucht
    datum: date | None
    text: str | None
    personenbezogen: bool
    kategorie: str | None
    frist_monate: int | None
    dokumente: list[dict] = field(default_factory=list)
    ablageorte: list[dict] = field(default_factory=list)  # Ziele zum Hochladen, die Vorgabe zuerst


@dataclass
class Checkliste:
    stichtag: date
    fristen: dict[str, int]
    zeilen: list[Unterlage]
    hinweise: list[str]


Befund = tuple[str, date | None, str | None, list[Dokument]]
FEHLT: Befund = ("fehlt", None, None, [])


def fristen(db: Session) -> dict[str, int]:
    eigene = {f.art: f.monate for f in db.scalars(select(UnterlageFrist)) if f.art in MIT_FRIST}
    return {**MIT_FRIST, **eigene}


def _neueste_zuerst(dokumente: list[Dokument]) -> list[Dokument]:
    return sorted(dokumente, key=lambda d: (d.dokument_datum or date.min, d.id), reverse=True)


def _mit_frist(dokumente: list[Dokument], monate: int, tag: date) -> Befund:
    """Alle Dokumente innerhalb der Frist; ist keines aktuell, das neueste als veraltet."""
    if not dokumente:
        return FEHLT
    aktuell = [d for d in dokumente if d.dokument_datum is not None and plus_monate(d.dokument_datum, monate) >= tag]
    if aktuell:
        return "vorhanden", aktuell[0].dokument_datum, None, aktuell
    neuestes = dokumente[0]
    return ("veraltet", neuestes.dokument_datum,
            None if neuestes.dokument_datum else "Datum des Dokuments fehlt, das Alter ist unbekannt", [neuestes])


def _energieausweis(angaben: Energieausweis | None, dokumente: list[Dokument], tag: date) -> Befund:
    text = energieausweis_text(angaben) if angaben is not None else None
    if not dokumente:
        return "fehlt", angaben.ausgestellt_am if angaben else None, f"Angaben erfasst ({text}), Dokument fehlt" if text else None, []
    neuestes = dokumente[0]
    datum = (angaben.ausgestellt_am if angaben else None) or neuestes.dokument_datum
    bis = angaben.gueltig_bis if angaben else None
    if bis is None:
        return "vorhanden", datum, "„Gültig bis“ am Objekt eintragen, damit der Ablauf auffällt", [neuestes]
    return "veraltet" if bis < tag else "vorhanden", datum, text, [neuestes]


def energieausweis_text(a: Energieausweis) -> str | None:
    """Angaben in einer Zeile, z. B. für den Bankbericht."""
    kennwert = f"{a.kennwert:.2f}".rstrip("0").rstrip(".").replace(".", ",") + " kWh/(m²·a)" if a.kennwert is not None else None
    teile = [f"Klasse {a.klasse}" if a.klasse else None, kennwert,
             {"bedarf": "Bedarfsausweis", "verbrauch": "Verbrauchsausweis"}.get(a.art or ""), a.energietraeger,
             f"ausgestellt am {fmt_datum(a.ausgestellt_am)}" if a.ausgestellt_am else None,
             f"gültig bis {fmt_datum(a.gueltig_bis)}" if a.gueltig_bis else None]
    return ", ".join(t for t in teile if t) or None


def erledigte_massnahmen(db: Session, haus_ids: set[int], einheit_ids: list[int], tag: date) -> list[Massnahme]:
    """Bis zum Stichtag erledigte Maßnahmen am Haus oder an einer der Einheiten, die jüngste zuerst."""
    return list(db.scalars(select(Massnahme).where(
        Massnahme.immobilie_id.in_(haus_ids), Massnahme.status == "erledigt", (Massnahme.erledigt_am.is_(None)) | (Massnahme.erledigt_am <= tag),
        (Massnahme.einheit_id.is_(None)) | (Massnahme.einheit_id.in_(einheit_ids))).order_by(Massnahme.erledigt_am.desc(), Massnahme.id.desc())))


class _Bestand:
    """Alle Daten zur Auswahl in wenigen Abfragen."""

    def __init__(self, db: Session, einheiten: list[Einheit], tag: date) -> None:
        self.tag = tag
        self.einheiten = einheiten
        self.ids = [e.id for e in einheiten]
        self.haeuser: list[Immobilie] = list(dict.fromkeys(e.immobilie for e in einheiten))
        haus_ids = [h.id for h in self.haeuser]
        self.erwerbe: list[Erwerb] = list({e.erwerb.id: e.erwerb for e in einheiten if e.erwerb is not None}.values())
        self.vertraege = {v.einheit_id: v for v in db.scalars(select(Mietvertrag).where(
            Mietvertrag.einheit_id.in_(self.ids), Mietvertrag.startdatum <= tag,
            (Mietvertrag.enddatum.is_(None)) | (Mietvertrag.enddatum >= tag)).order_by(Mietvertrag.id.desc()))}

        self.plaene: dict[int, Wirtschaftsplan] = {}
        for p in db.scalars(select(Wirtschaftsplan).where(Wirtschaftsplan.einheit_id.in_(self.ids), Wirtschaftsplan.gueltig_ab <= tag)
                            .order_by(Wirtschaftsplan.gueltig_ab, Wirtschaftsplan.fassung)):
            self.plaene[p.einheit_id] = p
        self.abrechnungen: dict[int, WegAbrechnung] = {}
        for a in db.scalars(select(WegAbrechnung).where(WegAbrechnung.einheit_id.in_(self.ids), WegAbrechnung.bis <= tag).order_by(WegAbrechnung.bis)):
            self.abrechnungen[a.einheit_id] = a
        self.grundrisse: dict[int, Grundriss] = {}
        for g in db.scalars(select(Grundriss).where(Grundriss.einheit_id.in_(self.ids), Grundriss.status == "geprueft", Grundriss.gueltig_ab <= tag)
                            .order_by(Grundriss.gueltig_ab)):
            self.grundrisse[g.einheit_id] = g

        # Für die Aufteilung in Wohnungseigentum zählen auch nicht gewählte Einheiten des Hauses.
        im_haus: dict[int, list[Einheit]] = defaultdict(list)
        for e in db.scalars(select(Einheit).where(Einheit.immobilie_id.in_(haus_ids))):
            im_haus[e.immobilie_id].append(e)
        serien = {s.immobilie_id for s in db.scalars(select(KostenVorlage).where(KostenVorlage.immobilie_id.in_(haus_ids))
                                                     .options(selectinload(KostenVorlage.positionen)))
                  if any(p.kategorie in HAUSGELD_SERIE for p in s.positionen)}
        self.geteilt = serien | {h for h, alle in im_haus.items() if any(hat_teileigentum(e) for e in alle)}
        self.geteilt |= {e.immobilie_id for e in einheiten if e.id in self.plaene or e.id in self.abrechnungen}

        self.massnahmen = erledigte_massnahmen(db, set(haus_ids), self.ids, tag)
        self.energie = {a.immobilie_id: a for a in db.scalars(select(Energieausweis).where(Energieausweis.immobilie_id.in_(haus_ids)))}

        kategorien = {a.kategorie for a in ARTEN.values() if a.kategorie}
        orte = {HAUS: haus_ids, ERWERB: [k.id for k in self.erwerbe], EINHEIT: self.ids, VERTRAG: [v.id for v in self.vertraege.values()]}
        self.dokumente: dict[tuple[str, int, str], list[Dokument]] = defaultdict(list)
        self.nach_id: dict[int, Dokument] = {}
        verknuepft = [p.dokument_id for p in self.plaene.values()] + [a.dokument_id for a in self.abrechnungen.values()]
        for typ, ziel_ids in orte.items():
            for d in db.scalars(select(Dokument).where(Dokument.geloescht_am.is_(None), Dokument.objekt_typ == typ,
                                                       Dokument.objekt_id.in_(ziel_ids), Dokument.kategorie.in_(kategorien))):
                self.dokumente[typ, d.objekt_id, d.kategorie].append(d)
        for d in db.scalars(select(Dokument).where(Dokument.id.in_(verknuepft), Dokument.geloescht_am.is_(None))):
            self.nach_id[d.id] = d

    def an(self, orte: list[Ort], kategorie: str) -> list[Dokument]:
        """Dokumente an allen Orten, neueste zuerst."""
        return _neueste_zuerst([d for typ, i in orte for d in self.dokumente[typ, i, kategorie]])

    def erste(self, orte: list[Ort], kategorie: str) -> list[Dokument]:
        """Dokumente am ersten Ort, an dem es welche gibt."""
        return next((_neueste_zuerst(d) for typ, i in orte if (d := self.dokumente[typ, i, kategorie])), [])


def _orte(e: Einheit) -> list[Ort]:
    return [(EINHEIT, e.id), *([(ERWERB, e.erwerb.id)] if e.erwerb is not None else []), (HAUS, e.immobilie_id)]


def _wirtschaftsplan(b: _Bestand, e: Einheit) -> Befund:
    plan = b.plaene.get(e.id)
    datei = b.nach_id.get(plan.dokument_id) if plan is not None and plan.dokument_id is not None else None
    dokumente = [datei] if datei is not None else b.erste(_orte(e), "wirtschaftsplan")[:1]
    if plan is None:
        return ("vorhanden", dokumente[0].dokument_datum, None, dokumente) if dokumente else FEHLT
    text = f"Plan ab {fmt_datum(plan.gueltig_ab)}"
    return ("vorhanden", plan.gueltig_ab, text, dokumente) if dokumente else ("fehlt", plan.gueltig_ab, f"{text} erfasst, Dokument fehlt", [])


def _weg_abrechnung(b: _Bestand, e: Einheit) -> Befund:
    abrechnung = b.abrechnungen.get(e.id)
    datei = b.nach_id.get(abrechnung.dokument_id) if abrechnung is not None and abrechnung.dokument_id is not None else None
    dokumente = [datei] if datei is not None else b.erste(_orte(e), "weg_abrechnung")[:1]
    if abrechnung is None:
        return _mit_frist(dokumente, 24, b.tag)
    text = f"Abrechnung bis {fmt_datum(abrechnung.bis)}"
    if not dokumente:
        return "fehlt", abrechnung.bis, f"{text} erfasst, Dokument fehlt", []
    return "veraltet" if abrechnung.bis.year < b.tag.year - 2 else "vorhanden", abrechnung.bis, text, dokumente


def _protokolle(b: _Bestand, haus: int) -> Befund:
    alle = b.an([(HAUS, haus)], "weg_protokoll")
    if not alle:
        return FEHLT
    status, datum, text, _ = _mit_frist(alle, PROTOKOLL_MONATE, b.tag)
    letzte = alle[:PROTOKOLLE]
    return status, datum, text or (f"{len(letzte)} von {PROTOKOLLE} Protokollen" if len(letzte) < PROTOKOLLE else None), letzte


def _modernisierungen(b: _Bestand, haus: int) -> Befund:
    eigene = [m for m in b.massnahmen if m.immobilie_id == haus]
    if not eigene:
        return "fehlt", None, "Keine erledigte Maßnahme erfasst", []
    return "vorhanden", eigene[0].erledigt_am, "; ".join(f"{m.erledigt_am.year}: {m.titel}" if m.erledigt_am else m.titel for m in eigene), []


def _grundriss(b: _Bestand, e: Einheit) -> Befund:
    dokumente = b.erste(_orte(e), "grundriss")
    digital = b.grundrisse.get(e.id)
    if dokumente:
        return "vorhanden", dokumente[0].dokument_datum, None, dokumente
    return ("vorhanden", digital.gueltig_ab, "Geprüfte digitale Fassung", []) if digital is not None else FEHLT


def berechnen(db: Session, stichtag: date, einheit_ids: list[int] | None = None) -> Checkliste:
    eigene, _ = eigene_einheiten(db, stichtag)
    frist = fristen(db)
    gewaehlt = db.scalars(select(Einheit).where(*([Einheit.id.in_(einheit_ids)] if einheit_ids is not None else []))
                          .options(selectinload(Einheit.immobilie), selectinload(Einheit.erwerb)).order_by(Einheit.immobilie_id, Einheit.id)).all()
    einheiten = [e for e in gewaehlt if e.id in set(eigene)]
    fremde = [intern(e) for e in gewaehlt if e not in einheiten]
    hinweise = [f"Ohne Unterlagen, weil am Stichtag nicht im eigenen Bestand: {', '.join(fremde)}."] if fremde else []
    if not einheiten:
        return Checkliste(stichtag, frist, [], hinweise)
    b = _Bestand(db, einheiten, stichtag)
    abgewaehlt = {(a.art, typ, ziel) for a in db.scalars(select(UnterlageAbwahl))
                  for typ, ziel in ((HAUS, a.immobilie_id), (ERWERB, a.erwerb_id), (EINHEIT, a.einheit_id)) if ziel is not None}
    zeilen: list[Unterlage] = []
    namen: dict[Ort, str] = {(HAUS, h.id): h.name for h in b.haeuser} | {(EINHEIT, e.id): intern(e) for e in einheiten}
    namen |= {(ERWERB, k.id): k.bezeichnung or f"Erwerb vom {fmt_datum(k.datum)}" for k in b.erwerbe}

    def dazu(art: str, ort: Ort, haus: Immobilie, befund: Befund, ablage: list[Ort]) -> None:
        a = ARTEN[art]
        status, datum, text, dokumente = befund
        zeilen.append(Unterlage(
            art=art, titel=a.titel, ort_typ=ort[0], ort_id=ort[1], ort=namen[ort], immobilie_id=haus.id, objekt=haus.name,
            status=status, aktiv=(art, *ort) not in abgewaehlt, datum=datum, text=text, personenbezogen=a.personenbezogen,
            kategorie=a.kategorie, frist_monate=frist.get(art),
            dokumente=[dict(id=d.id, dateiname=d.dateiname, datum=d.dokument_datum) for d in dokumente],
            ablageorte=[dict(typ=typ, id=i, name=namen.get((typ, i), "Mietvertrag")) for typ, i in ablage]))

    erledigt: set[int] = set()
    for haus in b.haeuser:
        ort: Ort = (HAUS, haus.id)
        im_haus = [e for e in einheiten if e.immobilie_id == haus.id]
        geteilt = haus.id in b.geteilt

        def am_haus(art: str) -> None:
            dokumente = b.an([ort], ARTEN[art].kategorie or "")
            befund = _mit_frist(dokumente, frist[art], stichtag) if art in frist else (
                ("vorhanden", dokumente[0].dokument_datum, None, dokumente) if dokumente else FEHLT)
            dazu(art, ort, haus, befund, [ort])

        if not geteilt:
            orte = list(dict.fromkeys([ort, *(o for e in im_haus for o in _orte(e))]))
            dazu("grundbuch", ort, haus, _mit_frist(b.an(orte, "grundbuch"), frist["grundbuch"], stichtag), [ort])
        else:
            am_haus("teilungserklaerung")
            dazu("weg_protokoll", ort, haus, _protokolle(b, haus.id), [ort])
        dazu("energieausweis", ort, haus, _energieausweis(b.energie.get(haus.id), b.an([ort], "energieausweis"), stichtag), [ort])
        am_haus("flurkarte")
        am_haus("gebaeudeversicherung")
        dazu("modernisierungen", ort, haus, _modernisierungen(b, haus.id), [])

        for k in b.erwerbe:
            if k.id in erledigt or not any(e.erwerb_id == k.id for e in im_haus):
                continue
            erledigt.add(k.id)  # ein Erwerb über mehrere Häuser steht nur beim ersten
            dokumente = b.an([(ERWERB, k.id)], "kaufvertrag") or b.an([(EINHEIT, e.id) for e in einheiten if e.erwerb_id == k.id], "kaufvertrag")
            dazu("kaufvertrag", (ERWERB, k.id), haus,
                 ("vorhanden", dokumente[0].dokument_datum, None, dokumente) if dokumente else FEHLT, [(ERWERB, k.id)])

        for e in im_haus:
            ort_e: Ort = (EINHEIT, e.id)
            ohne_haus = _orte(e)[:-1]
            stellplatz = (e.typ or "").lower() in STELLPLATZ_TYPEN
            if geteilt:
                dazu("grundbuch", ort_e, haus, _mit_frist(b.an(_orte(e), "grundbuch"), frist["grundbuch"], stichtag), ohne_haus)
            if not stellplatz:
                dokumente = b.erste(_orte(e), "wohnflaeche")
                dazu("wohnflaeche", ort_e, haus, ("vorhanden", dokumente[0].dokument_datum, None, dokumente) if dokumente else FEHLT, [ort_e])
                dazu("grundriss", ort_e, haus, _grundriss(b, e), [ort_e])
            if geteilt and (not stellplatz or e.id in b.plaene or e.id in b.abrechnungen):
                dazu("wirtschaftsplan", ort_e, haus, _wirtschaftsplan(b, e), [ort_e])
                dazu("weg_abrechnung", ort_e, haus, _weg_abrechnung(b, e), [ort_e])
            vertrag = b.vertraege.get(e.id)
            if vertrag is not None:
                dokumente = b.an([(VERTRAG, vertrag.id)], "mietvertrag")
                dazu("mietvertrag", ort_e, haus, ("vorhanden", dokumente[0].dokument_datum or vertrag.startdatum, None, dokumente) if dokumente else FEHLT,
                     [(VERTRAG, vertrag.id)])
    return Checkliste(stichtag, frist, zeilen, hinweise)
