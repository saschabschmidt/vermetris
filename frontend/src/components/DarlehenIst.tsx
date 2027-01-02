// tatsächlich gezahlte Raten getrennt vom Plan. Aus der Bank (Zuordnung „Darlehensrate“)
// oder von Hand; Zins und Tilgung trägt der Nutzer ein oder übernimmt sie ausdrücklich aus dem Plan.
import { useState } from "react";
import { Auswahl, Betrag, BetragEingabe, Button, Datum, Eingabe, Feld, Hinweis, Laden, Tabelle } from "../design";
import type { Spalte } from "../design";
import { useIstPlan, useIstZahlungAnlegen, useIstZahlungAufteilen, useIstZahlungLoeschen, useIstZahlungen } from "../api/finanzierung";
import type { DarlehensIstPlan, DarlehensZahlung } from "../api/finanzierung";
import { monatText } from "../api/mietkonto";
import { betragAlsText, heute, parseBetrag } from "../lib/zahlen";
import { monatAlsDatum } from "../lib/stichtag";

const MONATE = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"];

export function IstZahlungen({ id }: { id: number }) {
  const aktuell = new Date().getFullYear();
  const [jahr, setJahr] = useState(aktuell);
  const ist = useIstZahlungen(id, jahr);
  const vergleich = useIstPlan(id, jahr);
  const anlegen = useIstZahlungAnlegen();
  const [w, setW] = useState({ datum: heute(), betrag: "", zinsen: "", tilgung: "" });

  return (
    <section aria-label="Gezahlte Raten" className="flex flex-col gap-2">
      <h3 className="m-0 text-[13px] font-semibold">Gezahlte Raten (Ist) und Plan</h3>
      <p className="m-0 text-[13px] text-muted">
        Ist-Raten entstehen aus Bankumsätzen (Zuordnung „Darlehensrate“) oder werden hier erfasst. Für die Steuer zählen weiterhin die als Ausgabe übernommenen Zinsen.
      </p>
      <Auswahl aria-label="Jahr der gezahlten Raten" value={jahr} onChange={(e) => setJahr(Number(e.target.value))} className="h-9 w-24">
        {[0, 1, 2, 3, 4, 5].map((n) => <option key={n} value={aktuell - n}>{aktuell - n}</option>)}
      </Auswahl>
      {vergleich.data ? <Vergleich v={vergleich.data} /> : vergleich.isPending ? <Laden /> : null}
      {vergleich.data?.hinweise.map((h) => <Hinweis key={h} art="warnung">{h}</Hinweis>)}
      {ist.data?.length ? (
        <ul className="m-0 flex list-none flex-col gap-1 p-0" aria-label="Ist-Zahlungen">
          {ist.data.map((z) => <Zahlung key={z.id} z={z} />)}
        </ul>
      ) : <p className="m-0 text-[13px] text-muted">Keine gezahlten Raten in {jahr}.</p>}
      <form className="flex flex-wrap items-end gap-2" aria-label="Gezahlte Rate erfassen" onSubmit={async (e) => {
        e.preventDefault();
        const betrag = parseBetrag(w.betrag);
        if (!betrag) return;
        const r = await anlegen.mutateAsync({ id, body: { datum: w.datum, betrag, zinsen: w.zinsen ? parseBetrag(w.zinsen) : null, tilgung: w.tilgung ? parseBetrag(w.tilgung) : null } }).catch(() => undefined);
        if (r) setW({ ...w, betrag: "", zinsen: "", tilgung: "" });
      }}>
        <Feld label="Datum"><Eingabe type="date" value={w.datum} onChange={(e) => setW({ ...w, datum: e.target.value })} /></Feld>
        <Feld label="Gezahlt (€)"><BetragEingabe value={w.betrag} onChange={(e) => setW({ ...w, betrag: e.target.value })} className="w-28" /></Feld>
        <Feld label="Zinsen (€)" hinweis="optional"><BetragEingabe value={w.zinsen} onChange={(e) => setW({ ...w, zinsen: e.target.value })} className="w-28" /></Feld>
        <Feld label="Tilgung (€)" hinweis="optional"><BetragEingabe value={w.tilgung} onChange={(e) => setW({ ...w, tilgung: e.target.value })} className="w-28" /></Feld>
        <Button type="submit" disabled={!parseBetrag(w.betrag) || anlegen.isPending}>Rate erfassen</Button>
      </form>
      {anlegen.isError ? <Hinweis art="fehler">{anlegen.error.message}</Hinweis> : null}
    </section>
  );
}

