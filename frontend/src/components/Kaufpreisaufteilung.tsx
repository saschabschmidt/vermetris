// Kaufpreisaufteilung eines Erwerbs: Gebäudeanteil je Einheit, von Hand oder aus der Arbeitshilfe des BMF.
import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import { Auswahl, BetragEingabe, Button, Datum, Dialog, Eingabe, Feld, FehlerAnzeige, Hinweis, Laden, Panel, Tabelle } from "../design";
import type { Spalte } from "../design";
import {
  useArbeitshilfeAusfuellen, useArbeitshilfeBerechnung, useArbeitshilfeErgebnis, useArbeitshilfeVorschlag, useAufteilung, useAufteilungUebernehmen,
} from "../api/kaufpreisaufteilung";
import type { Aufteilung, AufteilungEingaben, Methode } from "../api/kaufpreisaufteilung";
import { parseBetrag } from "../lib/zahlen";

const METHODEN: [Methode & string, string][] = [["kaufvertrag", "Kaufvertrag"], ["arbeitshilfe", "Arbeitshilfe des BMF"], ["frei", "eigene Festlegung"]];
const methodeText = (m: string | null | undefined) => METHODEN.find(([k]) => k === m)?.[1] ?? "–";
const prozent = (n: number | null | undefined) => (n == null ? "–" : `${n.toLocaleString("de-DE", { maximumFractionDigits: 2 })} %`);
const text = (n: number | null | undefined) => (n == null ? "" : String(n).replace(".", ","));
const link = "text-ink underline decoration-line underline-offset-2 hover:decoration-ink";
const istStellplatz = (typ: string) => ["stellplatz", "garage", "tiefgarage", "carport"].includes(typ.trim().toLowerCase());

type Einheit = Aufteilung["einheiten"][number];

export function Kaufpreisaufteilung({ erwerbId }: { erwerbId: number }) {
  const aufteilung = useAufteilung(erwerbId);
  const [dialog, setDialog] = useState<"anteil" | "arbeitshilfe" | null>(null);
  const a = aufteilung.data;
  const spalten: Spalte<Einheit>[] = [
    { kopf: "Einheit", breite: "minmax(140px, 1.4fr)", zelle: (x) => x.name },
    { kopf: "Objekt", breite: "minmax(140px, 1.4fr)", zelle: (x) => x.objekt },
    { kopf: "Gebäudeanteil", breite: "minmax(110px, 0.8fr)", rechts: true, zelle: (x) => <span className="font-mono tabular-nums">{prozent(x.gebaeudeanteil)}</span> },
    { kopf: "Grundlage", breite: "minmax(170px, 1.2fr)", zelle: (x) => <>{methodeText(x.methode)}{x.eigener ? <span className="block text-[12.5px] text-muted">nur für diese Einheit</span> : null}</> },
  ];
  return (
    <Panel titel="Kaufpreisaufteilung" aktionen={a?.einheiten.length ? (
      <span className="flex flex-wrap gap-2">
        <Button groesse="klein" onClick={() => setDialog("anteil")}>Gebäudeanteil eintragen</Button>
        <Button groesse="klein" onClick={() => setDialog("arbeitshilfe")}>Arbeitshilfe ausfüllen</Button>
      </span>
    ) : null}>
      {aufteilung.isPending ? <Laden /> : aufteilung.isError ? <FehlerAnzeige fehler={aufteilung.error} erneut={() => aufteilung.refetch()} /> : a ? (
        <>
          {a.einheiten.length ? <Tabelle spalten={spalten} zeilen={a.einheiten} schluessel={(x) => x.einheit_id} mindestbreite={560} />
            : <p className="m-0 px-4 pb-4 text-sm text-muted">Diesem Erwerb ist noch keine Einheit zugeordnet.</p>}
          <div className="flex flex-col gap-2 px-4 py-3 text-sm">
            {a.einheiten.length > 1 && a.gebaeudeanteil !== null ? <p className="m-0">Gebäudeanteil des ganzen Erwerbs: <strong>{prozent(a.gebaeudeanteil)}</strong></p> : null}
            {a.fehlt ? <Hinweis art="warnung">{a.fehlt}</Hinweis> : null}
            <Hinweis titel="Kaufvertrag geht vor">{a.rechtshinweis}</Hinweis>
          </div>
          {dialog === "anteil" ? <AnteilDialog erwerbId={erwerbId} a={a} schliessen={() => setDialog(null)} /> : null}
          {dialog === "arbeitshilfe" ? <ArbeitshilfeDialog erwerbId={erwerbId} a={a} schliessen={() => setDialog(null)} /> : null}
        </>
      ) : null}
    </Panel>
  );
}

