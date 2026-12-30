"""Erfasste Mahnvorgänge und ihre Forderungsaufstellung je Mietvertrag."""
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app import zeitbasis
from app.db import get_db, sqlite_schreibsperre
from app.models import Forderung, Mietrueckzahlung, Mietrueckzahlungsanteil, Mietvertrag, Zahlung, ZahlungZuordnung
from app.models_extensions import Dokument
from app.models_mahnwesen import (
    Mahnposten, MahnpostenForderung, Mahnstufe, MahnstufeVollstreckungstilgung, Mahnvorgang, Mahnzahlung, MahnzahlungAufrechnung,
    Vollstreckungskosten,
    Vollstreckungsmassnahme, jetzt,
)
from app.reports import mahnwesen as bericht
from app.reports import mieterabrechnung as mieterbrief
from app.schemas_mahnwesen import (
    AufrechnungEingabe, AufrechnungVorschlag, EinbehaltEingabe, FolgestufeEingabe, MieterabrechnungEingabe, MieterabrechnungVorbelegung, KostenerstattungEingabe, MahnausgabeBankumsatz, MahnausgabeEingabe, MahnausgabeKandidat, MahnausgabeVerknuepfung, MahnpostenAnsicht, MahnpostenEingabe, MahnstufeAnsicht, MahnstufeEingabe, MahnvorgangAnsicht,
    MahnvorgangEingabe, MahnvorgangKurz, MahnzahlungAnsicht, MahnzahlungEingabe, VollstreckungskostenAnsicht,
    VollstreckungskostenEingabe, VollstreckungsmassnahmeAnsicht, VollstreckungsmassnahmeEingabe,
)
from app.services import basiszins, einbehalt, gkg, mahnakte, zahlungsverzug, mahnausgaben, mieterabrechnung, mietkonto, titelbuchung
from app.services.audit import protokollieren
from app.services.mahnwesen import NULL, TAG, Aufstellung
from app.zugriff import nur_admin

router = APIRouter(tags=["mahnwesen"])

VERTRAG = "/miete/vertraege/{vertrag_id}/mahnvorgaenge"
VORGANG = "/mahnwesen/vorgaenge/{vorgang_id}"
STUFE = "/mahnwesen/stufen/{stufe_id}"
POSTEN = "/mahnwesen/posten/{posten_id}"
ZAHLUNG = "/mahnwesen/zahlungen/{mahnzahlung_id}"
MASSNAHME = "/mahnwesen/vollstreckung/{massnahme_id}"
VOLLSTRECKUNGSKOSTEN = "/mahnwesen/vollstreckung/kosten/{kosten_id}"


def _laden(db: Session, modell, id: int, bezeichnung: str):
    objekt = db.get(modell, id)
    if objekt is None:
        raise HTTPException(404, f"{bezeichnung} nicht gefunden.")
    return objekt


def _mahnvorgang(db: Session, vorgang_id: int, sperren: bool = False) -> Mahnvorgang:
    if sperren:
        sqlite_schreibsperre(db)
        vorgang = db.scalar(select(Mahnvorgang).where(Mahnvorgang.id == vorgang_id).with_for_update())
        if vorgang is None:
            raise HTTPException(404, "Mahnvorgang nicht gefunden.")
        return vorgang
    return _laden(db, Mahnvorgang, vorgang_id, "Mahnvorgang")


def _anlegen(db: Session, modell, daten: dict, grund: str):
    objekt = modell(**daten)
    db.add(objekt)
    db.flush()
    protokollieren(db, objekt, "angelegt", grund)
    return objekt


def _aendern(db: Session, objekt, daten: dict, grund: str) -> None:
    if any(getattr(objekt, name) != wert for name, wert in daten.items()):
        protokollieren(db, objekt, "geaendert", grund, daten)
        for name, wert in daten.items():
            setattr(objekt, name, wert)


def _loeschen(db: Session, objekt, grund: str) -> None:
    protokollieren(db, objekt, "geloescht", grund)
    db.delete(objekt)


def _rueckzahlungsanteile_vom_titel_trennen(db: Session, mahnzahlung_id: int) -> None:
    for anteil in db.scalars(select(Mietrueckzahlungsanteil).filter_by(mahnzahlung_id=mahnzahlung_id)):
        _aendern(db, anteil, {"mahnzahlung_id": None}, "Gelöschte Mahnzahlung von der Mietrückzahlung getrennt.")


def _loeschung_vortrag_protokollieren(db: Session, bedingung) -> None:
    for tilgung in db.scalars(select(MahnstufeVollstreckungstilgung).where(bedingung)):
        protokollieren(db, tilgung, "geloescht", "Vorgetragener Vollstreckungskostenanteil mit seiner Quelle gelöscht.")


def _posten_lesen(posten: Mahnposten) -> MahnpostenAnsicht:
    daten = {spalte.name: getattr(posten, spalte.name) for spalte in Mahnposten.__table__.columns}
    return MahnpostenAnsicht(**daten, forderung_ids=[f.forderung_id for f in posten.forderungen],
                            ausgabe=mahnausgaben.lesen(posten.ausgabe),
                            erstattung_ausgabe=mahnausgaben.lesen(posten.erstattung_ausgabe))


def _stufe_lesen(stufe: Mahnstufe) -> MahnstufeAnsicht:
    daten = {spalte.name: getattr(stufe, spalte.name) for spalte in Mahnstufe.__table__.columns}
    return MahnstufeAnsicht(**daten, posten=[_posten_lesen(p) for p in stufe.posten])


def _kosten_lesen(kosten: Vollstreckungskosten) -> VollstreckungskostenAnsicht:
    daten = {spalte.name: getattr(kosten, spalte.name) for spalte in Vollstreckungskosten.__table__.columns}
    return VollstreckungskostenAnsicht(**daten, ausgabe=mahnausgaben.lesen(kosten.ausgabe),
                                       erstattung_ausgabe=mahnausgaben.lesen(kosten.erstattung_ausgabe),
                                       einbehalt=einbehalt.lesen(kosten))


def _massnahme_lesen(massnahme: Vollstreckungsmassnahme) -> VollstreckungsmassnahmeAnsicht:
    daten = {spalte.name: getattr(massnahme, spalte.name) for spalte in Vollstreckungsmassnahme.__table__.columns}
    return VollstreckungsmassnahmeAnsicht(**daten, kosten=[_kosten_lesen(k) for k in massnahme.kosten])


def _vorgang_kurz(vorgang: Mahnvorgang) -> MahnvorgangKurz:
    return MahnvorgangKurz.model_validate(vorgang).model_copy(update={"fristen": mahnakte.fristen(vorgang)})


def _zahlung_lesen(db: Session, vorgang: Mahnvorgang, z: Mahnzahlung) -> MahnzahlungAnsicht:
    daten = {spalte.name: getattr(z, spalte.name) for spalte in Mahnzahlung.__table__.columns}
    rest = mietkonto.offener_titelrest(z) if z.gebucht_rest is not None else None
    if rest is not None and z.gebucht_ueberzahlung is not None:
        daten["gebucht_ueberzahlung"] = min(z.gebucht_ueberzahlung, rest)
    daten["gebucht_rest"] = rest
    return MahnzahlungAnsicht(**daten, buchung_veraltet=titelbuchung.buchung_veraltet(db, vorgang, z),
                              aufrechnungen=titelbuchung.aufrechnungen_lesen(z))


