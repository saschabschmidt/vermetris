"""Übergabeprotokolle: Vorschlag aus Vertrag, Einheiten und früheren Protokollen, Vergleich, Fristen und Hinweise.

- Räume kommen beim Auszug aus dem Einzugsprotokoll, sonst aus dem letzten Protokoll der Einheit, dem
  Grundriss oder der Zimmerzahl. Die Stichworte richten sich nach der Art des Raums.
- Zähler kommen aus der Liste an der Einheit. Ist dort nichts hinterlegt, gelten die Zähler aus dem früheren Protokoll,
  sonst die üblichen einer Wohnung.
- Der Vergleich mit dem Einzug wird bei jedem Lesen gebildet. Das Einzugsprotokoll ist abgeschlossen und
  ändert sich nicht mehr, der Vergleich bleibt also gleich.
- Hinweise richten sich nur an den Vermieter. Sie stehen nie im Protokoll.
"""
from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import zeitbasis
from app.models import Einheit, Mietvertrag, mietvertrag_einheiten
from app.models_grundriss import Grundriss
from app.models_uebergabe import EinheitZaehler, Uebergabe, UebergabeFoto
from app.schemas_uebergabe import (
    EinheitZaehlerEintrag, EinheitZaehlerRead, FotoRead, NachtragRead, Raum, Schluessel, UebergabeEinheit, UebergabeFrist,
    UebergabeInhalt, UebergabeRead, UebergabeVergleich, Zaehler,
)
from app.services import wohnungsgeber
from app.services.darlehensplan import plus_monate
from app.services.grundriss import AUSSENFLAECHEN, ZIMMER
from app.services.mietkonto import fmt_datum
from app.services.vertragsparteien import parteien_am

ABSTELLFLAECHE = ("stellplatz", "garage", "tiefgarage", "carport")
ERINNERN_VORHER = timedelta(days=60)

WAENDE_TEXT = {"frisch": "Wände frisch gestrichen", "gebraucht": "Wände mit Gebrauchsspuren",
               "stark_abgenutzt": "Wände stark abgenutzt oder beschädigt", "renovierungsbeduerftig": "Wände renovierungsbedürftig"}
VORSCHADEN_TEXT = {"unveraendert": "Schaden vom Einzug unverändert", "verschlimmert": "Schaden vom Einzug verschlimmert",
                   "beseitigt": "Schaden vom Einzug beseitigt"}
STATUS_TEXT = {"offen": "", "nichts_aufgefallen": "Nichts aufgefallen", "feststellung": "", "nicht_besichtigt": "Nicht besichtigt",
               "nicht_erwaehnt": "Im Protokoll nicht erwähnt"}

_RAUM = "Wände, Decke, Boden, Fenster, Tür, Heizkörper"
STICHWORTE = {
    "schlafen": f"{_RAUM}, Rauchwarnmelder", "kind": f"{_RAUM}, Rauchwarnmelder",
    "flur": "Wände, Decke, Boden, Wohnungstür, Gegensprechanlage, Rauchwarnmelder",
    "kueche": "Wände, Boden, Fenster, Arbeitsplatte, Spüle, Herd, Geräte eingeschaltet, Anschlüsse",
    "bad": "Fliesen, Fugen, Waschbecken, Wanne oder Dusche, Armaturen, Abfluss, WC, Lüftung",
    "wc": "Fliesen, Fugen, Waschbecken, WC, Lüftung",
    "keller": "Leer geräumt, Tür, Schloss, Feuchtigkeit", "abstellraum_ausserhalb": "Leer geräumt, Tür, Schloss",
    "dachboden": "Leer geräumt, Tür, Schloss, Feuchtigkeit",
    "garage": "Boden, Ölflecken, Tor, Handsender, Wände", "stellplatz": "Boden, Ölflecken, Markierung, Zufahrt",
    **{n: "Boden, Geländer oder Brüstung, Abfluss, Markise" for n in AUSSENFLAECHEN},
}
OHNE_WANDZUSTAND = {*AUSSENFLAECHEN, "keller", "abstellraum_ausserhalb", "dachboden", "garage", "stellplatz"}


