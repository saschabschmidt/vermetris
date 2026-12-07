# Index- und Staffelmiete, Verbraucherpreisindex

Stand: 23.11.2026. Vermetris rechnet und erinnert; die Erklärung an den Mieter schickt der Vermieter. Keine Rechtsberatung.

## Mietart am Vertrag

| Mietart | Rechtsgrundlage (Wohnraum) | In Vermetris |
| --- | --- | --- |
| Standard | – | Konditionen wie bisher |
| Indexmiete | § 557b BGB | Ausgangsindex (Monat, Wert, Basisjahr) am Vertrag; Vorschlag und Übernahme von Anpassungen |
| Staffelmiete | § 557a BGB | Staffeln als künftige Kaltmieten; Prüfung „mindestens ein Jahr unverändert“ |

Nebenkosten: Vorauszahlung mit Abrechnung, Betriebskostenpauschale oder Inklusiv-/Bruttomiete. Bei Pauschale und Inklusivmiete weist Vermetris darauf hin, dass Heizung und Warmwasser nach der Heizkostenverordnung in der Regel verbrauchsabhängig abzurechnen sind.

## Regeln der Indexanpassung (Wohnraum)

- Die Miete muss – von Erhöhungen nach §§ 559 bis 560 abgesehen – jeweils mindestens **ein Jahr unverändert** bleiben (§ 557b Abs. 2 BGB).
- Geltend gemacht wird die Änderung durch **Erklärung in Textform**. Anzugeben sind die eingetretene Änderung des Preisindex sowie die jeweilige Miete oder die Erhöhung in einem Geldbetrag (§ 557b Abs. 3 BGB).
- Die geänderte Miete ist mit **Beginn des übernächsten Monats nach Zugang** zu zahlen.
- Neue Miete = bisherige Nettokaltmiete × neuer Index ÷ Bezugsindex (Bezug: letzte Anpassung, sonst Ausgangsindex laut Vertrag). Nebenkosten bleiben unverändert.
- Eine Erhöhung auf die Vergleichsmiete (§ 558 BGB) ist bei Indexmiete ausgeschlossen.
- **Entwurf Mietrecht II (2026):** In Gebieten mit Landesverordnung soll der Teil einer jährlichen Indexsteigerung über 3 % nur zur Hälfte zählen. Stand November 2026 nicht in Kraft; Vermetris weist darauf hin und rechnet nach geltendem Recht.

## Verbraucherpreisindex eintragen

Quelle: Statistisches Bundesamt, GENESIS-Online, Tabelle 61111-0002 (Verbraucherpreisindex für Deutschland, Monate), derzeit Basis 2020 = 100.

- **Von Hand:** in der Oberfläche oder per `PUT /api/index/vpi/JJJJ-MM-01` mit `{"wert": 122.6, "basisjahr": 2020}`.
- **Per n8n:** In der `.env` auf dem Pi `VERMETRIS_INDEX_TOKEN` setzen (mindestens 32 Zeichen, zufällig). Der Token erlaubt **nur** das Eintragen von Indexwerten (`PUT /api/index/vpi/{monat}` und `POST /api/index/vpi` mit einer Liste), kein Lesen und keine anderen Daten.

```http
PUT /api/index/vpi/2026-10-01
Authorization: Bearer <VERMETRIS_INDEX_TOKEN>
Content-Type: application/json

{"wert": 123.4, "basisjahr": 2020}
```

- **Automatisch bei GENESIS-Online:**
  - Token: Den persönlichen API-Token aus dem eigenen GENESIS-Konto (je Installation ein eigenes Konto, nie ins Repository) unter
    **Einstellungen → Verbraucherpreisindex** eintragen. Er wird verschlüsselt gespeichert (`VERMETRIS_GEHEIM_SCHLUESSEL`) und nie wieder angezeigt.
  - „Jetzt abrufen (Vorschau)“ zeigt neue, unveränderte und abweichende Monatswerte. Gespeichert wird erst mit „… neue Werte übernehmen“.
  - Von Hand wird standardmäßig ab 2010 abgerufen; das Startjahr ist wählbar (frühestens 1991). Der automatische Abruf holt nur die letzten Jahre.
  - Ohne gespeicherten Token lässt sich ein Token nur für einen Abruf verwenden (nicht gespeichert, nicht protokolliert).
  - Automatisch: ab dem 16. eines Monats einmal täglich, bis der Wert des Vormonats vorliegt. Jeder Abruf steht im Protokoll.
  - Vorsichtig: Vorhandene Werte werden **nie überschrieben** (Abweichungen werden nur gemeldet). Erkennt Vermetris Spalten oder
    Basisjahr nicht eindeutig, wird nichts gespeichert und die Meldung nennt die ersten Spalten der Antwort.
  - Technisch: `POST https://genesis.destatis.de/genesisWS/rest/2020/data/tablefile`, Token im Kopf `username`, Format `ffcsv`.
  - Quelle: © Statistisches Bundesamt (Destatis), Datenlizenz Deutschland – Namensnennung – Version 2.0.

## Welcher Wert war veröffentlicht?

