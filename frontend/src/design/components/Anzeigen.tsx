import type { ReactNode } from "react";
import { formatBetrag, formatDatum, formatEUR } from "../format";

type BetragProps = {
  wert: number | null | undefined;
  /** Mit Währungszeichen ("1.234,50 €") statt nur Zahl ("1.234,50"). */
  waehrung?: boolean;
  className?: string;
};

/** Geldbetrag in Festbreitenschrift, rechtsbündig ausrichtbar. */
export function Betrag({ wert, waehrung = false, className = "" }: BetragProps) {
  return <span className={`font-mono tabular-nums ${className}`}>{waehrung ? formatEUR(wert) : formatBetrag(wert)}</span>;
}

/** Datum aus ISO-Text ("2026-11-21") als "21.11.2026". */
export function Datum({ iso, className = "" }: { iso: string | null | undefined; className?: string }) {
  return <time dateTime={iso ?? undefined} className={`font-mono tabular-nums ${className}`}>{formatDatum(iso)}</time>;
}

/** Kennzahl-Kachel: Bezeichnung, Wert, optionale Erläuterung. */
export function Kennzahl({ label, wert, hinweis }: { label: string; wert: ReactNode; hinweis?: ReactNode }) {
  return (
    <div className="flex flex-col gap-1 rounded-xl border border-line bg-surface px-4 py-3.5">
      <span className="text-[12.5px] text-muted">{label}</span>
      <span className="font-mono text-xl font-semibold tabular-nums text-ink">{wert}</span>
      {hinweis ? <span className="text-[12.5px] text-muted">{hinweis}</span> : null}
    </div>
  );
}

/** Fortschrittsbalken 0–100. */
export function Fortschritt({ wert, label }: { wert: number; label: string }) {
  const begrenzt = Math.max(0, Math.min(100, wert));
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(begrenzt)}
      className="h-1.5 overflow-hidden rounded-full bg-track"
    >
      <div className="h-full rounded-full bg-accent" style={{ width: `${begrenzt}%` }} />
    </div>
  );
}

type HinweisArt = "info" | "warnung" | "fehler" | "erfolg";

const hinweisFarben: Record<HinweisArt, string> = {
  info: "text-info",
  warnung: "text-warn",
  fehler: "text-danger",
  erfolg: "text-ok",
};

/** Hinweis im Seitenfluss, z. B. Validierungsfehler aus der API. */
export function Hinweis({ art = "info", titel, children }: { art?: HinweisArt; titel?: string; children: ReactNode }) {
  return (
    <div role={art === "fehler" ? "alert" : "status"} className="flex gap-3 rounded-lg border border-line bg-raised px-4 py-3 text-sm text-ink">
      <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" className={`mt-0.5 shrink-0 ${hinweisFarben[art]}`}>
        <circle cx="8" cy="8" r="7" fill="none" stroke="currentColor" strokeWidth="1.5" />
        <path d="M8 4.5v4.5M8 11.2v.3" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
      </svg>
      <div className="flex flex-col gap-0.5">
        {titel ? <span className="font-semibold">{titel}</span> : null}
        <span>{children}</span>
      </div>
    </div>
  );
}
