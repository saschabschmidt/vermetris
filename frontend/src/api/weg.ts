import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";
import { formatEUR } from "../design";

export type WegAbrechnung = Schemas["WegAbrechnungRead"];
export type WegAbrechnungIn = Schemas["WegAbrechnungIn"];
export type WegPositionIn = Schemas["WegPositionIn"];
export type Wirtschaftsplan = Schemas["WirtschaftsplanRead"];
export type WirtschaftsplanIn = Schemas["WirtschaftsplanIn"];

const k = { alle: ["weg-abrechnungen"] as const, plaene: ["wirtschaftsplaene"] as const };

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
    // Auf die neue Liste warten: Ein gleich danach geöffneter Wirtschaftsplan übernimmt daraus die Positionen.
    onSuccess: () => qc.invalidateQueries({ queryKey: k.alle }),
  });
}

export function useWegAbrechnungLoeschen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => auspacken(api.DELETE("/weg-abrechnungen/{abrechnung_id}", { params: { path: { abrechnung_id: id } } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: k.alle }),
  });
}

/** Wirtschaftspläne für eine oder mehrere Einheiten, neueste zuerst. */
export function useWirtschaftsplaene(einheitIds: number[]) {
  const ids = [...new Set(einheitIds)].sort((a, b) => a - b);
  return useQuery({
    queryKey: [...k.plaene, ids],
    enabled: ids.length > 0,
    queryFn: () => auspacken(api.GET("/wirtschaftsplaene", { params: { query: { einheit_id: ids } } })),
  });
}

/** Ein Plan ändert die Hausgeld-Serie, deshalb auch Vorlagen und Termine neu laden; gewartet wird nur auf die Pläne. */
function nachPlan(qc: ReturnType<typeof useQueryClient>) {
  for (const queryKey of [["vorlagen"], ["kostenserien"], ["termine"], ["bewirtschaftung"]]) void qc.invalidateQueries({ queryKey });
  return qc.invalidateQueries({ queryKey: k.plaene });
}

export function useWirtschaftsplanSpeichern() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id?: number; body: WirtschaftsplanIn }) => id
      ? auspacken(api.PUT("/wirtschaftsplaene/{plan_id}", { params: { path: { plan_id: id } }, body }))
      : auspacken(api.POST("/wirtschaftsplaene", { body })),
    onSuccess: () => nachPlan(qc),
  });
}

export function useWirtschaftsplanLoeschen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => auspacken(api.DELETE("/wirtschaftsplaene/{plan_id}", { params: { path: { plan_id: id } } })),
    onSuccess: () => nachPlan(qc),
  });
}

/** Gelöschte Hausgeld-Serie aus dem Plan neu anlegen; erfasste Raten werden wieder verknüpft. */
export function useHausgeldSerieWiederherstellen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => auspacken(api.POST("/wirtschaftsplaene/{plan_id}/serie-wiederherstellen", { params: { path: { plan_id: id } } })),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["ausgaben"] });
      return nachPlan(qc);
    },
  });
}

/** Abrechnungsspitze bzw. Ausgleich als Ausgabe anlegen. */
export function useWegBuchen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ art, id, datum }: { art: "spitze" | "ausgleich"; id: number; datum: string }): Promise<void> => {
      if (art === "spitze") {
        await auspacken(api.POST("/weg-abrechnungen/{abrechnung_id}/spitze-buchen", { params: { path: { abrechnung_id: id } }, body: { datum } }));
      } else {
        await auspacken(api.POST("/wirtschaftsplaene/{plan_id}/ausgleich-buchen", { params: { path: { plan_id: id } }, body: { datum } }));
      }
    },
    onSuccess: () => {
      for (const queryKey of [k.alle, k.plaene, ["ausgaben"], ["bewirtschaftung"]]) void qc.invalidateQueries({ queryKey });
    },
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

/** Betrag aus der API als Eingabetext („1200.5“ → „1200,50“), leer bei null. */
export function euro(wert: string | number | null | undefined): string {
  return wert == null ? "" : (Number(wert)).toFixed(2).replace(".", ",");
}

export type Anteile = { umlagefaehig: string | number; nicht_umlagefaehig: string | number; ruecklage: string | number };

/** Hausgeldanteile als Text, ohne Nullbeträge: „umlagefähig 240,00 €, nicht umlagefähig 100,00 €“. */
export function anteileText(a: Anteile): string {
  return ([["umlagefähig", a.umlagefaehig], ["nicht umlagefähig", a.nicht_umlagefaehig], ["Rücklage", a.ruecklage]] as const)
    .filter(([, b]) => Number(b) !== 0).map(([n, b]) => `${n} ${formatEUR(Number(b))}`).join(", ");
}

/** Übliche Umlageschlüssel einer WEG-Abrechnung zur Auswahl; eigene Schlüssel bleiben möglich. */
export const WEG_SCHLUESSEL = ["MEA", "Wohnfläche", "Einheiten", "Personen", "Verbrauch"];

/**
 * Stichworte für die Kostenart, in dieser Reihenfolge geprüft (spezielle vor allgemeinen,
 * z. B. „Reparatur Wasserleitung“ als Instandhaltung, „Warmwasser“ vor „Wasser“, „Straßenreinigung“ vor „Reinigung“).
 */
const KOSTENART_STICHWORTE: [string, string[]][] = [
  ["instandhaltung", ["instandhaltung", "instandsetzung", "reparatur", "erhaltung", "sanierung"]],
  ["grundsteuer", ["grundsteuer"]],
  ["heizung_warmwasser", ["heiz", "warmwasser", "wärme", "brennstoff"]],
  ["muell_strassenreinigung", ["müll", "abfall", "straßenreinigung", "strassenreinigung"]],
  ["wasser_abwasser", ["wasser", "entwässerung", "kanal"]],
  ["aufzug", ["aufzug", "fahrstuhl", "lift"]],
  ["schornsteinfeger", ["schornstein", "kamin"]],
  ["hausreinigung", ["reinigung", "ungeziefer", "schädling"]],
  ["gartenpflege", ["garten", "grünanlage", "grünpflege"]],
  ["hauswart", ["hauswart", "hausmeister"]],
  ["kabel_grundgebuehren", ["kabel"]],
  ["allgemeinstrom", ["strom", "beleuchtung"]],
  ["versicherung", ["versicherung"]],
  ["sonstige_betriebskosten", ["rauchmelder", "rauchwarnmelder", "dachrinne", "feuerlöscher", "brandschutz", "legionellen"]],
  ["verwaltung", ["verwalt", "bankgebühr", "kontoführung", "beirat", "eigentümerversammlung"]],
  ["rechts_steuerberatung", ["anwalt", "steuerber", "rechtsberat"]],
];

/** Kostenart aus der Bezeichnung der Verwaltung ableiten; null, wenn kein Stichwort passt. */
export function kostenartAusBezeichnung(bezeichnung: string): string | null {
  const text = bezeichnung.toLocaleLowerCase("de");
  // Rücklage ist keine Kostenposition (Zuführung steht oben), eine Entnahme braucht die Kostenart der Maßnahme.
  if (!text.trim() || text.includes("rücklage")) return null;
  return KOSTENART_STICHWORTE.find(([, worte]) => worte.some((w) => text.includes(w)))?.[0] ?? null;
}
