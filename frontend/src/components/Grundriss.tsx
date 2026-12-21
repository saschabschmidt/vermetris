import { useState } from "react";
import { Link } from "react-router-dom";
import type { ChangeEvent } from "react";
import {
  grundrissPrompt, grundrissSchema, useFlaechenabgleich, useGrundriss, useGrundrissAendern, useGrundrissAnlegen, useGrundrisse,
  mengenCsvUrl, useGrundrissLoeschen, useGrundrissPruefen, zeichnungUrl,
} from "../api/grundrisse";
import type { Aussenfaktor, Grundriss, GrundrissKurz, Pruefbericht, RaumFlaeche, RaumMengen } from "../api/grundrisse";
import type { Einheit } from "../api/stammdaten";
import { Auswahl, Button, Datum, Dialog, Eingabe, FehlerAnzeige, Feld, formatDatum, formatZeitpunkt, Hinweis, Laden, Leer, Panel, Tabelle } from "../design";
import type { Spalte } from "../design";
import { meter, NUTZUNG, qm, vonHandBearbeitbar } from "../lib/grundriss";
import { VonHandDialog } from "./GrundrissVonHand";
import { GrundrissEditor } from "./GrundrissEditor";
import { FassungsVergleich } from "./GrundrissVergleich";
import { heute } from "../lib/zahlen";

const textfeld = "w-full rounded border border-line bg-surface px-2 py-1 font-mono text-[12.5px] text-ink";
const faktorText = (wert: string | number) => Number(wert).toLocaleString("de-DE", { maximumFractionDigits: 2 });

export function AussenfaktorFeld({ wert, aendern, deaktiviert }: { wert: Aussenfaktor; aendern: (wert: Aussenfaktor) => void; deaktiviert?: boolean }) {
  return <Feld label="Balkon, Loggia, Terrasse" hinweis="WoFlV: in der Regel ein Viertel, höchstens die Hälfte">
    <Auswahl value={wert} disabled={deaktiviert} onChange={(e) => aendern(e.target.value as Aussenfaktor)}>
      <option value="0.25">zu einem Viertel</option>
      <option value="0.5">zur Hälfte</option>
    </Auswahl>
  </Feld>;
}

const spalten: Spalte<RaumFlaeche>[] = [
  { kopf: "Raum", breite: "minmax(140px, 2fr)", zelle: (r) => <span>{r.name} <span className="text-muted">· {NUTZUNG[r.nutzung] ?? r.nutzung}</span></span> },
  { kopf: "Grundfläche", breite: "minmax(90px, 1fr)", rechts: true, zelle: (r) => qm(r.grundflaeche) },
  { kopf: "Laut Plan", breite: "minmax(90px, 1fr)", rechts: true, zelle: (r) => qm(r.flaeche_laut_plan) },
  { kopf: "Unter 2 m", breite: "minmax(80px, 1fr)", rechts: true, zelle: (r) => Number(r.hoehenabzug) ? `− ${qm(r.hoehenabzug)}` : "" },
  { kopf: "Faktor", breite: "minmax(70px, 0.8fr)", rechts: true,
    zelle: (r) => <span title={r.faktor_grund ?? undefined}>{faktorText(r.faktor)}{r.faktor_grund ? " *" : ""}</span> },
  { kopf: "Wohnfläche", breite: "minmax(90px, 1fr)", rechts: true, zelle: (r) => r.nutzflaeche ? <span className="text-muted">Nutzfläche</span> : qm(r.angerechnet) },
];

export function Flaechen({ bericht, stammdaten }: { bericht: Pruefbericht; stammdaten?: number | null }) {
  const b = bericht.berechnung;
  if (!b) return null;
  const mehrereGeschosse = new Set(b.raeume.map((r) => r.geschoss_id)).size > 1;
  return <div className="flex flex-col gap-3">
    <Tabelle spalten={mehrereGeschosse ? [{ kopf: "Geschoss", breite: "minmax(90px, 1fr)", zelle: (r) => r.geschoss }, ...spalten] : spalten}
      zeilen={b.raeume} schluessel={(r) => `${r.geschoss_id}/${r.id}`} mindestbreite={640} />
    <dl aria-label="Flächen" className="m-0 grid grid-cols-[repeat(auto-fit,minmax(150px,1fr))] gap-3 text-sm [&_dd]:m-0 [&_dd]:font-semibold [&_dt]:text-muted">
      <div><dt>Wohnfläche nach WoFlV</dt><dd>{qm(b.wohnflaeche)}</dd></div>
      {Number(b.nutzflaeche) ? <div><dt>Nutzfläche (Zubehör)</dt><dd>{qm(b.nutzflaeche)}</dd></div> : null}
      {b.flaeche_laut_plan != null ? <div><dt>Laut Plan</dt><dd>{qm(b.flaeche_laut_plan)}</dd></div> : null}
      <div><dt>Fläche in den Stammdaten</dt><dd>{qm(stammdaten)}</dd></div>
      <div><dt>Zimmer aus den Räumen</dt><dd>{faktorText(b.zimmer)}</dd></div>
    </dl>
    {b.raeume.some((r) => r.faktor_grund) ? <p className="m-0 text-[12.5px] text-muted">
      * Abweichender Faktor laut Grundriss: {b.raeume.filter((r) => r.faktor_grund).map((r) => `${r.name}: ${r.faktor_grund}`).join("; ")}
    </p> : null}
  </div>;
}

