// Vorschlag für die neue monatliche Vorauszahlung innerhalb der Betriebskostenabrechnung (§ 560 Abs. 4 BGB).
import type { ReactNode } from "react";
import { Betrag, BetragEingabe, Button, Datum, Eingabe, formatEUR } from "../design";
import type { VorauszahlungsRahmen, VorauszahlungsVorschlag, WeitereKosten } from "../lib/vorauszahlung";

/** Direkte Kosten im Vorschlag: abgerechnete Zeilen mit künftigem Betrag, dazu weitere Kosten. */
export function DirekteKosten({ zeilen = [], weitere, setWeitere, gesperrt, vorschlaege = [] }: {
  zeilen?: { id: number; bezeichnung: string; bisher: number; kuenftig: string; lautBescheid: boolean; setzen: (wert: string) => void }[];
  weitere: WeitereKosten[]; setWeitere: (zeilen: WeitereKosten[]) => void; gesperrt?: boolean;
  /** Bekannte Kosten, die in der Abrechnung fehlen. */
  vorschlaege?: { bezeichnung: string; betrag: number; text: string }[];
}) {
  const naechste = Math.max(0, ...weitere.map((z) => z.id)) + 1;
  const aendern = (id: number, teil: Partial<WeitereKosten>) => setWeitere(weitere.map((z) => z.id === id ? { ...z, ...teil } : z));
  const offeneVorschlaege = vorschlaege.filter((v) => !weitere.some((z) => z.bezeichnung === v.bezeichnung));
  return <fieldset disabled={gesperrt} className="m-0 my-1 flex min-w-0 flex-col items-start gap-2 rounded-md border border-line-soft p-2">
    <legend className="px-1">Erwartete Änderungen direkter Kosten</legend>
    <p className="m-0 text-[12.5px] text-muted">Kosten außerhalb des Wirtschaftsplans, etwa Grundsteuer: Anteil der Einheit im Jahr. Trage nur konkret erwartete Beträge ein; sie stehen in der Begründung.</p>
    {zeilen.length || weitere.length ? <div className="w-full overflow-x-auto"><table className="border-collapse text-left text-sm">
      <thead><tr className="text-[12.5px] text-muted"><th className="p-1">Kosten</th><th className="p-1">Bisher (€)</th><th className="p-1">Künftig (€)</th><th className="p-1"><span className="sr-only">Aktionen</span></th></tr></thead>
      <tbody>
        {zeilen.map((z) => <tr key={`abgerechnet-${z.id}`}>
          <td className="p-1">{z.bezeichnung}{z.lautBescheid ? <span className="text-muted"> · neuer Bescheid</span> : null}</td>
          <td className="p-1 text-right"><Betrag wert={z.bisher} waehrung /></td>
          <td className="p-1"><BetragEingabe aria-label={`Künftig ${z.bezeichnung}`} className="w-28" placeholder="unverändert" value={z.kuenftig} onChange={(e) => z.setzen(e.target.value)} /></td>
          <td />
        </tr>)}
        {weitere.map((z, i) => <tr key={`weitere-${z.id}`}>
          <td className="p-1"><Eingabe aria-label={`Bezeichnung weitere Kosten ${i + 1}`} maxLength={60} placeholder="z. B. Grundsteuer" value={z.bezeichnung} onChange={(e) => aendern(z.id, { bezeichnung: e.target.value })} /></td>
          <td className="p-1"><BetragEingabe aria-label={`Bisher weitere Kosten ${i + 1}`} className="w-28" placeholder="0,00" value={z.bisher} onChange={(e) => aendern(z.id, { bisher: e.target.value })} /></td>
          <td className="p-1"><BetragEingabe aria-label={`Künftig weitere Kosten ${i + 1}`} className="w-28" value={z.kuenftig} onChange={(e) => aendern(z.id, { kuenftig: e.target.value })} /></td>
          <td className="p-1"><Button groesse="klein" variante="leise" aria-label={`Weitere Kosten ${i + 1} entfernen`} onClick={() => setWeitere(weitere.filter((x) => x.id !== z.id))}>×</Button></td>
        </tr>)}
      </tbody>
    </table></div> : null}
    {offeneVorschlaege.map((v) => <div key={v.bezeichnung} className="flex flex-wrap items-center gap-2">
      <span>{v.text}</span>
      <Button groesse="klein" onClick={() => setWeitere([...weitere, { id: naechste, bezeichnung: v.bezeichnung, bisher: "", kuenftig: v.betrag.toFixed(2).replace(".", ",") }])}>Hinzufügen</Button>
    </div>)}
    <Button groesse="klein" variante="leise" onClick={() => setWeitere([...weitere, { id: naechste, bezeichnung: "", bisher: "", kuenftig: "" }])}>Weitere Kosten hinzufügen</Button>
  </fieldset>;
}

