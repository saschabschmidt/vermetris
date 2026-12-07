import type { Schemas } from "../api/client";
import { Eingabe, Feld } from "../design";

type Person = Schemas["BestaetigendePerson"];

export function OriginalbelegFreigabeFelder({ personen }: { personen: Person[] }) {
  return <div className="grid gap-3 rounded-md border border-line-soft p-3 text-sm">
    <p className="m-0">Diese Personen können den Originalbeleg im offenen Vorschlag öffnen und die Version bestätigen.</p>
    <ul className="m-0 pl-5">{personen.map((p) => <li key={p.id}>{p.name}</li>)}</ul>
    <Feld label="Grund für die Freigabe"><Eingabe name="originalbeleg_grundlage" maxLength={2000} required /></Feld>
    <label className="flex items-start gap-2">
      <input type="checkbox" name="originalbeleg_geprueft" required className="mt-1 accent-accent" />
      <span>Ich habe geprüft, dass alle oben genannten Personen den vollständigen Originalbeleg sehen dürfen.</span>
    </label>
  </div>;
}
