// Mietarten (23.11.2026): Index- und Staffelmiete, Verbraucherpreisindex.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { QueryClient } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";
import type { operations } from "./schema";

export type MietartUebersicht = Schemas["MietartUebersicht"];
export type IndexVorschlag = Schemas["IndexVorschlag"];
export type IndexVorschlagEingabe = NonNullable<operations["index_vorschlag_miete_vertraege__vertrag_id__indexanpassung_vorschlag_get"]["parameters"]["query"]>;
export type Indexanpassung = Schemas["IndexanpassungRead"];
export type IndexanpassungHistorisch = Schemas["IndexanpassungHistorischIn"];
export type IndexFaellig = Schemas["IndexFaellig"];
export type Vpi = Schemas["VpiRead"];

export const MIETARTEN: [string, string][] = [
  ["standard", "Standard (ohne Anpassungsklausel)"],
  ["index", "Indexmiete (§ 557b BGB)"],
  ["staffel", "Staffelmiete (§ 557a BGB)"],
];
export const NK_ARTEN: [string, string][] = [
  ["vorauszahlung", "Vorauszahlung mit Abrechnung"],
  ["pauschale", "Betriebskostenpauschale"],
  ["inklusiv", "Inklusiv-/Bruttomiete"],
];

const k = {
  mietart: (id: number) => ["mietart", id] as const,
  vorschlag: (id: number, daten: IndexVorschlagEingabe | null) => ["indexvorschlag", id, daten] as const,
  faellig: ["indexfaellig"] as const,
  vpi: ["vpi"] as const,
};

function auffrischen(qc: QueryClient, vertragId?: number) {
  if (vertragId !== undefined) {
    void qc.invalidateQueries({ queryKey: k.mietart(vertragId) });
    void qc.invalidateQueries({ queryKey: ["konditionen", vertragId] });
    void qc.invalidateQueries({ queryKey: ["mietkonto"] });
    void qc.invalidateQueries({ queryKey: ["indexbezug", vertragId] });
    void qc.invalidateQueries({ queryKey: ["indexhistorievorschau", vertragId] });
  }
  void qc.invalidateQueries({ queryKey: ["indexvorschlag"] });
  void qc.invalidateQueries({ queryKey: k.faellig });
  void qc.invalidateQueries({ queryKey: ["mietuebersicht"] });
}

export function useMietart(vertragId: number) {
  return useQuery({
    queryKey: k.mietart(vertragId),
    queryFn: () => auspacken(api.GET("/miete/vertraege/{vertrag_id}/mietart", { params: { path: { vertrag_id: vertragId } } })),
  });
}

export function useIndexVorschlag(vertragId: number, daten: IndexVorschlagEingabe | null) {
  return useQuery({
    queryKey: k.vorschlag(vertragId, daten),
    enabled: daten !== null,
    queryFn: () =>
      auspacken(
        api.GET("/miete/vertraege/{vertrag_id}/indexanpassung/vorschlag", {
          params: { path: { vertrag_id: vertragId }, query: daten ?? {} },
        }),
      ),
  });
}

export function useIndexBezug(vertragId: number, wirksam: string, basisjahr: number | undefined) {
  return useQuery({
    queryKey: ["indexbezug", vertragId, wirksam, basisjahr],
    enabled: /^\d{4}-\d{2}-\d{2}$/.test(wirksam),
    queryFn: () => auspacken(api.GET("/miete/vertraege/{vertrag_id}/indexanpassung/bezug", {
      params: { path: { vertrag_id: vertragId }, query: { wirksam_ab: wirksam, basisjahr } },
    })),
  });
}

export function useIndexAnpassen(vertragId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["IndexanpassungIn"]) =>
      auspacken(api.POST("/miete/vertraege/{vertrag_id}/indexanpassungen", { params: { path: { vertrag_id: vertragId } }, body })),
    onSuccess: () => auffrischen(qc, vertragId),
  });
}

export function useIndexHistorischVorschau(vertragId: number, daten: IndexanpassungHistorisch | null) {
  return useQuery({
    queryKey: ["indexhistorievorschau", vertragId, daten],
    enabled: daten !== null,
    queryFn: () => {
      if (daten === null) throw new Error("Für die Vorschau fehlen Angaben.");
      return auspacken(api.POST("/miete/vertraege/{vertrag_id}/indexanpassungen/historisch/vorschau", {
        params: { path: { vertrag_id: vertragId } }, body: daten,
      }));
    },
  });
}

