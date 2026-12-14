"""Dokumentenfreigaben für vollständig abgedeckte Einheiten und Zeiträume."""

from datetime import date
from hashlib import sha256

from fastapi import HTTPException
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app import zeitbasis
from app import security
from app.models import AusgabeGruppe, Mietvertrag, mietvertrag_einheiten
from app.models_auth import DokumentFreigabe, DokumentFreigabeEinheit
from app.models_extensions import Dokument
from app.services import dokumente
from app.services.audit import sicherheit_protokollieren
from app.zugriff_zeit import eigene_einheitsfenster, eigene_objektfenster, fenster_umfasst


def sichtbare_dokumente(db: Session, benutzer_id: int | None):
    q = db.query(Dokument).filter(Dokument.geloescht_am.is_(None))
    if benutzer_id is None:
        return q

    freigabe, einheit = DokumentFreigabe, DokumentFreigabeEinheit
    fenster = eigene_einheitsfenster(db, benutzer_id)
    snapshot = (select(1).where(einheit.freigabe_id == freigabe.id).correlate(freigabe))
    ausserhalb = snapshot.where(
        ~fenster_umfasst(fenster, einheit.einheit_id, freigabe.von, freigabe.bis),
    ).exists()
    haupteinheit = select(1).where(
        Mietvertrag.id == freigabe.objekt_id,
        snapshot.where(einheit.einheit_id == Mietvertrag.einheit_id).correlate(freigabe, Mietvertrag).exists(),
    ).correlate(freigabe).exists()
    zusatzeinheiten = mietvertrag_einheiten.c
    neue_einheit = select(1).where(
        zusatzeinheiten.mietvertrag_id == freigabe.objekt_id,
        ~snapshot.where(einheit.einheit_id == zusatzeinheiten.einheit_id)
        .correlate(freigabe, mietvertrag_einheiten).exists(),
    ).correlate(freigabe).exists()
    objektfenster = eigene_objektfenster(db, benutzer_id)
    objekt_umfasst = (
        select(1).where(
            objektfenster.c.immobilie_id == freigabe.objekt_id,
            objektfenster.c.von <= freigabe.von, objektfenster.c.bis == zeitbasis.heute(),
        ).correlate(freigabe).exists()
    )
    passender_bezug = or_(
        and_(freigabe.objekt_typ == "immobilie", ~snapshot.exists(), objekt_umfasst),
        and_(freigabe.objekt_typ == "einheit", snapshot.where(einheit.einheit_id == Dokument.objekt_id)
             .correlate(freigabe, Dokument).exists()),
        and_(freigabe.objekt_typ == "mietvertrag", haupteinheit, ~neue_einheit),
    )
    sichtbar = select(1).where(
        freigabe.dokument_id == Dokument.id,
        freigabe.widerrufen_am.is_(None),
        freigabe.nur_aenderung.is_(False),
        Dokument.objekt_typ == freigabe.objekt_typ, Dokument.objekt_id == freigabe.objekt_id,
        Dokument.sha256 == freigabe.sha256, Dokument.mime_typ.in_(dokumente.DATEITYPEN),
        Dokument.kategorie.in_(dokumente.KATEGORIEN),
        Dokument.dokument_datum.between(freigabe.von, freigabe.bis),
        passender_bezug, ~ausserhalb,
    ).correlate(Dokument).exists()
    gruppenbeleg = select(1).where(AusgabeGruppe.dokument_id == Dokument.id).correlate(Dokument).exists()
    return q.filter(sichtbar, ~gruppenbeleg)


def dokument_bytes(dok: Dokument) -> bytes:
    """Prüft genau die Bytes, die anschließend heruntergeladen oder gerendert werden."""
    try:
        with dokumente.datei_pfad(dok).open("rb") as datei:
            inhalt = datei.read(dokumente.MAX_DOCUMENT_BYTES + 1)
    except (OSError, HTTPException):
        raise HTTPException(404, "Dokument nicht gefunden.") from None
    typ = dokumente.DATEITYPEN.get(dok.mime_typ)
    if typ is None or not inhalt.startswith(typ[0]) or len(inhalt) > dokumente.MAX_DOCUMENT_BYTES:
        raise HTTPException(404, "Dokument nicht gefunden.")
    if sha256(inhalt).hexdigest() != dok.sha256:
        raise HTTPException(404, "Dokument nicht gefunden.")
    return inhalt


