import { formatEUR } from "../design";

/** Aufteilung des Gesamtrückstands für Tooltip und Hinweise. */
export function rueckstandTeile(z: { rueckstand: number; rueckstand_nachzahlungen?: number; rueckstand_titel?: number }): string {
  const teile: string[] = [];
  if (z.rueckstand > 0) teile.push(`Miete aus Vormonaten ${formatEUR(z.rueckstand)}`);
  if ((z.rueckstand_nachzahlungen ?? 0) > 0) teile.push(`Nachzahlung aus Betriebskostenabrechnung ${formatEUR(z.rueckstand_nachzahlungen)}`);
  if ((z.rueckstand_titel ?? 0) > 0) teile.push(`Zinsen und Kosten aus Titeln ${formatEUR(z.rueckstand_titel)}`);
  return teile.join(" · ");
}