# --- Namen ---

def einheiten(vertrag: Mietvertrag) -> list[Einheit]:
    return [vertrag.einheit, *vertrag.weitere_einheiten]


def ist_abstellflaeche(e: Einheit) -> bool:
    return (e.typ or "").casefold() in ABSTELLFLAECHE


def einheitname(e: Einheit) -> str:
    """„Wohnung 12“; die eigene Bezeichnung der Einheit ist nur intern und steht nie in Schreiben an Mieter."""
    nummer = (e.nummer_im_haus or "").strip()
    return nummer if nummer and not nummer[0].isdigit() else f"{e.typ} {nummer}".strip()


def mietsache(vertrag: Mietvertrag) -> str:
    je_anschrift: dict[str, list[str]] = {}
    for e in einheiten(vertrag):
        je_anschrift.setdefault(e.anschrift, []).append(einheitname(e))
    return "\n".join(", ".join(filter(None, [anschrift, *namen])) for anschrift, namen in je_anschrift.items())


def mietvertragtext(vertrag: Mietvertrag, art: str) -> str:
    return ", ".join(filter(None, (f"vom {fmt_datum(vertrag.abschluss_am)}" if vertrag.abschluss_am else "",
                                   f"Mietbeginn {fmt_datum(vertrag.startdatum)}",
                                   f"Mietende {fmt_datum(vertrag.enddatum)}" if art == "auszug" and vertrag.enddatum else "")))


def _stichtag(vertrag: Mietvertrag, art: str) -> date:
    if art == "einzug":
        return vertrag.startdatum
    ende = min((d for d in (vertrag.enddatum, vertrag.kuendigung_zum) if d is not None), default=zeitbasis.heute())
    return max(ende, vertrag.startdatum)


# --- Frühere Protokolle ---

def einzug_zu(db: Session, u: Uebergabe) -> Uebergabe | None:
    """Das abgeschlossene Einzugsprotokoll desselben Vertrags, mit dem ein Auszug verglichen wird."""
    if u.art != "auszug":
        return None
    return db.scalars(select(Uebergabe).where(
        Uebergabe.mietvertrag_id == u.mietvertrag_id, Uebergabe.art == "einzug", Uebergabe.status == "abgeschlossen",
    ).order_by(Uebergabe.uebergeben_am.desc(), Uebergabe.id.desc())).first()


def _letztes_protokoll(db: Session, einheit: Einheit) -> Uebergabe | None:
    """Das jüngste abgeschlossene Protokoll der Einheit, auch aus einem früheren Mietverhältnis."""
    weitere = select(mietvertrag_einheiten.c.mietvertrag_id).where(mietvertrag_einheiten.c.einheit_id == einheit.id)
    return db.scalars(select(Uebergabe).join(Mietvertrag, Mietvertrag.id == Uebergabe.mietvertrag_id).where(
        Uebergabe.status == "abgeschlossen", or_(Mietvertrag.einheit_id == einheit.id, Mietvertrag.id.in_(weitere)),
    ).order_by(Uebergabe.uebergeben_am.desc(), Uebergabe.id.desc())).first()


# --- Zähler der Einheit ---

def _zaehlerliste(db: Session, einheit_id: int) -> list[EinheitZaehlerEintrag] | None:
    zeile = db.get(EinheitZaehler, einheit_id)
    return None if zeile is None else [EinheitZaehlerEintrag.model_validate(z) for z in zeile.zaehler]


def _uebliche_zaehler(e: Einheit) -> list[EinheitZaehlerEintrag]:
    return [] if ist_abstellflaeche(e) else [EinheitZaehlerEintrag(bezeichnung=n, masseinheit=m) for n, m in (
        ("Strom", "kWh"), ("Kaltwasser", "m³"), ("Warmwasser", "m³"), ("Heizung", ""))]


def _aus_protokoll(inhalt: UebergabeInhalt, einheit_id: int) -> list[EinheitZaehlerEintrag]:
    return [EinheitZaehlerEintrag(bezeichnung=z.bezeichnung, nummer=z.nummer, ort=z.ort, masseinheit=z.masseinheit)
            for z in inhalt.zaehler if z.einheit_id == einheit_id]


