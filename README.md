# Vermetris

[English summary](README.en.md)

Vermetris ist eine quelloffene Anwendung zur selbst betriebenen Verwaltung von
Wohnimmobilien. Sie verwalten Objekte, Einheiten, Mietverträge und Kautionen,
gleichen Mietzahlungen und Ausgaben mit Bankumsätzen ab und behalten
Betriebskosten, Finanzierung und Dokumente im Blick. Auswertungen unterstützen
unter anderem die Vorbereitung der Anlage V und einen Export im DATEV-Format. Die Bedienung
beschreibt das [Anwenderhandbuch](docs/anwenderhandbuch.md).

## Geltungsbereich

Vermetris ist fachlich auf Deutschland ausgelegt. Dazu gehören das Mietrecht nach
dem Bürgerlichen Gesetzbuch (BGB), die Betriebskostenverordnung (BetrKV), das
Einkommensteuergesetz (EStG) mit Anlage V, die Grunderwerbsteuer und der
Verbraucherpreisindex (VPI) des Statistischen Bundesamts (Destatis) für
Indexmieten. Österreich und die Schweiz werden nicht unterstützt. Eine Anpassung
ist möglich, aber nicht geplant.

## Betriebsprofile

1. **Lokal im eigenen Netz**. Verwenden Sie den Schnellstart unten oder die
   [Anleitung für Raspberry Pi 4 und 5 mit 64-Bit-System](docs/pi-betrieb.md).
2. **Öffentlich erreichbar, selbst betrieben**. Folgen Sie für HTTPS,
   Reverse-Proxy und verpflichtende Zwei-Faktor-Anmeldung der
   [Hosting-Anleitung](docs/betrieb-hosting.md).
3. **Betrieb für Dritte (Managed Hosting)**. Dieses Profil ist noch nicht freigegeben.

## Schnellstart mit Docker Compose

Die folgenden Schritte gelten für **Lokal im eigenen Netz**. Sie benötigen
Docker mit dem Compose-Plugin. Klonen Sie das Repository und legen Sie die
Konfigurationsdatei und die persistenten Verzeichnisse an.

```bash
git clone https://github.com/saschabschmidt/vermetris.git
cd vermetris
cp .env.example .env
chmod 600 .env
mkdir -p data/dokumente sicherung
docker compose build backend
docker compose run --rm --no-deps backend python -m scripts.auth_credentials
```

Übernehmen Sie die ausgegebenen Werte in `.env`. Prüfen Sie mit `id -u` und
`id -g`, ob `VERMETRIS_UID` und `VERMETRIS_GID` (jeweils standardmäßig
`1000`) zu den Eigentümern der Verzeichnisse passen. Das Backend benötigt dort
Schreibrechte. Starten und prüfen Sie anschließend die Dienste.

```bash
docker compose up -d --build
docker compose ps
curl -f http://127.0.0.1:8080/health
```

Standardmäßig ist nur nginx unter `127.0.0.1:8080` erreichbar. Der Backend-Port
bleibt im Compose-Netz. Für den Zugriff von einem anderen Rechner verwenden Sie
einen SSH-Tunnel oder einen vertrauenswürdigen HTTPS-Reverse-Proxy gemäß der
[Anleitung für den lokalen Betrieb](docs/pi-betrieb.md).

### Erstanmeldung

