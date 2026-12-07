// Einstellungen: Datensicherung und System (23.11.2026).
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiFehler, api, auspacken, csrfLesen, fehlertext, sitzungsFetch } from "./client";
import type { Schemas } from "./client";

export type SicherungStatus = Schemas["SicherungStatus"];
export type SicherungZiel = Schemas["SicherungZielRead"];
export type SicherungLauf = Schemas["SicherungLaufRead"];
export type ZielEingabe = Schemas["SicherungZielIn"];
export type KennzahlEinstellungen = Schemas["KennzahlEinstellungenRead"];

const k = { status: ["sicherung"] as const, system: ["system"] as const, kennzahlen: ["einstellungen", "kennzahlen"] as const };

/** Kennzahl-Einstellungen (03.12.2026): Wertbasis für den LTV. */
export function useKennzahlEinstellungen() {
  return useQuery({ queryKey: k.kennzahlen, queryFn: () => auspacken(api.GET("/einstellungen/kennzahlen")) });
}

/** Wertbasis ändern; alle LTV-Anzeigen und Banktabellen laden danach neu. */
export function useKennzahlEinstellungenSpeichern() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["KennzahlEinstellungenIn"]) => auspacken(api.PUT("/einstellungen/kennzahlen", { body })),
    onSuccess: async () => {
      await Promise.all([
        qc.invalidateQueries({ queryKey: k.kennzahlen }),
        qc.invalidateQueries({ queryKey: ["portfolio-kpis"] }),
        qc.invalidateQueries({ queryKey: ["banktabellen"] }),
        qc.invalidateQueries({ queryKey: ["analytics"] }),
      ]);
    },
  });
}

export function useSicherung() {
  return useQuery({
    queryKey: k.status,
    queryFn: () => auspacken(api.GET("/einstellungen/sicherung")),
    // Während eines Laufs regelmäßig nachsehen
    refetchInterval: (q) => (q.state.data?.laeuft ? 3000 : false),
  });
}

function useAendern<T, A>(fn: (a: A) => Promise<T>) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: fn, onSuccess: () => void qc.invalidateQueries({ queryKey: k.status }) });
}

export const useEinstellungSpeichern = () =>
  useAendern((body: Schemas["SicherungEinstellungIn"]) => auspacken(api.PUT("/einstellungen/sicherung", { body })));
export const useEinrichten = () =>
  useAendern((vorhandenes: string | null) =>
    auspacken(api.POST("/einstellungen/sicherung/einrichten", { body: { vorhandenes_passwort: vorhandenes } })));
export const useZielAnlegen = () => useAendern((body: ZielEingabe) => auspacken(api.POST("/einstellungen/sicherung/ziele", { body })));
export const useZielAendern = () =>
  useAendern(({ id, body }: { id: number; body: ZielEingabe }) =>
    auspacken(api.PUT("/einstellungen/sicherung/ziele/{ziel_id}", { params: { path: { ziel_id: id } }, body })));
export const useZielLoeschen = () =>
  useAendern((id: number) => auspacken(api.DELETE("/einstellungen/sicherung/ziele/{ziel_id}", { params: { path: { ziel_id: id } } })));
export const useZielVerbinden = () =>
  useAendern((id: number) => auspacken(api.POST("/einstellungen/sicherung/ziele/{ziel_id}/verbinden", { params: { path: { ziel_id: id } } })));
export const useJetztSichern = () => useAendern(() => auspacken(api.POST("/einstellungen/sicherung/jetzt")));
export const useJetztPruefen = () => useAendern(() => auspacken(api.POST("/einstellungen/sicherung/pruefen")));

/** Notfallblatt als PDF herunterladen (POST mit Passwortbestätigung, daher nicht über einen Link). */
export function useNotfallblatt() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (passwort: string) => {
      let antwort: Response;
      try {
        antwort = await sitzungsFetch("/api/einstellungen/sicherung/notfallblatt", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-Vermetris-CSRF": csrfLesen() },
          body: JSON.stringify({ passwort }),
          credentials: "same-origin",
        });
      } catch {
        throw new ApiFehler(0, fehlertext(0, undefined));
      }
      if (!antwort.ok) {
        const body: unknown = await antwort.json().catch(() => undefined);
        throw new ApiFehler(antwort.status, fehlertext(antwort.status, body));
      }
      const url = URL.createObjectURL(await antwort.blob());
      const a = document.createElement("a");
      a.href = url;
      a.download = "vermetris-notfallblatt.pdf";
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 10000);
    },
    onSuccess: () => void qc.invalidateQueries({ queryKey: k.status }),
  });
}

export function useSystem() {
  return useQuery({ queryKey: k.system, queryFn: () => auspacken(api.GET("/einstellungen/system")) });
}
