// Bezug eines Eintrags auf eine Einheit oder das ganze Objekt: "" = noch nicht gewählt, "objekt" oder die Einheit.
import type { Einheit } from "../api/stammdaten";

/** Haus mit Eigentumswohnungen: Miteigentumsanteile erfasst oder Einheiten aus verschiedenen Erwerben. */
function aufgeteilt(einheiten: Einheit[]): boolean {
  return einheiten.length > 1 && (einheiten.some((e) => e.mea_zaehler != null) || new Set(einheiten.map((e) => e.erwerb_id ?? 0)).size > 1);
}

/**
 * Vorgabe für neue Einträge: die einzige Einheit des Objekts; bei Eigentumswohnungen bewusst keine Vorgabe,
 * damit Kosten einer Wohnung nicht versehentlich für das ganze Haus gelten; sonst das ganze Objekt.
 */
export function bezugVorgabe(einheiten: Einheit[] | undefined): string {
  if (!einheiten) return "";
  if (einheiten.length === 1) return String(einheiten[0].id);
  return aufgeteilt(einheiten) ? "" : "objekt";
}

/** Bezug eines gespeicherten Eintrags. */
export function bezugAus(einheitId: number | null | undefined): string {
  return einheitId ? String(einheitId) : "objekt";
}

export function bezugEinheit(bezug: string): number | null {
  return Number(bezug) || null;
}
