// Einnahmen, Ausgaben, Zins und Tilgung in einem Diagramm, der Überschuss als Linie.
// Nur Vergangenheit. Nicht erfasste Raten kommen aus dem Darlehensplan und sind schraffiert.
import { useId, useState } from "react";
import { Link } from "react-router-dom";
import { Bar, Cell, CartesianGrid, ComposedChart, Legend, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Auswahl, Button, FehlerAnzeige, Hinweis, Laden, Panel, Tabelle, formatEUR } from "../../design";
import type { Spalte } from "../../design";
import { diagrammAchse as achse, diagrammTooltip as tooltipStil } from "../../design/diagramme";
import { useCashflow } from "../../api/analytics";
import type { Cashflow, CashflowWerte } from "../../api/analytics";

export type Umfang = { ebene: "portfolio" } | { ebene: "objekt"; id: number } | { ebene: "einheit"; id: number };

const MONATE = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"];
const kompakt = new Intl.NumberFormat("de-DE", { maximumFractionDigits: 0 });
const GRUPPEN = [
  { schluessel: "laufend", name: "Laufende Kosten", farbe: "var(--vm-reihe-2)" },
  { schluessel: "hausgeld", name: "Hausgeld und Verwaltung", farbe: "var(--vm-reihe-5)" },
  { schluessel: "instandhaltung", name: "Instandhaltung", farbe: "var(--vm-reihe-4)" },
  { schluessel: "finanzierung", name: "Finanzierungskosten", farbe: "var(--vm-reihe-3)" },
  { schluessel: "sonstiges", name: "Sonstiges", farbe: "var(--vm-muted)" },
] as const;

type Zeile = {
  periode: string; name: string; einnahmen: number; zins: number; tilgung: number; rate: number; ersatz: number;
  ueberschuss: number; ausPlan: boolean; fehlt: boolean; zinsUnklar: boolean; erfasst: boolean; gruppen: Record<string, number>;
};

const cent = (n: number) => Math.round(n * 100) / 100;
const summe = (z: Zeile[], f: (z: Zeile) => number) => cent(z.reduce((s, x) => s + f(x), 0));

function werte(p: CashflowWerte): Omit<Zeile, "periode" | "name"> {
  const gruppen = p.ausgaben_je_gruppe;
  const ausgaben = Object.values(gruppen).reduce((s, b) => s + b, 0);
  const einnahmen = p.einnahmen ?? 0, zins = p.zins ?? 0, tilgung = p.tilgung ?? 0;
  // Ohne Aufteilung ist nur die Summe aus Zins und Tilgung bekannt.
  const rate = (p.kapitaldienst_gesamt ?? 0) - zins - tilgung;
  const ersatz = p.tilgungsersatz ?? 0; // Beiträge abzüglich Erstattungen und Auszahlungen
  return { einnahmen, zins, tilgung, rate, ersatz, gruppen, ausPlan: p.planersatz,
    zinsUnklar: p.ausgaben == null && (p.einnahmen != null || p.kapitaldienst_gesamt != null),
    erfasst: einnahmen !== 0 || ausgaben !== 0 || ersatz !== 0 || (rate + zins + tilgung !== 0 && !p.planersatz),
    fehlt: p.netto == null && (p.einnahmen != null || p.kapitaldienst_gesamt != null || ausgaben > 0),
    ueberschuss: cent(einnahmen - ausgaben - zins - tilgung - rate - ersatz) };
}

function zeilenBilden(daten: Cashflow, jahre: boolean): Zeile[] {
  const monate = daten.punkte.filter((p) => p.art === "ist").map((p): Zeile => ({
    periode: p.periode, name: `${MONATE[Number(p.periode.slice(5, 7)) - 1]} ${p.periode.slice(2, 4)}`, ...werte(p) }));
  if (!jahre) return monate;
  const je = new Map<string, Zeile[]>();
  for (const m of monate.slice(Math.max(0, monate.findIndex((x) => x.erfasst)))) je.set(m.periode.slice(0, 4), [...(je.get(m.periode.slice(0, 4)) ?? []), m]);
  return [...je].map(([jahr, ms]) => ({
    periode: jahr, name: jahr, einnahmen: summe(ms, (m) => m.einnahmen), zins: summe(ms, (m) => m.zins),
    tilgung: summe(ms, (m) => m.tilgung), rate: summe(ms, (m) => m.rate), ersatz: summe(ms, (m) => m.ersatz), ueberschuss: summe(ms, (m) => m.ueberschuss),
    ausPlan: ms.some((m) => m.ausPlan), fehlt: ms.some((m) => m.fehlt), zinsUnklar: ms.some((m) => m.zinsUnklar), erfasst: ms.some((m) => m.erfasst),
    gruppen: Object.fromEntries(GRUPPEN.map((g) => [g.schluessel, summe(ms, (m) => m.gruppen[g.schluessel] ?? 0)])),
  }));
}

