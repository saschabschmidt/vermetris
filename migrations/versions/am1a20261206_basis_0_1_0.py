"""SQLite-Basis der ersten öffentlichen Vermetris-Version (0.1.0).

Diese Revision ersetzt die frühere Alembic-Kette. Die Revisions-ID entspricht
bewusst deren letztem Stand, damit bestehende Datenbanken auf diesem Stand
unverändert weiterlaufen.

Aufbau: DDL des Stands ``ra1a20261205`` als Text, danach die sechs letzten
Schemaänderungen der alten Kette mit denselben Alembic-Operationen wie dort
(Kostenserien, Grundsteuerbescheide, Rücklagen je Einheit, RESTRICT für den
Ursprungseinheitsbezug, Ratenmonat, Anmietungen). So entspricht eine neue
Datenbank Byte für Byte im Schema einer über die alte Kette migrierten.
"""

import sqlalchemy as sa
from alembic import op


revision = "am1a20261206"
down_revision = None
branch_labels = None
depends_on = None


# DDL vom letzten Stand der alten Kette. Fremdschlüsselziele stehen vor
# abhängigen Tabellen. Selbstreferenzen bleiben in der jeweiligen Tabelle.
# Die Alembic-Versionsverwaltung legt alembic_version selbst an.
_TABELLEN = (
    """
    CREATE TABLE dienstleister (
        id INTEGER NOT NULL,
        name VARCHAR NOT NULL,
        kontakt TEXT,
        gewerk VARCHAR,
        PRIMARY KEY (id)
    )
    """,
    """
    CREATE TABLE dokumente (
        id INTEGER NOT NULL,
        objekt_typ VARCHAR NOT NULL,
        objekt_id INTEGER NOT NULL,
        kategorie VARCHAR NOT NULL,
        dateiname VARCHAR NOT NULL,
        pfad TEXT NOT NULL,
        sha256 VARCHAR,
        hochgeladen_am DATE,
        beschreibung TEXT, groesse INTEGER, mime_typ VARCHAR, dokument_datum DATE, geloescht_am DATETIME,
        PRIMARY KEY (id)
    )
    """,
    """
    CREATE TABLE "erwerbe" (
        id INTEGER NOT NULL,
        bezeichnung VARCHAR,
        datum DATE NOT NULL,
        kaufpreis NUMERIC(12, 2) NOT NULL,
        notiz TEXT,
        gebaeudeanteil_methode VARCHAR,
        gebaeudeanteil NUMERIC(12, 2),
        afa_satz NUMERIC(12, 2),
        afa_beginn DATE,
        baujahr INTEGER,
        arbeitshilfe TEXT,
        art VARCHAR DEFAULT 'kauf' NOT NULL,
        vertragsdatum DATE,
        mieten_ab DATE,
        lasten_ab DATE,
        vorgaenger_afa_basis NUMERIC(12, 2),
        vorgaenger_afa_bisher NUMERIC(12, 2),
        vorgaenger_anschaffung_am DATE, datum_vorlaeufig BOOLEAN DEFAULT 0 NOT NULL, assistent_anfrage_id VARCHAR(32),
        PRIMARY KEY (id)
    )
    """,
    """
    CREATE TABLE benutzer (
        id INTEGER NOT NULL,
        login VARCHAR(128) NOT NULL,
        login_schluessel VARCHAR(256) NOT NULL,
        anzeigename VARCHAR(128) NOT NULL,
        passwort_hash VARCHAR(256),
        aktiv BOOLEAN NOT NULL,
        erstellt_am DATETIME NOT NULL,
        geaendert_am DATETIME NOT NULL,
        passwort_geaendert_am DATETIME,
        muss_passwort_aendern BOOLEAN NOT NULL,
        fehlversuche INTEGER NOT NULL,
        gesperrt_bis DATETIME,
        letzter_login DATETIME,
        PRIMARY KEY (id),
        UNIQUE (login_schluessel)
    )
    """,
    """
    CREATE TABLE eigene_kategorien (
        id INTEGER NOT NULL,
        grundkategorie VARCHAR NOT NULL,
        name VARCHAR NOT NULL,
        PRIMARY KEY (id)
    )
    """,
    """
    CREATE TABLE "immobilien" (
        id INTEGER NOT NULL,
        name VARCHAR NOT NULL,
        adresse VARCHAR NOT NULL,
        bundesland VARCHAR(2), flurstueck TEXT, titelbild_dokument_id INTEGER,
        PRIMARY KEY (id)
    )
    """,
    """
    CREATE TABLE auth_anmeldegrenzen (
        schluessel VARCHAR(64) NOT NULL,
        versuche INTEGER NOT NULL,
        gesperrt_bis DATETIME,
        gueltig_bis DATETIME NOT NULL,
        PRIMARY KEY (schluessel)
    )
    """,
    """
    CREATE TABLE auth_zustand (
        id INTEGER NOT NULL,
        initialisiert_am DATETIME,
        PRIMARY KEY (id)
    )
    """,
    """
    CREATE TABLE bankkonten (
        id INTEGER NOT NULL,
        name VARCHAR NOT NULL,
        iban VARCHAR,
        bank VARCHAR,
        art VARCHAR NOT NULL,
        aktiv BOOLEAN NOT NULL,
        notiz TEXT, abgeglichen_bis DATE, entgelt_grundlage VARCHAR DEFAULT 'gleich' NOT NULL,
        PRIMARY KEY (id)
    )
    """,
    """
    CREATE TABLE eigentuemer (
        id INTEGER NOT NULL,
        name VARCHAR NOT NULL,
        typ VARCHAR,
        kontakt TEXT,
        PRIMARY KEY (id)
    )
    """,
    """
    CREATE TABLE rollen (
        schluessel VARCHAR(32) NOT NULL,
        PRIMARY KEY (schluessel)
    )
    """,
    """
    CREATE TABLE kennzahl_einstellungen (
        id INTEGER NOT NULL,
        ltv_wertbasis VARCHAR DEFAULT 'bewertung' NOT NULL,
        geaendert_am DATETIME,
        PRIMARY KEY (id)
    )
    """,
    """
    CREATE TABLE mieter (
        id INTEGER NOT NULL,
        vorname VARCHAR NOT NULL,
        nachname VARCHAR NOT NULL,
        kontakt_daten TEXT,
        PRIMARY KEY (id)
    )
    """,
    """
    CREATE TABLE mietwert_orte (
        id INTEGER NOT NULL,
        name VARCHAR(120) NOT NULL,
        namensschluessel VARCHAR NOT NULL,
        art VARCHAR(10) NOT NULL,
        wert NUMERIC(12, 6) NOT NULL, marktmiete_qm NUMERIC(10, 2),
        PRIMARY KEY (id),
        UNIQUE (namensschluessel)
    )
    """,
    """
    CREATE TABLE sicherung_einstellungen (
        id INTEGER NOT NULL,
        aktiv BOOLEAN DEFAULT '0' NOT NULL,
        rhythmus VARCHAR DEFAULT 'taeglich' NOT NULL,
        uhrzeit VARCHAR DEFAULT '03:15' NOT NULL,
        wochentag INTEGER DEFAULT '6' NOT NULL,
        behalten_taeglich INTEGER DEFAULT '7' NOT NULL,
        behalten_woechentlich INTEGER DEFAULT '4' NOT NULL,
        behalten_monatlich INTEGER DEFAULT '12' NOT NULL,
        pruefen_tage INTEGER DEFAULT '30' NOT NULL,
        geaendert_am DATETIME,
        eingerichtet_am DATETIME,
        notfallblatt_am DATETIME,
        PRIMARY KEY (id)
    )
    """,
    """
    CREATE TABLE sicherung_ziele (
        id INTEGER NOT NULL,
        name VARCHAR NOT NULL,
        art VARCHAR NOT NULL,
        pfad VARCHAR NOT NULL,
        url VARCHAR,
        benutzer VARCHAR,
        anbieter VARCHAR,
        http_erlaubt BOOLEAN DEFAULT '0' NOT NULL,
        aktiv BOOLEAN DEFAULT '1' NOT NULL,
        angelegt_am DATETIME NOT NULL,
        verbunden_am DATETIME, port INTEGER, freigabe VARCHAR, smb_domaene VARCHAR,
        PRIMARY KEY (id)
    )
    """,
    """
    CREATE TABLE verbraucherpreisindex (
        id INTEGER NOT NULL,
        monat DATE NOT NULL,
        basisjahr INTEGER NOT NULL,
        wert NUMERIC(8, 2) NOT NULL,
        quelle VARCHAR NOT NULL,
        erfasst_am DATETIME NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT uq_vpi_monat_basis UNIQUE (monat, basisjahr)
    )
    """,
    """
    CREATE TABLE vpi_abrufe (
        id INTEGER NOT NULL,
        zeitpunkt DATETIME NOT NULL,
        ausloeser VARCHAR NOT NULL,
        status VARCHAR NOT NULL,
        basisjahr INTEGER,
        neue INTEGER,
        abweichungen INTEGER,
        meldung TEXT,
        PRIMARY KEY (id)
    )
    """,
    """
    CREATE TABLE ausgabengruppen (
        id INTEGER NOT NULL,
        bezeichnung VARCHAR NOT NULL,
        gesamtbetrag NUMERIC(12, 2) NOT NULL,
        quoten JSON NOT NULL,
        grundlage VARCHAR(30) NOT NULL,
        begruendung TEXT,
        dokument_id INTEGER,
        ist_vorlage BOOLEAN NOT NULL,
        vorlage_gruppe_id INTEGER,
        vorlage_termin DATE,
        erstellt_am DATETIME NOT NULL,
        aktualisiert_am DATETIME NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT uq_ausgabengruppen_vorlage_termin UNIQUE (vorlage_gruppe_id, vorlage_termin),
        CONSTRAINT fk_ausgabengruppen_dokument FOREIGN KEY(dokument_id) REFERENCES dokumente (id),
        CONSTRAINT fk_ausgabengruppen_vorlage FOREIGN KEY(vorlage_gruppe_id) REFERENCES ausgabengruppen (id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE steuer_zurechnungskreise (
        id INTEGER NOT NULL,
        name VARCHAR NOT NULL,
        rechtsform VARCHAR NOT NULL,
        rechtsform_freitext TEXT,
        auswertbar BOOLEAN NOT NULL,
        gueltig_ab DATE NOT NULL,
        gueltig_bis DATE,
        notiz TEXT,
        dokument_id INTEGER,
        niessbrauch_ab DATE,
        niessbrauch_bis DATE,
        niessbrauch_notiz TEXT,
        PRIMARY KEY (id),
        CONSTRAINT ck_steuer_zurechnungskreise_rechtsform CHECK (rechtsform IN ('alleineigentum', 'bruchteil', 'ehegatten_bruchteil', 'erbengemeinschaft', 'vv_gbr', 'vv_egbr', 'vv_ohg', 'vv_kg', 'gewerbliche_personengesellschaft', 'gmbh', 'ug', 'ag', 'genossenschaft', 'stiftung', 'guetergemeinschaft', 'fortgesetzte_guetergemeinschaft', 'treuhand', 'wirtschaftliches_eigentum', 'erbbaurecht', 'altgemeinschaft', 'auslaendisch', 'mehrstufig', 'zebragesellschaft', 'verein', 'oeffentliche_koerperschaft', 'weg', 'unbekannt', 'sonstige')),
        CONSTRAINT ck_steuer_zurechnungskreise_zeitraum CHECK (gueltig_bis IS NULL OR gueltig_bis >= gueltig_ab),
        CONSTRAINT ck_steuer_zurechnungskreise_niessbrauch_zeitraum CHECK (niessbrauch_bis IS NULL OR (niessbrauch_ab IS NOT NULL AND niessbrauch_bis >= niessbrauch_ab)),
        CONSTRAINT fk_steuer_zurechnungskreise_dokument_id FOREIGN KEY(dokument_id) REFERENCES dokumente (id)
    )
    """,
    """
    CREATE TABLE "audit_ereignisse" (
        id INTEGER NOT NULL,
        quelle VARCHAR NOT NULL,
        quelle_id INTEGER NOT NULL,
        aktion VARCHAR NOT NULL,
        zeitpunkt DATETIME NOT NULL,
        vorher_json TEXT NOT NULL,
        nachher_json TEXT,
        begruendung TEXT NOT NULL,
        akteur_benutzer_id INTEGER,
        PRIMARY KEY (id),
        CONSTRAINT fk_audit_akteur_benutzer FOREIGN KEY(akteur_benutzer_id) REFERENCES benutzer (id) ON DELETE RESTRICT
    )
    """,
    """
    CREATE TABLE auth_faktoren (
        benutzer_id INTEGER NOT NULL,
        art VARCHAR(32) NOT NULL,
        schluessel_version VARCHAR(64) NOT NULL,
        einrichtung_bis DATETIME NOT NULL,
        einrichtung_sitzung VARCHAR(64) NOT NULL,
        aktiviert_am DATETIME,
        letzter_schritt INTEGER,
        PRIMARY KEY (benutzer_id, art),
        FOREIGN KEY(benutzer_id) REFERENCES benutzer (id) ON DELETE RESTRICT
    )
    """,
    """
    CREATE TABLE "auth_sitzungen" (
        token_digest VARCHAR(64) NOT NULL,
        erstellt_am DATETIME NOT NULL,
        gueltig_bis DATETIME NOT NULL,
        widerrufen_am DATETIME,
        benutzer_id INTEGER,
        referenz VARCHAR(64),
        zuletzt_aktiv DATETIME,
        leerlauf_bis DATETIME,
        browser VARCHAR(32), mit_faktor BOOLEAN DEFAULT 0 NOT NULL,
        PRIMARY KEY (token_digest),
        CONSTRAINT fk_auth_sitzungen_benutzer FOREIGN KEY(benutzer_id) REFERENCES benutzer (id) ON DELETE RESTRICT,
        CONSTRAINT uq_auth_sitzungen_referenz UNIQUE (referenz)
    )
    """,
    """
    CREATE TABLE auth_totp_vorstufen (
        benutzer_id INTEGER NOT NULL,
        token_digest VARCHAR(64) NOT NULL,
        schluessel_version VARCHAR(64) NOT NULL,
        gueltig_bis DATETIME NOT NULL,
        ersatz BOOLEAN NOT NULL,
        PRIMARY KEY (benutzer_id),
        FOREIGN KEY(benutzer_id) REFERENCES benutzer (id) ON DELETE RESTRICT,
        UNIQUE (token_digest)
    )
    """,
    """
    CREATE TABLE auth_wiederherstellungscodes (
        digest VARCHAR(64) NOT NULL,
        benutzer_id INTEGER NOT NULL,
        erstellt_am DATETIME NOT NULL,
        verbraucht_am DATETIME,
        PRIMARY KEY (digest),
        FOREIGN KEY(benutzer_id) REFERENCES benutzer (id) ON DELETE RESTRICT
    )
    """,
    """
    CREATE TABLE benutzer_einstellungen (
        id INTEGER NOT NULL,
        benutzer_id INTEGER NOT NULL,
        schluessel VARCHAR(100) NOT NULL,
        wert TEXT NOT NULL,
        aktualisiert_am DATETIME NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT uq_benutzer_einstellungen_schluessel UNIQUE (benutzer_id, schluessel),
        FOREIGN KEY(benutzer_id) REFERENCES benutzer (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE dokument_freigaben (
        id INTEGER NOT NULL,
        dokument_id INTEGER,
        erteilt_von INTEGER NOT NULL,
        objekt_typ VARCHAR NOT NULL,
        objekt_id INTEGER NOT NULL,
        sha256 VARCHAR(64) NOT NULL,
        von DATE NOT NULL,
        bis DATE NOT NULL,
        grundlage TEXT NOT NULL,
        erstellt_am DATETIME NOT NULL,
        widerrufen_am DATETIME, nur_aenderung BOOLEAN DEFAULT 0 NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT ck_dokument_freigabe_zeitraum CHECK (bis >= von),
        FOREIGN KEY(dokument_id) REFERENCES dokumente (id) ON DELETE SET NULL,
        FOREIGN KEY(erteilt_von) REFERENCES benutzer (id) ON DELETE RESTRICT
    )
    """,
    """
    CREATE TABLE konto_ruecksetzungen (
        token_digest VARCHAR(64) NOT NULL,
        benutzer_id INTEGER NOT NULL,
        erteilt_von INTEGER NOT NULL,
        erstellt_am DATETIME NOT NULL,
        gueltig_bis DATETIME NOT NULL,
        verbraucht_am DATETIME,
        widerrufen_am DATETIME,
        PRIMARY KEY (token_digest),
        FOREIGN KEY(benutzer_id) REFERENCES benutzer (id) ON DELETE RESTRICT,
        FOREIGN KEY(erteilt_von) REFERENCES benutzer (id) ON DELETE RESTRICT
    )
    """,
    """
    CREATE TABLE "darlehen" (
        id INTEGER NOT NULL,
        immobilie_id INTEGER NOT NULL,
        kreditgeber VARCHAR NOT NULL,
        ursprungsbetrag NUMERIC(12, 2) NOT NULL,
        restschuld NUMERIC(12, 2),
        zinssatz FLOAT,
        laufzeit_beginn DATE,
        laufzeitende DATE,
        end_zinsbindung DATE,
        tilgungsmodalitaet VARCHAR,
        erwerb_id INTEGER, art VARCHAR, rate NUMERIC(12, 2), anfaengliche_tilgung NUMERIC(12, 2), tilgungsfreie_monate INTEGER, zinsmethode VARCHAR, erste_rate_am DATE, abgeloest_am DATE, assistent_anfrage_id VARCHAR(32), kreditgeber_art VARCHAR DEFAULT 'bank' NOT NULL, glaeubiger_anschrift TEXT, vertragsdatum DATE,
        PRIMARY KEY (id),
        CONSTRAINT fk_darlehen_erwerb_id FOREIGN KEY(erwerb_id) REFERENCES erwerbe (id),
        FOREIGN KEY(immobilie_id) REFERENCES immobilien (id)
    )
    """,
    """
    CREATE TABLE "einheiten" (
        id INTEGER NOT NULL,
        immobilie_id INTEGER NOT NULL,
        typ VARCHAR NOT NULL,
        flaeche FLOAT,
        zimmeranzahl INTEGER,
        bezeichnung VARCHAR,
        erwerb_id INTEGER,
        kaufpreisanteil NUMERIC(12, 2),
        mea_zaehler NUMERIC(18, 6),
        mea_nenner NUMERIC(18, 6),
        grundsteuer_aktenzeichen VARCHAR,
        titelbild_dokument_id INTEGER,
        PRIMARY KEY (id),
        CONSTRAINT fk_einheiten_erwerb_id FOREIGN KEY(erwerb_id) REFERENCES erwerbe (id),
        FOREIGN KEY(immobilie_id) REFERENCES immobilien (id)
    )
    """,
    """
    CREATE TABLE ruecklagen (
        id INTEGER NOT NULL,
        immobilie_id INTEGER NOT NULL,
        name VARCHAR NOT NULL,
        zweck VARCHAR NOT NULL,
        zufuehrung_art VARCHAR NOT NULL,
        zufuehrung_wert NUMERIC(12, 2) NOT NULL,
        beginn DATE NOT NULL,
        ende DATE,
        anfangsbestand NUMERIC(12, 2) NOT NULL,
        zielbestand NUMERIC(12, 2),
        konto_bezeichnung VARCHAR,
        notiz TEXT,
        PRIMARY KEY (id),
        CONSTRAINT fk_ruecklagen_immobilie FOREIGN KEY(immobilie_id) REFERENCES immobilien (id)
    )
    """,
    """
    CREATE TABLE bank_importlaeufe (
        id INTEGER NOT NULL,
        bankkonto_id INTEGER NOT NULL,
        zeitpunkt DATETIME NOT NULL,
        dateiname VARCHAR,
        sha256 VARCHAR(64) NOT NULL,
        groesse INTEGER NOT NULL,
        profil_json TEXT NOT NULL,
        zeilen INTEGER NOT NULL,
        importiert INTEGER NOT NULL,
        dubletten INTEGER NOT NULL,
        fehler INTEGER NOT NULL,
        status VARCHAR NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT fk_bank_importlaeufe_konto FOREIGN KEY(bankkonto_id) REFERENCES bankkonten (id)
    )
    """,
    """
    CREATE TABLE bankkonto_inhaber (
        bankkonto_id INTEGER NOT NULL,
        eigentuemer_id INTEGER NOT NULL,
        PRIMARY KEY (bankkonto_id, eigentuemer_id),
        CONSTRAINT fk_bki_konto FOREIGN KEY(bankkonto_id) REFERENCES bankkonten (id) ON DELETE CASCADE,
        CONSTRAINT fk_bki_eigentuemer FOREIGN KEY(eigentuemer_id) REFERENCES eigentuemer (id)
    )
    """,
    """
    CREATE TABLE bankkonto_inhaberschaften (
        id INTEGER NOT NULL,
        bankkonto_id INTEGER,
        eigentuemer_id INTEGER NOT NULL,
        erteilt_von INTEGER NOT NULL,
        von DATE NOT NULL,
        bis DATE,
        grundlage TEXT NOT NULL,
        erstellt_am DATETIME NOT NULL,
        widerrufen_am DATETIME,
        PRIMARY KEY (id),
        CONSTRAINT ck_bankkonto_inhaberschaft_zeitraum CHECK (bis IS NULL OR bis >= von),
        FOREIGN KEY(bankkonto_id) REFERENCES bankkonten (id) ON DELETE SET NULL,
        FOREIGN KEY(eigentuemer_id) REFERENCES eigentuemer (id) ON DELETE RESTRICT,
        FOREIGN KEY(erteilt_von) REFERENCES benutzer (id) ON DELETE RESTRICT
    )
    """,
    """
    CREATE TABLE benutzer_eigentuemer (
        id INTEGER NOT NULL,
        benutzer_id INTEGER NOT NULL,
        eigentuemer_id INTEGER NOT NULL,
        gueltig_ab DATE NOT NULL,
        gueltig_bis DATE,
        daten_ab DATE,
        daten_bis DATE,
        widerrufen_am DATETIME,
        PRIMARY KEY (id),
        CONSTRAINT ck_benutzer_eigentuemer_gueltig CHECK (gueltig_bis IS NULL OR gueltig_bis >= gueltig_ab),
        CONSTRAINT ck_benutzer_eigentuemer_daten CHECK (daten_ab IS NULL OR daten_bis IS NULL OR daten_bis >= daten_ab),
        FOREIGN KEY(benutzer_id) REFERENCES benutzer (id) ON DELETE RESTRICT,
        FOREIGN KEY(eigentuemer_id) REFERENCES eigentuemer (id) ON DELETE RESTRICT
    )
    """,
    """
    CREATE TABLE benutzer_rollen (
        benutzer_id INTEGER NOT NULL,
        rolle VARCHAR(32) NOT NULL,
        PRIMARY KEY (benutzer_id, rolle),
        FOREIGN KEY(benutzer_id) REFERENCES benutzer (id) ON DELETE RESTRICT,
        FOREIGN KEY(rolle) REFERENCES rollen (schluessel) ON DELETE RESTRICT
    )
    """,
    """
    CREATE TABLE mietwert_objekte (
        immobilie_id INTEGER NOT NULL,
        ort_id INTEGER,
        art VARCHAR(10),
        wert NUMERIC(12, 6), marktmiete_qm NUMERIC(10, 2),
        PRIMARY KEY (immobilie_id),
        FOREIGN KEY(immobilie_id) REFERENCES immobilien (id) ON DELETE CASCADE,
        FOREIGN KEY(ort_id) REFERENCES mietwert_orte (id)
    )
    """,
    """
    CREATE TABLE sicherung_laeufe (
        id INTEGER NOT NULL,
        art VARCHAR NOT NULL,
        ausloeser VARCHAR NOT NULL,
        ziel_id INTEGER,
        ziel_name VARCHAR,
        gestartet_am DATETIME NOT NULL,
        beendet_am DATETIME,
        status VARCHAR NOT NULL,
        meldung TEXT,
        snapshot VARCHAR,
        dateien INTEGER,
        bytes INTEGER,
        PRIMARY KEY (id),
        CONSTRAINT fk_sicherung_laeufe_ziel FOREIGN KEY(ziel_id) REFERENCES sicherung_ziele (id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE steuer_abschnittsbestaetigungen (
        id INTEGER NOT NULL,
        kreis_id INTEGER NOT NULL,
        jahr INTEGER NOT NULL,
        version VARCHAR(64) NOT NULL,
        bestaetigt BOOLEAN NOT NULL,
        aktiv BOOLEAN NOT NULL,
        PRIMARY KEY (id),
        FOREIGN KEY(kreis_id) REFERENCES steuer_zurechnungskreise (id)
    )
    """,
    """
    CREATE TABLE steuer_beteiligungen (
        id INTEGER NOT NULL,
        kreis_id INTEGER NOT NULL,
        eigentuemer_id INTEGER NOT NULL,
        rolle VARCHAR NOT NULL,
        zaehler INTEGER NOT NULL,
        nenner INTEGER NOT NULL,
        gueltig_ab DATE NOT NULL,
        gueltig_bis DATE,
        beschraenkt_steuerpflichtig BOOLEAN NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT ck_steuer_beteiligungen_bruch CHECK (nenner > 0 AND zaehler > 0 AND zaehler <= nenner),
        CONSTRAINT ck_steuer_beteiligungen_zeitraum CHECK (gueltig_bis IS NULL OR gueltig_bis >= gueltig_ab),
        CONSTRAINT uq_steuer_beteiligungen_person_beginn UNIQUE (kreis_id, eigentuemer_id, gueltig_ab),
        CONSTRAINT fk_steuer_beteiligungen_kreis_id FOREIGN KEY(kreis_id) REFERENCES steuer_zurechnungskreise (id),
        CONSTRAINT fk_steuer_beteiligungen_eigentuemer_id FOREIGN KEY(eigentuemer_id) REFERENCES eigentuemer (id)
    )
    """,
    """
    CREATE TABLE steuer_jahresabschluesse (
        id INTEGER NOT NULL,
        kreis_id INTEGER NOT NULL,
        jahr INTEGER NOT NULL,
        version VARCHAR(64) NOT NULL,
        bestaetigt_am DATETIME NOT NULL,
        ersetzt_am DATETIME,
        daten TEXT NOT NULL,
        PRIMARY KEY (id),
        FOREIGN KEY(kreis_id) REFERENCES steuer_zurechnungskreise (id)
    )
    """,
    """
    CREATE TABLE steuer_jahresbestaetigungen (
        id INTEGER NOT NULL,
        kreis_id INTEGER NOT NULL,
        jahr INTEGER NOT NULL,
        bestaetigt_am DATETIME NOT NULL,
        version VARCHAR(64) NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT uq_steuer_jahresbestaetigungen_kreis_jahr UNIQUE (kreis_id, jahr),
        CONSTRAINT fk_steuer_jahresbestaetigungen_kreis_id FOREIGN KEY(kreis_id) REFERENCES steuer_zurechnungskreise (id)
    )
    """,
    """
    CREATE TABLE steuer_jahrespools (
        id INTEGER NOT NULL,
        kreis_id INTEGER NOT NULL,
        jahr INTEGER NOT NULL,
        vereinbart_am DATE NOT NULL,
        begruendung TEXT NOT NULL,
        dokument_id INTEGER,
        bestaetigt BOOLEAN NOT NULL,
        aktiv BOOLEAN NOT NULL,
        PRIMARY KEY (id),
        FOREIGN KEY(kreis_id) REFERENCES steuer_zurechnungskreise (id),
        FOREIGN KEY(dokument_id) REFERENCES dokumente (id)
    )
    """,
    """
    CREATE TABLE steuer_objektkostenschluessel (
        id INTEGER NOT NULL,
        kreis_id INTEGER NOT NULL,
        immobilie_id INTEGER NOT NULL,
        jahr INTEGER NOT NULL,
        grundlage VARCHAR NOT NULL,
        zaehler INTEGER,
        nenner INTEGER,
        bestaetigt BOOLEAN NOT NULL,
        begruendung TEXT,
        PRIMARY KEY (id),
        CONSTRAINT uq_steuer_objektkostenschluessel_kreis_objekt_jahr UNIQUE (kreis_id, immobilie_id, jahr),
        CONSTRAINT ck_steuer_objektkostenschluessel_grundlage CHECK (grundlage IN ('flaeche', 'mea', 'manuell')),
        CONSTRAINT ck_steuer_objektkostenschluessel_bruch CHECK ((grundlage = 'manuell' AND zaehler IS NOT NULL AND nenner IS NOT NULL AND nenner > 0 AND zaehler >= 0 AND zaehler <= nenner) OR (grundlage <> 'manuell' AND zaehler IS NULL AND nenner IS NULL)),
        CONSTRAINT fk_steuer_objektkostenschluessel_kreis_id FOREIGN KEY(kreis_id) REFERENCES steuer_zurechnungskreise (id),
        CONSTRAINT fk_steuer_objektkostenschluessel_immobilie_id FOREIGN KEY(immobilie_id) REFERENCES immobilien (id)
    )
    """,
    """
    CREATE TABLE steuer_sonderposten (
        id INTEGER NOT NULL,
        kreis_id INTEGER NOT NULL,
        eigentuemer_id INTEGER NOT NULL,
        jahr INTEGER NOT NULL,
        datum DATE NOT NULL,
        betrag NUMERIC(12, 2) NOT NULL,
        rolle VARCHAR NOT NULL,
        kategorie VARCHAR NOT NULL,
        begruendung TEXT NOT NULL,
        dokument_id INTEGER NOT NULL,
        bestaetigt BOOLEAN NOT NULL,
        aktiv BOOLEAN NOT NULL,
        keine_dublette BOOLEAN NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT ck_steuer_sonderposten_0 CHECK (betrag <> 0),
        CONSTRAINT ck_steuer_sonderposten_1 CHECK (rolle IN ('sonderwerbungskosten','sondereinnahme')),
        FOREIGN KEY(kreis_id) REFERENCES steuer_zurechnungskreise (id),
        FOREIGN KEY(eigentuemer_id) REFERENCES eigentuemer (id),
        FOREIGN KEY(dokument_id) REFERENCES dokumente (id)
    )
    """,
    """
    CREATE TABLE steuer_verfahren (
        id INTEGER NOT NULL,
        kreis_id INTEGER NOT NULL,
        jahr INTEGER NOT NULL,
        status VARCHAR NOT NULL,
        aktenzeichen VARCHAR,
        begruendung TEXT,
        kg_verlustbeschraenkung_nicht_relevant BOOLEAN NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT uq_steuer_verfahren_kreis_jahr UNIQUE (kreis_id, jahr),
        CONSTRAINT ck_steuer_verfahren_status CHECK (status IN ('ungeklaert', 'feststellung', 'entbehrlich_bestaetigt', 'einzel')),
        CONSTRAINT fk_steuer_verfahren_kreis_id FOREIGN KEY(kreis_id) REFERENCES steuer_zurechnungskreise (id)
    )
    """,
    """
    CREATE TABLE steuer_verteilregeln (
        id INTEGER NOT NULL,
        kreis_id INTEGER NOT NULL,
        jahr INTEGER NOT NULL,
        art VARCHAR NOT NULL,
        vereinbart_am DATE,
        dokument_id INTEGER,
        begruendung TEXT,
        bestaetigt BOOLEAN NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT uq_steuer_verteilregeln_kreis_jahr UNIQUE (kreis_id, jahr),
        CONSTRAINT ck_steuer_verteilregeln_art CHECK (art IN ('beteiligungsquote', 'vereinbart')),
        CONSTRAINT fk_steuer_verteilregeln_kreis_id FOREIGN KEY(kreis_id) REFERENCES steuer_zurechnungskreise (id),
        CONSTRAINT fk_steuer_verteilregeln_dokument_id FOREIGN KEY(dokument_id) REFERENCES dokumente (id)
    )
    """,
    """
    CREATE TABLE darlehen_auszahlungen (
        id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
        darlehen_id INTEGER NOT NULL,
        datum DATE NOT NULL,
        betrag NUMERIC(12, 2) NOT NULL,
        notiz VARCHAR,
        CONSTRAINT fk_auszahlung_darlehen FOREIGN KEY(darlehen_id) REFERENCES darlehen (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE darlehen_ratenaenderungen (
        id INTEGER NOT NULL,
        darlehen_id INTEGER NOT NULL,
        art VARCHAR(30) NOT NULL,
        ab DATE NOT NULL,
        bis DATE,
        rate NUMERIC(12, 2),
        notiz TEXT,
        dokument_id INTEGER,
        erstellt_am DATETIME NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT fk_dr_darlehen FOREIGN KEY(darlehen_id) REFERENCES darlehen (id) ON DELETE CASCADE,
        CONSTRAINT fk_dr_dokument FOREIGN KEY(dokument_id) REFERENCES dokumente (id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE "erwerb_nebenkosten" (
        id INTEGER NOT NULL,
        erwerb_id INTEGER NOT NULL,
        art VARCHAR NOT NULL,
        bezeichnung VARCHAR,
        betrag NUMERIC(12, 2),
        status VARCHAR DEFAULT 'rechnung' NOT NULL,
        traeger VARCHAR DEFAULT 'kaeufer' NOT NULL,
        steuer VARCHAR DEFAULT 'anschaffung' NOT NULL,
        schaetz_satz NUMERIC(6, 3),
        beleg_dokument_id INTEGER,
        notiz TEXT,
        darlehen_id INTEGER, bezahlt_am DATE,
        PRIMARY KEY (id),
        CONSTRAINT fk_erwerb_nebenkosten_erwerb FOREIGN KEY(erwerb_id) REFERENCES erwerbe (id) ON DELETE CASCADE,
        CONSTRAINT fk_erwerb_nebenkosten_beleg FOREIGN KEY(beleg_dokument_id) REFERENCES dokumente (id) ON DELETE SET NULL,
        CONSTRAINT fk_erwerb_nebenkosten_darlehen FOREIGN KEY(darlehen_id) REFERENCES darlehen (id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE "objekt_aenderungen" (
        id INTEGER NOT NULL,
        immobilie_id INTEGER,
        beleg_freigabe_id INTEGER NOT NULL,
        erfasst_von INTEGER NOT NULL,
        erfasst_fuer INTEGER,
        version VARCHAR(32) NOT NULL,
        bisher TEXT NOT NULL,
        vorschlag TEXT NOT NULL,
        beteiligung TEXT NOT NULL,
        status VARCHAR(16) NOT NULL,
        erfasst_am DATETIME NOT NULL,
        erledigt_am DATETIME,
        darlehen_id INTEGER,
        ziel_typ VARCHAR(16) DEFAULT 'stammdaten' NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT ck_objekt_aenderung_status CHECK (status IN ('offen', 'wirksam', 'veraltet', 'widerrufen')),
        CONSTRAINT ck_objekt_aenderung_ziel CHECK ((ziel_typ = 'stammdaten' AND darlehen_id IS NULL) OR (ziel_typ = 'darlehen' AND darlehen_id IS NOT NULL) OR (ziel_typ = 'darlehen_anlegen' AND ((status = 'wirksam' AND darlehen_id IS NOT NULL) OR (status <> 'wirksam' AND darlehen_id IS NULL)))),
        FOREIGN KEY(beleg_freigabe_id) REFERENCES dokument_freigaben (id) ON DELETE RESTRICT,
        FOREIGN KEY(immobilie_id) REFERENCES immobilien (id) ON DELETE SET NULL,
        UNIQUE (version),
        FOREIGN KEY(darlehen_id) REFERENCES darlehen (id),
        FOREIGN KEY(erfasst_von) REFERENCES benutzer (id) ON DELETE RESTRICT,
        FOREIGN KEY(erfasst_fuer) REFERENCES eigentuemer (id) ON DELETE RESTRICT
    )
    """,
    """
    CREATE TABLE "sondertilgungen" (
        id INTEGER NOT NULL,
        darlehen_id INTEGER NOT NULL,
        datum DATE NOT NULL,
        betrag NUMERIC(12, 2) NOT NULL,
        quelle VARCHAR,
        PRIMARY KEY (id),
        FOREIGN KEY(darlehen_id) REFERENCES darlehen (id)
    )
    """,
    """
    CREATE TABLE "tilgungsplaene" (
        id INTEGER NOT NULL,
        darlehen_id INTEGER NOT NULL,
        datum DATE NOT NULL,
        rate NUMERIC(12, 2) NOT NULL,
        zinsanteil NUMERIC(12, 2),
        tilgungsanteil NUMERIC(12, 2),
        restschuld NUMERIC(12, 2),
        PRIMARY KEY (id),
        FOREIGN KEY(darlehen_id) REFERENCES darlehen (id)
    )
    """,
    """
    CREATE TABLE zinsperioden (
        id INTEGER NOT NULL,
        darlehen_id INTEGER NOT NULL,
        beginn DATE NOT NULL,
        ende DATE NOT NULL,
        zinssatz FLOAT NOT NULL, rate NUMERIC(12, 2),
        PRIMARY KEY (id),
        FOREIGN KEY(darlehen_id) REFERENCES darlehen (id)
    )
    """,
    """
    CREATE TABLE anschaffungspruefungen (
        id INTEGER NOT NULL,
        erwerb_id INTEGER NOT NULL,
        einheit_id INTEGER NOT NULL,
        gebaeudeanschaffung NUMERIC(12, 2),
        stichtag DATE,
        beginnart VARCHAR(14),
        beleg_id INTEGER,
        grundlage TEXT,
        PRIMARY KEY (id),
        CONSTRAINT uq_anschaffungspruefung_erwerb_einheit UNIQUE (erwerb_id, einheit_id),
        FOREIGN KEY(erwerb_id) REFERENCES erwerbe (id),
        FOREIGN KEY(einheit_id) REFERENCES einheiten (id),
        FOREIGN KEY(beleg_id) REFERENCES dokumente (id)
    )
    """,
    """
    CREATE TABLE bankkonto_einheiten (
        bankkonto_id INTEGER NOT NULL,
        einheit_id INTEGER NOT NULL,
        PRIMARY KEY (bankkonto_id, einheit_id),
        CONSTRAINT fk_bke_konto FOREIGN KEY(bankkonto_id) REFERENCES bankkonten (id) ON DELETE CASCADE,
        CONSTRAINT fk_bke_einheit FOREIGN KEY(einheit_id) REFERENCES einheiten (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE "bewertungen" (
        id INTEGER NOT NULL,
        immobilie_id INTEGER NOT NULL,
        datum DATE NOT NULL,
        methode VARCHAR NOT NULL,
        betrag NUMERIC(12, 2) NOT NULL,
        quelle VARCHAR,
        notizen TEXT,
        einheit_id INTEGER,
        PRIMARY KEY (id),
        CONSTRAINT fk_bewertungen_einheit FOREIGN KEY(einheit_id) REFERENCES einheiten (id),
        FOREIGN KEY(immobilie_id) REFERENCES immobilien (id)
    )
    """,
    """
    CREATE TABLE "buchungen" (
        id INTEGER NOT NULL,
        immobilie_id INTEGER NOT NULL,
        einheit_id INTEGER,
        datum DATE NOT NULL,
        betrag NUMERIC(12, 2) NOT NULL,
        typ VARCHAR NOT NULL,
        kategorie VARCHAR,
        beschreibung TEXT,
        dokument_id INTEGER,
        PRIMARY KEY (id),
        FOREIGN KEY(dokument_id) REFERENCES dokumente (id),
        FOREIGN KEY(einheit_id) REFERENCES einheiten (id),
        FOREIGN KEY(immobilie_id) REFERENCES immobilien (id)
    )
    """,
    """
    CREATE TABLE darlehen_einheiten (
        darlehen_id INTEGER NOT NULL,
        einheit_id INTEGER NOT NULL,
        PRIMARY KEY (darlehen_id, einheit_id),
        CONSTRAINT fk_dle_darlehen FOREIGN KEY(darlehen_id) REFERENCES darlehen (id) ON DELETE CASCADE,
        CONSTRAINT fk_dle_einheit FOREIGN KEY(einheit_id) REFERENCES einheiten (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE dokument_freigabe_einheiten (
        id INTEGER NOT NULL,
        freigabe_id INTEGER NOT NULL,
        einheit_id INTEGER,
        PRIMARY KEY (id),
        FOREIGN KEY(freigabe_id) REFERENCES dokument_freigaben (id) ON DELETE CASCADE,
        FOREIGN KEY(einheit_id) REFERENCES einheiten (id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE eigentumsanteile (
        id INTEGER NOT NULL,
        einheit_id INTEGER NOT NULL,
        eigentuemer_id INTEGER NOT NULL,
        zaehler INTEGER NOT NULL,
        nenner INTEGER NOT NULL,
        gueltig_ab DATE NOT NULL,
        gueltig_bis DATE,
        erwerb_id INTEGER,
        PRIMARY KEY (id),
        CONSTRAINT fk_eigentumsanteile_einheit FOREIGN KEY(einheit_id) REFERENCES einheiten (id),
        CONSTRAINT fk_eigentumsanteile_eigentuemer FOREIGN KEY(eigentuemer_id) REFERENCES eigentuemer (id),
        CONSTRAINT fk_eigentumsanteile_erwerb FOREIGN KEY(erwerb_id) REFERENCES erwerbe (id)
    )
    """,
    """
    CREATE TABLE einheit_bankangaben (
        einheit_id INTEGER NOT NULL,
        art VARCHAR(10),
        wert NUMERIC(12, 6),
        marktmiete_qm NUMERIC(10, 2),
        besonderheit TEXT,
        PRIMARY KEY (einheit_id),
        FOREIGN KEY(einheit_id) REFERENCES einheiten (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE kosten_vorlagen (
        id INTEGER NOT NULL,
        bezeichnung VARCHAR NOT NULL,
        immobilie_id INTEGER NOT NULL,
        einheit_id INTEGER,
        lieferant VARCHAR,
        turnus VARCHAR NOT NULL,
        erster_termin DATE NOT NULL,
        letzter_termin DATE, gruppe_id INTEGER REFERENCES ausgabengruppen (id),
        PRIMARY KEY (id),
        CONSTRAINT fk_vorlagen_immobilie FOREIGN KEY(immobilie_id) REFERENCES immobilien (id),
        CONSTRAINT fk_vorlagen_einheit FOREIGN KEY(einheit_id) REFERENCES einheiten (id)
    )
    """,
    """
    CREATE TABLE massnahmen (
        id INTEGER NOT NULL,
        titel VARCHAR NOT NULL,
        immobilie_id INTEGER NOT NULL,
        einheit_id INTEGER,
        status VARCHAR NOT NULL,
        gemeldet_am DATE NOT NULL,
        beauftragt_am DATE,
        erledigt_am DATE,
        dienstleister VARCHAR,
        beschreibung TEXT,
        budget NUMERIC(12, 2),
        PRIMARY KEY (id),
        CONSTRAINT fk_massnahmen_immobilie FOREIGN KEY(immobilie_id) REFERENCES immobilien (id),
        CONSTRAINT fk_massnahmen_einheit FOREIGN KEY(einheit_id) REFERENCES einheiten (id)
    )
    """,
    """
    CREATE TABLE "mietvertraege" (
        id INTEGER NOT NULL,
        einheit_id INTEGER NOT NULL,
        startdatum DATE NOT NULL,
        enddatum DATE,
        miete_brutto NUMERIC(12, 2),
        dokumente TEXT,
        faelligkeitstag INTEGER,
        konto_ab DATE,
        anfangssaldo NUMERIC(12, 2),
        anfangssaldo_kommentar TEXT,
        kuendigung_zum DATE,
        kuendigung_eingang DATE,
        kuendigung_durch VARCHAR,
        kuendigung_notiz TEXT,
        mietart VARCHAR DEFAULT 'standard' NOT NULL,
        nebenkosten_art VARCHAR DEFAULT 'vorauszahlung' NOT NULL,
        index_basis_monat DATE,
        index_basis_wert NUMERIC(8, 2),
        index_basisjahr INTEGER,
        abschluss_am DATE,
        PRIMARY KEY (id),
        FOREIGN KEY(einheit_id) REFERENCES einheiten (id)
    )
    """,
    """
    CREATE TABLE "sanierungsprojekte" (
        id INTEGER NOT NULL,
        einheit_id INTEGER NOT NULL,
        titel VARCHAR NOT NULL,
        beschreibung TEXT,
        status VARCHAR,
        budget_geplant NUMERIC(12, 2),
        budget_ist NUMERIC(12, 2),
        startdatum DATE,
        enddatum DATE,
        PRIMARY KEY (id),
        FOREIGN KEY(einheit_id) REFERENCES einheiten (id)
    )
    """,
    """
    CREATE TABLE steuer_afa_tranchen (
        id INTEGER NOT NULL,
        kreis_id INTEGER NOT NULL,
        eigentuemer_id INTEGER NOT NULL,
        einheit_id INTEGER NOT NULL,
        erwerb_id INTEGER,
        art VARCHAR NOT NULL,
        gruppe VARCHAR,
        basis NUMERIC(12, 2) NOT NULL,
        satz NUMERIC(4, 2) NOT NULL,
        beginn DATE NOT NULL,
        ende DATE,
        bisherige_afa NUMERIC(12, 2),
        ergaenzung BOOLEAN NOT NULL,
        begruendung TEXT NOT NULL,
        dokument_id INTEGER NOT NULL,
        bestaetigt BOOLEAN NOT NULL,
        aktiv BOOLEAN NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT ck_steuer_afa_tranchen_0 CHECK (art IN ('entgeltlich','fortgefuehrt')),
        CONSTRAINT ck_steuer_afa_tranchen_1 CHECK (basis >= 0 AND satz IN (2, 2.5, 3)),
        CONSTRAINT ck_steuer_afa_tranchen_2 CHECK (ende IS NULL OR ende >= beginn),
        CONSTRAINT ck_steuer_afa_tranchen_3 CHECK ((art = 'entgeltlich' AND bisherige_afa IS NULL) OR (art = 'fortgefuehrt' AND bisherige_afa IS NOT NULL AND bisherige_afa >= 0 AND bisherige_afa <= basis)),
        CONSTRAINT ck_steuer_afa_tranchen_4 CHECK (NOT ergaenzung OR art = 'entgeltlich'),
        FOREIGN KEY(kreis_id) REFERENCES steuer_zurechnungskreise (id),
        FOREIGN KEY(eigentuemer_id) REFERENCES eigentuemer (id),
        FOREIGN KEY(einheit_id) REFERENCES einheiten (id),
        FOREIGN KEY(erwerb_id) REFERENCES erwerbe (id) ON DELETE SET NULL,
        FOREIGN KEY(dokument_id) REFERENCES dokumente (id)
    )
    """,
    """
    CREATE TABLE steuer_kreis_einheiten (
        id INTEGER NOT NULL,
        kreis_id INTEGER NOT NULL,
        einheit_id INTEGER NOT NULL,
        gueltig_ab DATE NOT NULL,
        gueltig_bis DATE,
        selbstgenutzt BOOLEAN NOT NULL,
        afa_status VARCHAR NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT ck_steuer_kreis_einheiten_zeitraum CHECK (gueltig_bis IS NULL OR gueltig_bis >= gueltig_ab),
        CONSTRAINT ck_steuer_kreis_einheiten_afa_status CHECK (afa_status IN ('ungeklaert', 'gemeinsam', 'keine')),
        CONSTRAINT uq_steuer_kreis_einheiten_einheit_beginn UNIQUE (einheit_id, gueltig_ab),
        CONSTRAINT fk_steuer_kreis_einheiten_kreis_id FOREIGN KEY(kreis_id) REFERENCES steuer_zurechnungskreise (id),
        CONSTRAINT fk_steuer_kreis_einheiten_einheit_id FOREIGN KEY(einheit_id) REFERENCES einheiten (id)
    )
    """,
    """
    CREATE TABLE bank_umsaetze (
        id INTEGER NOT NULL,
        bankkonto_id INTEGER NOT NULL,
        importlauf_id INTEGER NOT NULL,
        quellzeile INTEGER NOT NULL,
        buchungstag DATE NOT NULL,
        valuta DATE,
        betrag NUMERIC(12, 2) NOT NULL,
        saldo NUMERIC(12, 2),
        waehrung VARCHAR(3) NOT NULL,
        gegenpartei VARCHAR,
        gegen_iban VARCHAR,
        verwendungszweck TEXT,
        bank_id VARCHAR,
        fingerprint VARCHAR(64) NOT NULL,
        status VARCHAR NOT NULL,
        hinweis TEXT,
        PRIMARY KEY (id),
        CONSTRAINT fk_bank_umsaetze_konto FOREIGN KEY(bankkonto_id) REFERENCES bankkonten (id),
        CONSTRAINT fk_bank_umsaetze_lauf FOREIGN KEY(importlauf_id) REFERENCES bank_importlaeufe (id)
    )
    """,
    """
    CREATE TABLE q5_feld_freigaben (
        id INTEGER NOT NULL,
        abschluss_id INTEGER NOT NULL,
        benutzer_id INTEGER NOT NULL,
        eigentuemer_id INTEGER,
        feld VARCHAR(32) NOT NULL,
        zweck TEXT NOT NULL,
        grundlage TEXT NOT NULL,
        gueltig_ab DATE NOT NULL,
        gueltig_bis DATE,
        erteilt_von INTEGER NOT NULL,
        erstellt_am DATETIME NOT NULL,
        widerrufen_am DATETIME,
        PRIMARY KEY (id),
        CONSTRAINT ck_q5_feld_freigabe_zeitraum CHECK (gueltig_bis IS NULL OR gueltig_bis >= gueltig_ab),
        FOREIGN KEY(abschluss_id) REFERENCES steuer_jahresabschluesse (id) ON DELETE RESTRICT,
        FOREIGN KEY(benutzer_id) REFERENCES benutzer (id) ON DELETE RESTRICT,
        FOREIGN KEY(eigentuemer_id) REFERENCES eigentuemer (id) ON DELETE RESTRICT,
        FOREIGN KEY(erteilt_von) REFERENCES benutzer (id) ON DELETE RESTRICT
    )
    """,
    """
    CREATE TABLE steuer_jahrespoolquoten (
        id INTEGER NOT NULL,
        pool_id INTEGER NOT NULL,
        eigentuemer_id INTEGER NOT NULL,
        zaehler INTEGER NOT NULL,
        nenner INTEGER NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT ck_steuer_jahrespoolquoten_0 CHECK (nenner > 0 AND zaehler >= 0 AND zaehler <= nenner),
        CONSTRAINT uq_steuer_jahrespoolquoten_0 UNIQUE (pool_id, eigentuemer_id),
        FOREIGN KEY(pool_id) REFERENCES steuer_jahrespools (id),
        FOREIGN KEY(eigentuemer_id) REFERENCES eigentuemer (id)
    )
    """,
    """
    CREATE TABLE steuer_verteilquoten (
        id INTEGER NOT NULL,
        regel_id INTEGER NOT NULL,
        eigentuemer_id INTEGER NOT NULL,
        zaehler INTEGER NOT NULL,
        nenner INTEGER NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT uq_steuer_verteilquoten_regel_person UNIQUE (regel_id, eigentuemer_id),
        CONSTRAINT ck_steuer_verteilquoten_bruch CHECK (nenner > 0 AND zaehler > 0 AND zaehler <= nenner),
        CONSTRAINT fk_steuer_verteilquoten_regel_id FOREIGN KEY(regel_id) REFERENCES steuer_verteilregeln (id),
        CONSTRAINT fk_steuer_verteilquoten_eigentuemer_id FOREIGN KEY(eigentuemer_id) REFERENCES eigentuemer (id)
    )
    """,
    """
    CREATE TABLE objekt_aenderung_bestaetigungen (
        aenderung_id INTEGER NOT NULL,
        eigentuemer_id INTEGER NOT NULL,
        bestaetigt_von INTEGER,
        bestaetigt_am DATETIME,
        PRIMARY KEY (aenderung_id, eigentuemer_id),
        FOREIGN KEY(aenderung_id) REFERENCES objekt_aenderungen (id) ON DELETE RESTRICT,
        FOREIGN KEY(eigentuemer_id) REFERENCES eigentuemer (id) ON DELETE RESTRICT,
        FOREIGN KEY(bestaetigt_von) REFERENCES benutzer (id) ON DELETE RESTRICT
    )
    """,
    """
    CREATE TABLE kosten_vorlage_positionen (
        id INTEGER NOT NULL,
        vorlage_id INTEGER NOT NULL,
        kategorie VARCHAR NOT NULL,
        eigene_kategorie_id INTEGER,
        betrag NUMERIC(12, 2) NOT NULL,
        umlagefaehig BOOLEAN NOT NULL,
        text VARCHAR,
        PRIMARY KEY (id),
        CONSTRAINT fk_vorlage_positionen_vorlage FOREIGN KEY(vorlage_id) REFERENCES kosten_vorlagen (id),
        CONSTRAINT fk_vorlage_positionen_eigene FOREIGN KEY(eigene_kategorie_id) REFERENCES eigene_kategorien (id)
    )
    """,
    """
    CREATE TABLE "ausgaben" (
        id INTEGER NOT NULL,
        datum DATE NOT NULL,
        bezahlt_am DATE,
        lieferant VARCHAR,
        rechnungsnummer VARCHAR,
        beschreibung TEXT,
        immobilie_id INTEGER NOT NULL,
        einheit_id INTEGER,
        erwerb_id INTEGER,
        leistung_von DATE,
        leistung_bis DATE,
        dokument_id INTEGER,
        vorlage_id INTEGER,
        vorlage_termin DATE,
        massnahme_id INTEGER,
        darlehen_id INTEGER, gruppe_id INTEGER REFERENCES ausgabengruppen (id), skonto NUMERIC(12, 2),
        PRIMARY KEY (id),
        CONSTRAINT fk_ausgaben_vorlage FOREIGN KEY(vorlage_id) REFERENCES kosten_vorlagen (id),
        CONSTRAINT fk_ausgaben_immobilie FOREIGN KEY(immobilie_id) REFERENCES immobilien (id),
        CONSTRAINT fk_ausgaben_massnahme FOREIGN KEY(massnahme_id) REFERENCES massnahmen (id),
        CONSTRAINT fk_ausgaben_dokument FOREIGN KEY(dokument_id) REFERENCES dokumente (id),
        CONSTRAINT fk_ausgaben_erwerb FOREIGN KEY(erwerb_id) REFERENCES erwerbe (id),
        CONSTRAINT fk_ausgaben_einheit FOREIGN KEY(einheit_id) REFERENCES einheiten (id),
        CONSTRAINT fk_ausgaben_darlehen FOREIGN KEY(darlehen_id) REFERENCES darlehen (id)
    )
    """,
    """
    CREATE TABLE massnahme_angebote (
        id INTEGER NOT NULL,
        massnahme_id INTEGER NOT NULL,
        anbieter VARCHAR NOT NULL,
        gewerk VARCHAR,
        betrag NUMERIC(12, 2) NOT NULL,
        datum DATE,
        angenommen BOOLEAN NOT NULL,
        dokument_id INTEGER,
        PRIMARY KEY (id),
        CONSTRAINT fk_angebote_massnahme FOREIGN KEY(massnahme_id) REFERENCES massnahmen (id),
        CONSTRAINT fk_angebote_dokument FOREIGN KEY(dokument_id) REFERENCES dokumente (id)
    )
    """,
    """
    CREATE TABLE "mietkonditionen" (
        id INTEGER NOT NULL,
        mietvertrag_id INTEGER NOT NULL,
        gueltig_ab DATE NOT NULL,
        gueltig_bis DATE,
        kaltmiete NUMERIC(12, 2),
        nk_vorauszahlung NUMERIC(12, 2),
        stellplatzmiete NUMERIC(12, 2),
        kommentar VARCHAR,
        dokument_id INTEGER,
        PRIMARY KEY (id),
        CONSTRAINT fk_mietkonditionen_dokument_id FOREIGN KEY(dokument_id) REFERENCES dokumente (id),
        FOREIGN KEY(mietvertrag_id) REFERENCES mietvertraege (id)
    )
    """,
    """
    CREATE TABLE mietvertrag_einheiten (
        mietvertrag_id INTEGER NOT NULL,
        einheit_id INTEGER NOT NULL,
        PRIMARY KEY (mietvertrag_id, einheit_id),
        CONSTRAINT fk_mve_mietvertrag FOREIGN KEY(mietvertrag_id) REFERENCES mietvertraege (id),
        CONSTRAINT fk_mve_einheit FOREIGN KEY(einheit_id) REFERENCES einheiten (id)
    )
    """,
    """
    CREATE TABLE mietvertrag_empfangskonten (
        id INTEGER NOT NULL,
        mietvertrag_id INTEGER NOT NULL,
        bankkonto_id INTEGER NOT NULL,
        gueltig_ab DATE NOT NULL,
        gueltig_bis DATE,
        PRIMARY KEY (id),
        CONSTRAINT uq_empfangskonto_vertrag_ab UNIQUE (mietvertrag_id, gueltig_ab),
        FOREIGN KEY(mietvertrag_id) REFERENCES mietvertraege (id) ON DELETE CASCADE,
        FOREIGN KEY(bankkonto_id) REFERENCES bankkonten (id) ON DELETE RESTRICT
    )
    """,
    """
    CREATE TABLE "mietvertrag_parteien" (
        id INTEGER NOT NULL,
        mietvertrag_id INTEGER NOT NULL,
        mieter_id INTEGER NOT NULL,
        reihenfolge INTEGER NOT NULL,
        eintritt DATE,
        austritt DATE,
        eintritt_dokument_id INTEGER,
        eintritt_notiz TEXT,
        austritt_dokument_id INTEGER,
        austritt_notiz TEXT,
        PRIMARY KEY (id),
        CONSTRAINT uq_mietvertrag_parteien_reihenfolge UNIQUE (mietvertrag_id, reihenfolge),
        FOREIGN KEY(eintritt_dokument_id) REFERENCES dokumente (id),
        FOREIGN KEY(mieter_id) REFERENCES mieter (id),
        FOREIGN KEY(mietvertrag_id) REFERENCES mietvertraege (id),
        FOREIGN KEY(austritt_dokument_id) REFERENCES dokumente (id)
    )
    """,
    """
    CREATE TABLE "angebote" (
        id INTEGER NOT NULL,
        projekt_id INTEGER NOT NULL,
        dienstleister_id INTEGER NOT NULL,
        datei TEXT,
        betrag NUMERIC(12, 2),
        status VARCHAR,
        PRIMARY KEY (id),
        FOREIGN KEY(dienstleister_id) REFERENCES dienstleister (id),
        FOREIGN KEY(projekt_id) REFERENCES sanierungsprojekte (id)
    )
    """,
    """
    CREATE TABLE steuer_afa_abgaenge (
        id INTEGER NOT NULL,
        tranche_id INTEGER NOT NULL,
        ende DATE NOT NULL,
        wahl VARCHAR NOT NULL,
        begruendung TEXT NOT NULL,
        dokument_id INTEGER,
        bestaetigt BOOLEAN NOT NULL,
        aktiv BOOLEAN NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT ck_steuer_afa_abgaenge_0 CHECK (wahl IN ('einschliesslich','ausschliesslich')),
        FOREIGN KEY(tranche_id) REFERENCES steuer_afa_tranchen (id),
        FOREIGN KEY(dokument_id) REFERENCES dokumente (id)
    )
    """,
    """
    CREATE TABLE ausgabe_positionen (
        id INTEGER NOT NULL,
        ausgabe_id INTEGER NOT NULL,
        kategorie VARCHAR NOT NULL,
        eigene_kategorie_id INTEGER,
        betrag NUMERIC(12, 2) NOT NULL,
        umlagefaehig BOOLEAN NOT NULL,
        text VARCHAR, rechnungsbetrag NUMERIC(12, 2),
        PRIMARY KEY (id),
        CONSTRAINT fk_positionen_ausgabe FOREIGN KEY(ausgabe_id) REFERENCES ausgaben (id),
        CONSTRAINT fk_positionen_eigene_kategorie FOREIGN KEY(eigene_kategorie_id) REFERENCES eigene_kategorien (id)
    )
    """,
    """
    CREATE TABLE darlehen_belastungen (
        id INTEGER NOT NULL,
        darlehen_id INTEGER NOT NULL,
        datum DATE NOT NULL,
        betrag NUMERIC(12, 2) NOT NULL,
        art VARCHAR(30) NOT NULL,
        notiz TEXT,
        ausgabe_id INTEGER,
        PRIMARY KEY (id),
        FOREIGN KEY(darlehen_id) REFERENCES darlehen (id) ON DELETE CASCADE,
        FOREIGN KEY(ausgabe_id) REFERENCES ausgaben (id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE "ruecklage_bewegungen" (
        id INTEGER NOT NULL,
        ruecklage_id INTEGER NOT NULL,
        datum DATE NOT NULL,
        typ VARCHAR NOT NULL,
        betrag NUMERIC(12, 2) NOT NULL,
        ausgabe_id INTEGER,
        notiz TEXT,
        ursprungsobjekt_id INTEGER,
        ursprungsausgabe_id INTEGER,
        PRIMARY KEY (id),
        CONSTRAINT fk_ruecklage_bewegungen_ausgabe FOREIGN KEY(ausgabe_id) REFERENCES ausgaben (id),
        CONSTRAINT fk_ruecklage_bewegungen_ruecklage FOREIGN KEY(ruecklage_id) REFERENCES ruecklagen (id),
        CONSTRAINT fk_ruecklage_bewegung_ursprungsobjekt FOREIGN KEY(ursprungsobjekt_id) REFERENCES immobilien (id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE forderungen (
        id INTEGER NOT NULL,
        mietvertrag_id INTEGER NOT NULL,
        monat DATE NOT NULL,
        typ VARCHAR NOT NULL,
        kondition_id INTEGER,
        einheit_id INTEGER,
        betrag NUMERIC(12, 2) NOT NULL,
        faellig_am DATE NOT NULL,
        von DATE NOT NULL,
        bis DATE NOT NULL,
        tage INTEGER NOT NULL,
        tage_im_monat INTEGER NOT NULL,
        erstellt_am DATETIME,
        PRIMARY KEY (id),
        CONSTRAINT uq_forderung_position UNIQUE (mietvertrag_id, monat, typ, kondition_id),
        CONSTRAINT fk_forderungen_mietvertrag FOREIGN KEY(mietvertrag_id) REFERENCES mietvertraege (id),
        CONSTRAINT fk_forderungen_kondition FOREIGN KEY(kondition_id) REFERENCES mietkonditionen (id),
        CONSTRAINT fk_forderungen_einheit FOREIGN KEY(einheit_id) REFERENCES einheiten (id)
    )
    """,
    """
    CREATE TABLE "indexanpassungen" (
        id INTEGER NOT NULL,
        mietvertrag_id INTEGER NOT NULL,
        zugang_am DATE,
        wirksam_ab DATE NOT NULL,
        basisjahr INTEGER NOT NULL,
        index_alt_monat DATE NOT NULL,
        index_alt_wert NUMERIC(8, 2) NOT NULL,
        index_neu_monat DATE NOT NULL,
        index_neu_wert NUMERIC(8, 2) NOT NULL,
        miete_alt NUMERIC(12, 2) NOT NULL,
        miete_neu NUMERIC(12, 2) NOT NULL,
        kondition_id INTEGER,
        notiz TEXT,
        erstellt_am DATETIME NOT NULL,
        historisch BOOLEAN DEFAULT 0 NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT fk_indexanpassungen_kondition FOREIGN KEY(kondition_id) REFERENCES mietkonditionen (id) ON DELETE SET NULL,
        CONSTRAINT fk_indexanpassungen_vertrag FOREIGN KEY(mietvertrag_id) REFERENCES mietvertraege (id)
    )
    """,
    """
    CREATE TABLE kautionsanteile (
        id INTEGER NOT NULL,
        mietvertrag_id INTEGER NOT NULL,
        partei_id INTEGER,
        betrag NUMERIC(12, 2),
        raten INTEGER,
        zahler_art VARCHAR,
        zahler_name VARCHAR,
        rueckzahlung_an VARCHAR,
        rueckzahlung_name VARCHAR,
        abtretung_angezeigt_am DATE,
        abtretung_dokument_id INTEGER,
        anlage TEXT,
        notiz TEXT,
        PRIMARY KEY (id),
        CONSTRAINT fk_kautionsanteile_mietvertrag FOREIGN KEY(mietvertrag_id) REFERENCES mietvertraege (id),
        CONSTRAINT fk_kautionsanteile_partei FOREIGN KEY(partei_id) REFERENCES mietvertrag_parteien (id),
        CONSTRAINT fk_kautionsanteile_dokument FOREIGN KEY(abtretung_dokument_id) REFERENCES dokumente (id)
    )
    """,
    """
    CREATE TABLE anschaffungspruefung_positionen (
        id INTEGER NOT NULL,
        pruefung_id INTEGER NOT NULL,
        bezeichnung VARCHAR(240) NOT NULL,
        quelle VARCHAR(12) NOT NULL,
        einstufung VARCHAR(30) NOT NULL,
        begruendung TEXT,
        beleg_id INTEGER,
        belegstelle VARCHAR(160),
        belegstellen_schluessel VARCHAR(64),
        ausgabe_position_id INTEGER,
        leistung_von DATE,
        leistung_bis DATE,
        nettoanteil NUMERIC(12, 2),
        umsatzsteueranteil NUMERIC(12, 2),
        erstattung_netto NUMERIC(12, 2),
        teilleistung_netto NUMERIC(12, 2),
        teilerstattung_netto NUMERIC(12, 2),
        abgrenzung TEXT,
        mittelherkunft VARCHAR(20),
        verausgabt_am DATE,
        PRIMARY KEY (id),
        CONSTRAINT uq_anschaffungspruefung_belegstelle UNIQUE (pruefung_id, beleg_id, belegstellen_schluessel),
        CONSTRAINT uq_anschaffungspruefung_ausgabe UNIQUE (pruefung_id, ausgabe_position_id),
        FOREIGN KEY(pruefung_id) REFERENCES anschaffungspruefungen (id),
        FOREIGN KEY(beleg_id) REFERENCES dokumente (id),
        FOREIGN KEY(ausgabe_position_id) REFERENCES ausgabe_positionen (id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE steuer_erhaltungsverteilungen (
        id INTEGER NOT NULL,
        ausgabe_position_id INTEGER,
        quell_id INTEGER NOT NULL,
        immobilie_id INTEGER NOT NULL,
        einheit_id INTEGER,
        quelle_snapshot TEXT NOT NULL,
        kreis_snapshot TEXT NOT NULL,
        jahre INTEGER NOT NULL,
        erstes_jahr INTEGER NOT NULL,
        wohnzwecke_bestaetigt BOOLEAN NOT NULL,
        begruendung TEXT NOT NULL,
        dokument_id INTEGER,
        bestaetigt BOOLEAN NOT NULL,
        aktiv BOOLEAN NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT ck_steuer_erhaltungsverteilungen_0 CHECK (jahre BETWEEN 2 AND 5),
        CONSTRAINT ck_steuer_erhaltungsverteilungen_1 CHECK (ausgabe_position_id IS NULL OR ausgabe_position_id = quell_id),
        CONSTRAINT uq_steuer_erhaltungsverteilungen_ausgabe_position_id UNIQUE (ausgabe_position_id),
        FOREIGN KEY(ausgabe_position_id) REFERENCES ausgabe_positionen (id) ON DELETE SET NULL,
        FOREIGN KEY(immobilie_id) REFERENCES immobilien (id),
        FOREIGN KEY(einheit_id) REFERENCES einheiten (id) ON DELETE SET NULL,
        FOREIGN KEY(dokument_id) REFERENCES dokumente (id)
    )
    """,
    """
    CREATE TABLE betriebskosten_abrechnungen (
        id INTEGER NOT NULL,
        mietvertrag_id INTEGER NOT NULL,
        einheit_id INTEGER NOT NULL,
        forderung_id INTEGER,
        von DATE NOT NULL,
        bis DATE NOT NULL,
        umfang VARCHAR(20) NOT NULL,
        herkunft VARCHAR(10) NOT NULL,
        PRIMARY KEY (id),
        FOREIGN KEY(mietvertrag_id) REFERENCES mietvertraege (id),
        FOREIGN KEY(einheit_id) REFERENCES einheiten (id),
        UNIQUE (forderung_id),
        FOREIGN KEY(forderung_id) REFERENCES forderungen (id)
    )
    """,
    """
    CREATE TABLE forderungserlasse (
        id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
        forderung_id INTEGER NOT NULL,
        betrag NUMERIC(12, 2) NOT NULL,
        wirksam_am DATE NOT NULL,
        grund TEXT,
        erstellt_am DATETIME NOT NULL,
        CONSTRAINT fk_erlass_forderung FOREIGN KEY(forderung_id) REFERENCES forderungen (id)
    )
    """,
    """
    CREATE TABLE kautionsbewegungen (
        id INTEGER NOT NULL,
        mietvertrag_id INTEGER NOT NULL,
        datum DATE NOT NULL,
        typ VARCHAR NOT NULL,
        betrag NUMERIC(12, 2) NOT NULL,
        notiz TEXT, kautionsanteil_id INTEGER REFERENCES kautionsanteile (id),
        PRIMARY KEY (id),
        CONSTRAINT fk_kautionsbewegungen_mietvertrag FOREIGN KEY(mietvertrag_id) REFERENCES mietvertraege (id)
    )
    """,
    """
    CREATE TABLE "zahlungen" (
        id INTEGER NOT NULL,
        mietvertrag_id INTEGER NOT NULL,
        datum DATE NOT NULL,
        betrag NUMERIC(12, 2) NOT NULL,
        status VARCHAR,
        kommentar TEXT,
        art VARCHAR DEFAULT 'miete' NOT NULL, kautionsanteil_id INTEGER REFERENCES kautionsanteile (id),
        PRIMARY KEY (id),
        FOREIGN KEY(mietvertrag_id) REFERENCES mietvertraege (id)
    )
    """,
    """
    CREATE TABLE steuer_erhaltungsereignisse (
        id INTEGER NOT NULL,
        verteilung_id INTEGER NOT NULL,
        datum DATE NOT NULL,
        art VARCHAR NOT NULL,
        erbfall_wahl VARCHAR,
        nachfolger_kreis_id INTEGER,
        verteilung_snapshot TEXT NOT NULL,
        begruendung TEXT NOT NULL,
        dokument_id INTEGER,
        bestaetigt BOOLEAN NOT NULL,
        aktiv BOOLEAN NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT ck_steuer_erhaltungsereignisse_0 CHECK (art IN ('veraeusserung','betriebsvermoegen','nutzungsende','erbfall','anteilsveraeusserung')),
        CONSTRAINT ck_steuer_erhaltungsereignisse_1 CHECK (erbfall_wahl IS NULL OR erbfall_wahl IN ('bfh','fortfuehrung')),
        FOREIGN KEY(verteilung_id) REFERENCES steuer_erhaltungsverteilungen (id),
        FOREIGN KEY(nachfolger_kreis_id) REFERENCES steuer_zurechnungskreise (id),
        FOREIGN KEY(dokument_id) REFERENCES dokumente (id)
    )
    """,
    """
    CREATE TABLE betriebskosten_fassungen (
        id INTEGER NOT NULL,
        abrechnung_id INTEGER NOT NULL,
        nummer INTEGER NOT NULL,
        einheiten_ids JSON NOT NULL,
        nutzung_von DATE NOT NULL,
        nutzung_bis DATE NOT NULL,
        saldo NUMERIC(12, 2) NOT NULL,
        kosten NUMERIC(12, 2),
        vorauszahlungen NUMERIC(12, 2),
        abrechnungsdatum DATE,
        versandt_am DATE,
        zugegangen_am DATE,
        faellig_am DATE,
        erstellt_am DATETIME NOT NULL,
        uebernommen_am DATETIME,
        anschreiben_id INTEGER,
        abrechnung_dokument_id INTEGER,
        heizkosten_id INTEGER,
        zugangsnachweis_id INTEGER,
        glasfaser_beleg_id INTEGER,
        glasfaser JSON,
        vermieter_id INTEGER,
        eigentumsuebergang DATE,
        eigentumsabschnitte JSON,
        fehlende_belege TEXT,
        pruefvermerk TEXT,
        verspaetungsgrund TEXT,
        nur_zahlungshistorie BOOLEAN NOT NULL,
        korrekturgrund TEXT,
        vorschuss_neu NUMERIC(12, 2),
        vorschuss_ab DATE,
        vorschuss_grund TEXT,
        kondition_id INTEGER, berechnung JSON,
        PRIMARY KEY (id),
        CONSTRAINT uq_betriebskosten_fassung UNIQUE (abrechnung_id, nummer),
        FOREIGN KEY(abrechnung_id) REFERENCES betriebskosten_abrechnungen (id),
        FOREIGN KEY(anschreiben_id) REFERENCES dokumente (id),
        FOREIGN KEY(abrechnung_dokument_id) REFERENCES dokumente (id),
        FOREIGN KEY(heizkosten_id) REFERENCES dokumente (id),
        FOREIGN KEY(zugangsnachweis_id) REFERENCES dokumente (id),
        FOREIGN KEY(glasfaser_beleg_id) REFERENCES dokumente (id),
        FOREIGN KEY(vermieter_id) REFERENCES eigentuemer (id),
        FOREIGN KEY(kondition_id) REFERENCES mietkonditionen (id)
    )
    """,
    """
    CREATE TABLE "bank_zuordnungen" (
        id INTEGER NOT NULL,
        bankumsatz_id INTEGER NOT NULL,
        ziel VARCHAR NOT NULL,
        betrag NUMERIC(12, 2) NOT NULL,
        mietvertrag_id INTEGER,
        zahlung_id INTEGER,
        kautionsbewegung_id INTEGER,
        ausgabe_id INTEGER,
        ausgabe_erstellt BOOLEAN NOT NULL,
        ausgabe_bezahlt_gesetzt BOOLEAN NOT NULL,
        darlehen_id INTEGER,
        notiz TEXT,
        status VARCHAR NOT NULL,
        erstellt_am DATETIME NOT NULL,
        storniert_am DATETIME,
        storno_grund TEXT,
        bezug_umsatz_id INTEGER,
        gruppenbuchung VARCHAR(32),
        skonto_uebernehmen_gesetzt BOOLEAN DEFAULT 0 NOT NULL,
        erwerb_id INTEGER,
        erwerb_nebenkosten_id INTEGER,
        erwerb_bezahlt_gesetzt BOOLEAN DEFAULT 0 NOT NULL,
        bankentgelt_art VARCHAR,
        PRIMARY KEY (id),
        CONSTRAINT fk_bank_zuordnungen_umsatz FOREIGN KEY(bankumsatz_id) REFERENCES bank_umsaetze (id),
        CONSTRAINT fk_bank_zuordnungen_zahlung FOREIGN KEY(zahlung_id) REFERENCES zahlungen (id) ON DELETE SET NULL,
        CONSTRAINT fk_bank_zuordnungen_darlehen FOREIGN KEY(darlehen_id) REFERENCES darlehen (id),
        CONSTRAINT fk_bank_zuordnungen_ausgabe FOREIGN KEY(ausgabe_id) REFERENCES ausgaben (id) ON DELETE SET NULL,
        CONSTRAINT fk_bank_zuordnungen_kaution FOREIGN KEY(kautionsbewegung_id) REFERENCES kautionsbewegungen (id) ON DELETE SET NULL,
        CONSTRAINT fk_bank_zuordnungen_bezug FOREIGN KEY(bezug_umsatz_id) REFERENCES bank_umsaetze (id),
        CONSTRAINT fk_bank_zuordnungen_vertrag FOREIGN KEY(mietvertrag_id) REFERENCES mietvertraege (id),
        CONSTRAINT fk_bank_zuordnungen_erwerb FOREIGN KEY(erwerb_id) REFERENCES erwerbe (id),
        CONSTRAINT fk_bank_zuordnungen_nk FOREIGN KEY(erwerb_nebenkosten_id) REFERENCES erwerb_nebenkosten (id)
    )
    """,
    """
    CREATE TABLE steuer_jahreskorrekturen (
        id INTEGER NOT NULL,
        quellart VARCHAR NOT NULL,
        zahlung_id INTEGER,
        ausgabe_position_id INTEGER,
        quell_id INTEGER NOT NULL,
        quelle_snapshot TEXT NOT NULL,
        zahlungsjahr INTEGER NOT NULL,
        zieljahr INTEGER NOT NULL,
        faellig_am DATE NOT NULL,
        regelmaessig_bestaetigt BOOLEAN NOT NULL,
        dokument_id INTEGER,
        begruendung TEXT NOT NULL,
        bestaetigt BOOLEAN NOT NULL,
        aktiv BOOLEAN NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT ck_steuer_jahreskorrekturen_0 CHECK ((quellart = 'zahlung' AND ausgabe_position_id IS NULL AND (zahlung_id IS NULL OR zahlung_id = quell_id)) OR (quellart = 'ausgabe_position' AND zahlung_id IS NULL AND (ausgabe_position_id IS NULL OR ausgabe_position_id = quell_id))),
        CONSTRAINT ck_steuer_jahreskorrekturen_1 CHECK (zieljahr = zahlungsjahr - 1 OR zieljahr = zahlungsjahr + 1),
        FOREIGN KEY(zahlung_id) REFERENCES zahlungen (id) ON DELETE SET NULL,
        FOREIGN KEY(ausgabe_position_id) REFERENCES ausgabe_positionen (id) ON DELETE SET NULL,
        FOREIGN KEY(dokument_id) REFERENCES dokumente (id)
    )
    """,
    """
    CREATE TABLE steuer_korrekturbezuege (
        id INTEGER NOT NULL,
        quellart VARCHAR NOT NULL,
        zahlung_id INTEGER,
        ausgabe_position_id INTEGER,
        quell_id INTEGER NOT NULL,
        quelle_snapshot TEXT NOT NULL,
        sonderposten_id INTEGER,
        kreis_id INTEGER NOT NULL,
        jahr INTEGER NOT NULL,
        original_abschluss_id INTEGER,
        original_quelle VARCHAR,
        original_quelle_id INTEGER,
        verteilung VARCHAR NOT NULL,
        begruendung TEXT NOT NULL,
        bestaetigt BOOLEAN NOT NULL,
        aktiv BOOLEAN NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT ck_steuer_korrekturbezuege_0 CHECK ((((quellart = 'zahlung' AND ausgabe_position_id IS NULL AND (zahlung_id IS NULL OR zahlung_id = quell_id)) OR (quellart = 'ausgabe_position' AND zahlung_id IS NULL AND (ausgabe_position_id IS NULL OR ausgabe_position_id = quell_id))) AND sonderposten_id IS NULL) OR (quellart = 'sonderposten' AND zahlung_id IS NULL AND ausgabe_position_id IS NULL AND (sonderposten_id IS NULL OR sonderposten_id = quell_id))),
        CONSTRAINT ck_steuer_korrekturbezuege_1 CHECK ((verteilung = 'spiegeln' AND original_abschluss_id IS NOT NULL AND original_quelle IS NOT NULL AND original_quelle_id IS NOT NULL) OR (verteilung = 'aktuell' AND original_abschluss_id IS NULL AND original_quelle IS NULL AND original_quelle_id IS NULL AND quellart <> 'sonderposten')),
        FOREIGN KEY(zahlung_id) REFERENCES zahlungen (id) ON DELETE SET NULL,
        FOREIGN KEY(ausgabe_position_id) REFERENCES ausgabe_positionen (id) ON DELETE SET NULL,
        FOREIGN KEY(sonderposten_id) REFERENCES steuer_sonderposten (id) ON DELETE SET NULL,
        FOREIGN KEY(kreis_id) REFERENCES steuer_zurechnungskreise (id),
        FOREIGN KEY(original_abschluss_id) REFERENCES steuer_jahresabschluesse (id)
    )
    """,
    """
    CREATE TABLE steuer_sonderzuordnungen (
        id INTEGER NOT NULL,
        kreis_id INTEGER NOT NULL,
        eigentuemer_id INTEGER NOT NULL,
        jahr INTEGER NOT NULL,
        ausgabe_position_id INTEGER,
        zahlung_id INTEGER,
        quellart VARCHAR NOT NULL,
        quell_id INTEGER NOT NULL,
        quelle_snapshot TEXT NOT NULL,
        betrag NUMERIC(12, 2) NOT NULL,
        rolle VARCHAR NOT NULL,
        begruendung TEXT NOT NULL,
        dokument_id INTEGER NOT NULL,
        bestaetigt BOOLEAN NOT NULL,
        aktiv BOOLEAN NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT ck_steuer_sonderzuordnungen_0 CHECK (betrag <> 0),
        CONSTRAINT ck_steuer_sonderzuordnungen_1 CHECK (rolle IN ('sonderwerbungskosten','sondereinnahme','nicht_abziehbar')),
        CONSTRAINT ck_steuer_sonderzuordnungen_2 CHECK ((quellart = 'ausgabe_position' AND zahlung_id IS NULL AND (ausgabe_position_id = quell_id OR ausgabe_position_id IS NULL)) OR (quellart = 'zahlung' AND ausgabe_position_id IS NULL AND (zahlung_id = quell_id OR zahlung_id IS NULL))),
        FOREIGN KEY(kreis_id) REFERENCES steuer_zurechnungskreise (id),
        FOREIGN KEY(eigentuemer_id) REFERENCES eigentuemer (id),
        FOREIGN KEY(ausgabe_position_id) REFERENCES ausgabe_positionen (id) ON DELETE SET NULL,
        FOREIGN KEY(zahlung_id) REFERENCES zahlungen (id) ON DELETE SET NULL,
        FOREIGN KEY(dokument_id) REFERENCES dokumente (id)
    )
    """,
    """
    CREATE TABLE zahlung_zuordnungen (
        id INTEGER NOT NULL,
        zahlung_id INTEGER NOT NULL,
        forderung_id INTEGER NOT NULL,
        betrag NUMERIC(12, 2) NOT NULL,
        methode VARCHAR NOT NULL,
        erstellt_am DATETIME,
        PRIMARY KEY (id),
        CONSTRAINT fk_zuordnungen_zahlung FOREIGN KEY(zahlung_id) REFERENCES zahlungen (id),
        CONSTRAINT fk_zuordnungen_forderung FOREIGN KEY(forderung_id) REFERENCES forderungen (id)
    )
    """,
    """
    CREATE TABLE betriebskosten_abloesungen (
        id INTEGER NOT NULL,
        fassung_id INTEGER NOT NULL,
        forderung_id INTEGER NOT NULL,
        betrag NUMERIC(12, 2) NOT NULL,
        wirksam_am DATE NOT NULL,
        aufgehoben_am DATE,
        PRIMARY KEY (id),
        CONSTRAINT uq_betriebskosten_abloesung UNIQUE (fassung_id, forderung_id),
        FOREIGN KEY(fassung_id) REFERENCES betriebskosten_fassungen (id),
        FOREIGN KEY(forderung_id) REFERENCES forderungen (id)
    )
    """,
    """
    CREATE TABLE betriebskosten_quellbelege (
        fassung_id INTEGER NOT NULL,
        dokument_id INTEGER NOT NULL,
        PRIMARY KEY (fassung_id, dokument_id),
        FOREIGN KEY(fassung_id) REFERENCES betriebskosten_fassungen (id),
        FOREIGN KEY(dokument_id) REFERENCES dokumente (id)
    )
    """,
    """
    CREATE TABLE darlehenszahlungen (
        id INTEGER NOT NULL,
        darlehen_id INTEGER NOT NULL,
        datum DATE NOT NULL,
        betrag NUMERIC(12, 2) NOT NULL,
        zinsen NUMERIC(12, 2),
        tilgung NUMERIC(12, 2),
        aufteilung VARCHAR,
        quelle VARCHAR NOT NULL,
        bank_zuordnung_id INTEGER,
        notiz TEXT,
        erstellt_am DATETIME NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT fk_dz_darlehen FOREIGN KEY(darlehen_id) REFERENCES darlehen (id),
        CONSTRAINT fk_dz_bankzuordnung FOREIGN KEY(bank_zuordnung_id) REFERENCES bank_zuordnungen (id),
        CONSTRAINT uq_dz_bankzuordnung UNIQUE (bank_zuordnung_id)
    )
    """,
    """
    CREATE TABLE betriebskosten_ausgleiche (
        id INTEGER NOT NULL,
        abrechnung_id INTEGER NOT NULL,
        art VARCHAR(20) NOT NULL,
        datum DATE NOT NULL,
        betrag NUMERIC(12, 2) NOT NULL,
        zahlung_id INTEGER,
        zuordnung_id INTEGER,
        gegen_zahlung_id INTEGER,
        gegen_forderung_id INTEGER,
        beleg_id INTEGER,
        aufrechnungslage_am DATE,
        notiz TEXT,
        zahlung_erstellt BOOLEAN NOT NULL,
        aus_bank_gebucht BOOLEAN NOT NULL,
        urspruengliche_zahlungsart VARCHAR(30),
        erstellt_am DATETIME NOT NULL,
        storniert_am DATETIME,
        storno_grund TEXT,
        PRIMARY KEY (id),
        FOREIGN KEY(abrechnung_id) REFERENCES betriebskosten_abrechnungen (id),
        FOREIGN KEY(zahlung_id) REFERENCES zahlungen (id) ON DELETE SET NULL,
        FOREIGN KEY(zuordnung_id) REFERENCES zahlung_zuordnungen (id) ON DELETE SET NULL,
        FOREIGN KEY(gegen_zahlung_id) REFERENCES zahlungen (id) ON DELETE SET NULL,
        FOREIGN KEY(gegen_forderung_id) REFERENCES forderungen (id),
        FOREIGN KEY(beleg_id) REFERENCES dokumente (id)
    )
    """,
    """
    CREATE TABLE miet_nachlauf_freigaben (
        id INTEGER NOT NULL,
        zuordnung_id INTEGER,
        eigentuemer_id INTEGER NOT NULL,
        beleg_id INTEGER,
        erteilt_von INTEGER NOT NULL,
        betrag NUMERIC(12, 2) NOT NULL,
        erstellt_am DATETIME NOT NULL,
        widerrufen_am DATETIME,
        PRIMARY KEY (id),
        CONSTRAINT ck_miet_nachlauf_betrag CHECK (betrag > 0),
        FOREIGN KEY(zuordnung_id) REFERENCES zahlung_zuordnungen (id) ON DELETE SET NULL,
        FOREIGN KEY(eigentuemer_id) REFERENCES eigentuemer (id) ON DELETE RESTRICT,
        FOREIGN KEY(beleg_id) REFERENCES dokumente (id) ON DELETE SET NULL,
        FOREIGN KEY(erteilt_von) REFERENCES benutzer (id) ON DELETE RESTRICT
    )
    """,
    """
    CREATE TABLE steuer_postenzurechnungen (
        id INTEGER NOT NULL,
        kreis_id INTEGER NOT NULL,
        jahr INTEGER NOT NULL,
        quellart VARCHAR NOT NULL,
        zahlung_id INTEGER,
        zahlung_zuordnung_id INTEGER,
        ausgabe_position_id INTEGER,
        quell_id INTEGER NOT NULL,
        quelle_snapshot TEXT NOT NULL,
        art VARCHAR NOT NULL,
        eigentuemer_id INTEGER,
        abschnitt_beginn DATE,
        begruendung TEXT NOT NULL,
        dokument_id INTEGER,
        bestaetigt BOOLEAN NOT NULL,
        aktiv BOOLEAN NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT ck_steuer_postenzurechnungen_0 CHECK (quellart IN ('zahlung','zahlung_rest','zahlung_zuordnung','ausgabe_position')),
        CONSTRAINT ck_steuer_postenzurechnungen_1 CHECK ((art = 'person' AND eigentuemer_id IS NOT NULL AND abschnitt_beginn IS NULL) OR (art = 'abschnitt' AND eigentuemer_id IS NULL AND abschnitt_beginn IS NOT NULL) OR (art = 'offen' AND eigentuemer_id IS NULL AND abschnitt_beginn IS NULL)),
        CONSTRAINT ck_steuer_postenzurechnungen_2 CHECK ((quellart IN ('zahlung','zahlung_rest') AND ausgabe_position_id IS NULL AND zahlung_zuordnung_id IS NULL AND (zahlung_id IS NULL OR zahlung_id = quell_id)) OR (quellart = 'zahlung_zuordnung' AND ausgabe_position_id IS NULL AND (zahlung_zuordnung_id IS NULL OR zahlung_zuordnung_id = quell_id)) OR (quellart = 'ausgabe_position' AND zahlung_id IS NULL AND zahlung_zuordnung_id IS NULL AND (ausgabe_position_id IS NULL OR ausgabe_position_id = quell_id))),
        FOREIGN KEY(kreis_id) REFERENCES steuer_zurechnungskreise (id),
        FOREIGN KEY(zahlung_id) REFERENCES zahlungen (id) ON DELETE SET NULL,
        FOREIGN KEY(zahlung_zuordnung_id) REFERENCES zahlung_zuordnungen (id) ON DELETE SET NULL,
        FOREIGN KEY(ausgabe_position_id) REFERENCES ausgabe_positionen (id) ON DELETE SET NULL,
        FOREIGN KEY(eigentuemer_id) REFERENCES eigentuemer (id),
        FOREIGN KEY(dokument_id) REFERENCES dokumente (id)
    )
    """,
    """
    CREATE TABLE darlehenszahlung_freigaben (
        zahlung_id INTEGER NOT NULL,
        bindung TEXT NOT NULL,
        grundlage TEXT NOT NULL,
        erteilt_von INTEGER NOT NULL,
        erstellt_am DATETIME NOT NULL,
        widerrufen_am DATETIME,
        PRIMARY KEY (zahlung_id),
        FOREIGN KEY(zahlung_id) REFERENCES darlehenszahlungen (id) ON DELETE CASCADE,
        FOREIGN KEY(erteilt_von) REFERENCES benutzer (id) ON DELETE RESTRICT
    )
    """,
)

