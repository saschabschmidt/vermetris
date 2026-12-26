"""Bestätigte Abrechnungsfassungen und ihre Ausgleiche im Mietkonto."""

from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import NoReturn

from fastapi import HTTPException
from pydantic_core import to_jsonable_python
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import zeitbasis
from app.db import sqlite_schreibsperre
from app.geld import auf_cent
from app.models import Forderung, Mietvertrag, Zahlung
from app.models_betriebskosten import (
    BetriebskostenAbloesung as Abloesung,
    BetriebskostenAbrechnung as Abrechnung,
    BetriebskostenAusgleich as Ausgleich,
    BetriebskostenFassung as Fassung,
    BetriebskostenQuellbeleg as Quellbeleg,
)
from app.models_extensions import BankZuordnung, Dokument, EigentumsAnteil, Eigentuemer
from app.services import konditionen, mietkonto
from app.services.audit import akteur_benutzer_id, protokollieren
from app.services.feiertage import ist_werktag
from app.zugriff_zeit import eigene_einheitsfenster, fenster_umfasst

NULL = mietkonto.NULL
NACHFORDERUNG = mietkonto.NK_NACHFORDERUNG
NACHZAHLUNG = mietkonto.NK_NACHZAHLUNG
ERSTATTUNG = "nk_erstattung"
AUFRECHNUNG = mietkonto.NK_AUFRECHNUNG
AUFRECHNUNG_ERSTATTUNG = "nk_aufrechnung_aus"
KASSENARTEN = (NACHZAHLUNG, ERSTATTUNG)
STEUERARTEN = ("miete", "sonstiges", *KASSENARTEN, AUFRECHNUNG, AUFRECHNUNG_ERSTATTUNG)
DOKUMENTFELDER = ("anschreiben_id", "abrechnung_dokument_id", "heizkosten_id", "zugangsnachweis_id", "glasfaser_beleg_id")


def _fehler(detail: str, code: int = 422) -> NoReturn:
    raise HTTPException(code, detail)


def jahresfrist(tag: date, land: str | None = None) -> date:
    """Zwölf Monate nach §§ 187–188 BGB mit Werktagsregel nach § 193 BGB.

    Für die Abrechnungsfrist nach § 556 Abs. 3 BGB siehe LG Hamburg, 316 S 77/16, Rn. 105.
    """
    jahr = tag.year + 1
    frist = date(jahr, tag.month, min(tag.day, monthrange(jahr, tag.month)[1]))
    while not ist_werktag(frist, land):
        frist += timedelta(days=1)
    return frist


def frist(a: Abrechnung) -> date:
    return jahresfrist(a.bis, a.einheit.immobilie.bundesland)


def wirksame_fassung(a: Abrechnung) -> Fassung | None:
    return next((f for f in reversed(a.fassungen) if f.uebernommen_am is not None), None)


def _glasfaser_pruefen(f: Fassung) -> list[str]:
    g = f.glasfaser
    if not g:
        return []
    ergebnis = []
    if not f.glasfaser_beleg_id or any(g.get(feld) is None for feld in (
        "betrag_jahr", "betrag_gesamt", "errichtet_am", "erhebung_von", "erhebung_bis",
    )):
        ergebnis.append("Glasfaser: Beleg, Beträge oder Zeitangaben fehlen.")
    if g.get("betrag_jahr") is not None and Decimal(g["betrag_jahr"]) > 60:
        ergebnis.append("Glasfaser: Die Jahreshöchstgrenze von 60 € je Wohneinheit ist überschritten.")
    gesamt = Decimal(g["betrag_gesamt"]) if g.get("betrag_gesamt") is not None else NULL
    if gesamt > 540:
        ergebnis.append("Glasfaser: Die Gesamthöchstgrenze von 540 € je Wohneinheit ist überschritten.")
    if gesamt > 300 and not g.get("nachweis"):
        ergebnis.append("Glasfaser: Bei Gesamtkosten über 300 € ist die Begründung der aufwändigen Maßnahme zu prüfen.")
    if g.get("errichtet_am") and not "2015-01-01" <= g["errichtet_am"] <= "2027-12-31":
        ergebnis.append("Glasfaser: Das Errichtungsdatum liegt außerhalb des § 72 Abs. 7 TKG.")
    if g.get("errichtet_am") and "2015-01-01" <= g["errichtet_am"] < "2021-12-01":
        ergebnis.append("Glasfaser: Bei dieser Altanlage Gestattungsvertrag, Erhebungsbeginn und anteilige Kürzung prüfen.")
    if g.get("erhebung_von") and g.get("erhebung_bis"):
        von, bis = date.fromisoformat(g["erhebung_von"]), date.fromisoformat(g["erhebung_bis"])
        def grenze(jahre: int) -> date:
            jahr = von.year + jahre
            return date(jahr, von.month, min(von.day, monthrange(jahr, von.month)[1]))
        if bis < von or bis >= grenze(9):
            ergebnis.append("Glasfaser: Der Erhebungszeitraum ist widersprüchlich oder überschreitet neun Jahre.")
        elif bis >= grenze(5):
            ergebnis.append("Glasfaser: Die Verlängerung über fünf Jahre braucht einen Refinanzierungsnachweis.")
    if g.get("freie_anbieterwahl") is not True:
        ergebnis.append("Glasfaser: Freie Anbieterwahl prüfen.")
    if g.get("modernisierungserhoehung") and g.get("schon_umgelegt"):
        ergebnis.append("Glasfaser: Für dieselbe Maßnahme schließt die Umlage des Entgelts eine Modernisierungsmieterhöhung aus.")
    return ergebnis


