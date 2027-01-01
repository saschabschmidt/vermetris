import { z } from "zod";
import { betragOptional, parseBetrag } from "./zahlen";
import { meaParsen } from "./mea";

export const EINHEIT_TYPEN = ["Wohnung", "Stellplatz", "Garage", "Gewerbe", "Sonstiges"];

export const ZIMMER_FEHLER = "Zimmer in ganzen oder halben, z. B. 3 oder 2,5";

/** Zimmeranzahl aus dem Eingabefeld: leer → null, „2,5“ → 2.5, sonst "fehler". */
export function zimmerParsen(text: string): number | null | "fehler" {
  if (!text.trim()) return null;
  const wert = parseBetrag(text, { aufCentRunden: false });
  if (wert === null || wert <= 0 || wert > 99 || !Number.isInteger(wert * 2)) return "fehler";  // ganze oder halbe Zimmer
  return wert;
}

export function zimmerText(wert: number | null | undefined): string {
  return wert == null ? "" : wert.toLocaleString("de-DE");
}

/** Eigene Adressen der Einheiten eines Objekts, zur Auswahl bei weiteren Einheiten im selben Haus. */
export function weitereAdressen(einheiten: { immobilie_id: number; adresse?: string | null }[] | undefined, immobilieId: number): string[] {
  return [...new Set((einheiten ?? []).flatMap((e) => (e.immobilie_id === immobilieId && e.adresse ? [e.adresse] : [])))]
    .sort((a, b) => a.localeCompare(b, "de", { numeric: true }));
}

export const einheitSchema = z.object({
  typ: z.string().min(1),
  bezeichnung: z.string().trim().max(40, "Höchstens 40 Zeichen"),
  // Nummer der Hausverwaltung, an Klingel und Briefkasten; nur in Schreiben an Mieter und Verwaltung
  nummer_im_haus: z.string().trim().max(40, "Höchstens 40 Zeichen").optional(),
  // Abweichende Adresse, z. B. andere Hausnummer der WEG; leer = Adresse des Objekts
  adresse: z.string().trim().max(200, "Höchstens 200 Zeichen").optional(),
  flaeche: betragOptional,
  zimmeranzahl: z.string().refine((t) => zimmerParsen(t) !== "fehler", ZIMMER_FEHLER),
  erwerb_id: z.string(),
  kaufpreisanteil: betragOptional,
  mea: z.string().refine((t) => meaParsen(t) !== "fehler", "Als Bruch, z. B. 125/1000 oder 4,888/1000"),
  aktenzeichen: z.string().trim().max(40, "Höchstens 40 Zeichen"),
  // Freitext für die Banktabellen; nur die Bearbeitungsmaske der Verwaltung setzt ihn.
  besonderheit: z.string().trim().max(500, "Höchstens 500 Zeichen").optional(),
});
export type EinheitFormular = z.infer<typeof einheitSchema>;

