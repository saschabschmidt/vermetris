// Gebäudeanteil je Einheit und Arbeitshilfe des BMF zur Kaufpreisaufteilung.
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiFehler, auspacken, csrfLesen, fehlertext, sitzungsFetch } from "./client";
import type { Schemas } from "./client";
import { erwerbGeaendert } from "./stammdaten";

export type Aufteilung = Schemas["KaufpreisaufteilungRead"];
export type AufteilungEingaben = Schemas["AufteilungEingaben"];
export type AufteilungErgebnis = Schemas["AufteilungErgebnis"];
export type Methode = Schemas["AufteilungUebernahme"]["methode"];

const pfad = (erwerbId: number) => ({ path: { erwerb_id: erwerbId } });

export function useAufteilung(erwerbId: number) {
  return useQuery({
    queryKey: ["kaufpreisaufteilung", erwerbId],
    queryFn: () => auspacken(api.GET("/erwerbe/{erwerb_id}/kaufpreisaufteilung", { params: pfad(erwerbId) })),
  });
}

export function useAufteilungUebernehmen(erwerbId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["AufteilungUebernahme"]) => auspacken(api.PUT("/erwerbe/{erwerb_id}/kaufpreisaufteilung", { params: pfad(erwerbId), body })),
    onSuccess: (stand) => {
      qc.setQueryData(["kaufpreisaufteilung", erwerbId], stand);
      erwerbGeaendert(qc);
      void qc.invalidateQueries({ queryKey: ["steuer"] });
    },
  });
}

/** Angaben zu genau diesen Einheiten; immer frisch, aber ohne Nachladen, solange das Formular offen ist. */
export function useArbeitshilfeVorschlag(erwerbId: number, einheitIds: number[]) {
  return useQuery({
    queryKey: ["arbeitshilfe-vorschlag", erwerbId, einheitIds],
    enabled: einheitIds.length > 0,
    queryFn: () => auspacken(api.GET("/erwerbe/{erwerb_id}/kaufpreisaufteilung/arbeitshilfe", { params: { ...pfad(erwerbId), query: { einheit_ids: einheitIds } } })),
    gcTime: 0,
    staleTime: Infinity,
  });
}

export function useArbeitshilfeBerechnung(erwerbId: number, eingaben: AufteilungEingaben) {
  return useQuery({
    queryKey: ["arbeitshilfe-berechnung", erwerbId, eingaben],
    queryFn: () => auspacken(api.POST("/erwerbe/{erwerb_id}/kaufpreisaufteilung/arbeitshilfe/berechnung", { params: pfad(erwerbId), body: eingaben })),
    placeholderData: keepPreviousData,
  });
}

/** Multipart-Aufruf (Datei), daher ohne openapi-fetch. */
async function senden(erwerbId: number, was: "ausgefuellt" | "ergebnis", datei: File | null, eingaben: AufteilungEingaben): Promise<Response> {
  const form = new FormData();
  if (datei) form.append("datei", datei);
  form.append("eingaben", JSON.stringify(eingaben));
  let antwort: Response;
  try {
    antwort = await sitzungsFetch(`/api/erwerbe/${erwerbId}/kaufpreisaufteilung/arbeitshilfe/${was}`, {
      method: "POST", headers: { "X-Vermetris-CSRF": csrfLesen() }, body: form,
    });
  } catch {
    throw new ApiFehler(0, fehlertext(0, undefined));
  }
  if (!antwort.ok) throw new ApiFehler(antwort.status, fehlertext(antwort.status, await antwort.json().catch(() => undefined)));
  return antwort;
}

/** Ausgefüllte Datei herunterladen; ohne hochgeladenes Original ruft der Server es beim Ministerium ab. */
export function useArbeitshilfeAusfuellen(erwerbId: number) {
  return useMutation({
    mutationFn: async ({ datei, eingaben }: { datei: File | null; eingaben: AufteilungEingaben }) => {
      const antwort = await senden(erwerbId, "ausgefuellt", datei, eingaben);
      const url = URL.createObjectURL(await antwort.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = antwort.headers.get("Content-Disposition")?.match(/filename="([^"]+)"/)?.[1] ?? "kaufpreisaufteilung.xlsx";
      document.body.append(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 10000);
      return link.download;
    },
  });
}

/** Gebäudeanteil aus der gespeicherten Datei lesen; speichert nichts. */
export function useArbeitshilfeErgebnis(erwerbId: number) {
  return useMutation({
    mutationFn: async ({ datei, eingaben }: { datei: File; eingaben: AufteilungEingaben }) =>
      (await senden(erwerbId, "ergebnis", datei, eingaben)).json() as Promise<AufteilungErgebnis>,
  });
}
