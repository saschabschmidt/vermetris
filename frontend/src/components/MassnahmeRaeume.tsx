// Räume aus dem Grundriss der Einheit einer Maßnahme zuordnen.
import { useState } from "react";
import { useMassnahmeRaeume } from "../api/bewirtschaftung";
import type { Massnahme } from "../api/bewirtschaftung";
import { useGrundriss, useGrundrisse } from "../api/grundrisse";
import type { GrundrissKurz } from "../api/grundrisse";
import { Auswahl, Datum, Feld, formatDatum, Hinweis } from "../design";
import { meter, qm } from "../lib/grundriss";
import type { Modell } from "../lib/grundriss";

/** Die am Meldedatum gültige Fassung; vor der ersten Fassung die erste. */
function vorschlag(fassungen: GrundrissKurz[], stichtag: string): number | null {
  const sortiert = [...fassungen].sort((a, b) => a.gueltig_ab.localeCompare(b.gueltig_ab));
  const gueltig = sortiert.filter((f) => f.gueltig_ab <= stichtag);
  return (gueltig.at(-1) ?? sortiert[0])?.id ?? null;
}

export function MassnahmeRaeume({ massnahme: m, einheitId }: { massnahme: Massnahme; einheitId: number }) {
  const fassungen = useGrundrisse(einheitId);
  const setzen = useMassnahmeRaeume();
  const [gewaehlt, setGewaehlt] = useState<number | null>(null);
  const bisher = m.raeume ?? [];
  const zugeordnet = bisher[0]?.grundriss_id ?? null;
  const fassungId = gewaehlt ?? zugeordnet ?? (fassungen.data ? vorschlag(fassungen.data, m.gemeldet_am) : null);
  const fassung = useGrundriss(einheitId, fassungId);

  if (fassungen.data?.length === 0) {
    return <section aria-label="Räume" className="flex flex-col gap-1">
      <h3 className="m-0 text-[13px] font-semibold">Räume</h3>
      <p className="m-0 text-[13px] text-muted">Für diese Einheit gibt es noch keinen digitalen Grundriss. Er lässt sich an der Einheit anlegen.</p>
    </section>;
  }
  const raeume = ((fassung.data?.modell as Modell | undefined)?.geschosse ?? []).flatMap((g) => g.raeume);
  const markiert = new Set(bisher.filter((r) => r.grundriss_id === fassungId).map((r) => r.raum_id));
  const umschalten = (raumId: string, an: boolean) => {
    const neu = new Set(markiert);
    if (an) neu.add(raumId); else neu.delete(raumId);
    const raum_ids = raeume.map((r) => r.id).filter((id) => neu.has(id));
    setzen.mutate({ id: m.id, body: { grundriss_id: fassungId, raum_ids } });
  };
  const fremd = bisher.filter((r) => r.grundriss_id !== fassungId);
  const mengen = (fassung.data?.mengen ?? []).filter((z) => markiert.has(z.id));
  const summe = (feld: "boden" | "wandflaeche" | "decke" | "sockelleisten") => {
    const werte = mengen.map((z) => z[feld]).filter((w) => w != null);
    return werte.length ? werte.reduce((a, w) => a + Number(w), 0) : null;
  };

  return <section aria-label="Räume" className="flex flex-col gap-2">
    <h3 className="m-0 text-[13px] font-semibold">Räume</h3>
    <div className="flex flex-wrap items-end gap-3">
      {(fassungen.data?.length ?? 0) > 1 ? <Feld label="Grundriss">
        <Auswahl value={fassungId ?? ""} onChange={(e) => setGewaehlt(Number(e.target.value))}>
          {fassungen.data?.map((f) => <option key={f.id} value={f.id}>gültig ab {formatDatum(f.gueltig_ab)}{f.bezeichnung ? ` · ${f.bezeichnung}` : ""}</option>)}
        </Auswahl>
      </Feld> : null}
      <div role="group" aria-label="Räume der Maßnahme" className="flex flex-wrap gap-x-4 gap-y-1 pb-1.5">
        {raeume.map((r) => <label key={r.id} className="flex items-center gap-1.5 text-sm">
          <input type="checkbox" checked={markiert.has(r.id)} disabled={setzen.isPending} onChange={(e) => umschalten(r.id, e.target.checked)} /> {r.name}
        </label>)}
      </div>
    </div>
    {mengen.length ? <dl aria-label="Mengen der Räume" className="m-0 flex flex-wrap gap-x-6 gap-y-1 text-sm [&_dd]:m-0 [&_dd]:font-semibold [&_dt]:text-muted">
      <div><dt>Boden</dt><dd>{qm(summe("boden"))}</dd></div>
      <div><dt>Wände</dt><dd>{qm(summe("wandflaeche"))}</dd></div>
      <div><dt>Decke</dt><dd>{qm(summe("decke"))}</dd></div>
      <div><dt>Sockelleisten</dt><dd>{meter(summe("sockelleisten"))}</dd></div>
      <p className="m-0 basis-full text-[12.5px] text-muted">Grobe Mengen aus dem Grundriss, kein Aufmaß; Einzelheiten am Grundriss der Einheit.</p>
    </dl> : null}
    {fremd.length ? <p className="m-0 text-[13px] text-muted">
      Bisher zugeordnet (Grundriss ab <Datum iso={fremd[0].gueltig_ab} />): {fremd.map((r) => r.name).join(", ")}. Eine Auswahl hier ersetzt diese Zuordnung.
    </p> : null}
    {setzen.isError ? <Hinweis art="fehler">{setzen.error.message}</Hinweis> : null}
  </section>;
}
