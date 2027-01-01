import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { QueryClient } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";

export type Mietkonto = Schemas["Mietkonto"];
export type KontoForderung = Schemas["KontoForderung"];
export type KontoZahlung = Schemas["KontoZahlung"];
export type Vorschlag = Schemas["ZuordnungVorschlag"];
export type OffeneZahlung = Schemas["Zahlung"];

export function useMietkonto(vertragId: number | null) {
  return useQuery({
    queryKey: ["mietkonto", vertragId],
    enabled: vertragId !== null,
    queryFn: async () => {
      await auspacken(api.POST("/miete/vertraege/{vertrag_id}/sollstellung", { params: { path: { vertrag_id: vertragId! } } }));
      return auspacken(api.GET("/miete/vertraege/{vertrag_id}/mietkonto", { params: { path: { vertrag_id: vertragId! } } }));
    },
  });
}

export function useOffeneZahlungen() {
  return useQuery({ queryKey: ["zahlungen-offen"], queryFn: () => auspacken(api.GET("/miete/zahlungen/offen")) });
}

export function useVorschlag(zahlungId: number) {
  return useQuery({
    queryKey: ["vorschlag", zahlungId],
    staleTime: 0,
    queryFn: async () => {
      await auspacken(api.POST("/miete/zahlungen/{zahlung_id}/sollstellung", { params: { path: { zahlung_id: zahlungId } } }));
      return auspacken(api.GET("/miete/zahlungen/{zahlung_id}/vorschlag", { params: { path: { zahlung_id: zahlungId } } }));
    },
  });
}

function zuordnungGeaendert(qc: QueryClient) {
  // „betriebskosten“: Die Zuordnung kann den Saldo einer Abrechnung überholen („Saldo veraltet“).
  for (const k of ["mietkonto", "zahlungen-offen", "mietuebersicht", "zahlungen", "vorschlag", "betriebskosten"]) void qc.invalidateQueries({ queryKey: [k] });
}

export function useZuordnen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ zahlungId, positionen, methode }: { zahlungId: number; positionen: { forderung_id: number; betrag: number }[]; methode: "manuell" | "vorschlag" }) =>
      auspacken(api.POST("/miete/zahlungen/{zahlung_id}/zuordnungen", { params: { path: { zahlung_id: zahlungId }, query: { methode } }, body: positionen })),
    onSuccess: () => zuordnungGeaendert(qc),
  });
}

export function useMietmonatAendern() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ zahlungId, mietmonat }: { zahlungId: number; mietmonat: string }) =>
      auspacken(api.POST("/miete/zahlungen/{zahlung_id}/mietmonat", { params: { path: { zahlung_id: zahlungId } }, body: { mietmonat } })),
    onSuccess: () => zuordnungGeaendert(qc),
  });
}

export function useZuordnungLoesen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => auspacken(api.DELETE("/miete/zuordnungen/{zuordnung_id}", { params: { path: { zuordnung_id: id } } })),
    onSuccess: () => zuordnungGeaendert(qc),
  });
}

export function useForderungserlass() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Schemas["ForderungserlassIn"] }) =>
      auspacken(api.POST("/miete/forderungen/{forderung_id}/erlasse", { params: { path: { forderung_id: id } }, body })),
    onSuccess: () => void qc.invalidateQueries(),
  });
}

/** Betrag einer bezahlten Forderung auf den Betrag laut Kondition setzen. */
export function useAnKonditionAngleichen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) =>
      auspacken(api.POST("/miete/forderungen/{forderung_id}/an-kondition-angleichen", { params: { path: { forderung_id: id } } })),
    onSuccess: () => void qc.invalidateQueries(),
  });
}

export function useErlassZuruecknehmen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, grund }: { id: number; grund: string }) =>
      auspacken(api.POST("/miete/erlasse/{erlass_id}/stornieren", { params: { path: { erlass_id: id } }, body: { grund } })),
    onSuccess: () => void qc.invalidateQueries(),
  });
}

const MONATE_KURZ = ["Jan.", "Feb.", "März", "Apr.", "Mai", "Juni", "Juli", "Aug.", "Sep.", "Okt.", "Nov.", "Dez."];

export function monatText(iso: string): string {
  const [j, m] = iso.split("-");
  return `${MONATE_KURZ[Number(m) - 1]} ${j}`;
}

// --- Kautionskonto ---
export type Kautionskonto = Schemas["Kautionskonto"];

export function useKautionskonto(vertragId: number) {
  return useQuery({
    queryKey: ["kaution", vertragId],
    queryFn: () => auspacken(api.GET("/miete/vertraege/{vertrag_id}/kaution", { params: { path: { vertrag_id: vertragId } } })),
  });
}

export function useKautionsbewegung(vertragId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["KautionsbewegungIn"]) =>
      auspacken(api.POST("/miete/vertraege/{vertrag_id}/kaution/bewegungen", { params: { path: { vertrag_id: vertragId } }, body })),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["kaution", vertragId] }),
  });
}

