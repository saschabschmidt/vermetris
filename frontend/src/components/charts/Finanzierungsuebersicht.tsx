// Finanzierungsübersicht. Keine Client-Nachrechnung von Kennzahlen.
import { useState } from "react";
import type { ReactNode } from "react";
import { Button, FehlerAnzeige, Hinweis, Kennzahl, Laden, Panel, Tabelle, formatBetrag, formatDatum, formatEUR } from "../../design";
import type { Spalte } from "../../design";
import { useFinanzierungsAnalyse } from "../../api/analytics";
import { LtvWert } from "../LtvWert";
import type { FinanzierungsAnalyse } from "../../api/analytics";

type Darlehen = FinanzierungsAnalyse["darlehen"][number];
type Punkt = Darlehen["punkte"][number];
type Ltv = FinanzierungsAnalyse["gesamt"];
type Dscr = FinanzierungsAnalyse["dscr"][number];
// „Kreditgeber · finanzierter Erwerb“ vom Server, statt der für Nutzer nichtssagenden Nummer.
const name = (d: Darlehen) => d.bezeichnung || d.kreditgeber;
// Fachlicher Beginn (beginn_fachlich = effektiver_beginn, bei Bankplänen inkl. frühester Valuta);
// ohne Beginndaten ans Ende, Gleichstände nach Darlehens-ID.
const beginnSchluessel = (d: Darlehen) => d.beginn_fachlich ?? d.beginn;
const nachBeginn = (a: Darlehen, b: Darlehen) => {
  const ka = beginnSchluessel(a), kb = beginnSchluessel(b);
  if (!ka && !kb) return a.darlehen_id - b.darlehen_id;
  if (!ka) return 1;
  if (!kb) return -1;
  return ka < kb ? -1 : ka > kb ? 1 : a.darlehen_id - b.darlehen_id;
};
const farbe = (i: number) => "var(--vm-reihe-" + (i % 8 + 1) + ")";
const monat = (s: string) => Number(s.slice(0, 4)) * 12 + Number(s.slice(5, 7)) - 1;
const monatText = (n: number) => String(n % 12 + 1).padStart(2, "0") + "/" + Math.floor(n / 12);
const punktart: Record<Punkt["art"], string> = {
  modell: "Plan (Vergangenheit)",
  prognose: "Prognose",
  gepflegt: "Gepflegt (Datum unbekannt)",
  bestaetigt: "Ablösung bestätigt",
};
const art = (p: Punkt) => punktart[p.art];
const sp = <T,>(kopf: string, zelle: (r: T) => ReactNode, rechts = false): Spalte<T> =>
  ({ kopf, zelle, rechts, breite: "minmax(130px, 1fr)" });

