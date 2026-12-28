// Schutz vor Datenverlust: Welche Dialoge sind gerade offen und könnten ungespeicherte
// Eingaben enthalten? Gefragt wird das DOM, weil der Browser Dialoge auch selbst schließt (Esc).

let ausgesetzt = false;

/** Offene Dialoge des Design-Systems, außer denen mit `ohneVerlustschutz`. */
export function geschuetzteDialoge(): HTMLDialogElement[] {
  return ausgesetzt ? [] : [...document.querySelectorAll<HTMLDialogElement>("dialog[open][data-verlustschutz]")];
}

/**
 * Lädt die Seite ohne Rückfrage neu. Für den Kontowechsel: Dort darf ein offener Dialog
 * nicht verhindern, dass die Daten des bisherigen Benutzers verschwinden.
 */
export function neuLadenOhneRueckfrage() {
  ausgesetzt = true;
  window.location.reload();
}
