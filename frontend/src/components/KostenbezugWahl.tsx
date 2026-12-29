// Auswahl „Einheit oder ganzes Objekt“; siehe lib/kostenbezug.ts.
import { Auswahl, Feld } from "../design";
import { einheitName } from "../api/stammdaten";
import type { Einheit } from "../api/stammdaten";

export function KostenbezugWahl({ label = "Einheit", einheiten, wert, setzen, gesperrt = false }: {
  label?: string; einheiten: Einheit[]; wert: string; setzen: (bezug: string) => void; gesperrt?: boolean;
}) {
  return (
    <Feld label={label} hinweis={!gesperrt && !wert ? "Eigentumswohnung wählen oder „ganzes Objekt“" : undefined}>
      <Auswahl required value={gesperrt ? "" : wert} disabled={gesperrt} onChange={(e) => setzen(e.target.value)}>
        {gesperrt || !wert ? <option value="">{gesperrt ? "zuerst Objekt wählen" : "Bitte wählen"}</option> : null}
        <option value="objekt">ganzes Objekt</option>
        {einheiten.map((e) => <option key={e.id} value={e.id}>{einheitName(e)}</option>)}
      </Auswahl>
    </Feld>
  );
}
