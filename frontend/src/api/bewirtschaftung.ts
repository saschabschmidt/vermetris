import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";
import { useBankkonten } from "./bank";

export type Vorlage = Schemas["VorlageRead"];
export type VorlageIn = Schemas["VorlageIn"];
export type SerienArt = "einzel" | "gruppe";
export type SerienTermin = Schemas["SerienTermin"];
export type SerienZahlung = Schemas["SerienZahlungIn"];
export type SerienBestand = Schemas["SerienBestandIn"];
export type Massnahme = Schemas["MassnahmeRead"];
export type MassnahmeIn = Schemas["MassnahmeIn"];

function neu(qc: ReturnType<typeof useQueryClient>) {
  for (const k of ["vorlagen", "kostenserien", "termine", "massnahmen", "ausgaben", "bewirtschaftung", "wirtschaftsplaene"]) void qc.invalidateQueries({ queryKey: [k] });
}

export function neueAnlageId() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");
}

export function useVorlagen() {
  return useQuery({ queryKey: ["vorlagen"], queryFn: () => auspacken(api.GET("/vorlagen")) });
}
export function useSerienplan(art: SerienArt, serie_id: number) {
  return useQuery({
    queryKey: ["kostenserien", art, serie_id],
    queryFn: () => auspacken(api.GET("/kostenserien/{art}/{serie_id}", { params: { path: { art, serie_id } } })),
  });
}

export function useSerieErfassen(art: SerienArt, serie_id: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["SerienErfassenIn"]) =>
      auspacken(api.POST("/kostenserien/{art}/{serie_id}", { params: { path: { art, serie_id } }, body })),
    onSuccess: (plan) => {
      qc.setQueryData(["kostenserien", art, serie_id], plan);
      for (const k of ["grundsteuerbescheid", "termine", "ausgaben", "ausgabengruppen", "bewirtschaftung", "analytics", "auswertung",
        "eigene-ausgabenpositionen", "eigene-auswertung", "bankkonten", "bankumsaetze", "bankabgleich", "sammelvorschlaege"]) {
        void qc.invalidateQueries({ queryKey: [k] });
      }
    },
    onError: () => {
      void qc.invalidateQueries({ queryKey: ["kostenserien", art, serie_id] });
      void qc.invalidateQueries({ queryKey: ["grundsteuerbescheid", serie_id] });
    },
  });
}

export function useVorlageSpeichern() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body, anlageId }: { id?: number; body: VorlageIn; anlageId: string }) =>
      id ? auspacken(api.PUT("/vorlagen/{vorlage_id}", { params: { path: { vorlage_id: id } }, body })) : auspacken(api.POST("/vorlagen", { params: { query: { anlage_id: anlageId } }, body })),
    onSuccess: () => neu(qc),
  });
}
export function useVorlageLoeschen() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: (id: number) => auspacken(api.DELETE("/vorlagen/{vorlage_id}", { params: { path: { vorlage_id: id } } })), onSuccess: () => neu(qc) });
}

export function useMassnahmen(filter: { immobilie_id?: number; offen?: boolean } = {}) {
  return useQuery({ queryKey: ["massnahmen", filter], queryFn: () => auspacken(api.GET("/massnahmen", { params: { query: filter } })) });
}
export function useMassnahmeAnlegen() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: (body: MassnahmeIn) => auspacken(api.POST("/massnahmen", { body })), onSuccess: () => neu(qc) });
}
export function useMassnahmeAendern() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Schemas["MassnahmeUpdate"] }) => auspacken(api.PATCH("/massnahmen/{massnahme_id}", { params: { path: { massnahme_id: id } }, body })),
    onSuccess: () => neu(qc),
  });
}
export function useMassnahmeLoeschen() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: (id: number) => auspacken(api.DELETE("/massnahmen/{massnahme_id}", { params: { path: { massnahme_id: id } } })), onSuccess: () => neu(qc) });
}
export function useMassnahmeRaeume() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Schemas["MassnahmeRaeumeSetzen"] }) => auspacken(api.PUT("/massnahmen/{massnahme_id}/raeume", { params: { path: { massnahme_id: id } }, body })),
    onSuccess: () => { neu(qc); void qc.invalidateQueries({ queryKey: ["grundrisse"] }); },
  });
}
export function useAngebotAnlegen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ massnahmeId, body }: { massnahmeId: number; body: Schemas["AngebotIn"] }) =>
      auspacken(api.POST("/massnahmen/{massnahme_id}/angebote", { params: { path: { massnahme_id: massnahmeId } }, body })),
    onSuccess: () => neu(qc),
  });
}
export function useAngebotAendern() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Schemas["AngebotIn"] }) => auspacken(api.PUT("/massnahmen/angebote/{angebot_id}", { params: { path: { angebot_id: id } }, body })),
    onSuccess: () => neu(qc),
  });
}
export function useAngebotLoeschen() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: (id: number) => auspacken(api.DELETE("/massnahmen/angebote/{angebot_id}", { params: { path: { angebot_id: id } } })), onSuccess: () => neu(qc) });
}

export const TURNUS: [string, string][] = [["monatlich", "monatlich"], ["vierteljaehrlich", "vierteljährlich"], ["halbjaehrlich", "halbjährlich"], ["jaehrlich", "jährlich"]];
export const STATUS: [string, string][] = [["gemeldet", "gemeldet"], ["beauftragt", "beauftragt"], ["in_arbeit", "in Arbeit"], ["erledigt", "erledigt"], ["verworfen", "verworfen"]];

export function useSerienkonten(einheitIds: number[], objektEinheiten: number[] = [], enabled = true) {
  const konten = useBankkonten(enabled);
  const zugeordnet = (konten.data ?? []).filter((k) => einheitIds.length
    ? einheitIds.every((id) => k.einheit_ids.includes(id))
    : k.einheit_ids.some((id) => objektEinheiten.includes(id)));
  return { konten: zugeordnet, fehler: konten.error };
}

export function serienkontoWert(konten: { id: number }[], wahl: number | null | undefined) {
  if (wahl === undefined && konten.length === 1) return konten[0].id;
  return konten.find((k) => k.id === wahl)?.id ?? null;
}
