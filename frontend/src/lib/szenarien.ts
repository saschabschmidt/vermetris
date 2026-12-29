// Geänderte Annahmen der Szenarien im Browser merken: gespeichert werden nur die Abweichungen,
// damit neue Vorgabewerte weiterhin ankommen.
import type { SzenarienAnnahmen, SzenarioSchluessel } from "../api/szenarien";

export type Annahmenwert = number | boolean | null;
/** Schlüssel ist der Pfad, z. B. „basis.anschlusszins“ oder „vorsichtig.inflation.2027“. */
export type Abweichungen = Record<string, Annahmenwert>;

export const SZENARIEN: { schluessel: SzenarioSchluessel; name: string; farbe: string }[] = [
  { schluessel: "vorsichtig", name: "Vorsichtig", farbe: "var(--vm-reihe-2)" },
  { schluessel: "basis", name: "Basis", farbe: "var(--vm-reihe-1)" },
  { schluessel: "guenstig", name: "Günstig", farbe: "var(--vm-reihe-3)" },
];

const KEY = "vermetris.szenarien";

export function abweichungenLesen(): Abweichungen {
  try {
    const wert: unknown = JSON.parse(window.localStorage.getItem(KEY) ?? "{}");
    if (typeof wert !== "object" || wert === null || Array.isArray(wert)) return {};
    return Object.fromEntries(Object.entries(wert).filter(([, v]) => v === null || typeof v === "boolean" || (typeof v === "number" && Number.isFinite(v))));
  } catch {
    return {};
  }
}

export function abweichungenSpeichern(wert: Abweichungen): void {
  try {
    if (Object.keys(wert).length) window.localStorage.setItem(KEY, JSON.stringify(wert));
    else window.localStorage.removeItem(KEY);
  } catch {
    // Speicher nicht verfügbar (z. B. privater Modus): Die Annahmen gelten nur für diese Sitzung.
  }
}

function eintrag(annahmen: SzenarienAnnahmen, pfad: string): { ziel: Record<string, unknown>; feld: string } | null {
  const teile = pfad.split(".");
  const feld = teile.pop();
  let ziel: unknown = annahmen;
  for (const teil of teile) {
    if (typeof ziel !== "object" || ziel === null || !Object.hasOwn(ziel, teil)) return null;
    ziel = (ziel as Record<string, unknown>)[teil];
  }
  if (!feld || typeof ziel !== "object" || ziel === null || !Object.hasOwn(ziel, feld)) return null;
  return { ziel: ziel as Record<string, unknown>, feld };
}

export function vorgabewert(vorgaben: SzenarienAnnahmen, pfad: string): Annahmenwert | undefined {
  const e = eintrag(vorgaben, pfad);
  return e ? e.ziel[e.feld] as Annahmenwert : undefined;
}

/** Vorgaben mit den gemerkten Abweichungen; unbekannte oder veraltete Einträge bleiben außen vor. */
export function annahmenMischen(vorgaben: SzenarienAnnahmen, abweichungen: Abweichungen): SzenarienAnnahmen {
  const ergebnis = structuredClone(vorgaben);
  const erstesJahr = vorgaben.gemeinsam.massnahmen_jahr ?? 0;
  for (const [pfad, wert] of Object.entries(abweichungen)) {
    const e = eintrag(ergebnis, pfad);
    if (!e) continue;
    const jahr = pfad === "gemeinsam.massnahmen_jahr";
    if (jahr ? typeof wert === "boolean" || (wert !== null && wert < erstesJahr) : typeof wert !== typeof e.ziel[e.feld]) continue;
    e.ziel[e.feld] = wert;
  }
  return ergebnis;
}
