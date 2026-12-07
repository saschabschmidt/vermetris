import { useQuery } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";

export type Q5Feld = Schemas["FeldAuswahl"]["feld"];
export type Q5Feldfreigabe = Schemas["FeldFreigabeOut"];
export type Q5FreigabeEingabe = Schemas["app__api__steuer_q5__zugriff__FreigabeIn"] & { abschluss_id: number };

const params = (kreis_id: number, jahr: number) => ({ path: { kreis_id }, query: { jahr } });

export function useQ5Feldfreigaben(kreisId: number, jahr: number) {
  return useQuery({
    queryKey: ["q5", "feldfreigaben", kreisId, jahr],
    queryFn: ({ signal }) => auspacken(api.GET("/steuer/q5/kreise/{kreis_id}/freigaben", { params: params(kreisId, jahr), signal })),
  });
}

export const q5FelderFreigeben = (kreisId: number, jahr: number, body: Q5FreigabeEingabe) =>
  auspacken(api.POST("/steuer/q5/kreise/{kreis_id}/freigaben", { params: params(kreisId, jahr), body }));

export const q5FeldfreigabeWiderrufen = (freigabe_id: number) =>
  auspacken(api.POST("/steuer/q5/freigaben/{freigabe_id}/widerrufen", { params: { path: { freigabe_id } } }));
