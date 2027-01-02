import { startTransition, useOptimistic, useState } from "react";
import type { ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import { bankberichtHerunterladen, csvHerunterladen, excelHerunterladen, immobilienaufstellungHerunterladen, mietaufstellungExcel, mietaufstellungPdf, portfolioberichtHerunterladen, useBankvorschau, useImmobilienaufstellung, useMietaufstellung } from "../api/banktabellen";
import type { AdressZeile, AufstellungAuswahl, BankAuswahl, Bankvorschau, EigentumZeile, FinanzierungZeile, Mietaufstellung, MietaufstellungZeile } from "../api/banktabellen";
import { Betrag, Button, Datum, Eingabe, FehlerAnzeige, Feld, Hinweis, Laden, Panel, Reiterleiste, SeitenKopf, Tabelle } from "../design";
import { BankauswahlPanel } from "../components/Bankauswahl";
import { BankpaketDialog } from "../components/Bankpaket";
import { ImmobilienaufstellungAnzeige } from "../components/Immobilienaufstellung";
import { UnterlagenchecklistePanel } from "../components/Unterlagencheckliste";
import { FINANZIERUNG_LEISTE } from "../components/seitenReiter";
import { LtvLegende } from "../components/LtvWert";
import { ltvKuerzel } from "../lib/ltv";
import type { Spalte } from "../design";
import { heute } from "../lib/zahlen";
import { aktiverVertragFuer, parteienTextVertrag, useImmobilien, useMieter, useVertraege } from "../api/stammdaten";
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

// Je Erwerb: Tabellen 2 und 3 bleiben je Einheit und nennen den Erwerb.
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
  { kopf: "Mietbeginn", breite: "110px", zelle: (z) => (z.mietbeginn ? <Datum iso={z.mietbeginn} /> : "–") },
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

type Darstellung = "erwerb" | "einheit" | "haus";
const DARSTELLUNGEN: [Darstellung, string, string][] = [
  ["erwerb", "Je Erwerb", "Einheiten eines Kaufs stehen zusammen, so wie sie meist finanziert sind. Einheiten ohne Erwerb bleiben einzeln."],
  ["einheit", "Je Einheit", "Jede Einheit steht für sich; ein mitvermieteter Stellplatz steht bei seiner Wohnung."],
  ["haus", "Als ein Haus", "Alle gewählten Einheiten eines Objekts stehen zusammen."],
];

/** Auswahl aus der Adresse: ohne Angabe der ganze Bestand (null), leer = keine Einheit. */
function einheitenAusAdresse(wert: string | null): number[] | null {
  return wert === null ? null : [...new Set(wert.split(",").map(Number).filter((n) => Number.isInteger(n) && n > 0))];
}

function Unterlage({ titel, text, children }: { titel: string; text: string; children: ReactNode }) {
  return <li className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 border-t border-line py-3">
    <div className="min-w-0 flex-1 basis-72"><div className="font-medium">{titel}</div><div className="text-[13px] text-muted">{text}</div></div>
    <div className="flex flex-wrap items-center gap-2">{children}</div>
  </li>;
}

export default function Bankunterlagen() {
  const [params, setParams] = useSearchParams();
  // Die Auswahl steht in der Adresse; die Haken ändern sich sofort, auch wenn die Navigation noch läuft.
  const [einheiten, setEinheitenVorab] = useOptimistic(params.get("einheiten"));
  const einheitIds = einheitenAusAdresse(einheiten);
  const [stichtag, setStichtag] = useState(heute());
  const [darstellung, setDarstellung] = useState<Darstellung>("erwerb");
  const [ibanVoll, setIbanVoll] = useState(false);
  const [mieterNamen, setMieterNamen] = useState(false);
  const [nurAuszug, setNurAuszug] = useState(false);
  const [mitKosten, setMitKosten] = useState(false);
  const vertraege = useVertraege();
  const mieter = useMieter();
  const objekte = useImmobilien();
  const [download, setDownload] = useState<string | null>(null);
  const [downloadFehler, setDownloadFehler] = useState("");
  const [paketOffen, setPaketOffen] = useState(false);
  const auswahl: BankAuswahl = {
    stichtag, einheit_ids: einheitIds, iban_voll: ibanVoll, je_erwerb: darstellung === "erwerb",
    haeuser: darstellung === "haus" ? (objekte.data ?? []).map((o) => o.id) : [],
  };
  const vorschau = useBankvorschau(auswahl);
  const mietAuswahl = { stichtag, einheit_ids: einheitIds, mieter_namen: mieterNamen };
  const mietaufstellung = useMietaufstellung(mietAuswahl);
  const aufstellungAuswahl: AufstellungAuswahl = {
    stichtag, einheit_ids: nurAuszug ? einheitIds : null, haeuser: auswahl.haeuser, je_erwerb: auswahl.je_erwerb, mit_kosten: mitKosten,
  };
  const aufstellung = useImmobilienaufstellung(aufstellungAuswahl);
  const v = vorschau.data;
  // Die Haken folgen der Auswahl sofort, nicht erst der neu geladenen Vorschau.
  const gewaehlt = new Set((v?.einheiten ?? []).map((e) => e.id).filter((id) => einheitIds === null || einheitIds.includes(id)));
  const beschaeftigt = download !== null || !v || vorschau.isPlaceholderData || gewaehlt.size === 0;
  const kuerzelFehlen = Boolean(v?.fehler.length);

  function auswaehlen(ids: number[] | null) {
    startTransition(() => {
      setEinheitenVorab(ids === null ? null : ids.join(","));
      setParams((alt) => {
        const neu = new URLSearchParams(alt);
        if (ids === null) neu.delete("einheiten"); else neu.set("einheiten", ids.join(","));
        return neu;
      }, { replace: true });
    });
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

  const downloadKnopf = (art: string, titel: string, aufgabe: () => Promise<void>, gesperrt: boolean) => (
    <Button key={art} disabled={gesperrt} onClick={() => void laden(art, aufgabe)}>
      {download === art ? "Wird erstellt …" : titel}
    </Button>
  );
  const knopf = (art: string, titel: string, aufgabe: () => Promise<void>, gesperrt = false) =>
    downloadKnopf(art, titel, aufgabe, beschaeftigt || gesperrt);

  return <>
    <SeitenKopf titel="Unterlagen für die Bank" unter="Berichte, Tabellen und Checkliste für frei gewählte Einheiten oder Erwerbe zum Stichtag" />
    <Reiterleiste label="Bereiche der Seite" reiter={FINANZIERUNG_LEISTE} aktiv="bankunterlagen" />
    {vorschau.isPending ? <Panel><Laden /></Panel> : vorschau.isError ? <Panel><FehlerAnzeige fehler={vorschau.error} erneut={() => vorschau.refetch()} /></Panel> : v ? <>
      <BankauswahlPanel einheiten={v.einheiten} gewaehlt={gewaehlt} aendern={auswaehlen} />
      <Panel titel="Inhalt">
        <div className="flex flex-col gap-4 px-4 pb-4 text-sm">
          <div className="max-w-52"><Feld label="Berichtsstichtag">
            <Eingabe type="date" max={heute()} value={stichtag} onChange={(e) => setStichtag(e.target.value || heute())} />
          </Feld></div>
          <fieldset className="m-0 flex flex-col gap-2 border-0 p-0">
            <legend className="mb-1.5 p-0 text-[12.5px] text-muted">Darstellung in Bankbericht, Tabelle 1 und Immobilienaufstellung</legend>
            {DARSTELLUNGEN.map(([wert, titel, text]) => <label key={wert} className="flex items-baseline gap-2">
              <input type="radio" name="darstellung" className="translate-y-0.5" checked={darstellung === wert} onChange={() => setDarstellung(wert)} />
              <span>{titel} <span className="text-muted">– {text}</span></span>
            </label>)}
          </fieldset>
          <fieldset className="m-0 flex flex-wrap gap-x-6 gap-y-2 border-0 p-0">
            <legend className="mb-1.5 p-0 text-[12.5px] text-muted">Personenbezogene Angaben</legend>
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={mieterNamen} onChange={(e) => setMieterNamen(e.target.checked)} />
              Mieternamen in der Mietaufstellung (sonst Mietpartei 1, 2, …)
            </label>
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={ibanVoll} onChange={(e) => setIbanVoll(e.target.checked)} />
              IBAN vollständig in Tabelle 2
            </label>
          </fieldset>
          <fieldset className="m-0 flex flex-wrap gap-x-6 gap-y-2 border-0 p-0">
            <legend className="mb-1.5 p-0 text-[12.5px] text-muted">Immobilienaufstellung (umfasst sonst den ganzen Bestand)</legend>
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={nurAuszug} onChange={(e) => setNurAuszug(e.target.checked)} />
              Nur die gewählten Einheiten, mit Vermerk „Auszug“
            </label>
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={mitKosten} onChange={(e) => setMitKosten(e.target.checked)} />
              Spalte „Nicht umlegbare Kosten“ des Vorjahres
            </label>
          </fieldset>
        </div>
      </Panel>
      {kuerzelFehlen && <Hinweis art="fehler" titel="Excel und CSV gesperrt: Kürzel prüfen">
        <ul className="m-0 pl-4">{v.fehler.map((f) => <li key={f}>{f}</li>)}</ul>
        Das Kürzel ist die Bezeichnung der Einheit. Sie lässt sich auf der Einheitsseite unter „Einheit bearbeiten“ ändern.
      </Hinweis>}
      <Panel titel="Herunterladen">
        <div className="px-4 pb-3 text-sm">
          {gewaehlt.size === 0 ? <p className="m-0 pb-3 text-note">Bitte mindestens eine Einheit auswählen.</p> : null}
          {downloadFehler && <div className="pb-3"><Hinweis art="fehler">{downloadFehler}</Hinweis></div>}
          <ul className="m-0 list-none p-0">
            <Unterlage titel="Alles in einem Paket" text="Berichte und vorhandene Unterlagen der Checkliste in einer ZIP-Datei. Vorher siehst du die Dateiliste und wählst aus.">
              <Button variante="primaer" disabled={beschaeftigt} onClick={() => setPaketOffen(true)}>Paket zusammenstellen</Button>
            </Unterlage>
            <Unterlage titel="Bankbericht" text="Kaufpreis, Eigentümer, Wert, Beleihung, Ertrag, Darlehen, Fotos und Grundrisse der Auswahl. Ohne Mieterdaten.">
              {knopf("bericht", "Bankbericht (PDF)", () => bankberichtHerunterladen(auswahl))}
            </Unterlage>
            <Unterlage titel="Immobilienaufstellung" text="Alle Immobilien mit Wert, Miete, Darlehen und Grundschuld in einer Tabelle, wie Banken sie in der Selbstauskunft verlangen.">
              {([["pdf", "PDF"], ["xlsx", "Excel"], ["csv", "CSV"]] as const).map(([format, name]) => downloadKnopf(
                `aufstellung-${format}`, `Immobilienaufstellung ${name}`, () => immobilienaufstellungHerunterladen(aufstellungAuswahl, format),
                download !== null || !aufstellung.data || aufstellung.isPlaceholderData || aufstellung.isError || (nurAuszug && gewaehlt.size === 0)))}
            </Unterlage>
            <Unterlage titel="Portfoliobericht" text="Kompakte Tabellen nach Erwerb mit Kennzahlen. Tabelle 3 nennt die Mieter.">
              {knopf("portfolio", "Portfoliobericht (PDF)", () => portfolioberichtHerunterladen(auswahl))}
            </Unterlage>
            <Unterlage titel="Banktabellen" text="Finanzierung und Marktwert, Eigentum und Mietkonditionen, Adressen und Mieter.">
              {knopf("xlsx", "Excel (alle drei Tabellen)", () => excelHerunterladen(auswahl), kuerzelFehlen)}
              {([1, 2, 3] as const).map((nr) => knopf(`csv${nr}`, `CSV Tabelle ${nr}`, () => csvHerunterladen(auswahl, nr), kuerzelFehlen))}
            </Unterlage>
            <Unterlage titel="Mietaufstellung" text="Mieten, Vertragsdaten, Leerstand und Rückstände je Einheit.">
              {knopf("miet-xlsx", "Mietaufstellung Excel", () => mietaufstellungExcel(mietAuswahl), mietaufstellung.isPlaceholderData)}
              {knopf("miet-pdf", "Mietaufstellung PDF", () => mietaufstellungPdf(mietAuswahl), mietaufstellung.isPlaceholderData)}
            </Unterlage>
          </ul>
        </div>
      </Panel>
      {paketOffen ? <BankpaketDialog schliessen={() => setPaketOffen(false)} umfang={{
        stichtag, einheit_ids: einheitIds, haeuser: auswahl.haeuser, je_erwerb: auswahl.je_erwerb, mieter_namen: mieterNamen, iban_voll: ibanVoll,
        nur_auszug: nurAuszug, mit_kosten: mitKosten,
      }} /> : null}
      <UnterlagenchecklistePanel stichtag={stichtag} einheitIds={einheitIds} />
      <Panel titel="1. Finanzierung und Marktwert">
        <Tabelle spalten={finanzierungsspalten(v)} zeilen={v.finanzierung} schluessel={(z) => z.einheit_ids.join("-")} mindestbreite={1400} leer="Keine Einheit ausgewählt." />
        <LtvLegende />
      </Panel>
      <Panel titel="2. Eigentum und Mietkonditionen">
        <Tabelle spalten={mitErwerb(eigentumsspalten, Boolean(v.je_erwerb))} zeilen={v.eigentum} schluessel={(z) => z.einheit_id} mindestbreite={1100} leer="Keine Einheit ausgewählt." />
      </Panel>
      <Panel titel="3. Adressen und Mieter">
        <Tabelle spalten={mitErwerb(adressspalten(stichtag, vertraege.data, mieter.data), Boolean(v.je_erwerb))} zeilen={v.adressen} schluessel={(z) => z.einheit_id} mindestbreite={600} leer="Keine Einheit ausgewählt." />
      </Panel>
      <Panel titel="4. Immobilienaufstellung">
        {nurAuszug && gewaehlt.size === 0 ? <p className="m-0 px-4 pb-4 text-sm text-muted">Keine Einheit ausgewählt.</p>
          : aufstellung.isError ? <FehlerAnzeige fehler={aufstellung.error} erneut={() => aufstellung.refetch()} />
            : aufstellung.data ? <ImmobilienaufstellungAnzeige a={aufstellung.data} /> : <Laden />}
      </Panel>
      <Panel titel="Mietaufstellung">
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