function EinheitenWahl({ einheiten, auswahl, setAuswahl }: { einheiten: Einheit[]; auswahl: number[]; setAuswahl: (ids: number[]) => void }) {
  if (einheiten.length < 2) return null;
  return (
    <fieldset className="m-0 flex flex-col gap-1 rounded-lg border border-line-soft p-3">
      <legend className="px-1 text-[12.5px] text-muted">Gilt für</legend>
      {einheiten.map((x) => (
        <label key={x.einheit_id} className="flex items-center gap-2">
          <input type="checkbox" checked={auswahl.includes(x.einheit_id)}
            onChange={(e) => setAuswahl(e.target.checked ? [...auswahl, x.einheit_id].sort((p, q) => p - q) : auswahl.filter((i) => i !== x.einheit_id))} />
          <span>{x.name} <span className="text-muted">· {x.objekt}</span></span>
        </label>
      ))}
    </fieldset>
  );
}

function AnteilDialog({ erwerbId, a, schliessen }: { erwerbId: number; a: Aufteilung; schliessen: () => void }) {
  const uebernehmen = useAufteilungUebernehmen(erwerbId);
  const [auswahl, setAuswahl] = useState(a.einheiten.map((x) => x.einheit_id));
  const [anteil, setAnteil] = useState("");
  const [methode, setMethode] = useState<Methode & string>("kaufvertrag");
  const wert = parseBetrag(anteil);
  const gueltig = wert !== null && wert >= 0 && wert <= 100;
  const teil = auswahl.length < a.einheiten.length;
  const eigene = a.einheiten.some((x) => x.eigener && auswahl.includes(x.einheit_id));
  const speichern = (gebaeudeanteil: number | null) => uebernehmen.mutate({ einheit_ids: auswahl, gebaeudeanteil, methode }, { onSuccess: schliessen });
  return (
    <Dialog offen titel="Gebäudeanteil eintragen" beiSchliessen={schliessen}>
      <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); if (gueltig && auswahl.length) speichern(wert); }}>
        <EinheitenWahl einheiten={a.einheiten} auswahl={auswahl} setAuswahl={setAuswahl} />
        <div className="grid grid-cols-2 gap-3">
          <Feld label="Gebäudeanteil (%)" fehler={anteil && !gueltig ? "0 bis 100" : undefined}><BetragEingabe value={anteil} onChange={(e) => setAnteil(e.target.value)} placeholder="z. B. 75,00" /></Feld>
          <Feld label="Grundlage">
            <Auswahl value={methode} onChange={(e) => setMethode(e.target.value as Methode & string)}>{METHODEN.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</Auswahl>
          </Feld>
        </div>
        {a.einheiten.length > 1 ? (
          <p className="m-0 text-[13px] text-muted">
            {teil ? "Der Wert gilt nur für die gewählten Einheiten, zum Beispiel für einen Stellplatz mit eigenem Preis im Kaufvertrag. Für die Gewichtung braucht jede Einheit ihren Kaufpreisanteil."
              : "Der Wert gilt für den ganzen Erwerb und ersetzt abweichende Werte einzelner Einheiten."}
          </p>
        ) : null}
        {uebernehmen.isError ? <Hinweis art="fehler">{uebernehmen.error.message}</Hinweis> : null}
        <div className="flex flex-wrap justify-end gap-2">
          {teil && eigene ? <Button variante="leise" disabled={uebernehmen.isPending} onClick={() => speichern(null)}>Eigenen Wert entfernen</Button> : null}
          <Button variante="leise" onClick={schliessen}>Abbrechen</Button>
          <Button type="submit" variante="primaer" disabled={!gueltig || !auswahl.length || uebernehmen.isPending}>Speichern</Button>
        </div>
      </form>
    </Dialog>
  );
}

