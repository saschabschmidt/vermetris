import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";

export type Bewertung = Schemas["BewertungRead"];
export type BewertungIn = Schemas["BewertungIn"];

export const METHODEN: [BewertungIn["methode"], string][] = [
  ["gutachten", "Gutachten"],
  ["bank", "Bank (Beleihungswert)"],
  ["portal", "Portal / Marktbericht"],
  ["schaetzung", "eigene Schätzung"],
  ["kaufpreis", "Kaufpreis"],
];

function neu(qc: ReturnType<typeof useQueryClient>) {
  for (const k of ["bewertungen", "portfolio-kpis"]) void qc.invalidateQueries({ queryKey: [k] });
}

export function useBewertungen(immobilieId: number) {
  return useQuery({ queryKey: ["bewertungen", immobilieId], queryFn: () => auspacken(api.GET("/bewertungen", { params: { query: { immobilie_id: immobilieId } } })) });
}
export function useBewertungAnlegen() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: (body: BewertungIn) => auspacken(api.POST("/bewertungen", { body })), onSuccess: () => neu(qc) });
}
export function useBewertungLoeschen() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: (id: number) => auspacken(api.DELETE("/bewertungen/{bewertung_id}", { params: { path: { bewertung_id: id } } })), onSuccess: () => neu(qc) });
}
