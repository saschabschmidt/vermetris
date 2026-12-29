// Bankumsätze: Konten, Dateiimport mit Vorschau und Umsatzliste.
// Nur lokal exportierte Dateien, keine Bankzugangsdaten; Umsätze werden hier nicht gebucht.
import { useEffect, useId, useRef, useState } from "react";
import type { ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Auswahl, Betrag, Block, BlockAnordnenKnopf, BlockListe, BlockSeite, Button, Datum, Dialog, Eingabe, Feld, FehlerAnzeige, Hinweis, Laden, Leer, Panel, SeitenKopf, StatusAnzeige, Tabelle } from "../design";
import type { Spalte } from "../design";
import { ENTGELT_GRUNDLAGEN, FELDER, useBankAbgleich, useBankAbgleichSetzen, useBankImport, useBankimporte, useBankkontoAendern, useBankkontoAnlegen, useBankkonten, useBankumsaetze, useBankVorschau, zielText } from "../api/bank";
import type { BankImportLauf, BankProfil, BankUmsatz, BankVorschau, Bankkonto } from "../api/bank";
import { useEigentuemer } from "../api/eigentum";
import { useEinheiten, useImmobilien } from "../api/stammdaten";
import { BankSammelpruefung } from "../components/BankSammelpruefung";
import { BankZuordnungDialog } from "../components/BankZuordnung";
import { WeitereEinheitenAuswahl } from "../components/WeitereEinheiten";
import { zumListenanfang } from "../lib/verlauf";

const ARTEN: [string, string][] = [["objekt", "Objektkonto"], ["gemischt", "gemischt (auch privat)"]];

export default function Bank() {
  const konten = useBankkonten();
  // Gewähltes Konto steht wie Seite und Filter der Umsatzliste in der URL (?konto=…), damit Neuladen
  // und Zurück-Taste denselben Stand zeigen. Die Wahl wirkt sofort über den State; die URL folgt
  // (setSearchParams navigiert verzögert). Kontowechsel setzt Seite und Filter zurück.
  const [suchparameter, setSuchparameter] = useSearchParams();
  const kontoParam = Number.parseInt(suchparameter.get("konto") ?? "", 10) || null;
  const [kontoWahl, setKontoWahl] = useState<number | null>(kontoParam);
  useEffect(() => setKontoWahl(kontoParam), [kontoParam]);
  const setKontoId = (id: number | null) => {
    if (id === gewaehlt) return; // erneuter Klick auf das gewählte Konto behält Seite und Filter
    setKontoWahl(id);
    const naechste = new URLSearchParams();
    if (id !== null) naechste.set("konto", String(id));
    setSuchparameter(naechste);
  };
  const [offenId, setOffenId] = useState<number | null>(null);
  const [sammel, setSammel] = useState<{ offen: boolean; laufId: number | null }>({ offen: false, laufId: null });
  const aktiv = (konten.data ?? []).filter((k) => k.aktiv);
  // Unbekannte Konto-ID fällt erst dann auf das erste aktive Konto zurück, wenn die Kontoliste
  // fertig geladen ist – sonst würde ein gerade angelegtes Konto kurz durch ein anderes ersetzt.
  const kontoBekannt = kontoWahl !== null && (konten.isFetching || !!konten.data?.some((k) => k.id === kontoWahl));
  const gewaehlt = kontoBekannt ? kontoWahl : aktiv[0]?.id ?? null;
  const konto = konten.data?.find((k) => k.id === gewaehlt);

  return (
    <BlockSeite seite="bank">
      <SeitenKopf titel="Bankumsätze" unter="Kontoauszüge als CAMT, MT940 oder CSV importieren – lokal, ohne Bankzugangsdaten"
        aktionen={<>
          <Link to="/bank/datev" className="rounded-md border border-line px-3 py-2 text-sm font-semibold text-accent-text hover:bg-raised">DATEV-Export</Link>
          <BlockAnordnenKnopf />
        </>} />
      <Hinweis art="info">
        Importierte Umsätze werden erst gebucht, wenn du sie zuordnest und bestätigst (Miete, Kaution, Ausgabe, Darlehensrate …). Korrekturen gehen nur per Storno mit Grund.
      </Hinweis>
      {konten.isPending ? <Panel><Laden /></Panel> : konten.isError ? <Panel><FehlerAnzeige fehler={konten.error} erneut={() => konten.refetch()} /></Panel> : (
        <div className="flex flex-col gap-6">
          <Konten konten={konten.data ?? []} gewaehlt={gewaehlt} waehlen={setKontoId} />
          <BlockListe>
            {konto ? (
              <>
                <Block id="import" titel={`Import in „${konto.name}“`}><Import key={konto.id} konto={konto} nachImport={(laufId) => setSammel({ offen: true, laufId })} /></Block>
                <Block id="umsaetze" titel="Umsätze"><Umsaetze konto={konto} offenId={offenId} setOffenId={setOffenId} sammelPruefen={(laufId) => setSammel({ offen: true, laufId })} /></Block>
                <Block id="abgleich" titel="Kontoabgleich"><Abgleich key={`a-${konto.id}`} konto={konto} /></Block>
                <BankSammelpruefung kontoId={konto.id} importlaufId={sammel.laufId} offen={sammel.offen}
                  schliessen={() => setSammel({ offen: false, laufId: null })} oeffneEinzeln={(id) => setOffenId(id)} />
              </>
            ) : (
              <Panel><Leer titel="Noch kein Bankkonto">Lege oben mit „Neues Konto“ ein Konto an. Danach kannst du dessen Kontoauszüge importieren.</Leer></Panel>
            )}
          </BlockListe>
        </div>
      )}
    </BlockSeite>
  );
}

