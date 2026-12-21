// Editor für Korrekturen an einem gezeichneten Grundriss.
//
// Gedacht für Pläne, die ein KI-Werkzeug nicht ganz richtig erkannt hat: fehlende Wände
// ergänzen, Wände verschieben oder löschen, Räume teilen, zusammenfassen oder entfernen
// (etwa einen Vorraum, der nicht zur Wohnung gehört), Türen und Fenster setzen. Jede Änderung
// wird wie ein Import vom Backend geprüft; Fehler und Flächen erscheinen sofort.
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { PointerEvent as ReactPointerEvent, ReactNode, WheelEvent as ReactWheelEvent } from "react";
import { useGrundrissAendern, useGrundrissAnlegen, useGrundrissPruefen } from "../api/grundrisse";
import type { Grundriss, Pruefbericht } from "../api/grundrisse";
import type { Einheit } from "../api/stammdaten";
import { Auswahl, Button, Dialog, Eingabe, Feld, Hinweis } from "../design";
import { NUTZUNG, qm } from "../lib/grundriss";
import {
  abstand, aufStrecke, aufWand, beschriftungspunkt, flaeche, freieId, gleich, imPolygon, istDunkel, mm, naechsterRandpunkt,
  OEFFNUNG_PRAEFIX, oeffnungsabstand, raeumeZusammenfassen, raumTeilen, rundenP, STANDARDBREITE, waendeImStreifen,
  wandEnden, wandlaenge, wandpolygon,
} from "../lib/grundrissGeometrie";
import type { EditorModell, Geschoss, Oeffnung, Oeffnungsart, P, Raum, Wand } from "../lib/grundrissGeometrie";
import { heute } from "../lib/zahlen";
import { Befunde, Flaechen } from "./Grundriss";

type Auswahlziel = { art: "raum" | "wand" | "oeffnung"; id: string; ecke?: number } | null;
type Werkzeug =
  | { art: "auswahl" } | { art: "wand" } | { art: "raum" } | { art: "oeffnung"; oeffnung: Oeffnungsart }
  | { art: "teilen"; raumId: string } | { art: "zusammenfassen"; raumId: string };
type Ziehen =
  | { art: "knoten"; vorher: EditorModell; enden: { id: string; ende: "von" | "bis" }[] }
  | { art: "wand"; vorher: EditorModell; id: string; start: P; mit: { id: string; ende: "von" | "bis" }[] }
  | { art: "oeffnung"; vorher: EditorModell; id: string; versatz: number }
  | { art: "ecke"; vorher: EditorModell; raumId: string; index: number }
  | { art: "verschieben"; start: { x: number; y: number }; ansicht: Ansicht };
type Ansicht = { x: number; y: number; b: number; h: number };

const FARBEN: Record<string, string> = {
  wohnen: "#f3ead8", schlafen: "#e3ecf5", kind: "#e9f2e1", arbeiten: "#eee6f3", essen: "#f3ead8", kueche: "#f6e3d6",
  bad: "#dceff0", wc: "#dceff0", flur: "#efefea", abstellraum: "#e8e6e1", hauswirtschaft: "#e8e6e1", balkon: "#e6f0dc",
  loggia: "#e6f0dc", terrasse: "#e6f0dc", dachgarten: "#e6f0dc", wintergarten_beheizt: "#e6f0dc", wintergarten_unbeheizt: "#e6f0dc",
};
const OEFFNUNGSARTEN: Record<Oeffnungsart, string> = {
  tuer: "Tür", wohnungstuer: "Wohnungstür", balkontuer: "Balkontür", schiebetuer: "Schiebetür", durchgang: "Durchgang", fenster: "Fenster",
};
const DREHTUEREN = new Set<Oeffnungsart>(["tuer", "wohnungstuer", "balkontuer"]);
const RASTER = 0.05;
const kopie = <T,>(wert: T): T => structuredClone(wert);
const zahlAus = (text: string): number | null => {
  const t = text.trim().replace(/\s/g, "").replace(",", ".");
  if (!t) return null;
  const n = Number(t);
  return Number.isFinite(n) ? n : null;
};
const zahlText = (wert: number | undefined | null, stellen = 3) =>
  wert == null ? "" : wert.toLocaleString("de-DE", { maximumFractionDigits: stellen, useGrouping: false });
const meterText = (wert: number) => `${wert.toLocaleString("de-DE", { minimumFractionDigits: 2, maximumFractionDigits: 3 })} m`;
const s = (p: P) => `${p[0]},${-p[1]}`;
const punkte = (poly: P[]) => poly.map(s).join(" ");

function grenzen(g: Geschoss): Ansicht {
  const alle: P[] = [];
  for (const w of g.waende) alle.push(...wandpolygon(w));
  for (const r of g.raeume) alle.push(...(r.polygon ?? []));
  if (!alle.length) return { x: -1, y: -6, b: 8, h: 7 };
  const xs = alle.map((p) => p[0]), ys = alle.map((p) => -p[1]);
  const rand = 0.8;
  const x0 = Math.min(...xs) - rand, y0 = Math.min(...ys) - rand;
  return { x: x0, y: y0, b: Math.max(...xs) + rand - x0, h: Math.max(...ys) + rand - y0 };
}

/** Zahlenfeld, das erst beim Verlassen oder mit Enter übernimmt (eine Änderung je Eingabe). */
function ZahlFeld({ label, wert, setzen, einheit = "m", breite = "w-24", min }: {
  label: string; wert: number | undefined; setzen: (wert: number | undefined) => void; einheit?: string; breite?: string; min?: number;
}) {
  const [text, setText] = useState(zahlText(wert));
  useEffect(() => setText(zahlText(wert)), [wert]);
  const uebernehmen = () => {
    const n = zahlAus(text);
    if (n === null && text.trim()) { setText(zahlText(wert)); return; }
    if (n !== null && min !== undefined && n < min) { setText(zahlText(wert)); return; }
    if ((n ?? undefined) !== wert) setzen(n === null ? undefined : mm(n));
  };
  return <Feld label={`${label}${einheit ? ` (${einheit})` : ""}`}>
    <Eingabe className={breite} inputMode="decimal" value={text} onChange={(e) => setText(e.target.value)} onBlur={uebernehmen}
      onKeyDown={(e) => { if (e.key === "Enter") uebernehmen(); }} />
  </Feld>;
}

function TextFeld({ label, wert, setzen, maxLength = 100 }: { label: string; wert: string; setzen: (wert: string) => void; maxLength?: number }) {
  const [text, setText] = useState(wert);
  useEffect(() => setText(wert), [wert]);
  const uebernehmen = () => { if (text.trim() !== wert) setzen(text.trim()); };
  return <Feld label={label}>
    <Eingabe value={text} maxLength={maxLength} onChange={(e) => setText(e.target.value)} onBlur={uebernehmen}
      onKeyDown={(e) => { if (e.key === "Enter") uebernehmen(); }} />
  </Feld>;
}