function Vergleich({ v }: { v: DarlehensIstPlan }) {
  type M = DarlehensIstPlan["monate"][number];
  const spalten: Spalte<M>[] = [
    { kopf: "Monat", breite: "minmax(60px, 0.6fr)", zelle: (m) => MONATE[Number(m.monat.slice(5, 7)) - 1] },
    { kopf: "Plan", breite: "minmax(90px, 1fr)", rechts: true, zelle: (m) => (m.plan_rate === null || m.plan_rate === undefined ? "–" : <Betrag wert={m.plan_rate} />) },
    { kopf: "Gezahlt", breite: "minmax(90px, 1fr)", rechts: true, zelle: (m) => (m.anzahl ? <Betrag wert={m.ist} /> : <span className="text-faint">–</span>) },
    { kopf: "Differenz", breite: "minmax(90px, 1fr)", rechts: true, zelle: (m) => (m.anzahl && m.differenz ? <Betrag wert={m.differenz} className="text-warn" /> : <span className="text-faint">–</span>) },
  ];
  return (
    <div className="flex flex-col gap-1">
      <Tabelle spalten={spalten} zeilen={v.monate} schluessel={(m) => m.monat} mindestbreite={360} />
      <span className="text-[12.5px] text-muted">Jahr: Plan {betragAlsText(v.summe_plan)} €, gezahlt {betragAlsText(v.summe_ist)} €{v.ist_zinsen ? `, davon Zinsen (erfasst) ${betragAlsText(v.ist_zinsen)} €` : ""}{v.uebernommene_zinsen ? ` · als Ausgabe übernommene Zinsen ${betragAlsText(v.uebernommene_zinsen)} €` : ""}</span>
    </div>
  );
}

