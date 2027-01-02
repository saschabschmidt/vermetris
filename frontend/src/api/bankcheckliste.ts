import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";
import { einheitenListe } from "./banktabellen";

export type ChecklistenZeile = Schemas["ChecklistenZeile"];
export type Energieausweis = Schemas["EnergieausweisDaten-Output"];
export type EnergieausweisIn = Schemas["EnergieausweisDaten-Input"];

const checkliste = ["bankcheckliste"] as const;
const energie = (id: number) => ["energieausweis", id] as const;

export function useBankcheckliste(stichtag: string, einheitIds: number[] | null) {
  return useQuery({
    queryKey: [...checkliste, stichtag, einheitIds],
    staleTime: 0,
    placeholderData: keepPreviousData,
    enabled: einheitIds?.length !== 0,
    queryFn: () => auspacken(api.GET("/bankunterlagen/checkliste", {
      params: { query: { stichtag, einheit_ids: einheitenListe(einheitIds) } }, cache: "no-store",
    })),
  });
}

export function useBedarfSetzen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["BedarfIn"]) => auspacken(api.PUT("/bankunterlagen/bedarf", { body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: checkliste }),
  });
}

export function useFristSetzen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ art, monate }: { art: string; monate: number }) =>
      auspacken(api.PUT("/bankunterlagen/fristen/{art}", { params: { path: { art } }, body: { monate } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: checkliste }),
  });
}

export function useEnergieausweis(immobilieId: number) {
  return useQuery({
    queryKey: energie(immobilieId),
    queryFn: () => auspacken(api.GET("/immobilien/{immobilie_id}/energieausweis", { params: { path: { immobilie_id: immobilieId } } })),
  });
}

export function useEnergieausweisSpeichern(immobilieId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: EnergieausweisIn) =>
      auspacken(api.PUT("/immobilien/{immobilie_id}/energieausweis", { params: { path: { immobilie_id: immobilieId } }, body })),
    onSuccess: (daten) => {
      qc.setQueryData(energie(immobilieId), daten);
      return qc.invalidateQueries({ queryKey: checkliste });
    },
  });
}
