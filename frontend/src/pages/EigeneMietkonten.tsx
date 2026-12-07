import { saldoText, umfangText, useEigeneBetriebskosten } from "../api/betriebskosten";
import { dateiUrl } from "../api/dokumente";
import { useQuery } from "@tanstack/react-query";
import { Link, useLocation, useParams, useSearchParams } from "react-router-dom";
import { api, ApiFehler, auspacken } from "../api/client";
import type { Schemas } from "../api/client";
import { Betrag, Datum, FehlerAnzeige, Kennzahl, Laden, Leer, Panel, SeitenKopf, Tabelle } from "../design";
import type { Spalte } from "../design";

const link = "rounded text-sm text-ink underline decoration-line underline-offset-2 hover:decoration-ink focus-visible:ring-2 focus-visible:ring-accent";
const mietkontenPfad = "/mieten/mietkonten";

export function EigeneMietkonten() {
  const { search } = useLocation();
  const liste = useQuery({
    queryKey: ["eigene-mietkonten"],
    queryFn: () => auspacken(api.GET("/miete/eigene-mietkonten", { cache: "no-store" })),
    staleTime: 0,
    gcTime: 0,
    refetchOnWindowFocus: true,
  });
  const konten = new Map<number, number[]>();
  for (const konto of liste.data ?? []) {
    const einheiten = konten.get(konto.mietvertrag_id) ?? [];
    einheiten.push(konto.einheit_id);
    konten.set(konto.mietvertrag_id, einheiten);
  }

  return <>
    <SeitenKopf titel="Freigegebene Mietkonten" aktionen={<Link to={{ pathname: "/mieten", search }} className={link}>Zur Mietauswertung</Link>} />
    <Panel>
      {liste.isPending ? <Laden /> : liste.isError ? <FehlerAnzeige fehler={liste.error} erneut={() => void liste.refetch()} /> :
        konten.size === 0 ? <Leer titel="Keine Mietkonten freigegeben." /> :
        <ul className="m-0 list-none divide-y divide-line px-4">
          {[...konten].map(([vertrag, einheiten]) => <li key={vertrag} className="py-3">
            <Link to={{ pathname: `${mietkontenPfad}/${vertrag}`, search }} className={link}>Mietkonto {vertrag}</Link>
            <div className="mt-1 text-sm text-muted">{einheiten.length === 1 ? "Einheit" : "Einheiten"} {einheiten.join(", ")}</div>
          </li>)}
        </ul>}
    </Panel>
  </>;
}

const forderungsarten = new Map([["kaltmiete", "Kaltmiete"], ["nk_vorauszahlung", "Nebenkostenvorauszahlung"], ["stellplatzmiete", "Stellplatzmiete"]]);
const forderungen: Spalte<Schemas["ForderungAuszug"]>[] = [
  { kopf: "Forderung", breite: "6rem", zelle: (f) => f.id },
  { kopf: "Einheit", breite: "6rem", zelle: (f) => f.einheit_id },
  { kopf: "Leistungszeitraum", breite: "minmax(13rem, 1fr)", zelle: (f) => <><Datum iso={f.von} /> bis <Datum iso={f.bis} /></> },
  { kopf: "Fälligkeit", breite: "8rem", zelle: (f) => <Datum iso={f.faellig_am} /> },
  { kopf: "Art", breite: "minmax(10rem, 1fr)", zelle: (f) => forderungsarten.get(f.typ) ?? "Forderung" },
  { kopf: "Betrag", breite: "8rem", rechts: true, zelle: (f) => <Betrag wert={Number(f.betrag)} waehrung /> },
  { kopf: "Erlassen", breite: "7rem", rechts: true, zelle: (f) => <Betrag wert={Number(f.erlassen)} waehrung /> },
  { kopf: "Abgelöst", breite: "7rem", rechts: true, zelle: (f) => <Betrag wert={Number(f.abgeloest)} waehrung /> },
  { kopf: "Offen im Auszug", breite: "9rem", rechts: true, zelle: (f) => <Betrag wert={Number(f.offen)} waehrung /> },
];
const zahlungen: Spalte<Schemas["ZahlungAuszug"]>[] = [
  { kopf: "Zahlungstag", breite: "minmax(8rem, 1fr)", zelle: (z) => <Datum iso={z.datum} /> },
  { kopf: "Forderung", breite: "7rem", zelle: (z) => z.forderung_id },
  { kopf: "Art", breite: "minmax(10rem, 1fr)", zelle: (z) => z.bestaetigter_nachlauf ? "Bestätigter Nachlauf" : "Zahlungsanteil" },
  { kopf: "Betrag", breite: "8rem", rechts: true, zelle: (z) => <Betrag wert={Number(z.betrag)} waehrung /> },
];

