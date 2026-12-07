import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";

export type GrundsteuerbescheidIn = Schemas["GrundsteuerbescheidIn"];
export type GrundsteuerAltbestand = Schemas["GrundsteuerAltbestand"];

export function useGrundsteuerbescheide() {
  return useQuery({
    queryKey: ["grundsteuerbescheide"],
    queryFn: () => auspacken(api.GET("/grundsteuerbescheide")),
  });
}

export function useGrundsteuerbescheid(bescheid_id: number) {
  return useQuery({
    queryKey: ["grundsteuerbescheid", bescheid_id],
    queryFn: () => auspacken(api.GET("/grundsteuerbescheide/{bescheid_id}", { params: { path: { bescheid_id } } })),
  });
}

export function useGrundsteuerVorschau() {
  return useMutation({
    mutationFn: (body: GrundsteuerbescheidIn) => auspacken(api.POST("/grundsteuerbescheide/vorschau", { body })),
  });
}

export function useGrundsteuerAnlegen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["GrundsteuerbescheidAnlage"]) => auspacken(api.POST("/grundsteuerbescheide", { body })),
    onSuccess: (bescheid) => {
      qc.setQueryData(["grundsteuerbescheid", bescheid.id], bescheid);
      for (const k of ["grundsteuerbescheide", "ausgaben", "termine", "kostenserien", "analytics", "auswertung"]) {
        void qc.invalidateQueries({ queryKey: [k] });
      }
    },
  });
}
