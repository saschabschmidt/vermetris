// Schutz vor Datenverlust: Was ist gerade offen und könnte ungespeicherte Eingaben enthalten?
// Gefragt wird das DOM, weil der Browser Dialoge auch selbst schließt (Esc).
import { useState } from "react";

let ausgesetzt = false;

const finden = <T extends Element>(auswahl: string) =>
  ausgesetzt ? [] : [...document.querySelectorAll<T>(auswahl)];

/** Offene Dialoge des Design-Systems, außer denen mit `ohneVerlustschutz`. */
export const geschuetzteDialoge = () => finden<HTMLDialogElement>("dialog[open][data-verlustschutz]");

/** Ganzseitige Formulare mit Eingaben, siehe `useFormularschutz`. */
const geaenderteFormulare = () => finden<HTMLFormElement>("form[data-verlustschutz]");

export const eingabenGefaehrdet = () => geschuetzteDialoge().length > 0 || geaenderteFormulare().length > 0;

/** Der Satz für die Rückfrage. Ein offener Dialog liegt über der Seite und geht deshalb vor. */
export function gefahrText(): string {
  const dialog = geschuetzteDialoge().at(-1);
  if (dialog) return `„${dialog.getAttribute("aria-label")}“ ist noch offen.`;
  const formular = geaenderteFormulare().at(-1)?.getAttribute("aria-label");
  return formular ? `„${formular}“ ist noch nicht gespeichert.` : "Deine Eingaben sind noch nicht gespeichert.";
}

/**
 * Für Formulare, die eine ganze Seite füllen und nach dem Speichern verschwinden:
 * `<form {...useFormularschutz()}>`. Geschützt wird ab der ersten Eingabe.
 */
export function useFormularschutz() {
  const [geaendert, setGeaendert] = useState(false);
  return {
    onChange: () => setGeaendert(true),
    "data-verlustschutz": geaendert ? "" : undefined,
  };
}

/**
 * Lädt die Seite ohne Rückfrage neu. Für den Kontowechsel: Dort dürfen offene Eingaben
 * nicht verhindern, dass die Daten des bisherigen Benutzers verschwinden.
 */
export function neuLadenOhneRueckfrage() {
  ausgesetzt = true;
  window.location.reload();
}