function Konten({ konten, gewaehlt, waehlen }: { konten: Bankkonto[]; gewaehlt: number | null; waehlen: (id: number) => void }) {
  const [einstellungenId, setEinstellungenId] = useState<number | null>(null);
  const [neu, setNeu] = useState(false);
  // Der Dialog gehört zum gewählten Konto: Wechselt die Auswahl, schließt er.
  const einstellungen = einstellungenId !== null && einstellungenId === gewaehlt ? konten.find((k) => k.id === einstellungenId) ?? null : null;
  return (
    <Panel titel="Konten" aktionen={<Button groesse="klein" variante="leise" onClick={() => setNeu(true)}>Neues Konto</Button>}>
      <div className="flex flex-col gap-3 px-4 pb-4">
        {konten.length ? (
          <ul className="m-0 grid list-none grid-cols-[repeat(auto-fill,minmax(min(100%,300px),1fr))] gap-2 p-0" aria-label="Bankkonten">
            {konten.map((k) => (
              <li key={k.id} className={`rounded-lg border ${k.id === gewaehlt ? "border-accent bg-raised" : "border-line"} ${k.aktiv ? "" : "opacity-60"}`}>
                <button type="button" onClick={() => waehlen(k.id)} aria-pressed={k.id === gewaehlt}
                  className="flex w-full flex-col items-start rounded-lg px-3 py-2 text-left text-sm">
                  <span className="font-semibold">{k.name}{k.aktiv ? "" : " (inaktiv)"}</span>
                  <span className="text-[12.5px] text-muted">{[k.bank, k.iban_maskiert, ARTEN.find(([a]) => a === k.art)?.[1]].filter(Boolean).join(" · ")}</span>
                  {k.inhaber.length ? <span className="text-[12.5px] text-muted">Inhaber: {k.inhaber.join(", ")}</span> : null}
                  <span className="text-[12.5px] text-muted">{k.umsaetze} Umsätze, {k.offen} offen{k.letzter_buchungstag ? <> · bis <Datum iso={k.letzter_buchungstag} /></> : null}</span>
                  {k.entgelt_hinweise.length ? <span role="status" className="text-[12px] font-medium text-warn">Bitte Kontoeinstellungen prüfen</span> : null}
                </button>
                {k.id === gewaehlt ? (
                  <div className="px-3 pb-2">
                    <Button groesse="klein" variante="leise" onClick={() => setEinstellungenId(k.id)}>Kontoeinstellungen</Button>
                  </div>
                ) : null}
              </li>
            ))}
          </ul>
        ) : (
          <span className="text-[13px] text-muted">Noch kein Konto angelegt.</span>
        )}
      </div>
      {einstellungen ? <KontoEinstellungen konto={einstellungen} schliessen={() => setEinstellungenId(null)} /> : null}
      {neu ? <KontoAnlegen schliessen={() => setNeu(false)} angelegt={(id) => { setNeu(false); waehlen(id); }} /> : null}
    </Panel>
  );
}

// Einstellungen je Konto im Dialog statt zwischen den Konten der Liste.
function KontoEinstellungen({ konto: k, schliessen }: { konto: Bankkonto; schliessen: () => void }) {
  const aendern = useBankkontoAendern();
  const eigentuemer = useEigentuemer();
  const immobilien = useImmobilien();
  const einheiten = useEinheiten();
  return (
    <Dialog offen titel={`Kontoeinstellungen „${k.name}“`} beiSchliessen={schliessen} breit
      aktionen={<Button onClick={schliessen}>Schließen</Button>}>
      <div className="flex flex-col gap-3">
        <span className="text-[12.5px] text-muted">Änderungen werden sofort gespeichert.</span>
        <InhaberWahl eigentuemer={eigentuemer.data ?? []} gewaehlt={k.inhaber_ids} setze={(ids) => aendern.mutate({ id: k.id, body: { inhaber_ids: ids } })} legende={`Kontoinhaber von „${k.name}“`} />
        <WeitereEinheitenAuswahl einheiten={einheiten.data ?? []} immobilien={immobilien.data ?? []}
          ausgewaehlt={k.einheit_ids} ganzesObjekt disabled={aendern.isPending}
          onChange={(ids) => aendern.mutate({ id: k.id, body: { einheit_ids: ids } })}
          legende="Kontogebühren und Zinsen dieses Kontos buchen auf" />
        <Feld label="Aufteilung bei mehreren Einheiten"
          hinweis="Nur für Bankentgelte; Kaufpreis, Rechnungen und Mieten werden je Umsatz zugeordnet.">
          <Auswahl value={k.entgelt_grundlage} disabled={aendern.isPending}
            onChange={(e) => aendern.mutate({ id: k.id, body: { entgelt_grundlage: e.target.value as Bankkonto["entgelt_grundlage"] } })}>
            {Object.entries(ENTGELT_GRUNDLAGEN).map(([wert, text]) => <option key={wert} value={wert}>{text}</option>)}
          </Auswahl>
        </Feld>
        {k.entgelt_hinweise.map((hinweis, i) => <Hinweis key={i} art="warnung">{hinweis}</Hinweis>)}
        {aendern.isError ? <Hinweis art="fehler">{aendern.error.message}</Hinweis> : null}
        <div className="flex flex-col gap-1">
          <span className="text-[12.5px] text-muted">{k.aktiv ? "Ein inaktives Konto bleibt mit seinen Umsätzen erhalten, wird aber ausgegraut." : "Das Konto ist inaktiv."}</span>
          <Button className="self-start" groesse="klein" variante="leise" disabled={aendern.isPending}
            onClick={() => aendern.mutate({ id: k.id, body: { aktiv: !k.aktiv } })}>{k.aktiv ? "Konto deaktivieren" : "Konto aktivieren"}</Button>
        </div>
      </div>
    </Dialog>
  );
}

