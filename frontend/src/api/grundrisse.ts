import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";

export type Grundriss = Schemas["GrundrissRead"];
export type GrundrissKurz = Schemas["GrundrissKurz"];
export type Pruefbericht = Schemas["Pruefbericht"];
export type RaumFlaeche = Schemas["RaumFlaeche"];
export type RaumMengen = Schemas["RaumMengen"];
export type Aussenfaktor = Schemas["GrundrissPruefen"]["faktor_aussenflaechen"];

export function useGrundrisse(einheitId: number) {
  return useQuery({
    queryKey: ["grundrisse", einheitId],
    queryFn: () => auspacken(api.GET("/einheiten/{einheit_id}/grundrisse", { params: { path: { einheit_id: einheitId } } })),
  });
}

export function useGrundriss(einheitId: number, grundrissId: number | null) {
  return useQuery({
    queryKey: ["grundrisse", einheitId, grundrissId],
    enabled: grundrissId !== null,
    queryFn: () => auspacken(api.GET("/einheiten/{einheit_id}/grundrisse/{grundriss_id}", {
      params: { path: { einheit_id: einheitId, grundriss_id: grundrissId ?? 0 } },
    })),
  });
}

export async function grundrissPrompt(einheitId: number, faktor: Aussenfaktor) {
  return auspacken(api.GET("/einheiten/{einheit_id}/grundrisse/prompt", {
    params: { path: { einheit_id: einheitId }, query: { faktor_aussenflaechen: faktor } },
  }));
}

export async function grundrissSchema() {
  return auspacken(api.GET("/grundrisse/schema"));
}

export function useGrundrissPruefen(einheitId: number) {
  return useMutation({
    mutationFn: (body: Schemas["GrundrissPruefen"]) => auspacken(api.POST("/einheiten/{einheit_id}/grundrisse/pruefen", {
      params: { path: { einheit_id: einheitId } }, body,
    })),
  });
}

export function useGrundrissAnlegen(einheitId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["GrundrissCreate"]) => auspacken(api.POST("/einheiten/{einheit_id}/grundrisse", {
      params: { path: { einheit_id: einheitId } }, body,
    })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["grundrisse", einheitId] }),
  });
}

export function useGrundrissAendern(einheitId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Schemas["GrundrissUpdate"] }) => auspacken(api.PATCH("/einheiten/{einheit_id}/grundrisse/{grundriss_id}", {
      params: { path: { einheit_id: einheitId, grundriss_id: id } }, body,
    })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["grundrisse", einheitId] }),
  });
}

export function useGrundrissLoeschen(einheitId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => auspacken(api.DELETE("/einheiten/{einheit_id}/grundrisse/{grundriss_id}", {
      params: { path: { einheit_id: einheitId, grundriss_id: id } },
    })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["grundrisse", einheitId] }),
  });
}

export function useFlaechenabgleich(einheitId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, aktion }: { id: number; aktion: Schemas["Flaechenabgleich"]["aktion"] }) => auspacken(api.POST(
      "/einheiten/{einheit_id}/grundrisse/{grundriss_id}/flaeche",
      { params: { path: { einheit_id: einheitId, grundriss_id: id } }, body: { aktion } },
    )),
    onSuccess: () => {
      // Die Fläche der Einheit fließt in viele Auswertungen ein.
      for (const k of ["grundrisse", "einheiten", "mietuebersicht", "portfolio-kpis", "steuer", "analytics", "kennzahlen"]) {
        void qc.invalidateQueries({ queryKey: [k] });
      }
    },
  });
}

export function mengenCsvUrl(einheitId: number, fassung: GrundrissKurz): string {
  return `/api/einheiten/${einheitId}/grundrisse/${fassung.id}/mengen.csv?stand=${encodeURIComponent(fassung.geaendert_am)}`;
}

export function zeichnungUrl(einheitId: number, fassung: GrundrissKurz): string {
  return `/api/einheiten/${einheitId}/grundrisse/${fassung.id}/zeichnung.svg?stand=${encodeURIComponent(fassung.geaendert_am)}`;
}

export type GrundrissVergleich = Schemas["GrundrissVergleich"];
export type RaumVergleich = Schemas["RaumVergleich"];

export function useGrundrissVergleich(einheitId: number, grundrissId: number, mit: number | null) {
  return useQuery({
    queryKey: ["grundrisse", einheitId, grundrissId, "vergleich", mit],
    enabled: mit !== null,
    queryFn: () => auspacken(api.GET("/einheiten/{einheit_id}/grundrisse/{grundriss_id}/vergleich", {
      params: { path: { einheit_id: einheitId, grundriss_id: grundrissId }, query: { mit: mit ?? 0 } },
    })),
  });
}

export function vergleichUrl(einheitId: number, vergleich: GrundrissVergleich): string {
  const { vorher, nachher } = vergleich;
  const stand = encodeURIComponent(`${vorher.geaendert_am}|${nachher.geaendert_am}`);
  return `/api/einheiten/${einheitId}/grundrisse/${nachher.id}/vergleich.svg?mit=${vorher.id}&stand=${stand}`;
}
