import { useQuery } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";

export type PortfolioKpis = Schemas["PortfolioKpis"];

export function usePortfolioKpis() {
  return useQuery({
    queryKey: ["portfolio-kpis"],
    queryFn: () => auspacken(api.GET("/finanzierung/kpis/portfolio")),
    // Darlehen ändern sich noch über die bisherige Finanzierungsseite; daher immer frisch laden.
    staleTime: 0,
  });
}

export type EinheitBeleihung = Schemas["EinheitBeleihungRead"];

/** Restschuld und Beleihung je Einheit (23.11.2026); Schlüssel unter „portfolio-kpis“, damit Änderungen ihn mit auffrischen. */
export function useEinheitenKpis() {
  return useQuery({
    queryKey: ["portfolio-kpis", "einheiten"],
    queryFn: () => auspacken(api.GET("/finanzierung/kpis/einheiten")),
    staleTime: 0,
  });
}
