// Tilgungsersatz am Darlehen: Verträge, aus denen das Darlehen am Ende abgelöst wird, mit Beiträgen und Vertragswert.
import { useState } from "react";
import { Auswahl, Betrag, BetragEingabe, Button, Datum, Dialog, Eingabe, FehlerAnzeige, Feld, Hinweis, Laden } from "../design";
import { formatDatum, formatEUR } from "../design/format";
import {
  ERSATZ_ARTEN, ERSATZ_TURNUS, ERSATZ_ZAHLUNGEN, ersatzText, useErsatzBeitraegeNachtragen, useErsatzLoeschen, useErsatzWertSetzen,
  useErsatzZahlungAnlegen, useTilgungsersatz, useTilgungsersatzSpeichern,
} from "../api/tilgungsersatz";
import type { Tilgungsersatz as Vertrag, TilgungsersatzIn, TilgungsersatzZahlungsart } from "../api/tilgungsersatz";
import { betragAlsText, heute, parseBetrag } from "../lib/zahlen";

const TAGE_DOPPELT = 15;
const ZAHLUNGEN_KURZ = 6;

/** Vertragswerte aller Verträge neben der Restschuld; nur, wenn zu jedem Vertrag ein Wert erfasst ist. */
export function ErsatzKennzahlen({ darlehenId, restschuld }: { darlehenId: number; restschuld: number | null | undefined }) {
  const vertraege = useTilgungsersatz(darlehenId).data ?? [];
  const werte = vertraege.map((t) => t.wert);
  if (!werte.some((w) => w != null)) return null;
  const summe = werte.reduce<number>((s, w) => s + (w ?? 0), 0);
  const vollstaendig = werte.every((w) => w != null);
  return <>
    <div className="flex flex-col"><span className="text-[12.5px] text-muted">Vertragswert Tilgungsersatz{vollstaendig ? "" : " (unvollständig)"}</span><Betrag wert={summe} waehrung /></div>
    {restschuld != null ? <div className="flex flex-col">
      <span className="text-[12.5px] text-muted">Restschuld abzüglich Vertragswert</span><Betrag wert={restschuld - summe} waehrung />
    </div> : null}
  </>;
}

export function Tilgungsersatz({ darlehenId }: { darlehenId: number }) {
  const liste = useTilgungsersatz(darlehenId);
  const [dialog, setDialog] = useState<Vertrag | "neu" | null>(null);
  return <section aria-label="Tilgungsersatz" className="flex flex-col gap-2">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="m-0 text-[13px] font-semibold">Tilgungsersatz <span className="font-normal text-muted">(z. B. eine Rentenversicherung, die das Darlehen am Ende ablöst)</span></h3>
      <Button groesse="klein" onClick={() => setDialog("neu")}>Vertrag erfassen</Button>
    </div>
    {liste.isPending ? <Laden /> : liste.isError ? <FehlerAnzeige fehler={liste.error} erneut={() => void liste.refetch()} /> : liste.data.length ? <>
      <p className="m-0 text-[13px] text-muted">
        Beiträge mindern den Cashflow, aber weder die Restschuld noch die Mieteinkünfte in der Anlage V. Der Vertragswert steht neben der Restschuld, die Beleihung bleibt unverändert.
      </p>
      <ul className="m-0 flex list-none flex-col gap-2 p-0" aria-label="Verträge zum Tilgungsersatz">
        {liste.data.map((t) => <VertragZeile key={t.id} t={t} bearbeiten={() => setDialog(t)} />)}
      </ul>
    </> : <p className="m-0 text-[13px] text-muted">
      Kein Vertrag erfasst. Lege je Vertrag einen Eintrag an, wenn statt der Tilgung Beiträge in eine Versicherung fließen.
    </p>}
    {dialog ? <VertragDialog darlehenId={darlehenId} vertrag={dialog === "neu" ? undefined : dialog} schliessen={() => setDialog(null)} /> : null}
  </section>;
}

