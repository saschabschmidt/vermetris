"""Terminstatus, Altbestand und gemeinsame Erfassung für Kostenvorlagen."""

import hashlib
import json
from bisect import bisect_left
from collections import defaultdict
from collections.abc import Sequence
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from fastapi import HTTPException
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, selectinload

from app.db import sqlite_schreibsperre
from app.models import Ausgabe, AusgabeGruppe, AusgabePosition, KostenVorlage
from app.models_extensions import Bankkonto, BankUmsatz, BankZuordnung
from app.schemas import BankAnteilIn
from app.services import ausgabengruppen as gruppen
from app.services import ausgabe_abgleich, bankzuordnung
from app.services.bankvorschlag import VORLAGE_FENSTER_TAGE
from app.services.kostentermine import folgetermin, termine

SerienArt = Literal["einzel", "gruppe"]
VORSCHLAG_VERALTET = "Der Zahlungsvorschlag hat sich geändert. Bitte die aktualisierte Vorschau prüfen."


def _summe(positionen) -> Decimal:
    return sum((p.betrag for p in positionen), Decimal("0.00"))


def _signatur(positionen) -> dict:
    kategorien: defaultdict[tuple[str, int | None], Decimal] = defaultdict(Decimal)
    for p in positionen:
        kategorien[p.kategorie, p.eigene_kategorie_id] += p.betrag
    return dict(kategorien)


def _bezahlt(a: Ausgabe, bis: date) -> bool:
    return _summe(a.positionen) == 0 or (a.bezahlt_am is not None and a.bezahlt_am <= bis)


def _zeitraum(v: KostenVorlage, t: date) -> dict:
    folge = folgetermin(v, t)
    return {"leistung_von": t, "leistung_bis": folge - timedelta(days=1) if folge else date.max}


def laden(db: Session, art: SerienArt, id_: int, *, sperren: bool = False) -> tuple[KostenVorlage, AusgabeGruppe | None]:
    if art == "gruppe":
        g = gruppen.gruppe(db, id_, vorlage=True, sperren=sperren)
        return g.vorlagen[0], g
    if sperren:
        sqlite_schreibsperre(db)
    v = db.get(KostenVorlage, id_, with_for_update=sperren)
    if v is None or v.gruppe_id is not None:
        raise HTTPException(404, "Einzelvorlage nicht gefunden.")
    return v, None


def _monat_passt(a: Ausgabe, t: date) -> bool:
    if a.leistung_von and a.leistung_bis:
        return a.leistung_von <= t <= a.leistung_bis
    datum = a.leistung_von or a.datum
    return (datum.year, datum.month) == (t.year, t.month)


def _altbestand(db: Session, teile: list[KostenVorlage], erster: date) -> list[Ausgabe]:
    bezuege = [and_(Ausgabe.immobilie_id == v.immobilie_id, Ausgabe.einheit_id == v.einheit_id) for v in teile]
    return list(db.scalars(select(Ausgabe).where(
        Ausgabe.vorlage_id.is_(None), or_(*bezuege),
        or_(Ausgabe.datum >= erster.replace(day=1), Ausgabe.leistung_bis >= erster,
            Ausgabe.leistung_von >= erster.replace(day=1)),
    ).options(selectinload(Ausgabe.positionen))))


def _beleg_passt(a: Ausgabe, v: KostenVorlage, signatur: dict) -> bool:
    alt = _signatur(a.positionen)
    return alt == signatur or (
        alt.keys() == signatur.keys()
        and ausgabe_abgleich.name_passt(a.lieferant, v.lieferant or v.bezeichnung)
    )


def _altbestand_zum_termin(db: Session, passende: list[Ausgabe], teile: list[KostenVorlage]) -> list[dict]:
    ergebnis = []
    teile_einheiten = {v.einheit_id for v in teile}
    gruppen_ids = {a.gruppe_id for a in passende if a.gruppe_id is not None}
    for id_ in sorted(gruppen_ids):
        g = db.get(AusgabeGruppe, id_)
        if g is None or g.vorlage_gruppe_id is not None:
            continue
        vollstaendig = len(teile) > 1 and {a.einheit_id for a in g.ausgaben} == teile_einheiten and all(
            a in passende for a in g.ausgaben
        )
        ergebnis.append(dict(id=g.id, art="gruppe", datum=g.ausgaben[0].datum,
                             bezeichnung=g.bezeichnung, betrag=g.gesamtbetrag, uebernehmbar=vollstaendig))
    for a in passende:
        if a.gruppe_id is None:
            ergebnis.append(dict(id=a.id, art="ausgabe", datum=a.datum, bezeichnung=a.lieferant or f"Ausgabe #{a.id}",
                                 betrag=_summe(a.positionen), uebernehmbar=len(teile) == 1))
    return ergebnis