function RestschuldGrafik({ daten, kurz = false }: { daten: FinanzierungsAnalyse; kurz?: boolean }) {
  const heute = monat(daten.stichtag);
  const monate = daten.darlehen.flatMap(d => d.punkte.map(p => monat(p.datum)));
  if (!monate.length) return <p className="text-muted">Keine Restschuldverläufe oder gepflegten Salden verfügbar.</p>;
  const start = Math.min(heute, ...monate), ende = Math.max(heute, ...monate);
  // Dieselbe Reihenfolge wie die Darlehensliste (nachBeginn).
  const schluessel = beginnSchluessel;
  const alle = [...daten.darlehen].sort(nachBeginn);
  const farbeIndex = new Map(alle.map((d, i) => [d.darlehen_id, i]));
  const farbeVon = (d: Darlehen) => farbe(farbeIndex.get(d.darlehen_id) ?? 0);
  const plan = alle.filter(d => d.quelle !== "keiner" && d.punkte.length > 0);
  const einzel = alle.filter(d => d.quelle === "keiner").flatMap(d => d.punkte.map(p => ({ d, p })));
  const maps = plan.map(d => new Map(d.punkte.map(p => [monat(p.datum), p.restschuld])));
  // Je Darlehen und Monat: bekannter Planstand, 0 vor dem Beginn bzw. nach Tilgung oder Ablösung,
  // sonst unbekannt (null). Endet der Plan mit einer Restschuld (Laufzeitende mit Restschuld,
  // endfälliges Darlehen ohne erfasste Rückzahlung, Planbegrenzung), bleibt sie danach bestehen,
  // bis eine Rückzahlung oder Anschlussfinanzierung erfasst ist: fortgeschrieben und als „offen“
  // markiert. Ohne das brach die gestapelte Fläche am ersten solchen Laufzeitende ab.
  const zeilen = Array.from({ length: ende - start + 1 }, (_, i) => {
    const m = start + i;
    const offen = plan.map(() => false);
    const werte = plan.map((d, j) => {
      const erster = d.punkte[0], letzter = d.punkte[d.punkte.length - 1];
      if (m < monat(erster.datum)) {
        const beginn = schluessel(d);
        if (!beginn || m < monat(beginn)) return 0;
      }
      if (m > monat(letzter.datum)) {
        if (letzter.restschuld == null || letzter.restschuld === 0) return letzter.restschuld === 0 ? 0 : null;
        offen[j] = true;
        return letzter.restschuld;
      }
      return maps[j].get(m) ?? null;
    });
    return { m, werte, offen, summe: werte.every(v => v != null) ? werte.reduce<number>((s, v) => s + (v ?? 0), 0) : null };
  });
  const hoechster = Math.max(1, ...zeilen.map(z => z.summe ?? 0), ...einzel.map(z => z.p.restschuld ?? 0),
    ...plan.flatMap(d => d.punkte.map(p => p.restschuld ?? 0)));
  // Achse in vier runden Schritten statt krummer Beträge
  const zehner = 10 ** Math.floor(Math.log10(hoechster / 4));
  const max = 4 * zehner * ([1, 1.5, 2, 2.5, 3, 4, 5, 7.5, 10].find(f => f * zehner * 4 >= hoechster) ?? 10);
  const x = (m: number) => 76 + (ende === start ? 320 : (m - start) / (ende - start) * 650);
  const y = (v: number) => 235 - v / max * 200;
  const ticks = [...new Set([start, ...Array.from({ length: 5 }, (_, i) => Math.round(start + (ende - start) * i / 4)), ende])];
  // Lückenabschnitte: Monate, in denen die Gesamtsumme unbekannt ist; je eine Randspalte erweitert,
  // damit bekannte Einzelverläufe an die gestapelten Flächen anschließen.
  const abschnitte: [number, number][] = [];
  let luecke = -1;
  zeilen.forEach((z, i) => {
    if (z.summe == null) { if (luecke < 0) luecke = i; }
    else if (luecke >= 0) { abschnitte.push([Math.max(0, luecke - 1), i]); luecke = -1; }
  });
  if (luecke >= 0) abschnitte.push([Math.max(0, luecke - 1), zeilen.length - 1]);
  return <figure className="m-0" aria-label="Gestapelte Restschulden laut Plan und einzelne gepflegte Salden">
    <svg viewBox="0 0 760 270" className="w-full" role="img" aria-label="Restschuldverlauf, Prognose ab gestricheltem Stichtag">
      {[0, .25, .5, .75, 1].map(f => <g key={f}><line x1="76" x2="726" y1={y(f * max)} y2={y(f * max)} stroke="var(--vm-diagramm-raster)" />
        <text x="70" y={y(f * max) + 4} textAnchor="end" fill="var(--vm-muted)" fontSize="10">{new Intl.NumberFormat("de-DE", { notation: "compact" }).format(f * max)} €</text></g>)}
      {plan.map((d, j) => zeilen.slice(1).map((b, i) => {
        const a = zeilen[i];
        if (a.summe == null || b.summe == null) return null;
        const unten = (z: typeof a) => z.werte.slice(0, j).reduce<number>((s, v) => s + (v ?? 0), 0);
        const u1 = unten(a), u2 = unten(b);
        const o1 = u1 + (a.werte[j] ?? 0), o2 = u2 + (b.werte[j] ?? 0);
        return <polygon key={d.darlehen_id + "-" + b.m} points={[[x(a.m), y(u1)], [x(a.m), y(o1)], [x(b.m), y(o2)], [x(b.m), y(u2)]].map(p => p.join(",")).join(" ")}
          fill={farbeVon(d)} shapeRendering="crispEdges" fillOpacity={b.offen[j] ? .3 : b.m > heute ? .85 : 1} data-offen={b.offen[j] ? "ja" : undefined}><title>{name(d)}: {formatEUR(b.werte[j])} · {monatText(b.m)}{b.offen[j] ? " (nach Planende offen: Rückzahlung oder Anschluss nicht erfasst)" : d.abgeloest_am && b.m >= monat(d.abgeloest_am) ? " (Ablösung bestätigt)" : b.m > heute ? " (Prognose)" : " (Plan)"}</title></polygon>;
      }))}
      {abschnitte.flatMap(([a, b], ai) => plan.map((d, j) => {
        const laeufe: string[][] = [];
        let akt: string[] = [];
        for (let i = a; i <= b; i++) {
          const v = zeilen[i].werte[j];
          if (v == null) { if (akt.length > 1) laeufe.push(akt); akt = []; }
          else akt.push(x(zeilen[i].m) + "," + y(v));
        }
        if (akt.length > 1) laeufe.push(akt);
        return laeufe.map((l, k) => <polyline key={d.darlehen_id + "-" + ai + "-" + k} points={l.join(" ")} fill="none" stroke={farbeVon(d)} strokeWidth="1.5" />);
      }))}
      {plan.map((d, j) => zeilen.map((z, i) => {
        if (z.summe != null && (zeilen[i - 1]?.summe != null || zeilen[i + 1]?.summe != null)) return null;
        const v = z.werte[j];
        if (v == null) return null;
        if (v === 0) return <circle key={d.darlehen_id + "-" + z.m} cx={x(z.m)} cy={y(0)} r="2.5" fill="none" stroke={farbeVon(d)} strokeWidth="1.5"><title>{name(d)}: 0,00 € (bekannt) · {monatText(z.m)}</title></circle>;
        return <circle key={d.darlehen_id + "-" + z.m} cx={x(z.m)} cy={y(v)} r="3" fill={farbeVon(d)}><title>{name(d)}: {formatEUR(v)} (einzeln, nicht gestapelt) · {monatText(z.m)}</title></circle>;
      }))}
      {einzel.map(({ d, p }) => p.restschuld == null ? null : <circle key={d.darlehen_id + "-" + p.datum} cx={x(monat(p.datum))} cy={y(p.restschuld)} r="5" fill={farbeVon(d)} stroke="var(--vm-ink)" strokeWidth="1.5"><title>{name(d)}: {formatEUR(p.restschuld)} · {art(p)}</title></circle>)}
      <line x1={x(heute)} x2={x(heute)} y1="20" y2="235" stroke="var(--vm-ink)" strokeDasharray="4 4" />
      <text x={x(heute)} y="14" textAnchor={heute === ende ? "end" : "start"} fill="var(--vm-ink)" fontSize="11">Heute</text>
      {ticks.map(m => <text key={m} x={x(m)} y="253" textAnchor="middle" fontSize="10" fill="var(--vm-muted)">{monatText(m)}</text>)}
    </svg>
    <figcaption className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted">
      {alle.flatMap(d => d.quelle !== "keiner" && d.punkte.length > 0
        ? [<span key={d.darlehen_id}><span style={{ color: farbeVon(d) }}>■ </span>{name(d)}</span>]
        : d.punkte.map(p => <span key={d.darlehen_id + "-" + p.datum}><span style={{ color: farbeVon(d) }}>● </span>{name(d)} ({art(p)})</span>))}
    </figcaption>
    {kurz ? <p className="mb-0 mt-2 text-[12.5px] text-muted">Restschuld laut Darlehensplan, ab heute als Prognose.{zeilen.some(z => z.offen.some(Boolean)) && " Stark aufgehellt: nach dem Ende des Plans noch offen, Rückzahlung oder Anschlussfinanzierung ist nicht erfasst."}{abschnitte.length > 0 && " Wo ein Stand fehlt, stehen die Darlehen einzeln als Linien statt gestapelt."}</p> :
    <p className="text-sm text-muted">Flächen: Planstände bis zur bestätigten Ablösung. Prognose: ab dem gestrichelten Stichtag, leicht transparent. Endet ein Plan mit Restschuld (Laufzeitende, endfällig), bleibt sie stark aufgehellt stehen, bis Rückzahlung oder Anschlussfinanzierung erfasst sind. In Lücken (Monatssaldo fehlt) bleibt die Gesamtsumme unbekannt: bekannte Einzelverläufe bleiben als Linie sichtbar, ein bekannter Saldo von 0 € als offener Punkt; fehlende Werte unterbrechen die Linie. Gepflegte Salden werden nicht gestapelt.</p>}
  </figure>;
}

