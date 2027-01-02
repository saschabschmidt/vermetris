// Abfragen und Änderungen für Objekte, Einheiten, Mieter, Verträge und Konditionen.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { QueryClient } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";

export type Immobilie = Schemas["Immobilie"];
export type Einheit = Schemas["Einheit"];
export type Mieter = Schemas["Mieter"];
export type Mietvertrag = Schemas["Mietvertrag"];
export type Vertragspartei = Schemas["Vertragspartei"];
export type Kondition = Schemas["MietkonditionRead"];
export type Zahlung = Schemas["Zahlung"];
export type Erwerb = Schemas["ErwerbRead"];

const k = {
  immobilien: ["immobilien"] as const,
  einheiten: ["einheiten"] as const,
  erwerbe: ["erwerbe"] as const,
  mieter: ["mieter"] as const,
  vertraege: ["vertraege"] as const,
  vertrag: (id: number) => ["vertraege", id] as const,
  konditionen: (id: number) => ["konditionen", id] as const,
  zahlungen: (id: number) => ["zahlungen", id] as const,
};

/** Nach Stammdatenänderungen ist auch die Mietübersicht veraltet. */
function auffrischen(qc: QueryClient, ...schluessel: (readonly unknown[])[]) {
  for (const s of schluessel) void qc.invalidateQueries({ queryKey: s });
  void qc.invalidateQueries({ queryKey: ["mietuebersicht"] });
}

// --- Objekte ---
export function useImmobilien() {
  return useQuery({ queryKey: k.immobilien, queryFn: () => auspacken(api.GET("/immobilien/", { params: { query: { limit: 1000 } } })) });
}

export function useImmobilieAnlegen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["ImmobilieCreate"]) => auspacken(api.POST("/immobilien/", { body })),
    onSuccess: () => auffrischen(qc, k.immobilien),
  });
}

export function useImmobilieAendern() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Schemas["ImmobilieUpdate"] }) =>
      auspacken(api.PATCH("/immobilien/{immobilie_id}", { params: { path: { immobilie_id: id } }, body })),
    onSuccess: () => auffrischen(qc, k.immobilien),
  });
}

export const BUNDESLAENDER: [string, string][] = [
  ["BW", "Baden-Württemberg"], ["BY", "Bayern"], ["BE", "Berlin"], ["BB", "Brandenburg"], ["HB", "Bremen"],
  ["HH", "Hamburg"], ["HE", "Hessen"], ["MV", "Mecklenburg-Vorpommern"], ["NI", "Niedersachsen"],
  ["NW", "Nordrhein-Westfalen"], ["RP", "Rheinland-Pfalz"], ["SL", "Saarland"], ["SN", "Sachsen"],
  ["ST", "Sachsen-Anhalt"], ["SH", "Schleswig-Holstein"], ["TH", "Thüringen"],
];

export function useImmobilieLoeschen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => auspacken(api.DELETE("/immobilien/{immobilie_id}", { params: { path: { immobilie_id: id } } })),
    onSuccess: () => auffrischen(qc, k.immobilien),
  });
}

/** Bankbericht als PDF (öffnet im neuen Tab). */
export function bankberichtUrl(immobilieId: number): string {
  return `/api/reports/immobilien/${immobilieId}/bank`;
}

// --- Einheiten ---
export function useEinheiten() {
  return useQuery({ queryKey: k.einheiten, queryFn: () => auspacken(api.GET("/einheiten/")) });
}

export function useEinheit(id: number) {
  return useQuery({
    queryKey: [...k.einheiten, id],
    queryFn: () => auspacken(api.GET("/einheiten/{einheit_id}", { params: { path: { einheit_id: id } }, cache: "no-store" })),
    enabled: Number.isSafeInteger(id) && id > 0,
    staleTime: 0,
    gcTime: 0,
  });
}

export function useEinheitAnlegen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["EinheitCreate"]) => auspacken(api.POST("/einheiten/", { body })),
    onSuccess: () => auffrischen(qc, k.einheiten),
  });
}