function KontoAnlegen({ schliessen, angelegt }: { schliessen: () => void; angelegt: (id: number) => void }) {
  const anlegen = useBankkontoAnlegen();
  const eigentuemer = useEigentuemer();
  const [w, setW] = useState({ name: "", iban: "", bank: "", art: "objekt" });
  const [inhaber, setInhaber] = useState<number[]>([]);
  return (
    <Dialog offen titel="Neues Bankkonto" beiSchliessen={schliessen} schliessenGesperrt={anlegen.isPending}>
      <form className="flex flex-col gap-2" aria-label="Bankkonto anlegen" onSubmit={async (e) => {
        e.preventDefault();
        if (anlegen.isPending) return;  // schneller Doppelklick vor dem nächsten Rendern
        const k = await anlegen.mutateAsync({ name: w.name.trim(), iban: w.iban.trim() || null, bank: w.bank.trim() || null, art: w.art as "objekt" | "gemischt", inhaber_ids: inhaber }).catch(() => undefined);
        if (k) angelegt(k.id);
      }}>
        <Feld label="Name"><Eingabe value={w.name} onChange={(e) => setW({ ...w, name: e.target.value })} placeholder="z. B. Mietkonto Volksbank" /></Feld>
        <Feld label="IBAN" hinweis="optional, wird maskiert angezeigt"><Eingabe value={w.iban} onChange={(e) => setW({ ...w, iban: e.target.value })} autoComplete="off" /></Feld>
        <Feld label="Bank" hinweis="optional"><Eingabe value={w.bank} onChange={(e) => setW({ ...w, bank: e.target.value })} /></Feld>
        <Feld label="Art">
          <Auswahl value={w.art} onChange={(e) => setW({ ...w, art: e.target.value })}>
            {ARTEN.map(([a, n]) => <option key={a} value={a}>{n}</option>)}
          </Auswahl>
        </Feld>
        <InhaberWahl eigentuemer={eigentuemer.data ?? []} gewaehlt={inhaber} setze={setInhaber} legende="Kontoinhaber" />
        {anlegen.isError ? <Hinweis art="fehler">{anlegen.error.message}</Hinweis> : null}
        <div className="flex justify-end gap-2">
          <Button type="button" variante="leise" onClick={schliessen} disabled={anlegen.isPending}>Abbrechen</Button>
          <Button type="submit" disabled={!w.name.trim() || anlegen.isPending}>Konto anlegen</Button>
        </div>
      </form>
    </Dialog>
  );
}

// Kontoinhaber: meist die Eigentümer der Einheiten, aber frei wählbar; auch mehrere.
function InhaberWahl({ eigentuemer, gewaehlt, setze, legende }: { eigentuemer: { id: number; name: string }[]; gewaehlt: number[]; setze: (ids: number[]) => void; legende: string }) {
  if (!eigentuemer.length) return <span className="text-[12.5px] text-muted">Kontoinhaber: zuerst Eigentümer anlegen (am Objekt).</span>;
  return (
    <fieldset className="m-0 flex flex-wrap gap-x-3 gap-y-1 border-0 p-0">
      <legend className="mb-1 text-[12.5px] text-muted">{legende} – meist die Eigentümer, optional</legend>
      {eigentuemer.map((e) => (
        <label key={e.id} className="flex items-center gap-1.5 text-[13px]">
          <input type="checkbox" checked={gewaehlt.includes(e.id)} onChange={() => setze(gewaehlt.includes(e.id) ? gewaehlt.filter((x) => x !== e.id) : [...gewaehlt, e.id])} /> {e.name}
        </label>
      ))}
    </fieldset>
  );
}

type Bankdatei = {
  id: number;
  datei: File;
  vorschau?: BankVorschau;
  profil?: BankProfil;
  auslassen: boolean;
  trotzdem: number[];
  fehler?: string;
  lauf?: BankImportLauf;
};

