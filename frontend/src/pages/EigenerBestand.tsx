import { VorschlagLink } from "../components/VorschlagLink";
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useLocation, useParams } from "react-router-dom";
import { api, ApiFehler, auspacken } from "../api/client";
import type { Einheit } from "../api/stammdaten";
import { bankberichtUrl, useEinheiten } from "../api/stammdaten";
import { Button, FehlerAnzeige, Kennzahl, Laden, Leer, Panel, SeitenKopf } from "../design";
import NichtGefunden from "./NichtGefunden";

const link = "rounded text-ink underline decoration-line underline-offset-2 hover:decoration-ink focus-visible:ring-2 focus-visible:ring-accent";

export function EigeneObjekte() {
  const [seite, setSeite] = useState(0);
  const seitengroesse = 100;
  const zahlen = useQuery({
    queryKey: ["eigener-bestand", "zahlen"],
    queryFn: () => auspacken(api.GET("/kennzahlen/bestand", { cache: "no-store" })),
    staleTime: 0,
    gcTime: 0,
    refetchOnWindowFocus: true,
  });
  const seitenzahl = Math.max(1, Math.ceil((zahlen.data?.objekte ?? 0) / seitengroesse));
  const aktuelleSeite = Math.min(seite, seitenzahl - 1);
  const objekte = useQuery({
    queryKey: ["eigener-bestand", "objekte", aktuelleSeite],
    queryFn: () => auspacken(api.GET("/immobilien/", {
      params: { query: { skip: aktuelleSeite * seitengroesse, limit: seitengroesse } },
      cache: "no-store",
    })),
    staleTime: 0,
    gcTime: 0,
    refetchOnWindowFocus: true,
  });

  return <>
    <SeitenKopf titel="Objekte" aktionen={
      <a className={`inline-flex min-h-10 items-center border border-line px-3 no-underline ${link}`}
        href="/api/reports/bestand.csv">Bestand als CSV</a>
    } />
    <section aria-label="Bestandszahlen" className="grid grid-cols-2 gap-3">
      {zahlen.isPending ? <Laden /> : zahlen.isError ? <FehlerAnzeige fehler={zahlen.error} erneut={() => void zahlen.refetch()} /> : <>
        <Kennzahl label="Objekte" wert={zahlen.data.objekte} />
        <Kennzahl label="Einheiten" wert={zahlen.data.einheiten} />
      </>}
    </section>
    <Panel titel="Objekte im eigenen Bestand">
      {objekte.isPending ? <Laden /> : objekte.isError ? <FehlerAnzeige fehler={objekte.error} erneut={() => void objekte.refetch()} /> :
        objekte.data.length === 0 ? <Leer titel="Noch keine Objekte freigegeben." /> :
        <ul className="m-0 list-none divide-y divide-line px-4">
          {objekte.data.map((objekt) => <li key={objekt.id} className="py-3">
            <Link to={`/objekte/${objekt.id}`} className={link}>{objekt.name}</Link>
            <div className="text-sm text-muted">{objekt.adresse}</div>
          </li>)}
        </ul>}
      {seitenzahl > 1 && <nav aria-label="Objektliste umblättern" className="flex items-center justify-between gap-3 border-t border-line p-3">
        <Button variante="leise" groesse="klein" disabled={aktuelleSeite === 0} onClick={() => setSeite(aktuelleSeite - 1)}>Zurück</Button>
        <span className="text-sm text-muted">Seite {aktuelleSeite + 1} von {seitenzahl}</span>
        <Button variante="leise" groesse="klein" disabled={aktuelleSeite >= seitenzahl - 1} onClick={() => setSeite(aktuelleSeite + 1)}>Weiter</Button>
      </nav>}
    </Panel>
  </>;
}

function Einheitsliste({ einheiten, objektVerlinken = false }: { einheiten: Einheit[]; objektVerlinken?: boolean }) {
  const { hash } = useLocation();
  useEffect(() => {
    if (/^#einheit-\d+$/.test(hash)) document.getElementById(hash.slice(1))?.scrollIntoView({ block: "nearest" });
  }, [einheiten, hash]);

  if (einheiten.length === 0) return <Leer titel="Keine Einheiten im Bestand." />;
  return <ul className="m-0 list-none divide-y divide-line px-4">
    {einheiten.map((einheit) => <li key={einheit.id} id={`einheit-${einheit.id}`} className="py-3 target:bg-sel">
      <Link to={`/einheiten/${einheit.id}`} className={`font-semibold ${link}`}>{einheit.bezeichnung || einheit.typ}</Link>
      {einheit.bezeichnung && <span className="ml-2 text-sm text-muted">{einheit.typ}</span>}
      {einheit.adresse && <span className="ml-2 text-sm text-muted">{einheit.adresse}</span>}
      {objektVerlinken && <Link className={`ml-3 text-sm ${link}`} to={`/objekte/${einheit.immobilie_id}#einheit-${einheit.id}`}>Zum Objekt</Link>}
    </li>)}
  </ul>;
}

export function EigeneEinheiten() {
  const einheiten = useEinheiten();
  return <>
    <SeitenKopf titel="Einheiten" />
    <Panel titel="Einheiten im eigenen Bestand">
      {einheiten.isPending ? <Laden /> : einheiten.isError ? <FehlerAnzeige fehler={einheiten.error} erneut={() => void einheiten.refetch()} /> :
        <Einheitsliste einheiten={einheiten.data} objektVerlinken />}
    </Panel>
  </>;
}

export function EigenesObjekt() {
  const id = Number(useParams().id);
  const gueltig = Number.isSafeInteger(id) && id > 0;
  const objekt = useQuery({
    queryKey: ["eigener-bestand", id],
    queryFn: () => auspacken(api.GET("/immobilien/{immobilie_id}", { params: { path: { immobilie_id: id } } })),
    enabled: gueltig,
  });
  const einheiten = useQuery({
    queryKey: ["eigener-bestand", id, "einheiten"],
    queryFn: () => auspacken(api.GET("/einheiten/", { params: { query: { immobilie_id: id } } })),
    enabled: objekt.isSuccess,
  });

  if (!gueltig || (objekt.error instanceof ApiFehler && objekt.error.status === 404)) return <NichtGefunden />;
  if (objekt.isPending) return <Laden />;
  if (objekt.isError) return <FehlerAnzeige fehler={objekt.error} erneut={() => void objekt.refetch()} />;
  return <>
    <SeitenKopf titel={objekt.data.name} unter={objekt.data.adresse} aktionen={<>
      <VorschlagLink objektId={id} />
      <a className={`inline-flex min-h-10 items-center border border-line px-3 no-underline ${link}`}
        href={bankberichtUrl(id)} target="_blank" rel="noreferrer">Objektbericht als PDF</a>
    </>} />
    <Panel titel="Einheiten">
      {einheiten.isPending ? <Laden /> : einheiten.isError ? <FehlerAnzeige fehler={einheiten.error} erneut={() => void einheiten.refetch()} /> :
        <Einheitsliste einheiten={einheiten.data} />}
    </Panel>
  </>;
}
