// Geometrie für den Grundriss-Editor: reine Funktionen ohne React.
//
// Koordinaten wie im Format vermetris-grundriss: Meter, x nach rechts, y nach oben.
// Räume sind Polygone nach lichten Maßen, Wände Mittellinien mit Stärke. Alle Ergebnisse
// werden auf Millimeter gerundet, so wie das Backend sie beim Speichern normalisiert.

export type P = [number, number];

export type Wand = {
  id: string; von: P; bis: P; staerke: number;
  art?: "aussen" | "innen" | "wohnungstrenn"; tragend?: "ja" | "nein" | "unbekannt"; material?: string;
};
export type Oeffnungsart = "tuer" | "wohnungstuer" | "balkontuer" | "schiebetuer" | "durchgang" | "fenster";
export type Oeffnung = {
  id: string; wand_id: string; art: Oeffnungsart; abstand: number; breite: number;
  hoehe?: number; bruestung?: number; anschlag?: "links" | "rechts"; oeffnet_zur?: "linken_seite" | "rechten_seite";
};
export type Zone = { polygon: P[]; [schluessel: string]: unknown };
export type Raum = {
  id: string; name: string; nutzung: string; polygon?: P[]; masse?: unknown[];
  hoehenzonen?: Zone[]; aussparungen?: Zone[]; anrechnung?: { faktor: number; grund: string };
  flaeche_laut_plan?: number; [schluessel: string]: unknown;
};
export type Geschoss = { id: string; name: string; waende: Wand[]; oeffnungen?: Oeffnung[]; raeume: Raum[]; [schluessel: string]: unknown };
export type EditorModell = { geschosse: Geschoss[]; [schluessel: string]: unknown };

export const mm = (wert: number) => Math.round(wert * 1000) / 1000;
export const rundenP = (p: P): P => [mm(p[0]), mm(p[1])];
export const gleich = (a: P, b: P, toleranz = 0.0015) => Math.abs(a[0] - b[0]) <= toleranz && Math.abs(a[1] - b[1]) <= toleranz;
export const abstand = (a: P, b: P) => Math.hypot(b[0] - a[0], b[1] - a[1]);
const kreuz = (o: P, a: P, b: P) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);

export function flaecheSigniert(poly: P[]): number {
  let s = 0;
  for (let i = 0; i < poly.length; i++) {
    const [x1, y1] = poly[i];
    const [x2, y2] = poly[(i + 1) % poly.length];
    s += x1 * y2 - x2 * y1;
  }
  return s / 2;
}

export const flaeche = (poly: P[]) => Math.abs(flaecheSigniert(poly));
export const gegenUhrzeigersinn = (poly: P[]): P[] => (flaecheSigniert(poly) >= 0 ? [...poly] : [...poly].reverse());

/** Nächster Punkt auf der Strecke a–b mit Parameter t (0 bis 1). */
export function aufStrecke(p: P, a: P, b: P): { punkt: P; t: number; abstand: number } {
  const dx = b[0] - a[0], dy = b[1] - a[1];
  const l2 = dx * dx + dy * dy;
  const t = l2 === 0 ? 0 : Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2));
  const punkt: P = [a[0] + t * dx, a[1] + t * dy];
  return { punkt, t, abstand: abstand(p, punkt) };
}

/** Nächster Punkt auf dem Rand eines Polygons und die Kante, auf der er liegt. */
export function naechsterRandpunkt(poly: P[], p: P): { kante: number; punkt: P; abstand: number } {
  let beste = { kante: 0, punkt: poly[0], abstand: Infinity };
  for (let i = 0; i < poly.length; i++) {
    const r = aufStrecke(p, poly[i], poly[(i + 1) % poly.length]);
    if (r.abstand < beste.abstand) beste = { kante: i, punkt: r.punkt, abstand: r.abstand };
  }
  return beste;
}

export function imPolygon(p: P, poly: P[]): boolean {
  let innen = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, yi] = poly[i], [xj, yj] = poly[j];
    if ((yi > p[1]) !== (yj > p[1]) && p[0] < xi + ((p[1] - yi) * (xj - xi)) / (yj - yi)) innen = !innen;
  }
  return innen;
}

const randabstand = (p: P, poly: P[]) => naechsterRandpunkt(poly, p).abstand;

