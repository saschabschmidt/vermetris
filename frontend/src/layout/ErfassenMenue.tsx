import { useEffect, useRef, useState } from "react";
import type { KeyboardEvent } from "react";
import { erfassenPunkte } from "./erfassen";
import type { ErfassenPunkt } from "./erfassen";

/** Knopf „Erfassen“ mit den häufigen Eingaben. Pfeiltasten bewegen, Esc und ein Klick daneben schließen. */
export function ErfassenMenue({ schmal, waehlen }: { schmal: boolean; waehlen: (p: ErfassenPunkt) => void }) {
  const [offen, setOffen] = useState(false);
  const huelle = useRef<HTMLDivElement>(null);
  const knopf = useRef<HTMLButtonElement>(null);
  const eintraege = () => [...(huelle.current?.querySelectorAll<HTMLButtonElement>("[role=menuitem]") ?? [])];

  useEffect(() => {
    if (!offen) return;
    huelle.current?.querySelector<HTMLButtonElement>("[role=menuitem]")?.focus({ preventScroll: true });
    const daneben = (e: PointerEvent) => { if (!huelle.current?.contains(e.target as Node)) setOffen(false); };
    document.addEventListener("pointerdown", daneben);
    return () => document.removeEventListener("pointerdown", daneben);
  }, [offen]);

  const zu = () => { setOffen(false); knopf.current?.focus({ preventScroll: true }); };
  const taste = (e: KeyboardEvent) => {
    if (!offen) {
      if (e.key === "ArrowDown") { e.preventDefault(); setOffen(true); }
      return;
    }
    const liste = eintraege();
    const i = liste.indexOf(document.activeElement as HTMLButtonElement);
    const ziel = e.key === "ArrowDown" ? (i + 1) % liste.length : e.key === "ArrowUp" ? (i - 1 + liste.length) % liste.length
      : e.key === "Home" ? 0 : e.key === "End" ? liste.length - 1 : null;
    if (ziel !== null) { e.preventDefault(); liste[ziel]?.focus(); }
    else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); zu(); }
    else if (e.key === "Tab") setOffen(false);
  };

  return (
    <div ref={huelle} className="relative" onKeyDown={taste}>
      <button
        ref={knopf}
        type="button"
        aria-haspopup="menu"
        aria-expanded={offen}
        title={schmal ? "Erfassen" : undefined}
        onClick={() => setOffen((o) => !o)}
        className={`flex h-9 w-full items-center gap-2 rounded-lg border border-line bg-surface px-3 text-sm font-semibold text-ink transition hover:bg-raised focus:outline-none focus-visible:ring-2 focus-visible:ring-accent ${schmal ? "md:justify-center md:px-0" : ""}`}
      >
        <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" className="shrink-0"><path d="M8 3v10M3 8h10" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" /></svg>
        <span className={schmal ? "md:sr-only" : ""}>Erfassen</span>
      </button>
      {offen ? (
        <div role="menu" aria-label="Erfassen"
          className={`absolute right-0 top-full z-40 mt-1 flex w-52 flex-col rounded-xl border border-line bg-surface p-1.5 shadow-xl ${schmal ? "md:left-full md:right-auto md:top-0 md:ml-2 md:mt-0" : "md:left-0 md:right-auto"}`}>
          {erfassenPunkte.map((p) => (
            <button key={p.titel} type="button" role="menuitem" tabIndex={-1} onClick={() => { zu(); waehlen(p); }}
              className="flex min-h-10 items-center rounded-md bg-transparent px-3 text-left text-sm text-ink hover:bg-sel focus:bg-sel focus:outline-none">
              {p.titel}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
