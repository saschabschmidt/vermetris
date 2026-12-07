import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";

export type Gruppenart = "ausgabe" | "vorlage";
export type GruppenDaten = Schemas["AusgabengruppeRead"] | Schemas["VorlagengruppeRead"];
type GruppenEingabe =
  | { art: "ausgabe"; body: Schemas["AusgabengruppeIn"] }
  | { art: "vorlage"; body: Schemas["VorlagengruppeIn"] };

function auffrischen(qc: ReturnType<typeof useQueryClient>) {
  for (const k of ["ausgaben", "ausgabengruppen", "vorlagengruppen", "kostenserien", "termine", "bewirtschaftung", "eigene-ausgabenpositionen", "eigene-auswertung"]) {
    void qc.invalidateQueries({ queryKey: [k] });
  }
}

export function useAusgabengruppen() {
  return useQuery({ queryKey: ["ausgabengruppen"], queryFn: () => auspacken(api.GET("/ausgabengruppen")) });
}

export function useVorlagengruppen() {
  return useQuery({ queryKey: ["vorlagengruppen"], queryFn: () => auspacken(api.GET("/vorlagengruppen")) });
}

export function useGruppe(art: Gruppenart, id: number | undefined) {
  return useQuery<GruppenDaten>({
    queryKey: [art === "ausgabe" ? "ausgabengruppen" : "vorlagengruppen", id],
    enabled: id !== undefined,
    queryFn: () => {
      const params = { path: { gruppe_id: id! } };
      return art === "ausgabe"
        ? auspacken(api.GET("/ausgabengruppen/{gruppe_id}", { params }))
        : auspacken(api.GET("/vorlagengruppen/{gruppe_id}", { params }));
    },
  });
}

export function useGruppeSpeichern() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, eingabe, anlageId }: { id?: number; eingabe: GruppenEingabe; anlageId?: string }): Promise<GruppenDaten> => {
      const params = { path: { gruppe_id: id! } };
      if (eingabe.art === "ausgabe") {
        return id
          ? auspacken(api.PUT("/ausgabengruppen/{gruppe_id}", { params, body: eingabe.body }))
          : auspacken(api.POST("/ausgabengruppen", { body: eingabe.body }));
      }
      return id
        ? auspacken(api.PUT("/vorlagengruppen/{gruppe_id}", { params, body: eingabe.body }))
        : auspacken(api.POST("/vorlagengruppen", { params: { query: { anlage_id: anlageId } }, body: eingabe.body }));
    },
    onSuccess: () => auffrischen(qc),
  });
}

export function useGruppeLoeschen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ art, id }: { art: Gruppenart; id: number }) => {
      const params = { path: { gruppe_id: id } };
      return art === "ausgabe"
        ? auspacken(api.DELETE("/ausgabengruppen/{gruppe_id}", { params }))
        : auspacken(api.DELETE("/vorlagengruppen/{gruppe_id}", { params }));
    },
    onSuccess: () => auffrischen(qc),
  });
}

export function useAufteilungVorschlagen() {
  return useMutation({
    mutationFn: (body: Schemas["VorschlagIn"]) => auspacken(api.POST("/ausgabengruppen/vorschlag", { body })),
  });
}