export function GrundrissEditor({ einheit, fassung, schliessen }: { einheit: Einheit; fassung: Grundriss; schliessen: (neu?: number) => void }) {
  const [modell, setModell] = useState<EditorModell>(() => kopie(fassung.modell as EditorModell));
  const [zurueck, setZurueck] = useState<EditorModell[]>([]);
  const [vor, setVor] = useState<EditorModell[]>([]);
  const [geschossIndex, setGeschossIndex] = useState(() => Math.max(0, (fassung.modell as EditorModell).geschosse.findIndex((g) => g.waende.length || g.raeume.some((r) => r.polygon))));
  const [auswahl, setAuswahl] = useState<Auswahlziel>(null);
  const [werkzeug, setWerkzeug] = useState<Werkzeug>({ art: "auswahl" });
  const [entwurf, setEntwurf] = useState<P[]>([]);
  const [zeiger, setZeiger] = useState<P | null>(null);
  const [raster, setRaster] = useState(true);
  const [wandstaerke, setWandstaerke] = useState(0.115);
  const [trennwand, setTrennwand] = useState(true);
  const [meldung, setMeldung] = useState<{ art: "info" | "fehler"; text: string } | null>(null);
  const [ansicht, setAnsicht] = useState<Ansicht>(() => grenzen((fassung.modell as EditorModell).geschosse[Math.max(0, geschossIndex)]));
  const [pixel, setPixel] = useState(0.01);
  const [neueFassung, setNeueFassung] = useState(false);
  const [gueltigAb, setGueltigAb] = useState(heute());
  const [bezeichnung, setBezeichnung] = useState("");
  const svgRef = useRef<SVGSVGElement>(null);
  const ziehen = useRef<Ziehen | null>(null);

  const g = modell.geschosse[geschossIndex];
  const inhalt = useMemo(() => JSON.stringify(modell), [modell]);
  const urspruenglich = useMemo(() => JSON.stringify(fassung.modell), [fassung.modell]);
  const geaendert = inhalt !== urspruenglich;

  // --- Änderungen mit Verlauf -------------------------------------------------
  const aendern = useCallback((aenderung: (m: EditorModell, geschoss: Geschoss) => string | void): boolean => {
    const neu = kopie(modell);
    const fehler = aenderung(neu, neu.geschosse[geschossIndex]);
    if (typeof fehler === "string") { setMeldung({ art: "fehler", text: fehler }); return false; }
    setZurueck((alt) => [...alt.slice(-99), modell]);
    setVor([]);
    setModell(neu);
    return true;
  }, [modell, geschossIndex]);

  const rueckgaengig = useCallback(() => {
    if (!zurueck.length) return;
    setVor((alt) => [modell, ...alt]);
    setModell(zurueck[zurueck.length - 1]);
    setZurueck((alt) => alt.slice(0, -1));
    setAuswahl(null);
  }, [zurueck, modell]);

  const wiederholen = useCallback(() => {
    if (!vor.length) return;
    setZurueck((alt) => [...alt, modell]);
    setModell(vor[0]);
    setVor((alt) => alt.slice(1));
    setAuswahl(null);
  }, [vor, modell]);

  // --- Live-Prüfung im Backend ---------------------------------------------------
  const pruefen = useGrundrissPruefen(einheit.id);
  const { mutateAsync: pruefenAsync } = pruefen;
  const [bericht, setBericht] = useState<{ fuer: string; bericht: Pruefbericht } | null>(null);
  const [pruefFehler, setPruefFehler] = useState<string | null>(null);
  const letzte = useRef("");
  useEffect(() => {
    letzte.current = inhalt;
    const zeit = window.setTimeout(() => {
      pruefenAsync({ inhalt, faktor_aussenflaechen: fassung.faktor_aussenflaechen })
        .then((b) => { if (letzte.current === inhalt) { setBericht({ fuer: inhalt, bericht: b }); setPruefFehler(null); } })
        .catch((e: unknown) => { if (letzte.current === inhalt) setPruefFehler(e instanceof Error ? e.message : "Prüfung fehlgeschlagen."); });
    }, 350);
    return () => window.clearTimeout(zeit);
  }, [inhalt, pruefenAsync, fassung.faktor_aussenflaechen]);
  const aktuell = bericht?.fuer === inhalt;
  const befundIds = useMemo(() => {
    const ids = new Map<string, "fehler" | "warnung">();
    for (const b of bericht?.bericht.befunde ?? []) {
      if (b.element_id && ids.get(b.element_id) !== "fehler") ids.set(b.element_id, b.stufe);
    }
    return ids;
  }, [bericht]);

  // --- Ansicht: Maßstab, Zoom, Verschieben -----------------------------------------
  useLayoutEffect(() => {
    const svg = svgRef.current;
    if (!svg) return;
    const messen = () => {
      const r = svg.getBoundingClientRect();
      if (r.width) setPixel(Math.max(ansicht.b / r.width, ansicht.h / r.height));
    };
    messen();
    const beobachter = new ResizeObserver(messen);
    beobachter.observe(svg);
    return () => beobachter.disconnect();
  }, [ansicht]);

  function modellpunkt(e: { clientX: number; clientY: number }): P {
    const svg = svgRef.current!;
    const ctm = svg.getScreenCTM();
    if (!ctm) return [0, 0];
    const pt = new DOMPoint(e.clientX, e.clientY).matrixTransform(ctm.inverse());
    return [pt.x, -pt.y];
  }

  function zoomen(faktor: number, um?: P) {
    setAnsicht((a) => {
      const mitte = um ? [um[0], -um[1]] : [a.x + a.b / 2, a.y + a.h / 2];
      const b = Math.min(200, Math.max(1, a.b * faktor)), h = (a.h * b) / a.b;
      return { x: mitte[0] - ((mitte[0] - a.x) * b) / a.b, y: mitte[1] - ((mitte[1] - a.y) * h) / a.h, b, h };
    });
  }

  function beimRad(e: ReactWheelEvent<SVGSVGElement>) {
    zoomen(e.deltaY > 0 ? 1.15 : 1 / 1.15, modellpunkt(e));
  }

  // --- Fangen: Endpunkte, Ecken, rechte Winkel, Raster -----------------------------
  function fangen(p: P, optionen: { vorher?: P; ohneWaende?: Set<string>; ohneEcke?: { raumId: string; index: number }; frei?: boolean } = {}): P {
    const kandidaten: P[] = [];
    for (const w of g.waende) if (!optionen.ohneWaende?.has(w.id)) kandidaten.push(w.von, w.bis);
    for (const r of g.raeume) {
      (r.polygon ?? []).forEach((q, i) => { if (!(optionen.ohneEcke?.raumId === r.id && optionen.ohneEcke.index === i)) kandidaten.push(q); });
    }
    const naechster = kandidaten.reduce<{ q: P | null; d: number }>((b, q) => (abstand(p, q) < b.d ? { q, d: abstand(p, q) } : b), { q: null, d: 10 * pixel });
    if (naechster.q) return naechster.q;
    if (optionen.frei) return rundenP(p);
    let [x, y] = p;
    const v = optionen.vorher;
    if (v) {
      // fast waagerecht oder senkrecht: genau ausrichten
      if (Math.abs(y - v[1]) < Math.abs(x - v[0]) * 0.07) y = v[1];
      else if (Math.abs(x - v[0]) < Math.abs(y - v[1]) * 0.07) x = v[0];
    }
    if (raster) {
      if (!v || y !== v[1]) y = Math.round(y / RASTER) * RASTER;
      if (!v || x !== v[0]) x = Math.round(x / RASTER) * RASTER;
    }
    return rundenP([x, y]);
  }

  // --- Treffer -------------------------------------------------------------------
  const wandBei = (p: P): Wand | undefined => {
    let beste: Wand | undefined, wert = Infinity;
    for (const w of g.waende) {
      const d = aufStrecke(p, w.von, w.bis).abstand - w.staerke / 2;
      if (d <= 6 * pixel && d < wert) { beste = w; wert = d; }
    }
    return beste;
  };
  const oeffnungBei = (p: P): Oeffnung | undefined => (g.oeffnungen ?? []).find((o) => {
    const w = g.waende.find((x) => x.id === o.wand_id);
    if (!w) return false;
    const r = aufStrecke(p, w.von, w.bis);
    const t = r.t * wandlaenge(w);
    return r.abstand <= w.staerke / 2 + 6 * pixel && t >= o.abstand - 3 * pixel && t <= o.abstand + o.breite + 3 * pixel;
  });
  const raumBei = (p: P): Raum | undefined => {
    const treffer = g.raeume.filter((r) => r.polygon && imPolygon(p, r.polygon));
    return treffer.sort((a, b) => flaeche(a.polygon!) - flaeche(b.polygon!))[0];
  };
  const gewaehlterRaum = auswahl?.art === "raum" ? g.raeume.find((r) => r.id === auswahl.id) : undefined;
  const gewaehlteWand = auswahl?.art === "wand" ? g.waende.find((w) => w.id === auswahl.id) : undefined;
  const gewaehlteOeffnung = auswahl?.art === "oeffnung" ? (g.oeffnungen ?? []).find((o) => o.id === auswahl.id) : undefined;

  const endenBei = (p: P, waende: Wand[]) => waende.flatMap((w) => [
    ...(gleich(w.von, p) ? [{ id: w.id, ende: "von" as const }] : []),
    ...(gleich(w.bis, p) ? [{ id: w.id, ende: "bis" as const }] : []),
  ]);

  // --- Werkzeuge -------------------------------------------------------------------
  function werkzeugWaehlen(w: Werkzeug) {
    setWerkzeug(w);
    setEntwurf([]);
    setMeldung(null);
    if (w.art !== "auswahl" && w.art !== "teilen" && w.art !== "zusammenfassen") setAuswahl(null);
  }

  function wandAnlegen(von: P, bis: P) {
    if (abstand(von, bis) < 0.06) return;
    aendern((m, geschoss) => {
      geschoss.waende.push({ id: freieId(m, "w"), von, bis, staerke: wandstaerke, art: "innen", tragend: "unbekannt" });
    });
  }

  function raumAbschliessen() {
    if (entwurf.length < 3) { setMeldung({ art: "fehler", text: "Ein Raum braucht mindestens drei Ecken." }); return; }
    let neuId = "";
    const ok = aendern((m, geschoss) => {
      neuId = freieId(m, "raum");
      geschoss.raeume.push({ id: neuId, name: "Neuer Raum", nutzung: "sonstiges", polygon: entwurf });
    });
    setEntwurf([]);
    if (ok) { setWerkzeug({ art: "auswahl" }); setAuswahl({ art: "raum", id: neuId }); setMeldung({ art: "info", text: "Raum angelegt. Bitte Namen und Nutzung eintragen." }); }
  }

  function oeffnungSetzen(p: P, art: Oeffnungsart) {
    const w = wandBei(p);
    if (!w) { setMeldung({ art: "fehler", text: "Bitte auf eine Wand klicken." }); return; }
    const breite = Math.min(STANDARDBREITE[art], mm(wandlaenge(w)));
    const abstandNeu = oeffnungsabstand(w, aufStrecke(p, w.von, w.bis).t * wandlaenge(w), breite);
    let neuId = "";
    const ok = aendern((m, geschoss) => {
      const belegt = (geschoss.oeffnungen ?? []).some((o) => o.wand_id === w.id && abstandNeu < o.abstand + o.breite && o.abstand < abstandNeu + breite);
      if (belegt) return "Dort ist schon eine Öffnung. Bitte eine freie Stelle der Wand wählen.";
      neuId = freieId(m, OEFFNUNG_PRAEFIX[art]);
      const o: Oeffnung = { id: neuId, wand_id: w.id, art, abstand: abstandNeu, breite };
      if (DREHTUEREN.has(art)) { o.anschlag = "links"; o.oeffnet_zur = "linken_seite"; }
      geschoss.oeffnungen = [...(geschoss.oeffnungen ?? []), o];
    });
    if (ok) { setWerkzeug({ art: "auswahl" }); setAuswahl({ art: "oeffnung", id: neuId }); setMeldung(null); }
  }

  function teilen(raumId: string, p: P, q: P) {
    let neuId = "";
    const ok = aendern((m, geschoss) => {
      const r = geschoss.raeume.find((x) => x.id === raumId);
      if (!r?.polygon) return "Raum nicht gefunden.";
      const ergebnis = raumTeilen(r.polygon, p, q, trennwand ? wandstaerke : 0);
      if (typeof ergebnis === "string") return ergebnis;
      const [gross, klein] = flaeche(ergebnis.teile[0]) >= flaeche(ergebnis.teile[1]) ? ergebnis.teile : [ergebnis.teile[1], ergebnis.teile[0]];
      neuId = freieId(m, r.id.slice(0, 36), 2);
      const zonen = (liste: Raum["hoehenzonen"], teil: P[]) => (liste ?? []).filter((z) => imPolygon(beschriftungspunkt(z.polygon), teil));
      const neu: Raum = { id: neuId, name: `${r.name} (Teil 2)`.slice(0, 100), nutzung: r.nutzung, polygon: klein };
      const hz = zonen(r.hoehenzonen, klein), as = zonen(r.aussparungen, klein);
      if (hz.length) neu.hoehenzonen = hz;
      if (as.length) neu.aussparungen = as;
      if (r.hoehenzonen) r.hoehenzonen = zonen(r.hoehenzonen, gross);
      if (r.aussparungen) r.aussparungen = zonen(r.aussparungen, gross);
      r.polygon = gross;
      delete r.flaeche_laut_plan;
      geschoss.raeume.splice(geschoss.raeume.indexOf(r) + 1, 0, neu);
      if (trennwand && wandstaerke > 0) {
        geschoss.waende.push({ id: freieId(m, "w"), von: ergebnis.trennlinie[0], bis: ergebnis.trennlinie[1], staerke: wandstaerke, art: "innen", tragend: "unbekannt" });
      }
    });
    setEntwurf([]);
    if (ok) {
      setWerkzeug({ art: "auswahl" });
      setAuswahl({ art: "raum", id: neuId });
      setMeldung({ art: "info", text: "Raum geteilt. Bitte Namen und Nutzung des neuen Teils eintragen und Türen prüfen." });
    }
  }

  function zusammenfassen(raumId: string, mitId: string) {
    if (raumId === mitId) { setMeldung({ art: "fehler", text: "Bitte einen anderen, benachbarten Raum anklicken." }); return; }
    let rest: string[] = [];
    const ok = aendern((_m, geschoss) => {
      const a = geschoss.raeume.find((x) => x.id === raumId), b = geschoss.raeume.find((x) => x.id === mitId);
      if (!a?.polygon || !b?.polygon) return "Raum nicht gefunden.";
      const ergebnis = raeumeZusammenfassen(a.polygon, b.polygon);
      if (typeof ergebnis === "string") return ergebnis;
      const { ganz, teilweise } = waendeImStreifen(geschoss.waende, ergebnis.streifen);
      rest = teilweise;
      a.polygon = ergebnis.polygon;
      if (b.hoehenzonen?.length) a.hoehenzonen = [...(a.hoehenzonen ?? []), ...b.hoehenzonen];
      if (b.aussparungen?.length) a.aussparungen = [...(a.aussparungen ?? []), ...b.aussparungen];
      if (a.flaeche_laut_plan != null && b.flaeche_laut_plan != null) a.flaeche_laut_plan = mm(a.flaeche_laut_plan + b.flaeche_laut_plan);
      else delete a.flaeche_laut_plan;
      geschoss.raeume = geschoss.raeume.filter((x) => x !== b);
      geschoss.waende = geschoss.waende.filter((w) => !ganz.includes(w.id));
      geschoss.oeffnungen = (geschoss.oeffnungen ?? []).filter((o) => !ganz.includes(o.wand_id));
    });
    if (ok) {
      setWerkzeug({ art: "auswahl" });
      setAuswahl({ art: "raum", id: raumId });
      setMeldung({ art: "info", text: rest.length
        ? `Räume zusammengefasst. Die Wand ${rest.join(", ")} reicht über die Räume hinaus und bleibt stehen; bitte kürzen oder löschen.`
        : "Räume zusammengefasst; die Wand dazwischen ist entfernt." });
    }
  }

  function loeschen() {
    if (!auswahl) return;
    if (auswahl.art === "raum" && auswahl.ecke !== undefined) {
      const index = auswahl.ecke;
      aendern((_m, geschoss) => {
        const r = geschoss.raeume.find((x) => x.id === auswahl.id);
        if (!r?.polygon || r.polygon.length <= 3) return "Ein Raum braucht mindestens drei Ecken.";
        r.polygon.splice(index, 1);
      });
      setAuswahl({ art: "raum", id: auswahl.id });
      return;
    }
    const ok = aendern((_m, geschoss) => {
      if (auswahl.art === "raum") geschoss.raeume = geschoss.raeume.filter((r) => r.id !== auswahl.id);
      if (auswahl.art === "wand") {
        geschoss.waende = geschoss.waende.filter((w) => w.id !== auswahl.id);
        geschoss.oeffnungen = (geschoss.oeffnungen ?? []).filter((o) => o.wand_id !== auswahl.id);
      }
      if (auswahl.art === "oeffnung") geschoss.oeffnungen = (geschoss.oeffnungen ?? []).filter((o) => o.id !== auswahl.id);
    });
    if (ok) setAuswahl(null);
  }

  const raumSetzen = (id: string, aenderung: (r: Raum) => void) => aendern((_m, geschoss) => {
    const r = geschoss.raeume.find((x) => x.id === id);
    if (r) aenderung(r);
  });
  const wandSetzen = (id: string, aenderung: (w: Wand, geschoss: Geschoss) => void) => aendern((_m, geschoss) => {
    const w = geschoss.waende.find((x) => x.id === id);
    if (w) aenderung(w, geschoss);
  });
  const oeffnungSetzenWert = (id: string, aenderung: (o: Oeffnung) => void) => aendern((_m, geschoss) => {
    const o = (geschoss.oeffnungen ?? []).find((x) => x.id === id);
    if (o) aenderung(o);
  });

  // --- Zeiger ------------------------------------------------------------------------
  function beimDruecken(e: ReactPointerEvent<SVGSVGElement>) {
    if (e.button !== 0 && e.button !== 1) return;
    const roh = modellpunkt(e);
    svgRef.current?.setPointerCapture(e.pointerId);
    setMeldung((alt) => (alt?.art === "fehler" ? null : alt));
    if (e.button === 1) { ziehen.current = { art: "verschieben", start: { x: e.clientX, y: e.clientY }, ansicht }; return; }

    if (werkzeug.art === "wand") {
      const p = fangen(roh, { vorher: entwurf[entwurf.length - 1], frei: e.altKey });
      if (entwurf.length && gleich(p, entwurf[entwurf.length - 1])) { setEntwurf([]); return; } // Doppelklick beendet
      if (entwurf.length) wandAnlegen(entwurf[entwurf.length - 1], p);
      setEntwurf([p]);
      return;
    }
    if (werkzeug.art === "raum") {
      const p = fangen(roh, { vorher: entwurf[entwurf.length - 1], frei: e.altKey });
      if (entwurf.length >= 3 && gleich(p, entwurf[0], 10 * pixel)) { raumAbschliessen(); return; }
      if (entwurf.length && gleich(p, entwurf[entwurf.length - 1])) return;
      setEntwurf((alt) => [...alt, p]);
      return;
    }
    if (werkzeug.art === "oeffnung") { oeffnungSetzen(roh, werkzeug.oeffnung); return; }
    if (werkzeug.art === "teilen") {
      const r = g.raeume.find((x) => x.id === werkzeug.raumId);
      if (!r?.polygon) return;
      const p = rundenP(naechsterRandpunkt(r.polygon, fangen(roh, { vorher: entwurf[0], frei: e.altKey })).punkt);
      if (!entwurf.length) { setEntwurf([p]); return; }
      teilen(r.id, entwurf[0], p);
      return;
    }
    if (werkzeug.art === "zusammenfassen") {
      const r = raumBei(roh);
      if (r) zusammenfassen(werkzeug.raumId, r.id);
      return;
    }

    // Auswahl: zuerst die Griffe des gewählten Elements
    const griff = 7 * pixel;
    if (gewaehlteWand) {
      for (const ende of ["von", "bis"] as const) {
        if (abstand(roh, gewaehlteWand[ende]) <= griff) {
          ziehen.current = { art: "knoten", vorher: modell, enden: endenBei(gewaehlteWand[ende], g.waende) };
          return;
        }
      }
    }
    if (gewaehlterRaum?.polygon) {
      const poly = gewaehlterRaum.polygon;
      const ecke = poly.findIndex((q) => abstand(roh, q) <= griff);
      if (ecke >= 0) {
        setAuswahl({ art: "raum", id: gewaehlterRaum.id, ecke });
        ziehen.current = { art: "ecke", vorher: modell, raumId: gewaehlterRaum.id, index: ecke };
        return;
      }
      const kante = poly.findIndex((q, i) => abstand(roh, mitte(q, poly[(i + 1) % poly.length])) <= griff);
      if (kante >= 0) {
        // Ecke auf der Kantenmitte einfügen und sofort ziehen
        const vorher = modell;
        const neu = kopie(modell);
        const r = neu.geschosse[geschossIndex].raeume.find((x) => x.id === gewaehlterRaum.id)!;
        r.polygon!.splice(kante + 1, 0, rundenP(mitte(poly[kante], poly[(kante + 1) % poly.length])));
        setModell(neu);
        setAuswahl({ art: "raum", id: r.id, ecke: kante + 1 });
        ziehen.current = { art: "ecke", vorher, raumId: r.id, index: kante + 1 };
        return;
      }
    }
    const o = oeffnungBei(roh);
    if (o) {
      const w = g.waende.find((x) => x.id === o.wand_id)!;
      setAuswahl({ art: "oeffnung", id: o.id });
      ziehen.current = { art: "oeffnung", vorher: modell, id: o.id, versatz: aufStrecke(roh, w.von, w.bis).t * wandlaenge(w) - o.abstand };
      return;
    }
    const w = wandBei(roh);
    if (w) {
      setAuswahl({ art: "wand", id: w.id });
      const mit = [...endenBei(w.von, g.waende), ...endenBei(w.bis, g.waende)].filter((x) => x.id !== w.id);
      ziehen.current = { art: "wand", vorher: modell, id: w.id, start: roh, mit };
      return;
    }
    const r = raumBei(roh);
    if (r) { setAuswahl({ art: "raum", id: r.id }); return; }
    setAuswahl(null);
    ziehen.current = { art: "verschieben", start: { x: e.clientX, y: e.clientY }, ansicht };
  }

  function beimBewegen(e: ReactPointerEvent<SVGSVGElement>) {
    const roh = modellpunkt(e);
    const z = ziehen.current;
    if (!z) {
      if (werkzeug.art === "wand" || werkzeug.art === "raum") setZeiger(fangen(roh, { vorher: entwurf[entwurf.length - 1], frei: e.altKey }));
      else if (werkzeug.art === "teilen") {
        const r = g.raeume.find((x) => x.id === werkzeug.raumId);
        setZeiger(r?.polygon ? rundenP(naechsterRandpunkt(r.polygon, fangen(roh, { vorher: entwurf[0], frei: e.altKey })).punkt) : null);
      } else setZeiger(rundenP(roh));
      return;
    }
    if (z.art === "verschieben") {
      const svg = svgRef.current!;
      const r = svg.getBoundingClientRect();
      const faktor = Math.max(z.ansicht.b / r.width, z.ansicht.h / r.height);
      setAnsicht({ ...z.ansicht, x: z.ansicht.x - (e.clientX - z.start.x) * faktor, y: z.ansicht.y - (e.clientY - z.start.y) * faktor });
      return;
    }
    const neu = kopie(z.vorher);
    const geschoss = neu.geschosse[geschossIndex];
    if (z.art === "knoten") {
      const p = fangen(roh, { ohneWaende: new Set(z.enden.map((x) => x.id)), frei: e.altKey });
      for (const { id, ende } of z.enden) { const w = geschoss.waende.find((x) => x.id === id); if (w) w[ende] = p; }
      setZeiger(p);
    } else if (z.art === "wand") {
      let dx = roh[0] - z.start[0], dy = roh[1] - z.start[1];
      if (raster && !e.altKey) { dx = Math.round(dx / RASTER) * RASTER; dy = Math.round(dy / RASTER) * RASTER; }
      const w = geschoss.waende.find((x) => x.id === z.id)!;
      const alt = z.vorher.geschosse[geschossIndex].waende.find((x) => x.id === z.id)!;
      w.von = rundenP([alt.von[0] + dx, alt.von[1] + dy]);
      w.bis = rundenP([alt.bis[0] + dx, alt.bis[1] + dy]);
      for (const { id, ende } of z.mit) {
        const o = geschoss.waende.find((x) => x.id === id)!;
        o[ende] = gleich(o[ende], alt.von) ? w.von : w.bis;
      }
    } else if (z.art === "oeffnung") {
      const o = (geschoss.oeffnungen ?? []).find((x) => x.id === z.id)!;
      const w = geschoss.waende.find((x) => x.id === o.wand_id)!;
      let t = aufStrecke(roh, w.von, w.bis).t * wandlaenge(w) - z.versatz;
      if (raster && !e.altKey) t = Math.round(t / 0.01) * 0.01;
      o.abstand = mm(Math.max(0, Math.min(wandlaenge(w) - o.breite, t)));
    } else if (z.art === "ecke") {
      const r = geschoss.raeume.find((x) => x.id === z.raumId)!;
      const poly = r.polygon!;
      const n = poly.length;
      const nachbar = poly[(z.index - 1 + n) % n];
      const p = fangen(roh, { ohneEcke: { raumId: r.id, index: z.index }, vorher: nachbar, frei: e.altKey });
      poly[z.index] = p;
      setZeiger(p);
    }
    setModell(neu);
  }

  function beimLoslassen() {
    const z = ziehen.current;
    ziehen.current = null;
    if (!z || z.art === "verschieben") return;
    if (JSON.stringify(z.vorher) !== JSON.stringify(modell)) {
      setZurueck((alt) => [...alt.slice(-99), z.vorher]);
      setVor([]);
    }
  }

  // --- Tastatur ------------------------------------------------------------------------
  const tasten = useRef<(e: KeyboardEvent) => void>(() => undefined);
  tasten.current = (e: KeyboardEvent) => {
    const ziel = e.target as HTMLElement | null;
    const imFeld = !!ziel && ["INPUT", "SELECT", "TEXTAREA"].includes(ziel.tagName);
    if (e.key === "Escape") {
      // Esc bricht das Werkzeug ab und schließt den Editor nicht versehentlich.
      if (werkzeug.art !== "auswahl" || entwurf.length || auswahl) {
        e.preventDefault();
        if (werkzeug.art === "raum" && entwurf.length >= 3) { raumAbschliessen(); return; }
        setEntwurf([]);
        if (werkzeug.art !== "auswahl") setWerkzeug({ art: "auswahl" });
        else setAuswahl(null);
      } else if (geaendert) e.preventDefault();
      return;
    }
    if (imFeld) return;
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") { e.preventDefault(); if (e.shiftKey) wiederholen(); else rueckgaengig(); return; }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") { e.preventDefault(); wiederholen(); return; }
    if (e.key === "Enter" && werkzeug.art === "raum") { e.preventDefault(); raumAbschliessen(); return; }
    if ((e.key === "Delete" || e.key === "Backspace") && auswahl) { e.preventDefault(); loeschen(); }
  };
  useEffect(() => {
    const beiTaste = (e: KeyboardEvent) => tasten.current(e);
    window.addEventListener("keydown", beiTaste, true);
    return () => window.removeEventListener("keydown", beiTaste, true);
  }, []);

  // --- Speichern -------------------------------------------------------------------------
  const aendernApi = useGrundrissAendern(einheit.id);
  const anlegenApi = useGrundrissAnlegen(einheit.id);
  const speicherbar = aktuell && !!bericht?.bericht.gueltig;
  function speichern() {
    aendernApi.mutate({ id: fassung.id, body: { inhalt } }, { onSuccess: (neu) => schliessen(neu.id) });
  }
  function alsNeueFassung() {
    anlegenApi.mutate({ inhalt, faktor_aussenflaechen: fassung.faktor_aussenflaechen, gueltig_ab: gueltigAb, bezeichnung: bezeichnung.trim() || null },
      { onSuccess: (neu) => schliessen(neu.id) });
  }

  // --- Zeichnung ---------------------------------------------------------------------------
  const strich = (breite: number) => ({ strokeWidth: breite, vectorEffect: "non-scaling-stroke" as const });
  const schrift = 12 * pixel;
  const hellUndDunkel = [false, true].map((dunkel) => g.waende.filter((w) => istDunkel(w) === dunkel).map((w) => ({ w, poly: wandpolygon(w, wandEnden(w, g.waende)) })));
  const markiert = (id: string) => befundIds.get(id);
  const hinweis = werkzeugHinweis(werkzeug, entwurf.length);

  return <Dialog offen sehrBreit titel="Grundriss bearbeiten" beiSchliessen={() => schliessen()} aktionen={<>
    <Button onClick={() => schliessen()}>{geaendert ? "Verwerfen" : "Schließen"}</Button>
    <Button disabled={!geaendert || !speicherbar} onClick={() => setNeueFassung(true)}>Als neue Fassung …</Button>
    <Button variante="primaer" disabled={!geaendert || !speicherbar || aendernApi.isPending} onClick={speichern}>Speichern</Button>
  </>}>
    <div className="flex flex-col gap-3">
      <div role="toolbar" aria-label="Werkzeuge" className="flex flex-wrap items-center gap-1.5">
        <Werkzeugknopf aktiv={werkzeug.art === "auswahl"} onClick={() => werkzeugWaehlen({ art: "auswahl" })}>Auswählen</Werkzeugknopf>
        <Werkzeugknopf aktiv={werkzeug.art === "wand"} onClick={() => werkzeugWaehlen({ art: "wand" })}>Wand zeichnen</Werkzeugknopf>
        <Werkzeugknopf aktiv={werkzeug.art === "raum"} onClick={() => werkzeugWaehlen({ art: "raum" })}>Raum zeichnen</Werkzeugknopf>
        <Auswahl aria-label="Öffnung setzen" className="h-8" value={werkzeug.art === "oeffnung" ? werkzeug.oeffnung : ""}
          onChange={(e) => werkzeugWaehlen(e.target.value ? { art: "oeffnung", oeffnung: e.target.value as Oeffnungsart } : { art: "auswahl" })}>
          <option value="">Tür oder Fenster setzen …</option>
          {Object.entries(OEFFNUNGSARTEN).map(([wert, name]) => <option key={wert} value={wert}>{name}</option>)}
        </Auswahl>
        <span className="mx-1 h-5 w-px bg-line" aria-hidden="true" />
        <Button groesse="klein" variante="leise" disabled={!zurueck.length} onClick={rueckgaengig} title="Strg+Z">Rückgängig</Button>
        <Button groesse="klein" variante="leise" disabled={!vor.length} onClick={wiederholen} title="Strg+Y">Wiederholen</Button>
        <span className="mx-1 h-5 w-px bg-line" aria-hidden="true" />
        <Button groesse="klein" variante="leise" aria-label="Vergrößern" onClick={() => zoomen(1 / 1.25)}>+</Button>
        <Button groesse="klein" variante="leise" aria-label="Verkleinern" onClick={() => zoomen(1.25)}>−</Button>
        <Button groesse="klein" variante="leise" onClick={() => setAnsicht(grenzen(g))}>Einpassen</Button>
        <label className="ml-1 flex items-center gap-1 text-[12.5px] text-muted">
          <input type="checkbox" checked={raster} onChange={(e) => setRaster(e.target.checked)} /> Raster 5 cm
        </label>
        <label className="flex items-center gap-1 text-[12.5px] text-muted">
          Wandstärke
          <Eingabe className="h-8 w-16" aria-label="Wandstärke neuer Wände (m)" inputMode="decimal" defaultValue={zahlText(wandstaerke)}
            onBlur={(e) => { const n = zahlAus(e.target.value); if (n !== null && n > 0 && n <= 2) setWandstaerke(mm(n)); else e.target.value = zahlText(wandstaerke); }} /> m
        </label>
        {modell.geschosse.length > 1 ? <Auswahl aria-label="Geschoss" className="h-8" value={geschossIndex}
          onChange={(e) => { const i = Number(e.target.value); setGeschossIndex(i); setAuswahl(null); setEntwurf([]); setAnsicht(grenzen(modell.geschosse[i])); }}>
          {modell.geschosse.map((x, i) => <option key={x.id} value={i}>{x.name}</option>)}
        </Auswahl> : null}
      </div>
      <p className="m-0 min-h-5 text-[12.5px] text-muted" role="status">
        {meldung ? <span className={meldung.art === "fehler" ? "text-danger" : "text-ink"}>{meldung.text}</span> : hinweis}
      </p>
      <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_300px]">
        <div className="flex flex-col gap-1">
          <svg ref={svgRef} role="application" aria-label="Zeichenfläche des Grundrisses" data-ansicht={`${ansicht.x} ${ansicht.y} ${ansicht.b} ${ansicht.h}`}
            viewBox={`${ansicht.x} ${ansicht.y} ${ansicht.b} ${ansicht.h}`} preserveAspectRatio="xMidYMid meet"
            className={`block h-[min(60vh,560px)] w-full touch-none select-none rounded-lg border border-line bg-white ${werkzeug.art === "auswahl" ? "cursor-default" : "cursor-crosshair"}`}
            onPointerDown={beimDruecken} onPointerMove={beimBewegen} onPointerUp={beimLoslassen} onPointerCancel={beimLoslassen}
            onPointerLeave={() => { if (!ziehen.current) setZeiger(null); }} onWheel={beimRad}
            onDoubleClick={() => { if (werkzeug.art === "wand") setEntwurf([]); if (werkzeug.art === "raum" && entwurf.length >= 3) raumAbschliessen(); }}>
            {g.raeume.map((r) => r.polygon ? <g key={r.id}>
              <polygon points={punkte(r.polygon)} fill={FARBEN[r.nutzung] ?? "#ecebe7"} />
              {(r.hoehenzonen ?? []).map((z, i) => <polygon key={`z${i}`} points={punkte(z.polygon)} fill="#000" fillOpacity={0.07} stroke="#8a8a82" strokeDasharray="4 3" style={strich(1)} />)}
              {(r.aussparungen ?? []).map((z, i) => <polygon key={`a${i}`} points={punkte(z.polygon)} fill="#8a8a82" />)}
            </g> : null)}
            {hellUndDunkel.map((gruppe, i) => <g key={i}>
              {gruppe.map(({ w, poly }) => <polygon key={`u${w.id}`} points={punkte(poly)} fill="none" stroke="#5a5a54" style={strich(1.5)} />)}
              {gruppe.map(({ w, poly }) => <polygon key={w.id} points={punkte(poly)} fill={i ? "#5a5a54" : "#b9b8b1"} />)}
            </g>)}
            {(g.oeffnungen ?? []).map((o) => <OeffnungZeichnen key={o.id} o={o} w={g.waende.find((w) => w.id === o.wand_id)} />)}
            {g.raeume.map((r) => {
              if (!r.polygon) return null;
              const [x, y] = beschriftungspunkt(r.polygon);
              return <g key={`t${r.id}`} pointerEvents="none" textAnchor="middle" fill="#1f1f1c" fontFamily="'IBM Plex Sans',Arial,sans-serif">
                <text x={x} y={-y - schrift * 0.2} fontSize={schrift} fontWeight={600}>{r.name}</text>
                <text x={x} y={-y + schrift * 1.1} fontSize={schrift * 0.9}>{qm(flaeche(r.polygon))}</text>
              </g>;
            })}
            {/* Befunde der Prüfung */}
            {g.raeume.map((r) => r.polygon && markiert(r.id) ? <polygon key={`b${r.id}`} points={punkte(r.polygon)} fill="none"
              stroke={markiert(r.id) === "fehler" ? "#a3262a" : "#e8a62c"} strokeDasharray="6 3" style={strich(2)} pointerEvents="none" /> : null)}
            {g.waende.map((w) => markiert(w.id) ? <polygon key={`b${w.id}`} points={punkte(wandpolygon(w, [false, false]))} fill="none"
              stroke={markiert(w.id) === "fehler" ? "#a3262a" : "#e8a62c"} style={strich(2)} pointerEvents="none" /> : null)}
            {/* Auswahl und Griffe */}
            {gewaehlterRaum?.polygon ? <g pointerEvents="none">
              <polygon points={punkte(gewaehlterRaum.polygon)} fill="#e8a62c" fillOpacity={0.12} stroke="#c07f0a" style={strich(2)} />
              {gewaehlterRaum.polygon.map((q, i, poly) => <circle key={`m${i}`} cx={mitte(q, poly[(i + 1) % poly.length])[0]} cy={-mitte(q, poly[(i + 1) % poly.length])[1]}
                r={4 * pixel} fill="#fff" stroke="#c07f0a" style={strich(1)} />)}
              {gewaehlterRaum.polygon.map((q, i) => <circle key={`e${i}`} cx={q[0]} cy={-q[1]} r={5.5 * pixel}
                fill={auswahl?.ecke === i ? "#c07f0a" : "#fff"} stroke="#c07f0a" style={strich(2)} />)}
            </g> : null}
            {gewaehlteWand ? <g pointerEvents="none">
              <polygon points={punkte(wandpolygon(gewaehlteWand, [false, false]))} fill="#e8a62c" fillOpacity={0.5} stroke="#c07f0a" style={strich(2)} />
              {[gewaehlteWand.von, gewaehlteWand.bis].map((q, i) => <circle key={i} cx={q[0]} cy={-q[1]} r={5.5 * pixel} fill="#fff" stroke="#c07f0a" style={strich(2)} />)}
            </g> : null}
            {gewaehlteOeffnung ? (() => {
              const w = g.waende.find((x) => x.id === gewaehlteOeffnung.wand_id);
              if (!w) return null;
              const a = aufWand(w, gewaehlteOeffnung.abstand), b = aufWand(w, gewaehlteOeffnung.abstand + gewaehlteOeffnung.breite);
              return <polygon pointerEvents="none" points={punkte(wandpolygon({ ...w, von: a, bis: b, staerke: w.staerke + 0.06 }, [false, false]))}
                fill="#e8a62c" fillOpacity={0.35} stroke="#c07f0a" style={strich(2)} />;
            })() : null}
            {/* Entwürfe der Werkzeuge */}
            {entwurf.length && zeiger && (werkzeug.art === "wand" || werkzeug.art === "teilen") ? <g pointerEvents="none">
              {werkzeug.art === "wand"
                ? <polygon points={punkte(wandpolygon({ id: "", von: entwurf[0], bis: zeiger, staerke: wandstaerke }, [false, false]))} fill="#e8a62c" fillOpacity={0.4} stroke="#c07f0a" style={strich(1)} />
                : <line x1={entwurf[0][0]} y1={-entwurf[0][1]} x2={zeiger[0]} y2={-zeiger[1]} stroke="#c07f0a" strokeDasharray="6 4" style={strich(2)} />}
              <MassText a={entwurf[0]} b={zeiger} groesse={schrift} />
            </g> : null}
            {werkzeug.art === "raum" && entwurf.length ? <g pointerEvents="none">
              <polyline points={punkte(zeiger ? [...entwurf, zeiger] : entwurf)} fill="#e8a62c" fillOpacity={0.15} stroke="#c07f0a" style={strich(2)} />
              {entwurf.map((q, i) => <circle key={i} cx={q[0]} cy={-q[1]} r={4 * pixel} fill={i ? "#fff" : "#c07f0a"} stroke="#c07f0a" style={strich(1.5)} />)}
              {zeiger ? <MassText a={entwurf[entwurf.length - 1]} b={zeiger} groesse={schrift} /> : null}
            </g> : null}
            {zeiger && werkzeug.art !== "auswahl" ? <circle pointerEvents="none" cx={zeiger[0]} cy={-zeiger[1]} r={3.5 * pixel} fill="#c07f0a" /> : null}
          </svg>
          <div className="flex flex-wrap justify-between gap-2 text-[12px] text-muted">
            <span>Mausrad: zoomen · leere Fläche ziehen: verschieben · Alt: ohne Fangen · Entf: löschen · Esc: abbrechen</span>
            <span className="font-mono tabular-nums">{zeiger ? `x ${zahlText(zeiger[0], 2)} · y ${zahlText(zeiger[1], 2)}` : ""}</span>
          </div>
        </div>
        <aside className="flex flex-col gap-3" aria-label="Eigenschaften und Prüfung">
          <section aria-label="Eigenschaften" className="flex flex-col gap-2 rounded-lg border border-line p-3">
            {gewaehlterRaum ? <RaumEigenschaften raum={gewaehlterRaum} ecke={auswahl?.ecke} setzen={(f) => raumSetzen(gewaehlterRaum.id, f)}
              teilen={() => { werkzeugWaehlen({ art: "teilen", raumId: gewaehlterRaum.id }); }}
              zusammenfassen={() => werkzeugWaehlen({ art: "zusammenfassen", raumId: gewaehlterRaum.id })}
              trennwand={trennwand} setTrennwand={setTrennwand} loeschen={loeschen} />
              : gewaehlteWand ? <WandEigenschaften wand={gewaehlteWand} setzen={(f) => wandSetzen(gewaehlteWand.id, f)} loeschen={loeschen}
                oeffnungen={(g.oeffnungen ?? []).filter((o) => o.wand_id === gewaehlteWand.id).length} />
              : gewaehlteOeffnung ? <OeffnungEigenschaften oeffnung={gewaehlteOeffnung} wand={g.waende.find((w) => w.id === gewaehlteOeffnung.wand_id)}
                setzen={(f) => oeffnungSetzenWert(gewaehlteOeffnung.id, f)} loeschen={loeschen} />
              : <p className="m-0 text-[12.5px] text-muted">Klicken Sie auf einen Raum, eine Wand oder eine Öffnung, um sie zu bearbeiten.</p>}
          </section>
          <Elementliste geschoss={g} auswahl={auswahl} waehlen={(a) => { werkzeugWaehlen({ art: "auswahl" }); setAuswahl(a); }} />
          <Pruefung bericht={aktuell ? bericht?.bericht : undefined} laeuft={!aktuell && !pruefFehler} fehler={pruefFehler} stammdaten={einheit.flaeche}
            waehlen={(id) => {
              for (const art of ["raum", "wand", "oeffnung"] as const) {
                const liste: { id: string }[] = art === "raum" ? g.raeume : art === "wand" ? g.waende : (g.oeffnungen ?? []);
                if (liste.some((x) => x.id === id)) { werkzeugWaehlen({ art: "auswahl" }); setAuswahl({ art, id }); return; }
              }
            }} />
        </aside>
      </div>
      {aktuell && bericht ? <details>
        <summary className="cursor-pointer text-[13px] font-semibold">Flächen je Raum</summary>
        <div className="mt-2"><Flaechen bericht={bericht.bericht} stammdaten={einheit.flaeche} /></div>
      </details> : null}
      {neueFassung ? <div className="flex flex-wrap items-end gap-3 rounded-lg border border-line p-3">
        <p className="m-0 basis-full text-[12.5px] text-muted">Für einen Umbau: Die bisherige Fassung bleibt unverändert, die Änderungen gelten ab dem gewählten Datum.</p>
        <Feld label="Gültig ab"><Eingabe type="date" value={gueltigAb} onChange={(e) => setGueltigAb(e.target.value)} /></Feld>
        <Feld label="Bezeichnung der neuen Fassung" hinweis="neutral, z. B. nach Umbau Bad">
          <Eingabe value={bezeichnung} maxLength={200} onChange={(e) => setBezeichnung(e.target.value)} />
        </Feld>
        <Button variante="primaer" disabled={!gueltigAb || !speicherbar || anlegenApi.isPending} onClick={alsNeueFassung}>Neue Fassung anlegen</Button>
        <Button variante="leise" onClick={() => setNeueFassung(false)}>Abbrechen</Button>
      </div> : null}
      {aendernApi.isError && <Hinweis art="fehler">{aendernApi.error.message}</Hinweis>}
      {anlegenApi.isError && <Hinweis art="fehler">{anlegenApi.error.message}</Hinweis>}
      <p className="m-0 text-[12.5px] text-muted">
        Räume sind Flächen nach lichten Maßen (bis zur fertigen Wand), Wände ihre Mittellinien. Die Wohnfläche ergibt sich aus den Räumen;
        Wände allein ändern sie nicht. Nach dem Speichern ist die Fassung wieder ein Entwurf.
      </p>
    </div>
  </Dialog>;
}

