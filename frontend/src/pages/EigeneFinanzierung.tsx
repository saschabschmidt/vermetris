import { FinanzierungsvorschlagLink, VorschlagLink } from "../components/VorschlagLink";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { METHODEN } from "../api/bewertungen";
import { api, auspacken } from "../api/client";
import type { Schemas } from "../api/client";
import { useAuszahlungen } from "../api/finanzierung";
import { Betrag, Button, Datum, FehlerAnzeige, Laden, Panel, SeitenKopf, Tabelle } from "../design";
import type { Spalte } from "../design";
import ZeitraumAuswahl from "./ZeitraumAuswahl";
import { aktuellesKalenderjahr } from "../lib/zahlen";

const prozent = new Intl.NumberFormat("de-DE", { maximumFractionDigits: 4 });
const spalten: Spalte<Schemas["Darlehensbasisdaten"]>[] = [
  { kopf: "Objekt", breite: "minmax(11rem, 1fr)", zelle: (d) =>
    <Link className="text-ink underline decoration-line underline-offset-2" to={`/objekte/${d.immobilie_id}`}>{d.objekt}</Link> },
  { kopf: "Darlehen", breite: "6rem", zelle: (d) => d.id },
  { kopf: "Basiszinssatz", breite: "8rem", rechts: true, zelle: (d) =>
    d.zinssatz_basis === null ? "–" : `${prozent.format(d.zinssatz_basis)} %` },
  { kopf: "Basisrate", breite: "9rem", rechts: true, zelle: (d) =>
    <Betrag waehrung wert={d.rate_basis === null ? null : Number(d.rate_basis)} /> },
  { kopf: "Zinsbindung bis", breite: "9rem", zelle: (d) => <Datum iso={d.end_zinsbindung} /> },
  { kopf: "Laufzeit bis", breite: "8rem", zelle: (d) => <Datum iso={d.laufzeitende} /> },
];

type Zahlungszeile = Schemas["EigeneDarlehenszahlung"] & { index: number };
const zahlungsspalten: Spalte<Zahlungszeile>[] = [
  { kopf: "Zahlungstag", breite: "minmax(8rem, 1fr)", zelle: (z) => <Datum iso={z.datum} /> },
  { kopf: "Darlehen", breite: "minmax(6rem, 1fr)", zelle: (z) => z.darlehen_id },
  { kopf: "Betrag", breite: "9rem", rechts: true, zelle: (z) => <Betrag wert={Number(z.betrag)} waehrung /> },
];

const methoden = new Map(METHODEN);
const bewertungsspalten: Spalte<Schemas["EigeneBewertung"]>[] = [
  { kopf: "Bewertungsdatum", breite: "9rem", zelle: (b) => <Datum iso={b.datum} /> },
  { kopf: "Objekt", breite: "minmax(8rem, 1fr)", zelle: (b) => b.objekt ?? `Objekt ${b.immobilie_id}` },
  { kopf: "Einheit", breite: "minmax(8rem, 1fr)", zelle: (b) => b.einheit ?? (b.einheit_id ? `Einheit ${b.einheit_id}` : "Gesamtes Objekt") },
  { kopf: "Methode", breite: "9rem", zelle: (b) => b.methode === null ? "–" : methoden.get(b.methode) },
  { kopf: "Wert", breite: "10rem", rechts: true, zelle: (b) => <Betrag wert={Number(b.betrag)} waehrung /> },
];

const bewegungsart = { einlage: "Einlage", entnahme: "Entnahme", korrektur: "Korrektur" };
const ruecklagenspalten: Spalte<Schemas["EigeneRuecklagenbewegung"]>[] = [
  { kopf: "Bewegungsdatum", breite: "9rem", zelle: (b) => <Datum iso={b.datum} /> },
  { kopf: "Objekt", breite: "minmax(8rem, 1fr)", zelle: (b) => b.objekt ?? `Objekt ${b.immobilie_id}` },
  { kopf: "Rücklage", breite: "7rem", zelle: (b) => b.ruecklage_id },
  { kopf: "Bewegung", breite: "8rem", zelle: (b) => bewegungsart[b.typ] },
  { kopf: "Betrag", breite: "10rem", rechts: true, zelle: (b) => <Betrag wert={Number(b.betrag)} waehrung /> },
];

function FreigegebeneAuszahlungen({ darlehen, schliessen }: { darlehen: Schemas["Darlehensbasisdaten"]; schliessen: () => void }) {
  const liste = useAuszahlungen(darlehen.id);
  return <Panel titel={`Freigegebene Auszahlungen · Darlehen #${darlehen.id}`}
    aktionen={<><VorschlagLink objektId={darlehen.immobilie_id} darlehenId={darlehen.id} vorgang="auszahlungen" />
      <Button groesse="klein" variante="leise" onClick={schliessen}>Schließen</Button></>}>
    <div className="px-4 pb-4 text-sm">
      {liste.isPending ? <Laden /> : liste.isError ? <FehlerAnzeige fehler={liste.error} erneut={() => void liste.refetch()} /> :
        liste.data.length ? <ul className="m-0 list-none p-0">{liste.data.map((z, index) =>
          <li key={`${z.datum}-${index}`} className="flex justify-between gap-3 border-t border-line-soft py-2">
            <Datum iso={z.datum} /><Betrag wert={Number(z.betrag)} waehrung />
          </li>)}</ul> : "Keine Auszahlungen für deinen Eigentumszeitraum freigegeben."}
    </div>
  </Panel>;
}

