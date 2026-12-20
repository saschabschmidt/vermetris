"""Erfasst Jahresbescheide und übernimmt vorhandene Ratenausgaben mit ihrer Historie."""

import json
from datetime import date
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.db import sqlite_schreibsperre
from app.geld import auf_cent
from app.models import Ausgabe, AusgabePosition, Einheit, Grundsteuerbescheid, Immobilie, KostenVorlage
from app.models_extensions import AuditEreignis, BankZuordnung, DarlehensBelastung, Dokument
from app.models_betriebskosten import BetriebskostenFassung
from app.schemas_grundsteuer import GrundsteuerbescheidAenderung, GrundsteuerbescheidAnlage, GrundsteuerbescheidIn
from app.services import ausgabe_abgleich, ausgabe_zahlungen, bankzuordnung, kostenserien
from app.services.audit import protokollieren

KATEGORIE = "grundsteuer"
UEBERNAHME = "Vorhandene Ausgabe einem Grundsteuerbescheid zugeordnet"


def lesen(b: Grundsteuerbescheid) -> dict:
    v = b.vorlage
    return dict(id=v.id, immobilie_id=v.immobilie_id, einheit_id=v.einheit_id, bankkonto_id=v.bankkonto_id,
                jahresbetrag=b.jahresbetrag, leistung_von=b.leistung_von, leistung_bis=b.leistung_bis,
                lieferant=v.lieferant, referenz=b.referenz, dokument_id=b.dokument_id)


def _bezuege_pruefen(db: Session, daten: GrundsteuerbescheidIn, *, sperren: bool) -> None:
    if db.get(Immobilie, daten.immobilie_id, with_for_update=sperren) is None:
        raise HTTPException(422, "Objekt nicht gefunden.")
    if daten.einheit_id is not None:
        einheit = db.get(Einheit, daten.einheit_id)
        if einheit is None or einheit.immobilie_id != daten.immobilie_id:
            raise HTTPException(422, "Die Einheit gehört nicht zu diesem Objekt.")
    if daten.bankkonto_id is not None:
        kostenserien.konto_pruefen(db, daten.bankkonto_id, {daten.einheit_id} if daten.einheit_id else set(),
                                  daten.immobilie_id, sperren=sperren)
    if daten.dokument_id is not None:
        dok = db.get(Dokument, daten.dokument_id, with_for_update=sperren)
        if dok is None or dok.geloescht_am is not None or (dok.objekt_typ, dok.objekt_id) not in {
            ("immobilie", daten.immobilie_id), ("einheit", daten.einheit_id),
        }:
            raise HTTPException(422, "Der Beleg muss zum gewählten Objekt oder zur gewählten Einheit gehören.")


def _belegt(a: Ausgabe, daten: GrundsteuerbescheidIn) -> bool:
    return bool((daten.dokument_id and a.dokument_id == daten.dokument_id)
                or (daten.referenz and (a.rechnungsnummer or "").strip().casefold() == daten.referenz.casefold()))


def _betrag(a: Ausgabe) -> Decimal:
    return sum((p.betrag for p in a.positionen), Decimal("0.00"))


