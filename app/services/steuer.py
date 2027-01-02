"""Steuerliche Aufstellung je Einheit, Erwerb, Aktenzeichen oder Objekt und Jahr nach Anlage V.

- Einnahmen nach Zufluss (§ 11 Abs. 1 EStG): Zahlungsdatum im Jahr; getrennt
  nach Miete (Kaltmiete, Stellplätze) und Umlagen über die Zuordnungen.
- Werbungskosten nach Abfluss (§ 11 Abs. 2 EStG): bezahlte Ausgaben im Jahr.
  Kategorien ohne Werbungskosten-Eigenschaft (WEG-Rücklage) werden getrennt
  ausgewiesen und nicht abgezogen.
- AfA linear je Erwerb: (Kaufpreis + Nebenkosten) × Gebäudeanteil × Satz,
  im ersten Jahr zeitanteilig ab dem Monat des AfA-Beginns, höchstens bis zum
  Restwert. Erwerbe über mehrere Objekte anteilig nach Kaufpreisanteilen.
- Zinsen und andere Kosten zu einem Darlehen oder Erwerb gehören zu dessen Einheiten,
  gemeinsame Kosten des Hauses verteilen sich nach dem gewählten Schlüssel.

Sonderfälle (10-Tage-Regel, noch nicht übernommene Zinsen aus dem Darlehensplan, fehlende Angaben)
werden als Hinweis gemeldet, nicht still eingerechnet.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

from sqlalchemy.orm import Session

from app.geld import auf_cent
from app.models import Ausgabe, Darlehen, EigeneKategorie, Einheit, Erwerb, Immobilie, Mietvertrag
from app.services import anlage_v, anmietung, betriebskosten, darlehensplan
from app.services import kategorien as K
from app.services.ausgabe_zahlungen import grundsteuerabfluesse
from app.services.einheitsnamen import adressen
from app.services.finanzierung import am_objekt, darlehen_einheiten, gewicht, objekt_betrag
from app.services.ruecklagen import OHNE_FLAECHE
from app.services.mietkonto import NULL, TITELFORDERUNGEN, TITELKOSTEN, TITELZINSEN, fmt_euro, rest_vor_rueckzahlung

CENT = Decimal("0.01")
AFA_FEHLT = "Gebäudeanteil oder AfA-Satz fehlt; die AfA ist nicht berechnet."
UEBERGANG_VORLAEUFIG = "Der Übergang von Nutzen und Lasten ist vorläufig."
ANTEILE_FEHLEN = ("Die Einheiten haben verschiedene Gebäudeanteile, es fehlen aber Kaufpreisanteile oder ein Gebäudeanteil; "
                  "die AfA ist nicht berechnet.")
BFH_HINWEIS = ("Maßgeblich ist grundsätzlich die Aufteilung im Kaufvertrag, sofern sie die realen Wertverhältnisse nicht "
               "grundlegend verfehlt. Die Arbeitshilfe des BMF ist für Finanzgerichte nicht bindend (BFH, Urteil vom "
               "21.07.2020, IX R 26/19).")
# § 6f EStG gilt für Kaufverträge nach der Verkündung des Jahressteuergesetzes 2026 (BGBl. 2026 I Nr. 408).
AUFTEILUNG_GESETZ_NACH = date(2026, 12, 22)
GESETZ_HINWEIS = ("Maßgeblich ist die Aufteilung im Kaufvertrag, sofern sie die realen Wertverhältnisse nicht grundsätzlich verfehlt "
                  "und wirtschaftlich vertretbar ist. Sonst darf das Ergebnis der Arbeitshilfe des BMF zugrunde gelegt werden; "
                  "abweichen lässt sich nur mit einem Gutachten nach Ortsbesichtigung (§ 6f EStG, für Kaufverträge ab dem 23.12.2026).")
GRUPPEN_REIHENFOLGE = [K.GRUPPE_GRUNDSTEUER, K.GRUPPE_BETRIEB, K.GRUPPE_VERSICHERUNG, K.GRUPPE_ERHALTUNG,
                       K.GRUPPE_VERWALTUNG, K.GRUPPE_FINANZIERUNG, K.GRUPPE_SONSTIGES]


def _r(d: Decimal) -> Decimal:
    return d.quantize(CENT, rounding=ROUND_HALF_UP)


def _um_jahreswechsel(d: date) -> bool:
    """Innerhalb von 10 Tagen vor oder nach dem Jahreswechsel (22.12. bis 10.01.)."""
    return (d.month == 12 and d.day >= 22) or (d.month == 1 and d.day <= 10)


def fortfuehrung(e: Erwerb) -> bool:
    """Unentgeltlicher Erwerb mit Werten des Rechtsvorgängers: die AfA
    wird mit dessen Bemessungsgrundlage fortgeführt (vgl. § 11d EStDV). Nur Vorschlag."""
    return (e.art or "kauf") in ("erbschaft", "schenkung") and e.vorgaenger_afa_basis is not None


def aufteilung_hinweis(e: Erwerb) -> str:
    """Rechtslage zur Kaufpreisaufteilung nach dem Datum des Kaufvertrags."""
    if e.vertragsdatum is None and e.datum > AUFTEILUNG_GESETZ_NACH:
        return ("Das Vertragsdatum fehlt. Für Kaufverträge ab dem 23.12.2026 gilt § 6f EStG, für ältere die Rechtsprechung "
                "(BFH IX R 26/19). Bitte das Vertragsdatum am Erwerb ergänzen.")
    return GESETZ_HINWEIS if (e.vertragsdatum or e.datum) > AUFTEILUNG_GESETZ_NACH else BFH_HINWEIS


def gebaeudeanteil_einheit(e: Erwerb, einheit: Einheit) -> Decimal | None:
    """Eigener Gebäudeanteil der Einheit, sonst der des Erwerbs (in Prozent)."""
    eigener = einheit.eigener_gebaeudeanteil
    return auf_cent(eigener.gebaeudeanteil) if eigener is not None else auf_cent(e.gebaeudeanteil)


def _verschiedene_anteile(e: Erwerb) -> bool:
    return not fortfuehrung(e) and len({gebaeudeanteil_einheit(e, x) for x in e.einheiten}) > 1


def gebaeudegewichte(e: Erwerb) -> dict[int, Decimal] | None:
    """Gebäudewert je Einheit als Anteil am ganzen Erwerb (Kaufpreisanteil × Gebäudeanteil).

    Nur nötig, wenn die Einheiten verschiedene Gebäudeanteile haben; None, wenn dafür Angaben fehlen.
    """
    if not kaufpreisanteile_vollstaendig(e.einheiten):
        return None
    summe = sum((auf_cent(x.kaufpreisanteil or 0) for x in e.einheiten), NULL)
    gewichte = {}
    for x in e.einheiten:
        prozent = gebaeudeanteil_einheit(e, x)
        if prozent is None:
            return None
        gewichte[x.id] = auf_cent(x.kaufpreisanteil or 0) / summe * prozent / 100
    return gewichte


def gebaeudeanteil_gesamt(e: Erwerb) -> Decimal | None:
    """Gebäudeanteil des ganzen Erwerbs in Prozent, bei verschiedenen Anteilen nach Kaufpreisanteilen gewichtet."""
    if _verschiedene_anteile(e):
        gewichte = gebaeudegewichte(e)
        return None if gewichte is None else sum(gewichte.values(), NULL) * 100
    return gebaeudeanteil_einheit(e, e.einheiten[0]) if e.einheiten else auf_cent(e.gebaeudeanteil)


def gebaeudeanteil_methoden(e: Erwerb) -> set[str]:
    eigene = [x.eigener_gebaeudeanteil for x in e.einheiten]
    methoden = {x.methode for x in eigene if x is not None}
    if e.gebaeudeanteil_methode and (not eigene or None in eigene):
        methoden.add(e.gebaeudeanteil_methode)
    return methoden


def afa_fehlt(e: Erwerb) -> str | None:
    """Warum sich die AfA nicht berechnen lässt; None = alle Angaben sind da."""
    if bemessungsgrundlage(e) is not None and e.afa_satz is not None:
        return None
    return ANTEILE_FEHLEN if _verschiedene_anteile(e) and e.afa_satz is not None else AFA_FEHLT


def bemessungsgrundlage(e: Erwerb) -> Decimal | None:
    if fortfuehrung(e):
        return auf_cent(e.vorgaenger_afa_basis)
    prozent = gebaeudeanteil_gesamt(e)
    if prozent is None:
        return None
    return _r((auf_cent(e.kaufpreis) + auf_cent(e.nebenkosten or 0)) * prozent / 100)


def afa_anteil(e: Erwerb, immobilie_id: int, einheiten: set[int], je_aktenzeichen: bool = True) -> tuple[Decimal | None, str | None]:
    """Anteil der Einheiten eines Objekts an der AfA des Erwerbs, dazu der Hinweis zur Aufteilung."""
    if _verschiedene_anteile(e):
        gewichte = gebaeudegewichte(e)
        if gewichte is None:
            return None, ANTEILE_FEHLEN
        drin = sum((gewichte[x.id] for x in e.einheiten if x.immobilie_id == immobilie_id and x.id in einheiten), NULL)
        werte = ", ".join(f"{x.bezeichnung or x.typ} {gebaeudeanteil_einheit(e, x):f} %".replace(".", ",") for x in e.einheiten)
        return drin / sum(gewichte.values(), NULL), f"AfA nach Kaufpreisanteil und Gebäudeanteil je Einheit ({werte})."
    anteil = objekt_anteil(e, immobilie_id)
    g_anteil, hinweis = _erwerb_gruppenanteil(e, immobilie_id, einheiten, je_aktenzeichen)
    if anteil is None:
        hinweis = " ".join(filter(None, (hinweis, "Der Erwerb umfasst mehrere Objekte, die Kaufpreisanteile fehlen; die AfA ist nicht aufgeteilt.")))
    return (None if anteil is None or g_anteil is None else anteil * g_anteil), hinweis


def afa_je_jahr(e: Erwerb, bis_jahr: int) -> dict[int, Decimal]:
    """AfA des ganzen Erwerbs je Jahr bis bis_jahr (linear, erstes Jahr zeitanteilig)."""
    bmg = bemessungsgrundlage(e)
    if bmg is None or e.afa_satz is None:
        return {}
    beginn = e.afa_beginn or e.datum
    jahresbetrag = bmg * auf_cent(e.afa_satz) / 100
    bisher = auf_cent(e.vorgaenger_afa_bisher or 0) if fortfuehrung(e) else NULL
    rest, plan = max(bmg - bisher, NULL), {}
    for jahr in range(beginn.year, bis_jahr + 1):
        monate = 13 - beginn.month if jahr == beginn.year else 12
        betrag = min(rest, _r(jahresbetrag * monate / 12))
        plan[jahr] = betrag
        rest -= betrag
    return plan


def kaufpreisanteile_vollstaendig(einheiten: list[Einheit]) -> bool:
    anteile = [e.kaufpreisanteil for e in einheiten]
    return all(a is not None for a in anteile) and sum(anteile, NULL) > 0


def objekt_anteil(e: Erwerb, immobilie_id: int) -> Decimal | None:
    """Anteil des Objekts am Erwerb (1 bei nur einem Objekt; sonst nach Kaufpreisanteilen)."""
    objekte = {x.immobilie_id for x in e.einheiten}
    if objekte == {immobilie_id}:
        return Decimal(1)
    eigene = [x.kaufpreisanteil for x in e.einheiten if x.immobilie_id == immobilie_id]
    alle = [x.kaufpreisanteil for x in e.einheiten]
    if not kaufpreisanteile_vollstaendig(e.einheiten):
        return None
    return sum(eigene, NULL) / sum(alle, NULL)


def az(e: Einheit) -> str:
    """Aktenzeichen laut Grundsteuermessbescheid; leer = nicht erfasst."""
    return (e.grundsteuer_aktenzeichen or "").strip()


SCHLUESSEL_TEXT = {"flaeche": "Wohnfläche", "kaufpreis": "Kaufpreisanteil"}


def _schluesselwert(e: Einheit, schluessel: str) -> Optional[Decimal]:
    if schluessel == "kaufpreis":
        from app.services.finanzierung import kaufpreis_einheit

        return kaufpreis_einheit(e)
    return Decimal(str(e.flaeche)) if e.flaeche else None


def gemeinsamer_anteil(gruppe: list[Einheit], alle: list[Einheit], schluessel: str) -> tuple[Optional[Decimal], Optional[str]]:
    """Anteil einer Aktenzeichen-Gruppe an Kosten ohne Einheitsbezug (Vorschlag nach m² oder Kaufpreisanteil)."""
    if len(gruppe) == len(alle):
        return Decimal(1), None
    werte = {e.id: _schluesselwert(e, schluessel) for e in alle}
    if schluessel == "flaeche" and any(werte.values()):
        # Stellplätze und Garagen haben keine Wohnfläche und zählen mit 0, wie bei den Kennzahlen.
        werte |= {e.id: Decimal(0) for e in alle if werte[e.id] is None and (e.typ or "").strip().lower() in OHNE_FLAECHE}
    if any(w is None for w in werte.values()) or sum(werte.values(), Decimal(0)) <= 0:
        fehlt = ", ".join(e.bezeichnung or e.typ or f"Einheit {e.id}" for e in alle if werte[e.id] is None)
        return None, (f"Kosten ohne Einheitsbezug lassen sich nicht aufteilen: {SCHLUESSEL_TEXT[schluessel]} fehlt für {fehlt}. "
                      "Sie sind in dieser Aufstellung nicht enthalten.")
    anteil = sum((werte[e.id] for e in gruppe), Decimal(0)) / sum(werte.values(), Decimal(0))
    prozent = f"{anteil * 100:.2f}".replace(".", ",")
    return anteil, (f"Kosten ohne Einheitsbezug (z. B. Grundsteuer oder Versicherung des ganzen Hauses) sind zu {prozent} % enthalten, "
                    f"aufgeteilt nach {SCHLUESSEL_TEXT[schluessel]}. Vorschlag – bitte mit der Steuerberatung prüfen. "
                    "Bei Eigentumswohnungen teilt die Hausverwaltung das Hausgeld bereits je Einheit auf; es gehört an die Einheit.")


def hinweise_aktenzeichen(db: Session, gewaehlt: set[int]) -> list[str]:
    """Hinweise, wenn die gewählten Einheiten und die Aktenzeichen laut Grundsteuermessbescheid nicht zusammenpassen."""
    je_zeichen: dict[str, list[Einheit]] = defaultdict(list)
    for e in db.query(Einheit).order_by(Einheit.id):
        if az(e):
            je_zeichen[az(e)].append(e)
    drin = {z: [e for e in liste if e.id in gewaehlt] for z, liste in sorted(je_zeichen.items())}
    drin = {z: liste for z, liste in drin.items() if liste}

    def namen(liste: list[Einheit]) -> str:
        return ", ".join(e.bezeichnung or e.typ or f"Einheit {e.id}" for e in liste)

    hinweise = []
    if len(drin) > 1:
        hinweise.append("Die gewählten Einheiten haben verschiedene Aktenzeichen laut Grundsteuermessbescheid ("
                        + "; ".join(f"{z}: {namen(liste)}" for z, liste in drin.items())
                        + "). Für jedes Aktenzeichen ist in der Regel eine eigene Anlage V abzugeben.")
    for z in drin:
        weitere = [f"{namen([e])} („{e.immobilie.name}“)" for e in je_zeichen[z] if e.id not in gewaehlt]
        if weitere:
            hinweise.append(f"Zum Aktenzeichen {z} gehören auch {', '.join(weitere)}. Für die Anlage V bitte die Aufstellung je Aktenzeichen wählen.")
    return hinweise


def _erwerb_gruppenanteil(e, immobilie_id: int, einheiten: set[int], je_aktenzeichen: bool = True) -> tuple[Optional[Decimal], Optional[str]]:
    eigene = [x for x in e.einheiten if x.immobilie_id == immobilie_id]
    drin = [x for x in eigene if x.id in einheiten]
    if len(drin) == len(eigene):
        return Decimal(1), None
    if kaufpreisanteile_vollstaendig(eigene):
        return (sum((Decimal(x.kaufpreisanteil) for x in drin), Decimal(0)) / sum((Decimal(x.kaufpreisanteil) for x in eigene), Decimal(0)),
                f"AfA nach den Kaufpreisanteilen der {'Einheiten dieses Aktenzeichens' if je_aktenzeichen else 'gewählten Einheiten'}.")
    if all(x.flaeche for x in eigene):
        return (sum((Decimal(str(x.flaeche)) for x in drin), Decimal(0)) / sum((Decimal(str(x.flaeche)) for x in eigene), Decimal(0)),
                f"AfA nach Wohnfläche auf die {'Aktenzeichen' if je_aktenzeichen else 'Einheiten'} aufgeteilt, weil Kaufpreisanteile fehlen. Vorschlag – bitte prüfen.")
    return None, f"Der Erwerb umfasst {'Einheiten mehrerer Aktenzeichen' if je_aktenzeichen else 'weitere Einheiten'}; ohne Kaufpreisanteile oder Flächen ist die AfA nicht aufgeteilt."


def erwerbsaufteilung_fehlt(erwerb: Erwerb) -> bool:
    gruppen: dict[int, dict[str, set[int]]] = defaultdict(lambda: defaultdict(set))
    for einheit in erwerb.einheiten:
        gruppen[einheit.immobilie_id][az(einheit)].add(einheit.id)
    return any(
        objekt_anteil(erwerb, objekt_id) is None
        or any(_erwerb_gruppenanteil(erwerb, objekt_id, ids)[0] is None for ids in aktenzeichen.values())
        for objekt_id, aktenzeichen in gruppen.items()
    )


def einnahme_einzelposten(vertrag: Mietvertrag, jahr: int):
    """Zahlungsbezogene Quellen der Bestandsaufstellung, vor jeder Aggregation.

    Eine Forderung ist nur Kontext. Der Rest der Zahlung wird genau einmal erfasst.
    Mehrdeutige Einheitsbezüge und Jahreswechsel sind für die Zuordnung je Beteiligtem separat gekennzeichnet;
    die bisherige Objektaufstellung behält ihren bisherigen Zuordnungsvorschlag.
    """
    for r in vertrag.rueckzahlungen:
        if r.datum.year == jahr:
            yield {"quelle": "mietrueckzahlung", "quelle_id": r.id, "einheit_id": vertrag.einheit_id,
                   "datum": r.datum, "art": "mietrueckzahlung", "betrag": -r.betrag,
                   "mehrdeutig": len(vertrag.einheit_ids) > 1, "jahreswechsel": None,
                   "leistung": r.datum, "monatlich": False}
    nicht_monatlich = (betriebskosten.NACHFORDERUNG, *TITELFORDERUNGEN)
    for z in vertrag.zahlungen:
        if z.datum.year != jahr:
            continue
        if z.art == "sonstiges":
            yield {"quelle": "zahlung", "quelle_id": z.id, "einheit_id": vertrag.einheit_id,
                   "datum": z.datum, "art": "sonstige", "betrag": auf_cent(z.betrag),
                   "mehrdeutig": len(vertrag.einheit_ids) > 1, "jahreswechsel": None,
                   "leistung": z.datum, "monatlich": False}
            continue
        if z.art in (betriebskosten.ERSTATTUNG, betriebskosten.AUFRECHNUNG_ERSTATTUNG):
            einheit_id = betriebskosten.auszahlung_einheit(z)
            if einheit_id is not None:
                yield {"quelle": "zahlung", "quelle_id": z.id, "einheit_id": einheit_id, "datum": z.datum,
                       "art": "betriebskosten_erstattung", "betrag": auf_cent(z.betrag),
                       "mehrdeutig": False, "jahreswechsel": None, "leistung": z.datum, "monatlich": False}
            continue
        if z.art not in ("miete", betriebskosten.NACHZAHLUNG, betriebskosten.AUFRECHNUNG):
            continue
        for zu in z.zuordnungen:
            f = zu.forderung
            jahreswechsel = None
            if z.art == "miete" and f.typ not in nicht_monatlich and _um_jahreswechsel(z.datum) and f.monat.year != z.datum.year:
                jahreswechsel = f"Mietzahlung vom {z.datum:%d.%m.%Y} für {f.monat:%m/%Y}"
            art = {"nk_vorauszahlung": "umlagen", betriebskosten.NACHFORDERUNG: "betriebskosten_nachzahlung",
                   TITELZINSEN: TITELZINSEN, TITELKOSTEN: TITELKOSTEN}.get(f.typ, "miete")
            yield {"quelle": "zahlung_zuordnung", "quelle_id": zu.id,
                   "einheit_id": f.einheit_id if f.einheit_id is not None else vertrag.einheit_id,
                   "datum": z.datum, "art": art,
                   "betrag": auf_cent(zu.betrag), "mehrdeutig": f.einheit_id is None and len(vertrag.einheit_ids) > 1,
                   "jahreswechsel": jahreswechsel,
                   # Leistungsmonat für die Phase (Untervermietung/Eigentum); Steuerjahr bleibt das Zahlungsjahr
                   "leistung": z.datum if f.typ in TITELFORDERUNGEN else f.monat,
                   "monatlich": f.typ not in nicht_monatlich}
        yield {"quelle": "zahlung_rest", "quelle_id": z.id, "einheit_id": vertrag.einheit_id,
               "datum": z.datum, "art": "ohne_zuordnung", "betrag": rest_vor_rueckzahlung(z),
               "mehrdeutig": len(vertrag.einheit_ids) > 1, "jahreswechsel": None, "leistung": z.datum, "monatlich": False}


def ausgabe_jahresbezug(a: Ausgabe, kategorie: str) -> date | None:
    return (a.leistung_von or a.vorlage_termin) if kategorie == "grundsteuer" else a.vorlage_termin


def ausgabe_jahreswechsel(a: Ausgabe, kategorie: str, tag: date | None) -> bool:
    bezug = ausgabe_jahresbezug(a, kategorie)
    return bool(tag and bezug and _um_jahreswechsel(tag) and bezug.year != tag.year)


def ausgabe_einzelposten(a: Ausgabe, eigene_namen: dict[int, str], zahlungen=None):
    """Ausgabenpositionen mit bisheriger Klassifikation; bei Bescheiden je tatsächlichem Abfluss."""
    if zahlungen is None:
        zahlungen = ((p, a.bezahlt_am, p.betrag) for p in a.positionen)
    for p, tag, betrag in zahlungen:
        k = K.grundkategorie(p.kategorie)
        name = (k.name if k else p.kategorie) + (f" · {eigene_namen[p.eigene_kategorie_id]}" if p.eigene_kategorie_id in eigene_namen else "")
        yield {"quelle": "ausgabe_position", "quelle_id": p.id, "einheit_id": a.einheit_id,
               "immobilie_id": a.immobilie_id, "datum": tag, "kategorie": p.kategorie,
               "bezeichnung": name, "gruppe": k.steuergruppe if k else K.GRUPPE_SONSTIGES,
               "betrag": auf_cent(betrag), "abziehbar": not (k is not None and not k.werbungskosten),
               "jahreswechsel": ausgabe_jahreswechsel(a, p.kategorie, tag)}


EINNAHME_ZEILEN = {
    "miete": "Mieteinnahmen (Kaltmiete, Stellplätze)",
    "umlagen": "Umlagen (Nebenkostenvorauszahlungen)",
    "betriebskosten_nachzahlung": "Nachzahlungen aus Betriebskostenabrechnungen",
    "betriebskosten_erstattung": "Erstattungen aus Betriebskostenabrechnungen",
    "ohne_zuordnung": "Mietzahlungen ohne Zuordnung",
    "sonstige": "Sonstige Zahlungen der Mieter",
    "mietrueckzahlung": "Rückzahlung an Mieter (Abfluss)",
    TITELZINSEN: "Zinsen aus Mietforderungen (Zufluss)",
    TITELKOSTEN: "Erstattete Verfahrenskosten (Zufluss)",
}
TITELSTEUER_HINWEIS = "Steuerliche Zuordnung mit der Steuerberatung klären"
FINANZ_SOFORT_ZEILE = "Finanzierungs- und sofort abziehbare Kosten aus dem Erwerb"
FINANZ_SOFORT_KATEGORIE = "erwerb_finanzierung_sofort"  # keine Grundkategorie; nur für die Zuordnung zur Anlage V


def _gruppenbeleg(db: Session, gruppe_id: Optional[int]) -> Optional[int]:
    """Gemeinsamer Beleg einer Ausgabengruppe (ein Beleg für mehrere Teilausgaben)."""
    if gruppe_id is None:
        return None
    from app.models import AusgabeGruppe

    g = db.get(AusgabeGruppe, gruppe_id)
    return g.dokument_id if g is not None else None


def aufstellung(db: Session, immobilie: Immobilie, jahr: int, aktenzeichen: Optional[str] = None, schluessel: str = "flaeche",
                *, einheit_ids: Optional[set[int]] = None, objektuebergreifend: bool = False, posten: Optional[list] = None) -> dict:
    """Anlage V je Objekt oder – mit `aktenzeichen` – je Aktenzeichen laut Grundsteuermessbescheid (leer = ohne Aktenzeichen).

    Mit `einheit_ids` nur für diese Einheiten des Objekts (Aufstellung je Einheit oder Erwerb).

    Mit `posten` (Liste) sammelt die Funktion jeden Einzelposten so, wie er in die Summen eingeht
    (Beträge nach Aufteilung), für Übergabepaket und Belegverweis.
    """
    sammeln = posten  # „posten“ ist weiter unten auch der Name der Ausgabenpositionen
    von, bis = date(jahr, 1, 1), date(jahr, 12, 31)
    alle_einheiten = db.query(Einheit).filter(Einheit.immobilie_id == immobilie.id).order_by(Einheit.id).all()
    gruppe = alle_einheiten if aktenzeichen is None else [e for e in alle_einheiten if az(e) == aktenzeichen.strip()]
    if aktenzeichen is not None and not gruppe:
        raise ValueError("Zu diesem Aktenzeichen gibt es im Objekt keine Einheit.")
    if einheit_ids is not None:
        gruppe = [e for e in gruppe if e.id in einheit_ids]
    auswahl = aktenzeichen is not None or einheit_ids is not None
    einheiten = {e.id for e in gruppe}
    einheit_namen = {e.id: e.bezeichnung or e.typ or f"Einheit {e.id}" for e in alle_einheiten}
    faktor, faktor_hinweis = gemeinsamer_anteil(gruppe, alle_einheiten, schluessel)
    darlehen_am_objekt = db.query(Darlehen).filter(am_objekt([immobilie.id])).order_by(Darlehen.id).all()
    finanziert = {d.id: {e.id for e in darlehen_einheiten(db, d, alle_einheiten)} for d in darlehen_am_objekt}
    grundlagen: set[str] = set()

    def anteil_an(betroffen: Optional[set[int]]) -> tuple[Optional[Decimal], bool]:
        """Anteil der Gruppe an Kosten für bestimmte Einheiten (Darlehen, Erwerb); für das ganze Haus (True) der gewählte Schlüssel."""
        betroffene = [e for e in alle_einheiten if betroffen is not None and e.id in betroffen]
        if not betroffene or len(betroffene) == len(alle_einheiten):
            return faktor, True
        drin = [e for e in betroffene if e.id in einheiten]
        if len(drin) in (0, len(betroffene)):
            return Decimal(1 if drin else 0), False
        gewichte = [gewicht(e, betroffene) for e in drin]
        grundlagen.add(gewichte[0][1] or "Kaufpreisanteil")
        return sum((g for g, _ in gewichte), Decimal(0)), False

    def kostenanteil(a: Ausgabe) -> tuple[Optional[Decimal], bool]:
        """Anteil der Gruppe an einer Ausgabe ohne Einheitsbezug."""
        if a.darlehen_id is not None:
            return anteil_an(finanziert.get(a.darlehen_id))
        return anteil_an({e.id for e in alle_einheiten if e.erwerb_id == a.erwerb_id} if a.erwerb_id is not None else None)

    gemeinsam_enthalten = False
    gemeinsam_ohne = NULL
    vertraege = [v for v in db.query(Mietvertrag).all() if einheiten.intersection(v.einheit_ids)]
    hinweise: list[str] = []
    pruefen_jahreswechsel: list[str] = []
    # Untervermietung angemieteter Einheiten: Leistungen in der Anmietungsphase gehören
    # in die Aufstellung Untervermietung (Anlage V-Sonstige), nicht in die Anlage V. Gleiche Anteilsrechnung wie dort.
    phasen = anmietung.Phasen(db, [e.id for e in alle_einheiten])
    untervermietung = NULL

    # --- Einnahmen ---
    miete = umlagen = ohne_zuordnung = sonstige = nachzahlungen = erstattungen = NULL
    titel: dict[str, Decimal] = defaultdict(lambda: NULL)
    rueckzahlungen = NULL
    mehrdeutig = NULL
    for v in vertraege:
        if einheit_ids is not None:
            bezug_unklar = not set(v.einheit_ids) <= einheiten
        else:
            bezug_unklar = objektuebergreifend and any(e.immobilie_id != v.einheit.immobilie_id for e in v.weitere_einheiten)
        for p in einnahme_einzelposten(v, jahr):
            if p["einheit_id"] not in einheiten:
                continue
            uv_anteil, _ = phasen.anteil(p["einheit_id"], p["leistung"], p["monatlich"])
            if uv_anteil:
                uv = _r(p["betrag"] * uv_anteil)
                untervermietung += uv
                p = {**p, "betrag": p["betrag"] - uv}
                if not p["betrag"]:
                    continue
            if bezug_unklar and p["mehrdeutig"]:
                mehrdeutig += p["betrag"]
            if p["art"] == "sonstige":
                sonstige += p["betrag"]
            elif p["art"] == "umlagen":
                umlagen += p["betrag"]
            elif p["art"] == "miete":
                miete += p["betrag"]
            elif p["art"] == "betriebskosten_nachzahlung":
                nachzahlungen += p["betrag"]
            elif p["art"] == "betriebskosten_erstattung":
                erstattungen += p["betrag"]
            elif p["art"] == "mietrueckzahlung":
                rueckzahlungen += p["betrag"]
            elif p["art"] in TITELFORDERUNGEN:
                titel[p["art"]] += p["betrag"]
            else:
                ohne_zuordnung += p["betrag"]
            if p["jahreswechsel"]:
                pruefen_jahreswechsel.append(p["jahreswechsel"])
            if sammeln is not None:
                sammeln.append({"bereich": "Einnahmen", "zeile": EINNAHME_ZEILEN.get(p["art"], EINNAHME_ZEILEN["ohne_zuordnung"]),
                               "art": p["art"] if p["art"] in EINNAHME_ZEILEN else "ohne_zuordnung",
                               "gruppe": "", "datum": p["datum"], "betrag": p["betrag"], "objekt": immobilie.name,
                               "einheit": einheit_namen.get(p["einheit_id"], ""), "text": f"Zahlung zu Mietvertrag Nr. {v.id}",
                               "rechnungsnummer": "", "quelle": f"{p['quelle']}:{p['quelle_id']}", "dokument_id": None})
    if ohne_zuordnung:
        hinweise.append(f"Mietzahlungen von {fmt_euro(ohne_zuordnung)} sind keiner Forderung zugeordnet; sie sind als Miete ausgewiesen, aber nicht nach Miete und Umlagen getrennt.")
    if sonstige:
        hinweise.append("Sonstige Zahlungen der Mieter (z. B. Nachzahlungen aus der Nebenkostenabrechnung) sind gesondert ausgewiesen; bitte zuordnen.")
    if mehrdeutig:
        hinweise.append(f"Zahlungen über {fmt_euro(mehrdeutig)} aus {'objektübergreifenden Verträgen' if einheit_ids is None else 'Verträgen über mehrere Einheiten'} haben keinen eindeutigen "
                        "Einheitsbezug. Die Beträge sind als Vorschlag bei der Haupteinheit enthalten. Bitte mit der Steuerberatung prüfen.")
    # „art“ bestimmt die Zeile im Vordruck der Anlage V (app/services/anlage_v.py)
    einnahmen = [
        {"zeile": EINNAHME_ZEILEN["miete"], "betrag": miete, "art": "miete"},
        {"zeile": EINNAHME_ZEILEN["umlagen"], "betrag": umlagen, "art": "umlagen"},
    ]
    for art, betrag in (("betriebskosten_nachzahlung", nachzahlungen), ("betriebskosten_erstattung", erstattungen),
                        ("ohne_zuordnung", ohne_zuordnung), ("sonstige", sonstige), ("mietrueckzahlung", rueckzahlungen)):
        if betrag:
            einnahmen.append({"zeile": EINNAHME_ZEILEN[art], "betrag": betrag, "art": art})
    if titel or rueckzahlungen:
        hinweise.append(TITELSTEUER_HINWEIS)
    if titel:
        einnahmen.extend({"zeile": EINNAHME_ZEILEN[art], "betrag": betrag, "art": art} for art, betrag in sorted(titel.items()))
    einnahmen_summe = sum((x["betrag"] for x in einnahmen), NULL)

    # --- Werbungskosten ---
    eigene_namen = {k.id: k.name for k in db.query(EigeneKategorie)}
    je_kategorie: dict[tuple[str, str], Decimal] = defaultdict(lambda: NULL)
    kategorie_je_zeile: dict[tuple[str, str], str] = {}
    nicht_abziehbar: dict[str, Decimal] = defaultdict(lambda: NULL)
    schuldzinsen_ohne_darlehen = False
    offen = NULL
    grundsteuer = grundsteuerabfluesse(db, [immobilie.id])
    for a in db.query(Ausgabe).filter(Ausgabe.immobilie_id == immobilie.id):
        zahlungen = grundsteuer.get(a.id)
        posten = list(ausgabe_einzelposten(a, eigene_namen, zahlungen))
        im_jahr = [p for p in posten if p["datum"] and von <= p["datum"] <= bis]
        if a.einheit_id is not None:
            if a.einheit_id not in einheiten:
                continue
            f = Decimal(1)
            uv_anteil, _ = phasen.anteil(a.einheit_id, a.datum, False)
        else:
            f, ganzes_haus = kostenanteil(a)
            if f == 0:
                continue
            gemeinsam_enthalten |= ganzes_haus and bool(im_jahr)
            uv_anteil = Decimal(1) if phasen.ganz_angemietet([e.id for e in alle_einheiten], a.datum) else Decimal(0)
        if uv_anteil:
            # Leistung in der Anmietungsphase: ganz in die Aufstellung Untervermietung (Anlage V-Sonstige)
            untervermietung += sum((_r(p["betrag"] * (f if a.einheit_id is None and f is not None else 1)) for p in im_jahr
                                    if p["kategorie"] != "hauptmiete"), NULL)
            continue
        if f is None:
            gemeinsam_ohne += sum((p["betrag"] for p in im_jahr), NULL)
            continue
        if a.bezahlt_am is None and von <= (a.vorlage_termin if a.id in grundsteuer else a.datum) <= bis:
            rest = sum((p.betrag for p in a.positionen), NULL) - sum((p["betrag"] for p in posten), NULL) if zahlungen is not None else None
            offen += _r(rest * f) if rest is not None else sum((_r(auf_cent(p.betrag) * f) for p in a.positionen), NULL)
        for p in im_jahr:
            if p["jahreswechsel"]:
                bezug = ausgabe_jahresbezug(a, p["kategorie"])
                periode = (f"für Leistungsjahr {bezug.year}" if p["kategorie"] == "grundsteuer"
                           else f"für Termin {bezug:%d.%m.%Y}")
                pruefen_jahreswechsel.append(
                    f"Ausgabe {a.lieferant or ''} vom {p['datum']:%d.%m.%Y} {periode}".replace("  ", " ")
                )
            if sammeln is not None:
                sammeln.append({"bereich": "Werbungskosten" if p["abziehbar"] else "Nicht abgezogen", "zeile": p["bezeichnung"],
                               "kategorie": p["kategorie"],
                               "gruppe": p["gruppe"] if p["abziehbar"] else "", "datum": p["datum"], "betrag": _r(p["betrag"] * f),
                               "objekt": immobilie.name, "einheit": einheit_namen.get(a.einheit_id, "") if a.einheit_id else "",
                               "text": a.lieferant or "", "rechnungsnummer": a.rechnungsnummer or "",
                               "quelle": f"ausgabe:{a.id}",
                               "dokument_id": a.dokument_id or _gruppenbeleg(db, a.gruppe_id)})
            if not p["abziehbar"]:
                nicht_abziehbar[p["bezeichnung"]] += _r(p["betrag"] * f)
                continue
            je_kategorie[(p["gruppe"], p["bezeichnung"])] += _r(p["betrag"] * f)
            kategorie_je_zeile.setdefault((p["gruppe"], p["bezeichnung"]), p["kategorie"])
            schuldzinsen_ohne_darlehen |= p["kategorie"] == "schuldzinsen" and a.darlehen_id is None
    # Finanzierungs- und sofort abziehbare Erwerbsnebenkosten: Käuferpositionen mit steuer
    # "finanzierung"/"sofort" werden im Jahr von bezahlt_am als Werbungskosten ausgewiesen (anteilig wie die AfA).
    # Anschaffungsnebenkosten (steuer = "anschaffung") bleiben ausschließlich in der AfA-Bemessungsgrundlage.
    finanz_sofort = NULL
    finanz_ohne_datum = False
    finanz_nicht_aufgeteilt = False
    erwerbe = {x.erwerb for x in gruppe if x.erwerb is not None}
    for e in erwerbe:
        for p in e.nebenkosten_positionen:
            if p.traeger != "kaeufer" or p.steuer not in ("finanzierung", "sofort") or p.betrag is None:
                continue
            if p.bezahlt_am is None:
                # Hinweis nur im Jahr des Vertragsdatums bzw. des Übergangs
                if (e.vertragsdatum or e.datum).year == jahr:
                    finanz_ohne_datum = True
                continue
            if not (von <= p.bezahlt_am <= bis):
                continue
            anteil = objekt_anteil(e, immobilie.id)
            g_anteil, _ = _erwerb_gruppenanteil(e, immobilie.id, einheiten)
            if anteil is None or g_anteil is None:
                # Kaufpreisanteile fehlen: Kosten fallen nicht stillschweigend weg
                finanz_nicht_aufgeteilt = True
                continue
            betrag_anteil = _r(auf_cent(p.betrag) * anteil * g_anteil)
            finanz_sofort += betrag_anteil
            if sammeln is not None:
                sammeln.append({"bereich": "Werbungskosten", "zeile": FINANZ_SOFORT_ZEILE, "gruppe": K.GRUPPE_FINANZIERUNG,
                               "kategorie": FINANZ_SOFORT_KATEGORIE,
                               "datum": p.bezahlt_am, "betrag": betrag_anteil, "objekt": immobilie.name, "einheit": "",
                               "text": p.bezeichnung or p.art, "rechnungsnummer": "", "quelle": f"erwerbsnebenkosten:{p.id}",
                               "dokument_id": p.beleg_dokument_id})
    if finanz_sofort:
        je_kategorie[(K.GRUPPE_FINANZIERUNG, FINANZ_SOFORT_ZEILE)] += finanz_sofort
        kategorie_je_zeile[(K.GRUPPE_FINANZIERUNG, FINANZ_SOFORT_ZEILE)] = FINANZ_SOFORT_KATEGORIE
        hinweise.append("Erwerbsnebenkosten (Finanzierungskosten und sofort abziehbare Kosten) sind hier im Jahr der Zahlung "
                        "berücksichtigt. Nicht zusätzlich als Ausgabe erfassen (Doppelerfassung).")
        # Mögliche Doppelerfassung gegen früher als Ausgabe erfasste Geldbeschaffungskosten
        geldbeschaffung = NULL
        for a in db.query(Ausgabe).filter(Ausgabe.immobilie_id == immobilie.id, Ausgabe.bezahlt_am.isnot(None),
                                         von <= Ausgabe.bezahlt_am, Ausgabe.bezahlt_am <= bis):
            if a.einheit_id is not None:
                if a.einheit_id not in einheiten:
                    continue
                f = Decimal(1)
            else:
                anteil_f, _ = kostenanteil(a)
                if anteil_f is None:
                    continue
                f = anteil_f
            geldbeschaffung += sum((_r(auf_cent(p.betrag) * f) for p in a.positionen if p.kategorie == "geldbeschaffung"), NULL)
        if geldbeschaffung:
            hinweise.append(f"Möglicherweise doppelt erfasst: Geldbeschaffungskosten als Ausgabe ({fmt_euro(geldbeschaffung)}) "
                            f"und aus dem Erwerb ({fmt_euro(finanz_sofort)}) – bitte eine der beiden Buchungen entfernen.")
    if finanz_nicht_aufgeteilt:
        hinweise.append("Der Erwerb umfasst mehrere Objekte und die Kaufpreisanteile fehlen; Finanzierungs- und sofort abziehbare "
                        "Kosten sind deshalb nicht aufgeteilt und in dieser Aufstellung nicht enthalten.")
    if finanz_ohne_datum:
        hinweise.append("Erwerbsnebenkosten ohne Zahlungsdatum nicht berücksichtigt; bitte bezahlt am erfassen "
                        "(z. B. über die Bankzuordnung).")
    gruppen = []
    for g in GRUPPEN_REIHENFOLGE:
        posten = [{"zeile": name, "betrag": betrag, "kategorie": kategorie_je_zeile.get((gg, name))}
                  for (gg, name), betrag in sorted(je_kategorie.items()) if gg == g]
        if posten:
            gruppen.append({"gruppe": g, "posten": posten, "summe": sum((x["betrag"] for x in posten), NULL)})
    werbungskosten_summe = sum((g["summe"] for g in gruppen), NULL)
    if offen:
        hinweise.append(f"Im Jahr sind Rechnungen über {fmt_euro(offen)} noch nicht bezahlt; sie zählen erst im Jahr der Zahlung.")
    if untervermietung:
        hinweise.append(f"Beträge von {fmt_euro(untervermietung)} aus der Zeit, in der Einheiten nur angemietet waren, sind nicht enthalten. "
                        "Sie stehen in der Aufstellung Untervermietung (Anlage V-Sonstige).")

    def darlehensanteil(d: Darlehen, betrag: Decimal) -> Decimal:
        anteil_d, _ = anteil_an(finanziert[d.id])
        return _r(objekt_betrag(d, betrag, immobilie.id) * (Decimal(1) if anteil_d is None else anteil_d))

    zinsen_offen = sum((darlehensanteil(d, darlehensplan.kapitaldienst_darlehen(db, d, von, bis).zinsen_offen) for d in darlehen_am_objekt), NULL)
    if zinsen_offen:
        hinweise.append(f"Laut Darlehensplan sind Zinsen von {fmt_euro(zinsen_offen)} noch nicht als Ausgabe übernommen und daher nicht enthalten. "
                        "Auf der Seite Finanzierung lassen sie sich je Darlehen übernehmen.")
    if zinsen_offen and schuldzinsen_ohne_darlehen:
        hinweise.append("Es gibt Schuldzinsen als Ausgabe ohne Bezug zu einem Darlehen; bitte vor der Übernahme aus dem Plan prüfen, ob es dieselben Raten sind.")
    zugeschlagen = NULL
    for d in darlehen_am_objekt:
        plan_d = darlehensplan.berechnen(d, bis=bis)
        zuschlag = sum((z.zinsen for z in plan_d.zeilen if z.art == "aussetzung" and von <= z.datum <= bis), NULL)
        zugeschlagen += darlehensanteil(d, zuschlag)
    if zugeschlagen > 0:  # Ratenaussetzung: Zuschlag ist erst bei Zahlung Werbungskosten
        hinweise.append(f"Zugeschlagene Zinsen ({fmt_euro(zugeschlagen)}) sind erst bei Zahlung als Werbungskosten abziehbar.")
    # WEG-Jahresabrechnung: Entnahmen aus der Erhaltungsrücklage nur als Hinweis.
    from app.models_weg import WegAbrechnung
    entnahme = sum((a.ruecklage_entnahme_erhaltung for a in db.query(WegAbrechnung).filter(
        WegAbrechnung.einheit_id.in_(einheiten), WegAbrechnung.bis >= von, WegAbrechnung.bis <= bis,
        WegAbrechnung.ruecklage_entnahme_erhaltung > 0)), NULL)
    if entnahme:
        hinweise.append(f"Laut WEG-Jahresabrechnung hat die WEG {fmt_euro(entnahme)} (Anteil der Einheiten) aus der Erhaltungsrücklage "
                        "für Erhaltungsmaßnahmen ausgegeben. Solche Ausgaben können im Jahr der Verausgabung durch die WEG als "
                        "Werbungskosten abziehbar sein; die Zuführungen zur Rücklage sind es nicht. Der Betrag ist nicht in der "
                        "Aufstellung enthalten. Bitte mit der Steuerberatung klären.")

    # --- AfA je Erwerb ---
    afa_zeilen, afa_summe = [], NULL
    for e in sorted(erwerbe, key=lambda x: (x.datum, x.id)):
        methoden = gebaeudeanteil_methoden(e)
        zeile = {"erwerb_id": e.id, "bezeichnung": e.bezeichnung or f"Erwerb vom {e.datum:%d.%m.%Y}",
                 "methode": " / ".join(sorted(methoden)) or None, "gebaeudeanteil": auf_cent(gebaeudeanteil_gesamt(e)), "bemessungsgrundlage": bemessungsgrundlage(e), "afa_satz": e.afa_satz,
                 "afa_beginn": e.afa_beginn or e.datum, "anteil_objekt": None, "betrag": NULL, "restwert": None, "hinweise": []}
        if e.datum_vorlaeufig and e.datum.year <= jahr:
            zeile["hinweise"].append(UEBERGANG_VORLAEUFIG)
        if e.afa_beginn and e.afa_beginn < e.datum and not fortfuehrung(e):
            # Die AfA beginnt mit der Anschaffung (Übergang von Nutzen und Lasten, § 39 AO).
            zeile["hinweise"].append(f"Der AfA-Beginn ({e.afa_beginn:%d.%m.%Y}) liegt vor dem Übergang ({e.datum:%d.%m.%Y}). "
                                     "Vor der Anschaffung gibt es keine AfA, etwa während einer Anmietung zur Untervermietung. "
                                     "Bitte prüfen.")
        fehlt = afa_fehlt(e)
        if fehlt:
            zeile["hinweise"].append(fehlt)
        else:
            anteil, anteil_hinweis = afa_anteil(e, immobilie.id, einheiten, einheit_ids is None)
            if anteil_hinweis:
                zeile["hinweise"].append(anteil_hinweis)
            if anteil is not None:
                plan = afa_je_jahr(e, jahr)
                betrag = _r(plan.get(jahr, NULL) * anteil)
                bisher = auf_cent(e.vorgaenger_afa_bisher or 0) if fortfuehrung(e) else NULL
                zeile.update(anteil_objekt=anteil, betrag=betrag,
                             restwert=_r((zeile["bemessungsgrundlage"] - bisher - sum(plan.values(), NULL)) * anteil))
                afa_summe += betrag
            if "arbeitshilfe" in methoden and not fortfuehrung(e):
                zeile["hinweise"].append(aufteilung_hinweis(e))
            if fortfuehrung(e):
                zeile["hinweise"].append("Unentgeltlicher Erwerb: AfA mit Bemessungsgrundlage und bisheriger AfA des Rechtsvorgängers "
                                         "fortgeführt (vgl. § 11d EStDV). Vorschlag – bitte mit Steuerberatung prüfen.")
        afa_zeilen.append(zeile)
    if not erwerbe and gruppe:
        hinweise.append(f"Für {'die gewählten Einheiten' if einheit_ids is not None else 'dieses Objekt'} ist kein Erwerb angelegt; für die AfA bitte den Erwerb mit Gebäudeanteil erfassen.")

    if pruefen_jahreswechsel:
        hinweise.append("Zahlungen um den Jahreswechsel: Regelmäßig wiederkehrende Einnahmen und Ausgaben, die innerhalb von 10 Tagen "
                        "um den Jahreswechsel fließen und fällig sind, gehören nach § 11 EStG in das Jahr der wirtschaftlichen "
                        "Zugehörigkeit. Bitte prüfen: " + "; ".join(dict.fromkeys(pruefen_jahreswechsel)) + ".")
    if nicht_abziehbar:
        hinweise.append("Zuführungen zur WEG-Erhaltungsrücklage sind bei Zahlung nicht abziehbar; abziehbar ist erst die Verwendung für Erhaltungsaufwand laut Abrechnung.")

    # Anlage V wird je Grundstück abgegeben; Zeile 6 nennt das Aktenzeichen laut Grundsteuermessbescheid
    # (bisher Einheitswert-Aktenzeichen). Mit `aktenzeichen` gilt die Aufstellung nur für dessen Einheiten.
    gruppen_az: dict[str, list[str]] = defaultdict(list)
    ohne_az: list[str] = []
    for e in gruppe if einheit_ids is not None else alle_einheiten:
        name = e.bezeichnung or e.typ or f"Einheit {e.id}"
        (gruppen_az[az(e)] if az(e) else ohne_az).append(name)
    if not auswahl and len(gruppen_az) > 1:
        hinweise.append("Die Einheiten dieses Objekts haben verschiedene Aktenzeichen laut Grundsteuermessbescheid ("
                        + "; ".join(f"{k}: {', '.join(n)}" for k, n in sorted(gruppen_az.items()))
                        + "). Für jedes Aktenzeichen ist in der Regel eine eigene Anlage V abzugeben: bitte oben das Aktenzeichen wählen. "
                        "Diese Aufstellung fasst das ganze Objekt zusammen.")
    if gruppen_az and ohne_az and aktenzeichen is None:
        hinweise.append("Für " + ", ".join(ohne_az) + " ist kein Aktenzeichen laut Grundsteuermessbescheid erfasst; bitte an der Einheit nachtragen.")
    if faktor_hinweis and (aktenzeichen is not None or gemeinsam_enthalten):
        hinweise.append(faktor_hinweis)
    if grundlagen:
        hinweise.append(f"Zinsen und Kosten zu Darlehen oder Erwerben mit mehreren Einheiten sind anteilig nach {' und '.join(sorted(grundlagen))} "
                        "enthalten. Vorschlag – bitte mit der Steuerberatung prüfen.")
    if gemeinsam_ohne:
        hinweise.append(f"Bezahlte Kosten ohne Einheitsbezug über {fmt_euro(gemeinsam_ohne)} sind nicht enthalten, weil der Aufteilungsschlüssel fehlt.")

    from app.models_q5 import SteuerErhaltungsverteilung
    from app.services.q5.erhaltung import ALTHINWEIS

    if any(x.einheit_id is None or x.einheit_id in einheiten or not auswahl
           for x in db.query(SteuerErhaltungsverteilung).filter_by(immobilie_id=immobilie.id, erstes_jahr=jahr, aktiv=True)):
        hinweise.append(ALTHINWEIS)
    werbungskosten_gesamt = werbungskosten_summe + afa_summe
    # Allgemeine Angaben der Anlage V (Zeilen 4 bis 12) und Hinweise zur Zuordnung nach Einheitsart
    typen = {(e.typ or "").strip().lower() for e in gruppe}
    if jahr in anlage_v.FORMULARJAHRE and miete and typen & {"garage", "stellplatz"}:
        hinweise.append(anlage_v.HINWEIS_GARAGEN)
    if jahr in anlage_v.FORMULARJAHRE and miete and "gewerbe" in typen:
        hinweise.append(anlage_v.HINWEIS_GEWERBE)
    wohnungen = [e for e in gruppe if (e.typ or "").strip().lower() == "wohnung"]
    allgemein = {
        "wohnflaeche": (sum(Decimal(str(e.flaeche)) for e in wohnungen)
                        if wohnungen and all(e.flaeche for e in wohnungen) else None),
        "erwerbe": [{"vertragsdatum": e.vertragsdatum, "uebergang": e.datum}
                    for e in sorted(erwerbe, key=lambda x: (x.datum, x.id))],
    }
    return anlage_v.anreichern({
        "allgemein": allgemein,
        "immobilie_id": immobilie.id,
        "name": immobilie.name,
        "adresse": (adressen(gruppe) if auswahl else "") or immobilie.adresse,
        "jahr": jahr,
        "aktenzeichen": [{"aktenzeichen": k, "einheiten": n} for k, n in sorted(gruppen_az.items())]
                        + ([{"aktenzeichen": "", "einheiten": ohne_az}] if gruppen_az and ohne_az else []),
        "auswahl_aktenzeichen": aktenzeichen.strip() if aktenzeichen is not None else None,
        "auswahl_einheiten": [e.bezeichnung or e.typ or f"Einheit {e.id}" for e in gruppe] if auswahl else [],
        "schluessel": schluessel if auswahl and len(gruppe) < len(alle_einheiten) else None,
        "anteil_gemeinsame_kosten": float(faktor) if auswahl and faktor is not None and len(gruppe) < len(alle_einheiten) else None,
        "einnahmen": einnahmen,
        "einnahmen_summe": einnahmen_summe,
        "werbungskosten": gruppen,
        "werbungskosten_summe": werbungskosten_summe,
        "afa": afa_zeilen,
        "afa_summe": afa_summe,
        "werbungskosten_gesamt": werbungskosten_gesamt,
        "ergebnis": einnahmen_summe - werbungskosten_gesamt,
        "nicht_abziehbar": [{"zeile": n, "betrag": b} for n, b in sorted(nicht_abziehbar.items())],
        "hinweise": hinweise,
    })