const mitte = (a: P, b: P): P => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];

function werkzeugHinweis(w: Werkzeug, punkteGesetzt: number): ReactNode {
  switch (w.art) {
    case "wand": return punkteGesetzt ? "Nächsten Punkt klicken; Doppelklick oder Esc beendet die Wand." : "Anfangspunkt der Wand klicken. Endpunkte und Ecken werden gefangen.";
    case "raum": return punkteGesetzt >= 3 ? "Weitere Ecke klicken; ersten Punkt, Doppelklick oder Enter schließt den Raum." : "Ecken des Raums nacheinander klicken (lichte Maße, innen an den Wänden).";
    case "oeffnung": return `Auf die Wand klicken, in der die ${OEFFNUNGSARTEN[w.oeffnung]} sitzt. Danach lässt sie sich entlang der Wand ziehen.`;
    case "teilen": return punkteGesetzt ? "Zweiten Punkt auf der gegenüberliegenden Seite klicken." : "Ersten Punkt der Trennlinie am Rand des Raums klicken.";
    case "zusammenfassen": return "Den benachbarten Raum anklicken, der dazukommen soll.";
    default: return "Auswählen, Ecken und Wandenden ziehen. Auf einer Kantenmitte ziehen fügt eine Ecke ein.";
  }
}