/** Punkt im Raum mit möglichst großem Abstand zum Rand, für die Beschriftung. */
export function beschriftungspunkt(poly: P[]): P {
  const a = flaecheSigniert(poly) || 1;
  let cx = 0, cy = 0;
  for (let i = 0; i < poly.length; i++) {
    const [x1, y1] = poly[i], [x2, y2] = poly[(i + 1) % poly.length];
    const f = x1 * y2 - x2 * y1;
    cx += (x1 + x2) * f;
    cy += (y1 + y2) * f;
  }
  const schwerpunkt: P = [cx / (6 * a), cy / (6 * a)];
  if (imPolygon(schwerpunkt, poly) && randabstand(schwerpunkt, poly) > 0.4) return schwerpunkt;
  const xs = poly.map((q) => q[0]), ys = poly.map((q) => q[1]);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  let beste = schwerpunkt, wert = -1;
  for (let i = 1; i < 20; i++) {
    for (let j = 1; j < 20; j++) {
      const q: P = [x0 + ((x1 - x0) * i) / 20, y0 + ((y1 - y0) * j) / 20];
      if (!imPolygon(q, poly)) continue;
      const d = randabstand(q, poly);
      if (d > wert) { beste = q; wert = d; }
    }
  }
  return beste;
}

/** Echter Schnitt zweier Strecken (Berührung an den Enden zählt nicht). */
function schneiden(p1: P, p2: P, q1: P, q2: P): boolean {
  const d1 = kreuz(q1, q2, p1), d2 = kreuz(q1, q2, p2), d3 = kreuz(p1, p2, q1), d4 = kreuz(p1, p2, q2);
  const e = 1e-12;
  return ((d1 > e && d2 < -e) || (d1 < -e && d2 > e)) && ((d3 > e && d4 < -e) || (d3 < -e && d4 > e));
}

/** Keine Selbstüberschneidung und keine doppelten Punkte (wie die Prüfung im Backend). */
export function istEinfach(poly: P[]): boolean {
  const n = poly.length;
  if (n < 3) return false;
  if (new Set(poly.map((q) => `${mm(q[0])}|${mm(q[1])}`)).size !== n) return false;
  for (let i = 0; i < n; i++) {
    for (let j = i + 1; j < n; j++) {
      if (j === i + 1 || (i === 0 && j === n - 1)) continue;
      if (schneiden(poly[i], poly[(i + 1) % n], poly[j], poly[(j + 1) % n])) return false;
    }
  }
  return true;
}

/** Doppelte Punkte und Punkte auf einer Geraden entfernen, runden. */
export function bereinigen(poly: P[]): P[] {
  let punkte = poly.map(rundenP).filter((q, i, alle) => !gleich(q, alle[(i + 1) % alle.length]));
  let geaendert = true;
  while (geaendert && punkte.length > 3) {
    geaendert = false;
    for (let i = 0; i < punkte.length; i++) {
      const a = punkte[(i - 1 + punkte.length) % punkte.length], b = punkte[i], c = punkte[(i + 1) % punkte.length];
      const l = abstand(a, c) || 1;
      if (Math.abs(kreuz(a, b, c)) / l < 0.0005) {
        punkte = punkte.filter((_, k) => k !== i);
        geaendert = true;
        break;
      }
    }
  }
  return punkte;
}

function geradenSchnitt(a1: P, a2: P, b1: P, b2: P): P | null {
  const d1: P = [a2[0] - a1[0], a2[1] - a1[1]], d2: P = [b2[0] - b1[0], b2[1] - b1[1]];
  const nenner = d1[0] * d2[1] - d1[1] * d2[0];
  if (Math.abs(nenner) < 1e-9) return null;
  const t = ((b1[0] - a1[0]) * d2[1] - (b1[1] - a1[1]) * d2[0]) / nenner;
  return [a1[0] + t * d1[0], a1[1] + t * d1[1]];
}

/**
 * Schiebt die schließende Kante (letzter → erster Punkt) eines Polygons gegen den
 * Uhrzeigersinn um `versatz` nach innen; die Nachbarkanten werden verlängert oder gekürzt.
 */
function schliessendeKanteEinruecken(teil: P[], versatz: number): P[] | null {
  if (versatz <= 0) return teil;
  const anfang = teil[0], ende = teil[teil.length - 1];
  const l = abstand(ende, anfang);
  const d: P = [(anfang[0] - ende[0]) / l, (anfang[1] - ende[1]) / l];
  const n: P = [-d[1] * versatz, d[0] * versatz]; // links der Kante = innen
  const g1: P = [ende[0] + n[0], ende[1] + n[1]], g2: P = [anfang[0] + n[0], anfang[1] + n[1]];
  const neuAnfang = geradenSchnitt(g1, g2, anfang, teil[1]);
  const neuEnde = geradenSchnitt(g1, g2, teil[teil.length - 2], ende);
  if (!neuAnfang || !neuEnde) return null;
  return [neuAnfang, ...teil.slice(1, -1), neuEnde];
}

