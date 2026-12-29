import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { formatEUR } from "../../design";
import { diagrammAchse as achse } from "../../design/diagramme";
import type { SzenarioEreignis, SzenarioErgebnis } from "../../api/szenarien";
import { SZENARIEN } from "../../lib/szenarien";

const HOEHE = 300;
const RAND = { top: 34, right: 96, bottom: 0, left: 8 };
const ACHSE_UNTEN = 30;
const kompakt = new Intl.NumberFormat("de-DE", { maximumFractionDigits: 1 });
const tausend = (wert: number) => (Math.abs(wert) >= 1000 ? `${kompakt.format(wert / 1000)} T€` : `${kompakt.format(wert)} €`);
const ganz = (wert: number) => formatEUR(wert).replace(/,\d\d(?=\s)/, "");

type Reihe = { feld: string; name: string; farbe: string };
type Punkt = { jahr: number } & Record<string, number | null>;

/** Glatte Achsenwerte, die die Null einschließen. */
function skala(werte: number[]): number[] {
  const min = Math.min(0, ...werte), max = Math.max(0, ...werte);
  const spanne = max - min || 1000;
  const zehner = 10 ** Math.floor(Math.log10(spanne / 4));
  const schritt = [1, 2, 2.5, 5, 10].map((f) => f * zehner).find((s) => spanne / s <= 5) ?? 10 * zehner;
  const von = Math.floor(min / schritt), bis = Math.ceil(max / schritt);
  return Array.from({ length: Math.max(bis - von, 1) + 1 }, (_, i) => (von + i) * schritt);
}

/** Senkrechter Versatz der Beschriftungen am Linienende, damit sie sich nicht überdecken. */
function versaetze(reihen: Reihe[], letzter: Punkt, ticks: number[]): Record<string, number> {
  const pixel = (HOEHE - RAND.top - ACHSE_UNTEN) / (ticks[ticks.length - 1] - ticks[0]);
  const lage = reihen.flatMap((r) => {
    const wert = letzter[r.feld];
    return wert === null ? [] : [{ feld: r.feld, y: -wert * pixel }];
  }).sort((a, b) => a.y - b.y);
  const ergebnis: Record<string, number> = {};
  let vorher = -Infinity;
  for (const l of lage) {
    const y = Math.max(l.y, vorher + 16);
    ergebnis[l.feld] = y - l.y;
    vorher = y;
  }
  return ergebnis;
}

function Ende({ cx, cy, index, letzter, name, farbe, versatz }: {
  cx?: number; cy?: number; index?: number; letzter: number; name: string; farbe: string; versatz: number;
}) {
  if (index !== letzter || cx == null || cy == null) return <g />;
  return <g>
    <circle cx={cx} cy={cy} r={4} fill={farbe} stroke="var(--vm-surface)" strokeWidth={2} />
    <text x={cx + 10} y={cy + versatz} dy="0.35em" fill="var(--vm-ink)" fontSize={13} fontWeight={600}>{name}</text>
  </g>;
}

