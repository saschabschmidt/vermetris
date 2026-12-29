// Häufige Eingaben, von jeder Seite aus über „Erfassen“ und die Befehlspalette erreichbar.
export type ErfassenArt = "mietzahlung" | "ausgabe" | "dokument" | "massnahme";

export type ErfassenPunkt = { titel: string; befehl: string; stichworte: string } & ({ art: ErfassenArt } | { pfad: string });

export const erfassenPunkte: ErfassenPunkt[] = [
  { art: "mietzahlung", titel: "Mietzahlung", befehl: "Mietzahlung erfassen", stichworte: "neu miete zahlung buchen eingang" },
  { art: "ausgabe", titel: "Ausgabe", befehl: "Ausgabe erfassen", stichworte: "neu rechnung kosten beleg" },
  { art: "dokument", titel: "Dokument", befehl: "Dokument ablegen", stichworte: "neu erfassen hochladen upload datei pdf unterlagen" },
  { pfad: "/vertraege/neu", titel: "Mietvertrag", befehl: "Mietvertrag anlegen", stichworte: "neu erfassen mieter vermieten" },
  { art: "massnahme", titel: "Instandhaltung", befehl: "Maßnahme anlegen", stichworte: "neu erfassen reparatur schaden handwerker" },
  { pfad: "/erwerbe/neu", titel: "Erwerb", befehl: "Erwerb erfassen", stichworte: "neu kauf kaufvertrag erbschaft schenkung" },
];
