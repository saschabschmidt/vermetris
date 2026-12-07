import { useQuery } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";

export type Kennzahlen = Schemas["Kennzahlen"];
export type KennzahlWerte = Schemas["KennzahlWerte"];

/** Basis der Renditen: Anschaffungskosten (Entscheidung 5.4); "wert" ist vorbereitet. */
export type RenditeBasis = "anschaffung" | "wert";

export function useKennzahlen(jahr: number, basis: RenditeBasis = "anschaffung") {
  return useQuery({ queryKey: ["kennzahlen", jahr, basis], queryFn: () => auspacken(api.GET("/kennzahlen", { params: { query: { jahr, basis } } })) });
}

export function portfolioBerichtUrl(jahr: number): string {
  return `/api/reports/portfolio/bank?jahr=${jahr}`;
}
