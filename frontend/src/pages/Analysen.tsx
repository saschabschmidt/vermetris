// Analysen: Diagramme zu Miete und offenen Forderungen.
// Zwei Sichtweisen werden nie still gemischt: Leistungsmonat (Soll/erfüllt) und Eingangsmonat (Zufluss).
import { useState } from "react";
import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, ComposedChart, LabelList, Legend, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Auswahl, Button, Eingabe, Feld, FehlerAnzeige, Hinweis, Laden, Panel, SeitenKopf, Tabelle, formatEUR } from "../design";
import { diagrammAchse as achse, diagrammTooltip as tooltipStil } from "../design/diagramme";
import type { Spalte } from "../design";
import { useEinnahmenAusgaben, useForderungsAlter, useMieteMonate } from "../api/analytics";
import type { EinnahmenAusgaben, EinnahmenAusgabenRaster, MieteMonate } from "../api/analytics";
import { parteienTextVertrag, useImmobilien, useMieter, useVertraege } from "../api/stammdaten";
import { heute } from "../lib/zahlen";
import CashflowPanel from "./CashflowPanel";
import MietentwicklungPanel from "../components/charts/Mietentwicklung";
import FinanzierungsPanel from "../components/charts/Finanzierungsuebersicht";

const MONATE = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"];
const monatKurz = (iso: string) => `${MONATE[Number(iso.slice(5, 7)) - 1]} ${iso.slice(2, 4)}`;
const kompakt = new Intl.NumberFormat("de-DE", { notation: "compact", maximumFractionDigits: 1 });

type Sicht = "erfuellt" | "zufluss";
const SICHTEN: Record<Sicht, { name: string; erklaerung: string }> = {
  erfuellt: { name: "Erfüllt (Leistungsmonat)", erklaerung: "Zahlungen, die den Forderungen des Monats zugeordnet sind – auch spätere Nachzahlungen." },
  zufluss: { name: "Zufluss (Eingangsmonat)", erklaerung: "Erfasste Mietzahlungen nach Zahlungsdatum, ohne Kaution. Nicht zwingend mit der Bank abgeglichen." },
};

export default function Analysen() {
  const immobilien = useImmobilien();
  const [objekt, setObjekt] = useState("");
  const [zeitraum, setZeitraum] = useState("12");
  const immobilieId = objekt ? Number(objekt) : null;
  return (
    <>
      <SeitenKopf titel="Analysen" unter="Miete, Einnahmen und Ausgaben sowie offene Forderungen im Verlauf." />
      <div className="flex flex-wrap items-end gap-3" role="group" aria-label="Filter">
        <label className="flex flex-col gap-1 text-[12.5px] text-muted">
          Objekt
          <Auswahl value={objekt} onChange={(e) => setObjekt(e.target.value)} className="min-w-56">
            <option value="">Alle Objekte</option>
            {immobilien.data?.map((i) => <option key={i.id} value={i.id}>{i.name}</option>)}
          </Auswahl>
        </label>
        <label className="flex flex-col gap-1 text-[12.5px] text-muted">
          Zeitraum
          <Auswahl value={zeitraum} onChange={(e) => setZeitraum(e.target.value)}>
            <option value="6">6 Monate</option>
            <option value="12">12 Monate</option>
            <option value="24">24 Monate</option>
          </Auswahl>
        </label>
      </div>
      <MieteJeMonat monate={Number(zeitraum)} immobilieId={immobilieId} />
      <EinnahmenAusgabenPanel immobilieId={immobilieId} />
      <OffeneForderungen immobilieId={immobilieId} />
      <CashflowPanel />
      <MietentwicklungPanel key={objekt} immobilieId={immobilieId} />
      <FinanzierungsPanel immobilieId={immobilieId} />
    </>
  );
}

