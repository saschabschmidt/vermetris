// Formatierung für Beträge und Daten (deutsch).

const euro = new Intl.NumberFormat("de-DE", { style: "currency", currency: "EUR" });
const zweiStellen = new Intl.NumberFormat("de-DE", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

function leer(wert: number | null | undefined): wert is null | undefined {
  return wert === null || wert === undefined || Number.isNaN(wert);
}

/** 1234.5 → "1.234,50 €"; leer → "–" */
export function formatEUR(wert: number | null | undefined): string {
  return leer(wert) ? "–" : euro.format(wert);
}

/** 1234.5 → "1.234,50"; negative Werte mit echtem Minuszeichen "−". */
export function formatBetrag(wert: number | null | undefined): string {
  if (leer(wert)) return "–";
  return wert < 0 ? `−${zweiStellen.format(-wert)}` : zweiStellen.format(wert);
}

/** "2026-11-21" → "21.11.2026"; leer → "–" */
export function formatDatum(iso: string | null | undefined): string {
  if (!iso) return "–";
  const [jahr, monat, tag] = iso.slice(0, 10).split("-");
  return jahr && monat && tag ? `${tag}.${monat}.${jahr}` : iso;
}

/** Die API serialisiert UTC-Zeitpunkte teilweise ohne Zeitzonenkennung. */
export function utcZeit(iso: string): Date {
  return new Date(/(?:Z|[+-]\d{2}:\d{2})$/i.test(iso) ? iso : iso + "Z");
}

export function formatZeitpunkt(iso: string): string {
  return utcZeit(iso).toLocaleString("de-DE", { dateStyle: "medium", timeStyle: "short" });
}
