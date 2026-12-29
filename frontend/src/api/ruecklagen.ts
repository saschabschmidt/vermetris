import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";
import { einheitName } from "./stammdaten";
import type { Einheit, Immobilie } from "./stammdaten";

export type Ruecklage = Schemas["RuecklageRead"];
export type RuecklageIn = Schemas["RuecklageIn"];
export type StufeIn = Schemas["RuecklageStufeIn"];
export type BewegungIn = Schemas["RuecklageBewegungIn"];
export type Bewirtschaftung = Schemas["Bewirtschaftung"];
export type UeSumme = Schemas["UeSumme"];
export type UeEinheit = Schemas["UeEinheit"];

export const ZWECKE: [string, string][] = [["instandhaltung", "Instandhaltung"], ["mietausfall", "Mietausfall"], ["steuern", "Steuern"], ["grundsteuer", "Grundsteuer"], ["sonstiges", "Sonstiges"]];

/** „Instandhaltung · WE 1 (Wohnung) · Musterhaus“: gleichnamige Töpfe bleiben unterscheidbar. */
export function ruecklageText(r: Ruecklage, einheiten: Einheit[] | undefined, objekte: Immobilie[] | undefined): string {
  const einheit = r.einheit_id != null ? einheitName(einheiten?.find((e) => e.id === r.einheit_id)) : "ganzes Objekt";
  return `${r.name} · ${einheit} · ${objekte?.find((o) => o.id === r.immobilie_id)?.name ?? "Objekt ?"}`;
}

function neu(qc: ReturnType<typeof useQueryClient>) {
  for (const k of ["ruecklagen", "bewirtschaftung"]) void qc.invalidateQueries({ queryKey: [k] });
}

export function useRuecklagen(immobilieId?: number, einheitId?: number) {
  return useQuery({ queryKey: ["ruecklagen", immobilieId, einheitId], queryFn: () => auspacken(api.GET("/ruecklagen", { params: { query: { immobilie_id: immobilieId, einheit_id: einheitId } } })) });
}
export function useRuecklageSpeichern() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id?: number; body: RuecklageIn }) =>
      id ? auspacken(api.PUT("/ruecklagen/{ruecklage_id}", { params: { path: { ruecklage_id: id } }, body })) : auspacken(api.POST("/ruecklagen", { body })),
    onSuccess: () => neu(qc),
  });
}
export function useRuecklageLoeschen() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: (id: number) => auspacken(api.DELETE("/ruecklagen/{ruecklage_id}", { params: { path: { ruecklage_id: id } } })), onSuccess: () => neu(qc) });
}
export function useStufeAnlegen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: StufeIn }) => auspacken(api.POST("/ruecklagen/{ruecklage_id}/stufen", { params: { path: { ruecklage_id: id } }, body })),
    onSuccess: () => neu(qc),
  });
}
export function useStufeLoeschen() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: (id: number) => auspacken(api.DELETE("/ruecklagen/stufen/{stufe_id}", { params: { path: { stufe_id: id } } })), onSuccess: () => neu(qc) });
}
export function useBewegungAnlegen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: BewegungIn }) => auspacken(api.POST("/ruecklagen/{ruecklage_id}/bewegungen", { params: { path: { ruecklage_id: id } }, body })),
    onSuccess: () => neu(qc),
  });
}
export function useBewegungLoeschen() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: (id: number) => auspacken(api.DELETE("/ruecklagen/bewegungen/{bewegung_id}", { params: { path: { bewegung_id: id } } })), onSuccess: () => neu(qc) });
}

export function useBewirtschaftung(jahr: number, immobilieId?: number) {
  return useQuery({
    queryKey: ["bewirtschaftung", jahr, immobilieId],
    queryFn: () => auspacken(api.GET("/bewirtschaftung/uebersicht", { params: { query: { jahr, immobilie_id: immobilieId } } })),
  });
}
