"""Datenbankabfragen und Verknüpfungen zu erfassten Mahnvorgängen."""
from calendar import monthrange
from collections import defaultdict
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import Session

from app.geld import CENT
from app.models import Forderung, Mietrueckzahlung, Zahlung, ZahlungZuordnung
from app.models_mahnwesen import Mahnposten, MahnpostenForderung, Mahnstufe, Mahnvorgang, Mahnzahlung
from app.schemas_mahnwesen import GerichtskostenVorschlag, Mahnfristen
from app.services import basiszins, gkg, mahnwesen, mietkonto
from app.services.feiertage import ist_werktag


def titulierte_forderungen(db: Session, vertrag_id: int) -> dict[int, list[dict]]:
    abfrage = (select(MahnpostenForderung.forderung_id, Mahnvorgang.id, Mahnvorgang.bezeichnung)
               .join(Mahnposten, Mahnposten.id == MahnpostenForderung.posten_id)
               .join(Mahnstufe, Mahnstufe.id == Mahnposten.stufe_id)
               .join(Mahnvorgang, Mahnvorgang.id == Mahnstufe.vorgang_id)
               .where(Mahnvorgang.mietvertrag_id == vertrag_id, Mahnposten.art == "hauptforderung")
               .distinct().order_by(Mahnvorgang.id))
    verweise = defaultdict(list)
    for forderung_id, vorgang_id, bezeichnung in db.execute(abfrage):
        verweise[forderung_id].append({"id": vorgang_id, "bezeichnung": bezeichnung})
    return dict(verweise)


def zahlungsanteile(db: Session, zahlung_id: int, ausgenommen: int | None = None) -> Decimal:
    abfrage = select(func.sum(Mahnzahlung.betrag)).where(Mahnzahlung.zahlung_id == zahlung_id)
    if ausgenommen is not None:
        abfrage = abfrage.where(Mahnzahlung.id != ausgenommen)
    return db.scalar(abfrage) or mahnwesen.NULL


def kosten_entstanden(stufen: list[Mahnstufe], stufe: Mahnstufe, posten: Mahnposten) -> date | None:
    """Tag, ab dem ein Kostenposten geschuldet ist: Mahnkosten ab der ersten Stufe, Verfahrenskosten ab dem ersten
    gerichtlichen Bescheid des Vorgangs. Spätere Stufen übernehmen diese Kosten nur."""
    if posten.art not in ("kosten", "sonstiges"):
        return None
    frueher = [s for s in stufen if s.datum <= stufe.datum]
    if posten.art == "kosten" and posten.kostenart == "mahnkosten":
        kandidaten = frueher
    else:
        kandidaten = [s for s in frueher if s.art != "mahnung"]
    return min((s.datum for s in kandidaten), default=stufe.datum)


def vollstreckungsposten(vorgang: Mahnvorgang) -> list[mahnwesen.Posten]:
    return [
        mahnwesen.Posten(k.id, "kosten", k.bezeichnung, k.betrag, entstanden_am=k.entstanden_am,
                        berechtigt_betrag=k.berechtigt_betrag, berechtigt_begruendung=k.berechtigt_begruendung,
                        erstattet=k.erstattet_betrag or mahnwesen.NULL, erstattet_am=k.erstattet_am)
        for m in vorgang.vollstreckungsmassnahmen for k in m.kosten
    ]


def _vorgetragene_tilgungen(
    stufe: Mahnstufe, vorgang: Mahnvorgang, kosten: list[mahnwesen.Posten],
) -> dict[tuple[int, int], Decimal]:
    if not stufe.vollstreckungstilgungen:
        return {}
    zahlungstage = {z.id: z.datum for z in vorgang.zahlungen if z.datum < stufe.datum
                    and (stufe.aus_vorstufe or z.im_titel_beruecksichtigt)}
    entstehung = {p.id: p.entstanden_am for p in kosten}
    return {
        (t.kosten_id, t.zahlung_id): t.betrag
        for t in stufe.vollstreckungstilgungen
        if (tag := zahlungstage.get(t.zahlung_id)) is not None
        and (entstanden := entstehung.get(t.kosten_id)) is not None and entstanden <= tag
    }


