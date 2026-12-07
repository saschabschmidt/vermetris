import { z } from "zod";

/**
 * Liest einen Betrag in deutscher oder technischer Schreibweise:
 * "1.234,50", "1234,5", "1234.50" → 1234.5. Leer oder ungültig → null.
 */
export function parseBetrag(text: string, { aufCentRunden = true } = {}): number | null {
  const roh = text.trim().replace(/\s|€/g, "");
  if (!roh) return null;
  let normal = roh;
  if (roh.includes(",")) {
    normal = roh.replace(/\./g, "").replace(",", ".");
  } else if (/^-?\d{1,3}(\.\d{3})+$/.test(roh)) {
    normal = roh.replace(/\./g, ""); // "1.234" als Tausendertrennung
  }
  if (!/^-?\d+(\.\d+)?$/.test(normal)) return null;
  const wert = Number(normal);
  if (!Number.isFinite(wert)) return null;
  return aufCentRunden ? Math.round(wert * 100) / 100 : wert;
}

/** Vertragliche Prozentsätze ohne Rundung und ohne Tausendertrennzeichen. */
export function parseProzent(text: string): number | null {
  const roh = text.trim();
  if (!/^-?\d+(?:[.,]\d+)?$/.test(roh)) return null;
  const wert = Number(roh.replace(",", "."));
  return Number.isFinite(wert) ? wert : null;
}

/** Betrag als Text für ein Eingabefeld: 620 → "620,00". */
export function betragAlsText(wert: number | null | undefined): string {
  if (wert === null || wert === undefined) return "";
  return wert.toFixed(2).replace(".", ",");
}

/** Zod-Regel für ein Pflichtfeld mit Betrag ≥ 0 (Formularwerte sind Texte). */
export const betragPflicht = z
  .string()
  .refine((t) => parseBetrag(t) !== null, "Bitte einen Betrag eingeben, z. B. 620,00")
  .refine((t) => (parseBetrag(t) ?? 0) >= 0, "Beträge dürfen nicht negativ sein");

/** Wie betragPflicht, aber leer erlaubt. */
export const betragOptional = z
  .string()
  .refine((t) => !t.trim() || parseBetrag(t) !== null, "Bitte einen Betrag eingeben, z. B. 620,00")
  .refine((t) => (parseBetrag(t) ?? 0) >= 0, "Beträge dürfen nicht negativ sein");

/** Datum aus <input type="date"> (YYYY-MM-DD). */
export const datumPflicht = z.string().regex(/^\d{4}-\d{2}-\d{2}$/, "Bitte ein Datum wählen");
export const datumOptional = z.string().refine((t) => !t || /^\d{4}-\d{2}-\d{2}$/.test(t), "Bitte ein gültiges Datum wählen");

/** Heutiges Datum als YYYY-MM-DD in lokaler Zeit. */
export function heute(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export function aktuellesKalenderjahr() {
  const tag = heute();
  return { von: `${tag.slice(0, 4)}-01-01`, bis: tag };
}
