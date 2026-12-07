import { Auswahl, Feld } from "../design";
import type { Quelle } from "../api/q5";

export function QuellenAuswahl({ label, wert, setzen, quellen, disabled = false }: {
  label: string; wert: number | null; setzen: (n: number | null) => void; quellen: Quelle[]; disabled?: boolean;
}) {
  return <Feld label={label}><Auswahl required disabled={disabled} value={wert ?? ""} onChange={e => setzen(e.target.value ? Number(e.target.value) : null)}>
    <option value="">Quelle wählen</option>
    {wert !== null && !quellen.some(q => q.quell_id === wert) ? <option value={wert}>Bisherige Quelle (nicht verfügbar)</option> : null}
    {quellen.map(q => <option key={q.quell_id} value={q.quell_id}>{q.label}</option>)}
  </Auswahl></Feld>;
}
