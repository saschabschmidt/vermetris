# Design-System Vermetris

Grundlage für alle neuen Seiten (Richtung D aus den Entwürfen). Lebende Referenz im Browser: `/design`.

Für Logo, Bildmarke und Icons gilt die [kurze Markenrichtlinie](marke.md).

## Prinzipien
- **Dicht, aber zugänglich:** Tabellen statt Karten, umschaltbare Dichte (`standard` / `kompakt`).
- **Hell und dunkel gleichwertig:** Themen über `data-theme`, Neue starten hell.
- **Farbe trägt Bedeutung, nie allein:** Status immer mit Text (`StatusAnzeige`).
- **Beträge in Festbreitenschrift**, deutsches Format, negatives Minus als „−“.
- **Keine externen Anfragen:** keine Webfonts aus dem Netz (DSGVO).

## Verwendung
```tsx
import { Button, Panel, Tabelle, useDarstellung } from "../design";

const { attribute } = useDarstellung();
return <div {...attribute} className="bg-bg text-ink font-sans">…</div>;
```

Farben als Tailwind-Klassen: `bg-bg`, `bg-surface`, `bg-raised`, `border-line`, `text-ink`, `text-muted`,
`bg-accent`, `text-accent-ink`, `text-ok`, `text-warn`, `text-info`, `text-note`, `text-danger`, `bg-sel`.
Werte stehen in `tokens.css`.

## Bausteine
| Baustein | Zweck |
| --- | --- |
| `Button` | Varianten `primaer`, `sekundaer`, `leise`, `gefahr`; Größen `klein`, `normal` |
| `StatusAnzeige` | bezahlt, offen, teilweise, überzahlt, Hinweis |
| `Betrag`, `Datum` | formatierte Werte |
| `Kennzahl`, `Fortschritt` | Kennzahl-Kacheln und Balken |
| `Feld`, `Eingabe`, `BetragEingabe`, `Auswahl` | Formulare mit Hinweis und Fehler |
| `Hinweis` | Meldungen im Seitenfluss (info, warnung, fehler, erfolg) |
| `Panel`, `Tabelle`, `Dialog` | Struktur; bei offenem `Dialog` fragt die App vor „Zurück“ nach (abschaltbar mit `ohneVerlustschutz`) |
| `VermetrisLogo` | Wort-Bild-Marke und Bildmarke im gewählten App-Thema |

Die früheren Komponenten unter `src/components/ui` sind mit der neuen Finanzierungsseite (5.2) entfallen; alle Seiten nutzen das Design-System.

## Diagramme

SVG-Attribute und Recharts-Props/Inline-Styles verwenden **direkt** `var(--vm-…)`, nicht `var(--color-…)`.
Die Tailwind-Aliasse aus `@theme inline` sind für Utility-Klassen gedacht; sie werden nicht zuverlässig im lokalen
`data-theme`-Scope aufgelöst. `diagramme.ts` bündelt Achsentext und Tooltip-Stile. Raster verwenden
`--vm-diagramm-raster`, Texte `--vm-muted`/`--vm-ink`, Reihen `--vm-reihe-1` bis `--vm-reihe-8`.
Die bestehende Reihenfolge bleibt erhalten; Datenmarkierungen sollen mindestens 3:1 gegen die Panel-Oberfläche,
normaler Text mindestens 4,5:1 erreichen. Transparenz allein ist keine ausreichende Kennzeichnung:
Prognosebalken haben eine gestrichelte, deckende Kontur, Planersatz eine Schraffur und Zeitreihen Strichmuster.
Die Tabellenalternativen und die Unterscheidung von fehlenden Werten und echten Nullen bleiben erhalten.
