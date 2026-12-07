"""Erfasst Jahresbescheide und übernimmt vorhandene Ratenausgaben mit ihrer Historie."""

from datetime import date
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.db import sqlite_schreibsperre
from app.geld import auf_cent
from app.models import Ausgabe, AusgabePosition, Einheit, Grundsteuerbescheid, Immobilie, KostenVorlage
from app.models_extensions import BankZuordnung, DarlehensBelastung, Dokument
from app.schemas_grundsteuer import GrundsteuerbescheidAnlage, GrundsteuerbescheidIn
from app.services import ausgabe_abgleich, ausgabe_zahlungen, bankzuordnung, kostenserien
from app.services.audit import protokollieren

KATEGORIE = "grundsteuer"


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
    zeitbezug = [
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
    for b in db.scalars(select(Grundsteuerbescheid).join(KostenVorlage).where(
        KostenVorlage.immobilie_id == daten.immobilie_id, KostenVorlage.einheit_id == daten.einheit_id,
        Grundsteuerbescheid.leistung_von <= daten.leistung_bis, Grundsteuerbescheid.leistung_bis >= daten.leistung_von,
    )):
        gleicher_beleg = daten.dokument_id is not None and b.dokument_id == daten.dokument_id
        gleiche_referenz = daten.referenz is not None and (b.referenz or "").casefold() == daten.referenz.casefold()
        ohne_nachweis = daten.referenz is None and daten.dokument_id is None and b.referenz is None and b.dokument_id is None
        if gleicher_beleg or gleiche_referenz or ohne_nachweis:
            raise HTTPException(409, "Für diesen Bezug und Leistungszeitraum gibt es bereits einen entsprechenden Grundsteuerbescheid.")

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
            protokollieren(db, a, "korrigiert", "Vorhandene Ausgabe einem Grundsteuerbescheid zugeordnet",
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