def _vorgang_lesen(db: Session, vorgang: Mahnvorgang) -> MahnvorgangAnsicht:
    seit_mahnbescheid = mahnakte.zahlungen_seit_mahnbescheid(vorgang)
    return MahnvorgangAnsicht(
        **_vorgang_kurz(vorgang).model_dump(),
        stufen=[_stufe_lesen(s) for s in vorgang.stufen],
        gerichtskosten_vorschlaege=[v for s in vorgang.stufen
                                    if (v := mahnakte.gerichtskosten_vorschlag(vorgang, s)) is not None],
        vollstreckung=[_massnahme_lesen(m) for m in vorgang.vollstreckungsmassnahmen],
        vollstreckung_hinweise=mahnakte.vollstreckung_hinweise(vorgang),
        verjaehrung_hinweise=mahnakte.verjaehrung_hinweise(vorgang),
        zahlungen=[_zahlung_lesen(db, vorgang, z) for z in vorgang.zahlungen],
        fehlende_mietzahlungen=mahnakte.fehlende_mietzahlungen(db, vorgang),
        zahlungen_seit_mahnbescheid=seit_mahnbescheid,
        summe_seit_mahnbescheid=sum((z.betrag for z in seit_mahnbescheid), NULL),
    )


@router.get(VERTRAG, dependencies=[nur_admin], response_model=list[MahnvorgangKurz])
def vorgaenge(vertrag_id: int, db: Session = Depends(get_db)):
    _laden(db, Mietvertrag, vertrag_id, "Mietvertrag")
    abfrage = (select(Mahnvorgang).filter_by(mietvertrag_id=vertrag_id)
               .options(selectinload(Mahnvorgang.stufen)).order_by(Mahnvorgang.id.desc()))
    return [_vorgang_kurz(v) for v in db.scalars(abfrage)]


@router.get("/miete/vertraege/{vertrag_id}/zahlungsverzug", dependencies=[nur_admin],
            response_model=zahlungsverzug.Zahlungsverzug)
def vertrag_zahlungsverzug(vertrag_id: int, stichtag: date | None = None,
                           aufschlag: Decimal | None = Query(None, ge=0, le=20, max_digits=6, decimal_places=4),
                           db: Session = Depends(get_db)):
    vertrag = _laden(db, Mietvertrag, vertrag_id, "Mietvertrag")
    stichtag = stichtag or zeitbasis.heute()
    standard = zahlungsverzug.standard_aufschlag(vertrag)
    saetze = {e.gueltig_ab: basiszins.Satz(e.satz, e.quelle) for e in basiszins.liste(db)}
    return zahlungsverzug.Zahlungsverzug(
        kuendigungsschwelle=zahlungsverzug.kuendigungsschwelle(vertrag, stichtag),
        verzugszinsen=zahlungsverzug.verzugszinsen(vertrag, stichtag, saetze, standard if aufschlag is None else aufschlag,
                                                   mahnakte.titulierte_forderungen(db, vertrag_id)),
        standard_aufschlag=standard,
    )


@router.get("/mahnwesen/rueckstandswarnungen", dependencies=[nur_admin],
            response_model=list[zahlungsverzug.Rueckstandswarnung])
def rueckstandswarnungen(db: Session = Depends(get_db)):
    heute = zeitbasis.heute()
    # Forderungen und Zahlungen gebündelt laden, sonst entstehen mehrere Abfragen je Forderung.
    abfrage = (select(Mietvertrag)
               .where(Mietvertrag.startdatum <= heute, (Mietvertrag.enddatum.is_(None)) | (Mietvertrag.enddatum >= heute))
               .options(selectinload(Mietvertrag.forderungen).selectinload(Forderung.zuordnungen).selectinload(ZahlungZuordnung.zahlung),
                        selectinload(Mietvertrag.forderungen).selectinload(Forderung.betriebskosten_abloesungen),
                        selectinload(Mietvertrag.zahlungen).selectinload(Zahlung.zuordnungen)))
    warnungen = []
    for vertrag in db.scalars(abfrage):
        s = zahlungsverzug.kuendigungsschwelle(vertrag, heute)
        if s.stand in ("erreicht", "vorwarnung"):
            warnungen.append(zahlungsverzug.Rueckstandswarnung(vertrag.id, s.stand, s.rueckstand, s.monatsmiete, s.erreicht_am))
    return sorted(warnungen, key=lambda w: (w.stand != "erreicht", -w.rueckstand))


@router.get("/mahnwesen/fristwarnungen", dependencies=[nur_admin], response_model=list[MahnvorgangKurz])
def fristwarnungen(db: Session = Depends(get_db)):
    abfrage = (select(Mahnvorgang).filter_by(status="offen")
               .options(selectinload(Mahnvorgang.stufen)).order_by(Mahnvorgang.id))
    vorgaenge = [_vorgang_kurz(v) for v in db.scalars(abfrage)]
    return sorted((v for v in vorgaenge if v.fristen and v.fristen.warnstufe),
                  key=lambda v: v.fristen.wirkungsverlust_am)


@router.get(VORGANG + "/ausgabe-kandidaten", dependencies=[nur_admin], response_model=list[MahnausgabeKandidat])
def ausgabe_kandidaten(vorgang_id: int, gutschriften: bool = False, db: Session = Depends(get_db)):
    return mahnausgaben.kandidaten(db, _mahnvorgang(db, vorgang_id), gutschriften=gutschriften)


@router.get("/mahnwesen/ausgabe-bankumsaetze", dependencies=[nur_admin], response_model=list[MahnausgabeBankumsatz])
def ausgabe_bankumsaetze(datum: date, betrag: Decimal = Query(gt=0, max_digits=12, decimal_places=2),
                        eingang: bool = False, db: Session = Depends(get_db)):
    return mahnausgaben.bankumsaetze(db, betrag, datum, eingang=eingang)


@router.get("/mahnwesen/gerichtskosten", dependencies=[nur_admin], response_model=Decimal)
def gerichtskosten(wert: Decimal, antragsdatum: date):
    try:
        return gkg.mahngebuehr(wert, antragsdatum)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post(VERTRAG, dependencies=[nur_admin], response_model=MahnvorgangKurz, status_code=201)
def vorgang_anlegen(vertrag_id: int, eingabe: MahnvorgangEingabe, db: Session = Depends(get_db)):
    _laden(db, Mietvertrag, vertrag_id, "Mietvertrag")
    vorgang = _anlegen(db, Mahnvorgang, {"mietvertrag_id": vertrag_id, **eingabe.model_dump()}, "Mahnvorgang erfasst.")
    db.commit()
    return vorgang


@router.get(VORGANG, dependencies=[nur_admin], response_model=MahnvorgangAnsicht)
def vorgang_lesen(vorgang_id: int, db: Session = Depends(get_db)):
    return _vorgang_lesen(db, _mahnvorgang(db, vorgang_id))


@router.put(VORGANG, dependencies=[nur_admin], response_model=MahnvorgangKurz)
def vorgang_aendern(vorgang_id: int, eingabe: MahnvorgangEingabe, db: Session = Depends(get_db)):
    vorgang = _mahnvorgang(db, vorgang_id, sperren=True)
    _aendern(db, vorgang, eingabe.model_dump(), "Mahnvorgang bearbeitet.")
    db.commit()
    return vorgang


