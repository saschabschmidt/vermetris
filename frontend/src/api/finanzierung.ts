import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiFehler, api, auspacken, csrfLesen, fehlertext, sitzungsFetch } from "./client";
import type { Schemas } from "./client";

export type Darlehen = Schemas["DarlehenRead"];
export type DarlehenCreate = Schemas["DarlehenCreate"];
export type DarlehenUpdate = Schemas["DarlehenUpdate"];
export type Darlehensplan = Schemas["DarlehensplanRead"];
export type ZinsVorschlag = Schemas["ZinsVorschlag"];
export type Auszahlung = Schemas["Auszahlung"];

/** Nach jeder Änderung an Darlehen: Liste, Plan, Kennzahlen und Auswertungen neu laden. */
function neu(qc: ReturnType<typeof useQueryClient>) {
  for (const k of ["darlehen", "darlehensplan", "darlehen-ist", "darlehen-ist-plan", "zinsperioden", "sondertilgungen", "ratenaenderungen", "zinsen", "portfolio-kpis", "bewirtschaftung", "steuer", "ausgaben"]) {
    void qc.invalidateQueries({ queryKey: [k] });
  }
}

/** Aktualisiert auch die Ansichten, deren Werte aus dem Auszahlungsstand berechnet sind. */
export function auszahlungenNeu(qc: ReturnType<typeof useQueryClient>) {
  neu(qc);
  for (const k of ["auszahlungen", "analytics", "kennzahlen", "objektaenderungen"]) {
    void qc.invalidateQueries({ queryKey: [k] });
  }
}

export function useDarlehen(immobilieId?: number) {
  return useQuery({
    queryKey: ["darlehen", immobilieId],
    queryFn: () => auspacken(api.GET("/finanzierung/darlehen", { params: { query: { immobilie_id: immobilieId } } })),
  });
}
/** Bisher verwendete Kreditgeber zur Auswahl. */
export function useKreditgeber() {
  return useQuery({ queryKey: ["kreditgeber"], queryFn: () => auspacken(api.GET("/finanzierung/kreditgeber")) });
}
export function useDarlehenAnlegen() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: (body: DarlehenCreate) => auspacken(api.POST("/finanzierung/darlehen", { body })), onSuccess: () => neu(qc) });
}
export function useErwerbsFinanzierungSpeichern() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Schemas["ErwerbsFinanzierungSpeichern"] }) =>
      auspacken(api.POST("/finanzierung/erwerbe/{erwerb_id}/assistent", { params: { path: { erwerb_id: id } }, body })),
    onSuccess: () => {
      neu(qc);
      void qc.invalidateQueries({ queryKey: ["erwerbe"] });
    },
  });
}

export function useDarlehenAendern() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: DarlehenUpdate }) => auspacken(api.PATCH("/finanzierung/darlehen/{darlehen_id}", { params: { path: { darlehen_id: id } }, body })),
    onSuccess: () => neu(qc),
  });
}
export function useDarlehenLoeschen() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: (id: number) => auspacken(api.DELETE("/finanzierung/darlehen/{darlehen_id}", { params: { path: { darlehen_id: id } } })), onSuccess: () => neu(qc) });
}

export function usePlan(id: number) {
  return useQuery({ queryKey: ["darlehensplan", id], queryFn: () => auspacken(api.GET("/finanzierung/darlehen/{darlehen_id}/plan", { params: { path: { darlehen_id: id } } })) });
}

export function useZinsperioden(id: number) {
  return useQuery({ queryKey: ["zinsperioden", id], queryFn: () => auspacken(api.GET("/finanzierung/darlehen/{darlehen_id}/zinsperioden", { params: { path: { darlehen_id: id } } })) });
}
export function useZinsperiodeAnlegen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["ZinsperiodeCreate"]) => auspacken(api.POST("/finanzierung/darlehen/{darlehen_id}/zinsperioden", { params: { path: { darlehen_id: body.darlehen_id } }, body })),
    onSuccess: () => neu(qc),
  });
}
export function useZinsperiodeLoeschen() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: (id: number) => auspacken(api.DELETE("/finanzierung/zinsperioden/{zinsperiode_id}", { params: { path: { zinsperiode_id: id } } })), onSuccess: () => neu(qc) });
}