export function Befunde({ bericht }: { bericht: Pruefbericht }) {
  const fehler = bericht.befunde.filter((b) => b.stufe === "fehler");
  const warnungen = bericht.befunde.filter((b) => b.stufe === "warnung");
  return <div className="flex flex-col gap-2">
    {fehler.length ? <Hinweis art="fehler" titel={`${fehler.length === 1 ? "Ein Fehler" : `${fehler.length} Fehler`}: so lässt sich der Grundriss nicht speichern`}>
      <ul className="m-0 list-disc pl-4">{fehler.map((b, i) => <li key={i}>{b.meldung}</li>)}</ul>
    </Hinweis> : null}
    {warnungen.length ? <Hinweis art="warnung" titel="Bitte prüfen">
      <ul className="m-0 list-disc pl-4">{warnungen.map((b, i) => <li key={i}>{b.meldung}</li>)}</ul>
    </Hinweis> : null}
    {bericht.unsicherheiten?.length ? <Hinweis titel="Angaben des Werkzeugs zu Unsicherheiten">
      <ul className="m-0 list-disc pl-4">{bericht.unsicherheiten.map((u, i) => <li key={i}>{u.element_id ? `${u.element_id}: ` : ""}{u.hinweis}</li>)}</ul>
    </Hinweis> : null}
  </div>;
}

function rueckmeldung(bericht: Pruefbericht): string {
  const punkte = bericht.befunde.map((b) => `- ${b.meldung}`).join("\n");
  return `Vermetris hat beim Prüfen des Grundrisses diese Punkte gemeldet:\n${punkte}\n\nKorrigiere diese Punkte und gib das vollständige JSON erneut aus.`;
}

export function GrundrissBereich({ einheit }: { einheit: Einheit }) {
  const fassungen = useGrundrisse(einheit.id);
  const [auswahl, setAuswahl] = useState<number | null>(null);
  const [importieren, setImportieren] = useState(false);
  const [vonHand, setVonHand] = useState(false);
  const id = auswahl !== null && fassungen.data?.some((f) => f.id === auswahl) ? auswahl : (fassungen.data?.[0]?.id ?? null);
  const fassung = useGrundriss(einheit.id, id);

  return <Panel titel="Digitaler Grundriss" aktionen={<>
    <Button groesse="klein" variante="leise" onClick={() => setVonHand(true)}>Von Hand erfassen</Button>
    <Button groesse="klein" onClick={() => setImportieren(true)}>Grundriss importieren</Button>
  </>}>
    <div className="flex flex-col gap-4 px-4 pb-4 text-sm">
      {fassungen.isPending ? <Laden /> : fassungen.isError ? <FehlerAnzeige fehler={fassungen.error} erneut={() => fassungen.refetch()} />
        : !fassungen.data.length ? <Leer titel="Noch kein digitaler Grundriss">
            Erfassen Sie die Räume von Hand mit den Maßen aus der Wohnflächenberechnung, oder lassen Sie den Plan von einem KI-Werkzeug Ihrer Wahl umwandeln und fügen Sie das Ergebnis hier ein. Vermetris prüft beides und berechnet die Wohnfläche je Raum.
          </Leer>
        : <>
          {fassungen.data.length > 1 ? <Feld label="Fassung">
            <Auswahl value={id ?? ""} onChange={(e) => setAuswahl(Number(e.target.value))}>
              {fassungen.data.map((f) => <option key={f.id} value={f.id}>ab {formatDatum(f.gueltig_ab)}{f.bezeichnung ? ` · ${f.bezeichnung}` : ""}</option>)}
            </Auswahl>
          </Feld> : null}
          {fassung.isPending ? <Laden /> : fassung.isError ? <FehlerAnzeige fehler={fassung.error} erneut={() => fassung.refetch()} />
            : <Fassung key={fassung.data.id} einheit={einheit} fassung={fassung.data} fassungen={fassungen.data} waehlen={setAuswahl} />}
        </>}
    </div>
    {vonHand ? <VonHandDialog einheit={einheit} schliessen={(neu) => { setVonHand(false); if (neu) setAuswahl(neu); }} /> : null}
    {importieren ? <ImportDialog einheit={einheit} schliessen={(neu) => { setImportieren(false); if (neu) setAuswahl(neu); }} /> : null}
  </Panel>;
}

