// Knöpfe am Anfang einer Positionszeile: nach oben oder unten schieben.
import { Button } from "../design";

export function PositionVerschieben({ name, index, anzahl, verschieben }: {
  /** Name der Zeile für Vorleseprogramme, z. B. „Position 3“ */
  name: string; index: number; anzahl: number; verschieben: (delta: -1 | 1) => void;
}) {
  return (
    <span className="flex">
      <Button groesse="klein" variante="leise" aria-label={`${name} nach oben verschieben`} disabled={index === 0} onClick={() => verschieben(-1)}>↑</Button>
      <Button groesse="klein" variante="leise" aria-label={`${name} nach unten verschieben`} disabled={index === anzahl - 1} onClick={() => verschieben(1)}>↓</Button>
    </span>
  );
}
