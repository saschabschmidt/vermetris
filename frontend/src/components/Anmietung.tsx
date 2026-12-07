// Anmietung zur Untervermietung: Hauptmietvertrag über eine oder
// mehrere Einheiten, die weitervermietet werden. Erscheint nur, wenn eine Anmietung erfasst ist;
// sonst bleibt nur der leise Knopf „Angemietet erfassen“ bei den Stammdaten (schlank halten).
import { useState } from "react";
import { Betrag, BetragEingabe, Button, Datum, Dialog, Eingabe, Feld, Hinweis, Panel } from "../design";
import { useAnmietungLoeschen, useAnmietungSpeichern } from "../api/anmietungen";
import type { Anmietung, AnmietungIn } from "../api/anmietungen";
import { einheitName, useEinheiten } from "../api/stammdaten";
import type { Einheit } from "../api/stammdaten";
import { betragAlsText, heute, parseBetrag } from "../lib/zahlen";

export function AnmietungBereich({ einheit, anmietungen }: { einheit: Einheit; anmietungen: Anmietung[] }) {
  const [bearbeiten, setBearbeiten] = useState<Anmietung | null>(null);
  const loeschen = useAnmietungLoeschen();
  return (
    <Panel titel="Angemietet (Untervermietung)">
      <div className="flex flex-col gap-3 px-4 pb-4 text-sm">
        {anmietungen.map((a) => (
          <section key={a.id} aria-label={`Anmietung bei ${a.hauptvermieter}`} className="flex flex-col gap-1.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span>Hauptvermieter: <strong>{a.hauptvermieter}</strong> · seit <Datum iso={a.beginn} />{a.ende ? <> bis <Datum iso={a.ende} /></> : null}</span>
              <span className="flex gap-1">
                <Button groesse="klein" variante="leise" onClick={() => setBearbeiten(a)}>Bearbeiten</Button>
                <Button groesse="klein" variante="leise" onClick={() => loeschen.mutate(a.id)} disabled={loeschen.isPending}>Löschen</Button>
              </span>
            </div>
            <ul className="m-0 list-none p-0" aria-label="Angemietete Einheiten">
              {a.einheiten.map((x) => (
                <li key={x.einheit_id}>
                  {x.objekt ? `${x.objekt} · ` : ""}{x.bezeichnung}
                  {x.bis ? <> · bis <Datum iso={x.bis} />{x.durch_erwerb ? " (erworben)" : ""}</> : null}
                </li>
              ))}
            </ul>
            {a.kaution != null || a.ortsuebliche_miete != null ? (
              <span className="text-muted">
                {a.kaution != null ? <>Kaution an den Hauptvermieter: <Betrag wert={a.kaution} waehrung /></> : null}
                {a.kaution != null && a.ortsuebliche_miete != null ? " · " : null}
                {a.ortsuebliche_miete != null ? <>ortsübliche Miete: <Betrag wert={a.ortsuebliche_miete} waehrung /> je Monat</> : null}
              </span>
            ) : null}
            {a.notiz ? <span className="text-muted">{a.notiz}</span> : null}
            {a.hinweise.map((h) => <Hinweis key={h} art="info">{h}</Hinweis>)}
          </section>
        ))}
        <p className="m-0 text-[13px] text-muted">
          Die Miete an den Hauptvermieter als Ausgabe der Einheit mit der Kategorie „Miete an Hauptvermieter“ erfassen,
          die Untermiete als gewöhnlichen Mietvertrag. Keine Abschreibung, solange die Einheit nicht gekauft ist.
        </p>
        {loeschen.isError ? <Hinweis art="fehler">{loeschen.error.message}</Hinweis> : null}
      </div>
      {bearbeiten ? <AnmietungDialog einheit={einheit} anmietung={bearbeiten} schliessen={() => setBearbeiten(null)} /> : null}
    </Panel>
  );
}

