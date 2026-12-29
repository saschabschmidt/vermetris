// separate Diagramme, keine Vermischung von Ist und Prognose.
import { useId, useState } from "react";
import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Auswahl, Button, Eingabe, Feld, FehlerAnzeige, Hinweis, Laden, Panel, Tabelle, formatEUR } from "../design";
import { diagrammAchse as achse, diagrammTooltip as tooltipStil } from "../design/diagramme";
import type { Spalte } from "../design";
import { useCashflow } from "../api/analytics";
import type { Cashflow, CashflowParameter, CashflowWerte } from "../api/analytics";
import { useEinheiten, useImmobilien } from "../api/stammdaten";

const MONATE = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"];
const kompakt = new Intl.NumberFormat("de-DE", { notation: "compact", maximumFractionDigits: 1 });
const geld = (v: number | null | undefined) => v == null ? "–" : formatEUR(v);
const monatswert = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
const monatsindex = (s: string) => Number(s.slice(0, 4)) * 12 + Number(s.slice(5, 7));
const periodenlabel = (s: string) => s.length === 4 ? s : `${MONATE[Number(s.slice(5, 7)) - 1]} ${s.slice(0, 4)}`;
const prozent = (v: number) => `${v.toLocaleString("de-DE")} % p. a.`;
const QUELLEN: Record<CashflowWerte["quelle"], string> = { ist: "Ist", ist_mit_planwerten: "Ist mit Planwerten", prognose: "Prognose" };
const FELDER: { feld: Exclude<keyof CashflowWerte, "quelle" | "planersatz" | "ausgaben_je_gruppe">; name: string }[] = [
  { feld: "einnahmen", name: "Einnahmen" }, { feld: "ausgaben", name: "Ausgaben" },
  { feld: "faellige_serienausgaben", name: "Fällige Serienausgaben offen" },
  { feld: "zins", name: "Zins" }, { feld: "tilgung", name: "Tilgung" },
  { feld: "kapitaldienst_unaufgeteilt", name: "Kapitaldienst (nicht aufgeteilt)" },
  { feld: "kapitaldienst_gesamt", name: "Kapitaldienst gesamt" },
  { feld: "netto", name: "Netto" }, { feld: "kumuliert", name: "Kumuliert ab Ist-Beginn" },
  { feld: "kumuliert_prognose", name: "Kumuliert ab Prognosebeginn" },
];

