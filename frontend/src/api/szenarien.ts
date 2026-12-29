import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";

export type Szenarien = Schemas["Szenarien"];
export type SzenarienAnnahmen = Schemas["SzenarienAnnahmen"];
export type SzenarioAnnahmen = Schemas["SzenarioAnnahmen"];
export type GemeinsameAnnahmen = Schemas["GemeinsameAnnahmen"];
export type SzenarioErgebnis = Schemas["SzenarioErgebnis"];
export type SzenarioJahr = Schemas["SzenarioJahr"];
export type SzenarioEreignis = Schemas["SzenarioEreignis"];
export type SzenarienHinweis = Schemas["SzenarienHinweis"];
export type SzenarienAnfrage = Schemas["SzenarienAnfrage"];
export type SzenarioSchluessel = SzenarioErgebnis["schluessel"];

export function useSzenarienVorgaben() {
  return useQuery({ queryKey: ["szenarien", "vorgaben"], queryFn: () => auspacken(api.GET("/szenarien/vorgaben")) });
}

/** Rechnet nur; die Annahmen speichert der Browser. */
export function useSzenarien(anfrage: SzenarienAnfrage, aktiv: boolean) {
  return useQuery({
    // Unter „analytics“, damit das Ergebnis nach jeder Änderung an den Daten neu gerechnet wird.
    queryKey: ["analytics", "szenarien", anfrage],
    enabled: aktiv,
    placeholderData: keepPreviousData,
    queryFn: () => auspacken(api.POST("/szenarien/berechnen", { body: anfrage })),
  });
}