def plan(db: Session, v: KostenVorlage, g: AusgabeGruppe | None, bis: date, *,
         von: date | None = None, mit_naechstem: bool = True, mit_altbestand: bool = False,
         alle_termine: bool = False) -> list[dict]:
    teile = g.vorlagen if g else [v]
    individuell = v.turnus == "individuell"
    letzte_grenze = v.letzter_termin if individuell and alle_termine else bis
    tage = [t for t in termine(v, letzte_grenze, mit_naechstem=mit_naechstem) if von is None or t >= von]
    erfasst = defaultdict(list)
    if g:
        for a in db.scalars(select(AusgabeGruppe).filter_by(vorlage_gruppe_id=g.id).options(
            selectinload(AusgabeGruppe.ausgaben).selectinload(Ausgabe.positionen),
        )):
            erfasst[a.vorlage_termin].append(a)
    else:
        for a in db.scalars(select(Ausgabe).filter_by(vorlage_id=v.id).options(selectinload(Ausgabe.positionen))):
            erfasst[a.vorlage_termin].append(a)

    bezahlt_per_bank: defaultdict[int | None, Decimal] = defaultdict(Decimal)
    if individuell and erfasst:
        ids = [a.id for gruppe in erfasst.values() for a in gruppe]
        for z in db.scalars(select(BankZuordnung).join(BankUmsatz, BankUmsatz.id == BankZuordnung.bankumsatz_id).where(
            BankZuordnung.ausgabe_id.in_(ids), BankZuordnung.status == "bestaetigt", BankUmsatz.buchungstag <= bis,
        )):
            bezahlt_per_bank[z.ausgabe_id] += z.betrag

    niedrigste = tage[0] if tage else None
    alte_ausgaben = _altbestand(db, teile, niedrigste) if niedrigste and mit_altbestand and not individuell else []
    je_einheit = {v.einheit_id: v for v in teile}
    signaturen = {v.einheit_id: _signatur(v.positionen) for v in teile}
    passende = [a for a in alte_ausgaben if _beleg_passt(a, je_einheit[a.einheit_id], signaturen[a.einheit_id])]
    summe = g.gesamtbetrag if g else _summe(v.positionen)
    ergebnis = []
    for t in tage:
        vorhanden = erfasst[t]
        ziel = vorhanden[0] if len(vorhanden) == 1 else None
        ausgaben = ziel.ausgaben if ziel and g else [ziel] if ziel else []
        alt = _altbestand_zum_termin(db, [a for a in passende if _monat_passt(a, t)], teile) if not vorhanden and t <= bis else []
        if len(vorhanden) > 1:
            alt = [dict(id=a.id, art="ausgabe", datum=a.datum, bezeichnung=a.lieferant or f"Ausgabe #{a.id}",
                        betrag=_summe(a.positionen), uebernehmbar=False) for a in vorhanden]
        if alt or len(vorhanden) > 1:
            status = "pruefen"
        elif ziel:
            status = "bezahlt" if all(_bezahlt(a, bis) for a in ausgaben) else "offen"
        else:
            status = "nicht_erfasst" if t <= bis else "geplant"
        betrag = sum((_summe(a.positionen) for a in ausgaben), Decimal("0.00")) if ziel else summe
        offen = None
        if individuell and ziel:
            offen = Decimal("0.00") if status == "bezahlt" else betrag - bezahlt_per_bank[ziel.id]
            if status == "offen" and t > bis:
                status = "geplant"
        ergebnis.append(dict(
            vorlage_id=v.id, offen=offen, bezeichnung=g.bezeichnung if g else v.bezeichnung, immobilie_id=v.immobilie_id,
            termin=t, betrag=betrag,
            ausgabe_id=ziel.id if ziel and not g else None, gruppe_id=g.id if g else None,
            ausgabe_gruppe_id=ziel.id if ziel and g else None, faellig=t <= bis, status=status, altbestand=alt, neu_erlaubt=not vorhanden and bool(alt),
        ))
    return ergebnis


