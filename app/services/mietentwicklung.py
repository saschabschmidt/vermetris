"""Vertragliche Monatsmiete (Stichtag Monatsende), keine Zahlungs- oder Marktmiete."""
from calendar import monthrange
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.geld import auf_cent
from app.models import Einheit, Erwerb, Mietvertrag, mietvertrag_einheiten
from app.models_extensions import Indexanpassung, Mietkondition, Verbraucherpreisindex
from app.services import vertragsparteien
from app.services.analytics import _monate, anzahl_monate
from app.services.indexmiete import bezug_auf_basis


def _wert(betrag):
    return float(auf_cent(betrag)) if betrag is not None else None


def _prozent(neu, alt, faktor=100):
    return Decimal(neu) / Decimal(alt) * faktor if neu is not None and alt is not None and alt > 0 else None


def mietentwicklung(db: Session, von: date, bis: date, immobilie_id=None, einheit_id=None):
    monate = _monate(bis, anzahl_monate(von, bis))
    q = db.query(Einheit)
    if immobilie_id is not None:
        q = q.filter(Einheit.immobilie_id == immobilie_id)
    if einheit_id is not None:
        q = q.filter(Einheit.id == einheit_id)
    einheiten = q.order_by(Einheit.id).all()
    ids = [e.id for e in einheiten]
    vertraege = defaultdict(list)
    for v in db.query(Mietvertrag).filter(Mietvertrag.einheit_id.in_(ids)).order_by(Mietvertrag.startdatum, Mietvertrag.id):
        vertraege[v.einheit_id].append(v)
    # Verträge über mehrere Einheiten: Kaltmiete gilt für alle Einheiten des Vertrags, eine Aufteilung gibt es nicht.
    weitere = defaultdict(list)  # Einheit -> Verträge, in denen sie weitere Einheit ist
    mehrfach = set()
    for vid, eid in db.query(mietvertrag_einheiten.c.mietvertrag_id, mietvertrag_einheiten.c.einheit_id):
        mehrfach.add(vid)
        if eid in ids:
            weitere[eid].append(vid)
    weitere_vertraege = {v.id: v for v in db.query(Mietvertrag).filter(
        Mietvertrag.id.in_(sorted({vid for vs in weitere.values() for vid in vs})))}
    erwerb_ab = {}
    for e in einheiten:
        if e.erwerb_id is not None:
            erw = db.get(Erwerb, e.erwerb_id)
            if erw is not None:
                erwerb_ab[e.id] = erw.mieten_ab or erw.datum
    vids = [v.id for vs in vertraege.values() for v in vs]
    konditionen = defaultdict(list)
    for k in db.query(Mietkondition).filter(Mietkondition.mietvertrag_id.in_(vids)).order_by(Mietkondition.gueltig_ab, Mietkondition.id):
        konditionen[k.mietvertrag_id].append(k)
    indexanpassungen = {
        (a.mietvertrag_id, a.wirksam_ab): a
        for a in db.query(Indexanpassung).filter(Indexanpassung.mietvertrag_id.in_(vids))
    }
    vpi = defaultdict(dict)
    for x in db.query(Verbraucherpreisindex).filter(Verbraucherpreisindex.monat <= bis):
        if x.wert > 0:
            vpi[x.monat][x.basisjahr] = Decimal(x.wert)

    hinweise = {
        "Monatsstand am Monatsende; keine anteilige Miete für Teilmonate. Stellplatzmiete und Nebenkosten sind nicht enthalten.",
        "Flächen entsprechen dem heutigen Datenstand. Künftige Monate zeigen erfasste Konditionen, keine Prognose des VPI.",
        "Portfolio: Summe Kaltmiete / Summe positiver Flächen der berücksichtigten vermieteten Einheiten; wechselnde Zusammensetzung möglich.",
        "Portfolio mit Inflation: Ausgangsmiete jedes Vertrags, seit Vertragsbeginn mit dem VPI fortgeschrieben, für dieselben "
        "Einheiten und Flächen. Ein neuer Vertrag beginnt wieder bei seiner Ausgangsmiete.",
    }
    umbasierungen = {}

    def vpi_index(start, monat):
        basis = vpi.get(start, {})
        aktuell = vpi.get(monat, {})
        if not basis or not aktuell:
            return None
        gemeinsam = set(basis) & set(aktuell)
        # Gleiche Basis in beiden Monaten: direkt rechnen (keine Umrechnung, keine künstlichen Sprünge);
        # sonst den Ausgangsmonat auf die Basis des Vergleichsmonats umrechnen.
        alt_jahr, neu_jahr = (max(gemeinsam), max(gemeinsam)) if gemeinsam else (max(basis), max(aktuell))
        schluessel = (start, alt_jahr, neu_jahr)
        if schluessel not in umbasierungen:
            umbasierungen[schluessel] = bezug_auf_basis(db, start, basis[alt_jahr], alt_jahr, neu_jahr)[0]
        return _prozent(aktuell[neu_jahr], umbasierungen[schluessel])

    def kondition(v, tag):
        return next((k for k in reversed(konditionen[v.id])
                     if k.gueltig_ab <= tag and (k.gueltig_bis is None or k.gueltig_bis >= tag)), None)

    def aktiv(vs, tag):
        return [v for v in vs if v.startdatum <= tag and (v.enddatum is None or v.enddatum >= tag)]

    portfolio = {m: [Decimal(0), Decimal(0), 0] for m in monate}
    # Summe der mit dem VPI fortgeschriebenen Ausgangsmieten; None, sobald sie für eine Einheit des Monats unbekannt ist.
    # Ein Teilbetrag wäre mit der Miete aller Einheiten nicht vergleichbar.
    portfolio_inflation: dict[date, Decimal | None] = {m: Decimal(0) for m in monate}
    vpi_beginn_fehlt: set[date] = set()
    reihen = []
    for e in einheiten:
        flaeche = Decimal(str(e.flaeche)) if e.flaeche is not None and e.flaeche > 0 else None
        if flaeche is None:
            hinweise.add("Einheiten ohne positive Fläche: €/m² fehlt; nicht im Portfolio-Mittel enthalten.")
        vs = vertraege[e.id]
        punkte = []
        for m in monate:
            tag = m.replace(day=monthrange(m.year, m.month)[1])
            punkt = dict(monat=m, kaltmiete=None, eur_je_qm=None, vertrag_id=None, mietart=None,
                         ereignis=None, aenderung_prozent=None, miete_index=None, vpi_index=None)
            punkte.append(punkt)
            aktive = aktiv(vs, tag)
            if len(aktive) != 1:
                if aktive:
                    hinweise.add("Überschneidende Verträge: betroffene Monatswerte bleiben leer.")
                else:
                    mit = aktiv([weitere_vertraege[vid] for vid in weitere[e.id] if vid in weitere_vertraege], tag)
                    if len(mit) == 1:
                        # Vermietet als weitere Einheit eines Vertrags: kein Leerstand, aber keine eigene Miete.
                        punkt.update(vertrag_id=mit[0].id, mietart=mit[0].mietart)
                        hinweise.add("Einheiten, die als weitere Einheit eines Vertrags vermietet sind (z. B. Stellplatz zur "
                                     "Wohnung): kein Leerstand, die Miete steht bei der Haupteinheit des Vertrags.")
                continue
            v = aktive[0]
            k = kondition(v, tag)
            punkt.update(vertrag_id=v.id, mietart=v.mietart)
            mehrere = v.id in mehrfach
            # Bezug für den Mietindex: Kondition zum Vertragsbeginn, sonst die erste erfasste Kondition.
            basis_k = kondition(v, v.startdatum)
            if basis_k is None and konditionen[v.id]:
                basis_k = konditionen[v.id][0]
                hinweise.add("Ohne Kondition zum Vertragsbeginn beziehen sich Miet- und VPI-Index auf die erste erfasste "
                             "Kondition des Vertrags.")
            basis_monat = max(v.startdatum, basis_k.gueltig_ab).replace(day=1) if basis_k else v.startdatum.replace(day=1)
            inflation = vpi_index(basis_monat, m) if m >= basis_monat else None
            if k is None or k.kaltmiete is None:
                hinweise.add("Fehlende Kaltmietkonditionen: betroffene Monatswerte bleiben leer.")
            else:
                kalt = Decimal(k.kaltmiete)
                punkt.update(kaltmiete=_wert(kalt), eur_je_qm=_wert(kalt / flaeche) if flaeche and not mehrere else None)
                if mehrere:
                    hinweise.add("Verträge über mehrere Einheiten: Kaltmiete betrifft alle Einheiten des Vertrags; €/m² und "
                                 "Portfolio-Mittel ohne diese Verträge (keine Aufteilung).")
                ab = erwerb_ab.get(e.id)
                if flaeche and not mehrere and (ab is None or tag >= ab):
                    p = portfolio[m]
                    p[0] += kalt
                    p[1] += flaeche
                    p[2] += 1
                    bisher = portfolio_inflation[m]
                    if inflation is None or basis_k is None or basis_k.kaltmiete is None:
                        portfolio_inflation[m] = None
                        if not vpi.get(basis_monat):
                            vpi_beginn_fehlt.add(basis_monat)
                    elif bisher is not None:
                        portfolio_inflation[m] = bisher + Decimal(basis_k.kaltmiete) * inflation / 100
                elif ab is not None and tag < ab:
                    hinweise.add("Monate vor dem Erwerb (Mieten ab bzw. Übergang) zeigen die Vertragsmiete der Einheit, "
                                 "zählen aber nicht zum Portfolio.")
                if basis_k is not None:
                    punkt["miete_index"] = _wert(_prozent(kalt, basis_k.kaltmiete))
                if punkt["miete_index"] is None:
                    hinweise.add("Fehlende oder nullwertige Ausgangsmiete: Mietindex nicht berechenbar.")
            punkt["vpi_index"] = _wert(inflation)
            if punkt["vpi_index"] is None:
                hinweise.add("VPI fehlt für einen Vertragsbeginn oder Vergleichsmonat auf passender Basis: Lücke im VPI-Verlauf.")
            if v.startdatum.replace(day=1) == m:
                fruehere = [a for a in vs if a.startdatum < v.startdatum]
                vorher = fruehere[-1] if fruehere else None
                # mieterwechsel, wenn die Menge der Mieter-IDs am Beginn des neuen Vertrags
                # von der Menge am Ende des Vorgängervertrags abweicht, sonst neuvertrag
                if vorher is None:
                    punkt["ereignis"] = "neuvertrag"
                else:
                    ende_vorher = vorher.enddatum or (v.startdatum - timedelta(days=1))
                    alt_ids = {p.mieter_id for p in vertragsparteien.parteien_am(vorher, ende_vorher)}
                    neu_ids = {p.mieter_id for p in vertragsparteien.parteien_am(v, v.startdatum)}
                    punkt["ereignis"] = "neuvertrag" if alt_ids == neu_ids else "mieterwechsel"
            elif k is not None and k.gueltig_ab.replace(day=1) == m:
                a = indexanpassungen.get((v.id, k.gueltig_ab))
                if (
                    a is not None and (a.kondition_id is None or a.kondition_id == k.id)
                    and (not a.historisch or (a.kondition_id == k.id and a.miete_neu == k.kaltmiete))
                ):
                    punkt["ereignis"] = "indexanpassung"
                    alt = _prozent(a.miete_neu, a.miete_alt)
                else:
                    vorgaenger = [x for x in konditionen[v.id] if x.gueltig_ab < k.gueltig_ab]
                    vorher = vorgaenger[-1] if vorgaenger else None
                    alt = _prozent(k.kaltmiete, vorher.kaltmiete) if vorher else None
                    if vorher and k.kaltmiete is not None and vorher.kaltmiete is not None and k.kaltmiete != vorher.kaltmiete:
                        # Ohne erfasste Indexanpassung ist eine Änderung kein Indexsprung, sondern manuell (z. B. § 558 BGB).
                        punkt["ereignis"] = "staffel" if v.mietart == "staffel" else "aenderung"
                if punkt["ereignis"] and alt is not None:
                    punkt["aenderung_prozent"] = _wert(alt - 100)
        reihen.append(dict(einheit_id=e.id, immobilie_id=e.immobilie_id, immobilie=(e.immobilie.name or "") if e.immobilie else "",
                           bezeichnung=e.bezeichnung or e.typ, flaeche=float(flaeche) if flaeche else None,
                           punkte=punkte))
    if vpi_beginn_fehlt:
        hinweise.add("Portfolio mit Inflation: Für diese Monate eines Vertragsbeginns fehlt der VPI, betroffene Portfolio-Monate "
                     f"bleiben leer: {', '.join(f'{m:%m/%Y}' for m in sorted(vpi_beginn_fehlt))}. Nachtragen unter Einstellungen → "
                     "Verbraucherpreisindex.")

    def je_qm(summe, m):
        flaeche = portfolio[m][1]
        return _wert(summe / flaeche) if flaeche and summe is not None else None

    return dict(definition_version="mietentwicklung-v1", von=von, bis=bis, einheiten=reihen,
                portfolio=[dict(monat=m, eur_je_qm=je_qm(p[0], m), eur_je_qm_inflation=je_qm(portfolio_inflation[m], m),
                                anzahl_einheiten=p[2]) for m, p in portfolio.items()],
                hinweise=sorted(hinweise))
