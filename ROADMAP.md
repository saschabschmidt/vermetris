# Entwicklungsplan

Dieser Plan zeigt, woran nach der ersten Version gearbeitet wird. Er ist eine Absicht, keine Zusage: Reihenfolge und Umfang können sich ändern. Einzelne Aufgaben werden als Issues geführt; Vorschläge und Fehlermeldungen sind dort willkommen. Was erledigt ist, steht im [CHANGELOG](CHANGELOG.md).

## Als Nächstes: Fachliche Funktionen

- **Ein Darlehen für mehrere Objekte.** Ein Bankvertrag wird einmal erfasst und nach der Mittelverwendung als Betrag je Objekt aufgeteilt. Vermetris legt daraus Teildarlehen je Objekt an, verteilt Raten, Sondertilgungen und Ablösungen und teilt Abbuchungen im Bankabgleich automatisch auf. Bis dahin beschreibt das [Handbuch](docs/anwenderhandbuch.md) den Weg mit einem Darlehen je Objekt.
- **Wirtschaftsplan aus der Betriebskostenabrechnung.** Beim Erstellen der Abrechnung lassen sich die Zeilen als Vorschlag für den neuen Wirtschaftsplan der WEG übernehmen. Daraus entstehen das Hausgeld als wiederkehrende Ausgabe (umlegbar, nicht umlegbar, Rücklagenzuführung) und ein Vorschlag für angepasste Nebenkostenvorauszahlungen, getrennt nach dem Ergebnis der Abrechnung und den erwarteten Änderungen laut Wirtschaftsplan.
- **WEG-Jahresabrechnung mit Einzelpositionen** (in Prüfung). Positionen aus dem Jahresabschluss der WEG erfassen, statt nur die Summen des Wirtschaftsplans.

## Steuer und Zusammenarbeit mit der Steuerberatung

- **Steuerjahr abschließen.** Ein Jahr wird nach der Übergabe festgeschrieben. Spätere Änderungen bleiben möglich, werden aber sichtbar gekennzeichnet und als Nachtrag ausgewiesen.
- **Übergabepaket je Steuerjahr.** Ein ZIP mit der Aufstellung für die Anlage V, der Einzelpostenliste, dem AfA-Verzeichnis, Zinsbescheinigungen, Grundsteuer- und Hausgeldabrechnungen und den zugehörigen Belegen. Jede Summe verweist auf ihre Belege.
- **Anlage V nach Zeilen des aktuellen Vordrucks**, damit die Werte ohne Umrechnung übernommen werden können.
- **Weitere Hinweise** neben der Prüfung der 15-%-Grenze: Ablauf der zehnjährigen Haltefrist nach § 23 EStG je Objekt und verbilligte Vermietung unter 66 % der ortsüblichen Miete (dafür eine Vergleichsmiete je Einheit). Es bleiben Hinweise; die Bewertung trifft die Steuerberatung.
- **Zugang für die Steuerberatung.** Eine eigene Rolle mit anpassbaren Rechten: Steuerdaten und freigegebene Dokumente einsehen, Übergabepakete selbst herunterladen und auf Wunsch Buchungen erfassen oder korrigieren. Änderungen durch die Kanzlei werden protokolliert und kenntlich gemacht, abgeschlossene Jahre bleiben geschützt. Der Eigentümer legt fest, welche Objekte und Jahre sichtbar sind.

## Finanzierung und Unterlagen für Banken

- **Mietaufstellung zum Stichtag** als PDF und Excel-Datei: je Einheit Fläche, Vertragsbeginn, Kaltmiete, Miete je m², Vorauszahlung, Index- oder Staffelmiete, Leerstand und Rückstände. Mieternamen lassen sich pseudonymisieren.
- **Immobilienaufstellung für die Selbstauskunft**: je Objekt Verkehrswert, Restschuld, Kreditgeber, Zinsbindung, Rate und Miete in der Gliederung üblicher Bankformulare.
- **Zinsszenarien zum Ende der Zinsbindung**: Rate und Kapitaldienstdeckung bei höheren Anschlusszinsen.
- **Unterlagen je Objekt** mit Übersicht, was vorliegt und wie aktuell es ist (etwa Grundbuchauszug, Flurkarte, Wohnflächenberechnung, Energieausweis, Teilungserklärung, Versicherungsnachweis), dazu die Energieeffizienzklasse als Stammdatum.
- Alle Unterlagen entstehen als freigegebener Ausschnitt: Der Eigentümer entscheidet, was weitergegeben wird.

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
- Demo-Bestand mit erfundenen Daten, der sich per Befehl in eine leere Instanz laden lässt.

## Später

- Abruf von Kontoumsätzen direkt von der Bank (FinTS) statt Dateiimport.

Nicht geplant sind Anpassungen für Österreich und die Schweiz; Vermetris ist auf deutsches Miet- und Steuerrecht ausgerichtet.