# Explizite Indizes in ihrer ursprünglichen Erstellungsreihenfolge.
_SCHEMAOBJEKTE = (
    "CREATE INDEX ix_dokumente_sha256 ON dokumente (sha256)",
    "CREATE INDEX ix_mietkonditionen_id ON mietkonditionen (id)",
    "CREATE INDEX ix_mietkonditionen_mietvertrag_id ON mietkonditionen (mietvertrag_id)",
    "CREATE INDEX ix_forderungen_mietvertrag_id ON forderungen (mietvertrag_id)",
    "CREATE INDEX ix_zahlung_zuordnungen_zahlung_id ON zahlung_zuordnungen (zahlung_id)",
    "CREATE INDEX ix_zahlung_zuordnungen_forderung_id ON zahlung_zuordnungen (forderung_id)",
    "CREATE INDEX ix_kautionsbewegungen_mietvertrag_id ON kautionsbewegungen (mietvertrag_id)",
    "CREATE INDEX ix_ausgabe_positionen_ausgabe_id ON ausgabe_positionen (ausgabe_id)",
    "CREATE INDEX ix_kosten_vorlagen_immobilie_id ON kosten_vorlagen (immobilie_id)",
    "CREATE INDEX ix_kosten_vorlage_positionen_vorlage_id ON kosten_vorlage_positionen (vorlage_id)",
    "CREATE INDEX ix_massnahmen_immobilie_id ON massnahmen (immobilie_id)",
    "CREATE INDEX ix_massnahme_angebote_massnahme_id ON massnahme_angebote (massnahme_id)",
    "CREATE INDEX ix_ruecklagen_immobilie_id ON ruecklagen (immobilie_id)",
    "CREATE INDEX ix_ausgaben_massnahme_id ON ausgaben (massnahme_id)",
    "CREATE INDEX ix_ausgaben_immobilie_id ON ausgaben (immobilie_id)",
    "CREATE INDEX ix_ausgaben_darlehen_id ON ausgaben (darlehen_id)",
    "CREATE INDEX ix_eigentumsanteile_einheit_id ON eigentumsanteile (einheit_id)",
    "CREATE INDEX ix_eigentumsanteile_eigentuemer_id ON eigentumsanteile (eigentuemer_id)",
    "CREATE INDEX ix_erwerb_nebenkosten_erwerb_id ON erwerb_nebenkosten (erwerb_id)",
    "CREATE INDEX ix_bewertungen_einheit_id ON bewertungen (einheit_id)",
    "CREATE INDEX ix_bank_importlaeufe_bankkonto_id ON bank_importlaeufe (bankkonto_id)",
    "CREATE INDEX ix_bank_importlaeufe_sha256 ON bank_importlaeufe (sha256)",
    "CREATE INDEX ix_bank_umsaetze_bankkonto_id ON bank_umsaetze (bankkonto_id)",
    "CREATE INDEX ix_bank_umsaetze_importlauf_id ON bank_umsaetze (importlauf_id)",
    "CREATE INDEX ix_bank_umsaetze_fingerprint ON bank_umsaetze (fingerprint)",
    "CREATE INDEX ix_darlehenszahlungen_darlehen_id ON darlehenszahlungen (darlehen_id)",
    "CREATE INDEX ix_sicherung_laeufe_ziel_id ON sicherung_laeufe (ziel_id)",
    "CREATE INDEX ix_sicherung_laeufe_gestartet_am ON sicherung_laeufe (gestartet_am)",
    "CREATE INDEX ix_vpi_abrufe_zeitpunkt ON vpi_abrufe (zeitpunkt)",
    "CREATE INDEX ix_einheiten_erwerb_id ON einheiten (erwerb_id)",
    "CREATE INDEX ix_indexanpassungen_mietvertrag_id ON indexanpassungen (mietvertrag_id)",
    "CREATE INDEX ix_forderungserlasse_forderung_id ON forderungserlasse (forderung_id)",
    "CREATE INDEX ix_darlehen_auszahlungen_darlehen_id ON darlehen_auszahlungen (darlehen_id)",
    "CREATE INDEX ix_auth_anmeldegrenzen_gueltig_bis ON auth_anmeldegrenzen (gueltig_bis)",
    "CREATE INDEX ix_konto_ruecksetzungen_benutzer_id ON konto_ruecksetzungen (benutzer_id)",
    "CREATE INDEX ix_auth_sitzungen_benutzer_id ON auth_sitzungen (benutzer_id)",
    "CREATE INDEX ix_benutzer_eigentuemer_benutzer_id ON benutzer_eigentuemer (benutzer_id)",
    "CREATE INDEX ix_benutzer_eigentuemer_eigentuemer_id ON benutzer_eigentuemer (eigentuemer_id)",
    "CREATE INDEX ix_miet_nachlauf_freigaben_zuordnung_id ON miet_nachlauf_freigaben (zuordnung_id)",
    "CREATE INDEX ix_dokument_freigaben_dokument_id ON dokument_freigaben (dokument_id)",
    "CREATE INDEX ix_dokument_freigabe_einheiten_freigabe_id ON dokument_freigabe_einheiten (freigabe_id)",
    "CREATE INDEX ix_bankkonto_inhaberschaften_bankkonto_id ON bankkonto_inhaberschaften (bankkonto_id)",
    "CREATE INDEX ix_q5_feld_freigaben_abschluss_id ON q5_feld_freigaben (abschluss_id)",
    "CREATE INDEX ix_q5_feld_freigaben_benutzer_id ON q5_feld_freigaben (benutzer_id)",
    "CREATE INDEX ix_objekt_aenderungen_darlehen_id ON objekt_aenderungen (darlehen_id)",
    "CREATE INDEX ix_objekt_aenderungen_immobilie_id ON objekt_aenderungen (immobilie_id)",
    "CREATE INDEX ix_ruecklage_bewegungen_ruecklage_id ON ruecklage_bewegungen (ruecklage_id)",
    "CREATE INDEX ix_ruecklage_bewegungen_ausgabe_id ON ruecklage_bewegungen (ausgabe_id)",
    "CREATE INDEX ix_auth_wiederherstellungscodes_benutzer_id ON auth_wiederherstellungscodes (benutzer_id)",
    "CREATE INDEX ix_betriebskosten_abrechnungen_mietvertrag_id ON betriebskosten_abrechnungen (mietvertrag_id)",
    "CREATE INDEX ix_betriebskosten_fassungen_abrechnung_id ON betriebskosten_fassungen (abrechnung_id)",
    "CREATE INDEX ix_betriebskosten_abloesungen_forderung_id ON betriebskosten_abloesungen (forderung_id)",
    "CREATE INDEX ix_betriebskosten_ausgleiche_abrechnung_id ON betriebskosten_ausgleiche (abrechnung_id)",
    "CREATE INDEX ix_betriebskosten_ausgleiche_zahlung_id ON betriebskosten_ausgleiche (zahlung_id)",
    "CREATE INDEX ix_betriebskosten_quellbelege_dokument_id ON betriebskosten_quellbelege (dokument_id)",
    "CREATE INDEX ix_anschaffungspruefungen_erwerb_id ON anschaffungspruefungen (erwerb_id)",
    "CREATE INDEX ix_anschaffungspruefungen_einheit_id ON anschaffungspruefungen (einheit_id)",
    "CREATE INDEX ix_anschaffungspruefung_positionen_pruefung_id ON anschaffungspruefung_positionen (pruefung_id)",
    "CREATE INDEX ix_mietwert_objekte_ort_id ON mietwert_objekte (ort_id)",
    "CREATE INDEX ix_mietvertrag_empfangskonten_mietvertrag_id ON mietvertrag_empfangskonten (mietvertrag_id)",
    "CREATE INDEX ix_mietvertrag_empfangskonten_bankkonto_id ON mietvertrag_empfangskonten (bankkonto_id)",
    "CREATE INDEX ix_darlehen_belastungen_darlehen_id ON darlehen_belastungen (darlehen_id)",
    "CREATE INDEX ix_darlehen_belastungen_ausgabe_id ON darlehen_belastungen (ausgabe_id)",
    "CREATE INDEX ix_ausgabengruppen_dokument_id ON ausgabengruppen (dokument_id)",
    "CREATE UNIQUE INDEX ix_ausgaben_gruppe_einheit ON ausgaben (gruppe_id, einheit_id)",
    "CREATE UNIQUE INDEX ix_kosten_vorlagen_gruppe_einheit ON kosten_vorlagen (gruppe_id, einheit_id)",
    "CREATE INDEX ix_mietvertrag_parteien_mieter_id ON mietvertrag_parteien (mieter_id)",
    "CREATE INDEX ix_mietvertrag_parteien_mietvertrag_id ON mietvertrag_parteien (mietvertrag_id)",
    "CREATE INDEX ix_kautionsanteile_mietvertrag_id ON kautionsanteile (mietvertrag_id)",
    "CREATE INDEX ix_kautionsbewegungen_kautionsanteil_id ON kautionsbewegungen (kautionsanteil_id)",
    "CREATE INDEX ix_zahlungen_kautionsanteil_id ON zahlungen (kautionsanteil_id)",
    "CREATE INDEX ix_benutzer_einstellungen_benutzer_id ON benutzer_einstellungen (benutzer_id)",
    "CREATE INDEX ix_bank_zuordnungen_gruppenbuchung ON bank_zuordnungen (gruppenbuchung)",
    "CREATE INDEX ix_bank_zuordnungen_bankumsatz_id ON bank_zuordnungen (bankumsatz_id)",
    "CREATE INDEX ix_bank_zuordnungen_erwerb_id ON bank_zuordnungen (erwerb_id)",
    "CREATE INDEX ix_bank_zuordnungen_erwerb_nebenkosten_id ON bank_zuordnungen (erwerb_nebenkosten_id)",
    "CREATE UNIQUE INDEX ix_erwerbe_assistent_anfrage_id ON erwerbe (assistent_anfrage_id)",
    "CREATE UNIQUE INDEX ix_darlehen_assistent_anfrage_id ON darlehen (assistent_anfrage_id)",
    "CREATE INDEX ix_darlehen_ratenaenderungen_darlehen_id ON darlehen_ratenaenderungen (darlehen_id)",
    "CREATE INDEX ix_darlehen_ratenaenderungen_dokument_id ON darlehen_ratenaenderungen (dokument_id)",
)

