// Checkliste auf „Unterlagen für die Bank“: was vorliegt, was veraltet ist und was fehlt.
import { useState } from "react";
import { Link } from "react-router-dom";
import { useBankcheckliste, useBedarfSetzen, useFristSetzen } from "../api/bankcheckliste";
import type { ChecklistenZeile } from "../api/bankcheckliste";
import { dateiUrl, useHochladen } from "../api/dokumente";
import { Auswahl, Button, Datum, Dialog, Eingabe, FehlerAnzeige, Feld, Hinweis, Laden, Panel, StatusAnzeige, formatDatum } from "../design";
import type { Status } from "../design";

const STATUS: Record<ChecklistenZeile["status"], Status> = { vorhanden: "bezahlt", veraltet: "offen", fehlt: "ueberfaellig" };
const FRISTEN: [string, string][] = [["grundbuch", "Grundbuchauszug"], ["gebaeudeversicherung", "Gebäudeversicherung"]];
const schluessel = (z: ChecklistenZeile) => `${z.art}-${z.ort_typ}-${z.ort_id}`;

function anzahlText(zeilen: ChecklistenZeile[]): string {
  const zahl = (s: ChecklistenZeile["status"]) => zeilen.filter((z) => z.aktiv && z.status === s).length;
  const teile = [[zahl("fehlt"), zahl("fehlt") === 1 ? "fehlt" : "fehlen"], [zahl("veraltet"), "veraltet"], [zahl("vorhanden"), "vorhanden"]] as const;
  return teile.filter(([n]) => n > 0).map(([n, text]) => `${n} ${text}`).join(", ") || "nichts benötigt";
}

function Zeile({ z, hochladen, bedarf, gesperrt }: { z: ChecklistenZeile; hochladen: () => void; bedarf: () => void; gesperrt: boolean }) {
  const name = `${z.titel}, ${z.ort}`;
  return (
    <li aria-label={name} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-t border-line-soft py-2.5">
      <div className={`min-w-0 flex-1 basis-72 ${z.aktiv ? "" : "text-muted"}`}>
        <div><span className="font-medium">{z.titel}</span> <span className="text-muted">· {z.ort}</span></div>
        <div className="flex flex-wrap gap-x-2 text-[12.5px] text-muted">
          {z.datum && !z.text?.includes(formatDatum(z.datum)) ? <Datum iso={z.datum} /> : null}
          {z.text ? <span>{z.text}</span> : null}
          {z.dokumente.map((d) => <a key={d.id} href={dateiUrl(d.id)} target="_blank" rel="noreferrer" className="break-all text-accent-text underline">{d.dateiname}</a>)}
          {z.art === "energieausweis" ? <Link to={`/objekte/${z.immobilie_id}?reiter=unterlagen`} className="text-accent-text underline">Angaben am Objekt</Link> : null}
          {z.art === "modernisierungen" ? <Link to="/instandhaltung" className="text-accent-text underline">Maßnahmen</Link> : null}
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {z.aktiv ? <StatusAnzeige status={STATUS[z.status]}>{z.status}</StatusAnzeige> : <span className="text-[13px] text-muted">nicht benötigt</span>}
        {z.aktiv && z.ablageorte.length ? <Button groesse="klein" aria-label={`${name}: hochladen`} onClick={hochladen}>Hochladen</Button> : null}
        <Button groesse="klein" variante="leise" disabled={gesperrt} aria-label={`${name}: ${z.aktiv ? "nicht benötigt" : "wieder benötigt"}`} onClick={bedarf}>
          {z.aktiv ? "Nicht benötigt" : "Doch benötigt"}
        </Button>
      </div>
    </li>
  );
}

function HochladenDialog({ z, schliessen }: { z: ChecklistenZeile; schliessen: () => void }) {
  const hochladen = useHochladen();
  const [datei, setDatei] = useState<File | null>(null);
  const [datum, setDatum] = useState("");
  const [ort, setOrt] = useState(0);
  const ziel = z.ablageorte[ort];
  const mitAlter = z.frist_monate !== null || z.art === "weg_protokoll";
  return (
    <Dialog offen titel={`${z.titel} hochladen`} beiSchliessen={schliessen} aktionen={<>
      <Button variante="leise" onClick={schliessen}>Abbrechen</Button>
      <Button variante="primaer" disabled={!datei || (mitAlter && !datum) || hochladen.isPending} onClick={() => {
        if (datei && z.kategorie) {
          hochladen.mutate({ datei, objekt_typ: ziel.typ, objekt_id: ziel.id, kategorie: z.kategorie, dokument_datum: datum || undefined }, { onSuccess: schliessen });
        }
      }}>{hochladen.isPending ? "Wird hochgeladen …" : "Hochladen"}</Button>
    </>}>
      <div className="flex flex-col gap-3">
        <Feld label="Datei" hinweis="PDF, JPG oder PNG, bis 25 MB">
          <input type="file" accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png" onChange={(e) => setDatei(e.target.files?.[0] ?? null)} />
        </Feld>
        <Feld label="Datum des Dokuments" hinweis={mitAlter ? "Daraus ergibt sich, ob die Unterlage noch aktuell ist." : "optional"}>
          <Eingabe type="date" value={datum} onChange={(e) => setDatum(e.target.value)} />
        </Feld>
        {z.ablageorte.length > 1 ? <Feld label="Ablegen bei" hinweis="Am Erwerb gilt das Dokument für alle seine Einheiten.">
          <Auswahl value={ort} onChange={(e) => setOrt(Number(e.target.value))}>
            {z.ablageorte.map((o, i) => <option key={`${o.typ}-${o.id}`} value={i}>{o.typ === "erwerb" ? "Erwerb" : "Einheit"}: {o.name}</option>)}
          </Auswahl>
        </Feld> : null}
        {z.personenbezogen ? <p className="m-0 text-[12.5px] text-muted">Der Mietvertrag enthält Daten der Mieter. Soll die Bank ihn geschwärzt bekommen, lade die geschwärzte Fassung hoch.</p> : null}
        {hochladen.isError ? <Hinweis art="fehler" titel="Nicht hochgeladen">{hochladen.error.message}</Hinweis> : null}
      </div>
    </Dialog>
  );
}