function ZinsbindungGrafik({ daten }: { daten: FinanzierungsAnalyse }) {
  const werte = daten.darlehen.filter(d => d.beginn && d.end_zinsbindung && d.end_zinsbindung >= d.beginn
    && (!d.abgeloest_am || d.end_zinsbindung < d.abgeloest_am)).sort(nachBeginn);
  if (!werte.length) return <p className="text-muted">Keine vollständigen Zinsbindungszeiträume erfasst.</p>;
  const tag = (d: string) => Date.parse(d + "T00:00:00Z");
  const heute = tag(daten.stichtag);
  const start = Math.min(heute, ...werte.map(d => tag(d.beginn!)));
  const ende = Math.max(heute, ...werte.map(d => tag(d.end_zinsbindung!)));
  const pos = (t: number) => (t - start) / Math.max(1, ende - start) * 100;
  return <figure className="m-0" aria-label="Zinsbindungs-Zeitstrahl, nach Laufzeitbeginn sortiert">
    <div className="flex justify-between text-xs text-muted"><span>{formatDatum(new Date(start).toISOString())}</span><span>{formatDatum(new Date(ende).toISOString())}</span></div>
    {werte.map(d => <div key={d.darlehen_id} className="my-3">
      <div className="flex flex-wrap justify-between gap-2 text-sm"><span>{name(d)}</span><span>{formatDatum(d.end_zinsbindung)} · {d.zinssatz == null ? "–" : formatBetrag(d.zinssatz) + " %"}</span></div>
      <div className="relative h-4 rounded bg-raised border border-line">
        <div className="absolute h-full rounded" style={{ left: pos(tag(d.beginn!)) + "%", width: Math.max(.3, pos(tag(d.end_zinsbindung!)) - pos(tag(d.beginn!))) + "%", background: "var(--vm-reihe-1)" }} />
        <div className="absolute h-full border-l-2 border-dashed border-ink" style={{ left: pos(heute) + "%" }} title="Heute" />
      </div>
    </div>)}
    <figcaption className="text-sm text-muted">Beginn: Laufzeitbeginn (kein separates Zinsbindungsbeginn-Feld). Gestrichelte Markierung: heute. Unvollständige Zeiträume stehen in der Tabelle.</figcaption>
  </figure>;
}

