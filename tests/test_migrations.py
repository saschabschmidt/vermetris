"""Verhalten der SQLite-Basis und Abgleich mit den SQLAlchemy-Modellen."""

from __future__ import annotations

from contextlib import closing
from datetime import date
from decimal import Decimal
from pathlib import Path
import sqlite3

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.config import MIGRATIONS_DIR
from app.db import Base, assert_database_at_head, make_engine
from app.models import Darlehen, Immobilie, Mietvertrag
from app.models_extensions import Auszahlung
from app.services import kaution


BASIS_REVISION = "am1a20261206"
# Revisionen nach der Basis, älteste zuerst
FOLGE_REVISIONEN = ["zb1a20261209", "mw1a20261212", "mw2a20261212", "mw2b20261212", "mw3a20261213", "mw3b20261213", "mw3c20261213", "nh1a20261211", "mw4a20261213", "mw4b20261213", "mw5a20261214", "mw6a20261214", "mw7a20261214", "wj1a20261215", "wj2a20261215", "wj3a20261215", "dg1a20261219", "gr1a20261220", "gr2a20261220", "gr3a20261220", "mw8a20261221", "wj5a20261223", "wj6a20261226", "rl1a20261229", "rl2a20261229", "te1a20261230", "ea1a20261230", "up1a20270101", "up2a20270101", "ia1a20261230", "uc1a20261230"]
HEAD_REVISION = FOLGE_REVISIONEN[-1]


def _alembic_config(pfad: Path) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{pfad.as_posix()}")
    return cfg


@pytest.fixture()
def basis_datei(tmp_path):
    pfad = tmp_path / "basis.sqlite"
    command.upgrade(_alembic_config(pfad), "head")
    return pfad


@pytest.fixture()
def basis_engine(basis_datei):
    engine = make_engine(f"sqlite:///{basis_datei.as_posix()}")
    try:
        yield engine
    finally:
        engine.dispose()


def test_basis_hat_die_revision_der_alten_kette(tmp_path):
    skripte = ScriptDirectory.from_config(_alembic_config(tmp_path / "basis.sqlite"))
    assert skripte.get_bases() == [BASIS_REVISION]
    assert skripte.get_heads() == [HEAD_REVISION]
    assert [revision.revision for revision in skripte.walk_revisions()] == [*reversed(FOLGE_REVISIONEN), BASIS_REVISION]
    assert skripte.get_revision(BASIS_REVISION).down_revision is None


def test_upgrade_head_auf_leerer_datenbank(basis_datei, basis_engine):
    with basis_engine.connect() as conn:
        assert MigrationContext.configure(conn).get_current_revision() == ScriptDirectory.from_config(
            _alembic_config(basis_datei)
        ).get_current_head()
        assert conn.exec_driver_sql("PRAGMA foreign_key_check").all() == []
        assert conn.exec_driver_sql("SELECT id, initialisiert_am FROM auth_zustand").all() == [(1, None)]
        assert conn.exec_driver_sql("SELECT schluessel FROM rollen ORDER BY schluessel").scalars().all() == [
            "admin", "eigentuemer",
        ]
        assert conn.exec_driver_sql(
            "SELECT id, ltv_wertbasis, geaendert_am FROM kennzahl_einstellungen"
        ).all() == [(1, "bewertung", None)]
    assert set(inspect(basis_engine).get_table_names()) == set(Base.metadata.tables) | {"alembic_version"}


