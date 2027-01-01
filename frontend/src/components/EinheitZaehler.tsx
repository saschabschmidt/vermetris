// Zähler der Einheit: Vorlage für neue Übergabeprotokolle.
import { useState } from "react";
import { useEinheitZaehler, useEinheitZaehlerSetzen } from "../api/uebergaben";
import type { EinheitZaehler } from "../api/uebergaben";
import { Button, Dialog, Eingabe, FehlerAnzeige, Feld, Hinweis, Laden, Panel, formatDatum } from "../design";

type Zeile = EinheitZaehler & { id: number };
const LEER: EinheitZaehler = { bezeichnung: "", nummer: "", ort: "", masseinheit: "" };

/** Zähler aus dem Protokoll in die Liste: Fehlt dort nur die Nummer, wird sie ergänzt, sonst kommt eine Zeile dazu. */
function ergaenzen(liste: EinheitZaehler[], neue: EinheitZaehler[]): EinheitZaehler[] {
  const ergebnis = [...liste];
  for (const n of neue) {
    const offen = ergebnis.findIndex((z) => !z.nummer && z.bezeichnung.toLowerCase() === n.bezeichnung.toLowerCase()
      && (!z.ort || !n.ort || z.ort.toLowerCase() === n.ort.toLowerCase()));
    if (offen >= 0 && n.nummer) ergebnis[offen] = { ...ergebnis[offen], nummer: n.nummer, ort: ergebnis[offen].ort || n.ort };
    else ergebnis.push(n);
  }
  return ergebnis;
}

function ZaehlerDialog({ einheitId, start, ausProtokoll, schliessen }: {
  einheitId: number; start: EinheitZaehler[]; ausProtokoll: EinheitZaehler[]; schliessen: () => void;
}) {
  const setzen = useEinheitZaehlerSetzen(einheitId);
  const nummeriert = (liste: EinheitZaehler[], ab: number): Zeile[] => liste.map((z, i) => ({ ...z, id: ab + i }));
  const [zeilen, setZeilen] = useState<Zeile[]>(() => nummeriert(start, 0));
  const [naechste, setNaechste] = useState(start.length);
  const [uebernommen, setUebernommen] = useState(false);
  const aendern = (id: number, werte: Partial<EinheitZaehler>) => setZeilen((alle) => alle.map((z) => (z.id === id ? { ...z, ...werte } : z)));
  const ohneId = () => zeilen.map(({ bezeichnung, nummer, ort, masseinheit }) => ({ bezeichnung, nummer, ort, masseinheit }));
  const anhaengen = (liste: EinheitZaehler[]) => {
    setZeilen(nummeriert(liste, naechste));
    setNaechste(naechste + liste.length);
  };
  return (
    <Dialog offen sehrBreit titel="Zähler der Einheit" beiSchliessen={schliessen} schliessenGesperrt={setzen.isPending}>
      <form className="flex flex-col gap-3" onSubmit={(e) => {
        e.preventDefault();
        setzen.mutate(ohneId(), { onSuccess: schliessen });
      }}>
        <p className="m-0 text-[13px] text-muted">
          Trage ein, welche Zähler zu dieser Einheit gehören, auch ohne Nummer. Heizkostenverteiler gehen ebenso, am besten mit dem Raum als Ort.
          Eine leere Liste heißt: Die Einheit hat keine eigenen Zähler.
        </p>
        {zeilen.map((z) => (
          <div key={z.id} role="group" aria-label={z.bezeichnung || "Neuer Zähler"} className="flex flex-wrap items-end gap-2">
            <Feld label="Zähler"><Eingabe required maxLength={200} value={z.bezeichnung} placeholder="z. B. Gas" onChange={(e) => aendern(z.id, { bezeichnung: e.target.value })} className="w-44" /></Feld>
            <Feld label="Nummer"><Eingabe maxLength={200} value={z.nummer} onChange={(e) => aendern(z.id, { nummer: e.target.value })} className="w-44" /></Feld>
            <Feld label="Ort"><Eingabe maxLength={200} value={z.ort} placeholder="z. B. Keller" onChange={(e) => aendern(z.id, { ort: e.target.value })} className="w-44" /></Feld>
            <Feld label="Maßeinheit"><Eingabe maxLength={20} value={z.masseinheit} placeholder="z. B. kWh" onChange={(e) => aendern(z.id, { masseinheit: e.target.value })} className="w-24" /></Feld>
            <span className="ml-auto"><Button type="button" groesse="klein" variante="leise" aria-label={`${z.bezeichnung || "Zeile"} entfernen`}
              onClick={() => setZeilen((alle) => alle.filter((x) => x.id !== z.id))}>Entfernen</Button></span>
          </div>
        ))}
        <span className="flex flex-wrap gap-2">
          <Button type="button" groesse="klein" onClick={() => {
            setZeilen((alle) => [...alle, { ...LEER, id: naechste }]);
            setNaechste(naechste + 1);
          }}>Zähler hinzufügen</Button>
          {ausProtokoll.length && !uebernommen ? <Button type="button" groesse="klein" onClick={() => {
            anhaengen(ergaenzen(ohneId(), ausProtokoll));
            setUebernommen(true);
          }}>Aus dem letzten Protokoll ergänzen</Button> : null}
        </span>
        {setzen.isError ? <Hinweis art="fehler">{setzen.error.message}</Hinweis> : null}
        <div className="flex flex-wrap justify-end gap-2">
          <Button type="button" variante="leise" onClick={schliessen} disabled={setzen.isPending}>Abbrechen</Button>
          <Button type="submit" variante="primaer" disabled={setzen.isPending}>Speichern</Button>
        </div>
      </form>
    </Dialog>
  );
}

export function EinheitZaehlerBereich({ einheitId }: { einheitId: number }) {
  const zaehler = useEinheitZaehler(einheitId);
  const [offen, setOffen] = useState(false);
  const d = zaehler.data;
  const text = (z: EinheitZaehler) => [z.nummer ? `Nr. ${z.nummer}` : "Nummer fehlt", z.ort, z.masseinheit].filter(Boolean).join(" · ");
  return (
    <Panel titel="Zähler" aktionen={d ? <Button groesse="klein" onClick={() => setOffen(true)}>{d.zaehler ? "Zähler bearbeiten" : "Zähler hinterlegen"}</Button> : undefined}>
      {zaehler.isPending ? <Laden /> : zaehler.isError ? <FehlerAnzeige fehler={zaehler.error} erneut={() => zaehler.refetch()} /> : d?.zaehler?.length ? (
        <ul className="m-0 grid list-none gap-1 px-4 pb-4 text-sm">
          {d.zaehler.map((z, i) => <li key={i}>{z.bezeichnung} <span className="text-muted">· {text(z)}</span></li>)}
        </ul>
      ) : (
        <p className="m-0 px-4 pb-4 text-sm text-muted">
          {d?.zaehler ? "Diese Einheit hat keine eigenen Zähler."
            : d?.vorschlag.length ? <>Noch nicht hinterlegt. Ein Übergabeprotokoll schlägt bis dahin {d.protokoll_vom ? `die Zähler aus dem Protokoll vom ${formatDatum(d.protokoll_vom)}` : "die üblichen"} vor: {d.vorschlag.map((z) => z.bezeichnung).join(", ")}.</>
              : "Noch nicht hinterlegt."}
        </p>
      )}
      {offen && d ? <ZaehlerDialog einheitId={einheitId} start={d.zaehler ?? d.vorschlag} ausProtokoll={d.zaehler ? d.vorschlag : []} schliessen={() => setOffen(false)} /> : null}
    </Panel>
  );
}
