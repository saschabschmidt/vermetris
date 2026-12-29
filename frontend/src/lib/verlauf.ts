// Verlauf innerhalb der App: Scrollposition je Eintrag und die Seite, von der man kam.
import { useEffect, useLayoutEffect } from "react";
import { useLocation, useNavigationType } from "react-router-dom";

type Eintrag = { pfad: string; adresse: string; titel?: string; hoehe: number };

// Schlüssel ist die Nummer, die der Router jedem Eintrag im Browserverlauf gibt. Nach dem
// Neuladen ist die Liste leer; dann gelten die üblichen Rückwege.
const eintraege = new Map<number, Eintrag>();
const nummer = () => (window.history.state as { idx?: number } | null)?.idx ?? 0;

/** Formulare und Assistenten sind nach dem Speichern erledigt und kein sinnvoller Rückweg. */
const alsRueckweg = (pfad: string) => !/\/(neu|assistent)$/.test(pfad);

/** Merkt die Überschrift der aktuellen Seite für den Zurück-Link der nächsten. */
export function useSeitentitelMerken(titel: string) {
  const { pathname } = useLocation();
  useEffect(() => {
    const e = eintraege.get(nummer());
    if (e?.pfad === pathname) e.titel = titel;
  }, [titel, pathname]);
}

/** Letzte andere Seite im Verlauf, sofern ihre Überschrift bekannt ist. */
export function vorherigeSeite(pfad: string): { titel: string; adresse: string; schritte: number } | null {
  const jetzt = nummer();
  for (let i = jetzt - 1; i >= 0; i--) {
    const e = eintraege.get(i);
    if (!e) return null;
    if (e.pfad === pfad) continue;
    return e.titel && alsRueckweg(e.pfad) ? { titel: e.titel, adresse: e.adresse, schritte: i - jetzt } : null;
  }
  return null;
}

/** Zuletzt dargestellter Eintrag. */
let letzter: { nr: number; pfad: string } | null = null;

/**
 * Eine neue Seite beginnt oben, „Zurück“ und „Vorwärts“ führen an die verlassene Stelle.
 * Ändern sich nur Parameter der Adresse (Filter, Monat, Seite einer Liste), bleibt die Stelle.
 */
export function useScrollposition() {
  const ort = useLocation();
  const art = useNavigationType();
  const adresse = ort.pathname + ort.search + ort.hash;

  useEffect(() => {
    window.history.scrollRestoration = "manual";
    const verlassen = () => {
      const e = letzter && eintraege.get(letzter.nr);
      if (e) sessionStorage.setItem(MERKER, JSON.stringify({ pfad: e.pfad, hoehe: e.hoehe }));
    };
    const gescrollt = () => {
      // Nach dem zuletzt dargestellten Eintrag, nicht nach der Adresse: Die wechselt schon vor dem Inhalt.
      const e = letzter && eintraege.get(letzter.nr);
      if (e) e.hoehe = window.scrollY;
    };
    window.addEventListener("pagehide", verlassen);
    window.addEventListener("scroll", gescrollt, { passive: true });
    return () => {
      window.removeEventListener("pagehide", verlassen);
      window.removeEventListener("scroll", gescrollt);
    };
  }, []);

  useLayoutEffect(() => {
    const i = nummer();
    const vorher = letzter;
    letzter = { nr: i, pfad: ort.pathname };
    const bekannt = eintraege.get(i);
    const zurueck = art === "POP" && bekannt?.pfad === ort.pathname;
    if (!zurueck) {
      // Ein neuer Eintrag ersetzt alles, was im Verlauf dahinter lag.
      if (art === "PUSH") for (const n of eintraege.keys()) if (n > i) eintraege.delete(n);
      const gleicheSeite = vorher?.pfad === ort.pathname;
      const titel = gleicheSeite ? eintraege.get(vorher.nr)?.titel : undefined;
      eintraege.set(i, { pfad: ort.pathname, adresse, titel, hoehe: gleicheSeite ? window.scrollY : 0 });
    }
    const seiteGewechselt = vorher?.pfad !== ort.pathname;
    if (seiteGewechselt || ort.hash) laufend?.abort();
    if (ort.hash) {
      if (seiteGewechselt) window.scrollTo(0, 0);
      ankerAnsteuern(ort.hash.slice(1));
      return;
    }
    if (vorher === null) {
      const hoehe = hoeheVorNeuladen(ort.pathname);
      if (hoehe) anStelleBringen(hoehe);
    } else if (seiteGewechselt) {
      if (zurueck) anStelleBringen(bekannt.hoehe); else window.scrollTo(0, 0);
    }
  }, [ort.key, ort.pathname, ort.hash, adresse, art]);
}

const MERKER = "vermetris.scrollposition";

/** Neuladen bleibt an derselben Stelle; ein neu geöffneter Link beginnt oben. */
function hoeheVorNeuladen(pfad: string): number {
  const [aufruf] = performance.getEntriesByType("navigation") as PerformanceNavigationTiming[];
  if (aufruf?.type !== "reload") return 0;
  try {
    const e = JSON.parse(sessionStorage.getItem(MERKER) ?? "null") as { pfad: string; hoehe: number } | null;
    return e?.pfad === pfad ? e.hoehe : 0;
  } catch {
    return 0;
  }
}

let laufend: AbortController | null = null;

/**
 * Während Daten laden, wächst die Seite, auch oberhalb der Stelle. Deshalb bei jeder Größenänderung
 * erneut hinscrollen, bis jemand selbst eingreift, die Seite wechselt oder einige Sekunden vergangen sind.
 */
function anStelleBringen(ziel: number) {
  wiederholen(() => window.scrollTo(0, ziel));
}

/** Der Block kann erst erscheinen, wenn seine Daten da sind. */
function ankerAnsteuern(id: string) {
  wiederholen(() => document.getElementById(id)?.scrollIntoView({ block: "start" }));
}

function wiederholen(versuchen: () => void) {
  const schluss = new AbortController();
  laufend = schluss;
  const beobachter = new ResizeObserver(versuchen);
  const frist = window.setTimeout(() => schluss.abort(), 4000);
  schluss.signal.addEventListener("abort", () => { beobachter.disconnect(); window.clearTimeout(frist); });
  for (const e of ["wheel", "touchstart", "keydown", "pointerdown"]) {
    window.addEventListener(e, () => schluss.abort(), { signal: schluss.signal, passive: true });
  }
  versuchen();
  beobachter.observe(document.body);
}

/** Nach dem Umblättern am Fuß einer langen Liste wieder an deren Anfang, falls der nicht mehr zu sehen ist. */
export function zumListenanfang(knopf: HTMLElement) {
  const liste = knopf.closest("section");
  if (liste && liste.getBoundingClientRect().top < 0) liste.scrollIntoView({ block: "start" });
}