function Werkzeugknopf({ aktiv, onClick, children }: { aktiv: boolean; onClick: () => void; children: ReactNode }) {
  return <Button groesse="klein" variante={aktiv ? "primaer" : "sekundaer"} aria-pressed={aktiv} onClick={onClick}>{children}</Button>;
}

function MassText({ a, b, groesse }: { a: P; b: P; groesse: number }) {
  const m = mitte(a, b);
  return <text x={m[0]} y={-m[1] - groesse * 0.6} fontSize={groesse} textAnchor="middle" fill="#7a4c00" fontFamily="'IBM Plex Mono',monospace">
    {zahlText(abstand(a, b), 2)} m
  </text>;
}

function OeffnungZeichnen({ o, w }: { o: Oeffnung; w?: Wand }) {
  if (!w || wandlaenge(w) === 0) return null;
  const l = wandlaenge(w);
  const u: P = [(w.bis[0] - w.von[0]) / l, (w.bis[1] - w.von[1]) / l], n: P = [-u[1], u[0]];
  const a = aufWand(w, o.abstand), b = aufWand(w, o.abstand + o.breite);
  const luecke = wandpolygon({ ...w, von: a, bis: b, staerke: w.staerke + 0.01 }, [false, false]);
  const linie = (p: P, q: P, props: Record<string, unknown>) => <line x1={p[0]} y1={-p[1]} x2={q[0]} y2={-q[1]} vectorEffect="non-scaling-stroke" {...props} />;
  let symbol: ReactNode = null;
  if (o.art === "fenster") {
    symbol = [-w.staerke / 6, w.staerke / 6].map((d, i) => <g key={i}>{linie([a[0] + n[0] * d, a[1] + n[1] * d], [b[0] + n[0] * d, b[1] + n[1] * d], { stroke: "#3a6ea5", strokeWidth: 1.5 })}</g>);
  } else if (o.art === "schiebetuer") {
    symbol = linie(a, b, { stroke: "#3a3a36", strokeWidth: 1.5 });
  } else if (DREHTUEREN.has(o.art)) {
    const [band, frei] = o.anschlag === "rechts" ? [b, a] : [a, b];
    const seite = o.oeffnet_zur === "rechten_seite" ? -1 : 1;
    const blatt: P = [band[0] + n[0] * seite * o.breite, band[1] + n[1] * seite * o.breite];
    // Richtung des Bogens im gespiegelten SVG-System
    const kreuz = (blatt[0] - band[0]) * (-frei[1] + band[1]) - (-blatt[1] + band[1]) * (frei[0] - band[0]);
    symbol = <>
      {linie(band, blatt, { stroke: "#3a3a36", strokeWidth: 1.5 })}
      <path d={`M ${blatt[0]} ${-blatt[1]} A ${o.breite} ${o.breite} 0 0 ${kreuz > 0 ? 1 : 0} ${frei[0]} ${-frei[1]}`} fill="none" stroke="#8a8a82" strokeDasharray="4 3" vectorEffect="non-scaling-stroke" />
    </>;
  }
  return <g pointerEvents="none"><polygon points={punkte(luecke)} fill="#fff" />{symbol}</g>;
}