export default function Ueberschuss({ umfang, titel = "Einnahmen, Ausgaben und Überschuss" }: { umfang: Umfang; titel?: string }) {
  const jetzt = new Date();
  const jahr = jetzt.getFullYear();
  const [zeitraum, setZeitraum] = useState("12");
  const [tabelle, setTabelle] = useState(false);
  const von = zeitraum === "12" ? new Date(jahr, jetzt.getMonth() - 11, 1) : zeitraum === "jahre" ? new Date(jahr - 4, 0, 1) : new Date(Number(zeitraum), 0, 1);
  const q = useCashflow({
    von: `${von.getFullYear()}-${String(von.getMonth() + 1).padStart(2, "0")}-01`, ebene: umfang.ebene, prognose_jahre: 0,
    inflation: 0, kostensteigerung: 0, planersatz: true,
    ...(umfang.ebene === "objekt" ? { immobilie_id: umfang.id } : umfang.ebene === "einheit" ? { einheit_id: umfang.id } : {}),
  }, true);
  const aktionen = <span className="flex items-center gap-2">
    <Auswahl aria-label="Zeitraum" value={zeitraum} onChange={(e) => setZeitraum(e.target.value)} className="h-8 w-44 text-[13px]">
      <option value="12">Letzte 12 Monate</option>
      {[0, 1, 2, 3, 4].map((n) => <option key={n} value={jahr - n}>{jahr - n}</option>)}
      <option value="jahre">Jahre im Vergleich</option>
    </Auswahl>
    <Button groesse="klein" variante="leise" aria-pressed={tabelle} onClick={() => setTabelle(!tabelle)}>{tabelle ? "Diagramm" : "Tabelle"}</Button>
  </span>;
  return <Panel titel={titel} aktionen={aktionen}>
    <div className="flex flex-col gap-3 px-4 pb-4">
      {q.isPending ? <Laden /> : q.isError ? <FehlerAnzeige fehler={q.error} erneut={() => q.refetch()} />
        : <Inhalt daten={q.data} zeitraum={zeitraum} tabelle={tabelle} umfang={umfang} />}
    </div>
  </Panel>;
}

function Inhalt({ daten, zeitraum, tabelle, umfang }: { daten: Cashflow; zeitraum: string; tabelle: boolean; umfang: Umfang }) {
  const alle = zeilenBilden(daten, zeitraum === "jahre");
  const einJahr = zeitraum !== "12" && zeitraum !== "jahre";
  // Erst ab der ersten erfassten Zahlung: Vorher stünden Raten laut Plan ohne die Miete, die nur nicht erfasst ist.
  const gewaehlt = einJahr ? alle.filter((z) => z.periode.startsWith(zeitraum)) : alle;
  const erste = gewaehlt.findIndex((z) => z.erfasst);
  const zeilen = erste < 0 ? [] : gewaehlt.slice(erste);
  if (zeilen.length === 0) return <p className="m-0 text-sm text-muted">Im Zeitraum sind keine Zahlungen erfasst.</p>;
  const kapitaldienst = summe(zeilen, (z) => z.zins + z.tilgung + z.rate);
  const ausgaben = summe(zeilen, (z) => Object.values(z.gruppen).reduce((s, b) => s + b, 0));
  const ersatz = summe(zeilen, (z) => z.ersatz);
  const unklar = zeilen.filter((z) => z.zinsUnklar);
  return <>
    <dl className="m-0 grid grid-cols-[repeat(auto-fit,minmax(130px,1fr))] gap-3 text-sm [&_dd]:m-0 [&_dd]:font-mono [&_dt]:text-[12.5px] [&_dt]:text-muted">
      <div><dt>Einnahmen</dt><dd>{formatEUR(summe(zeilen, (z) => z.einnahmen))}</dd></div>
      <div><dt>Ausgaben</dt><dd>{formatEUR(ausgaben)}</dd></div>
      <div><dt>Zins und Tilgung</dt><dd>{formatEUR(kapitaldienst)}</dd></div>
      {ersatz ? <div><dt>Tilgungsersatz</dt><dd>{formatEUR(ersatz)}</dd></div> : null}
      <div><dt>Überschuss</dt><dd className="font-semibold">{formatEUR(summe(zeilen, (z) => z.ueberschuss))}</dd></div>
    </dl>
    {tabelle ? <Werte zeilen={zeilen} /> : <Diagramm zeilen={zeilen} />}
    {daten.darlehen_ohne_rate.map((d) => <Hinweis key={d.darlehen_id} art="warnung">
      {d.bezeichnung}: {d.monate.length} {d.monate.length === 1 ? "Rate ist" : "Raten sind"} weder erfasst noch aus einem Plan bekannt und fehlen im Überschuss. <Link to={`/finanzierung?darlehen=${d.darlehen_id}`}>Darlehen ergänzen</Link>
    </Hinweis>)}
    {unklar.length > 0 && <Hinweis art="warnung">
      {unklar.map((z) => z.name).join(", ")}: Eine Ausgabe „Schuldzinsen“ lässt sich keiner Rate zuordnen und zählt hier nicht mit, damit Zinsen nicht doppelt erscheinen. <Link to="/finanzierung">Raten prüfen</Link>
    </Hinweis>}
    <p className="m-0 text-[12.5px] text-muted">
      {zeilen.some((z) => z.ausPlan) && "Schraffiert: Raten ganz oder teilweise laut Darlehensplan, weil die Zahlung nicht erfasst ist. "}
      Erfasste Zahlungen nach Zahlungsdatum, ohne Kautionen und Steuern.
      {umfang.ebene === "einheit" && " Kosten, Darlehen und Verträge für mehrere Einheiten stehen beim Objekt."}
    </p>
  </>;
}