def _derselbe_platz(a: EinheitZaehlerEintrag, b: EinheitZaehlerEintrag) -> bool:
    return a.bezeichnung.casefold() == b.bezeichnung.casefold() and (not a.ort or not b.ort or a.ort.casefold() == b.ort.casefold())


def _nummern_ergaenzen(liste: list[EinheitZaehlerEintrag], protokoll: list[EinheitZaehlerEintrag]) -> list[EinheitZaehlerEintrag]:
    """Fehlende Nummern aus dem früheren Protokoll, sofern dort eindeutig derselbe Zähler steht."""
    vergeben = {z.nummer for z in liste}
    ergebnis = []
    for z in liste:
        nummern = {p.nummer for p in protokoll if p.nummer and _derselbe_platz(p, z)} - vergeben
        if not z.nummer and len(nummern) == 1:
            z = z.model_copy(update={"nummer": nummern.pop()})
            vergeben.add(z.nummer)
        ergebnis.append(z)
    return ergebnis


def zaehlernummern_uebernehmen(db: Session, u: Uebergabe) -> None:
    """Schreibt Nummern, die sich beim Termin als neu herausstellten, in die Liste der Einheit, sofern der Zähler eindeutig ist."""
    inhalt = UebergabeInhalt.model_validate(u.inhalt)
    for e in einheiten(u.mietvertrag):
        liste, letztes = _zaehlerliste(db, e.id), _letztes_protokoll(db, e)
        if not liste or u.nachgetragen or letztes is None or letztes.id != u.id:
            continue
        protokoll = _aus_protokoll(inhalt, e.id)
        neu = []
        for z in liste:
            heute = [p for p in protokoll if _derselbe_platz(p, z)]
            eindeutig = len(heute) == 1 and heute[0].nummer and sum(_derselbe_platz(heute[0], x) for x in liste) == 1
            neu.append(z.model_copy(update={"nummer": heute[0].nummer}) if eindeutig else z)
        if neu != liste:
            db.merge(EinheitZaehler(einheit_id=e.id, zaehler=[z.model_dump() for z in neu]))


def zaehler_lesen(db: Session, e: Einheit) -> EinheitZaehlerRead:
    liste, u = _zaehlerliste(db, e.id), _letztes_protokoll(db, e)
    vorschlag = _aus_protokoll(UebergabeInhalt.model_validate(u.inhalt), e.id) if u is not None else []
    if liste is not None:
        bekannt = {(z.bezeichnung.casefold(), z.nummer or z.ort) for z in liste}
        vorschlag = [z for z in vorschlag if (z.bezeichnung.casefold(), z.nummer or z.ort) not in bekannt]
    return EinheitZaehlerRead(zaehler=liste, vorschlag=vorschlag or (_uebliche_zaehler(e) if liste is None else []),
                              protokoll_vom=u.uebergeben_am if u is not None and vorschlag else None)


# --- Vorschlag ---

def _raeume_aus_grundriss(db: Session, e: Einheit, tag: date) -> list[tuple[str, str]]:
    fassung = db.scalars(select(Grundriss).where(Grundriss.einheit_id == e.id, Grundriss.gueltig_ab <= tag)
                         .order_by(Grundriss.gueltig_ab.desc(), Grundriss.id.desc())).first()
    if fassung is None:
        return []
    return [(r.get("name") or r["id"], r["nutzung"]) for g in fassung.modell.get("geschosse", []) for r in g.get("raeume", [])]


def _raeume_nach_zimmern(e: Einheit) -> list[tuple[str, str]]:
    if ist_abstellflaeche(e):
        return [(e.typ, "garage" if "garage" in e.typ.casefold() else "stellplatz")]
    if not (e.typ or "").casefold().startswith("wohnung"):
        return [(e.typ or "Räume", "sonstiges")]
    zimmer = e.zimmeranzahl or 1
    namen = [("Flur", "flur"), ("Wohnzimmer", "wohnen")]
    if zimmer >= 2:
        namen.append(("Schlafzimmer", "schlafen"))
    namen += [(f"Zimmer {n}", "schlafen") for n in range(3, int(zimmer) + 1)]
    if zimmer % 1:
        namen.append(("Halbes Zimmer", "arbeiten"))
    return [*namen, ("Küche", "kueche"), ("Bad", "bad")]


