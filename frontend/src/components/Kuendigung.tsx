// Kündigung eines Mietvertrags (23.11.2026): festhalten, als Erinnerung zeigen, Vertragsende auf Wunsch übernehmen.
// Das PDF der Kündigung liegt bei den Dokumenten des Vertrags (Kategorie „Kündigung“).
import { useState } from "react";
import { Auswahl, Button, Datum, Dialog, Eingabe, Feld, Hinweis } from "../design";
import { useVertragAendern } from "../api/stammdaten";
import type { Mietvertrag } from "../api/stammdaten";

const DURCH: [string, string][] = [["mieter", "Mieter"], ["vermieter", "Vermieter"], ["einvernehmlich", "einvernehmlich (Aufhebung)"]];

export function KuendigungBereich({ vertrag }: { vertrag: Mietvertrag }) {
  const aendern = useVertragAendern(vertrag.id);
  const [offen, setOffen] = useState(false);
  const [w, setW] = useState<{ zum: string; eingang: string; durch: string; notiz: string }>({ zum: vertrag.kuendigung_zum ?? "", eingang: vertrag.kuendigung_eingang ?? "", durch: vertrag.kuendigung_durch ?? "mieter", notiz: vertrag.kuendigung_notiz ?? "" });
  const speichern = async () => {
    await aendern.mutateAsync({ kuendigung_zum: w.zum, kuendigung_eingang: w.eingang || null, kuendigung_durch: w.durch as "mieter", kuendigung_notiz: w.notiz.trim() || null });
    setOffen(false);
  };
  const durchText = DURCH.find(([k]) => k === vertrag.kuendigung_durch)?.[1];

  return (
    <div role="group" aria-label="Kündigung" className="flex flex-col gap-2 rounded-xl border border-line bg-surface px-4 py-3.5 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-[12.5px] text-muted">Kündigung</span>
        <span className="flex gap-1">
          <Button groesse="klein" variante="leise" onClick={() => setOffen(true)}>{vertrag.kuendigung_zum ? "Ändern" : "Kündigung erfassen"}</Button>
          {vertrag.kuendigung_zum ? (
            <Button groesse="klein" variante="leise" onClick={() => aendern.mutate({ kuendigung_zum: null, kuendigung_eingang: null, kuendigung_durch: null, kuendigung_notiz: null })}>Entfernen</Button>
          ) : null}
        </span>
      </div>
      {vertrag.kuendigung_zum ? (
        <>
          <span className="text-base font-semibold text-note">gekündigt zum <Datum iso={vertrag.kuendigung_zum} /></span>
          <span className="text-[13px] text-muted">
            {durchText ? `durch ${durchText}` : null}
            {vertrag.kuendigung_eingang ? <> · eingegangen am <Datum iso={vertrag.kuendigung_eingang} /></> : null}
            {vertrag.kuendigung_notiz ? ` · ${vertrag.kuendigung_notiz}` : null}
          </span>
          {vertrag.enddatum !== vertrag.kuendigung_zum ? (
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[13px] text-note">Vertragsende ist {vertrag.enddatum ? "ein anderes Datum" : "nicht gesetzt"}; bis dahin entstehen weiter Forderungen.</span>
              <Button groesse="klein" onClick={() => aendern.mutate({ enddatum: vertrag.kuendigung_zum })}>Vertragsende übernehmen</Button>
            </div>
          ) : null}
        </>
      ) : <span className="text-base font-semibold">nicht gekündigt</span>}
      {aendern.isError && !offen ? <Hinweis art="fehler">{aendern.error.message}</Hinweis> : null}
      <Dialog
        offen={offen}
        titel="Kündigung erfassen"
        beiSchliessen={() => setOffen(false)}
        aktionen={
          <>
            <Button variante="leise" onClick={() => setOffen(false)}>Abbrechen</Button>
            <Button variante="primaer" disabled={!w.zum || aendern.isPending} onClick={() => void speichern().catch(() => undefined)}>Speichern</Button>
          </>
        }
      >
        <div className="grid grid-cols-2 gap-3">
          <Feld label="Gekündigt zum"><Eingabe type="date" value={w.zum} onChange={(e) => setW({ ...w, zum: e.target.value })} /></Feld>
          <Feld label="Eingegangen am" hinweis="optional"><Eingabe type="date" value={w.eingang} onChange={(e) => setW({ ...w, eingang: e.target.value })} /></Feld>
          <Feld label="Gekündigt durch">
            <Auswahl value={w.durch} onChange={(e) => setW({ ...w, durch: e.target.value })}>{DURCH.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</Auswahl>
          </Feld>
          <Feld label="Notiz" hinweis="optional"><Eingabe value={w.notiz} onChange={(e) => setW({ ...w, notiz: e.target.value })} /></Feld>
        </div>
        <p className="mt-3 text-[12.5px] text-muted">Das Schreiben als PDF unter „Dokumente“ mit der Kategorie „Kündigung“ ablegen. Das Vertragsende wird nicht automatisch geändert.</p>
        {aendern.isError ? <div className="mt-2"><Hinweis art="fehler">{aendern.error.message}</Hinweis></div> : null}
      </Dialog>
    </div>
  );
}