export default function VorauszahlungVorschlag({ vorschlag, rahmen, uebernommen, grundVeraltet, knopf, gesperrt, uebernehmen, zuruecknehmen, children }: {
  vorschlag: VorauszahlungsVorschlag; rahmen: VorauszahlungsRahmen;
  /** Beginn der übernommenen Vorauszahlung, solange der Betrag dem Vorschlag entspricht. */
  uebernommen: string | null;
  /** Der Betrag stimmt, die übernommene Begründung nennt aber andere Grundlagen. */
  grundVeraltet?: boolean; knopf: string; gesperrt?: boolean;
  uebernehmen: () => void; zuruecknehmen: () => void; children?: ReactNode;
}) {
  if (rahmen.entfaellt) return <p className="m-0 text-sm text-muted">{rahmen.entfaellt}</p>;
  const unveraendert = rahmen.bisher === vorschlag.vorschlag;
  return <div role="group" aria-label="Vorschlag für die Vorauszahlung" className="flex flex-col gap-1 rounded-md border border-line p-3 text-sm">
    <p className="m-0 font-medium">
      Vorschlag für die neue monatliche Vorauszahlung: {formatEUR(vorschlag.vorschlag)}
      {!unveraendert && !uebernommen ? <> ab <Datum iso={rahmen.ab} /></> : null}
    </p>
    {rahmen.bisher != null ? <p className="m-0">
      {unveraendert ? "Das entspricht der bisherigen Vorauszahlung, eine Anpassung ist nicht nötig."
        : <>Bisher <Betrag wert={rahmen.bisher} waehrung />, das sind <Betrag wert={Math.abs(vorschlag.vorschlag - rahmen.bisher)} waehrung /> {vorschlag.vorschlag > rahmen.bisher ? "mehr" : "weniger"} im Monat.</>}
    </p> : null}
    <p className="m-0 text-muted">{vorschlag.grund}</p>
    {vorschlag.kurzeMietzeit != null ? <p className="m-0 text-muted">
      Die Abrechnung umfasst nur {vorschlag.kurzeMietzeit} Tage und ist nach Tagen auf ein Jahr hochgerechnet. Heizkosten fallen im Winter höher aus als im Sommer; prüfe den Betrag.
    </p> : null}
    {rahmen.hinweis && !unveraendert ? <p className="m-0 text-muted">{rahmen.hinweis}</p> : null}
    {children}
    {uebernommen ? <div className="flex flex-wrap items-center gap-2" role="status">
      <span>Übernommen ab <Datum iso={uebernommen} />.</span>
      {grundVeraltet ? <Button groesse="klein" disabled={gesperrt} onClick={uebernehmen}>Begründung aktualisieren</Button> : null}
      <Button groesse="klein" variante="leise" disabled={gesperrt} onClick={zuruecknehmen}>Zurücknehmen</Button>
    </div> : unveraendert ? null : <Button groesse="klein" className="self-start" disabled={gesperrt} onClick={uebernehmen}>{knopf}</Button>}
  </div>;
}
