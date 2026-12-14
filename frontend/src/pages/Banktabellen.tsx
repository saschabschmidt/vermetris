import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { csvHerunterladen, excelHerunterladen, mietaufstellungExcel, mietaufstellungPdf, useBankvorschau, useMietaufstellung } from "../api/banktabellen";
import type { AdressZeile, BankAuswahl, Bankvorschau, EigentumZeile, FinanzierungZeile, Mietaufstellung, MietaufstellungZeile } from "../api/banktabellen";
import { Betrag, Button, Datum, Eingabe, FehlerAnzeige, Feld, Hinweis, Laden, Panel, SeitenKopf, Tabelle } from "../design";
import { LtvLegende } from "../components/LtvWert";
import { ltvKuerzel } from "../lib/ltv";
import type { Spalte } from "../design";
import { heute } from "../lib/zahlen";
import { aktiverVertragFuer, parteienTextVertrag, useMieter, useVertraege } from "../api/stammdaten";
import type { Mieter, Mietvertrag } from "../api/stammdaten";

const prozent = new Intl.NumberFormat("de-DE", { style: "percent", minimumFractionDigits: 2, maximumFractionDigits: 2 });
const flaeche = new Intl.NumberFormat("de-DE", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const zahl = (wert: string | null | undefined) => (wert == null ? null : Number(wert));
const text = (wert: string | null | undefined) => wert ?? "–";
const kuerzel = (wert: string | null) => <span className="font-medium">{wert ?? "– fehlt –"}</span>;

function finanzierungsspalten(v: Bankvorschau): Spalte<FinanzierungZeile>[] {
  const faktor = v.faktor_einheitlich ? ` (Faktor ${Number(v.faktor_einheitlich).toLocaleString("de-DE")})` : "";
  const datum = new Date(`${v.stichtag}T00:00:00`).toLocaleDateString("de-DE");
  return [
    { kopf: v.je_erwerb ? "Erwerb / Kürzel" : "Kürzel", breite: "minmax(110px, 1fr)", zelle: (z) => kuerzel(z.kuerzel) },
    { kopf: `Geschätzter Marktwert [EUR]${faktor}`, breite: "150px", rechts: true, zelle: (z) => <Betrag wert={zahl(z.marktwert)} /> },
    { kopf: "Wohnfläche [m²]", breite: "100px", rechts: true, zelle: (z) => (z.wohnflaeche == null ? "–" : flaeche.format(Number(z.wohnflaeche))) },
    { kopf: "Darlehen gesamt [EUR]", breite: "130px", rechts: true, zelle: (z) => <Betrag wert={zahl(z.darlehen_gesamt)} /> },
    { kopf: `Restschuld [EUR] (Stand ${datum})`, breite: "150px", rechts: true, zelle: (z) => <Betrag wert={zahl(z.restschuld)} /> },
    { kopf: "LTV", breite: "110px", rechts: true, zelle: (z) => {
      if (z.ltv == null) return "–";
      const k = ltvKuerzel(z.ltv_quelle);
      return <span className="font-mono tabular-nums" title={typeof z.ltv_details?.text === "string" ? z.ltv_details.text : undefined}>{prozent.format(Number(z.ltv))}{k ? ` (${k})` : ""}</span>;
    } },
    { kopf: "Zins fest bis", breite: "minmax(140px, 1fr)", zelle: (z) => (z.zinsbindung.length ? z.zinsbindung.join("; ") : "–") },
    { kopf: "Monatsrate [EUR]", breite: "110px", rechts: true, zelle: (z) => <Betrag wert={zahl(z.monatsrate)} /> },
    { kopf: "Jahresnettokaltmiete [EUR]", breite: "140px", rechts: true, zelle: (z) => <Betrag wert={zahl(z.jahresnettokaltmiete)} /> },
    { kopf: "Besonderheit", breite: "minmax(180px, 2fr)", zelle: (z) => text(z.besonderheit) },
  ];
}

// Je Erwerb (14.12.2026): Tabellen 2 und 3 bleiben je Einheit und nennen den Erwerb.
function mitErwerb<T extends { erwerb?: string | null }>(spalten: Spalte<T>[], jeErwerb: boolean): Spalte<T>[] {
  if (!jeErwerb) return spalten;
  return [spalten[0], { kopf: "Erwerb", breite: "minmax(130px, 1fr)", zelle: (z) => text(z.erwerb) }, ...spalten.slice(1)];
}

const eigentumsspalten: Spalte<EigentumZeile>[] = [
  { kopf: "Kürzel", breite: "minmax(110px, 1fr)", zelle: (z) => kuerzel(z.kuerzel) },
  { kopf: "Eigentümer", breite: "minmax(180px, 2fr)", zelle: (z) => text(z.eigentuemer) },
  { kopf: "Wohnfläche [m²]", breite: "100px", rechts: true, zelle: (z) => (z.wohnflaeche == null ? "–" : flaeche.format(Number(z.wohnflaeche))) },
  { kopf: "Mieteingang IBAN", breite: "minmax(150px, 1fr)", zelle: (z) => <span className="font-mono text-xs">{text(z.iban)}</span> },
  { kopf: "Kaltmiete", breite: "110px", rechts: true, zelle: (z) => <Betrag wert={zahl(z.kaltmiete)} /> },
  { kopf: "Warmmiete", breite: "110px", rechts: true, zelle: (z) => <Betrag wert={zahl(z.warmmiete)} /> },
  { kopf: "Stellplatz", breite: "100px", rechts: true, zelle: (z) => <Betrag wert={zahl(z.stellplatz)} /> },
  { kopf: "Besonderheit", breite: "minmax(180px, 2fr)", zelle: (z) => text(z.besonderheit) },
];

const mietaufstellungsspalten: Spalte<MietaufstellungZeile>[] = [
  { kopf: "Kürzel", breite: "minmax(110px, 1fr)", zelle: (z) => kuerzel(z.kuerzel) },
  { kopf: "Art", breite: "100px", zelle: (z) => z.typ },
  { kopf: "Wohnfläche [m²]", breite: "100px", rechts: true, zelle: (z) => (z.wohnflaeche == null ? "–" : flaeche.format(Number(z.wohnflaeche))) },
  { kopf: "Mietpartei", breite: "minmax(150px, 1.5fr)", zelle: (z) => text(z.mietpartei) },
  { kopf: "Mietbeginn", breite: "100px", zelle: (z) => (z.mietbeginn ? <Datum iso={z.mietbeginn} /> : "–") },
  { kopf: "Vertragsende", breite: "minmax(120px, 1fr)", zelle: (z) => text(z.vertragsende) },
  { kopf: "Mietart", breite: "100px", zelle: (z) => text(z.mietart) },
  { kopf: "Kaltmiete", breite: "110px", rechts: true, zelle: (z) => <Betrag wert={zahl(z.kaltmiete)} /> },
  { kopf: "je m²", breite: "80px", rechts: true, zelle: (z) => <Betrag wert={zahl(z.kaltmiete_je_qm)} /> },
  { kopf: "NK-Vorauszahlung", breite: "120px", rechts: true, zelle: (z) => <Betrag wert={zahl(z.nk_vorauszahlung)} /> },
  { kopf: "Stellplatz", breite: "100px", rechts: true, zelle: (z) => <Betrag wert={zahl(z.stellplatz)} /> },
  { kopf: "Letzte Mietänderung", breite: "120px", zelle: (z) => (z.letzte_mietaenderung ? <Datum iso={z.letzte_mietaenderung} /> : "–") },
  { kopf: "Rückstand", breite: "110px", rechts: true, zelle: (z) => <Betrag wert={zahl(z.rueckstand)} /> },
  { kopf: "Besonderheit", breite: "minmax(180px, 2fr)", zelle: (z) => text(z.besonderheit) },
];

function MietaufstellungSumme({ m }: { m: Mietaufstellung }) {
  const s = m.summe;
  const quote = s.leerstandsquote == null ? null : prozent.format(Number(s.leerstandsquote));
  return <dl className="m-0 grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 px-4 pb-4 text-sm">
    <dt className="text-muted">Einheiten</dt><dd className="m-0">{s.einheiten}, davon vermietet {s.vermietet}, Leerstand {s.leerstand}{quote ? ` (${quote} der Wohnfläche)` : ""}</dd>
    <dt className="text-muted">Kaltmiete monatlich</dt><dd className="m-0"><Betrag wert={zahl(s.kaltmiete)} waehrung /> zuzüglich Stellplätze <Betrag wert={zahl(s.stellplatz)} waehrung /></dd>
    <dt className="text-muted">Jahresnettokaltmiete</dt><dd className="m-0"><Betrag wert={zahl(s.jahresnettokaltmiete)} waehrung /></dd>
    <dt className="text-muted">Rückstände zum Stichtag</dt><dd className="m-0"><Betrag wert={zahl(s.rueckstand)} waehrung /></dd>
  </dl>;
}

// Banktabelle 3 zeigt die am Stichtag beteiligten Parteien (über den aktiven Vertrag der Einheit)
function adressspalten(stichtag: string, vertraege: Mietvertrag[] | undefined, mieter: Mieter[] | undefined): Spalte<AdressZeile>[] {
  return [
    { kopf: "Kürzel", breite: "minmax(110px, 1fr)", zelle: (z) => kuerzel(z.kuerzel) },
    { kopf: "Adresse", breite: "minmax(220px, 2fr)", zelle: (z) => z.adresse },
    {
      kopf: "Mieter",
      breite: "minmax(180px, 2fr)",
      zelle: (z) => {
        const v = aktiverVertragFuer(z.einheit_id, vertraege, stichtag);
        return text(v ? parteienTextVertrag(v, stichtag, mieter) : z.mieter);
      },
    },
  ];
}

export default function Banktabellen() {
  const [auswahl, setAuswahl] = useState<BankAuswahl>({ stichtag: heute(), einheit_ids: null, haeuser: [], iban_voll: false, je_erwerb: false });
  const vertraege = useVertraege();
  const mieter = useMieter();
  const [download, setDownload] = useState<string | null>(null);
  const [downloadFehler, setDownloadFehler] = useState("");
  const vorschau = useBankvorschau(auswahl);
  const [mieterNamen, setMieterNamen] = useState(false);
  const mietAuswahl = { stichtag: auswahl.stichtag, einheit_ids: auswahl.einheit_ids, mieter_namen: mieterNamen };
  const mietaufstellung = useMietaufstellung(mietAuswahl);
  const v = vorschau.data;
  const objekte = useMemo(() => {
    const gruppen = new Map<number, { name: string; einheiten: Bankvorschau["einheiten"] }>();
    for (const e of v?.einheiten ?? []) {
      const g = gruppen.get(e.objekt_id) ?? { name: e.objekt, einheiten: [] };
      g.einheiten.push(e);
      gruppen.set(e.objekt_id, g);
    }
    return [...gruppen.entries()];
  }, [v?.einheiten]);
  const gewaehlt = new Set(v?.einheiten.filter((e) => e.ausgewaehlt).map((e) => e.id) ?? []);
  const gesperrt = !v || v.fehler.length > 0 || v.finanzierung.length === 0 || vorschau.isPlaceholderData;

  function einheitUmschalten(id: number) {
    const neu = new Set(gewaehlt);
    if (neu.has(id)) neu.delete(id); else neu.add(id);
    setAuswahl({ ...auswahl, einheit_ids: [...neu].sort((a, b) => a - b) });
  }

  function hausUmschalten(objektId: number) {
    const haeuser = auswahl.haeuser.includes(objektId) ? auswahl.haeuser.filter((o) => o !== objektId) : [...auswahl.haeuser, objektId];
    setAuswahl({ ...auswahl, haeuser });
  }

  async function laden(art: string, aufgabe: () => Promise<void>) {
    setDownload(art);
    setDownloadFehler("");
    try {
      await aufgabe();
    } catch (error) {
      setDownloadFehler(error instanceof Error ? error.message : "Der Download ist fehlgeschlagen.");
    } finally {
      setDownload(null);
    }
  }

  return <>
    <SeitenKopf titel="Banktabellen" unter="Finanzierung, Eigentum, Mieter und Mietaufstellung je Einheit zum Stichtag – Vorschau, CSV, Excel und PDF"
      zurueck={<Link to="/finanzierung" className="text-[13px] text-muted no-underline hover:text-ink">← Finanzierung</Link>} />
    <Panel titel="Auswahl">
      <div className="flex flex-col gap-4 px-4 pb-4 text-sm">
        <div className="flex flex-wrap items-end gap-4">
          <Feld label="Berichtsstichtag">
            <Eingabe type="date" max={heute()} value={auswahl.stichtag} onChange={(e) => setAuswahl({ ...auswahl, stichtag: e.target.value || heute() })} />
          </Feld>
          <label className="flex items-center gap-2 pb-2">
            <input type="checkbox" checked={auswahl.iban_voll} onChange={(e) => setAuswahl({ ...auswahl, iban_voll: e.target.checked })} />
            IBAN vollständig ausgeben
          </label>
          <label className="flex items-center gap-2 pb-2">
            <input type="checkbox" checked={auswahl.je_erwerb} onChange={(e) => setAuswahl({ ...auswahl, je_erwerb: e.target.checked })} />
            Tabelle 1 je Erwerb
          </label>
        </div>
        {auswahl.je_erwerb ? <span className="text-[12.5px] text-muted">Tabelle 1 fasst die Einheiten eines Erwerbs zusammen; Einheiten ohne Erwerb bleiben einzeln. Tabellen 2 und 3 bleiben je Einheit und nennen den Erwerb.</span> : null}
        {objekte.map(([objektId, g]) => <fieldset key={objektId} className="m-0 flex flex-col gap-1.5 rounded-lg border border-line p-3">
          <legend className="px-1 font-medium">{g.name}</legend>
          <label className="flex items-center gap-2 text-muted">
            <input type="checkbox" checked={auswahl.haeuser.includes(objektId)} disabled={auswahl.je_erwerb} onChange={() => hausUmschalten(objektId)} />
            In Tabelle 1 als ein Haus zusammenfassen
          </label>
          <div className="flex flex-wrap gap-x-4 gap-y-1">
            {g.einheiten.map((e) => <label key={e.id} className="flex items-center gap-2">
              <input type="checkbox" checked={gewaehlt.has(e.id)} onChange={() => einheitUmschalten(e.id)} />
              {e.kuerzel ?? <span className="text-danger">ohne Kürzel</span>} <span className="text-muted">({e.typ}{e.mitvermietet_bei ? ", mitvermietet" : ""})</span>
            </label>)}
          </div>
        </fieldset>)}
      </div>
    </Panel>

    {vorschau.isPending ? <Panel><Laden /></Panel> : vorschau.isError ? <Panel><FehlerAnzeige fehler={vorschau.error} erneut={() => vorschau.refetch()} /></Panel> : v ? <>
      {v.fehler.length > 0 && <Hinweis art="fehler" titel="Download gesperrt: Kürzel prüfen">
        <ul className="m-0 pl-4">{v.fehler.map((f) => <li key={f}>{f}</li>)}</ul>
        Das Kürzel ist die Bezeichnung der Einheit. Sie lässt sich auf der Einheitsseite unter „Einheit bearbeiten“ ändern.
      </Hinweis>}
      <Panel titel="Download">
        <div className="flex flex-wrap items-center gap-2 px-4 pb-4">
          <Button variante="primaer" disabled={gesperrt || download !== null} onClick={() => void laden("xlsx", () => excelHerunterladen(auswahl))}>
            {download === "xlsx" ? "Wird erstellt …" : "Excel (alle drei Tabellen)"}
          </Button>
          {([1, 2, 3] as const).map((nr) => <Button key={nr} disabled={gesperrt || download !== null} onClick={() => void laden(`csv${nr}`, () => csvHerunterladen(auswahl, nr))}>
            {download === `csv${nr}` ? "Wird erstellt …" : `CSV Tabelle ${nr}`}
          </Button>)}
          <span className="text-[13px] text-muted">Die Tabellen stehen auch im Portfoliobericht (PDF).</span>
        </div>
        {downloadFehler && <div className="px-4 pb-4"><Hinweis art="fehler">{downloadFehler}</Hinweis></div>}
      </Panel>
      <Panel titel="1. Finanzierung und Marktwert">
        <Tabelle spalten={finanzierungsspalten(v)} zeilen={v.finanzierung} schluessel={(z) => z.einheit_ids.join("-")} mindestbreite={1400} leer="Keine Einheit ausgewählt." />
        <LtvLegende />
      </Panel>
      <Panel titel="2. Eigentum und Mietkonditionen">
        <Tabelle spalten={mitErwerb(eigentumsspalten, Boolean(v.je_erwerb))} zeilen={v.eigentum} schluessel={(z) => z.einheit_id} mindestbreite={1100} leer="Keine Einheit ausgewählt." />
      </Panel>
      <Panel titel="3. Adressen und Mieter">
        <Tabelle spalten={mitErwerb(adressspalten(auswahl.stichtag, vertraege.data, mieter.data), Boolean(v.je_erwerb))} zeilen={v.adressen} schluessel={(z) => z.einheit_id} mindestbreite={600} leer="Keine Einheit ausgewählt." />
      </Panel>
      <Panel titel="Mietaufstellung">
        <div className="flex flex-wrap items-center gap-2 px-4 pb-4 text-sm">
          <label className="mr-2 flex items-center gap-2">
            <input type="checkbox" checked={mieterNamen} onChange={(e) => setMieterNamen(e.target.checked)} />
            Mieternamen ausgeben (sonst Mietpartei 1, 2, …)
          </label>
          {(["xlsx", "pdf"] as const).map((art) => <Button key={art} disabled={!mietaufstellung.data?.zeilen.length || mietaufstellung.isPlaceholderData || download !== null}
            onClick={() => void laden(`miet-${art}`, () => (art === "xlsx" ? mietaufstellungExcel(mietAuswahl) : mietaufstellungPdf(mietAuswahl)))}>
            {download === `miet-${art}` ? "Wird erstellt …" : art === "xlsx" ? "Mietaufstellung Excel" : "Mietaufstellung PDF"}
          </Button>)}
        </div>
        {mietaufstellung.isPending ? <Laden /> : mietaufstellung.isError ? <FehlerAnzeige fehler={mietaufstellung.error} erneut={() => mietaufstellung.refetch()} /> : mietaufstellung.data ? <>
          <Tabelle spalten={mietaufstellungsspalten} zeilen={mietaufstellung.data.zeilen} schluessel={(z) => z.einheit_id} mindestbreite={1500} leer="Keine Einheit ausgewählt." />
          <MietaufstellungSumme m={mietaufstellung.data} />
          {mietaufstellung.data.hinweise.length > 0 && <ul className="m-0 px-8 pb-4 text-sm text-muted">{mietaufstellung.data.hinweise.map((h) => <li key={h}>{h}</li>)}</ul>}
        </> : null}
      </Panel>
      {v.hinweise.length > 0 && <Panel titel="Hinweise">
        <ul className="m-0 px-8 pb-4 text-sm text-muted">{v.hinweise.map((h) => <li key={h}>{h}</li>)}</ul>
      </Panel>}
    </> : null}
  </>;
}
