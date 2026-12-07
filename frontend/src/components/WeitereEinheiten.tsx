// Weitere Einheiten eines Mietvertrags (E4b): objektübergreifend wählbar, nach Objekt
// gruppiert (Objekt der Haupteinheit zuerst), mit Suchfeld und Typfilter.
// Tastaturbedienbar über native Eingabe-/Auswahl-/Checkbox-Elemente; Farben über Design-Tokens
// (hell und dunkel).
import { useCallback, useMemo, useState } from "react";
import { Auswahl, Eingabe, Feld } from "../design";
import { einheitName } from "../api/stammdaten";
import type { Einheit, Immobilie } from "../api/stammdaten";

// Gleiche Menge wie STELLPLATZ_TYPEN in app/services/mietkonto.py
const STELLPLATZ_TYPEN = new Set(["stellplatz", "garage", "tiefgarage", "carport"]);

const TYP_FILTER: [string, string, (typ: string) => boolean][] = [
  ["alle", "Alle Typen", () => true],
  ["stellplatz", "Stellplatz, Garage, Tiefgarage, Carport", (t) => STELLPLATZ_TYPEN.has(t)],
  ["wohnung", "Wohnung", (t) => t === "wohnung"],
  ["gewerbe", "Gewerbe", (t) => t === "gewerbe"],
  ["sonstiges", "Sonstiges", (t) => t === "sonstiges"],
  ["andere", "Anderer Typ", (t) => !STELLPLATZ_TYPEN.has(t) && !["wohnung", "gewerbe", "sonstiges"].includes(t)],
];