def offene_pruefpunkte(a: Abrechnung, f: Fassung) -> list[str]:
    hinweise = []
    if not (f.anschreiben_id and f.abrechnung_dokument_id):
        hinweise.append("Anschreiben oder Abrechnung fehlt. Bei Altunterlagen den Grund dokumentieren.")
    if f.zugegangen_am is None:
        hinweise.append("Der Zugang der Abrechnung ist offen.")
    elif f.zugegangen_am > frist(a):
        hinweise.append("Der Zugang liegt nach der Abrechnungsfrist.")
    if a.mietvertrag.nebenkosten_art not in (None, "vorauszahlung"):
        hinweise.append("Der Vertrag führt keine Betriebskostenvorauszahlungen.")
    if a.mietvertrag.konto_ab and a.mietvertrag.konto_ab > f.nutzung_von:
        hinweise.append("Die gespeicherte Zahlungshistorie beginnt innerhalb oder nach diesem Zeitraum.")
    return hinweise + _glasfaser_pruefen(f)


def abrechnung_lesen(db: Session, ident: int, *, sperren: bool = False) -> Abrechnung:
    q = db.query(Abrechnung).filter_by(id=ident)
    if sperren:
        sqlite_schreibsperre(db)
        q = q.with_for_update().populate_existing()
    a = q.one_or_none()
    if a is None:
        _fehler("Betriebskostenabrechnung nicht gefunden.", 404)
    return a


def _vertrag_sperren(db: Session, vertrag_id: int) -> Mietvertrag:
    sqlite_schreibsperre(db)
    v = db.query(Mietvertrag).filter_by(id=vertrag_id).with_for_update().populate_existing().one_or_none()
    if v is None:
        _fehler("Mietvertrag nicht gefunden.", 404)
    return v


def _beleg(db: Session, vertrag_id: int, ident: int | None) -> None:
    if ident is None:
        return
    dok = db.query(Dokument).filter_by(id=ident).with_for_update().populate_existing().one_or_none()
    if dok is None or dok.geloescht_am is not None or (dok.objekt_typ, dok.objekt_id) != ("mietvertrag", vertrag_id):
        _fehler("Der Beleg muss ein vorhandenes Dokument dieses Mietvertrags sein.")


def dokumentreferenz(ident):
    return or_(
        *(getattr(Fassung, feld) == ident for feld in DOKUMENTFELDER),
        Fassung.id.in_(select(Quellbeleg.fassung_id).where(Quellbeleg.dokument_id == ident)),
    )


def beleg_in_verwendung(db: Session, ident: int) -> bool:
    return (
        db.scalar(select(Fassung.id).where(dokumentreferenz(ident)).limit(1)) is not None
        or db.scalar(select(Ausgleich.id).where(Ausgleich.beleg_id == ident).limit(1)) is not None
    )


def beleg_fassungen(db: Session, ident: int) -> list[Fassung]:
    ausgleich = select(Ausgleich.abrechnung_id).where(Ausgleich.beleg_id == ident)
    return list(db.scalars(select(Fassung).where(
        or_(dokumentreferenz(ident), Fassung.abrechnung_id.in_(ausgleich))
    )))


def _belegfreigabe_neu_pruefen(db: Session, ident: int) -> None:
    from app.zugriff_dokumente import widerrufen

    widerrufen(db, ident, akteur_benutzer_id.get())


def _abrechnungszeitraum_pruefen(vertrag: Mietvertrag, von: date, bis: date) -> None:
    if not von <= bis <= zeitbasis.heute() or (bis - von).days >= 366:
        _fehler("Der Abrechnungszeitraum muss abgeschlossen sein und darf höchstens ein Jahr umfassen.")
    if vertrag.startdatum > bis or (vertrag.enddatum and vertrag.enddatum < von):
        _fehler("Mietvertrag und Abrechnungszeitraum müssen sich überschneiden.")


def _nutzungszeitraum(vertrag: Mietvertrag, von: date, bis: date,
                      nutzung_von: date | None, nutzung_bis: date | None) -> tuple[date, date]:
    fruehestens = max(von, vertrag.startdatum)
    spaetestens = min(bis, vertrag.enddatum or bis)
    anfang, ende = nutzung_von or fruehestens, nutzung_bis or spaetestens
    if not fruehestens <= anfang <= ende <= spaetestens:
        _fehler("Der Nutzungszeitraum muss innerhalb von Abrechnungszeitraum und Mietvertrag liegen.")
    return anfang, ende


