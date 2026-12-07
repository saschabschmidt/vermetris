import type { ReactNode } from "react";
import type { Aufstellung } from "../api/q5";
import { Betrag } from "../design";
import { fokusQ5, offen, schritte } from "./q5JahresablaufHelfer";

export function Q5Schritt({ nr, children }: { nr: number; children: ReactNode }) {
  return <section aria-labelledby={"q5-titel-" + nr} className="grid gap-3 scroll-mt-4" id={"q5-schritt-" + nr} tabIndex={-1}>
    <h2 id={"q5-titel-" + nr} className="font-semibold text-ink">{nr}. {schritte[nr - 1]}</h2>
    {children}
  </section>;
}

export function Q5Leiste({ a, empfohlen, kreisGewaehlt }: { a?: Aufstellung; empfohlen: number; kreisGewaehlt: boolean }) {
  const offenAnzahl = a?.pruefliste.filter(offen).length ?? 0;
  const geklaert = (a?.pruefliste.length ?? 0) - offenAnzahl;
  const offenBetrag = a?.pruefliste.reduce((sum, p) =>
    sum + p.zuordnungen.filter(z => z.eigentuemer_id === null).reduce((s, z) => s + Math.abs(Math.round(Number(z.betrag) * 100)), 0), 0) ?? 0;
  return <nav aria-label="Jahresablauf" className="rounded-xl border border-line bg-surface p-3 grid gap-3">
    <ol className="grid gap-1 sm:grid-cols-2 xl:grid-cols-7">{schritte.map((s, i) =>
      <li key={s}><button type="button" aria-current={empfohlen === i + 1 ? "step" : undefined} disabled={i > 0 && (!kreisGewaehlt || (i > 1 && !a))}
        onClick={() => fokusQ5("q5-schritt-" + (i + 1))}
        className={"w-full rounded-lg border px-2 py-2 text-left text-sm focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-50 " +
          (empfohlen === i + 1 ? "border-accent text-accent-text font-semibold" : "border-line text-ink")}>
        {i + 1}. {s}
      </button></li>)}</ol>
    <div role="status" aria-live="polite" className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
      <span className="font-semibold">Empfohlen: {schritte[empfohlen - 1]}</span>
      {a ? <><span>{offenAnzahl} offene Posten</span><span>{geklaert} zugeordnete Posten (geklärt in der Zuordnung)</span>
        {offenAnzahl > 0 ? <span>Unbestimmt (Betragssumme, ohne Vorzeichen): <Betrag wert={offenBetrag / 100} waehrung /></span> : null}
        <span className="text-muted">Zugeordnet bedeutet noch nicht fachlich bestätigt.</span></> : <span>Bitte Kreis und Steuerjahr wählen.</span>}
    </div>
  </nav>;
}