function Zahlung({ z }: { z: DarlehensZahlung }) {
  const aufteilen = useIstZahlungAufteilen();
  const loeschen = useIstZahlungLoeschen();
  const [offen, setOffen] = useState(false);
  const [monatOffen, setMonatOffen] = useState(false);
  const [ratenmonat, setRatenmonat] = useState(z.ratenmonat ? z.ratenmonat.slice(0, 7) : "");
  const [hinweis, setHinweis] = useState<string | null>(null);
  const [zinsen, setZinsen] = useState(z.zinsen !== null && z.zinsen !== undefined ? betragAlsText(z.zinsen) : "");
  const [tilgung, setTilgung] = useState(z.tilgung !== null && z.tilgung !== undefined ? betragAlsText(z.tilgung) : "");
  const planPasst = z.plan_rate !== null && z.plan_rate !== undefined && Math.abs(z.plan_rate - z.betrag) < 0.005;
  return (
    <li className="flex flex-col gap-1 border-t border-line-soft py-1.5 text-sm">
      <span className="flex flex-wrap items-center justify-between gap-2">
        <span><Datum iso={z.datum} /> · {z.quelle === "bank" ? "aus Bankumsatz" : "von Hand"} · <Betrag wert={z.betrag} waehrung />{z.ratenmonat ? <> · Ratenmonat {monatText(z.ratenmonat)}</> : null}</span>
        <span className="text-[12.5px] text-muted">
          {z.zinsen !== null && z.zinsen !== undefined ? <>Zins {betragAlsText(z.zinsen)} € · Tilgung {betragAlsText(z.tilgung)} €{z.aufteilung === "plan" ? " (aus dem Plan übernommen)" : ""}</> : "ohne Aufteilung"}
        </span>
      </span>
      <span className="flex flex-wrap gap-2">
        {planPasst && z.aufteilung !== "plan" ? (
          <Button groesse="klein" disabled={aufteilen.isPending} onClick={() => aufteilen.mutate({ id: z.id, body: { aus_plan: true } })}>
            Aufteilung aus Plan übernehmen ({betragAlsText(z.plan_zinsen)} / {betragAlsText(z.plan_tilgung)} €)
          </Button>
        ) : null}
        <Button groesse="klein" variante="leise" onClick={() => setOffen(!offen)}>Zins/Tilgung eintragen</Button>
        <Button groesse="klein" variante="leise" onClick={() => { setHinweis(null); setRatenmonat(z.ratenmonat ? z.ratenmonat.slice(0, 7) : ""); setMonatOffen(!monatOffen); }}>Ratenmonat ändern</Button>
        {z.quelle === "manuell" ? <Button groesse="klein" variante="leise" disabled={loeschen.isPending} onClick={() => loeschen.mutate(z.id)}>Löschen</Button> : null}
      </span>
      {z.aufteilung_veraltet ? (
        <Hinweis art="warnung">
          <span className="flex flex-wrap items-center gap-2">
            <span>
              {z.plan_zinsen === null || z.plan_zinsen === undefined
                ? "Im Plan gibt es für diesen Monat keine Rate mehr. Bitte die übernommene Aufteilung prüfen."
                : <>Der Plan hat sich seit der Übernahme geändert. Er ergibt jetzt Zins {betragAlsText(z.plan_zinsen)} € · Tilgung {betragAlsText(z.plan_tilgung)} €.{planPasst ? "" : " Die gezahlte Rate weicht vom Plan ab; die Aufteilung bitte selbst eintragen."}</>}
            </span>
            {planPasst ? (
              <Button groesse="klein" disabled={aufteilen.isPending} onClick={() => aufteilen.mutate({ id: z.id, body: { aus_plan: true } })}>Neu aus Plan übernehmen</Button>
            ) : null}
          </span>
        </Hinweis>
      ) : null}
      {offen ? (
        <span className="flex flex-wrap items-end gap-2">
          <Feld label="Zinsen (€)"><BetragEingabe value={zinsen} onChange={(e) => setZinsen(e.target.value)} className="w-28" /></Feld>
          <Feld label="Tilgung (€)"><BetragEingabe value={tilgung} onChange={(e) => setTilgung(e.target.value)} className="w-28" /></Feld>
          <Button groesse="klein" disabled={aufteilen.isPending} onClick={() => aufteilen.mutate({ id: z.id, body: { zinsen: zinsen ? parseBetrag(zinsen) : null, tilgung: tilgung ? parseBetrag(tilgung) : null } }, { onSuccess: () => setOffen(false) })}>Speichern</Button>
        </span>
      ) : null}
      {monatOffen ? (
        <span className="flex flex-wrap items-end gap-2">
          <Feld label="Ratenmonat" hinweis="Monat, zu dem die Rate gehört, z. B. Dezember für eine im Januar abgebuchte Dezemberrate"><Eingabe type="month" value={ratenmonat} onChange={(e) => setRatenmonat(e.target.value)} /></Feld>
          <Button groesse="klein" disabled={aufteilen.isPending || !ratenmonat} onClick={() => aufteilen.mutate(
            { id: z.id, body: { ratenmonat: monatAlsDatum(ratenmonat) } },
            { onSuccess: (r) => { setMonatOffen(false); setHinweis(r.hinweis ?? null); } })}>Ratenmonat speichern</Button>
        </span>
      ) : null}
      {hinweis ? <Hinweis art="warnung">{hinweis}</Hinweis> : null}
      {aufteilen.isError ? <Hinweis art="fehler">{aufteilen.error.message}</Hinweis> : null}
      {loeschen.isError ? <Hinweis art="fehler">{loeschen.error.message}</Hinweis> : null}
    </li>
  );
}