def _altbestand(db: Session, daten: GrundsteuerbescheidIn, *, sperren: bool) -> list[Ausgabe]:
    erster = min(daten.leistung_von, *(r.termin for r in daten.raten))
    letzter = max(daten.leistung_bis, *(r.termin for r in daten.raten))
    fruehestens = date.fromordinal(max(date.min.toordinal(), erster.toordinal() - ausgabe_abgleich.FENSTER_VOR))
    spaetestens = date.fromordinal(min(date.max.toordinal(), letzter.toordinal() + ausgabe_abgleich.FENSTER_NACH))
    belegbezug = []
    if daten.dokument_id is not None:
        belegbezug.append(Ausgabe.dokument_id == daten.dokument_id)
    if daten.referenz:
        belegbezug.append(func.lower(func.trim(Ausgabe.rechnungsnummer)) == daten.referenz.lower())
    zeitbezug: list[ColumnElement[bool]] = [
        Ausgabe.datum.between(erster, letzter),
        (Ausgabe.leistung_von <= letzter) & (Ausgabe.leistung_bis >= erster),
    ]
    if belegbezug:
        zeitbezug.append(and_(or_(Ausgabe.leistung_von.is_(None), Ausgabe.leistung_bis.is_(None)),
                              Ausgabe.datum.between(fruehestens, spaetestens), or_(*belegbezug)))
    q = select(Ausgabe).where(
        Ausgabe.immobilie_id == daten.immobilie_id,
        Ausgabe.einheit_id == daten.einheit_id,
        ~Ausgabe.vorlage.has(KostenVorlage.grundsteuerbescheid.has()),
        Ausgabe.positionen.any(AusgabePosition.kategorie == KATEGORIE),
        or_(*zeitbezug),
    ).options(selectinload(Ausgabe.positionen)).order_by(Ausgabe.datum, Ausgabe.id)
    return list(db.scalars(q.with_for_update(of=Ausgabe) if sperren else q))


def _anlagedaten(db: Session, daten: GrundsteuerbescheidIn, *, sperren: bool = False) -> tuple[dict, dict[int, Ausgabe]]:
    _bezuege_pruefen(db, daten, sperren=sperren)
    bestand = _altbestand(db, daten, sperren=sperren)
    belastungen = set(db.scalars(select(DarlehensBelastung.ausgabe_id).where(
        DarlehensBelastung.ausgabe_id.in_([a.id for a in bestand]),
    )))
    bank_summen = dict(db.execute(select(BankZuordnung.ausgabe_id, func.sum(BankZuordnung.betrag)).where(
        BankZuordnung.ausgabe_id.in_([a.id for a in bestand]), BankZuordnung.status == "bestaetigt",
    ).group_by(BankZuordnung.ausgabe_id)).all())
    verwendbar = {a.id for a in bestand if a.id not in belastungen and all(
        wert is None for wert in (a.gruppe_id, a.vorlage_id, a.erwerb_id, a.darlehen_id, a.massnahme_id, a.skonto)
    ) and len(a.positionen) == 1 and not (
        # Manuell als bezahlt markiert, aber nur teilweise über die Bank ausgeglichen: Widerspruch.
        a.bezahlt_am is not None and 0 < bank_summen.get(a.id, Decimal("0.00")) < _betrag(a)
    )}

    def kandidat(a: Ausgabe, uebernehmbar: bool) -> dict:
        return dict(id=a.id, datum=a.datum, bezeichnung=a.lieferant or f"Ausgabe #{a.id}", betrag=_betrag(a),
                    bezahlt_am=a.bezahlt_am, referenz=a.rechnungsnummer, dokument_id=a.dokument_id,
                    uebernehmbar=uebernehmbar)

    raten = []
    zuordenbar = set()
    for r in sorted(daten.raten, key=lambda r: r.termin):
        alt = []
        for a in bestand:
            gleicher_betrag = _betrag(a) == r.betrag
            if gleicher_betrag or _belegt(a, daten) or (a.datum.year, a.datum.month) == (r.termin.year, r.termin.month):
                passt = gleicher_betrag and a.id in verwendbar
                alt.append(kandidat(a, passt))
                if passt:
                    zuordenbar.add(a.id)
        raten.append(dict(termin=r.termin, betrag=r.betrag, altbestand=alt))
    konflikte = [kandidat(a, False) for a in bestand if a.id not in zuordenbar and (
        _belegt(a, daten) or _betrag(a) == auf_cent(daten.jahresbetrag)
    )]
    return dict(raten=raten, konflikte=konflikte), {a.id: a for a in bestand}


