import { useState } from "react";
import { useGrundrissVergleich, vergleichUrl } from "../api/grundrisse";
import type { GrundrissKurz, GrundrissVergleich, RaumVergleich } from "../api/grundrisse";
import { Auswahl, FehlerAnzeige, Feld, formatDatum, Hinweis, Laden, Tabelle } from "../design";
import type { Spalte } from "../design";
import { NUTZUNG, qm } from "../lib/grundriss";

const ART: Record<string, string> = { neu: "Neu", entfallen: "Entfallen", geaendert: "Geändert", gleich: "Unverändert" };
const FARBE: Record<string, string> = { neu: "text-ok", entfallen: "text-danger", geaendert: "text-warn", gleich: "text-muted" };

const differenz = (wert: string | number) => {
  const z = Number(wert);
  if (!z) return "±0,00 m²";
  return `${z > 0 ? "+" : "−"} ${qm(Math.abs(z))}`;
};
const zimmer = (wert: string | number) => Number(wert).toLocaleString("de-DE", { maximumFractionDigits: 1 });
const fassungText = (f: GrundrissKurz) => `ab ${formatDatum(f.gueltig_ab)}${f.bezeichnung ? ` · ${f.bezeichnung}` : ""}`;

const raumSpalten: Spalte<RaumVergleich>[] = [
  { kopf: "Raum", breite: "minmax(140px, 1.6fr)",
    zelle: (r) => <span>{r.name} <span className="text-muted">· {NUTZUNG[r.nutzung] ?? r.nutzung}</span></span> },
  { kopf: "Änderung", breite: "minmax(90px, 0.8fr)", zelle: (r) => <span className={`font-semibold ${FARBE[r.art]}`}>{ART[r.art]}</span> },
  { kopf: "Vorher", breite: "minmax(80px, 0.8fr)", rechts: true, zelle: (r) => r.angerechnet_vorher != null ? qm(r.angerechnet_vorher) : "" },
  { kopf: "Nachher", breite: "minmax(80px, 0.8fr)", rechts: true, zelle: (r) => r.angerechnet != null ? qm(r.angerechnet) : "" },
  { kopf: "Differenz", breite: "minmax(90px, 0.8fr)", rechts: true, zelle: (r) => Number(r.differenz) ? differenz(r.differenz) : "" },
  { kopf: "Einzelheiten", breite: "minmax(180px, 2fr)",
    zelle: (r) => <span className="text-muted">{[...(r.zuordnung === "name" ? [`über den Namen zugeordnet (vorher ${r.id_vorher})`] : []), ...(r.aenderungen ?? [])].join("; ")}</span> },
];

/** Vergleich einer Fassung mit einer anderen Fassung derselben Einheit, etwa vor und nach einem Umbau. */
export function FassungsVergleich({ einheitId, fassung, fassungen }: { einheitId: number; fassung: GrundrissKurz; fassungen: GrundrissKurz[] }) {
  const andere = fassungen.filter((f) => f.id !== fassung.id);
  // Vorschlag: die Fassung unmittelbar davor, sonst die nächste danach
  const frueher = andere.filter((f) => f.gueltig_ab < fassung.gueltig_ab).sort((a, b) => b.gueltig_ab.localeCompare(a.gueltig_ab));
  const vorschlag = frueher[0]?.id ?? [...andere].sort((a, b) => a.gueltig_ab.localeCompare(b.gueltig_ab))[0]?.id ?? null;
  const [offen, setOffen] = useState(false);
  const [wahl, setWahl] = useState<number | null>(null);
  const mit = wahl !== null && andere.some((f) => f.id === wahl) ? wahl : vorschlag;
  const vergleich = useGrundrissVergleich(einheitId, fassung.id, offen ? mit : null);
  if (!andere.length) return null;

  return <details className="flex flex-col gap-2" onToggle={(e) => setOffen((e.target as HTMLDetailsElement).open)}>
    <summary className="cursor-pointer text-[13px] font-semibold">Mit anderer Fassung vergleichen</summary>
    {offen ? <div className="mt-2 flex flex-col gap-3">
      <Feld label="Vergleichen mit">
        <Auswahl value={mit ?? ""} onChange={(e) => setWahl(Number(e.target.value))}>
          {andere.map((f) => <option key={f.id} value={f.id}>{fassungText(f)}</option>)}
        </Auswahl>
      </Feld>
      {vergleich.isPending ? <Laden /> : vergleich.isError ? <FehlerAnzeige fehler={vergleich.error} erneut={() => vergleich.refetch()} />
        : <Ergebnis einheitId={einheitId} v={vergleich.data} />}
    </div> : null}
  </details>;
}