function RaumEigenschaften({ raum: r, ecke, setzen, teilen, zusammenfassen, trennwand, setTrennwand, loeschen }: {
  raum: Raum; ecke?: number; setzen: (f: (r: Raum) => void) => void; teilen: () => void; zusammenfassen: () => void;
  trennwand: boolean; setTrennwand: (wert: boolean) => void; loeschen: () => void;
}) {
  const faktor = r.anrechnung ? String(r.anrechnung.faktor) : "";
  return <div className="flex flex-col gap-2">
    <h3 className="m-0 text-[13px] font-semibold">Raum <span className="font-mono font-normal text-muted">{r.id}</span></h3>
    <TextFeld label="Name" wert={r.name} setzen={(name) => { if (name) setzen((x) => { x.name = name; }); }} />
    <Feld label="Nutzung">
      <Auswahl value={r.nutzung} onChange={(e) => setzen((x) => { x.nutzung = e.target.value; })}>
        {Object.entries(NUTZUNG).map(([wert, name]) => <option key={wert} value={wert}>{name}</option>)}
      </Auswahl>
    </Feld>
    {r.polygon ? <p className="m-0 text-[12.5px] text-muted">Grundfläche {qm(flaeche(r.polygon))}, {r.polygon.length} Ecken</p> : <p className="m-0 text-[12.5px] text-muted">Nur mit Maßen erfasst, ohne Lage im Plan.</p>}
    <ZahlFeld label="Fläche laut Plan" einheit="m²" wert={r.flaeche_laut_plan} min={0}
      setzen={(wert) => setzen((x) => { if (wert === undefined) delete x.flaeche_laut_plan; else x.flaeche_laut_plan = wert; })} />
    <Feld label="Anrechnung abweichend" hinweis="nur mit Begründung, z. B. gehört nicht zur Wohnung">
      <Auswahl value={faktor} onChange={(e) => setzen((x) => {
        if (!e.target.value) delete x.anrechnung;
        else x.anrechnung = { faktor: Number(e.target.value), grund: x.anrechnung?.grund || "Abweichende Anrechnung" };
      })}>
        <option value="">wie Nutzung (Standard)</option>
        <option value="1">ganz</option>
        <option value="0.5">zur Hälfte</option>
        <option value="0.25">zu einem Viertel</option>
        <option value="0">gar nicht</option>
      </Auswahl>
    </Feld>
    {r.anrechnung ? <TextFeld label="Begründung" maxLength={300} wert={r.anrechnung.grund}
      setzen={(grund) => { if (grund) setzen((x) => { if (x.anrechnung) x.anrechnung.grund = grund; }); }} /> : null}
    {r.polygon && ecke !== undefined && r.polygon[ecke] ? <div className="flex flex-wrap items-end gap-2">
      <ZahlFeld label={`Ecke ${ecke + 1}: x`} breite="w-20" wert={r.polygon[ecke][0]} setzen={(wert) => { if (wert !== undefined) setzen((x) => { x.polygon![ecke] = [wert, x.polygon![ecke][1]]; }); }} />
      <ZahlFeld label="y" breite="w-20" wert={r.polygon[ecke][1]} setzen={(wert) => { if (wert !== undefined) setzen((x) => { x.polygon![ecke] = [x.polygon![ecke][0], wert]; }); }} />
      <Button groesse="klein" variante="leise" disabled={r.polygon.length <= 3} onClick={loeschen}>Ecke löschen</Button>
    </div> : null}
    {r.polygon ? <div className="flex flex-col gap-1.5 border-t border-line pt-2">
      <span className="flex flex-wrap gap-1.5">
        <Button groesse="klein" onClick={teilen}>Raum teilen</Button>
        <Button groesse="klein" onClick={zusammenfassen}>Mit Nachbarraum zusammenfassen</Button>
      </span>
      <label className="flex items-center gap-1 text-[12.5px] text-muted">
        <input type="checkbox" checked={trennwand} onChange={(e) => setTrennwand(e.target.checked)} /> Beim Teilen Trennwand einziehen (Stärke wie oben)
      </label>
    </div> : null}
    <div className="flex flex-col gap-1 border-t border-line pt-2">
      <span><Button groesse="klein" variante="gefahr" onClick={loeschen}>Raum entfernen</Button></span>
      <span className="text-[12px] text-muted">Etwa ein Vorraum oder Treppenhaus, das nicht zur Wohnung gehört. Die Wände bleiben stehen.</span>
    </div>
  </div>;
}

