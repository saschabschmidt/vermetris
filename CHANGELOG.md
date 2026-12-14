# Changelog

Alle nennenswerten Änderungen an Vermetris sind in diesem Dokument festgehalten.
Das Format folgt [Keep a Changelog](https://keepachangelog.com/de/1.1.0/).

## [Unveröffentlicht]

### Geändert

- Einheitliche Zeitbasis: „Heute“ (Fälligkeit, Stichtage) gilt in der Zeitzone des Betriebs (`VERMETRIS_TZ`, Standard Europe/Berlin), unabhängig von der Zeitzone des Rechners. Zeitpunkte werden durchgängig in UTC gespeichert und in Ortszeit angezeigt. Die Uhrzeit der Datensicherung und der Abruftag des Verbraucherpreisindex gelten in Ortszeit, Zeitangaben in Berichten ebenso.

### Hinweis zum Update

- Einige Zeitpunkte wurden bisher in Ortszeit gespeichert, etwa Beginn und Ende von Sicherungsläufen, Importläufe und Erstellungszeitpunkte. Bei Einträgen von vor dem Update kann die angezeigte Uhrzeit deshalb um ein bis zwei Stunden abweichen. Daten und Beträge sind nicht betroffen.

### Neu

- Mahnwesen: Abrechnung für den Mieter als PDF-Schreiben mit Forderung laut Titel und verlangtem Betrag, Vollstreckungskosten mit Entstehungstag und Erstattungen, Zahlungen mit Verrechnung (§ 367 BGB) und Ergebnis einschließlich Rückzahlungen und Aufrechnungen.
- Mahnwesen: Erstattungen zu Kosten erfassen, z. B. den Überschuss eines Gerichtsvollzieher-Vorschusses. Die Kosten zählen ab Entstehung nur in Höhe des nicht erstatteten Teils. Die Erstattung lässt sich als Gutschrift erfassen und einem Zahlungseingang zuordnen.
- Bankabgleich: Zahlungseingänge lassen sich Gutschriften (Ausgaben mit negativem Betrag) zuordnen und werden dafür vorgeschlagen. DATEV bucht sie in der Kategorie der Gutschrift.
- Mietkonto: Überzahlungen aus nicht zugeordnetem Mietguthaben an Mieter zurückzahlen. Rückzahlungen sind im Bankabgleich und am Mahnvorgang erfassbar und erscheinen im Kontoauszug und in den Auswertungen.
- Mahnwesen: Ausgaben in Folgestufen übernehmen oder vorhandene Ausgaben verknüpfen. Beim Anlegen einer Ausgabe kann ein passender Bankumsatz direkt zugeordnet werden.
- Mahnwesen: Kosten und sonstige Posten berichtigen und die Mahngebühr aus dem berichtigten Streitwert übernehmen.
- Einheiten: Feld „Nummer im Haus“ (Hausverwaltung, Klingel, Briefkasten). Die Betriebskostenabrechnung zeigt diese Nummer statt der eigenen Bezeichnung.
- Einheiten: Zimmeranzahl auch mit Nachkommastelle, z. B. 2,5.
- Mahnwesen: Vollstreckungsmaßnahmen und ihre Kosten erfassen. Die Forderungsaufstellung und Titelbuchung berücksichtigen die Kosten ab ihrer Entstehung. Bei mehr als drei Monaten ohne Rückmeldung erscheint ein Hinweis am Vorgang.
- Betriebskosten: Gebuchte Titeltilgungen erscheinen je Mahnvorgang in der Abrechnung und zählen zum angezeigten Ausgleich.
- Mahnwesen: Selbst bezahlte Gerichtskosten, Anwaltskosten und Auslagen am Kostenposten als Ausgabe erfassen und im Bankabgleich zuordnen.
- Mahnwesen: Verknüpfte Zahlungen ausdrücklich auf den Titel buchen und bei geänderter Anrechnung neu buchen oder rückgängig machen. Titelzinsen und Verfahrenskosten erscheinen getrennt von der Miete.
- Mahnwesen: Hauptforderungen mit dem Mietkonto abgleichen, fehlende Zahlungen übernehmen, Gerichtskosten nach GKG prüfen, Fristen sehen und Folgestufen mit berichtigten Beträgen vorbereiten.
- Mahnwesen am Mietvertrag: vorhandene Mahnungen, Mahn- und Vollstreckungsbescheide mit Posten und Zahlungen erfassen; Forderungsaufstellung zum Stichtag laut Titel und berichtigt, mit Zinsen, Kosten, Anrechnung nach § 367 BGB und Teilverzicht; Export als PDF und CSV. Basiszinssätze lassen sich in den Einstellungen abrufen und pflegen. Mietkonto und Kontoauszug verlinken titulierte Forderungen mit dem Vorgang.
- Mietkonto: Kontoauszug mit allen Forderungen und Zahlungen in zeitlicher Reihenfolge, Soll, Haben und laufendem Saldo; Zeitraum wählbar, Export als PDF und CSV.
- Objekt- und Portfoliobericht mit Diagrammen: Ertrag und Kapitaldienst je Jahr mit DSCR sowie Verlauf der Restschuld mit Zinsbindungsenden und Wertbasis
- Darlehen: Einstellung „Zinsen abgerechnet: zum Monatsende“ für Banken, die die Zinsen am Monatsletzten dem Darlehen belasten und mit der nächsten Rate verrechnen. Neue Darlehen stehen darauf.
- Darlehen: Ratentag „Monatsletzter“ für Raten am Monatsende sowie Zinsmethode act/act (taggenau, 365/366 Tage).

### Geändert

- Berichte: gemeinsamer Stil für Schrift, Farben und Linien in allen PDF-Berichten; leicht abweichende Grautöne sind angeglichen.

### Behoben

- Mahnwesen: Die Buchung einer Titelzahlung verteilt einen Überschuss nicht mehr automatisch auf die ältesten offenen Mieten. Er bleibt als „Überzahlung auf den Titel“ Guthaben und lässt sich zurückzahlen oder ausdrücklich aufrechnen (neue Aktion mit Erklärungsdatum). Der Rückzahlungsdialog schlägt höchstens das freie Guthaben vor.
- Mahnwesen: Eine Tilgungsbestimmung auf einen Posten einer anderen Stufe gilt für den entsprechenden Posten des maßgeblichen Titels (Herkunft aus der Folgestufe, gleiche Mietkonto-Forderungen oder eindeutige Bezeichnung), statt gesetzlich angerechnet zu werden.
- Mahnwesen: „Mietkonto zum Bescheid“ hängt nicht mehr davon ab, ob eine Zahlung schon über den Vorgang gebucht ist. Es zählen alle Zahlungen vor dem Tag des Bescheids, außer den als vom Titel nicht berücksichtigt erfassten; darauf weist die Aufstellung hin.
- Erwerb anlegen: Ungültige Angaben bei Fläche oder Zimmern einer neuen Einheit werden gemeldet statt stillschweigend verworfen.
- Auswahlfelder zeigen den Tastaturfokus wieder sichtbar an; in Safari fehlte der farbige Rahmen.
- Mahnwesen: Vorschläge für Folgestufen übernehmen die bereits angerechneten Vollstreckungskostenanteile. Dadurch bleiben die offenen Beträge von Kosten und Hauptforderungen erhalten.
- Mahnwesen: Eine Titelbuchung löst nur noch so viel von bisherigen Zuordnungen, wie sie braucht. Kann ein Hauptforderungsanteil keiner verknüpften Forderung zugeordnet werden, geht er auf die vorher gelöste Zuordnung zurück, sonst auf die ältesten fälligen Mietforderungen. Bisher blieben dabei Monate offen, obwohl die Zahlung als zugeordnet galt.
- Betriebskosten: Ein Ausgleich, dessen Zahlung mit einer Mahnzahlung verknüpft ist, lässt sich nicht mehr mit der Meldung „verletzt die Datenintegrität“ abbrechen, sondern nennt den Mahnvorgang und den Lösungsweg.
- Mahnwesen: Lässt sich eine Titelzahlung nicht im Mietkonto buchen, nennt die Meldung jetzt die Zahlung, den freien Betrag und die Zuordnungen, die eine Titelbuchung nicht ersetzen darf (aus Betriebskostenabrechnungen, anderen Titelbuchungen oder anderen Mietverträgen).
- Mahnwesen: Bei einer Zahlung vor dem Titel fragt der Dialog jetzt verständlich, ob der Bescheid sie bereits abgezogen hat; bei neuen Zahlungen ist das nicht mehr vorausgewählt. Solche Zahlungen tilgen gesetzlich nur Kosten, die an ihrem Tag schon entstanden waren (Mahnkosten ab der ersten Stufe, Verfahrenskosten ab dem ersten Mahnbescheid). Eine Stufe, die noch als Vorschlag markiert ist, meldet Zahlungen, die sie deshalb nicht anrechnet.
- Kontoauszug (PDF): Die Kopfzeile der Tabelle erscheint nicht mehr zusätzlich unten auf einer Seite; Zeilen werden nicht mehr über den Seitenumbruch geteilt.
- Mietkonto: Wird der Beginn einer Kondition nachträglich verschoben, entsteht für einen bereits bezahlten Monat keine zweite, offene Forderung mehr; die bezahlte wird der passenden Kondition zugeordnet. Abweichende Beträge lassen sich mit „An Kondition angleichen“ übernehmen und sind im Kontoauszug markiert.
- Mieten: Beim manuellen Nachbuchen in der Mietübersicht wird die NK-Vorauszahlung wieder dem Monat zugeordnet, wenn die Zahlung vor dem Zugang einer Betriebskostenabrechnung lag. Bisher passte nur die Kaltmiete.
- Betriebskosten: Bei erfassten Abrechnungen erscheint „Saldo veraltet“ nur noch, wenn die Fassung weniger Vorauszahlungen anrechnet, als im Mietkonto gebucht sind. Die Korrektur geht über „Korrigieren“ direkt am Hinweis.

## [0.2.0] – 2026-12-08

Unterlagen für Steuerberatung und Bank.

### Neu

- Übergabepaket für die Steuerberatung unter Steuer: ZIP mit Aufstellung (PDF, CSV), Einzelposten mit Belegnummern, AfA-Verzeichnis, hinterlegten Belegen und Liste fehlender Belege; ohne Mieternamen
- Hinweis zur zehnjährigen Haltefrist für private Veräußerungsgeschäfte (§ 23 Abs. 1 Satz 1 Nr. 1 EStG) je Erwerb auf der Objektseite und in der Erwerbs-API: Anschaffungsdatum nach Art des Erwerbs (Beurkundung, bzw. Zurechnung des Rechtsvorgängers bei Erbschaft/Schenkung nach § 23 Abs. 1 Satz 3 EStG, Grundstückskauf bei Neubau), Fristende nach §§ 187, 188 BGB, Status „läuft“/„abgelaufen“ mit verbleibenden Monaten. Reiner Hinweis, keine steuerliche Entscheidung.
- Mietaufstellung zum Stichtag unter Finanzierung → Banktabellen: je Einheit Fläche, Mietpartei (standardmäßig pseudonymisiert), Mietbeginn, Vertragsende, Mietart, Kaltmiete und Kaltmiete je m², Vorauszahlung, Stellplatz, letzte Mietänderung, Rückstand und Leerstand, mit Summen; als Excel-Datei und PDF
- Zinsszenarien unter Finanzierung → Zinsszenarien: Anschlussraten je Darlehen zum Ende der Zinsbindung bei frei wählbaren Anschlusszinsen und Tilgung, Kapitaldienst und Kapitaldienstdeckung je Objekt und im Portfolio; auch als PDF

## [0.1.0] – 2026-12-07

Erste öffentliche Version. Funktionsüberblick:

### Erfasst und verwaltet

- Objekte, Einheiten (Wohnung, Garage, Stellplatz) mit Erwerb (Kauf, Erbschaft, Schenkung), Übergang von Nutzen und Lasten, Kaufpreisaufteilung und Erwerbsnebenkosten
- Mietverträge mit Konditionen, Indexmiete und Staffeln, Sollstellung und Mietkonto mit Forderungen, Zahlungen und Zuordnungen
- Ausgaben mit Grund- und eigenen Kategorien, Serien und Vorlagen, Grundsteuerbescheiden und Bankabgleich
- Betriebskostenabrechnungen mit Vorauszahlungen, Abrechnung, Erstattung und Nachzahlung
- Finanzierung: Darlehen mit Zinsbindung, Darlehensplan, Tilgung, Restschuld und Finanzierungskennzahlen
- Import von Kontoauszügen (camt, MT940, CSV) mit Zuordnungsvorschlägen, Sammelprüfung und Mietguthaben
- Rücklagen und Bewirtschaftung je Einheit, Bewertungen und Mietwert
- Untervermietung angemieteter Einheiten (Hauptmietvertrag über eine oder mehrere Einheiten, mit oder ohne späteren Kauf)
- Kennzahlen je Objekt und Portfolio: Renditen, Kaufpreisfaktor, DSCR, Eigenkapitalrendite, LTV
- Steuerliche Aufstellungen nach Anlage V je Objekt und Aktenzeichen, steuerliche Zuordnung je Beteiligtem (Eigentümerkreise, Zurechnung, Feststellung) und DATEV-Export
- Berichte als PDF (Objektbericht, Portfolio) und Excel-Export der Banktabellen
- Mehrbenutzerbetrieb mit Rollen, TOTP-Zwei-Faktor-Login und verschlüsselter Ablage der Zugangsdaten
- Datensicherung mit restic und rclone (lokal, WebDAV/Nextcloud, SMB/NAS) inklusive Notfallblatt

### Betrieb

- Docker-Image und Docker Compose für lokales Hosting (z. B. Raspberry Pi), standardmäßig nur an localhost gebunden
- Version und Build-Commit in den Einstellungen unter „System“ sichtbar
- Deutsche Oberfläche und Dokumentation