// Ratenänderungen: neue Rate, Tilgungsaussetzung, Ratenaussetzung.
export function useRatenaenderungen(id: number) {
  return useQuery({ queryKey: ["ratenaenderungen", id], queryFn: () => auspacken(api.GET("/finanzierung/darlehen/{darlehen_id}/ratenaenderungen", { params: { path: { darlehen_id: id } } })) });
}
export function useRatenaenderungAnlegen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["RatenaenderungCreate"]) => auspacken(api.POST("/finanzierung/darlehen/{darlehen_id}/ratenaenderungen", { params: { path: { darlehen_id: body.darlehen_id } }, body })),
    onSuccess: () => { neu(qc); void qc.invalidateQueries({ queryKey: ["ratenaenderungen"] }); },
  });
}
export function useRatenaenderungLoeschen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => auspacken(api.DELETE("/finanzierung/ratenaenderungen/{ratenaenderung_id}", { params: { path: { ratenaenderung_id: id } } })),
    onSuccess: () => { neu(qc); void qc.invalidateQueries({ queryKey: ["ratenaenderungen"] }); },
  });
}
/** Vorschau: Plan mit der Änderung berechnet, ohne zu speichern. */
export function useRatenaenderungVorschau(id: number) {
  return useMutation({
    mutationFn: (body: Schemas["RatenaenderungCreate"]) =>
      auspacken(api.POST("/finanzierung/darlehen/{darlehen_id}/ratenaenderungen/vorschau", { params: { path: { darlehen_id: id } }, body })),
  });
}

export function useSondertilgungen(id: number) {
  return useQuery({ queryKey: ["sondertilgungen", id], queryFn: () => auspacken(api.GET("/finanzierung/darlehen/{darlehen_id}/sondertilgungen", { params: { path: { darlehen_id: id } } })) });
}
export function useSondertilgungAnlegen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["SondertilgungCreate"]) => auspacken(api.POST("/finanzierung/darlehen/{darlehen_id}/sondertilgungen", { params: { path: { darlehen_id: body.darlehen_id } }, body })),
    onSuccess: () => neu(qc),
  });
}
export function useSondertilgungLoeschen() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: (id: number) => auspacken(api.DELETE("/finanzierung/sondertilgungen/{sondertilgung_id}", { params: { path: { sondertilgung_id: id } } })), onSuccess: () => neu(qc) });
}

// Belastungen am Darlehenskonto: erhöhen die Restschuld, Finanzierungskosten als Ausgabe.
export function useBelastungen(id: number) {
  return useQuery({ queryKey: ["belastungen", id], queryFn: () => auspacken(api.GET("/finanzierung/darlehen/{darlehen_id}/belastungen", { params: { path: { darlehen_id: id } } })) });
}
export function useBelastungAnlegen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Schemas["BelastungIn"] }) => auspacken(api.POST("/finanzierung/darlehen/{darlehen_id}/belastungen", { params: { path: { darlehen_id: id } }, body })),
    onSuccess: () => { neu(qc); qc.invalidateQueries({ queryKey: ["belastungen"] }); qc.invalidateQueries({ queryKey: ["ausgaben"] }); },
  });
}
export function useBelastungLoeschen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => auspacken(api.DELETE("/finanzierung/belastungen/{belastung_id}", { params: { path: { belastung_id: id } } })),
    onSuccess: () => { neu(qc); qc.invalidateQueries({ queryKey: ["belastungen"] }); qc.invalidateQueries({ queryKey: ["ausgaben"] }); },
  });
}

export function useAuszahlungen(id: number) {
  return useQuery({
    queryKey: ["auszahlungen", id],
    queryFn: ({ signal }) => auspacken(api.GET("/finanzierung/darlehen/{darlehen_id}/auszahlungen", {
      params: { path: { darlehen_id: id } }, signal, cache: "no-store",
    })),
    gcTime: 0,
  });
}

