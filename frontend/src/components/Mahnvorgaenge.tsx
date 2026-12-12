import { useState } from "react";
import { Link } from "react-router-dom";
import type { Schemas } from "../api/client";
import { useMahnvorgaenge } from "../api/mahnwesen";
import type { VorgangKurz } from "../api/mahnwesen";
import { Button, FehlerAnzeige, Laden, Panel, Tabelle } from "../design";
import type { Spalte } from "../design";
import { MAHNSTATUS, mahndetailPfad } from "../lib/mahnwesen";
import { Mahnfristen } from "./Mahnfristen";
import { VorgangDialog } from "./Mahnformulare";

const spalten: Spalte<VorgangKurz>[] = [
  { kopf: "Bezeichnung", breite: "minmax(12rem, 2fr)", zelle: (v) => <Link className="text-accent-text underline" to={mahndetailPfad(v.id)}>{v.bezeichnung}</Link> },
  { kopf: "Status", breite: "8rem", zelle: (v) => MAHNSTATUS[v.status] },
  { kopf: "Fristen", breite: "minmax(19rem, 3fr)", zelle: (v) => <Mahnfristen fristen={v.fristen} /> },
];

export function Mahnvorgaenge({ vertragId }: { vertragId: number }) {
  const liste = useMahnvorgaenge(vertragId);
  const [dialog, setDialog] = useState(false);
  return <Panel titel="Mahnvorgänge" aktionen={<Button variante="primaer" groesse="klein" onClick={() => setDialog(true)}>Mahnvorgang anlegen</Button>}>
    {liste.isPending ? <Laden /> : liste.isError ? <FehlerAnzeige fehler={liste.error} erneut={() => void liste.refetch()} /> :
      <Tabelle spalten={spalten} zeilen={liste.data} schluessel={(v) => v.id} leer="Keine Mahnvorgänge erfasst." />}
    {dialog && <VorgangDialog vertragId={vertragId} schliessen={() => setDialog(false)} />}
  </Panel>;
}

export function Mahnverweise({ vorgaenge, label = "tituliert" }: { vorgaenge?: Schemas["MahnvorgangVerweis"][]; label?: string }) {
  if (!vorgaenge?.length) return null;
  return <span className="flex flex-wrap gap-x-2 gap-y-1 text-[12px] text-muted">
    {label}
    {vorgaenge.map(v => <Link key={v.id} to={mahndetailPfad(v.id)} className="text-accent-text underline">{v.bezeichnung}</Link>)}
  </span>;
}
