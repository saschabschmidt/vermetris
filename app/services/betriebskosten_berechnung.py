"""WEG-Einzelabrechnung, direkte Kosten und geprüfte Heizkosten zusammenführen."""

from __future__ import annotations

from calendar import monthrange
from collections import defaultdict
from contextlib import ExitStack
from hashlib import sha256
from io import BytesIO
import json
from datetime import date
from decimal import Decimal
from typing import NoReturn

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import zeitbasis
from app.geld import auf_cent
from app.models import AusgabePosition, Grundsteuerbescheid, KostenVorlage, Mietvertrag
from app.models_extensions import Bankkonto, Dokument
from app.reports.report_betriebskosten import pdfs
from app.schemas_betriebskosten import (
    BerechnungIn, BerechnungRead, BerechnungSpeichern, BerechnungVorschau, Berechnungsstand, HeizkostenAufteilungRead, HeizkostenUmrechnungRead, KostenzeileIn, KostenzeileRead, VorauszahlungRead,
)
from app.services import betriebskosten, dokumente, gradtage, mietkonto
from app.services.kategorien import grundkategorie
from app.services import einheitsnamen, empfangskonten
from app.services.banktabellen import iban_anzeige

NULL = Decimal("0.00")
HEIZUNG = "heizung_warmwasser"
HAUSGELD = {"hausgeld_umlagefaehig", "hausgeld_nicht_umlagefaehig"}
TELEKOMMUNIKATION = {"kabel_grundgebuehren", "tk_betriebsstrom", "glasfaser_bereitstellung"}
ALTES_TK_NETZ = date(2021, 12, 1)


def _fehler(text: str) -> NoReturn:
    raise HTTPException(422, text)


def _anteil(betrag: Decimal, von: date, bis: date, nutzung_von: date, nutzung_bis: date) -> tuple[Decimal, int]:
    """Runde kumulierte Tagesanteile, damit Nachbarintervalle centgenau aufgehen."""
    tage = (bis - von).days + 1
    anfang, ende = max(von, nutzung_von), min(bis, nutzung_bis)
    if ende < anfang:
        return NULL, 0
    bis_ende = auf_cent(betrag * ((ende - von).days + 1) / tage)
    vor_anfang = auf_cent(betrag * (anfang - von).days / tage)
    return bis_ende - vor_anfang, (ende - anfang).days + 1


def zahlungszuordnungen(vertrag: Mietvertrag, von: date, bis: date) -> list[VorauszahlungRead]:
    """Nur zu genau dieser Abrechnungsperiode zugeordnete Vorauszahlungen zählen."""
    return sorted(
        (VorauszahlungRead(
            zuordnung_id=z.id, forderung_id=f.id, zahlung_id=z.zahlung_id, zahlungsdatum=z.zahlung.datum, betrag=z.betrag,
        )
         for f in vertrag.forderungen
         if f.typ == "nk_vorauszahlung" and von <= f.von <= f.bis <= bis
         for z in f.zuordnungen if (z.zahlung.art or "miete") in ("miete", mietkonto.NK_AUFRECHNUNG)),
        key=lambda z: z.zuordnung_id,
    )


def _soll(vertrag: Mietvertrag, von: date, bis: date) -> Decimal:
    summe = NULL
    monat = mietkonto.monatserster(von)
    while monat <= bis:
        positionen, _ = mietkonto.soll_berechnen(vertrag, monat)
        for p in positionen:
            if p.typ == "nk_vorauszahlung":
                summe += _anteil(p.betrag, p.von, p.bis, von, bis)[0]
        monat = mietkonto.naechster_monat(monat)
    return summe


def _dokumente(db: Session, vertrag: Mietvertrag, daten: BerechnungIn, sperren: bool) -> dict[int, Dokument]:
    ids = {p.beleg_id for p in daten.positionen}
    if daten.zahlungsnachweis_id:
        ids.add(daten.zahlungsnachweis_id)
    abfrage = select(Dokument).where(Dokument.id.in_(ids)).order_by(Dokument.id)
    if sperren:
        abfrage = abfrage.with_for_update().execution_options(populate_existing=True)
    belege = {d.id: d for d in db.scalars(abfrage) if d.geloescht_am is None}
    if set(belege) != ids:
        _fehler("Mindestens ein ausgewählter Beleg fehlt oder liegt im Papierkorb.")
    if sperren:
        for beleg in belege.values():
            if not dokumente.pruefsumme_pruefen(beleg)["unveraendert"]:
                _fehler("Eine Quelldatei stimmt nicht mit ihrer abgelegten Prüfsumme überein.")
    if daten.zahlungsnachweis_id:
        dok = belege[daten.zahlungsnachweis_id]
        if (dok.objekt_typ, dok.objekt_id) != ("mietvertrag", vertrag.id):
            _fehler("Der Nachweis zusätzlicher Vorauszahlungen muss am Mietvertrag hinterlegt sein.")
    return belege