def _stichworte(nutzung: str | None) -> str:
    return STICHWORTE.get(nutzung or "", _RAUM if nutzung in ZIMMER else "Wände, Decke, Boden, Tür")


def _vorschlag_einheit(db: Session, e: Einheit, vorlage: UebergabeInhalt | None,
                       tag: date) -> tuple[list[Raum], list[Schluessel], list[Zaehler]]:
    """Räume, Schlüssel und Zähler einer Einheit, ohne Befunde, Anzahlen, Stände und Anmerkungen."""
    raeume: list[Raum] = []
    schluessel: list[Schluessel] = []
    liste, aus_protokoll = _zaehlerliste(db, e.id), _aus_protokoll(vorlage, e.id) if vorlage is not None else []
    zaehler = (aus_protokoll or _uebliche_zaehler(e)) if liste is None else _nummern_ergaenzen(liste, aus_protokoll)
    if vorlage is not None:
        raeume = [Raum(id=r.id, einheit_id=r.einheit_id, name=r.name, nutzung=r.nutzung, pruefen=r.pruefen)
                  for r in vorlage.raeume if r.einheit_id == e.id]
        schluessel = [s.model_copy(update={"anzahl": None, "bemerkung": ""}) for s in vorlage.schluessel if s.einheit_id == e.id]
    if not raeume:
        raeume = [Raum(id="x", einheit_id=e.id, name=name[:200], nutzung=nutzung, pruefen=_stichworte(nutzung))
                  for name, nutzung in _raeume_aus_grundriss(db, e, tag) or _raeume_nach_zimmern(e)]
    if not schluessel:
        namen = ("Schlüssel oder Handsender",) if ist_abstellflaeche(e) else ("Haustür", "Wohnungstür", "Briefkasten", "Keller")
        schluessel = [Schluessel(id="x", einheit_id=e.id, bezeichnung=n) for n in namen]
    return raeume, schluessel, [Zaehler(id="x", einheit_id=e.id, **z.model_dump()) for z in zaehler]


def _nummeriert[Z: (Raum, Schluessel, Zaehler)](zeilen: Iterable[Z], kuerzel: str) -> list[Z]:
    return [z.model_copy(update={"id": f"{kuerzel}{nummer}"}) for nummer, z in enumerate(zeilen, 1)]


def vorschlag(db: Session, vertrag: Mietvertrag, art: str, *, nachgetragen: bool = False) -> Uebergabe:
    tag = _stichtag(vertrag, art)
    kuenftig = tag > zeitbasis.heute()
    u = Uebergabe(mietvertrag_id=vertrag.id, art=art, nachgetragen=nachgetragen, termin_am=tag if kuenftig else None,
                  uebergeben_am=tag if nachgetragen and not kuenftig else None)
    eigener = einzug_zu(db, u)
    eigener_inhalt = UebergabeInhalt.model_validate(eigener.inhalt) if eigener is not None else None
    raeume: list[Raum] = []
    schluessel: list[Schluessel] = []
    zaehler: list[Zaehler] = []
    for e in einheiten(vertrag):
        vorlage = eigener_inhalt
        if vorlage is None and (letztes := _letztes_protokoll(db, e)) is not None:
            vorlage = UebergabeInhalt.model_validate(letztes.inhalt)
        r, s, z = _vorschlag_einheit(db, e, vorlage, tag)
        raeume += r
        schluessel += s
        zaehler += z
    if nachgetragen:
        raeume = [r.model_copy(update={"status": "nicht_erwaehnt"}) for r in raeume]
    name, anschrift, _ = wohnungsgeber.vermieter_am(db, vertrag.einheit, tag)
    u.inhalt = UebergabeInhalt(
        mietsache=mietsache(vertrag), mietvertrag=mietvertragtext(vertrag, art), vermieter="\n".join(filter(None, (name, anschrift))),
        mieter=[p.name for p in parteien_am(vertrag, tag) if p.name],
        raeume=_nummeriert(raeume, "r"), schluessel=_nummeriert(schluessel, "s"), zaehler=_nummeriert(zaehler, "z"),
    ).model_dump(mode="json")
    return u