def vorauszahlungen_vorschlagen(vertrag: Mietvertrag, von: date, bis: date, umfang: str, *,
                                nutzung_von: date | None = None, nutzung_bis: date | None = None,
                                abrechnungsdatum: date | None = None) -> tuple[Decimal | None, str | None]:
    """Betrag aus dem Mietkonto für „Abrechnung erfassen“ und „Abrechnung erstellen“.

    Der Hinweis nennt nur den Grund; was dann einzutragen ist, sagt der jeweilige Dialog.
    """
    from app.services.betriebskosten_berechnung import zahlungszuordnungen

    _abrechnungszeitraum_pruefen(vertrag, von, bis)
    anfang, ende = _nutzungszeitraum(vertrag, von, bis, nutzung_von, nutzung_bis)
    if abrechnungsdatum is not None and not bis <= abrechnungsdatum <= zeitbasis.heute():
        _fehler("Das Ausstellungsdatum muss zwischen Periodenende und heute liegen.")
    if umfang != "gesamt":
        return None, "Das Mietkonto führt Vorauszahlungen gemeinsam, nicht getrennt nach Betriebs- und Heizkosten."
    if vertrag.nebenkosten_art not in (None, "vorauszahlung"):
        return None, "Der Vertrag führt keine Betriebskostenvorauszahlungen."
    if mietkonto.kontobeginn(vertrag) > ende:
        return None, "Der Zeitraum liegt vor Beginn des Mietkontos."
    if any(
        f.typ == "nk_vorauszahlung" and f.von <= ende and f.bis >= anfang
        and not anfang <= f.von <= f.bis <= ende and f.zuordnungen
        for f in vertrag.forderungen
    ):
        return None, "Der Nutzungszeitraum schneidet eine bezahlte Vorauszahlungsforderung."

    betrag = sum((z.betrag for z in zahlungszuordnungen(vertrag, anfang, ende)
                  if abrechnungsdatum is None or z.zahlungsdatum <= abrechnungsdatum), NULL)
    hinweis = None
    if mietkonto.kontobeginn(vertrag) > anfang:
        hinweis = "Das Mietkonto beginnt innerhalb des Nutzungszeitraums. Bitte die Vorauszahlungen mit der Abrechnung abgleichen."
    elif betrag == 0:
        hinweis = "Für diesen Zeitraum sind keine Vorauszahlungen zugeordnet."
    return betrag, hinweis


def _fassung_erstellen(db: Session, a: Abrechnung, daten: dict) -> Fassung:
    v = a.mietvertrag
    von, bis = _nutzungszeitraum(v, a.von, a.bis, daten.pop("nutzung_von", None), daten.pop("nutzung_bis", None))
    quellbeleg_ids = daten.pop("quellbeleg_ids", [])
    for ident in quellbeleg_ids:
        _belegfreigabe_neu_pruefen(db, ident)
    for ident in sorted({wert for feld in DOKUMENTFELDER if (wert := daten.get(feld)) is not None}):
        _beleg(db, v.id, ident)
        _belegfreigabe_neu_pruefen(db, ident)
    terminfolge = [daten.get(feld) for feld in ("abrechnungsdatum", "versandt_am", "zugegangen_am", "faellig_am")]
    bekannte = [d for d in terminfolge if d is not None]
    if bekannte != sorted(bekannte) or any(d and d > zeitbasis.heute() for d in terminfolge[:3]):
        _fehler("Abrechnung, Versand, Zugang und Fälligkeit müssen zeitlich zusammenpassen.")
    if any(d is not None and d < a.bis for d in bekannte):
        _fehler("Die Abrechnung kann frühestens am Ende des Abrechnungszeitraums erteilt werden.")
    saldo = auf_cent(daten.get("saldo"))
    kosten, voraus = daten.get("kosten"), daten.get("vorauszahlungen")
    if kosten is not None and voraus is not None:
        ergebnis = auf_cent(kosten) - auf_cent(voraus)
        if saldo is not None and ergebnis != saldo:
            _fehler("Kosten abzüglich angerechneter Vorauszahlungen müssen den erfassten Saldo ergeben.")
        saldo = ergebnis
    if saldo is None:
        _fehler("Bitte Kostenanteil und angerechnete Vorauszahlungen angeben.")
    daten["saldo"] = saldo
    if daten.get("nur_zahlungshistorie") and (saldo <= 0 or not daten.get("pruefvermerk")):
        _fehler("Die reine Zahlungshistorie benötigt einen positiven externen Saldo und einen Prüfvermerk.")
    if daten.get("vermieter_id") is not None and db.get(Eigentuemer, daten["vermieter_id"]) is None:
        _fehler("Der zuständige Vermieter wurde nicht gefunden.")
    if a.fassungen and not daten.get("korrekturgrund"):
        _fehler("Bitte einen Grund für die neue Fassung angeben.")
    if daten.get("glasfaser") is not None:
        daten["glasfaser"] = to_jsonable_python(daten["glasfaser"])
    f = Fassung(
        einheiten_ids=sorted({a.einheit_id, *v.einheit_ids}),
        nummer=len(a.fassungen) + 1, nutzung_von=von, nutzung_bis=bis,
        erstellt_am=zeitbasis.jetzt(),
        quellbelege=[Quellbeleg(dokument_id=ident) for ident in quellbeleg_ids], **daten,
    )
    a.fassungen.append(f)
    db.flush()
    protokollieren(db, f, "angelegt", "Fassung der Betriebskostenabrechnung erfasst.")
    return f


def anlegen(db: Session, vertrag_id: int, *, von: date, bis: date, umfang: str,
            einheit_id: int | None, fassung: dict, herkunft: str = "extern") -> Abrechnung:
    v = _vertrag_sperren(db, vertrag_id)
    _abrechnungszeitraum_pruefen(v, von, bis)
    if einheit_id is None and len(v.einheit_ids) > 1:
        _fehler("Bitte die Einheit für die finanzielle Zuordnung angeben.")
    einheit_id = einheit_id or v.einheit_id
    if einheit_id not in v.einheit_ids:
        _fehler("Die Einheit gehört nicht zu diesem Mietvertrag.")
    q = db.query(Abrechnung.id).filter(
        Abrechnung.mietvertrag_id == v.id, Abrechnung.von <= bis, Abrechnung.bis >= von,
    )
    if umfang != "gesamt":
        q = q.filter(Abrechnung.umfang.in_(("gesamt", umfang)))
    if q.first() is not None:
        _fehler("Für diesen Zeitraum und Kostenumfang gibt es bereits eine Abrechnung.", 409)
    a = Abrechnung(mietvertrag=v, einheit_id=einheit_id, von=von, bis=bis, umfang=umfang, herkunft=herkunft)
    db.add(a)
    _fassung_erstellen(db, a, fassung)
    return a