const bindungsSpalten = [
  sp<Darlehen>("Darlehen", name), sp<Darlehen>("Beginn", d => formatDatum(d.beginn)),
  sp<Darlehen>("Zinsbindungsende", d => formatDatum(d.end_zinsbindung)),
  sp<Darlehen>("Zins", d => d.zinssatz == null ? "–" : formatBetrag(d.zinssatz) + " %", true),
  sp<Darlehen>("Restschuld am Ende (Plan)", d => formatEUR(d.restschuld_bindungsende), true),
];
const restSpalten = [
  sp<{d: Darlehen; p: Punkt}>("Darlehen", r => name(r.d)),
  sp<{d: Darlehen; p: Punkt}>("Stichtag", r => formatDatum(r.p.datum)),
  sp<{d: Darlehen; p: Punkt}>("Restschuld", r => formatEUR(r.p.restschuld), true),
  sp<{d: Darlehen; p: Punkt}>("Basis", r => art(r.p)),
];
const ltvSpalten = [
  sp<Ltv>("Objekt", r => r.name), sp<Ltv>("Restschuld", r => formatEUR(r.restschuld), true),
  sp<Ltv>("Wertbasis (LTV)", r => formatEUR(r.wert), true), sp<Ltv>("LTV", r => <LtvWert ltv={r.ltv} quelle={r.ltv_quelle} details={r.ltv_details} />, true),
  sp<Ltv>("Bewertungsdatum / Methode", r => <>{r.bewertungen.map(b => <div key={b.bewertung_id}>{formatDatum(b.datum)} · {b.methode}{b.veraltet ? " · veraltet" : ""}</div>)}</>),
  sp<Ltv>("Hinweise", r => r.hinweise.join(" ")),
];
type Sicht = "zahlungsfluss" | "kaltmiete";
const SICHT_NAME: Record<Sicht, string> = { zahlungsfluss: "Zahlungsfluss", kaltmiete: "Nettokaltmiete" };
const dscrWert = (r: Dscr, s: Sicht) => s === "zahlungsfluss" ? r.dscr_zahlungsfluss : r.dscr_kaltmiete;
const dscrSpalten = (s: Sicht) => [
  sp<Dscr>("Jahr", r => r.jahr + (r.vollstaendiges_jahr ? "" : " (bis " + formatDatum(r.bis) + ")")),
  sp<Dscr>(s === "zahlungsfluss" ? "Zahlungen der Mieter" : "Kalt- und Stellplatzmiete",
    r => formatEUR(s === "zahlungsfluss" ? r.einnahmen_zahlungsfluss : r.einnahmen_kaltmiete), true),
  sp<Dscr>(s === "zahlungsfluss" ? "Ausgaben (ohne Finanzierung)" : "Nicht umlagefähige Ausgaben",
    r => formatEUR(s === "zahlungsfluss" ? r.ausgaben_zahlungsfluss : r.ausgaben_kaltmiete), true),
  sp<Dscr>("Kapitaldienst Ist", r => formatEUR(r.kapitaldienst), true),
  sp<Dscr>("Sondertilgungen (herausgerechnet)", r => formatEUR(r.sondertilgungen), true),
  sp<Dscr>("DSCR", r => formatBetrag(dscrWert(r, s)), true),
  sp<Dscr>("Hinweise", r => r.hinweise.join(" ")),
];

