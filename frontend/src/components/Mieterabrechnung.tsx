import { useState } from "react";
import { useMieterabrechnungPdf, useMieterabrechnungVorbelegung } from "../api/mahnwesen";
import { Button, Dialog, Eingabe, FehlerAnzeige, Feld, Hinweis, Laden } from "../design";
import { heute } from "../lib/zahlen";

const textfeld = "w-full rounded border border-line bg-surface px-2 py-1 font-sans text-sm text-ink";

function Formular({ vorgangId, stichtag, schliessen }: { vorgangId: number; stichtag: string; schliessen: () => void }) {
  const vorbelegung = useMieterabrechnungVorbelegung(vorgangId, stichtag, true);
  const pdf = useMieterabrechnungPdf(vorgangId);
  if (vorbelegung.isPending) return <Laden />;
  if (vorbelegung.isError) return <FehlerAnzeige fehler={vorbelegung.error} />;
  const v = vorbelegung.data;
  return <form className="grid gap-3" onSubmit={e => {
    e.preventDefault();
    const d = new FormData(e.currentTarget);
    pdf.mutate({
      stichtag, absender: String(d.get("absender") ?? ""), empfaengeranschrift: String(d.get("anschrift") ?? ""),
      schlusstext: String(d.get("schlusstext") ?? ""),
    }, { onSuccess: schliessen });
  }}>
    <Feld label="Absender mit Anschrift">
      <textarea name="absender" className={textfeld} required maxLength={1000} rows={3} defaultValue={v.absender} />
    </Feld>
    <Feld label="Anschrift des Mieters">
      <textarea name="anschrift" className={textfeld} required maxLength={1000} rows={3} defaultValue={v.empfaengeranschrift} />
    </Feld>
    <Feld label="Abschluss des Schreibens" hinweis="Vorschlag aus dem Ergebnis; vor dem Versand prüfen und anpassen">
      <textarea name="schlusstext" className={textfeld} maxLength={4000} rows={5} defaultValue={v.schlusstext} />
    </Feld>
    {pdf.isError && <FehlerAnzeige fehler={pdf.error} />}
    <div className="flex justify-end gap-2">
      <Button onClick={schliessen} disabled={pdf.isPending}>Abbrechen</Button>
      <Button type="submit" variante="primaer" disabled={pdf.isPending}>PDF erstellen</Button>
    </div>
  </form>;
}

export function MieterabrechnungDialog({ vorgangId, stichtag, schliessen }: {
  vorgangId: number; stichtag: string; schliessen: () => void;
}) {
  const [tag, setTag] = useState(stichtag || heute());
  return <Dialog offen breit titel="Abrechnung für den Mieter" beiSchliessen={schliessen}>
    <div className="grid gap-3">
      <Hinweis art="info">
        Das Schreiben zeigt die Forderung laut Titel und was davon verlangt wird, die Kosten der Zwangsvollstreckung mit
        Entstehungstag und Erstattungen, alle Zahlungen mit ihrer Verrechnung und das Ergebnis. Grundlage ist die
        berichtigte Rechnung.
      </Hinweis>
      <Feld label="Stand zum"><Eingabe type="date" required value={tag} onChange={e => setTag(e.target.value)} /></Feld>
      {tag && <Formular key={tag} vorgangId={vorgangId} stichtag={tag} schliessen={schliessen} />}
    </div>
  </Dialog>;
}
