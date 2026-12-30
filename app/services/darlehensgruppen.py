"""Darlehensgruppe: ein Bankdarlehen für mehrere Objekte (Teildarlehen je Objekt).

Aufteilung nach den Beträgen der Mittelverwendung; die Quoten rechnet Vermetris. Beträge werden
auf den Cent nach dem größten Rest verteilt, die Summe der Teile ist immer exakt der Gesamtbetrag.
Plan, Steuer, Berichte und Bestätigungen bleiben je Teildarlehen unverändert.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from fractions import Fraction
from typing import Iterable, Optional
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, object_session

from app import zeitbasis
from app.db import sqlite_schreibsperre
from app.geld import auf_cent
from app.models import Darlehen, Immobilie
from app.models_darlehensgruppe import Darlehensgruppe, DarlehensgruppeMitglied
from app.models_extensions import DarlehensZahlung, Sondertilgung
from app.services import darlehensplan
from app.services.audit import protokollieren
from app.services.finanzierung import objekt_anteile
from app.services.q5.regeln import verteilen

NULL = Decimal("0.00")
MINDESTENS = 2


def _cent(wert) -> Decimal:
    """Wie auf_cent, aber für Werte, die nicht leer sein können."""
    ergebnis = auf_cent(wert)
    if ergebnis is None:
        raise ValueError("Betrag fehlt.")
    return ergebnis


# ---------------------------------------------------------------------------
# Quoten und Cent-Verteilung
# ---------------------------------------------------------------------------

def quoten(gewichte: dict[int, Decimal]) -> dict[int, Fraction]:
    """Gewichte (z. B. Mittelverwendung) → exakte Quoten, die zusammen 1 ergeben."""
    werte = {k: _cent(w) for k, w in gewichte.items()}
    if not werte or any(w <= 0 for w in werte.values()):
        raise ValueError("Gewichte müssen positiv sein.")
    summe = sum((Fraction(str(w)) for w in werte.values()), Fraction(0))
    return {k: Fraction(str(w)) / summe for k, w in werte.items()}


def aufteilen(betrag: Decimal, gewichte: dict[int, Decimal]) -> dict[int, Decimal]:
    """Betrag nach Gewichten auf den Cent verteilen (größter Rest, bei Gleichstand kleinere ID zuerst)."""
    cent = int(_cent(betrag) * 100)
    teile = verteilen(cent, quoten(gewichte))
    return {k: Decimal(v).scaleb(-2) for k, v in teile.items() if k is not None}


def gruppen_quoten(gruppe: Darlehensgruppe) -> dict[int, Fraction]:
    return quoten({m.darlehen_id: m.mittelverwendung for m in gruppe.mitglieder})


# ---------------------------------------------------------------------------
# Lesen
# ---------------------------------------------------------------------------

def lesen(db: Session, gruppe_id: int, *, sperren: bool = False) -> Darlehensgruppe:
    if sperren:
        sqlite_schreibsperre(db)
    q = select(Darlehensgruppe).where(Darlehensgruppe.id == gruppe_id)
    if sperren:
        q = q.with_for_update()
    gruppe = db.scalar(q)
    if gruppe is None:
        raise HTTPException(404, "Darlehensgruppe nicht gefunden.")
    if sperren:
        # Feste Reihenfolge: Gruppe, dann Teildarlehen nach ID
        ids = sorted(m.darlehen_id for m in gruppe.mitglieder)
        list(db.scalars(select(Darlehen.id).where(Darlehen.id.in_(ids)).order_by(Darlehen.id).with_for_update()))
    return gruppe


def gruppe_von(db: Session, darlehen_id: int) -> Optional[Darlehensgruppe]:
    m = db.scalar(select(DarlehensgruppeMitglied).where(DarlehensgruppeMitglied.darlehen_id == darlehen_id))
    return m.gruppe if m is not None else None


def _teildarlehen(gruppe: Darlehensgruppe) -> list[Darlehen]:
    return [m.darlehen for m in gruppe.mitglieder]


def _abgeloest(d: Darlehen, tag: date) -> bool:
    return bool(d.abgeloest_am is not None and d.abgeloest_am <= tag)


def hinweise(gruppe: Darlehensgruppe) -> list[str]:
    """Abweichungen zwischen den Teildarlehen, die die Aufteilung verfälschen können."""
    teile = _teildarlehen(gruppe)
    texte = []
    for feld, name in (("zinssatz", "Zinssatz"), ("laufzeit_beginn", "Laufzeitbeginn"), ("end_zinsbindung", "Zinsbindung"),
                       ("art", "Darlehensart"), ("zinsmethode", "Zinsmethode"), ("erste_rate_am", "erste Rate")):
        if len({getattr(d, feld) for d in teile}) > 1:
            texte.append(f"Die Teildarlehen haben unterschiedliche Angaben zu {name}. Bitte prüfen, ob sie zu einem Vertrag gehören.")
    if len({(d.kreditgeber or "").strip().casefold() for d in teile}) > 1:
        texte.append("Die Teildarlehen haben unterschiedliche Kreditgeber.")
    if any(d.abgeloest_am is not None for d in teile):
        texte.append("Mindestens ein Teildarlehen ist abgelöst; es erhält keine Anteile mehr.")
    # Einzeländerungen an nur einem Teildarlehen lassen die Gruppe auseinanderlaufen; sie bleiben erlaubt, werden aber gezeigt.
    for name, merkmal in (
        ("Zinsperioden", lambda d: sorted((z.beginn, z.ende, z.zinssatz) for z in d.zinsperioden)),
        ("Ratenänderungen", lambda d: sorted((r.art, r.ab, r.bis) for r in _ratenaenderungen(d))),
        ("Sondertilgungen", lambda d: sorted(s.datum for s in d.sondertilgungen)),
        ("Teilauszahlungen", lambda d: sorted(a.datum for a in d.auszahlungen)),
    ):
        if len({repr(merkmal(d)) for d in teile}) > 1:
            texte.append(f"{name} sind nicht bei allen Teildarlehen gleich erfasst. Die Gruppe ist abweichend; "
                         "Raten werden dann nur nach Plan aufgeteilt, wenn der Betrag zur Summe der Planraten passt.")
    if gruppe.dokument_id is None:
        texte.append("Für die Aufteilung ist kein Beleg hinterlegt (z. B. Kreditvertrag mit Verwendungsnachweis). "
                     "Die Mittelverwendung gilt als unbelegt.")
    return texte


def _ratenaenderungen(d: Darlehen) -> list:
    from app.models_extensions import DarlehenRatenaenderung

    db = object_session(d)
    if db is None:
        return []
    return list(db.scalars(select(DarlehenRatenaenderung).where(DarlehenRatenaenderung.darlehen_id == d.id)))


def uebersicht(db: Session, gruppe: Darlehensgruppe, heute: Optional[date] = None) -> dict:
    heute = heute or zeitbasis.heute()
    q = gruppen_quoten(gruppe)
    zeilen = []
    restschuld: Optional[Decimal] = NULL
    rate: Optional[Decimal] = NULL
    for m in gruppe.mitglieder:
        d = m.darlehen
        plan = darlehensplan.berechnen(d, bis=heute)
        rest = darlehensplan.stichtagssaldo(d, heute, plan)
        r = darlehensplan.rate_am(d, heute, plan)
        restschuld = None if rest is None or restschuld is None else restschuld + _cent(rest)
        rate = None if r is None or rate is None else rate + _cent(r)
        objekt = db.get(Immobilie, d.immobilie_id)
        zeilen.append({
            "darlehen_id": d.id, "immobilie_id": d.immobilie_id, "objekt": objekt.name if objekt else None,
            "mittelverwendung": float(m.mittelverwendung), "quote_prozent": round(float(q[d.id] * 100), 4),
            "ursprungsbetrag": float(d.ursprungsbetrag), "restschuld_aktuell": float(rest) if rest is not None else None,
            "rate_aktuell": float(r) if r is not None else None, "abgeloest_am": d.abgeloest_am,
        })
    return {
        "id": gruppe.id, "bezeichnung": gruppe.bezeichnung, "kreditgeber": gruppe.kreditgeber, "notiz": gruppe.notiz,
        "dokument_id": gruppe.dokument_id, "erstellt_am": gruppe.erstellt_am, "teildarlehen": zeilen,
        "mittelverwendung_summe": float(sum((m.mittelverwendung for m in gruppe.mitglieder), NULL)),
        "ursprungsbetrag_summe": float(sum((_cent(d.ursprungsbetrag) for d in _teildarlehen(gruppe)), NULL)),
        "restschuld_aktuell": float(restschuld) if restschuld is not None else None,
        "rate_aktuell": float(rate) if rate is not None else None,
        "hinweise": hinweise(gruppe),
    }


# ---------------------------------------------------------------------------
# Anlegen, ändern, auflösen
# ---------------------------------------------------------------------------

def _mitglieder_pruefen(db: Session, darlehen_ids: list[int], gruppe: Optional[Darlehensgruppe] = None) -> list[Darlehen]:
    if len(set(darlehen_ids)) != len(darlehen_ids):
        raise HTTPException(422, "Ein Darlehen kann nur einmal in der Gruppe stehen.")
    if len(darlehen_ids) < MINDESTENS:
        raise HTTPException(422, "Eine Darlehensgruppe braucht mindestens zwei Teildarlehen.")
    teile = []
    for darlehen_id in darlehen_ids:
        d = db.get(Darlehen, darlehen_id)
        if d is None:
            raise HTTPException(404, "Darlehen nicht gefunden.")
        andere = gruppe_von(db, d.id)
        if andere is not None and (gruppe is None or andere.id != gruppe.id):
            raise HTTPException(409, f"Das Darlehen bei {d.kreditgeber} gehört schon zu der Gruppe „{andere.bezeichnung}“.")
        if d.abgeloest_am is not None and (gruppe is None or d.id not in {m.darlehen_id for m in gruppe.mitglieder}):
            raise HTTPException(409, "Ein abgelöstes Darlehen kann keiner Gruppe mehr beitreten.")
        teile.append(d)
    if mehrere := next((d for d in teile if len(objekt_anteile(d)) > 1), None):
        raise HTTPException(422, f"Das Darlehen bei {mehrere.kreditgeber} finanziert schon Einheiten in mehreren Objekten. "
                                 "In einer Gruppe braucht jedes Objekt ein eigenes Teildarlehen.")
    if len({d.immobilie_id for d in teile}) != len(teile):
        raise HTTPException(422, "Je Objekt ist nur ein Teildarlehen in der Gruppe zugelassen.")
    return teile


def _text(wert: Optional[str]) -> Optional[str]:
    return (wert or "").strip() or None


def _beleg_pruefen(db: Session, dokument_id: Optional[int], teile: Iterable[Darlehen]) -> Optional[int]:
    """Der Beleg muss am Darlehen eines Teildarlehens oder an einem seiner Objekte liegen."""
    if dokument_id is None:
        return None
    from app.models_extensions import Dokument

    dok = db.get(Dokument, dokument_id)
    erlaubt = {("darlehen", d.id) for d in teile} | {("immobilie", d.immobilie_id) for d in teile}
    if dok is None or dok.geloescht_am is not None or (dok.objekt_typ, dok.objekt_id) not in erlaubt:
        raise HTTPException(422, "Der Beleg muss an einem der Teildarlehen oder an einem ihrer Objekte liegen.")
    return dok.id


def _protokoll(db: Session, gruppe: Darlehensgruppe, aktion: str, grund: str) -> None:
    db.flush()
    protokollieren(db, gruppe, aktion, grund, {"mitglieder": [
        {"darlehen_id": m.darlehen_id, "mittelverwendung": str(m.mittelverwendung)} for m in gruppe.mitglieder]})


def zusammenfassen(db: Session, *, bezeichnung: str, kreditgeber: Optional[str], notiz: Optional[str],
                   mitglieder: list[tuple[int, Optional[Decimal]]], dokument_id: Optional[int] = None) -> Darlehensgruppe:
    """Vorhandene Teildarlehen zu einer Gruppe zusammenfassen (Bestandsumzug ohne Neueingabe).

    Ohne Angabe gilt als Mittelverwendung der Ursprungsbetrag des Teildarlehens.
    """
    sqlite_schreibsperre(db)
    teile = _mitglieder_pruefen(db, [darlehen_id for darlehen_id, _ in mitglieder])
    name = _text(bezeichnung)
    if name is None:
        raise HTTPException(422, "Bitte eine Bezeichnung angeben.")
    gruppe = Darlehensgruppe(bezeichnung=name, kreditgeber=_text(kreditgeber) or teile[0].kreditgeber, notiz=_text(notiz),
                             dokument_id=_beleg_pruefen(db, dokument_id, teile), erstellt_am=zeitbasis.jetzt())
    for d, (_, angabe) in zip(teile, mitglieder):
        betrag = _cent(angabe if angabe is not None else d.ursprungsbetrag)
        if betrag <= 0:
            raise HTTPException(422, "Die Mittelverwendung muss größer als 0 sein.")
        gruppe.mitglieder.append(DarlehensgruppeMitglied(darlehen_id=d.id, mittelverwendung=betrag))
    db.add(gruppe)
    _protokoll(db, gruppe, "angelegt", "Darlehensgruppe aus vorhandenen Teildarlehen zusammengefasst")
    return gruppe


def aendern(db: Session, gruppe: Darlehensgruppe, *, bezeichnung: Optional[str] = None, kreditgeber: Optional[str] = None,
            notiz: Optional[str] = None, notiz_gesetzt: bool = False,
            mitglieder: Optional[list[tuple[int, Optional[Decimal]]]] = None,
            dokument_id: Optional[int] = None, dokument_gesetzt: bool = False) -> Darlehensgruppe:
    """Stammdaten und Mittelverwendung ändern. Gilt für künftige Aufteilungen; Gebuchtes bleibt.

    Der vorherige Stand steht im Änderungsprotokoll, damit frühere Aufteilungen nachvollziehbar bleiben.
    """
    protokollieren(db, gruppe, "korrigiert", "Darlehensgruppe geändert")
    if bezeichnung is not None:
        name = _text(bezeichnung)
        if name is None:
            raise HTTPException(422, "Bitte eine Bezeichnung angeben.")
        gruppe.bezeichnung = name
    bank = _text(kreditgeber)
    if bank is not None:
        gruppe.kreditgeber = bank
    if notiz_gesetzt:
        gruppe.notiz = _text(notiz)
    if mitglieder is not None:
        teile = _mitglieder_pruefen(db, [darlehen_id for darlehen_id, _ in mitglieder], gruppe)
        bisher = {m.darlehen_id: m for m in gruppe.mitglieder}
        neu = []
        for d, (_, angabe) in zip(teile, mitglieder):
            m = bisher.get(d.id)
            betrag = _cent(angabe if angabe is not None else (m.mittelverwendung if m is not None else d.ursprungsbetrag))
            if betrag <= 0:
                raise HTTPException(422, "Die Mittelverwendung muss größer als 0 sein.")
            if m is None:
                m = DarlehensgruppeMitglied(darlehen_id=d.id, mittelverwendung=betrag)
            else:
                m.mittelverwendung = betrag
            neu.append(m)
        gruppe.mitglieder = neu
    if dokument_gesetzt:
        gruppe.dokument_id = _beleg_pruefen(db, dokument_id, _teildarlehen(gruppe))
    db.flush()
    return gruppe


def aufloesen(db: Session, gruppe: Darlehensgruppe) -> None:
    """Gruppe entfernen; Teildarlehen, Ist-Raten, Sondertilgungen und Bankzuordnungen bleiben.

    Bezeichnung, Mitglieder und Mittelverwendung bleiben im Änderungsprotokoll erhalten; gebuchte
    Gruppenraten lassen sich weiter gemeinsam stornieren (gemeinsame Gruppenbuchung).
    """
    protokollieren(db, gruppe, "geloescht", "Darlehensgruppe aufgelöst")
    db.delete(gruppe)
    db.flush()


@dataclass
class Verwendung:
    immobilie_id: int
    mittelverwendung: Decimal
    einheit_ids: Optional[list[int]] = None
    erwerb_id: Optional[int] = None


def neu_anlegen(db: Session, *, bezeichnung: str, notiz: Optional[str], basis: dict, verwendungen: list[Verwendung],
                dokument_id: Optional[int] = None) -> Darlehensgruppe:
    """Neues Gruppendarlehen: Teildarlehen je Objekt mit aufgeteiltem Ursprungsbetrag, Restschuld und Rate.

    `basis` sind die Vertragsdaten des Gesamtdarlehens im Format von DarlehenCreate ohne Objekt.
    Konditionen (Zinssatz, Laufzeit, Art usw.) gelten für alle Teildarlehen gleich.
    """
    from app.crud.finanzierung import darlehen_anlegen
    from app.schemas import DarlehenCreate
    from app.services import objektaenderungen

    sqlite_schreibsperre(db)
    if len(verwendungen) < MINDESTENS:
        raise HTTPException(422, "Eine Darlehensgruppe braucht mindestens zwei Teildarlehen.")
    if len({v.immobilie_id for v in verwendungen}) != len(verwendungen):
        raise HTTPException(422, "Je Objekt bitte nur eine Mittelverwendung angeben.")
    name = _text(bezeichnung)
    if name is None:
        raise HTTPException(422, "Bitte eine Bezeichnung angeben.")
    for v in verwendungen:
        if db.get(Immobilie, v.immobilie_id) is None:
            raise HTTPException(404, "Objekt nicht gefunden.")
        if _cent(v.mittelverwendung) <= 0:
            raise HTTPException(422, "Die Mittelverwendung muss größer als 0 sein.")
        if (objektaenderungen.eigentum_erfasst(db, v.immobilie_id)
                and objektaenderungen.gemeinsame_zuordnung(db, v.immobilie_id, v.einheit_ids, v.erwerb_id)):
            raise HTTPException(409, "Für ein Objekt mit gemeinsamem Eigentum braucht das Teildarlehen einen belegten Vorschlag. "
                                     "Bitte das Teildarlehen dort vorschlagen und danach die Gruppe zusammenfassen.")
    schluessel = list(range(len(verwendungen)))
    gewichte = {i: _cent(v.mittelverwendung) for i, v in zip(schluessel, verwendungen)}
    betraege = {"ursprungsbetrag": aufteilen(Decimal(str(basis["ursprungsbetrag"])), gewichte)}
    for feld in ("restschuld", "rate", "grundschuld"):
        if basis.get(feld) is not None:
            betraege[feld] = aufteilen(Decimal(str(basis[feld])), gewichte)
    namen = {"ursprungsbetrag": "Der Darlehensbetrag", "restschuld": "Die Restschuld", "rate": "Die Rate", "grundschuld": "Die Grundschuld"}
    for feld, teile in betraege.items():
        if _cent(basis[feld]) > 0 and any(wert <= 0 for wert in teile.values()):
            raise HTTPException(422, f"{namen[feld]} ist zu klein für diese Aufteilung.")
    bank = _text(basis.get("kreditgeber"))
    if bank is None:
        raise HTTPException(422, "Bitte den Kreditgeber angeben.")
    basis = dict(basis, kreditgeber=bank)
    gruppe = Darlehensgruppe(bezeichnung=name, kreditgeber=bank, notiz=_text(notiz),
                             erstellt_am=zeitbasis.jetzt())
    angelegt: list[Darlehen] = []
    for i, v in zip(schluessel, verwendungen):
        daten = dict(basis, immobilie_id=v.immobilie_id, einheit_ids=v.einheit_ids, erwerb_id=v.erwerb_id)
        for feld, teile in betraege.items():
            daten[feld] = float(teile[i])
        d = darlehen_anlegen(db, DarlehenCreate(**daten))
        db.flush()
        angelegt.append(d)
        gruppe.mitglieder.append(DarlehensgruppeMitglied(darlehen_id=d.id, mittelverwendung=gewichte[i]))
    if dokument_id is not None:
        gruppe.dokument_id = _beleg_pruefen(db, dokument_id, angelegt)
    db.add(gruppe)
    _protokoll(db, gruppe, "angelegt", "Gruppendarlehen neu angelegt")
    return gruppe


def vorschlaege(db: Session) -> list[dict]:
    """Kandidaten für den Bestandsumzug: Darlehen derselben Bank mit gleichem Beginn und Zinssatz in verschiedenen Objekten."""
    in_gruppe = set(db.scalars(select(DarlehensgruppeMitglied.darlehen_id)))
    buendel: dict[tuple, list[Darlehen]] = {}
    for d in db.scalars(select(Darlehen).order_by(Darlehen.id)):
        if len(objekt_anteile(d)) > 1 or d.id in in_gruppe or d.abgeloest_am is not None or d.laufzeit_beginn is None or d.zinssatz is None:
            continue
        bank = " ".join((d.kreditgeber or "").casefold().split())
        if not bank:
            continue
        buendel.setdefault((bank, d.laufzeit_beginn, round(d.zinssatz, 4)), []).append(d)
    ergebnis = []
    for (_, beginn, zinssatz), teile in buendel.items():
        if len(teile) < MINDESTENS or len({d.immobilie_id for d in teile}) < MINDESTENS:
            continue
        ergebnis.append({
            "kreditgeber": teile[0].kreditgeber, "laufzeit_beginn": beginn, "zinssatz": zinssatz,
            "darlehen_ids": [d.id for d in teile],
            "grund": "Gleiche Bank, gleicher Laufzeitbeginn und Zinssatz in verschiedenen Objekten",
        })
    return ergebnis


# ---------------------------------------------------------------------------
# Verteilung von Raten, Sondertilgungen und Ablösung
# ---------------------------------------------------------------------------

@dataclass
class Rataufteilung:
    teile: dict[int, Decimal]
    grundlage: str  # plan | quote
    hinweise: list[str] = field(default_factory=list)


def _planrate_monat(d: Darlehen, monat: date) -> Optional[Decimal]:
    """Im Monat fällige Planrate; eine Ratenaussetzung zählt als 0. None ohne berechneten Plan oder ohne Ratentermin."""
    import calendar

    plan = darlehensplan.berechnen(d, bis=date(monat.year, monat.month, calendar.monthrange(monat.year, monat.month)[1]))
    if plan.quelle == "keiner":
        return None
    zeilen = [z for z in plan.zeilen if z.art in ("rate", "bank", "aussetzung")
              and z.datum.year == monat.year and z.datum.month == monat.month]
    if not zeilen:
        return None
    return _cent(sum((z.zahlung for z in zeilen), NULL))


def _getilgt(d: Darlehen, tag: date) -> bool:
    """Abgelöst oder vollständig getilgt (Restschuld 0 nach Beginn und ohne spätere Auszahlung)."""
    if _abgeloest(d, tag):
        return True
    if d.laufzeit_beginn is None or tag < d.laufzeit_beginn:
        return False
    if any(a.datum > tag for a in darlehensplan.auszahlungen_von(d)):
        return False
    rest = darlehensplan.stichtagssaldo(d, tag, darlehensplan.berechnen(d))
    return rest is not None and _cent(rest) <= 0


def rate_aufteilen(gruppe: Darlehensgruppe, betrag: Decimal, tag: date, ratenmonat: Optional[date] = None) -> Rataufteilung:
    """Rate auf die Teildarlehen verteilen.

    Maßgeblich sind die im Ratenmonat (ohne Angabe: Monat des Tages) fälligen Planraten, eine
    Ratenaussetzung zählt als 0. Entspricht der Betrag ihrer Summe, erhält jedes Teildarlehen genau
    seine Planrate, so stimmen Ist und Plan je Teildarlehen überein. Sonst gilt die Quote der
    Mittelverwendung, ohne Teildarlehen mit Planrate 0. Abgelöste oder getilgte Teildarlehen erhalten nichts.
    """
    betrag = _cent(betrag)
    if betrag <= 0:
        raise HTTPException(422, "Der Betrag muss größer als 0 sein.")
    aktiv = [m for m in gruppe.mitglieder if not _getilgt(m.darlehen, tag)]
    if not aktiv:
        raise HTTPException(409, "Alle Teildarlehen dieser Gruppe sind abgelöst oder getilgt.")
    monat = (ratenmonat or tag).replace(day=1)
    planraten: dict[int, Decimal] = {}
    for m in aktiv:
        r = _planrate_monat(m.darlehen, monat)
        if r is not None:
            planraten[m.darlehen_id] = r
    vollstaendig = len(planraten) == len(aktiv)
    if vollstaendig and sum(planraten.values(), NULL) == betrag:
        return Rataufteilung({k: v for k, v in planraten.items() if v}, "plan")
    basis = [m for m in aktiv if not (vollstaendig and planraten[m.darlehen_id] == 0)]
    if not basis:
        raise HTTPException(422, "Im Ratenmonat ist für alle Teildarlehen keine Rate fällig (Ratenaussetzung).")
    teile = aufteilen(betrag, {m.darlehen_id: m.mittelverwendung for m in basis})
    hinweis = []
    if vollstaendig:
        hinweis.append(f"Der Betrag weicht von der Summe der Planraten ({_euro(sum(planraten.values(), NULL))}) ab; "
                       "aufgeteilt nach Mittelverwendung.")
    return Rataufteilung({k: v for k, v in teile.items() if v}, "quote", hinweis)


def rate_erfassen(db: Session, gruppe: Darlehensgruppe, *, datum: date, betrag: Decimal, ratenmonat: Optional[date],
                  notiz: Optional[str]) -> tuple[list[DarlehensZahlung], Rataufteilung]:
    """Rate von Hand: je Teildarlehen eine Ist-Zahlung (Quelle manuell) mit gemeinsamer Kennung.

    Zins und Tilgung bleiben leer. Die Teile lassen sich nur gemeinsam löschen.
    """
    if ratenmonat is not None and ratenmonat.day != 1:
        raise HTTPException(422, "Bitte den Ratenmonat als Monatsersten angeben.")
    aufteilung = rate_aufteilen(gruppe, betrag, datum, ratenmonat)
    jetzt = zeitbasis.jetzt()
    text = _text(notiz)
    kennung = uuid4().hex
    zahlungen = []
    for darlehen_id, teil in aufteilung.teile.items():
        z = DarlehensZahlung(darlehen_id=darlehen_id, datum=datum, ratenmonat=ratenmonat, betrag=teil, quelle="manuell",
                             gruppenbuchung=kennung, notiz=_mit_gruppe(text, gruppe), erstellt_am=jetzt)
        db.add(z)
        zahlungen.append(z)
    db.flush()
    return zahlungen, aufteilung


def _euro(betrag: Decimal) -> str:
    return f"{betrag:,.2f} €".replace(",", "#").replace(".", ",").replace("#", ".")


def _mit_gruppe(text: Optional[str], gruppe: Darlehensgruppe) -> str:
    zusatz = f"Anteil aus Darlehensgruppe „{gruppe.bezeichnung}“"
    return f"{text} · {zusatz}"[:2000] if text else zusatz


def _saldo_mit_plan(d: Darlehen, datum: date) -> Decimal:
    """Restschuld laut berechnetem Plan. Sondertilgungen wirken nur dort; Bankpläne und gepflegte Restschulden nicht."""
    # Ohne bis: ein auf das Datum begrenzter Plan endet am letzten Ratentermin davor und übersähe
    # Sondertilgungen zwischen diesem Termin und dem Datum (etwa eine bereits gebuchte Ablösung).
    plan = darlehensplan.berechnen(d)
    if plan.quelle != "plan":
        raise HTTPException(422, "Sondertilgung und Ablösung der Gruppe brauchen für jedes Teildarlehen einen "
                                 "berechneten Plan (Konditionen statt importiertem Bankplan oder gepflegter Restschuld).")
    rest = darlehensplan.stichtagssaldo(d, datum, plan)
    if rest is None:
        raise HTTPException(422, "Für mindestens ein Teildarlehen ist die Restschuld zum Datum unbekannt.")
    return _cent(rest)


def sondertilgung_erfassen(db: Session, gruppe: Darlehensgruppe, *, datum: date, betrag: Decimal,
                           quelle: Optional[str]) -> list[Sondertilgung]:
    """Sondertilgung des Gesamtdarlehens nach Quote der Mittelverwendung auf die Teildarlehen verteilen."""
    betrag = _cent(betrag)
    if betrag <= 0:
        raise HTTPException(422, "Der Betrag muss größer als 0 sein.")
    aktiv = [m for m in gruppe.mitglieder if not _getilgt(m.darlehen, datum)]
    if not aktiv:
        raise HTTPException(409, "Alle Teildarlehen dieser Gruppe sind abgelöst oder getilgt.")
    teile = aufteilen(betrag, {m.darlehen_id: m.mittelverwendung for m in aktiv})
    for m in aktiv:
        if teile.get(m.darlehen_id, NULL) > _saldo_mit_plan(m.darlehen, datum):
            raise HTTPException(422, "Der Anteil eines Teildarlehens übersteigt dessen Restschuld. "
                                     "Für die vollständige Rückzahlung bitte die Ablösung verwenden.")
    neu = []
    for darlehen_id, teil in teile.items():
        if not teil:
            continue
        s = Sondertilgung(darlehen_id=darlehen_id, datum=datum, betrag=teil, quelle=_text(quelle))
        db.add(s)
        neu.append(s)
    db.flush()
    _sondertilgungen_neu_laden(db, gruppe)
    return neu


def _sondertilgungen_neu_laden(db: Session, gruppe: Darlehensgruppe) -> None:
    """Geladene Sondertilgungen der Teildarlehen verwerfen, damit Plan und Folgeprüfungen sie sehen."""
    for m in gruppe.mitglieder:
        db.expire(m.darlehen, ["sondertilgungen"])


def abloesung_vorschau(gruppe: Darlehensgruppe, *, datum: date, bankbetrag: Optional[Decimal] = None) -> dict:
    """Restschuld je Teildarlehen laut Plan zum Ablösedatum (nach einer Rate am selben Tag).

    Die Differenz zum Betrag der Bank erscheint nur als Hinweis.
    """
    if datum > zeitbasis.heute():
        raise HTTPException(422, "Das Ablösedatum darf nicht in der Zukunft liegen.")
    zeilen = []
    hinweise = []
    summe = NULL
    for m in gruppe.mitglieder:
        d = m.darlehen
        if _abgeloest(d, datum):
            continue
        if d.laufzeit_beginn is not None and datum < d.laufzeit_beginn:
            raise HTTPException(422, "Das Ablösedatum liegt vor dem Beginn eines Teildarlehens.")
        betrag = _saldo_mit_plan(d, datum)
        if betrag <= 0:
            continue
        summe += betrag
        zeilen.append({"darlehen_id": d.id, "immobilie_id": d.immobilie_id, "restschuld": float(betrag)})
    if not zeilen:
        raise HTTPException(409, "Alle Teildarlehen dieser Gruppe sind bereits abgelöst oder getilgt.")
    differenz = None
    if bankbetrag is not None:
        differenz = _cent(bankbetrag) - summe
        if differenz > 0:
            hinweise.append("Die Bank verlangt mehr als die Restschuld laut Plan. Der Mehrbetrag (z. B. Vorfälligkeitsentschädigung "
                            "oder Zinsen) wird nicht automatisch gebucht; bitte als Finanzierungskosten je Objekt erfassen.")
        elif differenz < 0:
            hinweise.append("Die Bank verlangt weniger als die Restschuld laut Plan. Bitte Plan und Ist-Raten prüfen.")
    hinweise.append("Das Ablösedatum der Teildarlehen setzt Vermetris nicht selbst; bei gemeinsamem Eigentum "
                    "die Ablösung je Teildarlehen belegt vorschlagen.")
    return {"datum": datum, "teildarlehen": zeilen, "restschuld_summe": float(summe),
            "bankbetrag": float(_cent(bankbetrag)) if bankbetrag is not None else None,
            "differenz": float(differenz) if differenz is not None else None, "hinweise": hinweise}


def abloesung_buchen(db: Session, gruppe: Darlehensgruppe, *, datum: date, bankbetrag: Optional[Decimal] = None,
                     quelle: Optional[str] = None) -> tuple[list[Sondertilgung], dict]:
    """Ablösung: je Teildarlehen die Restschuld laut Plan als Sondertilgung zum Datum.

    Danach ist die Restschuld 0; eine zweite Ablösung wird abgelehnt, weitere Gruppenraten ebenso.
    """
    vorschau = abloesung_vorschau(gruppe, datum=datum, bankbetrag=bankbetrag)
    if vorschau["differenz"] is not None and vorschau["differenz"] < 0:
        raise HTTPException(422, "Der Betrag der Bank reicht nicht für die Restschuld laut Plan. "
                                 "Bitte erst Plan und Ist-Raten prüfen; eine vollständige Ablösung wird nicht gebucht.")
    neu = []
    for zeile in vorschau["teildarlehen"]:
        s = Sondertilgung(darlehen_id=zeile["darlehen_id"], datum=datum, betrag=_cent(zeile["restschuld"]),
                          quelle=_text(quelle) or "Ablösung")
        db.add(s)
        neu.append(s)
    db.flush()
    _sondertilgungen_neu_laden(db, gruppe)
    return neu, vorschau
