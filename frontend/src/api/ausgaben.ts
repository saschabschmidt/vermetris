import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";

export type Ausgabe = Schemas["AusgabeRead"];
export type AusgabeNeu = Schemas["AusgabeCreate"];
export type Kategorien = Schemas["KategorienRead"];
export type AusgabeBankvorschlag = Schemas["AusgabeBankvorschlagRead"];

function geaendert(qc: ReturnType<typeof useQueryClient>) {
  for (const k of ["ausgaben", "bewirtschaftung", "ruecklagen", "massnahmen", "vorlagen", "bankumsaetze", "mahnvorgang"]) void qc.invalidateQueries({ queryKey: [k] });
}

export type BankvorschlagAbfrage = { datum: string; zahlbetrag: number; lieferant: string; rechnungsnummer: string; ausgabe_id?: number };

export function useAusgabeBankvorschlaege(abfrage: BankvorschlagAbfrage | null) {
  return useQuery({
    queryKey: ["ausgaben-bankvorschlaege", abfrage],
    queryFn: () => auspacken(api.POST("/ausgaben/bankvorschlaege", { body: {
      datum: abfrage!.datum,
      zahlbetrag: abfrage!.zahlbetrag,
      lieferant: abfrage!.lieferant.trim() || null,
      rechnungsnummer: abfrage!.rechnungsnummer.trim() || null,
      ausgabe_id: abfrage!.ausgabe_id ?? null,
    } })),
    enabled: abfrage !== null,
    staleTime: 30_000,
  });
}

export function useKategorien() {
  return useQuery({ queryKey: ["ausgaben-kategorien"], queryFn: () => auspacken(api.GET("/ausgaben/kategorien")), staleTime: 60_000 });
}

export function useKategorieAnlegen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["EigeneKategorieIn"]) => auspacken(api.POST("/ausgaben/kategorien", { body })),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["ausgaben-kategorien"] }),
  });
}

export function useAusgaben(filter: { immobilie_id?: number; offen?: boolean; massnahme_id?: number } = {}) {
  return useQuery({ queryKey: ["ausgaben", filter], queryFn: () => auspacken(api.GET("/ausgaben", { params: { query: filter } })) });
}

export function useAusgabe(ausgabe_id: number) {
  return useQuery({
    queryKey: ["ausgaben", ausgabe_id],
    queryFn: () => auspacken(api.GET("/ausgaben/{ausgabe_id}", { params: { path: { ausgabe_id } } })),
    enabled: ausgabe_id > 0,
  });
}

export function useAusgabeSpeichern() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id?: number; body: AusgabeNeu }) =>
      id
        ? auspacken(api.PATCH("/ausgaben/{ausgabe_id}", { params: { path: { ausgabe_id: id } }, body }))
        : auspacken(api.POST("/ausgaben", { body })),
    onSuccess: () => geaendert(qc),
  });
}

/** Ausgaben ohne Einheit gesammelt einer Einheit desselben Objekts zuordnen. */
export function useAusgabenEinheitZuordnen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["AusgabenEinheitZuordnen"]) => auspacken(api.POST("/ausgaben/einheit", { body })),
    onSuccess: () => geaendert(qc),
  });
}

export function useAusgabeLoeschen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => auspacken(api.DELETE("/ausgaben/{ausgabe_id}", { params: { path: { ausgabe_id: id } } })),
    onSuccess: () => geaendert(qc),
  });
}