def neue_fassung(db: Session, a: Abrechnung, fassung: dict) -> None:
    v = _vertrag_sperren(db, a.mietvertrag_id)
    if a.einheit_id not in v.einheit_ids:
        _fehler("Die zugeordnete Einheit gehört nicht mehr zum Vertrag. Bitte den Vorgang prüfen.", 409)
    letzte = a.fassungen[-1]
    if letzte.berechnung is not None and "berechnung" not in fassung:
        fest = ("saldo", "kosten", "vorauszahlungen", "nutzung_von", "nutzung_bis", "abrechnungsdatum",
                "anschreiben_id", "abrechnung_dokument_id", "heizkosten_id", "vorschuss_neu", "vorschuss_ab",
                "vorschuss_grund", "nur_zahlungshistorie")
        if any(fassung.get(feld) != getattr(letzte, feld) for feld in fest):
            _fehler("Beträge und erzeugte Belege können nur durch eine neue Berechnung geändert werden.")
        fassung["berechnung"] = letzte.berechnung
        fassung["quellbeleg_ids"] = [beleg.dokument_id for beleg in letzte.quellbelege]
    _fassung_erstellen(db, a, fassung)


def zahlungseingang(a: Abrechnung) -> Decimal:
    return mietkonto.summe_zugeordnet(a.forderung) if a.forderung is not None else NULL


@dataclass(frozen=True)
class Titeltilgung:
    vorgang_id: int
    bezeichnung: str
    betrag: Decimal
    zuletzt_am: date


def titeltilgungen(a: Abrechnung) -> list[Titeltilgung]:
    """Fasst die gebuchten Anteile dieser Nachforderung je Mahnvorgang zusammen."""
    if a.forderung is None:
        return []
    gruppen: dict[int, Titeltilgung] = {}
    for zu in a.forderung.zuordnungen:
        if zu.methode != "mahnwesen" or zu.mahnzahlung is None:
            continue
        vorgang = zu.mahnzahlung.vorgang
        bisher = gruppen.get(vorgang.id)
        tag = zu.mahnzahlung.datum
        gruppen[vorgang.id] = Titeltilgung(
            vorgang.id, vorgang.bezeichnung,
            zu.betrag + (bisher.betrag if bisher else NULL),
            max(tag, bisher.zuletzt_am) if bisher else tag,
        )
    return sorted(gruppen.values(), key=lambda t: t.vorgang_id)


def ausgezahlt(a: Abrechnung) -> Decimal:
    return sum((z.betrag for z in a.ausgleiche if z.storniert_am is None and z.art != "nachzahlung"), NULL)


def offen(a: Abrechnung) -> Decimal | None:
    """Saldo aus Vermietersicht. Positiv = Nachforderung, negativ = Guthaben."""
    f = wirksame_fassung(a)
    if f is None:
        return None
    rest = f.saldo - zahlungseingang(a) + ausgezahlt(a)
    return min(rest, NULL) if f.nur_zahlungshistorie else rest


def eingang_buchbar(a: Abrechnung) -> Decimal:
    f = wirksame_fassung(a)
    return max(f.saldo - zahlungseingang(a) + ausgezahlt(a), NULL) if f else NULL


def _forderung_aktualisieren(db: Session, a: Abrechnung, belegter_eingang: Decimal = NULL) -> None:
    f = wirksame_fassung(a)
    if f is None:
        return
    bezahlt = zahlungseingang(a)
    betrag = bezahlt + belegter_eingang if f.nur_zahlungshistorie else max(bezahlt, f.saldo + ausgezahlt(a), NULL)
    if a.forderung is None and betrag <= 0:
        return
    if a.forderung is None:
        a.forderung = Forderung(
            mietvertrag_id=a.mietvertrag_id, einheit_id=a.einheit_id,
            typ=NACHFORDERUNG, monat=mietkonto.monatserster(a.bis), von=f.nutzung_von, bis=f.nutzung_bis,
            tage=(f.nutzung_bis - f.nutzung_von).days + 1, tage_im_monat=0, erstellt_am=zeitbasis.jetzt(),
        )
    a.forderung.betrag = betrag
    # Die im Anschreiben eingeräumte Zahlungsfrist läuft ab Zugang; vorher entstehen keine Verzugszinsen
    frist_tage = ((f.berechnung or {}).get("eingabe") or {}).get("zahlungsfrist_tage") or 0
    nach_frist = f.zugegangen_am + timedelta(days=frist_tage) if f.zugegangen_am else None
    a.forderung.faellig_am = f.faellig_am or nach_frist or f.uebernommen_am.date()
    a.forderung.von, a.forderung.bis = f.nutzung_von, f.nutzung_bis
    a.forderung.tage = (f.nutzung_bis - f.nutzung_von).days + 1


def abloesbare_forderungen(a: Abrechnung) -> list[tuple[Forderung, Decimal]]:
    bisher = wirksame_fassung(a)
    geloest = ({b.forderung_id: mietkonto.abgeloest_wirksam(b) for b in bisher.abloesungen if b.aufgehoben_am is None}
               if bisher else {})
    kandidaten = []
    fassung = a.fassungen[-1]
    for f in a.mietvertrag.forderungen:
        if f.typ == "nk_vorauszahlung" and fassung.nutzung_von <= f.von <= f.bis <= fassung.nutzung_bis:
            betrag = mietkonto.offen(f) + geloest.get(f.id, NULL)
            if betrag > 0:
                kandidaten.append((f, betrag))
    return sorted(kandidaten, key=lambda eintrag: (eintrag[0].von, eintrag[0].id))