function Import({ konto, nachImport }: { konto: Bankkonto; nachImport: (laufId: number | null) => void }) {
  const { mutateAsync: vorschauAnfragen } = useBankVorschau();
  const { dateiImportieren, bankdatenAktualisieren } = useBankImport();
  const [dateien, setDateien] = useState<Bankdatei[]>([]);
  const [phase, setPhase] = useState<"vorschau" | "import" | null>(null);
  const naechsteId = useRef(0);
  const dateiformateId = useId();
  const offen = dateien.filter((datei) => !datei.lauf);
  const importbereit = offen.every(({ vorschau, profil, auslassen, fehler }) =>
    !fehler && vorschau && profil === vorschau.profil && (vorschau.fehler === 0 || auslassen));

  function aktualisieren(id: number, aenderung: Partial<Bankdatei>) {
    setDateien((liste) => liste.map((eintrag) => eintrag.id === id ? { ...eintrag, ...aenderung } : eintrag));
  }

  async function pruefen(liste: Bankdatei[]) {
    setPhase("vorschau");
    for (const { id, datei, profil } of liste) {
      try {
        const vorschau = await vorschauAnfragen({ kontoId: konto.id, datei, profil });
        aktualisieren(id, { vorschau, profil: vorschau.profil, auslassen: false, trotzdem: [], fehler: undefined });
      } catch (fehler) {
        aktualisieren(id, {
          fehler: `Vorschau fehlgeschlagen.${fehler instanceof Error ? ` ${fehler.message}` : ""}`,
        });
      }
    }
    setPhase(null);
  }

  async function importieren() {
    setPhase("import");
    // Jede Datei wird erst nach dem vorherigen Import geprüft und gespeichert. So sieht
    // die Dublettenprüfung auch Umsätze aus früheren Dateien dieser Auswahl.
    const laeufe: number[] = [];
    for (const { id, datei, vorschau, auslassen, trotzdem } of offen) {
      if (!vorschau) continue;
      try {
        const lauf = await dateiImportieren({ kontoId: konto.id, datei, profil: vorschau.profil, fehlerhafteAuslassen: auslassen, dubletten: trotzdem });
        aktualisieren(id, { lauf, fehler: undefined, vorschau: undefined });
        laeufe.push(lauf.id);
      } catch (fehler) {
        // Vor einem erneuten Import gegen den aktuellen Datenbestand prüfen, etwa wenn die Antwort verloren ging.
        aktualisieren(id, {
          vorschau: undefined, auslassen: false, trotzdem: [],
          fehler: `Import fehlgeschlagen. ${fehler instanceof Error ? fehler.message : "Bitte erneut prüfen."}`,
        });
      }
    }
    bankdatenAktualisieren();
    setPhase(null);
    // Nach erfolgreichem Import die Sammelprüfung öffnen: bei genau einem Lauf nur diesen,
    // bei mehreren Dateien alle offenen Umsätze des Kontos (ohne importlauf_id)
    if (laeufe.length === 1) nachImport(laeufe[0]);
    else if (laeufe.length > 1) nachImport(null);
  }

  const anzahl = (offen[0]?.vorschau?.neu ?? 0) + (offen[0]?.trotzdem.length ?? 0);

  return (
    <Panel titel={`Import in „${konto.name}“`}>
      <div className="flex flex-col gap-3 px-4 pb-4">
        <label className={`inline-flex h-9 items-center self-start rounded-lg border border-line px-3 text-sm focus-within:ring-2 focus-within:ring-accent ${phase ? "opacity-60" : "cursor-pointer hover:bg-raised"}`}>
          Kontoauszüge auswählen
          {/* Kein accept-Filter: Banken liefern MT940 u. a. als .sta, .940, .mta oder ohne Endung; das Backend
              erkennt CAMT, MT940 und CSV am Inhalt (app/services/bankformate.py::erkennen). */}
          <input type="file" multiple className="sr-only" aria-describedby={dateiformateId}
            disabled={phase !== null} onChange={(e) => {
              const auswahl = Array.from(e.currentTarget.files ?? []).map((datei): Bankdatei => ({
                id: naechsteId.current++, datei, auslassen: false, trotzdem: [],
              }));
              e.currentTarget.value = "";
              if (!auswahl.length) return;
              setDateien(auswahl);
              void pruefen(auswahl);
            }} />
        </label>
        <p id={dateiformateId} className="m-0 text-[12.5px] text-muted">CAMT (XML oder ZIP), MT940 (z. B. .sta, .940, .mta) oder CSV aus dem Online-Banking, höchstens 10 MiB je Datei. Das Format wird am Inhalt erkannt, die Dateiendung spielt keine Rolle.</p>
        {phase ? <p role="status" className="m-0 text-sm text-muted">{phase === "vorschau" ? "Vorschau wird geladen …" : "Kontoauszüge werden importiert …"}</p> : null}
        {offen.length > 1 ? <p className="m-0 text-sm text-muted">Öffne die Vorschau über den Dateinamen. Beim Import werden Dubletten je Datei erneut geprüft.</p> : null}
        {dateien.length ? (
          <ul aria-label="Ausgewählte Kontoauszüge" className="m-0 flex list-none flex-col gap-2 p-0">
            {dateien.map((eintrag) => (
              <li key={eintrag.id} className="flex min-w-0 flex-col gap-2 rounded-lg border border-line p-3 text-sm">
                {eintrag.vorschau && eintrag.profil ? (
                  <details open={dateien.length === 1 || undefined}>
                    <summary className="cursor-pointer break-all font-semibold">
                      {eintrag.datei.name}<span className="font-normal text-muted">
                        {eintrag.profil !== eintrag.vorschau.profil ? " · Vorschau aktualisieren" : ` · ${eintrag.vorschau.neu} neu, ${eintrag.vorschau.dubletten} mögliche Dubletten, ${eintrag.vorschau.fehler} fehlerhaft`}
                      </span>
                    </summary>
                    <DateiVorschau v={eintrag.vorschau} profil={eintrag.profil} auslassen={eintrag.auslassen} trotzdem={eintrag.trotzdem}
                      beschaeftigt={phase !== null} pruefen={() => void pruefen([eintrag])} setze={(aenderung) => aktualisieren(eintrag.id, aenderung)} />
                  </details>
                ) : <span className="break-all font-semibold">{eintrag.datei.name}</span>}
                {eintrag.fehler ? <Hinweis art="fehler">{eintrag.fehler}</Hinweis> : null}
                {eintrag.lauf ? <ImportErgebnis lauf={eintrag.lauf} /> : dateien.length > 1 || (eintrag.fehler && !eintrag.vorschau) ? (
                  <div className="flex flex-wrap gap-2">
                    {eintrag.fehler && !eintrag.vorschau ? <Button groesse="klein" disabled={phase !== null} onClick={() => void pruefen([eintrag])}>Vorschau erneut prüfen</Button> : null}
                    {dateien.length > 1 ? (
                      <Button variante="leise" groesse="klein" disabled={phase !== null} aria-label={`${eintrag.datei.name} aus der Auswahl entfernen`}
                        onClick={() => setDateien((liste) => liste.filter((datei) => datei.id !== eintrag.id))}>Aus Auswahl entfernen</Button>
                    ) : null}
                  </div>
                ) : null}
              </li>
            ))}
          </ul>
        ) : null}
        {offen.length && offen.some((datei) => datei.vorschau) ? (
          <Button variante="primaer" className="self-start" disabled={phase !== null || !importbereit} onClick={() => void importieren()}>
            {dateien.length === 1 ? (anzahl === 1 ? "1 Umsatz importieren" : `${anzahl} Umsätze importieren`) : (offen.length === 1 ? "1 Datei importieren" : `${offen.length} Dateien importieren`)}
          </Button>
        ) : null}
      </div>
    </Panel>
  );
}

