import { useState } from "react";
import { useAuszahlungAendern, useAuszahlungAnlegen, useAuszahlungLoeschen, useAuszahlungen } from "../api/finanzierung";
import type { Auszahlung, Darlehen } from "../api/finanzierung";
import { Betrag, BetragEingabe, Button, Datum, Dialog, Eingabe, FehlerAnzeige, Feld, Hinweis, Laden } from "../design";
import { auszahlungsdaten, auszahlungswerte } from "../lib/auszahlungen";
import type { Auszahlungswerte } from "../lib/auszahlungen";
import { VorschlagLink } from "./VorschlagLink";

export function Auszahlungsfelder({ werte, setzen, mitNotiz }: {
  werte: Auszahlungswerte; setzen: (werte: Auszahlungswerte) => void; mitNotiz: boolean;
}) {
  return <div className="grid gap-3 sm:grid-cols-2">
    <Feld label="Valutadatum"><Eingabe required type="date" value={werte.datum}
      onChange={(e) => setzen({ ...werte, datum: e.target.value })} /></Feld>
    <Feld label="Auszahlungsbetrag (€)"><BetragEingabe required value={werte.betrag}
      onChange={(e) => setzen({ ...werte, betrag: e.target.value })} /></Feld>
    {mitNotiz && <div className="sm:col-span-2"><Feld label="Interne Notiz" hinweis="Optional">
      <Eingabe value={werte.notiz} onChange={(e) => setzen({ ...werte, notiz: e.target.value })} />
    </Feld></div>}
  </div>;
}

type Auswahl = { art: "anlegen" } | { art: "bearbeiten" | "loeschen"; zeile: Auszahlung };

