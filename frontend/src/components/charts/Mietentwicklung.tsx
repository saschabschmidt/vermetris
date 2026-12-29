import { useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Auswahl, Button, Eingabe, Feld, FehlerAnzeige, Hinweis, Laden, Panel, Tabelle, formatEUR } from "../../design";
import { diagrammAchse as achse, diagrammTooltip as tooltipStil } from "../../design/diagramme";
import type { Spalte } from "../../design";
import { useMietentwicklung } from "../../api/analytics";
import type { Mietentwicklung } from "../../api/analytics";

type Einheit = Mietentwicklung["einheiten"][number];
type Punkt = Einheit["punkte"][number];
type Modus = "eur_je_qm" | "kaltmiete";
type Ansicht = "einheiten" | "portfolio" | "inflation";
const FARBEN = Array.from({ length: 8 }, (_, i) => `var(--vm-reihe-${i + 1})`);
const MUSTER = ["", "7 3", "3 3", "10 3", "2 4", "8 3 2 3", "12 4", "5 2 2 2"];
const ZAHL = new Intl.NumberFormat("de-DE", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const MONAT = new Intl.DateTimeFormat("de-DE", { month: "short", year: "numeric", timeZone: "UTC" });
const monatText = (m: string) => MONAT.format(new Date(m));
const monatWert = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
const monatsindex = (m: string) => Number(m.slice(0, 4)) * 12 + Number(m.slice(5, 7));
const NAME = { neuvertrag: "Neuvertrag", mieterwechsel: "Mieterwechsel", staffel: "Staffelsprung", indexanpassung: "Indexanpassung",
  aenderung: "Mietänderung (ohne Indexanpassung)" };
function ereignisText(p: Punkt | undefined) {
  if (!p?.ereignis) return "";
  return NAME[p.ereignis] + (p.aenderung_prozent == null ? "" : ` ${p.aenderung_prozent >= 0 ? "+" : ""}${ZAHL.format(p.aenderung_prozent)} %`);
}
const betrag = (v: number | null | undefined, modus: Modus) => v == null ? "—" : modus === "kaltmiete" ? formatEUR(v) : `${formatEUR(v)}/m²`;
const indexText = (v: number | null | undefined) => v == null ? "—" : ZAHL.format(v);
// Lesbare Beschriftung ohne interne Nummern; der Objektname unterscheidet gleich benannte Einheiten.
const name = (e: Einheit) => `${e.bezeichnung} · ${e.immobilie}`;
type ChartZeile = { monat: string; ereignisse: Record<string, string>; [key: string]: string | number | null | Record<string, string> };

function EreignisPunkt({ cx, cy, payload, schluessel, farbe }: {
  cx?: number; cy?: number; payload?: ChartZeile; schluessel: string; farbe: string;
}) {
  const text = payload?.ereignisse[schluessel];
  if (cx == null || cy == null || !Number.isFinite(cx) || !Number.isFinite(cy) || !text) return <g />;
  return <circle cx={cx} cy={cy} r={5} fill="var(--vm-surface)" stroke={farbe} strokeWidth={2}
    data-ereignis={text} aria-label={text}><title>{text}</title></circle>;
}

export default function MietentwicklungPanel({ immobilieId }: { immobilieId: number | null }) {
  const [von, setVon] = useState(() => {
    const jetzt = new Date();
    return monatWert(new Date(jetzt.getFullYear(), jetzt.getMonth() - 59, 1));
  });
  const [bis, setBis] = useState(() => monatWert(new Date()));
  const fehler = !/^\d{4}-(0[1-9]|1[0-2])$/.test(von) || !/^\d{4}-(0[1-9]|1[0-2])$/.test(bis) || von.startsWith("0000") || bis.startsWith("0000")
    ? "Bitte beide Monate auswählen." : monatsindex(bis) < monatsindex(von) ? "Der Beginn liegt nach dem Ende."
    : monatsindex(bis) - monatsindex(von) >= 240 ? "Höchstens 240 Monate auswählen." : null;
  const q = useMietentwicklung(von, bis, immobilieId, !fehler);
  return <Panel titel="Mietentwicklung">
    <div className="flex flex-col gap-3 px-4 pb-4">
      <div className="flex flex-wrap items-end gap-3" role="group" aria-label="Zeitraum Mietentwicklung">
        <Feld label="Mietentwicklung von"><Eingabe type="month" value={von} onChange={(e) => setVon(e.target.value)} /></Feld>
        <Feld label="Mietentwicklung bis"><Eingabe type="month" value={bis} onChange={(e) => setBis(e.target.value)} /></Feld>
      </div>
      {fehler ? <Hinweis art="fehler">{fehler}</Hinweis> : q.isPending ? <Laden /> : q.isError ? <FehlerAnzeige fehler={q.error} erneut={() => q.refetch()} /> :
        <MietentwicklungAnsichten daten={q.data} />}
    </div>
  </Panel>;
}

function MietentwicklungAnsichten({ daten }: { daten: Mietentwicklung }) {
  const [ansicht, setAnsicht] = useState<Ansicht>("einheiten");
  const [modus, setModus] = useState<Modus>("eur_je_qm");
  const [tabelle, setTabelle] = useState(false);
  const [auswahl, setAuswahl] = useState<number[] | null>(null);
  const [inflationEinheit, setInflationEinheit] = useState<number | null>(null);
  const [vertrag, setVertrag] = useState<number | null>(null);
  const aktiveIds = auswahl ?? daten.einheiten.slice(0, 8).map(e => e.einheit_id);
  const aktive = daten.einheiten.filter(e => aktiveIds.includes(e.einheit_id)).slice(0, 8);
  const inflation = daten.einheiten.find(e => e.einheit_id === inflationEinheit) ?? daten.einheiten[0];
  const vertraege = [...new Set(inflation?.punkte.flatMap(p => p.vertrag_id == null ? [] : [p.vertrag_id]) ?? [])];
  const vertragId = vertrag != null && vertraege.includes(vertrag) ? vertrag : vertraege[0];
  const zeilen: ChartZeile[] = daten.portfolio.map((p, i) => {
    const zeile: ChartZeile = { monat: p.monat, portfolio: p.eur_je_qm ?? null, portfolio_inflation: p.eur_je_qm_inflation ?? null, anzahl: p.anzahl_einheiten, ereignisse: {} };
    for (const e of aktive) {
      const punkt = e.punkte[i];
      zeile[`e${e.einheit_id}`] = punkt?.[modus] ?? null;
      zeile.ereignisse[`e${e.einheit_id}`] = ereignisText(punkt);
    }
    const ip = inflation?.punkte[i];
    const passt = ip != null && vertragId != null && ip.vertrag_id === vertragId;
    zeile.miete_index = passt ? ip.miete_index ?? null : null;
    zeile.vpi_index = passt ? ip.vpi_index ?? null : null;
    return zeile;
  });
  const serien = ansicht === "einheiten" ? aktive.map((e, i) => ({ key: `e${e.einheit_id}`, label: name(e), farbe: FARBEN[i], muster: MUSTER[i] }))
    : ansicht === "portfolio" ? [{ key: "portfolio", label: "Miete", farbe: FARBEN[0], muster: "" },
       { key: "portfolio_inflation", label: "Miete mit Inflation seit Vertragsbeginn", farbe: FARBEN[1], muster: "7 3" }]
    : [{ key: "miete_index", label: "Miete (Beginn = 100)", farbe: FARBEN[0], muster: "" },
       { key: "vpi_index", label: "VPI (Beginn = 100)", farbe: FARBEN[1], muster: "7 3" }];
  const format = (v: number | null | undefined) => ansicht === "inflation" ? indexText(v) : betrag(v, ansicht === "portfolio" ? "eur_je_qm" : modus);
  const titel = ansicht === "einheiten" ? "Miete je Einheit" : ansicht === "portfolio" ? "Portfolio-Miete je Quadratmeter" : "Miete vs. Inflation";

  return <>
    <div className="flex flex-wrap gap-1" role="group" aria-label="Ansicht Mietentwicklung">
      {(["einheiten", "portfolio", "inflation"] as const).map(a => <Button key={a} groesse="klein" variante={ansicht === a ? "sekundaer" : "leise"}
        aria-pressed={ansicht === a} onClick={() => setAnsicht(a)}>{a === "einheiten" ? "Miete je Einheit" : a === "portfolio" ? "Portfolio" : "Miete vs. Inflation"}</Button>)}
      <Button groesse="klein" variante="leise" aria-pressed={tabelle} onClick={() => setTabelle(!tabelle)}>{tabelle ? "Mietentwicklung: Diagramm" : "Mietentwicklung: Tabelle"}</Button>
    </div>
    {ansicht === "einheiten" && <>
      <div className="flex gap-1" role="group" aria-label="Mieteinheit">
        {(["eur_je_qm", "kaltmiete"] as const).map(m => <Button key={m} groesse="klein" variante={modus === m ? "sekundaer" : "leise"} aria-pressed={modus === m}
          onClick={() => setModus(m)}>{m === "eur_je_qm" ? "€/m²" : "€ absolut"}</Button>)}
      </div>
      <fieldset className="m-0 flex flex-wrap gap-3 border-0 p-0">
        <legend className="text-muted text-sm">Einheiten auswählen (maximal 8)</legend>
        {daten.einheiten.map(e => <label key={e.einheit_id} className="flex items-center gap-1 text-sm">
          <input type="checkbox" checked={aktiveIds.includes(e.einheit_id)} disabled={!aktiveIds.includes(e.einheit_id) && aktive.length >= 8}
            onChange={ev => setAuswahl(ev.target.checked ? [...aktive.map(a => a.einheit_id), e.einheit_id] : aktiveIds.filter(id => id !== e.einheit_id))} />{name(e)}
        </label>)}
      </fieldset>
    </>}
    {ansicht === "inflation" && <>
      <div className="flex flex-wrap gap-3">
        <Feld label="Einheit für Inflationsvergleich"><Auswahl value={inflation?.einheit_id ?? ""} onChange={e => { setInflationEinheit(Number(e.target.value)); setVertrag(null); }}>
          {daten.einheiten.map(e => <option key={e.einheit_id} value={e.einheit_id}>{name(e)}</option>)}
        </Auswahl></Feld>
        <Feld label="Vertrag für Inflationsvergleich"><Auswahl value={vertragId ?? ""} onChange={e => setVertrag(Number(e.target.value))}>
          {vertraege.map(id => <option key={id} value={id}>Vertrag {id}</option>)}
        </Auswahl></Feld>
      </div>
      <p className="m-0 text-sm text-muted">Beide Reihen beziehen sich auf den ursprünglichen Vertragsbeginn, auch wenn der angezeigte Zeitraum später beginnt.</p>
    </>}
    {ansicht === "portfolio" && <>
      <InflationsVergleich portfolio={daten.portfolio} />
      <p className="m-0 text-sm text-muted">Flächengewichtetes Mittel der vermieteten Einheiten mit bekannter positiver Fläche. Gestrichelt: dieselben Einheiten, wenn jede Miete seit Vertragsbeginn mit dem Verbraucherpreisindex gestiegen wäre.</p>
    </>}
    {tabelle ? <VerlaufTabelle daten={daten} aktive={aktive} ansicht={ansicht} modus={modus} inflation={inflation} vertragId={vertragId} /> :
      serien.length === 0 ? <p className="text-muted">Keine Einheiten ausgewählt.</p> :
      <figure className="m-0" aria-label={titel}>
        <div className="h-80 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={zeilen} margin={{ top: 12, right: 16, bottom: 0, left: 8 }}>
              <CartesianGrid vertical={false} stroke="var(--vm-diagramm-raster)" />
              <XAxis dataKey="monat" tickFormatter={monatText} tick={achse} axisLine={{ stroke: "var(--vm-diagramm-raster)" }} tickLine={false} />
              <YAxis tick={achse} axisLine={{ stroke: "var(--vm-diagramm-raster)" }} tickLine={false} width={90} tickFormatter={format} domain={ansicht === "inflation" ? ["auto", "auto"] : [0, "auto"]} />
              <Tooltip {...tooltipStil} cursor={{ stroke: "var(--vm-muted)" }} labelFormatter={l => monatText(String(l))} formatter={(v, n, item) => {
                const p = item.payload as ChartZeile;
                const event = p.ereignisse[String(item.dataKey)];
                return [`${format(Number(v))}${event ? ` · ${event}` : ""}${item.dataKey === "portfolio" ? ` · ${p.anzahl} Einheiten` : ""}`, n];
              }} />
              <Legend formatter={wert => <span className="text-ink">{wert}</span>} />
              {serien.map(s => <Line key={s.key} dataKey={s.key} name={s.label} stroke={s.farbe} strokeDasharray={s.muster} strokeWidth={2}
                type={s.key === "vpi_index" || s.key === "portfolio_inflation" ? "linear" : "stepAfter"} connectNulls={false} isAnimationActive={false}
                dot={ansicht === "einheiten" ? <EreignisPunkt schluessel={s.key} farbe={s.farbe} /> : ansicht === "portfolio" ? false : { r: 2 }} />)}
            </LineChart>
          </ResponsiveContainer>
        </div>
      </figure>}
    {daten.hinweise.filter(h => h.includes("fehlt")).map(h => <p key={h} className="m-0 text-[12.5px] text-muted">{h}</p>)}
    <details className="text-[12.5px] text-muted"><summary className="cursor-pointer">So wird gerechnet</summary>
      <ul className="mb-0 mt-1 flex flex-col gap-1 pl-5">{[...daten.hinweise.filter(h => !h.includes("fehlt")),
        "Nettokaltmiete laut erfassten Konditionen; keine Aussage zur Marktmiete oder Mietspiegel-Konformität."].map(h => <li key={h}>{h}</li>)}</ul>
    </details>
  </>;
}

/** Letzter Monat, für den Miete und Inflation bekannt sind, als Satz. */
export function InflationsVergleich({ portfolio }: { portfolio: Mietentwicklung["portfolio"] }) {
  const p = portfolio.filter(x => x.eur_je_qm != null && x.eur_je_qm_inflation != null).at(-1);
  if (p?.eur_je_qm == null || !p.eur_je_qm_inflation) return null;
  const abstand = (p.eur_je_qm / p.eur_je_qm_inflation - 1) * 100;
  const lage = Math.abs(abstand) < 0.05 ? "gleichauf" : `${ZAHL.format(Math.abs(abstand))} % ${abstand < 0 ? "darunter" : "darüber"}`;
  return <p className="m-0 text-sm">{monatText(p.monat)}: <strong>{betrag(p.eur_je_qm, "eur_je_qm")}</strong> Miete,
    mit Inflation seit Vertragsbeginn {betrag(p.eur_je_qm_inflation, "eur_je_qm")} (Miete {lage}).</p>;
}

function VerlaufTabelle({ daten, aktive, ansicht, modus, inflation, vertragId }: {
  daten: Mietentwicklung; aktive: Einheit[]; ansicht: Ansicht; modus: Modus; inflation?: Einheit; vertragId?: number;
}) {
  if (ansicht === "portfolio") {
    type P = Mietentwicklung["portfolio"][number];
    const spalten: Spalte<P>[] = [
      { kopf: "Monat", breite: "minmax(100px, 1fr)", zelle: p => monatText(p.monat) },
      { kopf: "€/m²", breite: "minmax(120px, 1fr)", rechts: true, zelle: p => betrag(p.eur_je_qm, "eur_je_qm") },
      { kopf: "€/m² mit Inflation", breite: "minmax(150px, 1fr)", rechts: true, zelle: p => betrag(p.eur_je_qm_inflation, "eur_je_qm") },
      { kopf: "Einheiten", breite: "minmax(120px, 1fr)", rechts: true, zelle: p => p.anzahl_einheiten },
    ];
    return <Tabelle spalten={spalten} zeilen={daten.portfolio} schluessel={p => p.monat} leer="Keine Daten." />;
  }
  if (ansicht === "inflation") {
    const spalten: Spalte<Punkt>[] = [
      { kopf: "Monat", breite: "minmax(100px, 1fr)", zelle: p => monatText(p.monat) },
      { kopf: "Miete (Beginn = 100)", breite: "minmax(160px, 1fr)", rechts: true, zelle: p => indexText(p.vertrag_id === vertragId ? p.miete_index : null) },
      { kopf: "VPI (Beginn = 100)", breite: "minmax(160px, 1fr)", rechts: true, zelle: p => indexText(p.vertrag_id === vertragId ? p.vpi_index : null) },
    ];
    return <Tabelle spalten={spalten} zeilen={inflation?.punkte ?? []} schluessel={p => p.monat} leer="Keine Daten." />;
  }
  const spalten: Spalte<{ monat: string; i: number }>[] = [
    { kopf: "Monat", breite: "minmax(100px, 1fr)", zelle: p => monatText(p.monat) },
    ...aktive.map((e): Spalte<{ monat: string; i: number }> => ({ kopf: name(e), breite: "minmax(180px, 1fr)", zelle: p => {
      const punkt = e.punkte[p.i];
      return <span>{betrag(punkt?.[modus], modus)}{ereignisText(punkt) && <span className="block text-muted text-xs">{ereignisText(punkt)}</span>}</span>;
    } })),
  ];
  return <Tabelle spalten={spalten} zeilen={daten.portfolio.map((p, i) => ({ monat: p.monat, i }))} schluessel={p => p.monat}
    leer="Keine Daten." mindestbreite={100 + 180 * aktive.length} />;
}
