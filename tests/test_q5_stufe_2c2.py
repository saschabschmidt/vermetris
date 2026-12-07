"""Bruchteilsgemeinschaft, GbR-Wechsel, AfA-Abgang und §82b-Restabzug."""
from calendar import monthrange
from datetime import date,timedelta
from decimal import Decimal
import pytest

from app.models import Forderung,Zahlung,ZahlungZuordnung
from app.services.q5.zurechnung import pool_verteilen, pool_ergebnis
from test_q5_stufe_2a import _anlegen,_ausgabe,_auswertung,_bestaetigen,_kreis,_kreis_payload,_jahr,_miete,_stamm,P,JAHR
from test_q5_stufe_2b import _beleg,_bestaetigen_jahr,_jahresregeln,_mehrjahreskreis,_post,_tranche,_verteilung


def _zahlung(db,v,e,datum,monat,betrag):
    von = date(monat.year,monat.month,1)
    bis = date(monat.year,monat.month,monthrange(monat.year,monat.month)[1])
    z = _anlegen(db,Zahlung,mietvertrag_id=v.id,datum=datum,betrag=betrag,art="miete")
    f = _anlegen(db,Forderung,mietvertrag_id=v.id,einheit_id=e.id,monat=von,typ="kaltmiete",betrag=betrag,
                 faellig_am=von,von=von,bis=bis,tage=bis.day,tage_im_monat=bis.day)
    u = _anlegen(db,ZahlungZuordnung,zahlung_id=z.id,forderung_id=f.id,betrag=betrag,methode="manuell")
    db.commit()
    return u


def _mietvertrag(db,e):
    z = _miete(db,e,1)
    v = z.mietvertrag
    db.delete(z)
    db.commit()
    return v


def _wechsel(es,ps,tag=date(2025,7,1),afa="keine"):
    p = _kreis_payload(es,ps,quoten=[(1,1),(1,1)],afa=afa)
    p["beteiligte"][0]["gueltig_bis"] = str(tag-timedelta(days=1))
    p["beteiligte"][1]["gueltig_ab"] = str(tag)
    return p


def _sammel(client,kid,a):
    r = client.post(P+"/abschnittsbestaetigungen",params={"kreis_id":kid,"jahr":2025},
                    json={"version":a["abschnittspruefung"]["version"],"bestaetigt":True})
    assert r.status_code == 201,r.text


def test_q3_1_sammel(client,db_session):
    _,es,ps = _stamm(db_session)
    v = _mietvertrag(db_session,es[0])
    for m in range(1,13):
        _zahlung(db_session,v,es[0],date(2025,m,10),date(2025,m,1),1000)
    kid = _kreis(client,_wechsel(es,ps))
    a = _jahr(client,kid)
    assert a["status"] == "unvollstaendig" and a["ergebnis"] is None
    assert a["abschnittspruefung"]["anzahl_vorschlaege"] == 12
    _sammel(client,kid,a)
    a = _bestaetigen(client,kid)
    assert [p["ergebnis"] for p in a["beteiligte"]] == ["6000.00","6000.00"]
    assert a["ergebnis"] == "12000.00"
    assert all(p["betrag"] == "1000.00" for p in a["pruefliste"])
    # Neue Zahlung darf nicht durch die alte Sammelbestätigung abgedeckt sein.
    z = _anlegen(db_session,Zahlung,mietvertrag_id=v.id,datum=date(2025,12,20),betrag=100,art="miete")
    db_session.commit()
    a = _auswertung(client,kid)
    assert a["ergebnis"] is None
    assert any(p["quell_id"] == z.id and p["abschnitt_vorschlag"] is None for p in a["abschnittspruefung"]["posten"])


@pytest.mark.parametrize("ziel",[0,1,None])
def test_q3_2_nachzahlung(client,db_session,ziel):
    o,es,ps = _stamm(db_session)
    v = _mietvertrag(db_session,es[0])
    v.startdatum = date(2024,1,1)
    u = _zahlung(db_session,v,es[0],date(2025,3,15),date(2024,12,1),1200)
    p = _mehrjahreskreis(es,ps,quoten=[(1,1),(1,1)])
    p["gueltig_ab"] = "2024-01-01"
    p["einheiten"][0]["gueltig_ab"] = "2024-01-01"
    p["beteiligte"][0]["gueltig_ab"] = "2024-01-01"
    p["beteiligte"][0]["gueltig_bis"] = "2024-12-31"
    kid = _kreis(client,p)
    _jahresregeln(client,kid,2024)
    assert _bestaetigen_jahr(client,kid,2024)["ergebnis"] == "0.00"
    a = _jahr(client,kid)
    assert a["ergebnis"] is None
    payload = {"kreis_id":kid,"jahr":2025,"quellart":"zahlung_zuordnung","quell_id":u.id,
               "art":"person" if ziel is not None else "offen","eigentuemer_id":ps[ziel].id if ziel is not None else None,
               "begruendung":"TEST-Anspruch und Vereinnahmung","bestaetigt":ziel is not None}
    if ziel == 1:
        _post(client,"/postenzurechnungen",payload,422)
        payload["dokument_id"] = _beleg(db_session,o)
    _post(client,"/postenzurechnungen",payload)
    if ziel is None:
        a = _auswertung(client,kid)
        assert a["ergebnis"] is None
        assert a["pruefliste"][0]["zuordnungen"] == [{"eigentuemer_id":None,"betrag":"1200.00"}]
    else:
        a = _bestaetigen(client,kid)
        assert [p["ergebnis"] for p in a["beteiligte"]] == (["1200.00","0.00"] if ziel == 0 else ["0.00","1200.00"])
        assert a["ergebnis"] == "1200.00"
    assert _bestaetigen_jahr(client,kid,2024)["ergebnis"] == "0.00"


