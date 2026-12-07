# Golden-Vertrag – unveränderte Basis

Basis: `c20963c3d5f9c1792bf358f975a91e90641de6dd`.

**Haltepunkt:** Diese Fixtures müssen auf der Basis mit unverändertem Produktionscode erzeugt und fachlich geprüft werden, bevor Produktionscode der steuerlichen Zuordnung umstrukturiert wird. Fehlende Fixtures sind ein Testfehler, kein Skip. Keine automatische Aktualisierung im normalen Lauf.

Die 28 Szenarien verwenden ausschließlich synthetische TEST-Daten und die unveränderten fachlichen Referenztests. Alle erfolgreichen Auswertungsantworten werden zusätzlich direkt mit `q5.auswertung` verglichen und zweimal berechnet. Der tatsächliche CSV-Endpunkt wird zu jedem Checkpoint abgefragt (auch bei Sperren). Ein Fixture enthält sämtliche Ergebnisfelder und die CSV-Bytes in Base64 (BOM, CRLF, Spaltenfolge, Formelinjektionsschutz unverändert), nur konkrete Versionen und Bestätigungszeitstempel werden in den verglichenen Daten durch Marker ersetzt. Die Originalversionen werden getrennt für den optionalen Hash-Audit gespeichert.

## Einmalige Aufnahme (nur vor Umstrukturierung)

```sh
VERMETRIS_Q5_GOLDEN_AUFZEICHNEN=ja python -m pytest tests/test_q5_golden.py -q
python -m pytest tests/test_q5_golden.py -q
VERMETRIS_Q5_GOLDEN_HASH_AUDIT=ja python -m pytest tests/test_q5_golden.py -q
```

Der Aufnahmemodus prüft die Produktionsdateien gegen die genaue Basis und lehnt unversionierte Produktionsdateien ab. Die 28 JSON-Dateien müssen überprüft und zusammen mit den Tests committed werden, bevor irgendein Produktionscode geändert wird. Ein Fehler im Basisszenario (insbesondere Erbfall) ist ein Befund, kein Anlass, die Sollwerte anzupassen. Bei Ausführung in CI ohne Fixtures erscheinen ausschließlich aus den synthetischen Testfällen erzeugte `Q5_GOLDEN_KANDIDAT`-Zeilen als Diagnose; diese sind keine Freigabe.

**Tatsächliche Aufnahme (24.11.2026):** Die 28 Fixtures stammen aus dem CI-Lauf 45478496549 auf Head `deee52e` (Produktionscode identisch mit der Basis, geprüft per `git diff c20963c deee52e -- app migrations scripts frontend …`: leer). Jedes Szenario hat dort seine fachlichen Sollwert-Assertions bestanden und ist nur an den fehlenden Fixtures gescheitert. Die `Q5_GOLDEN_KANDIDAT`-Zeilen wurden unverändert übernommen (nur formatiert) und je Checkpoint gegen die Referenzwerte aus Konzept Abschnitt 6 und den externen Prüfberichten geprüft. In der CI läuft der Hash-Audit automatisch mit (`CI=true`).

Nach **jedem** Refactoring-Schritt die beiden letzten Befehle erneut ausführen. Fingerprints bei Abweichung untersuchen (z. B. Zeitstempel); keine stillschweigende Neugenerierung. Vor und nach der Umstrukturierung außerdem das vollständige OpenAPI-JSON mit identischen Umgebungsbedingungen exportieren und vergleichen.

Keine Steuerberatung; Ergebnisse vor Abgabe steuerlich prüfen lassen.
