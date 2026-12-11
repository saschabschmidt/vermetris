import { z } from "zod";
import { betragOptional } from "./zahlen";
import { meaParsen } from "./mea";

export const EINHEIT_TYPEN = ["Wohnung", "Stellplatz", "Garage", "Gewerbe", "Sonstiges"];

export const einheitSchema = z.object({
  typ: z.string().min(1),
  bezeichnung: z.string().trim().max(40, "Höchstens 40 Zeichen"),
  // Nummer der Hausverwaltung, an Klingel und Briefkasten; nur in Schreiben an Mieter und Verwaltung
  nummer_im_haus: z.string().trim().max(40, "Höchstens 40 Zeichen").optional(),
  flaeche: betragOptional,
  zimmeranzahl: z.string().refine((t) => !t.trim() || /^\d{1,2}$/.test(t.trim()), "Bitte eine ganze Zahl eingeben"),
  erwerb_id: z.string(),
  kaufpreisanteil: betragOptional,
  mea: z.string().refine((t) => meaParsen(t) !== "fehler", "Als Bruch, z. B. 125/1000 oder 4,888/1000"),
  aktenzeichen: z.string().trim().max(40, "Höchstens 40 Zeichen"),
  // Freitext für die Banktabellen; nur die Bearbeitungsmaske der Verwaltung setzt ihn.
  besonderheit: z.string().trim().max(500, "Höchstens 500 Zeichen").optional(),
});
export type EinheitFormular = z.infer<typeof einheitSchema>;
