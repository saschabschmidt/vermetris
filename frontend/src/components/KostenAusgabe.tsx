import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import type { Schemas } from "../api/client";
import type { Dokument } from "../api/dokumente";
import { useMahnausgabeBankumsaetze, useMahnausgaben, useMahndatenAendern } from "../api/mahnwesen";
import { Auswahl, Betrag, BetragEingabe, Button, Datum, Eingabe, FehlerAnzeige, Feld, formatDatum, formatEUR } from "../design";
import { betragAlsText, heute, parseBetrag } from "../lib/zahlen";
import { BelegFeld } from "./BelegAuswahl";
import { FormularDialog } from "./Mahnformulare";

type Eingabe = Schemas["MahnausgabeEingabe"];
type Kostenposten = Pick<Schemas["MahnpostenAnsicht"], "betrag" | "kostenart" | "ausgabe">;
const lieferanten: Partial<Record<NonNullable<Kostenposten["kostenart"]>, string>> = {
  gerichtskosten: "Gerichtskasse",
  anwaltskosten: "Rechtsanwalt",
  auslagen: "Gerichtsvollzieher",
};

type Eigenschaften = {
  posten: Kostenposten;
  vorgangId: number;
  /** Mietvertrag des Vorgangs: dort landen neu hochgeladene Belege. */
  vertragId?: number;
  datum: string;
  vorschlagId?: number;
  dokumentId?: number | null;
  dokumente: Dokument[];
  stelle?: string | null;
  anlegen: (body: Eingabe) => Promise<unknown>;
  verknuepfen: (id: number) => Promise<unknown>;
  trennen: () => Promise<unknown>;
};

function AusgabeErfassen({ posten, vorgangId, vertragId, datum, vorschlagId, dokumentId, dokumente, stelle,
  anlegen, verknuepfen, schliessen }: Eigenschaften & { schliessen: () => void }) {
  const [art, setArt] = useState(vorschlagId == null ? "neu" : "vorhanden");
  const [ausgabeId, setAusgabeId] = useState(vorschlagId ?? 0);
  const [umsatzId, setUmsatzId] = useState(0);
  const [betrag, setBetrag] = useState(betragAlsText(Number(posten.betrag)));
  const [bezahltAm, setBezahltAm] = useState(heute);
  const qc = useQueryClient();
  const ausgaben = useMahnausgaben(vorgangId, art === "vorhanden");
  const umsaetze = useMahnausgabeBankumsaetze(datum, parseBetrag(betrag), art === "neu");
  const auswahl = ausgaben.data?.some(a => a.id === ausgabeId) ? ausgabeId : 0;
  const umsatz = umsaetze.data?.find(u => u.id === umsatzId);

  return <FormularDialog titel="Als Ausgabe erfassen" schliessen={schliessen} speichern={async d => {
    if (art === "vorhanden") {
      if (!auswahl) throw new Error("Bitte eine vorhandene Ausgabe wählen.");
      await verknuepfen(auswahl);
      return;
    }
    const wert = parseBetrag(betrag);
    if (wert === null || wert <= 0) throw new Error("Bitte einen Betrag größer als null eingeben.");
    await anlegen({
      bezahlt_am: umsatz?.buchungstag ?? bezahltAm, betrag: wert, bankumsatz_id: umsatz?.id,
      lieferant: String(d.get("lieferant") ?? "").trim() || null,
      dokument_id: Number(d.get("dokument_id")) || null,
    });
  }} nachSpeichern={() => {
    for (const k of ["ausgaben", "bewirtschaftung", "bankumsaetze", "steuer", "mahnausgabe-bankumsaetze"]) {
      void qc.invalidateQueries({ queryKey: [k] });
    }
    schliessen();
  }}>
    <Feld label="Erfassung"><Auswahl value={art} onChange={e => setArt(e.target.value)}>
      <option value="neu">Neue Ausgabe anlegen</option>
      <option value="vorhanden">Vorhandene Ausgabe verknüpfen</option>
    </Auswahl></Feld>
    {art === "vorhanden" ? <>
      <Feld label="Vorhandene Ausgabe" hinweis={vorschlagId === auswahl ? "Passende Ausgabe aus einer anderen Mahnstufe" : undefined}>
        <Auswahl value={auswahl || ""} onChange={e => setAusgabeId(Number(e.target.value))} required>
          <option value="">{ausgaben.isPending ? "Ausgaben werden geladen" : "Ausgabe wählen"}</option>
          {ausgaben.data?.map(a => <option key={a.id} value={a.id}>
            {formatDatum(a.datum)} · {formatEUR(Number(a.betrag))} · {a.lieferant || a.beschreibung || "Gerichts- und Vollstreckungskosten"}
            {a.im_vorgang_verknuepft ? " · im Vorgang verknüpft" : ""}
          </option>)}
        </Auswahl>
      </Feld>
      {ausgaben.isError && <FehlerAnzeige fehler={ausgaben.error} />}
    </> : <>
      <Feld label="Betrag (€)"><BetragEingabe name="betrag" required value={betrag} onChange={e => {
        setBetrag(e.target.value);
        setUmsatzId(0);
      }} /></Feld>
      <Feld label="Passender Bankumsatz">
        <Auswahl value={umsatz?.id ?? ""} onChange={e => setUmsatzId(Number(e.target.value))}>
          <option value="">Ohne Bankumsatz</option>
          {umsaetze.data?.map(u => <option key={u.id} value={u.id}>
            {formatDatum(u.buchungstag)} · {formatEUR(Number(u.betrag))}
            {Number(u.rest) !== Math.abs(Number(u.betrag)) ? ` · frei ${formatEUR(Number(u.rest))}` : ""}
            {u.gegenpartei ? ` · ${u.gegenpartei}` : ""}{u.verwendungszweck ? ` · ${u.verwendungszweck.slice(0, 65)}` : ""}
          </option>)}
        </Auswahl>
      </Feld>
      {umsaetze.isError && <FehlerAnzeige fehler={umsaetze.error} />}
      <Feld label="Bezahlt am"><Eingabe name="bezahlt_am" type="date" required readOnly={!!umsatz}
        value={umsatz?.buchungstag ?? bezahltAm} onChange={e => setBezahltAm(e.target.value)} /></Feld>
      <Feld label="Lieferant"><Eingabe name="lieferant" maxLength={250}
        defaultValue={(posten.kostenart && lieferanten[posten.kostenart]) || stelle || ""} /></Feld>
      <BelegFeld name="dokument_id" label="Vertragsdokument" leer="Ohne Beleg" startwert={dokumentId} dokumente={dokumente}
        ziel={vertragId ? { typ: "mietvertrag", id: vertragId, kategorie: "rechnung" } : null} />
    </>}
  </FormularDialog>;
}

export function KostenAusgabe(eigenschaften: Eigenschaften) {
  const [dialog, setDialog] = useState(false);
  const loesen = useMahndatenAendern(eigenschaften.trennen, () => undefined);
  const ausgabe = eigenschaften.posten.ausgabe;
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
    <Button groesse="klein" onClick={() => setDialog(true)}>
      {eigenschaften.vorschlagId ? "Passende Ausgabe verknüpfen" : "Als Ausgabe erfassen"}
    </Button>
    {dialog && <AusgabeErfassen {...eigenschaften} schliessen={() => setDialog(false)} />}
  </>;
}