def _doppelt_pruefen(db: Session, daten: GrundsteuerbescheidIn, ausser: int | None = None) -> None:
    q = select(Grundsteuerbescheid).join(KostenVorlage).where(
        KostenVorlage.immobilie_id == daten.immobilie_id, KostenVorlage.einheit_id == daten.einheit_id,
        Grundsteuerbescheid.leistung_von <= daten.leistung_bis, Grundsteuerbescheid.leistung_bis >= daten.leistung_von,
    )
    if ausser is not None:
        q = q.where(Grundsteuerbescheid.vorlage_id != ausser)
    for b in db.scalars(q):
        gleicher_beleg = daten.dokument_id is not None and b.dokument_id == daten.dokument_id
        gleiche_referenz = daten.referenz is not None and (b.referenz or "").casefold() == daten.referenz.casefold()
        ohne_nachweis = daten.referenz is None and daten.dokument_id is None and b.referenz is None and b.dokument_id is None
        if gleicher_beleg or gleiche_referenz or ohne_nachweis:
            raise HTTPException(409, "Für diesen Bezug und Leistungszeitraum gibt es bereits einen entsprechenden Grundsteuerbescheid.")


def vorschau(db: Session, daten: GrundsteuerbescheidIn) -> dict:
    return _anlagedaten(db, daten)[0]


def anlegen(db: Session, daten: GrundsteuerbescheidAnlage) -> Grundsteuerbescheid:
    sqlite_schreibsperre(db)
    if db.get(Immobilie, daten.immobilie_id, with_for_update=True) is None:
        raise HTTPException(422, "Objekt nicht gefunden.")
    v = db.scalar(select(KostenVorlage).filter_by(anlage_id=str(daten.anlage_id)))
    if v is not None:
        b = v.grundsteuerbescheid
        raten = {a.vorlage_termin: _betrag(a) for a in v.ausgaben}
        kopf = daten.model_dump(exclude={"raten", "anlage_id", "auswahl"})
        if b is None or kopf != {k: lesen(b)[k] for k in kopf} or raten != {r.termin: r.betrag for r in daten.raten}:
            raise HTTPException(409, "Diese Anlage-ID wurde bereits für andere Daten verwendet.")
        return b

    plan, bestand = _anlagedaten(db, daten, sperren=True)
    _doppelt_pruefen(db, daten)

    wahl = {r.termin: r.ausgabe_id for r in daten.auswahl}
    ids = {id_ for id_ in wahl.values() if id_ is not None}
    raten = {r["termin"]: r for r in plan["raten"]}
    if len(wahl) != len(daten.auswahl) or len(ids) != sum(id_ is not None for id_ in wahl.values()) or wahl.keys() - raten.keys():
        raise HTTPException(422, "Bitte jede bestehende Ausgabe und jede Fälligkeit höchstens einmal auswählen.")
    if plan["konflikte"]:
        raise HTTPException(409, "Eine vorhandene Grundsteuerausgabe (z. B. ein bereits gebuchter Gesamtbeleg) lässt sich nicht als einzelne Rate übernehmen. Bitte den Altbeleg prüfen.")
    for t, r in raten.items():
        id_ = wahl.get(t)
        if id_ is not None and not any(a["id"] == id_ and a["uebernehmbar"] for a in r["altbestand"]):
            raise HTTPException(409, "Die gewählte Ausgabe passt nicht mehr zu dieser Rate.")
        if t not in wahl and any(a["id"] not in ids for a in r["altbestand"]):
            raise HTTPException(409, "Bitte die vorhandenen Grundsteuerausgaben prüfen und die Übernahme oder Neuanlage bestätigen.")
    if any(_belegt(a, daten) for id_, a in bestand.items() if id_ not in ids):
        raise HTTPException(409, "Bitte alle mit Bescheidreferenz oder Beleg übereinstimmenden Ausgaben einer Rate zuordnen.")

    v = KostenVorlage(
        anlage_id=str(daten.anlage_id), bezeichnung=f"Grundsteuer · {daten.leistung_von.year}", turnus="individuell",
        immobilie_id=daten.immobilie_id, einheit_id=daten.einheit_id, bankkonto_id=daten.bankkonto_id,
        lieferant=daten.lieferant, erster_termin=min(raten), letzter_termin=max(raten),
    )
    b = Grundsteuerbescheid(vorlage=v, jahresbetrag=auf_cent(daten.jahresbetrag), leistung_von=daten.leistung_von,
                           leistung_bis=daten.leistung_bis, referenz=daten.referenz, dokument_id=daten.dokument_id)
    db.add(b)
    db.flush()
    for t, r in raten.items():
        id_ = wahl.get(t)
        if id_ is not None:
            a = bestand[id_]
            protokollieren(db, a, "korrigiert", UEBERNAHME,
                           {"grundsteuerbescheid_id": v.id, "faelligkeit": t.isoformat(),
                            "leistung_von": b.leistung_von.isoformat(), "leistung_bis": b.leistung_bis.isoformat()})
        else:
            a = Ausgabe(datum=t, immobilie_id=v.immobilie_id, einheit_id=v.einheit_id, lieferant=v.lieferant,
                        rechnungsnummer=b.referenz, positionen=[
                            AusgabePosition(kategorie=KATEGORIE, betrag=auf_cent(r["betrag"]), umlagefaehig=True),
                        ])
            db.add(a)
        a.vorlage, a.vorlage_termin = v, t
        a.leistung_von, a.leistung_bis = b.leistung_von, b.leistung_bis
        if a.dokument_id is None:
            a.dokument_id = b.dokument_id
        if id_ is not None:
            bankzuordnung.serienzahlung_setzen(db, a)
    db.flush()
    return b


