import { cloneElement, isValidElement, useId } from "react";
import type { ComponentProps, ReactNode } from "react";

const feldGrund =
  "h-9 rounded-md border border-line bg-surface px-2.5 text-sm text-ink placeholder:text-faint aria-[invalid=true]:border-danger";
const feldKlassen = `${feldGrund} focus:outline-none focus:ring-2 focus:ring-accent`;
// Auswahlfelder mit Umriss statt Ring: Safari zeichnet keinen box-shadow (Ring) auf native
// Auswahlfelder, ohne Umriss wäre der Fokus dort unsichtbar (11.12.2026).
const auswahlKlassen = `${feldGrund} focus:outline-2 focus:outline-offset-0 focus:outline-accent`;

// ComponentProps enthält in React 19 auch `ref`; so funktionieren die Felder mit react-hook-form.

/**
 * Beschriftetes Formularfeld mit optionalem Hinweis oder Fehler.
 * Das Label ist per id mit dem Feld verbunden (nicht umschließend), damit der
 * zugängliche Name nur die Beschriftung enthält; Hinweis und Fehler hängen per
 * aria-describedby am Feld.
 */
export function Feld({ label, hinweis, fehler, children }: { label: string; hinweis?: string; fehler?: string; children: ReactNode }) {
  const eigeneId = useId();
  const beschreibungId = `${eigeneId}-beschreibung`;
  const text = fehler ?? hinweis;
  let feldId = eigeneId;
  let kind = children;
  if (isValidElement<{ id?: string; "aria-describedby"?: string }>(children)) {
    feldId = children.props.id ?? eigeneId;
    kind = cloneElement(children, { id: feldId, "aria-describedby": text ? beschreibungId : children.props["aria-describedby"] });
  }
  return (
    <div className="flex flex-col gap-1 text-[12.5px] text-muted">
      <label htmlFor={feldId}>{label}</label>
      {kind}
      {text ? <span id={beschreibungId} className={fehler ? "text-danger" : undefined}>{text}</span> : null}
    </div>
  );
}

export function Eingabe({ className = "", ...rest }: ComponentProps<"input">) {
  return <input className={`${feldKlassen} ${className}`} {...rest} />;
}

/** Eingabe für Beträge: rechtsbündig, Festbreitenschrift, Dezimaltastatur auf Mobilgeräten. */
export function BetragEingabe({ className = "", ...rest }: ComponentProps<"input">) {
  return <input inputMode="decimal" className={`${feldKlassen} text-right font-mono tabular-nums ${className}`} {...rest} />;
}

export function Auswahl({ className = "", ...rest }: ComponentProps<"select">) {
  return <select className={`${auswahlKlassen} ${className}`} {...rest} />;
}