# --- Vergleich mit dem Einzug ---

def raumtext(r: Raum) -> str:
    status = "Keine neuen Auffälligkeiten" if r.vorschaden and r.status == "nichts_aufgefallen" else STATUS_TEXT[r.status]
    teile = [status, "Nur teilweise besichtigt" if r.teilweise else "", VORSCHADEN_TEXT[r.vorschaden] if r.vorschaden else "",
             WAENDE_TEXT[r.waende] if r.waende else "", r.feststellung]
    return ". ".join(t.rstrip(".") for t in teile if t)


def schluesseltext(s: Schluessel) -> str:
    return " ".join(filter(None, ("" if s.anzahl is None else str(s.anzahl), f"({s.bemerkung})" if s.bemerkung else "")))


def zaehlertext(z: Zaehler) -> str:
    return ", ".join(filter(None, (f"{z.stand} {z.masseinheit}".strip() if z.stand else "", z.bemerkung)))


def _name(z: Raum | Schluessel) -> tuple[int, str]:
    return z.einheit_id, (z.name if isinstance(z, Raum) else z.bezeichnung).casefold()


def _fehlt_gegenueber_einzug(inhalt: UebergabeInhalt, einzug: Uebergabe) -> list[str]:
    """Zeilen des Einzugsprotokolls ohne Gegenstück, etwa weil es erst nach dem Entwurf des Auszugs nachgetragen wurde."""
    frueher = UebergabeInhalt.model_validate(einzug.inhalt)
    heute = {_name(r) for r in inhalt.raeume} | {_name(s) for s in inhalt.schluessel}
    return [*(r.name for r in frueher.raeume if _name(r) not in heute),
            *(f"Schlüssel {s.bezeichnung}" for s in frueher.schluessel if s.anzahl and _name(s) not in heute)]


def vergleich(inhalt: UebergabeInhalt, einzug: Uebergabe | None) -> UebergabeVergleich | None:
    """Räume und Schlüssel. Zählerstände vom Einzug fehlen bewusst: Für die Abrechnung genügt jedes Protokoll für sich,
    und nach einem Zählerwechsel wären sie irreführend."""
    if einzug is None or einzug.uebergeben_am is None:
        return None
    frueher = UebergabeInhalt.model_validate(einzug.inhalt)

    raeume = {_name(r): raumtext(r) for r in frueher.raeume}
    beschaedigt = {_name(r) for r in frueher.raeume if r.feststellung}
    schluessel = {_name(s): schluesseltext(s) for s in frueher.schluessel}
    return UebergabeVergleich(
        einzug_id=einzug.id, uebergeben_am=einzug.uebergeben_am,
        raeume={r.id: t for r in inhalt.raeume if (t := raeume.get(_name(r)))},
        vorschaeden=[r.id for r in inhalt.raeume if _name(r) in beschaedigt],
        schluessel={s.id: t for s in inhalt.schluessel if (t := schluessel.get(_name(s)))},
    )


# --- Abschluss, Frist und Hinweise ---