export default function CashflowPanel() {
  const immobilien = useImmobilien();
  const einheiten = useEinheiten();
  const [ebene, setEbene] = useState<CashflowParameter["ebene"]>("portfolio");
  const [objekt, setObjekt] = useState("");
  const [einheit, setEinheit] = useState("");
  const [von, setVon] = useState(() => {
    const d = new Date();
    return monatswert(new Date(d.getFullYear(), d.getMonth() - 11, 1));
  });
  const [jahre, setJahre] = useState("10");
  const [inflation, setInflation] = useState("0");
  const [kosten, setKosten] = useState("0");
  const [zins, setZins] = useState("");
  const [tabelle, setTabelle] = useState(false);
  const [planersatz, setPlanersatz] = useState(false);
  const monate = monatsindex(monatswert(new Date())) - monatsindex(von) + 1;
  const gueltig = /^\d{4}-(0[1-9]|1[0-2])$/.test(von) && monate >= 1 && monate <= 240
    && jahre !== "" && Number.isInteger(Number(jahre)) && Number(jahre) >= 0 && Number(jahre) <= 30
    && inflation !== "" && Number(inflation) >= -99 && Number(inflation) <= 100
    && kosten !== "" && Number(kosten) >= -99 && Number(kosten) <= 100
    && (zins === "" || (Number(zins) >= 0 && Number(zins) <= 100))
    && (ebene !== "objekt" || !!objekt) && (ebene !== "einheit" || !!einheit);
  const parameter: CashflowParameter = {
    von: `${von}-01`, ebene, prognose_jahre: Number(jahre), inflation: Number(inflation), kostensteigerung: Number(kosten), planersatz,
    ...(zins !== "" ? { anschlusszins: Number(zins) } : {}),
    ...(ebene === "objekt" ? { immobilie_id: Number(objekt) } : {}),
    ...(ebene === "einheit" ? { einheit_id: Number(einheit) } : {}),
  };
  const q = useCashflow(parameter, gueltig);
  return (
    <Panel titel="Cashflow nach Kapitaldienst" aktionen={<Button groesse="klein" variante="leise" aria-pressed={tabelle} onClick={() => setTabelle(!tabelle)}>
      {tabelle ? "Cashflow-Diagramme anzeigen" : "Cashflow-Tabelle anzeigen"}
    </Button>}>
      <div className="flex flex-col gap-3 px-4 pb-4">
        <div className="flex flex-wrap items-end gap-3" role="group" aria-label="Cashflow-Filter">
          <Feld label="Cashflow-Ebene"><Auswahl value={ebene} onChange={(e) => setEbene(e.target.value as CashflowParameter["ebene"])}>
            <option value="portfolio">Portfolio</option><option value="objekt">Objekt</option><option value="einheit">Einheit</option>
          </Auswahl></Feld>
          {ebene === "objekt" && <Feld label="Cashflow-Objekt"><Auswahl value={objekt} onChange={(e) => setObjekt(e.target.value)}>
            <option value="">Objekt auswählen</option>{immobilien.data?.map((i) => <option key={i.id} value={i.id}>{i.name}</option>)}
          </Auswahl></Feld>}
          {ebene === "einheit" && <Feld label="Cashflow-Einheit"><Auswahl value={einheit} onChange={(e) => setEinheit(e.target.value)}>
            <option value="">Einheit auswählen</option>{einheiten.data?.map((e) => <option key={e.id} value={e.id}>{immobilien.data?.find((i) => i.id === e.immobilie_id)?.name ?? "Objekt"} · {e.bezeichnung || e.typ}</option>)}
          </Auswahl></Feld>}
          <Feld label="Ist-Beginn"><Eingabe type="month" value={von} onChange={(e) => setVon(e.target.value)} /></Feld>
          <Feld label="Prognose (Jahre)"><Eingabe className="w-24" type="number" min={0} max={30} step={1} value={jahre} onChange={(e) => setJahre(e.target.value)} /></Feld>
          <Feld label="Angenommene Inflation (% p. a.)"><Eingabe className="w-28" type="number" min={-99} max={100} step="any" value={inflation} onChange={(e) => setInflation(e.target.value)} /></Feld>
          <Feld label="Kostensteigerung (% p. a.)"><Eingabe className="w-28" type="number" min={-99} max={100} step="any" value={kosten} onChange={(e) => setKosten(e.target.value)} /></Feld>
          <Feld label="Anschlusszins (% p. a.)"><Eingabe className="w-32" type="number" min={0} max={100} step="any" placeholder="Bisheriger Zins" value={zins} onChange={(e) => setZins(e.target.value)} /></Feld>
        </div>
        <div className="flex flex-col gap-1">
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={planersatz} onChange={(e) => setPlanersatz(e.target.checked)} className="accent-accent" />
            Fehlende Ist-Raten durch Planwerte ersetzen
          </label>
          <p className="m-0 text-[13px] text-muted">Planwerte sind keine bestätigten Zahlungen.</p>
        </div>
        {!gueltig ? <Hinweis art="info">Bitte Ebene, Ist-Beginn (höchstens 240 Monate) und gültige Prognoseannahmen auswählen.</Hinweis>
          : q.isPending ? <Laden /> : q.isError ? <FehlerAnzeige fehler={q.error} erneut={() => q.refetch()} /> : (
            <>
              <Annahmen daten={q.data} />
              {tabelle ? <CashflowTabelle daten={q.data} /> : <Diagramme daten={q.data} />}
              {q.data.hinweise.map((h) => <Hinweis key={h} art="info">{h}</Hinweis>)}
            </>
          )}
        <p className="m-0 text-[13px] text-muted">Prognose auf Basis der genannten Annahmen – keine Zusage, keine Finanz- oder Steuerberatung.
          Folgeverträge, Leerstand und eine neue Rate nach der Zinsbindung berücksichtigt die Seite <Link to="/szenarien" className="text-accent-text">Szenarien</Link>.</p>
      </div>
    </Panel>
  );
}

