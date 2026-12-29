// Miete je Monat (Soll und Eingang) und offene Forderungen nach Alter.
// Zwei Sichtweisen werden nie still gemischt: Leistungsmonat (Soll/erfüllt) und Eingangsmonat (Zufluss).
import { useState } from "react";
import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, LabelList, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Button, FehlerAnzeige, Hinweis, Laden, Panel, Tabelle, formatEUR } from "../../design";
import { diagrammAchse as achse, diagrammTooltip as tooltipStil } from "../../design/diagramme";
import type { Spalte } from "../../design";
import { useForderungsAlter, useMieteMonate } from "../../api/analytics";
import type { MieteMonate } from "../../api/analytics";
import { parteienTextVertrag, useMieter, useVertraege } from "../../api/stammdaten";
import { heute } from "../../lib/zahlen";

const MONATE = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"];
const monatKurz = (iso: string) => `${MONATE[Number(iso.slice(5, 7)) - 1]} ${iso.slice(2, 4)}`;
const kompakt = new Intl.NumberFormat("de-DE", { notation: "compact", maximumFractionDigits: 1 });

type Sicht = "erfuellt" | "zufluss";
const SICHTEN: Record<Sicht, { name: string; erklaerung: string }> = {
  erfuellt: { name: "Erfüllt (Leistungsmonat)", erklaerung: "Zahlungen, die den Forderungen des Monats zugeordnet sind – auch spätere Nachzahlungen." },
  zufluss: { name: "Zufluss (Eingangsmonat)", erklaerung: "Erfasste Mietzahlungen nach Zahlungsdatum, ohne Kaution. Nicht zwingend mit der Bank abgeglichen." },
};

export function MieteJeMonat({ monate, immobilieId }: { monate: number; immobilieId: number | null }) {
  const q = useMieteMonate(monate, immobilieId);
  const [sicht, setSicht] = useState<Sicht>("erfuellt");
  const [tabelle, setTabelle] = useState(false);
  const aktionen = (
    <span className="flex flex-wrap gap-1" role="group" aria-label="Vergleich">
      {(Object.keys(SICHTEN) as Sicht[]).map((s) => (
        <Button key={s} groesse="klein" variante={sicht === s ? "sekundaer" : "leise"} aria-pressed={sicht === s} onClick={() => setSicht(s)}>
          {s === "erfuellt" ? "Leistungsmonat" : "Eingangsmonat"}
        </Button>
      ))}
      <Button groesse="klein" variante="leise" aria-pressed={tabelle} onClick={() => setTabelle(!tabelle)}>{tabelle ? "Diagramm" : "Tabelle"}</Button>
    </span>
  );
  return (
    <Panel titel="Miete je Monat: Soll und Eingang" aktionen={aktionen}>
      <div className="flex flex-col gap-3 px-4 pb-4">
        {q.isPending ? <Laden /> : q.isError ? <FehlerAnzeige fehler={q.error} erneut={() => q.refetch()} /> : (
          <>
            <p className="m-0 text-[13px] text-muted">{SICHTEN[sicht].erklaerung}</p>
            {tabelle ? <MieteTabelle daten={q.data} /> : (
              <figure className="m-0" aria-label={`Säulendiagramm Soll und ${SICHTEN[sicht].name} je Monat`}>
                <div className="h-72 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={q.data.punkte} barGap={2} margin={{ top: 8, right: 8, bottom: 0, left: 8 }}>
                      <CartesianGrid vertical={false} stroke="var(--vm-diagramm-raster)" />
                      <XAxis dataKey="monat" tickFormatter={monatKurz} tick={achse} axisLine={{ stroke: "var(--vm-diagramm-raster)" }} tickLine={false} />
                      <YAxis tickFormatter={(v: number) => `${kompakt.format(v)} €`} tick={achse} axisLine={false} tickLine={false} width={64} />
                      <Tooltip {...tooltipStil} cursor={{ fill: "var(--vm-sel)" }} labelFormatter={(l) => monatKurz(String(l))} formatter={(v) => formatEUR(Number(v))} />
                      <Legend wrapperStyle={{ fontSize: 13 }} formatter={(wert) => <span className="text-ink">{wert}</span>} />
                      <Bar dataKey="soll" name="Soll" fill="var(--vm-reihe-1)" radius={[4, 4, 0, 0]} maxBarSize={28} />
                      <Bar dataKey={sicht} name={SICHTEN[sicht].name} fill="var(--vm-reihe-2)" radius={[4, 4, 0, 0]} maxBarSize={28} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </figure>
            )}
            {q.data.hinweise.slice(2).map((h) => <Hinweis key={h} art="info">{h}</Hinweis>)}
          </>
        )}
      </div>
    </Panel>
  );
}

