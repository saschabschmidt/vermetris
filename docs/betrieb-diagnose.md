# Betriebsdiagnose und sichere Fehlerbehandlung

## Zustände prüfen

```bash
docker compose config --quiet
docker compose ps
docker compose logs --tail=150 backend
docker compose logs --tail=150 web
curl -f http://127.0.0.1:8080/health
docker compose exec backend alembic current
docker compose exec backend python -m scripts.sicherung_restic --help
```

**Achtung:** `/health` ist öffentlich, enthält aber keine Objekt- oder Mieterdaten. Ein erfolgreicher Healthcheck allein beweist weder die Anmeldung noch die Vollständigkeit des Backups.

## Typische Fehler

| Symptom | Mögliche Ursache | Sichere Maßnahme |
|---|---|---|
| Backend startet nicht, `VERMETRIS_SESSION_SECRET` | Login-Secret leer/zu kurz | Zugangsdaten offline erzeugen und in `.env` eintragen, danach neu starten |
| Backend startet nicht, `DATABASE ... Revision` | Alembic nicht auf Head | Schema- und Git-Version abgleichen; vor Migration Backup |
| Web erreichbar, API 502 | Backend nicht gesund oder Migration fehlgeschlagen | Backend-Log/Healthcheck prüfen, nichts automatisch löschen |
| API 401 | Keine gültige Sitzung | Login wiederholen; Cookie-Einstellungen prüfen |
| API 403 | CSRF-Token/Origin stimmt nicht | Browser neu laden, keine unsicheren Cross-Origin-Ausnahmen einbauen |
| Dokumente 503 | NAS-Mount fehlt oder Speicher nicht beschreibbar | Mount und Rechte korrigieren, nicht auf anderen ungesicherten Pfad ausweichen |
| Backup scheitert | Datenbank-/Dokumentenordner fehlt, SHA256 abweichend oder Datenträger voll | Speicher/Mount prüfen, **nicht** ein unvollständiges Archiv als Erfolg behandeln |
| Restore verweigert Ziel | Es existieren bereits Daten | Aktuelle Daten separat sichern/umbenennen und in leeres Ziel restaurieren |

## Anmeldung zurücksetzen

Der Bootstrap aus der geschützten `.env` wird beim ersten Start einmalig
übernommen. Bei einem bestehenden Konto ändert das Bearbeiten der Bootstrap-Werte
das Datenbank-Passwort nicht.

Für den Admin-Notfall die Backend-Instanz anhalten und den interaktiven
Kommandozeilenbefehl auf derselben migrierten Datenbank ausführen:

```bash
docker compose stop backend
docker compose run --rm --no-deps backend python -m scripts.benutzer admin-zuruecksetzen <login>
docker compose up -d backend
```

Der Befehl widerruft die Sitzungen und offenen Rücksetz-Tokens dieses Kontos.
Administratoren können anderen Konten ein kurz gültiges Einmal-Token ausstellen.

Einen Einmalcode zum Festlegen des Passworts gibt `docker compose run --rm --no-deps backend python -m scripts.benutzer einmalcode <login>` aus. Im öffentlichen Modus ist er für die Ersteinrichtung des zweiten Faktors nötig, etwa beim ersten Admin-Konto.

## Release-Freigabe

Keine Freigabe nur auf Basis der CI eines einzelnen Pull Requests. Vor einem Release den gemeinsamen Stand testen: Alembic upgrade/downgrade, Backend, Frontend, Browser-E2E, Docker-Compose-Start, Login/CSRF, Backup-Verifikation und **Wiederherstellung**. Vor dem produktiven Einsatz zusätzlich Pi ARM64 und geschützter Netzwerkzugang vor Ort prüfen.