export function useEinheitLoeschen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => auspacken(api.DELETE("/einheiten/{einheit_id}", { params: { path: { einheit_id: id } } })),
    onSuccess: () => auffrischen(qc, k.einheiten),
  });
}

export function useEinheitAendern() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Schemas["EinheitUpdate"] }) =>
      auspacken(api.PATCH("/einheiten/{einheit_id}", { params: { path: { einheit_id: id } }, body })),
    onSuccess: () => {
      auffrischen(qc, k.einheiten, k.erwerbe);
      void qc.invalidateQueries({ queryKey: ["portfolio-kpis"] });
    },
  });
}

// --- Erwerbe (Kaufvorgänge) ---
export function useErwerbe() {
  return useQuery({ queryKey: k.erwerbe, queryFn: () => auspacken(api.GET("/erwerbe")) });
}

export const erwerbAssistentSchluessel = (id: number) => ["erwerb-assistent", id] as const;

export function erwerbAssistentLaden(id: number, signal?: AbortSignal) {
  return auspacken(api.GET("/erwerbe/{erwerb_id}/assistent", { params: { path: { erwerb_id: id } }, signal }));
}

export function useErwerbAssistentStand(id: number) {
  return useQuery({
    queryKey: erwerbAssistentSchluessel(id), enabled: id > 0,
    queryFn: ({ signal }) => erwerbAssistentLaden(id, signal), staleTime: 0,
  });
}

export function erwerbGeaendert(qc: QueryClient) {
  void qc.invalidateQueries({ queryKey: ["kaufpreisaufteilung"] });
  auffrischen(qc, k.erwerbe, k.einheiten);
  void qc.invalidateQueries({ queryKey: ["portfolio-kpis"] });
}

export function useErwerbAnlegen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["ErwerbCreate"]) => auspacken(api.POST("/erwerbe", { body })),
    onSuccess: () => erwerbGeaendert(qc),
  });
}

/** Geführter Ablauf „Erwerb erfassen“: alles in einer Transaktion. */
export function useErwerbAssistent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["ErwerbAssistent"]) => auspacken(api.POST("/erwerbe/assistent", { body })),
    onSuccess: () => {
      erwerbGeaendert(qc);
      auffrischen(qc, k.immobilien);
      for (const key of ["eigentuemer", "anteile", "darlehen"]) void qc.invalidateQueries({ queryKey: [key] });
    },
  });
}

/** Vorschläge für Nebenkosten (Grunderwerbsteuer nach Land und Datum, Schätzwerte); speichert nichts. */
export function useNebenkostenVorschlag() {
  return useMutation({
    mutationFn: (query: { kaufpreis: number; datum: string; bundesland?: string | null; art?: string }) =>
      auspacken(api.GET("/erwerbe/nebenkosten/vorschlag", { params: { query: { ...query, bundesland: query.bundesland ?? undefined } } })),
  });
}

export function useErwerbAendern() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Schemas["ErwerbUpdate"] }) =>
      auspacken(api.PATCH("/erwerbe/{erwerb_id}", { params: { path: { erwerb_id: id } }, body })),
    onSuccess: (_, { body, id }) => {
      erwerbGeaendert(qc);
      if (body.objekte) auffrischen(qc, k.immobilien);
      void qc.invalidateQueries({ queryKey: erwerbAssistentSchluessel(id) });
      void qc.invalidateQueries({ queryKey: ["steuer"] });
    },
  });
}

export function useErwerbLoeschen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => auspacken(api.DELETE("/erwerbe/{erwerb_id}", { params: { path: { erwerb_id: id } } })),
    onSuccess: () => erwerbGeaendert(qc),
  });
}

export function erwerbName(e: Erwerb | undefined): string {
  if (!e) return "–";
  const [j, m, t] = e.datum.split("-");
  return `${e.bezeichnung ? `${e.bezeichnung} · ` : ""}${t}.${m}.${j}`;
}

/** Ist die Einheit heute (Haupt- oder weitere Einheit eines laufenden Vertrags) vermietet? */
export function aktiverVertragFuer(einheitId: number, vertraege: Mietvertrag[] | undefined, stichtag: string): Mietvertrag | undefined {
  return (vertraege ?? []).find(
    (v) => (v.einheit_ids.length ? v.einheit_ids : [v.einheit_id]).includes(einheitId) && v.startdatum <= stichtag && (!v.enddatum || v.enddatum >= stichtag),
  );
}