function Fassung({ einheit, fassung: f, fassungen, waehlen }: { einheit: Einheit; fassung: Grundriss; fassungen: GrundrissKurz[]; waehlen?: (id: number) => void }) {
  const aendern = useGrundrissAendern(einheit.id);
  const loeschen = useGrundrissLoeschen(einheit.id);
  const [loeschenFragen, setLoeschenFragen] = useState(false);
  const [bearbeiten, setBearbeiten] = useState(false);
  const [editor, setEditor] = useState(false);
  return <div className="flex flex-col gap-3">
    <div className="flex flex-wrap items-end gap-x-6 gap-y-3">
      <dl className="m-0 flex flex-wrap gap-x-6 gap-y-2 [&_dd]:m-0 [&_dt]:text-muted">
        <div><dt>Gültig ab</dt><dd><Datum iso={f.gueltig_ab} /></dd></div>
        {f.bezeichnung ? <div><dt>Bezeichnung</dt><dd>{f.bezeichnung}</dd></div> : null}
        <div><dt>Status</dt><dd>{f.status === "geprueft" ? "Geprüft" : "Entwurf"}</dd></div>
      </dl>
      <AussenfaktorFeld wert={f.faktor_aussenflaechen} deaktiviert={aendern.isPending}
        aendern={(wert) => aendern.mutate({ id: f.id, body: { faktor_aussenflaechen: wert } })} />
      <span className="flex flex-wrap gap-2 pb-0.5">
        <Button groesse="klein" disabled={aendern.isPending}
          onClick={() => aendern.mutate({ id: f.id, body: { status: f.status === "geprueft" ? "entwurf" : "geprueft" } })}>
          {f.status === "geprueft" ? "Wieder als Entwurf" : "Als geprüft markieren"}
        </Button>
        {vonHandBearbeitbar(f) ? <Button groesse="klein" onClick={() => setBearbeiten(true)}>Räume bearbeiten</Button> : null}
        {f.gezeichnet ? <Button groesse="klein" onClick={() => setEditor(true)}>Grundriss bearbeiten</Button> : null}
        <Button groesse="klein" variante="leise" onClick={() => setLoeschenFragen(true)}>Fassung löschen</Button>
      </span>
    </div>
    {aendern.isError && <Hinweis art="fehler">{aendern.error.message}</Hinweis>}
    <Flaechenabgleich einheit={einheit} fassung={f} />
    {f.gezeichnet ? <div className="overflow-x-auto rounded-lg border border-line bg-white">
      <img src={zeichnungUrl(einheit.id, f)} alt={`Grundriss ${einheitBezeichnung(einheit)}, gültig ab ${formatDatum(f.gueltig_ab)}`}
        className="block h-auto max-h-[640px] max-w-full" />
    </div> : <p className="m-0 text-muted">Die Räume sind nur mit Maßen erfasst und haben keine Lage im Plan; deshalb gibt es keine Zeichnung.</p>}
    <Flaechen bericht={f.pruefbericht} stammdaten={einheit.flaeche} />
    <Befunde bericht={f.pruefbericht} />
    <FassungsVergleich einheitId={einheit.id} fassung={f} fassungen={fassungen} />
    <Mengen einheit={einheit} fassung={f} />
    <MassnahmenDerFassung fassung={f} />
    <p className="m-0 text-[12.5px] text-muted">Kein Aufmaß: Flächen nach WoFlV aus dem Plan berechnet. Die Fläche in den Stammdaten ändert sich nur, wenn Sie sie übernehmen.</p>
    {bearbeiten ? <VonHandDialog einheit={einheit} fassung={f} schliessen={() => setBearbeiten(false)} /> : null}
    {editor ? <GrundrissEditor einheit={einheit} fassung={f} schliessen={(neu) => { setEditor(false); if (neu && neu !== f.id) waehlen?.(neu); }} /> : null}
    {loeschenFragen ? <Dialog offen titel="Fassung löschen?" beiSchliessen={() => setLoeschenFragen(false)} aktionen={<>
      <Button onClick={() => setLoeschenFragen(false)}>Abbrechen</Button>
      <Button variante="gefahr" disabled={loeschen.isPending}
        onClick={() => loeschen.mutate(f.id, { onSuccess: () => setLoeschenFragen(false) })}>Löschen</Button>
    </>}>
      <p className="m-0">Die Fassung ab <Datum iso={f.gueltig_ab} /> wird gelöscht. Andere Fassungen und die Stammdaten bleiben erhalten.</p>
      {loeschen.isError && <Hinweis art="fehler">{loeschen.error.message}</Hinweis>}
    </Dialog> : null}
  </div>;
}

