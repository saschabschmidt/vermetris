import { useQuery } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";

export type Arbeitsschritt = Schemas["Arbeitsschritt"];
export type OffeneEingabe = Schemas["OffeneEingabe"];

/** Fehlende Angaben je Einheit nach Arbeitsschritt; ohne Auswahl für alle Einheiten. */
export function useOffeneEingaben(einheitId?: number) {
  return useQuery({
    queryKey: ["offene-eingaben", einheitId ?? "alle"],
    queryFn: () => auspacken(api.GET("/einheiten/offene-eingaben", { params: { query: { einheit_id: einheitId } } })),
    staleTime: 0,
  });
}

export function offeneEingabenText(anzahl: number): string {
  return anzahl === 1 ? "1 offene Eingabe" : `${anzahl} offene Eingaben`;
}
