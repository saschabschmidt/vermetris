# Datensicherung

Die Datensicherung läuft ausschließlich verschlüsselt über restic (Einstellungen → Datensicherung bzw.
Kommandozeile, siehe unten). Es gibt keinen unverschlüsselten Tar-Weg mehr.

## Neu: Datensicherung über die Oberfläche (restic)

Vermetris erstellt einen konsistenten Stand aus Datenbank (SQLite-Online-Backup), allen Dokumenten
einschließlich Papierkorb und den verschlüsselten Schlüsseln der aktiven Authenticatoren. Das Manifest enthält SHA-256-Prüfsummen. Dafür sind ändernde Anfragen für wenige Sekunden gesperrt (Antwort 503
„Datensicherung erstellt gerade einen Stand“), Lesen geht weiter. Danach überträgt [restic](https://restic.net)
(BSD-Lizenz) den Stand **verschlüsselt** und nur mit den Änderungen zu jedem aktiven Ziel und löscht alte Stände nach
den Aufbewahrungsregeln.

Der SQLite-Datenbankstand enthält Konten und Passwort-Hashes. In der verschlüsselten Schlüsseldatei der Sicherung
liegt ausschließlich die zu jedem aktiven Faktor passende Schlüsselversion. `.env`, Instanzschlüssel,
Sicherungspasswörter, WebDAV-Passwörter und GENESIS-Zugangsdaten bleiben separat. Bewahre den Schlüssel der
Geheimnisablage und das Sicherungspasswort vom Notfallblatt getrennt vom Sicherungsziel auf.

### Einmalig einrichten

Beschrieben für Docker Compose (z. B. auf einem Raspberry Pi, einem Server oder einem anderen Rechner). Ohne Docker gelten
dieselben Umgebungsvariablen; restic (und für WebDAV rclone) müssen dann installiert sein, z. B. `brew install restic rclone`.

1. Schlüssel für die Geheimnisablage in die `.env` neben `compose.yaml` (mindestens 32 Zeichen, **nicht verlieren, nicht ändern**):
   ```bash
   python3 -c "import secrets; print('VERMETRIS_GEHEIM_SCHLUESSEL=' + secrets.token_urlsafe(32))" >> .env
   ```
2. Für einen lokalen Ordner (USB-Platte, NAS, Samba): auf dem Rechner einhängen, auf dem Vermetris läuft, dem Benutzer aus `VERMETRIS_UID` geben und in
   der `.env` eintragen. Beispiel Samba:
   ```bash
   sudo mkdir -p /mnt/sicherung
   # /etc/fstab, eine Zeile (Zugangsdaten in /root/.smb-sicherung, chmod 600):
   # //nas.local/sicherung /mnt/sicherung cifs credentials=/root/.smb-sicherung,uid=1000,gid=1000,_netdev,nofail 0 0
   sudo mount /mnt/sicherung
   echo "VERMETRIS_SICHERUNG_ORDNER=/mnt/sicherung" >> .env
   ```
   Ohne Eintrag wird `./sicherung` im Projektordner verwendet – das liegt auf demselben Datenträger wie die Daten und
   schützt **nicht** vor Ausfall oder Verlust dieses Rechners. Vorher `mkdir -p sicherung` ausführen, sonst legt Docker den Ordner
   mit Root-Rechten an.
3. `docker compose build && docker compose up -d` (das Image enthält jetzt restic und rclone).
4. In Vermetris **Einstellungen → Datensicherung**: „Datensicherung einrichten“ (erzeugt das Sicherungspasswort),
   **Notfallblatt herunterladen und ausdrucken**, Ziel hinzufügen, „Verbinden“, Zeitplan einschalten, „Jetzt sichern“,
   danach „Sicherung prüfen“.

### Ziele

| Ziel | Eingabe | Hinweise |
| --- | --- | --- |
| Lokaler Ordner | Pfad aus Sicht des Backends, bei Docker `/sicherung` | USB, NAS oder Samba, auf dem Rechner eingehängt. Vermetris legt darin `vermetris/` an. |
| WebDAV / Nextcloud | Adresse, Benutzer, Passwort, Ordner | Nextcloud: `https://…/remote.php/dav/files/BENUTZER/`, am besten mit eigenem App-Passwort. Läuft über rclone (MIT-Lizenz). http nur ausdrücklich erlaubt. |
| Netzwerkfreigabe (SMB/NAS) | Server, Port (Standard 445), Freigabe, Unterordner, Benutzer, Domäne (optional), Passwort | Vermetris spricht das NAS direkt über rclone an – kein Einhängen auf dem Rechner nötig (im Docker-Container sind Host-Mounts nicht sichtbar). Repository: `rclone:vmziel:<Freigabe>/<Unterordner>/vermetris`. SMB nur im eigenen Netz verwenden; die Sicherung selbst ist durch restic verschlüsselt. |
| S3-kompatibel (z. B. Hetzner, IONOS, OVHcloud) | – | nächster Schritt |

### Netzwerkfreigabe (SMB/NAS) einrichten

Diese Zielart ist für ein NAS gedacht, das im Docker-Container nicht als Mount sichtbar ist. Vermetris
spricht die Freigabe selbst über SMB an (rclone im Image, Backend-Typ `smb`); es wird nichts auf dem
Host eingehängt.

1. Im NAS eine Freigabe anlegen (z. B. `sicherung`) und einen Benutzer mit Schreibrecht darauf vergeben.
2. In Vermetris **Einstellungen → Datensicherung → Ziel hinzufügen** die Art **„Netzwerkfreigabe (SMB/NAS)“**
   wählen und eingeben: Server (Hostname oder IP, z. B. `nas.local` oder `192.168.1.10`), Port (Standard 445),
   Freigabe, Unterordner (z. B. `vermetris-sicherung`), Benutzer, optional Domäne, Passwort.
3. „Verbinden“ – Vermetris legt das Repository `rclone:vmziel:<Freigabe>/<Unterordner>/vermetris` an oder
   erkennt eine vorhandene Sicherung. Fehlermeldungen nennen die Ursache (Server nicht erreichbar,
   Anmeldung fehlgeschlagen, Freigabe nicht gefunden), nie das Passwort.

### Fehlersuche SMB

Meldet Vermetris „SMB-Server nicht erreichbar“ oder „lässt sich im Container nicht auflösen“, obwohl das NAS
vom Mac/Rechner aus unter seinem Namen erreichbar ist, löst der Docker-Container den Namen meist nicht auf
(Bonjour/.local, NetBIOS). Prüfung im laufenden Container (synthetische Platzhalter `<Name>` bzw. `<IP>`):

```bash
# 1. Löst der Container den Namen auf?
docker compose exec backend getent hosts <Name>
# 2. Ist Port 445 vom Container aus erreichbar?
docker compose exec backend python -c "import socket; socket.create_connection(('<IP>', 445), 5); print('ok')"
```

Klappt 1 nicht, klappt 2 aber: In Vermetris die **IP-Adresse** des NAS als Server eintragen (z. B. `192.168.1.10`).
Meldet Vermetris „Das NAS bietet kein SMB2/SMB3 an“: SMB2/SMB3 in den Freigabe-Einstellungen des NAS aktivieren
(ältere Geräte bieten teils nur SMB1, das rclone nicht spricht). „Anmeldung fehlgeschlagen“: Benutzer, Passwort
und Domäne prüfen. „Freigabe nicht gefunden“: Namen der Freigabe prüfen.

**Sicherheitshinweis:** SMB nur im eigenen Netz verwenden (private Adresse bzw. Name aus dem eigenen Netz).
Vermetris zeigt einen entsprechenden Hinweis, wenn Server eine öffentliche Adresse oder ein Name mit
öffentlicher Domain ist. Die Sicherung selbst ist durch restic verschlüsselt; das SMB-Passwort liegt
verschlüsselt in der Geheimnisablage und wird nur obscured an rclone übergeben (Umgebungsvariable des
Unterprozesses, nie Kommandozeilenargument oder Log).

### Prüfen

„Sicherung prüfen“ (und auf Wunsch automatisch alle *n* Tage nach einer geplanten Sicherung) führt je Ziel
`restic check` aus und stellt den neuesten Stand probeweise in einen temporären Ordner wieder her: Dateien und
Prüfsummen laut Manifest, SQLite-Integrität, Migrationsstand und Zuordnung der Authenticator-Schlüssel. Die Probe
prüft die Schlüsseldatei mit dem konfigurierten Instanzschlüssel. Danach wird die Probe gelöscht.

### Vor jedem Update sichern (Kommandozeile)

Dieselbe Sicherung wie „Jetzt sichern“ in der Oberfläche, für alle aktiven Ziele; endet bei Fehlern mit
Exitcode ungleich 0:

```bash
docker compose exec backend python -m scripts.sicherung_restic sichern
```

### Sicherung vor der ersten öffentlichen Version

Bringen Sie bestehende Datenbanken mit der bisherigen Migrationskette auf
Revision `am1a20261206` und erstellen und prüfen Sie eine frische Sicherung,
bevor Sie die erste öffentliche Version installieren. Der
[Update-Abschnitt](pi-betrieb.md#update) beschreibt, wie Sie den Stand prüfen.

### Wiederherstellen (nur per Kommandozeile)

1. Passendes Release bereitstellen und in der Instanzkonfiguration den originalen `VERMETRIS_GEHEIM_SCHLUESSEL`
   setzen. Die übrigen Werte der `.env` aus der geschützten Instanzkonfiguration übernehmen.
2. `docker compose stop backend`, dann `mv data data-vor-restore-$(date +%Y%m%d%H%M%S) && mkdir data`.
3. Wiederherstellen – das Skript fragt nach dem Sicherungspasswort (Notfallblatt), bei WebDAV auch nach dem WebDAV-Passwort, bei SMB/NAS nach dem SMB-Passwort:
   ```bash
   # lokaler Ordner
   docker compose run --rm --no-deps backend python -m scripts.sicherung_restic restore \
     --repo /sicherung/vermetris --target /app/data
   # WebDAV/Nextcloud
   docker compose run --rm --no-deps backend python -m scripts.sicherung_restic restore \
     --webdav-url https://cloud.example.de/remote.php/dav/files/NAME/ --webdav-benutzer NAME \
     --webdav-ordner vermetris-sicherung --target /app/data
   # Netzwerkfreigabe (SMB/NAS), rclone-SMB-Repository; SMB-Passwort abgefragt oder aus SMB_PASSWORT
   docker compose run --rm --no-deps backend python -m scripts.sicherung_restic restore \
     --smb-server nas.local --smb-freigabe sicherung --smb-ordner vermetris-sicherung --smb-benutzer NAME \
     --target /app/data
   # --smb-ordner ist Pflicht und genau der in der Oberfläche angezeigte Unterordner (Standard „vermetris-sicherung“),
   # ohne das angehängte /vermetris – nur so findet die Kommandozeile dasselbe Repository wie die Oberfläche.
   # vorhandene Stände anzeigen: „liste“ statt „restore“ (ohne --target), älteren Stand mit --snapshot ID
   ```
   Das Skript prüft den Stand vor dem Einsetzen. Für Sicherungen in Format 1 mit aktiven Faktoren die passende
   separat gesicherte Datei schreibgeschützt bereitstellen und `--totp-ablage /pfad/geheimnisse.bin` ergänzen.
   Eine fehlende, unlesbare oder unpassende Datei bricht die Wiederherstellung ab.
4. `docker compose up -d` ausführen. Unter **Einstellungen → Datensicherung** mit **„Vorhandenes Passwort übernehmen“**
   das Passwort vom Notfallblatt übernehmen. WebDAV-, SMB- und GENESIS-Zugangsdaten erneut hinterlegen.
5. Anmeldung, Dokumentabruf und Rollen prüfen. Konten, Passwörter und Berechtigungen entsprechen dem Zeitpunkt
   der Sicherung. Sicherheitsrelevante Änderungen, die erst danach erfolgt sind, erneut anwenden.

Die Wiederherstellung widerruft beim Einsetzen des Datenbankstands gespeicherte Sitzungen und
Passwort-Rücksetztokens. Sie verwerfen offene TOTP-Einrichtungen und machen sämtliche gespeicherten
Wiederherstellungscodes ungültig. War eine Passwort-Neuvergabe offen, muss ein neuer Einmalcode ausgestellt werden.
Aktive Authenticatoren bleiben verwendbar. Für den ersten Login nach einem Restore bis zu einer Minute auf einen
neuen Zeitcode warten. Danach können Konten unter **Mein Konto → Wiederherstellungscodes erneuern** mit dem
aktuellen Passwort und einem frischen Authenticator-Code wieder acht Codes ausstellen.

Selbsttest im Container (schreibt nur in einen temporären Ordner): `docker compose exec backend python -m scripts.sicherung_restic selbsttest`.


---

## Alte Tar-Archive aus früheren Versionen

Frühere Versionen legten Datenbank und Dokumente als **Klartext-Tar-Archive** ab (z. B. unter `backups/`).
Diese Archive enthalten unverschlüsselte personenbezogene Daten. Prüfe, ob du sie noch brauchst; wenn nicht,
lösche sie sicher (die Ordner `backups/` und `sicherung/` sind über `.gitignore` vor versehentlichem Commit geschützt).
Neue Sicherungen entstehen nur noch verschlüsselt über restic.