const einheitBezeichnung = (e: Einheit) => e.bezeichnung ?? e.typ;

const mengenSpalten: Spalte<RaumMengen>[] = [
  { kopf: "Raum", breite: "minmax(120px, 1.4fr)", zelle: (r) => r.name },
  { kopf: "Boden", breite: "minmax(80px, 1fr)", rechts: true, zelle: (r) => qm(r.boden) },
  { kopf: "Wände", breite: "minmax(80px, 1fr)", rechts: true, zelle: (r) => qm(r.wandflaeche) },
  { kopf: "Decke", breite: "minmax(80px, 1fr)", rechts: true, zelle: (r) => qm(r.decke) },
  { kopf: "Sockelleisten", breite: "minmax(90px, 1fr)", rechts: true, zelle: (r) => meter(r.sockelleisten) },
  { kopf: "Türen / Fenster", breite: "minmax(100px, 1fr)", rechts: true, zelle: (r) => <span title={r.oeffnungen?.join("\n")}>{r.tueren} / {r.fenster}</span> },
];

function Mengen({ einheit, fassung: f }: { einheit: Einheit; fassung: Grundriss }) {
  const zeilen = f.mengen ?? [];
  if (!zeilen.length) return null;
  const hinweise = [...new Set(zeilen.flatMap((z) => (z.hinweise ?? []).map((h) => `${z.name}: ${h}`)))];
  return <details className="flex flex-col gap-2">
    <summary className="cursor-pointer text-[13px] font-semibold">Mengen für Renovierungen</summary>
    <div className="mt-2 flex flex-col gap-2">
      <Tabelle spalten={mengenSpalten} zeilen={zeilen} schluessel={(r) => `${r.geschoss}/${r.id}`} mindestbreite={600} />
      {hinweise.length ? <ul className="m-0 pl-5 text-[12.5px] text-muted">{hinweise.map((h) => <li key={h}>{h}</li>)}</ul> : null}
      <p className="m-0 text-[12.5px] text-muted">
        Grobe Mengen aus dem Grundriss, kein Aufmaß. Wände: Umfang × Raumhöhe ohne Türen und Fenster (Fenster ohne Höhe mit 1,25 m, Türen mit 2,01 m angenommen).{" "}
        <a href={mengenCsvUrl(einheit.id, f)} download className="text-accent-text underline">Als CSV herunterladen</a>
      </p>
    </div>
  </details>;
}

function MassnahmenDerFassung({ fassung: f }: { fassung: Grundriss }) {
  if (!f.massnahmen?.length) return null;
  const namen = new Map((f.pruefbericht.berechnung?.raeume ?? []).map((r) => [r.id, r.name]));
  return <section aria-label="Maßnahmen je Raum" className="flex flex-col gap-1">
    <h3 className="m-0 text-[13px] font-semibold">Maßnahmen je Raum</h3>
    <ul className="m-0 flex list-none flex-col gap-0.5 p-0 text-sm">
      {f.massnahmen.map((m) => <li key={m.massnahme_id}>
        <Link to={`/instandhaltung?massnahme=${m.massnahme_id}`} className="text-accent-text underline">{m.titel}</Link>
        <span className="text-muted"> · gemeldet <Datum iso={m.gemeldet_am} /> · {m.raum_ids.map((id) => namen.get(id) ?? id).join(", ")}</span>
      </li>)}
    </ul>
  </section>;
}

