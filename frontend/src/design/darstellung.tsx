import { createContext, useCallback, useContext, useEffect, useMemo, useState, useSyncExternalStore } from "react";
import type { ReactNode } from "react";

export type Thema = "hell" | "dunkel";
export type Dichte = "standard" | "kompakt";
export type Leiste = "breit" | "schmal";

const THEMA_KEY = "vermetris.thema";
const DICHTE_KEY = "vermetris.dichte";
const LEISTE_KEY = "vermetris.leiste.wahl";
/** Bis 0.7 stand hier auch die Vorgabe „breit“, ohne dass jemand sie gewählt hatte; nur „schmal“ war sicher gewollt. */
const LEISTE_KEY_ALT = "vermetris.leiste";

// Auf Tablets nähme die breite Leiste den Tabellen den Platz; ein 13″-Notebook hat genug davon.
const TABLET = "(min-width: 768px) and (max-width: 1099px)";
const tabletAbonnieren = (melden: () => void) => {
  const abfrage = window.matchMedia(TABLET);
  abfrage.addEventListener("change", melden);
  return () => abfrage.removeEventListener("change", melden);
};
const istTablet = () => window.matchMedia(TABLET).matches;

function leisteLesen(): Leiste | null {
  return lesen<Leiste | "">(LEISTE_KEY, ["breit", "schmal"], "") || (lesen<Leiste | "">(LEISTE_KEY_ALT, ["schmal"], "") || null);
}

function lesen<T extends string>(key: string, erlaubt: readonly T[], standard: T): T {
  try {
    const wert = window.localStorage.getItem(key);
    return erlaubt.find((e) => e === wert) ?? standard;
  } catch {
    return standard;
  }
}

function speichern(key: string, wert: string): void {
  try {
    window.localStorage.setItem(key, wert);
  } catch {
    // Speicher nicht verfügbar (z. B. privater Modus): Einstellung gilt nur für diese Sitzung.
  }
}

type Darstellung = {
  thema: Thema;
  dichte: Dichte;
  /** Seitenleiste mit Beschriftung oder schmal nur mit Symbolen (ab Tablet-Breite). */
  leiste: Leiste;
  themaWechseln: () => void;
  dichteWechseln: () => void;
  leisteWechseln: () => void;
  /** Auf das umgebende Element legen: <div {...attribute}>…</div> */
  attribute: { "data-theme": Thema; "data-density": Dichte };
};

const DarstellungKontext = createContext<Darstellung | null>(null);

/** Thema, Dichte und Seitenleiste für die ganze App, im Browser gemerkt. Neue Nutzer starten hell; die Leiste ist auf Tablets schmal, sonst breit, bis jemand sie umschaltet. */
export function DarstellungProvider({ children }: { children: ReactNode }) {
  const [thema, setThema] = useState<Thema>(() => lesen(THEMA_KEY, ["hell", "dunkel"] as const, "hell"));
  const [dichte, setDichte] = useState<Dichte>(() => lesen(DICHTE_KEY, ["standard", "kompakt"] as const, "standard"));

  useEffect(() => speichern(THEMA_KEY, thema), [thema]);
  const [leisteWahl, setLeisteWahl] = useState<Leiste | null>(leisteLesen);
  const tablet = useSyncExternalStore(tabletAbonnieren, istTablet);
  const leiste: Leiste = leisteWahl ?? (tablet ? "schmal" : "breit");
  useEffect(() => speichern(DICHTE_KEY, dichte), [dichte]);
  useEffect(() => { if (leisteWahl) speichern(LEISTE_KEY, leisteWahl); }, [leisteWahl]);

  const themaWechseln = useCallback(() => setThema((t) => (t === "hell" ? "dunkel" : "hell")), []);
  const dichteWechseln = useCallback(() => setDichte((d) => (d === "standard" ? "kompakt" : "standard")), []);
  const leisteWechseln = useCallback(() => setLeisteWahl(leiste === "breit" ? "schmal" : "breit"), [leiste]);

  const wert = useMemo<Darstellung>(
    () => ({ thema, dichte, leiste, themaWechseln, dichteWechseln, leisteWechseln, attribute: { "data-theme": thema, "data-density": dichte } }),
    [thema, dichte, leiste, themaWechseln, dichteWechseln, leisteWechseln],
  );
  return <DarstellungKontext.Provider value={wert}>{children}</DarstellungKontext.Provider>;
}

// eslint-disable-next-line react-refresh/only-export-components
export function useDarstellung(): Darstellung {
  const wert = useContext(DarstellungKontext);
  if (!wert) throw new Error("useDarstellung braucht einen DarstellungProvider");
  return wert;
}