function ImportErgebnis({ lauf }: { lauf: BankImportLauf }) {
  const importiert = lauf.importiert === 1 ? "1 Umsatz importiert" : `${lauf.importiert} Umsätze importiert`;
  const dubletten = lauf.dubletten === 1 ? "1 Dublette übersprungen" : `${lauf.dubletten} Dubletten übersprungen`;
  const fehler = lauf.fehler === 1 ? "1 fehlerhafte Zeile ausgelassen" : `${lauf.fehler} fehlerhafte Zeilen ausgelassen`;
  return (
    <Hinweis art="erfolg">
      {[importiert, ...(lauf.dubletten ? [dubletten] : []), ...(lauf.fehler ? [fehler] : [])].join(", ")}.
    </Hinweis>
  );
}

function DateiVorschau({ v, profil, auslassen, trotzdem, beschaeftigt, pruefen, setze }: {
  v: BankVorschau;
  profil: BankProfil;
  auslassen: boolean;
  trotzdem: number[];
  beschaeftigt: boolean;
  pruefen: () => void;
  setze: (aenderung: Pick<Partial<Bankdatei>, "profil" | "auslassen" | "trotzdem">) => void;
}) {
  return (
    <fieldset disabled={beschaeftigt} className="m-0 mt-3 flex min-w-0 flex-col gap-3 border-0 p-0">
      {profil.format === "csv" ? (
        <>
          <ProfilEditor profil={profil} spalten={v.spalten} setze={(profil) => setze({ profil })} />
          <Button className="self-start" onClick={pruefen}>Vorschau aktualisieren</Button>
          {profil !== v.profil ? <p className="m-0 text-sm text-muted">Aktualisiere die Vorschau nach der Änderung der Spaltenzuordnung oder des Formats.</p> : null}
        </>
      ) : <p className="m-0 text-[13px] text-muted">Format erkannt: {profil.format === "camt" ? "CAMT (ISO 20022)" : "MT940"} – fester Aufbau, keine Spaltenzuordnung nötig.</p>}
      {v.hinweise.map((h) => <Hinweis key={h} art="warnung">{h}</Hinweis>)}
      <div className="grid grid-cols-[repeat(auto-fit,minmax(140px,1fr))] gap-3 text-sm" role="group" aria-label="Vorschau">
        <Zahl label="Umsätze in der Datei" wert={String(v.zeilen_gesamt)} />
        <Zahl label="neu" wert={String(v.neu)} />
        <Zahl label="mögliche Dubletten" wert={String(v.dubletten)} />
        <Zahl label="fehlerhaft" wert={String(v.fehler)} />
        <Zahl label="Eingänge (neu)" wert={<Betrag wert={v.eingang} waehrung />} />
        <Zahl label="Ausgänge (neu)" wert={<Betrag wert={v.ausgang} waehrung />} />
        <Zahl label="Zeitraum" wert={v.von && v.bis ? <><Datum iso={v.von} /> – <Datum iso={v.bis} /></> : "–"} />
      </div>
      {v.datei_bereits_importiert ? <Hinweis art="warnung">Diese Datei wurde für dieses Konto schon importiert. Bereits vorhandene Umsätze werden nicht doppelt übernommen.</Hinweis> : null}
      <VorschauTabelle v={v} trotzdem={trotzdem} umschalten={(n) => setze({ trotzdem: trotzdem.includes(n) ? trotzdem.filter((x) => x !== n) : [...trotzdem, n] })} />
      {v.fehler > 0 ? (
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={auslassen} onChange={(e) => setze({ auslassen: e.target.checked })} />
          {v.fehler} fehlerhafte Zeile(n) auslassen
        </label>
      ) : null}
    </fieldset>
  );
}

function Zahl({ label, wert }: { label: string; wert: ReactNode }) {
  return <div className="flex flex-col gap-0.5"><span className="text-[12.5px] text-muted">{label}</span><span className="font-mono">{wert}</span></div>;
}

function ProfilEditor({ profil, spalten, setze }: { profil: BankProfil; spalten: string[]; setze: (p: BankProfil) => void }) {
  const feld = (f: string, wert: string) => {
    const neu = { ...profil.spalten };
    if (wert) neu[f] = wert; else delete neu[f];
    setze({ ...profil, spalten: neu });
  };
  return (
    <details className="rounded-lg border border-line px-3 py-2" open={!profil.spalten.buchungstag || !(profil.spalten.betrag || (profil.spalten.soll && profil.spalten.haben))}>
      <summary className="cursor-pointer text-sm">Format und Spaltenzuordnung (erkannt – bitte prüfen)</summary>
      <div className="mt-3 grid grid-cols-[repeat(auto-fit,minmax(170px,1fr))] gap-3">
        <Feld label="Zeichensatz">
          <Auswahl value={profil.zeichensatz} onChange={(e) => setze({ ...profil, zeichensatz: e.target.value as BankProfil["zeichensatz"] })}>
            <option value="utf-8">UTF-8</option><option value="cp1252">Windows-1252</option><option value="iso-8859-1">ISO-8859-1</option>
          </Auswahl>
        </Feld>
        <Feld label="Trennzeichen">
          <Auswahl value={profil.trennzeichen} onChange={(e) => setze({ ...profil, trennzeichen: e.target.value as BankProfil["trennzeichen"] })}>
            <option value=";">Semikolon</option><option value=",">Komma</option><option value={"\t"}>Tabulator</option>
          </Auswahl>
        </Feld>
        <Feld label="Kopfzeile" hinweis="Zeilennummer der Spaltennamen">
          <Eingabe inputMode="numeric" value={String(profil.kopfzeile + 1)} onChange={(e) => { const n = parseInt(e.target.value, 10); if (n >= 1) setze({ ...profil, kopfzeile: n - 1 }); }} />
        </Feld>
        <Feld label="Datumsformat">
          <Auswahl value={profil.datumsformat} onChange={(e) => setze({ ...profil, datumsformat: e.target.value as BankProfil["datumsformat"] })}>
            <option value="TT.MM.JJJJ">TT.MM.JJJJ</option><option value="TT.MM.JJ">TT.MM.JJ</option><option value="JJJJ-MM-TT">JJJJ-MM-TT</option>
          </Auswahl>
        </Feld>
        <Feld label="Beträge">
          <Auswahl value={profil.dezimal} onChange={(e) => setze({ ...profil, dezimal: e.target.value as BankProfil["dezimal"] })}>
            <option value="komma">1.234,56</option><option value="punkt">1,234.56</option>
          </Auswahl>
        </Feld>
        {FELDER.map(([f, name]) => (
          <Feld key={f} label={name}>
            <Auswahl value={profil.spalten[f] ?? ""} onChange={(e) => feld(f, e.target.value)}>
              <option value="">–</option>
              {spalten.map((s) => <option key={s} value={s}>{s}</option>)}
            </Auswahl>
          </Feld>
        ))}
      </div>
      <p className="m-0 mt-2 text-[12.5px] text-muted">Eine Transaktions-ID nur zuordnen, wenn sie je Umsatz eindeutig ist – Mandats- oder End-to-End-Referenzen sind es nicht.</p>
    </details>
  );
}