def test_gbr_w(client,db_session):
    o,es,ps = _stamm(db_session,anzahl=3)
    _miete(db_session,es[0],12000)
    p = _kreis_payload(es,ps,form="vv_gbr",quoten=[(1,2)]*3)
    p["beteiligte"][1]["gueltig_bis"] = "2025-06-30"
    p["beteiligte"][2]["gueltig_ab"] = "2025-07-01"
    kid = _kreis(client,p)
    assert _jahr(client,kid)["ergebnis"] is None
    d = _beleg(db_session,o)
    r = {"art":"jahrespool","vereinbart_am":"2024-12-01","dokument_id":d,"begruendung":"TEST-Jahrespool","bestaetigt":True,
         "quoten":[{"eigentuemer_id":p.id,"zaehler":n,"nenner":2} for p,n in zip(ps,(1,0,1))]}
    _jahr(client,kid,regel=r)
    a = _bestaetigen(client,kid)
    assert a["jahrespool"] and a["ergebnis"] == "12000.00"
    assert [p["ergebnis"] for p in a["beteiligte"]] == ["6000.00","0.00","6000.00"]
    assert any("kein individueller Zufluss" in h for h in a["hinweise"])
    assert client.get(f"{P}/kreise/{kid}/jahr",params={"jahr":2025}).json()["regel"]["art"] == "jahrespool"
    csv = client.get(P+"/aufstellung/csv",params={"kreis_id":kid,"jahr":2025})
    assert "kein individueller Zufluss" in csv.text


def test_pool_rundung_netto():
    from fractions import Fraction
    q = {1:Fraction(1,3),2:Fraction(1,3),3:Fraction(1,3),4:Fraction(0)}
    p = [{"art":"einnahmen","betrag_cent":1},{"art":"einnahmen","betrag_cent":1}]
    assert pool_ergebnis(p,q) == {1:1,2:1,3:0,4:0}
    assert pool_verteilen(0,q) == {1:0,2:0,3:0,4:0}


@pytest.mark.parametrize("tag,wahl,soll",[(date(2025,7,1),"ausschliesslich","1000.00"),
                                         (date(2025,7,15),"einschliesslich","1166.67")])
def test_afa_abgang(client,db_session,tag,wahl,soll):
    o,es,ps = _stamm(db_session)
    d = _beleg(db_session,o)
    kid = _kreis(client,_wechsel(es,ps,tag,afa="ungeklaert"))
    _jahr(client,kid)
    t = _post(client,"/afa-tranchen",_tranche(kid,ps[0].id,es[0].id,d,100000,ende=str(tag)))
    _post(client,"/afa-tranchen",_tranche(kid,ps[1].id,es[0].id,d,160000,beginn=str(tag)))
    a = _auswertung(client,kid)
    assert a["ergebnis"] is None and any("Abgangsmonat" in h for h in a["hinweise"])
    _post(client,"/afa-abgaenge",{"tranche_id":t["id"],"ende":str(tag),"wahl":wahl,
                                 "begruendung":"TEST-Fachentscheidung","dokument_id":d,"bestaetigt":True})
    a = _bestaetigen(client,kid)
    assert [p["afa_individuell"] for p in a["beteiligte"]] == [soll,"1600.00"]


def test_82b_rest(client,db_session):
    o,es,ps = _stamm(db_session,anzahl=1)
    aus = _ausgabe(db_session,o,es[0],[("instandhaltung",10000)])
    d = _beleg(db_session,o)
    p = _mehrjahreskreis(es,ps,form="alleineigentum")
    kid = _kreis(client,p)
    _jahr(client,kid,verfahren="einzel")
    v = _post(client,"/erhaltungsverteilungen",_verteilung(aus.positionen[0].id))
    for jahr in range(2025,2030):
        _jahresregeln(client,kid,jahr)
    _post(client,"/erhaltungsereignisse",{"verteilung_id":v["id"],"datum":"2027-07-01","art":"veraeusserung",
            "begruendung":"TEST-Veräußerung des gesamten Gebäudes","dokument_id":d,"bestaetigt":True})
    werte = [_bestaetigen_jahr(client,kid,j)["gemeinsam"]["werbungskosten"] for j in range(2025,2030)]
    assert werte == ["2000.00","2000.00","6000.00","0.00","0.00"]
    assert sum(map(Decimal,werte)) == 10000


def test_82b_erbfall_ohne_wahl_und_anteilsverkauf(client,db_session):
    o,es,ps = _stamm(db_session)
    aus = _ausgabe(db_session,o,es[0],[("instandhaltung",10000)])
    d = _beleg(db_session,o)
    kid = _kreis(client,_mehrjahreskreis(es,ps))
    _jahr(client,kid)
    v = _post(client,"/erhaltungsverteilungen",_verteilung(aus.positionen[0].id))
    _jahresregeln(client,kid,2027)
    p = {"verteilung_id":v["id"],"datum":"2027-07-01","art":"erbfall","begruendung":"TEST","dokument_id":d,"bestaetigt":True}
    _post(client,"/erhaltungsereignisse",p,422)
    _post(client,"/erhaltungsereignisse",dict(p,art="anteilsveraeusserung"))
    a = client.get(P+"/aufstellung",params={"kreis_id":kid,"jahr":2027}).json()
    assert a["ergebnis"] is None and a["status"] == "unvollstaendig"