function MieteJeMonat({ monate, immobilieId }: { monate: number; immobilieId: number | null }) {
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

function OffeneForderungen({ immobilieId }: { immobilieId: number | null }) {
  const q = useForderungsAlter(immobilieId);
  const vertraege = useVertraege();
  const mieter = useMieter();
  // Parteien zum Stichtag der Auswertung statt mieter_id
  const stichtag = q.data?.stichtag ?? heute();
  const mieterText = (v: { mietvertrag_id: number; mieter: string }) => {
    const vertrag = vertraege.data?.find((x) => x.id === v.mietvertrag_id);
    return vertrag ? parteienTextVertrag(vertrag, stichtag, mieter.data) : v.mieter;
  };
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
                  <Link to={`/vertraege/${v.mietvertrag_id}`} className="text-accent-text underline">{mieterText(v) || "Vertrag"}{v.einheit ? ` · ${v.einheit}` : ""}</Link>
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


function monatswert(d: Date) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

function monatsindex(m: string) {
  const [jahr, monat] = m.split("-").map(Number);
  return jahr * 12 + monat - 1;
}

function periodenLabel(periode: string) {
  return periode.length === 4 ? periode : `${MONATE[Number(periode.slice(5, 7)) - 1]} ${periode.slice(0, 4)}`;
}

function EinnahmenAusgabenPanel({ immobilieId }: { immobilieId: number | null }) {
  const [von, setVon] = useState(() => {
    const heute = new Date();
    return monatswert(new Date(heute.getFullYear(), heute.getMonth() - 11, 1));
  });
  const [bis, setBis] = useState(() => monatswert(new Date()));
  const [manuell, setManuell] = useState<EinnahmenAusgabenRaster | null>(null);
  const [tabelle, setTabelle] = useState(false);
  const [mitTilgung, setMitTilgung] = useState(false);
  const [jeVertrag, setJeVertrag] = useState(false);
  const anzahl = monatsindex(bis) - monatsindex(von) + 1;
  const fehler = !/^\d{4}-(0[1-9]|1[0-2])$/.test(von) || !/^\d{4}-(0[1-9]|1[0-2])$/.test(bis) || von.startsWith("0000") || bis.startsWith("0000")
    ? "Bitte beide Monate auswählen."
    : anzahl < 1 ? "Der Beginn liegt nach dem Ende des Zeitraums."
    : anzahl > 240 ? "Der Zeitraum darf höchstens 240 Monate umfassen." : null;
  const raster = manuell ?? (anzahl > 36 ? "jahr" : "monat");
  const q = useEinnahmenAusgaben(von, bis, immobilieId, raster, !fehler);
  const aktionen = <Button groesse="klein" variante="leise" aria-pressed={tabelle} onClick={() => setTabelle(!tabelle)}>
    {tabelle ? "Diagramm anzeigen" : "Tabelle anzeigen"}
  </Button>;
  return (
    <Panel titel="Einnahmen und Ausgaben" aktionen={aktionen}>
      <div className="flex flex-col gap-3 px-4 pb-4">
        <div className="flex flex-wrap items-end gap-3" role="group" aria-label="Zeitraum Einnahmen und Ausgaben">
          <Feld label="Von"><Eingabe type="month" value={von} onChange={(e) => { setVon(e.target.value); setManuell(null); }} /></Feld>
          <Feld label="Bis"><Eingabe type="month" value={bis} onChange={(e) => { setBis(e.target.value); setManuell(null); }} /></Feld>
          <div className="flex gap-1" role="group" aria-label="Raster">
            {(["monat", "jahr"] as const).map((r) => <Button key={r} groesse="klein" variante={raster === r ? "sekundaer" : "leise"}
              aria-pressed={raster === r} onClick={() => setManuell(r)}>{r === "monat" ? "Monat" : "Jahr"}</Button>)}
          </div>
        </div>
        {fehler ? <Hinweis art="fehler">{fehler}</Hinweis> : q.isPending ? <Laden /> : q.isError ? <FehlerAnzeige fehler={q.error} erneut={() => q.refetch()} /> : (
          <>
            <p className="m-0 text-sm">Saldo im Zeitraum: <strong className="font-mono tabular-nums">{formatEUR(q.data.punkte.reduce((s, p) => s + Math.round(p.saldo * 100), 0) / 100)}</strong></p>
            <div className="flex flex-wrap gap-1" role="group" aria-label="Diagramm-Optionen">
              <Button groesse="klein" variante={mitTilgung ? "sekundaer" : "leise"} aria-pressed={mitTilgung} onClick={() => setMitTilgung(!mitTilgung)}>Tilgung zeigen</Button>
              <Button groesse="klein" variante={jeVertrag ? "sekundaer" : "leise"} aria-pressed={jeVertrag} onClick={() => setJeVertrag(!jeVertrag)}>Mieteinnahmen je Vertrag</Button>
            </div>
            {tabelle ? <EinnahmenAusgabenTabelle daten={q.data} /> : <EinnahmenAusgabenDiagramm daten={q.data} mitTilgung={mitTilgung} jeVertrag={jeVertrag} />}
            {q.data.hinweise.map((h) => <Hinweis key={h} art="info">{h}</Hinweis>)}
          </>
        )}
        <p className="m-0 text-[13px] text-muted">Zahlungsfluss nach Zahlungsdatum – kein steuerliches Ergebnis.</p>
      </div>
    </Panel>
  );
}

// Punkt 9 (06.12.2026): Einnahmen über, Ausgaben (fünf Gruppen) unter der Nulllinie, Saldo als Linie.
// Tilgung nur ergänzend (blass, nicht im Saldo); Mieteinnahmen wahlweise je Vertrag.
const GRUPPENFARBE: Record<string, string> = {
  laufend: "var(--vm-reihe-2)", hausgeld: "var(--vm-reihe-5)", instandhaltung: "var(--vm-reihe-4)",
  finanzierung: "var(--vm-reihe-7)", sonstiges: "var(--vm-muted)",
};
const VERTRAGSDECKKRAFT = [1, 0.78, 0.58, 0.42, 0.28];
const MAX_VERTRAEGE = 4;

type Reihe = { schluessel: string; name: string; farbe: string; deckkraft?: number; ausgabe?: boolean };

function diagrammReihen(daten: EinnahmenAusgaben, mitTilgung: boolean, jeVertrag: boolean) {
  const summe = (f: (p: EinnahmenAusgaben["punkte"][number]) => number) => daten.punkte.reduce((s, p) => s + f(p), 0);
  const einnahmen: Reihe[] = [];
  let einzeln: string[] = [];
  if (jeVertrag && daten.vertraege.length > 0) {
    const sortiert = [...daten.vertraege]
      .map((v) => ({ ...v, summe: summe((p) => p.miete_je_vertrag[String(v.id)] ?? 0) }))
      .filter((v) => v.summe !== 0)
      .sort((a, b) => b.summe - a.summe || a.id - b.id);
    // Wer einzeln gezeigt wird, entscheidet die Summe; die Reihenfolge (und damit die Farbe) die Vertrags-ID.
    const oben = sortiert.slice(0, sortiert.length > MAX_VERTRAEGE + 1 ? MAX_VERTRAEGE : MAX_VERTRAEGE + 1).sort((a, b) => a.id - b.id);
    einzeln = oben.map((v) => String(v.id));
    oben.forEach((v, i) => einnahmen.push({ schluessel: `v_${v.id}`, name: v.name, farbe: "var(--vm-reihe-1)", deckkraft: VERTRAGSDECKKRAFT[i] }));
    if (sortiert.length > oben.length) einnahmen.push({ schluessel: "v_rest", name: "Weitere Verträge", farbe: "var(--vm-reihe-1)", deckkraft: 0.18 });
  } else {
    einnahmen.push({ schluessel: "miete", name: "Mieteinnahmen", farbe: "var(--vm-reihe-1)" });
  }
  einnahmen.push({ schluessel: "sonstige_einnahmen", name: "Sonstige Einnahmen", farbe: "var(--vm-reihe-3)" });
  const ausgaben: Reihe[] = daten.gruppen
    .filter((g) => summe((p) => Math.abs(p.ausgaben_je_gruppe[g.schluessel] ?? 0)) !== 0)
    .map((g) => ({ schluessel: `g_${g.schluessel}`, name: g.name, farbe: GRUPPENFARBE[g.schluessel] ?? "var(--vm-muted)", ausgabe: true }));
  const zeigeTilgung = mitTilgung && summe((p) => p.tilgung) !== 0;
  if (zeigeTilgung) ausgaben.push({ schluessel: "tilgung_neg", name: "Tilgung (nicht im Saldo)", farbe: "var(--vm-reihe-7)", deckkraft: 0.3, ausgabe: true });
  const zeilen = daten.punkte.map((p) => {
    const z: Record<string, number | string> = { periode: p.periode, saldo: p.saldo, miete: p.miete, sonstige_einnahmen: p.sonstige_einnahmen };
    if (jeVertrag) {
      let rest = p.miete * 100;
      for (const id of einzeln) {
        const b = p.miete_je_vertrag[id] ?? 0;
        z[`v_${id}`] = b;
        rest -= b * 100;
      }
      z.v_rest = Math.round(rest) / 100; // auch Mietzahlungen ohne Vertragsbezug, damit die Summe stimmt
    }
    for (const g of daten.gruppen) z[`g_${g.schluessel}`] = -(p.ausgaben_je_gruppe[g.schluessel] ?? 0);
    z.tilgung_neg = -p.tilgung;
    z.saldo_nach_tilgung = Math.round((p.saldo - p.tilgung) * 100) / 100;
    return z;
  });
  if (jeVertrag && !einnahmen.some((r) => r.schluessel === "v_rest") && zeilen.some((z) => z.v_rest !== 0)) {
    einnahmen.splice(einnahmen.length - 1, 0, { schluessel: "v_rest", name: "Weitere Verträge", farbe: "var(--vm-reihe-1)", deckkraft: 0.18 });
  }
  return { einnahmen, ausgaben, zeilen, zeigeTilgung };
}

function EinnahmenAusgabenDiagramm({ daten, mitTilgung, jeVertrag }: { daten: EinnahmenAusgaben; mitTilgung: boolean; jeVertrag: boolean }) {
  const { einnahmen, ausgaben, zeilen, zeigeTilgung } = diagrammReihen(daten, mitTilgung, jeVertrag);
  const ausgabeSchluessel = new Set(ausgaben.map((r) => r.schluessel));
  return (
    <figure className="m-0" aria-label="Säulendiagramm Einnahmen und Ausgaben" data-tilgung={zeigeTilgung ? "ja" : "nein"} data-je-vertrag={jeVertrag ? "ja" : "nein"}>
      <div className="h-80 w-full overflow-x-auto">
        <div className="h-full" style={{ minWidth: Math.max(320, zeilen.length * 36) }}>
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={zeilen} stackOffset="sign" margin={{ top: 8, right: 8, bottom: 0, left: 8 }}>
              <CartesianGrid vertical={false} stroke="var(--vm-diagramm-raster)" />
              <XAxis dataKey="periode" tickFormatter={periodenLabel} tick={achse} axisLine={false} tickLine={false} />
              <YAxis tickFormatter={(v: number) => `${kompakt.format(v)} €`} tick={achse} axisLine={false} tickLine={false} width={64} />
              <ReferenceLine y={0} stroke="var(--vm-muted)" />
              <Tooltip {...tooltipStil} cursor={{ fill: "var(--vm-sel)" }} labelFormatter={(l) => periodenLabel(String(l))}
                formatter={(v, _name, item) => formatEUR(ausgabeSchluessel.has(String(item.dataKey)) ? -Number(v) : Number(v))} />
              <Legend wrapperStyle={{ fontSize: 13, color: "var(--vm-ink)" }} formatter={(wert) => <span className="text-ink">{wert}</span>} />
              {[...einnahmen, ...ausgaben].map((r) => (
                <Bar key={r.schluessel} dataKey={r.schluessel} name={r.name} stackId="fluss" fill={r.farbe}
                  fillOpacity={r.deckkraft ?? 1} maxBarSize={28} isAnimationActive={false} />
              ))}
              <Line dataKey="saldo" name="Saldo" type="linear" stroke="var(--vm-ink)" strokeWidth={2}
                dot={{ r: 2.5, fill: "var(--vm-ink)" }} isAnimationActive={false} />
              {zeigeTilgung && <Line dataKey="saldo_nach_tilgung" name="Saldo nach Tilgung" type="linear" stroke="var(--vm-ink)"
                strokeWidth={1.5} strokeDasharray="5 4" dot={false} isAnimationActive={false} />}
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      </div>
    </figure>
  );
}

function EinnahmenAusgabenTabelle({ daten }: { daten: EinnahmenAusgaben }) {
  type Punkt = EinnahmenAusgaben["punkte"][number];
  // Nur Kategorien mit Beträgen im gewählten Zeitraum als eigene Spalten anzeigen.
  const kategorien = daten.kategorien.filter((k) => daten.punkte.some((p) => (p.ausgaben_je_kategorie[k.schluessel] ?? 0) !== 0));
  const mitTilgung = daten.punkte.some((p) => p.tilgung !== 0);
  const spalten: Spalte<Punkt>[] = [
    { kopf: "Periode", breite: "minmax(100px, 1fr)", zelle: (p) => periodenLabel(p.periode) },
    { kopf: "Mieteinnahmen", breite: "minmax(120px, 1fr)", rechts: true, zelle: (p) => formatEUR(p.miete) },
    { kopf: "Sonstige Einnahmen", breite: "minmax(150px, 1fr)", rechts: true, zelle: (p) => formatEUR(p.sonstige_einnahmen) },
    { kopf: "Ausgaben gesamt", breite: "minmax(130px, 1fr)", rechts: true, zelle: (p) => formatEUR(p.ausgaben_gesamt) },
    ...kategorien.map((k): Spalte<Punkt> => ({ kopf: k.name, breite: "minmax(180px, 1fr)", rechts: true, zelle: (p) => formatEUR(p.ausgaben_je_kategorie[k.schluessel] ?? 0) })),
    { kopf: "Saldo", breite: "minmax(120px, 1fr)", rechts: true, zelle: (p) => formatEUR(p.saldo) },
    ...(mitTilgung ? [{ kopf: "Tilgung (nicht im Saldo)", breite: "minmax(170px, 1fr)", rechts: true, zelle: (p: Punkt) => formatEUR(p.tilgung) }] : []),
  ];
  return <Tabelle spalten={spalten} zeilen={daten.punkte} schluessel={(p) => p.periode} leer="Keine Daten." mindestbreite={620 + (kategorien.length + (mitTilgung ? 1 : 0)) * 180} />;
}