def _deckung(daten: BerechnungIn) -> dict[int, Decimal]:
    deckung: dict[int, Decimal] = {}
    summen: defaultdict[int, Decimal] = defaultdict(lambda: NULL)
    for index, p in enumerate(daten.positionen):
        if p.abdeckung_weg_zeile is None and p.abdeckung_betrag is None:
            continue
        if (p.quelle != "direkt" or p.abdeckung_weg_zeile is None or p.abdeckung_betrag is None
                or not 1 <= p.abdeckung_weg_zeile <= len(daten.positionen)):
            _fehler("Für eine Überschneidung bitte direkte Ausgabe, WEG-Zeile und abgedeckten Betrag angeben.")
        weg = daten.positionen[p.abdeckung_weg_zeile - 1]
        if (weg.quelle != "weg" or not weg.umlagefaehig or not p.umlagefaehig
                or (weg.einheit_id, weg.kategorie) != (p.einheit_id, p.kategorie)
                or (weg.zeitraum_von or daten.von, weg.zeitraum_bis or daten.bis)
                != (p.zeitraum_von or daten.von, p.zeitraum_bis or daten.bis)
                or weg.zaehler is None or weg.nenner is None):
            _fehler("WEG-Abdeckung muss zur Kostenart, Einheit und zum Zeitraum der direkten Ausgabe passen.")
        summen[p.abdeckung_weg_zeile] += p.abdeckung_betrag
        if p.abdeckung_betrag > p.gesamt or summen[p.abdeckung_weg_zeile] > auf_cent(weg.gesamt * weg.zaehler / weg.nenner):
            _fehler("Der abgedeckte Betrag übersteigt die direkte Ausgabe oder den belegten WEG-Einheitsanteil.")
        deckung[index] = p.abdeckung_betrag
    return deckung


def _telekommunikation_pruefen(p: KostenzeileIn, von: date, bis: date, anteil: Decimal) -> None:
    tk = p.telekommunikation
    if tk is None or not p.fachvermerk or tk.errichtet_am > von:
        _fehler("Telekommunikationskosten brauchen Errichtungsdatum und einen belegten Prüfvermerk.")
    if p.kategorie == "kabel_grundgebuehren":
        if tk.errichtet_am >= ALTES_TK_NETZ or bis > date(2024, 6, 30):
            _fehler("Kabelgrundgebühren und Altentgelte sind nur für die gesetzliche Übergangszeit umlagefähig.")
        return
    if p.kategorie == "tk_betriebsstrom":
        if tk.errichtet_am >= ALTES_TK_NETZ and not tk.faser_und_anbieterwahl:
            _fehler("Bei neuen Anlagen sind Glasfaser und freie Anbieterwahl zu belegen.")
        return

    if not (date(2015, 1, 1) <= tk.errichtet_am <= date(2027, 12, 31)
            and tk.faser_und_anbieterwahl and not tk.modernisierungserhoehung):
        _fehler("Das Glasfaserbereitstellungsentgelt scheitert an Errichtungszeitpunkt, Anbieterwahl oder paralleler Mieterhöhung.")
    if not (tk.betrag_jahr and tk.betrag_gesamt and 0 < tk.betrag_jahr <= 60
            and tk.betrag_jahr <= tk.betrag_gesamt <= 540 and anteil <= tk.betrag_jahr):
        _fehler("Glasfaser: höchstens 60 € pro Jahr und 540 € insgesamt je Wohnung mit belegtem Jahresbetrag.")
    if not (tk.erhebung_von and tk.erhebung_bis and tk.errichtet_am <= tk.erhebung_von <= von <= bis <= tk.erhebung_bis):
        _fehler("Die Kostenperiode muss innerhalb des nachgewiesenen Erhebungszeitraums liegen.")
    beginn = tk.erhebung_von
    jahre = beginn.year + 9
    grenze = date(jahre, beginn.month, min(beginn.day, monthrange(jahre, beginn.month)[1]))
    if tk.erhebung_bis >= grenze:
        _fehler("Der Erhebungszeitraum darf auch bei belegter Verlängerung höchstens neun Jahre dauern.")


