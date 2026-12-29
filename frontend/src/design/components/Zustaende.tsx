import type { ReactNode } from "react";
import { Button } from "./Button";
import { Hinweis } from "./Anzeigen";
import { useSeitentitelMerken } from "../../lib/verlauf";

/** Ladeanzeige im Seitenfluss; für Screenreader angekündigt. */
export function Laden({ text = "Wird geladen …" }: { text?: string }) {
  return (
    <div role="status" aria-live="polite" className="flex items-center gap-3 px-4 py-6 text-sm text-muted">
      <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" className="animate-spin text-accent">
        <circle cx="8" cy="8" r="6.5" fill="none" stroke="currentColor" strokeOpacity="0.25" strokeWidth="2" />
        <path d="M14.5 8A6.5 6.5 0 0 0 8 1.5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
      </svg>
      {text}
    </div>
  );
}

/** Fehler einer Abfrage mit „Erneut versuchen“. */
export function FehlerAnzeige({ fehler, erneut, titel = "Daten konnten nicht geladen werden" }: { fehler: unknown; erneut?: () => void; titel?: string }) {
  const text = fehler instanceof Error ? fehler.message : String(fehler);
  return (
    <div className="flex flex-col items-start gap-3 p-4">
      <Hinweis art="fehler" titel={titel}>{text}</Hinweis>
      {erneut ? <Button groesse="klein" onClick={erneut}>Erneut versuchen</Button> : null}
    </div>
  );
}

/** Leerer Zustand mit optionaler Aktion. */
export function Leer({ titel, children, aktion }: { titel: string; children?: ReactNode; aktion?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 px-4 py-10 text-center">
      <span className="text-[15px] font-semibold text-ink">{titel}</span>
      {children ? <span className="max-w-md text-sm text-muted">{children}</span> : null}
      {aktion ? <div className="mt-2">{aktion}</div> : null}
    </div>
  );
}

/** Kopfzeile einer Seite: Titel, Untertitel, Aktionen rechts. */
export function SeitenKopf({ titel, unter, aktionen, zurueck }: { titel: string; unter?: ReactNode; aktionen?: ReactNode; zurueck?: ReactNode }) {
  useSeitentitelMerken(titel);
  return (
    <header className="flex flex-wrap items-end justify-between gap-4">
      <div className="flex min-w-0 flex-col gap-1">
        {zurueck}
        <h1 className="m-0 text-2xl font-semibold text-ink">{titel}</h1>
        {unter ? <div className="text-sm text-muted">{unter}</div> : null}
      </div>
      {aktionen ? <div className="flex flex-wrap gap-2">{aktionen}</div> : null}
    </header>
  );
}
