// Analysen: Miete je Monat, offene Forderungen nach Alter.
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";

export type MieteMonate = Schemas["MieteMonate"];
export type ForderungsAlter = Schemas["ForderungsAlter"];

function monatserster(d = new Date()) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-01`;
}

/** Wie die Mietübersicht: erst Forderungen bis zum laufenden Monat anlegen (POST), dann lesen. */
async function sollstellen() {
  await auspacken(api.POST("/miete/sollstellungen", { params: { query: { bis_monat: monatserster() } } }));
}

export function useMieteMonate(monate: number, immobilieId: number | null) {
  return useQuery({
    queryKey: ["analytics", "miete", monate, immobilieId],
    placeholderData: keepPreviousData,
    queryFn: async () => {
      await sollstellen();
      return auspacken(api.GET("/analytics/miete-monate", {
        params: { query: { bis: monatserster(), monate, ...(immobilieId ? { immobilie_id: immobilieId } : {}) } },
      }));
    },
  });
}

export function useForderungsAlter(immobilieId: number | null) {
  return useQuery({
    queryKey: ["analytics", "alter", immobilieId],
    placeholderData: keepPreviousData,
    queryFn: async () => {
      await sollstellen();
      return auspacken(api.GET("/analytics/forderungen-alter", { params: { query: immobilieId ? { immobilie_id: immobilieId } : {} } }));
    },
  });
}


export type EinnahmenAusgaben = Schemas["EinnahmenAusgaben"];
export type EinnahmenAusgabenRaster = "monat" | "jahr";

/** Rein lesend: keine Sollstellung, kein Platzhalter aus einem anderen Zeitraum/Objekt. */
export function useEinnahmenAusgaben(von: string, bis: string, immobilieId: number | null,
  raster: EinnahmenAusgabenRaster, gueltig: boolean) {
  return useQuery({
    queryKey: ["analytics", "einnahmen-ausgaben", von, bis, immobilieId, raster],
    enabled: gueltig,
    queryFn: () => auspacken(api.GET("/analytics/einnahmen-ausgaben", {
      params: { query: { von: `${von}-01`, bis: `${bis}-01`, raster, ...(immobilieId !== null ? { immobilie_id: immobilieId } : {}) } },
    })),
  });
}


export type Cashflow = Schemas["Cashflow"];
export type CashflowWerte = Schemas["CashflowWerte"];
export type CashflowParameter = {
  von: string;
  ebene: "portfolio" | "objekt" | "einheit";
  immobilie_id?: number;
  einheit_id?: number;
  prognose_jahre: number;
  inflation: number;
  kostensteigerung: number;
  anschlusszins?: number;
  planersatz?: boolean;
};

export function useCashflow(parameter: CashflowParameter, gueltig: boolean) {
  return useQuery({
    queryKey: ["analytics", "cashflow", parameter],
    enabled: gueltig,
    queryFn: () => auspacken(api.GET("/analytics/cashflow", { params: { query: parameter } })),
  });
}


export type Mietentwicklung = Schemas["Mietentwicklung"];

export function useMietentwicklung(von: string, bis: string, immobilieId: number | null, gueltig: boolean, einheitId: number | null = null) {
  return useQuery({
    queryKey: ["analytics", "mietentwicklung", von, bis, immobilieId, einheitId],
    enabled: gueltig,
    queryFn: () => auspacken(api.GET("/analytics/mietentwicklung", {
      params: { query: { von: `${von}-01`, bis: `${bis}-01`, ...(immobilieId !== null ? { immobilie_id: immobilieId } : {}), ...(einheitId !== null ? { einheit_id: einheitId } : {}) } },
    })),
  });
}


export type FinanzierungsAnalyse = Schemas["FinanzierungsAnalyse"];

/** rein lesend, keine Planersatzwerte und keine Sollstellung. */
export function useFinanzierungsAnalyse(immobilieId: number | null) {
  return useQuery({
    queryKey: ["analytics", "finanzierung", immobilieId],
    queryFn: () => auspacken(api.GET("/analytics/finanzierung", {
      params: { query: immobilieId == null ? {} : { immobilie_id: immobilieId } },
    })),
  });
}