export function useAuszahlungAnlegen(darlehen_id: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (daten: Omit<Schemas["AuszahlungCreate"], "darlehen_id">) =>
      auspacken(api.POST("/finanzierung/darlehen/{darlehen_id}/auszahlungen", {
        params: { path: { darlehen_id } }, body: { ...daten, darlehen_id },
      })),
    onSuccess: () => auszahlungenNeu(qc),
  });
}

export function useAuszahlungAendern() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, daten }: { id: number; daten: Schemas["AuszahlungUpdate"] }) =>
      auspacken(api.PATCH("/finanzierung/auszahlungen/{auszahlung_id}", { params: { path: { auszahlung_id: id } }, body: daten })),
    onSuccess: () => auszahlungenNeu(qc),
  });
}

export function useAuszahlungLoeschen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => auspacken(api.DELETE("/finanzierung/auszahlungen/{auszahlung_id}", { params: { path: { auszahlung_id: id } } })),
    onSuccess: () => auszahlungenNeu(qc),
  });
}

/** Tilgungsplan der Bank als CSV hochladen (multipart, daher ohne openapi-fetch). */
export function useBankplanHochladen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, datei }: { id: number; datei: File }): Promise<Schemas["BankplanErgebnis"]> => {
      const form = new FormData();
      form.append("datei", datei);
      let antwort: Response;
      try {
        antwort = await sitzungsFetch(`/api/finanzierung/darlehen/${id}/bankplan/csv`, { method: "POST", headers: { "X-Vermetris-CSRF": csrfLesen() }, body: form });
      } catch {
        throw new ApiFehler(0, fehlertext(0, undefined));
      }
      const daten: unknown = await antwort.json().catch(() => undefined);
      if (!antwort.ok) throw new ApiFehler(antwort.status, fehlertext(antwort.status, daten));
      return daten as Schemas["BankplanErgebnis"];
    },
    onSuccess: () => neu(qc),
  });
}
export function useBankplanLoeschen() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: (id: number) => auspacken(api.DELETE("/finanzierung/darlehen/{darlehen_id}/bankplan", { params: { path: { darlehen_id: id } } })), onSuccess: () => neu(qc) });
}

export function useZinsen(id: number, von: string, bis: string) {
  return useQuery({
    queryKey: ["zinsen", id, von, bis],
    queryFn: () => auspacken(api.GET("/finanzierung/darlehen/{darlehen_id}/zinsen", { params: { path: { darlehen_id: id }, query: { von, bis } } })),
  });
}
export function useZinsenUebernehmen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, von, bis, zusammenfassen }: { id: number; von: string; bis: string; zusammenfassen: boolean }) =>
      auspacken(api.POST("/finanzierung/darlehen/{darlehen_id}/zinsen", { params: { path: { darlehen_id: id } }, body: { von, bis, zusammenfassen } })),
    onSuccess: () => neu(qc),
  });
}
/** Früher übernommene Zinsen eines Darlehens über mehrere Objekte ab dem gewählten Jahr auf die Objekte verteilen. */
export function useZinsenAufteilen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, abJahr }: { id: number; abJahr: number }) =>
      auspacken(api.POST("/finanzierung/darlehen/{darlehen_id}/zinsen/aufteilen", { params: { path: { darlehen_id: id } }, body: { ab_jahr: abJahr } })),
    onSuccess: () => neu(qc),
  });
}

export const ARTEN: [string, string][] = [["annuitaet", "Annuitätendarlehen"], ["endfaellig", "Endfällig / Tilgungsaussetzung"]];
export const ZINSMETHODEN: [string, string][] = [["30/360", "30/360 (üblich)"], ["act/365", "act/365"], ["act/360", "act/360"], ["act/act", "act/act (taggenau, 365/366)"]];
// Wann die Bank die Zinsen abrechnet; der Ratentag ergibt sich aus „Erste Rate“
export const ZINSBELASTUNGEN: [string, string][] = [["monatsende", "zum Monatsende (dem Darlehen belastet)"], ["ratentermin", "mit jeder Rate"]];
export const RATENTAGE: [string, string][] = [["erste_rate", "Tag der ersten Rate (z. B. 1. oder 15.)"], ["monatsende", "Monatsletzter"]];