_STAMMDATEN = (
    "INSERT INTO auth_zustand (id, initialisiert_am) VALUES (1, NULL)",
    "INSERT INTO rollen (schluessel) VALUES ('admin')",
    "INSERT INTO rollen (schluessel) VALUES ('eigentuemer')",
    "INSERT INTO kennzahl_einstellungen (id, ltv_wertbasis, geaendert_am) VALUES (1, 'bewertung', NULL)",
)


def upgrade() -> None:
    # Der SQLite-Treiber beginnt bei DDL standardmäßig keine Transaktion.
    # Schema, Startdaten und den Alembic-Versionseintrag gemeinsam schreiben.
    kontext = op.get_context()
    if not kontext.as_sql and not op.get_bind().connection.driver_connection.in_transaction:
        op.execute("BEGIN")
    for sql in (*_TABELLEN, *_SCHEMAOBJEKTE, *_STAMMDATEN):
        op.execute(sa.schema.DDL(sql.strip()))
    _kostenserien()
    _grundsteuerbescheide()
    _ruecklagen_einheit()
    _ursprungseinheit_restrict()
    _ratenmonat()
    _anmietungen()


# --- Schemaänderungen nach ra1a20261205, unverändert aus der alten Kette ---

def _kostenserien() -> None:
    for tabelle in ("kosten_vorlagen", "ausgabengruppen"):
        op.add_column(tabelle, sa.Column("bankkonto_id", sa.Integer(), sa.ForeignKey(
            "bankkonten.id", name=f"fk_{tabelle}_bankkonto",
        )), inline_references=True)
        op.add_column(tabelle, sa.Column("anlage_id", sa.String(36)))
        op.create_index(f"ix_{tabelle}_anlage_id", tabelle, ["anlage_id"], unique=True)
    op.create_index("ix_ausgaben_vorlage_termin", "ausgaben", ["vorlage_id", "vorlage_termin"])