// --- Mieter ---
export function useMieter() {
  return useQuery({ queryKey: k.mieter, queryFn: () => auspacken(api.GET("/miete/mieter", { params: { query: { limit: 1000 } } })) });
}

export function useMieterAnlegen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["MieterCreate"]) => auspacken(api.POST("/miete/mieter", { body })),
    onSuccess: () => auffrischen(qc, k.mieter),
  });
}

/** Mieterdaten bearbeiten (PATCH /miete/mieter/{id}); lädt danach Mieter, Vertrag und Vertragslisten neu. */
export function useMieterBearbeiten(vertragId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Schemas["MieterUpdate"] }) =>
      auspacken(api.PATCH("/miete/mieter/{mieter_id}", { params: { path: { mieter_id: id } }, body })),
    onSuccess: () => auffrischen(qc, k.mieter, k.vertraege, k.vertrag(vertragId)),
  });
}

// --- Verträge ---
export function useVertraege() {
  return useQuery({ queryKey: k.vertraege, queryFn: () => auspacken(api.GET("/miete/vertraege", { params: { query: { limit: 1000 } } })) });
}

export function useVertragsueberschneidungen() {
  return useQuery({
    queryKey: [...k.vertraege, "ueberschneidungen"],
    queryFn: () => auspacken(api.GET("/miete/vertraege/ueberschneidungen")),
  });
}

export function useVertrag(id: number) {
  return useQuery({
    queryKey: k.vertrag(id),
    queryFn: () => auspacken(api.GET("/miete/vertraege/{vertrag_id}", { params: { path: { vertrag_id: id } } })),
  });
}

export function useVertragAnlegen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["MietvertragCreate"]) => auspacken(api.POST("/miete/vertraege", { body })),
    onSuccess: () => auffrischen(qc, k.vertraege),
  });
}

export function useVertragAendern(id: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["MietvertragUpdate"]) =>
      auspacken(api.PATCH("/miete/vertraege/{vertrag_id}", { params: { path: { vertrag_id: id } }, body })),
    onSuccess: () => auffrischen(qc, k.vertraege),
  });
}

export function useVertragLoeschen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => auspacken(api.DELETE("/miete/vertraege/{vertrag_id}", { params: { path: { vertrag_id: id } } })),
    onSuccess: () => auffrischen(qc, k.vertraege),
  });
}

// --- Vertragsparteien ---
function parteienGeaendert(qc: QueryClient, vertragId: number) {
  auffrischen(qc, k.vertraege, k.vertrag(vertragId));
}

/** Partei tritt in den Vertrag ein (POST .../parteien); Reihenfolge = nächste freie. Mit neuer_mieter wird auch die Mieterliste neu geladen. */
export function useParteiEintritt(vertragId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["ParteiEintrittIn"]) =>
      auspacken(api.POST("/miete/vertraege/{vertrag_id}/parteien", { params: { path: { vertrag_id: vertragId } }, body })),
    onSuccess: () => {
      parteienGeaendert(qc, vertragId);
      auffrischen(qc, k.mieter);
    },
  });
}

/** Austritt einer Partei setzen (POST .../parteien/{partei_id}/austritt). */
export function useParteiAustritt(vertragId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ parteiId, body }: { parteiId: number; body: Schemas["ParteiAustrittIn"] }) =>
      auspacken(api.POST("/miete/vertraege/{vertrag_id}/parteien/{partei_id}/austritt", { params: { path: { vertrag_id: vertragId, partei_id: parteiId } }, body })),
    onSuccess: () => parteienGeaendert(qc, vertragId),
  });
}

/** Partei korrigieren (PATCH .../parteien/{partei_id}). */
export function useParteiKorrigieren(vertragId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ parteiId, body }: { parteiId: number; body: Schemas["ParteiKorrekturIn"] }) =>
      auspacken(api.PATCH("/miete/vertraege/{vertrag_id}/parteien/{partei_id}", { params: { path: { vertrag_id: vertragId, partei_id: parteiId } }, body })),
    onSuccess: () => parteienGeaendert(qc, vertragId),
  });
}

