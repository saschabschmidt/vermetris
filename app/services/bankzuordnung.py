"""Bankumsatzimport: Bankumsätze bestätigt zuordnen und Zuordnungen stornieren.

Regeln:
- Nur bestätigte Zuordnungen erzeugen Mietzahlungen, Kautionsbewegungen oder Ausgaben.
- Betragserhaltung: Die Summe der bestätigten Anteile ist höchstens der Betrag des Umsatzes;
  das Vorzeichen muss zum Ziel passen. Ein Rest bleibt offen sichtbar.
- Eine Bankzeile darf auf mehrere Ziele aufgeteilt werden (z. B. Miete und Kaution).
- Alles in einer Transaktion: keine halb gebuchte Mietzahlung.
- Darlehensraten werden nur festgehalten, ohne erfundene Aufteilung in Zins und Tilgung.
- Korrektur nur per Storno mit Grund; erzeugte Zahlungen und Ausgaben werden mit Audit-Snapshot entfernt.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from fractions import Fraction
from typing import Optional
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import zeitbasis
from app.geld import auf_cent
from app.models import Ausgabe, AusgabeGruppe, Darlehen, Einheit, Kautionsbewegung, Mietrueckzahlung, Mietvertrag, Ruecklage, RuecklageBewegung, Zahlung
from app.models_extensions import Bankkonto, BankUmsatz, BankZuordnung
from app.models_tilgungsersatz import Tilgungsersatz, TilgungsersatzZahlung
from app.services import ausgabengruppen, betriebskosten, eigentum, mietkonto, mietrueckzahlungen, skonto as skonto_service
from app.services.audit import protokollieren
from app.services.q5.regeln import cent, verteilen

NULL = Decimal("0.00")
B7_ZIELE = {"nk_nachzahlung": "nachzahlung", "nk_erstattung": "erstattung", "nk_ruecklastschrift": "ruecklastschrift"}
EINGANG = {"mietzahlung", "kaution", "mieter_sonstiges", "nk_nachzahlung", "darlehen_auszahlung", "kapitalertrag"}
AUSGANG = {"mietrueckzahlung", "kaution_rueckzahlung", "ausgabe", "darlehensrate", "ruecklastschrift", "nk_erstattung", "nk_ruecklastschrift", "bankentgelt"}
# erwerb: Ausgang = Zahlung, Eingang = Erstattung; tilgungsersatz: Ausgang = Beitrag, Eingang = Erstattung oder Auszahlung
BEIDE = {"umbuchung", "privat", "sonstiges", "erwerb", "ruecklage", "tilgungsersatz"}
ZIEL_TEXT = {
    "mietrueckzahlung": "Rückzahlung an Mieter",
    "nk_nachzahlung": "Betriebskostennachzahlung", "nk_erstattung": "Betriebskostenerstattung",
    "nk_ruecklastschrift": "Rücklastschrift einer Betriebskostennachzahlung",
    "mietzahlung": "Mietzahlung", "kaution": "Kaution (Eingang)", "mieter_sonstiges": "sonstige Zahlung des Mieters",
    "kaution_rueckzahlung": "Kautionsrückzahlung", "ausgabe": "Ausgabe", "darlehensrate": "Darlehensrate",
    "umbuchung": "Umbuchung zwischen eigenen Konten", "privat": "privat", "sonstiges": "sonstiges",
    "ruecklastschrift": "Rücklastschrift", "zurueckgebucht": "durch Rücklastschrift zurückgebucht",
    "erwerb": "Kauf / Erwerbsnebenkosten", "darlehen_auszahlung": "Darlehensauszahlung",
    "bankentgelt": "Bankentgelt", "kapitalertrag": "Kapitalertrag – nicht Anlage V",
    "ruecklage": "Rücklage", "tilgungsersatz": "Tilgungsersatz",
}


def aktive(u: BankUmsatz, db: Session) -> list[BankZuordnung]:
    return (db.query(BankZuordnung).filter(BankZuordnung.bankumsatz_id == u.id, BankZuordnung.status == "bestaetigt")
            .order_by(BankZuordnung.id).all())


def zugeordnet(u: BankUmsatz, db: Session) -> Decimal:
    return sum((auf_cent(z.betrag) for z in aktive(u, db)), NULL)


def status_setzen(u: BankUmsatz, db: Session, *, protokoll: bool = False) -> None:
    summe = zugeordnet(u, db)
    status = "offen" if summe == 0 else "zugeordnet" if summe >= abs(auf_cent(u.betrag)) else "teilweise"
    if protokoll and u.status != status:
        protokollieren(db, u, "geaendert", "Bankstatus nach Änderung einer Mietrückzahlung.", {"status": status})
    u.status = status


def _vertrag(db: Session, vertrag_id: Optional[int], ziel: str) -> Mietvertrag:
    if vertrag_id is None:
        raise HTTPException(status_code=422, detail=f"{ZIEL_TEXT[ziel]}: bitte den Mietvertrag wählen.")
    v = db.get(Mietvertrag, vertrag_id)
    if v is None:
        raise HTTPException(status_code=422, detail="Mietvertrag nicht gefunden.")
    return v


def _kautionsanteil(db: Session, a, v: Mietvertrag):
    """Kautionsanteil zur Bankzuordnung: gemeinsame Logik in app/services/kaution.py."""
    from app.services import kaution as kaution_service

    return kaution_service.anteil_fuer_zahlung(db, v, getattr(a, "kautionsanteil_id", None))


def _ausgabe_summe(a: Ausgabe) -> Decimal:
    return sum((auf_cent(p.betrag) for p in a.positionen), NULL)


BANKENTGELT_ARTEN = {"kontofuehrung", "sollzinsen", "sonstiges_entgelt"}
BANKENTGELT_KATEGORIE = {"kontofuehrung": "kontofuehrung", "sollzinsen": "schuldzinsen", "sonstiges_entgelt": "sonstiges"}


def bank_summe_nebenkosten(db: Session, nebenkosten_id: int) -> Decimal:
    """Summe der aktiven Bankzuordnungen einer Nebenkostenposition: Ausgang (Zahlung) minus Eingang (Erstattung)."""
    q = (db.query(BankZuordnung, BankUmsatz.betrag).join(BankUmsatz, BankZuordnung.bankumsatz_id == BankUmsatz.id)
         .filter(BankZuordnung.erwerb_nebenkosten_id == nebenkosten_id, BankZuordnung.status == "bestaetigt"))
    return sum((auf_cent(z.betrag) * (1 if auf_cent(umsatz_betrag) < 0 else -1) for z, umsatz_betrag in q), NULL)


def bank_summe_kaufpreis(db: Session, erwerb_id: int) -> Decimal:
    """Summe der aktiven Bankzuordnungen zum Kaufpreis eines Erwerbs (nur Ausgänge)."""
    q = (db.query(BankZuordnung, BankUmsatz.betrag).join(BankUmsatz, BankZuordnung.bankumsatz_id == BankUmsatz.id)
         .filter(BankZuordnung.erwerb_id == erwerb_id, BankZuordnung.erwerb_nebenkosten_id.is_(None),
                 BankZuordnung.status == "bestaetigt"))
    return sum((auf_cent(z.betrag) * (1 if auf_cent(umsatz_betrag) < 0 else -1) for z, umsatz_betrag in q), NULL)


def bank_zuordnungen_nebenkosten(db: Session, nebenkosten_id: int) -> list[dict]:
    q = (db.query(BankZuordnung, BankUmsatz).join(BankUmsatz, BankZuordnung.bankumsatz_id == BankUmsatz.id)
         .filter(BankZuordnung.erwerb_nebenkosten_id == nebenkosten_id, BankZuordnung.status == "bestaetigt")
         .order_by(BankUmsatz.buchungstag, BankZuordnung.id))
    return [{"datum": u.buchungstag, "betrag": float(auf_cent(z.betrag) * (1 if auf_cent(u.betrag) < 0 else -1)),
             "bankumsatz_id": u.id} for z, u in q]


def bank_zuordnungen_kaufpreis(db: Session, erwerb_id: int) -> list[dict]:
    q = (db.query(BankZuordnung, BankUmsatz).join(BankUmsatz, BankZuordnung.bankumsatz_id == BankUmsatz.id)
         .filter(BankZuordnung.erwerb_id == erwerb_id, BankZuordnung.erwerb_nebenkosten_id.is_(None),
                 BankZuordnung.status == "bestaetigt")
         .order_by(BankUmsatz.buchungstag, BankZuordnung.id))
    return [{"datum": u.buchungstag, "betrag": float(auf_cent(z.betrag) * (1 if auf_cent(u.betrag) < 0 else -1)),
             "bankumsatz_id": u.id} for z, u in q]


def bank_summe_auszahlungen(db: Session, darlehen_id: int) -> Decimal:
    """Summe der aktiven Darlehensauszahlungen laut Bank (Ziel "darlehen_auszahlung")."""
    q = (db.query(BankZuordnung, BankUmsatz.betrag).join(BankUmsatz, BankZuordnung.bankumsatz_id == BankUmsatz.id)
         .filter(BankZuordnung.ziel == "darlehen_auszahlung", BankZuordnung.darlehen_id == darlehen_id,
                 BankZuordnung.status == "bestaetigt"))
    return sum((auf_cent(z.betrag) for z, _ in q), NULL)


def bank_zuordnungen_auszahlungen(db: Session, darlehen_id: int) -> list[dict]:
    q = (db.query(BankZuordnung, BankUmsatz).join(BankUmsatz, BankZuordnung.bankumsatz_id == BankUmsatz.id)
         .filter(BankZuordnung.ziel == "darlehen_auszahlung", BankZuordnung.darlehen_id == darlehen_id,
                 BankZuordnung.status == "bestaetigt")
         .order_by(BankUmsatz.buchungstag, BankZuordnung.id))
    return [{"datum": u.buchungstag, "betrag": float(auf_cent(z.betrag)), "bankumsatz_id": u.id} for z, u in q]


def _erwerb_position_bezahlt_setzen(db: Session, p, anteil: Decimal, u: BankUmsatz, z: "BankZuordnung") -> None:
    """Deckt die Bank die Position vollständig: bezahlt_am auf den Buchungstag des letzten Umsatzes setzen."""
    if p.bezahlt_am is not None or p.betrag is None:
        return
    # Summe inklusive des neuen Anteils (z ist noch nicht bestätigt in der Abfrage, daher + anteil)
    summe = bank_summe_nebenkosten(db, p.id) + anteil * (1 if auf_cent(u.betrag) < 0 else -1)
    if summe >= auf_cent(p.betrag):
        letzter = (db.query(BankUmsatz.buchungstag).join(BankZuordnung, BankZuordnung.bankumsatz_id == BankUmsatz.id)
                   .filter(BankZuordnung.erwerb_nebenkosten_id == p.id, BankZuordnung.status == "bestaetigt")
                   .order_by(BankUmsatz.buchungstag.desc(), BankUmsatz.id.desc()).first())
        p.bezahlt_am = letzter[0] if letzter else u.buchungstag
        z.erwerb_bezahlt_gesetzt = True
        protokollieren(db, p, "korrigiert", f"bezahlt am {p.bezahlt_am:%d.%m.%Y} durch Bankumsatz gesetzt",
                       {"bezahlt_am": p.bezahlt_am.isoformat(), "bankumsatz_id": u.id})


def _gruppe_zuordnen(db: Session, u: BankUmsatz, gruppe_id: int, prototyp: BankZuordnung) -> list[BankZuordnung]:
    gruppe = ausgabengruppen.gruppe(db, gruppe_id, sperren=True)
    db.flush()
    bisher = ausgabengruppen.bankanteile(db, gruppe.id)
    offen = {a.einheit_id: cent(_ausgabe_summe(a) - bisher.get(a.id, NULL)) for a in gruppe.ausgaben}
    rest = sum(offen.values())
    if cent(prototyp.betrag) > rest or any(betrag < 0 for betrag in offen.values()):
        raise HTTPException(422, "Der Ausgabengruppe ist dann mehr Geld zugeordnet, als noch offen ist.")
    cent_teile = verteilen(cent(prototyp.betrag), {eid: Fraction(betrag, rest) for eid, betrag in offen.items() if betrag})
    buchung = uuid4().hex
    anteile = []
    for a in gruppe.ausgaben:
        if not (cent_anteil := cent_teile.get(a.einheit_id)):
            continue
        z = BankZuordnung(
            bankumsatz_id=u.id, ausgabe_id=a.id, gruppenbuchung=buchung, ziel="ausgabe",
            betrag=Decimal(cent_anteil).scaleb(-2), notiz=prototyp.notiz,
            status="bestaetigt", erstellt_am=prototyp.erstellt_am, ausgabe_erstellt=False,
            ausgabe_bezahlt_gesetzt=a.bezahlt_am is None,
        )
        if z.ausgabe_bezahlt_gesetzt:
            a.bezahlt_am = u.buchungstag
        db.add(z)
        anteile.append(z)
    return anteile


def _darlehensgruppe_zuordnen(db: Session, u: BankUmsatz, a, anteil: Decimal, prototyp: BankZuordnung,
                              text: str) -> list[BankZuordnung]:
    """Rate eines Gruppendarlehens: je Teildarlehen eine Zuordnung und Ist-Rate mit gemeinsamer Gruppenbuchung."""
    from app.models_extensions import DarlehensZahlung
    from app.services import darlehensgruppen

    if u.waehrung != "EUR":
        raise HTTPException(422, "Eine Gruppenrate braucht einen Umsatz in EUR.")
    gruppe = darlehensgruppen.lesen(db, a.darlehensgruppe_id, sperren=True)
    aufteilung = darlehensgruppen.rate_aufteilen(gruppe, anteil, u.buchungstag, a.ratenmonat)
    buchung = uuid4().hex
    neu = []
    for darlehen_id, teil in aufteilung.teile.items():
        z = BankZuordnung(
            bankumsatz_id=u.id, ziel="darlehensrate", darlehen_id=darlehen_id, darlehensgruppe_id=gruppe.id,
            gruppenbuchung=buchung, betrag=teil,
            notiz=prototyp.notiz, status="bestaetigt", erstellt_am=prototyp.erstellt_am,
            ausgabe_erstellt=False, ausgabe_bezahlt_gesetzt=False,
        )
        db.add(z)
        db.flush()
        notiz = f"Bankumsatz: {text}" if text else ""
        notiz = f"{notiz} · Anteil aus Darlehensgruppe „{gruppe.bezeichnung}“" if notiz else f"Anteil aus Darlehensgruppe „{gruppe.bezeichnung}“"
        db.add(DarlehensZahlung(darlehen_id=darlehen_id, datum=u.buchungstag, ratenmonat=a.ratenmonat, betrag=teil, quelle="bank",
                                bank_zuordnung_id=z.id, notiz=notiz[:2000], erstellt_am=prototyp.erstellt_am))
        neu.append(z)
    return neu


def bankkonto(db: Session, u: BankUmsatz, *, sperren: bool = False) -> Bankkonto:
    """Bankkonto des Umsatzes; der Fremdschlüssel verhindert ein fehlendes Konto."""
    konto = db.get(Bankkonto, u.bankkonto_id, with_for_update=sperren)
    if konto is None:
        raise ValueError(f"Bankkonto {u.bankkonto_id} fehlt")
    return konto


def _umsatz(db: Session, umsatz_id: int) -> BankUmsatz:
    """Bankumsatz einer Zuordnung; der Fremdschlüssel verhindert einen fehlenden Umsatz."""
    u = db.get(BankUmsatz, umsatz_id)
    if u is None:
        raise ValueError(f"Bankumsatz {umsatz_id} fehlt")
    return u


def entgelt_hinweise(db: Session, konto: Bankkonto, einheiten: list[Einheit], tag: date) -> list[str]:
    if not konto.inhaber or not einheiten:
        return []
    passend = eigentum.einheiten_mit_eigentum_am(db, [e.id for e in einheiten], [i.id for i in konto.inhaber], tag)
    return [
        f"Einheit {e.bezeichnung or e.typ} gehört nicht den Kontoinhabern – bitte prüfen."
        for e in einheiten if e.id not in passend
    ]


def _bankentgelt_zuordnen(db: Session, u: BankUmsatz, a, anteil: Decimal, prototyp: BankZuordnung) -> list[BankZuordnung]:
    """Bezahlte Einzel- oder Gruppenausgabe anhand der gewählten Einheiten anlegen."""
    from app.api.ausgaben import _positionen, _pruefen
    from app.api.ausgabengruppen import AusgabengruppeIn, GruppenTeilIn
    from app.schemas import AusgabePositionIn

    konto = bankkonto(db, u, sperren=True)
    ids = a.einheit_ids or [e.id for e in konto.einheiten]
    if not ids:
        raise HTTPException(422, "Bankentgelt: bitte Einheit(en) wählen oder am Konto hinterlegen.")
    einheiten = ausgabengruppen.einheiten(db, ids)
    kategorie = BANKENTGELT_KATEGORIE[a.bankentgelt_art]
    felder = dict(
        datum=u.buchungstag, bezahlt_am=u.buchungstag, lieferant=konto.bank or u.gegenpartei or None,
        beschreibung=u.verwendungszweck or {
            "kontofuehrung": "Kontoführung", "sollzinsen": "Sollzinsen", "sonstiges_entgelt": "Sonstiges Bankentgelt",
        }[a.bankentgelt_art],
    )
    buchung = None
    if len(einheiten) == 1:
        einheit, = einheiten.values()
        ausgabe = Ausgabe(immobilie_id=einheit.immobilie_id, einheit_id=einheit.id, **felder)
        _pruefen(db, ausgabe)
        ausgabe.positionen = _positionen(db, [AusgabePositionIn(kategorie=kategorie, betrag=anteil)])
        db.add(ausgabe)
        ausgaben = [ausgabe]
    else:
        gruppe = AusgabeGruppe(ist_vorlage=False, erstellt_am=prototyp.erstellt_am)
        payload = AusgabengruppeIn(
            bezeichnung=f"Bankentgelt {a.bankentgelt_art} · {u.buchungstag:%d.%m.%Y}",
            gesamtbetrag=anteil, grundlage=konto.entgelt_grundlage,
            teile=[GruppenTeilIn(einheit_id=eid, kategorie=kategorie) for eid in sorted(einheiten)], **felder,
        )
        quoten = ausgabengruppen.vorschlagsquoten(einheiten, konto.entgelt_grundlage)
        ausgabengruppen.setzen(db, gruppe, payload, quoten=quoten)
        ausgaben = gruppe.ausgaben
        buchung = uuid4().hex
    if a.bankentgelt_einheiten_merken and a.einheit_ids:
        vorhanden = {e.id for e in konto.einheiten}
        konto.einheiten.extend(e for eid, e in einheiten.items() if eid not in vorhanden)
    db.flush()
    zuordnungen = [
        BankZuordnung(
            bankumsatz_id=u.id, ziel="bankentgelt", betrag=_ausgabe_summe(ausgabe), notiz=prototyp.notiz,
            status="bestaetigt", erstellt_am=prototyp.erstellt_am, ausgabe_erstellt=True,
            ausgabe_id=ausgabe.id, gruppenbuchung=buchung, bankentgelt_art=a.bankentgelt_art,
        )
        for ausgabe in ausgaben
    ]
    db.add_all(zuordnungen)
    return zuordnungen


def serienzahlung_setzen(db: Session, ausgabe: Ausgabe) -> None:
    # Die Bank bestimmt das Bezahldatum erst bei vollständigem Ausgleich.
    # Das Flag bleibt bei Teilzahlungen erhalten, damit ein Storno den Bankanteil zurücknehmen kann.
    anteile = db.execute(select(BankZuordnung, BankUmsatz.buchungstag)
                         .join(BankUmsatz, BankUmsatz.id == BankZuordnung.bankumsatz_id)
                         .where(BankZuordnung.ausgabe_id == ausgabe.id, BankZuordnung.status == "bestaetigt")
                         .order_by(BankUmsatz.buchungstag, BankZuordnung.id)).all()
    bankseitig = any(z.ausgabe_bezahlt_gesetzt for z, _ in anteile)
    if not anteile or (not bankseitig and (ausgabe.grundsteuerbescheid_id is None or ausgabe.bezahlt_am is not None)):
        return
    if sum(z.betrag for z, _ in anteile) < _ausgabe_summe(ausgabe):
        ausgabe.bezahlt_am = None
        return
    letzte_zuordnung, bezahlt_am = anteile[-1]
    ausgabe.bezahlt_am = bezahlt_am
    if not bankseitig and not any(z.ausgabe_erstellt for z, _ in anteile):
        letzte_zuordnung.ausgabe_bezahlt_gesetzt = True


def abgleich_pruefen(konto: Bankkonto, u: BankUmsatz) -> None:
    if konto.abgeglichen_bis and u.buchungstag <= konto.abgeglichen_bis:
        raise HTTPException(status_code=409, detail=f"Das Konto ist bis {konto.abgeglichen_bis:%d.%m.%Y} abgeglichen. "
                                                    "Für Änderungen bitte zuerst den Abgleich zurücknehmen.")


def zuordnen(db: Session, u: BankUmsatz, anteile: list) -> list[BankZuordnung]:
    """Anteile bestätigt zuordnen. `anteile` sind BankAnteilIn-Objekte. Commit macht der Aufrufer."""
    from app.api.ausgaben import _beleg_pruefen, _positionen, _pruefen  # gleiche Prüfungen wie beim Erfassen einer Ausgabe
    from app.schemas import AusgabePositionIn

    betrag = auf_cent(u.betrag)
    eingang = betrag > 0
    rest = abs(betrag) - zugeordnet(u, db)
    if rest <= 0:
        raise HTTPException(status_code=409, detail="Dieser Umsatz ist bereits vollständig zugeordnet.")
    neu: list[BankZuordnung] = []
    jetzt = zeitbasis.jetzt()
    for i, a in enumerate(anteile):
        if a.ausgabe_gruppe_id is not None and a.ziel != "ausgabe":
            raise HTTPException(422, "Die Ausgabengruppe gehört zu einer Ausgabe.")
        if a.mietmonat is not None and a.ziel != "mietzahlung":
            raise HTTPException(status_code=422, detail="Der Mietmonat gehört zu einer Mietzahlung.")
        if a.darlehensgruppe_id is not None and (a.ziel != "darlehensrate" or a.darlehen_id is not None):
            raise HTTPException(422, "Die Darlehensgruppe gehört zu einer Darlehensrate ohne einzelnes Darlehen.")
        if a.ratenmonat is not None and a.ziel != "darlehensrate":
            raise HTTPException(status_code=422, detail="Der Ratenmonat gehört zu einer Darlehensrate.")
        if a.ratenmonat is not None and a.ratenmonat.day != 1:
            raise HTTPException(status_code=422, detail="Bitte den Ratenmonat als Monatsersten angeben.")
        if (a.ruecklage_id is not None or a.ruecklage_typ is not None) and a.ziel != "ruecklage":
            raise HTTPException(status_code=422, detail="Die Rücklage gehört zum Ziel „Rücklage“.")
        if (a.tilgungsersatz_id is not None or a.tilgungsersatz_art is not None) and a.ziel != "tilgungsersatz":
            raise HTTPException(status_code=422, detail="Der Vertrag gehört zum Ziel „Tilgungsersatz“.")
        if a.verrechnung is not None and a.ziel != "mietzahlung":
            raise HTTPException(status_code=422, detail="Die Verrechnung gehört zu einer Mietzahlung.")
        if a.betrag is None and i != len(anteile) - 1:
            raise HTTPException(status_code=422, detail="Nur der letzte Anteil darf ohne Betrag sein (er erhält den Rest).")
        anteil = auf_cent(a.betrag) if a.betrag is not None else rest
        if anteil <= 0:
            raise HTTPException(status_code=422, detail="Anteile müssen größer als 0 sein.")
        if anteil > rest:
            raise HTTPException(status_code=422, detail=f"Die Anteile übersteigen den Umsatz: offen sind noch {rest:.2f} €.".replace(".", ","))
        # Ausgaben: die Richtung entscheidet das Vorzeichen der Ausgabe (Gutschrift = Eingang), siehe unten.
        if a.ziel != "ausgabe" and ((a.ziel in EINGANG and not eingang) or (a.ziel in AUSGANG and eingang)):
            richtung = "Eingang" if a.ziel in EINGANG else "Ausgang"
            raise HTTPException(status_code=422, detail=f"{ZIEL_TEXT[a.ziel]} passt nur zu einem {richtung}.")
        if a.ziel == "ausgabe" and eingang and a.ausgabe_id is None:
            raise HTTPException(422, "Zu einem Eingang passt nur eine vorhandene Gutschrift (Ausgabe mit negativem Betrag).")
        if a.skonto_uebernehmen and (a.ziel != "ausgabe" or a.ausgabe_id is None or eingang):
            raise HTTPException(status_code=422, detail="Skonto übernehmen ist nur beim Ziel „Ausgabe“ mit bestehender Ausgabe möglich.")
        z = BankZuordnung(bankumsatz_id=u.id, ziel=a.ziel, betrag=anteil, notiz=(a.notiz or "").strip() or None,
                          status="bestaetigt", erstellt_am=jetzt, ausgabe_erstellt=False, ausgabe_bezahlt_gesetzt=False)
        text = " · ".join(t for t in (u.gegenpartei, u.verwendungszweck) if t)
        if a.ziel == "mietrueckzahlung":
            if u.waehrung != "EUR":
                raise HTTPException(422, "Eine Mietrückzahlung braucht einen Ausgangsumsatz in EUR.")
            vertrag = _vertrag(db, a.mietvertrag_id, a.ziel)
            z.mietvertrag_id = vertrag.id
            db.add(z)
            db.flush()
            mietrueckzahlungen.erfassen(
                db, vertrag.id, u.buchungstag, anteil, z.notiz or "Rückzahlung laut Bankumsatz", bank_zuordnung_id=z.id,
            )
            protokollieren(db, z, "angelegt", "Bankumsatz als Rückzahlung an Mieter zugeordnet.")
        elif a.ziel in B7_ZIELE:
            if not a.abrechnung_id:
                raise HTTPException(422, "Bitte die Betriebskostenabrechnung auswählen.")
            abrechnung = betriebskosten.abrechnung_lesen(db, a.abrechnung_id, sperren=True)
            if a.mietvertrag_id is not None and a.mietvertrag_id != abrechnung.mietvertrag_id:
                raise HTTPException(422, "Abrechnung und Mietvertrag müssen zusammenpassen.")
            vorhandene = a.vorhandene_zahlung_id
            datum = a.zahlungsdatum or u.buchungstag
            if a.zahlungsdatum and a.zahlungsdatum != u.buchungstag and not z.notiz:
                raise HTTPException(422, "Bitte ein vom Bankbuchungstag abweichendes Zahlungsdatum begründen.")
            schon_erfasst = None
            if vorhandene is not None:
                quelle = db.get(Zahlung, vorhandene)
                if quelle is None:
                    raise HTTPException(422, "Die vorhandene Zahlung wurde nicht gefunden.")
                mietkonto.zahlung_sperren(db, quelle)
                richtiger_betrag = anteil if eingang else -anteil
                if quelle.betrag != richtiger_betrag or quelle.datum != datum or quelle.mietvertrag_id != abrechnung.mietvertrag_id:
                    raise HTTPException(422, "Die vorhandene Zahlung muss zu Bankanteil, Datum und Mietvertrag passen.")
                if db.query(BankZuordnung.id).filter_by(zahlung_id=vorhandene, status="bestaetigt").first() is not None:
                    raise HTTPException(409, "Diese Zahlung ist bereits einem Bankumsatz zugeordnet.")
                schon_erfasst = next((e for e in abrechnung.ausgleiche if e.zahlung_id == vorhandene
                                      and e.storniert_am is None and e.art == B7_ZIELE[a.ziel]
                                      and e.betrag == anteil), None)
            ruecklastschrift_von = None
            if a.ziel == "nk_ruecklastschrift":
                bezug = db.get(BankUmsatz, a.bezug_umsatz_id) if a.bezug_umsatz_id else None
                if bezug is None or bezug.bankkonto_id != u.bankkonto_id or bezug.buchungstag > u.buchungstag:
                    raise HTTPException(422, "Bitte den früheren Eingang auf demselben Bankkonto auswählen.")
                ids = {x.zahlung_id for x in aktive(bezug, db) if x.zahlung_id is not None}
                passend = {e.zahlung_id for e in abrechnung.ausgleiche
                           if e.art == "nachzahlung" and e.storniert_am is None and e.zahlung_id in ids}
                if len(passend) != 1:
                    raise HTTPException(422, "Der Bezug muss genau eine bestätigte Nachzahlung dieser Abrechnung enthalten.")
                ruecklastschrift_von = passend.pop()
                z.bezug_umsatz_id = bezug.id
            ausgleich = schon_erfasst or betriebskosten.ausgleichen(
                db, abrechnung, art=B7_ZIELE[a.ziel], datum=datum,
                betrag=anteil, zahlung_id=vorhandene, notiz=z.notiz, bank=True,
                ruecklastschrift_von=ruecklastschrift_von,
            )
            z.mietvertrag_id, z.zahlung_id = abrechnung.mietvertrag_id, ausgleich.zahlung_id
        elif a.abrechnung_id or a.vorhandene_zahlung_id or a.zahlungsdatum:
            raise HTTPException(422, "Abrechnungsfelder gehören zu einem Betriebskostenausgleich.")
        elif a.ziel in ("mietzahlung", "kaution", "mieter_sonstiges"):
            v = _vertrag(db, a.mietvertrag_id, a.ziel)
            art = {"mietzahlung": "miete", "kaution": "kaution", "mieter_sonstiges": "sonstiges"}[a.ziel]
            anteil_obj = _kautionsanteil(db, a, v) if a.ziel == "kaution" else None
            zahlung = Zahlung(mietvertrag_id=v.id, datum=u.buchungstag, betrag=anteil, art=art, status="bezahlt",
                              kautionsanteil_id=anteil_obj.id if anteil_obj is not None else None,
                              kommentar=f"Bankumsatz: {text}"[:2000] if text else "Bankumsatz")
            db.add(zahlung)
            db.flush()
            if art == "miete":
                # Mietguthaben: nur den Zielmonat zuordnen (gewählter Monat, sonst Monat
                # im Verwendungszweck, sonst laufender Monat); ein Überschuss bleibt als offenes
                # Guthaben. Verrechnung nur auf ausdrückliche Wahl (a.verrechnung), nie automatisch.
                zielmonat = mietkonto.zielmonat_fuer(v, u.buchungstag, a.mietmonat,
                                                     f"{u.gegenpartei or ''} {u.verwendungszweck or ''}")
                if zielmonat is not None:
                    mietkonto.zielmonat_zuordnen(db, zahlung, zielmonat)
                if a.verrechnung:
                    mietkonto.verrechnung_buchen(db, zahlung, [(x.forderung_id, x.betrag) for x in a.verrechnung])
            z.mietvertrag_id, z.zahlung_id = v.id, zahlung.id
        elif a.ziel == "kaution_rueckzahlung":
            v = _vertrag(db, a.mietvertrag_id, a.ziel)
            anteil_obj = _kautionsanteil(db, a, v)
            k = Kautionsbewegung(mietvertrag_id=v.id, kautionsanteil_id=anteil_obj.id if anteil_obj is not None else None,
                                 datum=u.buchungstag, typ="rueckzahlung", betrag=anteil,
                                 notiz=f"Bankumsatz: {text}"[:2000] if text else "Bankumsatz")
            db.add(k)
            db.flush()
            z.mietvertrag_id, z.kautionsbewegung_id = v.id, k.id
        elif a.ziel == "ausgabe":
            if sum(ziel is not None for ziel in (a.ausgabe_id, a.ausgabe_neu, a.ausgabe_gruppe_id)) != 1:
                raise HTTPException(422, "Bitte eine Ausgabe oder Gruppe wählen oder eine neue Ausgabe anlegen.")
            if a.ausgabe_gruppe_id is not None:
                neu.extend(_gruppe_zuordnen(db, u, a.ausgabe_gruppe_id, z))
                rest -= anteil
                continue
            if a.ausgabe_id is not None:
                ausgabe = db.get(Ausgabe, a.ausgabe_id, with_for_update=True, populate_existing=True)
                if ausgabe is None:
                    raise HTTPException(status_code=422, detail="Ausgabe nicht gefunden.")
                if ausgabe.gruppe_id is not None:
                    raise HTTPException(422, "Bitte den Bankumsatz der gesamten Ausgabengruppe zuordnen.")
                from app.models_extensions import DarlehensBelastung
                if db.query(DarlehensBelastung.id).filter(DarlehensBelastung.ausgabe_id == ausgabe.id).first():
                    raise HTTPException(status_code=422, detail="Belastungen am Darlehenskonto fließen nicht vom Konto ab; "
                                                                "bitte keine Bankzahlung zuordnen.")
                summe = _ausgabe_summe(ausgabe)
                if (summe < 0) != eingang:
                    raise HTTPException(422, "Eine Gutschrift passt nur zu einem Eingang." if summe < 0
                                        else "Eine Ausgabe passt nur zu einem Ausgang.")
                bisher = sum((auf_cent(x.betrag) for x in db.query(BankZuordnung).filter(
                    BankZuordnung.ausgabe_id == ausgabe.id, BankZuordnung.status == "bestaetigt")), NULL)
                bisher += sum((x.betrag for x in neu if x.id is None and x.ausgabe_id == ausgabe.id), NULL)
                if ausgabe.grundsteuerbescheid_id is not None:
                    from app.services.kostenserien import _konto_passt

                    vorlage = ausgabe.vorlage
                    konto = bankkonto(db, u)
                    einheiten = {vorlage.einheit_id} if vorlage is not None and vorlage.einheit_id is not None else set()
                    if (u.waehrung != "EUR" or vorlage is None or vorlage.bankkonto_id not in (None, konto.id)
                            or not _konto_passt(konto, einheiten, vorlage.immobilie_id)):
                        raise HTTPException(422, "Die Grundsteuerrate braucht einen EUR-Umsatz des zugehörigen Kontos.")
                    if a.skonto_uebernehmen:
                        raise HTTPException(422, "Der Betrag einer Grundsteuerrate steht im Bescheid fest.")
                    if any(x.ausgabe_id == ausgabe.id for x in aktive(u, db) + neu):
                        raise HTTPException(409, "Dieser Umsatz ist der Grundsteuerrate bereits zugeordnet.")
                if a.skonto_uebernehmen:
                    if bisher > 0:
                        raise HTTPException(status_code=422, detail="Die Ausgabe hat bereits eine bestätigte Bankzuordnung; "
                                                                    "die Differenz kann dann nicht mehr als Skonto übernommen werden.")
                    if ausgabe.skonto is not None:
                        raise HTTPException(status_code=422, detail="Die Ausgabe hat bereits ein Skonto.")
                    if anteil >= _ausgabe_summe(ausgabe):
                        raise HTTPException(status_code=422, detail="Der Anteil muss kleiner als die Positionssumme sein, "
                                                                    "damit die Differenz als Skonto gebucht werden kann.")
                    differenz = _ausgabe_summe(ausgabe) - anteil
                    skonto_service.pruefen(db, ausgabe, differenz, [p.betrag for p in ausgabe.positionen])
                    protokollieren(db, ausgabe, "korrigiert", "Skonto bei Bankzuordnung übernommen",
                                   {"skonto": str(differenz), "bankumsatz_id": u.id, "bankanteil": str(anteil)})
                    skonto_service.anwenden(ausgabe, differenz, [p.betrag for p in ausgabe.positionen])
                    z.skonto_uebernehmen_gesetzt = True
                if bisher + anteil > abs(summe):
                    raise HTTPException(status_code=422, detail="Der Ausgabe sind dann mehr Bankzahlungen zugeordnet, als sie beträgt. "
                                                                "Bitte Betrag prüfen, damit nichts doppelt zählt.")
                if ausgabe.bezahlt_am is None:
                    ausgabe.bezahlt_am = u.buchungstag
                    z.ausgabe_bezahlt_gesetzt = True
            else:
                n = a.ausgabe_neu
                ausgabe = Ausgabe(datum=u.buchungstag, bezahlt_am=u.buchungstag, lieferant=(u.gegenpartei or None),
                                  rechnungsnummer=n.rechnungsnummer, beschreibung=(n.beschreibung or u.verwendungszweck or None),
                                  immobilie_id=n.immobilie_id, einheit_id=n.einheit_id, dokument_id=n.dokument_id)
                _pruefen(db, ausgabe)
                _beleg_pruefen(db, ausgabe)
                ausgabe.positionen = _positionen(db, [AusgabePositionIn(kategorie=n.kategorie, betrag=float(anteil))])
                db.add(ausgabe)
                db.flush()
                z.ausgabe_erstellt = True
            z.ausgabe_id = ausgabe.id
        elif a.ziel == "ruecklastschrift":
            bezug = db.get(BankUmsatz, a.bezug_umsatz_id) if a.bezug_umsatz_id is not None else None
            if bezug is None or bezug.bankkonto_id != u.bankkonto_id or auf_cent(bezug.betrag) <= 0:
                raise HTTPException(status_code=422, detail="Rücklastschrift: bitte die zurückgebuchte Gutschrift desselben Kontos wählen.")
            if anteil != auf_cent(bezug.betrag):
                raise HTTPException(status_code=422, detail="Rücklastschrift: Der Betrag muss der zurückgebuchten Gutschrift entsprechen. "
                                                            "Eine Teil-Rückbuchung bitte über das Storno der früheren Zuordnung korrigieren.")
            if any(x.ziel == "zurueckgebucht" for x in aktive(bezug, db)):
                raise HTTPException(status_code=409, detail="Diese Gutschrift ist bereits als zurückgebucht erfasst.")
            if any(x.zahlung_id and betriebskosten.ausgleiche_zur_zahlung(db, x.zahlung_id) for x in aktive(bezug, db)):
                raise HTTPException(422, "Bitte die Rücklastschrift der konkreten Betriebskostennachzahlung zuordnen.")
            for alt in aktive(bezug, db):  # frühere Zuordnung (z. B. Mietzahlung) rückgängig: Forderung wieder offen
                stornieren(db, alt, f"Rücklastschrift vom {u.buchungstag:%d.%m.%Y}", intern=True)
            db.add(BankZuordnung(bankumsatz_id=bezug.id, ziel="zurueckgebucht", betrag=anteil, bezug_umsatz_id=u.id,
                                 status="bestaetigt", erstellt_am=jetzt, ausgabe_erstellt=False, ausgabe_bezahlt_gesetzt=False))
            db.flush()
            status_setzen(bezug, db)
            z.bezug_umsatz_id = bezug.id
        elif a.ziel == "darlehensrate" and a.darlehensgruppe_id is not None:
            teil = rest if anteil is None else anteil
            neu.extend(_darlehensgruppe_zuordnen(db, u, a, teil, z, text))
            rest -= teil
            continue
        elif a.ziel == "darlehensrate":
            if a.darlehen_id is None or db.get(Darlehen, a.darlehen_id) is None:
                raise HTTPException(status_code=422, detail="Darlehensrate: bitte das Darlehen wählen.")
            z.darlehen_id = a.darlehen_id
        elif a.ziel == "erwerb":
            from app.models import Erwerb, ErwerbNebenkosten

            if a.erwerb_id is None or db.get(Erwerb, a.erwerb_id) is None:
                raise HTTPException(status_code=422, detail="Kauf / Erwerbsnebenkosten: bitte den Erwerb wählen.")
            if bool(a.erwerb_kaufpreis) == (a.erwerb_nebenkosten_id is not None):
                raise HTTPException(status_code=422, detail="Kauf / Erwerbsnebenkosten: bitte genau eine Position wählen "
                                                            "(Kaufpreis oder eine Nebenkostenposition).")
            p = None
            if a.erwerb_nebenkosten_id is not None:
                p = db.get(ErwerbNebenkosten, a.erwerb_nebenkosten_id)
                if p is None or p.erwerb_id != a.erwerb_id:
                    raise HTTPException(status_code=422, detail="Die Nebenkostenposition gehört nicht zu diesem Erwerb.")
                if p.traeger != "kaeufer":
                    raise HTTPException(status_code=422, detail="Nur Positionen mit Kostenträger Käufer lassen sich über das Bankkonto bezahlen.")
            z.erwerb_id = a.erwerb_id
            z.erwerb_nebenkosten_id = a.erwerb_nebenkosten_id
            if p is not None and a.erwerb_betrag_uebernehmen and (p.status == "schaetzung" or p.betrag is None or auf_cent(p.betrag) != anteil):
                betrag_alt = None if p.betrag is None else str(auf_cent(p.betrag))
                protokollieren(db, p, "korrigiert", f"Betrag laut Bank als Rechnungsbetrag übernommen (Bankumsatz {u.id}): "
                                                   f"{betrag_alt} → {anteil:.2f} €. Hinweis: Dadurch ändert sich die AfA-Bemessungsgrundlage.",
                               {"betrag_alt": betrag_alt, "betrag_neu": str(anteil), "bankumsatz_id": u.id})
                p.betrag = anteil
                p.status = "rechnung"
            if p is not None:
                _erwerb_position_bezahlt_setzen(db, p, anteil, u, z)
        elif a.ziel == "darlehen_auszahlung":
            if a.darlehen_id is None or db.get(Darlehen, a.darlehen_id) is None:
                raise HTTPException(status_code=422, detail="Darlehensauszahlung: bitte das Darlehen wählen.")
            # Reine Ist-Buchung: der Tilgungsplan (darlehen_auszahlungen) wird nicht verändert.
            z.darlehen_id = a.darlehen_id
        elif a.ziel == "bankentgelt":
            if a.bankentgelt_art not in BANKENTGELT_ARTEN:
                raise HTTPException(status_code=422, detail="Bankentgelt: bitte die Unterart wählen (Kontoführung, Sollzinsen, sonstiges Entgelt).")
            neu.extend(_bankentgelt_zuordnen(db, u, a, anteil, z))
            rest -= anteil
            continue
        elif a.ziel == "ruecklage":
            ruecklage = db.get(Ruecklage, a.ruecklage_id) if a.ruecklage_id is not None else None
            if ruecklage is None:
                raise HTTPException(status_code=422, detail="Rücklage: bitte die Rücklage wählen.")
            if u.waehrung != "EUR":
                raise HTTPException(status_code=422, detail="Eine Rücklage braucht einen Umsatz in EUR.")
            # Vom Mietkonto aus gesehen fließt eine Zuführung ab; ist das Rücklagenkonto importiert, ist es umgekehrt.
            b = RuecklageBewegung(
                ruecklage_id=ruecklage.id, datum=u.buchungstag, typ=a.ruecklage_typ or ("entnahme" if eingang else "einlage"), betrag=anteil,
                notiz=f"Bankumsatz: {text}"[:2000] if text else "Bankumsatz",
                ursprungsobjekt_id=ruecklage.immobilie_id, ursprungseinheit_id=ruecklage.einheit_id,
            )
            db.add(b)
            db.flush()
            z.ruecklage_bewegung_id = b.id
        elif a.ziel == "tilgungsersatz":
            ersatz = db.get(Tilgungsersatz, a.tilgungsersatz_id) if a.tilgungsersatz_id is not None else None
            if ersatz is None:
                raise HTTPException(status_code=422, detail="Tilgungsersatz: bitte den Vertrag wählen.")
            if u.waehrung != "EUR":
                raise HTTPException(status_code=422, detail="Ein Tilgungsersatz braucht einen Umsatz in EUR.")
            zahlungsart = a.tilgungsersatz_art or ("auszahlung" if eingang else "beitrag")
            if (zahlungsart == "beitrag") == eingang:
                raise HTTPException(status_code=422, detail="Tilgungsersatz: Ein Ausgang ist ein Beitrag, ein Eingang eine Auszahlung oder ein erstatteter Beitrag.")
            tz = TilgungsersatzZahlung(tilgungsersatz_id=ersatz.id, datum=u.buchungstag, art=zahlungsart, betrag=anteil,
                                       notiz=f"Bankumsatz: {text}"[:500] if text else "Bankumsatz")
            db.add(tz)
            db.flush()
            z.tilgungsersatz_zahlung_id = tz.id
        elif a.ziel == "kapitalertrag":
            pass  # reine Einordnung ohne Buchung; nicht Anlage V
        db.add(z)
        if a.ziel == "darlehensrate":
            from app.models_extensions import DarlehensZahlung

            db.flush()
            db.add(DarlehensZahlung(darlehen_id=a.darlehen_id, datum=u.buchungstag, ratenmonat=a.ratenmonat, betrag=anteil, quelle="bank",
                                    bank_zuordnung_id=z.id, notiz=(f"Bankumsatz: {text}"[:2000] if text else None), erstellt_am=jetzt))
        neu.append(z)
        rest -= anteil
    db.flush()
    for id_ in {z.ausgabe_id for z in neu if z.ziel == "ausgabe"}:
        ausgabe = db.get(Ausgabe, id_)
        if ausgabe is not None and ausgabe.vorlage_id is not None and ausgabe.vorlage_termin is not None:
            serienzahlung_setzen(db, ausgabe)
    status_setzen(u, db, protokoll=any(z.ziel == "mietrueckzahlung" for z in neu))
    return neu


def stornieren(db: Session, z: BankZuordnung, grund: str, intern: bool = False) -> None:
    """Zuordnung stornieren und ihre Wirkung rückgängig machen. Commit macht der Aufrufer."""
    if z.status != "bestaetigt":
        raise HTTPException(status_code=409, detail="Diese Zuordnung ist bereits storniert.")
    grund = grund.strip()
    if not grund:
        raise HTTPException(status_code=422, detail="Bitte einen Grund angeben.")
    if z.gruppenbuchung is not None:
        if z.ziel != "darlehensrate":  # Darlehensgruppe: keine Ausgabengruppe zu sperren
            ausgabe = db.get(Ausgabe, z.ausgabe_id)
            ausgabengruppen.gruppe(db, ausgabe.gruppe_id, sperren=True)
        for anteil in db.query(BankZuordnung).filter_by(
            bankumsatz_id=z.bankumsatz_id, gruppenbuchung=z.gruppenbuchung, status="bestaetigt",
        ).order_by(BankZuordnung.id):
            _storno(db, anteil, grund, intern)
    else:
        _storno(db, z, grund, intern)


def _storno(db: Session, z: BankZuordnung, grund: str, intern: bool) -> None:
    if z.ziel == "zurueckgebucht" and not intern:
        raise HTTPException(status_code=409, detail="Bitte die zugehörige Rücklastschrift stornieren.")
    if z.ziel == "ruecklastschrift" and z.bezug_umsatz_id is not None:
        gegen = db.query(BankZuordnung).filter(BankZuordnung.bankumsatz_id == z.bezug_umsatz_id, BankZuordnung.ziel == "zurueckgebucht",
                                               BankZuordnung.bezug_umsatz_id == z.bankumsatz_id, BankZuordnung.status == "bestaetigt").first()
        if gegen is not None:
            # Die Gutschrift wird wieder offen; ihre frühere Zuordnung bleibt storniert und kann neu erfasst werden.
            stornieren(db, gegen, f"Rücklastschrift storniert: {grund}", intern=True)
    if z.ziel == "mietrueckzahlung":
        r = db.scalar(select(Mietrueckzahlung).filter_by(bank_zuordnung_id=z.id).with_for_update())
        if r is not None:
            mietrueckzahlungen.stornieren(db, r, f"Bankzuordnung storniert: {grund}", bank=True)
        protokollieren(db, z, "storniert", grund, {"status": "storniert"})
    if z.zahlung_id is not None:
        zahlung = db.get(Zahlung, z.zahlung_id)
        if zahlung is not None:
            mietkonto.zahlung_sperren(db, zahlung)
            mietrueckzahlungen.quellzahlung_schuetzen(zahlung)
            if zahlung.mahnzahlungen and z.ziel not in B7_ZIELE:
                raise HTTPException(409, "Bitte die verknüpfte Mahnzahlung im Mahnvorgang lösen, bevor die Bankzuordnung storniert wird.")
            for ausgleich in betriebskosten.ausgleiche_zur_zahlung(db, zahlung.id):
                if z.ziel not in B7_ZIELE or ausgleich.aus_bank_gebucht:
                    betriebskosten.stornieren(db, ausgleich, grund, bank=True)
            if z.ziel not in B7_ZIELE:
                protokollieren(db, zahlung, "storniert", f"Bankzuordnung storniert: {grund}")
                db.delete(zahlung)
        z.zahlung_id = None
    if z.kautionsbewegung_id is not None:
        k = db.get(Kautionsbewegung, z.kautionsbewegung_id)
        if k is not None:
            protokollieren(db, k, "storniert", f"Bankzuordnung storniert: {grund}")
            db.delete(k)
        z.kautionsbewegung_id = None
    if z.ruecklage_bewegung_id is not None:
        b = db.get(RuecklageBewegung, z.ruecklage_bewegung_id)
        if b is not None:
            protokollieren(db, b, "storniert", f"Bankzuordnung storniert: {grund}")
            db.delete(b)
        z.ruecklage_bewegung_id = None
    if z.tilgungsersatz_zahlung_id is not None:
        tz = db.get(TilgungsersatzZahlung, z.tilgungsersatz_zahlung_id)
        if tz is not None:
            protokollieren(db, tz, "storniert", f"Bankzuordnung storniert: {grund}")
            db.delete(tz)
        z.tilgungsersatz_zahlung_id = None
    serienausgabe = None
    if z.ausgabe_id is not None:
        ausgabe = db.get(Ausgabe, z.ausgabe_id, with_for_update=True, populate_existing=True)
        if ausgabe is not None:
            andere = db.query(BankZuordnung).filter(
                BankZuordnung.ausgabe_id == ausgabe.id, BankZuordnung.status == "bestaetigt", BankZuordnung.id != z.id,
            ).order_by(BankZuordnung.erstellt_am, BankZuordnung.id).first()
            if z.ausgabe_erstellt and not andere and ausgabe.grundsteuerbescheid_id is None:
                protokollieren(db, ausgabe, "geloescht", f"Aus Bankumsatz angelegt; Bankzuordnung storniert: {grund}")
                db.query(RuecklageBewegung).filter(RuecklageBewegung.ausgabe_id == ausgabe.id).update({"ausgabe_id": None})
                gruppe_id = ausgabe.gruppe_id
                db.delete(ausgabe)
                z.ausgabe_id = None
                if gruppe_id is not None:
                    db.flush()
                    if not db.query(Ausgabe.id).filter_by(gruppe_id=gruppe_id).first():
                        db.delete(db.get(AusgabeGruppe, gruppe_id))
            elif ausgabe.vorlage_id is not None and ausgabe.vorlage_termin is not None:
                serienausgabe = ausgabe
                if z.ausgabe_bezahlt_gesetzt or (z.ausgabe_erstellt and ausgabe.grundsteuerbescheid_id is not None):
                    if andere is not None:
                        andere.ausgabe_bezahlt_gesetzt = True
                    else:
                        protokollieren(db, ausgabe, "korrigiert", f"Bankzuordnung storniert: {grund}", {"bezahlt_am": None})
                        ausgabe.bezahlt_am = None
            elif z.ausgabe_bezahlt_gesetzt and (andere is None or z.gruppenbuchung is not None):
                bezahlt_am = None
                if andere is not None:
                    andere.ausgabe_bezahlt_gesetzt = True
                    bezahlt_am = _umsatz(db, andere.bankumsatz_id).buchungstag
                protokollieren(db, ausgabe, "korrigiert", f"Bankzuordnung storniert: {grund}", {"bezahlt_am": bezahlt_am})
                ausgabe.bezahlt_am = bezahlt_am
            if z.skonto_uebernehmen_gesetzt and z.ausgabe_id is not None and ausgabe.skonto is not None:
                # Von dieser Zuordnung übernommenes Skonto zurücksetzen: erst protokollieren (Snapshot mit
                # Skonto/Rechnungsbeträgen), dann entfernen; Positionen wieder auf den Rechnungsbetrag.
                protokollieren(db, ausgabe, "korrigiert", f"Skonto zurückgesetzt (Bankzuordnung storniert): {grund}", {"skonto": None})
                skonto_service.entfernen(ausgabe)
    if z.ziel == "darlehensrate":
        from app.models_extensions import DarlehensZahlung

        for dz in db.query(DarlehensZahlung).filter(DarlehensZahlung.bank_zuordnung_id == z.id):
            protokollieren(db, dz, "storniert", f"Bankzuordnung storniert: {grund}")
            db.delete(dz)
    if z.ziel == "erwerb" and z.erwerb_nebenkosten_id is not None:
        from app.models import ErwerbNebenkosten

        p = db.get(ErwerbNebenkosten, z.erwerb_nebenkosten_id)
        if p is not None and z.erwerb_bezahlt_gesetzt and p.bezahlt_am is not None:
            # Nur zurücksetzen, wenn dieses Flag die Setzung verursacht hat
            protokollieren(db, p, "korrigiert", f"bezahlt am zurückgesetzt (Bankzuordnung storniert): {grund}",
                           {"bezahlt_am": None})
            p.bezahlt_am = None
            z.erwerb_bezahlt_gesetzt = False
    z.status, z.storniert_am, z.storno_grund = "storniert", zeitbasis.jetzt(), grund
    db.flush()
    if serienausgabe is not None:
        serienzahlung_setzen(db, serienausgabe)
    status_setzen(_umsatz(db, z.bankumsatz_id), db, protokoll=z.ziel == "mietrueckzahlung")


def loeschen_verhindern(db: Session, *, zahlung_id: Optional[int] = None, ausgabe_id: Optional[int] = None,
                        kautionsbewegung_id: Optional[int] = None, erwerb_id: Optional[int] = None,
                        erwerb_nebenkosten_id: Optional[int] = None, ruecklage_bewegung_id: Optional[int] = None,
                        tilgungsersatz_zahlung_id: Optional[int] = None) -> None:
    """Aus einem Bankumsatz entstandene Buchungen nur über das Storno der Bankzuordnung entfernen."""
    q = db.query(BankZuordnung).filter(BankZuordnung.status == "bestaetigt")
    if zahlung_id is not None:
        q = q.filter(BankZuordnung.zahlung_id == zahlung_id)
    elif ausgabe_id is not None:
        q = q.filter(BankZuordnung.ausgabe_id == ausgabe_id)
    elif kautionsbewegung_id is not None:
        q = q.filter(BankZuordnung.kautionsbewegung_id == kautionsbewegung_id)
    elif erwerb_id is not None:
        q = q.filter(BankZuordnung.erwerb_id == erwerb_id)
    elif erwerb_nebenkosten_id is not None:
        q = q.filter(BankZuordnung.erwerb_nebenkosten_id == erwerb_nebenkosten_id)
    elif ruecklage_bewegung_id is not None:
        q = q.filter(BankZuordnung.ruecklage_bewegung_id == ruecklage_bewegung_id)
    elif tilgungsersatz_zahlung_id is not None:
        q = q.filter(BankZuordnung.tilgungsersatz_zahlung_id == tilgungsersatz_zahlung_id)
    else:
        return
    if q.first() is not None:
        if erwerb_id is not None or erwerb_nebenkosten_id is not None:
            raise HTTPException(status_code=409, detail="Bitte zuerst die Bankzuordnung stornieren.")
        raise HTTPException(status_code=409, detail="Diese Buchung ist einem Bankumsatz zugeordnet. "
                                                    "Bitte unter „Bankumsätze“ die Zuordnung stornieren.")
