import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { QueryClient } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";

export type Darlehensgruppe = Schemas["DarlehensgruppeRead"];
export type Teildarlehen = Schemas["TeildarlehenRead"];
export type Darlehensgruppenvorschlag = Schemas["GruppenvorschlagRead"];
export type Gruppenaufteilung = Schemas["AufteilungRead"];
export type Gruppenabloesung = Schemas["GruppenabloesungRead"];

function neu(qc: QueryClient) {
  for (const k of [
    "darlehensgruppen", "darlehen", "darlehensplan", "portfolio-kpis", "bankumsaetze",
    "analytics", "kennzahlen", "steuer", "bewirtschaftung", "ausgaben",
  ]) {
    void qc.invalidateQueries({ queryKey: [k] });
  }
}

export function useDarlehensgruppen() {
  return useQuery({
    queryKey: ["darlehensgruppen"],
    queryFn: () => auspacken(api.GET("/finanzierung/darlehensgruppen")),
  });
}

export function useDarlehensgruppe(id: number | null) {
  return useQuery({
    queryKey: ["darlehensgruppen", id],
    enabled: id !== null,
    queryFn: () => auspacken(api.GET("/finanzierung/darlehensgruppen/{gruppe_id}", { params: { path: { gruppe_id: id ?? 0 } } })),
  });
}

export function useDarlehensgruppenvorschlaege() {
  return useQuery({
    queryKey: ["darlehensgruppen", "vorschlaege"],
    queryFn: () => auspacken(api.GET("/finanzierung/darlehensgruppen/vorschlaege")),
  });
}

export function useDarlehensgruppeZusammenfassen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["DarlehensgruppeZusammenfassen"]) => auspacken(api.POST("/finanzierung/darlehensgruppen", { body })),
    onSuccess: () => neu(qc),
  });
}

export function useGruppendarlehenAnlegen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["GruppendarlehenCreate"]) => auspacken(api.POST("/finanzierung/darlehensgruppen/neu", { body })),
    onSuccess: () => neu(qc),
  });
}

export function useDarlehensgruppeAendern() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Schemas["DarlehensgruppeUpdate"] }) =>
      auspacken(api.PATCH("/finanzierung/darlehensgruppen/{gruppe_id}", { params: { path: { gruppe_id: id } }, body })),
    onSuccess: () => neu(qc),
  });
}

export function useDarlehensgruppeAufloesen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => auspacken(api.DELETE("/finanzierung/darlehensgruppen/{gruppe_id}", { params: { path: { gruppe_id: id } } })),
    onSuccess: () => neu(qc),
  });
}

export function useGruppenrateVorschau(gruppeId: number | null, datum: string, betrag: number | null, ratenmonat?: string | null) {
  const gueltig = gruppeId !== null && !!datum && betrag !== null && betrag > 0;
  return useQuery({
    queryKey: ["darlehensgruppen", "raten-vorschau", gruppeId, datum, betrag, ratenmonat ?? null],
    enabled: gueltig,
    queryFn: () => auspacken(api.GET("/finanzierung/darlehensgruppen/{gruppe_id}/raten/vorschau", {
      params: { path: { gruppe_id: gruppeId ?? 0 }, query: { datum, betrag: betrag ?? 0, ratenmonat: ratenmonat || null } },
    })),
  });
}

export function useGruppenrateAnlegen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Schemas["GruppenrateIn"] }) =>
      auspacken(api.POST("/finanzierung/darlehensgruppen/{gruppe_id}/raten", { params: { path: { gruppe_id: id } }, body })),
    onSuccess: () => neu(qc),
  });
}

export function useGruppensondertilgungAnlegen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Schemas["GruppensondertilgungIn"] }) =>
      auspacken(api.POST("/finanzierung/darlehensgruppen/{gruppe_id}/sondertilgungen", { params: { path: { gruppe_id: id } }, body })),
    onSuccess: () => neu(qc),
  });
}

export function useGruppenabloesungVorschau() {
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Schemas["GruppenabloesungIn"] }) =>
      auspacken(api.POST("/finanzierung/darlehensgruppen/{gruppe_id}/abloesung/vorschau", { params: { path: { gruppe_id: id } }, body })),
  });
}

export function useGruppenabloesungBuchen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Schemas["GruppenabloesungIn"] }) =>
      auspacken(api.POST("/finanzierung/darlehensgruppen/{gruppe_id}/abloesung", { params: { path: { gruppe_id: id } }, body })),
    onSuccess: () => neu(qc),
  });
}
