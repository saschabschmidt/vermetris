// Aufteilung der langen Seiten in Reiter, überall in derselben Reihenfolge.
import type { BlockReiter } from "../design";

export const EINHEIT_REITER: BlockReiter[] = [
  { id: "ueberblick", titel: "Überblick", bloecke: ["offen", "stammdaten", "zaehler", "anmietung", "vertraege", "eigentum"] },
  { id: "ergebnis", titel: "Einnahmen und Kosten", bloecke: ["bewirtschaftung", "ueberschuss", "mietentwicklung", "weg", "ruecklagen"] },
  { id: "wert", titel: "Finanzierung und Wert", bloecke: ["finanzierung", "rendite", "finanzierungsverlauf", "bewertung", "mietwert"] },
  { id: "unterlagen", titel: "Unterlagen", bloecke: ["dokumente", "grundriss", "bilder"] },
];

export const OBJEKT_REITER: BlockReiter[] = [
  { id: "ueberblick", titel: "Überblick", bloecke: ["kennzahlen", "einheiten", "erwerbe", "eigentum"] },
  { id: "ergebnis", titel: "Einnahmen und Kosten", bloecke: ["ueberschuss", "mietentwicklung", "bewirtschaftung", "ruecklagen"] },
  { id: "wert", titel: "Finanzierung und Wert", bloecke: ["rendite", "finanzierungsverlauf", "bewertung", "mietwert"] },
  { id: "unterlagen", titel: "Unterlagen", bloecke: ["dokumente", "energieausweis", "bilder"] },
];

export const ERWERB_REITER: BlockReiter[] = [
  { id: "ueberblick", titel: "Überblick", bloecke: ["eckdaten", "einheiten", "nebenkosten"] },
  { id: "wert", titel: "Finanzierung und Wert", bloecke: ["darlehen", "finanzierungsverlauf", "rendite"] },
  { id: "unterlagen", titel: "Unterlagen", bloecke: ["dokumente"] },
];

export const VERTRAG_REITER: BlockReiter[] = [
  { id: "ueberblick", titel: "Überblick", bloecke: ["uebersicht", "konditionen", "parteien", "mietart", "empfangskonto"] },
  { id: "mietkonto", titel: "Mietkonto", bloecke: ["mietkonto", "mahnvorgaenge"] },
  { id: "betriebskosten", titel: "Betriebskosten", bloecke: ["betriebskosten"] },
  { id: "kaution", titel: "Kaution", bloecke: ["kaution"] },
  { id: "uebergabe", titel: "Übergabe", bloecke: ["uebergabe"] },
  { id: "unterlagen", titel: "Unterlagen", bloecke: ["dokumente"] },
];

export const START_REITER: BlockReiter[] = [
  { id: "aktuell", titel: "Aktuell", bloecke: ["kacheln", "offene-posten"] },
  { id: "ergebnis", titel: "Einnahmen und Kosten", bloecke: ["ueberschuss", "bewirtschaftung", "ruecklagen"] },
  { id: "rendite", titel: "Rendite", bloecke: ["rendite"] },
  { id: "eigentuemer", titel: "Eigentümer", bloecke: ["eigentuemer-abrechnung", "eigentuemer-auswertung"] },
];

/** Die Unterlagen für die Bank und Zinsszenarien sind eigene Seiten mit derselben Leiste. */
export const FINANZIERUNG_REITER: BlockReiter[] = [
  { id: "darlehen", titel: "Darlehen", bloecke: ["kacheln", "darlehen", "darlehensgruppen"] },
  { id: "beleihung", titel: "Beleihung", bloecke: ["beleihung"] },
  { id: "verlauf", titel: "Verlauf", bloecke: ["restschuld", "zinsbindung", "dscr"] },
  { id: "bankunterlagen", titel: "Unterlagen für die Bank", bloecke: [], pfad: "/finanzierung/bankunterlagen" },
  { id: "zinsszenarien", titel: "Zinsszenarien", bloecke: [], pfad: "/finanzierung/zinsszenario" },
];

/** Dieselbe Leiste auf den eigenen Seiten: Die übrigen Reiter führen zurück zur Finanzierung. */
export const FINANZIERUNG_LEISTE = FINANZIERUNG_REITER.map((r) => ({ ...r, pfad: r.pfad ?? `/finanzierung?reiter=${r.id}` }));
