"""Kontoauszug zum Mietkonto (11.12.2026).

Alle Forderungen und Zahlungen eines Mietvertrags in zeitlicher Reihenfolge mit Soll, Haben
und laufendem Saldo – für den Überblick in schwierigen Fällen und als Unterlage für Mahnung,
Anwalt oder Gericht. Positiver Saldo: Der Mieter schuldet; negativer Saldo: Guthaben des Mieters.

Gebucht wird wie im Mietkonto:
- Soll: fällige Forderungen (Miete, Nebenkosten, Betriebskostennachforderung, Anfangssaldo),
  Auszahlungen bzw. Aufrechnungen eines Betriebskostenguthabens, Rücklastschriften.
- Haben: Zahlungen (soweit sie Forderungen dieses Vertrags tilgen oder nicht zugeordnet sind),
  Erlasse, durch eine Betriebskostenabrechnung abgelöste Vorauszahlungen, Guthaben aus einer
  Betriebskostenabrechnung.
Der Endsaldo entspricht dem Saldo des Mietkontos; weicht er ab, nennt der Auszug die Differenz.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session, selectinload

from app import zeitbasis
from app.geld import auf_cent
from app.models import Forderung, Mietvertrag, Zahlung, ZahlungZuordnung
from app.models_betriebskosten import BetriebskostenAbrechnung
from app.services import betriebskosten, mahnakte, mietkonto

NULL = Decimal("0.00")
AUSGLEICH_TEXT = {
    "erstattung": "Auszahlung Guthaben",
    "aufrechnung": "Guthaben aufgerechnet",
    "ruecklastschrift": "Rücklastschrift",
}
# Reihenfolge am selben Tag: erst entstehen Forderungen und Gutschriften, dann wird gezahlt
_REIHENFOLGE = {"anfang": 0, "forderung": 1, "abloesung": 2, "guthaben": 3, "erlass": 4, "zahlung": 5, "ausgleich": 6, "rueckzahlung": 7}


@dataclass
class Zeile:
    datum: date
    art: str
    text: str
    soll: Decimal = NULL
    haben: Decimal = NULL
    saldo: Decimal = NULL
    details: list[str] = field(default_factory=list)
    markierung: str | None = None
    mahnvorgaenge: list[dict] = field(default_factory=list)


def _monat(d: date) -> str:
    return f"{d.month:02d}/{d.year}"


def forderung_text(f) -> str:
    name = mietkonto.BEZEICHNUNG.get(f.typ, f.typ)
    if f.typ in mietkonto.KEINE_KONDITION:
        return name
    zeitraum = _monat(f.monat)
    if f.tage and f.tage_im_monat and f.tage != f.tage_im_monat:
        zeitraum += f" ({f.tage} von {f.tage_im_monat} Tagen)"
    return f"{name} {zeitraum}"


def mietkonto_saldo(db: Session, vertrag: Mietvertrag, stichtag: date) -> Decimal:
    """Saldo wie in der Mietkonto-Ansicht (app/api/miete.py, mietkonto_lesen)."""
    faellig = [f for f in vertrag.forderungen if f.faellig_am <= stichtag]
    offen_faellig = sum((mietkonto.offen(f) for f in faellig), NULL)
    erstattung = sum((max(-(betriebskosten.offen(a) or NULL), NULL)
                      for a in db.query(BetriebskostenAbrechnung).filter_by(mietvertrag_id=vertrag.id)), NULL)
    return offen_faellig - mietkonto.guthaben(vertrag) - erstattung


def laden(db: Session, vertrag_id: int) -> Mietvertrag | None:
    """Vertrag mit allem, was der Auszug liest, in wenigen Abfragen (statt je Forderung/Zahlung einzeln)."""
    zuordnung_mit_zahlung = selectinload(Forderung.zuordnungen).selectinload(ZahlungZuordnung.zahlung)
    return db.query(Mietvertrag).options(
        selectinload(Mietvertrag.forderungen).options(
            zuordnung_mit_zahlung, selectinload(Forderung.erlasse), selectinload(Forderung.betriebskosten_abloesungen),
        ),
        selectinload(Mietvertrag.zahlungen).selectinload(Zahlung.zuordnungen).selectinload(ZahlungZuordnung.forderung),
    ).filter(Mietvertrag.id == vertrag_id).one_or_none()


def _abrechnungen(db: Session, vertrag: Mietvertrag):
    return db.query(BetriebskostenAbrechnung).options(
        selectinload(BetriebskostenAbrechnung.fassungen), selectinload(BetriebskostenAbrechnung.ausgleiche),
    ).filter_by(mietvertrag_id=vertrag.id).all()


def _zeilen(db: Session, vertrag: Mietvertrag, bis: date) -> list[Zeile]:
    zeilen: list[Zeile] = []
    soll_cache: dict = {}
    tituliert = mahnakte.titulierte_forderungen(db, vertrag.id)
    titelverweise = {m.id: {"id": m.vorgang_id, "bezeichnung": m.vorgang.bezeichnung}
                    for z in vertrag.zahlungen for m in z.mahnzahlungen if m.gebucht_am is not None}
    # Die Quelle kann bei einer Sammelzahlung an einem anderen Vertrag hängen.
    titelverweise.update({m.id: {"id": m.vorgang_id, "bezeichnung": m.vorgang.bezeichnung}
                        for f in vertrag.forderungen if f.mahnzahlung_id is not None
                        for zu in f.zuordnungen for m in zu.zahlung.mahnzahlungen if m.id == f.mahnzahlung_id})
    eigene = {f.id for f in vertrag.forderungen}
    faellig = {f.id for f in vertrag.forderungen if f.faellig_am <= bis}

    for f in vertrag.forderungen:
        if f.id not in faellig:
            continue
        art = "anfang" if f.typ == mietkonto.ANFANGSSALDO else "forderung"
        verweise = tituliert.get(f.id, [])
        if f.mahnzahlung_id in titelverweise:
            verweise = [titelverweise[f.mahnzahlung_id]]
        z = Zeile(f.faellig_am, art, forderung_text(f), soll=auf_cent(f.betrag), mahnvorgaenge=verweise)
        rest = mietkonto.offen(f, bis)
        if rest > 0:
            z.details.append(f"davon noch offen: {mietkonto.fmt_euro(rest)}")
        # Abgleich mit den Konditionen (12.12.2026)
        if f.typ not in mietkonto.KEINE_KONDITION:
            p = mietkonto.laut_kondition(vertrag, f, soll_cache)
            if p is None:
                z.markierung = "kondition"
                z.details.append("Achtung: passt zu keiner aktuellen Kondition – womöglich doppelt")
            elif p.betrag != auf_cent(f.betrag):
                z.markierung = "kondition"
                z.details.append(f"Achtung: laut Kondition {mietkonto.fmt_euro(p.betrag)}")
        zeilen.append(z)
        for e in f.erlasse:
            if e.wirksam_am <= bis:
                text = f"Erlass: {forderung_text(f)}" + (f" ({e.grund})" if e.grund else "")
                zeilen.append(Zeile(e.wirksam_am, "erlass", text, haben=auf_cent(e.betrag)))
        for a in f.betriebskosten_abloesungen:
            if a.wirksam_am > bis or (a.aufgehoben_am is not None and a.aufgehoben_am <= bis):
                continue
            betrag = mietkonto.abgeloest_wirksam(a, bis)
            if betrag > 0:
                zeilen.append(Zeile(a.wirksam_am, "abloesung",
                                    f"{forderung_text(f)} durch Betriebskostenabrechnung abgelöst", haben=betrag,
                                    markierung="abloesung"))

    # Zahlungen: eigene (mit nicht zugeordnetem Rest) und fremde, die Forderungen dieses Vertrags tilgen
    zahlungen = {z.id: z for z in vertrag.zahlungen if mietkonto.tilgt_forderungen(z)}
    for f in vertrag.forderungen:
        for zo in f.zuordnungen:
            zahlungen.setdefault(zo.zahlung.id, zo.zahlung)
    for zahlung in zahlungen.values():
        if zahlung.datum > bis:
            continue
        haben, details, kuenftig = NULL, [], NULL
        for zo in sorted(zahlung.zuordnungen, key=lambda x: (x.forderung.monat, x.forderung.typ)):
            betrag = auf_cent(zo.betrag)
            if zo.forderung_id not in eigene:
                details.append(f"{mietkonto.fmt_euro(betrag)} für einen anderen Vertrag")
            elif zo.forderung_id not in faellig:
                kuenftig += betrag
            else:
                haben += betrag
                details.append(f"→ {forderung_text(zo.forderung)}: {mietkonto.fmt_euro(betrag)}")
        if zahlung.mietvertrag_id == vertrag.id:
            rest = mietkonto.rest_vor_rueckzahlung(zahlung)
            if rest > 0:
                haben += rest
                details.append(f"nicht zugeordnet (Guthaben): {mietkonto.fmt_euro(rest)}")
        if kuenftig > 0:
            details.append(f"{mietkonto.fmt_euro(kuenftig)} für spätere Monate (noch nicht fällig)")
        art = zahlung.art or "miete"
        text = {
            mietkonto.NK_AUFRECHNUNG: "Aufrechnung mit Betriebskostenguthaben",
            mietkonto.NK_NACHZAHLUNG: "Zahlung Betriebskostennachforderung",
            mietkonto.ANFANGSGUTHABEN: "Anfangsguthaben",
        }.get(art, "Zahlung")
        if zahlung.mietvertrag_id != vertrag.id:
            text += " (Sammelzahlung eines anderen Vertrags)"
        if zahlung.kommentar:
            details.insert(0, zahlung.kommentar.strip())
        verweise = {m.vorgang_id: {"id": m.vorgang_id, "bezeichnung": m.vorgang.bezeichnung}
                    for m in zahlung.mahnzahlungen if m.gebucht_am is not None}
        zeilen.append(Zeile(zahlung.datum, "zahlung", text, haben=haben, details=details,
                            mahnvorgaenge=list(verweise.values())))

    # Betriebskostenabrechnungen: Guthaben und dessen Auszahlung bzw. Aufrechnung
    for a in _abrechnungen(db, vertrag):
        f = betriebskosten.wirksame_fassung(a)
        if f is None:
            continue
        stand = f.zugegangen_am or (f.uebernommen_am.date() if f.uebernommen_am else a.bis)
        if f.saldo < 0 and stand <= bis:
            zeilen.append(Zeile(stand, "guthaben", f"Guthaben aus Betriebskostenabrechnung {a.von.year}",
                                haben=auf_cent(-f.saldo)))
        for au in a.ausgleiche:
            if au.storniert_am is not None or au.art == "nachzahlung" or au.datum > bis:
                continue
            text = f"{AUSGLEICH_TEXT.get(au.art, au.art)} (Betriebskostenabrechnung {a.von.year})"
            zeilen.append(Zeile(au.datum, "ausgleich", text, soll=auf_cent(au.betrag),
                                details=[au.notiz.strip()] if au.notiz else []))
    for rueckzahlung in vertrag.rueckzahlungen:
        if rueckzahlung.datum <= bis:
            zeilen.append(Zeile(rueckzahlung.datum, "rueckzahlung", "Rückzahlung an Mieter",
                               soll=rueckzahlung.betrag, details=[rueckzahlung.grund]))
    return zeilen


def erstellen(db: Session, vertrag: Mietvertrag, von: date | None = None, bis: date | None = None) -> dict:
    bis = bis or zeitbasis.heute()
    zeilen = sorted(_zeilen(db, vertrag, bis), key=lambda z: (z.datum, _REIHENFOLGE[z.art]))
    saldo = NULL
    vorher = NULL
    ausgabe: list[Zeile] = []
    for z in zeilen:
        saldo += z.soll - z.haben
        z.saldo = saldo
        if von is not None and z.datum < von:
            vorher = saldo
            continue
        ausgabe.append(z)
    if von is not None and vorher != NULL:
        ausgabe.insert(0, Zeile(von - timedelta(days=1), "vortrag", "Saldovortrag", saldo=vorher))
    # Soll und Haben sind Summen des Zeitraums; Endsaldo = Vortrag + Soll − Haben

    hinweise = []
    abweichend = [z for z in ausgabe if z.markierung == "kondition"]
    if abweichend:
        hinweise.append(f"{len(abweichend)} Forderung(en) weichen von den Konditionen ab (mit „Achtung“ markiert). Im Mietkonto "
                        "lassen sie sich mit „An Kondition angleichen“ korrigieren.")
    abgeloest = sum((z.haben for z in ausgabe if z.art == "abloesung"), NULL)
    erlassen = sum((z.haben for z in ausgabe if z.art == "erlass"), NULL)
    if abgeloest or erlassen:
        hinweise.append(f"Im Zeitraum durch Betriebskostenabrechnungen abgelöst: {mietkonto.fmt_euro(abgeloest)}, "
                        f"erlassen: {mietkonto.fmt_euro(erlassen)}. Abgelöste Vorauszahlungen sind nur noch über den "
                        "Saldo der Abrechnung geschuldet.")
    if bis >= zeitbasis.heute():
        konto = mietkonto_saldo(db, vertrag, bis)
        if konto != saldo:
            hinweise.append(
                f"Der Saldo des Auszugs weicht um {mietkonto.fmt_euro(saldo - konto)} vom Mietkonto ab "
                f"({mietkonto.fmt_euro(konto)}). Bitte die Buchungen prüfen.")
    hinweise.append("Zinsen, Mahn-, Gerichts- und Anwaltskosten sind nicht enthalten. Teilzahlungen auf eine "
                    "titulierte Forderung werden rechtlich zuerst auf Kosten und Zinsen angerechnet (§ 367 BGB); "
                    "der Auszug ordnet sie so zu, wie sie im Mietkonto zugeordnet sind.")
    mieter = vertrag.mieter
    return {
        "mietvertrag_id": vertrag.id,
        "mieter": f"{mieter.vorname} {mieter.nachname}".strip() if mieter else None,
        "objekt": vertrag.einheit.immobilie.adresse if vertrag.einheit and vertrag.einheit.immobilie else None,
        "von": von,
        "bis": bis,
        "zeilen": [
            {"datum": z.datum, "art": z.art, "markierung": z.markierung, "text": z.text, "soll": float(z.soll),
             "haben": float(z.haben), "saldo": float(z.saldo), "details": z.details, "mahnvorgaenge": z.mahnvorgaenge}
            for z in ausgabe
        ],
        "summen": {
            "vortrag": float(vorher),
            "soll": float(sum((z.soll for z in ausgabe), NULL)),
            "haben": float(sum((z.haben for z in ausgabe), NULL)),
            "saldo": float(saldo),
        },
        "hinweise": hinweise,
    }