function WandEigenschaften({ wand: w, setzen, loeschen, oeffnungen }: {
  wand: Wand; setzen: (f: (w: Wand, g: Geschoss) => void) => void; loeschen: () => void; oeffnungen: number;
}) {
  const laenge = wandlaenge(w);
  return <div className="flex flex-col gap-2">
    <h3 className="m-0 text-[13px] font-semibold">Wand <span className="font-mono font-normal text-muted">{w.id}</span></h3>
    <div className="grid grid-cols-2 gap-2">
      <ZahlFeld label="Anfang x" breite="w-full" wert={w.von[0]} setzen={(v) => { if (v !== undefined) setzen((x) => { x.von = [v, x.von[1]]; }); }} />
      <ZahlFeld label="Anfang y" breite="w-full" wert={w.von[1]} setzen={(v) => { if (v !== undefined) setzen((x) => { x.von = [x.von[0], v]; }); }} />
      <ZahlFeld label="Ende x" breite="w-full" wert={w.bis[0]} setzen={(v) => { if (v !== undefined) setzen((x) => { x.bis = [v, x.bis[1]]; }); }} />
      <ZahlFeld label="Ende y" breite="w-full" wert={w.bis[1]} setzen={(v) => { if (v !== undefined) setzen((x) => { x.bis = [x.bis[0], v]; }); }} />
      <ZahlFeld label="Länge" breite="w-full" wert={mm(laenge)} min={0.06} setzen={(v) => {
        if (v === undefined || !laenge) return;
        setzen((x) => { x.bis = rundenP([x.von[0] + ((x.bis[0] - x.von[0]) * v) / laenge, x.von[1] + ((x.bis[1] - x.von[1]) * v) / laenge]); });
      }} />
      <ZahlFeld label="Stärke" breite="w-full" wert={w.staerke} min={0.01} setzen={(v) => { if (v !== undefined && v <= 2) setzen((x) => { x.staerke = v; }); }} />
    </div>
    <Feld label="Art">
      <Auswahl value={w.art ?? "innen"} onChange={(e) => setzen((x) => { x.art = e.target.value as Wand["art"]; })}>
        <option value="innen">Innenwand</option>
        <option value="aussen">Außenwand</option>
        <option value="wohnungstrenn">Wohnungstrennwand</option>
      </Auswahl>
    </Feld>
    <Feld label="Tragend">
      <Auswahl value={w.tragend ?? "unbekannt"} onChange={(e) => setzen((x) => { x.tragend = e.target.value as Wand["tragend"]; })}>
        <option value="unbekannt">unbekannt</option>
        <option value="ja">ja</option>
        <option value="nein">nein</option>
      </Auswahl>
    </Feld>
    <div className="flex flex-col gap-1 border-t border-line pt-2">
      <span><Button groesse="klein" variante="gefahr" onClick={loeschen}>Wand löschen</Button></span>
      {oeffnungen ? <span className="text-[12px] text-muted">Mit der Wand entfallen {oeffnungen === 1 ? "ihre Öffnung" : `ihre ${oeffnungen} Öffnungen`}.</span> : null}
    </div>
  </div>;
}

