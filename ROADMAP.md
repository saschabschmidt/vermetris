# Entwicklungsplan

Dieser Plan zeigt, woran nach der ersten Version gearbeitet wird. Er ist eine Absicht, keine Zusage: Reihenfolge und Umfang können sich ändern. Einzelne Aufgaben werden als Issues geführt; Vorschläge und Fehlermeldungen sind dort willkommen. Was erledigt ist, steht im [CHANGELOG](CHANGELOG.md).

## Als Nächstes: Fachliche Funktionen

- **Ein Darlehen für mehrere Objekte.** Ein Bankvertrag wird einmal erfasst und nach der Mittelverwendung als Betrag je Objekt aufgeteilt. Vermetris legt daraus Teildarlehen je Objekt an, verteilt Raten, Sondertilgungen und Ablösungen und teilt Abbuchungen im Bankabgleich automatisch auf. Bis dahin beschreibt das [Handbuch](docs/anwenderhandbuch.md) den Weg mit einem Darlehen je Objekt.
- **Wirtschaftsplan aus der Betriebskostenabrechnung.** Beim Erstellen der Abrechnung lassen sich die Zeilen als Vorschlag für den neuen Wirtschaftsplan der WEG übernehmen. Daraus entstehen das Hausgeld als wiederkehrende Ausgabe (umlegbar, nicht umlegbar, Rücklagenzuführung) und ein Vorschlag für angepasste Nebenkostenvorauszahlungen, getrennt nach dem Ergebnis der Abrechnung und den erwarteten Änderungen laut Wirtschaftsplan.
- **WEG-Jahresabrechnung mit Einzelpositionen** (in Prüfung). Positionen aus dem Jahresabschluss der WEG erfassen, statt nur die Summen des Wirtschaftsplans.

## Steuer und Zusammenarbeit mit der Steuerberatung

- **Steuerjahr abschließen.** Ein Jahr wird nach der Übergabe festgeschrieben. Spätere Änderungen bleiben möglich, werden aber sichtbar gekennzeichnet und als Nachtrag ausgewiesen.
- **Übergabepaket ergänzen:** Einzelposten auch als Excel-Datei, AfA-Verzeichnis als PDF, auf Wunsch Mieternamen und eine Abschlussversion, sobald es den Jahresabschluss gibt. Bescheinigungen und Abrechnungen des Jahres sind seit Version 0.4 enthalten.
- **Anlage V nach Zeilen des aktuellen Vordrucks**, damit die Werte ohne Umrechnung übernommen werden können.
- **Weitere Hinweise** neben der Prüfung der 15-%-Grenze: verbilligte Vermietung unter 66 % der ortsüblichen Miete (dafür eine Vergleichsmiete je Einheit). Es bleiben Hinweise; die Bewertung trifft die Steuerberatung.
- **Zugang für die Steuerberatung.** Eine eigene Rolle mit anpassbaren Rechten: Steuerdaten und freigegebene Dokumente einsehen, Übergabepakete selbst herunterladen und auf Wunsch Buchungen erfassen oder korrigieren. Änderungen durch die Kanzlei werden protokolliert und kenntlich gemacht, abgeschlossene Jahre bleiben geschützt. Der Eigentümer legt fest, welche Objekte und Jahre sichtbar sind.

## Finanzierung und Unterlagen für Banken

- **Immobilienaufstellung für die Selbstauskunft**: je Objekt Verkehrswert, Restschuld, Kreditgeber, Zinsbindung, Rate und Miete in der Gliederung üblicher Bankformulare.
- **Unterlagen je Objekt** mit Übersicht, was vorliegt und wie aktuell es ist (etwa Grundbuchauszug, Flurkarte, Wohnflächenberechnung, Energieausweis, Teilungserklärung, Versicherungsnachweis), dazu die Energieeffizienzklasse als Stammdatum.
- Alle Unterlagen entstehen als freigegebener Ausschnitt: Der Eigentümer entscheidet, was weitergegeben wird.

## Mahnwesen

Seit Version 0.3 lassen sich vorhandene Mahnungen, Mahn- und Vollstreckungsbescheide mit Posten, Zinsen nach dem Basiszinssatz, Kosten, Zahlungen und Vollstreckungsmaßnahmen erfassen, mit Forderungsaufstellung und Abrechnung für den Mieter. Als Nächstes:

- **Mahnschreiben erstellen.** Aus den offenen Forderungen eines Mietkontos entsteht eine Zahlungserinnerung oder Mahnung als PDF: offene Posten mit Fälligkeit, Gesamtbetrag, Zahlungsfrist und Bankverbindung. Das Schreiben wird als Stufe im Mahnvorgang vermerkt; eine Übersicht zeigt, welche Fristen ablaufen.
- **Vom Gerichtsvollzieher einbehaltene Kosten.** Behält der Gerichtsvollzieher seine Kosten von eingezogenem Geld ein, wird das direkt verrechnet statt über einen Umweg.
- **Hinweise bei Zahlungsverzug.** Vermetris zeigt an, wenn Rückstände eine mietrechtlich bedeutsame Höhe erreichen (etwa nach § 543 Abs. 2 Satz 1 Nr. 3 BGB), und wann eine Zahlung den Rückstand wieder ausgleicht. Es bleibt ein Hinweis; über Kündigung oder Klage entscheidet der Vermieter, gegebenenfalls mit rechtlicher Beratung.
- **Vorbereitung des gerichtlichen Mahnverfahrens.** Erfasste Mahnvorgänge und ihre Forderungsaufstellungen bilden die Grundlage. Die Angaben für einen Mahnantrag (Schuldner, Hauptforderung mit Zeitraum, Zinsen, Kosten) werden zusammengestellt und lassen sich übernehmen; den Antrag selbst stellt der Vermieter beim zuständigen Mahngericht.

## Datenschutz, Sicherheit und Betrieb

- Auskunft und Löschung personenbezogener Daten über die Oberfläche, Lösch- und Aufbewahrungsfristen mit Voreinstellungen.
- Zurücksetzen der Zwei-Faktor-Anmeldung durch einen Admin; robustere Drosselung fehlgeschlagener Anmeldungen.
- Begrenzte Protokolle, Dateinamen ohne Personenbezug, Hinweise auf Dienste Dritter.
- Container: Bereitschaftsprüfung, Produktivimage ohne Testpakete, weitere Härtung.

## Qualität und Dokumentation

- Typprüfung für Python verbindlich machen: Sie läuft seit Version 0.4 in der CI, meldet aber noch viele Befunde, vor allem bei den Datenbankmodellen. Python-Lint und die einheitliche Zeitbasis sind erledigt.
- Codestruktur nach Fachgebieten statt nach technischen Schichten.
- Technische Dokumentation als Anhang jedes Releases.
- Öffentliche Dokumentation zum Mehrbenutzerbetrieb (Rollen, Zugriffsregeln) und zum Datenschutzkonzept für Betreiber.
- Demo-Bestand mit erfundenen Daten, der sich per Befehl in eine leere Instanz laden lässt.

## Später

- Abruf von Kontoumsätzen direkt von der Bank (FinTS) statt Dateiimport.
- Überzahlungen über die Betriebskostenabrechnung zurückzahlen: Bei der Erstattung eines Guthabens lässt sich zusätzlich ein nicht zugeordneter Überschuss aus Mietzahlungen mit auszahlen. Er erscheint getrennt als Rückzahlung der Überzahlung, und das Mietguthaben ist danach ausgeglichen.

Nicht geplant sind Anpassungen für Österreich und die Schweiz; Vermetris ist auf deutsches Miet- und Steuerrecht ausgerichtet.