def test_bestand_auf_der_basis_wird_ohne_datenverlust_migriert(tmp_path):
    pfad = tmp_path / "bestand.sqlite"
    cfg = _alembic_config(pfad)
    command.upgrade(cfg, BASIS_REVISION)
    with closing(sqlite3.connect(pfad)) as db:
        db.execute("INSERT INTO immobilien (name, adresse) VALUES ('TEST-Bestandsobjekt', 'TEST-Anschrift')")
        db.execute("UPDATE kennzahl_einstellungen SET ltv_wertbasis = 'ertragswert'")
        db.commit()

    command.upgrade(cfg, "head")

    engine = make_engine(f"sqlite:///{pfad.as_posix()}")
    try:
        assert assert_database_at_head(engine) == HEAD_REVISION
        with engine.connect() as conn:
            assert conn.exec_driver_sql("SELECT name, adresse FROM immobilien").all() == [
                ("TEST-Bestandsobjekt", "TEST-Anschrift"),
            ]
            assert conn.exec_driver_sql("SELECT ltv_wertbasis FROM kennzahl_einstellungen").scalar() == "ertragswert"
            assert conn.exec_driver_sql("PRAGMA foreign_key_check").all() == []
    finally:
        engine.dispose()


def test_bestand_auf_head_bleibt_bytegenau_erhalten(basis_datei, basis_engine):
    with basis_engine.begin() as conn:
        conn.exec_driver_sql(
            "INSERT INTO immobilien (name, adresse) VALUES ('TEST-Bestandsobjekt', 'TEST-Anschrift')"
        )
    vorher = basis_datei.read_bytes()

    command.upgrade(_alembic_config(basis_datei), "head")

    assert basis_datei.read_bytes() == vorher
    assert assert_database_at_head(basis_engine) == HEAD_REVISION


def test_halbe_zimmer_ueber_die_migration(tmp_path):
    pfad = tmp_path / "zimmer.sqlite"
    cfg = _alembic_config(pfad)
    command.upgrade(cfg, "mw3c20261213")
    with closing(sqlite3.connect(pfad)) as db:
        db.execute("INSERT INTO immobilien (id, name, adresse) VALUES (1, 'TEST', 'TEST')")
        db.execute("INSERT INTO einheiten (id, immobilie_id, typ, zimmeranzahl) VALUES (1, 1, 'Wohnung', 3)")
        db.commit()
    command.upgrade(cfg, "nh1a20261211")
    with closing(sqlite3.connect(pfad)) as db:
        assert db.execute("SELECT zimmeranzahl FROM einheiten").fetchone() == (3.0,)
        db.execute("UPDATE einheiten SET zimmeranzahl = 2.5")
        db.commit()
    command.downgrade(cfg, "mw3c20261213")
    with closing(sqlite3.connect(pfad)) as db:
        assert db.execute("SELECT zimmeranzahl FROM einheiten").fetchone() == (3,)  # Rückweg rundet
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_zinsbelastung_hin_und_zurueck(basis_datei, basis_engine):
    cfg = _alembic_config(basis_datei)
    command.downgrade(cfg, BASIS_REVISION)
    assert "zinsbelastung" not in {s["name"] for s in inspect(basis_engine).get_columns("darlehen")}
    assert "nummer_im_haus" not in {s["name"] for s in inspect(basis_engine).get_columns("einheiten")}
    command.upgrade(cfg, "head")
    assert "zinsbelastung" in {s["name"] for s in inspect(basis_engine).get_columns("darlehen")}
    assert "nummer_im_haus" in {s["name"] for s in inspect(basis_engine).get_columns("einheiten")}


def _vergleiche_server_default(_context, _spalte, modellspalte, sqlite_default, modell_default, _modell_sql):
    # Die alte Kette hat hier DEFAULT 0, das Modell nur einen Python-Default.
    # Bei allen anderen Spalten entscheidet der reguläre Alembic-Vergleich.
    if (
        modellspalte.table.name == "bank_zuordnungen"
        and modellspalte.name in {"skonto_uebernehmen_gesetzt", "erwerb_bezahlt_gesetzt"}
        and sqlite_default == "0"
        and modell_default is None
    ):
        return False
    return None


def test_schema_nach_migration_entspricht_den_modellen(basis_engine):
    with basis_engine.connect() as conn:
        ctx = MigrationContext.configure(conn, opts={
            "compare_type": True,
            "compare_server_default": _vergleiche_server_default,
        })
        diff = compare_metadata(ctx, Base.metadata)
    assert diff == [], f"Modelle und Migrationen weichen ab: {diff}"


