# Herkunft des Quellcodes

Dieses Dokument beschreibt, wie Vermetris entstanden ist und wer die Rechte am Quellcode hält. Es ergänzt [LICENSE](LICENSE), [AUTHORS](AUTHORS) und [CONTRIBUTING.md](CONTRIBUTING.md). Es ist keine Rechtsberatung.

## Urheber und Verantwortung

Vermetris wurde von **Sascha Schmidt** (Projektinhaber) entwickelt. Er hat Anforderungen, fachliche Regeln und Architektur festgelegt, jede Änderung beauftragt, geprüft oder prüfen lassen und über die Aufnahme entschieden. Er verantwortet den gesamten Quellcode dieser Veröffentlichung und hält die Rechte, die für die Lizenzierung unter `AGPL-3.0-only` und für eine mögliche kommerzielle Zweitlizenz nötig sind.

Bis zu dieser Veröffentlichung gibt es **keine Beiträge Dritter**. Ausgenommen sind:

- automatische Aktualisierungen von Abhängigkeiten (Dependabot);
- automatisch erzeugte Dateien wie die API-Typen im Frontend, die der CI-Bot (`github-actions[bot]`) nachführt.

Komponenten Dritter (Bibliotheken, Schriften) stehen unter ihren eigenen Lizenzen. Die Hinweise dazu entstehen beim Build und werden unter `/lizenzen` ausgeliefert.

## Einsatz von KI-Werkzeugen

Vermetris wurde mit erheblicher Unterstützung durch KI-Werkzeuge geschrieben. Eingesetzt wurden:

- **Claude** (Anthropic), als Claude Code: Umsetzung, Code-Review, Fachkonzepte und Prüfberichte;
- **Mistral Vibe** (Mistral AI): Umsetzung einzelner Arbeitspakete;
- **ChatGPT und Codex** (OpenAI): Umsetzung einzelner Arbeitspakete und Dokumentation.

Die Werkzeuge haben Code, Tests und Dokumentation nach Vorgaben des Projektinhabers erstellt und geändert. Änderungen liefen über Pull Requests mit automatischen Tests (Backend, Frontend-Build, Browsertests, Container-Start, Abhängigkeitsprüfung). Erst danach wurden sie aufgenommen. Fachliche Entscheidungen, etwa zu Steuer, Mietrecht und Datenschutz, hat der Projektinhaber getroffen.

Die Werkzeuge waren keine Vertragspartner und haben keine Rechte eingebracht. Ob und in welchem Umfang KI-erzeugte Anteile urheberrechtlich geschützt sind, ist rechtlich nicht abschließend geklärt. Die Lizenz gilt für das Werk, wie der Projektinhaber es veröffentlicht.

## Entwicklungsgeschichte

Die Entwicklung begann am 08.02.2026 mit einem ersten Prototyp in einem privaten Repository; seit November 2026 wurde er dort kontinuierlich weiterentwickelt. Dieses öffentliche Repository beginnt mit einem einzigen Anfangscommit. Die private Historie mit allen Zwischenständen, Prüfvermerken und Arbeitsunterlagen wird nicht veröffentlicht und bleibt als Archiv beim Projektinhaber:

- Stand der Übernahme: Tag `vor-veroeffentlichung`, Commit `45ba668504e4459de8b0b7cc33d2334ff12e9805`
- Archiv: `git bundle` aller Referenzen, SHA-256 `cc1ab0e22ca977789659ab1c0b10c447604fd4337e768137d3ae0179940d7e0d`

Gründe dafür: Die private Historie enthält interne Steuerungsunterlagen und Werkzeugprotokolle. In der privaten Phase haben dort KI-Werkzeuge Commits signiert. Ein solches Sign-off ist keine Herkunftserklärung im Sinne des DCO und wird deshalb nicht übernommen.

## Regeln ab der Veröffentlichung

- Jeder Commit trägt ein `Signed-off-by` einer **menschlichen** Person nach dem DCO.
- Hat ein KI-Werkzeug substanziell mitgewirkt, steht im Commit `Assisted-by: <Werkzeug>`, ohne Link zu Sitzungen oder Protokollen.
- Die Einzelheiten und die Lizenzvereinbarung für Beiträge stehen in [CONTRIBUTING.md](CONTRIBUTING.md).
