import type { useSerienkonten } from "../api/bewirtschaftung";
import { Auswahl, Feld, Hinweis } from "../design";

export function Serienkonto({ konten, fehler, wert, aendern }: ReturnType<typeof useSerienkonten> & {
  wert: number | null;
  aendern: (wert: number | null) => void;
}) {
  return (
    <div>
      <Feld label="Bankkonto" hinweis="Zur Auswahl stehen die zugeordneten Konten.">
        <Auswahl value={wert ?? ""} onChange={(e) => aendern(Number(e.target.value) || null)}>
          <option value="">Ohne Bankabgleich</option>
          {konten.map((k) => <option value={k.id} key={k.id}>{k.name}</option>)}
        </Auswahl>
      </Feld>
      {fehler && <Hinweis art="fehler">{fehler.message}</Hinweis>}
    </div>
  );
}
