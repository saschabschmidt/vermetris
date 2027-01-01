# Entwicklungsplan

Dieser Plan zeigt, woran nach der ersten Version gearbeitet wird. Er ist eine Absicht, keine Zusage: Reihenfolge und Umfang können sich ändern. Einzelne Aufgaben werden als Issues geführt; Vorschläge und Fehlermeldungen sind dort willkommen. Was erledigt ist, steht im [CHANGELOG](CHANGELOG.md).

## Steuer und Zusammenarbeit mit der Steuerberatung

- **Steuerjahr abschließen.** Ein Jahr wird nach der Übergabe festgeschrieben. Spätere Änderungen bleiben möglich, werden aber sichtbar gekennzeichnet und als Nachtrag ausgewiesen.
- **Übergabepaket ergänzen:** Einzelposten auch als Excel-Datei, AfA-Verzeichnis als PDF, auf Wunsch Mieternamen und eine Abschlussversion, sobald es den Jahresabschluss gibt. Bescheinigungen und Abrechnungen des Jahres sind seit Version 0.4 enthalten.
- **Weitere Hinweise** neben der Prüfung der 15-%-Grenze: verbilligte Vermietung unter 66 % der ortsüblichen Miete (dafür eine Vergleichsmiete je Einheit). Es bleiben Hinweise; die Bewertung trifft die Steuerberatung.
- **Zugang für die Steuerberatung.** Eine eigene Rolle mit anpassbaren Rechten: Steuerdaten und freigegebene Dokumente einsehen, Übergabepakete selbst herunterladen und auf Wunsch Buchungen erfassen oder korrigieren. Änderungen durch die Kanzlei werden protokolliert und kenntlich gemacht, abgeschlossene Jahre bleiben geschützt. Der Eigentümer legt fest, welche Objekte und Jahre sichtbar sind.

## Finanzierung und Unterlagen für Banken

- **Immobilienaufstellung für die Selbstauskunft**: je Erwerb oder Einheit Verkehrswert, Restschuld, Kreditgeber, Zinsbindung, Rate und Miete in der Gliederung üblicher Bankformulare.
- **Checkliste der Unterlagen** zu den gewählten Einheiten: was vorliegt und wie aktuell es ist (etwa Grundbuchauszug, Flurkarte, Wohnflächenberechnung, Energieausweis, Teilungserklärung, Versicherungsnachweis), dazu der Energieausweis als Stammdatum des Hauses. Die ausgewählten Unterlagen lassen sich als ein Paket herunterladen.
- **Szenarien erweitern:** eigene Szenarien benennen und speichern, abweichende Annahmen je Einheit und Darlehen, Ausgabe als PDF und eine grobe Rechnung nach Steuern. Danach Kauf, Verkauf, Sondertilgung oder eine große Sanierung durchspielen.
- Alle Unterlagen entstehen als freigegebener Ausschnitt: Der Eigentümer entscheidet, was weitergegeben wird.

## Mahnwesen

Seit Version 0.3 lassen sich vorhandene Mahnungen, Mahn- und Vollstreckungsbescheide mit Posten, Zinsen nach dem Basiszinssatz, Kosten, Zahlungen und Vollstreckungsmaßnahmen erfassen, mit Forderungsaufstellung und Abrechnung für den Mieter. Das Mietkonto warnt vor der Kündigungsschwelle nach § 543 BGB und rechnet Verzugszinsen auf Rückstände ohne Mahnvorgang; Einbehalte des Gerichtsvollziehers werden direkt verrechnet. Als Nächstes:

- **Mahnschreiben erstellen.** Aus den offenen Forderungen eines Mietkontos entsteht eine Zahlungserinnerung oder Mahnung als PDF: offene Posten mit Fälligkeit, Gesamtbetrag, Zahlungsfrist und Bankverbindung. Das Schreiben wird als Stufe im Mahnvorgang vermerkt; eine Übersicht zeigt, welche Fristen ablaufen.
- **Vorbereitung des gerichtlichen Mahnverfahrens.** Erfasste Mahnvorgänge und ihre Forderungsaufstellungen bilden die Grundlage. Die Angaben für einen Mahnantrag (Schuldner, Hauptforderung mit Zeitraum, Zinsen, Kosten) werden zusammengestellt und lassen sich übernehmen; den Antrag selbst stellt der Vermieter beim zuständigen Mahngericht.

## Übergabe beim Ein- und Auszug

- **Folgen der Übergabe:** Aus einer Feststellung oder einem offenen Punkt eine Maßnahme anlegen und bei der Abrechnung der Kaution auf das Protokoll verweisen; Inventarliste für möblierte Wohnungen.
- **Erfassen vor Ort:** Räume, Fotos und Zählerstände direkt auf dem Tablet oder Handy festhalten und dort unterschreiben. Das ausgedruckte Protokoll bleibt möglich.

## Datenschutz, Sicherheit und Betrieb

- Auskunft und Löschung personenbezogener Daten über die Oberfläche, Lösch- und Aufbewahrungsfristen mit Voreinstellungen.
- Zurücksetzen der Zwei-Faktor-Anmeldung durch einen Admin; robustere Drosselung fehlgeschlagener Anmeldungen.
- Begrenzte Protokolle, Dateinamen ohne Personenbezug, Hinweise auf Dienste Dritter.
- Container: Bereitschaftsprüfung, Produktivimage ohne Testpakete, weitere Härtung.

## Qualität und Dokumentation

- Verbleibende Befunde der Typprüfung abbauen. Die Prüfung ist seit Version 0.6 in der CI verbindlich; bekannte Befunde stehen in einer Baseline, die nur kleiner werden darf.
- Codestruktur nach Fachgebieten statt nach technischen Schichten.
- Technische Dokumentation als Anhang jedes Releases.
- Öffentliche Dokumentation zum Mehrbenutzerbetrieb (Rollen, Zugriffsregeln) und zum Datenschutzkonzept für Betreiber.
- Demo-Bestand mit erfundenen Daten, der sich per Befehl in eine leere Instanz laden lässt.

## Später

- Abruf von Kontoumsätzen direkt von der Bank (FinTS) statt Dateiimport.
- Überzahlungen über die Betriebskostenabrechnung zurückzahlen: Bei der Erstattung eines Guthabens lässt sich zusätzlich ein nicht zugeordneter Überschuss aus Mietzahlungen mit auszahlen. Er erscheint getrennt als Rückzahlung der Überzahlung, und das Mietguthaben ist danach ausgeglichen.

Nicht geplant sind Anpassungen für Österreich und die Schweiz; Vermetris ist auf deutsches Miet- und Steuerrecht ausgerichtet.