function VertragZeile({ t, bearbeiten }: { t: Vertrag; bearbeiten: () => void }) {
  const [offen, setOffen] = useState(false);
  return <li className="rounded-lg border border-line-soft p-3 text-sm">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <button type="button" aria-expanded={offen} onClick={() => setOffen(!offen)} className="flex min-w-0 flex-col items-start bg-transparent p-0 text-left text-ink">
        <span className="break-words font-semibold underline decoration-line underline-offset-2">{t.anbieter}</span>
        <span className="text-[12.5px] text-muted">
          {ERSATZ_ARTEN[t.art]}{t.vertragsnummer ? ` · ${t.vertragsnummer}` : ""} · {formatEUR(t.beitrag)} {ERSATZ_TURNUS[t.turnus]}{t.beitrag_bis ? ` bis ${formatDatum(t.beitrag_bis)}` : ""}
        </span>
      </button>
      <span className="flex gap-2">
        <Button groesse="klein" variante="leise" onClick={() => setOffen(!offen)}>{offen ? "Zuklappen" : "Zahlungen und Werte"}</Button>
        <Button groesse="klein" variante="leise" onClick={bearbeiten}>Bearbeiten</Button>
      </span>
    </div>
    <dl className="m-0 mt-2 grid grid-cols-[repeat(auto-fit,minmax(150px,1fr))] gap-3 [&_dd]:m-0 [&_dt]:text-[12.5px] [&_dt]:text-muted">
      <div><dt>Eingezahlt</dt><dd><Betrag wert={t.eingezahlt} waehrung /></dd></div>
      <div><dt>Vertragswert{t.wert_am ? ` am ${formatDatum(t.wert_am)}` : ""}</dt><dd>{t.wert != null ? <Betrag wert={t.wert} waehrung /> : <span className="text-muted">nicht erfasst</span>}</dd></div>
      {t.ausgezahlt ? <div><dt>Ausgezahlt</dt><dd><Betrag wert={t.ausgezahlt} waehrung /></dd></div>
        : <div><dt>Erwartete Auszahlung{t.auszahlung_am ? ` am ${formatDatum(t.auszahlung_am)}` : ""}</dt>
          <dd>{t.erwartete_auszahlung != null ? <Betrag wert={t.erwartete_auszahlung} waehrung /> : <span className="text-muted">nicht erfasst</span>}</dd></div>}
    </dl>
    {t.notiz ? <p className="mb-0 mt-2 text-[13px] text-muted">{t.notiz}</p> : null}
    {offen ? <Details t={t} /> : null}
  </li>;
}

