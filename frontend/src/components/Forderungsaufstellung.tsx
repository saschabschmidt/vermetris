import { useState } from "react";
import type { Schemas } from "../api/client";
import { postenAusMietkonto, useForderungsaufstellung, useMahndatenAendern } from "../api/mahnwesen";
import type { Variante } from "../api/mahnwesen";
import { Betrag, Button, Datum, Eingabe, FehlerAnzeige, Feld, Hinweis, Kennzahl, Laden, Panel, Tabelle } from "../design";
import type { Spalte } from "../design";
import { heute } from "../lib/zahlen";
import { MieterabrechnungDialog } from "./Mieterabrechnung";
import { RueckzahlungDialog } from "./Mietrueckzahlung";
import { MAHNSTUFEN } from "../lib/mahnwesen";

const vergleich: Spalte<Schemas["Postenvergleich"]>[] = [
  { kopf: "Posten", breite: "minmax(12rem, 2fr)", zelle: (p) => <div>
    {p.bezeichnung}{p.berechtigt_begruendung && <div className="text-[12px] text-muted">{p.berechtigt_begruendung}</div>}
  </div> },
  { kopf: "Eröffnung laut Titel", breite: "minmax(6rem, 1fr)", rechts: true, zelle: (p) => <Betrag wert={Number(p.eroeffnung_laut_titel)} /> },
  { kopf: "Eröffnung berichtigt", breite: "minmax(6rem, 1fr)", rechts: true, zelle: (p) => <Betrag wert={Number(p.eroeffnung_berichtigt)} /> },
  { kopf: "Differenz Eröffnung", breite: "minmax(6rem, 1fr)", rechts: true, zelle: (p) => <Betrag wert={Number(p.eroeffnung_differenz)} /> },
  { kopf: "Stichtag laut Titel", breite: "minmax(6rem, 1fr)", rechts: true, zelle: (p) => <Betrag wert={Number(p.stand_laut_titel)} /> },
  { kopf: "Stichtag berichtigt", breite: "minmax(6rem, 1fr)", rechts: true, zelle: (p) => <Betrag wert={Number(p.stand_berichtigt)} /> },
  { kopf: "Differenz Stichtag", breite: "minmax(6rem, 1fr)", rechts: true, zelle: (p) => <Betrag wert={Number(p.stand_differenz)} /> },
  { kopf: "Teilverzicht", breite: "minmax(6rem, 1fr)", rechts: true, zelle: (p) => <Betrag wert={Number(p.teilverzicht)} /> },
];

function mietkontoWert(wert?: string | null) {
  return wert == null ? "–" : <Betrag wert={Number(wert)} />;
}

function Ereignisliste({ aufstellung, variante }: { aufstellung: Schemas["Aufstellung"]; variante: Variante }) {
  return <ol className="m-0 list-none divide-y divide-line p-0">
    {aufstellung[variante].ereignisse.map((e, nr) => {
      const posten = aufstellung.posten.filter(p => p.schluessel in e.stand);
      return <li key={e.zahlung_id ?? nr + "-abschluss"} className="py-2">
        <details>
          <summary className="cursor-pointer rounded-sm text-sm focus-visible:outline-2 focus-visible:outline-accent">
            <Datum iso={e.datum} /> · {e.zahlung_id || e.rueckzahlung_id
              ? <>{e.bezeichnung ?? "Zahlung"} <Betrag wert={Math.abs(Number(e.zahlung))} waehrung /></>
              : e.bezeichnung ?? "Zinsabschluss"}
            {" · Stand "}<Betrag wert={Number(e.gesamtsaldo)} waehrung />
            {Number(e.ueberzahlung) > 0 && <> · Überzahlung <Betrag wert={Number(e.ueberzahlung)} waehrung /></>}
          </summary>
          <Tabelle zeilen={posten} schluessel={(p) => p.schluessel} mindestbreite={480} spalten={[
            { kopf: "Posten", breite: "minmax(12rem, 1fr)", zelle: (p) => p.bezeichnung },
            { kopf: "Neue Zinsen", breite: "minmax(6rem, 1fr)", rechts: true, zelle: (p) => <Betrag wert={Number(e.zinsen[p.schluessel] ?? 0)} /> },
            { kopf: "Anrechnung", breite: "minmax(6rem, 1fr)", rechts: true, zelle: (p) => <Betrag wert={Number(e.anrechnung[p.schluessel] ?? 0)} /> },
            { kopf: "Stand danach", breite: "minmax(6rem, 1fr)", rechts: true, zelle: (p) => <Betrag wert={Number(e.stand[p.schluessel])} /> },
          ]} />
        </details>
      </li>;
    })}
  </ol>;
}

