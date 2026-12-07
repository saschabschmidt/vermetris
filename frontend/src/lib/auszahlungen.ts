import type { Schemas } from "../api/client";
import { betragAlsText, parseBetrag } from "./zahlen";

export type Auszahlungswerte = { datum: string; betrag: string; notiz: string };
type Vorschlagszeile = Schemas["DarlehensAuszahlungVorschlag"];
export type Auszahlungsentwurf = Auszahlungswerte & { schluessel: number; id?: number | null };

export function auszahlungswerte(zeile?: Pick<Vorschlagszeile, "datum" | "betrag" | "notiz">): Auszahlungswerte {
  return { datum: zeile?.datum ?? "", betrag: betragAlsText(zeile?.betrag), notiz: zeile?.notiz ?? "" };
}

export function auszahlungsdaten(werte: Auszahlungswerte) {
  const betrag = parseBetrag(werte.betrag, { aufCentRunden: false });
  if (!werte.datum) throw new Error("Bitte ein Valutadatum angeben.");
  if (betrag == null || betrag <= 0 || betrag >= 10_000_000_000 || betrag !== Math.round(betrag * 100) / 100) {
    throw new Error("Bitte einen positiven, centgenauen Betrag unter 10 Milliarden Euro eingeben.");
  }
  return { datum: werte.datum, betrag };
}

export function auszahlungsentwurf(zeilen: Vorschlagszeile[]): Auszahlungsentwurf[] {
  return zeilen.map((z, schluessel) => ({ ...auszahlungswerte(z), id: z.id, schluessel }));
}

export function auszahlungsvorschlag(zeilen: Auszahlungsentwurf[], mitNotiz: boolean): Schemas["DarlehensAuszahlungen"] {
  return { auszahlungen: zeilen.map((z) => ({
    ...auszahlungsdaten(z), id: z.id ?? undefined,
    // Bei Eigentümervorschlägen lässt das Backend bisherige interne Notizen erhalten.
    ...(mitNotiz ? { notiz: z.notiz.trim() || null } : {}),
  })) };
}
export function originalbelegFreigabe(form: FormData, personen: { id: number }[]): Schemas["OriginalbelegFreigabeIn"] {
  const grundlage = String(form.get("originalbeleg_grundlage") ?? "").trim();
  if (!personen.length || !grundlage || !form.has("originalbeleg_geprueft")) {
    throw new Error("Prüfe den Originalbeleg und die bestätigenden Personen und gib den Grund für die Freigabe an.");
  }
  return { grundlage, personen: personen.map((p) => p.id), inhalt_geprueft: true };
}