def _grundsteuerbescheide() -> None:
    op.create_table(
        "grundsteuerbescheide",
        sa.Column("vorlage_id", sa.Integer, primary_key=True),
        sa.Column("jahresbetrag", sa.Numeric(12, 2), nullable=False),
        sa.Column("leistung_von", sa.Date, nullable=False),
        sa.Column("leistung_bis", sa.Date, nullable=False),
        sa.Column("referenz", sa.String(200)),
        sa.Column("dokument_id", sa.Integer),
        sa.ForeignKeyConstraint(["vorlage_id"], ["kosten_vorlagen.id"], name="fk_grundsteuerbescheid_vorlage"),
        sa.ForeignKeyConstraint(["dokument_id"], ["dokumente.id"], name="fk_grundsteuerbescheid_dokument"),
    )
    op.create_index("ix_grundsteuerbescheide_dokument_id", "grundsteuerbescheide", ["dokument_id"])


def _ruecklagen_einheit() -> None:
    with op.batch_alter_table("ruecklagen") as batch:
        batch.add_column(sa.Column("einheit_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_ruecklagen_einheit", "einheiten", ["einheit_id"], ["id"])
        batch.create_index("ix_ruecklagen_einheit_id", ["einheit_id"])
    with op.batch_alter_table("ruecklage_bewegungen") as batch:
        batch.add_column(sa.Column("ursprungseinheit_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_ruecklage_bewegung_ursprungseinheit", "einheiten", ["ursprungseinheit_id"], ["id"], ondelete="SET NULL",
        )
        batch.create_index("ix_ruecklage_bewegungen_ursprungseinheit_id", ["ursprungseinheit_id"])


def _ursprungseinheit_restrict() -> None:
    fk = "fk_ruecklage_bewegung_ursprungseinheit"
    with op.batch_alter_table("ruecklage_bewegungen") as batch:
        batch.drop_constraint(fk, type_="foreignkey")
        batch.create_foreign_key(fk, "einheiten", ["ursprungseinheit_id"], ["id"], ondelete="RESTRICT")


def _ratenmonat() -> None:
    op.add_column("darlehenszahlungen", sa.Column("ratenmonat", sa.Date(), nullable=True))


def _anmietungen() -> None:
    op.create_table(
        "anmietungen",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("hauptvermieter", sa.String(200), nullable=False),
        sa.Column("beginn", sa.Date(), nullable=False),
        sa.Column("ende", sa.Date()),
        sa.Column("ortsuebliche_miete", sa.Numeric(12, 2)),
        sa.Column("kaution", sa.Numeric(12, 2)),
        sa.Column("notiz", sa.Text()),
        sa.Column("erstellt_am", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "anmietung_einheiten",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("anmietung_id", sa.Integer(), sa.ForeignKey("anmietungen.id", name="fk_ame_anmietung", ondelete="CASCADE"), nullable=False),
        sa.Column("einheit_id", sa.Integer(), sa.ForeignKey("einheiten.id", name="fk_ame_einheit"), nullable=False),
        sa.Column("ende", sa.Date()),
        sa.UniqueConstraint("anmietung_id", "einheit_id", name="uq_anmietung_einheit"),
    )
    op.create_index("ix_anmietung_einheiten_anmietung_id", "anmietung_einheiten", ["anmietung_id"])
    op.create_index("ix_anmietung_einheiten_einheit_id", "anmietung_einheiten", ["einheit_id"])


def downgrade() -> None:
    raise RuntimeError(
        "Die Basis-Migration 0.1.0 kann nicht zurückgenommen werden. "
        "Verwenden Sie für die Rückkehr zur vorherigen Version eine passende Datensicherung."
    )