function Frist({ art, name, monate }: { art: string; name: string; monate: number }) {
  const setzen = useFristSetzen();
  return (
    <label className="flex flex-wrap items-center gap-2">
      {name} gilt als aktuell für
      <Eingabe key={monate} type="number" min={1} max={120} defaultValue={monate} className="w-20" aria-label={`${name}: Frist in Monaten`} onBlur={(e) => {
        const neu = e.target.valueAsNumber;
        if (Number.isInteger(neu) && neu >= 1 && neu <= 120) {
          if (neu !== monate) setzen.mutate({ art, monate: neu });
        } else e.target.value = String(monate);
      }} />
      Monate
      {setzen.isError ? <span role="alert" className="text-danger">{setzen.error.message}</span> : null}
    </label>
  );
}

export function UnterlagenchecklistePanel({ stichtag, einheitIds }: { stichtag: string; einheitIds: number[] | null }) {
  const abfrage = useBankcheckliste(stichtag, einheitIds);
  const bedarf = useBedarfSetzen();
  const [nurOffene, setNurOffene] = useState(false);
  const [abgewaehlte, setAbgewaehlte] = useState(false);
  const [upload, setUpload] = useState<ChecklistenZeile | null>(null);
  const zeilen = abfrage.data?.zeilen ?? [];
  const ohneBedarf = zeilen.filter((z) => !z.aktiv).length;
  const sichtbar = (z: ChecklistenZeile) => (z.aktiv ? !nurOffene || z.status !== "vorhanden" : abgewaehlte);
  const haeuser = [...new Map(zeilen.map((z) => [z.immobilie_id, z.objekt]))];

  return (
    <Panel titel="Checkliste der Unterlagen">
      {einheitIds?.length === 0 ? <p className="m-0 px-4 pb-4 text-sm text-muted">Keine Einheit ausgewählt.</p>
        : abfrage.isPending ? <Laden /> : abfrage.isError ? <FehlerAnzeige fehler={abfrage.error} erneut={() => abfrage.refetch()} /> : (
          <div className="flex flex-col gap-3 px-4 pb-4 text-sm">
            <p className="m-0 text-muted">Unterlagen, die Banken üblicherweise verlangen. Vermetris sucht sie an Einheit, Erwerb und Objekt; ein Dokument am Objekt gilt für alle seine Einheiten.</p>
            <div className="flex flex-wrap items-center gap-x-6 gap-y-2">
              {zeilen.length ? <strong className="font-medium">{anzahlText(zeilen)}</strong> : null}
              <label className="flex items-center gap-2"><input type="checkbox" checked={nurOffene} onChange={(e) => setNurOffene(e.target.checked)} />Nur fehlende und veraltete</label>
              {ohneBedarf ? <label className="flex items-center gap-2"><input type="checkbox" checked={abgewaehlte} onChange={(e) => setAbgewaehlte(e.target.checked)} />Nicht benötigte zeigen ({ohneBedarf})</label> : null}
            </div>
            {bedarf.isError ? <Hinweis art="fehler">{bedarf.error.message}</Hinweis> : null}
            {haeuser.map(([id, name]) => {
              const eigene = zeilen.filter((z) => z.immobilie_id === id);
              const gezeigt = eigene.filter(sichtbar);
              return (
                <details key={id} open={haeuser.length === 1}>
                  <summary className="cursor-pointer py-1.5"><span className="font-semibold">{name}</span> <span className="text-muted">· {anzahlText(eigene)}</span></summary>
                  {gezeigt.length ? <ul className="m-0 list-none p-0" aria-label={`Unterlagen ${name}`}>
                    {gezeigt.map((z) => <Zeile key={schluessel(z)} z={z} gesperrt={bedarf.isPending} hochladen={() => setUpload(z)}
                      bedarf={() => bedarf.mutate({ art: z.art, ort_typ: z.ort_typ, ort_id: z.ort_id, benoetigt: !z.aktiv })} />)}
                  </ul> : <p className="m-0 pb-2 text-muted">Alles vorhanden.</p>}
                </details>
              );
            })}
            {abfrage.data.hinweise.map((h) => <p key={h} className="m-0 text-muted">{h}</p>)}
            <div className="flex flex-wrap gap-x-8 gap-y-2 border-t border-line pt-3">
              {FRISTEN.map(([art, name]) => <Frist key={art} art={art} name={name} monate={abfrage.data.fristen[art]} />)}
            </div>
          </div>
        )}
      {upload ? <HochladenDialog key={schluessel(upload)} z={upload} schliessen={() => setUpload(null)} /> : null}
    </Panel>
  );
}