@router.delete(VORGANG, dependencies=[nur_admin], status_code=204)
def vorgang_loeschen(vorgang_id: int, db: Session = Depends(get_db)):
    vorgang = _mahnvorgang(db, vorgang_id, sperren=True)
    _einbehalte_entfernen(db, vorgang, vorgang.vollstreckungsmassnahmen)
    for zahlung in list(vorgang.zahlungen):
        titelbuchung.rueckgaengig(db, zahlung)
        protokollieren(db, zahlung, "geloescht", "Mahnzahlung mit ihrem Vorgang gelöscht.")
        _loeschung_vortrag_protokollieren(db, MahnstufeVollstreckungstilgung.zahlung_id == zahlung.id)
        _rueckzahlungsanteile_vom_titel_trennen(db, zahlung.id)
        vorgang.zahlungen.remove(zahlung)
    db.flush()  # Zahlungen können auf Posten des Vorgangs zeigen.
    for stufe in vorgang.stufen:
        _stufe_loeschen(db, stufe)
    for massnahme in vorgang.vollstreckungsmassnahmen:
        _massnahme_loeschen(db, massnahme)
    for rueckzahlung in db.scalars(select(Mietrueckzahlung).where(Mietrueckzahlung.mahnvorgang_id == vorgang.id)):
        _aendern(db, rueckzahlung, {"mahnvorgang_id": None}, "Gelöschten Mahnvorgang von der Mietrückzahlung getrennt.")
    _loeschen(db, vorgang, "Mahnvorgang gelöscht.")
    db.commit()


@router.get(VORGANG + "/stufen", dependencies=[nur_admin], response_model=list[MahnstufeAnsicht])
def stufen(vorgang_id: int, db: Session = Depends(get_db)):
    return [_stufe_lesen(s) for s in _mahnvorgang(db, vorgang_id).stufen]


def _dokument_pruefen(db: Session, vorgang: Mahnvorgang, dokument_id: int | None) -> None:
    if dokument_id is not None:
        dokument = db.get(Dokument, dokument_id)
        if (dokument is None or dokument.geloescht_am is not None or dokument.objekt_typ != "mietvertrag"
                or dokument.objekt_id != vorgang.mietvertrag_id):
            raise HTTPException(422, "Das Dokument muss beim zugehörigen Mietvertrag hinterlegt sein.")


def _gerichtskosten_anlegen(db: Session, stufe: Mahnstufe) -> None:
    if stufe.art != "mahnbescheid":
        raise HTTPException(422, "Ein Gebührenvorschlag ist nur bei einem Mahnbescheid möglich.")
    if any(p.kostenart == "gerichtskosten" for p in stufe.posten):
        raise HTTPException(409, "In dieser Stufe sind bereits Gerichtskosten erfasst.")
    betrag = gerichtskosten(mahnakte.hauptforderungssumme(stufe), stufe.beantragt_am or stufe.datum)
    _anlegen(db, Mahnposten, dict(
        stufe_id=stufe.id, art="kosten", kostenart="gerichtskosten",
        bezeichnung="Gerichtskosten (Nr. 1100 KV GKG)", betrag=betrag,
    ), "Vorgeschlagene Gerichtskosten als Posten erfasst.")


@router.post(VORGANG + "/stufen", dependencies=[nur_admin], response_model=MahnstufeAnsicht, status_code=201)
def stufe_anlegen(vorgang_id: int, eingabe: MahnstufeEingabe, gerichtskosten_anlegen: bool = False,
                  db: Session = Depends(get_db)):
    vorgang = _mahnvorgang(db, vorgang_id, sperren=True)
    _dokument_pruefen(db, vorgang, eingabe.dokument_id)
    stufe = _anlegen(db, Mahnstufe, {"vorgang_id": vorgang_id, **eingabe.model_dump()}, "Mahnstufe erfasst.")
    if gerichtskosten_anlegen:
        _gerichtskosten_anlegen(db, stufe)
    vorgang.geaendert_am = jetzt()
    db.commit()
    return _stufe_lesen(stufe)


@router.get(STUFE, dependencies=[nur_admin], response_model=MahnstufeAnsicht)
def stufe_lesen(stufe_id: int, db: Session = Depends(get_db)):
    return _stufe_lesen(_laden(db, Mahnstufe, stufe_id, "Mahnstufe"))


@router.put(STUFE, dependencies=[nur_admin], response_model=MahnstufeAnsicht)
def stufe_aendern(stufe_id: int, eingabe: MahnstufeEingabe, gerichtskosten_anlegen: bool = False,
                  abgeglichen: bool = False, db: Session = Depends(get_db)):
    sqlite_schreibsperre(db)
    stufe = _laden(db, Mahnstufe, stufe_id, "Mahnstufe")
    vorgang = _mahnvorgang(db, stufe.vorgang_id, sperren=True)
    _dokument_pruefen(db, vorgang, eingabe.dokument_id)
    _aendern(db, stufe, eingabe.model_dump(), "Erfassung der Mahnstufe bearbeitet.")
    if abgeglichen and stufe.aus_vorstufe:
        _aendern(db, stufe, {"aus_vorstufe": False}, "Posten der Folgestufe mit dem Bescheid abgeglichen.")
    if gerichtskosten_anlegen:
        _gerichtskosten_anlegen(db, stufe)
    vorgang.geaendert_am = jetzt()
    db.commit()
    return _stufe_lesen(stufe)


def _posten_loeschen(db: Session, posten: Mahnposten) -> None:
    if db.scalar(select(Mahnzahlung.id).filter_by(posten_id=posten.id).limit(1)) is not None:
        raise HTTPException(409, "Dem Posten sind Zahlungen zugeordnet. Bitte zuerst die Anrechnung dieser Zahlungen ändern.")
    for verknuepfung in posten.forderungen:
        protokollieren(db, verknuepfung, "geloescht", "Forderungsverknüpfung mit dem Posten gelöscht.")
    _loeschen(db, posten, "Erfassten Mahnposten gelöscht.")


def _stufe_loeschen(db: Session, stufe: Mahnstufe) -> None:
    for posten in stufe.posten:
        _posten_loeschen(db, posten)
    _loeschung_vortrag_protokollieren(db, MahnstufeVollstreckungstilgung.stufe_id == stufe.id)
    _loeschen(db, stufe, "Erfasste Mahnstufe gelöscht.")


@router.delete(STUFE, dependencies=[nur_admin], status_code=204)
def stufe_loeschen(stufe_id: int, db: Session = Depends(get_db)):
    sqlite_schreibsperre(db)
    stufe = _laden(db, Mahnstufe, stufe_id, "Mahnstufe")
    vorgang = _mahnvorgang(db, stufe.vorgang_id, sperren=True)
    _stufe_loeschen(db, stufe)
    vorgang.geaendert_am = jetzt()
    db.commit()


def _forderungen_verknuepfen(db: Session, vorgang: Mahnvorgang, posten: Mahnposten, ids: list[int]) -> None:
    eigene_ids = set(db.scalars(select(Forderung.id).where(
        Forderung.id.in_(ids), Forderung.mietvertrag_id == vorgang.mietvertrag_id,
        Forderung.typ.not_in(mietkonto.TITELFORDERUNGEN),
    ))) if ids else set()
    if eigene_ids != set(ids):
        raise HTTPException(422, "Verknüpfte Forderungen müssen zu diesem Mietvertrag gehören.")
    vorhanden = {f.forderung_id: f for f in posten.forderungen}
    for id in sorted(vorhanden.keys() - eigene_ids):
        protokollieren(db, vorhanden[id], "geloescht", "Forderungsverknüpfung entfernt.")
        posten.forderungen.remove(vorhanden[id])
    for id in sorted(eigene_ids - vorhanden.keys()):
        verknuepfung = MahnpostenForderung(posten_id=posten.id, forderung_id=id)
        posten.forderungen.append(verknuepfung)
        protokollieren(db, verknuepfung, "angelegt", "Forderung mit Hauptforderung verknüpft.")


