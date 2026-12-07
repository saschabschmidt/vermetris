// Logik für die Block-Anordnung der Seiten (03.12.2026), als eigene Datei für Fast Refresh.
/**
 * Führt Standard- und gespeicherte Reihenfolge zusammen: Gespeicherte IDs, die es
 * noch gibt, in gespeicherter Reihenfolge; entfernte IDs werden ignoriert; neue
 * Blöcke erscheinen an ihrer Standardposition (nach ihrem Vorgänger der Standards).
 */
export function bloeckeZusammenfuehren(standard: string[], gespeichert: string[] | undefined): string[] {
  if (!gespeichert) return [...standard];
  const index = new Map(standard.map((id, i) => [id, i]));
  const bekannt = new Set(standard);
  const ergebnis: string[] = [];
  for (const id of gespeichert) {
    if (bekannt.has(id) && !ergebnis.includes(id)) ergebnis.push(id);
  }
  for (const id of standard) {
    if (ergebnis.includes(id)) continue;
    const i = index.get(id) ?? 0;
    let pos = 0;
    for (let p = ergebnis.length - 1; p >= 0; p--) {
      if ((index.get(ergebnis[p]) ?? -1) < i) {
        pos = p + 1;
        break;
      }
    }
    ergebnis.splice(pos, 0, id);
  }
  return ergebnis;
}
