import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";

export type Tilgungsersatz = Schemas["TilgungsersatzRead"];
export type TilgungsersatzIn = Schemas["TilgungsersatzIn"];
export type TilgungsersatzZahlungIn = Schemas["TilgungsersatzZahlungIn"];
export type TilgungsersatzZahlungsart = Schemas["TilgungsersatzZahlungRead"]["art"];

export const ERSATZ_ARTEN: Record<Tilgungsersatz["art"], string> = {
  rentenversicherung: "Rentenversicherung", lebensversicherung: "Lebensversicherung", sonstiges: "Sonstiger Vertrag",
};
export const ERSATZ_TURNUS: Record<Tilgungsersatz["turnus"], string> = {
  monatlich: "monatlich", vierteljaehrlich: "vierteljährlich", halbjaehrlich: "halbjährlich", jaehrlich: "jährlich",
};
export const ERSATZ_ZAHLUNGEN: Record<TilgungsersatzZahlungsart, string> = {
  beitrag: "Beitrag", erstattung: "Erstatteter Beitrag", auszahlung: "Auszahlung",
};

/** „TEST-Versicherung · 4711 (Darlehen TEST-Bank)“: mehrere Verträge desselben Anbieters bleiben unterscheidbar. */
export function ersatzText(t: Tilgungsersatz): string {
  return `${t.anbieter}${t.vertragsnummer ? ` · ${t.vertragsnummer}` : ""} (Darlehen ${t.kreditgeber})`;
}

function neu(qc: ReturnType<typeof useQueryClient>) {
  for (const k of ["tilgungsersatz", "bewirtschaftung", "analytics", "kennzahlen"]) void qc.invalidateQueries({ queryKey: [k] });
}

export function useTilgungsersatz(darlehenId?: number) {
  return useQuery({
    queryKey: ["tilgungsersatz", darlehenId],
    queryFn: () => auspacken(api.GET("/finanzierung/tilgungsersatz", { params: { query: { darlehen_id: darlehenId } } })),
  });
}
export function useTilgungsersatzSpeichern(darlehenId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id?: number; body: TilgungsersatzIn }) => id === undefined
      ? auspacken(api.POST("/finanzierung/darlehen/{darlehen_id}/tilgungsersatz", { params: { path: { darlehen_id: darlehenId } }, body }))
      : auspacken(api.PUT("/finanzierung/tilgungsersatz/{vertrag_id}", { params: { path: { vertrag_id: id } }, body })),
    onSuccess: () => neu(qc),
  });
}
export function useErsatzZahlungAnlegen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: TilgungsersatzZahlungIn }) =>
      auspacken(api.POST("/finanzierung/tilgungsersatz/{vertrag_id}/zahlungen", { params: { path: { vertrag_id: id } }, body })),
    onSuccess: () => neu(qc),
  });
}
export function useErsatzBeitraegeNachtragen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ab }: { id: number; ab: string }) =>
      auspacken(api.POST("/finanzierung/tilgungsersatz/{vertrag_id}/beitraege-nachtragen", { params: { path: { vertrag_id: id } }, body: { ab } })),
    onSuccess: () => neu(qc),
  });
}
export function useErsatzWertSetzen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Schemas["TilgungsersatzWertIn"] }) =>
      auspacken(api.POST("/finanzierung/tilgungsersatz/{vertrag_id}/werte", { params: { path: { vertrag_id: id } }, body })),
    onSuccess: () => neu(qc),
  });
}
/** Vertrag, Zahlung oder Vertragswert löschen. */
export function useErsatzLoeschen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ was, id }: { was: "vertrag" | "zahlung" | "wert"; id: number }) =>
      was === "vertrag" ? auspacken(api.DELETE("/finanzierung/tilgungsersatz/{vertrag_id}", { params: { path: { vertrag_id: id } } }))
        : was === "zahlung" ? auspacken(api.DELETE("/finanzierung/tilgungsersatz/zahlungen/{zahlung_id}", { params: { path: { zahlung_id: id } } }))
          : auspacken(api.DELETE("/finanzierung/tilgungsersatz/werte/{wert_id}", { params: { path: { wert_id: id } } })),
    onSuccess: () => neu(qc),
  });
}