function Flaechenabgleich({ einheit, fassung: f }: { einheit: Einheit; fassung: Grundriss }) {
  const abgleich = useFlaechenabgleich(einheit.id);
  const [fragen, setFragen] = useState(false);
  const ausfuehren = (aktion: "uebernehmen" | "behalten" | "offen") =>
    abgleich.mutate({ id: f.id, aktion }, { onSuccess: () => setFragen(false) });
  return <>
    {f.abgleich_offen ? <Hinweis art="warnung" titel="Fläche der Einheit abgleichen?">
      <span className="flex flex-col gap-2">
        <span>
          Nach diesem Grundriss hat die Einheit {qm(f.wohnflaeche_berechnet)} Wohnfläche, in den Stammdaten
          stehen {qm(einheit.flaeche)}. Sie entscheiden, welche Fläche gilt; ohne Entscheidung bleibt alles, wie es ist.
        </span>
        <span className="flex flex-wrap gap-2">
          <Button groesse="klein" onClick={() => setFragen(true)}>Fläche übernehmen …</Button>
          <Button groesse="klein" disabled={abgleich.isPending} onClick={() => ausfuehren("behalten")}>Bisherige Fläche behalten</Button>
        </span>
      </span>
    </Hinweis> : f.flaechenabgleich ? <p className="m-0 flex flex-wrap items-center gap-2 text-muted">
      {f.flaechenabgleich === "uebernommen" ? "Fläche aus diesem Grundriss in die Einheit übernommen" : "Bisherige Fläche der Einheit behalten"}
      {f.flaechenabgleich_am ? ` am ${formatZeitpunkt(f.flaechenabgleich_am)}` : ""}.
      {f.flaechenabgleich === "behalten"
        ? <Button groesse="klein" variante="leise" disabled={abgleich.isPending} onClick={() => ausfuehren("offen")}>Entscheidung zurücknehmen</Button>
        : null}
    </p> : null}
    {abgleich.isError && <Hinweis art="fehler">{abgleich.error.message}</Hinweis>}
    {fragen ? <Dialog offen titel="Fläche übernehmen?" beiSchliessen={() => setFragen(false)} aktionen={<>
      <Button onClick={() => setFragen(false)}>Abbrechen</Button>
      <Button variante="primaer" disabled={abgleich.isPending} onClick={() => ausfuehren("uebernehmen")}>Fläche übernehmen</Button>
    </>}>
      <div className="flex flex-col gap-2">
        <p className="m-0">Die Fläche der Einheit ändert sich von {qm(einheit.flaeche)} auf {qm(f.wohnflaeche_berechnet)}.</p>
        <p className="m-0">
          Die Fläche der Einheit gilt ohne Datum. Auswertungen, die mit ihr rechnen (Umlage nach Fläche, Steuer, Aufteilung
          von Darlehen, Miete je m²), nutzen danach auch für frühere Zeiträume die neue Fläche. Die Änderung wird protokolliert
          und lässt sich in den Stammdaten jederzeit von Hand zurückstellen.
        </p>
      </div>
    </Dialog> : null}
  </>;
}

async function kopieren(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}

