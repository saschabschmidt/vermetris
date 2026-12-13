import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import type { Schemas } from "../api/client";
import type { Dokument } from "../api/dokumente";
import { useMahndatenAendern } from "../api/mahnwesen";
import { Auswahl, Betrag, BetragEingabe, Button, Datum, Eingabe, FehlerAnzeige, Feld } from "../design";
import { betragAlsText, heute, parseBetrag } from "../lib/zahlen";
import { FormularDialog } from "./Mahnformulare";

type Eingabe = Schemas["MahnausgabeEingabe"];
type Kostenposten = Pick<Schemas["MahnpostenAnsicht"], "betrag" | "kostenart" | "ausgabe">;
const lieferanten: Partial<Record<NonNullable<Kostenposten["kostenart"]>, string>> = {
  gerichtskosten: "Gerichtskasse",
  anwaltskosten: "Rechtsanwalt",
  auslagen: "Gerichtsvollzieher",
};

export function KostenAusgabe({ posten, dokumentId, dokumente, stelle, anlegen, trennen }: {
  posten: Kostenposten;
  dokumentId?: number | null;
  dokumente: Dokument[];
  stelle?: string | null;
  anlegen: (body: Eingabe) => Promise<unknown>;
  trennen: () => Promise<unknown>;
}) {
  const [dialog, setDialog] = useState(false);
  const qc = useQueryClient();
  const loesen = useMahndatenAendern(trennen, () => undefined);
  const ausgabe = posten.ausgabe;
  if (ausgabe) return <div className="grid gap-1">
    <Link className="text-accent-text underline" to={`/ausgaben?ausgabe=${ausgabe.id}`}>
      {ausgabe.bezahlt_am ? <>Ausgabe vom <Datum iso={ausgabe.bezahlt_am} /></> : "Verknüpfte Ausgabe"}{" "}
      (<Betrag wert={Number(ausgabe.betrag)} waehrung />)
    </Link>
    <Button className="justify-self-start" groesse="klein" variante="leise" disabled={loesen.isPending}
      onClick={() => loesen.mutate()}>Verknüpfung trennen</Button>
    {loesen.isError && <FehlerAnzeige fehler={loesen.error} />}
  </div>;
  return <>
    <Button groesse="klein" onClick={() => setDialog(true)}>Als Ausgabe erfassen</Button>
    {dialog && <FormularDialog titel="Als Ausgabe erfassen" schliessen={() => setDialog(false)} speichern={async d => {
      const betrag = parseBetrag(String(d.get("betrag") ?? ""));
      if (betrag === null || betrag <= 0) throw new Error("Bitte einen Betrag größer als null eingeben.");
      await anlegen({
        bezahlt_am: String(d.get("bezahlt_am")), betrag,
        lieferant: String(d.get("lieferant") ?? "").trim() || null,
        dokument_id: Number(d.get("dokument_id")) || null,
      });
    }} nachSpeichern={() => {
      for (const k of ["ausgaben", "bewirtschaftung", "bankumsaetze", "steuer"]) void qc.invalidateQueries({ queryKey: [k] });
      setDialog(false);
    }}>
      <Feld label="Bezahlt am"><Eingabe name="bezahlt_am" type="date" required defaultValue={heute()} /></Feld>
      <Feld label="Betrag (€)"><BetragEingabe name="betrag" required defaultValue={betragAlsText(Number(posten.betrag))} /></Feld>
      <Feld label="Lieferant"><Eingabe name="lieferant" maxLength={250}
        defaultValue={(posten.kostenart && lieferanten[posten.kostenart]) || stelle || ""} /></Feld>
      <Feld label="Vertragsdokument"><Auswahl name="dokument_id" defaultValue={dokumentId ?? ""}>
        <option value="">Ohne Beleg</option>
        {dokumente.map(d => <option key={d.id} value={d.id}>{d.dateiname}</option>)}
      </Auswahl></Feld>
    </FormularDialog>}
  </>;
}
