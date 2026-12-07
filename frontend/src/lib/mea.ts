// Miteigentumsanteil (MEA) laut Teilungserklärung als Bruch, z. B. "125/1000" oder "4,888/1000".
const ZAHL = String.raw`(\d+(?:[.,]\d{1,6})?)`;

function zahl(text: string): number {
  return Number(text.replace(",", "."));
}

export function meaParsen(text: string): { zaehler: number; nenner: number } | null | "fehler" {
  const t = text.replace(/\s/g, "");
  if (!t) return null;
  const m = new RegExp(`^${ZAHL}/${ZAHL}$`).exec(t);
  if (!m) return "fehler";
  const zaehler = zahl(m[1]);
  const nenner = zahl(m[2]);
  if (zaehler <= 0 || nenner <= 0 || zaehler > nenner) return "fehler";
  return { zaehler, nenner };
}

const format = new Intl.NumberFormat("de-DE", { maximumFractionDigits: 6, useGrouping: false });

export function meaText(zaehler?: number | null, nenner?: number | null): string {
  return zaehler && nenner ? `${format.format(zaehler)}/${format.format(nenner)}` : "";
}

export function meaFuerApi(text: string): { mea_zaehler: number | null; mea_nenner: number | null } {
  const m = meaParsen(text);
  return m && m !== "fehler" ? { mea_zaehler: m.zaehler, mea_nenner: m.nenner } : { mea_zaehler: null, mea_nenner: null };
}