function ImportDialog({ einheit, schliessen }: { einheit: Einheit; schliessen: (neu?: number) => void }) {
  const [inhalt, setInhalt] = useState("");
  const [faktor, setFaktor] = useState<Aussenfaktor>("0.25");
  const [gueltigAb, setGueltigAb] = useState(heute());
  const [bezeichnung, setBezeichnung] = useState("");
  const [status, setStatus] = useState("");
  const [geprueft, setGeprueft] = useState<{ inhalt: string; faktor: Aussenfaktor } | null>(null);
  const pruefen = useGrundrissPruefen(einheit.id);
  const anlegen = useGrundrissAnlegen(einheit.id);
  const bericht = pruefen.data;
  const aktuell = geprueft?.inhalt === inhalt && geprueft.faktor === faktor;
  const { mutate: pruefenStarten } = pruefen;

  function starten(text = inhalt, f = faktor) {
    if (!text.trim()) return;
    setGeprueft({ inhalt: text, faktor: f });
    pruefenStarten({ inhalt: text, faktor_aussenflaechen: f });
  }

  async function promptKopieren() {
    setStatus("");
    try {
      const { prompt } = await grundrissPrompt(einheit.id, faktor);
      setStatus(await kopieren(prompt) ? "Prompt kopiert, mit Fläche und Zimmern aus den Stammdaten." : "Kopieren nicht möglich. Bitte erlauben Sie den Zugriff auf die Zwischenablage.");
    } catch (e) {
      setStatus(e instanceof Error ? e.message : "Prompt nicht verfügbar.");
    }
  }

  async function schemaHerunterladen() {
    const schema = await grundrissSchema();
    const url = URL.createObjectURL(new Blob([JSON.stringify(schema, null, 2)], { type: "application/json" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = "vermetris-grundriss-1.0.schema.json";
    a.click();
    URL.revokeObjectURL(url);
  }

  async function dateiLesen(e: ChangeEvent<HTMLInputElement>) {
    const datei = e.target.files?.[0];
    e.target.value = "";
    if (!datei) return;
    if (datei.size > 1_000_000) {
      setStatus("Die Datei ist größer als 1 MB.");
      return;
    }
    const text = await datei.text();
    setInhalt(text);
    starten(text);
  }

  return <Dialog offen sehrBreit titel="Digitalen Grundriss importieren" beiSchliessen={() => schliessen()} aktionen={<>
    <Button onClick={() => schliessen()}>Abbrechen</Button>
    <Button disabled={!inhalt.trim() || pruefen.isPending} onClick={() => starten()}>Prüfen</Button>
    <Button variante="primaer" disabled={!aktuell || !bericht?.gueltig || !gueltigAb || anlegen.isPending}
      onClick={() => anlegen.mutate({ inhalt, faktor_aussenflaechen: faktor, gueltig_ab: gueltigAb, bezeichnung: bezeichnung.trim() || null },
        { onSuccess: (neu) => schliessen(neu.id) })}>Speichern</Button>
  </>}>
    <div className="flex flex-col gap-4">
      <ol className="m-0 flex flex-col gap-1 pl-5">
        <li>Schriftfeld des Plans (Adresse, Namen, Unterschriften) abschneiden oder schwärzen.</li>
        <li>
          Prompt kopieren und mit dem Plan in ein KI-Werkzeug Ihrer Wahl geben. Vermetris sendet selbst nichts.{" "}
          <span className="inline-flex flex-wrap gap-2 align-middle">
            <Button groesse="klein" onClick={() => void promptKopieren()}>Prompt kopieren</Button>
            <Button groesse="klein" variante="leise" onClick={() => void schemaHerunterladen()}>Format herunterladen</Button>
          </span>
        </li>
        <li>Antwort des Werkzeugs unten einfügen oder als Datei wählen, dann prüfen.</li>
      </ol>
      {status ? <p role="status" className="m-0 text-muted">{status}</p> : null}
      <Feld label="Grundriss (JSON)" hinweis="Die ganze Antwort darf eingefügt werden; Vermetris nimmt den JSON-Block heraus.">
        <textarea className={textfeld} rows={10} value={inhalt} spellCheck={false} onChange={(e) => setInhalt(e.target.value)} />
      </Feld>
      <div className="flex flex-wrap items-end gap-3">
        <label className="text-muted">Datei wählen <input type="file" accept=".json,application/json,text/plain" onChange={(e) => void dateiLesen(e)} /></label>
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <Feld label="Gültig ab"><Eingabe type="date" value={gueltigAb} onChange={(e) => setGueltigAb(e.target.value)} /></Feld>
        <Feld label="Bezeichnung" hinweis="neutral, z. B. Bestand oder nach Umbau Bad">
          <Eingabe value={bezeichnung} maxLength={200} onChange={(e) => setBezeichnung(e.target.value)} />
        </Feld>
        <AussenfaktorFeld wert={faktor} aendern={(wert) => {
          setFaktor(wert);
          // Flächen neu berechnen, wenn derselbe Text schon geprüft wurde
          if (geprueft?.inhalt === inhalt) starten(inhalt, wert);
        }} />
      </div>
      {pruefen.isPending ? <Laden /> : pruefen.isError ? <Hinweis art="fehler">{pruefen.error.message}</Hinweis> : bericht ? <>
        {bericht.gueltig && !bericht.befunde.length ? <Hinweis art="erfolg">Keine Auffälligkeiten.</Hinweis> : null}
        <Befunde bericht={bericht} />
        {bericht.befunde.length ? <span><Button groesse="klein" onClick={() => void kopieren(rueckmeldung(bericht)).then((ok) => setStatus(ok ? "Meldungen kopiert. Geben Sie sie dem Werkzeug zur Korrektur zurück." : "Kopieren nicht möglich."))}>
          Meldungen für das Werkzeug kopieren
        </Button></span> : null}
        <Flaechen bericht={bericht} stammdaten={einheit.flaeche} />
      </> : null}
      {anlegen.isError && <Hinweis art="fehler">{anlegen.error.message}</Hinweis>}
    </div>
  </Dialog>;
}
