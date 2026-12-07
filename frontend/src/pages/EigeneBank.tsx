import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useEigeneBankkonten, zielText } from "../api/bank";
import { api, auspacken } from "../api/client";
import type { Schemas } from "../api/client";
import { Auswahl, Betrag, Button, Datum, Dialog, FehlerAnzeige, Feld, Laden, Leer, Panel, SeitenKopf, Tabelle, formatDatum } from "../design";
import type { Spalte } from "../design";
import { aktuellesKalenderjahr } from "../lib/zahlen";
import ZeitraumAuswahl from "./ZeitraumAuswahl";

type Konto = Schemas["EigenesBankkonto"];
type Umsatz = Schemas["EigenerBankumsatz"];
const statusText = new Map([
  ["offen", "Offen"], ["teilweise", "Teilweise zugeordnet"], ["zugeordnet", "Zugeordnet"],
  ["bestaetigt", "Bestätigt"], ["storniert", "Storniert"],
]);

function startzeitraum(konto: Konto) {
  const aktuell = aktuellesKalenderjahr();
  const jahr = konto.letzter_buchungstag?.slice(0, 4);
  return jahr && !aktuell.von.startsWith(jahr) ? { von: `${jahr}-01-01`, bis: `${jahr}-12-31` } : aktuell;
}

function Umsatzbetrag({ wert, waehrung }: { wert: string; waehrung: string }) {
  return <><Betrag wert={Number(wert)} /> {waehrung}</>;
}

function Umsatzdetail({ id, schliessen }: { id: number; schliessen: () => void }) {
  const detail = useQuery({
    queryKey: ["eigener-bankumsatz", id],
    queryFn: () => auspacken(api.GET("/bankumsaetze/eigene/{umsatz_id}", {
      params: { path: { umsatz_id: id } }, cache: "no-store",
    })),
    staleTime: 0, gcTime: 0, refetchOnWindowFocus: true,
  });
  const u = detail.data;
  return <Dialog offen beiSchliessen={schliessen} titel="Bankumsatz"
    aktionen={<Button variante="leise" onClick={schliessen}>Schließen</Button>}>
    {detail.isPending || detail.isFetching ? <Laden /> : detail.isError ? <FehlerAnzeige fehler={detail.error} erneut={() => void detail.refetch()} /> : u && <>
      <dl className="grid grid-cols-[8rem_minmax(0,1fr)] gap-x-2 gap-y-2">
        <dt>Buchungstag</dt><dd><Datum iso={u.buchungstag} /></dd>
        <dt>Valuta</dt><dd><Datum iso={u.valuta} /></dd>
        <dt>Gegenseite</dt><dd className="break-words">{u.gegenpartei || "–"}</dd>
        <dt>IBAN der Gegenseite</dt><dd className="break-all">{u.gegen_iban || "–"}</dd>
        <dt>Verwendungszweck</dt><dd className="break-words">{u.verwendungszweck || "–"}</dd>
        <dt>Betrag</dt><dd><Umsatzbetrag wert={u.betrag} waehrung={u.waehrung} /></dd>
        <dt>Saldo laut Buchung</dt><dd>{u.saldo === null ? "–" : <Umsatzbetrag wert={u.saldo} waehrung={u.waehrung} />}</dd>
      </dl>
      {u.zuordnungen.length > 0 && <div className="mt-4">
        <h3 className="mb-2 font-semibold">Zuordnungen</h3>
        <ul className="m-0 list-none divide-y divide-line p-0">
          {u.zuordnungen.map((z, index) => <li key={index} className="flex justify-between gap-3 py-1.5">
            <span>{zielText(z.ziel)} · {statusText.get(z.status) ?? z.status}</span>
            <span className="whitespace-nowrap"><Umsatzbetrag wert={z.betrag} waehrung={u.waehrung} /></span>
          </li>)}
        </ul>
      </div>}
    </>}
  </Dialog>;
}

