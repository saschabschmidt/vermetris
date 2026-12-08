import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";

export type Zinsszenario = Schemas["Zinsszenario"];
export type ZinsszenarioDarlehen = Schemas["ZinsszenarioDarlehen"];
export type ZinsszenarioKapitaldienst = Schemas["ZinsszenarioKapitaldienst"];

export type ZinsszenarioAnnahmen = { zinssaetze: string[]; tilgung: string };

function abfrage(a: ZinsszenarioAnnahmen) {
  return { zinssaetze: a.zinssaetze.length ? a.zinssaetze : undefined, tilgung: a.tilgung };
}

export function useZinsszenario(annahmen: ZinsszenarioAnnahmen, aktiv = true) {
  return useQuery({
    queryKey: ["zinsszenario", annahmen],
    enabled: aktiv,
    placeholderData: keepPreviousData,
    queryFn: () => auspacken(api.GET("/finanzierung/zinsszenario", { params: { query: abfrage(annahmen) } })),
  });
}

export async function zinsszenarioPdf(annahmen: ZinsszenarioAnnahmen) {
  const abruf = api.GET("/finanzierung/zinsszenario.pdf", { params: { query: abfrage(annahmen) }, parseAs: "blob", cache: "no-store" });
  const datei = await auspacken(abruf) as Blob;
  const { response } = await abruf;
  const name = response.headers.get("Content-Disposition")?.match(/filename="([^"]+)"/)?.[1] ?? "zinsszenario.pdf";
  const url = URL.createObjectURL(datei);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
