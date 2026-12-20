import type { Grundriss } from "../api/grundrisse";

export const NUTZUNG: Record<string, string> = {
  wohnen: "Wohnen", schlafen: "Schlafen", kind: "Kind", arbeiten: "Arbeiten", essen: "Essen", kueche: "Küche",
  bad: "Bad", wc: "WC", flur: "Flur", abstellraum: "Abstellraum", hauswirtschaft: "Hauswirtschaft", balkon: "Balkon",
  loggia: "Loggia", terrasse: "Terrasse", dachgarten: "Dachgarten", wintergarten_beheizt: "Wintergarten, beheizt",
  wintergarten_unbeheizt: "Wintergarten, unbeheizt", keller: "Keller", abstellraum_ausserhalb: "Abstellraum außerhalb",
  dachboden: "Dachboden", garage: "Garage", sonstiges: "Sonstiges",
};

export type TeilModell = { laenge?: number; breite?: number; flaeche?: number; abzug?: boolean; hoehe?: "ab_2m" | "1_bis_2m" | "unter_1m"; bezeichnung?: string };
export type RaumModell = { id: string; name: string; nutzung: string; masse?: TeilModell[]; polygon?: unknown; flaeche_laut_plan?: number };
export type GeschossModell = { id: string; name: string; waende: unknown[]; raeume: RaumModell[] };
export type Modell = { geschosse?: GeschossModell[]; flaeche_laut_plan?: number; bezeichnung?: string; [schluessel: string]: unknown };

/** Fassung lässt sich von Hand bearbeiten: ein Geschoss, alle Räume nur mit Maßen. */
export function vonHandBearbeitbar(fassung: Grundriss): boolean {
  const m = fassung.modell as Modell;
  return m.geschosse?.length === 1 && m.geschosse[0].raeume.every((r) => Array.isArray(r.masse) && r.polygon === undefined);
}

const zahl = (wert: string | number) => Number(wert).toLocaleString("de-DE", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
export const qm = (wert: string | number | null | undefined) => (wert == null ? "–" : `${zahl(wert)} m²`);
export const meter = (wert: string | number | null | undefined) => (wert == null ? "–" : `${zahl(wert)} m`);
