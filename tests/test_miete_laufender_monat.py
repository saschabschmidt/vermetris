"""Laufender Monat bei der Mietzahlungs-Zuordnung (03.12.2026, § 366 Abs. 1 BGB vor Abs. 2 BGB)."""
from datetime import date, datetime
from decimal import Decimal

from app.models import Einheit, Forderung, Immobilie, Mieter, Mietvertrag, Zahlung, ZahlungZuordnung
from app.services import mietkonto


def _vertrag(db_session, forderungen: list[tuple[date, date, Decimal]], start=date(2026, 1, 1)):
    """Vertrag mit expliziten Forderungen: (monat, faellig_am, betrag)."""
    immo = Immobilie(name="LaufenderMonatHaus", adresse="Weg 1", bundesland="NW")
    db_session.add(immo)
    db_session.commit()
    e = Einheit(immobilie_id=immo.id, typ="Wohnung", bezeichnung="WE 1")
    m = Mieter(vorname="M.", nachname="Monat")
    db_session.add_all([e, m])
    db_session.commit()
    v = Mietvertrag(einheit_id=e.id, mieter_id=m.id, startdatum=start)
    db_session.add(v)
    db_session.commit()
    for monat, faellig, betrag in forderungen:
        db_session.add(Forderung(mietvertrag_id=v.id, monat=monat, typ="kaltmiete", betrag=betrag,
                                 faellig_am=faellig, von=monat, bis=monat, tage=31, tage_im_monat=31))
    db_session.commit()
    return v


def _zahlung(db_session, v, tag, betrag, kommentar=None):
    z = Zahlung(mietvertrag_id=v.id, datum=tag, betrag=Decimal(str(betrag)), status="bezahlt", art="miete", kommentar=kommentar)
    db_session.add(z)
    db_session.commit()
    return z


def _monate(db_session, z):
    return [f.monat.isoformat() for f, _ in mietkonto.vorschlag(db_session, z)]


def _betraege(db_session, z):
    return [(f.monat.isoformat(), float(b)) for f, b in mietkonto.vorschlag(db_session, z)]


DEZ = (date(2026, 12, 1), date(2026, 12, 3), Decimal("850"))
MAERZ = (date(2026, 3, 1), date(2026, 3, 4), Decimal("850"))
JAN27 = (date(2027, 1, 1), date(2027, 1, 6), Decimal("850"))
NOV = (date(2026, 11, 1), date(2026, 11, 3), Decimal("850"))


def test_laufender_monat_statt_aeltester_rueckstand(db_session):
    """Rückstand März offen, Zahlung 850 am 01.12. -> Dezember (laufender Monat)."""
    v = _vertrag(db_session, [MAERZ, DEZ])
    assert mietkonto.laufender_monat(v, date(2026, 12, 1)) == date(2026, 12, 1)
    z = _zahlung(db_session, v, date(2026, 12, 1), 850)
    assert _monate(db_session, z) == ["2026-12-01"]


def test_zahlung_28_11_und_15_12_gehen_auf_dezember(db_session):
    v = _vertrag(db_session, [MAERZ, NOV, DEZ])
    assert _monate(db_session, _zahlung(db_session, v, date(2026, 11, 28), 850)) == ["2026-12-01"]
    assert _monate(db_session, _zahlung(db_session, v, date(2026, 12, 15), 850)) == ["2026-12-01"]


def test_zahlung_29_12_geht_auf_januar(db_session):
    """29.12.: Januar-Forderung (fällig 06.01.) liegt näher als Dezember (fällig 03.12.)."""
    v = _vertrag(db_session, [DEZ, JAN27])
    assert mietkonto.laufender_monat(v, date(2026, 12, 29)) == date(2027, 1, 1)
    assert _monate(db_session, _zahlung(db_session, v, date(2026, 12, 29), 850)) == ["2027-01-01"]


def test_dezember_schon_bezahlt_naechste_zahlung_auf_aeltesten(db_session):
    """Dezember ist zu – zweite Zahlung geht auf den ältesten offenen Rückstand (März)."""
    v = _vertrag(db_session, [MAERZ, DEZ])
    z1 = _zahlung(db_session, v, date(2026, 12, 1), 850)
    dez = next(f for f in v.forderungen if f.monat == date(2026, 12, 1))
    db_session.add(ZahlungZuordnung(zahlung_id=z1.id, forderung_id=dez.id, betrag=Decimal("850"), methode="vorschlag",
                                    erstellt_am=datetime(2026, 12, 1)))
    db_session.commit()
    # März liegt mehr als 31 Tage entfernt -> kein laufender Monat, Fallback älteste zuerst
    assert mietkonto.laufender_monat(v, date(2026, 12, 5)) is None
    assert _monate(db_session, _zahlung(db_session, v, date(2026, 12, 5), 850)) == ["2026-03-01"]


def test_ueberzahlung_wird_verteilt(db_session):
    """Zahlung 1.200 bei Miete 850 am 01.12.: 850 Dezember, 350 März (ältester Rest)."""
    v = _vertrag(db_session, [MAERZ, DEZ])
    assert _betraege(db_session, _zahlung(db_session, v, date(2026, 12, 1), 1200)) == [("2026-12-01", 850.0), ("2026-03-01", 350.0)]


def test_genannter_monat_schlaegt_laufenden(db_session):
    v = _vertrag(db_session, [MAERZ, DEZ])
    z = _zahlung(db_session, v, date(2026, 12, 1), 850, kommentar="Miete März 2026")
    assert _monate(db_session, z) == ["2026-03-01"]


def test_laufender_monat_bezahlt_gibt_none_w1(db_session):
    """Dezember bezahlt, Januar + März offen, Zahlung 20.12. -> März.
    Die nächstgelegene Fälligkeit (Dezember) ist bezahlt -> kein laufender Monat -> § 366 Abs. 2 BGB."""
    v = _vertrag(db_session, [MAERZ, DEZ, JAN27])
    z1 = _zahlung(db_session, v, date(2026, 12, 3), 850)
    dez = next(f for f in v.forderungen if f.monat == date(2026, 12, 1))
    db_session.add(ZahlungZuordnung(zahlung_id=z1.id, forderung_id=dez.id, betrag=Decimal("850"), methode="vorschlag",
                                    erstellt_am=datetime(2026, 12, 3)))
    db_session.commit()
    assert mietkonto.laufender_monat(v, date(2026, 12, 20)) is None  # Dezember (bezahlt) ist am nächsten
    assert _monate(db_session, _zahlung(db_session, v, date(2026, 12, 20), 850)) == ["2026-03-01"]
