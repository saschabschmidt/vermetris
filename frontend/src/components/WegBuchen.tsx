// Abrechnungsspitze oder Ausgleich als Ausgabe anlegen (15.12.2026).
import { useState } from "react";
import { useWegBuchen } from "../api/weg";
import { Button, Dialog, Eingabe, Feld, Hinweis, formatEUR } from "../design";
import { heute } from "../lib/zahlen";

type Anteile = { umlagefaehig: string | number; nicht_umlagefaehig: string | number; ruecklage: string | number };

export function anteileText(a: Anteile) {
  return [["umlagefähig", a.umlagefaehig], ["nicht umlagefähig", a.nicht_umlagefaehig], ["Rücklage", a.ruecklage]]
    .filter(([, b]) => Number(b) !== 0).map(([n, b]) => `${n} ${formatEUR(Number(b))}`).join(", ");
}

export function WegBuchenKnopf({ art, id, summe, anteile, gebucht }: {
  art: "spitze" | "ausgleich"; id: number; summe: number; anteile: Anteile; gebucht: boolean;
}) {
  const buchen = useWegBuchen();
  const [offen, setOffen] = useState(false);
  const [datum, setDatum] = useState(heute());
  if (gebucht) return <span className="text-[12.5px] text-muted">als Ausgabe gebucht</span>;
  const was = art === "spitze" ? "Abrechnungsspitze" : "Ausgleich";
  return <>
    <Button groesse="klein" onClick={() => { buchen.reset(); setOffen(true); }}>Als Ausgabe buchen</Button>
    {offen ? (
      <Dialog offen titel={`${was} als Ausgabe buchen`} beiSchliessen={() => setOffen(false)} schliessenGesperrt={buchen.isPending}
        aktionen={<>
          <Button disabled={buchen.isPending} onClick={() => setOffen(false)}>Abbrechen</Button>
          <Button variante="primaer" disabled={buchen.isPending || !datum}
            onClick={() => buchen.mutate({ art, id, datum }, { onSuccess: () => setOffen(false) })}>Buchen</Button>
        </>}>
        <div className="flex flex-col gap-3">
          <p className="m-0">
            {summe >= 0 ? "Nachzahlung an die WEG" : "Erstattung der WEG"} über {formatEUR(Math.abs(summe))}, aufgeteilt in {anteileText(anteile)}.
            Die Ausgabe ist noch offen; die Zahlung ordnest du wie gewohnt im Bankabgleich zu.
          </p>
          <Feld label="Belegdatum"><Eingabe type="date" required value={datum} onChange={(e) => setDatum(e.target.value)} /></Feld>
          {buchen.isError ? <Hinweis art="fehler">{buchen.error.message}</Hinweis> : null}
        </div>
      </Dialog>
    ) : null}
  </>;
}
