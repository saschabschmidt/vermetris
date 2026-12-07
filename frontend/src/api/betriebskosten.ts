import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";
import type { paths } from "./schema";

export type BetriebskostenAbrechnung = Schemas["AbrechnungRead"];
export type BetriebskostenFassung = Schemas["FassungRead"];
export type FassungIn = Schemas["FassungIn"];
export type BerechnungIn = Schemas["BerechnungIn-Input"];
export type KostenzeileIn = Schemas["KostenzeileIn-Input"];
export type BerechnungsErgebnis = Schemas["BerechnungRead"];

export type BerechnungsEntwurf = Schemas["BerechnungsEntwurf"];

// Vorbelegung für „Abrechnung erstellen“: Zeitraum, Mietzeit, Anschriften, Zeilen der Vorjahresabrechnung (07.12.2026).
export function useBetriebskostenEntwurf(vertragId: number, aktiv = true) {
  return useQuery({
    queryKey: ["betriebskosten-entwurf", vertragId],
    enabled: aktiv,
    // Der Vorschlag hängt an den bisherigen Abrechnungen: nie aus dem Cache vorbelegen
    // (gcTime 0 verwirft ihn beim Schließen) und während der Eingabe nicht neu laden.
    staleTime: 0,
    gcTime: 0,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    queryFn: () => auspacken(api.GET("/betriebskosten/vertraege/{vertrag_id}/entwurf", { params: { path: { vertrag_id: vertragId } } })),
  });
}

export function useBetriebskostenVorschau(vertragId: number) {
  return useMutation({
    mutationFn: (body: BerechnungIn) => auspacken(api.POST("/betriebskosten/vertraege/{vertrag_id}/vorschau", {
      params: { path: { vertrag_id: vertragId } }, body,
    })),
  });
}
export type AusgleichIn = Schemas["AusgleichIn"];

export const umfangText = { gesamt: "Betriebs- und Heizkosten", betriebskosten: "Betriebskosten", heizkosten: "Heizkosten" };
export const ausgleichText: Record<string, string> = {
  nachzahlung: "Nachzahlung", erstattung: "Erstattung", aufrechnung: "Aufrechnung", ruecklastschrift: "Rücklastschrift",
};

export function saldoText(saldo: number) {
  return saldo > 0 ? "Nachforderung" : saldo < 0 ? "Guthaben" : "Ausgeglichen";
}

export function useBetriebskosten(vertragId: number | null) {
  return useQuery({
    queryKey: ["betriebskosten", vertragId],
    enabled: vertragId !== null,
    queryFn: () => auspacken(api.GET("/betriebskosten/vertraege/{vertrag_id}", { params: { path: { vertrag_id: vertragId! } } })),
  });
}

type Vorauszahlungszeitraum = paths["/betriebskosten/vertraege/{vertrag_id}/vorauszahlungsvorschlag"]["get"]["parameters"]["query"];

export function useBetriebskostenVorauszahlungsvorschlag(
  vertragId: number, zeitraum: Vorauszahlungszeitraum, aktiv: boolean,
) {
  return useQuery({
    queryKey: ["mietkonto", vertragId, "betriebskosten-vorauszahlungen", zeitraum],
    enabled: aktiv && !!zeitraum.von && !!zeitraum.bis && zeitraum.von <= zeitraum.bis,
    queryFn: () => auspacken(api.GET("/betriebskosten/vertraege/{vertrag_id}/vorauszahlungsvorschlag", {
      params: { path: { vertrag_id: vertragId }, query: zeitraum },
    })),
  });
}

export function useEigeneBetriebskosten(vertragId: number | null) {
  return useQuery({
    queryKey: ["eigene-betriebskosten", vertragId],
    enabled: vertragId !== null,
    gcTime: 0,
    queryFn: () => auspacken(api.GET("/betriebskosten/eigene", {
      params: { query: { vertrag_id: vertragId! } }, cache: "no-store",
    })),
  });
}

type Aenderung =
  | { art: "erstellen"; vertragId: number; abrechnungId?: number; body: Schemas["BerechnungSpeichern"] }
  | { art: "anlegen"; vertragId: number; body: Schemas["AbrechnungIn"] }
  | { art: "fassung"; id: number; body: FassungIn }
  | { art: "uebernehmen"; id: number; body: Schemas["UebernahmeIn"] }
  | { art: "vorauszahlung"; id: number; body: Schemas["VorschussIn"] }
  | { art: "ausgleich"; id: number; body: AusgleichIn }
  | { art: "storno"; id: number; body: Schemas["AusgleichStornoIn"] };

export function useBetriebskostenAendern() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (a: Aenderung) => {
      if (a.art === "erstellen") {
        return a.abrechnungId
          ? auspacken(api.POST("/betriebskosten/{abrechnung_id}/neu-berechnen", {
            params: { path: { abrechnung_id: a.abrechnungId } }, body: a.body,
          }))
          : auspacken(api.POST("/betriebskosten/vertraege/{vertrag_id}/erstellen", {
            params: { path: { vertrag_id: a.vertragId } }, body: a.body,
          }));
      }
      if (a.art === "anlegen") {
        return auspacken(api.POST("/betriebskosten/vertraege/{vertrag_id}", { params: { path: { vertrag_id: a.vertragId } }, body: a.body }));
      }
      if (a.art === "storno") {
        return auspacken(api.POST("/betriebskosten/ausgleiche/{ausgleich_id}/stornieren", { params: { path: { ausgleich_id: a.id } }, body: a.body }));
      }
      const params = { path: { abrechnung_id: a.id } };
      switch (a.art) {
        case "fassung": return auspacken(api.POST("/betriebskosten/{abrechnung_id}/fassungen", { params, body: a.body }));
        case "uebernehmen": return auspacken(api.POST("/betriebskosten/{abrechnung_id}/uebernehmen", { params, body: a.body }));
        case "vorauszahlung": return auspacken(api.POST("/betriebskosten/{abrechnung_id}/vorauszahlung", { params, body: a.body }));
        case "ausgleich": return auspacken(api.POST("/betriebskosten/{abrechnung_id}/ausgleiche", { params, body: a.body }));
      }
    },
    onSuccess: () => {
      for (const key of ["betriebskosten", "eigene-betriebskosten", "mietkonto", "mietuebersicht", "zahlungen",
        "zahlungen-offen", "konditionen", "bankumsaetze", "steuer", "q5", "dokumente"]) {
        void qc.invalidateQueries({ queryKey: [key] });
      }
    },
  });
}