def _rechnung_stufe(stufe: Mahnstufe, vorgang: Mahnvorgang) -> mahnwesen.Stufe:
    kosten = vollstreckungsposten(vorgang)
    getilgt = defaultdict(lambda: mahnwesen.NULL)
    for (kosten_id, _), betrag in _vorgetragene_tilgungen(stufe, vorgang, kosten).items():
        getilgt[kosten_id] += betrag
    stufen = list(vorgang.stufen)
    return mahnwesen.Stufe(stufe.id, stufe.art, stufe.datum, stufe.zinsen_berechnet_bis, [
        mahnwesen.Posten(p.id, p.art, p.bezeichnung, p.betrag, p.rang, p.zins_art, p.zins_wert,
                        p.zinsen_ab, p.berechtigt_betrag, p.berechtigt_begruendung,
                        kosten_entstanden(stufen, stufe, p), erstattet=p.erstattet_betrag or mahnwesen.NULL,
                        erstattet_am=p.erstattet_am) for p in stufe.posten
    ], aus_vorstufe=stufe.aus_vorstufe,
       nachtraegliche_kosten=[replace(p, vorab_getilgt=getilgt[p.id]) for p in kosten])


def aufstellung_stufe(db: Session, vorgang: Mahnvorgang, stufe: Mahnstufe, stichtag: date) -> mahnwesen.Aufstellung:
    zahlungen = [mahnwesen.Zahlung(z.id, z.datum, z.betrag, z.anrechnung, z.posten_id, z.im_titel_beruecksichtigt)
                 for z in vorgang.zahlungen]
    saetze = {e.gueltig_ab: basiszins.Satz(e.satz, e.quelle) for e in basiszins.liste(db)}
    try:
        eingabe = _rechnung_stufe(stufe, vorgang)
        rueckzahlungen = [mahnwesen.Rueckzahlung(r.id, r.datum, r.betrag) for r in db.scalars(
            select(Mietrueckzahlung).where(Mietrueckzahlung.mahnvorgang_id == vorgang.id,
                                        Mietrueckzahlung.datum <= stichtag)
        )]
        return mahnwesen.forderungsaufstellung(eingabe, zahlungen, stichtag, vorgang.zinsmethode, saetze,
                                              rueckzahlungen=rueckzahlungen)
    except (mahnwesen.MahnwesenFehler, basiszins.BasiszinsFehler) as exc:
        raise HTTPException(422, str(exc)) from exc


def _massgeblich(vorgang: Mahnvorgang) -> Mahnstufe:
    try:
        return mahnwesen.massgebliche_stufe(vorgang.stufen)
    except mahnwesen.MahnwesenFehler as exc:
        raise HTTPException(422, str(exc)) from exc


def mietkonto_abgleich(db: Session, stufe: Mahnstufe) -> dict[int, tuple[Decimal, Decimal]]:
    """Stichtagsstand ohne Titelbuchungen und aktueller Mietkontostand je Hauptforderung."""
    forderungen = db.execute(
        select(MahnpostenForderung.posten_id, Forderung)
        .join(Forderung, Forderung.id == MahnpostenForderung.forderung_id)
        .join(Mahnposten, Mahnposten.id == MahnpostenForderung.posten_id)
        .where(Mahnposten.stufe_id == stufe.id, Mahnposten.art == "hauptforderung")
    )
    ausgabe = {}
    tag = stufe.datum
    heute = date.today()
    for posten_id, f in forderungen:
        bezahlt = sum((z.betrag for z in f.zuordnungen if z.methode != "mahnwesen" and z.zahlung.datum <= tag),
                      mahnwesen.NULL)
        damals = f.betrag - mietkonto.summe_erlassen(f, tag) - mietkonto.summe_abgeloest(
            f, tag, ohne_methode="mahnwesen",
        ) - bezahlt
        summe_damals, summe_heute = ausgabe.get(posten_id, (mahnwesen.NULL, mahnwesen.NULL))
        ausgabe[posten_id] = (summe_damals + damals, summe_heute + mietkonto.offen(f, heute))
    return ausgabe