def _uebernehmen(db: Session, v: KostenVorlage, g: AusgabeGruppe | None, art: str, id_: int, t: date) -> None:
    if art == "gruppe":
        ziel = db.get(AusgabeGruppe, id_, with_for_update=True)
        ziel.vorlage_gruppe_id, ziel.vorlage_termin = g.id, t
        teile = {teil.einheit_id: teil for teil in g.vorlagen}
        for a in ziel.ausgaben:
            a.vorlage_id, a.vorlage_termin = teile[a.einheit_id].id, t
    else:
        a = db.get(Ausgabe, id_, with_for_update=True)
        a.vorlage_id, a.vorlage_termin = v.id, t


def erfassen(db: Session, v: KostenVorlage, g: AusgabeGruppe | None, daten: dict[date, dict],
             tage: list[date], bestand: list, trotz_altbestand: Sequence[date] = ()) -> None:
    alt = {b.termin: b for b in bestand}
    ids = {(b.art, b.id) for b in bestand}
    if len(alt) != len(bestand) or len(ids) != len(bestand):
        raise HTTPException(422, "Jede bestehende Ausgabe und jeden Termin bitte nur einmal auswählen.")
    neu = set(trotz_altbestand)
    if neu & alt.keys():
        raise HTTPException(422, "Pro Termin entweder den vorhandenen Beleg verknüpfen oder neu erfassen.")
    for t in sorted(set(tage) | alt.keys() | neu):
        e = daten.get(t)
        if e is None or not e["faellig"]:
            raise HTTPException(422, "Das Datum ist kein fälliger Termin dieser Serie.")
        b = alt.get(t)
        if e["ausgabe_id"] or e["ausgabe_gruppe_id"]:
            if b and b.id != e["ausgabe_id" if b.art == "ausgabe" else "ausgabe_gruppe_id"]:
                raise HTTPException(409, "Der Termin ist bereits mit einem anderen Beleg erfasst.")
            continue
        if b:
            if not any(a["id"] == b.id and a["art"] == b.art and a["uebernehmbar"] for a in e["altbestand"]):
                raise HTTPException(409, "Der vorhandene Beleg passt nicht mehr zu diesem Termin.")
            _uebernehmen(db, v, g, b.art, b.id, t)
        elif e["status"] == "pruefen" and not (t in neu and e["neu_erlaubt"]):
            raise HTTPException(409, "Bitte zuerst die möglichen Dubletten prüfen.")
        elif g:
            gruppen.termin_erfassen(db, g, t, **_zeitraum(v, t))
        else:
            db.add(Ausgabe(
                datum=t, lieferant=v.lieferant or v.bezeichnung, immobilie_id=v.immobilie_id, einheit_id=v.einheit_id,
                vorlage_id=v.id, vorlage_termin=t, **_zeitraum(v, t),
                positionen=[AusgabePosition(**gruppen.positionsdaten(p)) for p in v.positionen],
            ))
    db.flush()


def _konto_passt(konto: Bankkonto, einheit_ids: set[int], immobilie_id: int | None) -> bool:
    if einheit_ids:
        return einheit_ids <= {e.id for e in konto.einheiten}
    return any(e.immobilie_id == immobilie_id for e in konto.einheiten)


def konto_passt(db: Session, id_: int, einheit_ids: set[int], immobilie_id: int | None = None) -> bool:
    konto = db.get(Bankkonto, id_)
    return konto is not None and _konto_passt(konto, einheit_ids, immobilie_id)


def konto_pruefen(db: Session, id_: int, einheit_ids: set[int], immobilie_id: int | None = None, *,
                  sperren: bool = True) -> None:
    konto = db.get(Bankkonto, id_, with_for_update=sperren)
    if konto is None or not _konto_passt(konto, einheit_ids, immobilie_id):
        raise HTTPException(422, "Das Bankkonto muss den gewählten Einheiten bzw. dem Objekt zugeordnet sein.")


def _bankhistorie(zus: list[BankZuordnung]) -> list[tuple]:
    return [(z.id, z.bankumsatz_id, z.ausgabe_id, z.betrag, z.status, z.storniert_am) for z in zus]


def _snapshot(teile, ausgaben, historie, konto, u, umsatzhistorie, t, betrag) -> str:
    zustand = [
        [(v.id, v.immobilie_id, v.einheit_id, v.lieferant, v.turnus, v.erster_termin, v.letzter_termin,
          [gruppen.positionsdaten(p) for p in v.positionen]) for v in teile],
        [(a.id, a.datum, a.bezahlt_am, a.leistung_von, a.leistung_bis, a.lieferant, a.rechnungsnummer,
          a.immobilie_id, a.einheit_id, [gruppen.positionsdaten(p) for p in a.positionen]) for a in ausgaben],
        _bankhistorie(historie),
        konto.id, konto.abgeglichen_bis, [e.id for e in konto.einheiten],
        u.id, u.buchungstag, u.betrag, u.waehrung, u.status, u.gegenpartei, u.verwendungszweck,
        _bankhistorie(umsatzhistorie), t, betrag,
    ]
    return hashlib.sha256(json.dumps(zustand, sort_keys=True, default=str).encode()).hexdigest()


