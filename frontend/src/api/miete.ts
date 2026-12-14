import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";

export type Uebersicht = Schemas["Mietuebersicht"];
export type UebersichtZeile = Schemas["UebersichtZeile"];
export type ZahlungsArt = Schemas["ZahlungCreate"]["art"];

export const schluessel = {
  uebersicht: (jahr: number, monat: number) => ["mietuebersicht", jahr, monat] as const,
  alleUebersichten: ["mietuebersicht"] as const,
  beendeteSalden: ["mietuebersicht", "beendete-salden"] as const,  // mit den Übersichten neu laden
};

export type BeendeterSaldo = Schemas["BeendeterSaldo"];

/** Beendete Verträge mit offenem Rückstand oder Guthaben (14.12.2026); nur laden, wenn die Anzeige eingeschaltet ist. */
export function useBeendeteSalden(aktiv: boolean) {
  return useQuery({
    queryKey: schluessel.beendeteSalden,
    queryFn: () => auspacken(api.GET("/miete/beendete-salden")),
    enabled: aktiv,
  });
}

export function useMietuebersicht(jahr: number, monat: number) {
  return useQuery({
    queryKey: schluessel.uebersicht(jahr, monat),
    queryFn: async () => {
      const bis_monat = `${jahr}-${String(monat).padStart(2, "0")}-01`;
      await auspacken(api.POST("/miete/sollstellungen", { params: { query: { bis_monat } } }));
      return auspacken(api.GET("/miete/uebersicht", { params: { query: { jahr, monat } } }));
    },
  });
}

export type NeueZahlung = {
  mietvertrag_id: number;
  datum: string;
  betrag: number;
  art: ZahlungsArt;
  kommentar: string | null;
  zuordnungen: { forderung_id: number; betrag: number }[];
  /** bei Art „kaution“ Pflicht, wenn der Vertrag mehrere Kautionsanteile hat (sonst automatisch der einzige). */
  kautionsanteil_id?: number | null;
  /** Statt fester Zuordnung: Vorschlag des Mietkontos (genannter Monat, sonst laufender Monat; Rest bleibt Guthaben). */
  nach_vorschlag_zuordnen?: boolean;
  /** Oder: diesem Mietmonat (Monatserster) zuordnen; der Server verteilt auf dessen offene Forderungen. */
  mietmonat?: string | null;
};

export function useZahlungBuchen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (z: NeueZahlung) =>
      auspacken(api.POST("/miete/zahlungen", { body: { ...z, nach_vorschlag_zuordnen: z.nach_vorschlag_zuordnen ?? false, status: "bezahlt" } })),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: schluessel.alleUebersichten });
      void qc.invalidateQueries({ queryKey: ["zahlungen"] });
    },
  });
}

/** Zahlung mit Begründung stornieren: ein unveränderlicher Snapshot bleibt im Korrekturprotokoll. */
export function useZahlungStornieren() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ zahlungId, grund }: { zahlungId: number; grund: string }) =>
      auspacken(api.POST("/miete/zahlungen/{zahlung_id}/stornieren", { params: { path: { zahlung_id: zahlungId } }, body: { grund } })),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: schluessel.alleUebersichten });
      void qc.invalidateQueries({ queryKey: ["zahlungen"] });
      void qc.invalidateQueries({ queryKey: ["mietkonto"] });
    },
  });
}