def _in_betriebskosten(db: Session, bescheid_id: int) -> bool:
    """Gespeicherte Betriebskostenabrechnungen halten Jahresbetrag, Zeitraum und Beleg des Bescheids fest."""
    for berechnung in db.scalars(select(BetriebskostenFassung.berechnung).where(BetriebskostenFassung.berechnung.is_not(None))):
        positionen = ((berechnung or {}).get("eingabe") or {}).get("positionen") or []
        if any(p.get("grundsteuerbescheid_id") == bescheid_id for p in positionen):
            return True
    return False


def _bankbezahlt(db: Session, a: Ausgabe) -> bool:
    return db.scalar(select(BankZuordnung.id).where(
        BankZuordnung.ausgabe_id == a.id, BankZuordnung.status == "bestaetigt",
    ).limit(1)) is not None


def _uebernommen(db: Session, a: Ausgabe, bescheid_id: int) -> bool:
    """War die Ausgabe schon vor dem Bescheid erfasst und wurde nur als Rate übernommen?"""
    for nachher in db.scalars(select(AuditEreignis.nachher_json).where(
        AuditEreignis.quelle == "ausgaben", AuditEreignis.quelle_id == a.id, AuditEreignis.begruendung == UEBERNAHME,
    )):
        if json.loads(nachher or "{}").get("grundsteuerbescheid_id") == bescheid_id:
            return True
    return False


def _rate_entfernen(db: Session, a: Ausgabe, bescheid_id: int) -> None:
    """Neu angelegte Raten entfallen, übernommene Altbelege bleiben als einfache Ausgabe bestehen."""
    if _bankbezahlt(db, a):
        raise HTTPException(409, f"Die Rate zum {a.vorlage_termin:%d.%m.%Y} ist einem Bankumsatz zugeordnet. "
                                 "Bitte unter „Bankumsätze“ zuerst die Zuordnung stornieren.")
    if _uebernommen(db, a, bescheid_id):
        protokollieren(db, a, "korrigiert", "Zuordnung zum Grundsteuerbescheid aufgehoben",
                       {"grundsteuerbescheid_id": bescheid_id, "faelligkeit": a.vorlage_termin.isoformat()})
        a.vorlage, a.vorlage_termin = None, None
        return
    if a.bezahlt_am is not None:
        raise HTTPException(409, f"Die Rate zum {a.vorlage_termin:%d.%m.%Y} ist bereits bezahlt und kann nicht entfernt werden.")
    from app.api.ausgaben import _loeschen
    a.vorlage, a.vorlage_termin = None, None
    _loeschen(db, a)


