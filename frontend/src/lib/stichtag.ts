// Mietkonto geführt ab (Stichtag) und Anfangssaldo – gemeinsame Prüfung für
// „Mietvertrag anlegen“ und „Stichtag ändern“.
import { parseBetrag } from "./zahlen";

/** Aktueller Monat als "JJJJ-MM" (Wert eines <input type="month">). */
export function aktuellerMonat(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

export type StichtagFehler = { monat?: string; saldo?: string };

export function stichtagPruefen(startdatum: string, monat: string, saldo: string): StichtagFehler {
  const f: StichtagFehler = {};
  if (!/^\d{4}-\d{2}$/.test(monat)) f.monat = "Bitte einen Monat wählen";
  else if (startdatum && monat <= startdatum.slice(0, 7)) f.monat = "Der Stichtag muss nach dem ersten Vertragsmonat liegen";
  if (!saldo.trim()) f.saldo = "Bitte den Saldo zum Stichtag eingeben (0,00, wenn ausgeglichen)";
  else if (parseBetrag(saldo) === null) f.saldo = "Bitte einen Betrag eingeben, z. B. 1.200,00 oder -300,00";
  return f;
}

/** "2026-01" → "2026-01-01" für die API. */
export function monatAlsDatum(monat: string): string {
  return `${monat}-01`;
}

/** "2026-01-01" → "01/2026". */
export function stichtagText(iso: string): string {
  return `${iso.slice(5, 7)}/${iso.slice(0, 4)}`;
}

export function forderungTyp(typ: string): string {
  return ({ kaltmiete: "Kaltmiete", nk_vorauszahlung: "NK-Vorauszahlung", nk_nachforderung: "Betriebskostennachforderung", stellplatzmiete: "Stellplatzmiete", anfangssaldo: "Anfangssaldo", titelzinsen: "Zinsen laut Titel", titelkosten: "Kosten laut Titel" } as Record<string, string>)[typ] ?? typ;
}