@router.post(STUFE + "/folgestufe", dependencies=[nur_admin], response_model=MahnstufeAnsicht, status_code=201)
def folgestufe_anlegen(stufe_id: int, eingabe: FolgestufeEingabe, db: Session = Depends(get_db)):
    sqlite_schreibsperre(db)
    stufe = _laden(db, Mahnstufe, stufe_id, "Mahnstufe")
    vorgang = _mahnvorgang(db, stufe.vorgang_id, sperren=True)
    art = eingabe.art or {"mahnung": "mahnbescheid", "mahnbescheid": "vollstreckungsbescheid"}.get(stufe.art)
    if art is None:
        raise HTTPException(422, "Bitte die Art der Folgestufe auswählen.")
    if any(s.art == art and s.datum == eingabe.datum for s in vorgang.stufen):
        raise HTTPException(409, "Eine Stufe dieser Art und dieses Datums ist bereits erfasst.")
    vorschlag, tilgungen = mahnakte.folgeposten(db, vorgang, stufe, eingabe.datum)
    # Der Vorschlag enthält alle Zinsen bis zum Vortag, auch wenn sie bereits getilgt sind.
    daten = dict(vorgang_id=vorgang.id, art=art, datum=eingabe.datum, aus_vorstufe=True,
                 zinsen_berechnet_bis=eingabe.datum - TAG)
    if art == "vollstreckungsbescheid":
        bescheid = mahnakte.letzter_mahnbescheid(vorgang, eingabe.datum)
        if bescheid is not None:
            daten.update(gericht=bescheid.gericht, aktenzeichen=bescheid.aktenzeichen,
                         gericht_bundesland=bescheid.gericht_bundesland)
    neu = _anlegen(db, Mahnstufe, daten, "Folgestufe aus dem berichtigten Stand als Vorschlag angelegt.")
    for werte, ids in vorschlag:
        posten = _anlegen(db, Mahnposten, {**werte, "stufe_id": neu.id}, "Mahnposten aus der Vorstufe übernommen.")
        _forderungen_verknuepfen(db, vorgang, posten, ids)
    for (kosten_id, zahlung_id), betrag in tilgungen.items():
        _anlegen(db, MahnstufeVollstreckungstilgung,
                 dict(stufe_id=neu.id, kosten_id=kosten_id, zahlung_id=zahlung_id, betrag=betrag),
                 "Bereits angerechneten Vollstreckungskostenanteil für die Folgestufe übernommen.")
    vorgang.geaendert_am = jetzt()
    db.commit()
    return _stufe_lesen(neu)


@router.get(STUFE + "/posten", dependencies=[nur_admin], response_model=list[MahnpostenAnsicht])
def posten(stufe_id: int, db: Session = Depends(get_db)):
    return [_posten_lesen(p) for p in _laden(db, Mahnstufe, stufe_id, "Mahnstufe").posten]


@router.post(STUFE + "/posten", dependencies=[nur_admin], response_model=MahnpostenAnsicht, status_code=201)
def posten_anlegen(stufe_id: int, eingabe: MahnpostenEingabe, db: Session = Depends(get_db)):
    sqlite_schreibsperre(db)
    stufe = _laden(db, Mahnstufe, stufe_id, "Mahnstufe")
    vorgang = _mahnvorgang(db, stufe.vorgang_id, sperren=True)
    daten = {"stufe_id": stufe_id, **eingabe.model_dump(exclude={"forderung_ids"})}
    posten = _anlegen(db, Mahnposten, daten, "Mahnposten erfasst.")
    _forderungen_verknuepfen(db, vorgang, posten, eingabe.forderung_ids)
    vorgang.geaendert_am = jetzt()
    db.commit()
    return _posten_lesen(posten)


@router.get(POSTEN, dependencies=[nur_admin], response_model=MahnpostenAnsicht)
def posten_lesen(posten_id: int, db: Session = Depends(get_db)):
    return _posten_lesen(_laden(db, Mahnposten, posten_id, "Mahnposten"))


def _posten_und_vorgang_sperren(db: Session, posten_id: int) -> tuple[Mahnposten, Mahnvorgang]:
    sqlite_schreibsperre(db)
    vorgang_id = db.scalar(select(Mahnstufe.vorgang_id).join(Mahnposten).where(Mahnposten.id == posten_id))
    if vorgang_id is None:
        raise HTTPException(404, "Mahnposten nicht gefunden.")
    vorgang = _mahnvorgang(db, vorgang_id, sperren=True)
    posten = db.get(Mahnposten, posten_id, with_for_update=True)
    if posten is None:
        raise HTTPException(404, "Mahnposten nicht gefunden.")
    return posten, vorgang


@router.put(POSTEN, dependencies=[nur_admin], response_model=MahnpostenAnsicht)
def posten_aendern(posten_id: int, eingabe: MahnpostenEingabe, db: Session = Depends(get_db)):
    posten, vorgang = _posten_und_vorgang_sperren(db, posten_id)
    if posten.ausgabe_id is not None and eingabe.art not in ("kosten", "sonstiges"):
        raise HTTPException(409, "Bitte zuerst die verknüpfte Ausgabe trennen.")
    if posten.erstattet_betrag is not None:
        if eingabe.art not in ("kosten", "sonstiges"):
            raise HTTPException(409, "Bitte zuerst die Erstattung entfernen.")
        if eingabe.betrag < posten.erstattet_betrag:
            raise HTTPException(422, "Der Betrag darf die erfasste Erstattung nicht unterschreiten.")
    _aendern(db, posten, eingabe.model_dump(exclude={"forderung_ids"}), "Erfassung des Mahnpostens bearbeitet.")
    _forderungen_verknuepfen(db, vorgang, posten, eingabe.forderung_ids)
    vorgang.geaendert_am = jetzt()
    db.commit()
    return _posten_lesen(posten)


@router.post(POSTEN + "/ausgabe", dependencies=[nur_admin], response_model=MahnpostenAnsicht, status_code=201)
def posten_ausgabe_anlegen(posten_id: int, eingabe: MahnausgabeEingabe, db: Session = Depends(get_db)):
    posten, vorgang = _posten_und_vorgang_sperren(db, posten_id)
    if posten.art not in ("kosten", "sonstiges"):
        raise HTTPException(422, "Eigene Ausgaben können nur bei Kosten und sonstigen Posten erfasst werden.")
    stufe = _laden(db, Mahnstufe, posten.stufe_id, "Mahnstufe")
    dokument_id = eingabe.dokument_id if "dokument_id" in eingabe.model_fields_set else stufe.dokument_id
    _dokument_pruefen(db, vorgang, dokument_id)
    mahnausgaben.erfassen(db, vorgang, posten, eingabe, stufe.aktenzeichen, dokument_id)
    db.commit()
    return _posten_lesen(posten)


@router.post(POSTEN + "/ausgabe/verknuepfen", dependencies=[nur_admin], response_model=MahnpostenAnsicht)
def posten_ausgabe_verknuepfen(posten_id: int, eingabe: MahnausgabeVerknuepfung, db: Session = Depends(get_db)):
    posten, vorgang = _posten_und_vorgang_sperren(db, posten_id)
    if posten.art not in ("kosten", "sonstiges"):
        raise HTTPException(422, "Ausgaben können nur mit Kosten und sonstigen Posten verknüpft werden.")
    mahnausgaben.verknuepfen(db, vorgang, posten, eingabe.ausgabe_id)
    db.commit()
    return _posten_lesen(posten)


