"""Bankumsatzimport: nachvollziehbare Zuordnungsvorschläge und Kontoabgleich.

Vorschläge buchen nichts. Jeder Vorschlag nennt seine Gründe (statt einer Prozentzahl) und muss im
Dialog bestätigt werden. Signale:
- frühere bestätigte Zuordnung mit derselben Gegen-IBAN (stärkstes Signal),
- Name der Gegenseite (Nachname einer Vertragspartei, Lieferant, Kreditgeber),
- Betrag (Monats-Soll eines Vertrags, Rechnungsbetrag, Darlehensrate),
- Hinweise im Verwendungszweck (Einheit, Rechnungsnummer, Kaution, Rücklastschrift).
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session, selectinload

from app.geld import auf_cent
from app.models import Ausgabe, AusgabeGruppe, AusgabePosition, Darlehen, Einheit, Forderung, Kautionsbewegung, Mietvertrag, RuecklageBewegung, Zahlung
from app.models_darlehensgruppe import Darlehensgruppe, DarlehensgruppeMitglied
from app.models_extensions import BankUmsatz, BankZuordnung, DarlehensBelastung
from app.models_tilgungsersatz import Tilgungsersatz, TilgungsersatzZahlung
from app.services import ausgabe_abgleich, ausgabengruppen
from app.services import bankzuordnung as bz
from app.services import mietkonto as mk
from app.services import vertragsparteien
from app.services import darlehensgruppen, tilgungsersatz

NULL = Decimal("0.00")
# Stichworte für Erwerbsnebenkosten und Bankentgelte
NK_STICHWORT = [
    (("grunderwerbsteuer", "finanzamt"), {"grunderwerbsteuer"}),
    (("notar",), {"notar_kaufvertrag", "notar_grundschuld"}),
    (("amtsgericht", "gerichtskasse", "justizkasse"), {"grundbuch_eigentum", "grundbuch_grundschuld"}),
    (("makler", "courtage", "provision"), {"makler"}),
]
ENTGELT_STICHWORT = [
    (("entgelt", "kontoführung", "kontofuehrung", "rechnungsabschluss", "abschlussposten", "kontopreis", "buchungsposten", "kartenentgelt"), "kontofuehrung"),
    (("sollzins", "überziehung", "dispo"), "sollzinsen"),
]
HABENZINS = ("habenzins", "guthabenzins", "prämie")

RUECKLASTSCHRIFT = re.compile(r"r(ü|ue)cklastschrift|r(ü|ue)ckbuchung|retoure|rueckgabe|rückgabe|storno", re.I)


def _norm(t: Optional[str]) -> str:
    return " ".join((t or "").split()).casefold()


def _enthaelt(text: str, wort: Optional[str]) -> bool:
    w = _norm(wort)
    return len(w) >= 3 and w in text


def _mietmonat_fuer(db: Session, u: BankUmsatz, vertrag_id: int) -> Optional[date]:
    """Mietmonat für einen Mietzahlungs-Vorschlag: genannter Monat im Verwendungszweck,
    sonst laufender Monat (§ 366 Abs. 1 BGB), sonst leer – nie der Monat der früheren Buchung."""
    v = db.get(Mietvertrag, vertrag_id)
    if v is None:
        return None
    genannt = mk._monate_aus_text(f"{u.gegenpartei or ''} {u.verwendungszweck or ''}", u.buchungstag)
    if genannt:
        return min(genannt)
    return mk.laufender_monat(v, u.buchungstag)


def _vorschlag(ziel: str, betrag: Decimal, gruende: list[str], muster: bool = False, **ids) -> dict:
    """Einzelziel-Vorschlag; `anteile` enthält genau einen Anteil, `sicher` erst bei Gesamtmuster oder hoch + >= 2 Gründen."""
    staerke = "hoch" if len(gruende) >= 2 or any(g.startswith("IBAN") for g in gruende) else "mittel"
    anteil: dict = {"ziel": ziel, "betrag": float(betrag)}
    for k in ("mietvertrag_id", "darlehen_id", "darlehensgruppe_id", "ausgabe_id", "bezug_umsatz_id", "erwerb_id",
              "erwerb_nebenkosten_id", "bankentgelt_art", "einheit_ids", "ausgabe_gruppe_id", "ruecklage_id", "ruecklage_typ",
              "tilgungsersatz_id", "tilgungsersatz_art"):
        if ids.get(k) is not None:
            anteil[k] = ids[k]
    if ids.get("erwerb_kaufpreis"):
        anteil["erwerb_kaufpreis"] = True
    if ids.get("ausgabe_neu") is not None:
        anteil["ausgabe_neu"] = ids["ausgabe_neu"]
    return {"ziel": ziel, "betrag": float(betrag), "gruende": gruende, "staerke": staerke,
            "anteile": [anteil], "sicher": muster or (staerke == "hoch" and len(gruende) >= 2),
            **{k: v for k, v in ids.items() if v is not None}}


def _monats_soll(db: Session, v: Mietvertrag, tag: date) -> Decimal:
    monat = tag.replace(day=1)
    return sum((auf_cent(f.betrag) for f in db.query(Forderung).filter(Forderung.mietvertrag_id == v.id, Forderung.monat == monat)), NULL)


def _fruehere(db: Session, u: BankUmsatz) -> list[BankZuordnung]:
    """Bestätigte Zuordnungen früherer Umsätze mit derselben Gegen-IBAN (oder demselben Namen ohne IBAN)."""
    q = db.query(BankZuordnung).join(BankUmsatz, BankZuordnung.bankumsatz_id == BankUmsatz.id).filter(
        BankZuordnung.status == "bestaetigt", BankUmsatz.id != u.id, BankUmsatz.bankkonto_id == u.bankkonto_id)
    if u.gegen_iban:
        q = q.filter(BankUmsatz.gegen_iban == u.gegen_iban)
    elif u.gegenpartei:
        q = q.filter(BankUmsatz.gegenpartei == u.gegenpartei)
    else:
        return []
    return q.order_by(BankUmsatz.buchungstag.desc(), BankZuordnung.id.desc()).limit(20).all()


# --- "Wie zuletzt" als vollständiges Muster (Sammelprüfung) ---

VORLAGE_FENSTER_TAGE = 45


def _juengster_umsatz(db: Session, u: BankUmsatz) -> Optional[BankUmsatz]:
    """Jüngste frühere Buchung derselben Gegenseite (gleiche Gegen-IBAN, sonst gleicher Name; gleiches Konto) mit bestätigten Zuordnungen."""
    q = db.query(BankUmsatz).filter(BankUmsatz.id != u.id, BankUmsatz.bankkonto_id == u.bankkonto_id)
    if u.gegen_iban:
        q = q.filter(BankUmsatz.gegen_iban == u.gegen_iban)
    elif u.gegenpartei:
        q = q.filter(BankUmsatz.gegenpartei == u.gegenpartei)
    else:
        return None
    for alt in q.order_by(BankUmsatz.buchungstag.desc(), BankUmsatz.id.desc()).limit(50):
        if bz.aktive(alt, db):
            return alt
    return None


def _bankzugeordnete_ausgaben(db: Session) -> set[int]:
    return {r[0] for r in db.query(BankZuordnung.ausgabe_id).filter(
        BankZuordnung.status == "bestaetigt", BankZuordnung.ausgabe_id.isnot(None)) if r[0] is not None}


def _bankzugeordnete_gruppen(db: Session) -> set[int]:
    return {r[0] for r in db.query(Ausgabe.gruppe_id).join(
        BankZuordnung, BankZuordnung.ausgabe_id == Ausgabe.id).filter(
        BankZuordnung.status == "bestaetigt", Ausgabe.gruppe_id.isnot(None)) if r[0] is not None}


def _naechste_vorlagen_ausgabe(db: Session, vorlage_id: int, betrag: Decimal, tag: date) -> Optional[Ausgabe]:
    """Noch nicht bankzugeordnete Ausgabe derselben Vorlage mit gleichem Betrag, Termin dem Buchungstag am nächsten (max. ±45 Tage)."""
    verknuepft = _bankzugeordnete_ausgaben(db)
    beste: Optional[tuple[tuple[int, int], Ausgabe]] = None
    for a in db.query(Ausgabe).filter(Ausgabe.vorlage_id == vorlage_id, Ausgabe.gruppe_id.is_(None)):
        if a.id in verknuepft or a.vorlage_termin is None:
            continue
        delta = abs((a.vorlage_termin - tag).days)
        if delta > VORLAGE_FENSTER_TAGE:
            continue
        if sum((auf_cent(p.betrag) for p in a.positionen), NULL) != betrag:
            continue
        if beste is None or (delta, -a.vorlage_termin.toordinal()) < beste[0]:
            beste = ((delta, -a.vorlage_termin.toordinal()), a)
    return beste[1] if beste else None


def _naechste_vorlagen_gruppe(db: Session, vorlage_gruppe_id: int, betrag: Decimal, tag: date) -> Optional[AusgabeGruppe]:
    """Noch nicht bankzugeordnete Gruppe derselben Vorlagengruppe mit gleichem Gesamtbetrag, Termin am nächsten (max. ±45 Tage)."""
    verknuepft = _bankzugeordnete_gruppen(db)
    beste: Optional[tuple[tuple[int, int], AusgabeGruppe]] = None
    for g in db.query(AusgabeGruppe).filter(AusgabeGruppe.vorlage_gruppe_id == vorlage_gruppe_id):
        if g.id in verknuepft or g.vorlage_termin is None:
            continue
        delta = abs((g.vorlage_termin - tag).days)
        if delta > VORLAGE_FENSTER_TAGE or auf_cent(g.gesamtbetrag) != betrag:
            continue
        if beste is None or (delta, -g.vorlage_termin.toordinal()) < beste[0]:
            beste = ((delta, -g.vorlage_termin.toordinal()), g)
    return beste[1] if beste else None


def _bankentgelt_einheiten(db: Session, z: BankZuordnung) -> list[int]:
    ausgabe = db.get(Ausgabe, z.ausgabe_id) if z.ausgabe_id else None
    if ausgabe is None or ausgabe.einheit_id is None:
        return []
    if ausgabe.gruppe_id is None:
        return [ausgabe.einheit_id]
    gruppe = db.get(AusgabeGruppe, ausgabe.gruppe_id)
    if gruppe is None:
        return []
    return sorted(a.einheit_id for a in gruppe.ausgaben if a.einheit_id is not None)


def _ruecklage_wie(db: Session, z: BankZuordnung, u: BankUmsatz, eingang: bool) -> Optional[dict]:
    """Rücklage und Typ der früheren Zuordnung; None bei anderer Richtung oder fehlender Bewegung."""
    b = db.get(RuecklageBewegung, z.ruecklage_bewegung_id) if z.ruecklage_bewegung_id else None
    if b is None or u.waehrung != "EUR" or (auf_cent(bz._umsatz(db, z.bankumsatz_id).betrag) > 0) != eingang:
        return None
    return {"ruecklage_id": b.ruecklage_id, "ruecklage_typ": b.typ}


def _tilgungsersatz_wie(db: Session, z: BankZuordnung, u: BankUmsatz, eingang: bool) -> Optional[dict]:
    """Vertrag und Art der früheren Zuordnung; None bei anderer Richtung oder fehlender Zahlung."""
    tz = db.get(TilgungsersatzZahlung, z.tilgungsersatz_zahlung_id) if z.tilgungsersatz_zahlung_id else None
    if tz is None or u.waehrung != "EUR" or (tz.art == "beitrag") == eingang:
        return None
    return {"tilgungsersatz_id": tz.tilgungsersatz_id, "tilgungsersatz_art": tz.art}


def _muster_anteil(db: Session, z: BankZuordnung, u: BankUmsatz, eingang: bool) -> Optional[dict]:
    """Einen bestätigten Anteil der früheren Buchung auf den neuen Umsatz übertragen; None = nicht übertragbar."""
    betrag = auf_cent(z.betrag)
    if z.ziel in ("zurueckgebucht", "ruecklastschrift"):
        return None
    if (z.ziel in bz.EINGANG and not eingang) or (z.ziel in bz.AUSGANG and eingang):
        return None
    if z.ziel == "darlehensrate":
        if z.darlehen_id is None:
            return None
        return {"ziel": z.ziel, "betrag": float(betrag), "darlehen_id": z.darlehen_id}
    if z.ziel == "darlehen_auszahlung":
        if z.darlehen_id is None:
            return None
        return {"ziel": z.ziel, "betrag": float(betrag), "darlehen_id": z.darlehen_id}
    if z.ziel == "erwerb":
        if z.erwerb_id is None:
            return None
        anteil = {"ziel": "erwerb", "betrag": float(betrag), "erwerb_id": z.erwerb_id}
        if z.erwerb_nebenkosten_id is not None:
            anteil["erwerb_nebenkosten_id"] = z.erwerb_nebenkosten_id
        else:
            anteil["erwerb_kaufpreis"] = True
        return anteil
    if z.ziel == "bankentgelt":
        ids = _bankentgelt_einheiten(db, z)
        if not ids:
            return None
        return {"ziel": z.ziel, "betrag": float(betrag), "bankentgelt_art": z.bankentgelt_art, "einheit_ids": ids}
    if z.ziel == "ruecklage":
        ids_r = _ruecklage_wie(db, z, u, eingang)
        return {"ziel": z.ziel, "betrag": float(betrag), **ids_r} if ids_r else None
    if z.ziel == "tilgungsersatz":
        ids_t = _tilgungsersatz_wie(db, z, u, eingang)
        return {"ziel": z.ziel, "betrag": float(betrag), **ids_t} if ids_t else None
    if z.ziel == "kapitalertrag":
        return {"ziel": "kapitalertrag", "betrag": float(betrag)}
    if z.ziel in ("mietzahlung", "kaution", "mieter_sonstiges", "kaution_rueckzahlung"):
        if z.mietvertrag_id is None:
            return None
        anteil = {"ziel": z.ziel, "betrag": float(betrag), "mietvertrag_id": z.mietvertrag_id}
        # kautionsanteil_id übernehmen; mietmonat bewusst nicht (Standardermittlung von zuordnen)
        quelle: Zahlung | Kautionsbewegung | None = db.get(Zahlung, z.zahlung_id) if z.zahlung_id else None
        if quelle is None and z.kautionsbewegung_id:
            quelle = db.get(Kautionsbewegung, z.kautionsbewegung_id)
        if quelle is not None and getattr(quelle, "kautionsanteil_id", None):
            anteil["kautionsanteil_id"] = quelle.kautionsanteil_id
        return anteil
    if z.ziel == "ausgabe":
        if z.ausgabe_erstellt and z.ausgabe_id:
            a = db.get(Ausgabe, z.ausgabe_id)
            if a is None or not a.positionen or a.grundsteuerbescheid_id is not None:
                return None
            return {"ziel": "ausgabe", "betrag": float(betrag), "ausgabe_neu": {
                "immobilie_id": a.immobilie_id, "einheit_id": a.einheit_id, "kategorie": a.positionen[0].kategorie}}
        if z.ausgabe_id:
            a = db.get(Ausgabe, z.ausgabe_id)
            if a is None or a.grundsteuerbescheid_id is not None:
                return None
            if a.vorlage_id:
                ziel_a = _naechste_vorlagen_ausgabe(db, a.vorlage_id, betrag, u.buchungstag)
                if ziel_a is None:
                    return None
                return {"ziel": "ausgabe", "betrag": float(betrag), "ausgabe_id": ziel_a.id}
            if a.gruppe_id:
                g = db.get(AusgabeGruppe, a.gruppe_id)
                if g is None or g.vorlage_gruppe_id is None:
                    return None
                ziel_g = _naechste_vorlagen_gruppe(db, g.vorlage_gruppe_id, betrag, u.buchungstag)
                if ziel_g is None:
                    return None
                return {"ziel": "ausgabe", "betrag": float(betrag), "ausgabe_gruppe_id": ziel_g.id}
        return None  # bestimmte Einzelrechnung ohne Vorlage wiederholt sich nicht
    return None


def _gesamtmuster(db: Session, u: BankUmsatz, rest: Decimal, eingang: bool, quelle: str) -> Optional[dict]:
    """Die jüngste frühere Buchung derselben Gegenseite als Ganzes übernehmen, wenn der Gesamtbetrag zum Rest passt."""
    alt = _juengster_umsatz(db, u)
    if alt is None:
        return None
    aktive = bz.aktive(alt, db)
    if not aktive or sum((auf_cent(z.betrag) for z in aktive), NULL) != rest:
        return None
    anteile: list[dict] = []
    nur_einzeln = False  # Gruppenrate, die nicht genau den Planraten entspricht: nie „sicher“
    gesehene_gruppen: set[str] = set()
    for z in aktive:
        if z.gruppenbuchung:
            if z.gruppenbuchung in gesehene_gruppen:
                continue
            gesehene_gruppen.add(z.gruppenbuchung)
            teile = [x for x in aktive if x.gruppenbuchung == z.gruppenbuchung]
            summe = sum((auf_cent(x.betrag) for x in teile), NULL)
            if z.ziel == "darlehensrate":
                # Gruppe zum Zeitpunkt der früheren Buchung; aufgelöst oder nicht mehr buchbar = kein Gesamtmuster
                darlehensgruppe = db.get(Darlehensgruppe, z.darlehensgruppe_id) if z.darlehensgruppe_id else None
                if darlehensgruppe is None or u.waehrung != "EUR":
                    return None
                try:
                    aufteilung = darlehensgruppen.rate_aufteilen(darlehensgruppe, summe or NULL, u.buchungstag)
                except HTTPException:
                    return None
                anteile.append({"ziel": "darlehensrate", "betrag": float(summe or NULL), "darlehensgruppe_id": darlehensgruppe.id})
                if aufteilung.grundlage != "plan":
                    nur_einzeln = True
                continue
            if z.ziel == "bankentgelt":
                anteil = _muster_anteil(db, z, u, eingang)
                if anteil is None:
                    return None
                anteile.append({**anteil, "betrag": float(summe)})
                continue
            ausgabe = db.get(Ausgabe, teile[0].ausgabe_id) if teile[0].ausgabe_id else None
            gruppe = db.get(AusgabeGruppe, ausgabe.gruppe_id) if ausgabe is not None and ausgabe.gruppe_id else None
            if gruppe is None or gruppe.vorlage_gruppe_id is None:
                return None
            ziel_g = _naechste_vorlagen_gruppe(db, gruppe.vorlage_gruppe_id, summe, u.buchungstag)
            if ziel_g is None:
                return None
            anteile.append({"ziel": "ausgabe", "betrag": float(summe), "ausgabe_gruppe_id": ziel_g.id})
            continue
        anteil = _muster_anteil(db, z, u, eingang)
        if anteil is None:
            return None
        anteile.append(anteil)
    # Auch ein einzelner Anteil mit gleichem Betrag ist ein Gesamtmuster
    teil = "gleiche Aufteilung" if len(anteile) > 1 else "gleicher Betrag"
    grund = f"{quelle} wie bei der Buchung vom {alt.buchungstag:%d.%m.%Y} ({teil})"
    v = {"ziel": anteile[0]["ziel"], "betrag": float(rest), "gruende": [grund], "staerke": "hoch",
         "anteile": anteile, "sicher": True}
    if len(anteile) == 1:  # Top-Level-IDs übernehmen, damit hinzu() mit Einzelziel-Vorschlägen zusammenführt
        for k in ("mietvertrag_id", "darlehen_id", "darlehensgruppe_id", "ausgabe_id", "ausgabe_gruppe_id", "bezug_umsatz_id",
                  "erwerb_id", "erwerb_nebenkosten_id", "bankentgelt_art", "einheit_ids", "ruecklage_id", "ruecklage_typ",
                  "tilgungsersatz_id", "tilgungsersatz_art"):
            if anteile[0].get(k) is not None:
                v[k] = anteile[0][k]
        if anteile[0].get("erwerb_kaufpreis"):
            v["erwerb_kaufpreis"] = True
        if anteile[0].get("ausgabe_neu") is not None:
            v["ausgabe_neu"] = anteile[0]["ausgabe_neu"]
    # Sammelübernahme: Erwerb- und Darlehensauszahlungs-Vorschläge sind nie "sicher";
    # bankentgelt/kapitalertrag erst ab 2 früheren bestätigten Zuordnungen mit gleichem Muster auf demselben Konto
    if nur_einzeln or any(a["ziel"] in ("erwerb", "darlehen_auszahlung") for a in anteile):
        v["sicher"] = False
    elif any(a["ziel"] in ("bankentgelt", "kapitalertrag") for a in anteile):
        v["sicher"] = all(
            _sicher_bankentgelt_oder_kapitalertrag(db, u, a)
            for a in anteile if a["ziel"] in ("bankentgelt", "kapitalertrag")
        )
    return v


NIE_SICHER = ("erwerb", "darlehen_auszahlung")


def _getroffenes_stichwort(text: str, ziel: str) -> Optional[str]:
    """Das Stichwort, das beim aktuellen Umsatz zum Ziel geführt hat (für den Mustervergleich)."""
    worte = HABENZINS if ziel == "kapitalertrag" else next((w for w, _ in ENTGELT_STICHWORT if any(x in text for x in w)), ())
    if ziel == "bankentgelt":
        for w, art in ENTGELT_STICHWORT:
            if any(x in text for x in w):
                return next(x for x in w if x in text)
    else:
        return next((x for x in worte if x in text), None)
    return None


def _anzahl_gleiches_muster(db: Session, u: BankUmsatz, anteil: dict) -> int:
    """Frühere bestätigte Zuordnungen mit gleichem Muster auf demselben Konto:
    gleiches Ziel, gleiche Unterart, gleiche normalisierte Gegenseite (beide leer zählt als gleich)
    und derselbe Stichwort-Treffer im Verwendungszweck."""
    text = _norm(f"{u.gegenpartei or ''} {u.verwendungszweck or ''}")
    wort = _getroffenes_stichwort(text, anteil["ziel"])
    if anteil["ziel"] not in ("bankentgelt", "kapitalertrag") or wort is None:
        return 0
    name = _norm(u.gegenpartei)
    q = (db.query(BankZuordnung, BankUmsatz, Ausgabe.einheit_id)
         .join(BankUmsatz, BankZuordnung.bankumsatz_id == BankUmsatz.id)
         .outerjoin(Ausgabe, BankZuordnung.ausgabe_id == Ausgabe.id)
         .filter(BankZuordnung.status == "bestaetigt", BankUmsatz.bankkonto_id == u.bankkonto_id,
                 BankZuordnung.ziel == anteil["ziel"],
                 or_(BankUmsatz.buchungstag < u.buchungstag,
                     and_(BankUmsatz.buchungstag == u.buchungstag, BankUmsatz.id < u.id))))
    if anteil["ziel"] == "bankentgelt":
        q = q.filter(BankZuordnung.bankentgelt_art == anteil.get("bankentgelt_art"))
    buchungen: dict[tuple[int, str | int], set[int | None]] = {}
    for z, alt, eid in q:
        if _norm(alt.gegenpartei) != name:
            continue
        alt_text = _norm(f"{alt.gegenpartei or ''} {alt.verwendungszweck or ''}")
        if wort in alt_text:
            buchungen.setdefault((alt.id, z.gruppenbuchung or z.id), set()).add(eid)
    ids = set(anteil.get("einheit_ids") or [])
    return len({uid for (uid, _), ziele in buchungen.items() if not ids or ziele == ids})


def _sicher_bankentgelt_oder_kapitalertrag(db: Session, u: BankUmsatz, anteil: dict) -> bool:
    """'sicher' ab zwei passenden früheren Umsätzen der eigenen Bank."""
    konto = bz.bankkonto(db, u)
    if u.gegenpartei and not (konto.bank and _enthaelt(_norm(u.gegenpartei), konto.bank)):
        return False
    if anteil["ziel"] == "bankentgelt":
        ids = anteil.get("einheit_ids") or []
        hinterlegt = {e.id for e in konto.einheiten}
        if not ids or (hinterlegt and set(ids) != hinterlegt):
            return False
        if len(ids) > 1:
            try:
                ausgabengruppen.vorschlagsquoten(ausgabengruppen.einheiten(db, ids), konto.entgelt_grundlage)
            except HTTPException:
                return False
    return _anzahl_gleiches_muster(db, u, anteil) >= 2


def bester(ergebnis: list[dict]) -> Optional[dict]:
    """Bester Vorschlag: erst `sicher`, dann Stärke, dann bisherige Reihenfolge."""
    rang = {"hoch": 0, "mittel": 1}
    if not ergebnis:
        return None
    return sorted(enumerate(ergebnis), key=lambda t: (bool(t[1].get("nachrangig")), not t[1].get("sicher"), rang[t[1]["staerke"]], -len(t[1]["gruende"]), t[0]))[0][1]


def vorschlag_hash(u: BankUmsatz, v: dict, db: Session) -> str:
    """Stabiler Hash über Umsatz-ID, Rest und Anteile (Sammelprüfung: Änderungen werden als „veraltet“ erkannt)."""
    rest = abs(auf_cent(u.betrag)) - bz.zugeordnet(u, db)
    anteile = []
    for a in v.get("anteile") or []:
        norm = {}
        for k in sorted(a):
            wert = a[k]
            if k == "betrag":
                wert = f"{auf_cent(Decimal(str(wert))):.2f}"
            elif isinstance(wert, dict):
                wert = {k2: wert[k2] for k2 in sorted(wert)}
            norm[k] = wert
        if a["ziel"] == "bankentgelt":
            konto = bz.bankkonto(db, u)
            norm["konto_einheit_ids"] = [e.id for e in konto.einheiten]
            ids = a.get("einheit_ids") or []
            if len(ids) > 1:
                norm["entgelt_grundlage"] = konto.entgelt_grundlage
                try:
                    einheiten = ausgabengruppen.einheiten(db, ids)
                    norm["quoten"] = ausgabengruppen.vorschlagsquoten(einheiten, konto.entgelt_grundlage)
                except HTTPException:
                    pass
        if a.get("darlehensgruppe_id"):
            # Die tatsächliche Aufteilung gehört zum Vorschlag: geänderte Mittelverwendung, Mitglieder oder
            # Planraten machen ihn veraltet.
            dgruppe = db.get(Darlehensgruppe, a["darlehensgruppe_id"])
            try:
                aufteilung = darlehensgruppen.rate_aufteilen(
                    dgruppe, auf_cent(Decimal(str(a.get("betrag") or rest))) or NULL, u.buchungstag, a.get("ratenmonat")) if dgruppe else None
                norm["aufteilung"] = {str(k): f"{w:.2f}" for k, w in aufteilung.teile.items()} if aufteilung else None
            except HTTPException:
                norm["aufteilung"] = None
        anteile.append(norm)
    inhalt = {"umsatz_id": u.id, "rest": f"{rest:.2f}", "anteile": anteile}
    if v.get("hinweis"):
        inhalt["hinweis"] = v["hinweis"]  # ein neu hinzugekommener Hinweis muss erst gesehen werden
    roh = json.dumps(inhalt, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(roh.encode("utf-8")).hexdigest()


# --- Vorhandene Ausgaben wiederfinden ---

BETRAG_DATUM_VOR = 7      # Betrag und Datum allein: Rechnung höchstens 7 Tage nach
BETRAG_DATUM_NACH = 45    # und höchstens 45 Tage vor dem Buchungstag
BEZAHLT_ABSTAND = 5       # „bezahlt am“ von Hand darf wegen Wochenenden und Wertstellung leicht abweichen
SUCHE_TAGE = 730          # ältere Rechnungen werden nicht mehr vorgeschlagen
MAX_SCHWACHE = 3
DOPPELT_HINWEIS = "Vielleicht schon als Ausgabe erfasst. Bitte einzeln prüfen, damit die Rechnung nicht doppelt zählt."


@dataclass
class Kandidat:
    """Eine Ausgabe oder Ausgabengruppe, die noch nicht vollständig über die Bank bezahlt ist."""
    ausgabe_id: int | None
    gruppe_id: int | None
    offen: Decimal
    gezahlt: Decimal
    daten: list[date]
    bezahlt_am: set[date | None]
    lieferant: str | None
    rechnungsnummer: str | None
    rechtsverfolgung: bool

    def im_zeitraum(self, tag: date) -> bool:
        return (any(-ausgabe_abgleich.FENSTER_VOR <= (tag - d).days <= SUCHE_TAGE for d in self.daten)
                or self.nahe_bezahlt(tag))  # auch wenn die Rechnung erst nach der Zahlung kam

    def nahe_bezahlt(self, tag: date) -> bool:
        return any(b is not None and abs((tag - b).days) <= BEZAHLT_ABSTAND for b in self.bezahlt_am)


def kandidaten_laden(db: Session, von: date, bis: date) -> list[Kandidat]:
    """Kandidaten für Buchungstage von–bis; die Sammelprüfung lädt sie einmal für alle Umsätze."""
    abstand = timedelta(days=BEZAHLT_ABSTAND)
    zeitraum = or_(Ausgabe.datum.between(von - timedelta(days=SUCHE_TAGE), bis + timedelta(days=ausgabe_abgleich.FENSTER_VOR)),
                   Ausgabe.bezahlt_am.between(von - abstand, bis + abstand))
    bezahlt: dict[int | None, Decimal] = {i: auf_cent(s) for i, s in db.query(BankZuordnung.ausgabe_id, func.sum(BankZuordnung.betrag)).filter(
        BankZuordnung.status == "bestaetigt", BankZuordnung.ausgabe_id.isnot(None)).group_by(BankZuordnung.ausgabe_id)}
    # Belastungen am Darlehenskonto fließen nicht vom Bankkonto ab
    darlehensbelastungen = {i for (i,) in db.query(DarlehensBelastung.ausgabe_id).filter(DarlehensBelastung.ausgabe_id.isnot(None))}
    ergebnis: list[Kandidat] = []

    def aufnehmen(ausgaben: list[Ausgabe], ausgabe_id: int | None = None, gruppe_id: int | None = None) -> None:
        gezahlt = sum((bezahlt.get(a.id, NULL) for a in ausgaben), NULL)
        offen = sum((auf_cent(p.betrag) for a in ausgaben for p in a.positionen), NULL) - gezahlt
        if offen > 0:
            ergebnis.append(Kandidat(
                ausgabe_id=ausgabe_id, gruppe_id=gruppe_id, offen=offen, gezahlt=gezahlt,
                daten=[a.datum for a in ausgaben], bezahlt_am={a.bezahlt_am for a in ausgaben},
                lieferant=next((a.lieferant for a in ausgaben if a.lieferant), None),
                rechnungsnummer=next((a.rechnungsnummer for a in ausgaben if a.rechnungsnummer), None),
                rechtsverfolgung=any(p.kategorie == "rechtsverfolgung" for a in ausgaben for p in a.positionen)))

    for a in db.query(Ausgabe).filter(Ausgabe.gruppe_id.is_(None), zeitraum).order_by(Ausgabe.datum.desc(), Ausgabe.id.desc()).options(
            selectinload(Ausgabe.positionen), selectinload(Ausgabe.vorlage)):
        # Grundsteuerraten gehören zum Bescheid und haben dort einen eigenen Abgleich
        if a.id not in darlehensbelastungen and a.grundsteuerbescheid_id is None:
            aufnehmen([a], ausgabe_id=a.id)
    for gruppe in db.query(AusgabeGruppe).filter(AusgabeGruppe.ist_vorlage.is_(False), AusgabeGruppe.ausgaben.any(zeitraum)).order_by(
            AusgabeGruppe.id.desc()).options(selectinload(AusgabeGruppe.ausgaben).selectinload(Ausgabe.positionen)):
        aufnehmen(gruppe.ausgaben, gruppe_id=gruppe.id)
    return ergebnis


def _vorhandene_ausgaben(u: BankUmsatz, rest: Decimal, erfasst: list[Kandidat]) -> tuple[list[dict], list[dict]]:
    """Erfasste Ausgaben und Gruppen, die zu diesem Ausgang passen: (Treffer, Treffer nur über Betrag und Datum).

    Mehrfachtreffer sind nach zeitlicher Nähe geordnet. Sicher ist nur ein Treffer mit gleichem Betrag und passendem
    Datum, zu dem es keinen ebenso guten anderen gibt; eine teilweise oder an einem anderen Tag bezahlte Ausgabe
    wird nie vorab markiert. `doppelt_moeglich` kennzeichnet Treffer, bei denen eine neue Ausgabe wohl doppelt wäre.
    """
    tag = u.buchungstag
    treffer: list[tuple[bool, int, list[str], dict]] = []  # (als sicher möglich, Abstand in Tagen, Abgleichsgründe, Vorschlag)
    schwache: list[tuple[int, dict]] = []
    for k in erfasst:
        if k.offen < rest or (k.gezahlt and k.offen != rest) or not k.im_zeitraum(tag):
            continue
        abstand = (tag - k.daten[0]).days
        im_fenster = -ausgabe_abgleich.FENSTER_VOR <= abstand <= ausgabe_abgleich.FENSTER_NACH
        manuell_bezahlt = not k.gezahlt and any(b is not None for b in k.bezahlt_am)
        anderer_tag = manuell_bezahlt and not k.nahe_bezahlt(tag)
        g = ausgabe_abgleich.gruende(k.offen, k.lieferant, k.rechnungsnummer, u, rest)
        if g is not None:
            v = _vorschlag("ausgabe", rest, g, ausgabe_id=k.ausgabe_id, ausgabe_gruppe_id=k.gruppe_id)
            v["gruende"] = g + (["Rest einer teilweise bezahlten Ausgabe"] if k.gezahlt
                                else ["Ausgabe ist schon als bezahlt markiert"] if manuell_bezahlt else [])
            nummer = ausgabe_abgleich.NUMMER_GRUND in g
            # Eine an einem anderen Tag bezahlte Ausgabe ist meist die des Vormonats, außer die Rechnungsnummer stimmt
            v["nachrangig"] = anderer_tag and not nummer
            v["doppelt_moeglich"] = not v["nachrangig"] and (nummer or ausgabe_abgleich.BETRAG_GRUND in g or im_fenster)
            # Der Lieferant nur im Verwendungszweck kann auch eine Adresse oder ein anderer Bezug sein
            belegt = nummer or ausgabe_abgleich.NAME_GRUND in g
            moeglich = v["sicher"] and k.offen == rest and not k.gezahlt and not anderer_tag and im_fenster and belegt
            treffer.append((moeglich, abs(abstand), g, v))
            continue
        if u.waehrung != "EUR" or k.offen != rest or k.gezahlt or anderer_tag:
            continue
        if k.bezahlt_am == {tag} and k.rechtsverfolgung:
            grund = "Betrag und Zahlungsdatum passen zu Gerichts- und Vollstreckungskosten"
        elif None not in k.bezahlt_am:
            grund = "Betrag und Zahlungsdatum passen"
        elif -BETRAG_DATUM_VOR <= abstand <= BETRAG_DATUM_NACH:
            grund = "Betrag und Rechnungsdatum passen"
        else:
            continue
        v = _vorschlag("ausgabe", rest, [grund], ausgabe_id=k.ausgabe_id, ausgabe_gruppe_id=k.gruppe_id)
        v["doppelt_moeglich"] = True
        schwache.append((abs(abstand), v))

    def ebenso_gut(g: list[str], anderer: list[str]) -> bool:
        """Zählt nur Abgleichsgründe; eine passende Rechnungsnummer wiegt mehr als jeder Treffer ohne sie."""
        if ausgabe_abgleich.NUMMER_GRUND in anderer and ausgabe_abgleich.NUMMER_GRUND not in g:
            return True
        return ausgabe_abgleich.BETRAG_GRUND in anderer and len(anderer) >= len(g)

    treffer.sort(key=lambda t: t[1])
    for moeglich, _, g, v in treffer:
        v["sicher"] = moeglich and not any(
            w is not v and not w["nachrangig"] and ebenso_gut(g, h) for _, _, h, w in treffer)
    schwache.sort(key=lambda t: t[0])
    return [t[-1] for t in treffer], [v for _, v in schwache[:MAX_SCHWACHE]]


def _doppelerfassung_kennzeichnen(ergebnis: list[dict], vorhandene: list[dict]) -> None:
    """Vorschläge für eine neue Ausgabe nie vorab markieren, wenn die Rechnung wohl schon erfasst ist."""
    moegliche = [v for v in vorhandene if v.get("doppelt_moeglich")]
    if not moegliche:
        return
    # Mit passendem Betrag samt weiterem Grund oder mit passender Rechnungsnummer geht die vorhandene Ausgabe vor
    deutlich = any(g in (ausgabe_abgleich.BETRAG_GRUND, ausgabe_abgleich.NUMMER_GRUND) for v in moegliche for g in v["gruende"])
    for v in ergebnis:
        if any(a.get("ausgabe_neu") for a in v["anteile"]):
            v["sicher"] = False
            v["hinweis"] = DOPPELT_HINWEIS
            v["nachrangig"] = deutlich


def vorschlaege(db: Session, u: BankUmsatz, erfasst: Optional[list[Kandidat]] = None) -> list[dict]:
    """Vorschläge zum offenen Rest; `erfasst` sind vorab geladene Kandidaten, die den Buchungstag abdecken."""
    rest = abs(auf_cent(u.betrag)) - bz.zugeordnet(u, db)
    if rest <= 0:
        return []
    eingang = auf_cent(u.betrag) > 0
    text = _norm(f"{u.gegenpartei or ''} {u.verwendungszweck or ''}")
    name = _norm(u.gegenpartei)
    quelle = "IBAN" if u.gegen_iban else "Name"
    ergebnis: list[dict] = []
    gesehen: dict[tuple, int] = {}

    def hinzu(v: dict) -> None:
        # Mietzahlungs-Vorschläge (Einzelziel und Gesamtmuster) bekommen den neu ermittelten Mietmonat
        # (genannter Monat, sonst laufender Monat); geht damit in vorschlag_hash ein
        if v["ziel"] == "mietzahlung" and v.get("mietvertrag_id") and not v.get("mietmonat"):
            monat = _mietmonat_fuer(db, u, v["mietvertrag_id"])
            if monat is not None:
                v["mietmonat"] = monat
                for a in v.get("anteile") or []:
                    if a.get("ziel") == "mietzahlung":
                        a["mietmonat"] = monat
        schluessel = (v["ziel"], v.get("mietvertrag_id"), v.get("ausgabe_id"), v.get("darlehen_id"), v.get("bezug_umsatz_id"),
                      v.get("erwerb_id"), v.get("erwerb_nebenkosten_id"), v.get("bankentgelt_art"), v.get("erwerb_kaufpreis"),
                      tuple(sorted((v.get("ausgabe_neu") or {}).items())),
                      json.dumps(v.get("anteile") or [], sort_keys=True, default=str))
        if schluessel in gesehen:
            # Gleicher Schlüssel (z. B. Gesamtmuster und Einzelziel): Gründe zusammenführen
            alt = ergebnis[gesehen[schluessel]]
            for g in v["gruende"]:
                if g not in alt["gruende"]:
                    alt["gruende"].append(g)
            alt["staerke"] = "hoch" if len(alt["gruende"]) >= 2 or any(g.startswith("IBAN") for g in alt["gruende"]) else "mittel"
            fachpruefung = any(a["ziel"] in (*NIE_SICHER, "bankentgelt", "kapitalertrag") for a in alt["anteile"])
            alt["sicher"] = alt["sicher"] or v["sicher"] or (
                not fachpruefung and alt["staerke"] == "hoch" and len(alt["gruende"]) >= 2
            )
            if v.get("doppelt_moeglich"):
                alt["doppelt_moeglich"] = True
            if not alt.get("bezug_text") and v.get("bezug_text"):
                alt["bezug_text"] = v["bezug_text"]
            if not alt.get("mietmonat") and v.get("mietmonat"):
                alt["mietmonat"] = v["mietmonat"]
                for a in alt.get("anteile") or []:
                    if a.get("ziel") == "mietzahlung":
                        a["mietmonat"] = v["mietmonat"]
            return
        gesehen[schluessel] = len(ergebnis)
        ergebnis.append(v)

    # 0. Wie zuletzt als vollständiges Muster: jüngste frühere Buchung derselben Gegenseite als Ganzes
    #    (alle Anteile, wenn ihr Gesamtbetrag dem Rest des neuen Umsatzes entspricht)
    muster = _gesamtmuster(db, u, rest, eingang, quelle)
    if muster is not None:
        hinzu(muster)

    # 1. Wie zuletzt bei dieser Gegenseite
    entgelt_arten = set()
    darlehensgruppen_gesehen: set[int] = set()
    for alt in _fruehere(db, u):
        if alt.ziel in ("zurueckgebucht", "ruecklastschrift"):
            continue
        if alt.ziel == "darlehensrate" and alt.gruppenbuchung:
            # Teil einer Gruppenrate: einmal die Gruppe mit dem aktuellen Rest vorschlagen, nie die Einzelteile
            gid = alt.darlehensgruppe_id
            if eingang or gid is None or gid in darlehensgruppen_gesehen or u.waehrung != "EUR":
                continue
            darlehensgruppen_gesehen.add(gid)
            dgruppe = db.get(Darlehensgruppe, gid)
            if dgruppe is None:
                continue
            try:
                aufteilung = darlehensgruppen.rate_aufteilen(dgruppe, rest, u.buchungstag)
            except HTTPException:
                continue
            v = _vorschlag("darlehensrate", rest, [f"{quelle} wie bei früherer Gruppenrate"], darlehensgruppe_id=gid)
            v["sicher"] = v["sicher"] and aufteilung.grundlage == "plan"
            hinzu(v)
            continue
        if (alt.ziel in bz.EINGANG and not eingang) or (alt.ziel in bz.AUSGANG and eingang):
            continue
        grund = f"{quelle} wie bei früherer Zuordnung „{bz.ZIEL_TEXT.get(alt.ziel, alt.ziel)}“"
        if alt.ziel == "ausgabe" and alt.ausgabe_erstellt and alt.ausgabe_id:
            a = db.get(Ausgabe, alt.ausgabe_id)
            if a is not None and a.positionen and a.grundsteuerbescheid_id is None:
                hinzu(_vorschlag("ausgabe", rest, [grund + " (neue Ausgabe wie damals)"],
                                 ausgabe_neu={"immobilie_id": a.immobilie_id, "einheit_id": a.einheit_id, "kategorie": a.positionen[0].kategorie}))
            continue
        if alt.ziel == "ausgabe":
            continue  # eine bestimmte Rechnung wiederholt sich nicht
        if alt.ziel == "bankentgelt":
            if alt.bankentgelt_art in entgelt_arten:
                continue
            ids = _bankentgelt_einheiten(db, alt)
            if ids:
                entgelt_arten.add(alt.bankentgelt_art)
                v = _vorschlag("bankentgelt", rest, [grund], bankentgelt_art=alt.bankentgelt_art, einheit_ids=ids)
                v["sicher"] = _sicher_bankentgelt_oder_kapitalertrag(db, u, v["anteile"][0])
                hinzu(v)
            continue
        if alt.ziel == "ruecklage":
            wie = _ruecklage_wie(db, alt, u, eingang)
            if wie is not None:
                hinzu(_vorschlag("ruecklage", rest, [grund], **wie))
            continue
        if alt.ziel == "tilgungsersatz":
            wie = _tilgungsersatz_wie(db, alt, u, eingang)
            if wie is not None:
                hinzu(_vorschlag("tilgungsersatz", rest, [grund], **wie))
            continue
        hinzu(_vorschlag(alt.ziel, rest, [grund], mietvertrag_id=alt.mietvertrag_id, darlehen_id=alt.darlehen_id))

    if eingang:
        # 1a. Darlehensauszahlung: Eingang betragsgleich mit Darlehensbetrag oder geplanter
        #     Teilauszahlung, Gegenseite enthält den Kreditgeber; nie "sicher"
        for d in db.query(Darlehen).all():
            gruende = []
            if auf_cent(d.ursprungsbetrag) == rest:
                gruende.append("Betrag entspricht dem Darlehensbetrag")
            else:
                for auszahlung in d.auszahlungen or []:
                    if auf_cent(auszahlung.betrag) == rest:
                        gruende.append(f"Betrag entspricht der geplanten Teilauszahlung vom {auszahlung.datum:%d.%m.%Y}")
                        break
            if _enthaelt(name, d.kreditgeber) or _enthaelt(_norm(d.kreditgeber), u.gegenpartei):
                gruende.append("Gegenseite enthält den Kreditgeber")
            if gruende:
                v = _vorschlag("darlehen_auszahlung", rest, gruende, darlehen_id=d.id)
                v["sicher"] = False
                hinzu(v)
        # 1b. Kapitalertrag: Habenzinsen/Prämien, reine Einordnung ohne Buchung
        if any(w in text for w in HABENZINS):
            gruende = ["Verwendungszweck nennt Habenzins/Prämie"]
            if not u.gegenpartei:
                gruende.append("keine Gegenseite (Buchung der eigenen Bank)")
            v = _vorschlag("kapitalertrag", rest, gruende)
            v["sicher"] = _sicher_bankentgelt_oder_kapitalertrag(db, u, {"ziel": "kapitalertrag"})
            hinzu(v)
        # 1c. Gutschriften (Ausgaben mit negativem Betrag), z. B. erstattete Vorschüsse
        verknuepft = {x.ausgabe_id for x in db.query(BankZuordnung).filter(BankZuordnung.status == "bestaetigt", BankZuordnung.ausgabe_id.isnot(None))}
        for a in db.query(Ausgabe).filter(
            Ausgabe.gruppe_id.is_(None),
            (Ausgabe.datum <= u.buchungstag + timedelta(days=7)) | (Ausgabe.bezahlt_am == u.buchungstag),
            Ausgabe.positionen.any(AusgabePosition.betrag < 0),
        ).order_by(Ausgabe.datum.desc()).limit(200):
            summe = sum((auf_cent(p.betrag) for p in a.positionen), NULL)
            if a.id in verknuepft or summe >= 0:
                continue
            g = ausgabe_abgleich.gruende(-summe, a.lieferant, a.rechnungsnummer, u, rest)
            if g is None and u.waehrung == "EUR" and a.bezahlt_am == u.buchungstag and -summe == rest:
                g = ["Betrag und Datum passen zur Gutschrift"]
            if g is not None:
                hinzu(_vorschlag("ausgabe", rest, g, ausgabe_id=a.id))
        # 2. Mietverträge: Name, Betrag, Einheit im Verwendungszweck
        for vertrag in db.query(Mietvertrag).all():
            if vertrag.startdatum and vertrag.startdatum > u.buchungstag + timedelta(days=31):
                continue
            if vertrag.enddatum and vertrag.enddatum < u.buchungstag - timedelta(days=62):
                continue
            gruende = []
            # alle Parteien vergleichen, deren Zeitraum (auf die Vertragslaufzeit begrenzt)
            # das Fenster [Buchungstag-62, Buchungstag+31] berührt – gleiches Fenster wie beim Vertrag,
            # damit kürzlich ausgetretene Parteien mitzählen; ein Vorschlag je Vertrag, nicht je Partei.
            fenster = vertragsparteien.parteien_im_fenster(vertrag, u.buchungstag - timedelta(days=62), u.buchungstag + timedelta(days=31))
            if any(p.mieter is not None and _enthaelt(name, p.mieter.nachname) for p in fenster):
                gruende.append("Name der Gegenseite enthält eine Vertragspartei")
            soll = _monats_soll(db, vertrag, u.buchungstag)
            if soll > 0 and soll == rest:
                gruende.append("Betrag entspricht dem Monats-Soll")
            einheiten = [db.get(Einheit, i) for i in vertrag.einheit_ids]
            if any(e is not None and _enthaelt(text, e.bezeichnung) for e in einheiten):
                gruende.append("Einheit im Verwendungszweck genannt")
            if not gruende or (len(gruende) == 1 and gruende[0] == "Betrag entspricht dem Monats-Soll"):
                continue  # Betrag allein ist zu schwach
            ziel = "kaution" if "kaution" in text and "miete" not in text else "mietzahlung"
            hinzu(_vorschlag(ziel, rest, gruende, mietvertrag_id=vertrag.id))
    else:
        # 3. Vorhandene Ausgaben und Ausgabengruppen, die noch nicht (ganz) über die Bank bezahlt sind
        vorhandene, schwache = _vorhandene_ausgaben(
            u, rest, kandidaten_laden(db, u.buchungstag, u.buchungstag) if erfasst is None else erfasst)
        for v in vorhandene:
            hinzu(v)
        # 4. Darlehen: Kreditgeber im Namen, Rate
        from app.services import darlehensplan

        # Teildarlehen einer Gruppe nur über die Gruppe vorschlagen (eine Abbuchung für den ganzen Vertrag)
        gruppiert = {m for (m,) in db.query(DarlehensgruppeMitglied.darlehen_id)}
        for d in db.query(Darlehen).all():
            if d.id in gruppiert or (d.abgeloest_am is not None and d.abgeloest_am < u.buchungstag):
                continue
            gruende = []
            if _enthaelt(name, d.kreditgeber) or _enthaelt(_norm(d.kreditgeber), u.gegenpartei):
                gruende.append("Gegenseite entspricht dem Kreditgeber")
            plan = darlehensplan.berechnen(d, bis=u.buchungstag)
            # Rate laut Plan zum Buchungstag; in einer Aussetzung 0 bzw. nur der Zins
            rate_am = darlehensplan.rate_am(d, u.buchungstag, plan)
            if rate_am is not None and auf_cent(rate_am) == rest:
                gruende.append("Betrag entspricht der Rate laut Plan")
            if gruende and (len(gruende) == 2 or gruende[0].startswith("Gegenseite")):
                hinzu(_vorschlag("darlehensrate", rest, gruende, darlehen_id=d.id))
        # 4a. Tilgungsersatz: vereinbarter Beitrag an den Anbieter des Vertrags
        for t in db.query(Tilgungsersatz).order_by(Tilgungsersatz.id) if u.waehrung == "EUR" else ():
            schluss = tilgungsersatz.letzter_beitrag(t)
            if u.buchungstag < t.beitrag_ab - timedelta(days=31) or (schluss is not None and u.buchungstag > schluss + timedelta(days=31)):
                continue
            gruende = []
            if _enthaelt(name, t.anbieter) or _enthaelt(_norm(t.anbieter), u.gegenpartei):
                gruende.append("Gegenseite entspricht dem Anbieter des Tilgungsersatzes")
            if _enthaelt(text, t.vertragsnummer):
                gruende.append("Vertragsnummer im Verwendungszweck genannt")
            if gruende:
                if auf_cent(t.beitrag) == rest:
                    gruende.append("Betrag entspricht dem vereinbarten Beitrag")
                hinzu(_vorschlag("tilgungsersatz", rest, gruende, tilgungsersatz_id=t.id, tilgungsersatz_art="beitrag"))
        # 4b. Darlehensgruppe: Betrag entspricht der Summe der Planraten aller Teildarlehen
        for dgruppe in db.query(Darlehensgruppe).order_by(Darlehensgruppe.id):
            aktiv = [m.darlehen for m in dgruppe.mitglieder
                     if m.darlehen.abgeloest_am is None or m.darlehen.abgeloest_am > u.buchungstag]
            if not aktiv:
                continue
            gruppen_gruende: list[str] = []
            if _enthaelt(name, dgruppe.kreditgeber) or _enthaelt(_norm(dgruppe.kreditgeber), u.gegenpartei):
                gruppen_gruende.append("Gegenseite entspricht dem Kreditgeber der Darlehensgruppe")
            if u.waehrung != "EUR":
                continue
            if darlehensgruppen.rate_aufteilen(dgruppe, rest, u.buchungstag).grundlage == "plan":
                gruppen_gruende.append("Betrag entspricht der Summe der Raten aller Teildarlehen")
            if len(gruppen_gruende) == 2 or (gruppen_gruende and not gruppen_gruende[0].startswith("Gegenseite")):
                hinzu(_vorschlag("darlehensrate", rest, gruppen_gruende, darlehensgruppe_id=dgruppe.id))
        # 4a. Erwerb: Ausgang im Fenster Vertragsdatum-30 bis Erwerbsdatum+180, betragsgleich mit
        #     noch nicht bezahlter Käuferposition oder dem Kaufpreis; nie "sicher" (nur einzeln bestätigbar)
        from app.models import Erwerb

        for e in db.query(Erwerb).all():
            start = (e.vertragsdatum or e.datum)
            if not (start - timedelta(days=30) <= u.buchungstag <= e.datum + timedelta(days=180)):
                continue
            offen_kp = auf_cent(e.kaufpreis) - bz.bank_summe_kaufpreis(db, e.id)
            if offen_kp > 0 and offen_kp == rest:
                v = _vorschlag("erwerb", rest, ["Betrag entspricht dem noch offenen Kaufpreis"],
                               erwerb_id=e.id, erwerb_kaufpreis=True)
                v["sicher"] = False
                hinzu(v)
            for p in e.nebenkosten_positionen:
                if p.traeger != "kaeufer" or p.betrag is None:
                    continue
                offen = auf_cent(p.betrag) - bz.bank_summe_nebenkosten(db, p.id)
                if offen <= 0 or offen != rest:
                    continue
                from app.services.erwerbe import NEBENKOSTEN_TEXT

                gruende = [f"Betrag entspricht der offenen Position „{NEBENKOSTEN_TEXT.get(p.art, p.art)}“"]
                for worte, arten in NK_STICHWORT:
                    if p.art in arten and any(w in text for w in worte):
                        gruende.append(f"Verwendungszweck nennt „{worte[0]}“")
                        break
                v = _vorschlag("erwerb", rest, gruende, erwerb_id=e.id, erwerb_nebenkosten_id=p.id)
                v["sicher"] = False
                hinzu(v)
        # 4b. Bankentgelt: Stichworte im Text; Betrag darf abweichen (Gebühren schwanken)
        for worte, art in ENTGELT_STICHWORT:
            if any(w in text for w in worte):
                gruende = [f"Verwendungszweck nennt „{worte[0]}“"]
                konto = bz.bankkonto(db, u)
                eigene_bank = konto.bank
                if not u.gegenpartei:
                    gruende.append("keine Gegenseite (Buchung der eigenen Bank)")
                elif eigene_bank and _enthaelt(name, eigene_bank):
                    gruende.append("Gegenseite ist die eigene Bank")
                ids = [e.id for e in konto.einheiten]
                v = _vorschlag("bankentgelt", rest, gruende, bankentgelt_art=art, einheit_ids=ids or None)
                v["sicher"] = _sicher_bankentgelt_oder_kapitalertrag(db, u, v["anteile"][0])
                hinzu(v)
                break
        # 5. Rücklastschrift: gleiche Gutschrift kurz davor
        hinweis_text = RUECKLASTSCHRIFT.search(f"{u.verwendungszweck or ''} {u.hinweis or ''}") is not None
        kandidaten = db.query(BankUmsatz).filter(BankUmsatz.bankkonto_id == u.bankkonto_id, BankUmsatz.id != u.id,
                                                  BankUmsatz.betrag == rest, BankUmsatz.buchungstag <= u.buchungstag,
                                                  BankUmsatz.buchungstag >= u.buchungstag - timedelta(days=90)).all()
        for k in sorted(kandidaten, key=lambda k: k.buchungstag, reverse=True):
            if any(x.ziel == "zurueckgebucht" for x in bz.aktive(k, db)):
                continue
            gruende = []
            if hinweis_text:
                gruende.append("Verwendungszweck nennt Rücklastschrift/Rückbuchung")
            if u.gegen_iban and k.gegen_iban == u.gegen_iban:
                gruende.append("IBAN wie bei der Gutschrift")
            elif u.gegenpartei and _norm(k.gegenpartei) == name:
                gruende.append("Gegenseite wie bei der Gutschrift")
            if gruende:
                v = _vorschlag("ruecklastschrift", rest, gruende + [f"Gutschrift vom {k.buchungstag:%d.%m.%Y} über denselben Betrag"],
                               bezug_umsatz_id=k.id)
                v["bezug_text"] = f"{k.buchungstag:%d.%m.%Y} · {k.gegenpartei or '–'} · {k.verwendungszweck or ''}"[:200]
                hinzu(v)

    if not eingang:
        # Betrag und Datum allein sind das schwächste Signal: nach allen anderen Vorschlägen
        for v in schwache:
            hinzu(v)
        _doppelerfassung_kennzeichnen(ergebnis, vorhandene + schwache)

    rang = {"hoch": 0, "mittel": 1}
    geordnet = sorted(enumerate(ergebnis), key=lambda t: (not t[1].get("sicher"), rang[t[1]["staerke"]], -len(t[1]["gruende"]), t[0]))
    vorn = [v for _, v in geordnet if not v.get("nachrangig")]
    return (vorn + [v for _, v in geordnet if v.get("nachrangig")])[:8]


# --- Kontoabgleich ---

def _saldo(u: BankUmsatz) -> Decimal:
    """Saldo eines Umsatzes, der laut Abfrage einen Saldo hat."""
    if u.saldo is None:
        raise ValueError(f"Umsatz {u.id} hat keinen Saldo")
    return auf_cent(u.saldo)


def abgleich(db: Session, konto_id: int, von: Optional[date], bis: Optional[date]) -> dict:
    q = db.query(BankUmsatz).filter(BankUmsatz.bankkonto_id == konto_id)
    if von:
        q = q.filter(BankUmsatz.buchungstag >= von)
    if bis:
        q = q.filter(BankUmsatz.buchungstag <= bis)
    umsaetze = q.all()
    eingang = sum((auf_cent(u.betrag) for u in umsaetze if u.betrag > 0), NULL)
    ausgang = sum((auf_cent(u.betrag) for u in umsaetze if u.betrag < 0), NULL)
    je_ziel: dict[str, list] = {}
    offen_betrag = NULL
    offen_anzahl = teilweise = 0
    for u in umsaetze:
        aktive = bz.aktive(u, db)
        for z in aktive:
            eintrag = je_ziel.setdefault(z.ziel, [0, NULL])
            eintrag[0] += 1
            eintrag[1] += auf_cent(z.betrag) * (1 if u.betrag > 0 else -1)
        rest = abs(auf_cent(u.betrag)) - sum((auf_cent(z.betrag) for z in aktive), NULL)
        if rest > 0:
            offen_betrag += rest * (1 if u.betrag > 0 else -1)
            offen_anzahl += 1 if not aktive else 0
            teilweise += 1 if aktive else 0
    # Saldolücken: Zu jedem Umsatz mit Saldo muss es den Vorgänger-Saldo (Saldo − Betrag) geben, außer beim ersten.
    alle = db.query(BankUmsatz).filter(BankUmsatz.bankkonto_id == konto_id, BankUmsatz.saldo.isnot(None)).all()
    salden = {_saldo(u) for u in alle}
    ohne_vorgaenger = sorted((u for u in alle if _saldo(u) - auf_cent(u.betrag) not in salden), key=lambda u: (u.buchungstag, u.id))
    luecken = [{"umsatz_id": u.id, "buchungstag": u.buchungstag, "saldo_vorher_erwartet": float(_saldo(u) - auf_cent(u.betrag))}
               for u in ohne_vorgaenger[1:]
               if (not von or u.buchungstag >= von) and (not bis or u.buchungstag <= bis)]
    gruende = []
    if offen_anzahl or teilweise:
        gruende.append(f"{offen_anzahl + teilweise} Umsätze sind nicht vollständig zugeordnet.")
    if luecken:
        gruende.append(f"{len(luecken)} Lücke(n) im Saldo: Es fehlen vermutlich Umsätze.")
    if not alle:
        gruende.append("Keine Salden in den Importen; die Vollständigkeit lässt sich nicht prüfen. Abgleich trotzdem möglich.")
    mit_saldo = sorted(alle, key=lambda u: (u.buchungstag, u.id))
    return {
        "anzahl": len(umsaetze), "eingang": float(eingang), "ausgang": float(ausgang), "netto": float(eingang + ausgang),
        "je_ziel": [{"ziel": k, "text": bz.ZIEL_TEXT.get(k, k), "anzahl": v[0], "betrag": float(v[1])} for k, v in sorted(je_ziel.items())],
        "offen_anzahl": offen_anzahl, "teilweise_anzahl": teilweise, "offen_betrag": float(offen_betrag),
        "saldo_luecken": luecken,
        "erster_saldo": float(_saldo(mit_saldo[0]) - auf_cent(mit_saldo[0].betrag)) if mit_saldo else None,
        "letzter_saldo": float(ohne_luecke_ende(mit_saldo)) if mit_saldo else None,
        "kann_abschliessen": not (offen_anzahl or teilweise or luecken),
        "gruende": gruende,
    }


def ohne_luecke_ende(mit_saldo: list[BankUmsatz]) -> Decimal:
    """Saldo, auf den kein weiterer Umsatz aufbaut (Ende der Kette)."""
    vorgaenger = {_saldo(u) - auf_cent(u.betrag) for u in mit_saldo}
    enden = [u for u in mit_saldo if _saldo(u) not in vorgaenger]
    return _saldo(max(enden, key=lambda u: (u.buchungstag, u.id)) if enden else mit_saldo[-1])