function Details({ t }: { t: Vertrag }) {
  const zahlung = useErsatzZahlungAnlegen();
  const wertSetzen = useErsatzWertSetzen();
  const nachtragen = useErsatzBeitraegeNachtragen();
  const loeschen = useErsatzLoeschen();
  const [z, setZ] = useState<{ art: TilgungsersatzZahlungsart; datum: string; betrag: string }>({ art: "beitrag", datum: heute(), betrag: betragAlsText(t.beitrag) });
  const [w, setW] = useState({ datum: "", wert: "" });
  const [ab, setAb] = useState(t.beitrag_ab > `${heute().slice(0, 4)}-01-01` ? t.beitrag_ab : `${heute().slice(0, 4)}-01-01`);
  const [alle, setAlle] = useState(false);
  const [zuLoeschen, setZuLoeschen] = useState<{ was: "zahlung" | "wert"; id: number; text: string } | null>(null);
  const betrag = parseBetrag(z.betrag), wert = parseBetrag(w.wert);
  const fehler = zahlung.error ?? wertSetzen.error ?? nachtragen.error;
  return <div className="mt-3 flex flex-col gap-4 rounded-lg bg-raised p-3">
    <div className="grid gap-5 lg:grid-cols-2">
      <div className="flex flex-col gap-2">
        <h4 className="m-0 text-[13px] font-semibold">Zahlungen</h4>
        {(alle ? t.zahlungen : t.zahlungen.slice(0, ZAHLUNGEN_KURZ)).map((x) => (
          <div key={x.id} className="flex items-center justify-between gap-2 border-t border-line-soft py-1">
            <span><Datum iso={x.datum} /> · {ERSATZ_ZAHLUNGEN[x.art]}{x.bankumsatz_id ? " · Bank" : null}</span>
            <span className="flex items-center gap-2"><Betrag wert={x.art === "erstattung" ? -x.betrag : x.betrag} />
              {x.bankumsatz_id ? null : <Button groesse="klein" variante="leise" aria-label={`${ERSATZ_ZAHLUNGEN[x.art]} vom ${formatDatum(x.datum)} löschen`}
                onClick={() => setZuLoeschen({ was: "zahlung", id: x.id, text: `${ERSATZ_ZAHLUNGEN[x.art]} vom ${formatDatum(x.datum)} über ${formatEUR(x.betrag)}` })}>×</Button>}</span>
          </div>
        ))}
        {t.eingezahlt_vorher ? <div className="flex justify-between gap-2 border-t border-line-soft py-1"><span>Frühere Beiträge ohne Einzelbuchung</span><Betrag wert={t.eingezahlt_vorher} /></div> : null}
        {!t.zahlungen.length ? <p className="m-0 text-[13px] text-muted">Noch keine Zahlung gebucht. Ordne sie unter „Bankumsätze“ dem Ziel „Tilgungsersatz“ zu oder trage sie hier ein.</p> : null}
        {t.zahlungen.length > ZAHLUNGEN_KURZ ? <Button groesse="klein" variante="leise" className="self-start" onClick={() => setAlle(!alle)}>{alle ? "Weniger anzeigen" : `Alle ${t.zahlungen.length} anzeigen`}</Button> : null}
        {t.zahlungen.some((x) => x.bankumsatz_id) ? <p className="m-0 text-[12.5px] text-muted">Zahlungen mit „Bank“ entfernst du, indem du die Zuordnung unter „Bankumsätze“ stornierst.</p> : null}
        <form className="flex flex-wrap items-end gap-2" aria-label="Zahlung erfassen" onSubmit={(e) => {
          e.preventDefault();
          if (betrag) zahlung.mutate({ id: t.id, body: { art: z.art, datum: z.datum, betrag } });
        }}>
          <Feld label="Art"><Auswahl value={z.art} onChange={(e) => setZ({ ...z, art: e.target.value as TilgungsersatzZahlungsart })} className="h-9 w-44">
            {Object.entries(ERSATZ_ZAHLUNGEN).map(([k, name]) => <option key={k} value={k}>{name}</option>)}
          </Auswahl></Feld>
          <Feld label="Datum"><Eingabe type="date" required value={z.datum} onChange={(e) => setZ({ ...z, datum: e.target.value })} /></Feld>
          <Feld label="Betrag (€)"><BetragEingabe required value={z.betrag} onChange={(e) => setZ({ ...z, betrag: e.target.value })} className="w-28" /></Feld>
          <Button type="submit" disabled={!z.datum || !betrag || betrag <= 0 || zahlung.isPending}>Buchen</Button>
        </form>
        <form className="flex flex-wrap items-end gap-2" aria-label="Beiträge nachtragen" onSubmit={(e) => { e.preventDefault(); nachtragen.mutate({ id: t.id, ab }); }}>
          <Feld label="Fehlende Beiträge laut Vertrag ab"><Eingabe type="date" required value={ab} onChange={(e) => setAb(e.target.value)} /></Feld>
          <Button type="submit" disabled={!ab || nachtragen.isPending}>Nachtragen</Button>
        </form>
        <p className="m-0 text-[12.5px] text-muted">Legt bis heute jeden vereinbarten Beitrag an, der noch fehlt. Nur für Zeiträume, deren Beiträge du nicht noch aus der Bank zuordnest{t.eingezahlt_vorher ? " und die nicht schon in den früheren Beiträgen stecken" : ""}.</p>
        {nachtragen.data ? <Hinweis art="erfolg">{nachtragen.data.angelegt ? `${nachtragen.data.angelegt} ${nachtragen.data.angelegt === 1 ? "Beitrag" : "Beiträge"} über ${formatEUR(nachtragen.data.summe)} nachgetragen.` : "Es fehlt kein Beitrag."}</Hinweis> : null}
      </div>
      <div className="flex flex-col gap-2">
        <h4 className="m-0 text-[13px] font-semibold">Vertragswert laut Standmitteilung</h4>
        {t.werte.map((x) => (
          <div key={x.id} className="flex items-center justify-between gap-2 border-t border-line-soft py-1">
            <Datum iso={x.datum} />
            <span className="flex items-center gap-2"><Betrag wert={x.wert} /><Button groesse="klein" variante="leise" aria-label={`Vertragswert vom ${formatDatum(x.datum)} löschen`}
              onClick={() => setZuLoeschen({ was: "wert", id: x.id, text: `Vertragswert vom ${formatDatum(x.datum)} über ${formatEUR(x.wert)}` })}>×</Button></span>
          </div>
        ))}
        {!t.werte.length ? <p className="m-0 text-[13px] text-muted">Noch kein Wert erfasst. Er steht in der jährlichen Standmitteilung des Versicherers.</p> : null}
        <form className="flex flex-wrap items-end gap-2" aria-label="Vertragswert erfassen" onSubmit={(e) => {
          e.preventDefault();
          if (wert !== null) wertSetzen.mutate({ id: t.id, body: { datum: w.datum, wert } }, { onSuccess: () => setW({ datum: "", wert: "" }) });
        }}>
          <Feld label="Stichtag"><Eingabe type="date" required value={w.datum} onChange={(e) => setW({ ...w, datum: e.target.value })} /></Feld>
          <Feld label="Wert (€)"><BetragEingabe required value={w.wert} onChange={(e) => setW({ ...w, wert: e.target.value })} className="w-32" /></Feld>
          <Button type="submit" disabled={!w.datum || wert === null || wert < 0 || wertSetzen.isPending}>Wert speichern</Button>
        </form>
      </div>
    </div>
    {fehler ? <Hinweis art="fehler">{fehler.message}</Hinweis> : null}
    {zuLoeschen ? <Loeschfrage text={`${zuLoeschen.text} löschen?`} fehler={loeschen.error?.message} laeuft={loeschen.isPending}
      abbrechen={() => { loeschen.reset(); setZuLoeschen(null); }}
      bestaetigen={() => loeschen.mutate({ was: zuLoeschen.was, id: zuLoeschen.id }, { onSuccess: () => setZuLoeschen(null) })} /> : null}
  </div>;
}

