# Vermetris – Anwenderhandbuch

## Erste Anmeldung

Im Profil **Lokal im eigenen Netz** ist Vermetris auf dem Pi standardmäßig nur unter `127.0.0.1:8080` erreichbar. Von einem anderen Rechner aus verwenden Sie einen SSH-Tunnel.

```bash
ssh -L 8080:127.0.0.1:8080 pi@<pi-ip>
```

Öffnen Sie dann im Browser `http://127.0.0.1:8080` und melden Sie sich mit dem in `.env` konfigurierten Administratorkonto an. **Abmelden** beendet die Sitzung serverseitig. Fehlende Anmeldeeinstellungen verhindern den Backend-Start.

Wenn Sie Vermetris im Internet bereitstellen, folgen Sie der Anleitung für [Öffentlich erreichbar, selbst betrieben](betrieb-hosting.md). Dort finden Sie auch die [Erstanmeldung mit Einmalcode](betrieb-hosting.md#erstanmeldung-und-faktorersatz).

### Sitzung abgelaufen

Zwei Minuten vor Ende der Leerlaufzeit erscheint im sichtbaren Tab ein Hinweis. Mit **Angemeldet bleiben** starten Sie die Leerlaufzeit neu. Spätestens 12 Stunden nach der Anmeldung endet die Sitzung. Der Hinweis nennt dann die Uhrzeit für die nächste Anmeldung.

Wenn Ihre Sitzung bei einer Aktion bereits abgelaufen ist, öffnet sich die Anmeldung über der aktuellen Seite. Melden Sie sich mit Ihrem Passwort und, falls eingerichtet, Ihrem zweiten Faktor erneut an. Ihre Eingaben bleiben auf der Seite stehen. Führen Sie die letzte Aktion, etwa **Erwerb speichern**, danach erneut aus. Melden Sie sich mit einem anderen Konto an, lädt Vermetris die Seite neu.

Der Erwerbsassistent legt einen Entwurf für Ihr Konto im aktuellen Tab ab. Nach einem Neuladen stellt **Fortsetzen** die Eingaben und den zuletzt geöffneten Schritt wieder her. Mit **Verwerfen** beginnen Sie mit einem leeren Entwurf. Speichern, explizites Abmelden und Schließen des Tabs beenden den Entwurf.

Standardmäßig beträgt die Leerlaufzeit 30 Minuten. Beim selbst gehosteten Betrieb lässt sich die [Leerlaufzeit konfigurieren](pi-betrieb.md#konfiguration).

## Navigation und Darstellung

Das Menü links ist in Gruppen gegliedert: **Übersicht** sowie die Gruppen **Bestand** (Einheiten, Erwerbe, Verträge), **Laufend** (Mieten, Ausgaben, Bankumsätze) und **Auswertung** (Finanzierung, Steuer, Szenarien). In der schmalen Leiste und auf dem Handy erscheinen die Gruppen als Trennstrich. Die Liste der **Objekte** öffnen Sie über die Schaltfläche **Objekte** auf den Seiten **Einheiten** und **Erwerbe** oder über die Befehlspalette; einzelne Objekte sind bei jeder Einheit verlinkt. Untergeordnete Seiten sitzen als **Reiter** auf ihrer Hauptseite: **Wiederkehrende Kosten**, **Grundsteuer** und **Instandhaltung** neben **Ausgaben** (`/ausgaben`), **Steuer je Beteiligtem** neben **Steuer** (`/steuer`) – die Adressen bleiben gleich, Lesezeichen gelten weiter. Über dem Menü stehen **Suchen** (Strg K bzw. ⌘K) und **Erfassen**, in der **Fußzeile** der Leiste **Änderungen** (mit Zähler offener Bestätigungen), **Einstellungen** und **Mein Konto**.

**Erfassen:** Der Knopf öffnet die häufigen Eingaben von jeder Seite aus.

- **Mietzahlung:** Mieter wählen; die Buchung öffnet sich unter **Mieten** im laufenden Monat. Mieter mit offenen Beträgen stehen oben.
- **Ausgabe** und **Instandhaltung:** Das Formular öffnet sich über der aktuellen Seite.
- **Dokument:** Mietvertrag, Einheit, Objekt oder Erwerb wählen und die Datei hochladen.
- **Mietvertrag** und **Erwerb:** öffnen das Formular bzw. den Assistenten.

Dieselben Eingaben findet die Befehlspalette, etwa mit „Ausgabe erfassen“. Eigentümer mit eigenem Zugang sehen den Knopf nicht.

**Suchen:** Das Suchfeld über dem Menü öffnet die Befehlspalette. Sie findet Mietverträge über den Namen der Mieter, dazu Einheiten, Objekte, Erwerbe, Darlehen nach Kreditgeber und Dokumente. Es genügen Teile der Wörter in beliebiger Reihenfolge. Eigentümer mit eigenem Zugang finden nur ihren freigegebenen Bestand und freigegebene Dokumente.

**Reiter auf langen Seiten:** Übersicht, Einheit, Objekt, Erwerb, Vertrag, Mieten und Finanzierung sind in Reiter aufgeteilt. Die Leiste steht unter der Überschrift und bleibt beim Scrollen sichtbar; auf dem Handy lässt sie sich seitlich wischen.

| Seite | Reiter |
|---|---|
| Übersicht | Aktuell (Kacheln, offene Posten), Einnahmen und Kosten, Rendite, Eigentümer |
| Einheit und Objekt | Überblick, Einnahmen und Kosten, Finanzierung und Wert, Unterlagen |
| Erwerb | Überblick, Finanzierung und Wert, Unterlagen |
| Vertrag | Überblick, Mietkonto (mit Mahnvorgängen), Betriebskosten, Kaution, Übergabe, Unterlagen |
| Mieten | Mieteingang, Auswertung |
| Finanzierung | Darlehen, Beleihung, Verlauf, Unterlagen für die Bank, Zinsszenarien |

Reiter ohne Inhalt entfallen, etwa „Eigentümer“, solange keine Eigentümer erfasst sind. Der gewählte Reiter steht in der Adresse: Nach dem Neuladen und über ein Lesezeichen öffnet sich dieselbe Stelle. Links zu einem bestimmten Block wählen den passenden Reiter selbst. Die Suche und das Drucken des Browsers erfassen nur den geöffneten Reiter.

**Zurück zur vorigen Seite:** Der Link über der Überschrift einer Einheit, eines Vertrags, Objekts oder Erwerbs nennt die Seite, von der Sie kamen, und führt an dieselbe Stelle zurück, ebenso „Zurück“ im Browser. Haben Sie die Seite direkt geöffnet, führt er zur Liste.

Über den schmalen Griff auf der Trennlinie zwischen Leiste und Inhalt (ab Tablet-Breite, bei Tastaturfokus sichtbar) klappt die Seitenleiste ein und aus. Auf Tablets ist sie anfangs schmal, damit mehr Platz für den Inhalt bleibt; sobald Sie sie umschalten, gilt Ihre Wahl. **Thema** (hell/dunkel), **Dichte** (Standard/kompakt) und **Seitenleiste** (breit/schmal) stellen Sie unter **Einstellungen → Darstellung** ein, dazu den Link **Design-System ansehen** (`/design`); dieselben Wechsel bietet die Befehlspalette. Die Einstellungen gelten für den jeweiligen Browser.

**Zurück bei ungespeicherten Eingaben:** Ist noch ein Dialog offen, etwa **Ausgabe erfassen**, oder haben Sie unter **Mietvertrag anlegen** oder **Neuer Vorschlag** schon etwas eingegeben, fragt Vermetris bei „Zurück“ und „Vorwärts“ nach, bevor Eingaben verloren gehen. Das gilt auch für die Wischgeste auf dem Trackpad. **Weiter bearbeiten** lässt alle Eingaben stehen. Der Erwerbsassistent fragt nicht nach, weil er Ihre Eingaben aufhebt, solange der Tab offen ist, und beim nächsten Öffnen **Fortsetzen** anbietet. Ein Klick auf einen Link oder das Menü verlässt die Seite ohne Rückfrage. Beim Neuladen oder Schließen des Tabs erscheint die Warnung des Browsers.

## Stammdaten und Mietverwaltung

### Erwerb Schritt für Schritt erfassen

Öffnen Sie unter **Erwerbe** den Assistenten **Erwerb erfassen**. Tragen Sie zuerst den Übergang von Nutzen und Lasten, den Kaufpreis und mindestens ein Objekt mit einer Einheit ein. Wenn der Übergang noch nicht feststeht, verwenden Sie das voraussichtliche Datum und markieren Sie **Übergang noch nicht sicher (voraussichtlich)**. Vermetris rechnet mit dem eingetragenen Datum und kennzeichnet es am Erwerb und in der Steueransicht.

Nach **Objekte und Einheiten** legen **Weiter** und **Erwerb anlegen und später fortsetzen** den Erwerb mit seinen Einheiten an. Sie können sofort Mietverträge anlegen und das Objekt bei Mieten und Bankumsätzen nutzen. Auf der Objektseite gelangen Sie unter **Erwerbe → Im Assistenten fortsetzen** zum gespeicherten Stand zurück.

Mit **Zwischenspeichern** speichern Sie den aktuellen Schritt und bleiben dort. **Weiter** speichert ihn ebenfalls und öffnet den nächsten Schritt. Sie können weitere Einheiten aufnehmen. Wenn Sie bereits gespeicherte Zuordnungen ändern oder entfernen möchten, öffnen Sie die Objektseite.

Im Schritt **Eigentümer** speichern Sie als Admin die Anteile zum eingetragenen Übergang. Sie können auch Miteigentümer ohne Benutzerkonto erfassen. Bereits erfasste Anteile lassen sich im Assistenten korrigieren, solange keine spätere Eigentumshistorie vorliegt. Beendete Anteile und Eigentümerwechsel verwalten Sie auf der Objektseite.

Die **Übersicht** und der Block **Erwerbe** auf der Objektseite zeigen die offenen Punkte. Klicken Sie einen Punkt an, um zum passenden Schritt zu springen. Die Startseite zählt Erwerbe mit offenen Punkten in der Kachel **Hinweise** mit.

Bei einem Kauf erscheint der fehlende Kaufvertrag als offener Punkt. Unterlagen zu einer Erbschaft oder Schenkung können Sie im Schritt **Vertrag** unter **Unterlagen zum Erwerb** ablegen.

### Offene Eingaben je Einheit

Eine Einheit lässt sich nutzen, bevor alle Unterlagen erfasst sind. Der Block **Offene Eingaben** auf der Seite der Einheit (Reiter **Überblick**) zeigt, was für die nächsten Arbeitsschritte noch fehlt. Klicken Sie einen Punkt an, um zur passenden Eingabe zu springen.

- **Laufendes Mietkonto:** Mieter im Vertrag, Monate ohne hinterlegte Miete, das Vertragsende nach einer Kündigung und das Bundesland, wenn der Vertrag keinen festen Fälligkeitstag hat. Hat der Mietvertrag schon vor dem Erwerb begonnen, legen Sie den Beginn des Mietkontos fest, damit Mieten des Verkäufers nicht als Rückstand erscheinen. Liegt der Übergang mitten im Monat, erinnert Vermetris daran, den Anteil des Verkäufers an der noch offenen Miete dieses Monats zu erlassen. Ohne laufenden Vertrag zählt nichts als offen, weil die Einheit leer stehen oder selbst genutzt sein kann.
- **Nächste WEG-Abrechnung:** Miteigentumsanteil, Wohnfläche, Wirtschaftsplan oder laufendes Hausgeld, Vorschüsse der letzten Jahresabrechnung und die nächste Jahresabrechnung, sobald das Wirtschaftsjahr beendet ist. Der Abschnitt gilt nur, wenn ein Miteigentumsanteil, Hausgeld, ein Wirtschaftsplan oder eine Jahresabrechnung erfasst ist. Bei Stellplätzen genügt der Anteil allein nicht, weil er auch ein Bruchteil an einem Flurstück ohne eigene WEG sein kann.
- **Kanzleipaket:** Erwerb mit seinen offenen Punkten aus dem Assistenten, Aktenzeichen laut Grundsteuermessbescheid und Darlehenszinsen, die noch nicht als Ausgabe übernommen sind oder mangels Angaben (etwa Zinssatz) nicht berechnet werden können. Ein gemeinsames Darlehen erscheint bei jeder zugeordneten Einheit mit dem vollen Betrag und einem Vermerk. Maßgeblich ist das Vorjahr, nach einem späteren Erwerb das Jahr des Erwerbs.

Die Liste unter **Einheiten** nennt je Einheit die Anzahl. Die Hinweise ersetzen keine Prüfung der Unterlagen: Vermetris erkennt fehlende Angaben, nicht falsche. Nur angemietete Einheiten brauchen weder WEG-Abrechnung noch Kanzleipaket.

### Einnahmen, Rendite, Bewertung und Eigentum einer Einheit

Die Seite einer Einheit zeigt auch **Einnahmen und Kosten**, **Rendite**, **Bewertung**, **Eigentum** und **Dokumente zur Einheit**. Bewertungen und Eigentumsanteile lassen sich dort wie auf der Objektseite erfassen; beide Seiten zeigen dieselben Daten.

- **Einnahmen und Kosten** enthält nur, was der Einheit eindeutig zugeordnet ist, auch die Zinsen eines Darlehens, das nur diese Einheit finanziert. Beträge für mehrere Einheiten nennt eine Zeile darunter; sie stehen auf der Objektseite.
- **Rendite** rechnet gemeinsame Beträge anteilig mit: Darlehen für mehrere Einheiten nach Kaufpreisanteil (ersatzweise nach Fläche oder zu gleichen Teilen), gemeinsame Kosten des Hauses nach Wohnfläche. Hinweise nennen die verwendete Aufteilung. Fehlt eine Wohnfläche, bleiben Kosten, Cashflow und die davon abhängigen Kennzahlen leer. Umfasst der Erwerb mehrere Einheiten und fehlen die Kaufpreisanteile, bleiben die Renditen der einzelnen Einheit leer; die Zeile **Ganzer Erwerb** zeigt dann die Werte des Kaufs.

Auf der **Übersicht** lässt sich im Reiter **Rendite** die Rendite nach **Erwerb**, **Einheit** und **Objekt** aufteilen. Die Sicht je Erwerb passt, wenn ein Haus in mehreren Käufen erworben wurde oder ein Kauf mehrere Objekte betrifft, etwa eine Wohnung und einen Stellplatz auf eigenem Flurstück.

### Erwerbe ansehen und bearbeiten

Unter **Erwerbe** stehen alle Käufe, Erbschaften und Schenkungen in zeitlicher Folge, der älteste zuerst. Ein Klick auf eine Spaltenüberschrift sortiert nach Datum, Erwerb, Einheiten, Kaufpreis oder Nebenkosten, ein zweiter Klick kehrt die Reihenfolge um. Die Liste nennt Einheiten und Objekte, Kaufpreis, Nebenkosten und offene Punkte. Auch ein Erwerb ohne Einheit ist hier zu finden.

Die Seite eines Erwerbs fasst alles zu einem Kauf zusammen, auch wenn er Einheiten aus mehreren Objekten umfasst: Eckdaten mit Haltefrist und offenen Punkten, Einheiten mit Kaufpreisanteil, Nebenkosten, Darlehen, Rendite sowie Kaufvertrag und Unterlagen. **Bearbeiten** öffnet alle Angaben in einem Dialog, **Im Assistenten fortsetzen** den geführten Ablauf. Der Block **Erwerbe** auf der Objektseite bleibt und führt zur jeweiligen Seite; ebenso der Erwerb in den Stammdaten einer Einheit.

### Haltefrist nach § 23 EStG am Erwerb

Auf der Seite des Erwerbs und im Block **Erwerbe** der Objektseite zeigt Vermetris zu jedem Erwerb einen Hinweis zur zehnjährigen Haltefrist für private Veräußerungsgeschäfte (§ 23 Abs. 1 Satz 1 Nr. 1 EStG), etwa „Haltefrist § 23 EStG: bis 15.03.2026 – läuft noch 14 Monate“. Der vollständige Hinweistext steht als Tooltip auf der Zeile. Maßgeblich ist das Datum des notariellen Vertrags (Beurkundung), nicht der Übergang von Nutzen und Lasten; fehlt das Beurkundungsdatum, rechnet Vermetris vorläufig ab Erwerbsdatum und kennzeichnet das. Bei Erbschaft oder Schenkung wird die Anschaffung des Rechtsvorgängers zugerechnet (§ 23 Abs. 1 Satz 3 EStG); fehlt deren Anschaffungsdatum, gibt es keine Frist, sondern einen entsprechenden Hinweis. Bei Neubau zählt die Anschaffung des Grundstücks. Die Frist endet nach §§ 187, 188 BGB mit Ablauf des Tages, der dem Anschaffungstag zehn Jahre später entspricht (bei Anschaffung am 29.02. am letzten Februartag). Diese Angaben sind Hinweise; ob ein privates Veräußerungsgeschäft steuerpflichtig ist, entscheidet nicht Vermetris, sondern die Steuerberatung.

### Mietverwaltung

1. Unter **Einheiten → Objekte** eine Immobilie mit Adresse anlegen.
2. Zum Objekt eine oder mehrere **Einheiten** (z. B. Wohnung, Garage/Stellplatz) anlegen. Hat das Objekt mehrere Hausnummern, etwa eine WEG, trägst du bei der Einheit eine **abweichende Adresse** ein.
3. Unter **Verträge** die Mieter und Mietverträge erfassen, mit gültigen Mietkonditionen. Weitere Einheiten zum Vertrag – etwa ein Stellplatz in einem anderen Objekt – lassen sich beim Anlegen und später über „Vertrag bearbeiten“ zuordnen.
4. Unter **Mieten** Monat auswählen und Soll, zugeordnete Zahlungen und offene Beträge prüfen.
5. Zahlungen erfassen und dem passenden Zeitraum bzw. den passenden Forderungen zuordnen. Eine Zahlungsverbindung ist nicht automatisch eine bestätigte Zuordnung.
6. Im **Mietkonto** nicht zugeordnete Guthaben, Fälligkeiten und Kautionszahlungen gesondert prüfen.

**Objekte mit mehreren Hausnummern.** Eine WEG bleibt ein Objekt, auch wenn sie mehrere Häuser umfasst; ihre Adresse lautet dann zum Beispiel „Musterstraße 10–14, 12345 Musterstadt“. Liegt deine Wohnung in Nr. 12, trägst du unter **Einheit bearbeiten → Abweichende Adresse** „Musterstraße 12, 12345 Musterstadt“ ein. Adressen, die im selben Objekt schon vorkommen, schlägt das Feld vor. Bleibt es leer, gilt die Adresse des Objekts. Die Adresse der Einheit erscheint in Betriebskostenabrechnung, Wohnungsgeberbestätigung, Forderungsaufstellung im Mahnwesen, Kontoauszug, Banktabellen, Bestandsliste (CSV), Zinsbescheinigung, in der Tabelle **Erwerbe** des Portfolioberichts und in der Steueraufstellung je Einheit oder Erwerb. Berichte zum ganzen Objekt nennen weiter dessen Adresse. Bereits erstellte PDFs ändern sich nicht. Umfasst ein Vertrag mehrere Einheiten, gilt die Adresse der Haupteinheit.

**Zielmonat und Mietguthaben (06.12.2026).** Jeder Mieteingang wird in voller Höhe als Zahlung erfasst und deckt den **Zielmonat**: 1. den im Dialog gewählten Mietmonat, 2. sonst einen im Verwendungszweck genannten Monat (z. B. „Miete März 2026“), 3. sonst den **laufenden Monat** – die offene Mietforderung (kein Anfangssaldo, keine Betriebskostennachforderung), deren Fälligkeit dem Zahlungsdatum am nächsten liegt (höchstens 31 Tage entfernt); eine regelmäßige Zahlung in Höhe der Monatsmiete gilt nach verbreiteter Auffassung als stillschweigende Tilgungsbestimmung für den laufenden Monat (§ 366 Abs. 1 BGB), 4. sonst bleibt der ganze Betrag Guthaben. Ein **Überschuss bleibt standardmäßig als offenes Guthaben** stehen; ist der Zielmonat schon bezahlt (zweite Zahlung), bleibt der Eingang vollständig als Guthaben zur Prüfung. Mit offenen Rückständen wird nur **verrechnet, wenn Sie das ausdrücklich wählen** und nach einer Vorschau bestätigen: Der Zuordnungsdialog zeigt „Deckt <Monat>: X € · Überschuss: Y €“ und bietet „Als Guthaben offen lassen“ (voreingestellt) sowie – nur bei fälligen offenen Forderungen – „Mit offenen Rückständen verrechnen“ mit einer Tabelle je Forderung (Monat, Art, Betrag) und dem verbleibenden Guthaben. Die Verrechnung folgt § 366 Abs. 2 BGB: fällige Forderungen anderer Monate, älteste zuerst. Dieselbe Regel gilt in der **Sammelprüfung** und bei der **manuellen Zahlungserfassung** („nach Vorschlag zuordnen“): dort wird nur der Zielmonat gebucht, nie automatisch verrechnet. Auch die Bankvorschläge nennen weiterhin den ermittelten Monat (genannter Monat, sonst laufender Monat) und buchen bei „Übernehmen“ bzw. in der Sammelprüfung in genau diesen Monat – den Rest lassen sie als Guthaben.

**Rest einem anderen Monat zuordnen.** Im Mietkonto und in der Mietübersicht öffnet **zuordnen** neben einer Zahlung mit freiem Rest den Dialog **Zahlung zuordnen**. Vorgeschlagen werden der im Verwendungszweck genannte Monat, sonst der laufende Monat, danach die älteste fällige Forderung. Unter **Anderer offener Monat** wählst du stattdessen jeden offenen Monat des Vertrags und klickst auf **Monat hinzufügen**. Reicht der freie Rest dafür nicht, kürzt Vermetris den Vorschlag von unten nach oben; selbst eingetragene Beträge bleiben. Beispiel: Die Miete steigt zum 1. November, der Mieter zahlt im November noch die alte Miete und im Dezember die neue samt Differenz. Dann ordnest du den Rest der Dezemberzahlung dem November zu, auch wenn ältere Monate offen erscheinen, etwa weil frühere Zahlungen noch nicht nachgetragen sind. Betriebskostennachforderungen sowie Zinsen und Kosten aus einem Titel stehen hier nicht zur Wahl; sie werden an der Abrechnung und im Mahnvorgang ausgeglichen.

### Konditionen nachträglich ändern (12.12.2026)

Verschiebst du den Beginn einer Kondition oder teilst sie auf, ordnet Vermetris die Monatsforderungen der jeweils passenden Kondition zu. Eine bereits bezahlte Forderung wird dabei **umgehängt** statt doppelt angelegt; das Protokoll hält die Änderung fest.

Den **Betrag** einer Forderung, an der schon Zahlungen, Erlasse oder Ablösungen hängen, ändert Vermetris nicht von selbst – so verändert eine korrigierte Kondition nicht unbemerkt bezahlte Monate. Im Mietkonto steht dann „Laut Kondition … – gespeichert …“ mit dem Knopf **An Kondition angleichen**. Er übernimmt den Betrag laut Kondition, solange dieser nicht unter dem liegt, was schon gezahlt, erlassen oder abgelöst ist. Der **Kontoauszug** markiert solche Forderungen mit „Achtung“ und zählt sie in den Hinweisen.

Hängen an **beiden** Forderungen eines Monats schon Zahlungen oder Erlasse, hängt Vermetris nichts automatisch um, sondern meldet den Monat im Mietkonto („passt zu keiner aktuellen Kondition“). Lege die Zahlung dann mit **Mietmonat ändern** auf die passende Forderung; die leere alte Forderung entfernt der nächste Abgleich.

### Kontoauszug zum Mietkonto (11.12.2026)

Für schwierige Fälle mit vielen Teil- und Nachzahlungen öffnest du im Reiter **Mietkonto** der Vertragsansicht den **Kontoauszug**. Er zeigt alle Buchungen eines Vertrags in zeitlicher Reihenfolge mit **Soll**, **Haben** und **laufendem Saldo**:

- **Soll:** fällige Mieten und Nebenkostenvorauszahlungen, Betriebskostennachforderungen, ein Anfangssaldo sowie ausgezahlte oder aufgerechnete Betriebskostenguthaben.
- **Haben:** Zahlungen – mit der Angabe, auf welche Forderungen sie angerechnet wurden und was nicht zugeordnet ist –, Erlasse, durch eine Betriebskostenabrechnung abgelöste Vorauszahlungen und Guthaben aus einer Abrechnung.
- Ein positiver Saldo ist ein Rückstand des Mieters, ein negativer ein Guthaben. Der Endsaldo entspricht dem Saldo im Mietkonto.

Mit **Von** und **Bis** grenzt du den Zeitraum ein; frühere Buchungen fasst der **Saldovortrag** zusammen. Den Auszug gibt es als **PDF** und **CSV**, etwa für Anwalt oder Gericht.

Der Kontoauszug zeigt die Zahlungszuordnung aus dem Mietkonto. Für Kosten, Zinsen und die Anrechnung von Teilzahlungen auf einen Bescheid öffne die **Forderungsaufstellung**. Verknüpfte Hauptforderungen sind im Mietkonto und im Kontoauszug als **tituliert** markiert. Der Link führt zum Vorgang.

#### Überzahlung an den Mieter zurückzahlen

Wähle im **Mietkonto → Rückzahlung erfassen** und trage den tatsächlichen Auszahlungstag, den Betrag und den Grund ein. Vermetris verbraucht das unzugeordnete Guthaben aus bezahlten Mietzahlungen mit der ältesten Zahlung zuerst. Das gilt auch für noch nicht zugeordnete Titelreste. Gib beim Bankabgleich für den Ausgang alternativ **Rückzahlung an Mieter** an und wähle den Mietvertrag. Bei einer Bankzuordnung stornierst du die Rückzahlung im Bankabgleich. Eine frei erfasste Rückzahlung lässt sich direkt im Mietkonto stornieren.

Zeigt die berichtigte Forderungsaufstellung eine Überzahlung, kannst du die Rückzahlung dort erfassen. Sie erscheint als eigenes Ereignis und senkt die Überzahlung. Der Kontoauszug weist den Abfluss aus. Er mindert den Mietzufluss im Jahr der Auszahlung. Die steuerliche Aufstellung zeigt **Rückzahlung an Mieter (Abfluss)** als Abzug. Steuerliche Zuordnung mit der Steuerberatung klären.

Wenn du ein NK-Guthaben und zusätzlich eine Überzahlung zurückzahlst, erfasse das Abrechnungsguthaben an der Betriebskostenabrechnung und den darüber hinausgehenden Teil als Rückzahlung im Mietkonto. Im Bankabgleich kannst du den Ausgang dafür in zwei Anteile aufteilen.

#### Zahlungsverzug im Mietkonto

Das Mietkonto warnt, bevor du einen Mahnvorgang anlegst:

- **Mietrückstand von einer Monatsmiete:** Bleibt auch die nächste Miete ganz oder teilweise aus, kann eine fristlose Kündigung in Betracht kommen.
- **Kündigungsschwelle erreicht:** An einem Fälligkeitstermin war der Mieter für zwei aufeinanderfolgende Termine mit mehr als einer Monatsmiete im Rückstand, oder der Rückstand über mehr als zwei Termine erreichte zwei Monatsmieten (§ 543 Abs. 2 Satz 1 Nr. 3 BGB). Vermetris nennt den Tag und den aktuellen Rückstand. Eine Kündigung ist ausgeschlossen, wenn der gesamte Rückstand vorher bezahlt wird. Teilzahlungen genügen dafür nicht.
- **Kündigungsschwelle nicht mehr erreicht:** Die Schwelle war früher erreicht, der Rückstand ist aber unter eine Monatsmiete gesunken. Vermetris warnt dann nicht mehr, nennt die frühere Überschreitung aber als Hinweis, bis der Rückstand ganz bezahlt ist.
- **Mietrückstand ausgeglichen:** Nach Erreichen der Schwelle wurde der Rückstand vollständig bezahlt. Der Hinweis erscheint 90 Tage lang.

Gewarnt wird nur, solange der Rückstand die Schwelle heute noch erreicht. Steht er noch bei mindestens einer Monatsmiete, erscheint die Vorwarnung.

Gezählt werden Kaltmiete, Vorauszahlungen und Stellplatzmiete, keine Nachforderungen aus Betriebskostenabrechnungen. Ein offener Anfangssaldo zählt nicht mit. Verträge mit erreichter Schwelle oder einer Monatsmiete Rückstand stehen auch in den Hinweisen auf der Startseite. Über eine Kündigung entscheidest du, gegebenenfalls mit rechtlicher Beratung.

Unter **Verzugszinsen ohne Mahnvorgang** rechnet Vermetris Zinsen nach § 288 BGB auf fällige Forderungen, die noch offen sind. Ist nichts offen, erscheint die Zeile nicht. Die Zinsen laufen ab dem Tag nach der Fälligkeit bis zum Zahlungstag, taggenau. Fällt die Fälligkeit auf ein Wochenende oder einen Feiertag, beginnen sie erst nach dem nächsten Werktag (§ 193 BGB). Der Aufschlag auf den Basiszinssatz beträgt 5 Prozentpunkte, bei Gewerbeeinheiten 9 Prozentpunkte. Du kannst ihn und den Stichtag ändern. Forderungen, die in einem Mahnvorgang erfasst sind, rechnet die Forderungsaufstellung des Vorgangs. Vermetris bucht die Zinsen nicht.

Verspätet eingegangene, inzwischen ausgeglichene Forderungen stehen getrennt unter **Frühere verspätete Zahlungen**. Maßgeblich ist der Tag des Zahlungseingangs. Bei Wohnraum genügt es in der Regel, wenn der Mieter die Überweisung rechtzeitig beauftragt; wenige Tage Abstand müssen daher kein Verzug sein.

Ist eine Zahlung keiner Forderung zugeordnet, obwohl fällige Forderungen offen sind, weist das Mietkonto darauf hin. Für die Rückstandswarnung, auch auf der Startseite, und für die Zinsen rechnet Vermetris die Zahlung ab dem Zahlungstag auf die ältesten offenen Forderungen an. Ordne sie trotzdem zu, damit das Mietkonto stimmt.

### Mahnvorgänge und Forderungsaufstellung

Öffne am Mietvertrag den Reiter **Mietkonto** und dort **Mahnvorgänge** und lege einen Vorgang an. Erfasse vorhandene Mahnungen, Mahnbescheide und Vollstreckungsbescheide als **Stufen**. Für Urteile, Vergleiche und sonstige Titel gibt es eigene Stufenarten. Ein Dokument kannst du direkt im Dialog hochladen; es wird beim Mietvertrag abgelegt und ist gleich ausgewählt.

- Gib die **Posten** so ein, wie sie im Schriftstück stehen. Bereits berechnete Zinsen sind ein eigener Posten. Trage bei der Stufe den letzten Tag ein, bis zu dem das Schriftstück diese Zinsen berechnet hat. Bei Hauptforderungen kannst du einen berechtigten Betrag mit Begründung und die passenden Mietkonto-Forderungen hinterlegen.
- Erfasse **Zahlungen** frei oder wähle eine Mietkonto-Zahlung aus. Ein erfasster Teilbetrag belegt nur seinen Anteil an der ausgewählten Zahlung. Bei gesetzlicher Anrechnung werden zuerst Kosten, dann Zinsen und zuletzt Hauptforderungen getilgt. Ein niedrigerer Rang wird zuerst getilgt. Soll die Zahlung auf einen bestimmten Posten gehen, wähle ihn aus.
- **Tilgungsbestimmung über Stufen.** Hat der Mieter mit der Zahlung bestimmt, welche Forderung sie tilgt (z. B. Betreff „Miete Juni“), wähle bei der Zahlung die Anrechnung auf diesen Posten. Die Posten stehen in der Auswahl nach Stufen gruppiert. Gehört der gewählte Posten zu einer anderen Stufe als dem maßgeblichen Titel, sucht Vermetris den entsprechenden Posten dort: zuerst über die Herkunft aus einer Folgestufe, dann über dieselben verknüpften Mietkonto-Forderungen, zuletzt über die gleiche Bezeichnung. Passt genau ein Posten, gilt die Bestimmung für ihn, und die Aufstellung nennt ihn. Sonst rechnet Vermetris gesetzlich an und weist darauf hin.
- Wähle beim Vorgang die **Zinsmethode**. Zur Wahl stehen 30/360 in der deutschen und der amerikanischen Variante (wie TAGE360 in Excel) sowie die taggenauen Methoden. Hat das Schriftstück Zinsen bis zu einem Tag ausgerechnet, rechnet Vermetris sie nach und meldet eine Abweichung. Dann passt meist die andere Variante. Ohne ausgerechnete Zinsen laufen die Zinsen ab dem Zinsbeginn jeder Hauptforderung.
- Wähle den **Stichtag**. Die Aufstellung verwendet den jüngsten erfassten Titel. Solange kein Titel erfasst ist, verwendet sie die jüngste Stufe. Die Ansichten **Laut Titel** und **Berichtigt** zeigen die Salden und Ereignisse. Liegt eine Zahlung vor der maßgeblichen Stufe, fragt der Dialog, ob sie dort **bereits abgezogen** ist. Bei neuen Zahlungen ist das Häkchen leer: Vermetris geht davon aus, dass der Bescheid die Zahlung übersehen hat, und zieht sie im berichtigten Stand ab. Gesetzlich angerechnet gilt auch hier: Kosten, dann Zinsen, dann Hauptforderungen. Kosten zählen dabei erst ab dem Tag, an dem sie entstanden sind: Mahnkosten ab der ersten Stufe, Gerichts-, Anwalts- und sonstige Verfahrenskosten ab dem ersten Mahnbescheid des Vorgangs. Eine Zahlung zwischen Mahnbescheid und Vollstreckungsbescheid tilgt also zuerst die Kosten des Mahnbescheids, eine Zahlung vor dem Mahnbescheid nicht. Der ursprüngliche Bescheid bleibt als Grundlage erhalten.
- **PDF** und **CSV** enthalten die Gegenüberstellung sowie die Ereignisse der gewählten Ansicht. In **Einstellungen → Basiszinssatz** siehst du die Sätze und ihre Quelle. Beim Abruf kontaktiert Vermetris die Deutsche Bundesbank. Manuelle Sätze bleiben dabei erhalten.

- **Mietkonto abgleichen.** Verknüpfe die einzelnen Mietkonto-Forderungen mit der Hauptforderung. Die Gegenüberstellung zeigt den Mietkontostand zum Datum des Bescheids, den aktuellen Stand und die Differenz zum Titelbetrag. Mit **Aus Mietkonto übernehmen** setzt du den berechtigten Betrag mit einer Begründung, die du bearbeiten kannst. Noch nicht erfasste Mietkonto-Zahlungen seit dem Datum der maßgeblichen Stufe kannst du mit **In den Vorgang übernehmen** erfassen. Der Stand zum Bescheid enthält alle Zahlungen vor dem Tag des Bescheids, auch solche, die schon über den Vorgang gebucht sind. Nicht enthalten sind Zahlungen, die im Vorgang als vom Titel nicht berücksichtigt erfasst sind. Diese zieht die Ansicht **Berichtigt** selbst ab, und die Aufstellung weist darauf hin. Übernimm in diesem Fall nicht zusätzlich den Mietkontostand, sonst wird doppelt gemindert.
- **Gerichtskosten prüfen.** Gib beim Mahnbescheid das Antragsdatum an und wähle für erfasste Gerichtskosten die Kostenart **Gerichtskosten**. **Als Posten anlegen** übernimmt den Vorschlag nach Nr. 1100 KV GKG aus den erfassten Hauptforderungen. Die Forderungsaufstellung weist auf Abweichungen hin. Der Bescheid bleibt maßgeblich. Beim Vollstreckungsbescheid bezieht sich die Gegenprobe auf den Mahnbescheid.
- **Fristen im Blick behalten.** Ergänze Zustelldatum und Bundesland des Gerichts. Fehlt das Bundesland, verwendet Vermetris das Bundesland des Objekts, soweit hinterlegt. Fristen erscheinen im Vorgang und am Mietvertrag. Offene Vorgänge mit nahender oder abgelaufener Sechsmonatsfrist stehen in den Hinweisen auf der Startseite. Für den Antrag auf den Vollstreckungsbescheid zeigt der Vorgang die Zahlungen seit Zustellung des Mahnbescheids mit Summe. Fristen ohne Gewähr; maßgeblich sind die Angaben des Gerichts.
- **Folgestufe anlegen.** Wähle an einer Stufe das Datum der Folgestufe. Vermetris übernimmt die berichtigten Restbeträge vom Vortag sowie die verknüpften Mietkonto-Forderungen. Vollstreckungskosten bleiben am Vorgang. Bereits darauf angerechnete Zahlungen mindern ihren offenen Betrag auch in der Folgestufe. Prüfe den Vorschlag und gleiche die Posten mit dem Bescheid ab.

- **Im Mietkonto buchen.** Bei einer verknüpften Mahnzahlung überträgt **Im Mietkonto buchen** die berichtigte Anrechnung. **Alle buchen** verarbeitet die noch offenen oder veralteten Buchungen des Vorgangs. Im Kontoauszug stehen **Zinsen laut Titel** und **Kosten laut Titel** in eigenen Zeilen. Nur der Mietanteil zählt als Mieteinnahme. Die steuerliche Aufstellung zeigt Zinsen und Kostenerstattungen gesondert. Kläre ihre steuerliche Zuordnung mit der Steuerberatung.
- **Buchung korrigieren.** Ein nicht zuordenbarer Titelanteil bleibt als Rest der Zahlung sichtbar. Wähle **Neu buchen**, wenn sich die Anrechnung geändert hat. Über **Buchung rückgängig machen** entfernst du die Titelzuordnungen und die zugehörigen Zins- und Kostenforderungen. Beträge aus zuvor ersetzten Zuordnungen bleiben danach frei. Den Mahnvorgang erreichst du auch über den Verweis an der Zahlung im Mietkonto.
- **Überzahlung auf den Titel.** Eine Zahlung auf den Titel tilgt nur Forderungen des Titels. Was darüber hinausgeht, verteilt Vermetris nicht auf andere Mieten, sondern lässt es als Guthaben der Zahlung stehen: „Überzahlung auf den Titel“. Du kannst sie zurückzahlen oder mit anderen fälligen Forderungen aufrechnen. **Aufrechnen** schlägt die ältesten fälligen Forderungen außerhalb des Titels vor; die Aufrechnung musst du dem Mieter gegenüber erklären (§§ 387, 388 BGB). Vermetris bucht sie mit dem Erklärungsdatum und behält sie beim Neubuchen. Ein Rest mit dem Hinweis „tilgen den Titel, aber keine offene verknüpfte Mietkonto-Forderung“ gehört dagegen zum Titel: Prüfe dann die mit den Hauptforderungen verknüpften Monate. Der Rückzahlungsdialog bietet höchstens das freie Guthaben im Mietkonto an.

#### Abrechnung für den Mieter

Unter **Forderungsaufstellung → Abrechnung für den Mieter** erstellt Vermetris ein Schreiben an den Mieter als PDF, etwa wenn du die Vollstreckung wegen einer Überzahlung beendest und die Erstattung erklären willst. Es enthält:

- die Forderung laut Titel und was davon verlangt wird (berichtigte Rechnung),
- die Kosten der Zwangsvollstreckung mit Entstehungstag, erstatteten Vorschüssen und dem verlangten Betrag,
- alle Zahlungen mit ihrer Verrechnung auf Kosten, Zinsen und Hauptforderung sowie Rückzahlungen,
- das Ergebnis mit offenem Betrag oder Guthaben, bereits zurückgezahlten und aufgerechneten Beträgen.

Absender und Anschrift schlägt Vermetris wie bei der Betriebskostenabrechnung vor, den Abschlusstext aus dem Ergebnis. Prüfe und ändere beides vor dem Erstellen. Vermetris speichert das Schreiben nicht; lege das PDF bei Bedarf als Dokument am Vertrag ab.

#### Eigene Kosten als Ausgabe

Wähle am Kostenposten **Als Ausgabe erfassen**, wenn du Gerichtskosten, Anwaltskosten oder Auslagen selbst bezahlt hast. Die Ausgabe wird an der Haupteinheit des Mietvertrags in der Kategorie **Gerichts- und Vollstreckungskosten** erfasst. Unter **Passender Bankumsatz** kannst du einen Ausgang auswählen. Vermetris übernimmt seinen Buchungstag und ordnet den Ausgabenbetrag direkt zu. Ohne Bankumsatz gibst du das Zahlungsdatum an und kannst die Ausgabe später im Bankabgleich zuordnen.

Eine erzeugte Folgestufe übernimmt die Ausgabenverknüpfung des Kostenpostens. Bei einer bestehenden oder manuell erfassten Stufe schlägt **Passende Ausgabe verknüpfen** eine eindeutig passende Ausgabe aus einer anderen Stufe vor. Prüfe den Vorschlag. Über **Vorhandene Ausgabe verknüpfen** kannst du auch eine andere passende Ausgabe der Immobilie wählen. **Verknüpfung trennen** lässt die Ausgabe im Ausgabenbuch stehen. Die steuerliche Aufstellung führt sie unter den sonstigen Werbungskosten. Steuerliche Zuordnung mit der Steuerberatung klären.

#### Erstattete Kosten

Gerichtsvollzieher verlangen meist einen Vorschuss und zahlen den Überschuss später zurück. Auch Gerichtskosten können teilweise erstattet werden. Wähle am Kostenposten **Erstattung erfassen** und trage Tag und Betrag der Erstattung ein. Die Kosten zählen dann von Anfang an nur in Höhe des nicht erstatteten Teils. Eine Zahlung des Mieters dazwischen tilgt also nur die tatsächlichen Kosten, der Rest geht nach § 367 BGB auf Zinsen und Hauptforderung. Bei Kosten einer Stufe ändert die Erstattung nur die berichtigte Ansicht, der Titel bleibt unverändert. Erfasse sie auf der maßgeblichen Stufe. Eine Folgestufe übernimmt den Betrag nach Erstattung.

Mit **Neue Gutschrift anlegen** erfasst Vermetris die Erstattung als Ausgabe mit negativem Betrag in der Kategorie **Gerichts- und Vollstreckungskosten**. Unter **Passender Zahlungseingang** kannst du den Bankumsatz der Rückzahlung direkt zuordnen. Eine vorhandene Gutschrift lässt sich verknüpfen. Im Bankabgleich passt eine Gutschrift zu einem Zahlungseingang. **Erstattung entfernen** lässt die Gutschrift im Ausgabenbuch stehen. Nach einer Erstattung können gebuchte Titelzahlungen als **veraltet** erscheinen. Buche sie dann neu.

#### Vom Gerichtsvollzieher einbehaltene Kosten

Zieht der Gerichtsvollzieher Geld beim Mieter ein und behält seine Kosten davon ein, hat der Mieter mehr gezahlt, als bei dir ankommt. Erfasse die Auszahlung an dich wie gewohnt als Mietkonto-Zahlung, etwa über den Bankabgleich, und als Mahnzahlung. Wähle dann an den Vollstreckungskosten **Einbehalt erfassen** und gib den Tag der Einziehung und den einbehaltenen Betrag an. Vermetris legt in einem Schritt an:

- eine Mietkonto-Zahlung ohne Bankumsatz über den einbehaltenen Betrag,
- eine Mahnzahlung mit gesetzlicher Anrechnung, die gleich im Mietkonto gebucht wird,
- eine bezahlte Ausgabe in der Kategorie **Gerichts- und Vollstreckungskosten**, verknüpft mit den Kosten.

Der Einbehalt ist nur für Kosten möglich, an denen noch keine Ausgabe hängt, und höchstens bis zur Höhe der Kosten nach Erstattungen. **Einbehalt entfernen** nimmt alle drei Teile zurück. Solange ein Einbehalt erfasst ist, lassen sich die zugehörige Mahnzahlung und die Kosten nicht einzeln löschen.

#### Berichtigte Kosten

Wenn ein Kostenposten oder ein sonstiger Posten teilweise berechtigt ist, trage den berechtigten Betrag mit Begründung ein. Die berichtigte Forderungsaufstellung rechnet mit diesem Betrag und zeigt die Differenz als Teilverzicht. Ist die berechtigte Hauptforderung niedriger, berechnet Vermetris die Mahngebühr aus dem berichtigten Streitwert. Bei eindeutig zuordenbaren Gerichtskosten kannst du den Vorschlag übernehmen. Ob der Mieter die Differenz tragen muss, ist eine Rechtsfrage. Vermetris rechnet nur nach. Die Gerichtskosten-Gegenprobe verwendet weiterhin den Streitwert laut Bescheid.

#### Zwangsvollstreckung

Unter **Zwangsvollstreckung** erfasst du Maßnahmen zum Vorgang, etwa einen Gerichtsvollzieherauftrag, eine Vermögensauskunft oder einen Pfändungs- und Überweisungsbeschluss. Halte Antragsdatum, Stelle, Aktenzeichen und Status fest. Bei einem Antrag mit Status **Beantragt** erscheint nach mehr als drei Monaten ohne Erledigungsdatum ein Hinweis am Vorgang.

Erfasse unter der Maßnahme die **Vollstreckungskosten** mit dem Datum der Rechnung oder des Vorschusses. Ab ihrer Entstehung werden sie bei gesetzlicher Anrechnung zusammen mit den Titelkosten vor Zinsen und Hauptforderungen getilgt. Auf Vollstreckungskosten laufen keine Zinsen. Mit **Berechtigter Betrag** und **Begründung** erfasst du einen Teilverzicht in der berichtigten Ansicht. Die Aufstellung, PDF und CSV zeigen die Kosten in einer eigenen Gruppe nach § 788 ZPO und nennen nach der Eröffnung entstandene Kosten in der Ereignisliste. Eigene Zahlungen kannst du am Kostenposten als Ausgabe erfassen. Änderungen an den für eine gebuchte Zahlung maßgeblichen Kosten können die Titelbuchung als **veraltet** markieren. Prüfe dann die Anrechnung und buche bei Bedarf neu.

#### Verjährung

Im Abschnitt **Verjährung** zeigt der Vorgang Hinweise aus den erfassten Stufen und Vollstreckungsanträgen. Titulierte Ansprüche verjähren in 30 Jahren ab Rechtskraft. Zinsen, die nach dem Titel laufen, verjähren dagegen in drei Jahren zum Jahresende. Ein Vollstreckungsantrag lässt die Verjährung neu beginnen. Vermetris nennt die nächste Frist und warnt ein halbes Jahr vorher. Ohne Titel nennt der Vorgang das Ende der Regelverjährung der ältesten verknüpften Hauptforderung; eine Mahnung hemmt sie nicht, ein Mahnbescheid schon. Hemmung durch Verhandlungen oder ein Anerkenntnis des Mieters kann Vermetris nicht erkennen. Die Hinweise sind ohne Gewähr.

**Erfundenes Beispiel.** Ein Vollstreckungsbescheid nennt eine Hauptforderung von 800,00 € mit 5 % Festzins ab 1. März und rechnet bis 30. April 6,67 € Zinsen aus. Bei der Methode 30/360 und einem begründeten berechtigten Betrag von 500,00 € beträgt der berichtigte Zinsstand zur Eröffnung 4,17 €. Die Gegenüberstellung zeigt 300,00 € Teilverzicht. Zahlungen kannst du anschließend in der Ereignisliste nachvollziehen.

### Angemietete Einheiten untervermieten

Wer eine Wohnung (auch mit Garage oder Stellplatz) selbst mietet und weitervermietet, legt Objekt und Einheiten ohne Erwerb an und klickt auf der Einheitsseite bei den Stammdaten auf **Angemietet erfassen**. Dort stehen der Hauptvermieter, Beginn und Ende sowie die Einheiten, die zum Hauptmietvertrag gehören. Die Kaution an den Hauptvermieter und die ortsübliche Miete sind optional. Die Untermiete wird als gewöhnlicher Mietvertrag erfasst. Die Miete an den Hauptvermieter wird als Ausgabe der Einheit mit der Kategorie **Miete an Hauptvermieter (Untervermietung)** gebucht; die Kategorie erscheint erst, wenn eine Anmietung erfasst ist. Steuerlich gehört die Untervermietung in die Anlage V-Sonstige, nicht in die Anlage V; eine Abschreibung gibt es nicht. Die Seite **Steuer** zeigt dafür in Jahren mit Anmietung die **Aufstellung Untervermietung** je Hauptmietvertrag mit Einnahmen, Werbungskosten und Ergebnis. Die Anlage V des Objekts enthält diese Beträge nicht. Maßgeblich ist der Monat, für den gezahlt wird; das Steuerjahr bleibt das Jahr der Zahlung. Rein angemietete Objekte fehlen in den Portfolio-Renditen. Wird eine Einheit später gekauft, endet ihre Anmietung automatisch mit dem Mietübergang des Erwerbs, und der Mietvertrag läuft weiter.

### Betriebskostenabrechnung erstellen

Am Mietvertrag öffnet **Abrechnung erstellen** einen vorbelegten Entwurf:

- **Abrechnungszeitraum** ist der Zeitraum der Kosten, meist das Kalenderjahr, auch wenn der Mietvertrag erst später beginnt oder früher endet. Vermetris zeigt die Mietzeit in diesem Zeitraum und berechnet den Mieteranteil je Position nur für diese Tage. Wer den Zeitraum auf den Mietbeginn verkürzt, legt dem Mieter dagegen die Kosten des ganzen Jahres auf. Hat der Mieter nur einen Teil des Zeitraums gemietet, nennt das Anschreiben nur den Mietzeitraum; die Abrechnung nennt beides.
- **Anschrift des Mieters** ist mit den Namen der Mietparteien und der Anschrift des Objekts vorbelegt. Die interne Bezeichnung der Einheit erscheint dort nicht. Fehlt in der Anschrift eine Namenszeile, ergänzt Vermetris die Namen im Schreiben. Der **Absender** übernimmt den der letzten Abrechnung, bei der ersten Abrechnung die Namen der Eigentümer der Einheit; die Anschrift ergänzt du. Seine erste Zeile steht als Name im Briefkopf und unter dem Gruß, die weiteren Zeilen klein darunter.
- **Zahlungsfrist und Konto:** Ergibt sich eine Nachzahlung, nennt das Anschreiben eine Frist ab Erhalt, vorbelegt mit 14 Tagen. Du kannst sie ändern oder leeren, dann steht keine Frist im Schreiben. Die Forderung im Mietkonto wird erst nach dieser Frist ab dem erfassten Zugang fällig; ein eingetragenes „Fällig am“ geht vor. Als Konto erscheint das **Empfangskonto der Miete**, das am Mietvertrag hinterlegt ist, mit Kontoinhaber, IBAN und Verwendungszweck. Fehlt es oder hat es keine IBAN, verweist das Anschreiben auf das Konto, auf das der Mieter die Miete zahlt. Nach „Berechnung prüfen“ siehst du, was gilt.
- **Guthaben:** Ergibt sich ein Guthaben, bittet das Anschreiben den Mieter, schriftlich mitzuteilen, auf welches Konto es überwiesen werden darf. Nennt der Absender mehrere Personen oder eine Gesellschaft, steht der Satz in der Mehrzahl. Willst du das Guthaben stattdessen mit einem Mietrückstand aufrechnen, erkläre das dem Mieter gesondert.
- **Nummer im Haus (11.12.2026).** In der Abrechnung erscheint statt der eigenen Bezeichnung die **Nummer im Haus** der Einheit, also die Nummer der Hausverwaltung an Klingel und Briefkasten (beim Mietobjekt und in den Kostenzeilen). Sie steht in Anschreiben und Abrechnung als eigene Angabe, etwa „Wohnung: Whg. 7“, und im Verwendungszweck. Ist keine erfasst, nennen die Schreiben nur die Anschrift, und Vermetris weist nach „Berechnung prüfen“ darauf hin. Eine Abrechnungsnummer enthalten die Schreiben nicht. Die Nummer pflegst du unter **Einheit bearbeiten**; intern bleibt überall die eigene Bezeichnung.
- **Kostenzeilen** stehen in einer Tabelle, eine Zeile je Position: Quelle, Kostenart, Bezeichnung, Beleg, Seite/Zeile, Gesamtbetrag, Umlegen und bei WEG-Kosten Schlüssel mit Zähler und Nenner. Seltene Angaben wie Leistungszeitraum, verknüpfte Ausgabe, WEG-Abdeckung, Grundsteuerbescheid, Telekommunikation und Fachvermerk stehen unter **Details**. Ein Beleg, etwa die WEG-Einzelabrechnung, lässt sich oben einmal für alle Zeilen ohne Beleg wählen oder hochladen, oder in einer einzelnen Zeile. Neue Zeilen übernehmen Quelle und Schlüssel der vorigen.
- **Heizkosten** sind eine Kostenzeile mit der Quelle **Messdienst**. Als Gesamtbetrag trägst du den Endbetrag des Mieters ein, so wie er in der Heizkostenabrechnung des Messdienstes steht. Die Messdienstabrechnung ist der Beleg und wird als Anlage beigefügt. Ohne Messdienstzeile enthält die Abrechnung keine Heizkosten.
- **Kaltwasser, eigene Kosten und CO₂-Anteil:** Enthält der Endbetrag des Messdienstes mehr als Heizung und Warmwasser, gibst du das in der Messdienstzeile unter **Im Gesamtbetrag enthalten** an. Vermetris zeigt sofort, welcher Betrag umlagefähig bleibt, und schlüsselt die Abzüge in der Abrechnung auf.
  - **Kaltwasser** steht beim Mieter als eigene Zeile. Rechnet die WEG dasselbe Wasser schon ab, setzt du es nur einmal an.
  - **Nicht umlagefähig** sind Kosten, die du selbst trägst, etwa die Gebühr des Messdienstes für den Nutzerwechsel. Sie gehört ohne besondere Vereinbarung im Mietvertrag nicht zu den Betriebskosten (BGH, VIII ZR 19/07). Unter **Wofür** nennst du den Grund; er steht in der Abrechnung.
  - **CO₂-Kosten: Anteil des Vermieters** ist der Betrag, den du nach dem Kohlendioxidkostenaufteilungsgesetz selbst trägst. Wähle, ob er im Gesamtbetrag **noch enthalten** ist, dann zieht Vermetris ihn ab, oder **schon abgezogen**, dann wird er nur ausgewiesen. In Abrechnungen für eine WEG steht er oft nur zur Information. Weist die Abrechnung die Aufteilung nicht aus, obwohl sie nötig wäre, darf der Mieter seinen Heizkostenanteil um 3 % kürzen (§ 7 Abs. 4 CO2KostAufG); frage dann beim Messdienst oder bei der Hausverwaltung nach. Vermetris berechnet den Anteil nicht selbst.
- **Heizkosten auf die Mietzeit umrechnen:** Läuft die Heizkostenabrechnung länger als die Mietzeit, etwa seit der Übernahme der Einheit, und gibt es zum Ein- oder Auszug keinen verwertbaren Zählerstand, trägst du als Leistungszeitraum den Zeitraum der Heizkostenabrechnung und als Betrag den Endbetrag der Einheit für diesen ganzen Zeitraum ein. Unter **Auf die Mietzeit umrechnen** ergänzt du den darin enthaltenen Anteil für Warmwasser und den Grund.
  - **Rechenweg:** Vermetris teilt die Heizung nach Gradtagszahlen auf (Promille je Monat, angefangene Monate nach Tagen) und das Warmwasser nach Tagen, ebenso enthaltenes Kaltwasser. Einen noch enthaltenen CO₂-Anteil des Vermieters zieht es vorher von Heizung und Warmwasser im Verhältnis ihrer Kosten ab; den Warmwasseranteil trägst du ein, wie er in der Abrechnung steht. Die Abrechnung nennt Zeitraum, Maßstab, Grund und Rechenweg in einer Fußnote zur Position. Der Teil vor dem Einzug und nach dem Auszug bleibt beim Vermieter.
  - **Wann das gilt:** § 9b Abs. 3 der Heizkostenverordnung sieht diese Aufteilung beim Nutzerwechsel vor, wenn eine Zwischenablesung nicht möglich ist oder keine hinreichend genauen Werte liefert. Ein verwertbarer Zählerstand geht vor, ebenso eine andere Regelung im Mietvertrag. Hat der Messdienst schon einen eigenen Anteil des Mieters ausgewiesen, nimmst du diesen mit der Mietzeit als Zeitraum.
  - **Reicht die Heizkostenabrechnung über den Abrechnungszeitraum hinaus,** rechnet Vermetris ebenso, solange sie die ganze Mietzeit abdeckt und höchstens zwei Jahre umfasst. Die Heizkostenverordnung regelt diesen Fall nicht ausdrücklich; besser ist eine Abrechnung oder ein Zwischenstand des Messdienstes zum passenden Zeitraum.
  - **Geschätzter Verbrauch:** Hat der Messdienst den Verbrauch geschätzt, setzt du das Häkchen; die Fußnote nennt es dann in einem Satz. Zur formellen Wirksamkeit der Abrechnung ist dieser Hinweis nicht nötig (BGH, VIII ZR 112/14). Ist die Schätzung nach § 9a der Heizkostenverordnung nicht zulässig, etwa weil geeignete Messgeräte fehlen, kann der Mieter seinen Heizkostenanteil um 15 % kürzen (§ 12). Vermetris zieht das nicht von selbst ab.
- **Vorauszahlungen** übernimmt Vermetris aus dem Mietkonto: Sobald der Abrechnungszeitraum feststeht, zeigt der Dialog die Summe der Vorauszahlungen, die der Mietzeit in diesem Zeitraum zugeordnet sind, und belegt den **Abgleich der Vorauszahlungen** vor. Den Vermerk kannst du ändern; er steht nicht in der Abrechnung an den Mieter. Beginnt das Mietkonto erst später oder ist nichts zugeordnet, erscheint ein Hinweis und du trägst den Vermerk selbst ein. Fehlende Vorauszahlungen ordnest du im Mietkonto zu oder ergänzt sie als **Zusätzlich belegte Vorauszahlungen** mit Zahlungsnachweis.
- Gibt es für die Einheit schon eine Abrechnung, auch eines früheren Mieters, übernimmt Vermetris deren Zeilen als Vorschlag. Beleg, Beträge und Zeiträume trägst du neu ein.
- **WEG-Zeilen aus der Jahresabrechnung übernehmen:** Ist für eine Einheit des Vertrags eine WEG-Jahresabrechnung erfasst, deren Wirtschaftsjahr im Abrechnungszeitraum liegt, übernimmt dieser Knopf die umlagefähigen Positionen mit Gesamtbetrag, Schlüssel, Zähler, Nenner, Belegstelle und Beleg. Das Wirtschaftsjahr muss vollständig im Abrechnungszeitraum liegen; sonst erscheint ein Hinweis statt des Knopfs. Direkt der Einheit zugeordnete Positionen kommen als direkte Kosten mit dem Anteil der Einheit. Vorhandene WEG-Zeilen derselben Einheit werden ersetzt, direkte Kosten und Messdienst bleiben. Heizkosten laufen weiter über die Heizkostenabrechnung des Messdienstes, Telekommunikation über eine eigene Zeile mit den Angaben zur Anlage. Die Betriebskostenabrechnung rechnet den Anteil aus Gesamtbetrag, Zähler und Nenner neu; ein abweichend eingetragener Anteil der Jahresabrechnung wird dort nicht übernommen.

#### WEG-Jahresabrechnung erfassen

An der Einheit erfasst du unter **WEG-Jahresabrechnungen** die Einzelabrechnung der WEG einmal je Wirtschaftsjahr:

- Jede **Position** mit Kostenart, Bezeichnung, Belegstelle (z. B. „S. 2, Nr. 1“), Gesamtkosten der WEG und Schlüssel mit Zähler (Einheit) und Nenner (gesamt). Den Anteil der Einheit berechnet Vermetris daraus. Ohne Schlüssel, etwa bei Heizkosten laut Messdienst, trägst du den Anteil direkt ein. Erfasse alle Kosten der Einzelabrechnung, auch solche, die aus der Rücklage bezahlt wurden; Erträge (z. B. Zinsen) mit Minus.
- Mit **↑** und **↓** am Anfang der Zeile schiebst du eine Position nach oben oder unten, auch nachträglich über **Bearbeiten**. Hat eine Position keine eigene Belegstelle, richtet sich ihre Nummer („Pos. 3“) nach der neuen Reihenfolge; bereits erstellte Betriebskostenabrechnungen behalten die alte.
- **Umlagefähig** lässt sich nur bei umlegbaren Kostenarten wählen, nicht bei Telekommunikation. Umlagefähige Positionen brauchen Schlüssel, Zähler und Nenner, wie in der Betriebskostenabrechnung. Ist eine Position direkt der Einheit zugeordnet, trägst du ohne Schlüssel den Anteil gleich dem Gesamtbetrag ein.
- Dazu **Hausgeld-Vorschüsse laut Plan**, **Zuführung zur Erhaltungsrücklage**, **Entnahme für Erhaltung** und auf Wunsch der Anteil an der Rücklage am Jahresende. Die Vorschüsse sind das ganze Hausgeld des Jahres laut Plan einschließlich des Rücklagenanteils. Die Summe der Kostenzeilen abzüglich dieser Vorschüsse ergibt die **Abrechnungsspitze**: Nachzahlung an die WEG oder Erstattung.
- **Zuführung zählt zum Ergebnis:** Verwaltungen rechnen hier unterschiedlich. Bei manchen ergeben die Kostenzeilen allein das Ergebnis, bei anderen erst Kosten und Zuführung zusammen. Ist die Zuführung eingetragen, zeigt der Dialog beide Ergebnisse. Setze das Häkchen, wenn der Betrag der Verwaltung nur mit Zuführung herauskommt. Weicht die Zuführung vom Plan ab, wird die Differenz beim Buchen der Spitze als Rücklage gebucht. Ohne Häkchen ist die Zuführung nur eine Angabe für den Wirtschaftsplan. Eine neue Abrechnung übernimmt die Einstellung der letzten.
- Die Zuführung ist keine Kostenzeile. Steht sie trotzdem als Position da, übernimmt **Als Zuführung übernehmen** den Betrag in das Feld, setzt das Häkchen und entfernt die Zeile. Sonst fehlt sie im daraus vorbelegten Wirtschaftsplan als Rücklage, und das Hausgeld wird zu hoch als nicht umlagefähig aufgeteilt.
- Die **Entnahme** ist nur eine Angabe für den Steuerhinweis und wirkt nicht auf die Spitze. Zieht die Verwaltung sie bei den Kosten ab, erfasst du diese Zeile als Position mit Minus.
- Bei einer neuen Abrechnung übernimmt Vermetris Zeilen und Schlüssel der letzten Abrechnung; die Beträge trägst du neu ein. Die Abrechnung der WEG als PDF lädst du direkt im Dialog hoch.
- Die Mieterabrechnungen übernehmen die Positionen als Kopie. Spätere Änderungen an der Jahresabrechnung ändern bereits erstellte Abrechnungen nicht.

#### Wirtschaftsplan erfassen

Ebenfalls an der Einheit erfasst du mit **Wirtschaftsplan erfassen** den neuen Plan der WEG:

- **Gültig ab**, **Hausgeld je Monat** laut Beschluss und die **Zuführung zur Rücklage je Jahr**. Die Positionen werden aus der gewählten Jahresabrechnung vorbelegt; daneben steht zum Vergleich der Betrag laut Abrechnung, und du trägst den Jahresbetrag laut Plan ein. Mit **↑** und **↓** änderst du die Reihenfolge der Positionen.
- Daraus teilt Vermetris das monatliche Hausgeld in drei Anteile: **umlagefähig** (umlagefähige Kosten ÷ 12), **Rücklage** (Zuführung ÷ 12) und **nicht umlagefähig** (der Rest). Weicht Hausgeld × 12 von Kosten und Rücklage ab, erscheint ein Hinweis.
- Beim Speichern endet die bisherige monatliche **Hausgeld-Serie** der Einheit, und eine neue Serie mit den drei Anteilen beginnt. Konto, Empfänger und Fälligkeitstag übernimmt Vermetris von der bisherigen Serie; gibt es keine, beginnt die Serie am Gültigkeitsdatum mit dem angegebenen Empfänger.
- Wurde das Hausgeld ab dem Gültigkeitsdatum schon zum alten Betrag erfasst, etwa weil der Plan rückwirkend beschlossen wurde, bleiben diese Monate unverändert. Vermetris weist den **Ausgleich** aus: Differenz je Monat mal Anzahl der Monate, getrennt nach den drei Anteilen.
- Als Hausgeld-Serie gilt eine wiederkehrende Ausgabe der Einheit, die nur aus Hausgeld- und Rücklagenanteilen besteht. Serien mit weiteren Kostenarten oder Vorlagengruppen erkennt Vermetris nicht als Hausgeld.
- Löschst du eine Serie unter den wiederkehrenden Kosten mit **×**, fragt Vermetris nach. Künftige Termine entfallen, erfasste Ausgaben bleiben. Läuft eine Zahlung nur aus, trägst du stattdessen einen letzten Termin ein.
- Laufen für die Einheit mehrere Hausgeld-Serien gleichzeitig, beginnt eine erst nach dem Gültigkeitsdatum und hat noch keine erfassten Raten oder ist die bisherige nicht monatlich, passt du sie zuerst unter den wiederkehrenden Kosten an.
- Einen **früheren Plan** kannst du nachträglich erfassen, auch wenn es schon einen späteren gibt, etwa den im Vorjahr beschlossenen Plan ab 1. Januar nach dem neuen Plan ab 1. Juli. Er gilt bis zum Beginn des späteren Plans; der spätere Plan und seine Serie bleiben unverändert. Sind die Monate dazwischen schon erfasst, bleiben die Raten stehen; weichen die Beträge vom Plan ab, weist Vermetris den Ausgleich aus. Fehlende Monate stehen in einer eigenen Serie, die vor dem späteren Plan endet.
- **Rückwirkend neu beschlossen, gleiches Datum:** Gilt schon ein Plan ab 1. Januar und beschließt die WEG im Lauf des Jahres rückwirkend zum 1. Januar einen neuen, erfasst du ihn als neuen Plan mit demselben **Gültig ab** und bestätigst, dass er den vorhandenen ersetzt. Der alte Plan bleibt als „ersetzt“ in der Liste, die gezahlten Raten bleiben unverändert. Vermetris weist die Differenz als **Nachzahlung** oder **Erstattung** aus, getrennt nach umlagefähig, nicht umlagefähig und Rücklage; ab dem nächsten noch nicht erfassten Monat läuft das Hausgeld mit den neuen Beträgen. **Bearbeiten** ist nur für Korrekturen gedacht und ergibt keinen Ausgleich. Für die Jahresabrechnung zählen die Vorschüsse laut neuem Plan, also die alten Raten samt Ausgleich.
- Gibt es noch keine Hausgeld-Serie, wählst du Empfänger und auf Wunsch das Konto der neuen Serie.
- Einen Plan kannst du löschen, solange zur neuen Serie noch keine Rate erfasst ist; die bisherige Serie bekommt ihr früheres Ende zurück, sofern du es inzwischen nicht selbst geändert hast.
- Hast du die Hausgeld-Serie eines Plans unter den wiederkehrenden Kosten gelöscht, steht am Plan eine Warnung. **Serie wiederherstellen** legt sie mit den Beträgen des Plans neu an; Beginn, Fälligkeitstag und Ende ergeben sich aus den Plänen und den erfassten Raten. Raten, die zur gelöschten Serie erfasst waren, gehören danach wieder zu ihr. Empfänger und Konto stehen nicht am Plan: Vermetris übernimmt sie aus den Raten und ihren Bankzuordnungen, sonst aus der Serie davor oder danach; prüfe beides danach in den wiederkehrenden Kosten. Läuft im selben Zeitraum schon eine andere Hausgeld-Serie, beendest oder löschst du sie zuerst.
- Den **Ausgleich** legst du mit **Als Ausgabe buchen** als offene Ausgabe an, aufgeteilt in die drei Anteile und mit den ausgeglichenen Monaten als Leistungszeitraum; die Zahlung ordnest du wie gewohnt im Bankabgleich zu, eine Nachzahlung zur Abbuchung, eine Erstattung zum Eingang.

#### Abrechnungsspitze buchen

Sind in der Jahresabrechnung die Hausgeld-Vorschüsse eingetragen, zeigt Vermetris die **Abrechnungsspitze** nach Hausgeldanteilen: umlagefähig ist der umlagefähige Kostenanteil abzüglich der umlagefähigen Vorschüsse laut Wirtschaftsplan im Wirtschaftsjahr, der Rest ist nicht umlagefähig. Ein Rücklagenanteil entsteht nicht. Ist nicht für jeden Monat des Wirtschaftsjahres ein Plan erfasst, gilt die ganze Spitze als nicht umlagefähig, mit Hinweis. Weichen die eingetragenen Vorschüsse von den Wirtschaftsplänen ab, etwa weil der Rücklagenanteil fehlt, erscheint ein Hinweis mit dem Betrag laut Plan. Eine ausgeglichene Abrechnung wird nicht gebucht. **Als Ausgabe buchen** legt die Nachzahlung oder Erstattung als offene Ausgabe mit dem Beleg der Jahresabrechnung an.

#### Eigentumswechsel: wer rechnet ab?

Beim Übernehmen ins Mietkonto bestimmt Vermetris den zuständigen Vermieter aus dem Panel **Eigentum je Einheit** auf der Objektseite (auf der Einheitenseite: **Eigentum**) und zeigt ihn an. Zuständig ist, wer am letzten Tag des Abrechnungszeitraums Eigentümer ist, bei früherem Mietende am letzten Tag des Mietvertrags. Miteigentümer rechnen gemeinsam ab.

- **Wechsel während des Zeitraums:** Der neue Eigentümer rechnet für den ganzen Zeitraum ab, auch über Vorauszahlungen, die der Mieter noch an den früheren Eigentümer gezahlt hat. Du musst nichts eingeben.
- **Wechsel nach dem Ende des Zeitraums oder nach dem Mietende:** Die Abrechnung bleibt grundsätzlich Sache des früheren Eigentümers (BGH, VIII ZR 168/03 und VIII ZR 219/06). Vermetris fragt deshalb nach, wer abrechnet.
- **Ein Miteigentümer scheidet aus, ohne dass jemand hinzukommt:** Überträgt er seinen Anteil an den anderen Miteigentümer, bleibt er Vermieter (BGH, VIII ZB 26/17); bei einer Erbschaft tritt der Erbe an seine Stelle. Auch hier fragt Vermetris nach.
- **Kein Eigentümer erfasst:** Ist für die Einheit nur ein späterer Eigentümer erfasst, ergänze den früheren oder beantworte die Frage. Ohne jede Angabe zum Eigentum gibt es keine Prüfung.

Die Antwort trägst du unter **Versand und Zugang erfassen** (bei erfassten Abrechnungen **Neue Fassung**) im Abschnitt **Prüfvermerke und Eigentumswechsel** ein: den **Zuständigen Vermieter** und im **Prüfvermerk** den Grund, etwa „laut Kaufvertrag“. Beim Neuberechnen bleibt der Vermieter erhalten.

Rechtlich zählt der Tag, an dem der neue Eigentümer im Grundbuch eingetragen wurde. Hast du beim Eigentum den Übergang von Nutzen und Lasten erfasst und folgte die Eintragung erst nach dem Ende des Zeitraums, trage sie als **Eigentumsübergang am** ein; Vermetris fragt dann nach dem zuständigen Vermieter.

#### Vorschlag für die neue Vorauszahlung

Die Betriebskostenabrechnung schlägt eine neue monatliche Vorauszahlung vor (§ 560 Abs. 4 BGB). Beim **Erstellen** erscheint der Vorschlag nach **Berechnung prüfen** unter dem Ergebnis, beim **Erfassen** einer vorhandenen Abrechnung unter **Anpassung der Vorauszahlung**, sobald der Kostenanteil eingetragen ist. Daneben steht die bisherige Vorauszahlung mit der Differenz.

- **Ergebnis der Abrechnung:** die Kosten des Mieters, tagesgenau auf einen Monat umgerechnet (Tage des Abrechnungsjahres ÷ 12). Eine Mietzeit von wenigen Monaten wird so auf ein Jahr hochgerechnet; bei Heizkosten, die nicht nach Gradtagszahlen umgerechnet sind, weist Vermetris auf den Einfluss der Jahreszeit hin.
- **Erwartete Änderungen laut Wirtschaftsplan** (nur beim Erstellen): Gibt es für eine Einheit einen Plan, der nach Beginn des Abrechnungszeitraums gilt, zählt je umlagefähiger Kostenart, die als WEG-Zeile abgerechnet wurde, die Differenz zwischen Plan und Abrechnung, geteilt durch 12. Ein pauschaler Zuschlag kommt nicht hinzu.
- **Erwartete Änderungen direkter Kosten**, etwa Grundsteuer oder andere Kosten außerhalb des Wirtschaftsplans:
  - Direkte Kosten, die in der Abrechnung stehen, sind im Ergebnis schon enthalten. Ändern sie sich, trägst du unter **Künftig** den neuen Anteil der Einheit im Jahr ein; leer heißt unverändert.
  - Ist für die Grundsteuer schon ein **neuerer Bescheid** erfasst, setzt Vermetris den neuen Anteil selbst ein, wenn eindeutig ist, welcher Bescheid zur Zeile gehört. Du kannst ihn überschreiben.
  - Fehlt die Grundsteuer in der Abrechnung und gibt es für die Einheit einen Bescheid, bietet Vermetris sie mit **Hinzufügen** an. Sie zählt nur, wenn du sie übernimmst; Voraussetzung ist, dass sie laut Mietvertrag umgelegt wird.
  - Mit **Weitere Kosten hinzufügen** ergänzt du andere konkret erwartete Kosten, auch beim Erfassen einer vorhandenen Abrechnung. Bleibt „Bisher“ leer, gelten sie als nicht enthalten.
  - Jede Änderung steht mit Betrag in der Begründung im Anschreiben. Die Eingaben selbst speichert Vermetris nicht; bei einer Neuberechnung trägst du sie erneut ein.
- **Beginn:** der Erste des übernächsten Monats. Das Gesetz nennt für die Vorauszahlung keine Frist; die Anpassung wirkt aber nur für die Zukunft, und das Schreiben muss vorher zugegangen sein. Beginnt an diesem Tag schon eine andere Mietkondition, etwa eine Staffel, rückt der Vorschlag einen Monat weiter.
- Die Summe wird auf volle Euro gerundet. **In das Anschreiben übernehmen** trägt Betrag, Beginn und Begründung ein und prüft die Berechnung gleich neu; danach speicherst du wie gewohnt. Betrag und Beginn kannst du unter „Vorauszahlung im Anschreiben anpassen“ ändern, **Zurücknehmen** entfernt die Anpassung wieder.
- Beim Erfassen übernimmt **Vorschlag übernehmen** die Werte in die Fassung. Die Anpassung musst du dem Mieter in Textform erklären; das Schreiben hinterlegst du als Anschreiben.
- Ist die Abrechnung ins Mietkonto übernommen und der Zugang eingetragen, legt **Vorauszahlung übernehmen** die neue Mietkondition an.
- **Kein Vorschlag** erscheint, wenn der Mietvertrag vor dem Beginn endet, wenn es schon eine neuere Abrechnung gibt oder die erfasste Abrechnung nur Betriebs- oder nur Heizkosten umfasst. Entspricht der Vorschlag der bisherigen Vorauszahlung, ist keine Anpassung nötig.

#### Steuer

Ist in einer Jahresabrechnung eine **Entnahme für Erhaltung** aus der Rücklage eingetragen, zeigt die Steueraufstellung des Jahres einen Hinweis. Solche Ausgaben können im Jahr der Verausgabung durch die WEG als Werbungskosten abziehbar sein, die Zuführungen sind es nicht. Vermetris bucht sie nicht selbst; die Bewertung trifft die Steuerberatung.

#### Tilgung über Mahnvorgang

Verknüpfe die Nachforderung aus dem Mietkonto mit der Hauptforderung im Mahnvorgang und buche die Titelzahlung im Mietkonto. Unter **Ausgleiche** zeigt die Abrechnung den getilgten Betrag je Mahnvorgang und das Datum der jüngsten Zahlung. Der Link öffnet den Vorgang. **Ausgleich erfassen** schlägt bei einer Nachforderung den noch offenen Rest vor. Wird die Titelbuchung rückgängig gemacht, verschwindet ihr Anteil aus der Anzeige und ist wieder offen.

### Historische Daten nachpflegen – Reihenfolge egal

Beim Nachpflegen historischer Zeiträume spielt die Erfassungsreihenfolge von Mietzahlungen und Betriebskostenabrechnungen **keine Rolle mehr**: Abgelöst werden nur Vorauszahlungen, die bis zum Zugang der Abrechnung tatsächlich nicht gezahlt waren. Eine Zahlung mit Zahlungsdatum vor dem Zugang ist eine echte Vorauszahlung – egal, ob sie vor oder nach der Übernahme der Abrechnung erfasst wird. Sie lässt sich jederzeit per **„Mietmonat ändern“** im Mietkonto (Abschnitt **Mietkonto** der Vertragsansicht) bzw. im Bankdialog in ihren Monat legen; Kaltmiete und Nebenkosten landen gemeinsam in diesem Monat. Ein Rest, der in den Monat nicht hineinpasst, bleibt unzuordnet und wird als Guthaben angezeigt – **„Mietmonat ändern“ setzt also auch einen früher (z. B. vor 12/2026 automatisch verteilten) Überschuss wieder auf Guthaben** und ist damit die gezielte Korrektur für Altbestände.

Wird eine Zahlung mit Datum nach dem Zugang der Abrechnung einem Monat zugeordnet, dessen NK-Vorauszahlung bereits abgelöst ist, weist Vermetris mit einem Hinweis darauf hin („… ist durch die Betriebskostenabrechnung … abgelöst“); der Betrag wird nicht still in andere Monate umgeleitet.

**Mieten ohne Bankumsatz nachbuchen (09.12.2026).** Unter **Mieten** den Monat der Miete wählen, beim Vertrag als Datum das tatsächliche Zahlungsdatum und als Zuordnung **„Offene Beträge des <Monat>“** wählen. Liegt das Zahlungsdatum vor dem Zugang der Abrechnung, schlägt Vermetris den vollen Betrag aus Kaltmiete und Vorauszahlung vor und ordnet beides dem Monat zu, auch wenn die Vorauszahlung schon durch die Abrechnung abgelöst ist. Ein Hinweis im Formular nennt den Zugang. Liegt das Zahlungsdatum danach, gehört der NK-Anteil zur Nachzahlung: Er bleibt zunächst Guthaben und wird an der Abrechnung über **„Ausgleich erfassen“** mit **„Vorhandene Zahlung verwenden“** zugeordnet.

**Saldo danach prüfen.** Werden Vorauszahlungen erst **nach** der Übernahme zugeordnet, prüft Vermetris, ob der Saldo der Abrechnung noch stimmt:

- Bei einer **in Vermetris erstellten** Abrechnung ist der Saldo veraltet. An der Abrechnung, im Mietkonto und in der Startseiten-Kachel **Hinweise** erscheint „Betriebskostenabrechnung 2025: Seit der Übernahme wurden Vorauszahlungen von x € nachträglich zugeordnet – Saldo veraltet …“. Klicken Sie auf **„Neu berechnen“** und übernehmen Sie die neue Fassung.
- Bei einer **erfassten** Abrechnung stammt der Saldo aus dem Dokument. Der Hinweis erscheint nur, wenn im Mietkonto inzwischen mehr Vorauszahlungen gebucht sind, als die Fassung anrechnet – typischerweise, weil beim Erfassen der Vorschlag aus dem noch leeren Mietkonto übernommen wurde. Ein Klick auf **„Korrigieren“** öffnet eine neue Fassung mit dem Betrag aus dem Mietkonto und vorbelegtem Grund. Prüfen Sie den Betrag gegen das Dokument und speichern Sie; Vermetris übernimmt die neue Fassung dabei gleich ins Mietkonto. Nur bei einer Abrechnung über einen Teil der Kosten öffnet sich noch der Übernahmedialog zur Auswahl. Rechnet das Dokument die Vorauszahlungen schon richtig an, erscheint kein Hinweis.

Danach sind die verbleibenden offenen Vorauszahlungen wieder korrekt abgelöst. Empfehlung trotzdem: Beim Nachpflegen zuerst die Zahlungen und dann die Abrechnungen erfassen – dann entfällt der Zwischenschritt.

### Mehrere Mieter und Kautionsanteile je Vertrag

Ein Mietvertrag kann mehrere **Parteien** haben, z. B. ein Ehepaar oder eine WG.

- Beim Anlegen unter **Verträge → Mietvertrag anlegen** lassen sich mehrere Mieter zur Liste hinzufügen (bestehend oder neu); die Reihenfolge der Liste ist die Reihenfolge im Vertrag und lässt sich über die Pfeile ändern.
- In der **Vertragsansicht** steht der Abschnitt **Mieter**: alle Parteien mit Reihenfolge, Eintritt und Austritt sowie Beleg oder Notiz je Ereignis.
- Über **Mieter tritt ein**, **Austritt erfassen** und **Korrigieren** ändern Sie die Parteien im laufenden Vertrag. Vertrag, Mietkonto und Konditionen laufen weiter. Beim Eintritt über **Mieter tritt ein** können Sie wahlweise einen bestehenden Mieter auswählen oder direkt einen **neuen Mieter** mit Vor- und Nachname (optional Kontakt) anlegen.
- Über **Mieterdaten bearbeiten** je Partei ändern Sie Vorname, Nachname und Kontakt eines Mieters (z. B. bei Tippfehlern oder Namensänderung) direkt in der Vertragsansicht; Vor- und Nachname sind Pflicht. Die Änderung wirkt sich überall aus, auch in künftig neu erzeugten Schreiben für frühere Zeiträume; bereits abgelegte Dokumente bleiben unverändert. Ist der Mieter Partei in weiteren Verträgen, nennt der Dialog diese („auch in Vertrag …“). Namensänderungen werden als Sicherheitsereignis im Audit-Protokoll vermerkt (alter und neuer Name).
- Ohne Beleg ist zu jedem Ein- oder Austritt eine **Notiz mit mindestens 5 Zeichen** erforderlich.
- Überall, wo ein Mietername steht, zeigt Vermetris die am jeweiligen Tag beteiligten Parteien in Reihenfolge mit vollen Namen, z. B. „Anna Muster / Ben Beispiel“. Bei historischen Ansichten mit Stichtag gelten die Parteien an diesem Tag.

**Kautionsanteile.** Die Kaution kann je Vertrag in mehrere Anteile aufgeteilt werden, z. B. einer je Partei oder „gemeinsam“.

- In der **Vertragsansicht** im Abschnitt **Kaution** sehen Sie bei mehreren Anteilen die Liste mit Betrag, Partei bzw. „gemeinsam“, Zahler, Rückzahlung an, Abtretung (Datum und Beleg), Anlage sowie Einzahlungen und Bestand je Anteil.
- Über **Kautionsanteil anlegen**, **Ändern** und **Auflösen** verwalten Sie die Anteile. Eine Übernahme durch eine andere Partei (Wechsel der Partei) ist eine ausdrückliche Änderung – ohne Beleg nur mit Notiz (mindestens 5 Zeichen), ohne Geldbewegung.
- Buchungen (Einzahlung, Zinsen, Einbehalt, Rückzahlung) ordnen Sie bei mehreren Anteilen jeweils einem Anteil zu.
- Rückzahlungs- und Verrechnungsvorschläge (z. B. an ein abtretendes Jobcenter, bei Vertragsende anteilig nach Anteilshöhe) werden nur angezeigt und nie automatisch gebucht.
- Der Hinweis zur Höchstgrenze (§ 551 Abs. 1 BGB: Summe der Anteile über drei Nettokaltmieten) erscheint als Warnung, sperrt aber nicht.
- Bei der **Bankzuordnung** der Ziele „Kaution“ und „Kautionsrückzahlung“ sowie bei der manuellen Zahlungserfassung mit Art „Kaution“ wählen Sie den Anteil – Pflicht, wenn der Vertrag mehrere Anteile hat, sonst wird automatisch der einzige Anteil verwendet.

**Abgleich und Ablage.**

- Der **Bankvorschlag** vergleicht die Gegenseite mit den Nachnamen **aller Vertragsparteien**, deren Zeitraum das Buchungsfenster berührt (auch kürzlich ausgetretene Parteien); es gibt einen Vorschlag je Vertrag, nicht je Partei.
- Der **Dokumentordner** eines Vertrags im Ablageverzeichnis heißt nur noch `<Vertrags-ID>-<Einheitsbezeichnung>` – ohne Personennamen. Bereits abgelegte Dokumente behalten ihren Pfad.

### Wohnungsgeberbestätigung für die Anmeldung

Wer eine Wohnung bezieht, muss sich innerhalb von zwei Wochen nach dem Einzug anmelden und braucht dafür eine Bestätigung des Wohnungsgebers (§§ 17 und 19 Bundesmeldegesetz). In der **Vertragsansicht** erstellst du sie im Abschnitt **Mieter** über **Wohnungsgeberbestätigung**. Der Knopf erscheint, wenn der Vertrag eine Wohnung umfasst.

1. **Einzug prüfen:** Vorgeschlagen wird der Vertragsbeginn. Maßgeblich ist der Tag, an dem der Mieter tatsächlich einzieht. Ist jemand später in den Vertrag eingetreten, wählst du unter **Bestätigung für**, um welchen Einzug es geht; jeder Einzugstag braucht eine eigene Bestätigung.
2. **Personen ergänzen:** Die Mieter stehen schon da. Trage auch mitziehende Kinder und Partner ohne Mietvertrag ein, eine Person je Zeile. Vermetris speichert diese Namen nicht.
3. **Anschrift prüfen:** Die Meldebehörde braucht die genaue Hausnummer. Vorbelegt ist die **abweichende Adresse** der Einheit, sonst die Adresse des Objekts. **Lage im Haus** übernimmt die Nummer im Haus, nie deine interne Bezeichnung der Einheit.
4. **Wohnungsgeber prüfen:** Vorgeschlagen werden die Eigentümer der Wohnung am Einzugstag. Die Anschrift stammt aus der letzten Betriebskostenabrechnung desselben Vermieters, sonst aus dem Kontaktfeld des Eigentümers, sofern dort Postleitzahl und Ort stehen. Ist der Wohnungsgeber nicht der Eigentümer, muss dessen Name auf die Bestätigung. Bei einer **angemieteten** Wohnung ist das vorbelegt: Wohnungsgeber bist du als Hauptmieter, als Eigentümer steht der Hauptvermieter.
5. **PDF herunterladen**, ausdrucken und nach dem Einzug mit Ort und Datum unterschreiben. Der Mieter legt die Bestätigung bei der Anmeldung vor.

Vermetris speichert die Bestätigung nicht. Die unterschriebene Fassung kannst du unter **Dokumente** mit der Kategorie „Wohnungsgeberbestätigung“ ablegen. Wer den Einzug nicht, falsch oder zu spät bestätigt, riskiert ein Bußgeld bis 1.000 € (§ 54 Bundesmeldegesetz). Für einen Auszug ist keine Bestätigung nötig.

### Übergabeprotokoll zum Ein- und Auszug

Ein Übergabeprotokoll ist nicht vorgeschrieben, aber der einfachste Beleg dafür, in welchem Zustand die Wohnung übergeben wurde. Vermetris bereitet es vor und bewahrt das Ergebnis auf; ausgefüllt und unterschrieben wird vor Ort auf Papier. Öffne am Mietvertrag den Reiter **Übergabe**.

1. **Vorbereiten:** **Einzug vorbereiten** oder **Auszug vorbereiten** legt einen Entwurf an. Räume, Schlüssel und Zähler sind vorgeschlagen: beim Auszug aus dem Einzugsprotokoll, sonst aus dem letzten Protokoll der Einheit, dem Grundriss oder der Zimmerzahl. Zähler kommen aus der Liste an der Einheit, wenn dort welche hinterlegt sind. Gehören mehrere Einheiten zum Vertrag, etwa ein Stellplatz, hat jede ihre eigenen Zeilen. Ergänze, was fehlt, zum Beispiel Balkon oder Keller, und **Speichern**.
2. **Ausdrucken:** **Zum Ausdrucken (PDF)** enthält leere Felder, Stichworte je Raum Schreiblinien für Feststellungen und eine Unterschriftszeile für jeden Mieter, den Vermieter und einen Zeugen. Beim Auszug steht bei Räumen und Schlüsseln, was laut Einzugsprotokoll festgehalten wurde; fehlt dort etwas, steht „keine Angabe“. Zählerstände vom Einzug stehen dort nicht; sie bleiben im Einzugsprotokoll. Ob die Begehung gemeinsam stattfand, kreuzt ihr vor Ort an. Ein Feld für abweichende Ansichten und ein Wort zur Kaution gibt es bewusst nicht; seid ihr euch bei einem Punkt nicht einig, ergänzt ihr das von Hand, und du überträgst es beim Nachtragen.
3. **Nachtragen:** Nach dem Termin überträgst du die Angaben mit **Bearbeiten und nachtragen**. Halte fest, was zu sehen war, möglichst mit Ort und Größe. Jeder Raum braucht eine Angabe, notfalls „nicht besichtigt“. Nennt das Einzugsprotokoll einen Schaden, gibst du beim Auszug an, ob er unverändert, verschlimmert oder beseitigt ist. Fotos ordnest du einem Raum zu, das unterschriebene Protokoll lädst du als Scan hoch. Beides liegt auch unter **Unterlagen**.
4. **Abschließen:** **Speichern und abschließen** sperrt das Protokoll. Was noch fehlt, nennt Vermetris vorher. Später lassen sich nur noch Fotos und **Nachträge** mit Datum anfügen. Löschen geht dann nur mit Begründung und steht im Änderungsprotokoll.

**Mit Angaben (PDF)** zeigt die erfassten Angaben. Maßgeblich bleibt das unterschriebene Original. Wird die Unterschrift verweigert oder erscheint eine Seite nicht, wählst du das bei **Unterschriften** aus und nennst Zeugen oder den Grund.

**Vertretung und Zeugen:** Macht jemand anderes die Übergabe, trage den Namen unter **In Vertretung des Vermieters** ein oder lass ihn vor Ort von Hand ergänzen. Die Unterschrift gilt dann für den Vermieter; deshalb gehört eine schriftliche Vollmacht dazu, und die Person sollte wissen, dass sie weder „ohne Mängel“ noch eine Zusage zur Kaution aufschreibt. Auch ein Mieter kann sich vertreten lassen. Ein **Zeuge** ist freiwillig, hilft aber, wenn Streit droht oder eine Seite fehlt. Geeignet ist, wer weder Mieter noch Vermieter ist, denn eine Partei kann im Prozess nicht Zeuge sein. Wer den Vermieter nur vertritt, kann es in der Regel.

**Rückgabetag und Begehung:** Der **Rückgabetag** ist der Tag, an dem du die Wohnung mit den Schlüsseln zurückbekommst. Ab ihm laufen die sechs Monate, in denen du Schäden geltend machen kannst (§ 548 BGB). Fehlt ein Schlüssel, steht das in der Schlüsseltabelle. Die **Begehung** trägst du nur ein, wenn sie an einem anderen Tag stattfand oder du den Termin vorher festhalten willst.

**Schreib jeden sichtbaren Schaden auf.** Beim Auszug stehen im Protokoll Vorbehalte für weitere Ansprüche. Sie helfen vor allem bei Schäden, die niemand sehen konnte. Was erkennbar war und im unterschriebenen Protokoll fehlt, ist oft verloren (LG Essen, Urteil vom 12.12.2024, 10 S 147/23).

**Noch zu klären und Vereinbarungen:** Unter **Noch zu klären** stehen Fragen, Prüfungen oder Kostenvoranschläge, ohne dass jemand etwas verspricht. Unter **Vereinbarungen** gehört nur, was beide Seiten verbindlich wollen und im Ausdruck eigens unterschreiben. Sei dort sparsam: Regelt ein Protokoll Arbeiten oder Zahlungen, versteht ein Gericht es eher als abschließende Einigung.

**Rückgabe noch nicht erfolgt:** Bekommst du die Schlüssel beim Termin nicht, kreuzt du das im Ausdruck an. In Vermetris bleibt das Protokoll dann ein Entwurf; den Scan hinterlegst du trotzdem. Erst mit dem Rückgabetag lässt es sich abschließen, und erst dann beginnt die Erinnerung an die sechs Monate. Notiere auch, wie du die Schlüssel bekommen hast: Die Frist kann schon laufen, wenn sie in deinem Briefkasten liegen, auch vor dem Vertragsende (BGH, Urteil vom 29.01.2025, XII ZR 96/23).

**Neue Anschrift:** Kein Gesetz verpflichtet den Mieter ausdrücklich dazu, sie zu nennen, und Gerichte urteilen verschieden. Frag trotzdem immer danach. Bekommst du keine Antwort, hilft eine Anfrage beim Einwohnermeldeamt. Warte damit nicht, denn die Betriebskostenabrechnung muss rechtzeitig ankommen.

**Schwere Schäden oder Müll beim Auszug:**

1. **Schlüssel zurücknehmen.** Lehnst du die Rücknahme wegen Schäden oder Schmutz ab, gerätst du selbst in Verzug. Anders kann es sein, wenn die Wohnung noch in erheblichem Umfang mit Sachen des Mieters gefüllt ist: Dann halte fest, dass sie nicht geräumt ist, und verlange die Räumung mit Frist. Hol dir dafür Rat.
2. **Beweise sichern.** Fotos mit Überblick und Detail, Ort und Größe ins Protokoll, möglichst ein Zeuge. Bei gefährlichen oder strittigen Schäden hilft ein Sachverständiger.
3. **Nichts zusagen.** Verzichte nicht auf Ansprüche und gib die Kaution nicht vor Ort zurück. Auch eine Kostenzusage des Mieters vor Ort ist unsicher, weil er sie unter Umständen widerrufen kann.
4. **Kosten beziffern.** Für beschädigte Sachen wie eine zerstörte Tür kannst du ohne Frist Schadensersatz verlangen, auch nach Kostenvoranschlag. Bei älteren Teilen gibt es in der Regel nur den Zeitwert. Für Schönheitsreparaturen und andere Leistungen, die der Mieter schuldet, setzt du erst eine Frist.
5. **Zurückgelassene Sachen.** Offensichtlichen Müll darfst du nach Fotos entsorgen und die Kosten verlangen. Alles, was Wert haben könnte, listest du auf, verwahrst es und setzt schriftlich eine Frist zur Abholung.
6. **Frist beachten.** Mache die Ansprüche schriftlich geltend und verrechne sie mit der Kaution. Reicht das nicht, müssen Klage oder Mahnbescheid vor Ablauf der sechs Monate beantragt sein; ein Brief allein hält die Frist nicht an.

Diese Hinweise ersetzen keine Rechtsberatung.

**Altes Einzugsprotokoll nachtragen:** Gibt es schon ein unterschriebenes Protokoll, wähle im Reiter **Übergabe** **Altes Einzugsprotokoll nachtragen**. Lade den Scan hoch, prüfe den Tag der Schlüsselübergabe, wähle bei **Unterschriften**, wer unterschrieben hat, und schließe das Protokoll ab. Übertrage dabei, was beim Auszug daneben stehen soll: Zustand der Räume und Zahl der Schlüssel. Zählerstände trägst du für die Unterlagen ein. Vermetris liest den Scan nicht aus. Räume ohne Eintrag gelten als „im alten Protokoll nicht erwähnt“. Der Scan allein genügt zum Abschließen, dann fehlt beim Auszug aber der Vergleich. Hast du den Auszug schon vorbereitet, nennt ein Hinweis, was dort aus dem Einzugsprotokoll fehlt.

**Zähler je Einheit:** Auf der Seite der Einheit (Reiter **Überblick**) hinterlegst du unter **Zähler**, welche es gibt: Bezeichnung, Nummer, Ort und Maßeinheit, auch ohne Nummer und auch Heizkostenverteiler je Raum. Jedes neue Protokoll beginnt mit dieser Liste. Eine leere Liste heißt, dass die Einheit keine eigenen Zähler hat. Solange nichts hinterlegt ist, schlägt Vermetris die Zähler aus dem letzten Protokoll vor, sonst bei einer Wohnung Strom, Kaltwasser, Warmwasser und Heizung. Stehen im letzten Protokoll weitere Zähler, übernimmst du sie im Dialog mit **Aus dem letzten Protokoll ergänzen**. Stimmt beim Termin eine Nummer nicht mehr, trägst du im Protokoll die neue ein; beim Abschließen übernimmt Vermetris sie in die Liste. Ältere Protokolle bleiben unverändert. Hat ein Stromzähler zwei Zählwerke, lege je eine Zeile an, zum Beispiel „Strom HT“ und „Strom NT“. Bei der Heizung trägst du als Maßeinheit kWh für einen Wärmemengenzähler ein und „Einheiten“ für einen Heizkostenverteiler.

Gut zu wissen:

- Das Protokoll beschreibt nur den Zustand. Ein Feld „mängelfrei“ oder eine Zusage zur Kaution gibt es bewusst nicht, weil beides als Verzicht auf Ansprüche verstanden werden kann.
- **Wände je Raum:** Halte beim Einzug fest, ob sie frisch gestrichen, gebraucht oder renovierungsbedürftig sind. Davon kann abhängen, ob der Mieter Schönheitsreparaturen schuldet.
- **Sechs Monate nach der Rückgabe** verjähren Ersatzansprüche wegen Schäden (§ 548 BGB). Die Frist beginnt mit der Rückgabe der Wohnung, auch wenn der Vertrag erst später endet. Vermetris zeigt das Datum am Auszug und erinnert in den letzten 60 Tagen auf der **Übersicht**. Sind keine Ansprüche offen, hakst du die Erinnerung ab.
- Die **neue Anschrift** des Mieters, Zählerstände und offene Punkte stehen nur im Protokoll. Vermetris übernimmt sie nicht in andere Bereiche.
- Hinweise auf der Seite und die **interne Notiz** stehen nie im PDF. Sie ersetzen keine Rechtsberatung.

### Digitaler Grundriss einer Einheit

Auf der Einheitsseite steht der Bereich **Digitaler Grundriss**. Vermetris liest dort einen Grundriss im eigenen Format `vermetris-grundriss` (JSON) ein, prüft ihn und berechnet die Wohnfläche je Raum nach der Wohnflächenverordnung (WoFlV). Vermetris bindet selbst kein KI-Werkzeug ein und sendet nichts nach außen. Den Plan wandeln Sie mit einem Werkzeug Ihrer Wahl um:

1. Schriftfeld des Plans (Adresse, Bauherr, Namen, Unterschriften) abschneiden oder schwärzen.
2. **Grundriss importieren** → **Prompt kopieren**. Der Prompt beschreibt das Format und enthält die bekannten Angaben aus den Stammdaten (Wohnfläche, Zimmer und, falls vorhanden, die Räume der letzten Fassung) als Kontrolle. **Format herunterladen** liefert zusätzlich das JSON Schema.
3. Plan und Prompt in das Werkzeug geben, die Antwort ins Feld **Grundriss (JSON)** einfügen oder als Datei wählen. Die ganze Antwort darf eingefügt werden; Vermetris nimmt den JSON-Block heraus.
4. **Prüfen**: Fehler (z. B. doppelte IDs, Tür länger als die Wand, überlappende Räume) verhindern das Speichern, Warnungen (z. B. Raumfläche weicht von der Fläche laut Plan ab, Abweichung zur Fläche in den Stammdaten) nicht. **Meldungen für das Werkzeug kopieren** gibt die Punkte zur Korrektur an das Werkzeug zurück.
5. **Gültig ab** und eine neutrale Bezeichnung wählen und **Speichern**. Ein Umbau wird als weitere Fassung mit eigenem Datum erfasst; der alte Stand bleibt erhalten.

**Von Hand erfassen** geht ohne KI-Werkzeug: Sie tragen die Räume wie in einer klassischen Wohnflächenberechnung ein, je Zeile Länge × Breite in Metern oder direkt eine Fläche. Zeilen lassen sich als **Abzug** markieren (z. B. Schornstein, Vorsprung) und bekommen eine lichte Höhe (ab 2 m, 1 bis 2 m, unter 1 m). Zur Kontrolle können Sie je Raum und für die Wohnung die Fläche laut Unterlagen angeben; Vermetris warnt bei mehr als 3 % Abweichung. Solche Räume haben noch keine Lage im Plan. **Räume bearbeiten** öffnet eine von Hand erfasste Fassung wieder; nach einer Änderung steht sie wieder auf Entwurf.

Die Tabelle zeigt je Raum Grundfläche, Fläche laut Plan, den Abzug für Flächen unter 2 m Höhe, den Faktor und die angerechnete Wohnfläche. Flächen mit 1 bis 2 m lichter Höhe zählen zur Hälfte, unter 1 m gar nicht; Schornsteine, Pfeiler und Schächte über 0,1 m² und Treppenlöcher werden abgezogen. Keller, Dachboden, Garage und Abstellräume außerhalb der Wohnung erscheinen als Nutzfläche. Für **Balkon, Loggia, Terrasse** wählen Sie, ob sie **zu einem Viertel** (Regelfall der WoFlV) oder **zur Hälfte** (Obergrenze, z. B. bei besonders guter Lage oder älteren Berechnungen) angerechnet werden; die Wahl gilt für die ganze Fassung und lässt sich jederzeit ändern. Ein abweichender Faktor für einen einzelnen Raum steht mit Begründung im Grundriss (`anrechnung`).

Hat ein Raum eine Lage im Plan (importierter Grundriss), zeigt Vermetris die **Zeichnung**: Wände (tragende und Außenwände dunkel), Türen mit Schwenkbereich, Fenster, Dachschrägen gestrichelt, je Raum Name und angerechnete Fläche, dazu ein Maßstab von 1 m. Räume, die nur mit Maßen erfasst sind, erscheinen nur in der Tabelle. Im Objektbericht für die Bank steht bei jeder Einheit die Zeichnung der heute gültigen Fassung, sobald sie als geprüft markiert ist, neben dem Foto; Entwürfe kommen nicht in den Bericht. Ohne geprüfte Zeichnung bleibt es beim hochgeladenen Grundriss.

Die berechnete Fläche ist kein Aufmaß. Die Fläche in den Stammdaten ändert sich nie von selbst; sie gilt für Umlagen, Steuer und Darlehensaufteilung. Ist die heute gültige Fassung als geprüft markiert und weicht sie um mehr als 1 % (mindestens 0,5 m²) ab, fragt Vermetris nach: **Fläche übernehmen …** schreibt die berechnete Wohnfläche nach einer Rückfrage in die Einheit, **Bisherige Fläche behalten** lässt sie, wie sie ist, und blendet die Frage aus. Beides wird protokolliert. Die Fläche der Einheit gilt ohne Datum; eine Übernahme wirkt deshalb auch auf Auswertungen früherer Zeiträume. Ändert sich der Grundriss oder der Faktor für Balkone, stellt Vermetris die Frage erneut. Weicht die berechnete Wohnfläche um mehr als 10 % ab, weist Vermetris darauf hin, dass für Mieterhöhung und Betriebskosten die tatsächliche Wohnfläche maßgeblich ist.

**Grundriss bearbeiten:** Hat ein Plan Lücken, etwa fehlende Wände, oder hat das Werkzeug einen Raum falsch erkannt, korrigieren Sie die Fassung im Editor (Knopf **Grundriss bearbeiten** an der Fassung). Mit **Auswählen** klicken Sie Räume, Wände und Öffnungen an; Ecken und Wandenden lassen sich ziehen, auf einer Kantenmitte ziehen fügt eine Ecke ein. Rechts stehen die Eigenschaften zum genauen Eintippen (Koordinaten in Metern, Länge, Stärke, Breite). **Wand zeichnen** ergänzt fehlende Wände, **Raum zeichnen** einen fehlenden Raum (Ecken nach lichten Maßen), **Tür oder Fenster setzen** eine Öffnung durch Klick auf die Wand. Am Raum gibt es **Raum teilen** (zwei Punkte am Rand, wahlweise mit Trennwand, die beiden Teilen die halbe Stärke abzieht), **Mit Nachbarraum zusammenfassen** (die Fläche unter der Wand dazwischen kommt hinzu, die Wand entfällt) und **Raum entfernen**, etwa für einen Vorraum oder ein Treppenhaus, das nicht zur Wohnung gehört. Eine abweichende Anrechnung je Raum ist mit Begründung möglich. Endpunkte und Ecken werden beim Zeichnen gefangen, sonst gilt ein Raster von 5 cm; mit gedrückter Alt-Taste wird nicht gefangen. Jede Änderung prüft Vermetris sofort wie einen Import und zeigt Wohnfläche, Fehler und Warnungen; ein Klick auf eine Meldung wählt das betroffene Element. **Rückgängig** und **Wiederholen** (Strg+Z, Strg+Y) gelten für alle Schritte. **Speichern** ändert die Fassung und setzt sie wieder auf Entwurf; **Als neue Fassung …** legt die Änderung mit eigenem Datum an und lässt die bisherige Fassung unverändert, etwa nach einem Umbau.

**Fassungen vergleichen:** Gibt es mehrere Fassungen, etwa vor und nach einem Umbau, zeigt **Mit anderer Fassung vergleichen** die Unterschiede. Vorgeschlagen wird die Fassung unmittelbar davor; verglichen wird immer die frühere mit der späteren. Oben stehen Wohnfläche, Nutzfläche und Zimmer vorher und nachher mit der Differenz. Die Zeichnung zeigt die spätere Fassung mit markierten Änderungen: neue Wände, Räume, Türen und Fenster grün, geänderte orange, entfallene Wände und Räume rot gestrichelt in ihrer früheren Lage. Die Tabelle nennt je neuem, entfallenem oder geändertem Raum die angerechnete Fläche vorher und nachher und was sich geändert hat (Name, Nutzung, Grundfläche, Faktor, Abzug für Dachschrägen). Darunter stehen neue, entfallene und geänderte Wände, Türen und Fenster. Räume, Wände und Öffnungen werden über ihre Kennung zugeordnet; wurde ein Plan neu umgewandelt und haben sich die Kennungen geändert, findet Vermetris Räume über den Namen und Wände über die gleiche Lage. Lässt sich gar kein Raum zuordnen, vergleicht Vermetris nur die Summen.

**Maßnahmen je Raum:** Eine Maßnahme an einer Einheit (Kosten → Instandhaltung) lässt sich einzelnen Räumen des Grundrisses zuordnen. In der Maßnahme haken Sie unter **Räume** die betroffenen Räume an; vorgeschlagen wird die Fassung, die am Meldedatum galt. Am Grundriss der Einheit zeigt **Maßnahmen je Raum**, welche Maßnahmen welche Räume betreffen; der Titel führt zur Maßnahme. Rechnungen hängen an der Maßnahme und erben so den Raum. Räume mit zugeordneten Maßnahmen bleiben in ihrer Fassung erhalten, und eine solche Fassung lässt sich nicht löschen: Ein Umbau wird als neue Fassung erfasst, die alte Zuordnung bleibt lesbar.

**Mengen für Renovierungen:** Unter dem Grundriss lassen sich je Raum grobe Mengen aufklappen: Bodenfläche (ohne Faktoren, abzüglich Aussparungen), Wandfläche (Umfang × Raumhöhe ohne Türen und Fenster), Deckenfläche, Sockelleisten (Umfang ohne Türbreiten) sowie Anzahl und Maße der Türen und Fenster. Fehlt im Plan die Höhe einer Öffnung, nimmt Vermetris für Fenster 1,25 m und für Türen 2,01 m an. Türen und Fenster gehören zu einem Raum, wenn sie an seinem Rand liegen. Räume, die nur mit Maßen erfasst sind, haben eine Bodenfläche, einen Umfang nur als einzelnes Rechteck und keine Öffnungen; Dachschrägen werden nicht abgezogen, sondern benannt. **Als CSV herunterladen** gibt die Tabelle für eine Tabellenkalkulation oder ein Angebot aus. In einer Maßnahme mit zugeordneten Räumen stehen die Summen für Boden, Wände, Decke und Sockelleisten direkt unter den Räumen. Alle Mengen sind grob und kein Aufmaß.

## Stellplätze auf eigenen Flurstücken

Mehrere WEG-Gebäude auf eigenen Flurstücken können sich Stellplätze auf einem separaten Flurstück teilen; dazu kann eine Tiefgarage auf einem weiteren Flurstück kommen. Die Stellplätze sind in der Regel ein Miteigentumsanteil am Flurstück mit Sondernutzungsrecht.

- Jedes Flurstück bzw. jede WEG ist ein eigenes **Objekt**.
- Der Stellplatz ist eine **Einheit vom Typ Stellplatz** in dem Objekt des Stellplatz-Flurstücks (bzw. der Tiefgarage).
- Der Miteigentumsanteil am Flurstück (z. B. 1/40) steht in den Feldern **Anteil am Objekt (MEA bzw. Miteigentumsanteil)** der Einheit.
- Die Stellplatznummer laut Sondernutzungsrecht steht in der **Bezeichnung** der Einheit.

**Erwerb** und **Mietvertrag** dürfen Einheiten aus mehreren Objekten umfassen, also z. B. die Wohnung und den zugehörigen Stellplatz aus dem Stellplatz-Objekt. Beziehen sich **Grundsteuer oder Hausgeld** auf eine einzelne Einheit, wählen Sie diese Einheit bei der Erfassung aus. Objektkosten verteilt die Steueraufstellung nach dem gewählten Schlüssel auf die Einheiten des Objekts.

Kosten des Stellplatz-Flurstücks (z. B. Rechnungen der Gemeinschaft der Miteigentümer) erfassen Sie nur mit Ihrem eigenen Anteil. Vermetris kennt nur Ihre Einheiten in diesem Objekt und ordnet Kosten ohne Einheitsbezug vollständig ihnen zu.

## Bewirtschaftung

- Unter **Ausgaben** Rechnungen mit Kategorie, Datum, Zahlungsdatum und ggf. Leistungszeitraum erfassen. Unbezahlte Rechnungen nicht als tatsächlichen Abfluss behandeln. Hat der Lieferant **Skonto** gewährt, tragen Sie optional das Skonto ein (Einheit % oder € wählbar direkt am Feld, Standard Prozent; gespeichert wird der Betrag): Vermetris kürzt die Positionen centgenau, sodass die Summe der Kürzungen exakt dem Skonto entspricht. Gespeichert werden der Rechnungsbetrag je Position und der tatsächlich gezahlte Zahlbetrag; Nebenkosten, Steuer und Berichte rechnen weiter mit dem Zahlbetrag. Während Sie das Formular ausfüllen, schlägt Vermetris unter **Passende Bankumsätze** bereits importierte, noch offene Ausgänge vor (Buchungstag im Fenster von 7 Tagen vor bis 120 Tagen nach dem Rechnungsdatum; dieselben Regeln wie im Bankabgleich: Betrag, Lieferant in der Gegenseite, Rechnungsnummer im Verwendungszweck). Wenn Sie einen Umsatz wählen, wird die Ausgabe beim Speichern in einem Schritt diesem Umsatz zugeordnet und „bezahlt am“ auf den Buchungstag gesetzt. Ist der Umsatz größer als der Zahlbetrag, erfolgt eine Teilzuordnung; bei passendem Lieferant/Rechnungsnummer und höchstens 5 % Differenz bietet der Dialog an, die Differenz als Skonto zu übernehmen.
- **Ausgaben finden:** Die Liste zeigt 50 Ausgaben je Seite. Das Suchfeld durchsucht alle Seiten nach Lieferant, Beschreibung, Rechnungsnummer, Kategorie und Betrag.
- **Einheit oder ganzes Objekt:** Bei Ausgaben, wiederkehrenden Kosten, Maßnahmen, Bewertungen und neuen Ausgaben aus dem Bankabgleich legen Sie fest, ob der Eintrag für eine Einheit oder für das ganze Objekt gilt. Hat das Objekt nur eine Einheit, ist sie vorbelegt; bei Bewertungen gilt dann das ganze Objekt. Bei Häusern mit Eigentumswohnungen (Miteigentumsanteile erfasst oder Einheiten aus verschiedenen Erwerben) gibt es keine Vorgabe, damit die Rechnung einer Wohnung nicht versehentlich für das ganze Haus zählt. Bei anderen Häusern mit mehreren Einheiten ist das ganze Objekt vorbelegt.
- **Vorhandene Ausgaben einer Einheit zuordnen:** Wählen Sie unter **Ausgaben** das Objekt und den Filter **nur ohne Einheit**. Markieren Sie die Ausgaben, die nur eine Einheit betreffen, wählen Sie die Einheit und bestätigen Sie mit **Ausgaben zuordnen**. Betrag, Kategorie, Zahlung, Bankzuordnung und Beleg bleiben unverändert. Gemeinsame Kosten des Hauses bleiben ohne Einheit. Teilausgaben einer Ausgabengruppe, Ausgaben eines Grundsteuerbescheids und Belastungen am Darlehenskonto ändern Sie an ihrem jeweiligen Beleg.
- **Ausgaben → Instandhaltung** (Reiter neben Ausgaben), **Rücklagen** und die Objektübersichten für Maßnahmen, geplante bzw. tatsächlich erfasste Kosten nutzen.
- **Dokumente** am jeweiligen Objekt, Vertrag oder der Einheit hochladen. Wo ein Dialog einen Beleg verlangt, lässt sich die Datei auch dort gleich hochladen; sie landet am passenden Vertrag, Objekt, Erwerb oder an der Einheit. Kategorie, Datum und Beschreibung lassen sich über **Bearbeiten** ändern; eine Freigabe für Eigentümer endet dabei. Die Ablage enthält auch einen Papierkorb, der im Backup gesichert wird.
- Unter **Finanzierung** Darlehen und verfügbare Konditionen pflegen. Planwerte und echte Ist-Raten nicht verwechseln. Das Panel **Beleihung** zeigt zuerst die Einheiten; mit **Objekt** wechseln Sie zur Sicht je Objekt. Ein Klick auf eine Spaltenüberschrift sortiert die Tabelle, auch die der Darlehen. Die Einheitenansicht kennzeichnet anteilig aufgeteilte Darlehen oder Objektbewertungen mit **anteilig (Vorschlag)**. Der Objektbericht für Admins zeigt die Beleihung unter **Bewertung & Verschuldung** ebenfalls je Einheit. Objekt- und Portfoliobericht enthalten zwei Diagramme: **Ertrag und Kapitaldienst** der letzten bis zu fünf vollen Jahre (Einnahmen abzüglich nicht umlagefähiger Kosten neben Zins und Tilgung, darüber die DSCR je Jahr) und den **Verlauf der Restschuld** aller Darlehen zum Jahresende laut Plan bis zur vollständigen Tilgung, mit den Enden der Zinsbindung als Punkte und der heutigen Wertbasis (LTV) als gestrichelte Linie. Die Wertbasis wird nicht fortgeschrieben. Darlehen ohne Tilgungsplan gehen mit ihrer heutigen Restschuld ein; reicht ein importierter Tilgungsplan der Bank nicht bis zur Tilgung, bleibt danach der letzte Bankstand stehen; Darlehen ohne bekannte Restschuld fehlen im Verlauf. Jeder dieser Fälle steht als Hinweis unter dem Diagramm. Jahre ohne Einnahmen und Kapitaldienst zwischen zwei Jahren mit Werten bleiben als Lücke sichtbar.
- Bei **Eigentümer- und Steueransichten** die Methodik-Hinweise beachten: zeitgewichtete Jahresmodelle sind keine abschließende individuelle Steuerzuordnung. Unter **Je Eigentümer** auf der Übersicht zählen die Beträge einer Einheit nur bei deren Eigentümern, gemeinsame Beträge des Hauses nach dem Anteil am Objekt. Haben die Einheiten verschiedene Eigentümer und fehlen Miteigentumsanteile, bleiben gemeinsame Beträge und der steuerliche Modellwert außen vor; ein Hinweis nennt das Haus.

Mit **Ausgaben → Beleg auf Einheiten aufteilen** erfassen Sie einen gemeinsamen Bescheid für mehrere Einheiten, auch in verschiedenen Objekten. Wählen Sie die Einheiten und den Beleg. Geben Sie je Einheit einen festen Betrag oder Prozentsatz sowie die Kategorie und Umlagefähigkeit an. Maßgeblich ist der Beleg. Fläche und Miteigentumsanteile liefern auf Wunsch einen Vorschlag. Bei einer Schätzung ist eine Begründung erforderlich. Die Teilausgaben ergeben zusammen den Gesamtbetrag und werden über die Gruppe bearbeitet. Wählen Sie bei einer Abbuchung die Gruppe als Bankziel. Vermetris verteilt den Betrag centgenau. Über **Vorlagengruppe anlegen** planen Sie einen wiederkehrenden Beleg und erfassen alle Teile eines Termins gemeinsam. Eigentümer sehen im eigenen Zeitraum nur ihre Teilausgaben mit einem Gruppenhinweis. Jede Teilausgabe hat genau eine Kategorie; Hausgeld mit umlagefähigem und nicht umlagefähigem Anteil sowie Rücklage erfassen Sie deshalb weiter je Einheit über eine Vorlage. Sobald eine Abbuchung zugeordnet ist, lässt sich die Gruppe erst nach dem Storno der Bankzuordnung ändern. Keine Steuerberatung. Ergebnisse vor Abgabe steuerlich prüfen lassen.

### Grundsteuerbescheide mit Raten erfassen

1. Öffnen Sie **Ausgaben → Grundsteuer → Bescheid erfassen**. Wählen Sie das Objekt und als Kostenbezug die betroffene Einheit oder **Gesamtes Objekt**. Tragen Sie die erhebende Stelle, den Jahresbetrag und den Leistungszeitraum laut Bescheid ein. Wählen Sie für den Bankabgleich hier das zugeordnete Konto. Bei Bedarf ergänzen Sie die Bescheidreferenz oder wählen einen bereits hinterlegten Beleg.
2. Erfassen Sie je Rate die Fälligkeit und den Betrag. Ein Bescheid über 1.000,00 € kann zum Beispiel Raten von 490,00 € und 510,00 € haben. Die Raten müssen sich centgenau zum Jahresbetrag addieren. Öffnen Sie **Raten und Altbelege prüfen** und wählen Sie je Treffer ausdrücklich die vorhandene Ausgabe oder **Rate neu anlegen**. Bei einem Konflikt mit einem bereits erfassten Gesamtbeleg prüfen Sie den Altbeleg vor dem Speichern.
3. Unter **Raten ansehen** sehen Sie alle Beträge, Fälligkeiten und offenen Restbeträge. Wählen Sie den passenden importierten Umsatz und klicken Sie auf **Zahlung bestätigen**. Teilzahlungen mindern den Restbetrag. Sobald die volle Rate gedeckt ist, steht sie auf **Bezahlt**. Wenn Sie eine Zuordnung unter **Bankumsätze** stornieren, ist der entsprechende Betrag wieder offen. **Serientermine** zeigt die bisherigen Fälligkeiten und den nächsten Termin.

**Folgejahr übernehmen:** Ein Grundsteuerbescheid gilt in der Regel fort, bis die Gemeinde einen neuen Bescheid erlässt. Mit **Folgejahr übernehmen** in der Liste öffnen Sie die Erfassung mit denselben Angaben, jedoch mit Leistungszeitraum und Fälligkeiten ein Jahr später. Prüfen Sie die Werte, speichern Sie den Bescheid und ordnen Sie anschließend die neuen Bankbuchungen den Raten zu. Der Knopf erscheint nur, solange für denselben Kostenbezug noch kein späterer Bescheid erfasst ist.

Die wirtschaftliche Jahresabrechnung verwendet den Jahresbetrag im Leistungszeitraum. Für die Betriebskostenabrechnung wählen Sie **Direkte Ausgabe** als Quelle und **Grundsteuer** als Kostenart. Wählen Sie den verknüpften Kostenbeleg und anschließend den **Gespeicherten Grundsteuerbescheid**. Cashflow und Einnahmen-/Ausgabenanalyse erfassen jede bestätigte Zahlung am Bankbuchungstag, auch bei einer Abbuchung im Folgejahr.

### Rücklagen und Zuführungsarten

Unter **Rücklagen** am Objekt legen Sie rechnerische Töpfe an (z. B. Instandhaltung, Mietausfall, Steuern). Der Bestand ergibt sich aus Anfangsbestand, der geplanten Zuführung ab Beginn und den Buchungen (Einlagen, Entnahmen, Korrekturen); auf Wunsch zählen statt des Plans nur gebuchte Einlagen (siehe unten). Für die Zuführung wählen Sie die Art:

- **€ je Monat**: fester Betrag, z. B. 100,00 €/Monat.
- **% der Soll-Kaltmiete**: Prozent der Soll-Kaltmiete des Objekts im jeweiligen Monat (maximal 100 %).
- **€ je m² und Jahr**: Betrag je Quadratmeter Wohnfläche und Jahr (0 bis 1.000 €). Der Monatsbetrag ist `Wohnfläche × Betrag ÷ 12`, auf Cent gerundet. Maßgeblich ist die Summe der Wohnflächen der Einheiten des Objekts, die im jeweiligen Monat zum Bestand gehören (ab dem Monat des Erwerbs; Einheiten ohne Erwerb zählen immer). Einheiten ohne erfasste Wohnfläche zählen mit 0 und erzeugen einen Hinweis („n Einheiten ohne Wohnfläche – bitte erfassen“); ist gar keine Wohnfläche erfasst, lautet der Hinweis „Keine Wohnfläche erfasst – Zuführung 0“. Im Formular zeigt eine Vorschau die Rechnung direkt an, z. B. „412,5 m² × 12,00 € ÷ 12 = 412,50 € je Monat“; in der Liste steht der Wert mit Einheit, z. B. „12,00 €/m²/Jahr“.

Einen Topf legen Sie auf der Seite des Objekts für das ganze Objekt oder auf der Seite einer Einheit nur für diese an, jeweils im Reiter **Einnahmen und Kosten**. Die Objektseite zeigt alle Töpfe und nennt jeweils die Einheit.

**Rechnung aus der Rücklage bezahlen:** Klicken Sie auf den Topf und wählen Sie **Entnahme** und die Rechnung. Vermetris übernimmt den Betrag, der noch nicht entnommen ist, und das Zahlungsdatum; beides lässt sich ändern. Eine Rechnung kann auf mehrere Töpfe verteilt werden, insgesamt aber höchstens bis zu ihrem Betrag.

Die **Bewirtschaftung** zeigt darunter **Frei verfügbar nach Rücklagen**: Cashflow nach Kapitaldienst abzüglich der geplanten Zuführungen und der Einlagen, zuzüglich der Entnahmen. Eine aus der Rücklage bezahlte Rechnung mindert den frei verfügbaren Betrag deshalb nicht zusätzlich. Korrekturen ändern nur den Bestand.

**Zuführung ändern:** Wollen Sie künftig mehr, weniger oder nach einer anderen Art zuführen, klicken Sie auf den Topf und auf **Zuführung ändern**. Der neue Wert gilt ab dem gewählten Monat, die Monate davor bleiben unverändert. Der Topf listet alle Zuführungen mit ihrem Datum auf; eine geänderte Zuführung lässt sich dort wieder löschen. **Bearbeiten** ist für Korrekturen gedacht: Eine dort geänderte Zuführung gilt rückwirkend ab Beginn und verändert den Bestand.

**Überweisung einer Rücklage zuordnen:** Überweisen Sie Geld auf ein Rücklagenkonto oder holen Sie es zurück, wählen Sie unter **Bankumsätze** beim Zuordnen das Ziel **Rücklage** und den Topf. Ein Ausgang gilt als Einlage, ein Eingang als Entnahme. Ist das Rücklagenkonto selbst importiert, ist es umgekehrt; ändern Sie dann die **Art**. Eine Überweisung für mehrere Töpfe teilen Sie mit **Weiteren Anteil hinzufügen** auf. Bei der nächsten Überweisung an dieselbe Gegenseite schlägt Vermetris die Zuordnung vor. Am Topf steht bei der Bewegung „Bank“; entfernen lässt sie sich nur, indem Sie die Zuordnung unter **Bankumsätze** stornieren.

Sind beide Konten importiert, erscheint dieselbe Überweisung zweimal. Ordnen Sie eine Seite der Rücklage zu und die andere als **Umbuchung zwischen eigenen Konten**. Vermetris warnt, wenn für den Topf im Abstand von höchstens fünf Tagen schon eine gleich hohe Bewegung gebucht ist.

**Bestand nach Plan oder nach Buchungen:** Beim Anlegen und Bearbeiten legt **Bestand wächst durch** fest, was zählt:

- **geplante Zuführung** (Vorgabe): Vermetris rechnet jeden Monat die geplante Zuführung hinzu, auch wenn kein Geld überwiesen wird. Einlagen zählen zusätzlich.
- **nur gebuchte Einlagen**: Der Bestand wächst nur durch Einlagen, die Sie von Hand buchen oder aus Bankumsätzen zuordnen. Der Topf zeigt daneben, was laut Plan bis heute zusammengekommen wäre. Auch „Frei verfügbar nach Rücklagen“ zieht dann nur die Einlagen ab.

Überweisen Sie die geplante Zuführung tatsächlich, wählen Sie „nur gebuchte Einlagen“, sonst zählt sie doppelt. Vermetris weist beim Zuordnen darauf hin und kann den Topf dort direkt umstellen.

**Alle Rücklagen auf einen Blick:** Die Startseite zeigt unter **Einnahmen und Kosten** im Block **Rücklagen** alle Töpfe mit Einheit, Objekt, Plan je Monat, Ziel und Bestand sowie die Summen, auch nach Zweck. Der Name führt zur Seite der Einheit oder des Objekts.

### Skonto bei Ausgaben und Bankabgleich

Beim Erfassen oder Bearbeiten einer Ausgabe können Sie ein **Skonto** erfassen (Feld „Skonto“, mit wählbarer Einheit % oder € direkt am Feld (Standard: Prozent; Umschalten rechnet den Wert in die andere Einheit um); gespeichert wird immer der Betrag auf Cent gerundet). Die eingegebenen Positionen sind dann die Rechnungsbeträge; der Dialog zeigt Rechnung, Skonto und Zahlbetrag. Skonto ist nur bei ausschließlich positiven Positionen und nur, wenn es kleiner als die Rechnungssumme ist; bei Teilausgaben einer Ausgabengruppe und bei Ausgaben einer Darlehensbelastung ist kein Skonto möglich. Beim Bearbeiten werden die Rechnungsbeträge angezeigt; entfernen Sie das Skonto (Betrag 0), stehen die Positionen wieder auf dem vollen Rechnungsbetrag. Ändern Sie nur die Positionen, bleibt ein bestehendes Skonto erhalten und wird neu auf die Positionen verteilt. Bereits einer Bankzuordnung zugewiesene Ausgaben lassen sich nicht mehr unter den zugeordneten Betrag drücken; zuerst die Zuordnung stornieren.

Beim **Bankabgleich** (Zuordnung eines Ausgangs zu einer bestehenden offenen Ausgabe) bietet Vermetris an, die Differenz zwischen Umsatz und offener Ausgabe als **Skonto zu buchen** („Differenz als Skonto buchen (x €, y %)“), sofern die Ausgabe noch keine bestätigte Bankzuordnung und noch kein Skonto hat. Dann ist das Skonto die Positionssumme abzüglich des gebuchten Anteils, die Positionen werden entsprechend gekürzt und „bezahlt am“ wird auf den Bankbuchungstag gesetzt. Stornieren Sie die Bankzuordnung, wird das so übernommene Skonto zurückgesetzt und die Positionen stehen wieder auf dem Rechnungsbetrag. Umgekehrt sehen Sie beim Erfassen einer Ausgabe passende Bankumsätze schon im Formular und können sie direkt mit zuordnen (siehe oben).

Beim Erfassen oder Bearbeiten einer Ausgabe können Sie ein **Skonto** erfassen (Feld „Skonto“, mit wählbarer Einheit % oder € direkt am Feld (Standard: Prozent; Umschalten rechnet den Wert in die andere Einheit um); gespeichert wird immer der Betrag auf Cent gerundet). Die eingegebenen Positionen sind dann die Rechnungsbeträge; der Dialog zeigt Rechnung, Skonto und Zahlbetrag. Skonto ist nur bei ausschließlich positiven Positionen und nur, wenn es kleiner als die Rechnungssumme ist; bei Teilausgaben einer Ausgabengruppe und bei Ausgaben einer Darlehensbelastung ist kein Skonto möglich. Beim Bearbeiten werden die Rechnungsbeträge angezeigt; entfernen Sie das Skonto (Betrag 0), stehen die Positionen wieder auf dem vollen Rechnungsbetrag. Ändern Sie nur die Positionen, bleibt ein bestehendes Skonto erhalten und wird neu auf die Positionen verteilt.

Beim **Bankabgleich** (Zuordnung eines Ausgangs zu einer bestehenden offenen Ausgabe) bietet Vermetris an, die Differenz zwischen Umsatz und offener Ausgabe als **Skonto zu buchen** („Differenz als Skonto buchen (x €, y %)“), sofern die Ausgabe noch keine bestätigte Bankzuordnung und noch kein Skonto hat. Dann ist das Skonto die Positionssumme abzüglich des gebuchten Anteils, die Positionen werden entsprechend gekürzt und „bezahlt am“ wird auf den Bankbuchungstag gesetzt. Stornieren Sie die Bankzuordnung, wird das so übernommene Skonto zurückgesetzt und die Positionen stehen wieder auf dem Rechnungsbetrag.

### Doppelte Umsätze beim Import

Die Vorschau zeigt mögliche Dubletten, bevor etwas importiert wird. Vermetris erkennt sie an der Transaktions-ID der Bank, sonst am gleichen Umsatz mit gleichem Saldo oder bei überlappenden Auszügen. Wechselst du das Dateiformat, etwa von CSV zu MT940 oder CAMT, schreibt die Bank Namen und Verwendungszweck oft anders. Dann gilt ein Umsatz mit gleichem Buchungstag und Betrag als mögliche Dublette, so oft wie solche Umsätze schon vorhanden sind. Ein abweichender Saldo schließt das aus. Echte gleiche Umsätze kannst du in der Vorschau ausdrücklich übernehmen.

### Bankumsätze filtern, suchen und umblättern

Unter **Bankumsätze** zeigt das Panel **Umsätze** die importierten Umsätze des gewählten Kontos in **Seiten à 100** (neueste zuerst). Unter der Tabelle blättern Sie mit **Zurück** und **Weiter** (z. B. „Umsätze 101–200“). Oberhalb der Tabelle wählen Sie die Filter **Status** (Standard: „nicht oder teilweise zugeordnet“, außerdem „alle“, „nicht zugeordnet“, „teilweise zugeordnet“, „zugeordnet“), **Suche** (verzögert um 300 ms; Teiltreffer ohne Groß-/Kleinschreibung in Gegenseite, Verwendungszweck und IBAN der Gegenseite – ist die Eingabe als Betrag lesbar, z. B. „1.234,56“ oder „-89,90“, werden außerdem Umsätze mit genau diesem Betrag bzw. seinem Absolutbetrag gefunden) sowie **Von**/**Bis** (Buchungstag, leer = ohne Grenze). Jede Filteränderung setzt auf die erste Seite zurück. Seite, Status, Suche und Zeitraum stehen in der URL (`?seite=…&status=…&suche=…&von=…&bis=…`) – Neuladen und Zurück-Taste behalten den Stand. Die Anzeige **Vorschläge prüfen (n)** und der Hinweis „n Umsätze nicht oder teilweise zugeordnet“ gelten für das ganze Konto, nicht nur die angezeigte Seite. Im Zuordnungsdialog führt **Bestätigen und weiter** zum nächsten nicht zugeordneten Umsatz – auch über die Seitengrenze hinaus; nach dem Zuordnen bleibt die aktuelle Seite stehen, und wird die letzte Seite dadurch leer, springt die Anzeige eine Seite zurück.

### Vorhandene Ausgaben und Belege wiederfinden

Haben Sie eine Rechnung schon als Ausgabe erfasst, ordnen Sie ihr den Bankausgang zu, statt eine zweite Ausgabe anzulegen. Der Zuordnungsdialog sucht dafür unter **Vorschläge** nach passenden Ausgaben und Ausgabengruppen, die noch nicht vollständig über die Bank bezahlt sind. Er vergleicht:

- den **Betrag**, bei teilweise bezahlten Ausgaben den offenen Rest,
- den **Lieferanten** mit der Gegenseite; eine fehlende Rechtsform (GmbH, KG …) und die Schreibweise der Umlaute spielen keine Rolle, verschiedene Rechtsformen gelten als verschiedene Unternehmen. Bei gleichem Betrag zählt auch der Lieferant im Verwendungszweck, etwa bei einem Zahlungsdienst als Gegenseite; ein solcher Vorschlag ist nie „sicher“,
- die **Rechnungsnummer** mit dem Verwendungszweck, auch mit anderen Trennzeichen; Zahlen mit weniger als vier Stellen und bloße Jahreszahlen zählen nicht,
- das **Datum**: Passen nur Betrag und Datum (Rechnung höchstens 45 Tage vor oder 7 Tage nach der Buchung, „bezahlt am“ höchstens 5 Tage entfernt), erscheint der Vorschlag als „schwächer“ am Ende der Liste.

Rechnungen, die älter als zwei Jahre sind, werden nicht vorgeschlagen. Gebucht wird erst mit **Zuordnung bestätigen**. Raten eines Grundsteuerbescheids ordnen Sie weiterhin beim Bescheid zu.

**Passende Belege** nennt abgelegte Dokumente (Rechnung, Abrechnung, Jahresabrechnung der WEG, Sonstiges), die noch an keiner Ausgabe hängen und deren Dateiname, Beschreibung oder Dokumentdatum zum Umsatz passt. Vermetris liest den Inhalt der Datei nicht; ein Dateiname mit Lieferant, Rechnungsnummer oder Betrag hilft also beim Wiederfinden. **Neue Ausgabe mit Beleg** füllt Objekt, Einheit und Beleg aus, die Kategorie wählen Sie selbst.

Legen Sie eine neue Ausgabe an, obwohl eine passende schon erfasst ist, warnt der Dialog vor der doppelten Erfassung.

### Sammelprüfung der Bankvorschläge

Nach jedem Import öffnet sich unter **Bankumsätze** automatisch die **Sammelprüfung** für den importierten Lauf; über **Vorschläge prüfen (n)** lässt sie sich jederzeit für alle offenen Umsätze des Kontos öffnen. Dort sehen Sie jeden offenen Umsatz mit seinem besten Vorschlag und den Gründen dafür. Nichts wird ohne Bestätigung gebucht: Mit **Markierte übernehmen (n)** buchen Sie alle markierten Vorschläge auf einmal. Der Server prüft jeden Vorschlag beim Buchen erneut – hat sich inzwischen etwas geändert, meldet er den Umsatz als „veraltet, bitte einzeln prüfen“; ein Fehler bei einem Umsatz bricht die übrigen nicht ab. Umsätze ohne Vorschlag lassen sich über **einzeln zuordnen** wie gewohnt im Dialog zuordnen.

Ein Vorschlag ist **sicher**, wenn er den ganzen offenen Betrag abdeckt und entweder die Wiederholung einer früheren Buchung ist oder stark ist (Stufe „hoch“ mit mindestens zwei Gründen). Eine vorhandene Ausgabe ist nur sicher, wenn zusätzlich der Betrag gleich ist, das Datum passt und keine zweite Ausgabe ebenso gut passt. Eine neue Ausgabe „wie zuletzt“ ist nie sicher, wenn eine passende Ausgabe schon erfasst ist; die Sammelprüfung zeigt dann einen Hinweis. Sichere Vorschläge sind in der Sammelprüfung vorab markiert, andere nicht; über **einzeln prüfen** öffnen Sie dafür den Zuordnungsdialog.

**Wie zuletzt mit vollständiger Aufteilung:** Hat dieselbe Gegenseite (gleiche Gegen-IBAN, sonst gleicher Name) früher schon einmal einen Umsatz bestätigt gebucht und stimmt dessen Gesamtbetrag mit dem offenen Rest des neuen Umsatzes überein, schlägt Vermetris die damalige Aufteilung als Ganzes vor – zum Beispiel „Miete Vertrag WE 3 · 850,00 € + Kaution · 100,00 €“ mit dem Grund „IBAN wie bei der Buchung vom 05.01.2026 (gleiche Aufteilung)“. Dabei werden Miete/Nebenkosten/Kaution an denselben Vertrag, Darlehensraten an dasselbe Darlehen und neu angelegte Ausgaben mit Objekt, Einheit und Kategorie wie damals übernommen; Zuordnungen zu Ausgaben oder Ausgabengruppen aus einer Vorlage landen auf der noch offenen Vorlagen-Ausgabe bzw. -Gruppe mit gleichem Betrag, deren Termin dem Buchungstag am nächsten liegt (höchstens ±45 Tage). Lässt sich ein Anteil nicht übertragen (zum Beispiel eine bestimmte Einzelrechnung ohne Vorlage), gibt es für dieses Muster keinen Gesamtvorschlag – dann gelten die bisherigen Einzelziele. Auch im Einzeldialog übernimmt **Übernehmen** bei einem solchen Vorschlag alle Anteile auf einmal. Mietanteile zeigen dabei den ermittelten Monat (z. B. „Miete Dez. 2026 · 850,00 €“): genannter Monat im Verwendungszweck, sonst der laufende Monat (§ 366 Abs. 1 BGB, 03.12.2026) – nicht der Monat der früheren Buchung.

### Kauf über das Bankkonto verbuchen

Kaufpreis und Erwerbsnebenkosten (Grunderwerbsteuer, Notar, Grundbuch, Makler …) werden **nicht als Ausgabe** gebucht – sonst würden sie doppelt zählen: Die Anschaffungsnebenkosten laufen über die AfA (Kaufpreis + Anschaffungsnebenkosten als Bemessungsgrundlage), Finanzierungskosten und sofort abziehbare Kosten zählen im Jahr der Zahlung als Werbungskosten. Ordne die entsprechenden Bankumsätze deshalb dem Ziel **Kauf / Erwerbsnebenkosten** zu:

1. Im Dialog zum Bankumsatz wählen Sie als Ziel **Kauf / Erwerbsnebenkosten**, dann den Erwerb und die Position (Kaufpreis oder eine Nebenkostenposition des Käufers).
2. Deckt die Zahlung die Position vollständig, setzt Vermetris automatisch **bezahlt am** auf den Buchungstag des letzten Umsatzes. Ein Eingang (z. B. eine Notar-Rückerstattung oder Kaufpreisminderung) wird als Erstattung gegen gerechnet.
3. Ist die Position eine Schätzung oder weicht der Betrag ab, bietet der Dialog an, den **Betrag laut Bank als Rechnungsbetrag zu übernehmen** (Checkbox, Standard an). Dadurch ändert sich die AfA-Bemessungsgrundlage; der Übernahme-Eintrag steht im Audit.
4. In der Erwerbsansicht sehen Sie je Position **bezahlt am** und **über Bank** sowie zum Kaufpreis „über Bankkonten gezahlt: x € von y €“ mit der Liste der Zahlungen. Der Rest wurde ggf. direkt aus dem Darlehen an den Verkäufer oder über ein Notaranderkonto gezahlt – es gibt keinen Zwang zur vollen Deckung.

Die **Darlehensauszahlung** (Valuta aufs eigene Konto) ordnen Sie als Eingang dem Ziel **Darlehensauszahlung** zu. Das ist eine reine Ist-Buchung; der Tilgungsplan wird nicht verändert. Im Darlehensdetail erscheinen die **Auszahlungen laut Bank** neben den geplanten Auszahlungen; weicht die Summe ab, gibt es einen Hinweis.

Ein Erwerb oder eine Nebenkostenposition mit aktiver Bankzuordnung können Sie nicht löschen. Stornieren Sie zuerst die Zuordnung („Bitte zuerst die Bankzuordnung stornieren“).

### Bankentgelte und Zinsen

Kontogebühren, Buchungsposten, Kartenentgelte und Dispozinsen ordnen Sie als **Bankentgelt** zu. Wählen Sie die Unterart Kontoführung, Sollzinsen oder sonstiges Entgelt. Vermetris erfasst die Ausgabe am Buchungstag und markiert sie als bezahlt. Als Lieferant übernimmt es die Bank des Kontos, falls sie hinterlegt ist. Kontoführung fällt in die Kategorie „Kontoführung“, Sollzinsen in die Kategorie „Schuldzinsen“.

Unter **Kontogebühren und Zinsen dieses Kontos buchen auf** wählen Sie die Einheiten für das Konto aus. Die Auswahl ist nach Objekt gruppiert. Mit **ganzes Objekt** markieren Sie alle vorhandenen Einheiten des Objekts. Sie können Einheiten aus mehreren Objekten wählen. Bei mehreren Einheiten entsteht eine Ausgabengruppe mit einer Teilausgabe pro Einheit. Vermetris verteilt den Betrag centgenau zu gleichen Teilen, nach Fläche oder nach Miteigentumsanteilen (MEA). Für Fläche und MEA müssen die Werte bei jeder beteiligten Einheit hinterlegt sein.

Ohne hinterlegte Einheiten treffen Sie die Auswahl im Zuordnungsdialog. **Für dieses Konto merken** speichert sie beim Bestätigen. Der Dialog prüft die Eigentumsanteile am Buchungstag gegen die Kontoinhaber. Im Kontoformular gilt der heutige Stand. Bei einer Abweichung erscheint ein Hinweis, und Sie können die Zuordnung trotzdem bestätigen.

Die Kontoeinstellung gilt für Bankentgelte. Kaufpreise, Rechnungen und Mieten ordnen Sie je Umsatz zu. Ist das Konto als **gemischt** markiert, können Sie einen privaten Anteil gesondert zuordnen. Beim Storno einer Bankentgeltgruppe werden ihre Teilausgaben und die Gruppe entfernt.

**Habenzinsen oder Prämien** (Eingang) ordnen Sie als **Kapitalertrag – nicht Anlage V** zu; das ist eine reine Einordnung ohne Buchung.

In der Sammelprüfung sind Bankentgelt- und Kapitalertrag-Vorschläge erst ab zwei früheren bestätigten Zuordnungen mit gleichem Muster auf demselben Konto **sicher**. Bei Bankentgelten müssen dabei auch die Einheiten übereinstimmen. Kauf- und Darlehensauszahlungs-Vorschläge bestätigen Sie einzeln.

### Teilauszahlungen eines Darlehens nachpflegen

1. Öffnen Sie **Finanzierung**, wählen Sie das Darlehen und wechseln Sie zum Abschnitt **Auszahlungen**.
2. Wählen Sie **Auszahlung erfassen**. Tragen Sie je Tranche das Valutadatum laut Bankbeleg und den Betrag ein. Der Ursprungsbetrag bleibt die vereinbarte Darlehenssumme. Die Maske zeigt den erfassten Betrag im Verhältnis zum Ursprungsbetrag. Die Summe der Tranchen darf den Ursprungsbetrag nicht überschreiten.
3. Im berechneten Tilgungsplan stehen Tranchen separat von Zins und Tilgung. In der Monatsansicht sehen Sie die Valutatermine. Ohne erfasste Auszahlung rechnet der Plan mit der einmaligen Vollauszahlung zum Laufzeitbeginn. Das gilt auch nach dem Löschen der letzten Tranche.

Bei einem bestätigungspflichtigen gemeinsamen Darlehen wähle **Auszahlungen vorschlagen**, ergänze oder korrigiere die Tranchen und wähle einen freigegebenen Objektbeleg. Plan und Berichte übernehmen den Vorschlag mit der letzten erforderlichen Bestätigung. Eigentümer sehen freigegebene Auszahlungen unter **Finanzierung → Auszahlungen ansehen** und können bei entsprechender Berechtigung von dort einen Vorschlag beginnen.

Bei einem Altdarlehen ohne ausdrücklich gespeicherte Einheitszuordnung wähle als Admin **Einheiten und Auszahlungen vorschlagen**. Markiere die tatsächlich finanzierten Einheiten und ergänze die Tranchen. Das kann eine einzelne Einheit aus einem Erwerb mit mehreren Einheiten sein. Die Auswahl ist auf das Objekt des Darlehens und einen vorhandenen Erwerbsbezug begrenzt. Die Einheiten und Auszahlungen werden gemeinsam anhand eines freigegebenen Belegs bestätigt. Erwerbsbezug, Ist-Raten und Bankzuordnungen bleiben am bestehenden Darlehen erhalten.

Bei einem vor Eigentumsbeginn datierten Finanzierungsbeleg kann der Admin **Originalbeleg nur für diesen Vorschlag freigeben** wählen. Prüfen Sie den vollständigen Originalbeleg und die angezeigte Personengruppe, bevor Sie die Freigabe begründen und den Vorschlag erfassen. Die bestätigenden Personen öffnen den Originalbeleg direkt im offenen Vorschlag. Für einen bestehenden offenen Auszahlungsvorschlag können Sie **Mit Originalbeleg erneut vorlegen** wählen. Die neue Version übernimmt Einheiten und Auszahlungen. Alle Beteiligten bestätigen sie erneut. Mit Wirksamkeit, Widerruf oder Veraltung endet der Zugriff über den Vorschlag.

### Ein Darlehen für einen Kauf über mehrere Objekte

Umfasst ein Erwerb Einheiten aus mehreren Objekten, zum Beispiel eine Wohnung und einen Stellplatz auf einem eigenen Grundstück, genügt ein einziges Darlehen.

1. Tragen Sie am Erwerb für jede Einheit einen **Kaufpreisanteil** ein.
2. Wählen Sie beim Darlehen unter **Finanzierung** oder im Schritt **Steuer und Darlehen** des Erwerbsassistenten die **finanzierten Einheiten**. Sie stehen nach Objekten geordnet zur Auswahl. Bei einem neuen Darlehen sind alle Einheiten des Kaufs vorbelegt, sobald die Kaufpreisanteile vollständig sind.

Restschuld, Rate, Zinsen und Belastungen teilt Vermetris nach den Kaufpreisanteilen auf die Objekte auf, ein Rundungsrest bleibt beim ersten Objekt. Das Darlehen selbst behält einen gemeinsamen Tilgungsplan; seine Seite nennt die Aufteilung. Beim Übernehmen der Zinsen entsteht je Objekt eine Ausgabe. Berichte zu einem Objekt zeigen den Anteil und nennen den Gesamtbetrag des Darlehens.

**Vorhandene Darlehen:** Ein Darlehen, das bisher nur über den Erwerb verknüpft ist, zählt weiter vollständig für sein Objekt; ein Hinweis macht darauf aufmerksam. Wählen Sie die weiteren Einheiten, gilt die Aufteilung für Plan und Auswertungen sofort. Schon als Ausgabe übernommene Zinsen bleiben zunächst beim bisherigen Objekt. **Zinsen aufteilen** verteilt sie ab dem gewählten Jahr. Wählen Sie nur Jahre, für die noch keine Steuererklärung abgegeben ist. Ausgaben mit bestätigter Bankzuordnung bleiben unverändert.

**Gemeinsames Eigentum:** Ist ein Darlehen ausdrücklich allen Einheiten eines Objekts zugeordnet und dort Eigentum erfasst, lässt es sich nur auf weitere Objekte erweitern, wenn alle beteiligten Einheiten derselben Person gehören.

Für ein Darlehen über mehrere Käufe nutzen Sie eine Darlehensgruppe.

### Ein Darlehen für mehrere Käufe

Finanziert ein Bankdarlehen mehrere Käufe in verschiedenen Objekten, führen Sie es unter **Finanzierung → Darlehensgruppen** als **Darlehensgruppe**. Je Objekt bleibt ein eigenes **Teildarlehen** mit eigenem Tilgungsplan, Steuerbezug und Dokumenten. Die Gruppe hält je Teildarlehen den Betrag der **Mittelverwendung**; Vermetris rechnet daraus die Prozente und verteilt Beträge centgenau. Gingen beispielsweise 30.000 € in Haus A und 70.000 € in Haus B, beträgt die Aufteilung 30 % zu 70 %. Steuerlich werden Zinsen dem Objekt zugerechnet, für das das Geld verwendet wurde.

**Bestand zusammenfassen:** **Aus Bestand zusammenfassen** öffnet die Auswahl vorhandener Darlehen. Wählen Sie mindestens zwei Teildarlehen, vergeben Sie eine Bezeichnung und tragen Sie optional die Mittelverwendung je Darlehen ein. Bleibt das Feld leer, gilt der Ursprungsbetrag des Teildarlehens. Unter **Vorschläge für den Bestandsumzug** schlägt Vermetris Darlehen derselben Bank mit gleichem Laufzeitbeginn und Zinssatz in verschiedenen Objekten vor; **Vorschlag übernehmen** übernimmt die Auswahl in den Dialog. Bei **Neues Gruppendarlehen** tragen Sie die Konditionen des Gesamtdarlehens und die Mittelverwendung je Objekt ein. Ursprungsbetrag, eine eingetragene Restschuld und die Rate werden nach diesen Verwendungen auf die neuen Teildarlehen aufgeteilt.

**Beleg und Hinweise:** Bei Zusammenfassen, Neuanlage und **Mittelverwendung ändern** können Sie einen **Beleg der Aufteilung** auswählen oder im Dialog hochladen. Das Dokument muss an einem der Teildarlehen oder an einem ihrer Objekte liegen; bei der Neuanlage wählen Sie dafür eines der ausgewählten Objekte als Ablageort. Ohne Beleg zeigt die Gruppe gut sichtbar den Hinweis **unbelegt**. Einzeländerungen an nur einem Teildarlehen, etwa eine abweichende Zinsperiode oder Sondertilgung, werden als **abweichend** gekennzeichnet. Diese Hinweise sind keine Fehler und verändern bereits gebuchte Beträge nicht.

**Raten:** **Rate erfassen** zeigt vor dem Speichern die Aufteilung auf die Teildarlehen. Maßgeblich sind die im gewählten **Ratenmonat** fälligen Planraten; entspricht der Betrag ihrer Summe, erhält jedes Teildarlehen seine Planrate, andernfalls wird nach der Mittelverwendung verteilt. Im **Bankabgleich** wählen Sie beim Ziel **Darlehensrate** wahlweise ein einzelnes Darlehen oder eine Darlehensgruppe. Bei einer Gruppe zeigt die Vorschau die Aufteilung, und der gewählte Ratenmonat wird berücksichtigt. Gruppenraten sind nur für Umsätze in **EUR** möglich; Teildarlehen einer Gruppe werden dort nicht einzeln als Vorschlag angeboten. Die Buchung erzeugt je Teildarlehen eine Zuordnung und Ist-Rate mit gemeinsamer Gruppenbuchung.

**Sondertilgung:** **Sondertilgung** verteilt den eingetragenen Betrag nach der Mittelverwendung auf die Teildarlehen. Vermetris prüft dabei, dass kein Anteil die Restschuld des jeweiligen Teildarlehens übersteigt.

**Ablösung:** **Ablösung → Vorschau laden** zeigt die Restschuld laut Plan je Teildarlehen und deren Summe. Ein optionaler **Bankbetrag** erzeugt einen Differenz-Hinweis. Ein Mehrbetrag, etwa für eine Vorfälligkeitsentschädigung, wird nicht automatisch gebucht. Ist der Bankbetrag kleiner als die Restschuld laut Plan, ist **Ablösung buchen** gesperrt; Vermetris lehnt die Buchung auch dann ab, und die Meldung erscheint im Dialog. Bei der Buchung wird je Teildarlehen die Restschuld laut Plan als Sondertilgung erfasst. Das Ablösedatum der Teildarlehen setzt Vermetris nicht selbst.

**Auflösen:** **Auflösen** fragt in einem eigenen Dialog nach. Dabei bleiben die Teildarlehen, Ist-Raten, Sondertilgungen und Bankzuordnungen erhalten; nur die gemeinsame Gruppierung wird entfernt. Solange ein Darlehen zur Gruppe gehört, lässt es sich nicht einzeln löschen. Die Fehlermeldung verweist auf die Gruppe, die Sie dafür zuerst auflösen müssen.

### Belastung am Darlehenskonto erfassen

Manche Banken buchen Bereitstellungszinsen oder Gebühren direkt auf das Darlehenskonto. Die Restschuld steigt dann, ohne dass Geld vom Girokonto abfließt.

1. Öffnen Sie **Finanzierung**, wählen Sie das Darlehen und wechseln Sie zum Abschnitt **Belastungen am Darlehenskonto**.
2. Tragen Sie Datum laut Kontoauszug, Betrag und Art ein und wählen Sie **Hinzufügen**.
3. Der Plan erhöht die Restschuld zum Datum und verzinst den Betrag ab dem Folgetag. Am Ratentag steht die Belastung nach der Rate.

Rechnet Vermetris den Plan aus den Konditionen, erhöht die Belastung dessen Restschuld; ein importierter Tilgungsplan der Bank dient dann nur zum Abgleich. Fehlen Angaben für die Berechnung und verwendet Vermetris deshalb den Tilgungsplan der Bank als Plan, bleibt dessen Restschuld maßgeblich. Die Belastung erscheint dann nur als Ausgabe.

Vermetris legt dazu eine Ausgabe als Finanzierungskosten an: Bereitstellungszinsen unter Schuldzinsen, Gebühren unter Geldbeschaffung. Diese Ausgabe ändern oder löschen Sie nur über die Belastung. Sie zählt nicht als Zahlung im Zahlungsfluss oder Cashflow. Keine Steuerberatung.

### Tilgungsersatz: Darlehen aus einer Versicherung ablösen

Bei manchen Darlehen zahlen Sie nur Zinsen. Statt zu tilgen, zahlen Sie Beiträge in eine Renten- oder Lebensversicherung, und deren Auszahlung löst das Darlehen am Ende ab. Legen Sie dafür je Vertrag einen Eintrag an, auch mehrere je Darlehen.

1. Öffnen Sie **Finanzierung**, wählen Sie das Darlehen und im Abschnitt **Tilgungsersatz** die Schaltfläche **Vertrag erfassen**. Das Darlehen selbst hat die Tilgungsart „endfällig“.
2. Tragen Sie Anbieter, Beitrag, Turnus und das Datum des ersten Beitrags ein. Mit der Vertragsnummer erkennt Vermetris die Beiträge im Bankabgleich.
3. **Auszahlung am** und **Erwartete Auszahlung** sind freiwillig, aber Voraussetzung dafür, dass die Szenarien die Ablösung rechnen. Setzen Sie den Betrag vorsichtig und nach Steuern an; bei fondsgebundenen Verträgen ist er nicht garantiert.
4. Liegt der Beginn weit zurück, tragen Sie die Summe der früheren Beiträge unter **Schon eingezahlt** ein. Sie zählt zur Summe **Eingezahlt**, aber nicht im Cashflow früherer Jahre.

**Beiträge buchen:** Wählen Sie unter **Bankumsätze** das Ziel **Tilgungsersatz** und den Vertrag. Ein Ausgang ist ein Beitrag, ein Eingang eine Auszahlung oder ein erstatteter Beitrag. Die nächste Abbuchung schlägt Vermetris selbst vor. Ohne Bankabgleich tragen Sie Zahlungen am Vertrag unter **Zahlungen und Werte** ein; **Nachtragen** legt alle fehlenden Beiträge ab einem Datum an. Nutzen Sie es nur für Zeiträume, die Sie nicht noch aus der Bank zuordnen und die nicht schon in **Schon eingezahlt** stecken. Eine Zahlung aus der Bank entfernen Sie, indem Sie ihre Zuordnung stornieren.

**Vertragswert:** Übernehmen Sie einmal im Jahr den Wert aus der Standmitteilung mit seinem Stichtag. Oben am Darlehen steht dann **Restschuld abzüglich Vertragswert**. Restschuld, Beleihung und LTV rechnen den Wert nicht an, denn die Schuld besteht bis zur Ablösung in voller Höhe.

**Was die Beiträge bewirken:**

- **Cashflow und Zahlungsfluss:** Gezahlte Beiträge mindern den Überschuss als eigene Zeile; die Auszahlung erhöht ihn. Die Tilgung des Darlehens erfassen Sie wie gewohnt.
- **Kapitaldienstdeckung (DSCR):** Beiträge zählen nicht zum Kapitaldienst; ein Hinweis nennt das.
- **Szenarien:** Beiträge laufen bis zum letzten Beitrag oder zur Auszahlung weiter. Die erwartete Auszahlung mindert die Restschuld am Ende der Zinsbindung oder Laufzeit und trägt geplante Sondertilgungen. Bleibt danach Geld übrig, rechnet die Prognose es nicht als Überschuss.
- **Steuer:** Beiträge zu einer Renten- oder Lebensversicherung sind keine Werbungskosten der Vermietung und erscheinen nicht in der Anlage V. Erfassen Sie sie deshalb nicht als Ausgabe „Versicherung“. Die Darlehenszinsen bleiben davon unberührt. Ob und wie die Auszahlung zu versteuern ist, hängt vom Vertrag ab. Keine Steuerberatung.

### Raten ändern, Tilgung oder Raten aussetzen

Zwischenzeitliche Änderungen der Darlehensrate pflegen Sie im Darlehensdetail (**Finanzierung** → Darlehen → Abschnitt **Ratenänderungen**). Es gibt drei Arten:

- **Rate ändern:** Ab dem ersten Ratentermin nach dem Datum **ab** gilt die neue Rate. Eine höhere Rate verkürzt die Laufzeit, eine niedrigere verlängert sie. Trifft die Änderung mit einer Zinsperiode zusammen, gilt die mit dem späteren Wirksamkeitsdatum; bei gleichem Datum die Ratenänderung.
- **Tilgung aussetzen:** Zwischen **ab** und **bis** zahlen Sie nur die Zinsen (Tilgung 0); danach die im Feld **Rate danach** eingetragene Rate oder sonst die vorher gültige. Bei einem endfälligen Darlehen bewirkt eine Tilgungsaussetzung nichts (Hinweis im Plan).
- **Raten aussetzen:** Zwischen **ab** und **bis** ist keine Zahlung fällig; die Zinsen des Zeitraums werden der Restschuld zugeschlagen und ab dem Folgemonat mitverzinst (Zinseszins). Danach gilt die Rate danach bzw. die vorherige.

**ab** muss kein Ratentermin sein – es gilt der erste Ratentermin ≥ ab bzw. der letzte ≤ bis. Aussetzungen dürfen sich nicht überlappen. Vor dem Speichern zeigt **Vorschau** die Rate danach, das Laufzeitende neu und die zugeschlagenen Zinsen (der Plan wird dafür berechnet, aber nicht gespeichert). Im Tilgungsplan sind die betroffenen Monate als **Tilgungsaussetzung** bzw. **Ratenaussetzung** markiert, und der Plan weist z. B. „Tilgungsaussetzung 03/2027–08/2027“ bzw. „Ratenaussetzung …: x € Zinsen zugeschlagen“ aus. Eine Vereinbarung (z. B. das Schreiben der Bank) können Sie als Dokument am Darlehen ablegen und in der Ratenänderung verknüpfen.

Sondertilgungen, Belastungen und Auszahlungen innerhalb eines Aussetzungszeitraums wirken unverändert. Bankvorschläge erkennen die Rate laut Plan zum jeweiligen Buchungsdatum – in einer Ratenaussetzung ist die erwartete Rate 0, in einer Tilgungsaussetzung nur der Zins. In der Steueraufstellung des Jahres erscheint bei zugeschlagenen Zinsen der Hinweis, dass diese erst bei Zahlung als Werbungskosten abziehbar sind; in der Zinsbescheinigung (Oberfläche, nicht im PDF) der Hinweis auf zugeschlagene, nicht gezahlte Zinsen. Keine Steuerberatung.

### Ratentag, Zinsmethode und Zinsen zum Monatsende (09./10.12.2026)

**Ratentag.** Standardmäßig ist jede Rate am Tag der ersten Rate fällig, zum Beispiel am 1. oder 15. Wählen Sie **Monatsletzter**, wenn die Rate am Monatsende abgebucht wird (28./29.02., 30., 31.).

**Zinsmethode.** Neben 30/360, act/365 und act/360 gibt es **act/act**: taggenau, mit 366 Tagen in Schaltjahren. In Monaten mit 31 Tagen fallen dann mehr Zinsen an als in Monaten mit 30 Tagen.

**Zinsen abgerechnet.** Viele Banken rechnen die Zinsen nicht mit der Rate ab, sondern belasten sie am Monatsletzten dem Darlehenskonto (bei 30/360 am 30.); die nächste Rate bezahlt sie. Das sehen Sie am Kontoauszug des Darlehens: Am Monatsende steht eine Zinsbuchung, am Ratentag die Rate. Neue Darlehen stehen auf **zum Monatsende**; bei bestehenden wählen Sie es in den Konditionen.

So rechnet der Plan dann:

- Am Monatsletzten werden die Zinsen seit der letzten Buchung dem Saldo zugeschlagen und verzinsen sich bis zur Rate mit.
- Die Rate bezahlt die zugeschlagenen Zinsen; der Rest ist Tilgung. Der Ratentag selbst zählt noch mit dem Saldo vor der Rate.
- Fällt die Rate auf den Monatsletzten, wird zuerst zugeschlagen; der Plan ist dann derselbe wie bei **mit jeder Rate**.
- Die Restschuld zu einem Monatsletzten enthält die an diesem Tag zugeschlagenen Zinsen, so wie auf dem Jahreskontoauszug.
- Die Schlussrate begleicht auch die Zinsen seit dem letzten Monatsende und kann deshalb etwas höher sein als die übliche Rate.
- Eine Sondertilgung am Monatsletzten wird vor dem Zinszuschlag gebucht.

Mit **mit jeder Rate** laufen die Zinsen von Rate zu Rate und werden mit der Rate abgerechnet. Bei Raten am 1. oder 15. liegt der Unterschied meist bei wenigen Cent im Monat, summiert sich über die Jahre aber auf.

### Ratenmonat einer gezahlten Rate (06.12.2026)

Wird eine Rate über den Bankabgleich als **Darlehensrate** zugeordnet (oder von Hand erfasst), rechnet Vermetris sie zunächst dem Monat des **Buchungstags** zu. Bucht die Bank die Dezemberrate erst am 02.01., können Sie im Zuordnungsdialog über **Ratenmonat** (z. B. per Klick auf **Vormonat**) einen anderen Monat wählen; nachträglich geht das im Darlehensdetail unter **Gezahlte Raten (Ist)** über **Ratenmonat ändern**. Leer bedeutet: Monat des Zahlungsdatums. Bankreferenz, Betrag und Zahlungsdatum bleiben unverändert; die Änderung steht im Änderungsprotokoll.

Der **Ratenmonat** steuert nur den Soll/Ist-Vergleich (Abschnitt **Gezahlte Raten**), die Übernahme der Zins-/Tilgungsaufteilung aus dem Plan und die Ratenabdeckung in der Kapitaldienstdeckung (DSCR) auf der Seite Finanzierung: Dort deckt die Rate den gewählten Monat, auch wenn sie später abgebucht wurde. Eine aus dem Plan übernommene Aufteilung wird beim Wechsel des Ratenmonats neu aus dem Plan des neuen Monats übernommen; eine manuell eingetragene Aufteilung bleibt unverändert (mit Hinweis). Bankabgleich, Zahlungsfluss/Cashflow, Steuer, Zinsbescheinigung und datumsbezogene Zugriffsrechte bleiben am tatsächlichen **Zahlungsdatum**.

### Finanzierung im Verlauf je Objekt, Einheit und Erwerb

Der Block **Finanzierung im Verlauf** zeigt beim Objekt, bei der Einheit und beim Erwerb dieselben drei Ansichten wie die Seite Finanzierung: Restschuldverlauf, Zinsbindungen und Kapitaldienstdeckung. Der Block lässt sich verschieben und einklappen.

- Finanziert ein Darlehen mehrere Einheiten, zählt nur der Teil der Auswahl, nach Kaufpreisanteil (ersatzweise nach Fläche oder zu gleichen Teilen). Der Anteil steht unter der Grafik.
- Kosten mit Einheitsbezug zählen voll, Kosten eines Erwerbs bei dessen Einheiten. Gemeinsame Kosten des Hauses zählen nach Wohnfläche und erst ab dem Erwerb. Fehlt eine Wohnfläche, bleibt die Kapitaldienstdeckung leer.
- Die Kapitaldienstdeckung im Block **Rendite** kann abweichen: Sie rechnet mit allen Einnahmen, zieht nur nicht umlagefähige Kosten ab und nimmt die Raten immer aus dem Darlehensplan.

### Grafiken auf den einzelnen Seiten

| Seite | Grafiken |
|---|---|
| Übersicht | Einnahmen, Ausgaben und Überschuss des gesamten Bestands |
| Objekt, Einheit | Einnahmen, Ausgaben und Überschuss, Miete und Inflation, Finanzierung im Verlauf, jeweils nur für das Objekt oder die Einheit |
| Erwerb | Finanzierung im Verlauf für alle Einheiten des Erwerbs, auch aus mehreren Objekten |
| Mieten | Miete je Monat (Soll und Eingang), offene Forderungen nach Alter, Mietentwicklung |
| Finanzierung | Restschuldverlauf, Zinsbindungen, Kapitaldienstdeckung (DSCR) |

Auf Übersicht, Objekt, Einheit und Finanzierung sind die Grafiken Blöcke: Sie lassen sich über **Anordnen** verschieben und einklappen. Sind keine Forderungen offen, entfällt deren Grafik. Eine Prognose für die nächsten Jahre zeigt die Seite **Szenarien**.

Einnahmen, Ausgaben, Überschuss, Miete und Inflation stehen dort im Reiter **Einnahmen und Kosten**, die Finanzierung im Verlauf unter **Finanzierung und Wert**, die Grafiken der Mieten unter **Auswertung** und die der Finanzierung unter **Verlauf**.

**Einnahmen, Ausgaben und Überschuss** zeigt die letzten 12 Monate, ein einzelnes Jahr oder die letzten fünf Jahre im Vergleich. Über der Nulllinie stehen die Einnahmen, darunter die Ausgaben nach Gruppen sowie Zins und Tilgung. Die Linie ist der Überschuss, also was nach allen Zahlungen übrig bleibt.

- Ist eine Darlehensrate oder Sondertilgung nicht als Zahlung erfasst, setzt Vermetris den Wert aus dem Darlehensplan ein und schraffiert den Balken. Das ist eine Annahme, keine bestätigte Zahlung. Sobald die Zahlung erfasst ist, gilt nur noch sie.
- Gibt es weder Rate noch Plan, nennt eine Warnung das Darlehen und führt dorthin. Die übrigen Zahlen bleiben sichtbar, der Überschuss ist dann zu hoch.
- Die Grafik beginnt mit der ersten erfassten Zahlung im gewählten Zeitraum.
- Bei einer Einheit fehlen Kosten, Darlehen und Verträge, die für mehrere Einheiten gelten. Sie stehen beim Objekt.
- Finanziert ein Darlehen Einheiten in mehreren Objekten, zählt beim Objekt nur dessen Anteil, auf der Übersicht das ganze Darlehen.

**Kapitaldienstdeckung (DSCR)** auf der Seite Finanzierung zeigt nur Jahre, für die sich ein Wert ergibt. Aus dem Plan ergänzte Raten sind mit * gekennzeichnet.

### Mietentwicklung

Auf der Seite **Mieten**, mit frei wählbarem Zeitraum:

- **Miete je Einheit** zeigt die Kaltmiete je m² oder absolut, mit Mieterwechsel, Staffelsprung und Indexanpassung.
- **Portfolio** zeigt das flächengewichtete Mittel der vermieteten Einheiten. Die gestrichelte Linie zeigt dieselben Einheiten, wenn jede Miete seit Vertragsbeginn mit dem Verbraucherpreisindex gestiegen wäre. Liegt die Miete darunter, ist sie seit Vertragsbeginn langsamer gestiegen als die Preise. Ein neuer Vertrag beginnt wieder bei seiner Ausgangsmiete. Die gestrichelte Linie endet beim letzten Monat mit erfasstem Index; fehlt er für einen Vertragsbeginn, bleiben die betroffenen Monate leer und ein Hinweis nennt den fehlenden Monat.
- **Miete vs. Inflation** vergleicht Miete und Index eines einzelnen Vertrags, beide mit dem Vertragsbeginn als 100.

## Steuer

Unter **Steuer** wählen Sie zuerst, wofür die Aufstellung gelten soll, und dann das Jahr:

- **Erwerb** (Vorgabe): alle Einheiten eines Kaufs, auch aus mehreren Objekten, etwa eine Wohnung mit Stellplatz.
- **Einheit:** nur diese Wohnung oder dieser Stellplatz. So stehen auch Einheiten ohne Erwerb zur Wahl.
- **Aktenzeichen:** alle Einheiten mit demselben Aktenzeichen laut Grundsteuermessbescheid, auch über Objektgrenzen hinweg.
- **Objekt:** alle Einheiten des Hauses zusammen.

Einnahmen und Kosten mit Einheitsbezug zählen voll bei ihrer Einheit. Zinsen und andere Kosten zu einem Darlehen oder Erwerb zählen bei dessen Einheiten; sind es mehrere, teilt Vermetris nach Kaufpreisanteil auf. Gemeinsame Kosten des Hauses und Zinsen eines Darlehens für das ganze Haus werden nach dem gewählten Schlüssel anteilig berücksichtigt, nach Wohnfläche oder Kaufpreisanteil. Stellplätze und Garagen ohne Fläche zählen bei der Wohnfläche mit 0. Fehlt ein nötiger Wert, bleiben diese Kosten außen vor und ein Hinweis nennt Betrag und Einheit. Die Abschreibung folgt dem Kaufpreisanteil am Erwerb.

Eine Anlage V wird in der Regel je Aktenzeichen abgegeben. Umfasst Ihre Auswahl mehrere Aktenzeichen oder nur einen Teil der Einheiten eines Aktenzeichens, weist ein Hinweis darauf hin. Die Aufstellung ist ein Vorschlag und lässt sich als CSV oder PDF exportieren. Bitte mit der Steuerberatung prüfen, besonders wenn mehrere Objekte enthalten sind. Unter **Steuer je Beteiligtem** arbeiten die Zurechnungskreise ebenfalls mit einzelnen Einheiten.

### Anlage V nach Vordruckzeilen

Ab dem Steuerjahr 2024 zeigt die Aufstellung neben jedem Posten die Spalte **Zeile/Kz.**: die Zeile im amtlichen Vordruck der Anlage V, in die der Betrag gehört, und die Kennzahl, unter der er ans Finanzamt geht, z. B. „73 · Kz 52“ für umgelegte Kosten. Bei Werbungskosten ist die Zeile „durch direkte Zuordnung ermittelt“ genannt; die Kennzahl steht im Vordruck in der Zeile „Abzugsfähige Werbungskosten“ des Abschnitts (Hinweis beim Darüberfahren). Ein Fragezeichen markiert Zuordnungen, die besonders mit der Steuerberatung zu klären sind, etwa Mietzahlungen ohne Zuordnung oder Zinsen aus Mietforderungen. Die Spalte steht auch in CSV und PDF.

**Werte für die Anlage V** lädt ein PDF mit den Beträgen in der Reihenfolge des Vordrucks: allgemeine Angaben (Lage, Aktenzeichen, Kauf- und Übergangsdatum, Wohnfläche), dann Einnahmen, Werbungskosten, Summen und Überschuss. Zu jeder Zeile stehen die enthaltenen Posten der Aufstellung. Posten ohne Zuordnung (z. B. sonstige Zahlungen der Mieter) sind dort gesondert genannt.

Maßgeblich für umgelegte oder nicht umgelegte Kosten ist die Voreinstellung der Grundkategorie (umlagefähig oder nicht). Die Beträge stehen centgenau; der Vordruck erwartet meist volle Euro. Hinterlegt sind die Vordrucke 2024 und 2025; für andere Jahre fehlt die Spalte. Die Zuordnung ist ein Vorschlag und sollte von der Steuerberatung gegengeprüft werden.

### Übergabepaket für die Steuerberatung

Neben **CSV** und **PDF** lädt **Übergabepaket** alles für die Steuerberatung als ZIP-Datei herunter, für die gewählte Aufstellung und das Jahr:

- `aufstellung.pdf` und `aufstellung.csv`: die Aufstellung wie auf der Seite;
- `werte-anlage-v.pdf`: die Werte in der Reihenfolge des amtlichen Vordrucks mit Zeile und Kennzahl (ab Steuerjahr 2024); auch `einzelposten.csv` nennt dann je Posten Zeile und Kennzahl;
- `einzelposten.csv`: jeder Posten, der in die Summen eingeht, mit Datum, Betrag, Zeile der Aufstellung, Einheit, Gegenseite, Rechnungsnummer und Belegnummer; Kosten ohne Einheitsbezug stehen mit dem aufgeteilten Betrag darin, die Summen stimmen mit der Aufstellung überein;
- `afa-verzeichnis.csv`: Bemessungsgrundlage, Gebäudeanteil, AfA-Satz, AfA des Jahres und Restwert je Erwerb;
- `belege/`: die an den Ausgaben hinterlegten Belege (auch gemeinsame Belege einer Ausgabengruppe und Belege von Erwerbsnebenkosten), benannt nach Belegnummer, Datum, Posten und Betrag, z. B. `B0001_2025-05-28_Instandhaltung_412,50.pdf`;
- `bescheinigungen/`: Grundsteuerbescheide mit Leistungszeitraum im Jahr sowie Zinsbescheinigungen der Darlehen und Abrechnungen (Kategorie „Abrechnung“, z. B. Hausgeldabrechnung, oder „Betriebskostenabrechnung“) am Objekt oder an einer Einheit. Ein Schreiben gehört zum Jahr, wenn die Beschreibung die Jahreszahl nennt, z. B. „Zinsbescheinigung 2025“. Nennt sie mehrere Jahreszahlen, kommt das Schreiben in das Paket jedes genannten Jahres. Ohne Jahreszahl zählt das Datum des Schreibens vom 1.12. des Jahres bis zum 30.11. des Folgejahres. Abrechnungen an Mieter (am Mietvertrag) sind nicht enthalten, weil sie Namen enthalten;
- `kontoauszug-auszug.csv`: nur die Bankumsätze, die einem Posten des Pakets zugeordnet sind, mit Konto (IBAN gekürzt), Betrag des Umsatzes, Anteil im Paket, Bezug und Belegnummer. Beträge stehen mit dem Vorzeichen des Kontoauszugs (Eingang positiv, Ausgang negativ). Bei Mieteinnahmen und Rückzahlungen an Mieter steht statt Gegenpartei und Verwendungszweck nur die Vertragsnummer; das gilt für den ganzen Umsatz, auch wenn er zusätzlich einer Ausgabe zugeordnet ist. Darlehensraten erscheinen mit Zins- und Tilgungsanteil, wenn Zinsen des Darlehens im Paket stehen;
- `liesmich.txt`: Inhalt, Summen, Hinweise der Aufstellung, die Liste der Bescheinigungen und eine Liste der Werbungskosten ohne hinterlegten Beleg.

Das Paket enthält keine Mieternamen; Einnahmen sind mit Einheit und Vertragsnummer bezeichnet. Es gilt immer für alle Beteiligten (ohne Auswahl eines Eigentümers). Fehlt ein Beleg, wird das Paket trotzdem erstellt und die Lücke in `liesmich.txt` genannt.

### Steuer je Beteiligtem

**Keine Steuerberatung; Ergebnisse vor Abgabe steuerlich prüfen lassen.** Die steuerliche Zuordnung je Beteiligtem ist eine belegorientierte Aufstellung für vermögensverwaltende Vermietung, keine Steuererklärung und keine automatische Entscheidung über die richtige steuerliche Behandlung. Die Bestandsaufstellung je Objekt bleibt eine eigene Ansicht.

Öffnen Sie **Steuer → Steuer je Beteiligtem** (Reiter neben Steuer) und wählen Sie das Steuerjahr und den Zurechnungskreis. Die Navigationsleiste empfiehlt den nächsten Schritt. Die Zähler beziehen sich auf die Einzelposten der aktuellen Prüfliste: „offen“ bedeutet, dass mindestens ein Betrag unbestimmt ist; „zugeordnet“ bedeutet nicht automatisch fachlich bestätigt. Auch ohne offene Einzelposten können ungeklärte Stammdaten, AfA oder Bestätigungen das Ergebnis verhindern.

1. **Kreis & Beteiligte:** Einheiten, Rechtsform, Personen, Beteiligungsquoten und Zeiträume prüfen. Bei einfachen, vollständigen Eigentumsverhältnissen kann der Schnellweg einen Kreis vorschlagen; nur bestätigen, wenn alle Voraussetzungen tatsächlich vorliegen. Bei unterschiedlichen Anteilen, Wechseln oder Sonderfällen manuell anlegen. Änderungen am Kreis können abhängige Bestätigungen zurücksetzen.
2. **Verfahren & Verteilung:** Feststellung, bestätigte Entbehrlichkeit oder Einzelverfahren ausdrücklich auswählen. Beteiligungsquote ist der normale Schlüssel; eine abweichende Vereinbarung benötigt vollständige Quoten, Beleg, Begründung und Vereinbarung **vor** Jahresbeginn. Bei vermögensverwaltenden Personengesellschaften mit Wechsel ist der bestätigte Jahrespool nötig; er enthält alle Beteiligten einschließlich Ausscheidender (Nullquote möglich). Die Einzelposten im Pool sind nur rechnerische Darstellung, keine individuellen Zuflüsse. Objektkosten ohne Einheitsbezug benötigen einen bestätigten Kostenschlüssel; objektweite Reste bleiben unbestimmt.
3. **Prüfliste:** Alle Einnahmen, Ausgaben und Zuordnungen mit den Belegen abgleichen. Offene Zeilen zeigen den Grund und eine primäre nächste Handlung. Soweit der Grund nicht eindeutig je Quelle ermittelt werden kann, den allgemeinen Hinweis und Kreis/Regeln prüfen. Die übrigen Hinweise gelten für das gesamte Kreisjahr. Bei einem Wechsel keine Tagesquote verwenden: Abschnittsvorschläge nur gemeinsam bestätigen, wenn Zahlung und Leistung tatsächlich den jeweils Berechtigten zugeflossen bzw. von ihnen getragen wurden. Abweichende Zeiträume oder Nachzahlungen einzeln zuordnen; wenn unklar, offen lassen. § 11 EStG nur für regelmäßig wiederkehrende Posten mit Zahlung und Fälligkeit im selben Fenster 22.12.–10.01. und fachlich bestätigtem wirtschaftlichem Zieljahr anwenden. Ein Vorschlag ist noch keine Bestätigung. Negative Korrekturen mit einem bestätigten Originalabschluss verknüpfen oder ausdrücklich die zulässige aktuelle Verteilung wählen. Bei § 82b EStDV Verteilung über 2–5 Jahre nur bei den bestätigten Voraussetzungen erfassen. Restabzug bei Ende/Veräußerung und Erbfall separat mit Beleg bestätigen. Beim Erbfall wird BFH IX R 31/19 (Rest beim Erblasser im Todesjahr) vorgeschlagen; die historische Fortführung ist eine als überholt gekennzeichnete Auffassung und nur bei eindeutig vollständiger Rechtsnachfolge in getrennte Kreise abbildbar.
4. **AfA & Sonderposten:** Gemeinsame AfA nur bei bestätigtem Erwerb; Null-AfA ausdrücklich bestätigen, sofern zutreffend. Individuelle AfA über Tranchen je Person und Einheit, bei Teilentgeltlichkeit beide Komponenten erfassen. Ergänzungs-AfA bei Gesellschaften getrennt von der gemeinsamen AfA. Den Abgangsmonat ausdrücklich bestätigen; Erwerbsmonat zählt voll, bei Abgang am Monatsersten bis zum Vormonat, sonst fachliche Einzelfallwahl. Sonderwerbungskosten und Sondereinnahmen nur tatsächlich bezahlt bzw. zugeflossen und belegt; dieselbe Quelle nicht doppelt erfassen. Bereits erfasste Teilbeträge einer Person zuordnen statt erneut als Sonderposten buchen.
5. **Abweichungen:** Differenzen zum zuletzt bestätigten Abschluss prüfen. Änderungen der Quellen können die Bestätigung entwerten. Die Jahresabschluss-Historie bewahrt den bisherigen Stand; erneutes Bestätigen ersetzt ihn nicht durch stilles Überschreiben.
6. **Jahr bestätigen:** Erst nach Prüfung sämtlicher Einnahmen, Kosten, AfA, Beteiligungs- und Verteilregeln bestätigen. Bei offenen Voraussetzungen gibt es keine fertige Ergebnissumme. Nach Änderungen erneut prüfen und bestätigen.
7. **Export:** Bei vollständiger Bestätigung stehen die Aufstellung der Gemeinschaft und die Ergebnisse je Person sowie CSV/PDF zur Verfügung. Bei unvollständigem Stand gibt es nur die Prüfliste, bei gesperrten Konstellationen keinen fertigen Export. Die Anlage-V-/Feststellungshinweise dienen der Orientierung; keine ELSTER-Übertragung.

### Grenzen und offene Fachfragen

Unterstützt werden Alleineigentum natürlicher Personen, Bruchteilsgemeinschaften einschließlich Ehegatten, Erbengemeinschaften sowie vermögensverwaltende GbR/eGbR/OHG/KG. Bei der KG muss die Nichtrelevanz der §§ 15a/15b EStG ausdrücklich bestätigt sein. GmbH, gewerbliche oder mehrstufige Beteiligungen, unbekannte Rechtsformen und Nießbrauch werden nicht automatisch steuerlich ausgewertet. Selbstnutzung und fehlende Zuordnung bleiben zu prüfen; nicht nachgewiesene Planzinsen sind kein Ist-Abzug. Degressive und Sonder-AfA sind nicht freigegeben.

Konservativ unverändert gesperrt bleiben insbesondere Sonderzuordnung und § 82b derselben Quelle, § 11 und § 82b derselben Quelle, Vereinbarungen erst am 01.01., nicht eindeutig abbildbare kumulative Restcent-Fälle bei Teilstornos und Anteilsveräußerungen im § 82b-Restabzug. Die Behandlung des AfA-Übergangsmonats und die historische Erbfall-Fortführung sind keine allgemeinen Empfehlungen; die dokumentierte Einzelfallentscheidung ist steuerlich prüfen zu lassen. Nießbrauch ist ein gesondertes, noch nicht umgesetztes Fachkonzept. Hinweise sind keine Freigabe.

### Synthetisches Beispiel

TEST-GbR: 10.000 € Einnahmen und 2.000 € gemeinsame Werbungskosten. Eine vor Jahresbeginn bestätigte Verteilung 60/40 ergibt 4.800 € bzw. 3.200 € vor Sonderposten. 500 € belegte Sonderwerbungskosten bei TEST-PERSON-A vermindern ausschließlich deren Ergebnis auf 4.300 €. Nach Vollständigkeitsbestätigung beträgt die gemeinsame Summe 7.500 €. Das Beispiel dient der Bedienung, nicht der steuerlichen Beratung.

## Unterlagen für die Bank

Als Admin unter **Finanzierung → Unterlagen für die Bank** stellst du zusammen, was die Bank bekommt: einen Bericht über die finanzierten Einheiten, den Portfoliobericht, die Immobilienaufstellung, die Banktabellen und die Mietaufstellung. Eine Checkliste zeigt, welche weiteren Unterlagen vorliegen; Berichte und Unterlagen lassen sich als ein Paket herunterladen. Eine gemeinsame Auswahl und ein Stichtag gelten für alles auf der Seite; nur die Immobilienaufstellung umfasst von sich aus den ganzen Bestand.

**Auswahl.** Anfangs ist der ganze Bestand gewählt. Mit **Auswahl leeren** beginnst du neu; ein Haken an der Gruppe wählt alle Einheiten eines Erwerbs, eines Objekts oder eines Eigentümers, je nach **Gruppieren nach**. Auf den Seiten von Einheit, Erwerb und Objekt öffnet **Unterlagen für die Bank** dieselbe Seite mit den passenden Einheiten. Ist nur ein Teil eines Mietvertrags gewählt, etwa die Wohnung ohne ihren Stellplatz, schlägt ein Hinweis die fehlende Einheit vor. Die Auswahl steht in der Adresse und bleibt beim Neuladen erhalten.

**Darstellung.** Im Bankbericht, in Tabelle 1 und in der Immobilienaufstellung stehen die Einheiten **je Erwerb** (Vorgabe), **je Einheit** oder **als ein Haus** zusammen. Einheiten ohne Erwerb bleiben bei „je Erwerb“ einzeln.

### Bankbericht

Der Bankbericht (PDF) umfasst genau die gewählten Einheiten, auch aus mehreren Objekten: einen Überblick mit Summen, je Position Adresse, Eigentümer, Kaufpreis, Nebenkosten, Wertbasis, Restschuld und LTV, danach Mieterträge und Cashflow des letzten vollen Jahres, Darlehen, Diagramme sowie Fotos und Grundrisse. Mieterdaten enthält er nicht. So rechnet er:

- **Kaufpreis:** Ist der ganze Erwerb gewählt, gelten Kaufpreis und Nebenkosten des Erwerbs, sonst die Kaufpreisanteile der Einheiten. Fehlen die Anteile, bleibt das Feld leer, und ein Hinweis nennt den Grund.
- **Darlehen:** Es erscheinen nur Darlehen, die mindestens eine gewählte Einheit finanzieren. Finanziert ein Darlehen auch andere Einheiten, zählt der Anteil der Auswahl; eine Fußnote nennt das ganze Darlehen. Vor dem Stichtag abgelöste Darlehen fehlen in der Liste.
- **Ertrag:** Beträge mit Bezug zur Einheit zählen voll, gemeinsame Kosten des Hauses nach Wohnfläche. Fehlt eine Wohnfläche, bleiben Kosten, Cashflow und DSCR leer.
- **Eigentümer:** Gehören die Einheiten einer Position verschiedenen Personen, stehen sie je Einheit.

Sind alle Einheiten eines Hauses gewählt, stimmen die Summen mit dem Objektbericht überein, den **Bankbericht (PDF)** auf der Objektseite direkt erstellt.

### Immobilienaufstellung

Mit der Selbstauskunft verlangen Banken meist eine Aufstellung aller Immobilien. Vermetris erstellt sie als PDF, Excel und CSV: je Position Anschrift, Eigentümer mit Anteil, Objektart, Baujahr, Wohnfläche, Grundstück, Verkehrswert, Kaltmiete im Monat, Kreditgeber, Restschuld, Rate, Zinssatz, Zinsbindung und Grundschuld, dazu eine Summenzeile. PDF und Excel führen zusätzlich jedes Darlehen einzeln auf. Die Aufstellung liefert die Werte für das Formular der Bank und ersetzt es nicht.

- **Umfang:** Sie enthält den ganzen Bestand, auch wenn oben nur einzelne Einheiten gewählt sind. Mit **Nur die gewählten Einheiten** wird sie auf die Auswahl begrenzt und trägt den Vermerk „Auszug“. Angemietete Einheiten und solche, deren erfasstes Eigentum vor dem Stichtag endet, fehlen; ein Hinweis nennt sie.
- **Neue Angaben:** **Baujahr** und **Grundstücksfläche** (ganzes Grundstück) stehen auf der Objektseite im Block „Kennzahlen“. Bleiben sie leer, gelten die Angaben am Erwerb. Die **Grundschuld** steht am Darlehen unter „Konditionen“; 0 bedeutet, dass keine eingetragen ist. Was noch fehlt, listet die Seite unter **Noch nicht erfasst** mit Link zum Nachtragen auf.
- **Summen:** Fehlt eine Angabe bei einer Position, bleibt die Summe dieser Spalte leer.
- **Verkehrswert:** Er folgt der eingestellten Wertbasis für den LTV; das Kürzel in Klammern nennt die Grundlage.
- **Darlehen für mehrere Einheiten:** Restschuld, Rate und Grundschuld stehen mit dem Anteil der Position. Finanziert das Darlehen Einheiten außerhalb der Aufstellung, nennt eine Fußnote den Gesamtbetrag. Getilgte Darlehen fehlen.
- **Nicht umlegbare Kosten:** Die Spalte mit den Kosten des Vorjahres lässt sich zuschalten. Übliche Formulare fragen nicht danach.

### Checkliste der Unterlagen

Die Checkliste zeigt zur Auswahl, welche Unterlagen Banken üblicherweise verlangen und ob sie **vorhanden** oder **veraltet** sind oder **fehlen**. Sie gilt zum gewählten Stichtag. Bei mehreren Objekten öffnest du jedes für sich.

| Unterlage | Üblicher Ort | Gilt als aktuell |
|---|---|---|
| Grundbuchauszug | Einheit oder Erwerb, bei einem ungeteilten Haus das Objekt | 3 Monate, änderbar |
| Kaufvertrag | Erwerb | unbegrenzt |
| Wohnflächenberechnung | Einheit | unbegrenzt |
| Grundriss | Einheit | unbegrenzt; eine geprüfte digitale Fassung zählt |
| Mietvertrag | Mietvertrag | laufender Vertrag |
| Wirtschaftsplan der WEG | Einheit | geltender Plan laut Erfassung |
| Jahresabrechnung der WEG | Einheit | letzte erfasste Abrechnung, höchstens zwei Kalenderjahre zurück |
| Teilungserklärung, Aufteilungsplan, Nachträge | Objekt | unbegrenzt |
| Protokolle der Eigentümerversammlung | Objekt | die letzten drei, das neueste höchstens 24 Monate alt |
| Energieausweis | Objekt | bis „Gültig bis“ |
| Flurkarte oder Lageplan | Objekt | unbegrenzt |
| Nachweis der Gebäudeversicherung | Objekt | 12 Monate, änderbar |
| Modernisierungen | Objekt | aus den erledigten Maßnahmen |

- **Suche:** Vermetris sucht an der Einheit, am Erwerb und am Objekt. Ein Grundbuchauszug am Erwerb gilt so für Wohnung und Stellplatz zugleich, ein Dokument am Objekt für alle seine Einheiten.
- **WEG:** Unterlagen der WEG erscheinen, wenn im Haus ein Miteigentumsanteil, ein Hausgeld, ein Wirtschaftsplan oder eine Jahresabrechnung erfasst ist.
- **Hochladen:** Der Knopf legt die Datei am üblichen Ort mit der richtigen Kategorie ab. Bei Unterlagen mit Frist ist das Datum des Dokuments nötig; ohne Datum gilt das Alter als unbekannt und die Unterlage als veraltet.
- **Vorhandene Dokumente:** Dateien unter „Sonstiges“ erkennt die Checkliste nicht. Ordne sie einmal über **Bearbeiten** in der Dokumentenliste der passenden Kategorie zu.
- **Nicht benötigt:** Damit nimmst du eine Unterlage für dieses Objekt, diesen Erwerb oder diese Einheit aus der Liste. **Nicht benötigte zeigen** holt sie zurück.

### Unterlagen als Paket

**Paket zusammenstellen** fasst Berichte und Unterlagen in einer ZIP-Datei zusammen. Vorher zeigt Vermetris alle Dateien, die infrage kommen; du wählst aus.

- **Inhalt:** Bankbericht, Immobilienaufstellung, Mietaufstellung, Banktabellen, die Liste der Modernisierungen und die gefundenen Dokumente der Checkliste. Auswahl, Stichtag, Darstellung und die Angaben zu Mieternamen und IBAN gelten wie auf der Seite eingestellt. Ein Inhaltsverzeichnis kommt immer dazu.
- **Vorauswahl:** Dateien mit Mieterdaten sind gekennzeichnet und nicht angehakt, ebenso veraltete Unterlagen. Ein Dokument, das für mehrere Einheiten gilt, liegt nur einmal im Paket.
- **Dateinamen:** Im Paket heißen Dokumente nach Art, Einheit oder Erwerbsdatum und Datum, nicht nach der hochgeladenen Datei. Objekt und Einheit erscheinen mit deiner Bezeichnung.
- **Keine Schwärzung:** Dokumente bleiben unverändert. Grundbuchauszug, Kaufvertrag und Protokolle können Namen anderer Personen enthalten. Soll die Bank eine geschwärzte Fassung bekommen, lade diese hoch.
- **Nachweis:** Vermetris vermerkt Zeitpunkt, Stichtag, Einheiten und Dateiliste jedes Pakets. Unter **Bisher erstellte Pakete** siehst du die letzten 20. Die ZIP-Datei selbst speichert Vermetris nicht.

### Energieausweis

Art, Endenergie, Effizienzklasse, Energieträger, Ausstellungsdatum und „Gültig bis“ trägst du auf der Objektseite im Reiter **Unterlagen** ein. Nach dem Ausstellungsdatum schlägt Vermetris den Ablauf nach zehn Jahren vor. Die Angaben stehen auch im Bankbericht.

### Banktabellen

Die Seite zeigt drei Tabellen: Finanzierung und Marktwert, Eigentum und Mietkonditionen sowie Adressen und Mieter. Das Kürzel ist die Bezeichnung der Einheit. Fehlt sie oder kommt sie doppelt vor, sperrt die Seite Excel und CSV, bis die Bezeichnung korrigiert ist; der Bankbericht bleibt möglich.

Tabelle 1 folgt der gewählten Darstellung. Tabellen 2 und 3 bleiben je Einheit; bei „je Erwerb“ sind sie nach Erwerb geordnet und haben eine Spalte **Erwerb**. Ein mitvermieteter Stellplatz erscheint bei seiner Wohnung. Der Marktwert folgt dem Bewertungsansatz der Einheit, sonst des Objekts, sonst des Bewertungsorts. Leerstand fließt mit der geschätzten Marktmiete ein und ist gekennzeichnet. Gemeinsame Darlehen werden nach dem Aufteilungsvorschlag verteilt und als anteilig markiert. Die IBAN des Empfangskontos aus dem Mietvertrag erscheint gekürzt, vollständig nur auf ausdrückliche Wahl.

Fehlt ein Wert, bleibt das Feld leer statt 0, und ein Hinweis nennt den Grund. Eine Restschuld, die nur ohne Standdatum gepflegt ist, gilt für einen früheren Stichtag als unbekannt; Restschuld und Verschuldungsgrad bleiben dann leer.

Der Download liefert alle drei Tabellen als Excel-Datei oder jede einzeln als CSV. Der Portfoliobericht (PDF) enthält die Tabellen mit gekürzter IBAN, Tabelle 1 je Erwerb.

### Portfoliobericht

Von der Übersicht aus umfasst der Portfoliobericht den ganzen Bestand. Unter **Unterlagen für die Bank** folgt er der Auswahl und trägt dann den Vermerk „Auszug: … von … Einheiten des Bestands“. Er ist so aufgebaut:
- **Kennzahlen** des Portfolios: Anschaffungskosten, Wertbasis (LTV), Restschuld, LTV, Soll-Kaltmiete und Cashflow des Jahres, DSCR und Nettorendite.
- **Erwerbe:** je Erwerb die Einheiten, Anschaffungskosten (Kaufpreis und Nebenkosten; bei Erbschaft oder Schenkung die AfA-Basis des Vorgängers), Wertbasis, Restschuld, LTV, Kapitaldienst und Jahresnettokaltmiete. Einheiten ohne Erwerb stehen einzeln mit „ohne Erwerb“.
- **Einheiten:** je Einheit Objekt, Erwerb, Fläche, Status (vermietet seit, gekündigt zum, Leerstand), Kaltmiete, Miete je m² und Rückstand zum Stichtag.
- **Entwicklung** (Diagramme), **Darlehen** nach Erwerb geordnet und die **Banktabellen**. Die Schätzung ist eine interne Orientierung, keine Wertermittlung.

### Mietaufstellung

Unter der Immobilienaufstellung steht die **Mietaufstellung** zum selben Stichtag und für dieselbe Auswahl: je Einheit Art, Wohnfläche, Mietpartei, Mietbeginn, Vertragsende oder Kündigung, Mietart (fest, Index- oder Staffelmiete), Kaltmiete, Kaltmiete je m², Nebenkostenvorauszahlung, Stellplatzmiete, letzte Mietänderung und Rückstand. Leere Wohnungen erscheinen mit „Leerstand seit“. Darunter stehen die Summen: vermietete und leere Einheiten, Leerstand nach Fläche, Kaltmiete, Jahresnettokaltmiete und Rückstände.

Mietparteien erscheinen standardmäßig als „Mietpartei 1, 2, …“. Die Namen kommen nur hinein, wenn **Mieternamen ausgeben** angehakt ist. Der Rückstand umfasst alle vor dem Stichtag fälligen Beträge, die bis zum Stichtag nicht gezahlt waren; am Stichtag selbst fällige Beträge gelten noch nicht als rückständig, und eine spätere Zahlung ändert die Aufstellung für einen früheren Stichtag nicht. Offene Beträge aus beendeten Verträgen derselben Einheit zählen mit, auch wenn die Einheit inzwischen leer steht oder neu vermietet ist; die Besonderheit nennt sie gesondert. Die Mietaufstellung gibt es als Excel-Datei und als PDF.

## Beleihung (LTV) und Wertbasis

Der LTV (Loan-to-Value, Beleihungsgrad) ist die Restschuld zum Stichtag geteilt durch eine Wertbasis. Welche Wertbasis verwendet wird, legt als Admin unter **Einstellungen → Kennzahlen** die Auswahl „Wertbasis für den LTV“ fest (Standard: „Bewertung bzw. Kaufpreis“).

- **Bewertung bzw. Kaufpreis (Standard):** neueste Bewertung bis zum Stichtag (Objektbewertung, sonst Summe der Einheitenwerte), sonst der Kaufpreis aus den Erwerben.
- **Ertragswert:** ein Gutachten, das am Stichtag höchstens 2 Jahre alt ist, hat Vorrang; sonst der Ertragswert = Jahresnettokaltmiete × Faktor (bzw. ÷ Rendite) aus dem Mietwert, objektweise nur, wenn alle Einheiten einen Ertragswert haben; sonst Bewertung, sonst Kaufpreis.

Jede LTV-Zahl zeigt ihre Grundlage direkt an der Zeile als Kürzel: **E** = Ertragswert, **G** = Gutachten, **B** = Bewertung, **K** = Kaufpreis (Details per Tooltip; unter Tabellen mit LTV steht die Legende). Die Startseiten-Kachel nennt die eingestellte Variante. Berichte und Exporte (Objekt- und Portfoliobericht, Banktabellen) zeigen das Kürzel am LTV und erklären in einer Fußnote die eingestellte Variante, die Rangfolge und die verwendeten Faktoren. Rendite und Kaufpreisfaktor rechnen unabhängig davon weiter mit Bewertung bzw. Kaufpreis.

## Zinsszenarien zum Ende der Zinsbindung

Unter **Finanzierung → Zinsszenarien** rechnet Vermetris durch, wie sich höhere Zinsen nach dem Ende der Zinsbindung auswirken. Voreingestellt sind Anschlusszinsen von 3, 4, 5 und 6 % und eine anfängliche Tilgung von 2 %; beides lässt sich ändern (bis zu sechs Zinssätze).

- **Anschlussraten je Darlehen:** Restschuld am Ende der Zinsbindung laut Darlehensplan und die Anschlussrate je Zinssatz (Restschuld × (Zinssatz + Tilgung) / 12), daneben die Veränderung zur heutigen Rate. Darlehen ohne erfasstes Zinsbindungsende oder mit schon erfasster Anschlusskondition (Zinsperiode nach dem Ende der Zinsbindung) bleiben unverändert. Ist die Zinsbindung bereits abgelaufen, rechnet das Szenario mit der heutigen Restschuld und erinnert daran, die neue Kondition zu erfassen.
- **Kapitaldienst und DSCR je Objekt und im Portfolio:** Jahreskapitaldienst aus den Monatsraten heute und in jedem Szenario, dazu die Kapitaldienstdeckung mit dem Ertrag des Vorjahres in beiden Sichten der Finanzierungsanalyse (Zahlungsfluss und Nettokaltmiete). Im Szenario enden alle Zinsbindungen gleichzeitig – der ungünstigste Fall.

Einzelheiten: Das Zinsbindungsende ist dasselbe wie in der Planansicht des Darlehens; nur wenn es abgelaufen ist und bereits eine neue Zinsperiode läuft, gilt deren Ende. Reicht eine erfasste Zinsperiode über das Zinsbindungsende hinaus, gilt sie als vereinbarte Anschlusskondition. In einer Ratenaussetzung rechnet der Kapitaldienst mit der regulären Rate. Die DSCR ist hier planbasiert (Raten × 12) und kann von der DSCR der Finanzierungsanalyse abweichen, die die tatsächlich gezahlten Raten verwendet. Im Portfolio zählt der Ertrag aller Objekte, auch ohne Darlehen. Finanziert ein Darlehen Einheiten mehrerer Objekte, steht es vollständig bei seinem Objekt; ein Hinweis nennt das. Doppelt eingegebene Zinssätze werden einmal gerechnet.

Die Übersicht gibt es auch als PDF. Sie ist eine Rechnung aus den erfassten Daten, keine Finanzierungsberatung; Angebote der Banken können abweichen.

## Szenarien: Prognose für die nächsten Jahre

Unter **Szenarien** sehen Sie, wie sich Überschuss, Restschuld und Wert in den nächsten 5 bis 30 Jahren entwickeln könnten, für den ganzen Bestand, ein Objekt oder eine Einheit. Drei Verläufe stehen nebeneinander: **Vorsichtig**, **Basis** und **Günstig**. Die Prognose beginnt mit dem nächsten vollen Kalenderjahr; vergangene Zahlungen kommen nicht vor.

- **Ergebnis:** Überschuss im ersten Jahr, schwächstes Jahr, Summe, Restschuld und Wert am Ende. Der Überschuss ist die Miete abzüglich Kosten, geplanter Maßnahmen, Zins und Tilgung, vor Steuern und vor eigener Rücklagenbildung.
- **Annahmen:** Inflation, Anschlusszins, Mieterhöhung, Kosten, Mietausfall, Leerstand und Wertentwicklung lassen sich je Szenario ändern, weitere Werte für alle Szenarien gemeinsam. Änderungen bleiben im Browser gespeichert; **Vorgaben wiederherstellen** verwirft sie. Die Inflation der nächsten Jahre folgt der Prognose der Bundesbank, danach dem Ziel der EZB. Die übrigen Vorgaben sind Annahmen und keine Vorhersage; prüfen Sie, ob sie zu Ihrem Bestand passen.
- **Was sich wann ändert:** Vertragsenden, Folgeverträge, vereinbarte Mietstufen, das Ende einer Zinsbindung mit alter und neuer Rate, getilgte Darlehen und geplante Maßnahmen. Über **Einzelheiten für** wählen Sie das Szenario für diese Liste, für Wert und Restschuld und für die Werte je Jahr.
- **Angenommen, weil nicht erfasst:** Fehlt eine Angabe, setzt Vermetris einen Richtwert ein und nennt ihn hier mit einem Link zur Eingabe. Was sich nicht annehmen lässt, steht unter **Nicht enthalten**.

So rechnet Vermetris:

- **Miete:** Kaltmiete und Stellplatz. Umlagefähige Kosten trägt der Mieter, sie mindern den Überschuss nur bei Leerstand und Inklusivmiete. Eine Pauschale gilt als kostendeckend.
- **Mieterhöhungen:** Indexmieten steigen mit der Inflation, frühestens zwölf Monate nach der letzten Änderung. Andere Mieten steigen nach vereinbarten Staffeln alle drei Jahre um den angenommenen Satz, höchstens bis zur Kappungsgrenze von 20 oder 15 %. Ob die ortsübliche Vergleichsmiete das zulässt, prüft Vermetris nicht. Eine schon aufgelaufene Indexsteigerung, die Sie noch nicht verlangt haben, steht unter **Möglich, aber nicht eingerechnet**.
- **Vertragsende:** Es gilt der schon erfasste Folgevertrag. Ohne ihn folgt der angenommene Leerstand und danach die hinterlegte Marktmiete, ersatzweise die letzte Miete. Unbefristete Verträge laufen weiter. Heute leer stehende Einheiten lassen sich von der Neuvermietung ausnehmen.
- **Kosten:** Wiederkehrende Kosten einschließlich Hausgeld steigen mit der Inflation und dem angenommenen Aufschlag. Reicht die erfasste Instandhaltung samt Zuführung zur WEG-Rücklage nicht an den Richtwert je m² heran, ergänzt Vermetris den Unterschied; für Eigentumswohnungen ohne erfasste Verwaltung gilt ein Richtwert je Wohnung. Beide Richtwerte folgen der Immobilienwertermittlungsverordnung (Stand 2026) und lassen sich ändern.
- **Geplante Maßnahmen:** offene Maßnahmen mit angenommenem Angebot, sonst mit Budget, abzüglich schon bezahlter Rechnungen, im gewählten Jahr.
- **Darlehen:** laut Darlehensplan bis zum Ende der Zinsbindung, danach mit der Rate wie in den Zinsszenarien. Erfasste Anschlusskonditionen haben Vorrang. Endet die Laufzeit mit einer Restschuld, nimmt Vermetris ebenfalls eine Anschlussfinanzierung an. Ein **Tilgungsersatz** mindert die Restschuld vorher um die erwartete Auszahlung; seine Beiträge mindern bis dahin den Überschuss. Ist die neue Rate niedriger als die bisherige, steigt der Überschuss, dafür dauert die Tilgung länger.
- **Wert:** Ausgangswert nach der eingestellten Wertbasis (siehe Beleihung), danach die angenommene Wertentwicklung.

Bei einer einzelnen Einheit zählen gemeinsame Hauskosten nach Wohnfläche und Darlehen für mehrere Einheiten nach Kaufpreisanteil. Die Szenarien sind eine Prognose auf Basis der Annahmen, keine Finanz- oder Steuerberatung.

## Zinsbescheinigung für private Darlehen

Für Darlehen mit **Kreditgeber-Art „privat“** kann Vermetris eine Jahresbescheinigung erstellen, die Sie als Darlehensnehmer (Eigentümer) dem privaten Darlehensgeber für dessen Steuererklärung ausstellen. Die Bescheinigung bescheinigt Fakten (gezahlte Zinsen und Tilgung, Restschuld); sie trifft **keine Aussage zum anzuwendenden Steuersatz** und ist keine Steuerberatung.

1. **Stammdaten:** Im Darlehensformular (Finanzierung → Darlehen) bei „Bank oder privat“ **privat** wählen. Dann erscheinen die optionalen Felder **Anschrift des Gläubigers** und **Vertragsdatum**; beide landen auf der Bescheinigung.
2. **Zahlungen erfassen:** Die gezahlten Raten tragen Sie im Darlehensdetail unter **Gezahlte Raten (Ist)** ein (oder sie entstehen aus Bankumsätzen). Zins und Tilgung je Zahlung entweder von Hand eintragen oder mit **„Aufteilung laut Plan übernehmen“** — es wird nie eine Aufteilung geschätzt. Zinsen zählen nach **Zahlungsdatum** (Zuflussprinzip): eine Zahlung am 02.01. zählt ins neue Jahr.
3. **Bescheinigung erstellen:** Im Darlehensdetail des privaten Darlehens im Block **Zinsbescheinigung** das Jahr wählen. Die Vorschau zeigt Darlehensgeber, Darlehensnehmer (Eigentümer laut Darlehenszuordnung zum 31.12. des Jahres bzw. am letzten Tag des Darlehens — im Feld prüfbar und änderbar), Objekt, Vertragsdatum, Darlehensbetrag, Zinssatz, die Summen (Zinsen, Tilgung, Zahlungen gesamt), die Restschuld zum 01.01. (vor einer Rate an diesem Tag) und zum 31.12. (mit Quelle „laut Plan“ bzw. „gepflegt“) und die Liste der Zahlungen.
4. **Hinweise:** Prüfungen wie „Zahlungen ohne Aufteilung – Zinsen unvollständig“, „keine Zahlungen erfasst“ oder eine Abweichung der Ist-Zinsen von den Planzinsen um mehr als 1 € erscheinen als Hinweise in der Vorschau und blockieren nicht. Sie erscheinen **nicht** im PDF; vor dem Erstellen fragt die Oberfläche „Trotzdem erstellen?“.
5. **PDF und Ablage:** Mit **„PDF herunterladen“** erhalten Sie die Bescheinigung als PDF (Titel „Bescheinigung über gezahlte Darlehenszinsen &lt;Jahr&gt;“, mit Briefkopf, Anschriftfeld für Fensterumschläge, den gezahlten Zinsen, Darlehensdaten, Zahlungsliste mit Summen, dem Hinweis, dass kein Steuerabzug vorgenommen wurde, und einem Unterschriftsfeld). Ein Jahr mit monatlichen Raten passt auf eine Seite. Als Absender steht der Darlehensnehmer mit der beim Eigentümer hinterlegten Anschrift. Ohne Tilgungsplan nennt das PDF nur die zuletzt erfasste Restschuld, ohne Stichtag. Mit **„Als Dokument ablegen“** wird das PDF als Dokument (Kategorie „Zinsbescheinigung“) am Darlehen abgelegt und im Audit-Protokoll vermerkt.

## DATEV-Buchungsstapel

Als Admin unter **Bankumsätze → DATEV-Export** ein Bankkonto und einen Monat wählen. Die Vorschau verwendet bestätigte Zuordnungen zum Bankbuchungstag. Sie zeigt die Buchungszeilen, die erfassten EUR-Bankbewegungen und separat die ausgelassenen Anteile. Mehrdeutige Ausgabenteilzahlungen und Rücklastschriften mit ungeklärtem Gegenkonto erscheinen unter den ausgelassenen Anteilen. Ein Beispielstapel mit synthetischen Mietzahlungen, Betriebskosten, einer Reparatur und einer Rücklastschrift ist direkt auf der Seite verfügbar.

Berater- und Mandantennummer, Sachkontenlänge und Bank-Sachkonto aus dem DATEV-Bestand eintragen. Die Gegenkonten je Buchungsgruppe ergänzen und eventuelle Auslassungen prüfen. Der Download liefert den angezeigten Monatsstapel als `EXTF_*.csv` für **DATEV Rechnungswesen → Stapelverarbeitung**. Die Datei ist für EUR und ein kalendergleiches Wirtschaftsjahr ausgelegt. Der Export liefert die optionalen Header-Felder für Diktatkürzel (18) und Sachkontenrahmen (27) leer. Vor dem ersten Import den Kontenrahmen, die Kontenfunktionen und die Kontenzuordnung im DATEV-Zielbestand prüfen. Ein erneuter Download enthält den ganzen angezeigten Stapel. Beim erneuten Import auf Doppelbuchungen achten. [DATEV-Import](https://developer.datev.de/de/file-format/details/datev-format/importexport)

## Datensicherung

Unter **Einstellungen → Datensicherung** richtet der Admin die verschlüsselte Sicherung ein (restic): Sicherungspasswort erzeugen,
**Notfallblatt herunterladen und ausdrucken**, dann ein Ziel hinzufügen und „Verbinden“. Ohne das Passwort vom Notfallblatt ist keine
Wiederherstellung möglich.

Mögliche Ziele:

- **Lokaler Ordner** (USB-Platte, eingehängtes NAS): absoluter Pfad, wie ihn das Backend sieht – bei Docker nur `/sicherung`
  (= `VERMETRIS_SICHERUNG_ORDNER` in der `.env`), sonst sieht der Container den Mount nicht.
- **WebDAV / Nextcloud**: Adresse, Benutzer, App-Passwort, Ordner auf dem Server.
- **Netzwerkfreigabe (SMB/NAS)**: Server (Hostname oder IP), Port (Standard 445), Freigabe, Unterordner, Benutzer, optional Domäne,
  Passwort. Vermetris spricht das NAS direkt über SMB an – kein Einhängen auf dem Rechner nötig, daher auch im Docker-Container
  komfortabel nutzbar. SMB nur im eigenen Netz verwenden; die Sicherung selbst ist verschlüsselt.

Danach Zeitplan einschalten, „Jetzt sichern“ und „Sicherung prüfen“ ausführen. „Prüfen“ kontrolliert jedes Ziel inklusive
Probe-Wiederherstellung. Die echte Wiederherstellung geht nur per Kommandozeile (Notfallblatt nötig):
[Backup und Wiederherstellung](backup-restore.md).

**Fehlersuche SMB/NAS:** Erreichbar vom Mac, aber nicht aus Vermetris? Unter Docker am besten die **IP-Adresse** des NAS
als Server eintragen (z. B. `192.168.1.10`) – Namen wie `nas.local` oder NetBIOS-Namen löst der Container meist nicht auf.
Prüfung im Container: `docker compose exec backend getent hosts <Name>` und
`docker compose exec backend python -c "import socket; socket.create_connection(('<IP>', 445), 5); print('ok')"`.
„Kein SMB2/SMB3“: SMB2/SMB3 auf dem NAS aktivieren. Details: [Datensicherung und Wiederherstellung](backup-restore.md).

## Seiten anpassen

Die Hauptseiten – Startseite, Objekt, Einheit, Erwerb, Vertrag, Bank und Finanzierung – bestehen aus Blöcken (z. B. „Einheiten“, „Erwerbe“, „Darlehen“). Jeder Block lässt sich **einklappen**: Über die Pfeil-Schaltfläche rechts in der Titelzeile bleibt nur die Überschrift stehen, ein erneuter Klick klappt den Block wieder auf. Lange Seiten verteilen ihre Blöcke auf [Reiter](#navigation-und-darstellung).

Über den Knopf **„Anordnen“** oben rechts im Seitenkopf wechseln die Blöcke in den Anordnen-Modus: Jeder Block bekommt einen Griff (⠿). Damit lässt sich der Block mit der Maus, per Touch oder per Tastatur verschieben (Griff fokussieren, Leertaste zum Anheben, Pfeiltasten zum Verschieben, Leertaste zum Ablegen). **„Fertig“** beendet den Modus, **„Standard wiederherstellen“** setzt die Reihenfolge auf den Auslieferungszustand zurück. Außerhalb des Modus ist nichts verschiebbar. Verschieben lassen sich die Blöcke innerhalb ihres Reiters.

Reihenfolge und eingeklappte Blöcke werden **pro Benutzer auf dem Server gespeichert** und gelten damit an jedem Gerät gleich. Neu hinzugekommene Blöcke erscheinen an ihrer üblichen Position; Blöcke, die es nicht mehr gibt, werden ignoriert. Mehrspaltige Bereiche (z. B. Kachelreihen) sind jeweils ein einzelner Block.

## Vor dem ersten echten Datenimport

- Prüfen Sie die Anmeldung, die Abmeldung und den erneuten Aufruf geschützter Seiten.
- Erstellen Sie eine vollständige restic-Sicherung auf einem externen Sicherungsziel und prüfen Sie sie.
- Stellen Sie die Daten auf einem getrennten Testsystem wieder her und dokumentieren Sie die Wiederherstellung.

## Was tun bei einem Problem?

- Weboberfläche nicht erreichbar: `docker compose ps` und `docker compose logs --tail=100 web backend` prüfen.
- Backend verweigert Start: `.env`-Login-Schlüssel und Alembic-Migrationsstand prüfen; nie durch Abschalten des Login-Schutzes umgehen.
- Dokumente nicht abrufbar: Bind-Mount und `VERMETRIS_DOCUMENTS_DIR` prüfen, insbesondere bei NAS.
- Zustand vor fehlerhaftem Update wiederherstellen: [Backup/Restore](backup-restore.md); nie Datenbank alleine austauschen.
- Wiederholte 401/403-Antworten: neu anmelden; bei 403 zusätzlich Cookie/CSRF-/HTTPS-Konfiguration prüfen.

Weiterführend: [Pi-Installation und Update](pi-betrieb.md), [Backup und Wiederherstellung](backup-restore.md), [Systemdiagnose](betrieb-diagnose.md).
