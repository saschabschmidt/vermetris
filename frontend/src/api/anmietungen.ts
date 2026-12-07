// Anmietung zur Untervermietung.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";

export type Anmietung = Schemas["AnmietungRead"];
export type AnmietungIn = Schemas["AnmietungIn"];

function neu(qc: ReturnType<typeof useQueryClient>) {
  void qc.invalidateQueries({ queryKey: ["anmietungen"] });
  void qc.invalidateQueries({ queryKey: ["ausgaben-kategorien"] }); // „Miete an Hauptvermieter“ erscheint mit der ersten Anmietung
}

export function useAnmietungen(filter: { einheit_id?: number; immobilie_id?: number } = {}) {
  return useQuery({
    queryKey: ["anmietungen", filter.einheit_id ?? null, filter.immobilie_id ?? null],
    queryFn: () => auspacken(api.GET("/anmietungen", { params: { query: filter } })),
    enabled: Object.values(filter).every((v) => v === undefined || (Number.isSafeInteger(v) && v > 0)),
  });
}

export function useAnmietungSpeichern() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id?: number; body: AnmietungIn }) => id
      ? auspacken(api.PUT("/anmietungen/{anmietung_id}", { params: { path: { anmietung_id: id } }, body }))
      : auspacken(api.POST("/anmietungen", { body })),
    onSuccess: () => neu(qc),
  });
}

export function useAnmietungLoeschen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => auspacken(api.DELETE("/anmietungen/{anmietung_id}", { params: { path: { anmietung_id: id } } })),
    onSuccess: () => neu(qc),
  });
}