Öffnen Sie `http://127.0.0.1:8080` und melden Sie sich mit dem konfigurierten
Admin-Namen und dem beim Erzeugen der Zugangsdaten eingegebenen Passwort an.
Beim Erststart übernimmt Vermetris das Konto einmalig aus `.env` in die
Datenbank. Spätere Änderungen an den Bootstrap-Werten ändern das Passwort des
bestehenden Kontos nicht. Beim Profil **Öffentlich erreichbar, selbst betrieben**
lösen Sie vor der ersten Anmeldung einen Einmalcode ein.
[Erstanmeldung im öffentlichen Betrieb](docs/betrieb-hosting.md#erstanmeldung-und-faktorersatz)

## Updates

Richten Sie vor dem ersten Update die Datensicherung ein. Für **Lokal im
eigenen Netz** erstellen Sie bei laufendem Backend eine Sicherung und führen
die weiteren Befehle erst nach erfolgreicher Sicherung aus.

```bash
docker compose exec backend python -m scripts.sicherung_restic sichern
git pull --ff-only
docker compose build --pull
docker compose up -d
```

Prüfen Sie danach den Dienststatus, die Anmeldung und den Dokumentabruf. Für
**Öffentlich erreichbar, selbst betrieben** verwenden Sie die Compose-Dateien
und Schritte aus der [Hosting-Anleitung](docs/betrieb-hosting.md#schlüssel-sicherungen-und-updates).
Hilfe bei Startproblemen oder beim Zurücksetzen des Admin-Passworts finden Sie in
der [Betriebsdiagnose](docs/betrieb-diagnose.md).

## Datensicherung

Vermetris sichert die SQLite-Datenbank und die Dokumente gemeinsam und
verschlüsselt mit restic. Richten Sie das Ziel und den Zeitplan unter
**Einstellungen → Datensicherung** ein. Bewahren Sie das Notfallblatt getrennt
vom Sicherungsziel auf und prüfen Sie regelmäßig die Wiederherstellung.
[Datensicherung und Wiederherstellung](docs/backup-restore.md)

### Dokumentenablage

Vermetris speichert PDF-, JPG- und PNG-Dateien bis 25 MB als einzelne Dateien in
einer lesbaren Ordnerstruktur, etwa
`vertraege/12-we-12/2026-03-01_mietvertrag_mietvertrag-we-12.pdf`.
Beim Löschen verschiebt Vermetris die Datei nach `_papierkorb/`. Eine
SHA-256-Prüfsumme hilft, Duplikate und unbemerkte Änderungen zu erkennen.

Die Ablage liegt standardmäßig in `data/dokumente` im Projektordner bzw. im
Container unter `/app/data/dokumente`. Sie können auf dem Host eine
SMB- oder NFS-Freigabe einhängen, sie per zusätzlichem Bind-Mount in den
Backend-Container einbinden und `VERMETRIS_DOCUMENTS_DIR` auf den Pfad im
Container setzen. Stellen Sie diese Ablage auch für Sicherung und
Wiederherstellung bereit. Fehlt der konfigurierte Ordner, protokolliert
Vermetris den Fehler beim Start, Dokumentenanfragen liefern HTTP 503 und die
übrige Anwendung bleibt nutzbar. Die Status-API gibt keine absoluten
Serverpfade aus. `DokumentRead.pfad` ist relativ zur Dokumentenablage.

## Sicherheit

Melden Sie Schwachstellen vertraulich über die in
[SECURITY.md](SECURITY.md) beschriebenen Meldewege.

## Datenschutz

- [Datenschutzhinweise für Mitwirkende und Meldende](PRIVACY.md)
- [Vorlage für die Datenschutzerklärung von Betreibern](docs/datenschutz-vorlage.md)

## Mitwirken

Die Regeln für Beiträge, den DCO-Sign-off und die Lizenzvereinbarung stehen in
[CONTRIBUTING.md](CONTRIBUTING.md). Erstellen Sie einen Branch von `main`, prüfen
Sie Ihre Änderungen und öffnen Sie einen Pull Request. Was als Nächstes geplant ist,
steht im [Entwicklungsplan](ROADMAP.md).

## Entwicklung

Das Backend verwendet FastAPI, SQLAlchemy und Alembic sowie ReportLab für
PDF-Berichte. Das Frontend verwendet React, Vite und Tailwind. Als Datenbank
dient SQLite. Für die Entwicklung verwendet die CI Python 3.12 und Node.js 22.
Arbeiten Sie für das Backend im Repository-Stammverzeichnis.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --require-hashes -r requirements.txt
alembic upgrade head
python -m scripts.auth_credentials
```

Übernehmen Sie die ausgegebenen Werte als Umgebungsvariablen in dasselbe
Terminal, etwa mit `export VERMETRIS_ADMIN_USER=admin`. Starten Sie danach
das Backend.

```bash
uvicorn app.main:app --reload
```

Das Backend läuft unter `http://127.0.0.1:8000`. Nach der Anmeldung als Admin
finden Sie die API-Dokumentation unter `http://127.0.0.1:8000/docs`. Starten
Sie das Frontend in einem zweiten Terminal.

```bash
cd frontend
npm ci
npm run dev
```

Die Oberfläche läuft unter `http://127.0.0.1:5173`. Vite leitet `/api` an das
Backend auf Port 8000 weiter.

### Datenbank und Migrationen

Backend und Alembic lesen die Datenbankeinstellung aus
[`app/config.py`](app/config.py). Standard ist `data/vermetris.db` unterhalb des
Projektordners, unabhängig vom Arbeitsverzeichnis. Für einen anderen Ort setzen
Sie zum Beispiel
`VERMETRIS_DATABASE_URL=sqlite:////absoluter/pfad/vermetris.db`. Verwenden Sie
absolute SQLite-Pfade. Der Standardordner wird bei Bedarf angelegt und von Git ignoriert.

Führen Sie vor dem ersten Start und nach jedem Update der lokalen
Entwicklungsinstallation `alembic upgrade head` aus. Alembic verwaltet das
Schema. Bei einem veralteten Schema bricht der Start mit einem
Migrationshinweis ab. Prüfen Sie die konfigurierte Datenbank mit
`python scripts/smoke_check.py`. Möchten Sie eine frühere `test.db` übernehmen,
verschieben Sie diese bei freiem Ziel nach `data/vermetris.db` und migrieren Sie
anschließend das Schema. Nach Modelländerungen erzeugen Sie eine Migration mit
`alembic revision --autogenerate -m "Kurzbeschreibung"` und prüfen die Datei vor
dem Commit.

### Tests und Abhängigkeiten

```bash
python -m pip install --require-hashes -r requirements-dev.txt
python -m pytest
```

Die Backend-Tests migrieren eine eigene temporäre Datenbank und verwenden
isolierte synthetische Konten. Hinweise zu parallelen Tests, Frontend-Build und
Browser-Tests stehen in [CONTRIBUTING.md](CONTRIBUTING.md#tests-und-ci-minuten).

Ändern Sie direkte Python-Abhängigkeiten in `requirements.in` bzw.
`requirements-dev.in` und Mindestversionen für indirekte Abhängigkeiten mit
Sicherheitskorrekturen in [`constraints.txt`](constraints.txt). Die vollständig
fixierten `requirements.txt` und `requirements-dev.txt` erzeugt `pip-compile`
mit Hashes. Der Workflow „Generierte Dateien“ aktualisiert auf Feature-Branches
diese Locks, `frontend/package-lock.json` und die API-Typen in
`frontend/src/api/schema.d.ts`. Die CI prüft die Aktualität der API-Typen.
Nach API-Änderungen können Sie die Typen lokal erzeugen.

```bash
python scripts/export_openapi.py build/openapi.json
cd frontend
npm run api-typen
```

Die API-Routen liegen in `app/api/`, Datenbankoperationen in `app/crud/`,
SQLAlchemy-Modelle in `app/models.py` und `app/models_extensions.py` und
Pydantic-Schemata in `app/schemas.py`. `app/reports/` enthält die PDF-Berichte.
Die React-Anwendung liegt in `frontend/`, Migrationen in `migrations/` und
Backend-Tests in `tests/`.

## Lizenz

Vermetris ist freie Software unter der **GNU Affero General Public License,
Version 3.0 (`AGPL-3.0-only`)**. Der Lizenztext steht in [LICENSE](LICENSE).
Copyright (C) 2026 Sascha Schmidt.

Die AGPL-3.0 ergänzt die GPL-3.0 um § 13: Wer eine geänderte Fassung als
Netzdienst betreibt, muss den Nutzern dieses Dienstes den zugehörigen Quellcode
anbieten. So bleiben gehostete Forks offen und die geplanten
Managed-Hosting- und Dienstleistungsangebote geschützt.

Die AGPL-3.0 erlaubt auch kommerzielle Nutzung, entgeltliches Hosting und
entgeltlichen Support. Eine separate kommerzielle Lizenz ist auf Anfrage für
bestimmte Versionen und Nutzungsarten erhältlich. Das schließt auch eigene,
über ein Netz betriebene Änderungen ein, deren Quellcode privat bleiben soll,
soweit der Autor die erforderlichen Rechte einräumen kann.

Programmbeiträge werden unter AGPL-3.0-only veröffentlicht. Soweit die
erforderlichen Rechte gemäß [CONTRIBUTING.md](CONTRIBUTING.md) eingeräumt
wurden, können diese Beiträge auch in kommerziell lizenzierten Versionen von
Vermetris enthalten sein. Für Komponenten Dritter gelten deren eigene Lizenzen.

Wie der Quellcode entstanden ist (Urheber, eingesetzte KI-Werkzeuge,
private Vorgeschichte), steht in [HERKUNFT.md](HERKUNFT.md).

## Marken

DATEV ist eine Marke der DATEV eG, Raspberry Pi eine Marke der Raspberry Pi Ltd,
Docker eine Marke der Docker, Inc., GitHub eine Marke der GitHub, Inc. Alle
genannten Marken gehören ihren jeweiligen Inhabern. Sie werden nur genannt, um
zu beschreiben, womit Vermetris zusammenarbeitet. Vermetris steht mit den
Inhabern in keiner Verbindung und wird von ihnen weder unterstützt noch geprüft.