@router.post(POSTEN + "/gerichtskosten-berichtigen", dependencies=[nur_admin], response_model=MahnpostenAnsicht)
def posten_gerichtskosten_berichtigen(posten_id: int, db: Session = Depends(get_db)):
    posten, vorgang = _posten_und_vorgang_sperren(db, posten_id)
    stufe = _laden(db, Mahnstufe, posten.stufe_id, "Mahnstufe")
    vorschlag = mahnakte.gerichtskosten_vorschlag(vorgang, stufe)
    if vorschlag is None or vorschlag.posten_id != posten.id:
        raise HTTPException(422, "Für diesen Posten gibt es keinen eindeutigen Gebührenvorschlag.")
    daten = dict(berechtigt_betrag=vorschlag.betrag, berechtigt_begruendung=(
        f"Gerichtsgebühr aus berichtigtem Streitwert {mietkonto.fmt_euro(vorschlag.streitwert)}"
    ))
    _aendern(db, posten, daten, "Gebühr aus berichtigtem Streitwert übernommen.")
    vorgang.geaendert_am = jetzt()
    db.commit()
    return _posten_lesen(posten)


@router.put(POSTEN + "/erstattung", dependencies=[nur_admin], response_model=MahnpostenAnsicht)
def posten_erstattung(posten_id: int, eingabe: KostenerstattungEingabe, db: Session = Depends(get_db)):
    posten, vorgang = _posten_und_vorgang_sperren(db, posten_id)
    if posten.art not in ("kosten", "sonstiges"):
        raise HTTPException(422, "Erstattungen gibt es nur bei Kosten und sonstigen Posten.")
    stufe = _laden(db, Mahnstufe, posten.stufe_id, "Mahnstufe")
    mahnausgaben.erstattung_setzen(db, vorgang, posten, eingabe, stufe.aktenzeichen, stelle=stufe.gericht)
    vorgang.geaendert_am = jetzt()
    db.commit()
    return _posten_lesen(posten)


@router.delete(POSTEN + "/erstattung", dependencies=[nur_admin], status_code=204)
def posten_erstattung_entfernen(posten_id: int, db: Session = Depends(get_db)):
    posten, vorgang = _posten_und_vorgang_sperren(db, posten_id)
    mahnausgaben.erstattung_entfernen(db, posten)
    vorgang.geaendert_am = jetzt()
    db.commit()


@router.delete(POSTEN + "/ausgabe", dependencies=[nur_admin], status_code=204)
def posten_ausgabe_trennen(posten_id: int, db: Session = Depends(get_db)):
    posten, _ = _posten_und_vorgang_sperren(db, posten_id)
    mahnausgaben.trennen(db, posten)
    db.commit()


@router.post(POSTEN + "/berechtigt-aus-mietkonto", dependencies=[nur_admin], response_model=MahnpostenAnsicht)
def posten_aus_mietkonto(posten_id: int, db: Session = Depends(get_db)):
    posten, vorgang = _posten_und_vorgang_sperren(db, posten_id)
    daten = mahnakte.berechtigt_aus_mietkonto(db, vorgang, posten)
    _aendern(db, posten, daten, "Berechtigten Betrag aus dem Mietkonto übernommen.")
    vorgang.geaendert_am = jetzt()
    db.commit()
    return _posten_lesen(posten)


@router.delete(POSTEN, dependencies=[nur_admin], status_code=204)
def posten_loeschen(posten_id: int, db: Session = Depends(get_db)):
    posten, vorgang = _posten_und_vorgang_sperren(db, posten_id)
    _posten_loeschen(db, posten)
    vorgang.geaendert_am = jetzt()
    db.commit()


@router.get(VORGANG + "/zahlungen", dependencies=[nur_admin], response_model=list[MahnzahlungAnsicht])
def zahlungen(vorgang_id: int, db: Session = Depends(get_db)):
    vorgang = _mahnvorgang(db, vorgang_id)
    return [_zahlung_lesen(db, vorgang, z) for z in vorgang.zahlungen]


def _zahlung_pruefen(db: Session, vorgang: Mahnvorgang, eingabe: MahnzahlungEingabe,
                     mahnzahlung_id: int | None = None) -> None:
    if eingabe.posten_id is not None:
        ziel = db.scalar(select(Mahnstufe.vorgang_id).join(Mahnposten).where(Mahnposten.id == eingabe.posten_id))
        if ziel != vorgang.id:
            raise HTTPException(422, "Der gewählte Posten gehört nicht zu diesem Mahnvorgang.")
    if eingabe.zahlung_id is None:
        return
    zahlung = db.get(Zahlung, eingabe.zahlung_id)
    if zahlung is None:
        raise HTTPException(422, "Die verknüpfte Mietkonto-Zahlung wurde nicht gefunden.")
    mietkonto.zahlung_sperren(db, zahlung)
    if zahlung.mietvertrag_id != vorgang.mietvertrag_id and not any(
        z.forderung.mietvertrag_id == vorgang.mietvertrag_id for z in zahlung.zuordnungen
    ):
        raise HTTPException(422, "Die Zahlung ist diesem Mietkonto nicht zugeordnet.")
    if mahnakte.zahlungsanteile(db, zahlung.id, mahnzahlung_id) + eingabe.betrag > zahlung.betrag:
        raise HTTPException(422, "Die Mietkonto-Zahlung ist bereits ganz oder teilweise in Mahnvorgängen verbraucht. "
                            "Die erfassten Anteile dürfen ihren Gesamtbetrag nicht übersteigen.")


@router.post(VORGANG + "/zahlungen", dependencies=[nur_admin], response_model=MahnzahlungAnsicht, status_code=201)
def zahlung_anlegen(vorgang_id: int, eingabe: MahnzahlungEingabe, db: Session = Depends(get_db)):
    vorgang = _mahnvorgang(db, vorgang_id, sperren=True)
    _zahlung_pruefen(db, vorgang, eingabe)
    zahlung = _anlegen(db, Mahnzahlung, {"vorgang_id": vorgang_id, **eingabe.model_dump()}, "Mahnzahlung erfasst.")
    vorgang.geaendert_am = jetzt()
    db.commit()
    return zahlung


@router.post(VORGANG + "/mietzahlungen/{zahlung_id}/uebernehmen", dependencies=[nur_admin],
             response_model=MahnzahlungAnsicht, status_code=201)
def mietzahlung_uebernehmen(vorgang_id: int, zahlung_id: int, db: Session = Depends(get_db)):
    vorgang = _mahnvorgang(db, vorgang_id, sperren=True)
    quelle = _laden(db, Zahlung, zahlung_id, "Mietkonto-Zahlung")
    mietkonto.zahlung_sperren(db, quelle)
    if not mahnakte.fehlende_mietzahlungen(db, vorgang, zahlung_id):
        raise HTTPException(409, "Diese Mietkonto-Zahlung kann nicht als fehlende Zahlung übernommen werden.")
    zahlung = _anlegen(db, Mahnzahlung, dict(vorgang_id=vorgang.id, zahlung_id=quelle.id, datum=quelle.datum,
                                           betrag=quelle.betrag, anrechnung="gesetzlich"),
                        "Mietkonto-Zahlung in den Mahnvorgang übernommen.")
    vorgang.geaendert_am = jetzt()
    db.commit()
    return zahlung


@router.get(ZAHLUNG, dependencies=[nur_admin], response_model=MahnzahlungAnsicht)
def zahlung_lesen(mahnzahlung_id: int, db: Session = Depends(get_db)):
    z = _laden(db, Mahnzahlung, mahnzahlung_id, "Mahnzahlung")
    return _zahlung_lesen(db, _mahnvorgang(db, z.vorgang_id), z)