def saldo_veraltet(a: Abrechnung) -> Decimal | None:
    """Nachträglich zugeordnete Vorauszahlungen seit der Übernahme:
    Summe(Ablösung.betrag − wirksamer Ablösungsbetrag) der aktiven Ablösungen.
    > 0 heißt: Zahlungen mit Datum ≤ Zugang wurden nachträglich zugeordnet, der
    Saldo der wirksamen Fassung ist veraltet."""
    f = wirksame_fassung(a)
    if f is None:
        return None
    betrag = sum((auf_cent(b.betrag) - mietkonto.abgeloest_wirksam(b)
                 for b in f.abloesungen if b.aufgehoben_am is None), NULL)
    if betrag <= 0:
        return None
    if f.berechnung is None and f.vorauszahlungen is not None:
        # Erfasste Abrechnung: Der Saldo stammt aus dem Dokument. Veraltet ist er nur,
        # wenn im Mietkonto inzwischen mehr Vorauszahlungen gebucht sind, als die Fassung anrechnet.
        # Rechnet das Dokument mehr an, als gebucht ist, gilt das Dokument (die übrigen Vorauszahlungen
        # sind abgelöst) – kein Hinweis.
        gebucht = _gebuchte_vorauszahlungen(a, f)
        if gebucht is None:
            return betrag
        differenz = gebucht - auf_cent(f.vorauszahlungen)
        return differenz if differenz > 0 else None
    return betrag


def _gebuchte_vorauszahlungen(a: Abrechnung, f: Fassung) -> Decimal | None:
    """Vorauszahlungen im Mietkonto für die Fassung, wie sie der Erfassungsdialog vorschlägt."""
    try:
        betrag, _ = vorauszahlungen_vorschlagen(
            a.mietvertrag, a.von, a.bis, a.umfang, nutzung_von=f.nutzung_von, nutzung_bis=f.nutzung_bis,
            abrechnungsdatum=f.abrechnungsdatum or f.zugegangen_am,  # ohne Abrechnungsdatum: Stand bei Zugang
        )
    except HTTPException:
        return None
    return None if betrag is None else auf_cent(betrag)


def saldo_veraltet_hinweis(a: Abrechnung) -> str | None:
    betrag = saldo_veraltet(a)
    if betrag is None:
        return None
    return (f"Betriebskostenabrechnung {a.von.year}: Seit der Übernahme wurden Vorauszahlungen von "
            f"{mietkonto.fmt_euro(betrag)} nachträglich zugeordnet – Saldo veraltet, bitte an der Abrechnung korrigieren.")


def abgeloeste_vorauszahlungen(db: Session, vertrag: Mietvertrag) -> list[dict]:
    """NK-Vorauszahlungen mit aktiver Ablösung je Monat, mit Wirksamkeitsdatum und Abrechnungsbezug."""
    treffer = []
    for f in vertrag.forderungen:
        if f.typ != "nk_vorauszahlung":
            continue
        for abloesung in f.betriebskosten_abloesungen:
            if abloesung.aufgehoben_am is None:
                treffer.append((f.monat, abloesung.fassung.abrechnung_id, abloesung.wirksam_am))
                break
    jahre = {a_id: jahr for a_id, jahr in db.query(Abrechnung.id, Abrechnung.von).filter(
        Abrechnung.id.in_({t[1] for t in treffer}))} if treffer else {}
    return sorted(
        ({"monat": monat, "abrechnung_id": a_id, "jahr": jahre[a_id].year, "wirksam_am": wirksam}
         for monat, a_id, wirksam in treffer),
        key=lambda e: (e["monat"], e["abrechnung_id"]),
    )