export function Forderungsaufstellung({ vorgangId, vertragId, hatStufen }: {
  vorgangId: number; vertragId: number; hatStufen: boolean;
}) {
  const [rueckzahlung, setRueckzahlung] = useState(false);
  const [mieterbrief, setMieterbrief] = useState(false);
  const [stichtag, setStichtag] = useState(heute);
  const [variante, setVariante] = useState<Variante>("berichtigt");
  const berechnung = useForderungsaufstellung(vorgangId, stichtag, hatStufen);
  const uebernehmen = useMahndatenAendern(postenAusMietkonto, () => undefined);
  const abgleich: Spalte<Schemas["Postenvergleich"]>[] = [
    { kopf: "Mietkonto zum Bescheid", breite: "minmax(8rem, 1fr)", rechts: true, zelle: p =>
      p.mietkonto_abgeglichen === false ? "Nicht abgeglichen" : mietkontoWert(p.mietkonto_zum_bescheid) },
    { kopf: "Mietkonto heute", breite: "minmax(7rem, 1fr)", rechts: true, zelle: p => mietkontoWert(p.mietkonto_heute) },
    { kopf: "Differenz zum Titel", breite: "minmax(7rem, 1fr)", rechts: true, zelle: p => mietkontoWert(p.mietkonto_differenz) },
    { kopf: "Berichtigung", breite: "minmax(10rem, 1fr)", zelle: p => {
      if (!p.posten_id || p.mietkonto_zum_bescheid == null || Number(p.mietkonto_zum_bescheid) < 0 ||
          Number(p.mietkonto_differenz) < 0) return null;
      const id = p.posten_id;
      return <Button groesse="klein" disabled={uebernehmen.isPending} onClick={() => uebernehmen.mutate(id)}>
        Aus Mietkonto übernehmen
      </Button>;
    } },
  ];
  const a = berechnung.data;
  const stand = a?.[variante];
  const suche = new URLSearchParams({ stichtag, variante });
  const exportPfad = (endung: string) => `/api/mahnwesen/vorgaenge/${vorgangId}/forderungsaufstellung.${endung}?${suche}`;
  return <Panel titel="Forderungsaufstellung" aktionen={a && <div className="flex gap-4 text-sm">
    <a className="text-accent-text underline" href={exportPfad("pdf")}>PDF</a>
    <a className="text-accent-text underline" href={exportPfad("csv")}>CSV</a>
    <button type="button" className="text-accent-text underline" onClick={() => setMieterbrief(true)}>Abrechnung für den Mieter</button>
  </div>}>
    {mieterbrief && <MieterabrechnungDialog vorgangId={vorgangId} stichtag={stichtag} schliessen={() => setMieterbrief(false)} />}
    <div className="grid gap-4 px-4 pb-4">
      <div className="flex flex-wrap items-end gap-x-6 gap-y-3">
        <Feld label="Stichtag"><Eingabe type="date" value={stichtag} onChange={(e) => setStichtag(e.target.value)} /></Feld>
        <fieldset className="m-0 flex gap-3 border-0 p-0 text-sm">
          <legend className="mb-1 text-[12.5px] text-muted">Ansicht</legend>
          <label className="flex items-center gap-1"><input type="radio" name="forderungsstand" checked={variante === "berichtigt"}
            onChange={() => setVariante("berichtigt")} /> Berichtigt</label>
          <label className="flex items-center gap-1"><input type="radio" name="forderungsstand" checked={variante === "laut_titel"}
            onChange={() => setVariante("laut_titel")} /> Laut Titel</label>
        </fieldset>
      </div>
      {!hatStufen ? <p className="m-0 text-sm text-muted">Bitte zuerst eine Mahnstufe erfassen.</p> :
        !stichtag ? <p className="m-0 text-sm text-muted">Bitte einen Stichtag wählen.</p> :
        berechnung.isPending ? <Laden /> : berechnung.isError ?
          <FehlerAnzeige fehler={berechnung.error} titel="Forderungsaufstellung konnte nicht berechnet werden" /> : null}
      {a && stand && <>
        <p className="m-0 text-sm text-muted">Maßgeblich ist {MAHNSTUFEN[a.stufe_art]} vom <Datum iso={a.stufe_datum} />.
          Eröffnung am <Datum iso={a.eroeffnung_am} /> · {a.zinsmethode}</p>
        <div className="flex flex-wrap gap-x-6 gap-y-3" aria-live="polite">
          <Kennzahl label="Eröffnungsstand" wert={<Betrag wert={Number(stand.eroeffnung_gesamt)} waehrung />} />
          <Kennzahl label="Stand zum Stichtag" wert={<Betrag wert={Number(stand.stand_gesamt)} waehrung />} />
          <Kennzahl label="Teilverzicht" wert={<Betrag wert={Number(a.teilverzicht)} waehrung />} />
          <Kennzahl label="Überzahlung" wert={<Betrag wert={Number(stand.ueberzahlung)} waehrung />} />
        </div>
        {Number(a.berichtigt.ueberzahlung) > 0 && <Hinweis>
          Überzahlung <Betrag wert={Number(a.berichtigt.ueberzahlung)} waehrung />{" "}
          <Button groesse="klein" onClick={() => setRueckzahlung(true)}>Rückzahlung an den Mieter erfassen</Button>
        </Hinweis>}
        {rueckzahlung && <RueckzahlungDialog vertragId={vertragId} vorgangId={vorgangId}
          hoechstens={Number(a.berichtigt.ueberzahlung)} tag={stichtag} schliessen={() => setRueckzahlung(false)} />}
        {[...new Set([...a.hinweise, ...stand.hinweise])].map((h) => <Hinweis key={h} art="warnung">{h}</Hinweis>)}
        {uebernehmen.isError && <FehlerAnzeige fehler={uebernehmen.error} />}
        <Tabelle zeilen={a.posten.filter(p => p.vollstreckungskosten_id == null)}
          spalten={[...vergleich, ...abgleich]} schluessel={(p) => p.schluessel} mindestbreite={1450} />
        {a.posten.some(p => p.vollstreckungskosten_id != null) && <div>
          <h3 className="mb-2 mt-0 text-sm font-semibold">Kosten der Zwangsvollstreckung (§ 788 ZPO)</h3>
          <Tabelle zeilen={a.posten.filter(p => p.vollstreckungskosten_id != null)}
            spalten={vergleich} schluessel={(p) => p.schluessel} mindestbreite={950} />
        </div>}
        <div>
          <h3 className="m-0 text-sm font-semibold">Ereignisse</h3>
          <Ereignisliste key={variante} aufstellung={a} variante={variante} />
        </div>
      </>}
    </div>
  </Panel>;
}