export function DarlehenAuszahlungen({ darlehen }: { darlehen: Darlehen }) {
  const liste = useAuszahlungen(darlehen.id);
  const anlegen = useAuszahlungAnlegen(darlehen.id);
  const aendern = useAuszahlungAendern();
  const loeschen = useAuszahlungLoeschen();
  const [aktion, setAktion] = useState<Auswahl>();
  const [werte, setzen] = useState(auszahlungswerte);
  const [fehler, setFehler] = useState("");
  const speichert = anlegen.isPending || aendern.isPending || loeschen.isPending;
  const zeilen = (liste.data ?? []).filter((z): z is Auszahlung => "id" in z);
  const summe = zeilen.reduce((s, z) => s + Math.round(z.betrag * 100), 0) / 100;
  const darfBearbeiten = darlehen.auszahlungen_direkt_bearbeitbar && !darlehen.abgeloest_am;

  function oeffnen(auswahl: Auswahl) {
    setFehler("");
    setzen(auszahlungswerte("zeile" in auswahl ? auswahl.zeile : undefined));
    setAktion(auswahl);
  }

  async function speichern() {
    if (!aktion || speichert) return;
    setFehler("");
    try {
      if (aktion.art === "loeschen") await loeschen.mutateAsync(aktion.zeile.id);
      else {
        const daten = { ...auszahlungsdaten(werte), notiz: werte.notiz.trim() || null };
        if (aktion.art === "anlegen") await anlegen.mutateAsync(daten);
        else await aendern.mutateAsync({ id: aktion.zeile.id, daten });
      }
      setAktion(undefined);
    } catch (fehler) {
      setFehler(fehler instanceof Error ? fehler.message : "Die Auszahlung konnte nicht gespeichert werden.");
    }
  }

  return <section aria-label="Auszahlungen" className="flex flex-col gap-2">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="m-0 text-[13px] font-semibold">Auszahlungen</h3>
      {darfBearbeiten && liste.isSuccess && <Button groesse="klein" onClick={() => oeffnen({ art: "anlegen" })}>Auszahlung erfassen</Button>}
      {!darfBearbeiten && !darlehen.abgeloest_am &&
        <VorschlagLink objektId={darlehen.immobilie_id} darlehenId={darlehen.id} vorgang="auszahlungen" />}
    </div>
    {!darfBearbeiten && !darlehen.abgeloest_am && <p className="m-0 text-[13px] text-muted">
      Änderungen der Auszahlungen erfordern einen belegten Vorschlag.
    </p>}
    {darlehen.auszahlungen_laut_bank?.length ? (
      <div className="rounded-lg border border-line-soft px-3 py-2" aria-label="Auszahlungen laut Bank">
        <span className="text-[12.5px] text-muted">Auszahlungen laut Bank (Ziel „Darlehensauszahlung“): </span>
        <span className="text-sm font-semibold"><Betrag wert={darlehen.ausgezahlt_laut_bank ?? 0} waehrung /></span>
        <ul className="m-0 mt-1 list-none p-0">
          {darlehen.auszahlungen_laut_bank.map((z) => (
            <li key={z.bankumsatz_id} className="text-[12.5px] text-muted">
              <Datum iso={z.datum} /> · <Betrag wert={z.betrag} waehrung /> · Bankumsatz #{z.bankumsatz_id}
            </li>
          ))}
        </ul>
        {Math.abs((darlehen.ausgezahlt_laut_bank ?? 0) - darlehen.ursprungsbetrag) > 0.005 ? (
          <p className="m-0 mt-1 text-[12.5px] text-muted">Weicht von der geplanten Summe ab. Der Rest wurde ggf. direkt an den Verkäufer oder über ein Notaranderkonto gezahlt.</p>
        ) : null}
      </div>
    ) : null}
    {liste.isPending ? <Laden /> : liste.isError ? <FehlerAnzeige fehler={liste.error} erneut={() => void liste.refetch()} /> : <>
      {zeilen.length ? <>
        <p className="m-0 text-sm">Ausgezahlt <Betrag wert={summe} waehrung /> von <Betrag wert={darlehen.ursprungsbetrag} waehrung /></p>
        <ul className="m-0 list-none p-0">
          {zeilen.map((zeile) => <li key={zeile.id} className="flex flex-wrap items-center justify-between gap-2 border-t border-line-soft py-2 text-sm">
            <span className="min-w-0 break-words"><Datum iso={zeile.datum} /> · <Betrag wert={zeile.betrag} waehrung />
              {zeile.notiz && <span className="text-muted"> · {zeile.notiz}</span>}</span>
            {darfBearbeiten && <div className="flex gap-2">
              <Button groesse="klein" variante="leise" onClick={() => oeffnen({ art: "bearbeiten", zeile })}>Bearbeiten</Button>
              <Button groesse="klein" variante="leise" onClick={() => oeffnen({ art: "loeschen", zeile })}>Löschen</Button>
            </div>}
          </li>)}
        </ul>
      </> : <p className="m-0 text-[13px] text-muted">Keine Auszahlungen erfasst. Der Plan geht von einer einmaligen Vollauszahlung zum Laufzeitbeginn aus.</p>}
    </>}
    {aktion && <Dialog offen titel={aktion.art === "anlegen" ? "Auszahlung erfassen" : aktion.art === "bearbeiten" ? "Auszahlung bearbeiten" : "Auszahlung löschen"}
      beiSchliessen={() => setAktion(undefined)} schliessenGesperrt={speichert}>
      <form className="grid gap-4" onSubmit={(e) => { e.preventDefault(); void speichern(); }}>
        {aktion.art === "loeschen" ? <>
          <p className="m-0">Auszahlung vom <Datum iso={aktion.zeile.datum} /> über <Betrag wert={aktion.zeile.betrag} waehrung /> löschen?</p>
          {zeilen.length === 1 && <Hinweis art="warnung">Beim Löschen der letzten Tranche rechnet der Plan wieder mit einer einmaligen Vollauszahlung zum Laufzeitbeginn.</Hinweis>}
        </> : <Auszahlungsfelder werte={werte} setzen={setzen} mitNotiz />}
        {fehler && <Hinweis art="fehler">{fehler}</Hinweis>}
        <div className="flex justify-end gap-2">
          <Button variante="leise" disabled={speichert} onClick={() => setAktion(undefined)}>Abbrechen</Button>
          <Button type="submit" variante={aktion.art === "loeschen" ? "gefahr" : "primaer"} disabled={speichert}>
            {aktion.art === "loeschen" ? "Auszahlung löschen" : "Auszahlung speichern"}
          </Button>
        </div>
      </form>
    </Dialog>}
  </section>;
}
