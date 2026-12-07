import type { Schemas } from "../api/client";
import { parseBetrag, parseProzent } from "./zahlen";

type Periode = Schemas["DarlehensZinsperiodeVorschlag"];
export type Periodenzeile = { schluessel: string; id?: number; beginn: string; ende: string; zinssatz: string; rate: string };
const zahl = (wert: number | null | undefined) => wert == null ? "" : String(wert).replace(".", ",");

export function periodenEntwurf(perioden: Periode[]): Periodenzeile[] {
  return perioden.map((p) => ({
    schluessel: String(p.id), id: p.id ?? undefined, beginn: p.beginn, ende: p.ende, zinssatz: zahl(p.zinssatz), rate: zahl(p.rate),
  }));
}

export function periodenDaten(zeilen: Periodenzeile[]): Periode[] {
  return zeilen.map(({ id, beginn, ende, zinssatz, rate }) => {
    const zins = parseProzent(zinssatz);
    const betragsrate = parseBetrag(rate, { aufCentRunden: false });
    if (!beginn || !ende || zins == null || (rate.trim() && betragsrate == null)) {
      throw new Error("Bitte gib für jede Zinsperiode gültige Datums- und Zinswerte an.");
    }
    return { id, beginn, ende, zinssatz: zins, rate: betragsrate };
  });
}