// --- Konditionen ---
export function useKonditionen(vertragId: number) {
  return useQuery({
    queryKey: k.konditionen(vertragId),
    queryFn: () => auspacken(api.GET("/miete/vertraege/{vertrag_id}/konditionen", { params: { path: { vertrag_id: vertragId } } })),
  });
}

export function useKonditionAnlegen(vertragId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ body, vorherigeBeenden }: { body: Schemas["MietkonditionCreate"]; vorherigeBeenden: boolean }) =>
      auspacken(api.POST("/miete/kondition", { body, params: { query: { vorherige_beenden: vorherigeBeenden } } })),
    onSuccess: () => auffrischen(qc, k.konditionen(vertragId)),
  });
}

export function useKonditionAendern(vertragId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Schemas["MietkonditionUpdate"] }) =>
      auspacken(api.PATCH("/miete/konditionen/{kondition_id}", { params: { path: { kondition_id: id } }, body })),
    onSuccess: () => auffrischen(qc, k.konditionen(vertragId)),
  });
}

export function useKonditionLoeschen(vertragId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => auspacken(api.DELETE("/miete/konditionen/{kondition_id}", { params: { path: { kondition_id: id } } })),
    onSuccess: () => auffrischen(qc, k.konditionen(vertragId)),
  });
}

// --- Zahlungen eines Vertrags ---
export function useZahlungenDesVertrags(vertragId: number) {
  return useQuery({
    queryKey: k.zahlungen(vertragId),
    queryFn: () => auspacken(api.GET("/miete/zahlungen", { params: { query: { mietvertrag_id: vertragId } } })),
  });
}

// --- Anzeige-Hilfen ---
export function mieterName(m: Mieter | undefined): string {
  return m ? `${m.vorname} ${m.nachname}`.trim() : "–";
}

/**
 * Am Tag beteiligte Vertragsparteien in Reihenfolge (reihenfolge, id);
 * eintritt/austritt leer = offen (wie beteiligt() in app/services/vertragsparteien.py).
 */
export function parteienAm(parteien: Vertragspartei[] | undefined, tag: string): Vertragspartei[] {
  return (parteien ?? [])
    .filter((p) => (!p.eintritt || p.eintritt <= tag) && (!p.austritt || p.austritt >= tag))
    .sort((a, b) => a.reihenfolge - b.reihenfolge || a.id - b.id);
}

/**
 * Namen der am Tag beteiligten Parteien, mit " / " verbunden (Vollnamen
 * "Vorname Nachname" aus der Mieterliste, sonst partei.name aus der API).
 */
export function parteienText(parteien: Vertragspartei[] | undefined, tag: string, mieter?: Mieter[]): string {
  const namen = parteienAm(parteien, tag)
    .map((p) => {
      const m = mieter?.find((x) => x.id === p.mieter_id);
      return m ? `${m.vorname} ${m.nachname}`.trim() : p.name;
    })
    .filter((n) => n);
  return namen.length ? namen.join(" / ") : "–";
}

/** Parteienanzeige zum Stichtag, in die Vertragslaufzeit begrenzt. */
export function parteienTextVertrag(v: Pick<Mietvertrag, "parteien" | "startdatum" | "enddatum">, tag: string, mieter?: Mieter[]): string {
  const t = v.startdatum > tag ? v.startdatum : v.enddatum && v.enddatum < tag ? v.enddatum : tag;
  return parteienText(v.parteien, t, mieter);
}

export function einheitName(e: Einheit | undefined): string {
  if (!e) return "–";
  if (e.bezeichnung) return `${e.bezeichnung} (${e.typ})`;
  return e.flaeche ? `${e.typ} · ${String(e.flaeche).replace(".", ",")} m²` : e.typ;
}

export function summeKondition(k: Kondition): number {
  return Math.round(((k.kaltmiete ?? 0) + (k.nk_vorauszahlung ?? 0) + (k.stellplatzmiete ?? 0)) * 100) / 100;
}