// --- Tatsächlich gezahlte Raten ---
export type DarlehensZahlung = Schemas["DarlehensZahlungRead"];
export type DarlehensIstPlan = Schemas["DarlehensIstPlan"];

function istNeu(qc: ReturnType<typeof useQueryClient>) {
  for (const k of ["darlehen-ist", "darlehen-ist-plan", "audit"]) void qc.invalidateQueries({ queryKey: [k] });
}
export function useIstZahlungen(id: number, jahr: number) {
  return useQuery({ queryKey: ["darlehen-ist", id, jahr], queryFn: () => auspacken(api.GET("/finanzierung/darlehen/{darlehen_id}/ist-zahlungen", { params: { path: { darlehen_id: id }, query: { jahr } } })) });
}
export function useIstPlan(id: number, jahr: number) {
  return useQuery({ queryKey: ["darlehen-ist-plan", id, jahr], queryFn: () => auspacken(api.GET("/finanzierung/darlehen/{darlehen_id}/ist-plan", { params: { path: { darlehen_id: id }, query: { jahr } } })) });
}
export function useIstZahlungAnlegen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Schemas["DarlehensZahlungIn"] }) =>
      auspacken(api.POST("/finanzierung/darlehen/{darlehen_id}/ist-zahlungen", { params: { path: { darlehen_id: id } }, body })),
    onSuccess: () => istNeu(qc),
  });
}
export function useIstZahlungAufteilen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Schemas["DarlehensZahlungAufteilung"] }) =>
      auspacken(api.PATCH("/finanzierung/ist-zahlungen/{zahlung_id}", { params: { path: { zahlung_id: id } }, body })),
    onSuccess: () => istNeu(qc),
  });
}
export function useIstZahlungLoeschen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => auspacken(api.DELETE("/finanzierung/ist-zahlungen/{zahlung_id}", { params: { path: { zahlung_id: id } } })),
    onSuccess: () => istNeu(qc),
  });
}

// Zinsbescheinigung für private Darlehen
export type Zinsbescheinigung = Schemas["ZinsbescheinigungRead"];

export function useZinsbescheinigung(id: number, jahr: number) {
  return useQuery({
    queryKey: ["zinsbescheinigung", id, jahr],
    queryFn: () => auspacken(api.GET("/finanzierung/darlehen/{darlehen_id}/zinsbescheinigung", { params: { path: { darlehen_id: id }, query: { jahr } } })),
  });
}

/** Lädt das PDF und speichert es über den Content-Disposition-Dateinamen. */
export async function zinsbescheinigungPdfHerunterladen(id: number, jahr: number, darlehensnehmer?: string) {
  const abruf = api.GET("/finanzierung/darlehen/{darlehen_id}/zinsbescheinigung.pdf", {
    params: { path: { darlehen_id: id }, query: { jahr, darlehensnehmer: darlehensnehmer || undefined } }, parseAs: "blob", cache: "no-store",
  });
  const datei = await auspacken(abruf) as Blob;
  const { response } = await abruf;
  const name = response.headers.get("Content-Disposition")?.match(/filename="([^"]+)"/)?.[1] ?? `zinsbescheinigung_${id}_${jahr}.pdf`;
  const url = URL.createObjectURL(datei);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function useZinsbescheinigungAblegen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, jahr, darlehensnehmer }: { id: number; jahr: number; darlehensnehmer?: string }) =>
      auspacken(api.POST("/finanzierung/darlehen/{darlehen_id}/zinsbescheinigung/ablegen",
        { params: { path: { darlehen_id: id }, query: { jahr, ...(darlehensnehmer ? { darlehensnehmer } : {}) } } })),
    onSuccess: () => { neu(qc); void qc.invalidateQueries({ queryKey: ["dokumente"] }); void qc.invalidateQueries({ queryKey: ["audit"] }); },
  });
}
