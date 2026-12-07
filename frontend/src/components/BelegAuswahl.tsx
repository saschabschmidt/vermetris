import { useHochladen } from "../api/dokumente";
import type { Dokument, ZielTyp } from "../api/dokumente";
import { Auswahl, Eingabe, Feld, Hinweis } from "../design";

export default function BelegAuswahl({ label, id, wert, setzen, dokumente, ziel }: {
  label: string; id?: string; wert: number | null | undefined; setzen: (id: number | null) => void;
  dokumente: Pick<Dokument, "id" | "dateiname">[];
  ziel: { typ: ZielTyp; id: number; kategorie: string };
}) {
  const hochladen = useHochladen();
  const optionen = dokumente.some((d) => d.id === wert) || !wert
    ? dokumente : [{ id: wert, dateiname: `Dokument ${wert}` }, ...dokumente];
  return (
    <div className="flex flex-col gap-1">
      <Feld label={label}>
        <Auswahl id={id} disabled={hochladen.isPending} value={wert ?? ""} onChange={(e) => setzen(Number(e.target.value) || null)}>
          <option value="">Kein Dokument ausgewählt</option>
          {optionen.map((d) => <option key={d.id} value={d.id}>{d.dateiname}</option>)}
        </Auswahl>
      </Feld>
      <Eingabe type="file" aria-label={`${label} hochladen`} disabled={hochladen.isPending} onChange={(e) => {
        const datei = e.target.files?.[0];
        if (datei) hochladen.mutate({ datei, objekt_typ: ziel.typ, objekt_id: ziel.id, kategorie: ziel.kategorie }, { onSuccess: (d) => setzen(d.id) });
        e.target.value = "";
      }} />
      {hochladen.isPending ? <span role="status">Datei wird hochgeladen …</span> : null}
      {hochladen.isError ? <Hinweis art="fehler">{hochladen.error.message}</Hinweis> : null}
    </div>
  );
}