def vorschau(db: Session, v: KostenVorlage, g: AusgabeGruppe | None, heute: date, *,
             alle_termine: bool = False) -> dict:
    individuell = v.turnus == "individuell"
    termine_daten = plan(db, v, g, heute, mit_altbestand=True, alle_termine=individuell)
    konto_id = g.bankkonto_id if g else v.bankkonto_id
    konto = db.get(Bankkonto, konto_id) if konto_id is not None else None
    teile = g.vorlagen if g else [v]
    for e in termine_daten:
        e["bankvorschlaege"] = []
    if konto and _konto_passt(konto, {teil.einheit_id for teil in teile if teil.einheit_id is not None}, v.immobilie_id):
        _bankvorschlaege(db, v, g, konto, teile, heute, termine_daten)
    if individuell and not alle_termine:
        termine_daten = termine_daten[:len(termine(v, heute, mit_naechstem=True))]
    return {"bezeichnung": g.bezeichnung if g else v.bezeichnung, "bankkonto_id": konto_id, "termine": termine_daten}


def _andere_serien(db: Session, v: KostenVorlage, g: AusgabeGruppe | None, konto: Bankkonto, heute: date) -> list:
    andere: list[tuple[KostenVorlage, AusgabeGruppe | None]] = [(a, None) for a in db.scalars(select(KostenVorlage).filter(
        KostenVorlage.bankkonto_id == konto.id, KostenVorlage.gruppe_id.is_(None), KostenVorlage.id != v.id,
    ).options(selectinload(KostenVorlage.positionen)))]
    for vg in db.scalars(select(AusgabeGruppe).filter_by(bankkonto_id=konto.id, ist_vorlage=True)
                         .options(selectinload(AusgabeGruppe.vorlagen))):
        if g is None or vg.id != g.id:
            andere.append((vg.vorlagen[0], vg))
    ergebnis: list[tuple[str | None, Decimal, Sequence[date | None]]] = []
    for serie, seriengruppe in andere:
        name = serie.lieferant or (seriengruppe.bezeichnung if seriengruppe else serie.bezeichnung)
        tage = termine(serie, heute, mit_naechstem=True)
        if serie.turnus == "individuell":
            ergebnis.extend((name, _summe(rate.positionen), [rate.vorlage_termin])
                            for rate in serie.ausgaben if rate.vorlage_termin in tage)
        else:
            ergebnis.append((name, seriengruppe.gesamtbetrag if seriengruppe else _summe(serie.positionen), tage))
    return ergebnis


def _naechste_tage(tage: list[date], banktag: date) -> tuple[int, list[date]]:
    i = bisect_left(tage, banktag)
    fenster = min(ausgabe_abgleich.FENSTER_NACH, VORLAGE_FENSTER_TAGE)
    abstaende = {t: abs(delta) for t in tage[max(0, i - 1):i + 1] if -(ausgabe_abgleich.FENSTER_VOR) <=
                 (delta := (banktag - t).days) <= fenster}
    if not abstaende:
        return 0, []
    abstand = min(abstaende.values())
    return abstand, [t for t, tage in abstaende.items() if tage == abstand]