def test_downgrade_der_basis_wird_ohne_dateiaenderung_abgelehnt(basis_datei):
    command.downgrade(_alembic_config(basis_datei), BASIS_REVISION)
    vorher = basis_datei.read_bytes()
    with pytest.raises(RuntimeError, match=r"Basis-Migration 0\.1\.0 kann nicht zurückgenommen werden"):
        command.downgrade(_alembic_config(basis_datei), "base")
    assert basis_datei.read_bytes() == vorher


def test_fehlgeschlagener_aufbau_hinterlaesst_keine_fachtabellen(tmp_path):
    pfad = tmp_path / "kollision.sqlite"
    with closing(sqlite3.connect(pfad)) as db:
        db.execute("CREATE TABLE rollen (schluessel TEXT)")
    cfg = _alembic_config(pfad)

    with pytest.raises(OperationalError, match="table rollen already exists"):
        command.upgrade(cfg, "head")

    with closing(sqlite3.connect(pfad)) as db:
        assert db.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name").fetchall() == [
            ("alembic_version",), ("rollen",),
        ]
        assert db.execute("SELECT version_num FROM alembic_version").fetchall() == []
        db.execute("DROP TABLE rollen")
    command.upgrade(cfg, "head")


def test_bankentgelt_einheiten_und_standard_auf_migriertem_schema(basis_engine):
    with basis_engine.begin() as conn:
        schema = inspect(conn)
        assert "bankkonto_objekte" not in schema.get_table_names()
        assert schema.get_pk_constraint("bankkonto_einheiten")["constrained_columns"] == [
            "bankkonto_id", "einheit_id",
        ]
        assert {fk["referred_table"]: fk["options"]["ondelete"]
                for fk in schema.get_foreign_keys("bankkonto_einheiten")} == {
            "bankkonten": "CASCADE", "einheiten": "CASCADE",
        }
        conn.exec_driver_sql("INSERT INTO bankkonten (name, art, aktiv) VALUES ('TEST-Konto', 'objekt', 1)")
        assert conn.exec_driver_sql("SELECT entgelt_grundlage FROM bankkonten").scalar_one() == "gleich"


def test_parteien_reihenfolge_unique_constraint(basis_engine):
    with basis_engine.begin() as conn:
        conn.exec_driver_sql("INSERT INTO immobilien (id, name, adresse) VALUES (1, 'TEST-Haus', 'TEST-Anschrift')")
        conn.exec_driver_sql("INSERT INTO einheiten (id, immobilie_id, typ) VALUES (1, 1, 'Wohnung')")
        conn.exec_driver_sql(
            "INSERT INTO mieter (id, vorname, nachname) VALUES (1, 'TEST-Anna', 'TEST-Muster'), (2, 'TEST-Ben', 'TEST-Muster')"
        )
        conn.exec_driver_sql("INSERT INTO mietvertraege (id, einheit_id, startdatum) VALUES (1, 1, '2026-01-01')")
        conn.exec_driver_sql("INSERT INTO mietvertrag_parteien (mietvertrag_id, mieter_id, reihenfolge) VALUES (1, 1, 1)")
        with pytest.raises(IntegrityError, match=r"UNIQUE constraint failed: mietvertrag_parteien\.mietvertrag_id"):
            conn.exec_driver_sql(
                "INSERT INTO mietvertrag_parteien (mietvertrag_id, mieter_id, reihenfolge) VALUES (1, 2, 1)"
            )


