import { useState } from "react";
import { useZinsszenario, zinsszenarioPdf } from "../api/zinsszenario";
import type { Zinsszenario as ZinsszenarioDaten, ZinsszenarioAnnahmen, ZinsszenarioDarlehen, ZinsszenarioKapitaldienst } from "../api/zinsszenario";
import { Betrag, Button, Datum, Eingabe, FehlerAnzeige, Feld, Hinweis, Laden, Panel, Reiterleiste, SeitenKopf, Tabelle } from "../design";
import { FINANZIERUNG_LEISTE } from "../components/seitenReiter";
import type { Spalte } from "../design";

const zahl = (wert: string | number | null | undefined) => (wert == null ? null : Number(wert));
const prozent = (wert: string | number | null | undefined) =>
  wert == null ? "–" : `${Number(wert).toLocaleString("de-DE", { maximumFractionDigits: 2 })} %`;
const dscr = (wert: string | number | null | undefined) =>
  wert == null ? "–" : Number(wert).toLocaleString("de-DE", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

/** „3; 4,5; 6“ → ["3", "4.5", "6"]; ungültige Angaben liefern null. */
function zinssaetzeLesen(text: string): string[] | null {
  const teile = text.split(/[;\s]+/).map((t) => t.trim()).filter(Boolean).map((t) => t.replace(",", "."));
  if (teile.length < 1 || teile.length > 6) return null;
  if (teile.some((t) => !/^\d{1,2}(\.\d{1,2})?$/.test(t) || Number(t) > 20)) return null;
  return teile;
}

function darlehensspalten(s: ZinsszenarioDaten): Spalte<ZinsszenarioDarlehen>[] {
  return [
    {
      kopf: "Darlehen",
      breite: "minmax(220px, 2fr)",
      zelle: (z) => <div>
        <div className="font-medium">{z.bezeichnung}</div>
        {z.hinweise.map((h) => <div key={h} className="text-xs text-muted">{h}</div>)}
      </div>,
    },
    { kopf: "Zins fest bis", breite: "110px", zelle: (z) => (z.end_zinsbindung ? <Datum iso={z.end_zinsbindung} /> : "–") },
    { kopf: "Zins heute", breite: "90px", rechts: true, zelle: (z) => prozent(z.zinssatz) },
    { kopf: "Rate heute", breite: "110px", rechts: true, zelle: (z) => <Betrag wert={zahl(z.rate_heute)} /> },
    { kopf: "Restschuld Ende Zinsbindung", breite: "140px", rechts: true, zelle: (z) => <Betrag wert={zahl(z.restschuld_zinsbindungsende)} /> },
    ...s.zinssaetze.map((zins, i): Spalte<ZinsszenarioDarlehen> => ({
      kopf: `Rate bei ${prozent(zins)}`,
      breite: "120px",
      rechts: true,
      zelle: (z) => {
        if (!z.im_szenario) return <span className="text-muted">unverändert</span>;
        const sz = z.szenarien[i];
        const diff = zahl(sz.differenz);
        return <div>
          <Betrag wert={zahl(sz.rate)} />
          {diff != null && <div className={`text-xs ${diff > 0 ? "text-danger" : "text-muted"}`}>{diff > 0 ? "+" : ""}<Betrag wert={diff} /></div>}
        </div>;
      },
    })),
  ];
}

function deckungsspalten(s: ZinsszenarioDaten): Spalte<ZinsszenarioKapitaldienst>[] {
  return [
    {
      kopf: "Objekt",
      breite: "minmax(180px, 2fr)",
      zelle: (o) => <div>
        <div className={o.immobilie_id == null ? "font-semibold" : "font-medium"}>{o.name}</div>
        {o.hinweise.map((h) => <div key={h} className="text-xs text-muted">{h}</div>)}
      </div>,
    },
    { kopf: `Ertrag ${s.basisjahr} (Fluss / Kaltmiete)`, breite: "170px", rechts: true, zelle: (o) => <div>
      <Betrag wert={zahl(o.ertrag_zahlungsfluss)} />
      <div className="text-xs text-muted"><Betrag wert={zahl(o.ertrag_kaltmiete)} /></div>
    </div> },
    { kopf: "Kapitaldienst heute p. a.", breite: "140px", rechts: true, zelle: (o) => <Betrag wert={zahl(o.kapitaldienst_heute)} /> },
    { kopf: "DSCR heute", breite: "100px", rechts: true, zelle: (o) => `${dscr(o.dscr_zahlungsfluss_heute)} / ${dscr(o.dscr_kaltmiete_heute)}` },
    ...s.zinssaetze.map((zins, i): Spalte<ZinsszenarioKapitaldienst> => ({
      kopf: `bei ${prozent(zins)}`,
      breite: "130px",
      rechts: true,
      zelle: (o) => {
        const sz = o.szenarien[i];
        const knapp = sz.dscr_zahlungsfluss != null && Number(sz.dscr_zahlungsfluss) < 1;
        return <div>
          <Betrag wert={zahl(sz.kapitaldienst)} />
          <div className={`text-xs ${knapp ? "text-danger" : "text-muted"}`}>{dscr(sz.dscr_zahlungsfluss)} / {dscr(sz.dscr_kaltmiete)}{knapp ? " · unter 1" : ""}</div>
        </div>;
      },
    })),
  ];
}

export default function Zinsszenario() {
  const [zinsText, setZinsText] = useState("3; 4; 5; 6");
  const [tilgung, setTilgung] = useState("2");
  const [download, setDownload] = useState(false);
  const [downloadFehler, setDownloadFehler] = useState("");
  const zinssaetze = zinssaetzeLesen(zinsText);
  const tilgungGueltig = tilgung !== "" && Number(tilgung) >= 0 && Number(tilgung) <= 10;
  const annahmen: ZinsszenarioAnnahmen = { zinssaetze: zinssaetze ?? [], tilgung: tilgungGueltig ? tilgung.replace(",", ".") : "2" };
  const gueltig = zinssaetze !== null && tilgungGueltig;
  const szenario = useZinsszenario(annahmen, gueltig);
  const s = szenario.data;

  async function pdf() {
    setDownload(true);
    setDownloadFehler("");
    try {
      await zinsszenarioPdf(annahmen);
    } catch (error) {
      setDownloadFehler(error instanceof Error ? error.message : "Der Download ist fehlgeschlagen.");
    } finally {
      setDownload(false);
    }
  }

  return <>
    <SeitenKopf titel="Zinsszenarien" unter="Anschlussraten und Kapitaldienstdeckung zum Ende der Zinsbindung" />
    <Reiterleiste label="Bereiche der Seite" reiter={FINANZIERUNG_LEISTE} aktiv="zinsszenarien" />
    <Panel titel="Annahmen">
      <div className="flex flex-wrap items-end gap-4 px-4 pb-4 text-sm">
        <Feld label="Anschlusszinsen in % p. a." hinweis="Bis zu sechs Werte, getrennt durch Semikolon"
          fehler={zinssaetze === null ? "Bitte ein bis sechs Zinssätze zwischen 0 und 20 angeben." : undefined}>
          <Eingabe className="w-56" value={zinsText} onChange={(e) => setZinsText(e.target.value)} />
        </Feld>
        <Feld label="Anfängliche Tilgung in % p. a." fehler={tilgungGueltig ? undefined : "Zwischen 0 und 10."}>
          <Eingabe className="w-28" type="number" min={0} max={10} step="0.1" value={tilgung} onChange={(e) => setTilgung(e.target.value)} />
        </Feld>
        <Button disabled={!gueltig || !s?.darlehen.length || szenario.isPlaceholderData || download} onClick={() => void pdf()}>
          {download ? "Wird erstellt …" : "PDF herunterladen"}
        </Button>
      </div>
      {downloadFehler && <div className="px-4 pb-4"><Hinweis art="fehler">{downloadFehler}</Hinweis></div>}
    </Panel>
    {!gueltig ? null : szenario.isPending ? <Panel><Laden /></Panel> : szenario.isError ? <Panel><FehlerAnzeige fehler={szenario.error} erneut={() => szenario.refetch()} /></Panel> : s ? <>
      <Panel titel="Anschlussraten je Darlehen">
        <Tabelle spalten={darlehensspalten(s)} zeilen={s.darlehen} schluessel={(z) => z.darlehen_id} mindestbreite={1100} leer="Keine laufenden Darlehen." />
      </Panel>
      {s.objekte.length > 0 && <Panel titel="Kapitaldienst und Kapitaldienstdeckung (DSCR Zahlungsfluss / Nettokaltmiete)">
        <Tabelle spalten={deckungsspalten(s)} zeilen={s.portfolio ? [...s.objekte, s.portfolio] : s.objekte}
          schluessel={(o) => o.immobilie_id ?? "portfolio"} mindestbreite={1000} leer="Keine Objekte mit Darlehen." />
      </Panel>}
      <Panel titel="So wird gerechnet">
        <ul className="m-0 px-8 pb-4 text-sm text-muted">{s.hinweise.map((h) => <li key={h}>{h}</li>)}</ul>
      </Panel>
    </> : null}
  </>;
}
