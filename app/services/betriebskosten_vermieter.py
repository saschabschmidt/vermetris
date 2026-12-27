"""Zuständiger Vermieter einer Betriebskostenabrechnung aus den Eigentumsdaten.

Es rechnet ab, wer am letzten Tag des Abrechnungszeitraums Vermieter ist, und zwar für den ganzen
Zeitraum. Endet der Mietvertrag vorher, zählt das Mietende:

- Wechselt das Eigentum während des Zeitraums, rechnet der Erwerber ab, auch über Vorauszahlungen an
  den Veräußerer (§ 566 Abs. 1 BGB).
- Wechselt es erst danach, bleibt der Veräußerer zuständig (BGH, 03.12.2003, VIII ZR 168/03).
- War der Mieter beim Wechsel schon ausgezogen, tritt der Erwerber nicht in den Vertrag ein; der
  Veräußerer rechnet ab (BGH, 04.04.2007, VIII ZR 219/06).
- Miteigentümer rechnen gemeinsam ab. Überträgt einer seinen Anteil an einen anderen Miteigentümer,
  bleibt er Vermieter (BGH, 09.01.2019, VIII ZB 26/17).

Nachgefragt wird nur, wenn nach diesen Regeln jemand zuständig ist, der nicht mehr Eigentümer ist,
oder wenn für den maßgeblichen Tag niemand erfasst ist.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from fractions import Fraction

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import zeitbasis
from app.models_betriebskosten import (
    BetriebskostenAbrechnung as Abrechnung,
    BetriebskostenFassung as Fassung,
)
from app.models_extensions import EigentumsAnteil, Eigentuemer
from app.services.eigentum import bruch


@dataclass(frozen=True)
class Zustaendigkeit:
    vermieter: list[str]
    hinweis: str | None = None
    # Gesetzt, solange die Übernahme eine Angabe des Nutzers braucht.
    klaerung: str | None = None


def eigentumsabschnitte(db: Session, a: Abrechnung, f: Fassung) -> list[EigentumsAnteil]:
    """Anteile der Vertragseinheiten vom Beginn des Zeitraums bis zum Zugang der Abrechnung."""
    return list(db.scalars(select(EigentumsAnteil).where(
        EigentumsAnteil.einheit_id.in_(f.einheiten_ids),
        EigentumsAnteil.gueltig_ab <= _stichtag(f),
        or_(EigentumsAnteil.gueltig_bis.is_(None), EigentumsAnteil.gueltig_bis >= a.von),
    ).order_by(EigentumsAnteil.einheit_id, EigentumsAnteil.gueltig_ab, EigentumsAnteil.id)))


def ermitteln(db: Session, a: Abrechnung, f: Fassung) -> Zustaendigkeit:
    if f.vermieter_id is not None:
        person = db.get(Eigentuemer, f.vermieter_id)
        return Zustaendigkeit(
            vermieter=[person.name] if person is not None else [],
            klaerung=None if f.pruefvermerk else (
                f"Zum eingetragenen Vermieter fehlt die Grundlage. Trage {_ort(f)} im Prüfvermerk ein, warum er "
                "abrechnet, etwa „laut Kaufvertrag“."),
        )

    vertrag = a.mietvertrag
    ende = min(a.bis, vertrag.enddatum or a.bis)
    endet = "nach dem Ende des Mietvertrags" if ende < a.bis else "nach dem Ende des Abrechnungszeitraums"
    je_einheit: dict[int, list[EigentumsAnteil]] = defaultdict(list)
    for anteil in eigentumsabschnitte(db, a, f):
        je_einheit[anteil.einheit_id].append(anteil)

    vermieter: dict[int, str] = {}
    hinweise: list[str] = []
    fragen: list[str] = []
    for zeilen in je_einheit.values():
        einheit = zeilen[0].einheit
        name = einheit.bezeichnung or einheit.typ
        zustaendig = _personen(zeilen, ende)
        if not zustaendig:
            fragen.append(f"Für {name} ist am {_tag(ende)} kein Eigentümer erfasst. Ergänze ihn auf der "
                          "Objektseite unter „Eigentum je Einheit“, wenn er nur fehlt.")
            continue
        vermieter |= zustaendig
        if sum((bruch(z) for z in zeilen if _gilt(z, ende)), Fraction(0)) != 1:
            hinweise.append(f"Die Eigentumsanteile von {name} sind am {_tag(ende)} nicht vollständig erfasst.")

        weg = zustaendig.keys() - _personen(zeilen, max(ende, _stichtag(f))).keys()
        if weg:
            wechsel = min(max(z.gueltig_bis for z in zeilen if z.eigentuemer_id == ident and z.gueltig_bis)
                          for ident in weg) + timedelta(days=1)
            fragen.append(f"Das Eigentum an {name} hat am {_tag(wechsel)} gewechselt, {endet} ({_tag(ende)}). "
                          f"Die Abrechnung ist deshalb grundsätzlich noch Sache von {_namen(zustaendig)}.")
        for tag in _wechseltage(zeilen, max(a.von, vertrag.startdatum), ende):
            vorher, nachher = _personen(zeilen, tag - timedelta(days=1)), _personen(zeilen, tag)
            if nachher and nachher.keys() < vorher.keys():
                fragen.append(f"Bei {name} ist am {_tag(tag)} ein Miteigentümer ausgeschieden, ohne dass jemand "
                              "hinzukam. Hat er seinen Anteil an den anderen Miteigentümer übertragen, bleibt er "
                              "neben ihm Vermieter; bei einer Erbschaft geht der Vertrag auf den Erben über.")
            elif nachher.keys() != vorher.keys():
                hinweise.append(f"Das Eigentum an {name} hat am {_tag(tag)} gewechselt. Der Eigentümer am "
                                f"{_tag(ende)} rechnet für den ganzen Zeitraum ab, auch über Vorauszahlungen an "
                                "den früheren Eigentümer. Maßgeblich ist der Tag der Eintragung im Grundbuch.")

    if not fragen and f.eigentumsuebergang is not None and f.eigentumsuebergang > ende:
        fragen.append(f"Der eingetragene Eigentumsübergang am {_tag(f.eigentumsuebergang)} liegt {endet} "
                      f"({_tag(ende)}). Die Abrechnung ist deshalb grundsätzlich noch Sache des früheren Eigentümers.")
    klaerung = None
    if fragen:
        klaerung = " ".join([*dict.fromkeys(fragen), (
            f"Trage {_ort(f)} ein, wer abrechnet („Zuständiger Vermieter“), und im Prüfvermerk den Grund, "
            "etwa „laut Kaufvertrag“.")])
    return Zustaendigkeit(vermieter=sorted(vermieter.values()), klaerung=klaerung,
                          hinweis=" ".join(dict.fromkeys(hinweise)) or None)


def _stichtag(f: Fassung) -> date:
    return f.zugegangen_am or f.abrechnungsdatum or zeitbasis.heute()


def _gilt(anteil: EigentumsAnteil, tag: date) -> bool:
    return anteil.gueltig_ab <= tag and (anteil.gueltig_bis is None or tag <= anteil.gueltig_bis)


def _personen(zeilen: list[EigentumsAnteil], tag: date) -> dict[int, str]:
    return {z.eigentuemer_id: z.eigentuemer.name for z in zeilen if _gilt(z, tag)}


def _wechseltage(zeilen: list[EigentumsAnteil], nach: date, bis: date) -> list[date]:
    tage = {z.gueltig_ab for z in zeilen} | {z.gueltig_bis + timedelta(days=1) for z in zeilen if z.gueltig_bis}
    return sorted(tag for tag in tage if nach < tag <= bis)


def _ort(f: Fassung) -> str:
    knopf = "Versand und Zugang erfassen" if f.berechnung is not None else "Neue Fassung"
    return f"unter „{knopf}“ im Abschnitt „Prüfvermerke und Eigentumswechsel“"


def _tag(tag: date) -> str:
    return f"{tag:%d.%m.%Y}"


def _namen(personen: dict[int, str]) -> str:
    return " und ".join(sorted(personen.values()))