def offene_angaben(u: Uebergabe, inhalt: UebergabeInhalt, einzug: Uebergabe | None) -> list[str]:
    """Was vor dem Abschließen fehlt. Jeder Raum braucht eine Angabe, sonst bleibt später unklar, ob er geprüft wurde."""
    offen = []
    if u.uebergeben_am is None:
        offen.append("Rückgabetag eintragen." if u.art == "auszug" else "Tag der Schlüsselübergabe eintragen.")
    elif u.uebergeben_am > zeitbasis.heute():
        offen.append(f"Der {'Rückgabetag' if u.art == 'auszug' else 'Tag der Schlüsselübergabe'} liegt in der Zukunft.")
    if u.unterschrift == "offen":
        offen.append("Angeben, ob beide Seiten unterschrieben haben.")
    elif u.unterschrift != "beide" and not u.unterschrift_notiz and not inhalt.zeugen:
        offen.append("Notieren, wer den Zustand bezeugen kann oder warum eine Unterschrift fehlt.")
    leer = [r.name for r in inhalt.raeume if r.status == "offen"]
    if leer:
        offen.append(f"Räume ohne Angabe: {', '.join(leer)}.")
    ohne_text = [r.name for r in inhalt.raeume if (r.status == "feststellung" or r.vorschaden == "verschlimmert") and not r.feststellung]
    if ohne_text:
        offen.append(f"Feststellung beschreiben: {', '.join(ohne_text)}.")
    vorher = vergleich(inhalt, einzug)
    ungeklaert = [r.name for r in inhalt.raeume if vorher is not None and r.id in vorher.vorschaeden and r.vorschaden is None
                  and r.status in ("nichts_aufgefallen", "feststellung")]
    if ungeklaert:
        offen.append(f"Angeben, was aus dem Schaden vom Einzug wurde: {', '.join(ungeklaert)}.")
    if u.protokoll_dokument_id is None:
        if u.nachgetragen and all(r.status == "nicht_erwaehnt" for r in inhalt.raeume):
            offen.append("Das alte Protokoll hochladen oder den Zustand mindestens eines Raums übertragen.")
        elif not inhalt.raeume:
            offen.append("Räume erfassen oder das unterschriebene Protokoll hinterlegen.")
    return offen


def frist_bis(u: Uebergabe) -> date | None:
    """Ersatzansprüche wegen Veränderungen oder Verschlechterungen verjähren sechs Monate nach der Rückgabe (§ 548 Abs. 1 BGB)."""
    if u.art != "auszug" or u.status != "abgeschlossen" or u.uebergeben_am is None:
        return None
    return plus_monate(u.uebergeben_am, 6)


ZUGANG = (("keller", ("keller", "abstellraum_ausserhalb")), ("dachboden", ("dachboden",)), ("garage", ("garage",)))


def _schluessel_ohne_raum(inhalt: UebergabeInhalt) -> list[str]:
    """Schlüssel zu Keller, Dachboden oder Garage, zu denen das Protokoll keinen Raum nennt."""
    return [s.bezeichnung for s in inhalt.schluessel if s.anzahl != 0 and any(
        wort in s.bezeichnung.casefold() and not any(wort in r.name.casefold() or r.nutzung in nutzungen for r in inhalt.raeume)
        for wort, nutzungen in ZUGANG)]


def _fehlende_schluessel(inhalt: UebergabeInhalt, einzug: Uebergabe) -> list[str]:
    ausgegeben = {_name(s): s.anzahl for s in UebergabeInhalt.model_validate(einzug.inhalt).schluessel}
    return [f"{s.bezeichnung} ({fehlt})" for s in inhalt.schluessel
            if s.anzahl is not None and (fehlt := (ausgegeben.get(_name(s)) or 0) - s.anzahl) > 0]


