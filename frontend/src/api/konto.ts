import { useQuery } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";

export type Sitzung = Schemas["SitzungOut"];

export function useEigeneSitzungen() {
  return useQuery({
    queryKey: ["eigene-sitzungen"],
    queryFn: ({ signal }) => auspacken(api.GET("/auth/sitzungen", { signal })),
    gcTime: 0,
    staleTime: 0,
    refetchOnWindowFocus: true,
  });
}

export const passwortAendern = (body: Schemas["PasswortIn"]) => auspacken(api.POST("/auth/passwort", { body }));
export const eigeneSitzungBeenden = (referenz: string) =>
  auspacken(api.DELETE("/auth/sitzungen/{referenz}", { params: { path: { referenz } } }));

export function useTotpStatus() {
  return useQuery({
    queryKey: ["totp-status"],
    queryFn: ({ signal }) => auspacken(api.GET("/auth/totp", { signal })),
    gcTime: 0,
    staleTime: 0,
  });
}

export const totpEinrichtungBeginnen = (passwort: string) =>
  auspacken(api.POST("/auth/totp/einrichtung", { body: { passwort } }));

export const totpEinrichtungBestaetigen = (code: string) =>
  auspacken(api.POST("/auth/totp/bestaetigung", { body: { code } }));

export const totpCodesErneuern = (body: Schemas["TotpCodesIn"]) =>
  auspacken(api.POST("/auth/totp/wiederherstellungscodes", { body }));

/** gespeicherte Block-Anordnung einer Seite: Reihenfolge und eingeklappte Blöcke (03.12.2026) */
export type BlockEinstellung = { reihenfolge: string[]; eingeklappt: string[] };

type EinstellungOut = { schluessel: string; wert: BlockEinstellung };

/** Lädt eine Einstellung des eigenen Kontos; null, wenn nicht gesetzt. */
export function useKontoEinstellung(schluessel: string) {
  return useQuery({
    queryKey: ["konto-einstellung", schluessel],
    queryFn: ({ signal }) =>
      auspacken(api.GET("/konto/einstellungen/{schluessel}", { params: { path: { schluessel } }, signal })) as Promise<EinstellungOut | null>,
    staleTime: 5 * 60 * 1000,
    refetchOnWindowFocus: false,
  });
}

export const kontoEinstellungSpeichern = (schluessel: string, wert: BlockEinstellung) =>
  auspacken(api.PUT("/konto/einstellungen/{schluessel}", { params: { path: { schluessel } }, body: wert }));