function Loeschfrage({ text, fehler, laeuft, abbrechen, bestaetigen }: {
  text: string; fehler?: string; laeuft: boolean; abbrechen: () => void; bestaetigen: () => void;
}) {
  return <Dialog offen titel="Löschen" beiSchliessen={abbrechen} schliessenGesperrt={laeuft} ohneVerlustschutz
    aktionen={<><Button variante="leise" disabled={laeuft} onClick={abbrechen}>Abbrechen</Button><Button variante="gefahr" disabled={laeuft} onClick={bestaetigen}>Löschen</Button></>}>
    <div className="flex flex-col gap-3"><p className="m-0">{text}</p>{fehler ? <Hinweis art="fehler">{fehler}</Hinweis> : null}</div>
  </Dialog>;
}

function VertragDialog({ darlehenId, vertrag, schliessen }: { darlehenId: number; vertrag?: Vertrag; schliessen: () => void }) {
  const speichern = useTilgungsersatzSpeichern(darlehenId);
  const loeschen = useErsatzLoeschen();
  const [frage, setFrage] = useState(false);
  const zahl = (n: number | null | undefined) => n ? betragAlsText(n) : "";
  const [w, setW] = useState({
    art: vertrag?.art ?? "rentenversicherung" as Vertrag["art"], anbieter: vertrag?.anbieter ?? "", vertragsnummer: vertrag?.vertragsnummer ?? "",
    beitrag: zahl(vertrag?.beitrag), turnus: vertrag?.turnus ?? "monatlich" as Vertrag["turnus"], beitrag_ab: vertrag?.beitrag_ab ?? "", beitrag_bis: vertrag?.beitrag_bis ?? "",
    eingezahlt_vorher: zahl(vertrag?.eingezahlt_vorher), auszahlung_am: vertrag?.auszahlung_am ?? "", erwartete_auszahlung: zahl(vertrag?.erwartete_auszahlung), notiz: vertrag?.notiz ?? "",
  });
  const setze = (teil: Partial<typeof w>) => setW({ ...w, ...teil });
  const beitrag = parseBetrag(w.beitrag), vorher = parseBetrag(w.eingezahlt_vorher), auszahlung = parseBetrag(w.erwartete_auszahlung);
  const gueltig = w.anbieter.trim() && beitrag !== null && beitrag > 0 && w.beitrag_ab
    && (vorher !== null || !w.eingezahlt_vorher.trim()) && (auszahlung !== null || !w.erwartete_auszahlung.trim());
  const laeuft = speichern.isPending || loeschen.isPending;
  return <Dialog offen breit titel={vertrag ? "Tilgungsersatz bearbeiten" : "Tilgungsersatz erfassen"} beiSchliessen={schliessen} schliessenGesperrt={laeuft}>
    <form className="flex flex-col gap-4" onSubmit={(e) => {
      e.preventDefault();
      if (!gueltig || beitrag === null) return;
      const body: TilgungsersatzIn = {
        art: w.art, anbieter: w.anbieter.trim(), vertragsnummer: w.vertragsnummer.trim() || null, beitrag, turnus: w.turnus,
        beitrag_ab: w.beitrag_ab, beitrag_bis: w.beitrag_bis || null, eingezahlt_vorher: vorher ?? 0,
        auszahlung_am: w.auszahlung_am || null, erwartete_auszahlung: auszahlung, notiz: w.notiz.trim() || null,
      };
      speichern.mutate({ id: vertrag?.id, body }, { onSuccess: schliessen });
    }}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Feld label="Anbieter"><Eingabe required maxLength={200} value={w.anbieter} onChange={(e) => setze({ anbieter: e.target.value })} /></Feld>
        <Feld label="Art"><Auswahl value={w.art} onChange={(e) => setze({ art: e.target.value as Vertrag["art"] })}>
          {Object.entries(ERSATZ_ARTEN).map(([k, name]) => <option key={k} value={k}>{name}</option>)}
        </Auswahl></Feld>
        <Feld label="Vertragsnummer" hinweis="Optional; erkennt Beiträge im Bankabgleich"><Eingabe maxLength={100} value={w.vertragsnummer} onChange={(e) => setze({ vertragsnummer: e.target.value })} /></Feld>
        <div className="grid grid-cols-2 gap-3">
          <Feld label="Beitrag (€)"><BetragEingabe required value={w.beitrag} onChange={(e) => setze({ beitrag: e.target.value })} /></Feld>
          <Feld label="Turnus"><Auswahl value={w.turnus} onChange={(e) => setze({ turnus: e.target.value as Vertrag["turnus"] })}>
            {Object.entries(ERSATZ_TURNUS).map(([k, name]) => <option key={k} value={k}>{name}</option>)}
          </Auswahl></Feld>
        </div>
        <Feld label="Erster Beitrag"><Eingabe type="date" required value={w.beitrag_ab} onChange={(e) => setze({ beitrag_ab: e.target.value })} /></Feld>
        <Feld label="Letzter Beitrag" hinweis="Optional; leer = bis zur Auszahlung"><Eingabe type="date" value={w.beitrag_bis} onChange={(e) => setze({ beitrag_bis: e.target.value })} /></Feld>
        <Feld label="Auszahlung am" hinweis="Optional"><Eingabe type="date" value={w.auszahlung_am} onChange={(e) => setze({ auszahlung_am: e.target.value })} /></Feld>
        <Feld label="Erwartete Auszahlung (€)" hinweis="Optional; vorsichtig schätzen, nach Steuern"><BetragEingabe value={w.erwartete_auszahlung} onChange={(e) => setze({ erwartete_auszahlung: e.target.value })} /></Feld>
        <Feld label="Schon eingezahlt (€)" hinweis="Optional; frühere Beiträge, die du nicht einzeln buchst"><BetragEingabe value={w.eingezahlt_vorher} onChange={(e) => setze({ eingezahlt_vorher: e.target.value })} /></Feld>
        <Feld label="Notiz" hinweis="Optional"><Eingabe maxLength={2000} value={w.notiz} onChange={(e) => setze({ notiz: e.target.value })} /></Feld>
      </div>
      <p className="m-0 text-[13px] text-muted">Auszahlung und Beiträge gehen in die Szenarien ein: Die Auszahlung mindert dort die Restschuld am Ende der Zinsbindung oder Laufzeit.</p>
      {speichern.isError ? <Hinweis art="fehler">{speichern.error.message}</Hinweis> : null}
      <div className="flex flex-wrap justify-between gap-2">
        {vertrag ? <Button type="button" variante="gefahr" disabled={laeuft} onClick={() => setFrage(true)}>Löschen</Button> : <span />}
        <span className="flex gap-2">
          <Button type="button" variante="leise" disabled={laeuft} onClick={schliessen}>Abbrechen</Button>
          <Button type="submit" variante="primaer" disabled={!gueltig || laeuft}>Speichern</Button>
        </span>
      </div>
    </form>
    {frage && vertrag ? <Loeschfrage text={`Tilgungsersatz „${vertrag.anbieter}“ mit allen Zahlungen und Vertragswerten löschen?`} fehler={loeschen.error?.message} laeuft={loeschen.isPending}
      abbrechen={() => { loeschen.reset(); setFrage(false); }} bestaetigen={() => loeschen.mutate({ was: "vertrag", id: vertrag.id }, { onSuccess: schliessen })} /> : null}
  </Dialog>;
}

