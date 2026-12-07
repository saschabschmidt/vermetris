# Lokal im eigenen Netz auf einem Raspberry Pi

Die Anleitung gilt für Raspberry Pi 4 und 5 mit 64-Bit-Raspberry-Pi-OS und
Docker Engine samt Compose-Plugin. Die Basis-Images unterstützen arm64. Docker
baut die Images auf dem Pi für diese Architektur.

## Erstinstallation

1. Klonen Sie das Repository und wechseln Sie in das Projektverzeichnis.
2. Legen Sie die Konfiguration mit `cp .env.example .env` an und schützen Sie
   sie mit `chmod 600 .env`. Prüfen Sie die Bind-Adresse und den Port.
3. Legen Sie mit `mkdir -p data/dokumente backups sicherung` die Verzeichnisse
   auf dem Host an. Das Backend läuft mit `VERMETRIS_UID` und `VERMETRIS_GID`
   aus `.env` (Standard jeweils `1000`). Prüfen Sie mit `id -u` und `id -g`,
   welche IDs den Verzeichnissen entsprechen, und stellen Sie Schreibrechte
   für das Backend sicher. Bei einem anderen lokalen Sicherungsordner gilt
   das auch für den in `VERMETRIS_SICHERUNG_ORDNER` gesetzten Pfad.
4. Bauen Sie das Backend mit `docker compose build backend`. Erzeugen Sie
   anschließend die Zugangsdaten mit
   `docker compose run --rm --no-deps backend python -m scripts.auth_credentials`
   und tragen Sie die ausgegebenen Werte in `.env` ein.
5. Starten Sie Vermetris mit `docker compose up -d --build`. Prüfen Sie
   `docker compose ps`, `docker compose logs --tail=100 backend` und auf dem Pi
   `curl -f http://127.0.0.1:8080/health`.

Nur der nginx-Webcontainer veröffentlicht einen Host-Port. Er bindet
standardmäßig an `127.0.0.1` und leitet `/api/*` an das Backend im privaten
Compose-Netz weiter. Das Backend verweigert bei ungültigen
Anmeldeeinstellungen den Start.

Für den Zugriff von einem anderen Rechner verwenden Sie einen SSH-Tunnel.

```bash
ssh -L 8080:127.0.0.1:8080 pi@<pi-lan-ip>
```

Alternativ richten Sie im eigenen Netz einen vertrauenswürdigen
HTTPS-Reverse-Proxy vor nginx ein. Wenn die Instanz aus dem Internet erreichbar
sein soll, folgen Sie der Anleitung für
[Öffentlich erreichbar, selbst betrieben](betrieb-hosting.md).

## Anmeldung und Sitzungen

Öffnen Sie auf dem Pi oder über den SSH-Tunnel `http://127.0.0.1:8080` und
melden Sie sich mit dem konfigurierten Administratorkonto an. Beim Erststart
übernimmt Vermetris Benutzername und PBKDF2-Passworthash einmalig aus `.env`
in die Datenbank. Das bestehende Passwort bleibt bei Updates gültig. Spätere
Passwortwechsel wirken in der Datenbank. Falls Sie Ihr Admin-Passwort verlieren,
verwenden Sie den [CLI-Notfallweg](betrieb-diagnose.md#anmeldung-zurücksetzen).

Eine Sitzung endet nach der konfigurierten Leerlaufzeit oder spätestens nach
zwölf Stunden. Abmelden widerruft die Sitzung serverseitig. Schreibende
Browser-Aufrufe verwenden einen sitzungsgebundenen CSRF-Token. Tests verwenden
denselben Anmeldeablauf mit isolierten Zugangsdaten.

Setzen Sie bei lokalem HTTP oder einem SSH-Tunnel
`VERMETRIS_COOKIE_SECURE=false`, bei HTTPS `VERMETRIS_COOKIE_SECURE=true`.
Neue Passwörter brauchen mindestens 15 Zeichen. Bei Verdacht auf
kompromittierte Sitzungen können Administratoren die Sitzungen widerrufen. Wenn
Sie den Sitzungsschlüssel wechseln, werden frühere Cookies und Rücksetz-Tokens
der Instanz ungültig.

## Konfiguration

`VERMETRIS_SITZUNG_LEERLAUF_MINUTEN` in `.env` gibt an, wie viele Minuten eine
Sitzung ohne authentifizierte Anfrage gültig bleibt. Erlaubt sind ganze Zahlen
von 5 bis 480. Der Standard ist 30 Minuten. Bei ungültigen Werten bricht das
Backend den Start mit einer Fehlermeldung ab. Übernehmen Sie Änderungen mit
`docker compose up -d backend`. Die absolute Sitzungsdauer beträgt zwölf Stunden
ab der Anmeldung.

## Update

Vor dem Wechsel auf die erste öffentliche Version muss die Datenbank einer
bestehenden Installation auf Revision `am1a20261206` stehen. Prüfen Sie den
Stand vor dem Versionswechsel mit `docker compose exec backend alembic current`.
Falls eine frühere Revision angezeigt wird, aktualisieren Sie die Datenbank
zuerst mit der bisherigen Migrationskette. Erstellen Sie danach eine frische,
geprüfte Sicherung und wechseln Sie erst dann auf die öffentliche Version.

Richten Sie vor dem ersten Update die
[restic-Datensicherung](backup-restore.md) ein. Erstellen Sie bei laufendem
Backend eine Sicherung. Setzen Sie das Update erst fort, wenn die Sicherung
erfolgreich abgeschlossen ist.

```bash
docker compose exec backend python -m scripts.sicherung_restic sichern
git pull --ff-only
docker compose build --pull
docker compose up -d
```

Prüfen Sie danach den Dienststatus, die Anmeldung und den Dokumentabruf.
Falls eine Schema-Migration fehlschlägt und Sie zur vorigen Version
zurückkehren, stellen Sie zuvor Datenbank und Dokumente aus demselben
restic-Snapshot wieder her.

## Wiederherstellung und regelmäßige Sicherungen

Richten Sie tägliche Sicherungen außerhalb der Nutzungszeit ein und wählen Sie
ein Sicherungsziel außerhalb des Pi. Prüfen Sie SQLite, Dokumente und
Prüfsummen anhand einer Wiederherstellung auf einem Testsystem. Die Schritte
stehen in der [Anleitung zur Datensicherung und Wiederherstellung](backup-restore.md).

## Daten

Die SQLite-Datenbank liegt auf dem Host unter `./data/vermetris.db`, Dokumente
liegen unter `./data/dokumente/`. Für das restic-Ziel **Lokaler Ordner** wird
`./sicherung` oder der mit `VERMETRIS_SICHERUNG_ORDNER` konfigurierte Pfad als
`/sicherung` im Container eingebunden. Eine Sicherung umfasst Datenbank und
Dokumente gemeinsam.

`VERMETRIS_DOCUMENTS_DIR` verweist standardmäßig auf `/app/data/dokumente`.
Wenn Sie ein NAS außerhalb des Compose-Datenvolumes für die Dokumente nutzen,
stellen Sie denselben Mount für das Backend sowie die Sicherung und
Wiederherstellung bereit.
