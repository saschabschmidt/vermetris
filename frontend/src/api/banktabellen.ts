import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";

export type Bankvorschau = Schemas["Bankvorschau"];
export type FinanzierungZeile = Schemas["FinanzierungZeile"];
export type EigentumZeile = Schemas["EigentumZeile"];
export type AdressZeile = Schemas["AdressZeile"];

export type Bankeinheit = Schemas["Auswahleinheit"];

/** Seite „Unterlagen für die Bank“; mit Einheiten vorausgewählt. */
export function bankunterlagenPfad(einheiten?: number[]): string {
  return `/finanzierung/bankunterlagen${einheiten ? `?einheiten=${einheiten.join(",")}` : ""}`;
}

export type BankAuswahl = {
  stichtag: string;
  einheit_ids: number[] | null;  // null = ganzer Bestand
  haeuser: number[];
  iban_voll: boolean;
  je_erwerb: boolean;  // Tabelle 1 je Erwerb
};

/** Eine leere Liste fiele aus der Adresse heraus und hieße dort „alle“; 0 trifft keine Einheit. */
export const einheitenListe = (ids: number[] | null) => (ids === null ? undefined : ids.length ? ids : [0]);

function abfrage(a: BankAuswahl) {
  return {
    stichtag: a.stichtag,
    einheit_ids: einheitenListe(a.einheit_ids),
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

export async function speichern(abruf: Promise<{ data?: unknown; error?: unknown; response: Response }>, ersatzname: string) {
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

export function bankberichtHerunterladen({ stichtag, einheit_ids, haeuser, je_erwerb }: BankAuswahl) {
  return speichern(api.GET("/banktabellen/bericht.pdf", {
    params: { query: { stichtag, einheit_ids: einheitenListe(einheit_ids), haeuser: haeuser.length ? haeuser : undefined, je_erwerb } }, parseAs: "blob", cache: "no-store",
  }), "bankbericht.pdf");
}

export function portfolioberichtHerunterladen({ stichtag, einheit_ids }: BankAuswahl) {
  return speichern(api.GET("/reports/portfolio/bank", {
    params: { query: { stichtag, einheit_ids: einheitenListe(einheit_ids) } }, parseAs: "blob", cache: "no-store",
  }), "portfoliobericht.pdf");
}

export type Mietaufstellung = Schemas["Mietaufstellung"];
export type MietaufstellungZeile = Schemas["MietaufstellungZeile"];

export type MietaufstellungAuswahl = { stichtag: string; einheit_ids: number[] | null; mieter_namen: boolean };

function mietaufstellungAbfrage(a: MietaufstellungAuswahl) {
  return { stichtag: a.stichtag, einheit_ids: einheitenListe(a.einheit_ids), mieter_namen: a.mieter_namen };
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

export type Immobilienaufstellung = Schemas["Immobilienaufstellung"];
export type AufstellungZeile = Schemas["AufstellungZeile"];

/** Umfasst den ganzen Bestand; einheit_ids nur für einen Auszug. */
export type AufstellungAuswahl = Pick<BankAuswahl, "stichtag" | "einheit_ids" | "haeuser" | "je_erwerb"> & { mit_kosten: boolean };

function aufstellungAbfrage(a: AufstellungAuswahl) {
  return {
    stichtag: a.stichtag, einheit_ids: einheitenListe(a.einheit_ids), haeuser: a.haeuser.length ? a.haeuser : undefined,
    je_erwerb: a.je_erwerb, mit_kosten: a.mit_kosten,
  };
}

export function useImmobilienaufstellung(auswahl: AufstellungAuswahl) {
  return useQuery({
    queryKey: ["immobilienaufstellung", auswahl],
    staleTime: 0,
    gcTime: 0,
    placeholderData: keepPreviousData,
    enabled: auswahl.einheit_ids?.length !== 0,
    queryFn: () => auspacken(api.GET("/banktabellen/immobilienaufstellung", { params: { query: aufstellungAbfrage(auswahl) }, cache: "no-store" })),
  });
}

export function immobilienaufstellungHerunterladen(auswahl: AufstellungAuswahl, format: "pdf" | "xlsx" | "csv") {
  return speichern(api.GET("/banktabellen/immobilienaufstellung/export", {
    params: { query: { ...aufstellungAbfrage(auswahl), format } }, parseAs: "blob", cache: "no-store",
  }), `immobilienaufstellung.${format}`);
}