function ArbeitshilfeDialog({ erwerbId, a, schliessen }: { erwerbId: number; a: Aufteilung; schliessen: () => void }) {
  // Mehrere Wohnungen werden einzeln berechnet; Stellplätze gehören zur Wohnung, solange es nur eine gibt.
  const [auswahl, setAuswahl] = useState(() => {
    const wohnungen = a.einheiten.filter((x) => !istStellplatz(x.typ));
    return (wohnungen.length > 1 ? wohnungen.slice(0, 1) : a.einheiten).map((x) => x.einheit_id).sort((p, q) => p - q);
  });
  const vorschlag = useArbeitshilfeVorschlag(erwerbId, auswahl);
  return (
    <Dialog offen breit titel="Arbeitshilfe zur Kaufpreisaufteilung" beiSchliessen={schliessen}>
      <div className="flex flex-col gap-4">
        <p className="m-0 text-muted">Vermetris trägt die Angaben in die Excel-Datei des Bundesfinanzministeriums ein. Gerechnet wird in der Datei selbst, das Ergebnis liest Vermetris danach wieder ein.</p>
        <EinheitenWahl einheiten={a.einheiten} auswahl={auswahl} setAuswahl={setAuswahl} />
        {!auswahl.length ? <p className="m-0 text-muted">Bitte mindestens eine Einheit wählen.</p>
          : vorschlag.isError ? <FehlerAnzeige fehler={vorschlag.error} erneut={() => vorschlag.refetch()} />
            : vorschlag.data ? <Ablauf key={auswahl.join("-")} erwerbId={erwerbId} a={a} start={vorschlag.data.eingaben} gespeichert={vorschlag.data.gespeichert} hinweise={vorschlag.data.hinweise} schliessen={schliessen} /> : <Laden />}
      </div>
    </Dialog>
  );
}

type FlurstueckText = { schluessel: number; bezeichnung: string; flaeche: string; bodenrichtwert: string; mea_zaehler: string; mea_nenner: string };
type Formular = {
  lage: string; grundstuecksart: string; vertragsdatum: string; kaufpreis: string; baujahr: string; wohnflaeche: string; garagen: string; tiefgaragen: string;
  miete_monat: string; anzahl_einheiten: string; flurstuecke: FlurstueckText[];
};

const genau = (t: string) => parseBetrag(t, { aufCentRunden: false });
const ganz = (t: string) => { const n = genau(t); return n !== null && Number.isInteger(n) ? n : null; };

function alsFormular(e: AufteilungEingaben): Formular {
  return {
    lage: e.lage ?? "", grundstuecksart: e.grundstuecksart ?? "", vertragsdatum: e.vertragsdatum ?? "", kaufpreis: text(e.kaufpreis), baujahr: text(e.baujahr),
    wohnflaeche: text(e.wohnflaeche), garagen: text(e.garagen || null), tiefgaragen: text(e.tiefgaragen || null), miete_monat: text(e.miete_monat), anzahl_einheiten: text(e.anzahl_einheiten),
    flurstuecke: (e.flurstuecke ?? []).map((f, i) => ({
      schluessel: i, bezeichnung: f.bezeichnung ?? "", flaeche: text(f.flaeche), bodenrichtwert: text(f.bodenrichtwert), mea_zaehler: text(f.mea_zaehler), mea_nenner: text(f.mea_nenner),
    })),
  };
}

function alsEingaben(f: Formular, einheitIds: number[]): AufteilungEingaben {
  return {
    einheit_ids: einheitIds, lage: f.lage, grundstuecksart: f.grundstuecksart || null, vertragsdatum: f.vertragsdatum || null, kaufpreis: genau(f.kaufpreis), baujahr: ganz(f.baujahr),
    wohnflaeche: genau(f.wohnflaeche), garagen: ganz(f.garagen) ?? 0, tiefgaragen: ganz(f.tiefgaragen) ?? 0, miete_monat: genau(f.miete_monat), anzahl_einheiten: ganz(f.anzahl_einheiten) || null,
    flurstuecke: f.flurstuecke.map((x) => ({
      bezeichnung: x.bezeichnung, flaeche: genau(x.flaeche), bodenrichtwert: genau(x.bodenrichtwert), mea_zaehler: genau(x.mea_zaehler), mea_nenner: genau(x.mea_nenner) || null,
    })),
  };
}

/** Wert erst nach einer kurzen Tipppause weitergeben, damit nicht jede Taste eine Anfrage auslöst. */
function useTipppause<T>(wert: T): T {
  const [ruhig, setRuhig] = useState(wert);
  useEffect(() => {
    const uhr = window.setTimeout(() => setRuhig(wert), 300);
    return () => window.clearTimeout(uhr);
  }, [wert]);
  return ruhig;
}

