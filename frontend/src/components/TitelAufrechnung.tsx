import { useState } from "react";
import type { Mahnzahlung } from "../api/mahnwesen";
import { aufrechnungEntfernen, aufrechnungErklaeren, useAufrechnungVorschlag, useMahndatenAendern } from "../api/mahnwesen";
import { Betrag, BetragEingabe, Button, Datum, Eingabe, FehlerAnzeige, Feld, Hinweis, Laden, formatDatum, formatEUR } from "../design";
import { betragAlsText, heute, parseBetrag } from "../lib/zahlen";
import { FormularDialog } from "./Mahnformulare";

function AufrechnungDialog({ zahlung, hoechstens, schliessen }: {
  zahlung: Mahnzahlung; hoechstens: number; schliessen: () => void;
}) {
  const [tag, setTag] = useState(heute());
  const [betraege, setBetraege] = useState<Record<number, string>>({});
  const vorschlag = useAufrechnungVorschlag(zahlung.id, tag, true);
  const zeilen = vorschlag.data ?? [];
  const wert = (id: number, standard: string | number) => betraege[id] ?? betragAlsText(Number(standard));
  const summe = zeilen.reduce((s, z) => s + (parseBetrag(wert(z.forderung_id, z.vorschlag)) ?? 0), 0);

  return <FormularDialog titel="Überzahlung aufrechnen" schliessen={schliessen} speichern={async () => {
    const positionen = zeilen.map(z => ({ forderung_id: z.forderung_id, betrag: parseBetrag(wert(z.forderung_id, z.vorschlag)) ?? 0 }))
      .filter(p => p.betrag > 0);
    if (!positionen.length) throw new Error("Bitte mindestens einen Betrag eingeben.");
    if (summe > hoechstens + 0.005) throw new Error(`Aufrechenbar sind höchstens ${formatEUR(hoechstens)}.`);
    return aufrechnungErklaeren(zahlung.id, { erklaert_am: tag, positionen });
  }}>
    <div className="grid gap-2 sm:col-span-2">
      <Hinweis art="info">
        Eine Zahlung auf den Titel tilgt keine anderen Forderungen von selbst. Was den Titel übersteigt, steht dem Mieter
        zu, bis du die Aufrechnung ihm gegenüber erklärst (§§ 387, 388 BGB) oder den Betrag zurückzahlst. Vorgeschlagen
        sind die ältesten fälligen Forderungen zuerst.
      </Hinweis>
    </div>
    <Feld label="Aufrechnung erklärt am" hinweis={`frühestens ${formatDatum(zahlung.datum)}`}>
      <Eingabe type="date" required min={zahlung.datum} max={heute()} value={tag}
        onChange={e => { setTag(e.target.value); setBetraege({}); }} />
    </Feld>
    <p className="m-0 self-end text-sm">Aufrechenbar: <Betrag wert={hoechstens} waehrung /> · gewählt: <Betrag wert={summe} waehrung /></p>
    <div className="grid gap-2 sm:col-span-2">
      {vorschlag.isPending ? <Laden /> : vorschlag.isError ? <FehlerAnzeige fehler={vorschlag.error} /> :
        !zeilen.length ? <p className="m-0 text-sm text-muted">Keine offenen fälligen Forderungen außerhalb des Titels.</p> :
          zeilen.map(z => <Feld key={z.forderung_id}
            label={`${z.forderung} · fällig ${formatDatum(z.faellig_am)}`} hinweis={`offen ${formatEUR(Number(z.offen))}`}>
            <BetragEingabe value={wert(z.forderung_id, z.vorschlag)}
              onChange={e => setBetraege(b => ({ ...b, [z.forderung_id]: e.target.value }))} />
          </Feld>)}
    </div>
  </FormularDialog>;
}

export function TitelRest({ zahlung }: { zahlung: Mahnzahlung }) {
  const [dialog, setDialog] = useState(false);
  const entfernen = useMahndatenAendern((id: number) => aufrechnungEntfernen(id), () => undefined);
  const rest = Number(zahlung.gebucht_rest ?? 0);
  const ueber = Math.min(Number(zahlung.gebucht_ueberzahlung ?? 0), rest);
  const ohneForderung = rest - ueber;
  return <>
    {ueber > 0 && <span className="text-muted">
      <Betrag wert={ueber} waehrung /> Überzahlung auf den Titel. Sie bleibt Guthaben des Mieters: zurückzahlen oder
      Aufrechnung erklären.{" "}
      <Button groesse="klein" variante="leise" onClick={() => setDialog(true)}>Aufrechnen</Button>
    </span>}
    {ohneForderung > 0.005 && <span className="text-muted">
      <Betrag wert={ohneForderung} waehrung /> tilgen den Titel, aber keine offene verknüpfte Mietkonto-Forderung.
      Verknüpfte Forderungen der Hauptforderungen prüfen{zahlung.gebucht_ueberzahlung == null ? " oder neu buchen" : ""}.
    </span>}
    {zahlung.aufrechnungen?.map(a => <span key={a.id}>
      Aufgerechnet (erklärt am <Datum iso={a.erklaert_am} />): {a.forderung} <Betrag wert={Number(a.betrag)} waehrung />{" "}
      <Button groesse="klein" variante="leise" disabled={entfernen.isPending} onClick={() => entfernen.mutate(a.id)}>Entfernen</Button>
    </span>)}
    {entfernen.isError && <FehlerAnzeige fehler={entfernen.error} />}
    {dialog && <AufrechnungDialog zahlung={zahlung} hoechstens={ueber} schliessen={() => setDialog(false)} />}
  </>;
}
