# Changelog

Alle nennenswerten Änderungen an Vermetris sind in diesem Dokument festgehalten.
Das Format folgt [Keep a Changelog](https://keepachangelog.com/de/1.1.0/).

## [Unveröffentlicht]

### Neu

- **Unterlagen für die Bank nach Einheiten und Erwerben:** Die Seite unter „Finanzierung“ löst die Banktabellen ab. Eine Auswahl nach Erwerb, Objekt oder Eigentümer gilt für Bankbericht, Portfoliobericht, Tabellen und Mietaufstellung. Der neue Bankbericht umfasst genau die gewählten Einheiten, auch aus mehreren Objekten, und nur deren Darlehen. Finanziert ein Darlehen weitere Einheiten, zählt der Anteil, und eine Fußnote nennt den Gesamtbetrag. Von Einheit, Erwerb und Objekt führt ein Knopf mit passender Vorauswahl dorthin; mitvermietete Stellplätze werden vorgeschlagen.
- **Immobilienaufstellung für die Bank:** Unter „Unterlagen für die Bank“ entsteht die Aufstellung aller Immobilien, die Banken mit der Selbstauskunft verlangen, als PDF, Excel und CSV: Wert, Miete, Darlehen und Grundschuld je Erwerb, Einheit oder Haus, mit Summen. Sie umfasst den ganzen Bestand oder als Auszug nur die gewählten Einheiten. Fehlende Angaben listet die Seite mit Link auf.
- **Baujahr und Grundstücksfläche am Objekt, Grundschuld am Darlehen:** Baujahr und Fläche übernimmt Vermetris vom Erwerb, solange am Objekt nichts eingetragen ist.
- **Checkliste der Unterlagen für die Bank:** Die Seite „Unterlagen für die Bank“ zeigt zu den gewählten Einheiten, welche üblichen Unterlagen vorhanden, veraltet oder noch offen sind, etwa Grundbuchauszug, Teilungserklärung oder Energieausweis. Fehlendes lässt sich dort gleich hochladen, nicht Benötigtes abwählen. Die Fristen für Grundbuchauszug und Versicherungsnachweis sind änderbar.
- **Unterlagen für die Bank als Paket:** Berichte und vorhandene Dokumente der Checkliste lassen sich als eine ZIP-Datei mit Inhaltsverzeichnis herunterladen. Vorher zeigt Vermetris die vollständige Dateiliste; Dateien mit Mieterdaten und veraltete Unterlagen sind nicht vorausgewählt. Jedes Paket wird mit Datum, Einheiten und Dateiliste vermerkt.
- **Energieausweis am Objekt:** Art, Endenergie, Effizienzklasse, Energieträger, Ausstellung und Ablauf werden am Objekt erfasst und stehen im Bankbericht.
- **Dokumente bearbeiten:** Kategorie, Datum und Beschreibung eines Dokuments lassen sich nachträglich ändern. Neue Kategorien sind unter anderem Grundbuchauszug, Wohnflächenberechnung, Teilungserklärung, Protokoll der Eigentümerversammlung und Energieausweis.
- **Übergabeprotokoll zum Ein- und Auszug:** Am Mietvertrag bereitet Vermetris im neuen Reiter „Übergabe“ das Protokoll passend zu Wohnung, Stellplatz und Mietern vor, als PDF zum Ausfüllen und Unterschreiben. Beim Auszug steht neben jedem Raum und Schlüssel der Stand vom Einzug. Es nennt Mietvertrag, Rückgabetag und Begehung, hält fest, was aus Schäden vom Einzug wurde und was in der Wohnung geblieben ist, und trennt Feststellungen, offene Fragen und Vereinbarungen. Weitere Ansprüche des Vermieters bleiben vorbehalten. Unterschreiben kann auch, wer den Vermieter vertritt; für Zeugen gibt es ein eigenes Feld. Danach werden die Angaben nachgetragen, Fotos je Raum und der Scan hinterlegt und das Protokoll abgeschlossen; später sind nur noch Nachträge mit Datum möglich. Nach einem Auszug erinnert die Übersicht, bevor Ansprüche wegen Schäden nach sechs Monaten verjähren. Alte Einzugsprotokolle lassen sich mit Scan nachtragen, damit der Auszug darauf aufbaut.
- **Zähler je Einheit:** Auf der Seite der Einheit lässt sich hinterlegen, welche Zähler es gibt, mit Nummer, Ort und Maßeinheit. Jedes neue Übergabeprotokoll beginnt mit dieser Liste; stimmt beim Termin eine Nummer nicht mehr, übernimmt Vermetris die neue.
- **Abweichende Adresse je Einheit:** Hat eine WEG mehrere Hausnummern, bekommt eine Einheit unter „Einheit bearbeiten“ ihre eigene Adresse. Schreiben an Mieter, Wohnungsgeberbestätigung, Kontoauszug, Banktabellen, Bestandsliste, Zinsbescheinigung und die Steuer je Einheit oder Erwerb nennen sie. Ohne Eintrag gilt wie bisher die Adresse des Objekts.
- **Wohnungsgeberbestätigung:** Im Vertrag erstellt Vermetris beim Abschnitt „Mieter“ die Bestätigung nach § 19 BMG für die Anmeldung bei der Meldebehörde, als PDF zum Unterschreiben. Mieter, Einzugstag, Anschrift, Wohnungsgeber und Eigentümer sind vorbelegt, auch bei später eintretenden Mietern und bei Untervermietung. Mitziehende Kinder oder Partner lassen sich ergänzen; gespeichert werden ihre Namen nicht. Für die unterschriebene Fassung gibt es eine eigene Dokumentkategorie.
- **Tilgungsersatz am Darlehen:** Wird ein Darlehen am Ende aus einer Renten- oder Lebensversicherung abgelöst, lässt sich je Vertrag ein Eintrag am Darlehen anlegen. Beiträge, auch aus dem Bankabgleich, mindern den Cashflow, zählen aber nicht zur Anlage V. Der Vertragswert laut Standmitteilung steht neben der Restschuld; Restschuld und Beleihung bleiben unverändert. Die Szenarien rechnen mit den Beiträgen und der erwarteten Auszahlung am Ende.
- **Szenarien:** Eine neue Seite zeigt, wie sich Überschuss, Restschuld und Wert in den nächsten 5 bis 30 Jahren entwickeln könnten, für den ganzen Bestand, ein Objekt oder eine Einheit. Drei Verläufe (vorsichtig, Basis, günstig) stehen nebeneinander; Inflation, Anschlusszins, Mieterhöhung, Kosten, Mietausfall, Leerstand und Wertentwicklung lassen sich ändern. Eine Liste nennt, was sich wann ändert, etwa Vertragsende oder Zinsbindungsende mit alter und neuer Rate. Folgeverträge, Leerstand und Anschlussfinanzierung sind eingerechnet; umlagefähige Kosten zählen nur bei Leerstand und Inklusivmiete. Fehlende Angaben ersetzt ein Richtwert, der mit Link zur Eingabe genannt wird.
- **Bankumsätze einer Rücklage zuordnen:** Überweisungen in eine Rücklage oder zurück lassen sich im Bankabgleich dem Topf zuordnen, auch auf mehrere Töpfe verteilt. Bei der nächsten Überweisung schlägt Vermetris dieselbe Zuordnung vor. Je Rücklage ist wählbar, ob der Bestand durch die geplante Zuführung wächst oder nur durch gebuchte Einlagen.
- **Rücklagen auf der Startseite:** Ein Block zeigt alle Rücklagen mit Einheit, Objekt, Plan je Monat, Ziel und Bestand sowie die Summen, auch nach Zweck.
- **Rücklagen: Zuführung ab einem Datum ändern:** „Zuführung ändern“ erfasst einen neuen Betrag oder eine andere Art ab einem Monat. Die Monate davor und ihr Bestand bleiben unverändert; bisher galt jede Änderung rückwirkend ab Beginn.
- **Mietentwicklung des Portfolios mit Inflation:** Die Portfolio-Ansicht zeigt neben der Miete je m² eine zweite Linie: dieselben Einheiten, wenn jede Miete seit Vertragsbeginn mit dem Verbraucherpreisindex gestiegen wäre. Ein Satz nennt den Abstand im letzten Monat mit bekanntem Index. Fehlt der Index für einen Vertragsbeginn, nennt ein Hinweis den Monat.
- **Einnahmen, Ausgaben und Überschuss in einer Grafik:** Übersicht, Objekt und Einheit zeigen Einnahmen, Ausgaben nach Gruppen, Zins und Tilgung und den Überschuss für die letzten 12 Monate, ein Jahr oder fünf Jahre im Vergleich. Nicht erfasste Raten und Sondertilgungen kommen gekennzeichnet aus dem Darlehensplan. Fehlt auch der Plan, nennt eine Warnung das Darlehen, statt den ganzen Monat leer zu lassen.
- **Grafiken an den passenden Seiten:** Miete und Inflation stehen beim Objekt und bei der Einheit; Miete je Monat, offene Forderungen und Mietentwicklung bei den Mieten; Restschuldverlauf, Zinsbindungen und Kapitaldienstdeckung bei der Finanzierung. Auf Seiten mit Blöcken lassen sie sich verschieben und einklappen.
- **Kapitaldienstdeckung auch bei fehlenden Raten:** Auf der Seite Finanzierung ergänzt der Darlehensplan nicht erfasste Raten, gekennzeichnet mit *. Jahre ohne Ergebnis entfallen.
- **Finanzierung im Verlauf je Objekt, Einheit und Erwerb:** Restschuldverlauf, Zinsbindungen und Kapitaldienstdeckung gibt es jetzt auch auf den Seiten von Objekt, Einheit und Erwerb. Darlehen für mehrere Einheiten zählen mit dem Kaufpreisanteil, gemeinsame Hauskosten nach Wohnfläche.
- **Rendite je Einheit und je Erwerb:** Renditen, Eigenkapital, Kaufpreisfaktor und Kapitaldienstdeckung (DSCR) stehen jetzt auch je Einheit und je Erwerb zur Verfügung, auch wenn ein Haus in mehreren Käufen erworben wurde oder ein Kauf Einheiten aus mehreren Objekten umfasst. Die Übersicht zeigt die Rendite wahlweise je Erwerb, Einheit oder Objekt, die Objektseite je Einheit. Darlehen für mehrere Einheiten teilen sich nach Kaufpreisanteil auf, gemeinsame Kosten des Hauses nach Wohnfläche; fehlt eine Angabe dafür, bleibt der Wert leer und ein Hinweis nennt den Grund.
- **Einheitenseite mit allen Angaben zur Einheit:** Die Seite einer Einheit zeigt zusätzlich Einnahmen und Kosten, Rendite, Bewertungen, Eigentum und Dokumente. Bewertungen und Eigentumsanteile lassen sich dort auch erfassen.
- **Rückfrage auch bei ganzseitigen Formularen:** „Mietvertrag anlegen“ und „Neuer Vorschlag“ fragen ab der ersten Eingabe nach, bevor „Zurück“ oder „Vorwärts“ sie verwirft. Beim Neuladen oder Schließen des Tabs warnt der Browser.
- **Rest einer Zahlung einem beliebigen offenen Monat zuordnen:** Der Dialog „Zahlung zuordnen“ bietet unter „Anderer offener Monat“ alle offenen Monate des Vertrags an, nicht mehr nur den Vorschlag. So lässt sich etwa die Differenz aus einer Mieterhöhung dem Vormonat zuordnen, auch wenn ältere Monate offen sind. Reicht der Rest nicht, wird der Vorschlag gekürzt; selbst eingetragene Beträge bleiben.
- **Ein Darlehen je Kauf über mehrere Objekte:** Ein Darlehen kann jetzt alle Einheiten eines Kaufs finanzieren, auch wenn sie in verschiedenen Objekten liegen, etwa eine Wohnung und ein Stellplatz auf einem eigenen Grundstück. Vermetris teilt Restschuld, Rate, Zinsen und Belastungen nach den Kaufpreisanteilen auf die Objekte auf; Übersicht, Steuer, Cashflow, Grafiken und Berichte rechnen je Objekt mit dem Anteil. Vorhandene Darlehen bleiben unverändert, bis die weiteren Einheiten gewählt werden. Schon übernommene Zinsen lassen sich danach ab einem gewählten Jahr aufteilen.
- **Eigene Seite für Erwerbe:** Der Menüpunkt „Erwerbe“ listet alle Käufe, Erbschaften und Schenkungen über die Objekte hinweg, mit Einheiten, Kaufpreis, Nebenkosten und offenen Punkten. Die Seite eines Erwerbs zeigt Eckdaten und Haltefrist, alle Einheiten samt Objekt und Kaufpreisanteil, Nebenkosten, Darlehen, Rendite und Unterlagen. Die Stammdaten einer Einheit und die Rendite je Erwerb verweisen darauf.
- **Ausgaben gesammelt einer Einheit zuordnen:** Unter „Ausgaben“ zeigt der Filter „nur ohne Einheit“ alles, was für das ganze Objekt erfasst ist. Nach Wahl eines Objekts lassen sich mehrere Ausgaben auf einmal der Einheit zuordnen, zu der sie gehören. Beträge, Zahlungen und Belege bleiben unverändert.
- **Suche nach Mietern, Erwerben und Darlehen:** Die Befehlspalette (Strg K bzw. ⌘K) findet Mietverträge über den Namen der Mieter, Erwerbe über Bezeichnung oder Datum und Darlehen über den Kreditgeber. Treffer im Bestand stehen vor Seiten, die nur über ein Stichwort passen.
- **Ausgaben durchsuchen:** Ein Suchfeld findet Ausgaben nach Lieferant, Beschreibung, Rechnungsnummer, Kategorie oder Betrag.
- **„Erfassen“ im Menü:** Mietzahlung, Ausgabe, Dokument, Mietvertrag, Instandhaltung und Erwerb lassen sich von jeder Seite aus erfassen, auch über die Befehlspalette.

### Geändert

- **Banktabelle 1 je Erwerb als Vorgabe:** Statt zweier Häkchen gibt es die Wahl je Erwerb, je Einheit oder als ein Haus; sie gilt für alle gewählten Einheiten.
- **Suche oben im Menü:** „Suchen“ steht über dem Menü statt in der Fußzeile.
- **Mehr Platz auf Tablets:** Die Seitenleiste ist dort anfangs schmal. Wer sie umschaltet, behält seine Wahl.
- **Lange Seiten in Reitern:** Übersicht, Einheit, Objekt, Erwerb, Vertrag, Mieten und Finanzierung zeigen ihre Blöcke in Reitern, etwa „Überblick“, „Mietkonto“, „Betriebskosten“, „Kaution“ und „Unterlagen“ beim Vertrag. Die Leiste bleibt beim Scrollen sichtbar, der gewählte Reiter steht in der Adresse. Die Unterlagen für die Bank und Zinsszenarien sind Reiter der Finanzierung. Eigene Anordnungen und eingeklappte Blöcke bleiben erhalten.
- **Übersicht ohne Einheitentabelle:** Die Liste steht vollständig unter „Einheiten“, mit Status, Rückstand, Restschuld und LTV.
- **Ausgaben auf mehrere Seiten verteilt:** Die Liste zeigt 50 Ausgaben je Seite. Wiederkehrende Kosten und Grundsteuerbescheide haben eigene Reiter neben „Ausgaben“ und stehen nicht mehr unter der Liste.
- **Mieten mit mehr Platz:** Die Tabelle nutzt die ganze Breite. Zahlungen und Buchung eines Mieters öffnen sich am rechten Rand, auf dem Tablet und dem Handy also gleich im sichtbaren Bereich.
- **Bankumsätze in voller Breite:** Die Konten stehen über den Umsätzen statt daneben.
- **Mietkonto kürzer:** Die Liste der Zahlungen beginnt mit den letzten sechs und allen, von denen noch ein Rest frei ist; „Alle … Zahlungen anzeigen“ öffnet den Rest.
- **Steuer je Erwerb und je Einheit:** Die Aufstellung zur Anlage V gilt jetzt wahlweise für einen Erwerb, eine Einheit, ein Aktenzeichen oder ein Objekt, mit allen Exporten. Vorgabe ist der Erwerb. Ein Hinweis nennt abweichende Aktenzeichen.
- **Steuer, Zinsen bei der finanzierten Einheit:** Zinsen und andere Kosten zu einem Darlehen oder Erwerb zählen bei dessen Einheiten statt nach Wohnfläche beim ganzen Haus. Aufstellungen je Aktenzeichen können sich dadurch ändern, wenn ein Haus mehrere Aktenzeichen und getrennte Darlehen hat; die Aufstellung für das ganze Objekt bleibt gleich. Stellplätze und Garagen ohne Fläche verhindern die Aufteilung nach Wohnfläche nicht mehr.
- **Finanzierung nach Einheiten:** Die Beleihung zeigt zuerst die Einheiten und lässt sich nach Einheit, Beträgen und LTV sortieren. In der Darlehensliste steht unter dem Kreditgeber die finanzierte Einheit oder der Erwerb statt des Objekts.
- **Erwerbe chronologisch:** Die Liste zeigt das Datum in einer eigenen Spalte, beginnt mit dem ältesten Erwerb und lässt sich nach Datum, Erwerb, Einheiten und Beträgen sortieren.
- **Menü ohne „Objekte“:** Die Objektliste öffnet sich über die Seiten „Einheiten“ und „Erwerbe“ oder über die Befehlspalette. Adressen und Lesezeichen bleiben gültig; für Eigentümer ändert sich nichts.
- **Zinsbescheinigung für private Darlehen neu gestaltet:** Briefkopf, Anschriftfeld für Fensterumschläge und die gezahlten Zinsen als hervorgehobener Betrag. Ein Jahr mit monatlichen Raten passt auf eine Seite; die Summen stehen in der Zahlungsliste, und jede Angabe steht nur einmal. Als Objekt steht die Adresse, nicht mehr der intern vergebene Name. Bereits abgelegte Bescheinigungen bleiben unverändert.
- **Rücklagen:** Die Objektseite nennt bei jedem Topf die Einheit. Wählst du bei einer Entnahme die Rechnung, übernimmt Vermetris Betrag und Zahlungsdatum. Vor dem Löschen eines Topfes oder einer Bewegung kommt eine Rückfrage.
- **Schuldzinsen bei der finanzierten Einheit:** Übernommene Schuldzinsen und andere Ausgaben zu einem Darlehen oder Erwerb erscheinen in der Bewirtschaftung bei der Einheit, wenn genau eine Einheit betroffen ist, statt unter „Gemeinsam“. Die Summen des Objekts bleiben gleich.
- **„Ganzes Objekt“ als bewusste Wahl:** Ausgaben, wiederkehrende Kosten, Maßnahmen, Bewertungen und neue Ausgaben aus dem Bankabgleich gelten bei Häusern mit Eigentumswohnungen nicht mehr ungefragt für das ganze Objekt; die Einheit oder das ganze Objekt muss gewählt werden. Hat ein Objekt nur eine Einheit, ist sie vorbelegt, außer bei Bewertungen. Bei anderen Häusern bleibt „ganzes Objekt“ die Vorgabe.
- **Auswertung je Eigentümer nach Einheiten:** Gehören die Einheiten eines Hauses verschiedenen Eigentümern, zählt die Auswertung „Je Eigentümer“ Einnahmen, Ausgaben und Kapitaldienst einer Einheit nur bei deren Eigentümern; bisher verteilte sie die Summe des ganzen Hauses nach Miteigentumsanteilen. Fehlen Miteigentumsanteile, bleibt das Haus nicht mehr ganz außen vor: Die Beträge der Einheiten sind enthalten, nur gemeinsame Beträge und der steuerliche Modellwert fehlen.

### Entfernt

- **Seite Analysen:** Ihre Grafiken stehen jetzt auf den einzelnen Seiten, die Prognose unter Szenarien. Statt frei wählbarer Monate bietet der Überschuss die letzten 12 Monate, ein einzelnes Jahr oder fünf Jahre im Vergleich. Mieteinnahmen je Vertrag zeigt die Seite der Einheit, einzelne Kostenarten die Seite Ausgaben. Alte Lesezeichen führen zur Übersicht.

### Behoben

- **Wertbasis bei Erwerben mit mehreren Einheiten:** Der Portfoliobericht zeigte in der Tabelle „Erwerbe“ nur den Wert der ersten Einheit; der LTV war richtig. Banktabelle 1 nennt jetzt die Grundlage jeder Einheit. Fehlen bei einem ganz gewählten Erwerb Bewertung und Kaufpreisanteile, gilt sein Kaufpreis.
- **Neue Seiten beginnen oben:** Nach einem Klick auf einen Link blieb die Scrollposition der vorigen Seite stehen. „Zurück“ führt jetzt an die Stelle, die man verlassen hat.
- **Zurück-Link nennt die richtige Seite:** Auf den Seiten von Einheit, Vertrag, Objekt und Erwerb führte er immer zur Liste, auch wenn man von einer anderen Seite kam.
- **Alter Stand nach dem Speichern:** Lud eine Grafik oder Liste noch, während man die Seite oder den Reiter wechselte und etwas speicherte, zeigte sie danach bis zu 30 Sekunden den alten Stand.
- **Eingaben gehen beim Umordnen nicht mehr verloren:** Wer die Blöcke einer Seite umgeordnet hatte, konnte kurz nach dem Öffnen eine Eingabe oder einen gewählten Kontoauszug verlieren, sobald die gespeicherte Reihenfolge geladen war. Dasselbe geschah beim Verschieben eines Blocks.
- **Kontoauszug hochladen:** In seltenen Fällen blieb Vermetris dabei bis zu 30 Sekunden stehen und meldete einen Fehler, wenn gleichzeitig viele Daten geladen wurden. Dasselbe galt für den Zahlungsplan der Bank am Darlehen.
- **Übersicht lädt schneller:** Bei vielen Objekten und Verträgen brauchten Mietrückstände und Beleihung auf der Übersicht mehrere Sekunden.
- **„Saldo veraltet“ sofort sichtbar:** Nach dem Zuordnen einer Zahlung zeigte der Reiter „Betriebskosten“ den Hinweis erst nach bis zu 30 Sekunden.
- **„Verwerfen und verlassen“:** In seltenen Fällen blieb der Dialog danach offen, wenn die Seite dieselbe blieb und gerade Daten eintrafen.
- Die Hinweise zum Mietmonat im Bankabgleich und im Dialog „Zahlung zuordnen“ nennen die tatsächliche Reihenfolge: genannter Monat, sonst laufender Monat.
- **Frei verfügbar nach Rücklagen:** Eine aus der Rücklage bezahlte Rechnung minderte den Betrag voll, obwohl die Zuführungen schon abgezogen waren. Entnahmen werden jetzt gegengerechnet, Einlagen abgezogen; beide stehen als eigene Zeilen in der Bewirtschaftung.
- **Rücklagen:** Dieselbe Rechnung ließ sich mehrfach oder über ihren Betrag hinaus entnehmen. Lehnt Vermetris eine Bewegung ab, bleiben die Eingaben jetzt stehen.
- Zinsbescheinigung: Die Restschuld zum 01.01. war um die Tilgung einer am 01.01. fälligen Rate zu niedrig. Es gilt jetzt der Stand vor dieser Rate.
- Zinsbescheinigung: Ohne Tilgungsplan stand die erfasste Restschuld im PDF zugleich zum 01.01. und zum 31.12. Sie erscheint jetzt einmal als „zuletzt erfasst“.
- Zinsbescheinigung: Hinter dem Zinssatz stand „p, a,“ statt „p. a.“.
- **Sammelprüfung im Bankabgleich:** Das Ergebnis der Übernahme („gebucht“, „veraltet“ oder Fehler) bleibt stehen, bis der Dialog geschlossen wird. Bisher verschwand es, sobald die Liste nach dem Buchen neu geladen war.
- **Neue Einträge sofort sichtbar:** Wer speicherte, während eine Liste noch zum ersten Mal lud, sah den neuen Eintrag erst nach erneutem Öffnen der Seite. Auch die Grafiken rechnen jetzt nach jeder Änderung sofort neu.
- **WEG-Jahresabrechnung und Wirtschaftsplan speichern:** „Speichern“ ist erst aktiv, wenn die Kostenarten geladen sind. Bisher blieb ein sehr schneller Klick ohne Wirkung. Der Dialog schließt außerdem erst, wenn die Liste neu geladen ist; bisher konnte ein gleich danach erfasster Wirtschaftsplan noch die alten Positionen übernehmen.

## [0.7.0] – 2026-12-29

Neue Betriebskostenabrechnung, Bankabgleich ohne Doppelerfassung, Zahlungsverzug und Grundriss-Editor.

### Neu

- **Offene Eingaben je Einheit:** Die Seite einer Einheit zeigt, welche Angaben für das laufende Mietkonto, die nächste WEG-Abrechnung und das Kanzleipaket fehlen; jeder Punkt führt zur passenden Eingabe. Die Liste der Einheiten nennt die Anzahl. Die Punkte des Erwerbsassistenten sind enthalten. Was nicht nötig ist, etwa das Mietkonto bei Leerstand oder die WEG-Abrechnung bei einem Haus ohne WEG, zählt nicht mit. Der Erwerbsassistent meldet zusätzlich fehlende Zahlungsdaten sofort abziehbarer Nebenkosten.
- **Grundriss bearbeiten:** Ein Editor korrigiert gezeichnete Grundrisse, etwa wenn im Plan Wände fehlen oder ein Raum falsch erkannt wurde. Wände zeichnen, verschieben und löschen; Räume zeichnen, Ecken ziehen, Räume teilen (wahlweise mit Trennwand), mit dem Nachbarraum zusammenfassen oder entfernen, wenn sie nicht zur Wohnung gehören; Türen und Fenster setzen und entlang der Wand verschieben. Endpunkte und Ecken werden gefangen, Werte lassen sich auch eintippen. Jede Änderung wird sofort wie ein Import geprüft, mit Wohnfläche nach WoFlV und Meldungen. Rückgängig und Wiederholen; Speichern in derselben Fassung oder als neue Fassung mit eigenem Datum.
- **Grundriss im Bankbericht:** Der Objektbericht zeigt bei jeder Einheit die Zeichnung der heute gültigen, geprüften Fassung des digitalen Grundrisses neben dem Foto, mit Raumnamen, Flächen und Gültigkeitsdatum. Entwürfe kommen nicht in den Bericht; ohne geprüfte Zeichnung bleibt es beim hochgeladenen Grundriss. Bericht und Anzeige zeichnen aus denselben Formen.
- **Fassungen eines Grundrisses vergleichen:** Zwei Fassungen einer Einheit, etwa vor und nach einem Umbau, lassen sich vergleichen: Wohnfläche, Nutzfläche und Zimmer vorher und nachher, neue, entfallene und geänderte Räume mit Flächendifferenz und Grund, dazu neue, entfallene und geänderte Wände, Türen und Fenster. Die Zeichnung markiert die Änderungen farbig, entfallene Wände und Räume gestrichelt in ihrer früheren Lage. Bei neu umgewandelten Plänen mit anderen Kennungen werden Räume über den Namen und Wände über die Lage zugeordnet.
- **Zahlungsverzug im Mietkonto:** Das Mietkonto warnt bei einem Rückstand von einer Monatsmiete und zeigt, wann der Rückstand die Kündigungsschwelle nach § 543 Abs. 2 Satz 1 Nr. 3 BGB erreicht hat und ob er danach vollständig ausgeglichen wurde. Vor der Kündigungsschwelle gewarnt wird nur, solange sie heute noch erreicht ist; ein vollständiger Ausgleich bleibt 90 Tage als Hinweis sichtbar. Betroffene Verträge erscheinen in den Hinweisen auf der Startseite. Dazu rechnet das Mietkonto Verzugszinsen nach § 288 BGB auf offene Forderungen, die in keinem Mahnvorgang erfasst sind, mit wählbarem Stichtag und Aufschlag. Ohne offene Forderung erscheint kein Betrag; verspätet bezahlte Forderungen stehen getrennt unter „Frühere verspätete Zahlungen“. Nicht zugeordnete Zahlungen zählen für Warnung und Zinsen ab dem Zahlungstag als Tilgung, mit einem Hinweis, sie zuzuordnen.
- **Mahnwesen: Einbehalt des Gerichtsvollziehers:** Behält der Gerichtsvollzieher seine Kosten vom eingezogenen Geld ein, erfasst „Einbehalt erfassen“ an den Vollstreckungskosten in einem Schritt die Zahlung des Mieters ohne Bankumsatz, die gebuchte Mahnzahlung und die bezahlte Ausgabe.
- **Mahnwesen: Hinweise zur Verjährung:** Der Vorgang nennt die Verjährung titulierter Ansprüche, die Frist für danach laufende Zinsen samt Neubeginn durch Vollstreckungsanträge und ohne Titel das Ende der Regelverjährung.
- **Bankabgleich: vorhandene Ausgaben und Belege wiederfinden:** Zu einem Ausgang schlägt Vermetris jetzt auch Ausgabengruppen, den offenen Rest teilweise bezahlter Ausgaben und Ausgaben ohne Lieferant vor, wenn Betrag und Datum passen. Lieferanten werden trotz Rechtsform, Umlauten in Umschrift oder Zahlungsdienst als Gegenseite erkannt, Rechnungsnummern auch mit anderen Trennzeichen. Abgelegte Belege ohne Ausgabe erscheinen als **Passende Belege** und lassen sich direkt in eine neue Ausgabe übernehmen.
- **Schutz vor doppelt erfassten Rechnungen:** Ist eine passende Ausgabe schon erfasst, warnt der Bankabgleich beim Anlegen einer neuen Ausgabe; die Sammelprüfung markiert einen solchen Vorschlag nicht mehr vorab.
- **Positionen verschieben:** In der WEG-Jahresabrechnung und im Wirtschaftsplan lassen sich Positionen mit ↑ und ↓ nach oben oder unten schieben. Die Reihenfolge gilt auch für die nächste Abrechnung, den daraus vorbelegten Wirtschaftsplan und neu übernommene WEG-Zeilen der Betriebskostenabrechnung.
- **Wirtschaftsplan rückwirkend neu beschlossen:** Beschließt die WEG zum selben Datum einen neuen Plan, ersetzt er den bisherigen. Der alte Plan und die gezahlten Raten bleiben erhalten; Vermetris weist die Nachzahlung oder Erstattung nach umlagefähig, nicht umlagefähig und Rücklage getrennt aus und bucht sie auf Wunsch als Ausgabe für den Bankabgleich.
- **Heizkosten auf die Mietzeit umrechnen:** Umfasst die Heizkostenabrechnung des Messdienstes mehr als die Mietzeit, etwa bei einem späteren Einzug ohne verwertbaren Zählerstand, rechnet die Betriebskostenabrechnung die Heizung nach Gradtagszahlen und das Warmwasser nach Tagen um. Rechenweg und Grund stehen in einer Fußnote der Abrechnung; der Vorschlag für die neue Vorauszahlung berücksichtigt die Jahreszeit der Mietzeit.
- **Heizkostenabrechnung eingeben, wie sie auf dem Papier steht:** Die Messdienstzeile nimmt den Endbetrag der Abrechnung auf und dazu getrennt das enthaltene Kaltwasser, nicht umlagefähige Beträge (etwa die Gebühr für den Nutzerwechsel) und den Anteil des Vermieters an den CO₂-Kosten. Ob der CO₂-Anteil im Endbetrag noch enthalten oder schon abgezogen ist, wird ausgewählt, damit er nicht doppelt abgezogen wird. Kaltwasser steht in der Abrechnung an den Mieter als eigene Kostenart, die Abzüge sind aufgeschlüsselt. Bestehende Fassungen rechnen unverändert und lassen sich über „Neu berechnen“ ergänzen.
- **Gelöschte Hausgeld-Serie wiederherstellen:** Wurde die Hausgeld-Serie eines Wirtschaftsplans gelöscht, legt „Serie wiederherstellen“ in der Warnung am Plan sie neu an und verknüpft die schon erfassten Raten wieder. Empfänger und Konto kommen aus den Raten oder den benachbarten Serien.

### Geändert

- **Betriebskostenabrechnung und Anschreiben neu gestaltet:** Briefkopf, Anschriftfeld für Fensterumschläge, Beträge rechtsbündig in eigenen Spalten mit Summe, hervorgehobenes Ergebnis und „Seite x von y“. Das Anschreiben nennt Kostenanteil, Vorauszahlungen und Zahlungsweg. Rund 20 Positionen passen auf eine Seite; Umrechnungen und Abzüge der Heizkosten stehen in einer Fußnote statt an mehreren Stellen. Bereits erstellte Fassungen bleiben unverändert.
- **Zahlungsfrist und Konto im Anschreiben:** Bei einer Nachzahlung nennt das Anschreiben eine Frist (vorbelegt 14 Tage ab Erhalt, änderbar) und das am Mietvertrag hinterlegte Empfangskonto mit IBAN. Ohne IBAN verweist es auf das Konto für die Miete. Die Forderung im Mietkonto wird erst nach Ablauf der Frist fällig.
- **Guthaben im Anschreiben:** Bei einem Guthaben bittet das Anschreiben den Mieter, schriftlich mitzuteilen, auf welches Konto es überwiesen werden darf. Bisher stand dort, es werde überwiesen oder mit der Miete verrechnet.
- **Betriebskostenabrechnung nach Eigentumswechsel übernehmen:** Den zuständigen Vermieter bestimmt Vermetris jetzt aus den Eigentumsdaten, auch bei Miteigentum, und zeigt ihn beim Übernehmen an. Bisher war bei jedem Eigentumswechsel eine Eingabe nötig. Nachgefragt wird nur noch im Zweifel, etwa wenn das Eigentum erst nach dem Ende des Abrechnungszeitraums wechselte; die Meldung sagt, was wo einzutragen ist.
- **Wohnungsnummer statt Abrechnungsnummer:** Anschreiben und Abrechnung zeigen die Nummer im Haus als eigene Angabe. Die aus der internen Vertragsnummer gebildete Abrechnungsnummer entfällt.
- **Vorschlag für die neue Vorauszahlung** in der Betriebskostenabrechnung: Er nennt jetzt auch den Beginn und die bisherige Vorauszahlung. Ein Klick übernimmt Betrag, Beginn und Begründung ins Anschreiben und prüft die Berechnung neu. Den Vorschlag gibt es auch beim Erfassen einer vorhandenen Abrechnung. Erwartete Änderungen direkter Kosten fließen ein: ein neuerer Grundsteuerbescheid von selbst, andere Kosten von Hand. Endet der Mietvertrag vorher oder gibt es eine neuere Abrechnung, erscheint keiner.
- Betriebskostenabrechnung erstellen: Die Vorauszahlungen aus dem Mietkonto erscheinen wie beim Erfassen sofort zum gewählten Zeitraum, nicht erst nach „Berechnung prüfen“. Der Abgleich der Vorauszahlungen ist vorbelegt und muss nicht mehr von Hand geschrieben werden, wenn das Mietkonto den Zeitraum abdeckt.
- Bankabgleich: Eine vorhandene Ausgabe gilt nur noch als sicherer Vorschlag, wenn der Betrag gleich ist, das Datum passt und keine zweite Ausgabe ebenso gut passt.
- WEG-Jahresabrechnung erfassen: Die Kostenart wird aus der Bezeichnung erkannt (änderbar), ohne Bezeichnung gilt der Name der Kostenart.
- Der Schlüssel wird ausgewählt (MEA, Wohnfläche, Einheiten, Personen, Verbrauch, direkt der Einheit oder ein eigener); Zähler und Nenner werden vorbelegt, bei MEA aus den Daten der Einheit.
- Die Belegstelle ist optional; ohne Angabe gilt die Positionsnummer („Pos. 3“).
- Wiederkehrende Kosten: Das Löschen einer Vorlage fragt jetzt nach und nennt die Folgen; bisher war sie nach einem Klick auf × weg.
- **Rückfrage vor dem Verlassen der Seite bei offenem Dialog:** „Zurück“ und „Vorwärts“, auch als Wischgeste auf dem Trackpad, verwerfen Eingaben in einem offenen Dialog nicht mehr ohne Nachfrage. Beim Neuladen oder Schließen des Tabs warnt der Browser. Waagerechtes Scrollen im Dialog löst die Zurück-Geste in Chrome und Firefox nicht mehr aus.

### Behoben

- Betriebskostenabrechnung: Der Name des Mieters stand in Anschreiben und Abrechnung doppelt untereinander.
- Wirtschaftsplan: Ein als Ausgabe gebuchter Ausgleich galt im Monat seines Belegdatums als mögliche Dublette der Hausgeldrate. Er trägt jetzt die ausgeglichenen Monate als Leistungszeitraum.
- Wirtschaftsplan: Ein Plan lässt sich auch erfassen, wenn die von Hand angelegte Hausgeld-Serie erst ab dem Gültigkeitsdatum begonnen hat und schon Raten erfasst sind.
- Sammelprüfung: Eine schon als bezahlt markierte Ausgabe desselben Lieferanten mit anderem Betrag war als sicherer Vorschlag vorab markiert.
- Bankabgleich: Belastungen am Darlehenskonto werden nicht mehr vorgeschlagen; sie ließen sich ohnehin nicht zuordnen.
- Wirtschaftsplan: Ein früherer Plan lässt sich nachträglich erfassen, auch wenn schon ein späterer besteht. Seine Hausgeld-Serie endet vor dem späteren Plan, dessen Serie unverändert bleibt.
- Auswahllisten für Objekte (etwa beim Anlegen eines Mietvertrags) zeigten nur die ersten 100 Objekte; jetzt erscheinen alle.
- WEG-Jahresabrechnung: Zuführung und Entnahme der Rücklage verfälschten die Abrechnungsspitze. Die Spitze ist jetzt wie in der Einzelabrechnung die Summe der Kostenzeilen abzüglich der Hausgeld-Vorschüsse laut Plan einschließlich Rücklagenanteil; Zuführung und Entnahme sind Angaben (Steuerhinweis, Vorlage für den Wirtschaftsplan). Rechnet die Verwaltung die Zuführung in das Ergebnis ein, gibst du das an der Abrechnung an; Vermetris zeigt zum Vergleich beide Ergebnisse. Eine als Kostenzeile erfasste Zuführung lässt sich mit einem Klick in das Feld übernehmen. Die Maske zeigt die Rechnung, und ein Hinweis erscheint, wenn die Vorschüsse laut Wirtschaftsplan ohne Rücklagenanteil eingetragen sind oder abweichen.
- Anschreiben zur Betriebskostenabrechnung: Bei Ein- oder Auszug im Laufe des Jahres nennt das Anschreiben nur den Mietzeitraum. Bisher stand dort der ganze Abrechnungszeitraum. Die Abrechnung selbst nennt weiterhin beides. Bereits erstellte Fassungen bleiben unverändert.

### Hinweise zum Update

- Die Datenbank erhält drei Migrationen (Einbehalt bei Vollstreckungskosten, Fassungen des Wirtschaftsplans, Zuführung zur Rücklage in der WEG-Jahresabrechnung). Vor dem Update wie immer sichern.
- WEG-Jahresabrechnungen mit eingetragener Zuführung oder Entnahme der Rücklage zeigen nach dem Update eine andere Abrechnungsspitze (siehe „Behoben“). Vergleiche das Ergebnis mit der Abrechnung der Verwaltung; rechnet sie die Zuführung ein, setze „Zuführung zählt zum Ergebnis“. Eine schon gebuchte Spitze bleibt unverändert und ist bei Bedarf selbst zu berichtigen.
- Bereits erstellte Betriebskostenabrechnungen und ihre PDFs bleiben unverändert. Die neue Gestaltung gilt für neu erstellte und neu berechnete Fassungen.

## [0.6.0] – 2026-12-21

Ein Darlehen für mehrere Objekte und digitale Grundrisse.

### Neu

- **Ein Darlehen für mehrere Objekte (Darlehensgruppe):** Ein Bankvertrag, der mehrere Objekte finanziert, wird als Gruppe von Teildarlehen geführt, je Objekt ein Teildarlehen. Die Gruppe hält je Teildarlehen den Betrag der Mittelverwendung; Vermetris rechnet daraus die Prozente und verteilt Beträge centgenau. Vorhandene Teildarlehen lassen sich ohne Neueingabe zusammenfassen, Vermetris schlägt passende Darlehen vor. Ein neues Gruppendarlehen teilt Ursprungsbetrag, Restschuld und Rate auf die Objekte auf. Raten (von Hand und im Bankabgleich) erhalten die Planraten des Ratenmonats, wenn der Betrag zu ihrer Summe passt, sonst die Aufteilung nach Mittelverwendung; ein Storno nimmt alle Teile zurück. Sondertilgungen werden nach Mittelverwendung verteilt, die Ablösung bucht je Teildarlehen die Restschuld laut Plan; ein Mehrbetrag der Bank erscheint als Hinweis. Ein Beleg der Aufteilung kann hinterlegt werden; Einzeländerungen an nur einem Teildarlehen werden als „abweichend“ gekennzeichnet.
- **Digitaler Grundriss je Einheit (Import):** Vermetris liest Grundrisse im eigenen JSON-Format `vermetris-grundriss` 1.0 ein, aus einem Textfeld (auch die ganze Antwort eines KI-Werkzeugs mit JSON-Block) oder als Datei. Ein Prompt zum Kopieren beschreibt das Format und enthält Wohnfläche und Zimmer aus den Stammdaten als Kontrolle; das JSON Schema steht zum Herunterladen bereit. Vermetris bindet selbst kein KI-Werkzeug ein. Die Importprüfung meldet Fehler (Format, doppelte IDs, Öffnungen außerhalb der Wand, Selbstüberschneidung, überlappende Räume) und Warnungen (Fläche laut Plan, Fläche und Zimmer der Stammdaten, unübliche Maße, Räume ohne Tür, Unsicherheiten des Werkzeugs). Je Raum zeigt Vermetris die Wohnfläche nach WoFlV; Balkone, Loggien und Terrassen werden wahlweise zu einem Viertel oder zur Hälfte angerechnet. Fassungen haben ein Gültigkeitsdatum; die Fläche in den Stammdaten bleibt unverändert.
- **Räume von Hand erfassen:** Ohne KI-Werkzeug lassen sich die Räume einer Einheit wie in einer Wohnflächenberechnung eingeben: je Zeile Länge × Breite oder eine Fläche, Abzüge und Teilflächen mit geringerer Höhe. Vermetris prüft die Eingabe wie einen Import, rechnet die Wohnfläche nach WoFlV und vergleicht mit den Flächen laut Unterlagen. Von Hand erfasste Fassungen lassen sich wieder bearbeiten. Das Format `vermetris-grundriss` kennt dafür je Raum `masse` statt `polygon`.
- **Zeichnung und Flächenabgleich:** Importierte Grundrisse werden als Zeichnung angezeigt (Wände, Türen, Fenster, Dachschrägen, Räume mit angerechneter Fläche, Maßstab). Weicht die geprüfte, heute gültige Fassung von der Fläche der Einheit ab, lässt sich die berechnete Wohnfläche übernehmen oder die bisherige Fläche ausdrücklich behalten; beides wird protokolliert, automatisch ändert sich nichts.
- **Maßnahmen je Raum:** Instandhaltungsmaßnahmen an einer Einheit lassen sich Räumen aus dem Grundriss zuordnen; vorgeschlagen wird die Fassung, die am Meldedatum galt. Der Grundriss zeigt, welche Maßnahmen welche Räume betreffen. Fassungen mit Zuordnungen bleiben erhalten; ein Umbau wird als neue Fassung erfasst.
- **Mengen für Renovierungen:** Je Raum zeigt der Grundriss grobe Mengen: Boden-, Wand- und Deckenfläche, Sockelleisten sowie Türen und Fenster mit Maßen, auch als CSV. Eine Maßnahme zeigt die Summen ihrer Räume. Kein Aufmaß.

### Behoben

- Restschuld: Eine Sondertilgung zwischen zwei Raten fehlte in der Restschuld zu einem Stichtag, bis die nächste Rate fällig war. Betroffen waren alle Stellen, die die Restschuld zu einem Stichtag zeigen oder verwenden (etwa Restschuld heute, LTV, Berichte).

### Intern

- Typprüfung in der CI verbindlich: Eine Baseline hält die bekannten mypy-Befunde je Datei fest, neue Befunde brechen die CI ab. Die Datenbankmodelle sind mit `Mapped[...]` typisiert. Die Zahl der Befunde ist von 2473 auf 575 gesunken, ohne Änderung im Verhalten.

### Hinweis zum Update

- Die Datenbank erhält eine Migration (zwei neue Tabellen für Darlehensgruppen) und drei weitere für die Grundrisse und die Zuordnung von Maßnahmen zu Räumen. Vorhandene Darlehen bleiben unverändert. Vor dem Update wie immer sichern.

## [0.5.0] – 2026-12-19

WEG-Jahresabrechnung, Wirtschaftsplan und Anlage V nach Vordruckzeilen.

### Neu

- **WEG-Jahresabrechnung an der Einheit:** Die Einzelabrechnung der WEG wird einmal je Wirtschaftsjahr erfasst, mit Positionen (Kostenart, Belegstelle, Gesamtkosten, Schlüssel mit Zähler und Nenner, Anteil der Einheit), Hausgeld-Vorschüssen, Zuführung und Entnahme der Erhaltungsrücklage. Vermetris zeigt Kosten der Einheit, den umlagefähigen Teil und die Abrechnungsspitze (Kosten − Entnahme für Erhaltung + Zuführung − Vorschüsse). Eine neue Abrechnung übernimmt Zeilen und Schlüssel der letzten. In der Betriebskostenabrechnung übernimmt **WEG-Zeilen aus der Jahresabrechnung übernehmen** die umlagefähigen Positionen samt Beleg, auch für mehrere Einheiten eines Vertrags.
- **Wirtschaftsplan an der Einheit:** Der Plan der WEG ab einem Datum, vorbelegt aus der Jahresabrechnung mit Vergleichswerten. Vermetris teilt das monatliche Hausgeld in umlagefähig, nicht umlagefähig und Rücklage und schreibt die monatliche Hausgeld-Serie der Einheit fort: Die bisherige Serie endet, eine neue beginnt. Für Monate ab dem Gültigkeitsdatum, die schon zum alten Betrag erfasst sind, weist Vermetris den Ausgleich aus.
- **Abrechnungsspitze und Ausgleich als Ausgabe:** Die Nachzahlung oder Erstattung laut WEG-Jahresabrechnung und der Ausgleich zum Wirtschaftsplan lassen sich als offene Ausgabe buchen, aufgeteilt in umlagefähiges Hausgeld, nicht umlagefähiges Hausgeld und Rücklage (nach den Vorschüssen laut Wirtschaftsplan).
- **Vorschlag für die neue Vorauszahlung** in der Betriebskostenabrechnung: Ergebnis der Abrechnung je Monat und erwartete Änderungen laut Wirtschaftsplan getrennt ausgewiesen, auf volle Euro gerundet, mit einem Klick ins Anschreiben übernehmen.
- Steueraufstellung: Hinweis auf Entnahmen aus der Erhaltungsrücklage laut WEG-Jahresabrechnung.
- **Anlage V nach Vordruckzeilen:** Die Steueraufstellung nennt je Posten Zeile und Kennzahl des amtlichen Vordrucks (Formularjahre 2024 und 2025), auf der Seite, in CSV und PDF. Neu ist das PDF **Werte für die Anlage V** in der Reihenfolge des Vordrucks, auch im Übergabepaket; `einzelposten.csv` erhält eine Spalte mit Zeile und Kennzahl. Die Zuordnung ist ein Vorschlag zur Prüfung durch die Steuerberatung.
- **Grundsteuerbescheide bearbeiten und löschen:** Falsch erfasste Termine, Beträge, Leistungszeitraum, erhebende Stelle, Referenz, Beleg und Bankkonto lassen sich korrigieren; Raten können hinzukommen oder entfallen. Bezahlte Raten behalten ihren Betrag, ihr Termin bleibt änderbar. Beim Löschen entfallen die mit dem Bescheid angelegten Raten; beim Erfassen übernommene Altbelege bleiben als Ausgaben erhalten. Raten mit Bankzuordnung und Bescheide in einer gespeicherten Betriebskostenabrechnung sind geschützt.

### Hinweis zum Update

- Die Datenbank erhält drei Migrationen (WEG-Jahresabrechnung, Wirtschaftsplan, Verweise auf gebuchte Ausgaben). Vor dem Update wie immer sichern.

## [0.4.0] – 2026-12-15

Übergabepaket, Berichte je Erwerb und vollständiger Rückstand.

### Neu

- Dokumente direkt im Dialog hochladen: Wo ein Beleg oder Dokument ausgewählt wird, lässt sich die Datei auch gleich hochladen. Sie wird am passenden Ort abgelegt (Mietvertrag, Objekt, Einheit oder Erwerb) und ist sofort ausgewählt. Das gilt jetzt auch für Mahnstufen, Vollstreckungsmaßnahmen, Gerichts- und Vollstreckungskosten, Ausgaben, Ausgabengruppen mit einem Objekt, Grundsteuerbescheide, Mietkonditionen, Nebenkosten eines Erwerbs und die Kostenzeilen der Betriebskostenabrechnung.
- Banktabellen: Option **Tabelle 1 je Erwerb**. Die Einheiten eines Erwerbs bilden eine Position, Einheiten ohne Erwerb bleiben einzeln; Tabellen 2 und 3 nennen den Erwerb. Auch in CSV und Excel.
- Steuer: Das Übergabepaket enthält zusätzlich die Bescheinigungen des Jahres (Grundsteuerbescheide, Zinsbescheinigungen, Hausgeld- und Betriebskostenabrechnungen am Objekt oder an Einheiten) und einen Auszug der Bankumsätze, die einem Posten des Pakets zugeordnet sind. Mieternamen bleiben auch im Auszug außen vor.

### Geändert

- Einheitliche Zeitbasis: „Heute“ (Fälligkeit, Stichtage) gilt in der Zeitzone des Betriebs (`VERMETRIS_TZ`, Standard Europe/Berlin), unabhängig von der Zeitzone des Rechners. Zeitpunkte werden durchgängig in UTC gespeichert und in Ortszeit angezeigt. Die Uhrzeit der Datensicherung und der Abruftag des Verbraucherpreisindex gelten in Ortszeit, Zeitangaben in Berichten ebenso.
- Mietübersicht, Einheiten und Übersicht: „Rückstand“ zeigt den gesamten fälligen, offenen Betrag. Dazu zählen neben der Miete aus Vormonaten auch Nachzahlungen aus Betriebskostenabrechnungen sowie Zinsen und Kosten aus Titeln. Die Aufteilung steht im Tooltip und in den Hinweisen. Bisher stand dort 0, wenn nur eine Nachzahlung offen war.
- Bankumsätze: Die Kontenliste ist aufgeräumt. Kontoinhaber, Einheiten für Bankentgelte, Aufteilung und Aktivieren/Deaktivieren stehen im Dialog „Kontoeinstellungen“ des gewählten Kontos, ein neues Konto legt man über „Neues Konto“ an.
- Portfoliobericht: statt der Tabelle je Objekt ein Kennzahlenblock, eine Tabelle **Erwerbe** (Wert und Finanzierung je Erwerb, mit Objekt und Adresse, Anschaffungskosten, Wertbasis, Restschuld, LTV, Kapitaldienst und Jahresnettokaltmiete) und eine Tabelle **Einheiten** (Status, Kaltmiete, Miete je m², Rückstand). Die Darlehen sind nach Erwerb geordnet, Banktabelle 1 steht je Erwerb. Bei Erbschaft oder Schenkung ohne Kaufpreis gelten die Anschaffungskosten des Vorgängers (AfA-Basis), jetzt auch in den Kennzahlen der Objekte (Renditen).
- Einheiten und Übersicht: Neben dem Rückstand steht in Blau ein offenes Mietguthaben (nicht verrechnete Überzahlungen), damit die Lage des Mietkontos vollständig ist. Auf Wunsch erscheinen dort auch offene Rückstände und Guthaben beendeter Verträge („Vormieter“); die Anzeige lässt sich unter der Tabelle abschalten, etwa wenn die Historie nicht vollständig erfasst ist.

### Behoben

- Indexmiete: „Anpassung möglich“ zeigt keine Verträge mehr, die zum Kündigungstermin bereits enden oder bei denen die Anpassung erst nach dem Kündigungstermin wirksam würde. Bisher zählte nur ein gesetztes Vertragsende.
- PDF-Berichte: Zeichen außerhalb von Windows-1252, etwa „−“, „→“, „≤“ oder Namen wie „Łukasz“, erschienen als Kästchen. Die Berichte betten jetzt die Schriften Liberation Sans und, für Passwort und Befehle im Notfallblatt, Liberation Mono ein (im Docker-Image enthalten), mit denselben Laufweiten wie bisher.

### Hinweis zum Update

- Keine Datenbankmigration. Vor dem Update wie immer sichern.
- Wer Vermetris ohne Docker betreibt: Für Sonderzeichen in PDFs die Schriften Liberation Sans und Liberation Mono installieren (unter Debian und Ubuntu Paket `fonts-liberation2`) oder ihren Ordner in `VERMETRIS_SCHRIFTEN` angeben. Ohne sie bleibt es bei den bisherigen Schriften.
- Einige Zeitpunkte wurden bisher in Ortszeit gespeichert, etwa Beginn und Ende von Sicherungsläufen, Importläufe und Erstellungszeitpunkte. Bei Einträgen von vor dem Update kann die angezeigte Uhrzeit deshalb um ein bis zwei Stunden abweichen. Aus demselben Grund können die erste geplante Datensicherung, Prüfung oder der erste VPI-Abruf nach dem Update einmalig ein bis zwei Stunden früher oder später als fällig gelten. Daten und Beträge sind nicht betroffen.

## [0.3.0] – 2026-12-14

Mahnwesen und Mietkonto.

### Neu

- **Mahnwesen am Mietvertrag:**
  - Vorhandene Mahnungen, Mahn- und Vollstreckungsbescheide mit Posten und Zahlungen erfassen. Die Forderungsaufstellung zum Stichtag zeigt den Stand laut Titel und berichtigt, mit Zinsen, Kosten, Anrechnung nach § 367 BGB und Teilverzicht; Export als PDF und CSV. Basiszinssätze lassen sich in den Einstellungen abrufen und pflegen.
  - Hauptforderungen mit dem Mietkonto abgleichen, fehlende Zahlungen übernehmen, Gerichtskosten nach GKG prüfen, Fristen sehen und Folgestufen mit berichtigten Beträgen vorbereiten.
  - Kosten und sonstige Posten berichtigen und die Mahngebühr aus dem berichtigten Streitwert übernehmen.
  - Eine Tilgungsbestimmung des Mieters gilt auch nach einem neuen Titel für den entsprechenden Posten.
  - Zahlungen ausdrücklich auf den Titel im Mietkonto buchen; Titelzinsen und Verfahrenskosten erscheinen getrennt von der Miete. Eine Zahlung auf den Titel tilgt nur Forderungen des Titels: Ein Überschuss bleibt als „Überzahlung auf den Titel“ Guthaben und lässt sich zurückzahlen oder mit Erklärungsdatum aufrechnen.
  - Vollstreckungsmaßnahmen und ihre Kosten erfassen; sie zählen ab ihrer Entstehung. Erstattungen, z. B. der Überschuss eines Gerichtsvollzieher-Vorschusses, mindern die Kosten von Anfang an.
  - Selbst bezahlte Gerichtskosten, Anwaltskosten und Auslagen als Ausgabe (Kategorie „Gerichts- und Vollstreckungskosten“) erfassen, auch über alle Stufen und mit passendem Bankumsatz; Erstattungen als Gutschrift.
  - Abrechnung für den Mieter als PDF-Schreiben: Forderung laut Titel und verlangter Betrag, Vollstreckungskosten mit Entstehungstag und Erstattungen, Zahlungen mit Verrechnung und Ergebnis.
  - Mietkonto, Kontoauszug und Betriebskostenabrechnung verweisen auf den Vorgang, wenn Forderungen tituliert oder über den Titel getilgt sind.
- Mietkonto: Kontoauszug mit allen Forderungen und Zahlungen in zeitlicher Reihenfolge, Soll, Haben und laufendem Saldo; Zeitraum wählbar, Export als PDF und CSV.
- Mietkonto: Überzahlungen an Mieter zurückzahlen. Rückzahlungen sind im Bankabgleich und am Mahnvorgang erfassbar und erscheinen im Kontoauszug und in den Auswertungen.
- Bankabgleich: Zahlungseingänge lassen sich Gutschriften (Ausgaben mit negativem Betrag) zuordnen und werden dafür vorgeschlagen. DATEV bucht sie in der Kategorie der Gutschrift.
- Objekt- und Portfoliobericht mit Diagrammen: Ertrag und Kapitaldienst je Jahr mit DSCR sowie Verlauf der Restschuld mit Zinsbindungsenden und Wertbasis.
- Darlehen: Einstellung „Zinsen abgerechnet: zum Monatsende“ für Banken, die die Zinsen am Monatsletzten dem Darlehen belasten und mit der nächsten Rate verrechnen. Neue Darlehen stehen darauf.
- Darlehen: Ratentag „Monatsletzter“ für Raten am Monatsende sowie Zinsmethode act/act (taggenau, 365/366 Tage).
- Einheiten: Feld „Nummer im Haus“ (Hausverwaltung, Klingel, Briefkasten). Die Betriebskostenabrechnung zeigt diese Nummer statt der eigenen Bezeichnung.
- Einheiten: Zimmeranzahl auch mit Nachkommastelle, z. B. 2,5.

### Geändert

- Berichte: gemeinsamer Stil für Schrift, Farben und Linien in allen PDF-Berichten; leicht abweichende Grautöne sind angeglichen.

### Behoben

- Mietkonto: Wird der Beginn einer Kondition nachträglich verschoben, entsteht für einen bereits bezahlten Monat keine zweite, offene Forderung mehr; die bezahlte wird der passenden Kondition zugeordnet. Abweichende Beträge lassen sich mit „An Kondition angleichen“ übernehmen und sind im Kontoauszug markiert.
- Mieten: Beim manuellen Nachbuchen in der Mietübersicht wird die NK-Vorauszahlung wieder dem Monat zugeordnet, wenn die Zahlung vor dem Zugang einer Betriebskostenabrechnung lag. Bisher passte nur die Kaltmiete.
- Betriebskosten: Bei erfassten Abrechnungen erscheint „Saldo veraltet“ nur noch, wenn die Fassung weniger Vorauszahlungen anrechnet, als im Mietkonto gebucht sind. Die Korrektur geht über „Korrigieren“ direkt am Hinweis.
- Erwerb anlegen: Ungültige Angaben bei Fläche oder Zimmern einer neuen Einheit werden gemeldet statt stillschweigend verworfen.
- Auswahlfelder zeigen den Tastaturfokus wieder sichtbar an; in Safari fehlte der farbige Rahmen.

### Hinweis zum Update

- Vor dem Update wie immer sichern; die Datenbank erhält mehrere Migrationen für das Mahnwesen.
- Wer das Mahnwesen schon mit einem Zwischenstand genutzt hat: im Mahnvorgang einmal „Buchung rückgängig machen“ und „Alle buchen“, damit gebuchte Titelzahlungen der endgültigen Regel folgen.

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