def uebernehmen(db: Session, a: Abrechnung, fassung_id: int, abloesungen: dict[int, Decimal]) -> None:
    _vertrag_sperren(db, a.mietvertrag_id)
    neu = a.fassungen[-1]
    if neu.id != fassung_id:
        _fehler("Bitte die aktuelle Fassung laden und bestätigen.", 409)
    if neu.uebernommen_am is not None:
        return
    if a.mietvertrag.nebenkosten_art not in (None, "vorauszahlung"):
        _fehler("Eine Pauschale oder Inklusivmiete wird nicht als Vorauszahlungsabrechnung gebucht.")
    if not (neu.anschreiben_id and neu.abrechnung_dokument_id) and not neu.fehlende_belege:
        _fehler("Bitte die Belege hinterlegen oder den Grund für fehlende Altunterlagen dokumentieren.")
    for ident in sorted({getattr(neu, feld) for feld in DOKUMENTFELDER} - {None}):
        _beleg(db, a.mietvertrag_id, ident)
    if _glasfaser_pruefen(neu) and neu.saldo > 0 and not neu.pruefvermerk:
        _fehler("Bitte die Glasfaser-Prüfpunkte vor der Übernahme einer Nachforderung dokumentieren.")
    bisher = wirksame_fassung(a)
    bisheriger_saldo = bisher.saldo if bisher else NULL
    if not neu.nur_zahlungshistorie and (neu.saldo > 0 or (bisher is not None and neu.saldo > bisheriger_saldo)
                                         or (bisher is not None and bisher.nur_zahlungshistorie)):
        if neu.zugegangen_am is None:
            _fehler("Für eine Nachforderung oder Verschlechterung ist der belegte Zugang erforderlich.")
        alter_saldo_faellig = bisheriger_saldo if bisher is not None and not bisher.nur_zahlungshistorie else NULL
        if neu.saldo > alter_saldo_faellig and neu.zugegangen_am > frist(a) and not neu.verspaetungsgrund:
            _fehler("Die Nachforderung ist verspätet. Bitte die geprüfte gesetzliche Ausnahme belegen.")
    if set(neu.einheiten_ids) != set(a.mietvertrag.einheit_ids):
        _fehler("Die Vertragseinheiten haben sich geändert. Bitte eine neue Fassung mit geprüftem Bezug erfassen.", 409)
    stichtag = neu.zugegangen_am or neu.abrechnungsdatum or zeitbasis.heute()
    eigentumsabschnitte = db.scalars(select(EigentumsAnteil).where(
        EigentumsAnteil.einheit_id.in_(neu.einheiten_ids),
        EigentumsAnteil.gueltig_ab <= stichtag,
        or_(EigentumsAnteil.gueltig_bis.is_(None), EigentumsAnteil.gueltig_bis >= a.von),
    ).order_by(EigentumsAnteil.einheit_id, EigentumsAnteil.gueltig_ab, EigentumsAnteil.id)).all()
    eigentumswechsel = any(
        anteil.gueltig_ab > a.von or (anteil.gueltig_bis is not None and anteil.gueltig_bis < stichtag)
        for anteil in eigentumsabschnitte
    )
    if (eigentumswechsel or neu.eigentumsuebergang) and not (neu.vermieter_id and neu.pruefvermerk):
        _fehler("Bitte bei Eigentumswechsel den zuständigen Vermieter und die geprüfte Grundlage erfassen.")
    if neu.berechnung is not None:
        from app.schemas_betriebskosten import VorauszahlungRead
        from app.services.betriebskosten_berechnung import zahlungszuordnungen

        fids = [f.id for f in a.mietvertrag.forderungen if f.typ == "nk_vorauszahlung"
                and neu.nutzung_von <= f.von <= f.bis <= neu.nutzung_bis]
        mietkonto.forderungen_sperren(db, fids)
        erfassung = [VorauszahlungRead.model_validate(z)
                     for z in neu.berechnung["ergebnis"]["zahlungszuordnungen"]]
        if zahlungszuordnungen(a.mietvertrag, neu.nutzung_von, neu.nutzung_bis) != erfassung:
            _fehler("Die zugeordneten Vorauszahlungen haben sich geändert. Bitte die Abrechnung neu berechnen.", 409)
    kandidaten = {f.id: betrag for f, betrag in abloesbare_forderungen(a)}
    mietkonto.forderungen_sperren(db, kandidaten)
    kandidaten = {f.id: betrag for f, betrag in abloesbare_forderungen(a)}
    if any(fid not in kandidaten or not 0 < betrag <= kandidaten[fid] for fid, betrag in abloesungen.items()):
        _fehler("Eine gewählte Vorauszahlung ist nicht mehr in dieser Höhe offen. Bitte neu laden.")
    if neu.berechnung is not None and abloesungen != kandidaten:
        _fehler("Bei erzeugten Abrechnungen müssen die berücksichtigten offenen Vorauszahlungen vollständig abgelöst werden.")
    if ((a.umfang != "gesamt" and kandidaten) or any(abloesungen.get(fid, NULL) != betrag for fid, betrag in kandidaten.items())) and not neu.pruefvermerk:
        _fehler("Bitte offene Vorauszahlungen ablösen oder die abweichende Behandlung begründen.")
    wirksam = neu.zugegangen_am or zeitbasis.heute()
    if bisher is not None:
        for abloesung in bisher.abloesungen:
            abloesung.aufgehoben_am = max(wirksam, abloesung.wirksam_am)
    for fid, betrag in abloesungen.items():
        neu.abloesungen.append(Abloesung(forderung_id=fid, betrag=betrag, wirksam_am=wirksam))
    if bisher is not None and bisher.kondition_id is not None and (
        bisher.vorschuss_neu, bisher.vorschuss_ab
    ) == (neu.vorschuss_neu, neu.vorschuss_ab):
        neu.kondition_id = bisher.kondition_id
    neu.eigentumsabschnitte = [
        {"anteil_id": x.id, "einheit_id": x.einheit_id, "eigentuemer_id": x.eigentuemer_id,
         "von": x.gueltig_ab.isoformat(), "bis": x.gueltig_bis.isoformat() if x.gueltig_bis else None}
        for x in eigentumsabschnitte
    ]
    neu.uebernommen_am = zeitbasis.jetzt()
    _forderung_aktualisieren(db, a)
    protokollieren(db, neu, "uebernommen", "Betriebskostenabrechnung im Mietkonto übernommen.")
    db.flush()


