// Kürzel der LTV-Grundlage (03.12.2026): E = Ertragswert, G = Gutachten, B = Bewertung, K = Kaufpreis.
export const LTV_KUERZEL: Record<string, string> = { ertragswert: "E", gutachten: "G", bewertung: "B", kaufpreis: "K" };

export function ltvKuerzel(quelle: string | null | undefined): string | undefined {
  return quelle ? LTV_KUERZEL[quelle] : undefined;
}
