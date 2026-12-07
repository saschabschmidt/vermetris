// Rendite-Kennzahlen (5.4): bezogen auf die Anschaffungskosten inkl. Nebenkosten.
import { useState } from "react";
import { Link } from "react-router-dom";
import { Auswahl, Betrag, FehlerAnzeige, Hinweis, Laden, Panel } from "../design";
import { portfolioBerichtUrl, useKennzahlen } from "../api/kennzahlen";
import type { KennzahlWerte } from "../api/kennzahlen";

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

export function RenditeObjekt({ immobilieId }: { immobilieId: number }) {
  const [jahr, setJahr] = useState(new Date().getFullYear() - 1);
  const q = useKennzahlen(jahr);
  const k = q.data?.objekte.find((o) => o.immobilie_id === immobilieId);
  return (
    <Panel titel="Rendite" aktionen={<JahrWahl jahr={jahr} setJahr={setJahr} />}>
      <div className="flex flex-col gap-3 px-4 pb-4">
        {q.isPending ? <Laden /> : q.isError ? <FehlerAnzeige fehler={q.error} erneut={() => q.refetch()} /> : k ? (
          <>
            <Werte k={k} />
            {k.hinweise.map((h) => <Hinweis key={h} art="warnung">{h}</Hinweis>)}
            <Definitionen />
          </>
        ) : null}
      </div>
    </Panel>
  );
}

export function RenditePortfolio() {
  const [jahr, setJahr] = useState(new Date().getFullYear() - 1);
  const q = useKennzahlen(jahr);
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
            {q.data.objekte.length > 1 ? (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[600px] border-collapse text-sm" aria-label="Rendite je Objekt">
                  <thead className="text-left text-[12.5px] text-muted">
                    <tr><th className="py-1.5 pr-3">Objekt</th><th className="py-1.5 pr-3 text-right">Brutto</th><th className="py-1.5 pr-3 text-right">Netto</th><th className="py-1.5 pr-3 text-right">EK-Rendite</th><th className="py-1.5 text-right">DSCR</th></tr>
                  </thead>
                  <tbody className="font-mono">
                    {q.data.objekte.map((o) => (
                      <tr key={o.immobilie_id} className="border-t border-line-soft">
                        <td className="py-1.5 pr-3 font-sans"><Link to={`/objekte/${o.immobilie_id}`} className="text-ink no-underline hover:underline">{o.name}</Link></td>
                        <td className="py-1.5 pr-3 text-right">{p(o.bruttorendite)}</td><td className="py-1.5 pr-3 text-right">{p(o.nettorendite)}</td>
                        <td className="py-1.5 pr-3 text-right">{p(o.ek_rendite)}</td><td className="py-1.5 text-right">{f(o.dscr)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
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