function VorschauTabelle({ v, trotzdem, umschalten }: { v: BankVorschau; trotzdem: number[]; umschalten: (n: number) => void }) {
  type Z = BankVorschau["zeilen"][number];
  const spalten: Spalte<Z>[] = [
    { kopf: "Zeile", breite: "56px", zelle: (z) => <span className="font-mono text-muted">{z.quellzeile}</span> },
    { kopf: "Buchungstag", breite: "minmax(96px, 0.8fr)", zelle: (z) => (z.buchungstag ? <Datum iso={z.buchungstag} /> : "–") },
    { kopf: "Gegenseite · Zweck", breite: "minmax(220px, 3fr)", zelle: (z) => (
      <span className="flex flex-col">
        <span>{z.gegenpartei ?? "–"}</span>
        <span className="text-[12.5px] text-muted">{z.verwendungszweck}</span>
        {z.fehler.length ? <span className="text-[12.5px] text-danger">{z.fehler.join(" · ")}</span> : null}
        {z.hinweis ? <span className="text-[12.5px] text-warn">{z.hinweis}</span> : null}
      </span>
    ) },
    { kopf: "Betrag", breite: "minmax(100px, 1fr)", rechts: true, zelle: (z) => (z.betrag === null || z.betrag === undefined ? "–" : <Betrag wert={z.betrag} />) },
    { kopf: "Status", breite: "minmax(150px, 1.2fr)", zelle: (z) => z.status === "fehler" ? <StatusAnzeige status="ueberfaellig">fehlerhaft</StatusAnzeige>
      : z.status === "dublette" ? (
        <label className="flex items-center gap-1.5 text-[13px]">
          <input type="checkbox" checked={trotzdem.includes(z.quellzeile)} disabled={!!z.bank_id} onChange={() => umschalten(z.quellzeile)} aria-label={`Zeile ${z.quellzeile} trotzdem übernehmen`} />
          {z.bank_id ? "schon importiert" : "Dublette? trotzdem übernehmen"}
        </label>
      ) : <StatusAnzeige status="bezahlt">neu</StatusAnzeige> },
  ];
  return (
    <div className="flex flex-col gap-1">
      {v.zeilen.length < v.zeilen_gesamt ? <span className="text-[12.5px] text-muted">Angezeigt: {v.zeilen.length} von {v.zeilen_gesamt} Zeilen (fehlerhafte und mögliche Dubletten immer).</span> : null}
      <Tabelle spalten={spalten} zeilen={v.zeilen} schluessel={(z) => z.quellzeile} mindestbreite={720} />
    </div>
  );
}

const STATUS_TEXT: Record<string, string> = { offen: "nicht zugeordnet", teilweise: "teilweise zugeordnet", zugeordnet: "zugeordnet" };
const SEITENGROESSE = 100;