type EingangArt = "erstattung" | "auszahlung";

/** Bankumsatz einem Vertrag zuordnen, mit Hinweis auf eine schon gebuchte gleiche Zahlung. */
export function ErsatzZuordnung({ vertrag, art, eingang, setzen, betrag, buchungstag }: {
  vertrag: string; art: TilgungsersatzZahlungsart; eingang: boolean; setzen: (teil: { ersatz?: string; ersatzArt?: EingangArt }) => void; betrag: number; buchungstag: string;
}) {
  const liste = useTilgungsersatz();
  const t = liste.data?.find((x) => String(x.id) === vertrag);
  if (liste.isSuccess && !liste.data.length) {
    return <div className="col-span-full"><Hinweis>Es gibt noch keinen Tilgungsersatz. Lege den Vertrag zuerst unter „Finanzierung“ am Darlehen an.</Hinweis></div>;
  }
  const doppelt = t?.zahlungen.find((z) => z.art === art && !z.bankumsatz_id && Math.abs(z.betrag - betrag) < 0.005
    && Math.abs(Date.parse(z.datum) - Date.parse(buchungstag)) / 86400000 <= TAGE_DOPPELT);
  return <>
    <div className="col-span-full"><Feld label="Vertrag"><Auswahl value={vertrag} onChange={(e) => setzen({ ersatz: e.target.value })}>
      <option value="">Bitte wählen</option>
      {liste.data?.map((x) => <option key={x.id} value={x.id}>{ersatzText(x)}</option>)}
    </Auswahl></Feld></div>
    {eingang ? <Feld label="Art"><Auswahl value={art} onChange={(e) => setzen({ ersatzArt: e.target.value as EingangArt })}>
      <option value="auszahlung">Auszahlung aus dem Vertrag</option>
      <option value="erstattung">Erstatteter Beitrag (z. B. Lastschriftrückgabe)</option>
    </Auswahl></Feld> : null}
    {liste.isError ? <div className="col-span-full"><Hinweis art="fehler">{liste.error.message}</Hinweis></div> : null}
    {doppelt ? <div className="col-span-full"><Hinweis art="warnung">
      Für diesen Vertrag ist am {formatDatum(doppelt.datum)} schon „{ERSATZ_ZAHLUNGEN[doppelt.art]}“ über {formatEUR(doppelt.betrag)} von Hand gebucht oder nachgetragen.
      Ist es dieselbe Zahlung, lösche sie am Darlehen, damit sie nicht doppelt zählt.
    </Hinweis></div> : null}
  </>;
}
