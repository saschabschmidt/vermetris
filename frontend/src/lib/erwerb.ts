// Erwerbsarten und Nebenkostenpositionen – Texte, Vorschläge, Umwandlung für die API.
import { betragAlsText, parseBetrag } from "./zahlen";
import type { Schemas } from "../api/client";

export const ERWERB_ARTEN: [string, string][] = [
  ["kauf", "Kauf"],
  ["erbschaft", "Erbschaft"],
  ["schenkung", "Schenkung"],
  ["neubau", "Neubau"],
  ["sonstiges", "Sonstiges"],
];

export const UNENTGELTLICH = ["erbschaft", "schenkung"];

export const NK_ARTEN: [string, string][] = [
  ["grunderwerbsteuer", "Grunderwerbsteuer"],
  ["notar_kaufvertrag", "Notar (Kaufvertrag)"],
  ["grundbuch_eigentum", "Grundbuch (Eigentumsumschreibung)"],
  ["makler", "Makler"],
  ["gutachten", "Gutachten"],
  ["notar_grundschuld", "Notar (Grundschuld)"],
  ["grundbuch_grundschuld", "Grundbuch (Grundschuld)"],
  ["finanzierungsvermittlung", "Finanzierungsvermittlung"],
  ["sonstiges", "Sonstiges"],
];

export const NK_STEUER: [string, string][] = [
  ["anschaffung", "Anschaffungsnebenkosten"],
  ["finanzierung", "Finanzierungskosten"],
  ["sofort", "sofort abziehbar"],
];

const FINANZIERUNG = ["notar_grundschuld", "grundbuch_grundschuld", "finanzierungsvermittlung"];

/** Vorschlag zur steuerlichen Einordnung – wie im Backend, nur ein Vorschlag. */
export function steuerVorschlag(art: string): "anschaffung" | "finanzierung" {
  return FINANZIERUNG.includes(art) ? "finanzierung" : "anschaffung";
}

export function nkText(art: string): string {
  return NK_ARTEN.find(([k]) => k === art)?.[1] ?? art;
}

export type PositionEntwurf = {
  schluessel: string;
  id?: number;
  art: string;
  bezeichnung: string;
  betrag: string;
  status: "schaetzung" | "rechnung";
  traeger: "kaeufer" | "verkaeufer";
  steuer: "anschaffung" | "finanzierung" | "sofort";
  schaetz_satz: string;
  beleg_dokument_id: number | null;
  darlehen_id: number | null;
  bezahltAm: string; // Zahlungsdatum, auch von Hand pflegbar
  bankBezahlt: number; // nur Anzeige: Summe der Bankzuordnungen
  /** Nur im Erwerbs-Assistenten: Index in darlehen_neu; wird serverseitig auf darlehen_id aufgelöst */
  darlehen_neu_index: number | null;
  notiz: string;
};

let zaehler = 0;
export function neuerSchluessel(): string {
  zaehler += 1;
  return `neu-${zaehler}`;
}

export function neuePosition(art: string): PositionEntwurf {
  return {
    schluessel: neuerSchluessel(), art, bezeichnung: "", betrag: "", status: "rechnung", traeger: "kaeufer",
    steuer: steuerVorschlag(art), schaetz_satz: "", beleg_dokument_id: null, darlehen_id: null, darlehen_neu_index: null, notiz: "", bezahltAm: "", bankBezahlt: 0,
  };
}

export function positionAusApi(p: Schemas["NebenkostenPositionRead"]): PositionEntwurf {
  return {
    schluessel: `id-${p.id}`, id: p.id, art: p.art, bezeichnung: p.bezeichnung ?? "", betrag: betragAlsText(p.betrag),
    status: p.status === "schaetzung" ? "schaetzung" : "rechnung", traeger: p.traeger === "verkaeufer" ? "verkaeufer" : "kaeufer",
    steuer: (["anschaffung", "finanzierung", "sofort"].includes(p.steuer) ? p.steuer : "anschaffung") as PositionEntwurf["steuer"],
    schaetz_satz: p.schaetz_satz === null || p.schaetz_satz === undefined ? "" : String(p.schaetz_satz).replace(".", ","),
    beleg_dokument_id: p.beleg_dokument_id ?? null, darlehen_id: p.darlehen_id ?? null, darlehen_neu_index: null, notiz: p.notiz ?? "", bezahltAm: p.bezahlt_am ?? "", bankBezahlt: p.bank_bezahlt ?? 0,
  };
}

/** Prüft die Entwürfe; liefert die API-Liste oder eine Fehlermeldung. */
export function positionenFuerApi(liste: PositionEntwurf[]): { werte: Schemas["NebenkostenPosition"][]; fehler: string | null } {
  const werte: Schemas["NebenkostenPosition"][] = [];
  for (const [i, p] of liste.entries()) {
    const betrag = parseBetrag(p.betrag);
    if (p.betrag.trim() && (betrag === null || betrag < 0)) return { werte: [], fehler: `Position ${i + 1} (${nkText(p.art)}): Betrag ungültig.` };
    if (p.traeger === "kaeufer" && betrag === null) return { werte: [], fehler: `Position ${i + 1} (${nkText(p.art)}): Betrag fehlt. Nur bei Kostenträger Verkäufer ist er optional.` };
    const satz = parseBetrag(p.schaetz_satz);
    werte.push({
      ...(p.id ? { id: p.id } : {}),
      art: p.art as Schemas["NebenkostenPosition"]["art"], bezeichnung: p.bezeichnung.trim() || null, betrag,
      status: p.status, traeger: p.traeger, steuer: p.steuer, schaetz_satz: p.status === "schaetzung" ? satz : null,
      beleg_dokument_id: p.beleg_dokument_id, darlehen_id: p.darlehen_id, darlehen_neu_index: p.darlehen_neu_index, notiz: p.notiz.trim() || null, bezahlt_am: p.bezahltAm || null,
    });
  }
  return { werte, fehler: null };
}

/** Summe der Käufer-Positionen mit Einordnung „Anschaffung“ (wie Erwerb.nebenkosten). */
export function anschaffungsnebenkosten(liste: PositionEntwurf[]): number {
  return liste.filter((p) => p.traeger === "kaeufer" && p.steuer === "anschaffung").reduce((s, p) => s + (parseBetrag(p.betrag) ?? 0), 0);
}

/** Darlehenszuordnung nur bei Einordnung „Finanzierung“: wird die Einordnung geändert, löst sich die Zuordnung
 *  (sonst lehnt der Server das Speichern mit einer Zuordnung ab, die in der Oberfläche nicht mehr sichtbar ist). */
export function zuordnungBereinigen(liste: PositionEntwurf[]): PositionEntwurf[] {
  return liste.map((p) => (p.steuer !== "finanzierung" && (p.darlehen_id !== null || p.darlehen_neu_index !== null)
    ? { ...p, darlehen_id: null, darlehen_neu_index: null } : p));
}

/** Gemeinsame Angabe mehrerer Erwerbe; ohne Angabe oder bei Widerspruch null. */
export function gleicherWert(werte: (number | null | undefined)[]): number | null {
  const [erster, ...weitere] = new Set(werte.filter((w) => w));
  return erster && !weitere.length ? erster : null;
}