def berechtigt_aus_mietkonto(db: Session, vorgang: Mahnvorgang, posten: Mahnposten) -> dict:
    stufe = _massgeblich(vorgang)
    werte = mietkonto_abgleich(db, stufe).get(posten.id)
    if werte is None:
        raise HTTPException(422, "Nur verknüpfte Hauptforderungen der maßgeblichen Stufe können abgeglichen werden.")
    betrag, _ = werte
    if not mahnwesen.NULL <= betrag <= posten.betrag:
        raise HTTPException(422, "Der Mietkontostand liegt außerhalb des Bereichs von 0 bis zum Titelbetrag.")
    return {"berechtigt_betrag": betrag, "berechtigt_begruendung": f"Laut Mietkonto am {stufe.datum:%d.%m.%Y}"}


def fehlende_mietzahlungen(db: Session, vorgang: Mahnvorgang, zahlung_id: int | None = None) -> list[Zahlung]:
    if not vorgang.stufen:
        return []
    passt_zum_vertrag = or_(
        Zahlung.mietvertrag_id == vorgang.mietvertrag_id,
        exists().where(ZahlungZuordnung.zahlung_id == Zahlung.id,
                       ZahlungZuordnung.forderung_id == Forderung.id,
                       Forderung.mietvertrag_id == vorgang.mietvertrag_id),
    )
    abfrage = select(Zahlung).where(
        passt_zum_vertrag, Zahlung.art == "miete", Zahlung.betrag > 0,
        Zahlung.datum >= _massgeblich(vorgang).datum,
        ~exists().where(Mahnzahlung.zahlung_id == Zahlung.id),
    ).order_by(Zahlung.datum, Zahlung.id)
    if zahlung_id is not None:
        abfrage = abfrage.where(Zahlung.id == zahlung_id)
    return list(db.scalars(abfrage))


def hauptforderungssumme(stufe: Mahnstufe) -> Decimal:
    return sum((p.betrag for p in stufe.posten if p.art == "hauptforderung"), mahnwesen.NULL)


def letzter_mahnbescheid(vorgang: Mahnvorgang, bis: date = date.max) -> Mahnstufe | None:
    return max((s for s in vorgang.stufen if s.art == "mahnbescheid" and s.datum <= bis),
               key=lambda s: (s.datum, s.id), default=None)


def gerichtskosten_vorschlag(vorgang: Mahnvorgang, stufe: Mahnstufe) -> GerichtskostenVorschlag | None:
    if stufe.art not in {"mahnbescheid", "vollstreckungsbescheid"}:
        return None
    kosten = [p for p in stufe.posten if p.kostenart == "gerichtskosten"]
    if not kosten:
        return None
    titelwert = hauptforderungssumme(stufe)
    streitwert = sum((p.berechtigt_betrag if p.berechtigt_betrag is not None else p.betrag
                     for p in stufe.posten if p.art == "hauptforderung"), mahnwesen.NULL)
    if streitwert >= titelwert:
        return None
    bescheid = stufe if stufe.art == "mahnbescheid" else letzter_mahnbescheid(vorgang, stufe.datum)
    if bescheid is None:
        return None
    antrag = bescheid.beantragt_am or bescheid.datum
    try:
        gebuehr = gkg.mahngebuehr(streitwert, antrag)
        if len(kosten) > 1:
            titelgebuehr = gkg.mahngebuehr(hauptforderungssumme(bescheid), antrag)
            kosten = [p for p in kosten if p.betrag == titelgebuehr]
    except ValueError:
        return None  # Die Gegenprobe meldet eine fehlende GKG-Tabelle.
    if len(kosten) != 1:
        return GerichtskostenVorschlag(stufe_id=stufe.id, betrag=gebuehr, streitwert=streitwert,
            hinweis="Die Mahngebühr lässt sich keinem Gerichtskostenposten eindeutig zuordnen.")
    if gebuehr > kosten[0].betrag:
        return None
    return GerichtskostenVorschlag(stufe_id=stufe.id, posten_id=kosten[0].id, betrag=gebuehr, streitwert=streitwert)