function MieteTabelle({ daten }: { daten: MieteMonate }) {
  type Punkt = MieteMonate["punkte"][number];
  const spalten: Spalte<Punkt>[] = [
    { kopf: "Monat", breite: "minmax(90px, 1fr)", zelle: (p) => monatKurz(p.monat) },
    { kopf: "Soll", breite: "minmax(100px, 1fr)", rechts: true, zelle: (p) => formatEUR(p.soll) },
    { kopf: "Erfüllt (Leistungsmonat)", breite: "minmax(150px, 1fr)", rechts: true, zelle: (p) => formatEUR(p.erfuellt) },
    { kopf: "Offen (aktueller Stand)", breite: "minmax(145px, 1fr)", rechts: true, zelle: (p) => formatEUR(p.offen) },
    { kopf: "Zufluss (Eingangsmonat)", breite: "minmax(150px, 1fr)", rechts: true, zelle: (p) => formatEUR(p.zufluss) },
  ];
  return <Tabelle spalten={spalten} zeilen={daten.punkte} schluessel={(p) => p.monat} leer="Keine Daten." mindestbreite={645} />;
}

export function OffeneForderungen({ immobilieId, nurWennOffen = false }: { immobilieId: number | null; nurWennOffen?: boolean }) {
  const q = useForderungsAlter(immobilieId);
  const vertraege = useVertraege();
  const mieter = useMieter();
  // Parteien zum Stichtag der Auswertung statt mieter_id
  const stichtag = q.data?.stichtag ?? heute();
  const mieterText = (v: { mietvertrag_id: number; mieter: string }) => {
    const vertrag = vertraege.data?.find((x) => x.id === v.mietvertrag_id);
    return vertrag ? parteienTextVertrag(vertrag, stichtag, mieter.data) : v.mieter;
  };
  if (nurWennOffen && !q.isError && !q.data?.summe) return null;
  return (
    <Panel titel="Offene Forderungen nach Alter">
      <div className="flex flex-col gap-3 px-4 pb-4 text-sm">
        {q.isPending ? <Laden /> : q.isError ? <FehlerAnzeige fehler={q.error} erneut={() => q.refetch()} /> : q.data.summe === 0 ? (
          <p className="m-0 text-muted">Keine offenen fälligen Forderungen.</p>
        ) : (
          <>
            <p className="m-0">Offen insgesamt: <strong className="font-mono">{formatEUR(q.data.summe)}</strong> · Stand {q.data.stichtag.split("-").reverse().join(".")}</p>
            <figure className="m-0" aria-label="Balkendiagramm offene Forderungen nach Tagen seit Fälligkeit">
              <div className="h-48 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={q.data.klassen} layout="vertical" margin={{ top: 0, right: 96, bottom: 0, left: 8 }}>
                    <XAxis type="number" hide />
                    <YAxis type="category" dataKey="klasse" tick={achse} axisLine={false} tickLine={false} width={96} />
                    <Tooltip {...tooltipStil} cursor={{ fill: "var(--vm-sel)" }} formatter={(v, _n, item) => [`${formatEUR(Number(v))} (${(item.payload as { anzahl: number }).anzahl} Forderungen)`, "Offen"]} />
                    <Bar dataKey="betrag" name="Offen" fill="var(--vm-reihe-1)" radius={[0, 4, 4, 0]} maxBarSize={22}>
                      <LabelList dataKey="betrag" position="right" formatter={(v) => (Number(v) > 0 ? formatEUR(Number(v)) : "")} style={{ fill: "var(--vm-ink)", fontSize: 12 }} />
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </figure>
            <ul className="m-0 flex list-none flex-col gap-1 p-0" aria-label="Verträge mit offenen Beträgen">
              {q.data.vertraege.slice(0, 8).map((v) => (
                <li key={v.mietvertrag_id} className="flex justify-between gap-3">
                  <Link to={`/vertraege/${v.mietvertrag_id}?reiter=mietkonto`} className="text-accent-text underline">{mieterText(v) || "Vertrag"}{v.einheit ? ` · ${v.einheit}` : ""}</Link>
                  <span className="font-mono tabular-nums">{formatEUR(v.offen)}</span>
                </li>
              ))}
            </ul>
            <p className="m-0 text-[12.5px] text-muted">{q.data.hinweise.join(" ")}</p>
          </>
        )}
      </div>
    </Panel>
  );
}