export type Teilung = { teile: [P[], P[]]; trennlinie: [P, P] };

/**
 * Teilt einen Raum entlang der Strecke p–q. Beide Punkte werden auf den Rand des Raums gelegt.
 * Mit `staerke` > 0 entsteht dazwischen Platz für eine Trennwand: Jedes Teil wird um die halbe
 * Stärke kleiner, so wie es lichte Maße verlangen.
 */
export function raumTeilen(polygon: P[], p: P, q: P, staerke = 0): Teilung | string {
  const poly = gegenUhrzeigersinn(polygon);
  const n = poly.length;
  const rp = naechsterRandpunkt(poly, p), rq = naechsterRandpunkt(poly, q);
  if (abstand(rp.punkt, rq.punkt) < 0.1) return "Die Trennlinie ist zu kurz.";
  // Liegen beide Punkte auf derselben Kante, gibt es nichts zu teilen.
  if (rp.kante === rq.kante) return "Beide Punkte liegen auf derselben Wand des Raums. Bitte zwei gegenüberliegende Seiten wählen.";
  const mitte: P = [(rp.punkt[0] + rq.punkt[0]) / 2, (rp.punkt[1] + rq.punkt[1]) / 2];
  if (!imPolygon(mitte, poly)) return "Die Trennlinie verläuft außerhalb des Raums.";
  for (let i = 0; i < n; i++) {
    if (i === rp.kante || i === rq.kante) continue;
    if (schneiden(rp.punkt, rq.punkt, poly[i], poly[(i + 1) % n])) return "Die Trennlinie schneidet den Rand des Raums mehrfach.";
  }
  // Rundgang: von p über die Ecken bis q und von q über die übrigen Ecken zurück zu p
  const strecke = (von: number, bis: number): P[] => {
    const punkte: P[] = [];
    for (let k = (von + 1) % n; ; k = (k + 1) % n) {
      punkte.push(poly[k]);
      if (k === bis) break;
    }
    return punkte;
  };
  const teil = (a: P, ka: number, b: P, kb: number): P[] =>
    bereinigen([a, ...strecke(ka, kb), b].filter((x, i, alle) => i === 0 || !gleich(x, alle[i - 1])));
  const roh1 = teil(rp.punkt, rp.kante, rq.punkt, rq.kante);
  const roh2 = teil(rq.punkt, rq.kante, rp.punkt, rp.kante);
  const ergebnis: P[][] = [];
  for (const roh of [roh1, roh2]) {
    // Die schließende Kante ist die Trennlinie; bereinigen kann die Reihenfolge nicht ändern,
    // aber Endpunkte entfernen, wenn sie auf einer Geraden liegen. Dann neu ansetzen.
    const anfang = roh.findIndex((x) => gleich(x, rp.punkt) || gleich(x, rq.punkt));
    const gedreht = anfang <= 0 ? roh : [...roh.slice(anfang), ...roh.slice(0, anfang)];
    const eingerueckt = schliessendeKanteEinruecken(gedreht, staerke / 2);
    if (!eingerueckt) return "Die Trennwand lässt sich hier nicht einziehen.";
    const sauber = bereinigen(eingerueckt);
    if (sauber.length < 3 || !istEinfach(sauber) || flaeche(sauber) <= 0.5) return "Ein Teil wäre zu klein oder ungültig.";
    ergebnis.push(sauber);
  }
  return { teile: [ergebnis[0], ergebnis[1]], trennlinie: [rundenP(rp.punkt), rundenP(rq.punkt)] };
}

export type Zusammenfassung = { polygon: P[]; streifen: { a: P; richtung: P; normal: P; von: number; bis: number; tiefe: number } };

/**
 * Fasst zwei benachbarte Räume zusammen. Sie liegen sich an je einer Kante gegenüber, getrennt
 * höchstens durch eine Wand (bis 60 cm). Der Streifen dazwischen wird Teil des neuen Raums, so
 * wie die Fläche unter einer entfernten Wand zum Raum gehört.
 */