def _heizkosten_aufteilen(p: KostenzeileIn) -> HeizkostenAufteilungRead:
    """Kaltwasser trennen, nicht umlagefähige Beträge und den Vermieteranteil an den CO₂-Kosten abziehen."""
    h = p.heizkosten
    if h is None or p.quelle != "messdienst":
        _fehler("Kaltwasser, nicht umlagefähige Beträge und CO₂-Anteil gehören nur zur Heizkostenabrechnung des Messdienstes.")
    if h.nicht_umlagefaehig and not h.nicht_umlagefaehig_grund:
        _fehler("Bitte angeben, wofür der nicht umlagefähige Betrag der Heizkostenabrechnung anfällt.")
    abzug = NULL if h.co2_abgezogen else h.co2_vermieter or NULL
    vor_abzug = p.gesamt - h.nicht_umlagefaehig - h.kaltwasser  # Heizung und Warmwasser laut Anlage
    if p.gesamt <= 0 or vor_abzug < abzug:
        _fehler("Kaltwasser, nicht umlagefähige Beträge und CO₂-Anteil übersteigen zusammen den Gesamtbetrag der Heizkostenabrechnung.")
    # Der CO₂-Anteil betrifft den Brennstoff für beide Kostenteile: im Verhältnis ihrer Kosten abziehen
    warmwasser = p.umrechnung.warmwasser if p.umrechnung is not None else NULL
    co2_warmwasser = auf_cent(abzug * min(warmwasser, vor_abzug) / vor_abzug) if vor_abzug else NULL
    return HeizkostenAufteilungRead(
        heizkosten=vor_abzug - abzug, heizkosten_anteil=vor_abzug - abzug,
        kaltwasser=h.kaltwasser, kaltwasser_anteil=h.kaltwasser,
        nicht_umlagefaehig=h.nicht_umlagefaehig,
        nicht_umlagefaehig_grund=h.nicht_umlagefaehig_grund if h.nicht_umlagefaehig else None,
        co2_vermieter=h.co2_vermieter, co2_abgezogen=h.co2_abgezogen,
        co2_heizung=abzug - co2_warmwasser, co2_warmwasser=co2_warmwasser,
    )


def _heizkosten_umrechnen(p: KostenzeileIn, aufteilung: HeizkostenAufteilungRead | None,
                          von: date, bis: date, nutzung_von: date, nutzung_bis: date,
                          periode_von: date, periode_bis: date) -> HeizkostenUmrechnungRead:
    """Heizung nach Gradtagszahlen, Warmwasser nach Tagen (Maßstäbe des § 9b Abs. 2 und 3 HeizkostenV)."""
    u = p.umrechnung
    if u is None or p.quelle != "messdienst":
        _fehler("Nur Heizkosten laut Messdienst lassen sich nach Gradtagszahlen umrechnen.")
    if not von <= nutzung_von <= nutzung_bis <= bis or bis > zeitbasis.heute():
        _fehler("Zum Umrechnen muss die Heizkostenabrechnung die ganze Mietzeit im Abrechnungszeitraum abdecken und abgeschlossen sein.")
    if (von, bis) == (nutzung_von, nutzung_bis):
        _fehler("Die Heizkostenabrechnung umfasst genau die Mietzeit; eine Umrechnung ist nicht nötig.")
    if (bis - von).days >= 731:
        _fehler("Der Zeitraum der Heizkostenabrechnung ist länger als zwei Jahre. Bitte Beginn und Ende prüfen.")
    # Der Warmwasseranteil steht in der Anlage vor Abzug des CO₂-Anteils
    warmwasser, heizung = u.warmwasser, p.gesamt - u.warmwasser
    if aufteilung is not None:
        warmwasser -= aufteilung.co2_warmwasser
        heizung = aufteilung.heizkosten - warmwasser
    if p.gesamt <= 0 or heizung < 0:
        _fehler("Der Warmwasseranteil darf die Heizkosten der Einheit nicht übersteigen.")
    warmwasser_anteil, tage = _anteil(warmwasser, von, bis, nutzung_von, nutzung_bis)

    def promille(anfang: date, ende: date) -> Decimal:
        wert = gradtage.summe(anfang, ende)
        return auf_cent(Decimal(wert.numerator) / wert.denominator)

    return HeizkostenUmrechnungRead(
        heizung=heizung, heizung_anteil=gradtage.anteil(heizung, von, bis, nutzung_von, nutzung_bis),
        gradtage=promille(nutzung_von, nutzung_bis), gradtage_gesamt=promille(von, bis),
        warmwasser=warmwasser, warmwasser_anteil=warmwasser_anteil, tage=tage, gesamttage=(bis - von).days + 1,
        grund=u.grund, verbrauch_geschaetzt=u.verbrauch_geschaetzt,
        # Liegt die Heizkostenabrechnung in der Abrechnungsperiode, weicht sie nur wegen Ein- oder Auszug ab.
        # Reicht sie darüber hinaus, trägt § 9b HeizkostenV die Umrechnung nicht allein.
        nutzerwechsel=periode_von <= von and bis <= periode_bis,
    )