function OeffnungEigenschaften({ oeffnung: o, wand, setzen, loeschen }: {
  oeffnung: Oeffnung; wand?: Wand; setzen: (f: (o: Oeffnung) => void) => void; loeschen: () => void;
}) {
  const laenge = wand ? wandlaenge(wand) : Infinity;
  return <div className="flex flex-col gap-2">
    <h3 className="m-0 text-[13px] font-semibold">Öffnung <span className="font-mono font-normal text-muted">{o.id}</span></h3>
    <Feld label="Art">
      <Auswahl value={o.art} onChange={(e) => setzen((x) => {
        x.art = e.target.value as Oeffnungsart;
        if (DREHTUEREN.has(x.art)) { x.anschlag ??= "links"; x.oeffnet_zur ??= "linken_seite"; }
        else { delete x.anschlag; delete x.oeffnet_zur; }
      })}>
        {Object.entries(OEFFNUNGSARTEN).map(([wert, name]) => <option key={wert} value={wert}>{name}</option>)}
      </Auswahl>
    </Feld>
    <div className="grid grid-cols-2 gap-2">
      <ZahlFeld label="Breite" breite="w-full" wert={o.breite} min={0.1}
        setzen={(v) => { if (v !== undefined && v <= 10) setzen((x) => { x.breite = v; x.abstand = mm(Math.max(0, Math.min(x.abstand, laenge - v))); }); }} />
      <ZahlFeld label="Abstand vom Wandanfang" breite="w-full" wert={o.abstand} min={0}
        setzen={(v) => { if (v !== undefined) setzen((x) => { x.abstand = mm(Math.min(v, Math.max(0, laenge - x.breite))); }); }} />
      <ZahlFeld label="Höhe" breite="w-full" wert={o.hoehe} min={0.1} setzen={(v) => setzen((x) => { if (v === undefined) delete x.hoehe; else x.hoehe = v; })} />
      {o.art === "fenster" ? <ZahlFeld label="Brüstung" breite="w-full" wert={o.bruestung} min={0}
        setzen={(v) => setzen((x) => { if (v === undefined) delete x.bruestung; else x.bruestung = v; })} /> : null}
    </div>
    {DREHTUEREN.has(o.art) ? <span className="flex flex-wrap gap-1.5">
      <Button groesse="klein" onClick={() => setzen((x) => { x.anschlag = x.anschlag === "rechts" ? "links" : "rechts"; })}>Anschlag wechseln</Button>
      <Button groesse="klein" onClick={() => setzen((x) => { x.oeffnet_zur = x.oeffnet_zur === "rechten_seite" ? "linken_seite" : "rechten_seite"; })}>Aufschlagrichtung wechseln</Button>
    </span> : null}
    <div className="border-t border-line pt-2"><Button groesse="klein" variante="gefahr" onClick={loeschen}>Öffnung löschen</Button></div>
  </div>;
}