function Verlauf({ titel, punkte, reihen, markierungen = [], ereignisse = [] }: {
  titel: string; punkte: Punkt[]; reihen: Reihe[]; markierungen?: { jahr: number; text: string }[]; ereignisse?: SzenarioEreignis[];
}) {
  const ticks = skala(punkte.flatMap((p) => reihen.flatMap((r) => p[r.feld] ?? [])));
  const letzter = punkte[punkte.length - 1];
  const versatz = versaetze(reihen, letzter, ticks);
  return <figure className="m-0" aria-label={titel}>
    <div className="w-full overflow-x-auto"><div style={{ height: HOEHE, minWidth: 520 }}>
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={punkte} margin={RAND}>
          <CartesianGrid vertical={false} stroke="var(--vm-diagramm-raster)" strokeOpacity={0.6} />
          <XAxis dataKey="jahr" height={ACHSE_UNTEN} tick={achse} axisLine={{ stroke: "var(--vm-diagramm-raster)" }} tickLine={false} />
          <YAxis domain={[ticks[0], ticks[ticks.length - 1]]} ticks={ticks} tickFormatter={tausend} tick={achse} axisLine={false} tickLine={false} width={72} />
          {ticks[0] < 0 && <ReferenceLine y={0} stroke="var(--vm-ink)" />}
          {markierungen.map((m, i) => <ReferenceLine key={m.jahr} x={m.jahr} stroke="var(--vm-muted)" strokeDasharray="4 4"
            label={{ value: m.text, position: "top", dy: i % 2 ? -15 : 0, fill: "var(--vm-muted)", fontSize: 11.5 }} />)}
          <Tooltip cursor={{ stroke: "var(--vm-muted)" }} content={({ active, payload, label }) => {
            if (!active || !payload?.length) return null;
            const jahr = Number(label);
            return <div className="max-w-80 rounded-lg border border-line bg-surface px-3 py-2 text-[13px] text-ink">
              <div className="font-semibold">{jahr}</div>
              {payload.map((p) => <div key={String(p.dataKey)} className="flex items-center justify-between gap-4">
                <span className="flex items-center gap-1.5"><span className="inline-block h-2.5 w-2.5 rounded-sm" style={{ background: p.color }} />{p.name}</span>
                <span className="tabular-nums">{ganz(Number(p.value))}</span>
              </div>)}
              {ereignisse.filter((e) => Number(e.monat.slice(0, 4)) === jahr).slice(0, 4).map((e) => <div key={`${e.monat}${e.titel}${e.text}`} className="mt-1 text-muted">{e.titel}: {e.text}</div>)}
            </div>;
          }} />
          {reihen.map((r) => <Line key={r.feld} dataKey={r.feld} name={r.name} stroke={r.farbe} strokeWidth={2} isAnimationActive={false} activeDot={{ r: 5 }}
            dot={(p: { cx?: number; cy?: number; index?: number }) => <Ende key={`${r.feld}-${p.index}`} cx={p.cx} cy={p.cy} index={p.index}
              letzter={punkte.length - 1} name={r.name} farbe={r.farbe} versatz={versatz[r.feld] ?? 0} />} />)}
        </LineChart>
      </ResponsiveContainer>
    </div></div>
  </figure>;
}

const KURZ: Record<SzenarioEreignis["art"], string> = { darlehen: "Darlehen", vermietung: "Vermietung", miete: "Miete", massnahme: "Maßnahme" };

/** Ein Strich je Jahr mit Ereignissen; vereinbarte Mietstufen stehen nur in der Liste. */
function markieren(ereignisse: SzenarioEreignis[], jahre: number[]): { jahr: number; text: string }[] {
  const wichtig = ereignisse.filter((e) => e.art !== "miete");
  const betroffen = jahre.filter((j) => wichtig.some((e) => Number(e.monat.slice(0, 4)) === j));
  if (betroffen.length > 10) return [];
  return betroffen.map((jahr) => {
    const arten = [...new Set(wichtig.filter((e) => Number(e.monat.slice(0, 4)) === jahr).map((e) => KURZ[e.art]))];
    return { jahr, text: arten.length > 1 ? "Mehreres" : arten[0] };
  });
}

export function UeberschussVerlauf({ szenarien, ereignisse }: { szenarien: SzenarioErgebnis[]; ereignisse: SzenarioEreignis[] }) {
  const punkte = szenarien[0].jahre.map((z, i): Punkt => ({
    jahr: z.jahr, ...Object.fromEntries(szenarien.map((s) => [s.schluessel, s.jahre[i].ueberschuss])),
  }));
  return <Verlauf titel="Überschuss je Jahr nach Zins und Tilgung" punkte={punkte} ereignisse={ereignisse}
    reihen={SZENARIEN.map((s) => ({ feld: s.schluessel, name: s.name, farbe: s.farbe }))}
    markierungen={markieren(ereignisse, punkte.map((p) => p.jahr))} />;
}

export function WertUndRestschuld({ szenario }: { szenario: SzenarioErgebnis }) {
  const mitWert = szenario.jahre.some((z) => z.wert !== null);
  const reihen = [{ feld: "restschuld", name: "Restschuld", farbe: "var(--vm-muted)" }];
  if (mitWert) reihen.unshift({ feld: "wert", name: "Wert", farbe: "var(--vm-reihe-7)" });
  return <Verlauf titel="Wert und Restschuld am Jahresende" reihen={reihen}
    punkte={szenario.jahre.map((z): Punkt => ({ jahr: z.jahr, wert: z.wert, restschuld: z.restschuld }))} />;
}