def _vorlage_sperren(db: Session, b: Grundsteuerbescheid) -> KostenVorlage:
    """Kostenvorlage des Bescheids gesperrt laden; sie ist zugleich sein Primärschlüssel und fehlt daher nie."""
    v = db.get(KostenVorlage, b.vorlage_id, with_for_update=True)
    if v is None:
        raise ValueError(f"Kostenvorlage {b.vorlage_id} fehlt")
    return v


def loeschen(db: Session, b: Grundsteuerbescheid) -> None:
    sqlite_schreibsperre(db)
    v = _vorlage_sperren(db, b)
    if _in_betriebskosten(db, v.id):
        raise HTTPException(409, "Der Grundsteuerbescheid wird in einer gespeicherten Betriebskostenabrechnung verwendet.")
    for a in list(v.ausgaben):
        _rate_entfernen(db, a, v.id)
    db.flush()
    db.delete(b)
    db.delete(v)
    db.flush()


def aendern(db: Session, b: Grundsteuerbescheid, daten: GrundsteuerbescheidAenderung) -> Grundsteuerbescheid:
    sqlite_schreibsperre(db)
    v = _vorlage_sperren(db, b)
    if (daten.immobilie_id, daten.einheit_id) != (v.immobilie_id, v.einheit_id):
        raise HTTPException(422, "Objekt und Kostenbezug lassen sich nicht ändern. Bitte den Bescheid löschen und neu erfassen.")
    _bezuege_pruefen(db, daten, sperren=True)
    _doppelt_pruefen(db, daten, ausser=v.id)
    alt = dict(jahresbetrag=b.jahresbetrag, leistung_von=b.leistung_von, leistung_bis=b.leistung_bis,
               dokument_id=b.dokument_id, referenz=b.referenz, lieferant=v.lieferant)
    neu_kopf = dict(jahresbetrag=auf_cent(daten.jahresbetrag), leistung_von=daten.leistung_von,
                    leistung_bis=daten.leistung_bis, dokument_id=daten.dokument_id)
    if any(alt[k] != w for k, w in neu_kopf.items()) and _in_betriebskosten(db, v.id):
        raise HTTPException(409, "Der Grundsteuerbescheid wird in einer gespeicherten Betriebskostenabrechnung verwendet. "
                                 "Jahresbetrag, Leistungszeitraum und Beleg bleiben deshalb unverändert.")

    bestehend = {a.id: a for a in v.ausgaben}
    if any(r.ausgabe_id is not None and r.ausgabe_id not in bestehend for r in daten.raten):
        raise HTTPException(422, "Eine Rate gehört nicht zu diesem Grundsteuerbescheid.")
    behalten = {r.ausgabe_id for r in daten.raten}
    for id_, a in bestehend.items():
        if id_ not in behalten:
            _rate_entfernen(db, a, v.id)
    db.flush()

    b.jahresbetrag, b.leistung_von, b.leistung_bis = neu_kopf["jahresbetrag"], daten.leistung_von, daten.leistung_bis
    b.referenz, b.dokument_id = daten.referenz, daten.dokument_id
    termine = [r.termin for r in daten.raten]
    v.lieferant, v.bankkonto_id = daten.lieferant, daten.bankkonto_id
    v.bezeichnung = f"Grundsteuer · {daten.leistung_von.year}"
    v.erster_termin, v.letzter_termin = min(termine), max(termine)

    for r in daten.raten:
        betrag = auf_cent(r.betrag)
        if r.ausgabe_id is None:
            a = Ausgabe(datum=r.termin, immobilie_id=v.immobilie_id, einheit_id=v.einheit_id, lieferant=v.lieferant,
                        rechnungsnummer=b.referenz, dokument_id=b.dokument_id, positionen=[
                            AusgabePosition(kategorie=KATEGORIE, betrag=betrag, umlagefaehig=True),
                        ])
            db.add(a)
            a.vorlage, a.vorlage_termin = v, r.termin
            a.leistung_von, a.leistung_bis = b.leistung_von, b.leistung_bis
            continue
        a = bestehend[r.ausgabe_id]
        bezahlt = a.bezahlt_am is not None or _bankbezahlt(db, a)
        if _betrag(a) != betrag and (bezahlt or len(a.positionen) != 1):
            raise HTTPException(409, f"Der Betrag der Rate zum {a.vorlage_termin:%d.%m.%Y} lässt sich nicht ändern, "
                                     "weil sie bereits bezahlt ist. Bitte zuerst die Bankzuordnung stornieren.")
        aenderung: dict[str, str | int | None] = {}
        if a.vorlage_termin != r.termin:
            aenderung["faelligkeit"] = r.termin.isoformat()
        if _betrag(a) != betrag:
            aenderung["betrag"] = str(betrag)
        kopf = {"leistung_von": b.leistung_von, "leistung_bis": b.leistung_bis}
        if (a.leistung_von, a.leistung_bis) != (b.leistung_von, b.leistung_bis):
            aenderung.update({k: w.isoformat() for k, w in kopf.items()})
        # Selbst angelegte Raten spiegeln die Bescheiddaten, übernommene Altbelege behalten ihre eigenen Angaben.
        if a.datum == a.vorlage_termin and a.datum != r.termin:
            aenderung["datum"] = r.termin.isoformat()
        if a.lieferant == alt["lieferant"] and a.lieferant != v.lieferant:
            aenderung["lieferant"] = v.lieferant
        if a.rechnungsnummer == alt["referenz"] and a.rechnungsnummer != b.referenz:
            aenderung["rechnungsnummer"] = b.referenz
        if a.dokument_id == alt["dokument_id"] and a.dokument_id != b.dokument_id:
            aenderung["dokument_id"] = b.dokument_id
        if not aenderung:
            continue
        protokollieren(db, a, "korrigiert", "Grundsteuerbescheid korrigiert",
                       {"grundsteuerbescheid_id": v.id, **aenderung})
        a.vorlage_termin = r.termin
        a.leistung_von, a.leistung_bis = b.leistung_von, b.leistung_bis
        if "datum" in aenderung:
            a.datum = r.termin
        if "lieferant" in aenderung:
            a.lieferant = v.lieferant
        if "rechnungsnummer" in aenderung:
            a.rechnungsnummer = b.referenz
        if "dokument_id" in aenderung:
            a.dokument_id = b.dokument_id
        if "betrag" in aenderung:
            a.positionen[0].betrag = betrag
        bankzuordnung.serienzahlung_setzen(db, a)
    db.flush()
    db.refresh(v)
    return b


def detail(db: Session, b: Grundsteuerbescheid, heute: date) -> dict:
    # Die Bescheidansicht zeigt auch zukünftige Raten. Die laufende Serienvorschau bleibt begrenzt.
    v = b.vorlage
    raten = kostenserien.vorschau(db, v, None, heute, alle_termine=True)["termine"]
    bank = ausgabe_zahlungen.bankanteile(db, [r["ausgabe_id"] for r in raten])
    for r in raten:
        r["bankzahlungen"] = [
            {"umsatz_id": z.bankumsatz_id, "buchungstag": tag, "betrag": z.betrag}
            for z, tag in bank[r["ausgabe_id"]]
        ]
    return {**lesen(b), "raten": raten}
