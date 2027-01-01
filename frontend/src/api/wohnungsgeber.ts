import { useMutation, useQuery } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";

export type WohnungsgeberEntwurf = Schemas["WohnungsgeberEntwurf"];

/** Vorbelegung der Wohnungsgeberbestätigung; immer frisch, weil sie von Mietern, Einheit und Eigentum abhängt. */
export function useWohnungsgeberEntwurf(vertragId: number) {
  return useQuery({
    queryKey: ["wohnungsgeberbestaetigung", vertragId],
    queryFn: () => auspacken(api.GET("/miete/vertraege/{vertrag_id}/wohnungsgeberbestaetigung", { params: { path: { vertrag_id: vertragId } } })),
    gcTime: 0,
    staleTime: Infinity,  // kein Nachladen, während das Formular offen ist
  });
}

/** PDF aus den geprüften Angaben herunterladen (POST, daher nicht über einen Link). */
export function useWohnungsgeberPdf(vertragId: number) {
  return useMutation({
    mutationFn: async (body: Schemas["WohnungsgeberEingabe"]) => {
      const datei = await auspacken(api.POST("/miete/vertraege/{vertrag_id}/wohnungsgeberbestaetigung.pdf", {
        params: { path: { vertrag_id: vertragId } }, body, parseAs: "blob",
      })) as Blob;
      const url = URL.createObjectURL(datei);
      const link = document.createElement("a");
      link.href = url;
      link.download = `wohnungsgeberbestaetigung_vertrag_${vertragId}.pdf`;
      document.body.append(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 10000);
    },
  });
}
