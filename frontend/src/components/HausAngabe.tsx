import { useId, useState } from "react";
import { Eingabe, Panel } from "../design";
import { betragAlsText, parseBetrag } from "../lib/zahlen";

/** Zahl am Haus, die beim Verlassen des Felds gespeichert wird. Leer gilt die Angabe am Erwerb. */
export function HausAngabe({ name, wert, erwerb, einheit, ganzzahl = false, speichern }: {
  name: string; wert: number | null | undefined; erwerb: number | null; einheit?: string; ganzzahl?: boolean; speichern: (wert: number | null) => void;
}) {
  const id = useId();
  const [fehler, setFehler] = useState("");
  const alsText = (zahl: number | null | undefined) => (zahl == null ? "" : ganzzahl ? String(zahl) : betragAlsText(zahl).replace(/,00$/, ""));
  return (
    <Panel>
      <div className="flex flex-col gap-1 px-4 py-3.5">
        <label htmlFor={id} className="text-[12.5px] text-muted">{name}{einheit ? ` (${einheit})` : ""}</label>
        <Eingabe
          id={id}
          key={alsText(wert)}
          inputMode={ganzzahl ? "numeric" : "decimal"}
          defaultValue={alsText(wert)}
          placeholder={erwerb ? `laut Erwerb: ${alsText(erwerb)}` : "nicht erfasst"}
          aria-invalid={Boolean(fehler)}
          onBlur={(ev) => {
            const text = ev.target.value.trim();
            const neu = ganzzahl ? (/^\d{4}$/.test(text) ? Number(text) : null) : parseBetrag(text);
            const ungueltig = Boolean(text) && !(neu !== null && neu > 0);
            setFehler(!ungueltig ? "" : ganzzahl ? "Bitte vierstellig eingeben, z. B. 1965" : "Bitte eine Fläche eingeben, z. B. 620,50");
            if (!ungueltig && neu !== (wert ?? null)) speichern(neu);
          }}
        />
        {fehler ? <span role="alert" className="text-[12.5px] text-danger">{fehler}</span> : null}
      </div>
    </Panel>
  );
}
