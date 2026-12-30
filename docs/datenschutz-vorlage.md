# Vorlage: Datenschutzerklärung für Self-Hosting-Betreiber

Mustertext für Betreiber von vermetris, die ihre Mieter, Eigentümer und sonstige
Betroffene informieren müssen (Art. 13 bei direkter Erhebung, Art. 14 bei
indirekter Erhebung — z. B. Daten vom Vormieter, Makler oder Grundbuch).
**Keine Rechtsberatung:** Platzhalter `<…>` ausfüllen, Zwecke und Datenflüsse an
die eigene Installation anpassen und vor Veröffentlichung durch einen
Datenschutzjuristen prüfen lassen.

---

## Datenschutzerklärung

**Verantwortlicher:** `<Name, ladungsfähige Anschrift, E-Mail>`
**Datenschutzkontakt:** `<E-Mail>`

### 1. Zwecke und Rechtsgrundlagen der Verarbeitung (Art. 13 Abs. 1 lit. c, d)

Wir verarbeiten personenbezogene Daten mit vermetris (selbst gehostet auf
`<Server/Standort>`) zu folgenden Zwecken:

| Zweck | Daten | Rechtsgrundlage |
| --- | --- | --- |
| Durchführung und Abwicklung der Mietverträge (Miete, Nebenkosten, Kaution, Zahlungen, Mahnwesen) | Name, Anschrift, Kontaktdaten, Vertragsdaten, Bankverbindung, Zahlungsdaten | Art. 6 Abs. 1 lit. b DSGVO |
| Erfüllung gesetzlicher Pflichten (z. B. steuerliche Aufbewahrung, Abgaben) | Vertrags- und Buchhaltungsdaten | Art. 6 Abs. 1 lit. c DSGVO |
| Verwaltung des Eigentums (Eigentumsanteile, Erwerbe, Bewertungen, steuerliche Zuordnung je Beteiligtem) | Eigentümerdaten, Kaufvertragsdaten | Art. 6 Abs. 1 lit. b, lit. c DSGVO |
| Indexmiete (§ 557b BGB) | VPI-Daten von Destatis (keine Mieterdaten); übermittelt werden außerdem das kontobezogene API-Token des Betreibers und Verbindungsmetadaten (VVT V8) | Art. 6 Abs. 1 lit. b DSGVO |
| Sicherung und Wiederherstellung (restic, verschlüsselt) | alle oben genannten Daten in verschlüsselten Archiven | Art. 6 Abs. 1 lit. b, lit. f DSGVO |
| Bankbericht an das Kreditinstitut (Banktabellen, Portfolio-Bankbericht) | Mieternamen (Tabelle 3), Empfangskonto/IBAN (Tabelle 2), Beträge | Vorschlag: Art. 6 Abs. 1 lit. f DSGVO — Abwägung dokumentieren, **Jurist** |
| DATEV-Buchungsstapel an die Steuerberatung | Buchungsdaten, Personenbezüge | Vorschlag: Art. 6 Abs. 1 lit. c DSGVO — **Jurist** |

Bei Verarbeitungen auf Grundlage von Art. 6 Abs. 1 lit. f nennen wir die
verfolgten berechtigten Interessen (Art. 13 Abs. 1 lit. d): `<…>`. Ist die
Bereitstellung personenbezogener Daten gesetzlich oder vertraglich
vorgeschrieben, weisen wir darauf hin und teilen die möglichen Folgen einer
Nichtbereitstellung mit (Art. 13 Abs. 2 lit. e): `<…>`.

### 2. Empfänger (Art. 13 Abs. 1 lit. e)

- `<WebDAV-/Backup-Anbieter, falls genutzt — mit AVV nach Art. 28 DSGVO>`
- Statistisches Bundesamt (Destatis, GENESIS) — nur Indexdaten; übermittelt werden außerdem das kontobezogene API-Token des Betreibers und Verbindungsmetadaten (Zwecktabelle oben, VVT V8)
- Kreditinstitut `<Name>` — Bankbericht, Banktabellen, Immobilienaufstellung (Eigentümer), Mietaufstellung und Portfoliobericht, einzeln oder als Paket mit ausgewählten Dokumenten (`app/services/bankpaket.py`, `app/services/bankauswahl.py`, `app/services/banktabellen.py`, `app/services/immobilienaufstellung.py`)
- Steuerberatung `<Name>` — DATEV-Buchungsstapel (`/datev`, nur Admin)
- `<weitere Empfänger, z. B. Hausverwaltung>`

### 3. Drittlandtransfer (Art. 13 Abs. 1 lit. f)

`<Kein Drittlandtransfer / oder: Empfänger in <Land> auf Grundlage von <Angemessenheitsbeschluss / EU-US DPF / SCC + TIA — bei Übermittlung auf Grundlage geeigneter Garantien (Art. 46) angeben, wo eine Kopie der Garantien erhältlich ist>>`

### 4. Speicherdauer (Art. 13 Abs. 2 lit. a)

Daten werden gelöscht, sobald der Zweck entfällt, außer gesetzliche
Aufbewahrungspflichten bestehen (z. B. § 257 HGB, § 147 AO — Fristen mit
Steuerberater abstimmen). Das betriebliche Löschkonzept mit Fristen je
Datenklasse liegt beim Betreiber. Gelöschte Dokumente werden nach
`<Frist, z. B. 30 Tagen>` endgültig entfernt; Sicherungen nach
restic-Aufbewahrungsregeln.

### 5. Betroffenenrechte (Art. 13 Abs. 2 lit. b, c)

Sie haben das Recht auf Auskunft (Art. 15), Berichtigung (Art. 16), Löschung
(Art. 17), Einschränkung der Verarbeitung (Art. 18), Datenübertragbarkeit
(Art. 20, soweit einschlägig) und Widerspruch (Art. 21). Anträge richten Sie
formlos an den Datenschutzkontakt; Antwort in der Regel binnen eines Monats.
**Beschwerderecht (Art. 77 DSGVO):** zuständige Datenschutz-Aufsichtsbehörde —
in Deutschland die Landesbehörde des Sitzes des Verantwortlichen (`<Behörde>`);
Sie können sich auch bei der Aufsichtsbehörde Ihres gewöhnlichen Aufenthaltsorts,
Ihres Arbeitsplatzes oder des Ortes des mutmaßlichen Verstoßes beschweren
(Art. 77 Abs. 2).

### 6. Art. 14 — indirekte Erhebung

Werden Daten nicht direkt bei der betroffenen Person erhoben (z. B. vom
Vormieter, Makler, Grundbuch), informieren wir spätestens **binnen eines Monats
ab Erlangung der Daten** (Art. 14 Abs. 3), bei erster Kommunikation oder bei
Weitergabe an Dritte — je nachdem, was zuerst eintritt — über die **konkreten
Datenkategorien und die Quelle** (bei öffentlich zugänglichen Quellen mit
entsprechendem Hinweis) sowie die Punkte 1–5.

### 7. Minderjährige

Daten Minderjähriger (z. B. minderjähriger Mieter oder Vertragsparteien mit
gesetzlichem Vertreter) werden wie sonstige personenbezogene Daten verarbeitet;
bei Anträgen prüfen wir die Vertretung. (Art. 8 DSGVO ist nicht einschlägig,
da sich vermetris nicht direkt an Kinder richtet.)