def _zahlungskonto(db: Session, vertrag: Mietvertrag) -> Bankkonto | None:
    """Heutiges Empfangskonto der Miete, nach Vertragsende das zuletzt gültige; None ohne IBAN oder bei stillgelegtem Konto."""
    tag = min(vertrag.enddatum or zeitbasis.heute(), zeitbasis.heute())
    konto = empfangskonten.empfangskonto_am(db, vertrag.id, tag)
    return konto if konto is not None and konto.iban and konto.aktiv else None


def berechnen(db: Session, vertrag: Mietvertrag, daten: BerechnungIn, *, sperren: bool = False) -> BerechnungRead:
    if vertrag.nebenkosten_art not in (None, "vorauszahlung"):
        _fehler("Der Mietvertrag braucht vereinbarte Betriebskostenvorauszahlungen.")
    if not daten.von <= daten.bis <= zeitbasis.heute() or (daten.bis - daten.von).days >= 366:
        _fehler("Der Abrechnungszeitraum muss abgeschlossen sein und darf höchstens ein Jahr umfassen.")
    nutzung_von = max(vertrag.startdatum, daten.von)
    nutzung_bis = min(vertrag.enddatum or daten.bis, daten.bis)
    if nutzung_bis < nutzung_von:
        _fehler("Der Vertrag überschneidet sich nicht mit dem Abrechnungszeitraum.")
    if daten.gezahlt_extern and not daten.zahlungsnachweis_id:
        _fehler("Zusätzliche Vorauszahlungen brauchen einen Beleg und den dokumentierten Abgleich mit dem Mietkonto.")
    vorschuss = (daten.vorschuss_neu, daten.vorschuss_ab, daten.vorschuss_grund)
    if any(wert is not None for wert in vorschuss) and (
        any(wert is None for wert in vorschuss) or daten.vorschuss_ab is None or daten.vorschuss_ab <= zeitbasis.heute()
    ):
        _fehler("Eine neue Vorauszahlung braucht Betrag, einen künftigen Beginn und eine Begründung.")

    einheiten = {e.id: e for e in (vertrag.einheit, *vertrag.weitere_einheiten)}
    if (daten.einheit_id is None and len(einheiten) > 1) or (daten.einheit_id is not None and daten.einheit_id not in einheiten):
        _fehler("Bitte eine zum Mietvertrag gehörende Einheit für die finanzielle Zuordnung wählen.")
    belege = _dokumente(db, vertrag, daten, sperren)
    deckung = _deckung(daten)
    positionen = []
    gesehen = set()
    ausgaben = set()
    verwendete_bescheide = set()
    bescheidanteile: defaultdict[int, Decimal] = defaultdict(lambda: NULL)
    grundsteuerbelege = {(p.einheit_id, p.beleg_id) for p in daten.positionen if p.grundsteuerbescheid_id is not None}
    bekannte_bescheide = db.scalars(select(Grundsteuerbescheid).join(KostenVorlage).where(
        Grundsteuerbescheid.leistung_von <= daten.bis, Grundsteuerbescheid.leistung_bis >= daten.von,
        KostenVorlage.immobilie_id.in_({e.immobilie_id for e in einheiten.values()}),
    )).all()
    heizbelege = set()
    heizeinheiten = set()
    glasfaser_jahresanteile: defaultdict[tuple[int, int], Decimal] = defaultdict(lambda: NULL)
    for index, p in enumerate(daten.positionen):
        einheit = einheiten.get(p.einheit_id)
        if einheit is None:
            _fehler("Alle Kostenzeilen müssen zu Einheiten dieses Mietvertrags gehören.")
        beleg = belege[p.beleg_id]
        if (beleg.objekt_typ, beleg.objekt_id) not in {
            ("mietvertrag", vertrag.id), ("einheit", einheit.id), ("immobilie", einheit.immobilie_id),
        }:
            _fehler("Der Beleg gehört weder zum Mietvertrag noch zur betroffenen Einheit oder ihrem Objekt.")
        von, bis = p.zeitraum_von or daten.von, p.zeitraum_bis or daten.bis
        aufteilung = _heizkosten_aufteilen(p) if p.heizkosten is not None else None
        umrechnung = (_heizkosten_umrechnen(p, aufteilung, von, bis, nutzung_von, nutzung_bis, daten.von, daten.bis)
                      if p.umrechnung is not None else None)
        if umrechnung is None and not daten.von <= von <= bis <= daten.bis:
            _fehler("Der belegte Zeitraum jeder Kostenzeile muss innerhalb der Abrechnungsperiode liegen.")
        bezug = (p.einheit_id, p.beleg_id, " ".join(p.belegzeile.casefold().split()))
        if bezug in gesehen:
            _fehler("Eine Belegzeile ist derselben Einheit bereits zugeordnet.")
        gesehen.add(bezug)
        kategorie = grundkategorie(p.kategorie)
        if p.umlagefaehig and p.kategorie not in TELEKOMMUNIKATION and (
            kategorie is None or not kategorie.umlagefaehig or p.kategorie in HAUSGELD
        ):
            _fehler("Verwaltung, Reparaturen, Rücklagen und Hausgeldzahlungen dürfen nicht als Mieterkosten angesetzt werden.")
        if p.umlagefaehig and p.kategorie == "sonstige_betriebskosten" and not p.fachvermerk:
            _fehler("Sonstige Betriebskosten benötigen die konkrete Kostenart und die vertragliche Umlagegrundlage.")
        b = db.get(Grundsteuerbescheid, p.grundsteuerbescheid_id) if p.grundsteuerbescheid_id is not None else None
        if p.grundsteuerbescheid_id is not None:
            bescheidbezug = (p.einheit_id, p.grundsteuerbescheid_id)
            if bescheidbezug in verwendete_bescheide:
                _fehler("Der Grundsteuerbescheid darf je Einheit nur einmal angesetzt werden.")
            verwendete_bescheide.add(bescheidbezug)
            if (b is None or p.quelle != "direkt" or p.ausgabe_position_id is not None or p.kategorie != "grundsteuer"
                    or (b.dokument_id is not None and beleg.id != b.dokument_id)
                    or einheit.immobilie_id != b.vorlage.immobilie_id
                    or b.vorlage.einheit_id not in (None, einheit.id) or p.gesamt != b.jahresbetrag
                    or (von, bis) != (b.leistung_von, b.leistung_bis)):
                _fehler("Grundsteuerbescheid, Bezug, Beleg, Jahresbetrag und Leistungszeitraum müssen übereinstimmen.")
            if p.umlagefaehig and any(not x.umlagefaehig for rate in b.vorlage.ausgaben for x in rate.positionen):
                _fehler("Bitte die Umlagefähigkeit der übernommenen Grundsteuerausgabe prüfen.")
        elif p.kategorie == "grundsteuer" and p.quelle == "direkt" and any(
            (alt.dokument_id == beleg.id or (alt.leistung_von, alt.leistung_bis) == (von, bis))
            and alt.vorlage.immobilie_id == einheit.immobilie_id
            and alt.vorlage.einheit_id in (None, einheit.id) for alt in bekannte_bescheide
        ):
            _fehler("Bitte den zu diesem Zeitraum gespeicherten Grundsteuerbescheid auswählen.")
        elif p.ausgabe_position_id is not None:
            ausgabe = db.get(AusgabePosition, p.ausgabe_position_id)
            if (p.quelle != "direkt" or p.ausgabe_position_id in ausgaben or ausgabe is None
                    or ausgabe.ausgabe.grundsteuerbescheid_id is not None
                    or (p.umlagefaehig and not ausgabe.umlagefaehig)
                    or (ausgabe.kategorie in HAUSGELD and p.umlagefaehig)
                    or (p.kategorie, beleg.id) != (ausgabe.kategorie, ausgabe.ausgabe.dokument_id)
                    or ausgabe.ausgabe.immobilie_id != einheit.immobilie_id
                    or ausgabe.ausgabe.einheit_id != einheit.id or p.gesamt != ausgabe.betrag):
                _fehler("Die direkte Ausgabeposition muss eindeutig zur Einheit, Kostenart, zum Beleg und zum Betrag passen.")
            ausgaben.add(p.ausgabe_position_id)

        if p.kategorie == "grundsteuer" and (p.einheit_id, p.beleg_id) in grundsteuerbelege:
            if sum(z.kategorie == "grundsteuer" and z.einheit_id == p.einheit_id and z.beleg_id == p.beleg_id
                   for z in daten.positionen) > 1:
                _fehler("Der Grundsteuerbescheid darf je Einheit nur einmal angesetzt werden.")

        abgedeckt = deckung.get(index, NULL)
        schluessel = p.schluessel or "Direkt der Einheit zugeordnet"
        einheitsanteil = p.gesamt - abgedeckt
        if p.quelle == "weg" and p.umlagefaehig and p.kategorie != HEIZUNG:
            if not p.schluessel or p.zaehler is None or p.nenner is None or p.zaehler > p.nenner:
                _fehler("Umlagefähige WEG-Kosten brauchen den belegten Schlüssel mit Zähler und Gesamtnenner.")
            einheitsanteil = auf_cent(p.gesamt * p.zaehler / p.nenner)
            schluessel = f"{p.schluessel} ({p.zaehler:f}/{p.nenner:f})"
        if b is not None and b.vorlage.einheit_id is None and p.umlagefaehig:
            if not p.schluessel or p.zaehler is None or p.nenner is None or p.zaehler > p.nenner:
                _fehler("Grundsteuer für das gesamte Objekt braucht einen belegten Verteilerschlüssel.")
            quote = p.zaehler / p.nenner
            bisher = bescheidanteile[b.vorlage_id]
            bescheidanteile[b.vorlage_id] += quote
            anteil = auf_cent(b.jahresbetrag * (bisher + quote)) - auf_cent(b.jahresbetrag * bisher)
            if abgedeckt > anteil:
                _fehler("Die WEG-Abdeckung übersteigt den Grundsteueranteil der Einheit.")
            einheitsanteil = anteil - abgedeckt
            schluessel = f"{p.schluessel} ({p.zaehler:f}/{p.nenner:f})"
        if p.quelle == "messdienst":
            if (p.kategorie != HEIZUNG or not p.umlagefaehig or beleg.mime_typ != "application/pdf"
                    or (beleg.objekt_typ, beleg.objekt_id) != ("mietvertrag", vertrag.id)
                    or p.einheit_id in heizeinheiten):
                _fehler("Messdienstkosten brauchen je Einheit eine geprüfte Heizkostenabrechnung als PDF am Mietvertrag.")
            if umrechnung is None and (von, bis) != (nutzung_von, nutzung_bis):
                _fehler("Die Heizkostenabrechnung umfasst nicht genau die Mietzeit. Bitte die Heizkosten auf die Mietzeit umrechnen.")
            heizeinheiten.add(p.einheit_id)
            heizbelege.add(p.beleg_id)
            if aufteilung is not None:
                einheitsanteil = aufteilung.heizkosten + aufteilung.kaltwasser
            schluessel = ("Mieteranteil laut beigefügter Heizkostenabrechnung" if umrechnung is None
                          else "Nach Gradtagszahlen und Tagen auf die Mietzeit umgerechnet")
        elif p.kategorie == HEIZUNG and p.umlagefaehig:
            _fehler("Heizkosten aus der WEG oder einer Rechnung werden über die geprüfte Messdienstanlage abgerechnet.")

        if p.umlagefaehig and p.kategorie in TELEKOMMUNIKATION:
            _telekommunikation_pruefen(p, von, bis, einheitsanteil)
            if p.kategorie == "glasfaser_bereitstellung":
                if von.year != bis.year:
                    _fehler("Bitte das Glasfaserbereitstellungsentgelt je Kalenderjahr als eigene Position erfassen.")
                glasfaser_jahresanteile[p.einheit_id, von.year] += einheitsanteil
        mieteranteil, tage = _anteil(einheitsanteil, von, bis, nutzung_von, nutzung_bis) if p.umlagefaehig else (NULL, 0)
        if umrechnung is not None:
            mieteranteil = umrechnung.heizung_anteil + umrechnung.warmwasser_anteil
            if aufteilung is not None:
                aufteilung.heizkosten_anteil = mieteranteil
                aufteilung.kaltwasser_anteil = _anteil(aufteilung.kaltwasser, von, bis, nutzung_von, nutzung_bis)[0]
                mieteranteil += aufteilung.kaltwasser_anteil
        positionen.append(KostenzeileRead(
            # Die Abrechnung geht an den Mieter: Nummer im Haus statt eigener Nummerierung
            bezeichnung=p.bezeichnung, einheit=einheitsnamen.extern(einheit),
            beleg_id=beleg.id, belegname=beleg.dateiname, beleg_sha256=beleg.sha256,
            belegzeile=p.belegzeile, zeitraum_von=von, zeitraum_bis=bis, gesamt=p.gesamt, abgedeckt=abgedeckt,
            schluessel=schluessel, einheitsanteil=einheitsanteil, mieteranteil=mieteranteil,
            rest_einheit=einheitsanteil - mieteranteil if p.umlagefaehig else NULL,
            tage=tage, gesamttage=(bis - von).days + 1, umlagefaehig=p.umlagefaehig, umrechnung=umrechnung,
            heizkosten=aufteilung,
        ))
    if any(quote > 1 for quote in bescheidanteile.values()):
        _fehler("Die Schlüsselanteile eines Grundsteuerbescheids übersteigen zusammen das gesamte Objekt.")
    if any(gesamt > 60 for gesamt in glasfaser_jahresanteile.values()):
        _fehler("Die Glasfaserpositionen übersteigen zusammen 60 € pro Jahr und Wohnung.")
    if daten.heizung == "messdienst" and len(heizbelege) != 1:
        _fehler("Bitte die geprüfte Heizkostenabrechnung als eine gemeinsame PDF-Anlage hinterlegen.")
    if daten.heizung == "kein_vermieteraufwand" and (heizbelege or any(p.kategorie == HEIZUNG for p in daten.positionen)):
        _fehler("Heizkosten bitte als Kostenzeile mit Quelle „Messdienst“ und der Heizkostenabrechnung als Beleg erfassen.")

    kosten = sum((p.mieteranteil for p in positionen), NULL)
    if any(
        f.typ == "nk_vorauszahlung" and f.von <= nutzung_bis and f.bis >= nutzung_von
        and not nutzung_von <= f.von <= f.bis <= nutzung_bis
        for f in vertrag.forderungen
    ):
        _fehler("Der Abrechnungszeitraum schneidet eine Vorauszahlungsforderung. Bitte die Periodengrenzen und Teilbeträge prüfen.")
    zuordnungen = zahlungszuordnungen(vertrag, nutzung_von, nutzung_bis)
    ist = sum((z.betrag for z in zuordnungen), NULL)
    anrechnung = ist + daten.gezahlt_extern
    if not 0 <= kosten <= Decimal("9999999999.99") or anrechnung > Decimal("9999999999.99"):
        _fehler("Der Gesamtkostenanteil oder die Vorauszahlungssumme liegt außerhalb des zulässigen Betragsbereichs.")
    konto = _zahlungskonto(db, vertrag) if kosten > anrechnung else None
    return BerechnungRead(
        nutzung_von=nutzung_von, nutzung_bis=nutzung_bis, positionen=positionen, kosten=kosten,
        voraus_soll=_soll(vertrag, nutzung_von, nutzung_bis), voraus_ist=ist, zahlungszuordnungen=zuordnungen,
        anrechnung=anrechnung, saldo=kosten - anrechnung,
        zahlungskonto=iban_anzeige(konto.iban, voll=False) if konto is not None else None,
    )