@router.put(ZAHLUNG, dependencies=[nur_admin], response_model=MahnzahlungAnsicht)
def zahlung_aendern(mahnzahlung_id: int, eingabe: MahnzahlungEingabe, db: Session = Depends(get_db)):
    sqlite_schreibsperre(db)
    zahlung = _laden(db, Mahnzahlung, mahnzahlung_id, "Mahnzahlung")
    vorgang = _mahnvorgang(db, zahlung.vorgang_id, sperren=True)
    db.refresh(zahlung)
    if any(getattr(zahlung, feld) != getattr(eingabe, feld) for feld in ("betrag", "datum", "zahlung_id", "anrechnung")) \
            and _einbehalt_von(db, zahlung) is not None:
        raise HTTPException(409, "Diese Zahlung steht für einen Einbehalt des Gerichtsvollziehers. "
                                 "Bitte den Einbehalt an den Vollstreckungskosten ändern.")
    if zahlung.gebucht_am and any(getattr(zahlung, feld) != getattr(eingabe, feld)
                                 for feld in ("betrag", "datum", "zahlung_id")):
        raise HTTPException(409, "Bitte die Titelbuchung rückgängig machen, bevor Betrag, Datum oder Zahlungsquelle geändert werden.")
    _zahlung_pruefen(db, vorgang, eingabe, mahnzahlung_id)
    _aendern(db, zahlung, eingabe.model_dump(), "Erfassung der Mahnzahlung bearbeitet.")
    vorgang.geaendert_am = jetzt()
    db.commit()
    return _zahlung_lesen(db, vorgang, zahlung)


@router.delete(ZAHLUNG, dependencies=[nur_admin], status_code=204)
def zahlung_loeschen(mahnzahlung_id: int, db: Session = Depends(get_db)):
    sqlite_schreibsperre(db)
    zahlung = _laden(db, Mahnzahlung, mahnzahlung_id, "Mahnzahlung")
    vorgang = _mahnvorgang(db, zahlung.vorgang_id, sperren=True)
    db.refresh(zahlung)
    if _einbehalt_von(db, zahlung) is not None:
        raise HTTPException(409, "Diese Zahlung steht für einen Einbehalt des Gerichtsvollziehers. "
                                 "Bitte den Einbehalt an den Vollstreckungskosten entfernen.")
    titelbuchung.rueckgaengig(db, zahlung)
    _loeschung_vortrag_protokollieren(db, MahnstufeVollstreckungstilgung.zahlung_id == zahlung.id)
    _rueckzahlungsanteile_vom_titel_trennen(db, zahlung.id)
    _loeschen(db, zahlung, "Erfasste Mahnzahlung gelöscht.")
    vorgang.geaendert_am = jetzt()
    db.commit()


def _einbehalt_von(db: Session, zahlung: Mahnzahlung) -> Vollstreckungskosten | None:
    return db.scalar(select(Vollstreckungskosten).filter_by(einbehalt_mahnzahlung_id=zahlung.id))


def _zahlung_und_vorgang_sperren(db: Session, mahnzahlung_id: int) -> tuple[Mahnzahlung, Mahnvorgang]:
    sqlite_schreibsperre(db)
    zahlung = _laden(db, Mahnzahlung, mahnzahlung_id, "Mahnzahlung")
    vorgang = _mahnvorgang(db, zahlung.vorgang_id, sperren=True)
    db.refresh(zahlung)
    return zahlung, vorgang


@router.post(ZAHLUNG + "/buchen", dependencies=[nur_admin], response_model=MahnzahlungAnsicht)
def zahlung_buchen(mahnzahlung_id: int, db: Session = Depends(get_db)):
    zahlung, vorgang = _zahlung_und_vorgang_sperren(db, mahnzahlung_id)
    titelbuchung.buchen(db, vorgang, zahlung)
    vorgang.geaendert_am = jetzt()
    db.commit()
    return _zahlung_lesen(db, vorgang, zahlung)


@router.delete(ZAHLUNG + "/buchen", dependencies=[nur_admin], status_code=204)
def buchung_rueckgaengig(mahnzahlung_id: int, db: Session = Depends(get_db)):
    zahlung, vorgang = _zahlung_und_vorgang_sperren(db, mahnzahlung_id)
    titelbuchung.rueckgaengig(db, zahlung)
    vorgang.geaendert_am = jetzt()
    db.commit()


@router.get(ZAHLUNG + "/aufrechnung-vorschlag", dependencies=[nur_admin], response_model=list[AufrechnungVorschlag])
def aufrechnung_vorschlag(mahnzahlung_id: int, erklaert_am: date, db: Session = Depends(get_db)):
    zahlung = _laden(db, Mahnzahlung, mahnzahlung_id, "Mahnzahlung")
    vorgang = _mahnvorgang(db, zahlung.vorgang_id)
    return titelbuchung.aufrechnung_vorschlag(db, vorgang, zahlung, erklaert_am)


@router.post(ZAHLUNG + "/aufrechnungen", dependencies=[nur_admin], response_model=MahnzahlungAnsicht, status_code=201)
def aufrechnung_erklaeren(mahnzahlung_id: int, eingabe: AufrechnungEingabe, db: Session = Depends(get_db)):
    zahlung, vorgang = _zahlung_und_vorgang_sperren(db, mahnzahlung_id)
    titelbuchung.aufrechnen(db, vorgang, zahlung, eingabe.erklaert_am, eingabe.positionen)
    vorgang.geaendert_am = jetzt()
    db.commit()
    return _zahlung_lesen(db, vorgang, zahlung)


@router.delete("/mahnwesen/aufrechnungen/{aufrechnung_id}", dependencies=[nur_admin], status_code=204)
def aufrechnung_entfernen(aufrechnung_id: int, db: Session = Depends(get_db)):
    a = _laden(db, MahnzahlungAufrechnung, aufrechnung_id, "Aufrechnung")
    zahlung, vorgang = _zahlung_und_vorgang_sperren(db, a.mahnzahlung_id)
    titelbuchung.aufrechnung_entfernen(db, vorgang, a)
    vorgang.geaendert_am = jetzt()
    db.commit()


@router.post(VORGANG + "/zahlungen/buchen", dependencies=[nur_admin], response_model=list[MahnzahlungAnsicht])
def alle_zahlungen_buchen(vorgang_id: int, db: Session = Depends(get_db)):
    vorgang = _mahnvorgang(db, vorgang_id, sperren=True)
    zahlungen = [z for z in vorgang.zahlungen if z.zahlung_id is not None]
    quellen = {z.zahlung_id: z.zahlung for z in zahlungen}
    for _, quelle in sorted(quellen.items()):
        mietkonto.zahlung_sperren(db, quelle)
    for z in zahlungen:
        if z.gebucht_am is None or titelbuchung.buchung_veraltet(db, vorgang, z):
            titelbuchung.buchen(db, vorgang, z)
    vorgang.geaendert_am = jetzt()
    db.commit()
    return [_zahlung_lesen(db, vorgang, z) for z in zahlungen]


@router.get(VORGANG + "/forderungsaufstellung", dependencies=[nur_admin], response_model=Aufstellung)
def forderungsaufstellung(vorgang_id: int, stichtag: date | None = None, db: Session = Depends(get_db)):
    return mahnakte.aufstellung(db, _mahnvorgang(db, vorgang_id), stichtag)


@router.get(VORGANG + "/forderungsaufstellung.pdf", dependencies=[nur_admin], response_class=Response,
            responses={200: {"content": {"application/pdf": {}}}})
