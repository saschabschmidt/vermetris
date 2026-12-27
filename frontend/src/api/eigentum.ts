import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";

export type Eigentuemer = Schemas["Eigentuemer"];
export type EigentumsAnteil = Schemas["EigentumsAnteil"];
export type EigentuemerAuswertung = Schemas["EigentuemerAuswertung"];

function neu(qc: ReturnType<typeof useQueryClient>) {
  for (const k of ["eigentuemer", "anteile", "eigentuemer-auswertung", "eigentuemer-abrechnung", "steuer", "betriebskosten"]) void qc.invalidateQueries({ queryKey: [k] });
}

export function useEigentuemer() {
  return useQuery({ queryKey: ["eigentuemer"], queryFn: () => auspacken(api.GET("/eigentum/eigentuemer")) });
}
export function useEigentuemerAnlegen() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: (body: Schemas["EigentuemerCreate"]) => auspacken(api.POST("/eigentum/eigentuemer", { body })), onSuccess: () => neu(qc) });
}
export function useAnteile(immobilieId: number | undefined) {
  return useQuery({
    queryKey: ["anteile", immobilieId],
    enabled: immobilieId !== undefined,
    queryFn: () => auspacken(api.GET("/eigentum/immobilien/{immobilie_id}/anteile", { params: { path: { immobilie_id: immobilieId ?? 0 } } })),
  });
}
export function useAnteileAnlegen() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: (body: Schemas["EigentumsAnteilCreate"]) => auspacken(api.POST("/eigentum/anteile", { body })), onSuccess: () => neu(qc) });
}
export function useErwerbsEigentumSpeichern() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Schemas["ErwerbsEigentumSpeichern"] }) =>
      auspacken(api.POST("/eigentum/erwerbe/{erwerb_id}/anteile", { params: { path: { erwerb_id: id } }, body })),
    onSuccess: () => {
      neu(qc);
      for (const key of ["erwerbe", "objektaenderungen", "eigener-bestand"]) void qc.invalidateQueries({ queryKey: [key] });
    },
  });
}

export function useAnteilAendern() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Schemas["EigentumsAnteilUpdate"] }) => auspacken(api.PATCH("/eigentum/anteile/{anteil_id}", { params: { path: { anteil_id: id } }, body })),
    onSuccess: () => neu(qc),
  });
}
export function useAnteilLoeschen() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: (id: number) => auspacken(api.DELETE("/eigentum/anteile/{anteil_id}", { params: { path: { anteil_id: id } } })), onSuccess: () => neu(qc) });
}
export function useEigentuemerAuswertung(jahr: number) {
  return useQuery({ queryKey: ["eigentuemer-auswertung", jahr], queryFn: () => auspacken(api.GET("/eigentum/eigentuemer-auswertung", { params: { query: { jahr } } })) });
}
export function useEigentuemerAbrechnung(jahr: number) {
  return useQuery({ queryKey: ["eigentuemer-abrechnung", jahr], queryFn: () => auspacken(api.GET("/eigentum/abrechnung", { params: { query: { jahr } } })) });
}
