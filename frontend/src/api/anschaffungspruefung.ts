import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";

export type Anschaffungsgrundlage = Schemas["AnschaffungsgrundlageIn-Input"];
export type Anschaffungsposition = Schemas["AnschaffungspositionRead"];
export type AnschaffungspositionIn = Schemas["AnschaffungspositionIn"];
export type Anschaffungspruefung = Schemas["AnschaffungspruefungRead"];

const pfad = "/erwerbe/{erwerb_id}/anschaffungspruefung" as const;
const pruefung = "/erwerbe/{erwerb_id}/anschaffungspruefung/{einheit_id}" as const;
const positionen = "/erwerbe/{erwerb_id}/anschaffungspruefung/{einheit_id}/positionen" as const;
const position = "/erwerbe/{erwerb_id}/anschaffungspruefung/{einheit_id}/positionen/{position_id}" as const;
const key = (erwerbId: number, einheitId: number) => ["anschaffungspruefung", erwerbId, einheitId] as const;

export function useAnschaffungseinheiten(erwerbId: number) {
  return useQuery({
    queryKey: ["anschaffungseinheiten", erwerbId],
    enabled: Number.isInteger(erwerbId) && erwerbId > 0,
    queryFn: () => auspacken(api.GET(pfad, { params: { path: { erwerb_id: erwerbId } } })),
  });
}

export function useAnschaffungspruefung(erwerbId: number, einheitId: number) {
  return useQuery({
    queryKey: key(erwerbId, einheitId),
    queryFn: () => auspacken(api.GET(pruefung, { params: { path: { erwerb_id: erwerbId, einheit_id: einheitId } } })),
  });
}

type Aenderung =
  | { art: "grundlage"; body: Anschaffungsgrundlage }
  | { art: "position"; body: AnschaffungspositionIn; id?: number }
  | { art: "entfernen"; id: number };

export function useAnschaffungspruefungAendern(erwerbId: number, einheitId: number) {
  const qc = useQueryClient();
  const path = { erwerb_id: erwerbId, einheit_id: einheitId };
  return useMutation({
    mutationFn: async (a: Aenderung) => {
      if (a.art === "entfernen") {
        await auspacken(api.DELETE(position, { params: { path: { ...path, position_id: a.id } } }));
        return;
      }
      if (a.art === "grundlage") return auspacken(api.PUT(pruefung, { params: { path }, body: a.body }));
      if (a.id !== undefined) {
        return auspacken(api.PUT(position, { params: { path: { ...path, position_id: a.id } }, body: a.body }));
      }
      return auspacken(api.POST(positionen, { params: { path }, body: a.body }));
    },
    onSuccess: (stand) => {
      if (stand) qc.setQueryData(key(erwerbId, einheitId), stand);
      else void qc.invalidateQueries({ queryKey: key(erwerbId, einheitId) });
    },
  });
}