export function WeitereEinheitenAuswahl({
  einheiten,
  immobilien,
  hauptId,
  ausgewaehlt,
  onChange,
  legende,
  ganzesObjekt = false,
  disabled = false,
}: {
  einheiten: Einheit[];
  immobilien: Immobilie[];
  hauptId?: number;
  ausgewaehlt: number[];
  onChange: (ids: number[]) => void;
  legende?: string;
  ganzesObjekt?: boolean;
  disabled?: boolean;
}) {
  const weitere = hauptId !== undefined;
  const [suche, setSuche] = useState("");
  const [typFilter, setTypFilter] = useState("alle");
  const objektName = useCallback((id: number) => immobilien.find((i) => i.id === id)?.name ?? "–", [immobilien]);

  const gruppen = useMemo(() => {
    const objektHaupt = einheiten.find((e) => e.id === hauptId)?.immobilie_id;
    const passenderTyp = TYP_FILTER.find(([k]) => k === typFilter)?.[2] ?? (() => true);
    const begriff = suche.trim().toLowerCase();
    const reste = einheiten.filter((e) => {
      if (e.id === hauptId) return false;
      if (!passenderTyp((e.typ ?? "").toLowerCase())) return false;
      if (!begriff) return true;
      return [e.bezeichnung ?? "", e.typ ?? "", objektName(e.immobilie_id)].some((t) => t.toLowerCase().includes(begriff));
    });
    const jeObjekt = new Map<number, Einheit[]>();
    for (const e of reste) {
      const gruppe = jeObjekt.get(e.immobilie_id) ?? [];
      gruppe.push(e);
      jeObjekt.set(e.immobilie_id, gruppe);
    }
    const reihenfolge = [...jeObjekt.keys()].sort((a, b) => {
      if (a === objektHaupt) return -1;
      if (b === objektHaupt) return 1;
      return objektName(a).localeCompare(objektName(b), "de");
    });
    return reihenfolge.map((immobilieId) => ({
      immobilieId,
      name: objektName(immobilieId),
      hauptObjekt: immobilieId === objektHaupt,
      einheiten: [...(jeObjekt.get(immobilieId) ?? [])].sort((a, b) => einheitName(a).localeCompare(einheitName(b), "de")),
    }));
  }, [einheiten, hauptId, suche, typFilter, objektName]);

  const umschalten = (id: number) =>
    onChange(ausgewaehlt.includes(id) ? ausgewaehlt.filter((x) => x !== id) : [...ausgewaehlt, id]);

  // Ausgewählte Einheiten bleiben immer sichtbar, auch wenn Suche oder Typfilter sie ausblenden
  const ausgewaehlteEinheiten = einheiten.filter((e) => e.id !== hauptId && ausgewaehlt.includes(e.id));

  return (
    <fieldset disabled={disabled} className="m-0 flex flex-col gap-3 border-0 p-0">
      <legend className="mb-1 text-[12.5px] text-muted">
        {legende ?? (weitere ? "Weitere Einheiten im selben Vertrag, z. B. ein Stellplatz – auch aus anderen Objekten" : "Einheiten auswählen")}
      </legend>
      {ausgewaehlteEinheiten.length > 0 ? (
        <div role="group" aria-label="Ausgewählt" className="flex flex-col gap-1.5 rounded-lg border border-line bg-raised px-3 py-2.5">
          <span className="text-[12.5px] font-medium text-muted">Ausgewählt</span>
          {ausgewaehlteEinheiten.map((e) => (
            <label key={e.id} className="flex items-center gap-2 text-sm text-ink">
              <input
                type="checkbox"
                checked
                onChange={() => umschalten(e.id)}
              />{" "}
              {einheitName(e)} · {objektName(e.immobilie_id)}
            </label>
          ))}
        </div>
      ) : null}
      <div className="flex flex-wrap items-end gap-3">
        <Feld label="Suchen" hinweis="Einheit, Typ oder Objekt">
          <Eingabe
            aria-label={weitere ? "Weitere Einheiten durchsuchen" : "Einheiten durchsuchen"}
            placeholder="z. B. TG 4 oder Garagenhof"
            value={suche}
            onChange={(e) => setSuche(e.target.value)}
            className="w-full max-w-sm"
          />
        </Feld>
        <Feld label="Typ">
          <Auswahl value={typFilter} onChange={(e) => setTypFilter(e.target.value)} aria-label={weitere ? "Typ der weiteren Einheit" : "Typ der Einheit"}>
            {TYP_FILTER.map(([k, t]) => <option key={k} value={k}>{t}</option>)}
          </Auswahl>
        </Feld>
      </div>
      {gruppen.length === 0 ? (
        <p className="m-0 text-sm text-muted">{weitere ? "Keine weiteren Einheiten gefunden." : "Keine Einheiten gefunden."}</p>
      ) : (
        gruppen.map((g) => {
          const objektEinheiten = ganzesObjekt ? einheiten.filter((e) => e.immobilie_id === g.immobilieId && e.id !== hauptId) : [];
          const alleGewaehlt = objektEinheiten.every((e) => ausgewaehlt.includes(e.id));
          return <div key={g.immobilieId} role="group" aria-label={g.name} className="flex flex-col gap-1.5 rounded-lg border border-line bg-raised px-3 py-2.5">
            <span className="text-[12.5px] font-medium text-muted">
              {g.name}{g.hauptObjekt ? " (Objekt der Haupteinheit)" : ""}
            </span>
            {ganzesObjekt && (
              <label className="flex items-center gap-2 text-sm text-ink">
                <input type="checkbox" checked={alleGewaehlt} onChange={() => {
                  const ids = objektEinheiten.map((e) => e.id);
                  onChange(alleGewaehlt ? ausgewaehlt.filter((id) => !ids.includes(id)) : [...new Set([...ausgewaehlt, ...ids])]);
                }} />
                ganzes Objekt
              </label>
            )}
            {g.einheiten.map((e) => (
              <label key={e.id} className="flex items-center gap-2 text-sm text-ink">
                <input
                  type="checkbox"
                  checked={ausgewaehlt.includes(e.id)}
                  onChange={() => umschalten(e.id)}
                />{" "}
                {einheitName(e)}
              </label>
            ))}
          </div>;
        })
      )}
    </fieldset>
  );
}