def forderungsaufstellung_pdf(vorgang_id: int, stichtag: date | None = None,
                              variante: bericht.Variantenname = "berichtigt", db: Session = Depends(get_db)):
    vorgang = _mahnvorgang(db, vorgang_id)
    a = mahnakte.aufstellung(db, vorgang, stichtag)
    return _export(bericht.pdf_bytes(a, vorgang.bezeichnung, variante), "application/pdf", vorgang_id, a, "pdf")


@router.get(VORGANG + "/forderungsaufstellung.csv", dependencies=[nur_admin], response_class=Response,
            responses={200: {"content": {"text/csv": {}}}})
def forderungsaufstellung_csv(vorgang_id: int, stichtag: date | None = None,
                              variante: bericht.Variantenname = "berichtigt", db: Session = Depends(get_db)):
    vorgang = _mahnvorgang(db, vorgang_id)
    a = mahnakte.aufstellung(db, vorgang, stichtag)
    return _export(bericht.csv_bytes(a, vorgang.bezeichnung, variante), "text/csv", vorgang_id, a, "csv")


@router.get(VORGANG + "/mieterabrechnung/vorbelegung", dependencies=[nur_admin], response_model=MieterabrechnungVorbelegung)
def mieterabrechnung_vorbelegung(vorgang_id: int, stichtag: date, db: Session = Depends(get_db)):
    from app.api.betriebskosten import entwurf as bk_entwurf

    vorgang = _mahnvorgang(db, vorgang_id)
    daten = mieterabrechnung.berechnen(db, vorgang, stichtag)
    return MieterabrechnungVorbelegung(
        absender=bk_entwurf(vorgang.mietvertrag_id, db).absender,
        empfaengeranschrift=mieterabrechnung.anschrift(vorgang, stichtag),
        schlusstext=mieterabrechnung.schlusstext(daten),
    )


@router.post(VORGANG + "/mieterabrechnung.pdf", dependencies=[nur_admin], response_class=Response,
             responses={200: {"content": {"application/pdf": {}}}})
def mieterabrechnung_pdf(vorgang_id: int, eingabe: MieterabrechnungEingabe, db: Session = Depends(get_db)):
    vorgang = _mahnvorgang(db, vorgang_id)
    daten = mieterabrechnung.berechnen(db, vorgang, eingabe.stichtag)
    inhalt = mieterbrief.pdf_bytes(daten, absender=eingabe.absender, anschrift=eingabe.empfaengeranschrift,
                                   datum=zeitbasis.heute(), schlusstext=eingabe.schlusstext)
    dateiname = f"Abrechnung_Titel_{vorgang_id}_{eingabe.stichtag.isoformat()}.pdf"
    return Response(inhalt, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{dateiname}"',
                             "Cache-Control": "private, no-store"})


def _export(inhalt: bytes, typ: str, vorgang_id: int, a: Aufstellung, endung: str) -> Response:
    dateiname = f"Forderungsaufstellung_{vorgang_id}_{a.stichtag.isoformat()}.{endung}"
    return Response(inhalt, media_type=typ, headers={
        "Content-Disposition": f'attachment; filename="{dateiname}"',
        "Cache-Control": "private, no-store",
    })


def _massnahme_und_vorgang_sperren(db: Session, massnahme_id: int) -> tuple[Vollstreckungsmassnahme, Mahnvorgang]:
    sqlite_schreibsperre(db)
    vorgang_id = db.scalar(select(Vollstreckungsmassnahme.vorgang_id).where(Vollstreckungsmassnahme.id == massnahme_id))
    if vorgang_id is None:
        raise HTTPException(404, "Vollstreckungsmaßnahme nicht gefunden.")
    vorgang = _mahnvorgang(db, vorgang_id, sperren=True)
    return _laden(db, Vollstreckungsmassnahme, massnahme_id, "Vollstreckungsmaßnahme"), vorgang


def _kosten_und_vorgang_sperren(db: Session, kosten_id: int) -> tuple[Vollstreckungskosten, Vollstreckungsmassnahme, Mahnvorgang]:
    sqlite_schreibsperre(db)
    massnahme_id = db.scalar(select(Vollstreckungskosten.massnahme_id).where(Vollstreckungskosten.id == kosten_id))
    if massnahme_id is None:
        raise HTTPException(404, "Vollstreckungskosten nicht gefunden.")
    massnahme, vorgang = _massnahme_und_vorgang_sperren(db, massnahme_id)
    kosten = db.get(Vollstreckungskosten, kosten_id, with_for_update=True)
    if kosten is None:
        raise HTTPException(404, "Vollstreckungskosten nicht gefunden.")
    return kosten, massnahme, vorgang


def _einbehalte_entfernen(db: Session, vorgang: Mahnvorgang, massnahmen: list[Vollstreckungsmassnahme]) -> None:
    for massnahme in massnahmen:
        for kosten in massnahme.kosten:
            if kosten.einbehalt_mahnzahlung_id is not None:
                einbehalt.entfernen(db, vorgang, kosten)
    db.expire(vorgang, ["zahlungen"])


def _massnahme_loeschen(db: Session, massnahme: Vollstreckungsmassnahme) -> None:
    for kosten in massnahme.kosten:
        _loeschung_vortrag_protokollieren(db, MahnstufeVollstreckungstilgung.kosten_id == kosten.id)
        _loeschen(db, kosten, "Vollstreckungskosten mit ihrer Maßnahme gelöscht.")
    _loeschen(db, massnahme, "Vollstreckungsmaßnahme gelöscht.")


@router.get(VORGANG + "/vollstreckung", dependencies=[nur_admin], response_model=list[VollstreckungsmassnahmeAnsicht])
def vollstreckungsmassnahmen(vorgang_id: int, db: Session = Depends(get_db)):
    return [_massnahme_lesen(m) for m in _mahnvorgang(db, vorgang_id).vollstreckungsmassnahmen]


@router.post(VORGANG + "/vollstreckung", dependencies=[nur_admin], response_model=VollstreckungsmassnahmeAnsicht, status_code=201)
def vollstreckungsmassnahme_anlegen(vorgang_id: int, eingabe: VollstreckungsmassnahmeEingabe, db: Session = Depends(get_db)):
    vorgang = _mahnvorgang(db, vorgang_id, sperren=True)
    _dokument_pruefen(db, vorgang, eingabe.dokument_id)
    massnahme = _anlegen(db, Vollstreckungsmassnahme, {"vorgang_id": vorgang.id, **eingabe.model_dump()},
                        "Vollstreckungsmaßnahme erfasst.")
    vorgang.geaendert_am = jetzt()
    db.commit()
    return _massnahme_lesen(massnahme)


@router.get(MASSNAHME, dependencies=[nur_admin], response_model=VollstreckungsmassnahmeAnsicht)
def vollstreckungsmassnahme_lesen(massnahme_id: int, db: Session = Depends(get_db)):
    return _massnahme_lesen(_laden(db, Vollstreckungsmassnahme, massnahme_id, "Vollstreckungsmaßnahme"))


@router.put(MASSNAHME, dependencies=[nur_admin], response_model=VollstreckungsmassnahmeAnsicht)
def vollstreckungsmassnahme_aendern(massnahme_id: int, eingabe: VollstreckungsmassnahmeEingabe, db: Session = Depends(get_db)):
    massnahme, vorgang = _massnahme_und_vorgang_sperren(db, massnahme_id)
    _dokument_pruefen(db, vorgang, eingabe.dokument_id)
    _aendern(db, massnahme, eingabe.model_dump(), "Vollstreckungsmaßnahme bearbeitet.")
    vorgang.geaendert_am = jetzt()
    db.commit()
    return _massnahme_lesen(massnahme)