def freigeben(
    db: Session, dok: Dokument, *, von: date, bis: date, grundlage: str,
    weitere_einheiten: set[int], objektweiter_inhalt_geprueft: bool, akteur: int,
) -> DokumentFreigabe:
    if dok.dokument_datum is None or not von <= dok.dokument_datum <= bis <= zeitbasis.heute():
        raise HTTPException(422, "Dokumentdatum und belegter Inhaltszeitraum müssen übereinstimmen.")
    if dok.kategorie not in dokumente.KATEGORIEN:
        raise HTTPException(422, "Das Dokument benötigt eine zulässige Kategorie.")
    if dok.objekt_typ == "immobilie":
        if dok.kategorie in {"mietvertrag", "nachtrag", "mieterhoehung", "kuendigung", "betriebskosten"}:
            raise HTTPException(422, "Diese Dokumentkategorie braucht einen direkten Einheits- oder Mietvertragsbezug.")
        if not objektweiter_inhalt_geprueft or weitere_einheiten:
            raise HTTPException(422, "Objektweite Freigaben benötigen die Prüfung auf objektweit freigabefähigen Inhalt.")
        dokumente.ziel_oder_404(db, "immobilie", dok.objekt_id)
        einheiten = set()
    elif dok.objekt_typ == "einheit":
        einheiten = {dok.objekt_id}
        dokumente.ziel_oder_404(db, "einheit", dok.objekt_id)
    elif dok.objekt_typ == "mietvertrag":
        vertrag = db.get(Mietvertrag, dok.objekt_id)
        if vertrag is None:
            raise HTTPException(422, "Der zugeordnete Mietvertrag fehlt.")
        einheiten = {vertrag.einheit_id, *vertrag.weitere_einheit_ids}
    else:
        raise HTTPException(422, "Das Dokument braucht einen Objekt-, Einheits- oder Mietvertragsbezug.")
    from app.services.betriebskosten import beleg_fassungen

    db.query(Dokument.id).filter_by(id=dok.id).with_for_update().scalar()
    if db.scalar(select(AusgabeGruppe.id).where(AusgabeGruppe.dokument_id == dok.id).limit(1)) is not None:
        raise HTTPException(409, "Ein gemeinsamer Gruppenbeleg kann personenbezogene Daten anderer Einheiten enthalten.")

    for fassung in beleg_fassungen(db, dok.id):
        if fassung.uebernommen_am is None or not von <= fassung.nutzung_von <= fassung.nutzung_bis <= bis:
            raise HTTPException(422, "Die Freigabe muss alle erfassten Nutzungszeiträume des Abrechnungsbelegs umfassen. Entwürfe zuerst übernehmen.")
        einheiten.update(fassung.einheiten_ids)
    for einheit_id in weitere_einheiten - einheiten:
        dokumente.ziel_oder_404(db, "einheit", einheit_id)
    dokument_bytes(dok)
    widerrufen(db, dok.id, akteur, nur_allgemeine=True)
    freigabe = DokumentFreigabe(
        dokument_id=dok.id, sha256=dok.sha256, objekt_typ=dok.objekt_typ, objekt_id=dok.objekt_id,
        von=von, bis=bis, grundlage=grundlage, erteilt_von=akteur, erstellt_am=security.utc_now(),
    )
    db.add(freigabe)
    db.flush()
    db.add_all(DokumentFreigabeEinheit(freigabe_id=freigabe.id, einheit_id=e)
               for e in sorted(einheiten | weitere_einheiten))
    sicherheit_protokollieren(db, "dokument_freigegeben", ziel=dok.id, akteur=akteur)
    return freigabe


def widerrufen(db: Session, dokument_id: int, akteur: int | None, *, nur_allgemeine: bool = False) -> None:
    q = select(DokumentFreigabe).where(
        DokumentFreigabe.dokument_id == dokument_id, DokumentFreigabe.widerrufen_am.is_(None),
    )
    if nur_allgemeine:
        q = q.where(DokumentFreigabe.nur_aenderung.is_(False))
    for freigabe in db.scalars(q):
        freigabe.widerrufen_am = security.utc_now()
        sicherheit_protokollieren(db, "dokumentfreigabe_widerrufen", ziel=dokument_id, akteur=akteur)
