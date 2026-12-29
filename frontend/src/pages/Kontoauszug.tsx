// Kontoauszug zum Mietkonto: alle Forderungen und Zahlungen in zeitlicher Reihenfolge mit laufendem Saldo.
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api, auspacken } from "../api/client";
import type { Schemas } from "../api/client";
import { Mahnverweise } from "../components/Mahnvorgaenge";
import { Betrag, Datum, Eingabe, FehlerAnzeige, Feld, Hinweis, Kennzahl, Laden, Panel, SeitenKopf, Tabelle } from "../design";
import type { Spalte } from "../design";

type Zeile = Schemas["KontoauszugZeile"] & { nr: number };

const link = "text-[13px] text-accent-text underline";

const spalten: Spalte<Zeile>[] = [
  { kopf: "Datum", breite: "7rem", zelle: (z) => <Datum iso={z.datum} /> },
  {
    kopf: "Vorgang", breite: "minmax(18rem, 1fr)", zelle: (z) => <div>
      <div className={`${z.art === "zahlung" ? "font-medium" : z.art === "vortrag" ? "italic" : ""} ${z.markierung ? "text-warn" : ""}`}>{z.text}</div>
      <Mahnverweise vorgaenge={z.mahnvorgaenge} />
      {z.details.map((d, i) => <div key={i} className="text-[12px] text-muted">{d}</div>)}
    </div>,
  },
  { kopf: "Soll", breite: "7.5rem", rechts: true, zelle: (z) => z.soll ? <Betrag wert={z.soll} /> : null },
  { kopf: "Haben", breite: "7.5rem", rechts: true, zelle: (z) => z.haben ? <Betrag wert={z.haben} /> : null },
  { kopf: "Saldo", breite: "8rem", rechts: true, zelle: (z) => <span className={z.saldo > 0 ? "text-danger" : ""}><Betrag wert={z.saldo} /></span> },
];

export default function Kontoauszug() {
  const id = Number(useParams().id);
  const [von, setVon] = useState("");
  const [bis, setBis] = useState("");
  const query = { ...(von ? { von } : {}), ...(bis ? { bis } : {}) };
  const auszug = useQuery({
    queryKey: ["kontoauszug", id, von, bis],
    queryFn: () => auspacken(api.GET("/miete/vertraege/{vertrag_id}/kontoauszug", { params: { path: { vertrag_id: id }, query } })),
  });
  const suche = new URLSearchParams(query).toString();
  const datei = (endung: string) => `/api/miete/vertraege/${id}/kontoauszug.${endung}${suche ? `?${suche}` : ""}`;

  return <>
    <SeitenKopf titel={auszug.data?.mieter ? `Kontoauszug – ${auszug.data.mieter}` : "Kontoauszug"} aktionen={<div className="flex gap-4">
      <a className={link} href={datei("pdf")} target="_blank" rel="noreferrer">PDF</a>
      <a className={link} href={datei("csv")}>CSV</a>
      <Link className={link} to={`/vertraege/${id}?reiter=mietkonto`}>Zum Vertrag</Link>
    </div>} />
    <Panel>
      <div className="flex flex-wrap items-end gap-3 px-4 pt-3">
        <Feld label="Von" hinweis="leer = ab Beginn"><Eingabe type="date" value={von} onChange={(e) => setVon(e.target.value)} /></Feld>
        <Feld label="Bis" hinweis="leer = heute"><Eingabe type="date" value={bis} onChange={(e) => setBis(e.target.value)} /></Feld>
      </div>
      {auszug.isPending ? <Laden /> : auszug.isError ? <FehlerAnzeige fehler={auszug.error} erneut={() => void auszug.refetch()} /> : <>
        <div className="flex flex-wrap gap-6 px-4 py-3">
          {von ? <Kennzahl label="Saldovortrag" wert={<Betrag wert={auszug.data.summen.vortrag ?? 0} waehrung />} /> : null}
          <Kennzahl label="Soll" wert={<Betrag wert={auszug.data.summen.soll} waehrung />} />
          <Kennzahl label="Haben" wert={<Betrag wert={auszug.data.summen.haben} waehrung />} />
          <Kennzahl label={auszug.data.summen.saldo > 0 ? "Rückstand" : auszug.data.summen.saldo < 0 ? "Guthaben" : "Saldo"}
            wert={<Betrag wert={Math.abs(auszug.data.summen.saldo)} waehrung />} />
        </div>
        {auszug.data.hinweise.map((h, i) => <div key={i} className="px-4 pb-2"><Hinweis art={i === 0 && h.startsWith("Der Saldo") ? "warnung" : "info"}>{h}</Hinweis></div>)}
        <Tabelle spalten={spalten} zeilen={auszug.data.zeilen.map((z, nr) => ({ ...z, nr }))} schluessel={(z) => z.nr} mindestbreite={760}
          leer="Keine Buchungen im gewählten Zeitraum." />
      </>}
    </Panel>
  </>;
}
