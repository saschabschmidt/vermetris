# Sicherheitsmeldungen

## Schwachstelle vertraulich melden

Melden Sie Sicherheitslücken per E-Mail an [security@saschaschmidt.tech](mailto:security@saschaschmidt.tech). Sobald das
Repository öffentlich und GitHub Private Vulnerability Reporting aktiviert ist,
können Sie auch im Bereich **Security and quality** des Repositories
**Report a vulnerability** wählen. Details zum Formular finden Sie in der
[GitHub-Anleitung zur privaten Meldung](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/report-privately).

Veröffentlichen Sie Schwachstellen und Belege weder in Issues noch in Pull
Requests oder Diskussionen. Geben Sie in der vertraulichen Meldung die betroffene
Version, den betroffenen Bereich und die beobachteten Auswirkungen an.

## Unterstützte Version und Ablauf

Sicherheitskorrekturen werden für die jeweils aktuelle Version bereitgestellt.
Der Meldeweg gilt für Quellcode, Docker-Images, Compose-Dateien, Dockerfile
und Dokumentation dieses Repositories. Dazu zählen auch Anmeldung, Sitzungen,
CSRF-Schutz, Dokumentenupload und Datensicherung. Bei Problemen mit der
Konfiguration einer einzelnen Instanz wenden Sie sich an deren Betreiber.
Hinweise zur sicheren Konfiguration finden Sie in der
[Anleitung für den lokalen Betrieb](docs/pi-betrieb.md) und der
[Hosting-Anleitung](docs/betrieb-hosting.md).

Das Ein-Personen-Projekt strebt eine Eingangsbestätigung innerhalb von sieben
Kalendertagen an. Nach der ersten Bewertung stimmt die Projektleitung die
nächsten Schritte mit Ihnen ab. Die Dauer der Behebung hängt von Schwere und
Aufwand ab. Bitte halten Sie die Details bis zum vereinbarten Termin vertraulich.
Die Veröffentlichung soll möglichst mit einer Korrektur oder einer
Schutzmaßnahme erfolgen. Auf Wunsch nennt das Projekt Sie in den
Veröffentlichungshinweisen. Ein Prämienprogramm gibt es derzeit nicht.

## Umgang mit sensiblen Belegen

Meldungen und Beispieldaten dienen der Untersuchung und Behebung. Zugriff
erhalten nur die unmittelbar Beteiligten. Senden Sie keine echten
personenbezogenen Daten von Mietern oder Eigentümern mit. Entfernen Sie auch
Zugangsdaten aus Anhängen und Protokollen. Beschreiben Sie das Problem abstrakt
oder verwenden Sie [synthetische Testdaten](tests/TESTDATEN.md). Sensible
Belege und übermittelte Beispieldaten werden nach Abschluss der Bearbeitung
gelöscht. Für die verbleibende Meldungsdokumentation gelten die
[Datenschutzhinweise für Mitwirkende und Meldende](PRIVACY.md).
