import { useState } from "react";
import { Button, Eingabe, Feld, Panel } from "../design";
import { aktuellesKalenderjahr, heute } from "../lib/zahlen";

type Zeitraum = ReturnType<typeof aktuellesKalenderjahr>;

export default function ZeitraumAuswahl({ zeitraum, anzeigen }: { zeitraum: Zeitraum; anzeigen: (z: Zeitraum) => void }) {
  const [eingabe, setEingabe] = useState(zeitraum);
  const tag = heute();
  return <Panel titel="Zeitraum">
    <form className="flex flex-wrap items-end gap-3 p-4" onSubmit={(e) => {
      e.preventDefault();
      anzeigen(eingabe);
    }}>
      <Feld label="Von">
        <Eingabe type="date" value={eingabe.von} required max={eingabe.bis || tag}
          onChange={(e) => setEingabe({ ...eingabe, von: e.target.value })} />
      </Feld>
      <Feld label="Bis">
        <Eingabe type="date" value={eingabe.bis} required min={eingabe.von || undefined} max={tag}
          onChange={(e) => setEingabe({ ...eingabe, bis: e.target.value })} />
      </Feld>
      <Button type="submit">Anzeigen</Button>
    </form>
  </Panel>;
}