export function EigenesMietkonto() {
  const vertragId = Number(useParams().id);
  const gueltig = Number.isSafeInteger(vertragId) && vertragId > 0;
  const { search } = useLocation();
  const [suchparameter] = useSearchParams();
  const von = suchparameter.get("von") ?? undefined;
  const bis = suchparameter.get("bis") ?? undefined;
  const zeitraum = new URLSearchParams();
  if (von !== undefined) zeitraum.set("von", von);
  if (bis !== undefined) zeitraum.set("bis", bis);
  const auszug = useQuery({
    queryKey: ["eigener-mietkontoauszug", vertragId, von, bis],
    queryFn: () => auspacken(api.GET("/miete/eigene-mietkonten/{vertrag_id}", {
      params: { path: { vertrag_id: vertragId }, query: { von, bis } }, cache: "no-store",
    })),
    enabled: gueltig,
    staleTime: 0,
    gcTime: 0,
    refetchOnWindowFocus: true,
  });
  const abrechnungen = useEigeneBetriebskosten(gueltig && auszug.isSuccess ? vertragId : null);
  const zurListe = <Link to={{ pathname: mietkontenPfad, search }} className={link}>Zu den Mietkonten</Link>;
  if (!gueltig || (auszug.error instanceof ApiFehler && auszug.error.status === 404)) {
    return <Panel><Leer titel="Mietkonto nicht gefunden" aktion={zurListe} /></Panel>;
  }
  if (auszug.isPending) return <Laden />;
  if (auszug.isError) return <Panel aktionen={zurListe}>
    <FehlerAnzeige fehler={auszug.error} erneut={() => void auszug.refetch()} />
  </Panel>;

  const daten = auszug.data;
  const sichtbareAbrechnungen = (abrechnungen.data ?? []).filter((a) => (!von || a.von >= von) && (!bis || a.bis <= bis));
  const csv = `/api/miete/eigene-mietkonten/${vertragId}/csv${zeitraum.size ? `?${zeitraum}` : ""}`;
  return <>
    <SeitenKopf titel={`Mietkonto ${vertragId}`} unter={von && bis ? <><Datum iso={von} /> bis <Datum iso={bis} /></> : "Alle freigegebenen Zeiträume"}
      aktionen={<div className="flex flex-wrap items-center gap-4">
        {zurListe}
        {zeitraum.size > 0 && <Link to={`${mietkontenPfad}/${vertragId}`} className={link}>Alle freigegebenen Zeiträume</Link>}
        <a href={csv} className={link}>Mietkonto als CSV</a>
      </div>} />
    <section className="grid gap-3 sm:grid-cols-2" aria-label="Summen im Mietkonto">
      <Kennzahl label="Freigegebene Forderungen" wert={<Betrag wert={daten.forderungen.length ? Number(daten.sichtbare_forderungen_summe) : null} waehrung />} />
      <Kennzahl label="Freigegebene Zahlungsanteile" wert={<Betrag wert={daten.zahlungen.length ? Number(daten.sichtbare_zahlungen_summe) : null} waehrung />} />
    </section>
    <Panel titel="Forderungen nach Leistungszeitraum">
      {daten.forderungen.length > 0 && <p className="m-0 px-4 pb-2 text-sm text-muted">
        Der offene Betrag berücksichtigt freigegebene Zahlungen, Erlasse und Ablösungen bis <Datum iso={daten.stichtag} />.
      </p>}
      <Tabelle spalten={forderungen} zeilen={daten.forderungen} schluessel={(f) => f.id} mindestbreite={1180}
        leer="Keine freigegebenen Forderungen im Auszug." />
    </Panel>
    {abrechnungen.isError && <Panel titel="Betriebskostenabrechnungen"><FehlerAnzeige fehler={abrechnungen.error} erneut={() => void abrechnungen.refetch()} /></Panel>}
    {sichtbareAbrechnungen.length > 0 && <Panel titel="Betriebskostenabrechnungen">
      <ul className="m-0 list-none space-y-2 px-4 pb-4 text-sm">
        {sichtbareAbrechnungen.map((a) => <li key={a.id} className="border-t border-line-soft py-2">
          <Datum iso={a.von} /> bis <Datum iso={a.bis} /> · {umfangText[a.umfang]} · {saldoText(a.saldo)} <Betrag wert={Math.abs(a.saldo)} waehrung />
          {a.beleg_ids.map((id, index) => <a key={id} href={dateiUrl(id)} className={`${link} ml-3`} target="_blank" rel="noreferrer">Beleg {index + 1}</a>)}
        </li>)}
      </ul>
    </Panel>}
    <Panel titel="Zahlungsanteile nach Buchungstag">
      <Tabelle spalten={zahlungen} zeilen={daten.zahlungen} schluessel={(z) => z.id} mindestbreite={560}
        leer="Keine freigegebenen Zahlungsanteile im Auszug." />
    </Panel>
  </>;
}