def _gerichtskosten_hinweis(vorgang: Mahnvorgang, stufe: Mahnstufe) -> list[str]:
    if stufe.art not in {"mahnbescheid", "vollstreckungsbescheid"}:
        return []
    bescheid = stufe if stufe.art == "mahnbescheid" else letzter_mahnbescheid(vorgang, stufe.datum)
    if bescheid is None:
        return ["Der Mahnbescheid fehlt. Die Gerichtskosten können nicht geprüft werden."]
    try:
        gebuehr = gkg.mahngebuehr(hauptforderungssumme(bescheid), bescheid.beantragt_am or bescheid.datum)
    except ValueError as exc:
        return [str(exc)]
    erfasst = sum((p.betrag for p in stufe.posten if p.kostenart == "gerichtskosten"), mahnwesen.NULL)
    if abs(erfasst - gebuehr) <= CENT:
        return []
    return [f"Gerichtskosten laut Bescheid {mietkonto.fmt_euro(erfasst)}, nach Nr. 1100 KV GKG "
            f"{mietkonto.fmt_euro(gebuehr)}. Der Bescheid bleibt maßgeblich."]


def aufstellung(db: Session, vorgang: Mahnvorgang, stichtag: date | None) -> mahnwesen.Aufstellung:
    stufe = _massgeblich(vorgang)
    rechnung = aufstellung_stufe(db, vorgang, stufe, stichtag or date.today())
    abgleich = mietkonto_abgleich(db, stufe)
    posten = []
    for p in rechnung.posten:
        if p.art != "hauptforderung":
            posten.append(p)
        elif p.posten_id not in abgleich:
            posten.append(replace(p, mietkonto_abgeglichen=False))
        else:
            damals, heute = abgleich[p.posten_id]
            posten.append(replace(p, mietkonto_abgeglichen=True, mietkonto_zum_bescheid=damals,
                                  mietkonto_heute=heute, mietkonto_differenz=p.eroeffnung_laut_titel - damals))
    return replace(rechnung, posten=posten, hinweise=rechnung.hinweise + _gerichtskosten_hinweis(vorgang, stufe))


def _naechster_werktag(tag: date, land: str | None) -> date:
    while not ist_werktag(tag, land):
        tag += mahnwesen.TAG
    return tag


def fristen(vorgang: Mahnvorgang, heute: date | None = None) -> Mahnfristen | None:
    if not vorgang.stufen:
        return None
    stufe = _massgeblich(vorgang)
    if stufe.art not in {"mahnbescheid", "vollstreckungsbescheid"}:
        return None
    daten = Mahnfristen()
    land = stufe.gericht_bundesland
    if land is None:
        daten.hinweise.append("Bundesland des Gerichts fehlt")
        einheit = vorgang.mietvertrag.einheit
        land = einheit.immobilie.bundesland if einheit and einheit.immobilie else None
    zugestellt = stufe.zugestellt_am
    if zugestellt is None:
        daten.hinweise.append("Zustelldatum fehlt – Fristen können nicht berechnet werden")
        return daten
    try:
        ende = _naechster_werktag(zugestellt + timedelta(weeks=2), land)
        if stufe.art == "vollstreckungsbescheid":
            daten.einspruch_bis = ende
            return daten
        daten.widerspruch_bis = ende
        daten.vollstreckungsbescheid_ab = ende + mahnwesen.TAG
        if not any(s.art == "vollstreckungsbescheid" for s in vorgang.stufen):
            jahr, monat = divmod(zugestellt.year * 12 + zugestellt.month - 1 + 6, 12)
            monat += 1
            ende = date(jahr, monat, min(zugestellt.day, monthrange(jahr, monat)[1]))
            daten.wirkungsverlust_am = ende
            verschoben = _naechster_werktag(ende, land)
            if verschoben != ende:
                daten.wirkungsverlust_verschoben = verschoben
            heute = heute or date.today()
            if heute > ende:
                daten.warnstufe = "abgelaufen"
            elif heute >= ende - timedelta(days=28):
                daten.warnstufe = "naht"
    except (OverflowError, ValueError):
        daten.hinweise.append("Das Zustelldatum liegt außerhalb des berechenbaren Fristbereichs.")
    return daten