export default function FinanzierungsPanel({ immobilieId }: { immobilieId: number | null }) {
  const q = useFinanzierungsAnalyse(immobilieId);
  const [restTabelle, setRestTabelle] = useState(false);
  const [bindungTabelle, setBindungTabelle] = useState(false);
  const [sicht, setSicht] = useState<Sicht>("zahlungsfluss");
  if (q.isPending) return <Panel titel="Finanzierungsübersicht"><Laden /></Panel>;
  if (q.isError) return <Panel titel="Finanzierungsübersicht"><FehlerAnzeige fehler={q.error} erneut={() => q.refetch()} /></Panel>;
  const d = q.data, g = d.gesamt;
  const letztes = d.dscr.filter(r => r.vollstaendiges_jahr).at(-1);
  const stand = "Stichtag " + formatDatum(d.stichtag);
  return <Panel titel="Finanzierungsübersicht">
    <div className="flex flex-col gap-4 px-4 pb-4">
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Kennzahl label="Beleihungsquote (LTV)" wert={<LtvWert ltv={g.ltv} quelle={g.ltv_quelle} details={g.ltv_details} />} hinweis={stand + " · LTV-Quelle: " + (g.ltv_quelle ? { ertragswert: "Ertragswert", gutachten: "Gutachten", bewertung: "Bewertung", kaufpreis: "Kaufpreis" }[g.ltv_quelle] ?? g.ltv_quelle : "–") + (g.bewertungsdatum ? " · Bewertung: " + formatDatum(g.bewertungsdatum) : "") + (g.veraltet ? " · veraltet" : "")} />
        <Kennzahl label={"DSCR " + (letztes?.jahr ?? "–") + " · " + SICHT_NAME[sicht]} wert={formatBetrag(letztes ? dscrWert(letztes, sicht) : null)}
          hinweis={"Stand " + formatDatum(letztes?.bis) + " · Ist-Werte, Sicht umschaltbar unten"} />
        <Kennzahl label="Restschuld gesamt" wert={formatEUR(g.restschuld)} hinweis={stand + " · Plan / gepflegte Salden"} />
        <Kennzahl label="Nächste auslaufende Zinsbindung" wert={formatDatum(d.naechste_zinsbindung)} hinweis={stand} />
      </div>
      {g.hinweise.map(h => <Hinweis key={h} art="warnung">{h}</Hinweis>)}
      <Panel titel="Restschuldverlauf" aktionen={<Button groesse="klein" variante="leise" aria-pressed={restTabelle} onClick={() => setRestTabelle(!restTabelle)}>{restTabelle ? "Restschuld-Diagramm" : "Restschuld-Tabelle"}</Button>}>
        <div className="px-3 pb-3">{restTabelle ? <Tabelle spalten={restSpalten} zeilen={d.darlehen.flatMap(d => d.punkte.map(p => ({ d, p })))} schluessel={r => r.d.darlehen_id + "-" + r.p.datum} mindestbreite={520} /> : <RestschuldGrafik daten={d} />}</div>
        {d.darlehen.flatMap(r => r.hinweise.map(h => <p key={r.darlehen_id + h} className="mx-3 text-xs text-muted">{name(r)}: {h}</p>))}
      </Panel>
      <Panel titel="Zinsbindungen" aktionen={<Button groesse="klein" variante="leise" aria-pressed={bindungTabelle} onClick={() => setBindungTabelle(!bindungTabelle)}>{bindungTabelle ? "Zinsbindungs-Zeitstrahl" : "Zinsbindungs-Tabelle"}</Button>}>
        <div className="px-3 pb-3">{bindungTabelle ? <Tabelle spalten={bindungsSpalten} zeilen={d.darlehen} schluessel={r => r.darlehen_id} mindestbreite={650} /> : <ZinsbindungGrafik daten={d} />}</div>
      </Panel>
      <Panel titel="Beleihungsquote je Objekt"><Tabelle spalten={ltvSpalten} zeilen={d.objekte} schluessel={r => r.immobilie_id ?? "gesamt"} mindestbreite={850} /></Panel>
      <Panel titel="Kapitaldienstdeckung je Kalenderjahr (DSCR)" aktionen={
        <div className="flex gap-1" role="group" aria-label="DSCR-Sicht">
          {(["zahlungsfluss", "kaltmiete"] as const).map(s => <Button key={s} groesse="klein" variante={sicht === s ? "sekundaer" : "leise"}
            aria-pressed={sicht === s} onClick={() => setSicht(s)}>{SICHT_NAME[s]}</Button>)}
        </div>}>
        <Tabelle spalten={dscrSpalten(sicht)} zeilen={d.dscr} schluessel={r => r.jahr} mindestbreite={1050} />
        <div className="px-3 py-3"><Hinweis art="info">{sicht === "zahlungsfluss" ? d.definition_zahlungsfluss : d.definition_kaltmiete}</Hinweis></div>
      </Panel>
      {d.hinweise.map(h => <Hinweis key={h} art="info">{h}</Hinweis>)}
    </div>
  </Panel>;
}