function Annahmen({ daten }: { daten: Cashflow }) {
  const a = daten.annahmen;
  return <p className="m-0 text-sm text-muted">Stand {a.stichtag.split("-").reverse().join(".")} · Ist monatlich, Prognose kalenderjährlich (Teiljahre möglich).
    Annahmen: {a.prognose_jahre} Jahre, Indexmiete {prozent(a.inflation)}, Kosten {prozent(a.kostensteigerung)}, Anschlusszins {a.anschlusszins == null ? a.anschlusszins_standard : prozent(a.anschlusszins)}.
    Planersatz: {a.planersatz ? "aktiv (keine bestätigten Zahlungen)" : "aus"}. „–“ bedeutet unbekannt, nicht null Euro.</p>;
}

function Diagramme({ daten }: { daten: Cashflow }) {
  const gesamtBekannt = daten.punkte.some((p) => p.art === "prognose" && p.kumuliert != null);
  const muster = "cashflow-planersatz-" + useId().replace(/[^a-zA-Z0-9_-]/g, "");
  const ersterErsatz = daten.punkte.findIndex((p) => p.art === "ist" && p.planersatz);
  const punkte = daten.punkte.map((p, i) => ({
    ...p, istKumuliert: p.art === "ist" && (ersterErsatz < 0 || i < ersterErsatz) ? p.kumuliert : null,
    istMitPlanKumuliert: p.art === "ist" && ersterErsatz >= 0 && i >= ersterErsatz - 1 ? p.kumuliert : null,
    prognoseKumuliert: gesamtBekannt ? (p.art === "prognose" || daten.punkte[i + 1]?.art === "prognose" ? p.kumuliert : null) : null,
    nurPrognoseKumuliert: !gesamtBekannt && p.art === "prognose" ? p.kumuliert_prognose : null,
  }));
  const istPunkte = punkte.filter((p) => p.art === "ist");
  const heute = istPunkte[istPunkte.length - 1]?.periode;
  const breite = Math.max(320, punkte.length * 46);
  const achsen = {
    tick: achse, axisLine: { stroke: "var(--vm-diagramm-raster)" }, tickLine: false,
  };
  return <>
    <p className="m-0 text-sm text-muted">Ist: ausgefüllte Säulen und durchgezogene Linie. Ist mit Planwerten: schraffiert, kumuliert kurz gestrichelt. Prognose: Säulen mit gestrichelter Kontur und lang gestrichelte Linie. Lücken stehen für unbekannte Werte.</p>
    <figure className="m-0" aria-label="Netto-Cashflow je Periode">
      <figcaption className="text-sm font-semibold">Netto-Cashflow</figcaption>
      <div className="h-72 w-full overflow-x-auto"><div className="h-full" style={{ minWidth: breite }}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={punkte} margin={{ top: 20, right: 10, bottom: 0, left: 8 }}>
            <defs>
              <pattern id={muster} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
                <rect width="6" height="6" fill="var(--vm-reihe-1)" fillOpacity={1} />
                <path d="M 0 0 V 6" stroke="var(--vm-surface)" strokeWidth="2" />
              </pattern>
            </defs>
            <CartesianGrid vertical={false} stroke="var(--vm-diagramm-raster)" />
            <XAxis dataKey="periode" tickFormatter={periodenlabel} {...achsen} />
            <YAxis tickFormatter={(v: number) => `${kompakt.format(v)} €`} tick={achse} axisLine={false} tickLine={false} width={72} />
            <ReferenceLine y={0} stroke="var(--vm-ink)" strokeWidth={2} />
            {heute && <ReferenceLine x={heute} position="end" stroke="var(--vm-muted)" strokeDasharray="5 3" label={{ value: "heute", fill: "var(--vm-ink)", position: "top" }} />}
            <Tooltip {...tooltipStil} cursor={{ fill: "var(--vm-sel)" }} labelFormatter={(v) => periodenlabel(String(v))} formatter={(v) => geld(Number(v))} />
            <Bar dataKey="netto" name="Netto-Cashflow" maxBarSize={28} isAnimationActive={false}>
              {punkte.map((p) => <Cell key={p.periode} fill={p.planersatz ? `url(#${muster})` : "var(--vm-reihe-1)"} fillOpacity={p.art === "ist" ? 1 : 0.45}
                stroke={p.art === "prognose" ? "var(--vm-reihe-1)" : undefined} strokeWidth={p.art === "prognose" ? 2 : undefined}
                strokeDasharray={p.art === "prognose" ? "5 3" : undefined} />)}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div></div>
    </figure>
    <figure className="m-0" aria-label="Kumulierter Cashflow">
      <figcaption className="text-sm font-semibold">Kumulierter Cashflow</figcaption>
      {!gesamtBekannt && daten.annahmen.prognose_jahre > 0 && <p className="m-0 text-sm text-muted">Gesamtsumme über Ist und Prognose nicht bekannt; gestrichelt nur ab Prognosebeginn kumuliert (eigener Start bei 0 €).</p>}
      <div className="h-64 w-full overflow-x-auto"><div className="h-full" style={{ minWidth: breite }}>
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={punkte} margin={{ top: 20, right: 10, bottom: 0, left: 8 }}>
            <CartesianGrid vertical={false} stroke="var(--vm-diagramm-raster)" />
            <XAxis dataKey="periode" tickFormatter={periodenlabel} {...achsen} />
            <YAxis tickFormatter={(v: number) => `${kompakt.format(v)} €`} tick={achse} axisLine={false} tickLine={false} width={72} />
            <ReferenceLine y={0} stroke="var(--vm-ink)" />
            {heute && <ReferenceLine x={heute} position="end" stroke="var(--vm-muted)" strokeDasharray="5 3" label={{ value: "heute", fill: "var(--vm-ink)", position: "top" }} />}
            <Tooltip {...tooltipStil} cursor={{ stroke: "var(--vm-muted)" }} labelFormatter={(v) => periodenlabel(String(v))} formatter={(v) => geld(Number(v))} />
            <Line dataKey="istKumuliert" name="Ist kumuliert" stroke="var(--vm-reihe-1)" strokeWidth={2} dot={false} connectNulls={false} isAnimationActive={false} />
            {ersterErsatz >= 0 && <Line dataKey="istMitPlanKumuliert" name="Ist inkl. Planwerte kumuliert" stroke="var(--vm-reihe-1)" strokeDasharray="2 3" strokeWidth={2} dot connectNulls={false} isAnimationActive={false} />}
            <Line dataKey="nurPrognoseKumuliert" name="Kumuliert ab Prognosebeginn" stroke="var(--vm-reihe-2)" strokeDasharray="6 4" strokeWidth={2} dot connectNulls={false} isAnimationActive={false} />
            <Line dataKey="prognoseKumuliert" name="Prognose kumuliert" stroke="var(--vm-reihe-2)" strokeDasharray="6 4" strokeWidth={2} dot={false} connectNulls={false} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div></div>
    </figure>
    {daten.ebene === "einheit" && <p className="m-0 text-sm text-muted">Gemeinsame Objektwerte sind in der Tabellenansicht separat aufgeführt und nicht im Diagramm enthalten.</p>}
  </>;
}