function Umsaetze({ konto, offenId, setOffenId, sammelPruefen }: {
  konto: Bankkonto; offenId: number | null; setOffenId: (id: number | null) => void; sammelPruefen: (laufId: number | null) => void;
}) {
  const [suchparameter, setSuchparameter] = useSearchParams();
  const seite = Math.max(1, Number.parseInt(suchparameter.get("seite") ?? "1", 10) || 1);
  const status = suchparameter.get("status") ?? "offen_teilweise";
  const suche = suchparameter.get("suche") ?? "";
  const von = suchparameter.get("von") ?? "";
  const bis = suchparameter.get("bis") ?? "";
  const [sucheEingabe, setSucheEingabe] = useState(suche);
  const abgleich = useBankAbgleich(konto.id);
  const laeufe = useBankimporte(konto.id);
  const filter = { status: status === "alle" ? "" : status, suche, von, bis };
  const umsaetze = useBankumsaetze(konto.id, { ...filter, limit: SEITENGROESSE + 1, skip: (seite - 1) * SEITENGROESSE });
  const liste = (umsaetze.data ?? []).slice(0, SEITENGROESSE);
  const weitereSeite = (umsaetze.data?.length ?? 0) > SEITENGROESSE;
  const offenZahl = abgleich.data ? abgleich.data.offen_anzahl + abgleich.data.teilweise_anzahl : 0;

  const seiteSetzen = (neu: number) => {
    const naechste = new URLSearchParams(suchparameter);
    if (neu > 1) naechste.set("seite", String(neu)); else naechste.delete("seite");
    setSuchparameter(naechste);
  };
  const filterSetzen = (aenderung: Record<string, string>) => {
    const naechste = new URLSearchParams(suchparameter);
    for (const [schluessel, wert] of Object.entries(aenderung)) {
      if (wert) naechste.set(schluessel, wert); else naechste.delete(schluessel);
    }
    naechste.delete("seite");
    setSuchparameter(naechste);
  };

  useEffect(() => setSucheEingabe(suche), [suche]);
  useEffect(() => {
    const t = setTimeout(() => {
      if (sucheEingabe === suche) return;
      const naechste = new URLSearchParams(suchparameter);
      if (sucheEingabe) naechste.set("suche", sucheEingabe); else naechste.delete("suche");
      naechste.delete("seite");
      setSuchparameter(naechste);
    }, 300);
    return () => clearTimeout(t);
  }, [sucheEingabe, suche, suchparameter, setSuchparameter]);
  const geseheneSeiten = useRef(new Set<string>());
  useEffect(() => {
    if (!umsaetze.data) return;
    const schluessel = [konto.id, filter.status, suche, von, bis, seite].join("|");
    if (umsaetze.data.length > 0) geseheneSeiten.current.add(schluessel);
    else if (seite > 1 && geseheneSeiten.current.has(schluessel)) {
      const naechste = new URLSearchParams(suchparameter);
      if (seite - 1 > 1) naechste.set("seite", String(seite - 1)); else naechste.delete("seite");
      setSuchparameter(naechste);
    }
  }, [umsaetze.data, seite, konto.id, filter.status, suche, von, bis, suchparameter, setSuchparameter]);

  const zeile = liste.findIndex((u) => u.id === offenId);
  const naechsterAufSeite = zeile >= 0 ? liste.slice(zeile + 1).find((u) => u.status !== "zugeordnet") : undefined;
  const naechsteSeiteLaden = offenId !== null && !naechsterAufSeite && weitereSeite;
  const naechsteSeite = useBankumsaetze(konto.id, { ...filter, limit: SEITENGROESSE, skip: seite * SEITENGROESSE, enabled: naechsteSeiteLaden });
  const naechsterAufNaechsterSeite = naechsteSeiteLaden ? naechsteSeite.data?.find((u) => u.status !== "zugeordnet") : undefined;
  const weiter = naechsterAufSeite
    ? () => setOffenId(naechsterAufSeite.id)
    : naechsterAufNaechsterSeite
      ? () => { seiteSetzen(seite + 1); setOffenId(naechsterAufNaechsterSeite.id); }
      : undefined;
  const spalten: Spalte<BankUmsatz>[] = [
    { kopf: "Buchungstag", breite: "minmax(96px, 0.8fr)", zelle: (u) => <Datum iso={u.buchungstag} /> },
    { kopf: "Gegenseite · Zweck", breite: "minmax(240px, 3fr)", zelle: (u) => (
      <span className="flex flex-col">
        <span>{u.gegenpartei ?? "–"}</span>
        <span className="text-[12.5px] text-muted">{u.verwendungszweck}</span>
        {u.hinweis ? <span className="text-[12.5px] text-warn">{u.hinweis}</span> : null}
      </span>
    ) },
    { kopf: "Betrag", breite: "minmax(100px, 1fr)", rechts: true, zelle: (u) => <Betrag wert={u.betrag} className={u.betrag < 0 ? "text-danger" : undefined} /> },
    {
      kopf: "Status",
      breite: "minmax(170px, 1.1fr)",
      zelle: (u) => (
        <span className="flex items-center gap-2">
          <span className={`text-[13px] ${u.status === "zugeordnet" ? "text-ok" : "text-muted"}`}>{STATUS_TEXT[u.status] ?? u.status}</span>
          <Button groesse="klein" variante={u.status === "zugeordnet" ? "leise" : "sekundaer"} onClick={() => setOffenId(u.id)} aria-label={`Umsatz vom ${u.buchungstag} ${u.status === "zugeordnet" ? "ansehen" : "zuordnen"}`}>
            {u.status === "zugeordnet" ? "Ansehen" : "Zuordnen"}
          </Button>
        </span>
      ),
    },
  ];
  return (
    <Panel titel="Umsätze" aktionen={
      <span className="flex flex-wrap items-center gap-2">
        <Button groesse="klein" variante="sekundaer" disabled={!offenZahl} onClick={() => sammelPruefen(null)}>
          Vorschläge prüfen ({offenZahl})
        </Button>
        <span className="text-[12.5px] text-muted">{offenZahl} {offenZahl === 1 ? "Umsatz" : "Umsätze"} nicht oder teilweise zugeordnet</span>
      </span>
    }>
      <div className="flex flex-wrap items-end gap-3 border-b border-line px-4 py-3" role="group" aria-label="Bankumsätze filtern">
        <Feld label="Status">
          <Auswahl value={status} onChange={(e) => filterSetzen({ status: e.target.value === "offen_teilweise" ? "" : e.target.value })}>
            <option value="offen_teilweise">nicht oder teilweise zugeordnet</option>
            <option value="alle">alle</option>
            <option value="offen">nicht zugeordnet</option>
            <option value="teilweise">teilweise zugeordnet</option>
            <option value="zugeordnet">zugeordnet</option>
          </Auswahl>
        </Feld>
        <Feld label="Suche" hinweis="Gegenseite, Verwendungszweck, IBAN oder Betrag (z. B. 1.234,56)">
          <Eingabe value={sucheEingabe} onChange={(e) => setSucheEingabe(e.target.value)} placeholder="z. B. Miete, IBAN oder 850,00" />
        </Feld>
        <Feld label="Von"><Eingabe type="date" value={von} onChange={(e) => filterSetzen({ von: e.target.value })} /></Feld>
        <Feld label="Bis"><Eingabe type="date" value={bis} onChange={(e) => filterSetzen({ bis: e.target.value })} /></Feld>
      </div>
      {umsaetze.isPending ? <Laden /> : umsaetze.isError ? <FehlerAnzeige fehler={umsaetze.error} erneut={() => umsaetze.refetch()} /> : (
        <Tabelle spalten={spalten} zeilen={liste} schluessel={(u) => u.id}
          leer={suche || von || bis || (status !== "offen_teilweise" && status !== "alle") ? "Keine Umsätze für diese Filter." : "Noch keine Umsätze importiert."}
          mindestbreite={680} />
      )}
      {(seite > 1 || weitereSeite) && (
        <nav aria-label="Bankumsätze umblättern" className="flex items-center justify-between border-t border-line p-3">
          <Button variante="leise" groesse="klein" disabled={seite <= 1} onClick={(e) => { seiteSetzen(seite - 1); zumListenanfang(e.currentTarget); }}>Zurück</Button>
          <span className="text-sm text-muted">Umsätze {(seite - 1) * SEITENGROESSE + 1}–{(seite - 1) * SEITENGROESSE + liste.length}</span>
          <Button variante="leise" groesse="klein" disabled={!weitereSeite} onClick={(e) => { seiteSetzen(seite + 1); zumListenanfang(e.currentTarget); }}>Weiter</Button>
        </nav>
      )}
      <BankZuordnungDialog umsatzId={offenId} schliessen={() => setOffenId(null)} weiter={weiter} />
      {laeufe.data?.length ? (
        <p className="m-0 px-4 py-3 text-[12.5px] text-muted">
          Letzte Importe: {laeufe.data.slice(0, 3).map((l) => `${new Date(l.zeitpunkt).toLocaleDateString("de-DE")} ${l.dateiname ?? ""} (${l.importiert} neu)`).join(" · ")}
        </p>
      ) : null}
    </Panel>
  );
}