def vollstreckung_hinweise(vorgang: Mahnvorgang, heute: date | None = None) -> list[str]:
    heute = heute or date.today()
    hinweise = []
    for massnahme in vorgang.vollstreckungsmassnahmen:
        tag = massnahme.beantragt_am
        if massnahme.status != "beantragt" or massnahme.erledigt_am is not None or tag >= heute:
            continue
        jahr, monat = divmod(tag.year * 12 + tag.month - 1 + 3, 12)
        monat += 1
        if jahr <= date.max.year and heute > date(jahr, monat, min(tag.day, monthrange(jahr, monat)[1])):
            hinweise.append(f"Vollstreckungsauftrag vom {tag:%d.%m.%Y} ohne Rückmeldung")
    return hinweise


def zahlungen_seit_mahnbescheid(vorgang: Mahnvorgang) -> list[Mahnzahlung]:
    bescheid = letzter_mahnbescheid(vorgang)
    if bescheid is None or bescheid.zugestellt_am is None:
        return []
    return [z for z in vorgang.zahlungen if z.datum >= bescheid.zugestellt_am]


def folgeposten(
    db: Session, vorgang: Mahnvorgang, stufe: Mahnstufe, datum: date,
) -> tuple[list[tuple[dict, list[int]]], dict[tuple[int, int], Decimal]]:
    if datum <= stufe.datum:
        raise HTTPException(422, "Das Datum der Folgestufe muss nach dem Datum der Vorstufe liegen.")
    vorkalkulation = aufstellung_stufe(db, vorgang, stufe, datum - mahnwesen.TAG)
    tilgungen = _vorgetragene_tilgungen(stufe, vorgang, vollstreckungsposten(vorgang))
    kosten_ids = {p.schluessel: p.vollstreckungskosten_id for p in vorkalkulation.posten
                  if p.vollstreckungskosten_id is not None}
    for ereignis in vorkalkulation.berichtigt.ereignisse:
        if ereignis.zahlung_id is not None:
            tilgungen.update(
                ((kosten_ids[konto], ereignis.zahlung_id), betrag)
                for konto, betrag in ereignis.anrechnung.items() if konto in kosten_ids
            )
    alt = {p.id: p for p in stufe.posten}
    vorschlag = []
    zinsen = mahnwesen.NULL
    for p in vorkalkulation.posten:
        if p.vollstreckungskosten_id is not None:
            continue
        if p.art == "zinsen":
            zinsen += p.stand_berichtigt
        elif p.stand_berichtigt > 0:
            quelle = alt[p.posten_id]
            vorschlag.append((dict(
                art=p.art, bezeichnung=p.bezeichnung, betrag=p.stand_berichtigt, rang=quelle.rang,
                kostenart=quelle.kostenart, zins_art=quelle.zins_art, zins_wert=quelle.zins_wert,
                zinsen_ab=quelle.zinsen_ab, ausgabe_id=quelle.ausgabe_id,
            ), [f.forderung_id for f in quelle.forderungen]))
    if zinsen:
        vorschlag.append((dict(art="zinsen", bezeichnung="Zinsen bis zur Folgestufe", betrag=zinsen), []))
    return vorschlag, tilgungen