def vorschau(db: Session, vertrag: Mietvertrag, daten: BerechnungIn, *, sperren: bool = False) -> BerechnungVorschau:
    ergebnis = berechnen(db, vertrag, daten, sperren=sperren)
    pruefdaten = [daten.model_dump(mode="json"), ergebnis.model_dump(mode="json")]
    pruefsumme = sha256(json.dumps(pruefdaten, sort_keys=True).encode()).hexdigest()
    return BerechnungVorschau(ergebnis=ergebnis, pruefsumme=pruefsumme)


def erstellen(db: Session, vertrag_id: int, payload: BerechnungSpeichern, *, abrechnung=None):
    vertrag = betriebskosten._vertrag_sperren(db, vertrag_id)
    daten = payload.eingabe
    if abrechnung is not None and (
        abrechnung.herkunft != "vermetris" or abrechnung.mietvertrag_id != vertrag_id
        or (daten.von, daten.bis, daten.einheit_id or vertrag.einheit_id)
        != (abrechnung.von, abrechnung.bis, abrechnung.einheit_id)
        or payload.erwartete_fassung_id != abrechnung.fassungen[-1].id
        or not daten.korrekturgrund
    ):
        raise HTTPException(409, "Bitte die aktuelle erzeugte Fassung mit unveränderter Periode und Korrekturgrund verwenden.")
    if abrechnung is None and (payload.erwartete_fassung_id is not None or daten.korrekturgrund is not None):
        _fehler("Eine neue Abrechnung benötigt keinen Bezug zu einer Korrekturfassung.")
    mietkonto.forderungen_sperren(db, [f.id for f in vertrag.forderungen if f.typ == "nk_vorauszahlung"
                                      and daten.von <= f.von <= f.bis <= daten.bis])
    pruefung = vorschau(db, vertrag, daten, sperren=True)
    if pruefung.pruefsumme != payload.pruefsumme:
        raise HTTPException(409, "Die Berechnungsgrundlagen haben sich geändert. Bitte die Vorschau erneut prüfen.")
    ergebnis = pruefung.ergebnis
    datum = zeitbasis.heute()
    nummer = len(abrechnung.fassungen) + 1 if abrechnung is not None else 1
    anschreiben, abrechnungs_pdf = pdfs(
        vertrag, daten, ergebnis, datum, _zahlungskonto(db, vertrag) if ergebnis.zahlungskonto else None)
    stand = Berechnungsstand(
        eingabe=daten, ergebnis=ergebnis, abrechnungs_sha256=sha256(abrechnungs_pdf).hexdigest(),
        anschreiben_sha256=sha256(anschreiben).hexdigest(),
    )
    quellen = {p.beleg_id for p in daten.positionen}
    if daten.zahlungsnachweis_id:
        quellen.add(daten.zahlungsnachweis_id)
    fassung = dict(
        saldo=ergebnis.saldo, kosten=ergebnis.kosten, vorauszahlungen=ergebnis.anrechnung,
        nutzung_von=ergebnis.nutzung_von, nutzung_bis=ergebnis.nutzung_bis, abrechnungsdatum=datum,
        heizkosten_id=next((p.beleg_id for p in daten.positionen if p.quelle == "messdienst"), None),
        berechnung=stand.model_dump(mode="json"), quellbeleg_ids=sorted(quellen),
        vorschuss_neu=daten.vorschuss_neu, vorschuss_ab=daten.vorschuss_ab, vorschuss_grund=daten.vorschuss_grund,
        korrekturgrund=daten.korrekturgrund, pruefvermerk=daten.zahlungsabgleich,
    )
    with ExitStack() as kontext:
        for rollenfeld, titel, inhalt in (
            ("anschreiben_id", "Anschreiben", anschreiben),
            ("abrechnung_dokument_id", "Betriebskostenabrechnung", abrechnungs_pdf),
        ):
            name = f"{titel}-{daten.bis.isoformat()}-Fassung-{nummer}.pdf"
            dok = kontext.enter_context(dokumente.datei_ablegen(
                db, BytesIO(inhalt), name, "mietvertrag", vertrag_id, "betriebskosten", datum, None,
            ))
            fassung[rollenfeld] = dok.id
        if abrechnung is None:
            abrechnung = betriebskosten.anlegen(
                db, vertrag_id, von=daten.von, bis=daten.bis, umfang="gesamt",
                einheit_id=daten.einheit_id, fassung=fassung, herkunft="vermetris",
            )
        else:
            # Der geklärte Vermieter hängt nicht an den Beträgen und gilt nach dem Neuberechnen weiter.
            letzte = abrechnung.fassungen[-1]
            fassung |= {"vermieter_id": letzte.vermieter_id, "eigentumsuebergang": letzte.eigentumsuebergang}
            betriebskosten.neue_fassung(db, abrechnung, fassung)
        db.commit()
    return abrechnung
