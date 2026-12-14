"""Mietübersicht je Vertrag für einen Monat (auf Basis des Mietkontos).

- Soll = gespeicherte Forderungen des Monats (taggenau bei Teilmonaten, 3.1).
- Ist = den Forderungen dieses Monats zugeordnete Zahlungen (3.3). Eine Zahlung
  zählt also für den Monat, dem sie zugeordnet ist, nicht für den Eingangsmonat.
- Fälligkeit nach 3.2; danach Status „ueberfaellig“ (nur Hinweis, kein Verzug).
- Noch nicht zugeordnete Mietzahlungen des Monats erscheinen als Hinweis.
- Rückstand: offene, fällige Forderungen aus Monaten vor dem angezeigten Monat.
  Der Status bleibt monatsbezogen; der Rückstand steht daneben (Pi-Test 22.11.2026).
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session, joinedload, selectinload

from app import zeitbasis
from app.geld import auf_cent
from app.models import Einheit, Forderung, Mietvertrag, MietvertragPartei, Zahlung, ZahlungZuordnung
from app.services import betriebskosten, mietkonto
from app.services.mietkonto import BEZEICHNUNG, NULL, fmt_datum, fmt_euro

# Für Aufrufer, die die frühere Hilfsfunktion nutzen
euro = auf_cent


@dataclass
class Zeile:
    vertrag: Mietvertrag
    forderungen: list[Forderung] = field(default_factory=list)
    soll: Optional[Decimal] = None
    ist: Decimal = NULL
    erlassen: Decimal = NULL
    abgeloest: Decimal = NULL
    kaution: Decimal = NULL
    sonstiges: Decimal = NULL
    unzugeordnet: Decimal = NULL
    guthaben: Decimal = NULL
    zufluss: Decimal = NULL
    rueckzahlungen: Decimal = NULL
    rueckstand: Decimal = NULL
    rueckstand_monate: int = 0
    rueckstand_seit: Optional[date] = None
    # Weitere fällige, offene Forderungen außerhalb der Monatsmiete (14.12.2026)
    rueckstand_nachzahlungen: Decimal = NULL  # Nachforderungen aus Betriebskostenabrechnungen
    rueckstand_titel: Decimal = NULL  # Zinsen und Kosten aus Titeln (Mahnwesen)
    faellig_am: Optional[date] = None
    zahlungen: list[Zahlung] = field(default_factory=list)
    status: str = "offen"
    hinweise: list[str] = field(default_factory=list)

    @property
    def rueckstand_gesamt(self) -> Decimal:
        """Alles Fällige und Offene außer der Miete des angezeigten Monats."""
        return self.rueckstand + self.rueckstand_nachzahlungen + self.rueckstand_titel

    @property
    def offen(self) -> Optional[Decimal]:
        return None if self.soll is None else self.soll - self.ist - self.erlassen - self.abgeloest


def monatsgrenzen(jahr: int, monat: int) -> tuple[date, date]:
    start = date(jahr, monat, 1)
    return start, mietkonto.monatsletzter(start)


def berechne(db: Session, jahr: int, monat: int, immobilie_id: int | None = None, heute: Optional[date] = None) -> list[Zeile]:
    start, ende = monatsgrenzen(jahr, monat)
    heute = heute or zeitbasis.heute()

    q = (
        db.query(Mietvertrag)
        .options(joinedload(Mietvertrag.parteien).joinedload(MietvertragPartei.mieter), joinedload(Mietvertrag.einheit).joinedload(Einheit.immobilie), joinedload(Mietvertrag.konditionen),
                 # 06.12.2026: Forderungen und Zahlungen samt Zuordnungen gebündelt laden (vorher je Vertrag und
                 # je Forderung eigene Abfragen; die Startseite brauchte im vollen E2E-Bestand rund 6 s).
                 selectinload(Mietvertrag.forderungen).selectinload(Forderung.zuordnungen).selectinload(ZahlungZuordnung.zahlung),
                 selectinload(Mietvertrag.forderungen).selectinload(Forderung.betriebskosten_abloesungen),
                 selectinload(Mietvertrag.zahlungen).selectinload(Zahlung.zuordnungen), selectinload(Mietvertrag.rueckzahlungen),
                 selectinload(Mietvertrag.weitere_einheiten))
        .filter(Mietvertrag.startdatum <= ende)
        .filter((Mietvertrag.enddatum.is_(None)) | (Mietvertrag.enddatum >= start))
    )
    if immobilie_id is not None:
        q = q.join(Einheit, Einheit.id == Mietvertrag.einheit_id).filter(Einheit.immobilie_id == immobilie_id)
    vertraege = q.all()

    from app.models_betriebskosten import BetriebskostenAbrechnung
    abrechnungen: dict[int, list] = {}
    if vertraege:
        for a in db.query(BetriebskostenAbrechnung).filter(
            BetriebskostenAbrechnung.mietvertrag_id.in_([v.id for v in vertraege]),
        ):
            abrechnungen.setdefault(a.mietvertrag_id, []).append(a)

    zeilen: list[Zeile] = []
    for v in vertraege:
        if v.konto_ab is not None and start < v.konto_ab:
            continue  # vor dem Stichtag führt Vermetris kein Mietkonto
        abgleich = mietkonto.abgleich_lesen(v, start)
        zeile = Zeile(vertrag=v)
        zeile.forderungen = sorted((f for f in v.forderungen if f.monat == start and f.typ not in (mietkonto.NK_NACHFORDERUNG, *mietkonto.TITELFORDERUNGEN)), key=lambda f: (f.von, f.typ))
        _, luecken = mietkonto.soll_berechnen(v, start)
        zeile.hinweise.extend(luecken)
        zeile.hinweise.extend(h for h in abgleich if f"{start:%m/%Y}" in h)

        zeile.zahlungen = sorted((z for z in v.zahlungen if start <= z.datum <= ende), key=lambda z: (z.datum, z.id))
        for z in zeile.zahlungen:
            art = z.art or "miete"
            if art in (mietkonto.ANFANGSGUTHABEN, "nk_nachzahlung", "nk_erstattung", "nk_aufrechnung", "nk_aufrechnung_aus"):
                continue
            if art == "kaution":
                zeile.kaution += auf_cent(z.betrag)
            elif art == "sonstiges":
                zeile.sonstiges += auf_cent(z.betrag)
            else:
                zeile.unzugeordnet += mietkonto.rest_der_zahlung(z)
        zeile.guthaben = mietkonto.guthaben(v)
        zeile.rueckzahlungen = sum((r.betrag for r in v.rueckzahlungen if start <= r.datum <= ende), NULL)
        zeile.zufluss = sum((mietkonto.mietzufluss(z) for z in zeile.zahlungen if z.art == "miete"), NULL) - zeile.rueckzahlungen
        if zeile.rueckzahlungen:
            zeile.hinweise.append(f"Rückzahlung an Mieter: {fmt_euro(zeile.rueckzahlungen)}.")
        frueher = [f for f in v.forderungen if f.typ not in (mietkonto.NK_NACHFORDERUNG, *mietkonto.TITELFORDERUNGEN) and f.monat < start and f.faellig_am <= heute and mietkonto.offen(f, heute) > 0]
        if frueher:
            zeile.rueckstand = sum((mietkonto.offen(f, heute) for f in frueher), NULL)
            zeile.rueckstand_monate = len({f.monat for f in frueher})
            zeile.rueckstand_seit = min(f.monat for f in frueher)
        for f in v.forderungen:
            if f.faellig_am <= heute and f.typ in (mietkonto.NK_NACHFORDERUNG, *mietkonto.TITELFORDERUNGEN):
                betrag = mietkonto.offen(f, heute)
                if betrag > 0:
                    if f.typ == mietkonto.NK_NACHFORDERUNG:
                        zeile.rueckstand_nachzahlungen += betrag
                    else:
                        zeile.rueckstand_titel += betrag

        if zeile.forderungen:
            zeile.soll = sum((auf_cent(f.betrag) for f in zeile.forderungen), NULL)
            zeile.ist = sum((mietkonto.summe_zugeordnet(f) for f in zeile.forderungen), NULL)
            zeile.erlassen = sum((mietkonto.summe_erlassen(f, heute) for f in zeile.forderungen), NULL)
            zeile.abgeloest = sum((mietkonto.summe_abgeloest(f, heute) for f in zeile.forderungen), NULL)
            if zeile.abgeloest:
                zeile.hinweise.append(f"Durch Betriebskostenabrechnung abgelöst: {fmt_euro(zeile.abgeloest)}.")
            if zeile.erlassen:
                zeile.hinweise.append(f"Von diesem Monat erlassen: {fmt_euro(zeile.erlassen)}.")
            zeile.faellig_am = min(f.faellig_am for f in zeile.forderungen)
            teil = [f for f in zeile.forderungen if f.tage < f.tage_im_monat]
            if teil:
                f0 = teil[0]
                zeile.hinweise.append(f"Teilmonat: {f0.tage} von {f0.tage_im_monat} Tagen ({fmt_datum(f0.von)}–{fmt_datum(f0.bis)}), taggenau berechnet.")
            offen = zeile.offen
            if offen is not None and offen < 0:
                zeile.hinweise.append(f"Überzahlung: {fmt_euro(-offen)} über das Soll dieses Monats hinaus (Guthaben zur Prüfung).")
            if offen == 0:
                zeile.status = "ausgeglichen" if zeile.erlassen else "bezahlt"
            elif zeile.faellig_am and heute > zeile.faellig_am:
                zeile.status = "ueberfaellig"
            else:
                zeile.status = "teilweise" if zeile.ist + zeile.erlassen > 0 else "offen"
        else:
            zeile.status = "kondition_fehlt"

        if zeile.kaution:
            zeile.hinweise.append(f"Kautionszahlung im Monat: {fmt_euro(zeile.kaution)} (Kautionskonto, nicht Miete).")
        if zeile.sonstiges:
            zeile.hinweise.append(f"Sonstige Zahlung im Monat: {fmt_euro(zeile.sonstiges)} (nicht als Miete gezählt).")
        if zeile.unzugeordnet:
            zeile.hinweise.append(f"{fmt_euro(zeile.unzugeordnet)} aus Zahlungen dieses Monats sind noch keiner Forderung zugeordnet.")
        if zeile.rueckstand:
            monate = "1 Monat" if zeile.rueckstand_monate == 1 else f"{zeile.rueckstand_monate} Monate"
            zeile.hinweise.append(
                f"Rückstand aus früheren Monaten: {fmt_euro(zeile.rueckstand)} ({monate}, ältester {zeile.rueckstand_seit:%m/%Y}). "
                "Einzelheiten im Mietkonto."
            )
        if zeile.rueckstand_nachzahlungen:
            zeile.hinweise.append(f"Offene Nachzahlung aus Betriebskostenabrechnungen: {fmt_euro(zeile.rueckstand_nachzahlungen)}.")
        if zeile.rueckstand_titel:
            zeile.hinweise.append(f"Offene Zinsen und Kosten aus Titeln: {fmt_euro(zeile.rueckstand_titel)}.")
        if v.kuendigung_zum is not None:
            durch = {"mieter": " durch den Mieter", "vermieter": " durch den Vermieter", "einvernehmlich": " einvernehmlich"}.get(v.kuendigung_durch or "", "")
            text = f"Mietvertrag gekündigt{durch} zum {fmt_datum(v.kuendigung_zum)}."
            if v.enddatum is None or v.enddatum != v.kuendigung_zum:
                text += " Das Vertragsende ist noch nicht auf diesen Termin gesetzt; bis dahin entstehen weiter Forderungen."
            zeile.hinweise.append(text)
        if zeile.status == "ueberfaellig":
            zeile.hinweise.append(f"Fällig war die Miete am {fmt_datum(zeile.faellig_am)}. Eine am Fälligkeitstag beauftragte Überweisung ist rechtzeitig.")
        for a in abrechnungen.get(v.id, []):
            hinweis = betriebskosten.saldo_veraltet_hinweis(a)
            if hinweis:
                zeile.hinweise.append(hinweis)
        zeilen.append(zeile)
    # Lesender Service – ausdrücklich kein commit/flush.
    zeilen.sort(key=lambda z: (z.vertrag.einheit.immobilie.name if z.vertrag.einheit and z.vertrag.einheit.immobilie else "", z.vertrag.id))
    return zeilen


def summen(zeilen: list[Zeile]) -> dict:
    return {
        "soll": sum((z.soll for z in zeilen if z.soll is not None), NULL),
        "ist": sum((z.ist for z in zeilen), NULL),
        "offen": sum((z.offen for z in zeilen if z.offen is not None), NULL),
        "rueckstand": sum((z.rueckstand for z in zeilen), NULL),
        "rueckstand_nachzahlungen": sum((z.rueckstand_nachzahlungen for z in zeilen), NULL),
        "rueckstand_titel": sum((z.rueckstand_titel for z in zeilen), NULL),
        "rueckstand_gesamt": sum((z.rueckstand_gesamt for z in zeilen), NULL),
        "guthaben": sum((z.guthaben for z in zeilen), NULL),
        "zufluss": sum((z.zufluss for z in zeilen), NULL),
        "rueckzahlungen": sum((z.rueckzahlungen for z in zeilen), NULL),
        "anzahl_vertraege": len(zeilen),
        "anzahl_je_status": dict(Counter(z.status for z in zeilen)),
    }


def position_text(f: Forderung) -> str:
    return BEZEICHNUNG.get(f.typ, f.typ)
