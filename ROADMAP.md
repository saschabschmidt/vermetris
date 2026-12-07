# Entwicklungsplan

Dieser Plan zeigt, woran nach der ersten Version gearbeitet wird. Er ist eine Absicht, keine Zusage: Reihenfolge und Umfang können sich ändern. Einzelne Aufgaben werden als Issues geführt; Vorschläge und Fehlermeldungen sind dort willkommen. Was erledigt ist, steht im [CHANGELOG](CHANGELOG.md).

## Als Nächstes: Fachliche Funktionen

- **Ein Darlehen für mehrere Objekte.** Ein Bankvertrag wird einmal erfasst und nach der Mittelverwendung als Betrag je Objekt aufgeteilt. Vermetris legt daraus Teildarlehen je Objekt an, verteilt Raten, Sondertilgungen und Ablösungen und teilt Abbuchungen im Bankabgleich automatisch auf. Bis dahin beschreibt das [Handbuch](docs/anwenderhandbuch.md) den Weg mit einem Darlehen je Objekt.
- **Wirtschaftsplan aus der Betriebskostenabrechnung.** Beim Erstellen der Abrechnung lassen sich die Zeilen als Vorschlag für den neuen Wirtschaftsplan der WEG übernehmen. Daraus entstehen das Hausgeld als wiederkehrende Ausgabe (umlegbar, nicht umlegbar, Rücklagenzuführung) und ein Vorschlag für angepasste Nebenkostenvorauszahlungen, getrennt nach dem Ergebnis der Abrechnung und den erwarteten Änderungen laut Wirtschaftsplan.
- **WEG-Jahresabrechnung mit Einzelpositionen** (in Prüfung). Positionen aus dem Jahresabschluss der WEG erfassen, statt nur die Summen des Wirtschaftsplans.

## Datenschutz, Sicherheit und Betrieb

- Auskunft und Löschung personenbezogener Daten über die Oberfläche, Lösch- und Aufbewahrungsfristen mit Voreinstellungen.
- Zurücksetzen der Zwei-Faktor-Anmeldung durch einen Admin; robustere Drosselung fehlgeschlagener Anmeldungen.
- Begrenzte Protokolle, Dateinamen ohne Personenbezug, Hinweise auf Dienste Dritter.
- Container: Bereitschaftsprüfung, Produktivimage ohne Testpakete, weitere Härtung.

## Qualität und Dokumentation

- Python-Lint und Typprüfung in der CI, einheitliche Zeitbasis mit Zeitzonen.
- Codestruktur nach Fachgebieten statt nach technischen Schichten.
- Technische Dokumentation als Anhang jedes Releases.
- Öffentliche Dokumentation zum Mehrbenutzerbetrieb (Rollen, Zugriffsregeln) und zum Datenschutzkonzept für Betreiber.

## Später

- Abruf von Kontoumsätzen direkt von der Bank (FinTS) statt Dateiimport.

Nicht geplant sind Anpassungen für Österreich und die Schweiz; Vermetris ist auf deutsches Miet- und Steuerrecht ausgerichtet.
