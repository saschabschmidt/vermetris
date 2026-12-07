"""Datensätze je Kreisjahr, inklusive inaktiver Zeilen."""
from __future__ import annotations

import json

from app.models import Einheit
from app.models_q5 import (
    SteuerAbschnittsbestaetigung,
    SteuerAfAAbgang,
    SteuerAfATranche,
    SteuerErhaltungsereignis,
    SteuerErhaltungsverteilung,
    SteuerJahreskorrektur,
    SteuerJahrespool,
    SteuerJahrespoolquote,
    SteuerKorrekturbezug,
    SteuerKreisEinheit,
    SteuerPostenzurechnung,
    SteuerSonderposten,
    SteuerSonderzuordnung,
)

from . import quellen as _quellen_mod


def erweiterungsdaten(db, kreis, jahr, links):
    """Auch inaktive Datensätze in den Fingerabdruck einschließen."""
    objekte = {db.get(Einheit, l.einheit_id).immobilie_id for l in links}
    historisch = {db.get(Einheit, l.einheit_id).immobilie_id for l in db.query(SteuerKreisEinheit).filter_by(kreis_id=kreis.id)}
    return (
        db.query(SteuerSonderposten).filter_by(kreis_id=kreis.id, jahr=jahr).order_by(SteuerSonderposten.id).all(),
        db.query(SteuerSonderzuordnung).filter_by(kreis_id=kreis.id, jahr=jahr).order_by(SteuerSonderzuordnung.id).all(),
        [t for t in db.query(SteuerAfATranche).filter_by(kreis_id=kreis.id).order_by(SteuerAfATranche.id)
         if t.beginn.year <= jahr and (t.ende is None or t.ende.year >= jahr)],
        [v for v in db.query(SteuerErhaltungsverteilung).order_by(SteuerErhaltungsverteilung.id)
         if v.erstes_jahr <= jahr < v.erstes_jahr + v.jahre
         and (v.immobilie_id in (objekte | historisch) or str(kreis.id) in json.loads(v.kreis_snapshot))],
    )


def korrekturdaten(db, kreis, jahr, ids, objekte):
    """Relevante aktive und inaktive Quellenbezüge; gelöschte Quellen via Snapshot."""
    jahres = []
    for z in db.query(SteuerJahreskorrektur).order_by(SteuerJahreskorrektur.id):
        if jahr not in (z.zahlungsjahr, z.zieljahr):
            continue
        if _quellen_mod.passt(json.loads(z.quelle_snapshot), ids, objekte) or _quellen_mod.passt(_quellen_mod.jahreskorrekturquelle(db, z.quellart, _quellen_mod.fk_id(z)), ids, objekte):
            jahres.append(z)
    korrektur = db.query(SteuerKorrekturbezug).filter_by(kreis_id=kreis.id, jahr=jahr).order_by(SteuerKorrekturbezug.id).all()
    return jahres, korrektur


def wechseldaten(db, kreis, jahr, daten_2b):
    post = db.query(SteuerPostenzurechnung).filter_by(kreis_id=kreis.id, jahr=jahr).order_by(SteuerPostenzurechnung.id).all()
    bestaetigung = db.query(SteuerAbschnittsbestaetigung).filter_by(kreis_id=kreis.id, jahr=jahr).order_by(SteuerAbschnittsbestaetigung.id).all()
    pools = db.query(SteuerJahrespool).filter_by(kreis_id=kreis.id, jahr=jahr).order_by(SteuerJahrespool.id).all()
    poolquoten = db.query(SteuerJahrespoolquote).filter(SteuerJahrespoolquote.pool_id.in_([p.id for p in pools])).order_by(SteuerJahrespoolquote.id).all()
    abgang = db.query(SteuerAfAAbgang).filter(SteuerAfAAbgang.tranche_id.in_([t.id for t in daten_2b[2]])).order_by(SteuerAfAAbgang.id).all()
    ereignisse = db.query(SteuerErhaltungsereignis).filter(SteuerErhaltungsereignis.verteilung_id.in_([v.id for v in daten_2b[3]])).order_by(SteuerErhaltungsereignis.id).all()
    return post, bestaetigung, pools, poolquoten, abgang, ereignisse