export function AnmietungDialog({ einheit, anmietung, schliessen }: { einheit: Einheit; anmietung?: Anmietung; schliessen: () => void }) {
  const speichern = useAnmietungSpeichern();
  const alle = useEinheiten().data ?? [];
  const imObjekt = alle.filter((e) => e.immobilie_id === einheit.immobilie_id);
  const [f, setF] = useState({
    hauptvermieter: anmietung?.hauptvermieter ?? "",
    beginn: anmietung?.beginn ?? heute(),
    ende: anmietung?.ende ?? "",
    kaution: anmietung?.kaution != null ? betragAlsText(anmietung.kaution) : "",
    ortsueblich: anmietung?.ortsuebliche_miete != null ? betragAlsText(anmietung.ortsuebliche_miete) : "",
    notiz: anmietung?.notiz ?? "",
  });
  const [gewaehlt, setGewaehlt] = useState<Record<number, string>>(() => anmietung
    ? Object.fromEntries(anmietung.einheiten.map((x) => [x.einheit_id, x.ende ?? ""]))
    : { [einheit.id]: "" });
  // Einheiten anderer Objekte bleiben bei der Bearbeitung erhalten, auch wenn sie hier nicht wählbar sind.
  const auswahl = [...imObjekt, ...alle.filter((e) => e.immobilie_id !== einheit.immobilie_id && e.id in gewaehlt)];
  const ids = Object.keys(gewaehlt).map(Number);
  const umschalten = (id: number) => setGewaehlt((g) => {
    const neu = { ...g };
    if (id in neu) delete neu[id]; else neu[id] = "";
    return neu;
  });
  const fehler = !f.hauptvermieter.trim() ? "Bitte den Hauptvermieter angeben."
    : !f.beginn ? "Bitte den Beginn angeben."
    : !ids.length ? "Bitte mindestens eine Einheit wählen." : null;
  const body: AnmietungIn = {
    hauptvermieter: f.hauptvermieter.trim(), beginn: f.beginn, ende: f.ende || null,
    kaution: parseBetrag(f.kaution), ortsuebliche_miete: parseBetrag(f.ortsueblich), notiz: f.notiz.trim() || null,
    einheiten: ids.map((id) => ({ einheit_id: id, ende: gewaehlt[id] || null })),
  };
  return (
    <Dialog offen titel={anmietung ? "Anmietung bearbeiten" : "Angemietet erfassen"} beiSchliessen={schliessen}
      aktionen={<>
        <Button variante="leise" onClick={schliessen}>Abbrechen</Button>
        <Button disabled={!!fehler || speichern.isPending}
          onClick={() => speichern.mutate({ id: anmietung?.id, body }, { onSuccess: schliessen })}>Speichern</Button>
      </>}>
      <div className="flex flex-col gap-3">
        <p className="m-0 text-[13px] text-muted">
          Für Einheiten, die du selbst mietest und weitervermietest. Ein Hauptmietvertrag kann mehrere Einheiten umfassen,
          etwa Wohnung und Garage. Kaufst du eine Einheit später, endet ihre Anmietung automatisch mit dem Übergang.
        </p>
        <Feld label="Hauptvermieter"><Eingabe value={f.hauptvermieter} maxLength={200} onChange={(e) => setF({ ...f, hauptvermieter: e.target.value })} /></Feld>
        <div className="flex flex-wrap gap-3">
          <Feld label="Beginn"><Eingabe type="date" value={f.beginn} onChange={(e) => setF({ ...f, beginn: e.target.value })} /></Feld>
          <Feld label="Ende" hinweis="leer = läuft"><Eingabe type="date" value={f.ende} onChange={(e) => setF({ ...f, ende: e.target.value })} /></Feld>
        </div>
        <fieldset className="m-0 flex flex-col gap-1.5 rounded-lg border border-line p-3">
          <legend className="px-1 text-[12.5px] text-muted">Angemietete Einheiten</legend>
          {auswahl.map((e) => (
            <div key={e.id} className="flex flex-wrap items-center gap-2 text-sm">
              <label className="flex items-center gap-1.5">
                <input type="checkbox" checked={e.id in gewaehlt} onChange={() => umschalten(e.id)} />
                {einheitName(e)}
              </label>
              {e.id in gewaehlt && ids.length > 1 ? (
                <Feld label={`Ende ${einheitName(e)}`} hinweis="nur wenn abweichend">
                  <Eingabe type="date" value={gewaehlt[e.id]} onChange={(ev) => setGewaehlt({ ...gewaehlt, [e.id]: ev.target.value })} />
                </Feld>
              ) : null}
            </div>
          ))}
        </fieldset>
        <div className="flex flex-wrap gap-3">
          <Feld label="Kaution an den Hauptvermieter (€)" hinweis="optional"><BetragEingabe value={f.kaution} onChange={(e) => setF({ ...f, kaution: e.target.value })} className="w-32" /></Feld>
          <Feld label="Ortsübliche Miete je Monat (€)" hinweis="optional, für den Hinweis zur verbilligten Vermietung"><BetragEingabe value={f.ortsueblich} onChange={(e) => setF({ ...f, ortsueblich: e.target.value })} className="w-32" /></Feld>
        </div>
        <Feld label="Notiz" hinweis="optional"><Eingabe value={f.notiz} maxLength={2000} onChange={(e) => setF({ ...f, notiz: e.target.value })} /></Feld>
        {fehler ? <Hinweis art="info">{fehler}</Hinweis> : null}
        {speichern.isError ? <Hinweis art="fehler">{speichern.error.message}</Hinweis> : null}
      </div>
    </Dialog>
  );
}