function Diagramm({ zeilen }: { zeilen: Zeile[] }) {
  const muster = "raten-" + useId().replace(/[^a-zA-Z0-9_-]/g, "");
  const punkte = zeilen.map((z) => ({ ...z, ...Object.fromEntries(GRUPPEN.map((g) => [g.schluessel, -(z.gruppen[g.schluessel] ?? 0)])),
    kapitaldienst: -cent(z.zins + z.tilgung + z.rate), ersatz: -z.ersatz }));
  const genutzt = GRUPPEN.filter((g) => zeilen.some((z) => z.gruppen[g.schluessel]));
  const mitRaten = punkte.some((p) => p.kapitaldienst !== 0);
  const rand = { stroke: "var(--vm-surface)", strokeWidth: 1, maxBarSize: 34, isAnimationActive: false, stackId: "fluss" } as const;
  return <figure className="m-0" aria-label="Einnahmen, Ausgaben und Überschuss je Periode">
    <div className="h-80 w-full">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={punkte} stackOffset="sign" margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
          <defs><pattern id={muster} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="6" height="6" fill="var(--vm-reihe-7)" /><path d="M 0 0 V 6" stroke="var(--vm-surface)" strokeWidth="2.5" />
          </pattern></defs>
          <CartesianGrid vertical={false} stroke="var(--vm-line)" />
          <XAxis dataKey="name" tick={achse} axisLine={false} tickLine={false} />
          <YAxis tickFormatter={(v: number) => `${kompakt.format(v)} €`} tick={achse} axisLine={false} tickLine={false} width={82} />
          <ReferenceLine y={0} stroke="var(--vm-muted)" />
          <Tooltip {...tooltipStil} cursor={{ fill: "var(--vm-sel)" }} filterNull
            formatter={(v, n) => n === "Überschuss" ? formatEUR(Number(v)) : Number(v) === 0 ? null : formatEUR(Math.abs(Number(v)))} />
          <Legend wrapperStyle={{ fontSize: 13 }} formatter={(wert) => <span className="text-ink">{wert}</span>} />
          <Bar {...rand} dataKey="einnahmen" name="Einnahmen" fill="var(--vm-reihe-1)" />
          {genutzt.map((g) => <Bar key={g.schluessel} {...rand} dataKey={g.schluessel} name={g.name} fill={g.farbe} />)}
          {mitRaten && <Bar {...rand} dataKey="kapitaldienst" name="Zins und Tilgung" fill="var(--vm-reihe-7)">
            {zeilen.map((z) => <Cell key={z.periode} fill={z.ausPlan ? `url(#${muster})` : "var(--vm-reihe-7)"} />)}
          </Bar>}
          {punkte.some((p) => p.ersatz) && <Bar {...rand} dataKey="ersatz" name="Tilgungsersatz" fill="var(--vm-reihe-6)" />}
          <Line dataKey="ueberschuss" name="Überschuss" type="linear" stroke="var(--vm-ink)" strokeWidth={2} dot={{ r: 3, fill: "var(--vm-ink)", strokeWidth: 0 }} isAnimationActive={false} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  </figure>;
}

function Werte({ zeilen }: { zeilen: Zeile[] }) {
  const genutzt = GRUPPEN.filter((g) => zeilen.some((z) => z.gruppen[g.schluessel]));
  const sp = (kopf: string, wert: (z: Zeile) => number): Spalte<Zeile> => ({ kopf, breite: "minmax(110px, 1fr)", rechts: true, zelle: (z) => formatEUR(wert(z)) });
  const spalten: Spalte<Zeile>[] = [
    { kopf: "Zeitraum", breite: "minmax(90px, 1fr)", zelle: (z) => z.name + (z.fehlt ? " (unvollständig)" : "") },
    sp("Einnahmen", (z) => z.einnahmen), ...genutzt.map((g) => sp(g.name, (z) => z.gruppen[g.schluessel] ?? 0)),
    sp("Zins", (z) => z.zins), sp("Tilgung", (z) => z.tilgung),
    ...(zeilen.some((z) => z.rate) ? [sp("Rate ohne Aufteilung", (z) => z.rate)] : []),
    ...(zeilen.some((z) => z.ersatz) ? [sp("Tilgungsersatz", (z) => z.ersatz)] : []), sp("Überschuss", (z) => z.ueberschuss),
  ];
  return <Tabelle spalten={spalten} zeilen={zeilen} schluessel={(z) => z.periode} mindestbreite={spalten.length * 115} />;
}