def test_darlehen_loeschen_entfernt_auch_geladene_auszahlungen(basis_engine):
    with Session(basis_engine) as db:
        immo = Immobilie(name="TEST-Haus", adresse="TEST-Anschrift")
        darlehen = Darlehen(immobilie=immo, kreditgeber="TEST-Bank", ursprungsbetrag=Decimal("200000.00"))
        darlehen.auszahlungen = [Auszahlung(datum=date(2026, 7, 15), betrag=Decimal("80000.00"))]
        db.add(darlehen)
        db.commit()

        assert len(darlehen.auszahlungen) == 1
        db.delete(darlehen)
        db.commit()

        assert db.scalars(select(Auszahlung)).all() == []


def test_erwerbsstichtag_ist_standardmaessig_bestaetigt(basis_engine):
    with basis_engine.begin() as conn:
        conn.exec_driver_sql("INSERT INTO erwerbe (datum, kaufpreis) VALUES ('2025-03-01', 120000)")
        assert conn.exec_driver_sql(
            "SELECT datum, kaufpreis, datum_vorlaeufig FROM erwerbe"
        ).one() == ("2025-03-01", 120000, 0)


def test_darlehensneuanlage_braucht_fuer_wirksamkeit_ein_darlehen(basis_engine):
    with basis_engine.begin() as conn:
        conn.exec_driver_sql(
            "INSERT INTO benutzer (id, login, login_schluessel, anzeigename, aktiv, erstellt_am, geaendert_am, "
            "muss_passwort_aendern, fehlversuche) VALUES "
            "(1, 'TEST-Admin', 'test-admin', 'TEST-Admin', 1, '2026-01-01', '2026-01-01', 0, 0)"
        )
        conn.exec_driver_sql(
            "INSERT INTO dokument_freigaben (id, objekt_typ, objekt_id, erteilt_von, sha256, von, bis, grundlage, erstellt_am) "
            "VALUES (1, 'immobilie', 1, 1, ?, '2026-01-01', '2026-01-01', 'TEST-Nachweis', '2026-01-01')",
            ("0" * 64,),
        )
        conn.exec_driver_sql(
            "INSERT INTO objekt_aenderungen "
            "(id, beleg_freigabe_id, erfasst_von, version, bisher, vorschlag, beteiligung, status, erfasst_am, ziel_typ) "
            "VALUES (1, 1, 1, 'TEST-Vorschlag', '{}', '{}', '{}', 'offen', '2026-01-01', 'darlehen_anlegen')"
        )
        with pytest.raises(IntegrityError, match="ck_objekt_aenderung_ziel"):
            conn.exec_driver_sql("UPDATE objekt_aenderungen SET status = 'wirksam' WHERE id = 1")


def test_kautionskonto_mit_zahlungen_und_zinsen(basis_engine):
    with basis_engine.begin() as conn:
        conn.exec_driver_sql("INSERT INTO immobilien (id, name, adresse) VALUES (1, 'TEST-Haus', 'TEST-Anschrift')")
        conn.exec_driver_sql("INSERT INTO einheiten (id, immobilie_id, typ) VALUES (1, 1, 'Wohnung')")
        conn.exec_driver_sql("INSERT INTO mietvertraege (id, einheit_id, startdatum) VALUES (1, 1, '2026-01-01')")
        conn.exec_driver_sql(
            "INSERT INTO kautionsanteile (id, mietvertrag_id, betrag, raten, anlage) "
            "VALUES (1, 1, 1800, 3, 'TEST-Kautionskonto')"
        )
        conn.exec_driver_sql(
            "INSERT INTO zahlungen (mietvertrag_id, kautionsanteil_id, datum, betrag, art) "
            "VALUES (1, 1, '2026-01-15', 600, 'kaution'), (1, 1, '2026-02-15', 600, 'kaution')"
        )
        conn.exec_driver_sql(
            "INSERT INTO kautionsbewegungen (mietvertrag_id, kautionsanteil_id, datum, typ, betrag) "
            "VALUES (1, 1, '2026-02-01', 'zinsen', 3)"
        )
    with Session(basis_engine) as db:
        vertrag = db.get(Mietvertrag, 1)
        anteil = vertrag.kautionsanteile[0]
        assert kaution.anteil_bestand(vertrag, anteil) == Decimal("1203.00")
        assert kaution.kautionskonto(vertrag)["bestand"] == Decimal("1203.00")
        assert kaution.anteil_eingezahlt(vertrag, anteil) == Decimal("1200.00")