def vorschuss_bestaetigen(db: Session, a: Abrechnung, fassung_id: int) -> int:
    v = _vertrag_sperren(db, a.mietvertrag_id)
    f = wirksame_fassung(a)
    if f is None or f.id != fassung_id:
        _fehler("Bitte zuerst die wirksame Fassung übernehmen.", 409)
    if f.kondition_id is not None:
        return f.kondition_id
    if f.vorschuss_neu is None or f.vorschuss_ab is None or not f.vorschuss_grund or not f.anschreiben_id:
        _fehler("Für die Anpassung sind Betrag, Beginn, Begründung und ein Schreiben erforderlich.")
    if f.zugegangen_am is None or f.vorschuss_ab <= f.zugegangen_am:
        _fehler("Die Anpassung muss nach dem bestätigten Zugang wirksam werden.")
    _beleg(db, v.id, f.anschreiben_id)
    k = konditionen.vorauszahlung_fortschreiben(db, v, f.vorschuss_ab, f.vorschuss_neu, f.anschreiben_id, f.vorschuss_grund)
    f.kondition_id = k.id
    ende = max([zeitbasis.heute(), f.vorschuss_ab, *(zahlung.monat for zahlung in v.forderungen)])
    mietkonto.sollstellung(db, v, ende, ab_monat=f.vorschuss_ab)
    protokollieren(db, k, "angelegt", "Vorauszahlung aufgrund einer Betriebskostenabrechnung angepasst.")
    return k.id


def _zahlung(db: Session, vertrag_id: int, datum: date, betrag: Decimal, art: str, notiz: str | None) -> Zahlung:
    z = Zahlung(mietvertrag_id=vertrag_id, datum=datum, betrag=betrag, art=art, status="bezahlt", kommentar=notiz)
    db.add(z)
    db.flush()
    return z


def ausgleichen(db: Session, a: Abrechnung, *, art: str, datum: date, betrag: Decimal,
                zahlung_id: int | None = None, gegen_forderung_id: int | None = None,
                beleg_id: int | None = None, notiz: str | None = None,
                aufrechnungslage_am: date | None = None, bank: bool = False,
                ruecklastschrift_von: int | None = None) -> Ausgleich:
    betrag = auf_cent(betrag)
    if datum > zeitbasis.heute() or betrag <= 0:
        _fehler("Ein Ausgleich benötigt einen positiven Betrag und ein tatsächliches Zahlungs- oder Wirksamkeitsdatum.")
    saldo = offen(a)
    if art == "ruecklastschrift":
        vorherige = sum((z.betrag for z in a.ausgleiche if z.storniert_am is None
                        and z.art == "ruecklastschrift" and z.gegen_zahlung_id == ruecklastschrift_von), NULL)
        empfangen = sum((z.betrag for z in a.ausgleiche if z.storniert_am is None and z.art == "nachzahlung"
                        and z.zahlung_id == ruecklastschrift_von and z.datum <= datum), NULL)
        if ruecklastschrift_von is None or betrag > empfangen - vorherige:
            _fehler("Die Rücklastschrift übersteigt die gebuchte Nachzahlung für diesen Bankumsatz.")
    elif saldo is None or betrag > (eingang_buchbar(a) if art == "nachzahlung" else -saldo):
        _fehler("Der Buchungsbetrag übersteigt den offenen Betrag in dieser Zahlungsrichtung.")
    _beleg(db, a.mietvertrag_id, beleg_id)
    if beleg_id is not None:
        _belegfreigabe_neu_pruefen(db, beleg_id)
    if art != "nachzahlung" and zahlung_id is not None:
        _fehler("Eine vorhandene Mieterzahlung kann nur als Nachzahlung zugeordnet werden.")
    if art != "aufrechnung" and (gegen_forderung_id is not None or aufrechnungslage_am is not None):
        _fehler("Gegenforderung und Aufrechnungslage gehören zu einer Aufrechnung.")
    ausgleich = Ausgleich(
        abrechnung=a, art=art, datum=datum, betrag=betrag, beleg_id=beleg_id, notiz=notiz,
        zahlung_erstellt=zahlung_id is None, aus_bank_gebucht=bank, erstellt_am=zeitbasis.jetzt(),
    )
    db.add(ausgleich)
    if art == "nachzahlung":
        if wirksame_fassung(a).nur_zahlungshistorie:
            if not (bank or beleg_id or zahlung_id):
                _fehler("Eine historische Zahlung ohne Forderung braucht einen Zahlungsbeleg oder einen bestätigten Bankbezug.")
            _forderung_aktualisieren(db, a, belegter_eingang=betrag)
            db.flush()
        if zahlung_id is not None:
            z = db.get(Zahlung, zahlung_id)
            if z is None or z.mietvertrag_id != a.mietvertrag_id or z.datum != datum or z.status != "bezahlt":
                _fehler("Die vorhandene Zahlung muss bezahlt sein und zu Vertrag und Zahlungsdatum passen.")
            mietkonto.zahlung_sperren(db, z)
            if z.art == "sonstiges" and not z.zuordnungen and z.betrag == betrag:
                ausgleich.urspruengliche_zahlungsart = z.art
                z.art = "miete"
            if z.art != "miete":
                _fehler("Bitte eine Mietzahlung oder eine vollständig passende sonstige Mieterzahlung wählen.")
        else:
            z = _zahlung(db, a.mietvertrag_id, datum, betrag, NACHZAHLUNG, notiz or "Betriebskostennachzahlung")
        ausgleich.zahlung = z
        ausgleich.zuordnung = mietkonto.zuordnen(db, z, [(a.forderung_id, betrag)], "betriebskosten")[0]
    else:
        if art == "ruecklastschrift":
            ausgleich.gegen_zahlung_id = ruecklastschrift_von
        if art == "aufrechnung":
            f = db.get(Forderung, gegen_forderung_id) if gegen_forderung_id else None
            if f is None or f.mietvertrag_id != a.mietvertrag_id or f.typ == mietkonto.ANFANGSSALDO:
                _fehler("Die Aufrechnung benötigt eine konkrete Gegenforderung des Mietvertrags.")
            if not beleg_id or not notiz:
                _fehler("Bitte Beleg und geprüfte Grundlage der wirksamen Aufrechnung hinterlegen.")
            if aufrechnungslage_am is not None and aufrechnungslage_am > datum:
                _fehler("Die Aufrechnungslage kann nicht nach der wirksamen Erklärung liegen.")
            gegen = _zahlung(db, a.mietvertrag_id, datum, betrag, AUFRECHNUNG, "Betriebskostenaufrechnung")
            ausgleich.gegen_zahlung_id = gegen.id
            ausgleich.gegen_forderung_id = f.id
            ausgleich.aufrechnungslage_am = aufrechnungslage_am
            ausgleich.zuordnung = mietkonto.zuordnen(db, gegen, [(f.id, betrag)], "betriebskosten")[0]
        zahlungsart = AUFRECHNUNG_ERSTATTUNG if art == "aufrechnung" else ERSTATTUNG
        ausgleich.zahlung = _zahlung(db, a.mietvertrag_id, datum, -betrag, zahlungsart, notiz or "Betriebskostenerstattung")
    db.flush()
    _forderung_aktualisieren(db, a)
    protokollieren(db, ausgleich, "gebucht", "Betriebskostenausgleich aus Bankumsatz." if bank else "Betriebskostenausgleich gebucht.")
    db.flush()
    return ausgleich


