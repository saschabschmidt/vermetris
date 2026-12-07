import { useQuery } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";

export type ObjektAenderung = Schemas["ObjektAenderungOut"];
export type Vorschlagsoptionen = Schemas["Vorschlagsoptionen"];
export const aenderungenSchluessel = ["objektaenderungen"] as const;

type Auswahl = { offen?: boolean; nur_eigene_bestaetigungen?: boolean; immobilie_id?: number; skip?: number; limit?: number };

export function useObjektaenderungen(query: Auswahl) {
  return useQuery({
    queryKey: [...aenderungenSchluessel, query],
    queryFn: ({ signal }) => auspacken(api.GET("/objektaenderungen", { params: { query }, signal })),
    staleTime: 0,
    refetchOnWindowFocus: true,
  });
}

const aenderung = (aenderung_id: number) => ({ path: { aenderung_id } });

export function useObjektaenderung(id: number) {
  return useQuery({
    queryKey: [...aenderungenSchluessel, id],
    queryFn: ({ signal }) => auspacken(api.GET("/objektaenderungen/{aenderung_id}", { params: aenderung(id), signal })),
    staleTime: 0,
    refetchOnWindowFocus: true,
    enabled: Number.isSafeInteger(id) && id > 0,
  });
}

export const objektaenderungBestaetigen = (id: number, body: Schemas["ObjektBestaetigungIn"]) =>
  auspacken(api.POST("/objektaenderungen/{aenderung_id}/bestaetigen", { params: aenderung(id), body }));

export const objektaenderungWiderrufen = (id: number) =>
  auspacken(api.POST("/objektaenderungen/{aenderung_id}/widerrufen", { params: aenderung(id) }));

export function useVorschlagsoptionen(immobilie_id: number) {
  return useQuery({
    queryKey: [...aenderungenSchluessel, "optionen", immobilie_id],
    queryFn: ({ signal }) => auspacken(api.GET("/immobilien/{immobilie_id}/aenderungsoptionen", { params: { path: { immobilie_id } }, signal })),
    staleTime: 0,
    enabled: Number.isSafeInteger(immobilie_id) && immobilie_id > 0,
  });
}

export function useOriginalbelege(darlehen_id: number, erstzuordnung: boolean, aktiv: boolean) {
  return useQuery({
    queryKey: [...aenderungenSchluessel, "originalbelege", darlehen_id, erstzuordnung],
    queryFn: () => auspacken(api.GET("/finanzierung/darlehen/{darlehen_id}/originalbelege", {
      params: { path: { darlehen_id }, query: { erstzuordnung } },
    })),
    enabled: aktiv && darlehen_id > 0,
    staleTime: 0,
  });
}

export const originalbelegUrl = (id: number, version: string) =>
  `/api/objektaenderungen/${id}/originalbeleg?${new URLSearchParams({ version })}`;

export const mitOriginalbelegErneutVorlegen = (id: number, body: Schemas["WiedervorlageIn"]) =>
  auspacken(api.POST("/objektaenderungen/{aenderung_id}/erneut-vorlegen", { params: aenderung(id), body }));

export const objektVorschlagen = (immobilie_id: number, body: Schemas["ObjektVorschlagIn"]) =>
  auspacken(api.POST("/immobilien/{immobilie_id}/aenderungen", { params: { path: { immobilie_id } }, body }));

export const darlehenVorschlagen = (body: Schemas["DarlehensNeuanlageIn"]) =>
  auspacken(api.POST("/finanzierung/darlehen/vorschlaege", { body }));

export const darlehensAenderungVorschlagen = (darlehen_id: number, body: Schemas["DarlehensVorschlagIn"]) =>
  auspacken(api.POST("/finanzierung/darlehen/{darlehen_id}/aenderungen", { params: { path: { darlehen_id } }, body }));
