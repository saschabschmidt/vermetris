// Rendite-Kennzahlen je Einheit, Erwerb, Objekt und Portfolio: bezogen auf die Anschaffungskosten inkl. Nebenkosten.
import { useState } from "react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Auswahl, Betrag, Button, FehlerAnzeige, Hinweis, Laden, Panel } from "../design";
import { portfolioBerichtUrl, useKennzahlen } from "../api/kennzahlen";
import type { Kennzahlen, KennzahlWerte } from "../api/kennzahlen";
import { einheitName, useEinheiten } from "../api/stammdaten";
import type { Einheit } from "../api/stammdaten";

function p(wert: number | null | undefined): string {
  return wert === null || wert === undefined ? "–" : `${(wert * 100).toLocaleString("de-DE", { minimumFractionDigits: 1, maximumFractionDigits: 1 })} %`;
}
function f(wert: number | null | undefined): string {
  return wert === null || wert === undefined ? "–" : wert.toLocaleString("de-DE", { minimumFractionDigits: 1, maximumFractionDigits: 2 });
}

function Werte({ k }: { k: KennzahlWerte }) {
  const zeilen: [string, string][] = [
    ["Bruttomietrendite", p(k.bruttorendite)],
    ["Nettomietrendite", p(k.nettorendite)],
    ["Kaufpreisfaktor", f(k.kaufpreisfaktor)],
    ["Eigenkapitalrendite", p(k.ek_rendite)],
    ["EK-Rendite mit Tilgung", p(k.ek_rendite_mit_tilgung)],
    ["Kapitaldienstdeckung (DSCR)", f(k.dscr)],
  ];
  return (
    <div className="flex flex-col gap-3">
      <div className="grid grid-cols-[repeat(auto-fit,minmax(150px,1fr))] gap-3 text-sm" role="group" aria-label="Renditen">
        {zeilen.map(([l, w]) => (
          <div key={l} className="flex flex-col"><span className="text-[12.5px] text-muted">{l}</span><span className="font-mono text-[15px]">{w}</span></div>
        ))}
      </div>
      <div className="flex flex-wrap gap-x-6 gap-y-1 text-[13px] text-muted">
        <span>Anschaffungskosten <Betrag wert={k.anschaffungskosten} waehrung /></span>
        <span>Eigenkapital <Betrag wert={k.eigenkapital} waehrung /></span>
        <span>Soll-Kaltmiete <Betrag wert={k.soll_kaltmiete} waehrung /></span>
        <span>Bewirtschaftungskosten <Betrag wert={k.bewirtschaftungskosten} waehrung /></span>
        <span>Kapitaldienst <Betrag wert={k.kapitaldienst} waehrung /></span>
        {k.tilgungsersatz ? <span>Beiträge zum Tilgungsersatz <Betrag wert={k.tilgungsersatz} waehrung /></span> : null}
        <span>Cashflow <Betrag wert={k.cashflow} waehrung /></span>
      </div>
    </div>
  );
}

function Definitionen() {
  return (
    <details className="text-[12.5px] text-muted">
      <summary className="cursor-pointer">Wie werden die Kennzahlen berechnet?</summary>
      <ul className="m-0 mt-1 flex flex-col gap-0.5 pl-4">
        <li>Basis: Anschaffungskosten = Kaufpreis plus Nebenkosten der Erwerbe; Eigenkapital = Anschaffungskosten minus Darlehensbeträge.</li>
        <li>Bruttomietrendite = Soll-Kaltmiete (mit Stellplätzen) / Basis.</li>
        <li>Nettomietrendite = (Soll-Kaltmiete − nicht umlagefähige Bewirtschaftungskosten ohne Finanzierungskosten) / Basis.</li>
        <li>Kaufpreisfaktor = Basis / Soll-Kaltmiete (nur für volle Jahre).</li>
        <li>Eigenkapitalrendite = Cashflow nach Kapitaldienst / Eigenkapital; mit Tilgung zusätzlich die planmäßige Tilgung.</li>
        <li>DSCR = (Einnahmen − Bewirtschaftungskosten) / (Zinsen + Tilgung laut Darlehensplan).</li>
        <li>Je Einheit und je Erwerb zählen Beträge mit Einheitsbezug voll. Darlehen für mehrere Einheiten teilen sich nach Kaufpreisanteil auf, gemeinsame Kosten des Hauses nach Wohnfläche.</li>
        <li>Im laufenden Jahr gelten die Werte bis heute, ohne Hochrechnung.</li>
      </ul>
    </details>
  );
}

function JahrWahl({ jahr, setJahr }: { jahr: number; setJahr: (j: number) => void }) {
  const aktuell = new Date().getFullYear();
  return (
    <Auswahl aria-label="Jahr der Rendite" value={jahr} onChange={(e) => setJahr(Number(e.target.value))} className="h-8 w-24 text-[13px]">
      {[0, 1, 2, 3, 4].map((d) => <option key={d} value={aktuell - d}>{aktuell - d}</option>)}
    </Auswahl>
  );
}