def _bankvorschlaege(db: Session, v: KostenVorlage, g: AusgabeGruppe | None, konto: Bankkonto,
                    teile: list[KostenVorlage], heute: date, termine_daten: list[dict]) -> None:
    individuell = v.turnus == "individuell"
    if not termine_daten or (not individuell and v.erster_termin > heute):
        return
    ab = date.fromordinal(max(1, v.erster_termin.toordinal() - ausgabe_abgleich.FENSTER_VOR))
    q = select(BankUmsatz).where(BankUmsatz.bankkonto_id == konto.id, BankUmsatz.waehrung == "EUR",
                                BankUmsatz.betrag < 0, BankUmsatz.buchungstag.between(ab, heute))
    if konto.abgeglichen_bis:
        q = q.where(BankUmsatz.buchungstag > konto.abgeglichen_bis)
    umsaetze = list(db.scalars(q.order_by(BankUmsatz.buchungstag, BankUmsatz.id)))
    if not umsaetze:
        return

    ausgaben_termin = defaultdict(list)
    gruppentermine = {e["ausgabe_gruppe_id"]: e["termin"] for e in termine_daten if e["ausgabe_gruppe_id"]}
    ausgabe_ids = {e["ausgabe_id"] for e in termine_daten if e["ausgabe_id"]}
    if gruppentermine or ausgabe_ids:
        for a in db.scalars(select(Ausgabe).where(or_(Ausgabe.id.in_(ausgabe_ids), Ausgabe.gruppe_id.in_(gruppentermine)))
                            .options(selectinload(Ausgabe.positionen)).order_by(Ausgabe.id)):
            ausgaben_termin[gruppentermine.get(a.gruppe_id, a.vorlage_termin)].append(a)
            ausgabe_ids.add(a.id)
    historie_ausgabe, historie_umsatz = defaultdict(list), defaultdict(list)
    for z in db.scalars(select(BankZuordnung).where(or_(
        BankZuordnung.ausgabe_id.in_(ausgabe_ids),
        BankZuordnung.bankumsatz_id.in_(select(BankUmsatz.id).where(
            BankUmsatz.bankkonto_id == konto.id, BankUmsatz.buchungstag.between(ab, heute),
        )),
    )).order_by(BankZuordnung.id)):
        historie_ausgabe[z.ausgabe_id].append(z)
        historie_umsatz[z.bankumsatz_id].append(z)

    # Alle Termine begrenzen die Überlappung, auch bereits bezahlte und der nächste geplante Termin.
    # Dadurch wird die Zahlung eines erfassten Monats nicht dem folgenden offenen Monat angeboten.
    by_tag = {e["termin"]: e for e in termine_daten}
    tage = list(by_tag)
    andere = _andere_serien(db, v, g, konto, heute)
    anzahl_je_umsatz: defaultdict[int, int] = defaultdict(int)
    for u in umsaetze:
        umsatzhistorie = historie_umsatz[u.id]
        rest = abs(u.betrag) - sum(z.betrag for z in umsatzhistorie if z.status == "bestaetigt")
        if rest <= 0:
            continue
        if individuell:
            nach = bisect_left(tage, u.buchungstag.toordinal() - ausgabe_abgleich.FENSTER_NACH, key=date.toordinal)
            vor = bisect_left(tage, u.buchungstag.toordinal() + ausgabe_abgleich.FENSTER_VOR + 1, key=date.toordinal)
            naechste = tage[nach:vor]
        else:
            _, naechste = _naechste_tage(tage, u.buchungstag)
        for t in naechste:
            abstand = abs((u.buchungstag - t).days)
            e = by_tag[t]
            if individuell:
                if not e["offen"]:
                    continue
            elif not e["faellig"] or e["status"] not in {"nicht_erfasst", "offen"}:
                continue
            ausgaben = ausgaben_termin[t]
            if any(not _konto_passt(konto, {a.einheit_id} if a.einheit_id is not None else set(), a.immobilie_id)
                   for a in ausgaben):
                continue
            historie = [z for a in ausgaben for z in historie_ausgabe[a.id]]
            aktiv = [z for z in historie if z.status == "bestaetigt"]
            if any(z.bankumsatz_id == u.id for z in aktiv):
                continue
            offen = e["offen"] if individuell else e["betrag"] - sum(z.betrag for z in aktiv)
            if rest > offen or (not individuell and offen != rest):
                continue
            # Eine manuell bezahlt markierte Teilausgabe muss zuerst einzeln geprüft werden.
            if any(a.bezahlt_am and not any(z.ausgabe_id == a.id and z.ausgabe_bezahlt_gesetzt for z in aktiv)
                   for a in ausgaben if _summe(a.positionen) > 0):
                continue
            kopf = ausgaben[0] if ausgaben else v
            lieferant = v.lieferant if individuell else kopf.lieferant or (g.bezeichnung if g else v.bezeichnung)
            rechnungsnummer = ausgaben[0].rechnungsnummer if ausgaben else None
            if individuell:
                rechnungsnummer = v.grundsteuerbescheid.referenz or rechnungsnummer
            gruende = ausgabe_abgleich.gruende(offen, lieferant, rechnungsnummer, u, rest)
            if gruende:
                anzahl_je_umsatz[u.id] += 1
                if individuell and rest < offen:
                    gruende.append("Teilzahlung auf die offene Rate")
                weitere_serie = any(
                    betrag == rest and ausgabe_abgleich.gruende(betrag, name, None, u, rest)
                    and any(tag <= heute for tag in _naechste_tage(andere_tage, u.buchungstag)[1])
                    for name, betrag, andere_tage in andere
                )
                if weitere_serie:
                    gruende.append("Umsatz passt auch zu einer anderen Serie auf diesem Konto")
                e["bankvorschlaege"].append(dict(
                    umsatz_id=u.id, buchungstag=u.buchungstag, betrag=abs(u.betrag), rest=rest, gegenpartei=u.gegenpartei,
                    verwendungszweck=(u.verwendungszweck or "")[:120] or None,
                    gruende=gruende + [f"Terminabstand: {abstand} Tage"],
                    eindeutig=(individuell or len(naechste) == 1) and not weitere_serie, vorschlag_hash=_snapshot(
                        teile, ausgaben, historie, konto, u, umsatzhistorie, t, offen,
                    ),
                ))
    for e in termine_daten:
        kandidaten = e["bankvorschlaege"]
        if individuell:
            for treffer in kandidaten:
                if anzahl_je_umsatz[treffer["umsatz_id"]] > 1:
                    treffer["eindeutig"] = False
                    treffer["gruende"].append("Umsatz passt auch zu einer anderen Rate dieses Bescheids")
        # Auch eine neu hinzugekommene Alternative macht eine alte Auswahl ungültig.
        stand = json.dumps([(t["vorschlag_hash"], t["eindeutig"]) for t in kandidaten])
        for treffer in kandidaten:
            treffer["eindeutig"] = treffer["eindeutig"] and len(kandidaten) == 1
            treffer["vorschlag_hash"] = hashlib.sha256((treffer["vorschlag_hash"] + stand).encode()).hexdigest()