function Ergebnis({ einheitId, v }: { einheitId: number; v: GrundrissVergleich }) {
  const geaenderteRaeume = v.raeume.filter((r) => r.art !== "gleich");
  const gleich = v.raeume.length - geaenderteRaeume.length;
  const elemente = [...v.waende, ...v.oeffnungen];
  return <div className="flex flex-col gap-3">
    <p className="m-0 text-muted">Frühere Fassung {fassungText(v.vorher)}, spätere Fassung {fassungText(v.nachher)}.</p>
    <dl aria-label="Flächen im Vergleich" className="m-0 grid grid-cols-[repeat(auto-fit,minmax(170px,1fr))] gap-3 text-sm [&_dd]:m-0 [&_dd]:font-semibold [&_dt]:text-muted">
      <div><dt>Wohnfläche nach WoFlV</dt><dd>{qm(v.wohnflaeche_vorher)} → {qm(v.wohnflaeche)} ({differenz(v.differenz)})</dd></div>
      {Number(v.nutzflaeche_vorher) || Number(v.nutzflaeche)
        ? <div><dt>Nutzfläche (Zubehör)</dt><dd>{qm(v.nutzflaeche_vorher)} → {qm(v.nutzflaeche)}</dd></div> : null}
      <div><dt>Zimmer aus den Räumen</dt><dd>{zimmer(v.zimmer_vorher)} → {zimmer(v.zimmer)}</dd></div>
    </dl>
    {v.hinweise?.length ? <Hinweis art={v.grob ? "warnung" : "info"}>
      <ul className="m-0 list-disc pl-4">{v.hinweise.map((h) => <li key={h}>{h}</li>)}</ul>
    </Hinweis> : null}
    {v.gezeichnet ? <figure className="m-0 flex flex-col gap-1">
      <div className="overflow-x-auto rounded-lg border border-line bg-white">
        <img src={vergleichUrl(einheitId, v)} alt={`Grundriss ${fassungText(v.nachher)} mit Änderungen gegenüber ${fassungText(v.vorher)}`}
          className="block h-auto max-h-[640px] max-w-full" />
      </div>
      <figcaption className="flex flex-wrap gap-x-4 text-[12.5px] text-muted">
        <span><span className={FARBE.neu}>■</span> neu</span>
        <span><span className={FARBE.geaendert}>■</span> geändert</span>
        <span><span className={FARBE.entfallen}>┅</span> entfallen (frühere Lage)</span>
      </figcaption>
    </figure> : null}
    {!v.grob && geaenderteRaeume.length ? <section aria-label="Räume im Vergleich">
      <Tabelle spalten={raumSpalten} zeilen={geaenderteRaeume} schluessel={(r) => `${r.art}/${r.geschoss}/${r.id}`} mindestbreite={760} />
    </section> : null}
    {!v.grob && !geaenderteRaeume.length ? <p className="m-0">Räume und Flächen sind unverändert.</p> : null}
    {!v.grob && gleich && geaenderteRaeume.length ? <p className="m-0 text-[12.5px] text-muted">
      {gleich === 1 ? "Ein weiterer Raum ist unverändert." : `${gleich} weitere Räume sind unverändert.`}
    </p> : null}
    {elemente.length ? <section aria-label="Wände und Öffnungen" className="flex flex-col gap-1">
      <h3 className="m-0 text-[13px] font-semibold">Wände, Türen und Fenster</h3>
      <ul className="m-0 flex list-none flex-col gap-0.5 p-0">
        {elemente.map((e) => <li key={`${e.art}/${e.geschoss}/${e.id}`}>
          <span className={`font-semibold ${FARBE[e.art]}`}>{ART[e.art]}:</span> {e.beschreibung}
        </li>)}
      </ul>
    </section> : <p className="m-0 text-[12.5px] text-muted">Wände, Türen und Fenster sind unverändert.</p>}
  </div>;
}
