import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { api, auspacken } from "../api/client";
import type { Schemas } from "../api/client";
import { Betrag, Button, Datum, FehlerAnzeige, Kennzahl, Laden, Panel, SeitenKopf, Tabelle } from "../design";
import type { Spalte } from "../design";
import ZeitraumAuswahl from "./ZeitraumAuswahl";
import { aktuellesKalenderjahr } from "../lib/zahlen";

type Bericht = Schemas["Mietkennzahlen"] | Schemas["Ausgabenkennzahlen"];
type Zeitraum = ReturnType<typeof aktuellesKalenderjahr>;

const ausgabenspalten: Spalte<Schemas["EigeneAusgabenposition"]>[] = [
  { kopf: "Zahlungsdatum", breite: "8rem", zelle: (p) => <Datum iso={p.bezahlt_am} /> },
  { kopf: "Leistungszeitraum", breite: "13rem", zelle: (p) => <>
    <Datum iso={p.leistung_von} />
    {p.leistung_von !== p.leistung_bis && <> bis <Datum iso={p.leistung_bis} /></>}
  </> },
  { kopf: "Objekt", breite: "minmax(9rem, 1fr)", zelle: (p) => p.objekt ?? `Objekt ${p.immobilie_id}` },
  { kopf: "Einheit", breite: "minmax(8rem, 1fr)", zelle: (p) => p.einheit ?? (p.einheit_id ? `Einheit ${p.einheit_id}` : "Gesamtes Objekt") },
  { kopf: "Grundkategorie", breite: "minmax(10rem, 1.25fr)", zelle: (p) => <>
    {p.grundkategorie ?? "–"}
    {p.gruppenhinweis && <div className="text-[12.5px] text-muted">{p.gruppenhinweis}</div>}
  </> },
  { kopf: "Betrag", breite: "8rem", rechts: true, zelle: (p) => <Betrag wert={Number(p.betrag)} waehrung /> },
];

function EigeneAusgabenpositionen({ zeitraum, anzahl }: { zeitraum: Zeitraum; anzahl: number }) {
  const [seite, setSeite] = useState(0);
  const limit = 50;
  const seitenzahl = Math.max(1, Math.ceil(anzahl / limit));
  const aktuelleSeite = Math.min(seite, seitenzahl - 1);
  const positionen = useQuery({
    queryKey: ["eigene-ausgabenpositionen", zeitraum, aktuelleSeite],
    queryFn: () => auspacken(api.GET("/ausgaben/eigene-positionen", {
      params: { query: { ...zeitraum, skip: aktuelleSeite * limit, limit } }, cache: "no-store",
    })),
    staleTime: 0,
    gcTime: 0,
    refetchOnWindowFocus: true,
  });

  return <Panel titel="Einzelne Ausgabenpositionen">
    {positionen.isPending ? <Laden /> : positionen.isError ?
      <FehlerAnzeige fehler={positionen.error} erneut={() => void positionen.refetch()} /> :
      <Tabelle spalten={ausgabenspalten} zeilen={positionen.data} schluessel={(p) => p.id} mindestbreite={900}
        leer="Keine Ausgabenpositionen für diesen Zeitraum freigegeben." />}
    {seitenzahl > 1 && <nav aria-label="Ausgabenpositionen umblättern" className="flex items-center justify-between gap-3 border-t border-line p-3">
      <Button variante="leise" groesse="klein" disabled={aktuelleSeite === 0} onClick={() => setSeite(aktuelleSeite - 1)}>Zurück</Button>
      <span className="text-sm text-muted">Seite {aktuelleSeite + 1} von {seitenzahl}</span>
      <Button variante="leise" groesse="klein" disabled={aktuelleSeite === seitenzahl - 1} onClick={() => setSeite(aktuelleSeite + 1)}>Weiter</Button>
    </nav>}
  </Panel>;
}

export default function EigeneAuswertung({ art }: { art: "miete" | "ausgaben" }) {
  const titel = art === "miete" ? "Mietauswertung" : "Ausgabenauswertung";
  const [suchparameter] = useSearchParams();
  const [zeitraum, setZeitraum] = useState(() => {
    const von = suchparameter.get("von");
    const bis = suchparameter.get("bis");
    return art === "miete" && von && bis ? { von, bis } : aktuellesKalenderjahr();
  });
  const bericht = useQuery<Bericht>({
    queryKey: ["eigene-auswertung", art, zeitraum],
    queryFn: () => {
      const optionen = { params: { query: zeitraum }, cache: "no-store" } as const;
      return art === "miete"
        ? auspacken(api.GET("/kennzahlen/eigene-miete", optionen))
        : auspacken(api.GET("/kennzahlen/eigene-ausgaben", optionen));
    },
    staleTime: 0,
    gcTime: 0,
    refetchOnWindowFocus: true,
  });

  const daten = bericht.data;
  const werte = !daten ? [] : "forderungen_anzahl" in daten ? [
    { label: "Mietforderungen nach Leistungszeitraum", anzahl: daten.forderungen_anzahl, summe: daten.forderungen_summe },
    { label: "Zahlungsanteile nach Buchungstag", anzahl: daten.zahlungsanteile_anzahl, summe: daten.zahlungsanteile_summe },
  ] : [{ label: "Bezahlte Ausgabenpositionen nach Zahlungsdatum", anzahl: daten.ausgaben_anzahl, summe: daten.ausgaben_summe }];

  return <>
    <SeitenKopf titel={titel} aktionen={art === "miete" &&
      <Link className="rounded text-sm text-ink underline decoration-line underline-offset-2 hover:decoration-ink focus-visible:ring-2 focus-visible:ring-accent"
        to={{ pathname: "/mieten/mietkonten", search: `?${new URLSearchParams(zeitraum)}` }}>Mietkonten ansehen</Link>} />
    <ZeitraumAuswahl zeitraum={zeitraum} anzeigen={setZeitraum} />
    {bericht.isPending ? <Laden /> : bericht.isError ?
      <FehlerAnzeige fehler={bericht.error} erneut={() => void bericht.refetch()} /> :
      <Panel titel={bericht.data.umfang} aktionen={
        <a className="rounded text-sm text-ink underline decoration-line underline-offset-2 hover:decoration-ink focus-visible:ring-2 focus-visible:ring-accent"
          href={`/api/reports/eigene-${art}.csv?${new URLSearchParams(zeitraum)}`}>{titel} als CSV</a>
      }>
        <div className="grid gap-3 p-4">
          <p className="m-0 text-sm text-muted"><Datum iso={bericht.data.von} /> bis <Datum iso={bericht.data.bis} /></p>
          <div className="grid gap-3 sm:grid-cols-2">
            {werte.map(({ label, anzahl, summe }) => (
              <Kennzahl key={label} label={label}
                wert={<Betrag waehrung wert={summe === null ? null : Number(summe)} />}
                hinweis={`${anzahl} ${anzahl === 1 ? "Position" : "Positionen"}`} />
            ))}
          </div>
        </div>
      </Panel>}
    {daten && "ausgaben_anzahl" in daten && <EigeneAusgabenpositionen key={`${zeitraum.von}:${zeitraum.bis}`}
      zeitraum={zeitraum} anzahl={daten.ausgaben_anzahl} />}
  </>;
}