def ausgleiche_zur_zahlung(db: Session, zahlung_id: int) -> list[Ausgleich]:
    return db.query(Ausgleich).filter(
        or_(Ausgleich.zahlung_id == zahlung_id, Ausgleich.gegen_zahlung_id == zahlung_id), Ausgleich.storniert_am.is_(None),
    ).all()


def aenderung_verhindern(db: Session, zahlung_id: int) -> None:
    if ausgleiche_zur_zahlung(db, zahlung_id):
        _fehler("Diese Zahlung ist mit einer Betriebskostenabrechnung verknüpft. Bitte den Ausgleich dort korrigieren.", 409)


def stornieren(db: Session, ausgleich: Ausgleich, grund: str, *, bank: bool = False) -> None:
    a = abrechnung_lesen(db, ausgleich.abrechnung_id, sperren=True)
    db.refresh(ausgleich)
    if ausgleich.storniert_am is not None:
        _fehler("Der Ausgleich ist bereits storniert.", 409)
    if ausgleich.art == "nachzahlung" and any(
        e.storniert_am is None and e.art == "ruecklastschrift" and e.gegen_zahlung_id == ausgleich.zahlung_id
        for e in a.ausgleiche
    ):
        _fehler("Bitte zuerst die zugehörige Rücklastschrift korrigieren.", 409)
    z = ausgleich.zahlung
    if z is not None and not bank and db.scalar(select(BankZuordnung.id).where(
        BankZuordnung.zahlung_id == z.id, BankZuordnung.status == "bestaetigt",
        BankZuordnung.ziel.in_(("nk_nachzahlung", "nk_erstattung", "nk_ruecklastschrift")),
    ).limit(1)):
        _fehler("Bitte die bestätigte Zuordnung im Bankumsatz stornieren.", 409)
    geloescht: list[Zahlung | None] = [z] if z is not None and ausgleich.zahlung_erstellt else []
    if ausgleich.art == "aufrechnung" and ausgleich.gegen_zahlung_id is not None:
        geloescht.append(db.get(Zahlung, ausgleich.gegen_zahlung_id))
    for zahlung in geloescht:
        if zahlung is not None and zahlung.mahnzahlungen:
            vorgang = zahlung.mahnzahlungen[0].vorgang.bezeichnung
            _fehler(f"Die Zahlung vom {zahlung.datum:%d.%m.%Y} ist mit dem Mahnvorgang „{vorgang}“ verknüpft. Bitte "
                    "dort zuerst eine Titelbuchung rückgängig machen und bei der Mahnzahlung die Zahlungsquelle "
                    "auf „Freie Eingabe“ stellen.", 409)
    protokollieren(db, ausgleich, "storniert", grund)
    ausgleich.storniert_am = zeitbasis.jetzt()
    ausgleich.storno_grund = grund
    if ausgleich.zuordnung is not None:
        zuordnung = ausgleich.zuordnung
        zahlung = zuordnung.zahlung
        forderung = zuordnung.forderung
        zahlung.zuordnungen.remove(zuordnung)
        forderung.zuordnungen.remove(zuordnung)
        db.delete(zuordnung)
    if z is not None:
        if ausgleich.zahlung_erstellt:
            protokollieren(db, z, "storniert", grund)
            db.delete(z)
        elif ausgleich.urspruengliche_zahlungsart and not z.zuordnungen:
            z.art = ausgleich.urspruengliche_zahlungsart
    if ausgleich.art == "aufrechnung" and ausgleich.gegen_zahlung_id is not None:
        gegen = db.get(Zahlung, ausgleich.gegen_zahlung_id)
        protokollieren(db, gegen, "storniert", grund)
        db.delete(gegen)
    db.flush()
    _forderung_aktualisieren(db, a)
    db.flush()


def umfasst(db: Session, benutzer_id: int, einheiten: list[int], von: date, bis: date) -> bool:
    fenster = eigene_einheitsfenster(db, benutzer_id)
    return bool(einheiten) and all(db.scalar(select(fenster_umfasst(fenster, e, von, bis))) for e in einheiten)


def auszahlung_einheit(zahlung: Zahlung) -> int | None:
    aktive = [a for a in zahlung.betriebskosten_ausgleiche if a.storniert_am is None]
    return aktive[0].abrechnung.einheit_id if aktive else None
