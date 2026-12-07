# Öffentlich erreichbar, selbst betrieben

Für dieses Betriebsprofil verlangt Vermetris HTTPS, eine verpflichtende
Zwei-Faktor-Anmeldung, ein sicheres Sitzungscookie und getrennte Schlüssel für
Sitzungen und Geheimnisablage. Vermetris prüft die Voraussetzungen beim Start.
Für **Lokal im eigenen Netz** gilt die [Anleitung zum Pi-Betrieb](pi-betrieb.md).

Die [Leerlaufzeit der Sitzung](pi-betrieb.md#konfiguration) wird auch im öffentlichen Betrieb mit `VERMETRIS_SITZUNG_LEERLAUF_MINUTEN` eingestellt. Standard sind 30 Minuten. Jede Sitzung endet spätestens 12 Stunden nach der Anmeldung.

## Reverse Proxy und TLS

`compose.oeffentlich.yaml` ist die Ergänzung zur Basisdatei für öffentliches Hosting. Sie ersetzt deren Portfreigaben für den Webcontainer durch HTTP 80 und HTTPS 443. Der API-Container ist ausschließlich im Compose-Netz erreichbar. Die feste interne IPv4-Adresse des Webcontainers ist zugleich der einzige konfigurierte vertrauenswürdige Peer der API. Dazu braucht es Docker Compose mit Unterstützung für `!override`. [Compose-Referenz zum Ersetzen von Werten](https://docs.docker.com/reference/compose-file/merge/#replace-value)

| Einstellung | Wert |
|---|---|
| `VERMETRIS_TLS_HOSTNAME` | Kleingeschriebener DNS-Name, der vom TLS-Zertifikat abgedeckt wird |
| `VERMETRIS_BIND_ADDRESS` | Explizite Host-Bind-Adresse für die beiden Web-Ports |
| `VERMETRIS_TLS_PROXY_NETZ` | Privates IPv4-Subnetz für diese Instanz |
| `VERMETRIS_TLS_PROXY_IP` | Feste Adresse des Webcontainers in diesem Subnetz |
| `VERMETRIS_TLS_ZERTIFIKATE_DIR` | Verzeichnis außerhalb des Git-Checkouts mit `fullchain.pem` und `privkey.pem`, schreibgeschützt eingebunden |

Die Ergänzung setzt die öffentliche Origin auf `https://` plus DNS-Name und aktiviert sichere Sitzungscookies. Sie rendert die TLS-Konfiguration beim Start. Ein fehlendes Zertifikat oder ein Fehler beim Schreiben der Konfiguration stoppt den Webcontainer. Zertifikat und privater Schlüssel müssen für nginx aus dem eingebundenen Verzeichnis erreichbar sein. Prüfen Sie nach der Erneuerung des Zertifikats die Proxy-Konfiguration und laden Sie nginx neu.

Klonen Sie das Repository und legen Sie `.env` und die Datenverzeichnisse wie
bei der [Erstinstallation](pi-betrieb.md#erstinstallation) an. Erzeugen Sie dort
wie beschrieben die Bootstrap-Zugangsdaten. Tragen Sie die Tabellenwerte und
die unten beschriebenen Schlüssel in `.env` ein. Verwenden Sie beim Prüfen und
Starten beide Compose-Dateien.

```sh
docker compose -f compose.yaml -f compose.oeffentlich.yaml config --quiet
docker compose -f compose.yaml -f compose.oeffentlich.yaml up -d --build
```

Browserseiten leiten über HTTP auf die konfigurierte HTTPS-Origin um. API-Aufrufe und `/health` erhalten über HTTP 404. Vom Backend erzeugte API-Pfadweiterleitungen bleiben auf der HTTPS-Origin unter `/api/`. nginx akzeptiert TLS 1.2 und 1.3. HTTPS-Antworten tragen HSTS für den konfigurierten Host, eine Content Security Policy mit lokalen Quellen für Skripte und Styles, `frame-ancestors 'none'`, `nosniff`, `no-referrer` und `X-Frame-Options: DENY`. Die API-Dokumentation bleibt über den lokalen Admin-Zugang verfügbar. Für Anmeldung und Rücksetzung überschreibt der öffentliche Proxy die IP- und Transportheader aus der tatsächlichen Verbindung. Der Backend-Healthcheck läuft intern.

### Proxy-Prüfung

Mit nginx und OpenSSL im `PATH` startet `python -m pytest -q tests/test_hosting_proxy.py` den Proxy auf Loopback-Ports mit einem Testzertifikat und synthetischem Backend. Der Lauf prüft die HTTPS-Weiterleitung für Browserseiten, die Sperre von HTTP-API-Aufrufen, TLS-Versionen, HTTPS-Header für Erfolgs- und Fehlerantworten sowie die Header an der API-Grenze.

## Erstanmeldung und Faktorersatz

Nach dem Start und **vor der ersten Anmeldung** erzeugen Sie für das in `.env`
konfigurierte Administratorkonto einen Einmalcode. Ersetzen Sie `admin` durch
den Wert von `VERMETRIS_ADMIN_USER`, falls Sie ihn geändert haben.

```sh
docker compose -f compose.yaml -f compose.oeffentlich.yaml exec backend python -m scripts.benutzer einmalcode admin
```

Öffnen Sie die konfigurierte HTTPS-Adresse. Wählen Sie **Mit Einmalcode
Passwort festlegen**, geben Sie den Einmalcode ein und speichern Sie Ihr neues
Passwort. Der Code ist einmal verwendbar. Das Ablaufdatum steht in der
Befehlsausgabe. Die Ausstellung des Codes widerruft frühere Sitzungen des
Kontos. Melden Sie sich anschließend
mit dem Benutzernamen und dem neuen Passwort an. Bei Konten ohne zweiten
Faktor öffnet sich die Authenticator-Einrichtung. Geben Sie den angezeigten
Schlüssel in Ihre Authenticator-App ein und bestätigen Sie innerhalb von zehn
Minuten den aktuellen sechsstelligen Zeitcode. Vermetris zeigt einmalig acht
Wiederherstellungscodes. Bewahren Sie sie sicher auf. Beim Wechsel in den
öffentlichen Betrieb müssen sich Personen mit älteren Sitzungen ohne
Faktornachweis erneut anmelden.

Wenn Sie den Zugriff auf Ihre Authenticator-App verlieren, geben Sie bei der
Anmeldung das Passwort und einen unbenutzten Wiederherstellungscode ein.
Vermetris beendet die bisherigen Sitzungen und öffnet die Einrichtung des
Ersatzfaktors. Seine Bestätigung ersetzt alle bisherigen
Wiederherstellungscodes. Bei einem Abbruch ist der verwendete Code verbraucht.
Bei der nächsten Anmeldung können Sie den bisherigen Authenticator oder einen
weiteren unbenutzten Wiederherstellungscode verwenden.

Gehen Authenticator-App und alle Wiederherstellungscodes verloren, gibt es
derzeit keinen Weg, den zweiten Faktor zurückzusetzen; die
Passwort-Rücksetzung lässt ihn bestehen. Eine Rücksetzung durch den Admin und
auf der Kommandozeile ist geplant. Bewahren Sie die Wiederherstellungscodes
deshalb getrennt vom Telefon auf und richten Sie, wenn möglich, ein zweites
Admin-Konto ein.

## Schlüssel, Sicherungen und Updates

- Erzeugen Sie pro Instanz getrennte Schlüssel für `VERMETRIS_SESSION_SECRET`
  und `VERMETRIS_GEHEIM_SCHLUESSEL` mit je mindestens 32 zufälligen Bytes in
  Base64url, zum Beispiel mit
  `python3 -c 'import secrets; print(secrets.token_urlsafe(32))'`. Der bereits
  erzeugte Sitzungsschlüssel aus den Bootstrap-Zugangsdaten erfüllt diese
  Vorgabe. Bewahren Sie den Schlüssel der Geheimnisablage getrennt vom
  Sicherungsziel auf. Sie benötigen ihn, um die mit restic gesicherten
  verschlüsselten Schlüssel der Authenticatoren nach einem Ausfall wiederherzustellen.
- Verwenden Sie für jede unabhängige Verwaltung eine eigene Instanz mit
  Datenbank, Dokumenten, Schlüsseln und Sicherungen. Einrichtung und Test der
  Wiederherstellung beschreibt die [Anleitung zur Datensicherung](backup-restore.md).
- Bei Verlust des Admin-Passworts steht der
  [CLI-Notfallweg](betrieb-diagnose.md#anmeldung-zurücksetzen) zur Verfügung.
  Geben Sie dabei für alle Compose-Aufrufe beide Compose-Dateien an. Halten
  Sie fest, wer Zertifikate, Schlüssel und Sicherungen verwaltet.
- Das nginx-Access-Log ist deaktiviert. Beschränken Sie den Zugriff auf die
  verbleibenden Fehler- und Containerlogs und legen Sie eine zur Instanz
  passende Aufbewahrungsdauer fest. Verwenden Sie bei Supportfällen Auszüge
  ohne Zugangsdaten und personenbezogene Inhalte.

Sichern Sie vor jedem Update bei laufendem Backend mit restic und setzen Sie
das Update erst nach erfolgreicher Sicherung fort.

```sh
docker compose -f compose.yaml -f compose.oeffentlich.yaml exec backend python -m scripts.sicherung_restic sichern
git pull --ff-only
docker compose -f compose.yaml -f compose.oeffentlich.yaml build --pull
docker compose -f compose.yaml -f compose.oeffentlich.yaml up -d
```

Prüfen Sie nach dem Update Datenbankschema, Anmeldung mit zweitem Faktor und
Dokumentabruf.

## AGPL für Betreiber

Wenn Sie eine geänderte Fassung von Vermetris über ein Netz betreiben, müssen
Sie allen Nutzern, die über das Netz mit dieser Fassung interagieren, den
vollständigen zugehörigen Quellcode dieser Fassung deutlich sichtbar und
kostenlos zum Abruf über einen Netzserver anbieten. Das verlangt § 13 der
[AGPL-3.0](../LICENSE).

Die Vermetris-Oberfläche hat dafür noch keinen eingebauten Link. Dieser Punkt
ist offen. Stellen Sie das Quellcodeangebot für Ihre geänderte Fassung selbst
bereit, etwa über einen für alle Nutzer sichtbaren Link auf der Anmeldeseite.
