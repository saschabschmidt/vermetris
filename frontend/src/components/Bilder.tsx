// Bilder und Grundrisse für Objekte und Einheiten (23.11.2026). Sie liegen als Dokumente (Kategorien „Foto“ und „Grundriss“)
// in der Ablage und sind damit automatisch Teil der Datensicherung. Das Titelbild erscheint im Bankbericht.
import { useRef, useState } from "react";
import { Auswahl, Button, Hinweis, Laden } from "../design";
import { dateiUrl, useDokumentLoeschen, useDokumente, useHochladen, vorschauUrl } from "../api/dokumente";
import type { Dokument } from "../api/dokumente";

const istBild = (d: Dokument) => (d.mime_typ ?? "").startsWith("image/");

export function BilderBereich({ typ, id, titelbildId, titelbildSetzen }: {
  typ: "immobilie" | "einheit";
  id: number;
  titelbildId: number | null | undefined;
  titelbildSetzen: (dokumentId: number | null) => void;
}) {
  const liste = useDokumente(typ, id);
  const hochladen = useHochladen();
  const loeschen = useDokumentLoeschen();
  const [kategorie, setKategorie] = useState("foto");
  const eingabe = useRef<HTMLInputElement>(null);
  const bilder = (liste.data ?? []).filter((d) => d.kategorie === "foto" || d.kategorie === "grundriss");

  const dateienHochladen = async (dateien: FileList | null) => {
    for (const datei of Array.from(dateien ?? [])) {
      await hochladen.mutateAsync({ datei, objekt_typ: typ, objekt_id: id, kategorie });
    }
    if (eingabe.current) eingabe.current.value = "";
  };

  return (
    <div className="flex flex-col gap-3 text-sm" role="group" aria-label="Bilder und Grundrisse">
      <div className="flex flex-wrap items-center gap-2">
        <Auswahl value={kategorie} onChange={(e) => setKategorie(e.target.value)} aria-label="Art der Datei">
          <option value="foto">Foto</option>
          <option value="grundriss">Grundriss</option>
        </Auswahl>
        <input ref={eingabe} type="file" accept={kategorie === "grundriss" ? ".jpg,.jpeg,.png,.pdf,image/jpeg,image/png,application/pdf" : ".jpg,.jpeg,.png,image/jpeg,image/png"}
          multiple className="hidden" aria-label="Dateien auswählen" onChange={(e) => void dateienHochladen(e.target.files).catch(() => undefined)} />
        <Button groesse="klein" variante="primaer" disabled={hochladen.isPending} onClick={() => eingabe.current?.click()}>
          {hochladen.isPending ? "Lade hoch …" : kategorie === "foto" ? "Fotos hochladen" : "Grundriss hochladen"}
        </Button>
        <span className="text-[12.5px] text-muted">JPG oder PNG{kategorie === "grundriss" ? ", Grundriss auch als PDF" : ""}; iPhone-Fotos (HEIC) bitte als JPG exportieren.</span>
      </div>
      {liste.isPending ? <Laden /> : bilder.length === 0 ? (
        <p className="m-0 text-muted">Noch keine Fotos oder Grundrisse.</p>
      ) : (
        <ul className="m-0 grid list-none grid-cols-[repeat(auto-fill,minmax(160px,1fr))] gap-3 p-0" aria-label="Bilder">
          {bilder.map((d) => (
            <li key={d.id} className="flex flex-col gap-1.5 rounded-lg border border-line bg-raised p-2">
              <a href={dateiUrl(d.id)} target="_blank" rel="noreferrer" className="block aspect-[4/3] overflow-hidden rounded-md bg-surface" title={d.dateiname}>
                {istBild(d) ? (
                  <img src={vorschauUrl(d.id)} alt={`${d.kategorie === "grundriss" ? "Grundriss" : "Foto"} ${d.dateiname}`} loading="lazy" className="h-full w-full object-cover" />
                ) : (
                  <span className="flex h-full items-center justify-center text-[12.5px] text-muted">PDF öffnen</span>
                )}
              </a>
              <span className="truncate text-[12.5px]" title={d.dateiname}>{d.kategorie === "grundriss" ? "Grundriss" : "Foto"} · {d.dateiname}</span>
              <span className="flex flex-wrap gap-1">
                {istBild(d) && d.kategorie === "foto" ? (
                  titelbildId === d.id
                    ? <Button groesse="klein" variante="sekundaer" aria-pressed onClick={() => titelbildSetzen(null)}>Titelbild ✓</Button>
                    : <Button groesse="klein" variante="leise" onClick={() => titelbildSetzen(d.id)}>Als Titelbild</Button>
                ) : null}
                <Button groesse="klein" variante="leise" onClick={() => loeschen.mutate(d.id)}>Papierkorb</Button>
              </span>
            </li>
          ))}
        </ul>
      )}
      <p className="m-0 text-[12.5px] text-muted">
        Das Titelbild erscheint im Bankbericht; ohne Auswahl nimmt Vermetris das erste Foto. Fotos und Grundrisse liegen in der Dokumentenablage
        und sind damit in der Datensicherung enthalten.
      </p>
      {hochladen.isError ? <Hinweis art="fehler">{hochladen.error.message}</Hinweis> : null}
      {loeschen.isError ? <Hinweis art="fehler">{loeschen.error.message}</Hinweis> : null}
    </div>
  );
}
