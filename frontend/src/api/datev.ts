import { useQuery } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";

export type DatevExport = Schemas["DatevExport"];
export type DatevPosten = Schemas["DatevPosten"];
export type DatevPrueffall = Schemas["DatevPrueffall"];

export function useDatevVorschau(bankkontoId: number | null, monat: string, beispiel: boolean) {
  return useQuery({
    queryKey: ["datev-vorschau", bankkontoId, monat, beispiel],
    enabled: (beispiel || bankkontoId !== null) && /^20\d{2}-(0[1-9]|1[0-2])$/.test(monat),
    staleTime: 0,
    gcTime: 0,
    queryFn: () => auspacken(api.GET("/datev/vorschau", {
      params: { query: { bankkonto_id: beispiel ? undefined : bankkontoId ?? undefined, monat: monat + "-01" } },
      cache: "no-store",
    })),
  });
}

export async function datevHerunterladen(body: DatevExport) {
  const abruf = api.POST("/datev/buchungsstapel", { body, parseAs: "blob" });
  const datei = await auspacken(abruf);
  const { response } = await abruf;
  const name = response.headers.get("Content-Disposition")?.match(/filename="([^"]+)"/)?.[1] ?? "EXTF_Vermetris.csv";
  const url = URL.createObjectURL(datei);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