export default function EigeneFinanzierung() {
  const [zeitraum, setZeitraum] = useState(aktuellesKalenderjahr);
  const [darlehenId, setDarlehenId] = useState<number>();
  const darlehen = useQuery({
    queryKey: ["eigene-finanzierung"],
    queryFn: () => auspacken(api.GET("/finanzierung/eigene-darlehen", { cache: "no-store" })),
    staleTime: 0,
    gcTime: 0,
    refetchOnWindowFocus: true,
  });
  const zahlungen = useQuery({
    queryKey: ["eigene-darlehenszahlungen", zeitraum],
    queryFn: () => auspacken(api.GET("/finanzierung/eigene-darlehenszahlungen", {
      params: { query: zeitraum }, cache: "no-store",
    })),
    staleTime: 0,
    gcTime: 0,
    refetchOnWindowFocus: true,
  });
  const bewertungen = useQuery({
    queryKey: ["eigene-bewertungen", zeitraum],
    queryFn: () => auspacken(api.GET("/bewertungen/eigene", { params: { query: zeitraum }, cache: "no-store" })),
    staleTime: 0,
    gcTime: 0,
    refetchOnWindowFocus: true,
  });
  const ruecklagen = useQuery({
    queryKey: ["eigene-ruecklagenbewegungen", zeitraum],
    queryFn: () => auspacken(api.GET("/ruecklagen/eigene-bewegungen", { params: { query: zeitraum }, cache: "no-store" })),
    staleTime: 0,
    gcTime: 0,
    refetchOnWindowFocus: true,
  });
  const zeitraumanzeige = <span className="text-sm text-muted"><Datum iso={zeitraum.von} /> bis <Datum iso={zeitraum.bis} /></span>;
  const auswahl = darlehen.data?.find((d) => d.id === darlehenId);

  return <>
    <SeitenKopf titel="Finanzierung" aktionen={<FinanzierungsvorschlagLink />} />
    <Panel titel="Freigegebene laufende Darlehen">
      {darlehen.isPending ? <Laden /> : darlehen.isError ?
        <FehlerAnzeige fehler={darlehen.error} erneut={() => void darlehen.refetch()} /> :
        <Tabelle spalten={[...spalten, { kopf: "Auszahlungen", breite: "9rem",
          zelle: (d) => <Button groesse="klein" onClick={() => setDarlehenId(d.id)}>Auszahlungen ansehen</Button> }]}
          zeilen={darlehen.data} schluessel={(d) => d.id} mindestbreite={940}
          leer="Keine laufenden Darlehen freigegeben." />}
    </Panel>
    {auswahl && <FreigegebeneAuszahlungen key={auswahl.id} darlehen={auswahl} schliessen={() => setDarlehenId(undefined)} />}
    <ZeitraumAuswahl zeitraum={zeitraum} anzeigen={setZeitraum} />
    <Panel titel="Freigegebene Darlehenszahlungen" aktionen={zeitraumanzeige}>
      {zahlungen.isPending ? <Laden /> : zahlungen.isError ?
        <FehlerAnzeige fehler={zahlungen.error} erneut={() => void zahlungen.refetch()} /> :
        <Tabelle spalten={zahlungsspalten} zeilen={zahlungen.data.map((z, index) => ({ ...z, index }))}
          schluessel={(z) => z.index} mindestbreite={400} leer="Keine Zahlungen für diesen Zeitraum freigegeben." />}
    </Panel>
    <Panel titel="Freigegebene Bewertungen" aktionen={zeitraumanzeige}>
      {bewertungen.isPending ? <Laden /> : bewertungen.isError ?
        <FehlerAnzeige fehler={bewertungen.error} erneut={() => void bewertungen.refetch()} /> :
        <Tabelle spalten={bewertungsspalten} zeilen={bewertungen.data} schluessel={(b) => b.id}
          leer="Keine Bewertungen für diesen Zeitraum freigegeben." />}
    </Panel>
    <Panel titel="Freigegebene Rücklagenbewegungen" aktionen={zeitraumanzeige}>
      {ruecklagen.isPending ? <Laden /> : ruecklagen.isError ?
        <FehlerAnzeige fehler={ruecklagen.error} erneut={() => void ruecklagen.refetch()} /> :
        <Tabelle spalten={ruecklagenspalten} zeilen={ruecklagen.data} schluessel={(b) => b.id}
          leer="Keine Rücklagenbewegungen für diesen Zeitraum freigegeben." />}
    </Panel>
  </>;
}
