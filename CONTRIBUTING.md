# Beitragen zu vermetris

Danke für dein Interesse an vermetris! Dieses Dokument beschreibt die Lizenzbedingungen für Beiträge und den Entwicklungs-Workflow.

## Lizenzvereinbarung für Programmbeiträge — Fassung 1.0 (2026-11-26)

> Ich stelle meinen in diesem Pull Request bezeichneten Programmbeitrag bei seiner Veröffentlichung der Allgemeinheit unter der GNU Affero General Public License, Version 3, zur Verfügung. Ich gestatte Sascha Schmidt, den Beitrag unter dieser Lizenz zu veröffentlichen. Die Rechte der Allgemeinheit aus der AGPL gelten unabhängig von der folgenden Rechtseinräumung.
>
> Zusätzlich räume ich Sascha Schmidt für die Dauer der gesetzlichen Schutzfrist ein einfaches, weltweites Nutzungsrecht ein, soweit ich über die betreffenden Rechte verfügen darf. Er darf den Beitrag im Rahmen von vermetris und dessen Weiterentwicklungen vervielfältigen, bearbeiten, mit anderen Bestandteilen verbinden, in Quell- und Objektcodeform verbreiten, öffentlich zugänglich machen und über Netzwerke betreiben. Ich ermächtige ihn ausdrücklich, Dritten hierfür im eigenen Namen einfache Nutzungsrechte einzuräumen, auch entgeltlich und zu anderen Bedingungen als der AGPL. Die zusätzliche Rechtseinräumung erfolgt unentgeltlich und erfasst die hier genannten, bei Vertragsschluss bekannten Nutzungsarten. Gesetzlich zwingende Ansprüche und Rechte bleiben unberührt.
>
> Meine eigenen Nutzungs- und Lizenzierungsbefugnisse sowie meine Urheberpersönlichkeitsrechte bleiben bestehen. Ich kennzeichne fremde Bestandteile mit Herkunft und Lizenz und benenne Rechte Dritter, soweit sie der vorgesehenen Rechtseinräumung entgegenstehen können. Handle ich für einen Rechteinhaber, gebe ich an, wen ich vertrete, und bestätige meine Befugnis zur Rechtseinräumung.

Die zusätzliche Rechtseinräumung setzt die ausdrückliche Zustimmung jedes betroffenen Rechteinhabers oder einer vertretungsberechtigten Person zur verlinkten Fassung dieser Vereinbarung voraus. Vor dem Merge dokumentieren wir in der privaten Ablage des Projektinhabers die erklärende Person, gegebenenfalls den vertretenen Rechteinhaber, die Fassung, den Zeitpunkt und die erfassten Commits (im PR genügt ein Prüfvermerk). Für neu hinzukommende, bisher nicht erfasste Beiträge holen wir die Zustimmung vor dem Merge ein.

Die Vereinbarung wird versioniert; das PR-Template nennt die jeweils geltende Fassung und verlinkt den festen Vertragstext (Tag oder Commit-Stand), nicht eine veränderliche Branch-Referenz.

Rechtliche Eckpunkte dieser Fassung:

- Es findet keine Übertragung des Urheberrechts statt (nach deutschem Recht nicht möglich, § 29 Abs. 1 UrhG); eingeräumt wird ein einfaches Nutzungsrecht mit ausdrücklicher Befugnis, Dritten einfache Nutzungsrechte einzuräumen — auch entgeltlich (kommerzielle Lizenzen).
- Die Vereinbarung erfasst nur die bei Vertragsschluss bekannten Nutzungsarten (§ 31a UrhG bleibt unberührt).
- Urheberpersönlichkeitsrechte (insbesondere Namensnennung) bleiben bestehen und werden über die Datei `AUTHORS` umgesetzt.

## DCO-Sign-off

Für Pull Requests gilt ein DCO-Sign-off je Commit.

```bash
Signed-off-by: Name <E-Mail>
```