function CashflowTabelle({ daten }: { daten: Cashflow }) {
  type Zeile = CashflowWerte & { id: string; periode: string; art: string; ebene: string };
  const zeilen: Zeile[] = daten.punkte.flatMap((p) => {
    const periode = p.art === "prognose" ? `${p.von.slice(5, 7)}/${p.von.slice(0, 4)} – ${p.bis.slice(5, 7)}/${p.bis.slice(0, 4)}` : periodenlabel(p.periode);
    const art = p.art === "ist" ? "Ist" : "Prognose";
    const eigene = { ...p, id: p.periode, periode, art, ebene: daten.ebene === "einheit" ? "Einheit" : daten.ebene === "objekt" ? "Objekt" : "Portfolio" };
    return p.objektebene ? [eigene, { ...p.objektebene, id: p.periode + "-objekt", periode, art, ebene: "Objektebene, nicht auf Einheiten verteilt" }] : [eigene];
  });
  const spalten: Spalte<Zeile>[] = [
    { kopf: "Periode", breite: "minmax(145px, 1fr)", zelle: (p) => p.periode },
    { kopf: "Datenbasis", breite: "minmax(95px, 1fr)", zelle: (p) => p.art },
    { kopf: "Ebene", breite: "minmax(180px, 1fr)", zelle: (p) => p.ebene },
    ...FELDER.map(({ feld, name }): Spalte<Zeile> => ({ kopf: name, breite: "minmax(125px, 1fr)", rechts: true, zelle: (p) => geld(p[feld]) })),
    { kopf: "Quelle", breite: "minmax(145px, 1fr)", zelle: (p) => QUELLEN[p.quelle] },
  ];
  return <Tabelle spalten={spalten} zeilen={zeilen} schluessel={(p) => p.id} leer="Keine Daten." mindestbreite={1805} />;
}