export function useIndexHistorischSpeichern(vertragId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: IndexanpassungHistorisch) =>
      auspacken(api.POST("/miete/vertraege/{vertrag_id}/indexanpassungen/historisch", {
        params: { path: { vertrag_id: vertragId } }, body,
      })),
    onSuccess: () => auffrischen(qc, vertragId),
  });
}

export function useStaffelnAnlegen(vertragId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["StaffelnIn"]) =>
      auspacken(api.POST("/miete/vertraege/{vertrag_id}/staffeln", { params: { path: { vertrag_id: vertragId } }, body })),
    onSuccess: () => auffrischen(qc, vertragId),
  });
}

export function useIndexFaellig() {
  return useQuery({ queryKey: k.faellig, queryFn: () => auspacken(api.GET("/miete/indexanpassungen/faellig")) });
}

export function useVpi() {
  return useQuery({ queryKey: k.vpi, queryFn: () => auspacken(api.GET("/index/vpi", { params: { query: {} } })) });
}

export function useVpiSetzen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ monat, wert, basisjahr }: { monat: string; wert: number; basisjahr: number }) =>
      auspacken(api.PUT("/index/vpi/{monat}", { params: { path: { monat } }, body: { wert, basisjahr } })),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: k.vpi });
      auffrischen(qc);
    },
  });
}

export function useVpiLoeschen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => auspacken(api.DELETE("/index/vpi/{vpi_id}", { params: { path: { vpi_id: id } } })),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: k.vpi });
      auffrischen(qc);
    },
  });
}

// --- GENESIS-Online (Destatis) ---
export type GenesisStatus = Schemas["GenesisStatus"];
export type VpiVorschau = Schemas["VpiVorschau"];

export function useGenesis() {
  return useQuery({ queryKey: ["genesis"], queryFn: () => auspacken(api.GET("/index/genesis")) });
}

function useGenesisAendern<T, A>(fn: (a: A) => Promise<T>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["genesis"] });
      void qc.invalidateQueries({ queryKey: k.vpi });
      auffrischen(qc);
    },
  });
}

export const useGenesisToken = () => useGenesisAendern((token: string) => auspacken(api.PUT("/index/genesis/token", { body: { token } })));
export const useGenesisTokenLoeschen = () => useGenesisAendern(() => auspacken(api.DELETE("/index/genesis/token")));
/** `einmal`: Token nur für diesen Abruf (wird nicht gespeichert); null = gespeicherten Token verwenden. */
export type GenesisAbruf = { einmal: string | null; startjahr: number | null };
export const useGenesisVorschau = () =>
  useGenesisAendern(({ einmal, startjahr }: GenesisAbruf) => auspacken(api.POST("/index/genesis/vorschau", { body: { token: einmal, startjahr } })));
export const useGenesisUebernehmen = () =>
  useGenesisAendern(({ einmal, startjahr }: GenesisAbruf) => auspacken(api.POST("/index/genesis/uebernehmen", { body: { token: einmal, startjahr } })));

/** Wert aus der Indextabelle für Monat (JJJJ-MM) und Basisjahr, sonst undefined. */
export function indexAusTabelle(werte: Vpi[] | undefined, monat: string, basisjahr: string): Vpi | undefined {
  if (!/^\d{4}-\d{2}$/.test(monat) || !/^\d{4}$/.test(basisjahr)) return undefined;
  return werte?.find((x) => x.monat.slice(0, 7) === monat && x.basisjahr === Number(basisjahr));
}

export const indexText = (w: number) => w.toLocaleString("de-DE", { minimumFractionDigits: 1, maximumFractionDigits: 2 });

/** Faustregel wie im Backend: endgültige Werte erscheinen etwa Mitte des Folgemonats (10. bis 20.). */
export function veroeffentlichtBis(stichtag: string): { sicher: string; moeglich: string } | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(stichtag);
  if (!m) return null;
  const [j, mo, t] = [Number(m[1]), Number(m[2]), Number(m[3])];
  const monat = (n: number) => { const d = new Date(Date.UTC(j, mo - 1 - n, 1)); return `${String(d.getUTCMonth() + 1).padStart(2, "0")}/${d.getUTCFullYear()}`; };
  if (t >= 20) return { sicher: monat(1), moeglich: monat(1) };
  if (t < 10) return { sicher: monat(2), moeglich: monat(2) };
  return { sicher: monat(2), moeglich: monat(1) };
}