export function raeumeZusammenfassen(polyA: P[], polyB: P[]): Zusammenfassung | string {
  const A = gegenUhrzeigersinn(polyA), B = gegenUhrzeigersinn(polyB);
  let beste: { i: number; j: number; s: number; e: number; d: number } | null = null;
  for (let i = 0; i < A.length; i++) {
    const a1 = A[i], a2 = A[(i + 1) % A.length];
    const la = abstand(a1, a2);
    if (la < 0.05) continue;
    const u: P = [(a2[0] - a1[0]) / la, (a2[1] - a1[1]) / la];
    for (let j = 0; j < B.length; j++) {
      const b1 = B[j], b2 = B[(j + 1) % B.length];
      const lb = abstand(b1, b2);
      if (lb < 0.05) continue;
      const v: P = [(b2[0] - b1[0]) / lb, (b2[1] - b1[1]) / lb];
      if (u[0] * v[0] + u[1] * v[1] > -0.999) continue; // gegenläufig parallel
      // Abstand der Kante b rechts von a (außerhalb von A)
      const d = -((b1[0] - a1[0]) * -u[1] + (b1[1] - a1[1]) * u[0]);
      const d2 = -((b2[0] - a1[0]) * -u[1] + (b2[1] - a1[1]) * u[0]);
      if (d < -0.002 || d > 0.6 || Math.abs(d - d2) > 0.002) continue;
      const t1 = (b1[0] - a1[0]) * u[0] + (b1[1] - a1[1]) * u[1];
      const t2 = (b2[0] - a1[0]) * u[0] + (b2[1] - a1[1]) * u[1];
      const s = Math.max(0, Math.min(t1, t2)), e = Math.min(la, Math.max(t1, t2));
      if (e - s < 0.05) continue;
      if (!beste || e - s > beste.e - beste.s + 1e-6 || (Math.abs(e - s - (beste.e - beste.s)) < 1e-6 && d < beste.d)) beste = { i, j, s, e, d };
    }
  }
  if (!beste) return "Die Räume liegen nicht nebeneinander (höchstens eine Wand bis 60 cm dazwischen).";
  const { i, j, s, e, d } = beste;
  const a1 = A[i], a2 = A[(i + 1) % A.length], b1 = B[j];
  const la = abstand(a1, a2);
  const u: P = [(a2[0] - a1[0]) / la, (a2[1] - a1[1]) / la];
  const auf = (basis: P, t: number): P => [basis[0] + u[0] * t, basis[1] + u[1] * t];
  const tb1 = (b1[0] - a1[0]) * u[0] + (b1[1] - a1[1]) * u[1];
  // Punkte auf der Kante von B: b1 liegt bei tb1, die Kante läuft gegen u
  const aufB = (t: number): P => [b1[0] - u[0] * (tb1 - t), b1[1] - u[1] * (tb1 - t)];
  const As = auf(a1, s), Ae = auf(a1, e), Bs = aufB(s), Be = aufB(e);
  const rundA: P[] = [];
  for (let k = 1; k <= A.length; k++) rundA.push(A[(i + k) % A.length]); // A[i+1] … A[i]
  const rundB: P[] = [];
  for (let k = 1; k <= B.length; k++) rundB.push(B[(j + k) % B.length]); // B[j+1] … B[j]
  const roh = [Ae, ...rundA, As, Bs, ...rundB, Be].filter((x, k, alle) => !gleich(x, alle[(k + 1) % alle.length]));
  const polygon = bereinigen(roh);
  if (!istEinfach(polygon)) return "Die zusammengefassten Räume ergäben keinen einfachen Umriss.";
  const normal: P = [u[1], -u[0]]; // rechts von a, also in Richtung B
  return { polygon, streifen: { a: a1, richtung: u, normal, von: s, bis: e, tiefe: d } };
}