export function useKautionsbewegungLoeschen(vertragId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => auspacken(api.DELETE("/miete/kaution/bewegungen/{bewegung_id}", { params: { path: { bewegung_id: id } } })),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["kaution", vertragId] }),
  });
}

export function useKautionEinzahlen(vertragId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (z: { datum: string; betrag: number; kommentar: string | null; kautionsanteil_id?: number | null }) =>
      auspacken(api.POST("/miete/zahlungen", { body: { mietvertrag_id: vertragId, art: "kaution", status: "bezahlt", zuordnungen: [], nach_vorschlag_zuordnen: false, ...z } })),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["kaution", vertragId] });
      void qc.invalidateQueries({ queryKey: ["kautionsanteile", vertragId] });
      void qc.invalidateQueries({ queryKey: ["mietuebersicht"] });
    },
  });
}

// --- Kautionsanteile ---
export type Kautionsanteil = Schemas["KautionsanteilRead"];
export type Kautionsanteile = Schemas["KautionsanteileRead"];
export type VerrechnungsVorschlag = Schemas["VerrechnungsVorschlag"];

function kautionNeu(qc: ReturnType<typeof useQueryClient>, vertragId: number) {
  void qc.invalidateQueries({ queryKey: ["kaution", vertragId] });
  void qc.invalidateQueries({ queryKey: ["kautionsanteile", vertragId] });
  void qc.invalidateQueries({ queryKey: ["vertraege"] });
  void qc.invalidateQueries({ queryKey: ["mietuebersicht"] });
}

/** Alle Kautionsanteile des Vertrags mit Bestand je Anteil, Rückzahlungsvorschlag und Hinweisen (z. B. § 551 Abs. 1). */
export function useKautionsanteile(vertragId: number) {
  return useQuery({
    queryKey: ["kautionsanteile", vertragId],
    queryFn: () => auspacken(api.GET("/miete/vertraege/{vertrag_id}/kautionsanteile", { params: { path: { vertrag_id: vertragId } } })),
  });
}

export function useKautionsanteilAnlegen(vertragId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["KautionsanteilIn"]) =>
      auspacken(api.POST("/miete/vertraege/{vertrag_id}/kautionsanteile", { params: { path: { vertrag_id: vertragId } }, body })),
    onSuccess: () => kautionNeu(qc, vertragId),
  });
}

export function useKautionsanteilAendern(vertragId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ anteilId, body }: { anteilId: number; body: Schemas["KautionsanteilUpdate"] }) =>
      auspacken(api.PATCH("/miete/kautionsanteile/{anteil_id}", { params: { path: { anteil_id: anteilId } }, body })),
    onSuccess: () => kautionNeu(qc, vertragId),
  });
}

export function useKautionsanteilAufloesen(vertragId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (anteilId: number) => auspacken(api.DELETE("/miete/kautionsanteile/{anteil_id}", { params: { path: { anteil_id: anteilId } } })),
    onSuccess: () => kautionNeu(qc, vertragId),
  });
}

/** Bewegung (Zinsen/Rückzahlung/Einbehalt) auf einem Kautionsanteil. */
export function useAnteilBewegung(vertragId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ anteilId, body }: { anteilId: number; body: Schemas["KautionsbewegungIn"] }) =>
      auspacken(api.POST("/miete/kautionsanteile/{anteil_id}/bewegungen", { params: { path: { anteil_id: anteilId } }, body })),
    onSuccess: () => kautionNeu(qc, vertragId),
  });
}

/** Verrechnungsvorschlag bei Vertragsende (anteilig, Rundung nach dem größten Rest) – nur Anzeige, keine Buchung. */
export function useVerrechnungsVorschlag(vertragId: number) {
  return useMutation({
    mutationFn: (betrag: number) =>
      auspacken(api.GET("/miete/vertraege/{vertrag_id}/kaution/verrechnung", { params: { path: { vertrag_id: vertragId }, query: { betrag } } })),
  });
}

export function useRueckzahlungGuthaben(vertrag_id: number, datum: string) {
  return useQuery({
    queryKey: ["rueckzahlung-guthaben", vertrag_id, datum],
    enabled: vertrag_id > 0 && Boolean(datum),
    queryFn: () => auspacken(api.GET("/miete/vertraege/{vertrag_id}/rueckzahlung-guthaben", {
      params: { path: { vertrag_id }, query: { datum } },
    })),
  });
}

export function useRueckzahlungErfassen(vertrag_id: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["MietrueckzahlungIn"]) =>
      auspacken(api.POST("/miete/vertraege/{vertrag_id}/rueckzahlungen", { params: { path: { vertrag_id } }, body })),
    onSuccess: () => void qc.invalidateQueries(),
  });
}

export function useRueckzahlungStornieren(rueckzahlung_id: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (grund: string) =>
      auspacken(api.DELETE("/miete/rueckzahlungen/{rueckzahlung_id}", { params: { path: { rueckzahlung_id } }, body: { grund } })),
    onSuccess: () => void qc.invalidateQueries(),
  });
}