function Schritt({ nummer, titel, children }: { nummer: number; titel: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-3 border-t border-line-soft pt-3" aria-label={titel}>
      <h3 className="m-0 text-[13.5px] font-semibold">{nummer}. {titel}</h3>
      {children}
    </section>
  );
}

function DateiKnopf({ text: beschriftung, name, gesperrt, beiWahl }: { text: string; name: string; gesperrt: boolean; beiWahl: (datei: File) => void }) {
  return (
    <label className={`inline-flex h-9 w-fit items-center rounded-lg border border-line px-3 text-sm focus-within:ring-2 focus-within:ring-accent ${gesperrt ? "opacity-50" : "cursor-pointer hover:bg-raised"}`}>
      {beschriftung}
      <input type="file" accept=".xlsx" className="sr-only" aria-label={name} disabled={gesperrt} onChange={(e) => {
        const datei = e.target.files?.[0];
        if (datei) beiWahl(datei);
        e.target.value = "";
      }} />
    </label>
  );
}

function Ablauf({ erwerbId, a, start, gespeichert, hinweise, schliessen }: {
  erwerbId: number; a: Aufteilung; start: AufteilungEingaben; gespeichert: boolean; hinweise: string[]; schliessen: () => void;
}) {
  const [f, setF] = useState(() => alsFormular(start));
  const eingaben = alsEingaben(f, start.einheit_ids);
  const ruhig = useTipppause(f);
  const berechnung = useArbeitshilfeBerechnung(erwerbId, alsEingaben(ruhig, start.einheit_ids));
  const ausfuellen = useArbeitshilfeAusfuellen(erwerbId);
  const ergebnis = useArbeitshilfeErgebnis(erwerbId);
  const uebernehmen = useAufteilungUebernehmen(erwerbId);
  const aktuell = ruhig === f && !berechnung.isFetching && !berechnung.isError;
  const b = berechnung.data;
  const bereit = aktuell && b !== undefined && b.fehlend.length === 0;
  const aendern = (neu: Partial<Formular>) => { setF({ ...f, ...neu }); ausfuellen.reset(); ergebnis.reset(); };
  const feld = (k: Exclude<keyof Formular, "flurstuecke">) => ({ value: f[k], onChange: (e: { target: { value: string } }) => aendern({ [k]: e.target.value }) });
  const eigentum = f.grundstuecksart.toLowerCase().includes("eigentum");
  const setzeFlurstueck = (i: number, neu: Partial<FlurstueckText>) => aendern({ flurstuecke: f.flurstuecke.map((x, j) => (j === i ? { ...x, ...neu } : x)) });
  const neuesFlurstueck = () => aendern({
    flurstuecke: [...f.flurstuecke, { schluessel: Math.max(-1, ...f.flurstuecke.map((x) => x.schluessel)) + 1, bezeichnung: "", flaeche: "", bodenrichtwert: "", mea_zaehler: "", mea_nenner: "" }],
  });
  return (
    <>
      <Schritt nummer={1} titel="Angaben prüfen">
        {gespeichert ? <p className="m-0 text-[13px] text-muted">Die Angaben stammen von der letzten ausgefüllten Datei.</p> : null}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Feld label="Lage des Grundstücks"><Eingabe {...feld("lage")} maxLength={200} /></Feld>
          <Feld label="Grundstücksart">
            <Auswahl {...feld("grundstuecksart")} className="w-full">
              <option value="">bitte wählen</option>
              {a.grundstuecksarten.map((g) => <option key={g} value={g}>{g}</option>)}
            </Auswahl>
          </Feld>
          <Feld label="Datum des Kaufvertrags"><Eingabe type="date" {...feld("vertragsdatum")} /></Feld>
          <Feld label="Kaufpreis mit Nebenkosten (€)"><BetragEingabe {...feld("kaufpreis")} /></Feld>
          <Feld label="Baujahr"><Eingabe inputMode="numeric" {...feld("baujahr")} /></Feld>
          <Feld label="Wohn- oder Nutzfläche (m²)"><BetragEingabe {...feld("wohnflaeche")} /></Feld>
          <Feld label="Garagenstellplätze" hinweis="nur rundum geschlossene, keine Carports"><Eingabe inputMode="numeric" {...feld("garagen")} /></Feld>
          <Feld label="Tiefgaragenstellplätze"><Eingabe inputMode="numeric" {...feld("tiefgaragen")} /></Feld>
          <Feld label="Nettokaltmiete je Monat (€)" hinweis="mit Stellplätzen; leer, wenn unbekannt"><BetragEingabe {...feld("miete_monat")} /></Feld>
          {eigentum ? null : <Feld label="Anzahl der Einheiten" hinweis="bei Mietshäusern"><Eingabe inputMode="numeric" {...feld("anzahl_einheiten")} /></Feld>}
        </div>
        {hinweise.map((h) => <p key={h} className="m-0 text-[13px] text-muted">{h}</p>)}

        {f.flurstuecke.map((x, i) => (
          <fieldset key={x.schluessel} className="m-0 grid grid-cols-1 gap-3 rounded-lg border border-line-soft p-3 sm:grid-cols-[1.4fr_1fr_1fr_1.3fr]">
            <legend className="px-1 text-[12.5px] text-muted">{i === 0 ? "Flurstück 1 (Gebäude mit der Wohnung)" : `Flurstück ${i + 1}`}</legend>
            <Feld label="Bezeichnung"><Eingabe value={x.bezeichnung} maxLength={200} onChange={(e) => setzeFlurstueck(i, { bezeichnung: e.target.value })} /></Feld>
            <Feld label="Ganze Fläche (m²)"><BetragEingabe value={x.flaeche} onChange={(e) => setzeFlurstueck(i, { flaeche: e.target.value })} /></Feld>
            <Feld label="Bodenrichtwert (€/m²)"><BetragEingabe value={x.bodenrichtwert} onChange={(e) => setzeFlurstueck(i, { bodenrichtwert: e.target.value })} /></Feld>
            <Feld label="Miteigentumsanteil" hinweis={eigentum ? undefined : "leer = ganzes Flurstück"}>
              <span className="flex items-center gap-1.5">
                <BetragEingabe aria-label={`Flurstück ${i + 1}: Miteigentumsanteil Zähler`} value={x.mea_zaehler} onChange={(e) => setzeFlurstueck(i, { mea_zaehler: e.target.value })} className="w-full min-w-0" /> /
                <BetragEingabe aria-label={`Flurstück ${i + 1}: Miteigentumsanteil Nenner`} value={x.mea_nenner} onChange={(e) => setzeFlurstueck(i, { mea_nenner: e.target.value })} className="w-full min-w-0" />
              </span>
            </Feld>
            {i > 0 ? <Button groesse="klein" variante="leise" className="w-fit" onClick={() => aendern({ flurstuecke: f.flurstuecke.filter((_, j) => j !== i) })}>Flurstück {i + 1} entfernen</Button> : null}
          </fieldset>
        ))}
        <Button groesse="klein" variante="leise" className="w-fit" onClick={neuesFlurstueck} disabled={f.flurstuecke.length >= 20}>Weiteres Flurstück</Button>
        <p className="m-0 text-[13px] text-muted">Den Bodenrichtwert zum Datum des Kaufvertrags nennt das Portal BORIS des Bundeslands, Fläche und Miteigentumsanteil stehen im Grundbuch.</p>

        {berechnung.isError ? <Hinweis art="fehler">{berechnung.error.message}</Hinweis> : null}
        {b?.fehlend.length ? <Hinweis art="warnung" titel="Es fehlen noch Angaben">{b.fehlend.join(", ")}</Hinweis> : null}
        {b?.rechenweg.length ? (
          <div className="rounded-lg border border-line-soft p-3 text-[13px]">
            <p className="m-0 mb-1 font-semibold">Umrechnung der Flurstücke</p>
            <ul className="m-0 list-none p-0" aria-label="Umrechnung der Flurstücke">{b.rechenweg.map((z) => <li key={z}>{z}</li>)}</ul>
          </div>
        ) : null}
        {b?.hinweise.map((h) => <Hinweis key={h}>{h}</Hinweis>)}
        {b?.zellen.length ? (
          <details className="text-[13px]">
            <summary className="cursor-pointer text-muted">Werte zum Übertragen von Hand</summary>
            <dl className="m-0 mt-2 grid grid-cols-[3rem_1fr_auto] gap-x-3 gap-y-1 [&_dd]:m-0">
              {b.zellen.map((z) => <div key={z.zelle} className="contents"><dt className="font-mono text-muted">{z.zelle}</dt><dd>{z.bezeichnung}</dd><dd className="text-right">{z.wert}</dd></div>)}
            </dl>
          </details>
        ) : null}
      </Schritt>

      <Schritt nummer={2} titel="Datei ausfüllen lassen">
        <p className="m-0">
          Vermetris ruft die Datei beim Bundesfinanzministerium ab und trägt die Angaben ein. Übermittelt wird dabei nichts davon. Freigegeben {a.fassungen.length === 1 ? "ist die Fassung" : "sind die Fassungen"}{" "}
          {a.fassungen.map((x, i) => <span key={x.name}>{i ? ", " : ""}{x.name} (gültig bis <Datum iso={x.gueltig_bis} />)</span>)}.
        </p>
        <Button variante="primaer" className="w-fit" disabled={!bereit || ausfuellen.isPending} onClick={() => ausfuellen.mutate({ datei: null, eingaben })}>
          {ausfuellen.isPending ? "Wird ausgefüllt …" : "Abrufen und ausfüllen"}
        </Button>
        <p className="m-0 text-[13px] text-muted">
          Das Ministerium lehnt automatische Abrufe zeitweise ab. Dann bitte die Datei selbst <a href={a.arbeitshilfe_url} target="_blank" rel="noreferrer" className={link}>beim Bundesfinanzministerium herunterladen</a> und unverändert hochladen.
        </p>
        <DateiKnopf text="Original auswählen" name="Original der Arbeitshilfe (Excel)" gesperrt={!bereit || ausfuellen.isPending} beiWahl={(datei) => ausfuellen.mutate({ datei, eingaben })} />
        <p className="m-0 text-[12.5px] text-muted">
          Arbeitshilfe: Bundesministerium der Finanzen, <a href="https://creativecommons.org/licenses/by-nd/4.0/deed.de" target="_blank" rel="noreferrer" className={link}>CC BY-ND 4.0</a>.
          Die ausgefüllte Datei ist für den eigenen Gebrauch bestimmt und darf nicht veröffentlicht werden.
        </p>
        {ausfuellen.isError ? <Hinweis art="fehler">{ausfuellen.error.message}</Hinweis> : null}
        {ausfuellen.isSuccess ? <Hinweis art="erfolg">Die ausgefüllte Datei {ausfuellen.data} ist heruntergeladen.</Hinweis> : null}
      </Schritt>

      <Schritt nummer={3} titel="Ergebnis übernehmen">
        <p className="m-0">Die ausgefüllte Datei in LibreOffice, Excel oder einer anderen Tabellenkalkulation öffnen und die Angaben prüfen. In der geschützten Ansicht von Excel zuerst die Bearbeitung aktivieren. Modernisierungen und Werte des Gutachterausschusses lassen sich dort ergänzen. Danach im Format .xlsx speichern und hier hochladen.</p>
        <DateiKnopf text={ergebnis.isPending ? "Wird gelesen …" : "Gespeicherte Datei auswählen"} name="Gespeicherte Arbeitshilfe" gesperrt={ergebnis.isPending} beiWahl={(datei) => ergebnis.mutate({ datei, eingaben })} />
        {ergebnis.isError ? <Hinweis art="fehler">{ergebnis.error.message}</Hinweis> : null}
        {ergebnis.data ? (
          <>
            <p className="m-0">Gebäudeanteil laut Arbeitshilfe: <strong>{prozent(ergebnis.data.gebaeudeanteil)}</strong> <span className="text-muted">({ergebnis.data.verfahren}{ergebnis.data.fassung ? `, Fassung ${ergebnis.data.fassung}` : ""})</span></p>
            {ergebnis.data.abweichungen.length ? <Hinweis art="warnung" titel="Die Datei weicht von den Angaben oben ab">{ergebnis.data.abweichungen.join("; ")}</Hinweis> : null}
            {uebernehmen.isError ? <Hinweis art="fehler">{uebernehmen.error.message}</Hinweis> : null}
            <Button variante="primaer" className="w-fit" disabled={uebernehmen.isPending}
              onClick={() => uebernehmen.mutate({ einheit_ids: start.einheit_ids, gebaeudeanteil: ergebnis.data.gebaeudeanteil, methode: "arbeitshilfe" }, { onSuccess: schliessen })}>
              Gebäudeanteil übernehmen
            </Button>
          </>
        ) : null}
      </Schritt>
    </>
  );
}
