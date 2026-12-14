import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";

export type Bankvorschau = Schemas["Bankvorschau"];
export type FinanzierungZeile = Schemas["FinanzierungZeile"];
export type EigentumZeile = Schemas["EigentumZeile"];
export type AdressZeile = Schemas["AdressZeile"];

export type BankAuswahl = {
  stichtag: string;
  einheit_ids: number[] | null;
  haeuser: number[];
  iban_voll: boolean;
  je_erwerb: boolean;  // Tabelle 1 je Erwerb (14.12.2026)
};

function abfrage(a: BankAuswahl) {
  return {
    stichtag: a.stichtag,
    einheit_ids: a.einheit_ids ?? undefined,
    haeuser: a.haeuser.length ? a.haeuser : undefined,
    iban_voll: a.iban_voll,
    je_erwerb: a.je_erwerb || undefined,
  };
}

export function useBankvorschau(auswahl: BankAuswahl) {
  return useQuery({
    queryKey: ["banktabellen", auswahl],
    staleTime: 0,
    gcTime: 0,
    placeholderData: keepPreviousData,
    queryFn: () => auspacken(api.GET("/banktabellen/vorschau", { params: { query: abfrage(auswahl) }, cache: "no-store" })),
  });
}

async function speichern(abruf: Promise<{ data?: unknown; error?: unknown; response: Response }>, ersatzname: string) {
  const datei = await auspacken(abruf) as Blob;
  const { response } = await abruf;
  const name = response.headers.get("Content-Disposition")?.match(/filename="([^"]+)"/)?.[1] ?? ersatzname;
  const url = URL.createObjectURL(datei);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function csvHerunterladen(auswahl: BankAuswahl, tabelle: 1 | 2 | 3) {
  return speichern(api.GET("/banktabellen/export.csv", {
    params: { query: { ...abfrage(auswahl), tabelle } }, parseAs: "blob", cache: "no-store",
  }), `banktabelle_${tabelle}.csv`);
}

export function excelHerunterladen(auswahl: BankAuswahl) {
  return speichern(api.GET("/banktabellen/export.xlsx", {
    params: { query: abfrage(auswahl) }, parseAs: "blob", cache: "no-store",
  }), "banktabellen.xlsx");
}

export type Mietaufstellung = Schemas["Mietaufstellung"];
export type MietaufstellungZeile = Schemas["MietaufstellungZeile"];

export type MietaufstellungAuswahl = { stichtag: string; einheit_ids: number[] | null; mieter_namen: boolean };

function mietaufstellungAbfrage(a: MietaufstellungAuswahl) {
  return { stichtag: a.stichtag, einheit_ids: a.einheit_ids ?? undefined, mieter_namen: a.mieter_namen };
}

export function useMietaufstellung(auswahl: MietaufstellungAuswahl) {
  return useQuery({
    queryKey: ["mietaufstellung", auswahl],
    staleTime: 0,
    gcTime: 0,
    placeholderData: keepPreviousData,
    queryFn: () => auspacken(api.GET("/banktabellen/mietaufstellung", { params: { query: mietaufstellungAbfrage(auswahl) }, cache: "no-store" })),
  });
}

export function mietaufstellungExcel(auswahl: MietaufstellungAuswahl) {
  return speichern(api.GET("/banktabellen/mietaufstellung.xlsx", {
    params: { query: mietaufstellungAbfrage(auswahl) }, parseAs: "blob", cache: "no-store",
  }), "mietaufstellung.xlsx");
}

export function mietaufstellungPdf(auswahl: MietaufstellungAuswahl) {
  return speichern(api.GET("/banktabellen/mietaufstellung.pdf", {
    params: { query: mietaufstellungAbfrage(auswahl) }, parseAs: "blob", cache: "no-store",
  }), "mietaufstellung.pdf");
}