def test_ursprungseinheit_von_ruecklagenbewegungen_ist_restrict(basis_engine):
    """Eine Einheit mit belegten Rücklagenbewegungen darf nicht still auf NULL fallen."""
    with basis_engine.connect() as conn:
        fks = conn.exec_driver_sql("PRAGMA foreign_key_list(ruecklage_bewegungen)").mappings().all()
    ziel = [fk for fk in fks if fk["from"] == "ursprungseinheit_id"]
    assert [fk["on_delete"] for fk in ziel] == ["RESTRICT"]


def test_anmietungen_und_einheiten_auf_der_basis(basis_engine):
    with basis_engine.connect() as conn:
        tabellen = {r[0] for r in conn.exec_driver_sql("SELECT name FROM sqlite_master WHERE type = 'table'")}
        fks = conn.exec_driver_sql("PRAGMA foreign_key_list(anmietung_einheiten)").mappings().all()
    assert {"anmietungen", "anmietung_einheiten", "grundsteuerbescheide"} <= tabellen
    assert {(fk["table"], fk["on_delete"]) for fk in fks} == {("anmietungen", "CASCADE"), ("einheiten", "NO ACTION")}



def test_mahnwesen_downgrade_entfernt_nur_neue_tabellen(basis_datei, basis_engine):
    cfg = _alembic_config(basis_datei)
    tabellen = {"basiszinssaetze", "mahnvorgaenge", "mahnstufen", "mahnposten", "mahnposten_forderungen",
                "mahnzahlungen", "vollstreckungsmassnahmen", "vollstreckungskosten",
                "mahnstufen_vollstreckungstilgungen", "mietrueckzahlungen", "mietrueckzahlungsanteile",
                "mahnzahlung_aufrechnungen",
                # spätere Revisionen nach dem Mahnwesen
                "weg_abrechnungen", "weg_abrechnung_positionen", "wirtschaftsplaene", "wirtschaftsplan_positionen",
                "darlehensgruppen", "darlehensgruppe_mitglieder", "grundrisse", "massnahme_raeume", "ruecklage_stufen",
                "tilgungsersatz", "tilgungsersatz_zahlungen", "tilgungsersatz_werte",
                "uebergaben", "uebergabe_fotos", "uebergabe_nachtraege", "einheit_zaehler",
                "energieausweise", "bankunterlagen_abwahl", "bankunterlagen_fristen"}
    mit_mahnwesen = set(inspect(basis_engine).get_table_names())
    assert tabellen <= mit_mahnwesen
    command.downgrade(cfg, "zb1a20261209")
    assert set(inspect(basis_engine).get_table_names()) == mit_mahnwesen - tabellen
    command.upgrade(cfg, "head")
    assert set(inspect(basis_engine).get_table_names()) == mit_mahnwesen


