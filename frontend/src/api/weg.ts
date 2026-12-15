import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";

export type WegAbrechnung = Schemas["WegAbrechnungRead"];
export type WegAbrechnungIn = Schemas["WegAbrechnungIn"];
export type WegPositionIn = Schemas["WegPositionIn"];

const k = { alle: ["weg-abrechnungen"] as const };

/** Jahresabrechnungen der WEG für eine oder mehrere Einheiten, neueste zuerst. */
export function useWegAbrechnungen(einheitIds: number[]) {
  const ids = [...new Set(einheitIds)].sort((a, b) => a - b);
  return useQuery({
    queryKey: [...k.alle, ids],
    enabled: ids.length > 0,
    queryFn: () => auspacken(api.GET("/weg-abrechnungen", { params: { query: { einheit_id: ids } } })),
  });
}

export function useWegAbrechnungSpeichern() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id?: number; body: WegAbrechnungIn }) => id
      ? auspacken(api.PUT("/weg-abrechnungen/{abrechnung_id}", { params: { path: { abrechnung_id: id } }, body }))
      : auspacken(api.POST("/weg-abrechnungen", { body })),
    onSuccess: () => void qc.invalidateQueries({ queryKey: k.alle }),
  });
}

export function useWegAbrechnungLoeschen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => auspacken(api.DELETE("/weg-abrechnungen/{abrechnung_id}", { params: { path: { abrechnung_id: id } } })),
    onSuccess: () => void qc.invalidateQueries({ queryKey: k.alle }),
  });
}

/** Kostenarten, die in einer WEG-Jahresabrechnung vorkommen (keine Finanzierung, kein Hausgeld). */
export const WEG_OHNE = new Set([
  "hausgeld_umlagefaehig", "hausgeld_nicht_umlagefaehig", "weg_ruecklage", "schuldzinsen", "geldbeschaffung",
  "kontofuehrung", "fahrtkosten", "hauptmiete", "rechtsverfolgung",
]);
/** Telekommunikation ist bei Wohnraum nur unter Bedingungen umlegbar und wird wie in der Betriebskostenabrechnung zugelassen. */
export const TELEKOMMUNIKATION = new Set(["kabel_grundgebuehren", "tk_betriebsstrom", "glasfaser_bereitstellung"]);
export const HEIZUNG = "heizung_warmwasser";

/** Zähler/Nenner als deutscher Text ohne überflüssige Nullen: "85.000000" → "85", "4.888" → "4,888". */
export function zahlText(wert: string | number | null | undefined): string {
  return wert == null || wert === "" ? "" : String(Number(wert)).replace(".", ",");
}