const mitPlan = (r: Dscr, s: Sicht) => s === "zahlungsfluss" ? r.dscr_zahlungsfluss_mit_plan : r.dscr_kaltmiete_mit_plan;

/** Nur Jahre mit Ergebnis; nicht erfasste Raten kommen gekennzeichnet aus dem Darlehensplan. */
function Kapitaldienstdeckung({ daten, sicht }: { daten: FinanzierungsAnalyse; sicht: Sicht }) {
  const jahre = daten.dscr.filter(r => mitPlan(r, sicht) != null);
  const fluss = sicht === "zahlungsfluss";
  const ausPlan = (r: Dscr) => r.kapitaldienst == null;
  if (!jahre.length) return <p className="m-0 px-4 pb-4 text-sm text-muted">Noch kein Jahr mit erfassten Mieten und bekannten Darlehensraten.</p>;
  const unzugeordnet = fluss ? [] : jahre.flatMap(r => r.hinweise.filter(h => h.startsWith("Nettokaltmiete:")).map(h => `${r.jahr}: ${h.replace("Nettokaltmiete: ", "")}`));
  const spalten: Spalte<Dscr>[] = [
    sp("Jahr", r => r.jahr + (r.vollstaendiges_jahr ? "" : " (bis " + formatDatum(r.bis) + ")")),
    sp(fluss ? "Zahlungen der Mieter" : "Kalt- und Stellplatzmiete", r => formatEUR(fluss ? r.einnahmen_zahlungsfluss : r.einnahmen_kaltmiete), true),
    sp(fluss ? "Ausgaben ohne Finanzierung" : "Nicht umlagefähige Ausgaben", r => formatEUR(fluss ? r.ausgaben_zahlungsfluss : r.ausgaben_kaltmiete), true),
    sp("Zins und Tilgung", r => formatEUR(r.kapitaldienst_mit_plan) + (ausPlan(r) ? " *" : ""), true),
    ...(jahre.some(r => r.sondertilgungen) ? [sp<Dscr>("Sondertilgungen (nicht enthalten)", r => formatEUR(r.sondertilgungen), true)] : []),
    sp("DSCR", r => <strong>{formatBetrag(mitPlan(r, sicht))}</strong>, true),
  ];
  return <>
    <Tabelle spalten={spalten} zeilen={jahre} schluessel={r => r.jahr} mindestbreite={spalten.length * 130} />
    <div className="flex flex-col gap-1 px-4 py-3 text-[12.5px] text-muted">
      <p className="m-0">DSCR = ({fluss ? "Zahlungen der Mieter − Ausgaben" : "Miete − nicht umlagefähige Ausgaben"}) ÷ (Zins und Tilgung). Über 1 decken die Einnahmen die Raten.</p>
      {jahre.some(ausPlan) && <p className="m-0">* Nicht erfasste Raten sind aus dem Darlehensplan ergänzt.</p>}
      {unzugeordnet.map(h => <p key={h} className="m-0">{h}</p>)}
    </div>
  </>;
}