@router.delete(MASSNAHME, dependencies=[nur_admin], status_code=204)
def vollstreckungsmassnahme_loeschen(massnahme_id: int, db: Session = Depends(get_db)):
    massnahme, vorgang = _massnahme_und_vorgang_sperren(db, massnahme_id)
    _einbehalte_entfernen(db, vorgang, [massnahme])
    _massnahme_loeschen(db, massnahme)
    vorgang.geaendert_am = jetzt()
    db.commit()


@router.get(MASSNAHME + "/kosten", dependencies=[nur_admin], response_model=list[VollstreckungskostenAnsicht])
def vollstreckungskosten_liste(massnahme_id: int, db: Session = Depends(get_db)):
    massnahme = _laden(db, Vollstreckungsmassnahme, massnahme_id, "Vollstreckungsmaßnahme")
    return [_kosten_lesen(k) for k in massnahme.kosten]


@router.post(MASSNAHME + "/kosten", dependencies=[nur_admin], response_model=VollstreckungskostenAnsicht, status_code=201)
def vollstreckungskosten_anlegen(massnahme_id: int, eingabe: VollstreckungskostenEingabe, db: Session = Depends(get_db)):
    massnahme, vorgang = _massnahme_und_vorgang_sperren(db, massnahme_id)
    kosten = _anlegen(db, Vollstreckungskosten, {"massnahme_id": massnahme.id, **eingabe.model_dump()},
                     "Vollstreckungskosten erfasst.")
    vorgang.geaendert_am = jetzt()
    db.commit()
    return _kosten_lesen(kosten)


@router.get(VOLLSTRECKUNGSKOSTEN, dependencies=[nur_admin], response_model=VollstreckungskostenAnsicht)
def vollstreckungskosten_lesen(kosten_id: int, db: Session = Depends(get_db)):
    return _kosten_lesen(_laden(db, Vollstreckungskosten, kosten_id, "Vollstreckungskosten"))


@router.put(VOLLSTRECKUNGSKOSTEN, dependencies=[nur_admin], response_model=VollstreckungskostenAnsicht)
def vollstreckungskosten_aendern(kosten_id: int, eingabe: VollstreckungskostenEingabe, db: Session = Depends(get_db)):
    kosten, _, vorgang = _kosten_und_vorgang_sperren(db, kosten_id)
    if kosten.erstattet_betrag is not None and (eingabe.betrag < kosten.erstattet_betrag
                                                or eingabe.entstanden_am > kosten.erstattet_am):
        raise HTTPException(422, "Betrag und Entstehungstag müssen zur erfassten Erstattung passen.")
    einbehalt.sperren(kosten, eingabe.betrag, eingabe.entstanden_am)
    _aendern(db, kosten, eingabe.model_dump(), "Vollstreckungskosten bearbeitet.")
    vorgang.geaendert_am = jetzt()
    db.commit()
    return _kosten_lesen(kosten)


@router.delete(VOLLSTRECKUNGSKOSTEN, dependencies=[nur_admin], status_code=204)
def vollstreckungskosten_loeschen(kosten_id: int, db: Session = Depends(get_db)):
    kosten, _, vorgang = _kosten_und_vorgang_sperren(db, kosten_id)
    einbehalt.sperren(kosten)
    _loeschung_vortrag_protokollieren(db, MahnstufeVollstreckungstilgung.kosten_id == kosten.id)
    _loeschen(db, kosten, "Vollstreckungskosten gelöscht.")
    vorgang.geaendert_am = jetzt()
    db.commit()


@router.post(VOLLSTRECKUNGSKOSTEN + "/ausgabe", dependencies=[nur_admin],
             response_model=VollstreckungskostenAnsicht, status_code=201)
def vollstreckungskosten_ausgabe_anlegen(kosten_id: int, eingabe: MahnausgabeEingabe, db: Session = Depends(get_db)):
    kosten, massnahme, vorgang = _kosten_und_vorgang_sperren(db, kosten_id)
    dokument_id = eingabe.dokument_id if "dokument_id" in eingabe.model_fields_set else massnahme.dokument_id
    _dokument_pruefen(db, vorgang, dokument_id)
    mahnausgaben.erfassen(db, vorgang, kosten, eingabe, massnahme.aktenzeichen, dokument_id,
                        belegdatum=kosten.entstanden_am, stelle=massnahme.stelle)
    db.commit()
    return _kosten_lesen(kosten)


@router.post(VOLLSTRECKUNGSKOSTEN + "/ausgabe/verknuepfen", dependencies=[nur_admin],
             response_model=VollstreckungskostenAnsicht)
def vollstreckungskosten_ausgabe_verknuepfen(
    kosten_id: int, eingabe: MahnausgabeVerknuepfung, db: Session = Depends(get_db),
):
    kosten, _, vorgang = _kosten_und_vorgang_sperren(db, kosten_id)
    mahnausgaben.verknuepfen(db, vorgang, kosten, eingabe.ausgabe_id)
    db.commit()
    return _kosten_lesen(kosten)


@router.delete(VOLLSTRECKUNGSKOSTEN + "/ausgabe", dependencies=[nur_admin], status_code=204)
def vollstreckungskosten_ausgabe_trennen(kosten_id: int, db: Session = Depends(get_db)):
    kosten, _, _ = _kosten_und_vorgang_sperren(db, kosten_id)
    mahnausgaben.trennen(db, kosten)
    db.commit()


@router.put(VOLLSTRECKUNGSKOSTEN + "/erstattung", dependencies=[nur_admin], response_model=VollstreckungskostenAnsicht)
def vollstreckungskosten_erstattung(kosten_id: int, eingabe: KostenerstattungEingabe, db: Session = Depends(get_db)):
    kosten, massnahme, vorgang = _kosten_und_vorgang_sperren(db, kosten_id)
    mahnausgaben.erstattung_setzen(db, vorgang, kosten, eingabe, massnahme.aktenzeichen, stelle=massnahme.stelle)
    vorgang.geaendert_am = jetzt()
    db.commit()
    return _kosten_lesen(kosten)


@router.delete(VOLLSTRECKUNGSKOSTEN + "/erstattung", dependencies=[nur_admin], status_code=204)
def vollstreckungskosten_erstattung_entfernen(kosten_id: int, db: Session = Depends(get_db)):
    kosten, _, vorgang = _kosten_und_vorgang_sperren(db, kosten_id)
    mahnausgaben.erstattung_entfernen(db, kosten)
    vorgang.geaendert_am = jetzt()
    db.commit()


@router.post(VOLLSTRECKUNGSKOSTEN + "/einbehalt", dependencies=[nur_admin],
             response_model=VollstreckungskostenAnsicht, status_code=201)
def vollstreckungskosten_einbehalt(kosten_id: int, eingabe: EinbehaltEingabe, db: Session = Depends(get_db)):
    kosten, massnahme, vorgang = _kosten_und_vorgang_sperren(db, kosten_id)
    einbehalt.erfassen(db, vorgang, massnahme, kosten, eingabe)
    db.commit()
    return _kosten_lesen(kosten)


@router.delete(VOLLSTRECKUNGSKOSTEN + "/einbehalt", dependencies=[nur_admin], status_code=204)
def vollstreckungskosten_einbehalt_entfernen(kosten_id: int, db: Session = Depends(get_db)):
    kosten, _, vorgang = _kosten_und_vorgang_sperren(db, kosten_id)
    einbehalt.entfernen(db, vorgang, kosten)
    db.commit()