def hinweise(u: Uebergabe, inhalt: UebergabeInhalt, einzug: Uebergabe | None) -> list[str]:
    texte = []
    vertrag, heute = u.mietvertrag, zeitbasis.heute()
    fertig = u.status == "abgeschlossen"
    wohnraum = any(not ist_abstellflaeche(e) for e in einheiten(vertrag))
    if u.unterschrift == "beide" and u.protokoll_dokument_id is None:
        texte.append("Das unterschriebene Protokoll ist noch nicht hinterlegt. Lade den Scan hoch; maßgeblich ist das Original.")
    if not fertig and not u.nachgetragen and (ohne_raum := _schluessel_ohne_raum(inhalt)):
        texte.append(f"Zu diesen Schlüsseln fehlt ein Raum im Protokoll: {', '.join(ohne_raum)}. Ergänze den Raum oder entferne den Schlüssel, "
                     "wenn er nicht zur Wohnung gehört.")
    if u.art == "einzug":
        if any(r.waende in ("stark_abgenutzt", "renovierungsbeduerftig") for r in inhalt.raeume):
            texte.append("Räume sind mit stark abgenutzten Wänden übergeben. Gilt die Wohnung damit als unrenoviert, ist eine Klausel, nach der "
                         "der Mieter Schönheitsreparaturen trägt, ohne angemessenen Ausgleich in der Regel unwirksam (BGH, VIII ZR 185/14).")
        return texte
    if einzug is None:
        texte.append("Zum Vertrag gibt es kein abgeschlossenes Einzugsprotokoll. Der Vergleich entfällt, und der Zustand beim Einzug "
                     "muss anders belegt werden, etwa mit Fotos oder Zeugen. Ein altes Protokoll kannst du mit „Altes Einzugsprotokoll nachtragen“ "
                     "übernehmen.")
    elif not fertig and (fehlt := _fehlt_gegenueber_einzug(inhalt, einzug)):
        texte.append(f"Das Einzugsprotokoll nennt außerdem: {', '.join(fehlt)}. Ergänze, was es noch gibt, mit demselben Namen; "
                     "dann steht der Stand vom Einzug daneben.")
    if einzug is not None and (fehlend := _fehlende_schluessel(inhalt, einzug)):
        texte.append(f"Gegenüber dem Einzug fehlen Schlüssel: {', '.join(fehlend)}. Halte unter „Anmerkung“ fest, wo sie sind.")
    if vertrag.enddatum is None:
        texte.append("Im Vertrag ist noch kein Vertragsende eingetragen; bis dahin entstehen weiter Forderungen.")
    elif u.uebergeben_am is not None and u.uebergeben_am < vertrag.enddatum:
        texte.append(f"Rückgabe am {fmt_datum(u.uebergeben_am)}, Vertragsende am {fmt_datum(vertrag.enddatum)}: Die Miete läuft in der "
                     "Regel bis zum Vertragsende weiter, die Frist von sechs Monaten beginnt schon mit der Rückgabe.")
    elif u.uebergeben_am is not None and u.uebergeben_am > vertrag.enddatum:
        texte.append(f"Rückgabe am {fmt_datum(u.uebergeben_am)}, also nach dem Vertragsende am {fmt_datum(vertrag.enddatum)}. "
                     "Für die Zeit dazwischen kommt eine Nutzungsentschädigung in Betracht (§ 546a BGB).")
    if not fertig and wohnraum:
        texte.append("Endet der Vertrag innerhalb des Abrechnungszeitraums, beauftrage beim Messdienst eine Zwischenablesung "
                     "(§ 9b HeizkostenV).")
    if not fertig:
        texte.append("Schreib jeden sichtbaren Schaden auf. Was erkennbar war und fehlt, kannst du später oft nicht mehr verlangen, trotz Vorbehalt "
                     "(LG Essen, 10 S 147/23).")
        texte.append("Findest du schwere Schäden oder Müll vor, nimm die Schlüssel trotzdem zurück, halte alles mit Fotos fest und sage zu Kosten "
                     "und Kaution nichts zu. Was danach zu tun ist, steht im Handbuch unter „Schwere Schäden oder Müll beim Auszug“.")
    elif not inhalt.neue_anschrift:
        texte.append("Die neue Anschrift des Mieters fehlt. Frag schriftlich nach und sonst beim Einwohnermeldeamt, damit Betriebskostenabrechnung "
                     "und Forderungen rechtzeitig ankommen.")
    frist = frist_bis(u)
    if frist is not None and u.frist_erledigt_am is None:
        texte.append(f"Ersatzansprüche wegen Schäden sind am {fmt_datum(frist)} verjährt (§ 548 BGB). Ob sie danach noch gegen die "
                     "Kaution aufgerechnet werden können, hängt vom Einzelfall ab." if frist < heute else
                     f"Ersatzansprüche wegen Schäden verjähren mit Ablauf des {fmt_datum(frist)} (§ 548 BGB).")
    return texte


