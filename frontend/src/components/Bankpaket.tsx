// ZIP-Paket für die Bank: erst die vollständige Dateiliste, dann erstellen.
import { useState } from "react";
import { useBisherigePakete, usePaketErstellen, usePaketInhalt } from "../api/bankcheckliste";
import type { PaketDatei, PaketUmfang } from "../api/bankcheckliste";
import { groesseText } from "../api/dokumente";
import { Button, Dialog, FehlerAnzeige, Hinweis, Laden, formatDatum, formatZeitpunkt } from "../design";

const gruppe = (d: PaketDatei) => (d.pfad.includes("/") ? d.pfad.split("/")[1].replaceAll("_", " ") : "Berichte");

function Dateizeile({ d, gewaehlt, umschalten }: { d: PaketDatei; gewaehlt: boolean; umschalten: () => void }) {
  const angaben = [d.datum ? formatDatum(d.datum) : null, d.hinweis, d.original, d.groesse ? groesseText(d.groesse) : null].filter(Boolean).join(" · ");
  return (
    <li className="border-t border-line-soft py-2">
      <label className={`flex items-baseline gap-2 ${d.verfuegbar ? "" : "text-muted"}`}>
        <input type="checkbox" className="translate-y-0.5" checked={gewaehlt} disabled={!d.verfuegbar} onChange={umschalten} />
        <span className="min-w-0">
          <span className="font-medium">{d.titel}</span>
          {d.personenbezogen ? <span className="ml-2 rounded border border-line px-1.5 text-[12px] text-warn">Mieterdaten</span> : null}
          <span className="block break-words text-[12.5px] text-muted">{angaben}</span>
        </span>
      </label>
    </li>
  );
}

function BisherigePakete() {
  const pakete = useBisherigePakete();
  if (!pakete.data?.length) return null;
  return (
    <details>
      <summary className="cursor-pointer text-muted">Bisher erstellte Pakete ({pakete.data.length})</summary>
      <ul className="m-0 list-none p-0">
        {pakete.data.map((p) => (
          <li key={p.id} className="border-t border-line-soft py-2">
            <div>{formatZeitpunkt(p.erstellt_am)} · Stichtag {formatDatum(p.stichtag)} · {p.einheiten.join(", ")}</div>
            <div className="break-words text-[12.5px] text-muted">{p.dateien.join(" · ")}</div>
          </li>
        ))}
      </ul>
    </details>
  );
}

export function BankpaketDialog({ umfang, schliessen }: { umfang: PaketUmfang; schliessen: () => void }) {
  const inhalt = usePaketInhalt(umfang);
  const erstellen = usePaketErstellen();
  // Nur Abweichungen von der Vorauswahl, damit sie nach dem Neuladen der Liste gültig bleiben.
  const [umgeschaltet, setUmgeschaltet] = useState<Set<string>>(new Set());
  const dateien = inhalt.data?.dateien ?? [];
  const istGewaehlt = (d: PaketDatei) => d.verfuegbar && d.vorausgewaehlt !== umgeschaltet.has(d.schluessel);
  const gewaehlt = dateien.filter(istGewaehlt);
  const umschalten = (schluessel: string) => {
    erstellen.reset();
    setUmgeschaltet((alt) => {
      const neu = new Set(alt);
      if (!neu.delete(schluessel)) neu.add(schluessel);
      return neu;
    });
  };
  const gruppen = [...new Set(dateien.map(gruppe))];

  return (
    <Dialog offen breit titel="Paket für die Bank" beiSchliessen={schliessen} schliessenGesperrt={erstellen.isPending} ohneVerlustschutz aktionen={<>
      <Button variante="leise" disabled={erstellen.isPending} onClick={schliessen}>Schließen</Button>
      <Button variante="primaer" disabled={!gewaehlt.length || erstellen.isPending}
        onClick={() => erstellen.mutate({ ...umfang, dateien: gewaehlt.map((d) => d.schluessel) }, { onError: () => void inhalt.refetch() })}>
        {erstellen.isPending ? "Wird erstellt …" : `ZIP mit ${gewaehlt.length} ${gewaehlt.length === 1 ? "Datei" : "Dateien"} herunterladen`}
      </Button>
    </>}>
      {inhalt.isPending ? <Laden /> : inhalt.isError ? <FehlerAnzeige fehler={inhalt.error} erneut={() => inhalt.refetch()} /> : (
        <div className="flex flex-col gap-3">
          <p className="m-0 text-muted">Dazu kommt ein Inhaltsverzeichnis. Vermetris schwärzt keine Dokumente. Grundbuchauszug, Kaufvertrag und Protokolle können Namen anderer Personen enthalten.</p>
          {inhalt.data.hinweise.map((h) => <p key={h} className="m-0 text-muted">{h}</p>)}
          {gruppen.map((name) => (
            <section key={name} aria-label={name}>
              <h3 className="m-0 mb-1 text-[13px] font-semibold">{name}</h3>
              <ul className="m-0 list-none p-0">
                {dateien.filter((d) => gruppe(d) === name).map((d) => <Dateizeile key={d.schluessel} d={d} gewaehlt={istGewaehlt(d)} umschalten={() => umschalten(d.schluessel)} />)}
              </ul>
            </section>
          ))}
          {gewaehlt.some((d) => d.personenbezogen) ? <Hinweis art="warnung" titel="Das Paket enthält Mieterdaten">Gib sie nur weiter, wenn die Bank sie braucht.</Hinweis> : null}
          {erstellen.isError ? <Hinweis art="fehler" titel="Paket nicht erstellt">{erstellen.error.message}</Hinweis> : null}
          {erstellen.isSuccess ? <Hinweis art="erfolg">Das Paket wurde heruntergeladen und vermerkt.</Hinweis> : null}
          <BisherigePakete />
        </div>
      )}
    </Dialog>
  );
}
