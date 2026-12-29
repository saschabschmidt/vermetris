import { useEffect, useRef } from "react";
import { Link, useSearchParams } from "react-router-dom";

/** `pfad` nur, wenn der Reiter eine eigene Seite öffnet; sonst wechselt er den Bereich über `?reiter=`. */
export type LeistenReiter = { id: string; titel: string; pfad?: string };

/**
 * Reiter einer langen Seite. Die Leiste bleibt beim Scrollen am oberen Rand stehen. Der Reiter
 * steht in der Adresse, damit Lesezeichen, Neuladen und Rückwege ihn behalten; das Umschalten
 * legt aber keinen neuen Eintrag im Verlauf an, „Zurück“ verlässt also die Seite.
 */
export function Reiterleiste({ reiter, aktiv, label }: { reiter: LeistenReiter[]; aktiv: string; label: string }) {
  const [params] = useSearchParams();
  const anfang = useRef<HTMLDivElement>(null);
  const leiste = useRef<HTMLElement>(null);
  // Auf schmalen Bildschirmen lässt sich die Leiste waagerecht schieben; der offene Reiter bleibt zu sehen.
  useEffect(() => {
    const nav = leiste.current;
    const offen = nav?.querySelector<HTMLElement>("[aria-current]");
    if (nav && offen) nav.scrollLeft = offen.offsetLeft - (nav.clientWidth - offen.offsetWidth) / 2;
  }, [aktiv]);
  const ziel = (r: LeistenReiter) => {
    if (r.pfad) return r.pfad;
    const neu = new URLSearchParams(params);
    neu.set("reiter", r.id);
    return `?${neu}`;
  };
  // Wer weit unten umschaltet, soll den neuen Reiter von vorn lesen.
  const nachOben = () => {
    const oben = anfang.current?.getBoundingClientRect().top ?? 0;
    if (oben < 0) window.scrollBy(0, oben);
  };
  return (
    <>
      <div ref={anfang} className="-mb-6" />
      <nav ref={leiste} aria-label={label} className="sticky top-0 z-20 -my-2 flex gap-1 overflow-x-auto border-b border-line bg-bg py-2">
        {reiter.map((r) => (
          <Link
            key={r.id}
            to={ziel(r)}
            replace={!r.pfad}
            aria-current={r.id === aktiv ? "page" : undefined}
            onClick={r.pfad ? undefined : nachOben}
            className={`flex h-10 shrink-0 items-center rounded-lg px-3.5 text-sm no-underline transition focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent ${
              r.id === aktiv ? "bg-sel font-semibold text-ink" : "text-muted hover:bg-raised hover:text-ink"}`}
          >
            {r.titel}
          </Link>
        ))}
      </nav>
    </>
  );
}
