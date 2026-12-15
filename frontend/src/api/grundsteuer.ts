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

const BETROFFEN = ["grundsteuerbescheide", "ausgaben", "termine", "kostenserien", "analytics", "auswertung"];

export function useGrundsteuerAendern(bescheid_id: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["GrundsteuerbescheidAenderung"]) =>
      auspacken(api.PUT("/grundsteuerbescheide/{bescheid_id}", { params: { path: { bescheid_id } }, body })),
    onSuccess: (bescheid) => {
      qc.setQueryData(["grundsteuerbescheid", bescheid.id], bescheid);
      for (const k of BETROFFEN) void qc.invalidateQueries({ queryKey: [k] });
    },
  });
}

export function useGrundsteuerLoeschen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (bescheid_id: number) =>
      auspacken(api.DELETE("/grundsteuerbescheide/{bescheid_id}", { params: { path: { bescheid_id } } })),
    onSuccess: (_, bescheid_id) => {
      qc.removeQueries({ queryKey: ["grundsteuerbescheid", bescheid_id] });
      for (const k of BETROFFEN) void qc.invalidateQueries({ queryKey: [k] });
    },
  });
}