type TabellenZeile = { key: string; name: ReactNode; k: KennzahlWerte };

function RenditeTabelle({ titel, kopf, zeilen }: { titel: string; kopf: string; zeilen: TabellenZeile[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[600px] border-collapse text-sm" aria-label={titel}>
        <thead className="text-left text-[12.5px] text-muted">
          <tr><th className="py-1.5 pr-3">{kopf}</th><th className="py-1.5 pr-3 text-right">Brutto</th><th className="py-1.5 pr-3 text-right">Netto</th><th className="py-1.5 pr-3 text-right">EK-Rendite</th><th className="py-1.5 pr-3 text-right">DSCR</th><th className="py-1.5 text-right">Cashflow</th></tr>
        </thead>
        <tbody className="font-mono">
          {zeilen.map(({ key, name, k }) => (
            <tr key={key} className="border-t border-line-soft">
              <td className="py-1.5 pr-3 font-sans">{name}</td>
              <td className="py-1.5 pr-3 text-right">{p(k.bruttorendite)}</td><td className="py-1.5 pr-3 text-right">{p(k.nettorendite)}</td>
              <td className="py-1.5 pr-3 text-right">{p(k.ek_rendite)}</td><td className="py-1.5 pr-3 text-right">{f(k.dscr)}</td>
              <td className="py-1.5 text-right"><Betrag wert={k.cashflow} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const LINK = "text-ink no-underline hover:underline";

function einheitZeilen(d: Kennzahlen, einheiten: Einheit[], immobilieId?: number): TabellenZeile[] {
  return d.einheiten
    .filter((k) => !k.nur_angemietet && (immobilieId === undefined || k.immobilie_id === immobilieId))
    .map((k) => {
      const objekt = immobilieId === undefined ? d.objekte.find((o) => o.immobilie_id === k.immobilie_id)?.name : undefined;
      return {
        key: `einheit-${k.einheit_id}`, k,
        name: <><Link to={`/einheiten/${k.einheit_id}`} className={LINK}>{einheitName(einheiten.find((e) => e.id === k.einheit_id))}</Link>{objekt ? <span className="text-muted"> · {objekt}</span> : null}</>,
      };
    });
}

export function RenditeEinheit({ einheitId }: { einheitId: number }) {
  const [jahr, setJahr] = useState(new Date().getFullYear() - 1);
  const q = useKennzahlen(jahr);
  const k = q.data?.einheiten.find((e) => e.einheit_id === einheitId);
  const erwerb = q.data?.erwerbe.find((e) => e.erwerb_id === k?.erwerb_id);
  return (
    <Panel titel="Rendite" aktionen={<JahrWahl jahr={jahr} setJahr={setJahr} />}>
      <div className="flex flex-col gap-3 px-4 pb-4">
        {q.isPending ? <Laden /> : q.isError ? <FehlerAnzeige fehler={q.error} erneut={() => q.refetch()} /> : k ? (
          <>
            {k.nur_angemietet ? null : <Werte k={k} />}
            {k.hinweise.map((h) => <Hinweis key={h} art="info">{h}</Hinweis>)}
            {erwerb && erwerb.einheit_ids.length > 1 ? (
              <RenditeTabelle titel="Rendite des Erwerbs" kopf="Ganzer Erwerb" zeilen={[{ key: "erwerb", k: erwerb, name: <><Link to={`/erwerbe/${erwerb.erwerb_id}`} className={LINK}>{erwerb.name}</Link> ({erwerb.einheit_ids.length} Einheiten)</> }]} />
            ) : null}
            {k.nur_angemietet ? null : <Definitionen />}
          </>
        ) : null}
      </div>
    </Panel>
  );
}

export function RenditeErwerb({ erwerbId }: { erwerbId: number }) {
  const [jahr, setJahr] = useState(new Date().getFullYear() - 1);
  const q = useKennzahlen(jahr);
  const k = q.data?.erwerbe.find((e) => e.erwerb_id === erwerbId);
  const einheiten = useEinheiten();
  const zeilen = q.data && k ? einheitZeilen({ ...q.data, einheiten: q.data.einheiten.filter((e) => e.erwerb_id === erwerbId) }, einheiten.data ?? []) : [];
  return (
    <Panel titel="Rendite" aktionen={<JahrWahl jahr={jahr} setJahr={setJahr} />}>
      <div className="flex flex-col gap-3 px-4 pb-4">
        {q.isPending ? <Laden /> : q.isError ? <FehlerAnzeige fehler={q.error} erneut={() => q.refetch()} /> : k ? (
          <>
            <Werte k={k} />
            {k.hinweise.map((h) => <Hinweis key={h} art="info">{h}</Hinweis>)}
            {zeilen.length > 1 ? <RenditeTabelle titel="Rendite je Einheit" kopf="Einheit" zeilen={zeilen} /> : null}
            <Definitionen />
          </>
        ) : <p className="m-0 text-[13px] text-muted">Für {jahr} gibt es zu diesem Erwerb noch keine Werte.</p>}
      </div>
    </Panel>
  );
}

export function RenditeObjekt({ immobilieId }: { immobilieId: number }) {
  const [jahr, setJahr] = useState(new Date().getFullYear() - 1);
  const q = useKennzahlen(jahr);
  const k = q.data?.objekte.find((o) => o.immobilie_id === immobilieId);
  const einheiten = useEinheiten();
  const zeilen = q.data ? einheitZeilen(q.data, einheiten.data ?? [], immobilieId) : [];
  return (
    <Panel titel="Rendite" aktionen={<JahrWahl jahr={jahr} setJahr={setJahr} />}>
      <div className="flex flex-col gap-3 px-4 pb-4">
        {q.isPending ? <Laden /> : q.isError ? <FehlerAnzeige fehler={q.error} erneut={() => q.refetch()} /> : k ? (
          <>
            <Werte k={k} />
            {zeilen.length > 1 ? <RenditeTabelle titel="Rendite je Einheit" kopf="Einheit" zeilen={zeilen} /> : null}
            {k.hinweise.map((h) => <Hinweis key={h} art="warnung">{h}</Hinweis>)}
            <Definitionen />
          </>
        ) : null}
      </div>
    </Panel>
  );
}

/** Bis zu zwei Einheiten mit Namen, sonst die Anzahl. */
function erwerbInhalt(ids: number[], einheiten: Einheit[]): string {
  return ids.length > 2 ? `${ids.length} Einheiten` : ids.map((id) => einheitName(einheiten.find((e) => e.id === id))).join(", ");
}

type Sicht = "erwerb" | "einheit" | "objekt";
const SICHTEN: [Sicht, string][] = [["erwerb", "Erwerb"], ["einheit", "Einheit"], ["objekt", "Objekt"]];

export function RenditePortfolio() {
  const [jahr, setJahr] = useState(new Date().getFullYear() - 1);
  const [sicht, setSicht] = useState<Sicht>("erwerb");
  const q = useKennzahlen(jahr);
  const einheiten = useEinheiten();
  const d = q.data;
  const zeilen: Record<Sicht, TabellenZeile[]> = {
    erwerb: (d?.erwerbe ?? []).map((k) => ({ key: `erwerb-${k.erwerb_id}`, k, name: <><Link to={`/erwerbe/${k.erwerb_id}`} className={LINK}>{k.name}</Link><span className="text-muted"> · {erwerbInhalt(k.einheit_ids, einheiten.data ?? [])}</span></> })),
    einheit: d ? einheitZeilen(d, einheiten.data ?? []) : [],
    objekt: (d?.objekte ?? []).map((k) => ({ key: `objekt-${k.immobilie_id}`, k, name: <Link to={`/objekte/${k.immobilie_id}`} className={LINK}>{k.name}</Link> })),
  };
  return (
    <Panel
      titel="Rendite"
      aktionen={
        <span className="flex items-center gap-3">
          <a href={portfolioBerichtUrl(jahr)} target="_blank" rel="noreferrer" className="text-[13px] text-accent-text underline">Portfoliobericht (PDF)</a>
          <JahrWahl jahr={jahr} setJahr={setJahr} />
        </span>
      }
    >
      <div className="flex flex-col gap-3 px-4 pb-4">
        {q.isPending ? <Laden /> : q.isError ? <FehlerAnzeige fehler={q.error} erneut={() => q.refetch()} /> : (
          <>
            <Werte k={q.data.summe} />
            {SICHTEN.some(([s]) => zeilen[s].length > 1) ? (
              <div className="flex flex-col gap-2">
                <div className="flex flex-wrap gap-1" role="group" aria-label="Rendite aufteilen nach">
                  {SICHTEN.map(([s, name]) => <Button key={s} groesse="klein" variante={sicht === s ? "sekundaer" : "leise"} aria-pressed={sicht === s} onClick={() => setSicht(s)}>{name}</Button>)}
                </div>
                {zeilen[sicht].length
                  ? <RenditeTabelle titel={`Rendite je ${SICHTEN.find(([s]) => s === sicht)![1]}`} kopf={SICHTEN.find(([s]) => s === sicht)![1]} zeilen={zeilen[sicht]} />
                  : <p className="m-0 text-[13px] text-muted">Bis zum Ende des Zeitraums ist kein Erwerb erfasst.</p>}
              </div>
            ) : null}
            {q.data.hinweise.map((h) => <Hinweis key={h} art="warnung">{h}</Hinweis>)}
            <Definitionen />
          </>
        )}
      </div>
    </Panel>
  );
}
