// Eigentum je Einheit: Anteile als Bruch, je Einheit höchstens 1, keine Überlappung je Eigentümer.
import { useState } from "react";
import { Auswahl, Button, Datum, Eingabe, Feld, Hinweis, Panel } from "../design";
import { useAnteilAendern, useAnteile, useAnteileAnlegen, useAnteilLoeschen, useEigentuemer, useEigentuemerAnlegen } from "../api/eigentum";
import { einheitName, useEinheiten } from "../api/stammdaten";
import { heute } from "../lib/zahlen";

function aktivAm(a: { gueltig_ab: string; gueltig_bis?: string | null }, tag: string): boolean {
  return a.gueltig_ab <= tag && (!a.gueltig_bis || tag <= a.gueltig_bis);
}

export function EigentumBereich({ immobilieId, einheitId }: { immobilieId: number; einheitId?: number }) {
  const eigentuemer = useEigentuemer();
  const einheiten = useEinheiten();
  const anteile = useAnteile(immobilieId);
  const anlegen = useAnteileAnlegen();
  const aendern = useAnteilAendern();
  const loeschen = useAnteilLoeschen();
  const neuerEigentuemer = useEigentuemerAnlegen();
  const meine = (einheiten.data ?? []).filter((e) => e.immobilie_id === immobilieId && (einheitId === undefined || e.id === einheitId));
  const [w, setW] = useState({ eigentuemer: "", name: "", anteil: "1", ab: heute() });
  const [auswahl, setAuswahl] = useState<number[] | null>(null);
  const gewaehlt = auswahl ?? meine.map((e) => e.id);
  const tag = heute();
  const name = (id: number) => eigentuemer.data?.find((e) => e.id === id)?.name ?? `Eigentümer ${id}`;
  const fehler = anlegen.error ?? aendern.error ?? neuerEigentuemer.error ?? loeschen.error;
  const liste = (anteile.data ?? []).filter((a) => einheitId === undefined || a.einheit_id === einheitId);

  const hinzufuegen = async () => {
    let eid = w.eigentuemer === "neu" ? undefined : Number(w.eigentuemer);
    if (w.eigentuemer === "neu") {
      const e = await neuerEigentuemer.mutateAsync({ name: w.name.trim(), typ: "natuerliche_person" }).catch(() => undefined);
      eid = e?.id;
    }
    if (!eid) return;
    await anlegen
      .mutateAsync({ eigentuemer_id: eid, einheit_ids: gewaehlt, anteil: w.anteil.trim(), gueltig_ab: w.ab })
      .then(() => setW({ eigentuemer: "", name: "", anteil: "1", ab: heute() }))
      .catch(() => undefined);
  };

  return (
    <Panel titel={einheitId === undefined ? "Eigentum je Einheit" : "Eigentum"}>
      <div className="flex flex-col gap-3 px-4 pb-4">
        {meine.length === 0 ? <p className="m-0 text-[13px] text-muted">Eigentum hängt an den Einheiten. Lege zuerst eine Einheit an.</p> : null}
        {liste.length ? (
          <ul className="m-0 list-none p-0 text-sm" aria-label="Eigentumsanteile">
            {meine.map((e) => {
              const eigene = liste.filter((a) => a.einheit_id === e.id);
              if (!eigene.length) return null;
              const summeHeute = eigene.filter((a) => aktivAm(a, tag)).reduce((s, a) => s + a.zaehler / a.nenner, 0);
              return (
                <li key={e.id} className="border-t border-line-soft py-1.5">
                  {einheitId === undefined ? <span className="font-semibold">{einheitName(e)}</span> : null}
                  {Math.abs(summeHeute - 1) > 1e-9 ? <span className="ml-2 text-[12.5px] text-note">heute {Math.round(summeHeute * 10000) / 100} % zugeordnet</span> : null}
                  {eigene.map((a) => (
                    <div key={a.id} className={`flex items-center justify-between gap-3 pl-3 ${aktivAm(a, tag) ? "" : "text-muted"}`}>
                      <span>{name(a.eigentuemer_id)} · {a.anteil} ({String(a.prozent).replace(".", ",")} %) · ab <Datum iso={a.gueltig_ab} />{a.gueltig_bis ? <> bis <Datum iso={a.gueltig_bis} /></> : null}</span>
                      <span className="flex items-center gap-1">
                        {!a.gueltig_bis ? <Button groesse="klein" variante="leise" onClick={() => aendern.mutate({ id: a.id, body: { gueltig_bis: tag } })}>Beenden</Button> : null}
                        <Button groesse="klein" variante="leise" aria-label={`Anteil von ${name(a.eigentuemer_id)} an ${einheitName(e)} löschen`} onClick={() => loeschen.mutate(a.id)}>×</Button>
                      </span>
                    </div>
                  ))}
                </li>
              );
            })}
          </ul>
        ) : meine.length ? <p className="m-0 text-[13px] text-muted">Noch keine Eigentümer erfasst. Mit Anteilen lassen sich Ergebnis, Cashflow und Steueraufstellung je Eigentümer auswerten.</p> : null}
        {meine.length ? (
          <div className="flex flex-col gap-2">
            <div className="flex flex-wrap items-end gap-2">
              <Feld label="Eigentümer">
                <Auswahl value={w.eigentuemer} onChange={(e) => setW({ ...w, eigentuemer: e.target.value })}>
                  <option value="">Bitte wählen</option>
                  {eigentuemer.data?.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
                  <option value="neu">Neuer Eigentümer …</option>
                </Auswahl>
              </Feld>
              {w.eigentuemer === "neu" ? <Feld label="Name"><Eingabe value={w.name} onChange={(e) => setW({ ...w, name: e.target.value })} className="w-40" /></Feld> : null}
              <Feld label="Anteil" hinweis="Bruch, z. B. 1/2; 1 = allein"><Eingabe value={w.anteil} onChange={(e) => setW({ ...w, anteil: e.target.value })} className="w-24" /></Feld>
              <Feld label="Gültig ab"><Eingabe type="date" value={w.ab} onChange={(e) => setW({ ...w, ab: e.target.value })} /></Feld>
              <Button
                disabled={!w.eigentuemer || (w.eigentuemer === "neu" && !w.name.trim()) || !w.anteil.trim() || gewaehlt.length === 0 || anlegen.isPending}
                onClick={hinzufuegen}
              >
                Eigentum erfassen
              </Button>
            </div>
            {einheitId === undefined ? <fieldset className="m-0 flex flex-wrap gap-x-4 gap-y-1 border-0 p-0">
              <legend className="mb-1 text-[12.5px] text-muted">Für diese Einheiten</legend>
              {meine.map((e) => (
                <label key={e.id} className="flex items-center gap-1.5 text-sm">
                  <input type="checkbox" checked={gewaehlt.includes(e.id)}
                    onChange={() => setAuswahl(gewaehlt.includes(e.id) ? gewaehlt.filter((x) => x !== e.id) : [...gewaehlt, e.id])} />
                  {einheitName(e)}
                </label>
              ))}
            </fieldset> : null}
          </div>
        ) : null}
        {fehler ? <Hinweis art="fehler">{fehler.message}</Hinweis> : null}
      </div>
    </Panel>
  );
}
