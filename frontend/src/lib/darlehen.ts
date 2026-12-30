// Darlehenskonditionen als Formularwerte (Texte) und Umwandlung für die API – genutzt auf der
// Seite Finanzierung und im geführten Ablauf „Erwerb erfassen“.
import type { Darlehen, DarlehenCreate } from "../api/finanzierung";
import { betragAlsText, parseBetrag } from "./zahlen";

export type Werte = Record<
  "immobilie_id" | "erwerb_id" | "kreditgeber" | "kreditgeber_art" | "glaeubiger_anschrift" | "vertragsdatum" | "ursprungsbetrag" | "art" | "zinssatz" | "rate" | "anfaengliche_tilgung" | "tilgungsfreie_monate" |
  "zinsmethode" | "zinsbelastung" | "ratentag" | "laufzeit_beginn" | "erste_rate_am" | "end_zinsbindung" | "laufzeitende" | "grundschuld" | "restschuld" | "tilgungsmodalitaet" | "einheit_ids",
  string
>;

export function startWerte(d?: Darlehen, objekt?: number): Werte {
  const t = (n: number | null | undefined) => (n === null || n === undefined ? "" : betragAlsText(n));
  return {
    immobilie_id: d ? String(d.immobilie_id) : objekt ? String(objekt) : "", erwerb_id: d?.erwerb_id ? String(d.erwerb_id) : "", kreditgeber: d?.kreditgeber ?? "",
    kreditgeber_art: d?.kreditgeber_art ?? "bank", glaeubiger_anschrift: d?.glaeubiger_anschrift ?? "", vertragsdatum: d?.vertragsdatum ?? "",
    ursprungsbetrag: t(d?.ursprungsbetrag), art: d?.art ?? "annuitaet", zinssatz: d?.zinssatz !== null && d?.zinssatz !== undefined ? String(d.zinssatz).replace(".", ",") : "",
    rate: t(d?.rate), anfaengliche_tilgung: t(d?.anfaengliche_tilgung), tilgungsfreie_monate: d?.tilgungsfreie_monate ? String(d.tilgungsfreie_monate) : "",
    zinsmethode: d?.zinsmethode ?? "30/360", // Neue Darlehen: Zinsen zum Monatsende (übliche Bankpraxis); bestehende behalten ihre Einstellung
    zinsbelastung: d ? (d.zinsbelastung ?? "ratentermin") : "monatsende", ratentag: d?.ratentag ?? "erste_rate", laufzeit_beginn: d?.laufzeit_beginn ?? "", erste_rate_am: d?.erste_rate_am ?? "", end_zinsbindung: d?.end_zinsbindung ?? "",
    laufzeitende: d?.laufzeitende ?? "", grundschuld: t(d?.grundschuld), restschuld: t(d?.restschuld), tilgungsmodalitaet: d?.tilgungsmodalitaet ?? "",
    einheit_ids: (d?.einheit_ids ?? []).join(","),
  };
}

export function body(w: Werte): DarlehenCreate {
  const ganz = parseInt(w.tilgungsfreie_monate, 10);
  return {
    immobilie_id: Number(w.immobilie_id), erwerb_id: w.erwerb_id ? Number(w.erwerb_id) : null, kreditgeber: w.kreditgeber.trim(),
    kreditgeber_art: (w.kreditgeber_art || "bank") as DarlehenCreate["kreditgeber_art"],
    glaeubiger_anschrift: w.glaeubiger_anschrift.trim() || null, vertragsdatum: w.vertragsdatum || null,
    ursprungsbetrag: parseBetrag(w.ursprungsbetrag) ?? 0, art: (w.art || null) as DarlehenCreate["art"], zinssatz: parseBetrag(w.zinssatz),
    rate: parseBetrag(w.rate), anfaengliche_tilgung: parseBetrag(w.anfaengliche_tilgung), tilgungsfreie_monate: Number.isFinite(ganz) ? ganz : null,
    zinsmethode: (w.zinsmethode || null) as DarlehenCreate["zinsmethode"],
    zinsbelastung: w.zinsbelastung === "monatsende" ? "monatsende" : null,
    ratentag: w.ratentag === "monatsende" ? "monatsende" : null, laufzeit_beginn: w.laufzeit_beginn || null, erste_rate_am: w.erste_rate_am || null,
    end_zinsbindung: w.end_zinsbindung || null, laufzeitende: w.laufzeitende || null, grundschuld: parseBetrag(w.grundschuld ?? ""), // Entwürfe aus älteren Versionen haben das Feld nicht
    restschuld: parseBetrag(w.restschuld), tilgungsmodalitaet: w.tilgungsmodalitaet.trim() || null,
    einheit_ids: einheitIds(w),
  };
}

type Kaufeinheit = { id: number; immobilie_id: number; erwerb_id?: number | null; kaufpreisanteil?: number | null };

/** Vorgabe für ein neues Darlehen zu einem Kauf über mehrere Objekte: alle Einheiten des Kaufs.
 * Ohne Kaufpreisanteile lässt sich nichts aufteilen; dann bleibt es beim Standard des Objekts. */
export function kaufEinheitenVorgabe(einheiten: Kaufeinheit[]): number[] {
  const objekte = new Set(einheiten.map((e) => e.immobilie_id));
  return objekte.size > 1 && einheiten.every((e) => (e.kaufpreisanteil ?? 0) > 0) ? einheiten.map((e) => e.id).sort((a, b) => a - b) : [];
}

/** Ausdrücklich gewählte finanzierte Einheiten; leer = Standard (Einheiten des Erwerbs, sonst alle des Objekts). */
export function einheitIds(w: Werte): number[] {
  return w.einheit_ids ? w.einheit_ids.split(",").map(Number).filter((n) => Number.isFinite(n) && n > 0) : [];
}
