"""Offene Punkte und gespeicherter Stand des Erwerbsassistenten."""

from collections import defaultdict
from datetime import date
from fractions import Fraction

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import Erwerb
from app.models_extensions import EigentumsAnteil
from app.schemas import ErwerbOffenerPunkt
from app.services import anschaffungspruefung, eigentum, steuer
from app.services.erwerbe import NEBENKOSTEN_TEXT


def eigentum_am_stichtag(db: Session, erwerb: Erwerb, stichtag: date | None = None) -> list[EigentumsAnteil]:
    stichtag = stichtag or erwerb.datum
    a = EigentumsAnteil
    return list(db.scalars(select(a).where(
        a.einheit_id.in_([e.id for e in erwerb.einheiten]), a.gueltig_ab <= stichtag,
        or_(a.gueltig_bis.is_(None), a.gueltig_bis >= stichtag),
    ).order_by(a.einheit_id, a.id)))


def offene_punkte(db: Session, erwerbe: list[Erwerb]) -> dict[int, list[ErwerbOffenerPunkt]]:
    einheiten = {einheit.id: erwerb for erwerb in erwerbe for einheit in erwerb.einheiten}
    objekte = {einheit.immobilie_id for erwerb in erwerbe for einheit in erwerb.einheiten}
    # Für Erbschein und Übergabevertrag gibt es keine eigenen Dokumentkategorien.
    kauf_ids = {e.id for e in erwerbe if e.art == "kauf"}
    kaufbelege = {(d.objekt_typ, d.objekt_id) for d in db.scalars(anschaffungspruefung.kaufvertraege(kauf_ids, objekte))}
    anteile = defaultdict(Fraction)
    if einheiten:
        for anteil in db.scalars(select(EigentumsAnteil).where(EigentumsAnteil.einheit_id.in_(einheiten))):
            stichtag = einheiten[anteil.einheit_id].datum
            if anteil.gueltig_ab <= stichtag and (anteil.gueltig_bis is None or anteil.gueltig_bis >= stichtag):
                anteile[anteil.einheit_id] += eigentum.bruch(anteil)

    ergebnis = {}
    for erwerb in erwerbe:
        punkte = []

        def punkt(schluessel: str, text: str, schritt: int) -> None:
            punkte.append(ErwerbOffenerPunkt(schluessel=schluessel, text=text, schritt=schritt))

        if erwerb.datum_vorlaeufig:
            punkt("datum_vorlaeufig", steuer.UEBERGANG_VORLAEUFIG, 1)
        objekt_ids = {einheit.immobilie_id for einheit in erwerb.einheiten}
        if not objekt_ids:
            punkt("einheiten", "Mindestens eine Einheit zuordnen.", 2)
        if erwerb.id in kauf_ids and ("erwerb", erwerb.id) not in kaufbelege and not any(
            ("immobilie", ident) in kaufbelege for ident in objekt_ids
        ):
            punkt("kaufvertrag", "Kaufvertrag als Dokument hinterlegen.", 1)
        if steuer.erwerbsaufteilung_fehlt(erwerb):
            punkt("kaufpreisaufteilung", "Kaufpreisanteile für die steuerliche Aufteilung ergänzen.", 2)
        fehlend = sum(anteile[einheit.id] < 1 for einheit in erwerb.einheiten)
        if fehlend:
            einheit_text = "1 Einheit" if fehlend == 1 else f"{fehlend} Einheiten"
            punkt("eigentum", f"Eigentum für {einheit_text} nicht vollständig erfasst.", 3)
        geschaetzt = sum(p.status == "schaetzung" for p in erwerb.nebenkosten_positionen)
        if geschaetzt:
            positionen = "1 Position" if geschaetzt == 1 else f"{geschaetzt} Positionen"
            punkt("nebenkosten_geschaetzt", f"{positionen} nur geschätzt.", 4)
        ohne_datum = sum(p.traeger == "kaeufer" and p.steuer in ("finanzierung", "sofort") and p.betrag is not None and p.bezahlt_am is None
                         for p in erwerb.nebenkosten_positionen)
        if ohne_datum:
            # Diese Kosten zählen in der Steueraufstellung erst mit dem Jahr der Zahlung.
            positionen = "1 sofort abziehbare Position" if ohne_datum == 1 else f"{ohne_datum} sofort abziehbare Positionen"
            punkt("nebenkosten_ohne_datum", f"Zahlungsdatum für {positionen} der Nebenkosten ergänzen.", 4)
        if erwerb.id in kauf_ids:
            erfasste_arten = {p.art for p in erwerb.nebenkosten_positionen}
            for art in ("grunderwerbsteuer", "notar_kaufvertrag", "grundbuch_eigentum"):
                if art not in erfasste_arten:
                    punkt(art, f"{NEBENKOSTEN_TEXT[art]} noch nicht erfasst?", 4)
        if steuer.bemessungsgrundlage(erwerb) is None or erwerb.afa_satz is None:
            punkt("afa", steuer.AFA_FEHLT, 5)
        ergebnis[erwerb.id] = sorted(punkte, key=lambda p: p.schritt)
    return ergebnis