z. B. via `git commit -s`. Mit `Signed-off-by` bestätigst du für den jeweiligen Commit den [Developer Certificate of Origin 1.1](https://developercertificate.org/). Die Zustimmung zur kommerziellen Zusatzlizenz gibst du separat ab (siehe PR-Template).

Bitte verwende für den Sign-off eine GitHub-noreply-Adresse (`…@users.noreply.github.com`); eine private E-Mail-Adresse ist nicht erforderlich und wird nicht öffentlich verlangt.

Vor dem Merge prüfen die Maintainer die Zustimmung zur Lizenzvereinbarung und die Sign-offs aller beteiligten Personen und erhalten sie beim Squash-Merge. Die Lizenzzustimmung wird je erklärender Person mit Fassung, Zeitpunkt, erfassten Commits und gegebenenfalls vertretenem Rechteinhaber dokumentiert.

## KI-gestützte Beiträge

KI-Werkzeuge (z. B. Code-Assistenten) sind für Beiträge erlaubt. Dafür gelten diese Regeln:

- Jeder Commit, bei dem ein KI-Werkzeug substanziell mitgewirkt hat, trägt den Trailer `Assisted-by: <Werkzeug>` (ohne Link), z. B. `Assisted-by: Claude Code`.
- `Signed-off-by` darf nur eine menschliche Person leisten, die den Beitrag tatsächlich verantwortet und inhaltlich hinter ihm steht. Ein KI-Werkzeug signiert nicht.
- Die Verantwortung für den gesamten Beitrag – einschließlich Korrektheit, Lizenzierung von Drittcode und Datenschutz – liegt bei der einreichenden Person.

## Datenschutz

Beim Beitragen entstehen personenbezogene Daten (öffentliche Git-Metadaten wie Name und Commit-E-Mail-Adresse sowie der private Zustimmungsnachweis). Informationen für Betroffene nach Art. 13 DSGVO: siehe [PRIVACY.md](PRIVACY.md).

## Entwicklungs-Workflow

1. Feature-Branch von `main` erstellen
2. Änderung umsetzen
3. Tests ergänzen bzw. anpassen (`python -m pytest -n auto`; ohne Parallelität: `python -m pytest`)
4. Pull Request öffnen und das Template vollständig ausfüllen

### Tests und CI-Minuten

Vor jedem Push lokal grün: `python -m pytest -n auto` (alle Kerne parallel, wie in der CI; ohne Parallelität: `python -m pytest`), im Ordner `frontend` `npm run lint` und `npm run build`, nach Möglichkeit auch die betroffenen Browsertests (`npx playwright test e2e/<datei>.spec.ts`; einmalig `npx playwright install --with-deps chromium`).

Wer Chromium lokal nicht starten kann, prüft Browsertests gezielt mit dem Workflow „E2E einzeln“ statt mit der vollständigen CI. Jeder Push auf einen Branch mit offenem Pull Request startet die volle CI; den zu prüfenden Stand deshalb zuerst auf einen temporären Branch ohne Pull Request pushen, für jeden Lauf einen eigenen (z. B. mit fortlaufender Nummer):

```bash
# Auswahl als Trailer im obersten Commit (ohne eigene Änderung: leerer Commit)
git commit --allow-empty -m "E2E prüfen" -m "E2E-Spec: e2e/bank.spec.ts e2e-auth/sitzung.spec.ts" -m "E2E-Grep: <optional>"
git push origin HEAD:refs/heads/e2e-test/<name>-<n>      # startet den Lauf
gh run list --workflow "E2E einzeln" --branch e2e-test/<name>-<n> -L 1 --json databaseId,headSha,status,conclusion,url
gh run view <run-id> --log-failed
git push origin --delete e2e-test/<name>-<n>              # danach aufräumen
git reset --soft HEAD~1                                    # den leeren Prüf-Commit lokal wieder entfernen
```

Mit Rechten für GitHub Actions geht alternativ `gh workflow run "E2E einzeln" --ref e2e-test/<name>-<n> -f spec="…" [-f grep="…"]`.

Weil jeder Testbranch genau einen Lauf hat, ist `-L 1` eindeutig; nur den angezeigten `headSha` auf den PR-Branch übernehmen. Bei einem roten Lauf alle Fehler aus dem Bericht auf einmal beheben und erst dann erneut prüfen bzw. auf den PR-Branch pushen. Für den Merge zählt allein die vollständige CI auf dem exakten Head des Pull Requests.
