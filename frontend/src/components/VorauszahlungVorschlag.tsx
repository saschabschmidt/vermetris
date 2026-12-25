// Vorschlag für die neue monatliche Vorauszahlung innerhalb der Betriebskostenabrechnung (§ 560 Abs. 4 BGB).
import type { ReactNode } from "react";
import { Betrag, Button, Datum, formatEUR } from "../design";
import type { VorauszahlungsRahmen, VorauszahlungsVorschlag } from "../lib/vorauszahlung";

export default function VorauszahlungVorschlag({ vorschlag, rahmen, uebernommen, knopf, gesperrt, uebernehmen, zuruecknehmen, children }: {
  vorschlag: VorauszahlungsVorschlag; rahmen: VorauszahlungsRahmen;
  /** Beginn der übernommenen Vorauszahlung, solange der Betrag dem Vorschlag entspricht. */
  uebernommen: string | null; knopf: string; gesperrt?: boolean;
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
      <Button groesse="klein" variante="leise" disabled={gesperrt} onClick={zuruecknehmen}>Zurücknehmen</Button>
    </div> : unveraendert ? null : <Button groesse="klein" className="self-start" disabled={gesperrt} onClick={uebernehmen}>{knopf}</Button>}
  </div>;
}
