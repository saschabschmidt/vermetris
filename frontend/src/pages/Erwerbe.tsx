// Alle Erwerbe (Käufe, Erbschaften, …) über die Objekte hinweg.
import { Link } from "react-router-dom";
import { Betrag, FehlerAnzeige, Laden, Leer, Panel, SeitenKopf, Tabelle } from "../design";
import type { Spalte } from "../design";
import { einheitName, erwerbName, useEinheiten, useErwerbe, useImmobilien } from "../api/stammdaten";
import type { Erwerb } from "../api/stammdaten";
import { ERWERB_ARTEN } from "../lib/erwerb";

export default function Erwerbe() {
  const erwerbe = useErwerbe();
  const einheiten = useEinheiten();
  const immobilien = useImmobilien();
  const inhalt = (e: Erwerb) => e.einheit_ids.length === 0 ? "noch keine Einheit"
    : e.einheit_ids.length > 3 ? `${e.einheit_ids.length} Einheiten`
      : e.einheit_ids.map((id) => einheitName(einheiten.data?.find((x) => x.id === id))).join(", ");
  const objekte = (e: Erwerb) => e.immobilie_ids.map((id) => immobilien.data?.find((o) => o.id === id)?.name ?? `Objekt ${id}`).join(", ");

  const spalten: Spalte<Erwerb>[] = [
    {
      kopf: "Erwerb",
      breite: "minmax(180px, 1.6fr)",
      zelle: (e) => (
        <Link to={`/erwerbe/${e.id}`} className="flex flex-col text-ink no-underline hover:underline">
          <span className="font-semibold">{erwerbName(e)}</span>
          <span className="text-[12.5px] text-muted">
            {ERWERB_ARTEN.find(([k]) => k === e.art)?.[1] ?? "Kauf"}{e.datum_vorlaeufig ? <span className="text-note"> · Übergang vorläufig</span> : null}
          </span>
        </Link>
      ),
    },
    {
      kopf: "Einheiten",
      breite: "minmax(200px, 2fr)",
      zelle: (e) => <span className="flex flex-col"><span>{inhalt(e)}</span><span className="text-[12.5px] text-muted">{objekte(e)}</span></span>,
    },
    { kopf: "Kaufpreis", breite: "minmax(120px, 1fr)", rechts: true, zelle: (e) => <Betrag wert={e.kaufpreis} waehrung /> },
    { kopf: "Nebenkosten", breite: "minmax(110px, 0.9fr)", rechts: true, zelle: (e) => <Betrag wert={e.nebenkosten} waehrung /> },
    {
      kopf: "Stand",
      breite: "minmax(130px, 1fr)",
      zelle: (e) => {
        const n = e.offene_punkte?.length ?? 0;
        return n
          ? <Link to={`/erwerbe/${e.id}`} className="text-[13px] text-warn underline">{n === 1 ? "1 offener Punkt" : `${n} offene Punkte`}</Link>
          : <span className="text-[13px] text-ok">vollständig</span>;
      },
    },
  ];
  const zeilen = (erwerbe.data ?? []).slice().sort((a, b) => b.datum.localeCompare(a.datum) || b.id - a.id);

  return (
    <>
      <SeitenKopf titel="Erwerbe" unter={erwerbe.data ? `${erwerbe.data.length} ${erwerbe.data.length === 1 ? "Erwerb" : "Erwerbe"}` : undefined}
        aktionen={<Link to="/erwerbe/neu" className="inline-flex h-10 items-center rounded-lg bg-accent px-4 text-sm font-semibold text-accent-ink no-underline hover:brightness-95">Erwerb erfassen</Link>} />
      <Panel>
        {erwerbe.isPending ? <Laden /> : erwerbe.isError ? <FehlerAnzeige fehler={erwerbe.error} erneut={() => erwerbe.refetch()} /> : zeilen.length === 0 ? (
          <Leer titel="Noch keine Erwerbe" aktion={<Link to="/erwerbe/neu" className="text-accent-text underline">Ersten Erwerb erfassen</Link>}>
            Ein Erwerb ist ein Kauf, eine Erbschaft oder Schenkung mit Datum und Preis. Er kann mehrere Einheiten umfassen, auch aus verschiedenen Objekten.
          </Leer>
        ) : <Tabelle spalten={spalten} zeilen={zeilen} schluessel={(e) => e.id} mindestbreite={820} />}
      </Panel>
    </>
  );
}
