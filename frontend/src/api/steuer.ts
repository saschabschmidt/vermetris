import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api, auspacken } from "./client";

/** Wofür die Aufstellung gilt; genau eine Angabe, dazu der Schlüssel für gemeinsame Kosten des Hauses. */
export type SteuerAuswahl = {
  einheit_id?: number; erwerb_id?: number; aktenzeichen?: string; immobilie_id?: number;
  schluessel?: "flaeche" | "kaufpreis";
};

const gewaehlt = (a: SteuerAuswahl) => [a.einheit_id, a.erwerb_id, a.aktenzeichen, a.immobilie_id].some((x) => x !== undefined);

export function useSteueraufstellung(auswahl: SteuerAuswahl, jahr: number, eigentuemerId?: number) {
  return useQuery({
    queryKey: ["steuer", auswahl, jahr, eigentuemerId ?? null],
    enabled: gewaehlt(auswahl),
    placeholderData: keepPreviousData,
    queryFn: () => auspacken(api.GET("/steuer/aufstellung", { params: { query: { ...auswahl, jahr, eigentuemer_id: eigentuemerId } } })),
  });
}

// Aufstellung Untervermietung angemieteter Einheiten (Anlage V-Sonstige).
export function useUntervermietung(jahr: number) {
  return useQuery({
    queryKey: ["steuer-untervermietung", jahr],
    placeholderData: keepPreviousData,
    queryFn: () => auspacken(api.GET("/steuer/untervermietung", { params: { query: { jahr } } })),
  });
}

function abfrage(auswahl: SteuerAuswahl, jahr: number, eigentuemerId?: number): string {
  const p = new URLSearchParams();
  for (const [name, wert] of Object.entries(auswahl)) if (wert !== undefined) p.set(name, String(wert));
  p.set("jahr", String(jahr));
  if (eigentuemerId) p.set("eigentuemer_id", String(eigentuemerId));
  return p.toString();
}

export function steuerExportUrl(auswahl: SteuerAuswahl, jahr: number, format: "csv" | "pdf", eigentuemerId?: number): string {
  return `/api/steuer/aufstellung/${format}?${abfrage(auswahl, jahr, eigentuemerId)}`;
}

/** PDF „Werte für die Anlage V“ in der Reihenfolge des amtlichen Vordrucks (ab Formularjahr 2024). */
export function steuerAnlageVUrl(auswahl: SteuerAuswahl, jahr: number, eigentuemerId?: number): string {
  return `/api/steuer/anlage-v/pdf?${abfrage(auswahl, jahr, eigentuemerId)}`;
}

/** Übergabepaket für die Steuerberatung (ZIP) – immer für alle Beteiligten, daher ohne Eigentümerauswahl. */
export function steuerPaketUrl(auswahl: SteuerAuswahl, jahr: number): string {
  return `/api/steuer/paket.zip?${abfrage(auswahl, jahr)}`;
}

/** Üblicher linearer AfA-Satz nach § 7 Abs. 4 EStG für Wohngebäude nach dem Jahr der Fertigstellung. */
export function afaSatzUeblich(baujahr: number | null | undefined): string | null {
  if (!baujahr) return null;
  if (baujahr < 1925) return "2,5";
  if (baujahr < 2023) return "2";
  return "3";
}
