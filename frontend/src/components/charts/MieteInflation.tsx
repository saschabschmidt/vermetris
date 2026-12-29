// Miete je m² und dieselbe Miete, wenn sie seit Vertragsbeginn mit dem Verbraucherpreisindex gestiegen wäre.
import { useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Auswahl, FehlerAnzeige, Laden, Panel, formatEUR } from "../../design";
import { diagrammAchse as achse, diagrammTooltip as tooltipStil } from "../../design/diagramme";
import { useMietentwicklung } from "../../api/analytics";
import { InflationsVergleich } from "./Mietentwicklung";
import type { Umfang } from "./Ueberschuss";

const MONAT = new Intl.DateTimeFormat("de-DE", { month: "short", year: "numeric", timeZone: "UTC" });
const monatText = (m: string) => MONAT.format(new Date(m));

export default function MieteInflation({ umfang }: { umfang: Umfang }) {
  const [jahre, setJahre] = useState("5");
  const jetzt = new Date();
  const m = String(jetzt.getMonth() + 1).padStart(2, "0");
  const q = useMietentwicklung(`${jetzt.getFullYear() - Number(jahre)}-${m}`, `${jetzt.getFullYear()}-${m}`,
    umfang.ebene === "objekt" ? umfang.id : null, true, umfang.ebene === "einheit" ? umfang.id : null);
  return <Panel titel="Miete und Inflation" aktionen={<Auswahl aria-label="Zeitraum der Mietentwicklung" value={jahre} onChange={e => setJahre(e.target.value)} className="h-8 w-28 text-[13px]">
    {[3, 5, 10, 15].map(n => <option key={n} value={n}>{n} Jahre</option>)}</Auswahl>}>
    <div className="flex flex-col gap-3 px-4 pb-4">
      {q.isPending ? <Laden /> : q.isError ? <FehlerAnzeige fehler={q.error} erneut={() => q.refetch()} /> : <>
        <InflationsVergleich portfolio={q.data.portfolio} />
        <figure className="m-0" aria-label="Miete und Inflation"><div className="h-64 w-full"><ResponsiveContainer width="100%" height="100%">
          <LineChart data={q.data.portfolio} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
            <CartesianGrid vertical={false} stroke="var(--vm-line)" />
            <XAxis dataKey="monat" tickFormatter={v => monatText(String(v))} tick={achse} axisLine={false} tickLine={false} minTickGap={40} />
            <YAxis tick={achse} axisLine={false} tickLine={false} width={72} tickFormatter={(v: number) => `${v.toLocaleString("de-DE")} €/m²`} domain={[0, "auto"]} />
            <Tooltip {...tooltipStil} labelFormatter={l => monatText(String(l))} formatter={v => `${formatEUR(Number(v))}/m²`} />
            <Legend wrapperStyle={{ fontSize: 13 }} formatter={w => <span className="text-ink">{w}</span>} />
            <Line dataKey="eur_je_qm" name="Miete" type="stepAfter" stroke="var(--vm-reihe-1)" strokeWidth={2} dot={false} isAnimationActive={false} />
            <Line dataKey="eur_je_qm_inflation" name="Miete mit Inflation seit Vertragsbeginn" type="linear" stroke="var(--vm-reihe-2)" strokeDasharray="7 3" strokeWidth={2} dot={false} isAnimationActive={false} />
          </LineChart></ResponsiveContainer></div></figure>
      </>}
    </div>
  </Panel>;
}