def lesen(db: Session, u: Uebergabe) -> UebergabeRead:
    inhalt = UebergabeInhalt.model_validate(u.inhalt)
    einzug = einzug_zu(db, u)
    namen = {e.id: einheitname(e) for e in einheiten(u.mietvertrag)}
    for zeile in (*inhalt.raeume, *inhalt.schluessel, *inhalt.zaehler):
        if zeile.einheit_id not in namen:  # Einheit gehört nicht mehr zum Vertrag
            e = db.get(Einheit, zeile.einheit_id)
            namen[zeile.einheit_id] = einheitname(e) if e is not None else "Frühere Einheit"
    return UebergabeRead(
        **{f: getattr(u, f) for f in ("id", "mietvertrag_id", "art", "nachgetragen", "status", "termin_am", "termin_uhrzeit", "uebergeben_am",
                                      "unterschrift", "unterschrift_notiz", "notiz", "protokoll_dokument_id", "abgeschlossen_am",
                                      "frist_erledigt_am")},
        inhalt=inhalt, einheiten=[UebergabeEinheit(id=i, name=n) for i, n in namen.items()], vergleich=vergleich(inhalt, einzug),
        fotos=[FotoRead(id=f.id, dokument_id=f.dokument_id, dateiname=f.dokument.dateiname, raum_id=f.raum_id) for f in u.fotos],
        nachtraege=[NachtragRead.model_validate(n) for n in u.nachtraege], frist_bis=frist_bis(u),
        offen=offene_angaben(u, inhalt, einzug) if u.status == "entwurf" else [], hinweise=hinweise(u, inhalt, einzug),
    )


def ablaufende_fristen(db: Session) -> list[UebergabeFrist]:
    """Auszüge, deren Frist in den nächsten 60 Tagen endet und nicht abgehakt ist."""
    heute = zeitbasis.heute()
    faellig = []
    for u in db.scalars(select(Uebergabe).where(
        Uebergabe.art == "auszug", Uebergabe.status == "abgeschlossen", Uebergabe.frist_erledigt_am.is_(None),
        Uebergabe.uebergeben_am >= plus_monate(heute, -7),
    )):
        frist = frist_bis(u)
        if frist is not None and u.uebergeben_am is not None and heute <= frist <= heute + ERINNERN_VORHER:
            inhalt = UebergabeInhalt.model_validate(u.inhalt)
            faellig.append(UebergabeFrist(uebergabe_id=u.id, mietvertrag_id=u.mietvertrag_id, mieter=" / ".join(inhalt.mieter),
                                          mietsache=inhalt.mietsache, rueckgabe_am=u.uebergeben_am, frist_bis=frist))
    return sorted(faellig, key=lambda f: (f.frist_bis, f.uebergabe_id))


def dokument_verwendet(db: Session, dokument_id: int) -> bool:
    return (db.scalar(select(Uebergabe.id).where(Uebergabe.protokoll_dokument_id == dokument_id).limit(1)) is not None
            or db.scalar(select(UebergabeFoto.id).where(UebergabeFoto.dokument_id == dokument_id).limit(1)) is not None)


def inhalt_pruefen(u: Uebergabe, inhalt: UebergabeInhalt) -> None:
    """Zeilen dürfen nur zu Einheiten des Vertrags gehören oder zu solchen, die schon im Protokoll stehen."""
    if not u.nachgetragen and any(r.status == "nicht_erwaehnt" for r in inhalt.raeume):
        raise HTTPException(422, "„Nicht erwähnt“ gibt es nur bei nachgetragenen Protokollen.")
    bisher = UebergabeInhalt.model_validate(u.inhalt)
    erlaubt = {e.id for e in einheiten(u.mietvertrag)} | {z.einheit_id for z in (*bisher.raeume, *bisher.schluessel, *bisher.zaehler)}
    if any(z.einheit_id not in erlaubt for z in (*inhalt.raeume, *inhalt.schluessel, *inhalt.zaehler)):
        raise HTTPException(422, "Eine Zeile gehört zu einer Einheit, die nicht Teil des Vertrags ist.")
