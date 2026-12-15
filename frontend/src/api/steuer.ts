import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api, auspacken } from "./client";

export type SteuerAuswahl = { aktenzeichen?: string; schluessel?: "flaeche" | "kaufpreis" };

export function useSteueraufstellung(immobilieId: number | undefined, jahr: number, eigentuemerId?: number, auswahl: SteuerAuswahl = {}) {
  return useQuery({
    queryKey: ["steuer", immobilieId, jahr, eigentuemerId, auswahl.aktenzeichen ?? null, auswahl.schluessel ?? "flaeche"],
    enabled: immobilieId !== undefined || auswahl.aktenzeichen !== undefined,
    placeholderData: keepPreviousData,
    queryFn: () => auspacken(api.GET("/steuer/aufstellung", { params: { query: {
      immobilie_id: immobilieId, jahr, eigentuemer_id: eigentuemerId, aktenzeichen: auswahl.aktenzeichen, schluessel: auswahl.schluessel,
    } } })),
  });
}

// Aufstellung Untervermietung angemieteter Einheiten (Anlage V-Sonstige), Punkt 11 (07.12.2026).
export function useUntervermietung(jahr: number) {
  return useQuery({
    queryKey: ["steuer-untervermietung", jahr],
    placeholderData: keepPreviousData,
    queryFn: () => auspacken(api.GET("/steuer/untervermietung", { params: { query: { jahr } } })),
  });
}

export function steuerExportUrl(immobilieId: number | undefined, jahr: number, format: "csv" | "pdf", eigentuemerId?: number, auswahl: SteuerAuswahl = {}): string {
  const p = new URLSearchParams();
  if (immobilieId !== undefined) p.set("immobilie_id", String(immobilieId));
  p.set("jahr", String(jahr));
  if (eigentuemerId) p.set("eigentuemer_id", String(eigentuemerId));
  if (auswahl.aktenzeichen !== undefined) p.set("aktenzeichen", auswahl.aktenzeichen);
  if (auswahl.schluessel) p.set("schluessel", auswahl.schluessel);
  return `/api/steuer/aufstellung/${format}?${p.toString()}`;
}

/** PDF „Werte für die Anlage V“ in der Reihenfolge des amtlichen Vordrucks (ab Formularjahr 2024). */
export function steuerAnlageVUrl(immobilieId: number | undefined, jahr: number, eigentuemerId?: number, auswahl: SteuerAuswahl = {}): string {
  return steuerExportUrl(immobilieId, jahr, "pdf", eigentuemerId, auswahl).replace("/aufstellung/pdf?", "/anlage-v/pdf?");
}

/** Übergabepaket für die Steuerberatung (ZIP) – immer für alle Beteiligten, daher ohne Eigentümerauswahl. */
export function steuerPaketUrl(immobilieId: number | undefined, jahr: number, auswahl: SteuerAuswahl = {}): string {
  const p = new URLSearchParams();
  if (immobilieId !== undefined) p.set("immobilie_id", String(immobilieId));
  p.set("jahr", String(jahr));
  if (auswahl.aktenzeichen !== undefined) p.set("aktenzeichen", auswahl.aktenzeichen);
  if (auswahl.schluessel) p.set("schluessel", auswahl.schluessel);
  return `/api/steuer/paket.zip?${p.toString()}`;
}

/** Üblicher linearer AfA-Satz nach § 7 Abs. 4 EStG für Wohngebäude nach dem Jahr der Fertigstellung. */
export function afaSatzUeblich(baujahr: number | null | undefined): string | null {
  if (!baujahr) return null;
  if (baujahr < 1925) return "2,5";
  if (baujahr < 2023) return "2";
  return "3";
}