def bankstand_sperren(db: Session, v: KostenVorlage, g: AusgabeGruppe | None, zahlungen: list) -> None:
    konto_id = g.bankkonto_id if g else v.bankkonto_id
    if konto_id is not None and zahlungen:
        list(db.scalars(select(BankUmsatz).where(
            BankUmsatz.bankkonto_id == konto_id, BankUmsatz.id.in_({z.umsatz_id for z in zahlungen}),
        ).order_by(BankUmsatz.id).with_for_update()))
        db.get(Bankkonto, konto_id, with_for_update=True)


def zahlungen_pruefen(daten: dict[date, dict], zahlungen: list) -> dict[date, dict]:
    ergebnis = {}
    umsaetze = set()
    for z in zahlungen:
        if z.termin in ergebnis or z.umsatz_id in umsaetze:
            raise HTTPException(422, "Jeden Termin und jeden Umsatz bitte nur einmal auswählen.")
        e = daten.get(z.termin)
        treffer = next((t for t in e["bankvorschlaege"] if t["umsatz_id"] == z.umsatz_id
                        and t["vorschlag_hash"] == z.vorschlag_hash), None) if e else None
        if treffer is None:
            raise HTTPException(409, VORSCHLAG_VERALTET)
        ergebnis[z.termin] = treffer
        umsaetze.add(z.umsatz_id)
    return ergebnis


def zahlungen_buchen(db: Session, v: KostenVorlage, g: AusgabeGruppe | None, zahlungen: dict[date, dict]) -> None:
    for t, treffer in sorted(zahlungen.items()):
        u = db.get(BankUmsatz, treffer["umsatz_id"], with_for_update=True)
        if u is None:
            raise HTTPException(409, VORSCHLAG_VERALTET)
        bankzuordnung.abgleich_pruefen(bankzuordnung.bankkonto(db, u), u)
        if g:
            gruppe = db.scalar(select(AusgabeGruppe).filter_by(vorlage_gruppe_id=g.id, vorlage_termin=t))
            if gruppe is None:
                raise HTTPException(409, VORSCHLAG_VERALTET)
            anteil = BankAnteilIn(ziel="ausgabe", ausgabe_gruppe_id=gruppe.id, betrag=treffer["rest"])
        else:
            ausgabe = db.scalar(select(Ausgabe).filter_by(vorlage_id=v.id, vorlage_termin=t))
            if ausgabe is None:
                raise HTTPException(409, VORSCHLAG_VERALTET)
            anteil = BankAnteilIn(ziel="ausgabe", ausgabe_id=ausgabe.id, betrag=treffer["rest"])
        bankzuordnung.zuordnen(db, u, [anteil])