Endgültige Monatswerte erscheinen erfahrungsgemäß etwa Mitte des Folgemonats (vorläufige Werte früher). Vermetris nutzt
eine **Faustregel**: Bis zum 9. eines Monats gilt der Vorvormonat als neuester veröffentlichter Wert, ab dem 20. der Vormonat,
dazwischen ist beides möglich.

- **Vertragsschluss:** Am Vertrag lässt sich der Tag des Vertragsschlusses erfassen. Liegt der Ausgangsmonat danach, weist
  Vermetris darauf hin, dass dieser Wert damals voraussichtlich noch nicht veröffentlicht war. Maßgeblich bleibt der Monat laut Vertrag.
- **Erklärung:** Für eine Anpassung nimmt Vermetris nur Werte bis zum voraussichtlich veröffentlichten Monat zum Zugang der Erklärung.
  Liegt der Wert im unsicheren Zeitraum, erscheint ein Hinweis, die Veröffentlichung vor dem Versand zu prüfen.

## Neues Basisjahr (Umbasierung)

Destatis stellt den Verbraucherpreisindex regelmäßig (etwa alle fünf Jahre) auf ein neues Basisjahr um, zuletzt mit dem
Berichtsmonat Januar 2023 von 2015 auf 2020. Danach gibt es die Werte auf alter Basis nicht mehr.

- Werte werden je Basisjahr gespeichert; ein neues Basisjahr ist eine eigene Reihe.
- Gerechnet wird die **prozentuale Veränderung** – beide Werte aus derselben, der neuesten verfügbaren Basis.
- Steht der Ausgangswert laut Vertrag (oder der letzten Anpassung) auf alter Basis, nimmt Vermetris den Wert desselben Monats
  auf der neuen Basis und schreibt das in Hinweis und Erklärungstext. Fehlt dieser Wert, rechnet Vermetris nicht.
- Stellt eine Klausel auf **Punkte** statt Prozent ab, bitte die Vertragsklausel prüfen; das rechnet Vermetris nicht um.

## Indexanpassung im Vertrag

**Indexanpassung prüfen** öffnet einen gemeinsamen Dialog für neue Anpassungen, historische Nachträge und Berichtigungen.
Bei ausgewähltem Basisjahr verwendet der Vorschlag die passenden Indexwerte aus dem Datenbestand. Einzelne Indexwerte können
im selben Dialog eingetragen werden. Ein leeres Basisjahr wählt für neue Anpassungen die verfügbare Reihe zum Indexmonat.

Die Vorschau zeigt die berechnete und die geltend gemachte Nettokaltmiete. **Nettokaltmiete auf volle Euro abrunden** rundet den
zu übernehmenden Betrag ab. Die geltend gemachte Nettokaltmiete oder die monatliche Änderung lassen sich direkt eingeben.
Bei einer neuen Erhöhung kann der geltend gemachte Betrag zwischen bisheriger und berechneter Kaltmiete liegen.
Der Erklärungstext und die Mietkondition verwenden den geltend gemachten Betrag. Eine spätere Anpassung verwendet
diese Kaltmiete und den Indexmonat der gespeicherten Anpassung als Ausgangspunkt.

## Historische Indexanpassungen

Im gemeinsamen Dialog öffnet **Historischen Nachtrag erfassen** die Eingabe für das Wirksamkeitsdatum,
das damalige Basisjahr, die zwei Indexmonate und Punktwerte sowie die bisherigen und festgesetzten Nettokaltmieten.
Das Zugangsdatum kannst du ergänzen, wenn es bekannt ist. Die Vorschau zeigt die Auswirkung auf die Konditionen.
Bei einer Rechendifferenz erfasst Vermetris den festgesetzten Betrag aus der damaligen Erklärung.

Eine bereits erfasste Anpassung lässt sich in der Historie über **Berichtigen** für dasselbe Wirksamkeitsdatum korrigieren.
Eine passende Kondition wird verknüpft. Falls eine Änderung bereits zugeordnete Forderungen betrifft, speichert Vermetris die Originalangaben
und weist im Mietkonto auf die fehlende passende Kondition hin.

Für den nächsten Berechnungsvorschlag gilt der neue Indexmonat der letzten Anpassung vor dem vorgesehenen Wirksamkeitstermin.
Beim Basiswechsel wird genau dieser Monat auf der neuen Reihe nachgeschlagen. Beispiel mit fiktiven Werten: Die Anpassung
zum November 2022 verwendete den Augustindex von 110,2 auf Basis 2015 und setzte die Miete auf 1.044,50 € fest.
Beim späteren Vorschlag mit Index 112,0 auf Basis 2020 zählt der Augustwert derselben Reihe von 104,6.
Das ergibt 1.044,50 € × 112,0 ÷ 104,6 = 1.118,39 €.

## Andere Indizes (später)

Bei **Wohnraum** lässt § 557b Abs. 1 BGB nur den vom Statistischen Bundesamt ermittelten Preisindex für die Lebenshaltung
aller privaten Haushalte in Deutschland zu – das ist der Verbraucherpreisindex. Andere Indizes kommen für Gewerbe-, Stellplatz-
oder Pachtverträge in Frage (Preisklauselgesetz). Die Auswahl eines anderen Index ist für später vorgemerkt.