def test_titelbuchung_downgrade_erhaelt_zahlung_und_mietanteil(basis_datei, basis_engine):
    with basis_engine.begin() as conn:
        conn.exec_driver_sql("INSERT INTO immobilien (id, name, adresse) VALUES (1, 'TEST-Haus', 'TEST-Anschrift')")
        conn.exec_driver_sql("INSERT INTO einheiten (id, immobilie_id, typ) VALUES (1, 1, 'Wohnung')")
        conn.exec_driver_sql("INSERT INTO mietvertraege (id, einheit_id, startdatum) VALUES (1, 1, '2026-01-01')")
        conn.exec_driver_sql("INSERT INTO zahlungen (id, mietvertrag_id, datum, betrag) VALUES (1, 1, '2026-01-20', 10000)")
        conn.exec_driver_sql(
            "INSERT INTO mahnvorgaenge (id, mietvertrag_id, bezeichnung, erstellt_am, geaendert_am) "
            "VALUES (1, 1, 'TEST-Akte', '2026-01-15', '2026-01-15')"
        )
        conn.exec_driver_sql(
            "INSERT INTO mahnzahlungen (id, vorgang_id, datum, betrag, zahlung_id, gebucht_am) "
            "VALUES (1, 1, '2026-01-20', 10000, 1, '2026-01-20')"
        )
        conn.exec_driver_sql(
            "INSERT INTO forderungen (id, mietvertrag_id, monat, typ, mahnzahlung_id, betrag, faellig_am, "
            "von, bis, tage, tage_im_monat) VALUES "
            "(1, 1, '2026-01-01', 'kaltmiete', NULL, 50000, '2026-01-03', '2026-01-01', '2026-01-31', 31, 31), "
            "(2, 1, '2026-01-01', 'titelzinsen', 1, 1200, '2026-01-20', '2026-01-20', '2026-01-20', 1, 1)"
        )
        conn.exec_driver_sql(
            "INSERT INTO zahlung_zuordnungen (zahlung_id, forderung_id, betrag, methode, mahnzahlung_id) "
            "VALUES (1, 1, 8800, 'mahnwesen', 1), (1, 2, 1200, 'mahnwesen', 1)"
        )
    command.downgrade(_alembic_config(basis_datei), "mw2a20261212")
    with basis_engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT id, betrag FROM zahlungen").all() == [(1, 10000)]
        assert conn.exec_driver_sql("SELECT id, typ FROM forderungen").all() == [(1, "kaltmiete")]
        assert conn.exec_driver_sql("SELECT forderung_id, betrag, methode FROM zahlung_zuordnungen").all() == [
            (1, 8800, "manuell"),
        ]
        assert conn.exec_driver_sql("PRAGMA foreign_key_check").all() == []
    command.upgrade(_alembic_config(basis_datei), "head")


def test_kostenerstattung_hin_und_zurueck_mit_pruefung(basis_datei, basis_engine):
    with basis_engine.begin() as conn:
        conn.exec_driver_sql("INSERT INTO immobilien (id, name, adresse) VALUES (1, 'TEST-Haus', 'TEST-Anschrift')")
        conn.exec_driver_sql("INSERT INTO einheiten (id, immobilie_id, typ) VALUES (1, 1, 'Wohnung')")
        conn.exec_driver_sql("INSERT INTO mietvertraege (id, einheit_id, startdatum) VALUES (1, 1, '2026-01-01')")
        conn.exec_driver_sql(
            "INSERT INTO mahnvorgaenge (id, mietvertrag_id, bezeichnung, erstellt_am, geaendert_am) "
            "VALUES (1, 1, 'TEST-Akte', '2026-01-15', '2026-01-15')"
        )
        conn.exec_driver_sql("INSERT INTO mahnstufen (id, vorgang_id, art, datum) VALUES (1, 1, 'mahnbescheid', '2026-02-01')")
        conn.exec_driver_sql(
            "INSERT INTO mahnposten (id, stufe_id, art, bezeichnung, betrag, erstattet_betrag, erstattet_am) "
            "VALUES (1, 1, 'kosten', 'TEST-Kosten', 38, 10, '2026-03-01')"
        )
    for verstoss in (
        "INSERT INTO mahnposten (stufe_id, art, bezeichnung, betrag, rang, erstattet_betrag, erstattet_am) "
        "VALUES (1, 'hauptforderung', 'TEST-Forderung', 100, 0, 10, '2026-03-01')",
        "UPDATE mahnposten SET erstattet_betrag = 50 WHERE id = 1",
        "UPDATE mahnposten SET erstattet_am = NULL WHERE id = 1",
    ):
        with pytest.raises(IntegrityError), basis_engine.begin() as conn:
            conn.exec_driver_sql(verstoss)
    cfg = _alembic_config(basis_datei)
    command.downgrade(cfg, "mw4b20261213")
    assert "erstattet_betrag" not in {s["name"] for s in inspect(basis_engine).get_columns("mahnposten")}
    command.upgrade(cfg, "head")
    with basis_engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT id, betrag, erstattet_betrag FROM mahnposten").all() == [(1, 38, None)]
        namen = {c["name"] for c in inspect(basis_engine).get_check_constraints("vollstreckungskosten")}
        assert {"ck_vollstreckungskosten_erstattung", "ck_vollstreckungskosten_berichtigung"} <= namen
        assert conn.exec_driver_sql("PRAGMA foreign_key_check").all() == []


