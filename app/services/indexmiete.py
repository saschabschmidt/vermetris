"""Mietarten (23.11.2026): Indexmiete (§ 557b BGB), Staffelmiete (§ 557a BGB) und Nebenkostenart.

Regeln für Wohnraum (BGB, Stand November 2026):
- Indexmiete: Die Miete muss – von Erhöhungen nach §§ 559 bis 560 abgesehen – jeweils mindestens ein Jahr
  unverändert bleiben (§ 557b Abs. 2). Die Änderung wird durch Erklärung in Textform geltend gemacht; anzugeben
  sind die eingetretene Änderung des Preisindex und die jeweilige Miete oder die Erhöhung in einem Geldbetrag.
  Die geänderte Miete ist mit Beginn des übernächsten Monats nach Zugang der Erklärung zu zahlen (§ 557b Abs. 3).
  Eine Erhöhung nach § 558 (Vergleichsmiete) ist ausgeschlossen.
- Staffelmiete: Jede Staffel als Geldbetrag; die Miete muss jeweils mindestens ein Jahr unverändert bleiben
  (§ 557a Abs. 1 und 2).
- Entwurf Mietrecht II (2026, noch nicht in Kraft): Kappung der Indexsteigerung über 3 % pro Jahr in Gebieten
  mit Landesverordnung – nur als Hinweis, gerechnet wird nach geltendem Recht.

Basisjahr (Umbasierung): Destatis stellt den VPI etwa alle fünf Jahre auf ein neues Basisjahr um; danach gibt es
die Werte auf alter Basis nicht mehr. Gerechnet wird die prozentuale Veränderung, beide Werte aus derselben – der
neuesten verfügbaren – Basis. Steht der Ausgangswert laut Vertrag auf alter Basis, nimmt Vermetris den Wert desselben
Monats auf neuer Basis und sagt das in Hinweis und Erklärung. Fehlt er, wird nicht gerechnet.

Veröffentlichung: Endgültige Monatswerte erscheinen erfahrungsgemäß etwa Mitte des Folgemonats (Faustregel, kein
fester Termin). Vermetris nutzt für eine Erklärung nur Werte, die zum Zugang voraussichtlich veröffentlicht waren,
und weist beim Vertragsschluss auf einen Ausgangsmonat hin, der damals voraussichtlich noch nicht erschienen war.

Vermetris rechnet und erinnert; die Erklärung verschickt der Vermieter. Keine Rechtsberatung.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import zeitbasis
from app.geld import auf_cent
from app.models import Einheit, Forderung, Mietvertrag
from app.models_extensions import Indexanpassung, Mietkondition, Verbraucherpreisindex
from app.schemas import IndexBezug, IndexRechenwerte, IndexanpassungHistorischIn, IndexanpassungHistorischVorschau
from app.services import konditionen as konditionen_service
from app.services import mietkonto

MIETARTEN = {"standard": "Miete ohne Anpassungsklausel", "index": "Indexmiete (§ 557b BGB)", "staffel": "Staffelmiete (§ 557a BGB)"}
NK_ARTEN = {"vorauszahlung": "Nebenkostenvorauszahlung mit Abrechnung", "pauschale": "Betriebskostenpauschale (ohne Abrechnung)",
            "inklusiv": "Inklusiv-/Bruttomiete (Nebenkosten in der Miete enthalten)"}
REFORM_HINWEIS = ("Hinweis: Der Entwurf zur Mietrechtsreform 2026 (Mietrecht II) sieht vor, dass in Gebieten mit angespanntem "
                  "Wohnungsmarkt (Landesverordnung) eine Indexsteigerung über 3 % pro Jahr nur zur Hälfte weitergegeben werden darf. "
                  "Stand November 2026 ist das noch nicht in Kraft; Vermetris rechnet nach geltendem Recht.")


def monatserster(d: date) -> date:
    return d.replace(day=1)


def plus_monate(d: date, n: int) -> date:
    m = d.month - 1 + n
    return date(d.year + m // 12, m % 12 + 1, 1)


def ein_jahr_nach(d: date) -> date:
    try:
        return d.replace(year=d.year + 1)
    except ValueError:  # 29. Februar
        return d.replace(year=d.year + 1, day=28)


def wohnraum(db: Session, v: Mietvertrag) -> bool:
    e = db.get(Einheit, v.einheit_id)
    return e is not None and (e.typ or "").lower() == "wohnung"


def kondition_am(db: Session, v: Mietvertrag, tag: date) -> Optional[Mietkondition]:
    for k in konditionen_service.konditionen_des_vertrags(db, v.id):
        if k.gueltig_ab <= tag and (k.gueltig_bis is None or k.gueltig_bis >= tag):
            return k
    return None


def kaltmiete_aenderungen(db: Session, v: Mietvertrag) -> list[tuple[date, Decimal]]:
    """Tage, ab denen sich die Kaltmiete geändert hat (erste Kondition = Ausgangsmiete)."""
    ergebnis: list[tuple[date, Decimal]] = []
    vorher: Optional[Decimal] = None
    for k in konditionen_service.konditionen_des_vertrags(db, v.id):
        wert = auf_cent(k.kaltmiete) if k.kaltmiete is not None else None
        if wert is None:
            continue
        if vorher is None or wert != vorher:
            ergebnis.append((k.gueltig_ab, wert))
        vorher = wert
    return ergebnis


def letzte_aenderung(db: Session, v: Mietvertrag, bis: Optional[date] = None) -> date:
    aenderungen = [d for d, _ in kaltmiete_aenderungen(db, v) if bis is None or d <= bis]
    return max(aenderungen) if aenderungen else v.startdatum


def index_wert(db: Session, monat: date, basisjahr: int) -> Optional[Decimal]:
    x = db.query(Verbraucherpreisindex).filter(Verbraucherpreisindex.monat == monatserster(monat),
                                               Verbraucherpreisindex.basisjahr == basisjahr).first()
    return Decimal(x.wert) if x is not None else None


def neuester_index(db: Session, basisjahr: int) -> Optional[Verbraucherpreisindex]:
    return (db.query(Verbraucherpreisindex).filter(Verbraucherpreisindex.basisjahr == basisjahr)
            .order_by(Verbraucherpreisindex.monat.desc()).first())


# Faustregel für die Veröffentlichung endgültiger Werte (Tag im Folgemonat): früh 10., spät 20.
VEROEFFENTLICHUNG_FRUEH, VEROEFFENTLICHUNG_SPAET = 10, 20


def veroeffentlicht(stichtag: date) -> tuple[date, date]:
    """(sicher_bis, moeglich_bis): neuester Monat, dessen endgültiger Wert zum Stichtag sicher bzw. möglicherweise erschienen war."""
    vormonat = plus_monate(stichtag, -1)
    vorvormonat = plus_monate(stichtag, -2)
    if stichtag.day >= VEROEFFENTLICHUNG_SPAET:
        return vormonat, vormonat
    if stichtag.day < VEROEFFENTLICHUNG_FRUEH:
        return vorvormonat, vorvormonat
    return vorvormonat, vormonat


def _monat_text(d: date) -> str:
    return f"{d:%m/%Y}"


def index_neu_waehlen(
    db: Session, bis_monat: date, index_monat: Optional[date] = None, basisjahr: Optional[int] = None,
) -> Optional[Verbraucherpreisindex]:
    """Neuester Indexwert bis `bis_monat` (bzw. der gewählte Monat), aus dem neuesten Basisjahr, das ihn enthält."""
    q = db.query(Verbraucherpreisindex)
    if basisjahr is not None:
        q = q.filter_by(basisjahr=basisjahr)
    if index_monat is not None:
        q = q.filter(Verbraucherpreisindex.monat == monatserster(index_monat))
    else:
        q = q.filter(Verbraucherpreisindex.monat <= bis_monat)
    return q.order_by(Verbraucherpreisindex.monat.desc(), Verbraucherpreisindex.basisjahr.desc()).first()


def bezug_auf_basis(db: Session, b_monat: date, b_wert: Decimal, b_jahr: int, ziel_basisjahr: int) -> tuple[Optional[Decimal], Optional[str]]:
    """Bezugswert auf der Basis `ziel_basisjahr`; bei gleicher Basis der Wert laut Vertrag/letzter Anpassung."""
    if b_jahr == ziel_basisjahr:
        tabelle = index_wert(db, b_monat, b_jahr)
        if tabelle is not None and tabelle != b_wert:
            return b_wert, (f"Der Ausgangswert {_idx(b_wert)} ({_monat_text(b_monat)}) weicht vom erfassten Indexwert {_idx(tabelle)} "
                            f"ab. Gerechnet wird mit dem Wert laut Vertrag bzw. letzter Anpassung – bitte prüfen.")
        return b_wert, None
    umgerechnet = index_wert(db, b_monat, ziel_basisjahr)
    if umgerechnet is None:
        return None, (f"Der Bezugswert steht auf Basis {b_jahr} = 100, der neue Wert auf Basis {ziel_basisjahr} = 100. "
                      f"Für die Rechnung fehlt der Wert für {_monat_text(b_monat)} auf Basis {ziel_basisjahr} – bitte erfassen "
                      "(oder per GENESIS abrufen).")
    return umgerechnet, (f"Basisjahr umgestellt: Bezugswert laut Vertrag/letzter Anpassung {_idx(b_wert)} (Basis {b_jahr} = 100) entspricht "
                         f"{_idx(umgerechnet)} auf Basis {ziel_basisjahr} = 100. Gerechnet wird die prozentuale Veränderung auf der "
                         f"neuen Basis. Bei einer Klausel, die auf Punkte statt Prozent abstellt, bitte die Vertragsklausel prüfen.")


def vertrag_zum_schreiben(db: Session, vertrag_id: int) -> Mietvertrag:
    """Serialisiert Indexanpassungen, bevor Anpassung und Konditionen gelesen werden."""
    if db.get_bind().dialect.name == "sqlite":
        conn = db.connection()
        if not conn.connection.driver_connection.in_transaction:
            conn.execute(text("BEGIN IMMEDIATE"))
        return konditionen_service.vertrag_oder_404(db, vertrag_id)

    vertrag = db.query(Mietvertrag).filter_by(id=vertrag_id).with_for_update().one_or_none()
    if vertrag is None:
        raise HTTPException(status_code=404, detail="Mietvertrag nicht gefunden")
    return vertrag


def anpassungen_des_vertrags(db: Session, v: Mietvertrag):
    return db.query(Indexanpassung).filter_by(mietvertrag_id=v.id)


def _euro(d: Decimal) -> str:
    return f"{d:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") + " €"


def _idx(d: Decimal) -> str:
    textwert = f"{d:.2f}"
    if textwert.endswith("0"):
        textwert = textwert[:-1]
    return textwert.replace(".", ",")


def zugeordnete_forderungen(
    db: Session, kondition: Mietkondition, ab: date, *, nur_kaltmiete: bool = False,
) -> bool:
    forderungen = db.query(Forderung).filter(
        Forderung.mietvertrag_id == kondition.mietvertrag_id, Forderung.kondition_id == kondition.id,
        Forderung.bis >= ab, Forderung.zuordnungen.any(),
    )
    if nur_kaltmiete:
        forderungen = forderungen.filter(Forderung.typ == "kaltmiete")
    return forderungen.first() is not None


def letzte_indexanpassung(db: Session, v: Mietvertrag, wirksam_ab: date) -> Optional[Indexanpassung]:
    return (
        anpassungen_des_vertrags(db, v).filter(Indexanpassung.wirksam_ab < wirksam_ab)
        .order_by(Indexanpassung.wirksam_ab.desc(), Indexanpassung.id.desc())
        .first()
    )


def bezugsindex(v: Mietvertrag, vorangegangen: Optional[Indexanpassung]):
    if vorangegangen is None:
        return v.index_basis_monat, v.index_basis_wert, v.index_basisjahr
    return vorangegangen.index_neu_monat, vorangegangen.index_neu_wert, vorangegangen.basisjahr


def historischer_bezug(
    db: Session, v: Mietvertrag, wirksam_ab: date, basisjahr: Optional[int],
) -> IndexBezug:
    monat, wert, archiv_basis = bezugsindex(v, letzte_indexanpassung(db, v, wirksam_ab))
    basis = basisjahr if basisjahr is not None else archiv_basis
    if monat is not None and basis is not None and basis != archiv_basis:
        wert = index_wert(db, monat, basis)
    kondition = kondition_am(db, v, wirksam_ab - timedelta(days=1)) if wirksam_ab > v.startdatum else None
    return IndexBezug(basisjahr=basis, index_alt_monat=monat, index_alt_wert=wert,
                      miete_alt=kondition.kaltmiete if kondition is not None else None)


def festgesetzte_miete(berechnet: Decimal, abrunden: bool, abweichend: Optional[Decimal]) -> Decimal:
    betrag = abweichend if abweichend is not None else berechnet
    return betrag.to_integral_value(rounding=ROUND_FLOOR) if abrunden else betrag


def vorschlag(
    db: Session, v: Mietvertrag, zugang: Optional[date] = None, index_monat: Optional[date] = None,
    rechenwerte: Optional[IndexRechenwerte] = None,
) -> dict:
    """Berechnet die mögliche Indexanpassung bei Zugang der Erklärung am Tag `zugang` (Standard: heute)."""
    zugang = zugang or zeitbasis.heute()
    w = rechenwerte or IndexRechenwerte()
    hinweise: list[str] = []
    wirksam = plus_monate(zugang, 2)
    ergebnis: dict = {"mietvertrag_id": v.id, "moeglich": False, "zugang_am": zugang, "wirksam_ab": wirksam,
                      "hinweise": hinweise, "wohnraum": wohnraum(db, v)}
    if v.mietart != "index":
        hinweise.append("Der Vertrag ist keine Indexmiete.")
        return ergebnis
    anpassungen = anpassungen_des_vertrags(db, v)
    if anpassungen.filter_by(wirksam_ab=wirksam).first() is not None:
        hinweise.append(f"Zum {wirksam:%d.%m.%Y} ist bereits eine Indexanpassung erfasst.")
        return ergebnis
    bezugsanpassung = letzte_indexanpassung(db, v, wirksam)
    b_monat, b_wert, b_jahr = bezugsindex(v, bezugsanpassung)
    if b_monat is None or b_wert is None or b_jahr is None:
        hinweise.append("Ausgangsindex (Monat, Wert, Basisjahr) fehlt am Vertrag.")
        return ergebnis
    ergebnis.update(index_alt_monat=b_monat, vertrag_basisjahr=b_jahr, vertrag_basiswert=float(b_wert))
    sicher_bis, moeglich_bis = veroeffentlicht(zugang)
    neu = index_neu_waehlen(db, moeglich_bis, index_monat, w.basisjahr)
    zielbasis = w.basisjahr if w.basisjahr is not None else (neu.basisjahr if neu else b_jahr)
    manuelle_werte = w.index_alt_wert is not None or w.index_neu_wert is not None
    if manuelle_werte and w.basisjahr is None:
        hinweise.append("Für manuell erfasste Indexwerte bitte das Basisjahr angeben.")
        return ergebnis
    if w.index_neu_wert is not None and index_monat is None:
        hinweise.append("Für den manuell erfassten neuen Indexwert bitte auch den Indexmonat angeben.")
        return ergebnis
    neu_monat = monatserster(index_monat) if index_monat is not None else (neu.monat if neu else None)
    neu_wert = w.index_neu_wert if w.index_neu_wert is not None else (neu.wert if neu else None)
    if w.index_alt_wert is not None:
        bezug, bezug_hinweis = w.index_alt_wert, None
    else:
        bezug, bezug_hinweis = bezug_auf_basis(db, b_monat, b_wert, b_jahr, zielbasis)
    ergebnis.update(basisjahr=zielbasis, index_alt_wert=bezug, index_neu_monat=neu_monat, index_neu_wert=neu_wert)
    if neu_wert is None:
        hinweise.append(f"Kein Indexwert {'für den gewählten Monat ' if index_monat else f'bis {_monat_text(moeglich_bis)} '}erfasst.")
        return ergebnis
    if neu_monat <= b_monat:
        hinweise.append(f"Seit dem Bezugsmonat {b_monat:%m/%Y} ist noch kein neuerer Indexwert erfasst.")
        return ergebnis
    if neu_monat > moeglich_bis:
        hinweise.append(f"Der Wert für {_monat_text(neu_monat)} war zum Zugang am {zugang:%d.%m.%Y} voraussichtlich noch nicht "
                        "veröffentlicht. Die Erklärung kann nur auf veröffentlichte Werte gestützt werden.")
        return ergebnis
    if neu_monat > sicher_bis:
        hinweise.append(f"Der Wert für {_monat_text(neu_monat)} erscheint erfahrungsgemäß um die Mitte des Folgemonats. Bitte vor dem "
                        "Versand prüfen, ob er zum Zugang der Erklärung schon veröffentlicht ist.")
    if bezug_hinweis:
        hinweise.append(bezug_hinweis)
    if bezug is None:
        return ergebnis
    letzte = letzte_aenderung(db, v, wirksam)
    if bezugsanpassung is not None:
        letzte = max(letzte, bezugsanpassung.wirksam_ab)
    fruehestens = ein_jahr_nach(letzte)
    fruehestens_monat = fruehestens if fruehestens.day == 1 else plus_monate(fruehestens, 1)
    k = kondition_am(db, v, wirksam) or kondition_am(db, v, zugang)
    if k is None or k.kaltmiete is None:
        hinweise.append("Zum Wirksamkeitstermin gibt es keine Kaltmiete in den Konditionen.")
        return ergebnis
    alt = auf_cent(k.kaltmiete)
    if (
        bezugsanpassung is not None
        and bezugsanpassung.historisch
        and letzte == bezugsanpassung.wirksam_ab
        and alt != bezugsanpassung.miete_neu
    ):
        hinweise.append(
            f"Die Kaltmiete der historischen Anpassung vom {letzte:%d.%m.%Y} weicht von der geltenden "
            "Mietkondition ab. Bitte die Abweichung im Mietkonto klären."
        )
        return ergebnis
    berechnet = auf_cent(alt * neu_wert / bezug)
    neue_miete = festgesetzte_miete(berechnet, w.abrunden, w.miete_neu)
    differenz = neue_miete - alt
    prozent = ((neu_wert / bezug - 1) * 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    umgestellt = zielbasis != b_jahr
    ergebnis.update(
        miete_alt=float(alt), miete_berechnet=float(berechnet), miete_neu=float(neue_miete),
        differenz=float(differenz), prozent=float(prozent),
        letzte_aenderung=letzte, fruehestens_wirksam=fruehestens_monat, fruehester_zugang=plus_monate(fruehestens_monat, -2),
    )
    if wirksam < fruehestens:
        hinweise.append(f"Die Miete muss mindestens ein Jahr unverändert bleiben (letzte Änderung {letzte:%d.%m.%Y}). "
                        f"Frühestens wirksam ab {fruehestens_monat:%d.%m.%Y}; die Erklärung darf dafür ab {plus_monate(fruehestens_monat, -2):%d.%m.%Y} zugehen.")
        return ergebnis
    if berechnet == alt:
        hinweise.append("Der Index hat sich nicht so verändert, dass sich die Miete ändert.")
        return ergebnis
    if differenz == 0:
        hinweise.append("Die geltend gemachte Kaltmiete entspricht der bisherigen Kaltmiete.")
        return ergebnis
    # Eine manuelle Teilanpassung liegt zwischen bisheriger und berechneter Miete.
    # Die gewählte Abrundung kann eine berechnete Senkung um weniger als einen Euro erweitern.
    untergrenze = min(alt, festgesetzte_miete(berechnet, w.abrunden and berechnet < alt, None))
    if not untergrenze <= neue_miete <= max(alt, berechnet):
        hinweise.append(f"Die geltend gemachte Kaltmiete muss zwischen {_euro(untergrenze)} und "
                        f"{_euro(max(alt, berechnet))} liegen.")
        return ergebnis
    if k.gueltig_ab < wirksam and zugeordnete_forderungen(db, k, wirksam):
        hinweise.append("Für diesen Zeitraum gibt es bereits zugeordnete Forderungen. Historische Anpassungen können im Nachtragsmodus erfasst werden.")
        return ergebnis
    if differenz < 0:
        hinweise.append("Der Index ist gesunken. Der Mieter kann eine entsprechende Senkung verlangen; eine Pflicht des Vermieters, "
                        "von sich aus zu senken, ist umstritten – bitte rechtlich prüfen.")
    ergebnis["moeglich"] = True
    ergebnis["erklaerung_text"] = (
        f"Anpassung der Miete nach § 557b BGB (Indexmiete)\n\n"
        f"Der Verbraucherpreisindex für Deutschland (Basis {zielbasis} = 100) hat sich von {_idx(bezug)} Punkten ({b_monat:%m/%Y}) "
        f"auf {_idx(neu_wert)} Punkte ({neu_monat:%m/%Y}) verändert, das sind {str(prozent).replace('.', ',')} %.\n"
        + (f"Hinweis: Der Ausgangswert von {_idx(b_wert)} Punkten bezieht sich auf die frühere Basis {b_jahr} = 100. Nach der Umstellung "
           f"des Basisjahrs durch das Statistische Bundesamt wird die Veränderung auf der aktuellen Basis berechnet; dort hat "
           f"{b_monat:%m/%Y} den Wert {_idx(bezug)}.\n" if umgestellt and w.index_alt_wert is None else "") +
        ("" if manuelle_werte else "Quelle: Statistisches Bundesamt (Destatis), Verbraucherpreisindex für Deutschland.\n") +
        f"Die Nettokaltmiete ändert sich von {_euro(alt)} auf {_euro(neue_miete)} monatlich. "
        f"Die geltend gemachte Änderung beträgt {_euro(abs(differenz))}.\n"
        f"Die geänderte Miete ist ab dem {wirksam:%d.%m.%Y} zu zahlen (Beginn des übernächsten Monats nach Zugang dieser Erklärung). "
        f"Nebenkosten und sonstige Bestandteile bleiben unverändert."
    )
    if not ergebnis["wohnraum"]:
        hinweise.append("Kein Wohnraum: Für Gewerbe- oder Stellplatzmiete gelten andere Regeln (z. B. Preisklauselgesetz). "
                        "Vermetris prüft hier nur die Rechnung.")
    hinweise.append("Die Erklärung muss in Textform zugehen (Brief oder E-Mail); den Zugang bitte nachweisbar festhalten.")
    hinweise.append(REFORM_HINWEIS)
    return ergebnis


def anpassen(
    db: Session, v: Mietvertrag, zugang: date, index_monat: Optional[date], notiz: Optional[str],
    rechenwerte: Optional[IndexRechenwerte] = None, *,
    erwartet_miete_alt: Optional[Decimal] = None, erwartet_index_alt_monat: Optional[date] = None,
) -> Indexanpassung:
    """Anpassung übernehmen: neue Kondition ab Wirksamkeit (vorherige wird beendet) und Protokoll der Erklärung."""
    vs = vorschlag(db, v, zugang, index_monat, rechenwerte)
    if not vs["moeglich"]:
        raise HTTPException(status_code=422, detail=" ".join(vs["hinweise"]) or "Anpassung nicht möglich.")
    if (
        (erwartet_miete_alt is not None and erwartet_miete_alt != auf_cent(vs["miete_alt"]))
        or (erwartet_index_alt_monat is not None and erwartet_index_alt_monat != vs["index_alt_monat"])
    ):
        raise HTTPException(status_code=409, detail="Die Grundlage der Anpassung hat sich geändert. Bitte den Vorschlag neu prüfen.")
    k = kondition_am(db, v, vs["wirksam_ab"]) or kondition_am(db, v, zugang)
    werte = {"mietvertrag_id": v.id, "gueltig_ab": vs["wirksam_ab"], "gueltig_bis": None, "kaltmiete": vs["miete_neu"],
             "nk_vorauszahlung": float(k.nk_vorauszahlung) if k.nk_vorauszahlung is not None else None,
             "stellplatzmiete": float(k.stellplatzmiete) if k.stellplatzmiete is not None else None,
             "kommentar": f"Indexanpassung, Erklärung zugegangen am {zugang:%d.%m.%Y}", "dokument_id": None}
    vorgaengerin = konditionen_service._pruefen(db, v, werte, vorherige_beenden=True)
    if vorgaengerin is not None:
        vorgaengerin.gueltig_bis = date.fromordinal(vs["wirksam_ab"].toordinal() - 1)
    neue = Mietkondition(**werte)
    db.add(neue)
    db.flush()
    a = Indexanpassung(mietvertrag_id=v.id, zugang_am=zugang, wirksam_ab=vs["wirksam_ab"], basisjahr=vs["basisjahr"],
                       index_alt_monat=vs["index_alt_monat"], index_alt_wert=Decimal(str(vs["index_alt_wert"])),
                       index_neu_monat=vs["index_neu_monat"], index_neu_wert=Decimal(str(vs["index_neu_wert"])),
                       miete_alt=vs["miete_alt"], miete_neu=vs["miete_neu"], kondition_id=neue.id,
                       notiz=(notiz or "").strip() or None, erstellt_am=zeitbasis.jetzt())
    db.add(a)
    db.flush()
    return a


def historischer_nachtrag(
    db: Session, v: Mietvertrag, daten: IndexanpassungHistorischIn, *, speichern: bool = False,
) -> IndexanpassungHistorischVorschau | Indexanpassung:
    ab = daten.wirksam_ab
    heute = zeitbasis.heute()
    alter_monat = monatserster(daten.index_alt_monat)
    neuer_monat = monatserster(daten.index_neu_monat)
    if v.mietart != "index":
        raise HTTPException(status_code=422, detail="Der Vertrag ist keine Indexmiete.")
    if ab < v.startdatum or ab > heute or (v.enddatum is not None and ab > v.enddatum):
        raise HTTPException(status_code=422, detail="Der Wirksamkeitstermin muss in der bisherigen Vertragslaufzeit liegen.")
    if daten.zugang_am is not None and daten.zugang_am > ab:
        raise HTTPException(status_code=422, detail="Der Zugang der Erklärung liegt nach dem Wirksamkeitstermin.")
    if not alter_monat < neuer_monat <= monatserster(ab):
        raise HTTPException(status_code=422, detail="Der neue Indexmonat muss nach dem Bezugsmonat und spätestens im Wirksamkeitsmonat liegen.")

    anpassungen = anpassungen_des_vertrags(db, v)
    anpassung = None
    gleiche_daten = anpassungen.filter_by(wirksam_ab=ab)
    if daten.anpassung_id is not None:
        anpassung = anpassungen.filter_by(id=daten.anpassung_id).one_or_none()
        if anpassung is None:
            raise HTTPException(status_code=404, detail="Indexanpassung für diesen Vertrag nicht gefunden.")
        if ab != anpassung.wirksam_ab:
            raise HTTPException(status_code=422, detail="Bei einer Berichtigung bleibt der Wirksamkeitstermin bestehen.")
        gleiche_daten = gleiche_daten.filter(Indexanpassung.id != anpassung.id)
    if gleiche_daten.first() is not None:
        raise HTTPException(status_code=409, detail="Zu diesem Datum ist bereits eine Indexanpassung erfasst.")

    aktiv = kondition_am(db, v, ab)
    vorher = kondition_am(db, v, ab - timedelta(days=1)) if ab > v.startdatum else None
    quelle = aktiv or vorher
    endgrenzen = [d for d in (aktiv.gueltig_bis if aktiv is not None else None, v.enddatum) if d is not None]
    bis = min(endgrenzen, default=None)
    if aktiv is None:
        naechste = db.query(Mietkondition).filter(
            Mietkondition.mietvertrag_id == v.id, Mietkondition.gueltig_ab > ab,
        ).order_by(Mietkondition.gueltig_ab).first()
        if naechste is not None:
            bis_naechste = naechste.gueltig_ab - timedelta(days=1)
            bis = min(bis, bis_naechste) if bis is not None else bis_naechste

    hinweise = []
    berechnet = auf_cent(daten.miete_alt * daten.index_neu_wert / daten.index_alt_wert)
    miete_neu = festgesetzte_miete(berechnet, daten.abrunden, daten.miete_neu)
    if berechnet != miete_neu:
        hinweise.append(f"Rechnerisch ergeben sich {_euro(berechnet)}. Gespeichert werden {_euro(miete_neu)} laut Erklärung.")
    if vorher is not None and vorher.kaltmiete is not None and vorher.kaltmiete != daten.miete_alt:
        hinweise.append(f"Die Kaltmiete vor dem Stichtag ist mit {_euro(vorher.kaltmiete)} in den Konditionen erfasst.")

    gleicher_beginn = aktiv is not None and aktiv.gueltig_ab == ab
    if gleicher_beginn and aktiv.kaltmiete == miete_neu:
        aktion = "verknuepfen"
    elif quelle is None:
        aktion = "dokumentieren"
        hinweise.append("Für den Zeitraum fehlt eine Mietkondition als Grundlage. Der Nachtrag wird als Originalangabe gespeichert.")
    else:
        aktion = "aendern" if gleicher_beginn else "anlegen"
        if aktiv is not None and zugeordnete_forderungen(db, aktiv, ab, nur_kaltmiete=gleicher_beginn):
            aktion = "dokumentieren"
            hinweise.append(
                "Betroffene Forderungen sind bereits Zahlungen zugeordnet. Vermetris speichert die Originalangaben "
                "und zeigt die Abweichung im Mietkonto."
            )

    werte = {}
    if aktion == "anlegen":
        werte = dict(
            mietvertrag_id=v.id, gueltig_ab=ab, gueltig_bis=bis, kaltmiete=miete_neu,
            nk_vorauszahlung=quelle.nk_vorauszahlung, stellplatzmiete=quelle.stellplatzmiete,
            dokument_id=None, kommentar="Historische Indexanpassung",
        )
        # Beim Teilen füllt die neue Kondition das Restintervall der bisherigen.
        konditionen_service._pruefen(db, v, werte, ignoriere_id=aktiv.id if aktiv else None)
    if not speichern:
        return IndexanpassungHistorischVorschau(
            aktion=aktion, gueltig_bis=bis, miete_berechnet=float(berechnet), miete_neu=float(miete_neu), hinweise=hinweise,
        )

    if daten.erwartete_aktion is not None and (
        aktion != daten.erwartete_aktion or bis != daten.erwartet_gueltig_bis
    ):
        raise HTTPException(status_code=409, detail="Die Mietkonditionen oder Forderungen haben sich geändert. Bitte erneut in der Vorschau prüfen.")

    kondition = aktiv if aktion != "dokumentieren" else None
    if aktion == "aendern":
        # Dieselbe ID erhält die Forderungsschlüssel für Nebenkosten und Stellplatz.
        kondition.kaltmiete = miete_neu
    elif aktion == "anlegen":
        if aktiv is not None:
            aktiv.gueltig_bis = ab - timedelta(days=1)
        kondition = Mietkondition(**werte)
        db.add(kondition)
        db.flush()

    if anpassung is None:
        anpassung = Indexanpassung(mietvertrag_id=v.id, wirksam_ab=ab, erstellt_am=zeitbasis.jetzt())
        db.add(anpassung)
    anpassung.historisch = True
    anpassung.kondition_id = kondition.id if kondition is not None else None
    anpassung.zugang_am = daten.zugang_am
    anpassung.basisjahr = daten.basisjahr
    anpassung.index_alt_monat = alter_monat
    anpassung.index_alt_wert = daten.index_alt_wert
    anpassung.index_neu_monat = neuer_monat
    anpassung.index_neu_wert = daten.index_neu_wert
    anpassung.miete_alt = daten.miete_alt
    anpassung.miete_neu = miete_neu
    anpassung.notiz = (daten.notiz or "").strip() or None

    if aktion in ("anlegen", "aendern"):
        db.flush()
        db.expire(v, ["konditionen"])
        letzter_sollmonat = max((f.monat for f in v.forderungen), default=monatserster(heute))
        mietkonto.sollstellung(db, v, max(monatserster(heute), letzter_sollmonat))
    return anpassung


def historische_konflikte(db: Session, v: Mietvertrag) -> list[str]:
    hinweise = []
    anpassungen = anpassungen_des_vertrags(db, v).filter_by(historisch=True).order_by(Indexanpassung.wirksam_ab).all()
    if not anpassungen:
        return hinweise
    konditionen = {k.id: k for k in v.konditionen}
    for a in anpassungen:
        k = konditionen.get(a.kondition_id)
        if k is None or k.gueltig_ab != a.wirksam_ab or k.kaltmiete != a.miete_neu:
            hinweise.append(
                f"Historische Indexanpassung ab {a.wirksam_ab:%d.%m.%Y}: "
                f"Die Nettokaltmiete von {_euro(a.miete_neu)} laut Nachtrag braucht eine passende Mietkondition."
            )
    return hinweise


def staffeln_pruefen(db: Session, v: Mietvertrag, neue: list[tuple[date, Decimal]]) -> list[str]:
    """Prüft Staffeln gegen § 557a Abs. 2 (je mindestens ein Jahr unverändert); liefert Verstöße."""
    alle = sorted(kaltmiete_aenderungen(db, v) + neue)
    fehler = []
    for (d1, _), (d2, _) in zip(alle, alle[1:]):
        if d2 < ein_jahr_nach(d1):
            fehler.append(f"Zwischen {d1:%d.%m.%Y} und {d2:%d.%m.%Y} liegt weniger als ein Jahr.")
    return fehler


def pruefung(db: Session, v: Mietvertrag) -> list[str]:
    """Hinweise zur Mietart und Nebenkostenart eines Vertrags."""
    h: list[str] = []
    if v.mietart == "staffel":
        f = staffeln_pruefen(db, v, [])
        if f:
            h.append("Staffelmiete: Die Miete muss jeweils mindestens ein Jahr unverändert bleiben (§ 557a Abs. 2 BGB). " + " ".join(f)
                     + (" Eine zu kurze Staffel kann die Staffelvereinbarung unwirksam machen – bitte prüfen." if wohnraum(db, v) else ""))
        if len(kaltmiete_aenderungen(db, v)) < 2:
            h.append("Staffelmiete: Es sind noch keine Staffeln (künftige Kaltmieten) erfasst.")
    if v.mietart == "index":
        if v.index_basis_monat is None or v.index_basis_wert is None or v.index_basisjahr is None:
            h.append("Indexmiete: Bitte den Ausgangsindex laut Vertrag (Monat, Wert, Basisjahr) erfassen.")
        if v.abschluss_am is None:
            h.append("Indexmiete: Bitte den Tag des Vertragsschlusses erfassen. Damit prüft Vermetris, welcher Indexwert damals "
                     "veröffentlicht war.")
        elif v.index_basis_monat is not None:
            sicher, moeglich = veroeffentlicht(v.abschluss_am)
            if v.index_basis_monat > moeglich:
                h.append(f"Indexmiete: Zum Vertragsschluss am {v.abschluss_am:%d.%m.%Y} war der Wert für {_monat_text(v.index_basis_monat)} "
                         f"voraussichtlich noch nicht veröffentlicht (neuester damals: {_monat_text(moeglich)}). Faustregel: endgültige "
                         "Werte erscheinen etwa Mitte des Folgemonats. Bitte den Ausgangsmonat laut Vertrag prüfen.")
        h.extend(historische_konflikte(db, v))
        manuell = [d for d, _ in kaltmiete_aenderungen(db, v)[1:]
                   if not anpassungen_des_vertrags(db, v).filter_by(wirksam_ab=d).first()]
        if manuell:
            h.append("Indexmiete: Kaltmiete-Änderungen ohne Indexanpassung (" + ", ".join(f"{d:%d.%m.%Y}" for d in manuell)
                     + "). Eine Erhöhung auf die Vergleichsmiete (§ 558) ist bei Indexmiete ausgeschlossen.")
    if v.nebenkosten_art in ("pauschale", "inklusiv"):
        h.append("Heizung und Warmwasser müssen nach der Heizkostenverordnung in der Regel verbrauchsabhängig abgerechnet werden; "
                 "eine Pauschale oder Inklusivmiete ist dafür meist nicht zulässig (Ausnahmen beachten).")
    return h
