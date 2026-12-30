import { useEffect, useMemo, useRef, useState } from "react";
import type { Bankeinheit } from "../api/banktabellen";
import { Auswahl, Button, Feld, Hinweis, Panel } from "../design";

type Gruppierung = "erwerb" | "objekt" | "eigentuemer";
type Gruppe = { schluessel: string; name: string; einheiten: Bankeinheit[] };

const GRUPPIERUNGEN: [Gruppierung, string][] = [["erwerb", "Erwerb"], ["objekt", "Objekt"], ["eigentuemer", "Eigentümer"]];
const name = (e: Bankeinheit) => e.kuerzel ?? `${e.typ} #${e.id}`;

function gruppieren(einheiten: Bankeinheit[], nach: Gruppierung): Gruppe[] {
  const gruppen = new Map<string, Gruppe>();
  for (const e of einheiten) {
    const [schluessel, titel] = nach === "erwerb" ? [String(e.erwerb_id ?? ""), e.erwerb ?? "Ohne Erwerb"]
      : nach === "objekt" ? [String(e.objekt_id), e.objekt] : [e.eigentuemer ?? "", e.eigentuemer ?? "Eigentümer nicht erfasst"];
    const g = gruppen.get(schluessel) ?? { schluessel, name: titel, einheiten: [] };
    g.einheiten.push(e);
    gruppen.set(schluessel, g);
  }
  // „Ohne …“ steht am Ende
  return [...gruppen.values()].sort((a, b) => Number(!a.schluessel) - Number(!b.schluessel));
}

function GruppenHaken({ gruppe, gewaehlt, umschalten }: { gruppe: Gruppe; gewaehlt: ReadonlySet<number>; umschalten: (an: boolean) => void }) {
  const ref = useRef<HTMLInputElement>(null);
  const anzahl = gruppe.einheiten.filter((e) => gewaehlt.has(e.id)).length;
  const alle = anzahl === gruppe.einheiten.length;
  useEffect(() => { if (ref.current) ref.current.indeterminate = anzahl > 0 && !alle; }, [anzahl, alle]);
  return <label className="flex items-center gap-2 font-medium text-ink">
    <input ref={ref} type="checkbox" checked={alle} onChange={() => umschalten(!alle)} />
    {gruppe.name}
  </label>;
}

/** Gemeinsame Auswahl der Einheiten für alle Unterlagen; `aendern(null)` steht für den ganzen Bestand. */
export function BankauswahlPanel({ einheiten, gewaehlt, aendern }: { einheiten: Bankeinheit[]; gewaehlt: ReadonlySet<number>; aendern: (ids: number[] | null) => void }) {
  const [nach, setNach] = useState<Gruppierung>("erwerb");
  const gruppen = useMemo(() => gruppieren(einheiten, nach), [einheiten, nach]);

  function setzen(ids: Iterable<number>, an: boolean) {
    const neu = new Set(gewaehlt);
    for (const id of ids) if (an) neu.add(id); else neu.delete(id);
    aendern(neu.size === einheiten.length ? null : [...neu].sort((a, b) => a - b));
  }

  // Gemeinsam vermietete Einheiten (etwa Wohnung und Stellplatz), von denen nur eine gewählt ist
  const vorschlaege = einheiten.flatMap((e) => {
    const haupt = einheiten.find((h) => h.id === e.gemeinsam_vermietet_mit);
    if (!haupt || gewaehlt.has(e.id) === gewaehlt.has(haupt.id)) return [];
    return [gewaehlt.has(e.id) ? { fehlt: haupt, bei: e } : { fehlt: e, bei: haupt }];
  });

  return <Panel titel="Auswahl" aktionen={<>
    <Button groesse="klein" variante="leise" disabled={gewaehlt.size === einheiten.length} onClick={() => aendern(null)}>Alle auswählen</Button>
    <Button groesse="klein" variante="leise" disabled={gewaehlt.size === 0} onClick={() => aendern([])}>Auswahl leeren</Button>
  </>}>
    <div className="flex flex-col gap-3 px-4 pb-4 text-sm">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <p className="m-0 text-muted" aria-live="polite">{gewaehlt.size} von {einheiten.length} Einheiten ausgewählt. Die Auswahl gilt für alle Unterlagen auf dieser Seite.</p>
        <Feld label="Gruppieren nach">
          <Auswahl value={nach} onChange={(e) => setNach(e.target.value as Gruppierung)}>
            {GRUPPIERUNGEN.map(([wert, titel]) => <option key={wert} value={wert}>{titel}</option>)}
          </Auswahl>
        </Feld>
      </div>
      <ul className="m-0 grid list-none grid-cols-[repeat(auto-fill,minmax(280px,1fr))] gap-3 p-0">
        {gruppen.map((g) => <li key={g.schluessel} className="flex flex-col gap-2 rounded-lg border border-line p-3">
          <GruppenHaken gruppe={g} gewaehlt={gewaehlt} umschalten={(an) => setzen(g.einheiten.map((e) => e.id), an)} />
          <ul className="m-0 flex list-none flex-col gap-1 p-0 pl-6">
            {g.einheiten.map((e) => <li key={e.id}><label className="flex items-baseline gap-2">
              <input type="checkbox" className="translate-y-0.5" checked={gewaehlt.has(e.id)} onChange={() => setzen([e.id], !gewaehlt.has(e.id))} />
              <span>{e.kuerzel ?? <span className="text-danger">ohne Kürzel</span>} <span className="text-muted">({[e.typ, nach === "objekt" ? e.erwerb : e.objekt, e.mitvermietet_bei ? "mitvermietet" : null].filter(Boolean).join(", ")})</span></span>
            </label></li>)}
          </ul>
        </li>)}
      </ul>
      {vorschlaege.length ? <Hinweis titel="Gemeinsam vermietet, aber nicht ausgewählt">
        <span className="flex flex-col gap-1.5">
          {vorschlaege.map(({ fehlt, bei }) => <span key={fehlt.id} className="flex flex-wrap items-center gap-2">
            {name(fehlt)} gehört zum selben Mietvertrag wie {name(bei)}.
            <Button groesse="klein" onClick={() => setzen([fehlt.id], true)}>{name(fehlt)} dazunehmen</Button>
          </span>)}
        </span>
      </Hinweis> : null}
    </div>
  </Panel>;
}