/** Einzelne Grafiken für die Finanzierungsseite. */
export function FinanzierungsGrafik({ art }: { art: "restschuld" | "zinsbindung" | "dscr" }) {
  const q = useFinanzierungsAnalyse(null);
  const [tabelle, setTabelle] = useState(false);
  const [sicht, setSicht] = useState<Sicht>("zahlungsfluss");
  const titel = { restschuld: "Restschuldverlauf", zinsbindung: "Zinsbindungen", dscr: "Kapitaldienstdeckung (DSCR)" }[art];
  if (q.isPending) return <Panel titel={titel}><Laden /></Panel>;
  if (q.isError) return <Panel titel={titel}><FehlerAnzeige fehler={q.error} erneut={() => q.refetch()} /></Panel>;
  const d = q.data;
  const aktionen = art === "dscr"
    ? <div className="flex gap-1" role="group" aria-label="DSCR-Sicht">{(["zahlungsfluss", "kaltmiete"] as const).map(s => <Button key={s} groesse="klein"
        variante={sicht === s ? "sekundaer" : "leise"} aria-pressed={sicht === s} onClick={() => setSicht(s)}>{SICHT_NAME[s]}</Button>)}</div>
    : <Button groesse="klein" variante="leise" aria-pressed={tabelle} onClick={() => setTabelle(!tabelle)}>{tabelle ? "Diagramm" : "Tabelle"}</Button>;
  return <Panel titel={titel} aktionen={aktionen}>
    {art === "dscr" ? <Kapitaldienstdeckung daten={d} sicht={sicht} />
      : <div className="px-4 pb-4">{art === "restschuld"
        ? tabelle ? <Tabelle spalten={restSpalten} zeilen={d.darlehen.flatMap(d => d.punkte.map(p => ({ d, p })))} schluessel={r => r.d.darlehen_id + "-" + r.p.datum} mindestbreite={520} /> : <RestschuldGrafik daten={d} kurz />
        : tabelle ? <Tabelle spalten={bindungsSpalten} zeilen={d.darlehen} schluessel={r => r.darlehen_id} mindestbreite={650} /> : <ZinsbindungGrafik daten={d} />}</div>}
  </Panel>;
}
