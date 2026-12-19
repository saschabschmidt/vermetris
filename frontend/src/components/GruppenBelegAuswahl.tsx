import { useState } from "react";
import { useDokumenteAnZielen } from "../api/dokumente";
import type { ZielTyp } from "../api/dokumente";
import { Auswahl, Feld, Hinweis } from "../design";
import BelegAuswahl from "./BelegAuswahl";

export type GruppenBelegZiel = { typ: ZielTyp; id: number; label: string };

export default function GruppenBelegAuswahl({ ziele, wert, setzen }: {
  ziele: GruppenBelegZiel[];
  wert: number | null | undefined;
  setzen: (id: number | null) => void;
}) {
  const [zielIndex, setZielIndex] = useState(0);
  const abfragen = useDokumenteAnZielen(ziele.map(({ typ, id }) => ({ typ, id })));
  const dokumente = abfragen.flatMap((q) => q.data ?? []).filter((d, i, alle) => alle.findIndex((x) => x.id === d.id) === i);
  const index = Math.min(zielIndex, Math.max(ziele.length - 1, 0));
  const ziel = ziele[index];
  return (
    <div className="flex flex-col gap-2">
      {ziele.length > 1 ? (
        <Feld label="Ablageort für einen neuen Beleg">
          <Auswahl value={String(index)} onChange={(e) => setZielIndex(Number(e.target.value))}>
            {ziele.map((z, i) => <option key={`${z.typ}-${z.id}`} value={i}>{z.label}</option>)}
          </Auswahl>
        </Feld>
      ) : null}
      <BelegAuswahl
        label="Beleg der Aufteilung"
        hinweis="Dokument an einem Teildarlehen oder an einem seiner Objekte"
        leer="Kein Beleg – Aufteilung unbelegt"
        wert={wert}
        setzen={setzen}
        dokumente={dokumente}
        ziel={ziel ? { typ: ziel.typ, id: ziel.id, kategorie: "darlehensvertrag" } : null}
        ohneZiel="Zum Hochladen zuerst ein Teildarlehen oder Objekt auswählen."
      />
      {abfragen.some((q) => q.isError) ? <Hinweis art="warnung">Einige Dokumente konnten nicht geladen werden.</Hinweis> : null}
    </div>
  );
}