// Kontoabgleich: Summen je Ziel, offene Umsätze, Saldolücken; Bestätigung nur, wenn vollständig.
function Abgleich({ konto }: { konto: Bankkonto }) {
  const a = useBankAbgleich(konto.id);
  const setzen = useBankAbgleichSetzen();
  const [bis, setBis] = useState("");
  return (
    <Panel titel="Kontoabgleich" aktionen={<a className="text-[13px] text-accent-text underline" href={`/api/bankumsaetze/export.csv?bankkonto_id=${konto.id}`}>Export (CSV)</a>}>
      <div className="flex flex-col gap-3 px-4 pb-4 text-sm">
        {a.isPending ? <Laden /> : a.isError ? <FehlerAnzeige fehler={a.error} erneut={() => a.refetch()} /> : a.data ? (
          <>
            <div className="grid grid-cols-[repeat(auto-fit,minmax(140px,1fr))] gap-3" role="group" aria-label="Abgleich">
              <Zahl label="Umsätze" wert={String(a.data.anzahl)} />
              <Zahl label="Eingänge" wert={<Betrag wert={a.data.eingang} waehrung />} />
              <Zahl label="Ausgänge" wert={<Betrag wert={a.data.ausgang} waehrung />} />
              <Zahl label="nicht zugeordnet" wert={`${a.data.offen_anzahl + a.data.teilweise_anzahl}`} />
              {a.data.erster_saldo !== null && a.data.erster_saldo !== undefined ? <Zahl label="Saldo Anfang / Ende" wert={<><Betrag wert={a.data.erster_saldo} /> / <Betrag wert={a.data.letzter_saldo} /></>} /> : null}
            </div>
            {a.data.je_ziel.length ? (
              <ul className="m-0 list-none p-0 text-[13px]" aria-label="Summen je Zuordnung">
                {a.data.je_ziel.map((z) => <li key={z.ziel} className="flex justify-between border-t border-line-soft py-1"><span>{zielText(z.ziel)} ({z.anzahl})</span><Betrag wert={z.betrag} /></li>)}
              </ul>
            ) : null}
            {a.data.saldo_luecken.map((l) => (
              <Hinweis key={l.umsatz_id} art="warnung">Saldolücke vor dem Umsatz vom <Datum iso={l.buchungstag} />: erwartet wurde ein Saldo von <Betrag wert={l.saldo_vorher_erwartet} waehrung />. Vermutlich fehlen Umsätze – bitte den Auszug dieses Zeitraums importieren.</Hinweis>
            ))}
            {a.data.gruende.length ? <span className="text-[12.5px] text-muted">{a.data.gruende.join(" ")}</span> : null}
            <span className="text-[13px]">{konto.abgeglichen_bis ? <>Abgeglichen bis <Datum iso={konto.abgeglichen_bis} />. Umsätze bis dahin sind gesperrt.</> : "Noch kein Abgleich bestätigt."}</span>
            <div className="flex flex-wrap items-end gap-2">
              <Feld label="Abgleich bestätigen bis" hinweis="nur ohne offene Umsätze und Saldolücken bis zu diesem Tag">
                <Eingabe type="date" value={bis} onChange={(e) => setBis(e.target.value)} />
              </Feld>
              <Button disabled={!bis || setzen.isPending} onClick={() => setzen.mutate({ id: konto.id, bis })}>Bestätigen</Button>
              {konto.abgeglichen_bis ? <Button variante="leise" disabled={setzen.isPending} onClick={() => setzen.mutate({ id: konto.id, bis: null })}>Abgleich zurücknehmen</Button> : null}
            </div>
            {setzen.isError ? <Hinweis art="fehler">{setzen.error.message}</Hinweis> : null}
          </>
        ) : null}
      </div>
    </Panel>
  );
}