function Elementliste({ geschoss: g, auswahl, waehlen }: { geschoss: Geschoss; auswahl: Auswahlziel; waehlen: (a: Auswahlziel) => void }) {
  const knopf = (art: "raum" | "wand" | "oeffnung", id: string, text: string) => <li key={id}>
    <button type="button" aria-pressed={auswahl?.art === art && auswahl.id === id} onClick={() => waehlen({ art, id })}
      className={`w-full rounded px-1.5 py-0.5 text-left text-[12.5px] hover:bg-raised ${auswahl?.art === art && auswahl.id === id ? "bg-accent-soft font-semibold" : ""}`}>{text}</button>
  </li>;
  return <details className="rounded-lg border border-line p-3">
    <summary className="cursor-pointer text-[13px] font-semibold">Alle Elemente</summary>
    <div className="mt-2 flex max-h-64 flex-col gap-2 overflow-y-auto">
      <ul aria-label="Räume" className="m-0 list-none p-0">
        {g.raeume.map((r) => knopf("raum", r.id, `${r.name}${r.polygon ? ` · ${qm(flaeche(r.polygon))}` : " · nur Maße"}`))}
      </ul>
      <ul aria-label="Wände" className="m-0 list-none border-t border-line p-0 pt-1">
        {g.waende.map((w) => knopf("wand", w.id, `Wand ${w.id} · ${meterText(mm(wandlaenge(w)))}`))}
      </ul>
      <ul aria-label="Öffnungen" className="m-0 list-none border-t border-line p-0 pt-1">
        {(g.oeffnungen ?? []).map((o) => knopf("oeffnung", o.id, `${OEFFNUNGSARTEN[o.art]} ${o.id} · ${meterText(o.breite)}`))}
      </ul>
    </div>
  </details>;
}

function Pruefung({ bericht, laeuft, fehler, stammdaten, waehlen }: {
  bericht?: Pruefbericht; laeuft: boolean; fehler: string | null; stammdaten?: number | null; waehlen: (id: string) => void;
}) {
  const anzahl = bericht?.befunde.filter((b) => b.stufe === "fehler").length ?? 0;
  return <section aria-label="Prüfung" className="flex flex-col gap-2 rounded-lg border border-line p-3">
    <h3 className="m-0 text-[13px] font-semibold">Prüfung</h3>
    {fehler ? <Hinweis art="fehler">{fehler}</Hinweis> : laeuft || !bericht ? <p className="m-0 text-[12.5px] text-muted">Prüfe …</p> : <>
      <dl aria-label="Wohnfläche im Editor" className="m-0 grid grid-cols-2 gap-x-3 gap-y-1 text-[12.5px] [&_dd]:m-0 [&_dd]:text-right [&_dd]:font-semibold [&_dt]:text-muted">
        <dt>Wohnfläche nach WoFlV</dt><dd>{qm(bericht.berechnung?.wohnflaeche)}</dd>
        {bericht.berechnung?.flaeche_laut_plan != null ? <><dt>Laut Plan</dt><dd>{qm(bericht.berechnung.flaeche_laut_plan)}</dd></> : null}
        <dt>In den Stammdaten</dt><dd>{qm(stammdaten)}</dd>
      </dl>
      {anzahl ? <p className="m-0 text-[12.5px] text-danger">{anzahl === 1 ? "Ein Fehler" : `${anzahl} Fehler`}: so lässt sich nicht speichern.</p>
        : <p className="m-0 text-[12.5px] text-muted">Keine Fehler.</p>}
      {bericht.befunde.length ? <ul className="m-0 flex list-none flex-col gap-1 p-0 text-[12.5px]">
        {bericht.befunde.map((b, i) => <li key={i} className={b.stufe === "fehler" ? "text-danger" : "text-warn"}>
          {b.element_id ? <button type="button" className="text-left underline decoration-dotted" onClick={() => waehlen(b.element_id!)}>{b.meldung}</button> : b.meldung}
        </li>)}
      </ul> : null}
      {bericht.unsicherheiten?.length ? <Befunde bericht={{ ...bericht, befunde: [] }} /> : null}
    </>}
  </section>;
}