def test_mahnposten_vorgaenger_hin_und_zurueck(basis_datei, basis_engine):
    pruefungen = {"ck_mahnposten_berichtigung", "ck_mahnposten_erstattung"}
    assert pruefungen <= {c["name"] for c in inspect(basis_engine).get_check_constraints("mahnposten")}
    fks = {fk["name"]: fk for fk in inspect(basis_engine).get_foreign_keys("mahnposten")}
    assert fks["fk_mahnposten_vorgaenger"]["referred_table"] == "mahnposten"
    assert fks["fk_mahnposten_vorgaenger"]["options"].get("ondelete") == "SET NULL"
    cfg = _alembic_config(basis_datei)
    command.downgrade(cfg, "mw5a20261214")
    assert "vorgaenger_id" not in {s["name"] for s in inspect(basis_engine).get_columns("mahnposten")}
    assert pruefungen <= {c["name"] for c in inspect(basis_engine).get_check_constraints("mahnposten")}
    command.upgrade(cfg, "head")
    assert "vorgaenger_id" in {s["name"] for s in inspect(basis_engine).get_columns("mahnposten")}


def test_wirtschaftsplan_fassung_hin_und_zurueck(basis_datei, basis_engine):
    plan = ("INSERT INTO wirtschaftsplaene (id, einheit_id, gueltig_ab, {}hausgeld_monat, ruecklage_jahr, ausgleich_monate, erstellt_am) "
            "VALUES ({}, 1, '2026-01-01', {}28000, 60000, 0, '2026-01-01')")
    cfg = _alembic_config(basis_datei)
    command.downgrade(cfg, "mw8a20261221")
    with basis_engine.begin() as conn:
        conn.exec_driver_sql("INSERT INTO immobilien (id, name, adresse) VALUES (1, 'TEST-Haus', 'TEST-Anschrift')")
        conn.exec_driver_sql("INSERT INTO einheiten (id, immobilie_id, typ) VALUES (1, 1, 'Wohnung')")
        conn.exec_driver_sql(plan.format("", 1, ""))
    command.upgrade(cfg, "head")
    with basis_engine.begin() as conn:
        assert conn.exec_driver_sql("SELECT id, fassung FROM wirtschaftsplaene").all() == [(1, 1)]
        conn.exec_driver_sql(plan.format("fassung, ", 2, "2, "))
    with pytest.raises(IntegrityError), basis_engine.begin() as conn:
        conn.exec_driver_sql(plan.format("fassung, ", 3, "2, "))
    # Ersetzte Fassungen gehen beim Downgrade nicht still verloren.
    with pytest.raises(RuntimeError, match="neueren Fassungen"):
        command.downgrade(cfg, "mw8a20261221")
    with basis_engine.begin() as conn:
        assert conn.exec_driver_sql("SELECT COUNT(*) FROM wirtschaftsplaene").scalar() == 2
        conn.exec_driver_sql("DELETE FROM wirtschaftsplaene WHERE id = 2")
    command.downgrade(cfg, "mw8a20261221")
    assert "fassung" not in {c["name"] for c in inspect(basis_engine).get_columns("wirtschaftsplaene")}
    command.upgrade(cfg, "head")