function Kontoumsaetze({ konto }: { konto: Konto }) {
  const [zeitraum, setZeitraum] = useState(() => startzeitraum(konto));
  const [seite, setSeite] = useState(0);
  const [detailId, setDetailId] = useState<number | null>(null);
  const seitengroesse = 50;
  const umsaetze = useQuery({
    queryKey: ["eigene-bankumsaetze", konto.id, zeitraum, seite],
    queryFn: () => auspacken(api.GET("/bankumsaetze/eigene", {
      params: { query: { bankkonto_id: konto.id, ...zeitraum, skip: seite * seitengroesse, limit: seitengroesse + 1 } },
      cache: "no-store",
    })),
    staleTime: 0, gcTime: 0, refetchOnWindowFocus: true,
  });
  const spalten: Spalte<Umsatz>[] = [
    { kopf: "Buchungstag", breite: "9rem", zelle: (u) => <Datum iso={u.buchungstag} /> },
    { kopf: "Gegenseite", breite: "minmax(9rem, 1fr)", zelle: (u) => u.gegenpartei || "–" },
    { kopf: "Verwendungszweck", breite: "minmax(12rem, 1.5fr)", zelle: (u) => <span className="break-words">{u.verwendungszweck || "–"}</span> },
    { kopf: "Betrag", breite: "10rem", rechts: true, zelle: (u) => <Umsatzbetrag wert={u.betrag} waehrung={u.waehrung} /> },
    { kopf: "Status", breite: "9rem", zelle: (u) => statusText.get(u.status) ?? u.status },
    { kopf: "Details", breite: "7rem", zelle: (u) => <Button variante="leise" groesse="klein"
      aria-label={`Buchung vom ${formatDatum(u.buchungstag)} ansehen`} onClick={() => setDetailId(u.id)}>Ansehen</Button> },
  ];
  const weitereSeite = (umsaetze.data?.length ?? 0) > seitengroesse;
  const csv = new URLSearchParams({ bankkonto_id: String(konto.id), ...zeitraum });
  return <>
    <ZeitraumAuswahl zeitraum={zeitraum} anzeigen={(z) => { setZeitraum(z); setSeite(0); }} />
    <Panel titel="Freigegebene Umsätze" aktionen={<a className="text-sm text-ink underline" href={`/api/bankumsaetze/export.csv?${csv}`}>
      Umsätze als CSV
    </a>}>
      {umsaetze.isPending ? <Laden /> : umsaetze.isError ?
        <FehlerAnzeige fehler={umsaetze.error} erneut={() => void umsaetze.refetch()} /> :
        <Tabelle spalten={spalten} zeilen={umsaetze.data.slice(0, seitengroesse)} schluessel={(u) => u.id} mindestbreite={896}
          leer="Keine Umsätze für diesen Zeitraum freigegeben." />}
      {(seite > 0 || weitereSeite) && <nav aria-label="Bankumsätze umblättern" className="flex items-center justify-between border-t border-line p-3">
        <Button variante="leise" groesse="klein" disabled={seite === 0} onClick={() => setSeite(seite - 1)}>Zurück</Button>
        <span className="text-sm text-muted">Seite {seite + 1}</span>
        <Button variante="leise" groesse="klein" disabled={!weitereSeite} onClick={() => setSeite(seite + 1)}>Weiter</Button>
      </nav>}
    </Panel>
    {detailId !== null && <Umsatzdetail id={detailId} schliessen={() => setDetailId(null)} />}
  </>;
}

export default function EigeneBank() {
  const konten = useEigeneBankkonten();
  const [kontoId, setKontoId] = useState<number | null>(null);
  const konto = konten.data?.find((k) => k.id === kontoId) ?? konten.data?.[0];
  return <>
    <SeitenKopf titel="Bankumsätze" />
    {konten.isPending ? <Laden /> : konten.isError ? <FehlerAnzeige fehler={konten.error} erneut={() => void konten.refetch()} /> :
      konto ? <>
        <Panel>
          <div className="max-w-md p-4"><Feld label="Konto">
            <Auswahl value={konto.id} onChange={(e) => setKontoId(Number(e.target.value))}>
              {konten.data.map((k) => <option key={k.id} value={k.id}>{k.name ?? `Konto ${k.id}`}</option>)}
            </Auswahl>
          </Feld></div>
        </Panel>
        <Kontoumsaetze key={konto.id} konto={konto} />
      </> : <Panel><Leer titel="Keine Bankkonten freigegeben." /></Panel>}
  </>;
}