/** Wände, die im Streifen zwischen zwei zusammengefassten Räumen liegen. */
export function waendeImStreifen(waende: Wand[], z: Zusammenfassung["streifen"]): { ganz: string[]; teilweise: string[] } {
  const ganz: string[] = [], teilweise: string[] = [];
  const lokal = (p: P): [number, number] => {
    const dx = p[0] - z.a[0], dy = p[1] - z.a[1];
    return [dx * z.richtung[0] + dy * z.richtung[1], dx * z.normal[0] + dy * z.normal[1]];
  };
  for (const w of waende) {
    const [t1, n1] = lokal(w.von), [t2, n2] = lokal(w.bis);
    const quer = -0.01 <= Math.min(n1, n2) && Math.max(n1, n2) <= z.tiefe + 0.01 && Math.abs(n1 - n2) < 0.01;
    if (!quer) continue;
    const von = Math.min(t1, t2), bis = Math.max(t1, t2);
    if (bis <= z.von + 0.01 || von >= z.bis - 0.01) continue;
    // Wände reichen oft bis zur Mittellinie der Nachbarwand: etwas Spiel an den Enden
    if (von >= z.von - 0.35 && bis <= z.bis + 0.35) ganz.push(w.id);
    else teilweise.push(w.id);
  }
  return { ganz, teilweise };
}

// --- Wände und Öffnungen -------------------------------------------------------

export const istDunkel = (w: Wand) => w.tragend === "ja" || w.art === "aussen" || w.art === "wohnungstrenn";

const trifft = (p: P, andere: Wand[], ohne: Wand) =>
  andere.some((o) => o !== ohne && aufStrecke(p, o.von, o.bis).abstand <= o.staerke / 2 + 0.02);

/** Rechteck um die Mittellinie; an den Enden wahlweise um die halbe Stärke verlängert. */
export function wandpolygon(w: Wand, verlaengern: [boolean, boolean] = [true, true]): P[] {
  const [x1, y1] = w.von, [x2, y2] = w.bis;
  const l = abstand(w.von, w.bis) || 1;
  const ux = (x2 - x1) / l, uy = (y2 - y1) / l, nx = -uy, ny = ux, h = w.staerke / 2;
  const va = verlaengern[0] ? h : 0, ve = verlaengern[1] ? h : 0;
  const a: P = [x1 - ux * va, y1 - uy * va], b: P = [x2 + ux * ve, y2 + uy * ve];
  return [[a[0] + nx * h, a[1] + ny * h], [b[0] + nx * h, b[1] + ny * h], [b[0] - nx * h, b[1] - ny * h], [a[0] - nx * h, a[1] - ny * h]];
}

/** Wie in der Zeichnung des Backends: helle Wände nur an anderen hellen Wänden verlängern. */
export function wandEnden(w: Wand, waende: Wand[]): [boolean, boolean] {
  if (istDunkel(w)) return [true, true];
  const hell = waende.filter((o) => !istDunkel(o)), dunkel = waende.filter(istDunkel);
  return [w.von, w.bis].map((p) => trifft(p, hell, w) && !trifft(p, dunkel, w)) as [boolean, boolean];
}

export const wandlaenge = (w: Wand) => abstand(w.von, w.bis);

/** Punkt auf der Mittellinie in `t` Metern vom Wandanfang. */
export function aufWand(w: Wand, t: number): P {
  const l = wandlaenge(w) || 1;
  return [w.von[0] + ((w.bis[0] - w.von[0]) * t) / l, w.von[1] + ((w.bis[1] - w.von[1]) * t) / l];
}

export const STANDARDBREITE: Record<Oeffnungsart, number> = {
  tuer: 0.885, wohnungstuer: 1.01, balkontuer: 1.0, schiebetuer: 1.01, durchgang: 0.885, fenster: 1.2,
};

/** Abstand vom Wandanfang so, dass die Öffnung um `mitte` liegt und in die Wand passt. */
export function oeffnungsabstand(w: Wand, mitte: number, breite: number): number {
  return mm(Math.max(0, Math.min(wandlaenge(w) - breite, mitte - breite / 2)));
}

/** Freie, sprechende ID mit Präfix, eindeutig im ganzen Modell. */
export function freieId(modell: EditorModell, praefix: string, start = 1): string {
  const vergeben = alleIds(modell);
  for (let n = start; ; n++) {
    const id = `${praefix}-${n}`;
    if (!vergeben.has(id)) return id;
  }
}

export function alleIds(modell: EditorModell): Set<string> {
  const ids = new Set<string>();
  for (const g of modell.geschosse) {
    ids.add(g.id);
    for (const w of g.waende) ids.add(w.id);
    for (const o of g.oeffnungen ?? []) ids.add(o.id);
    for (const r of g.raeume) ids.add(r.id);
  }
  return ids;
}

export const OEFFNUNG_PRAEFIX: Record<Oeffnungsart, string> = {
  tuer: "t", wohnungstuer: "wt", balkontuer: "bt", schiebetuer: "st", durchgang: "d", fenster: "f",
};
