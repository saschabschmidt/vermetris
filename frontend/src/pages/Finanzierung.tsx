// Finanzierung: Beleihung je Objekt, Darlehen mit berechnetem Plan, Bankplan-Abgleich und Zinsübernahme.
// Ersetzt die bisherige Ansicht; alle Funktionen von dort sind enthalten (Funktionsinventar 6–8).
import { FinanzierungsGrafik } from "../components/charts/Finanzierungsuebersicht";
import { FinanzierungsvorschlagLink, VorschlagLink } from "../components/VorschlagLink";
import { useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Auswahl, Betrag, BetragEingabe, Block, BlockAnordnenKnopf, BlockListe, BlockSeite, Button, Datum, Dialog, Eingabe, FehlerAnzeige, Feld, Hinweis, Laden, Leer, NurImReiter, Panel, SeitenKopf, Tabelle } from "../design";
import type { Spalte } from "../design";
import {
  useBankplanHochladen, useBankplanLoeschen, useBelastungAnlegen, useBelastungLoeschen, useBelastungen, useDarlehen, useDarlehenAendern, useDarlehenAnlegen, useDarlehenLoeschen, usePlan,
  useRatenaenderungAnlegen, useRatenaenderungLoeschen, useRatenaenderungVorschau, useRatenaenderungen,
  useSondertilgungAnlegen, useSondertilgungLoeschen, useSondertilgungen, useZinsen, useZinsenAufteilen, useZinsenUebernehmen, useZinsperiodeAnlegen, useZinsperiodeLoeschen, useZinsperioden,
} from "../api/finanzierung";
import type { Darlehen, Darlehensplan } from "../api/finanzierung";
import { useEinheitenKpis, usePortfolioKpis } from "../api/portfolio";
import type { EinheitBeleihung, PortfolioKpis } from "../api/portfolio";
import { einheitName, erwerbName, useEinheiten, useErwerbe, useImmobilien } from "../api/stammdaten";
import { DokumenteBereich } from "../components/Dokumente";
import { DarlehensgruppeVerweis, DarlehensgruppenBereich } from "../components/Darlehensgruppen";
import { LtvLegende, LtvWert } from "../components/LtvWert";
import { DarlehenAuszahlungen } from "../components/DarlehenAuszahlungen";
import { Konditionen } from "../components/DarlehenKonditionen";
import { ErsatzKennzahlen, Tilgungsersatz } from "../components/Tilgungsersatz";
import { IstZahlungen } from "../components/DarlehenIst";
import { ZinsbescheinigungBlock } from "../components/DarlehenZinsbescheinigung";
import { FINANZIERUNG_REITER } from "../components/seitenReiter";
import { body, startWerte } from "../lib/darlehen";
import type { Werte } from "../lib/darlehen";
import { betragAlsText, heute, parseBetrag } from "../lib/zahlen";

function Kachel({ label, children }: { label: string; children: ReactNode }) {
  return (
    <Panel>
      <div className="flex flex-col gap-1 px-4 py-3.5 text-sm">
        <span className="text-[12.5px] text-muted">{label}</span>
        {children}
      </div>
    </Panel>
  );
}

type ObjektKpi = PortfolioKpis["pro_objekt"][number];

export default function Finanzierung() {
  const kpis = usePortfolioKpis();
  const einheitenKpis = useEinheitenKpis();
  const einheiten = useEinheiten();
  const immobilien = useImmobilien();
  const erwerbe = useErwerbe();
  const [sicht, setSicht] = useState<"objekt" | "einheit">("einheit");
  const [filter, setFilter] = useState<number | undefined>(undefined);
  const darlehen = useDarlehen(filter);
  // Sprung aus den offenen Eingaben: /finanzierung?darlehen=ID öffnet das Darlehen direkt.
  const [params] = useSearchParams();
  const angesprungen = Number(params.get("darlehen")) || null;
  const [auswahl, setAuswahl] = useState<number | null>(angesprungen);
  const [neu, setNeu] = useState(false);
  const gewaehlt = darlehen.data?.find((d) => d.id === auswahl);
  const einheitText = (id: number) => { const e = einheiten.data?.find((x) => x.id === id); return e ? einheitName(e) : `Einheit ${id}`; };
  // Finanziertes: ausdrücklich gewählte Einheiten, sonst der Erwerb, sonst das ganze Objekt.
  const finanziertes = (d: Darlehen) => {
    const erwerb = d.erwerb_id ? erwerbe.data?.find((x) => x.id === d.erwerb_id) : undefined;
    if (d.einheit_ids?.length && (d.einheit_ids.length <= 3 || !erwerb)) return d.einheit_ids.map(einheitText).join(" + ");
    return erwerb ? `Erwerb ${erwerbName(erwerb)}` : d.immobilie_ids.map(objektName).join(" + ");
  };
  const objektName = (id: number) => immobilien.data?.find((i) => i.id === id)?.name ?? `Objekt ${id}`;
  const p = kpis.data?.portfolio;

  const kpiSpalten: Spalte<ObjektKpi>[] = [
    { kopf: "Objekt", breite: "minmax(160px, 1.6fr)", sortierwert: (o) => o.immobilie_name, zelle: (o) => <Link to={`/objekte/${o.immobilie_id}`} className="font-semibold text-ink no-underline hover:underline">{o.immobilie_name}</Link> },
    { kopf: "Ursprung", breite: "minmax(110px, 1fr)", rechts: true, sortierwert: (o) => o.summe_ursprungsdarlehen, zelle: (o) => <Betrag wert={o.summe_ursprungsdarlehen} /> },
    { kopf: "Restschuld", breite: "minmax(110px, 1fr)", rechts: true, sortierwert: (o) => o.restschuld, zelle: (o) => <Betrag wert={o.restschuld} /> },
    { kopf: "Wertbasis LTV", breite: "minmax(110px, 1fr)", rechts: true, sortierwert: (o) => o.ltv_basis, zelle: (o) => <Betrag wert={o.ltv_basis} /> },
    { kopf: "LTV", breite: "minmax(90px, 0.8fr)", rechts: true, sortierwert: (o) => o.ltv, zelle: (o) => <LtvWert ltv={o.ltv} quelle={o.ltv_quelle} details={o.ltv_details} /> },
    { kopf: "Grundlage", breite: "minmax(130px, 1fr)", zelle: (o) => <span className="text-[13px] text-muted" title={typeof o.ltv_details?.text === "string" ? o.ltv_details.text : undefined}>{o.ltv_quelle === "ertragswert" ? "Ertragswert" : o.ltv_quelle === "gutachten" ? "Gutachten" : o.ltv_quelle === "bewertung" ? "Bewertung" : o.ltv_quelle === "kaufpreis" ? "Kaufpreis" : "–"}</span> },
  ];
  const einheitSpalten: Spalte<EinheitBeleihung>[] = [
    {
      kopf: "Einheit · Objekt",
      breite: "minmax(200px, 2fr)",
      sortierwert: (b) => `${einheitText(b.einheit_id)} ${objektName(b.immobilie_id)}`,
      zelle: (b) => {
        const e = einheiten.data?.find((x) => x.id === b.einheit_id);
        return (
          <Link to={`/einheiten/${b.einheit_id}`} className="flex flex-col text-ink no-underline hover:underline">
            <span className="font-semibold">{e ? einheitName(e) : `Einheit ${b.einheit_id}`}</span>
            <span className="text-[12.5px] text-muted">{objektName(b.immobilie_id)}</span>
          </Link>
        );
      },
    },
    { kopf: "Ursprung", breite: "minmax(110px, 1fr)", rechts: true, sortierwert: (b) => b.summe_ursprungsdarlehen, zelle: (b) => <Betrag wert={b.summe_ursprungsdarlehen} /> },
    {
      kopf: "Restschuld", breite: "minmax(110px, 1fr)", rechts: true, sortierwert: (b) => b.restschuld,
      zelle: (b) => (
        <span className="flex flex-col items-end" title={b.hinweise.join(" ") || undefined}>
          <Betrag wert={b.restschuld} />
          {b.anteilig ? <span className="text-[11.5px] text-muted">anteilig (Vorschlag)</span> : null}
        </span>
      ),
    },
    { kopf: "Wertbasis LTV", breite: "minmax(110px, 1fr)", rechts: true, sortierwert: (b) => b.ltv_basis, zelle: (b) => <Betrag wert={b.ltv_basis} /> },
    { kopf: "LTV", breite: "minmax(90px, 0.8fr)", rechts: true, sortierwert: (b) => b.ltv, zelle: (b) => <LtvWert ltv={b.ltv} quelle={b.ltv_quelle} details={b.ltv_details} /> },
    { kopf: "Quelle", breite: "minmax(110px, 0.9fr)", zelle: (b) => <span className="text-[13px] text-muted">{b.ltv_quelle === "ertragswert" ? "Ertragswert" : b.ltv_quelle === "gutachten" ? "Gutachten" : b.ltv_quelle === "bewertung" ? "Bewertung" : b.ltv_quelle === "kaufpreis" ? "Kaufpreis" : "–"}</span> },
  ];
  const spalten: Spalte<Darlehen>[] = [
    {
      kopf: "Darlehen",
      breite: "minmax(180px, 1.8fr)",
      sortierwert: (d) => d.kreditgeber,
      zelle: (d) => (
        <button type="button" onClick={() => setAuswahl(d.id)} className="flex flex-col items-start bg-transparent p-0 text-left text-ink">
          <span className="font-semibold">{d.kreditgeber}</span>
          <span className="text-[12.5px] text-muted">{finanziertes(d)}</span>
          {d.abgeloest_am && <span className="text-[12.5px] text-muted">Abgelöst am <Datum iso={d.abgeloest_am} /></span>}
        </button>
      ),
    },
    { kopf: "Betrag", breite: "minmax(110px, 1fr)", rechts: true, sortierwert: (d) => d.ursprungsbetrag, zelle: (d) => <Betrag wert={d.ursprungsbetrag} /> },
    { kopf: "Restschuld heute", breite: "minmax(120px, 1fr)", rechts: true, sortierwert: (d) => d.restschuld_aktuell, zelle: (d) => <Betrag wert={d.restschuld_aktuell} /> },
    { kopf: "Rate", breite: "minmax(90px, 0.8fr)", rechts: true, sortierwert: (d) => d.rate_aktuell, zelle: (d) => <Betrag wert={d.rate_aktuell} /> },
    { kopf: "Zinsbindung bis", breite: "minmax(110px, 1fr)", sortierwert: (d) => d.end_zinsbindung, zelle: (d) => <Datum iso={d.end_zinsbindung} /> },
    { kopf: "Plan", breite: "minmax(90px, 0.8fr)", zelle: (d) => <span className="text-[13px]">{d.plan_quelle === "plan" ? "berechnet" : d.plan_quelle === "bank" ? "Bankplan" : <span className="text-note">von Hand</span>}</span> },
  ];

  return (
    <BlockSeite seite="finanzierung">
      <SeitenKopf titel="Finanzierung" unter="Darlehen, Restschuld aus dem Tilgungsplan und Beleihung je Einheit oder Objekt" aktionen={<><FinanzierungsvorschlagLink /><Button variante="primaer" onClick={() => setNeu(true)}>Darlehen anlegen</Button><BlockAnordnenKnopf /></>} />
      <BlockListe reiter={FINANZIERUNG_REITER}>
      <Block id="kacheln" titel="Kennzahlen" frei>
      <div className="grid grid-cols-[repeat(auto-fit,minmax(170px,1fr))] gap-3">
        <Kachel label="Ursprungsdarlehen"><Betrag wert={p?.summe_ursprungsdarlehen} waehrung /></Kachel>
        <Kachel label="Restschuld heute"><Betrag wert={p?.restschuld} waehrung /></Kachel>
        <Kachel label="Wertbasis LTV"><Betrag wert={p?.ltv_basis_summe} waehrung /></Kachel>
        <Kachel label="Beleihung (LTV)"><LtvWert ltv={p?.ltv} quelle={p?.ltv_quelle} /></Kachel>
      </div>
      </Block>
      <Block id="beleihung" titel={sicht === "objekt" ? "Beleihung je Objekt" : "Beleihung je Einheit"}>
      <Panel
        titel={sicht === "objekt" ? "Beleihung je Objekt" : "Beleihung je Einheit"}
        aktionen={
          <div className="flex gap-1" role="group" aria-label="Beleihungssicht">
            {(["einheit", "objekt"] as const).map((s) => (
              <Button key={s} groesse="klein" variante={sicht === s ? "sekundaer" : "leise"} aria-pressed={sicht === s} onClick={() => setSicht(s)}>
                {s === "objekt" ? "Objekt" : "Einheit"}
              </Button>
            ))}
          </div>
        }
      >
        {sicht === "objekt" ? (
          kpis.isPending ? <Laden /> : kpis.isError ? <FehlerAnzeige fehler={kpis.error} erneut={() => kpis.refetch()} /> : (
            <Tabelle spalten={kpiSpalten} zeilen={kpis.data.pro_objekt} key="objekt" schluessel={(o) => o.immobilie_id} sortierung={{ kopf: "Objekt", absteigend: false }} leer="Noch keine Objekte." mindestbreite={760} />
          )
        ) : (
          einheitenKpis.isPending ? <Laden /> : einheitenKpis.isError ? <FehlerAnzeige fehler={einheitenKpis.error} erneut={() => einheitenKpis.refetch()} /> : (
            <Tabelle spalten={einheitSpalten} zeilen={einheitenKpis.data} key="einheit" schluessel={(b) => b.einheit_id} sortierung={{ kopf: "Einheit · Objekt", absteigend: false }} leer="Noch keine Einheiten." mindestbreite={760} />
          )
        )}
        <LtvLegende />
      </Panel>
      </Block>
      <Block id="restschuld" titel="Restschuldverlauf"><FinanzierungsGrafik art="restschuld" /></Block>
      <Block id="zinsbindung" titel="Zinsbindungen"><FinanzierungsGrafik art="zinsbindung" /></Block>
      <Block id="darlehen" titel="Darlehen">
      <Panel
        titel="Darlehen"
        aktionen={
          <Auswahl aria-label="Objekt filtern" value={filter ?? ""} onChange={(e) => { setFilter(e.target.value ? Number(e.target.value) : undefined); setAuswahl(null); }} className="h-8 w-48 text-[13px]">
            <option value="">alle Objekte</option>
            {immobilien.data?.map((i) => <option key={i.id} value={i.id}>{i.name}</option>)}
          </Auswahl>
        }
      >
        {darlehen.isPending ? <Laden /> : darlehen.isError ? <FehlerAnzeige fehler={darlehen.error} erneut={() => darlehen.refetch()} /> : darlehen.data.length === 0 ? (
          <Leer titel="Noch keine Darlehen" aktion={<Button variante="primaer" onClick={() => setNeu(true)}>Darlehen anlegen</Button>}>
            Mit Rate, Zinssatz und Auszahlung berechnet Vermetris den Tilgungsplan und die Restschuld zu jedem Stichtag.
          </Leer>
        ) : (
          <Tabelle spalten={spalten} zeilen={darlehen.data} schluessel={(d) => d.id} hervorgehoben={(d) => d.id === auswahl} mindestbreite={760} />
        )}
      </Panel>
      </Block>
      <Block id="dscr" titel="Kapitaldienstdeckung (DSCR)"><FinanzierungsGrafik art="dscr" /></Block>
      <Block id="darlehensgruppen" titel="Darlehensgruppen">
        <DarlehensgruppenBereich />
      </Block>
      {gewaehlt ? <NurImReiter id="darlehen"><DarlehenDetail key={gewaehlt.id} d={gewaehlt} anspringen={gewaehlt.id === angesprungen} objektName={finanziertes(gewaehlt)} schliessen={() => setAuswahl(null)} /></NurImReiter> : null}
      {neu ? <NeuesDarlehen vorbelegt={filter} schliessen={(id) => { setNeu(false); if (id) setAuswahl(id); }} /> : null}
      </BlockListe>
    </BlockSeite>
  );
}

function NeuesDarlehen({ vorbelegt, schliessen }: { vorbelegt?: number; schliessen: (neueId?: number) => void }) {
  const anlegen = useDarlehenAnlegen();
  const [w, setW] = useState<Werte>(() => startWerte(undefined, vorbelegt));
  const ok = w.immobilie_id && w.kreditgeber.trim() && parseBetrag(w.ursprungsbetrag);
  return (
    <Dialog offen titel="Darlehen anlegen" beiSchliessen={() => schliessen()}>
      <form aria-label="Darlehen anlegen" className="flex flex-col gap-3" onSubmit={async (e) => {
        e.preventDefault();
        const d = await anlegen.mutateAsync(body(w)).catch(() => undefined);
        if (d) schliessen(d.id);
      }}>
        <Konditionen w={w} setW={setW} objektWaehlbar />
        {anlegen.isError ? <Hinweis art="fehler">{anlegen.error.message}</Hinweis> : null}
        <div className="flex justify-end gap-2">
          <Button variante="leise" onClick={() => schliessen()}>Abbrechen</Button>
          <Button type="submit" variante="primaer" disabled={!ok || anlegen.isPending}>Anlegen</Button>
        </div>
      </form>
    </Dialog>
  );
}

// --- Detail eines Darlehens ---
function DarlehenDetail({ d, objektName, anspringen, schliessen }: { d: Darlehen; objektName: string; anspringen: boolean; schliessen: () => void }) {
  const bereich = useRef<HTMLElement>(null);
  useEffect(() => { if (anspringen) bereich.current?.scrollIntoView({ block: "start" }); }, [anspringen]);
  const plan = usePlan(d.id);
  const aendern = useDarlehenAendern();
  const loeschen = useDarlehenLoeschen();
  const [w, setW] = useState<Werte>(() => startWerte(d));
  const pl = plan.data;
  return (
    <Panel titel={`${d.kreditgeber} · ${objektName}`} aktionen={<><VorschlagLink objektId={d.immobilie_id} darlehenId={d.id} /><Button groesse="klein" variante="leise" onClick={schliessen}>Schließen</Button></>}>
      <div className="flex flex-col gap-5 px-4 pb-4">
        <div className="grid grid-cols-[repeat(auto-fit,minmax(160px,1fr))] gap-3 text-sm" role="group" aria-label="Plan-Kennzahlen">
          <div className="flex flex-col"><span className="text-[12.5px] text-muted">Restschuld heute</span><Betrag wert={pl?.restschuld_heute} waehrung /></div>
          <div className="flex flex-col"><span className="text-[12.5px] text-muted">Rate</span><Betrag wert={pl?.rate} waehrung /></div>
          <div className="flex flex-col"><span className="text-[12.5px] text-muted">Restschuld Zinsbindungsende</span><Betrag wert={pl?.restschuld_zinsbindungsende} waehrung /></div>
          <div className="flex flex-col"><span className="text-[12.5px] text-muted">Voraussichtlich getilgt</span><Datum iso={pl?.getilgt_am} /></div>
          {pl?.ausgezahlt_bis_heute != null && <div className="flex flex-col">
            <span className="text-[12.5px] text-muted">Bis heute ausgezahlt</span><Betrag wert={pl.ausgezahlt_bis_heute} waehrung />
          </div>}
          <ErsatzKennzahlen darlehenId={d.id} restschuld={pl?.restschuld_heute} />
        </div>
        {d.objekt_aufteilung ? (
          <p className="m-0 text-[13px] text-muted">Aufteilung nach Kaufpreisanteilen: {d.objekt_aufteilung}. Die Beträge hier gelten für das ganze Darlehen, Übersicht, Steuer und Berichte je Objekt rechnen mit dem Anteil.</p>
        ) : null}
        {pl?.hinweise.map((h) => <Hinweis key={h} art="warnung">{h}</Hinweis>)}
        {d.hinweise?.map((h) => <Hinweis key={h} art="warnung">{h}</Hinweis>)}
        {!loeschen.isError ? <DarlehensgruppeVerweis darlehenId={d.id} schliessen={schliessen} /> : null}

        <section ref={bereich} aria-label="Konditionen" className="flex flex-col gap-3">
          <h3 className="m-0 text-[13px] font-semibold">Konditionen</h3>
          <Konditionen w={w} setW={setW} objektWaehlbar={false} />
          {aendern.isError ? <Hinweis art="fehler">{aendern.error.message}</Hinweis> : null}
          <Button className="self-start" variante="primaer" disabled={aendern.isPending} onClick={() => aendern.mutate({ id: d.id, body: body(w) })}>Konditionen speichern</Button>
        </section>

        <div className="grid gap-5 lg:grid-cols-2">
          <Zinsperioden id={d.id} />
          <Sondertilgungen id={d.id} />
        </div>
        <Tilgungsersatz darlehenId={d.id} />
        <Ratenaenderungen id={d.id} />
        <Belastungen id={d.id} />
        <DarlehenAuszahlungen darlehen={d} />
        <Bankplan d={d} plan={pl} />
        <ZinsenUebernehmen id={d.id} />
        {d.ungeteilte_zinsen.length ? <ZinsenAufteilen key={d.ungeteilte_zinsen.join()} d={d} /> : null}
        <IstZahlungen id={d.id} />
        {d.kreditgeber_art === "privat" ? <ZinsbescheinigungBlock id={d.id} /> : null}
        {pl ? <PlanTabelle plan={pl} /> : null}
        <DokumenteBereich typ="darlehen" id={d.id} titel="Dokumente zum Darlehen" vorschlagKategorie="darlehensvertrag" />
        {loeschen.isError ? <div className="flex flex-col gap-2"><Hinweis art="fehler" titel="Darlehen nicht löschbar">{loeschen.error.message}</Hinweis><DarlehensgruppeVerweis darlehenId={d.id} schliessen={schliessen} /></div> : null}
        <Button variante="gefahr" className="self-start" onClick={() => loeschen.mutateAsync(d.id).then(schliessen).catch(() => undefined)}>Darlehen löschen</Button>
      </div>
    </Panel>
  );
}

function Zinsperioden({ id }: { id: number }) {
  const liste = useZinsperioden(id);
  const anlegen = useZinsperiodeAnlegen();
  const loeschen = useZinsperiodeLoeschen();
  const [w, setW] = useState({ beginn: "", ende: "", zinssatz: "", rate: "" });
  const satz = parseBetrag(w.zinssatz);
  return (
    <section aria-label="Zinsperioden" className="flex flex-col gap-2">
      <h3 className="m-0 text-[13px] font-semibold">Zinsperioden</h3>
      {liste.data?.map((z) => (
        <div key={z.id} className="flex items-center justify-between gap-2 border-t border-line-soft py-1 text-sm">
          <span><Datum iso={z.beginn} /> – <Datum iso={z.ende} /> · {String(z.zinssatz).replace(".", ",")} %{z.rate ? <> · Rate <Betrag wert={z.rate} /></> : null}</span>
          <Button groesse="klein" variante="leise" aria-label="Zinsperiode löschen" onClick={() => loeschen.mutate(z.id)}>×</Button>
        </div>
      ))}
      <div className="flex flex-wrap items-end gap-2">
        <Feld label="Beginn"><Eingabe type="date" value={w.beginn} onChange={(e) => setW({ ...w, beginn: e.target.value })} /></Feld>
        <Feld label="Ende"><Eingabe type="date" value={w.ende} onChange={(e) => setW({ ...w, ende: e.target.value })} /></Feld>
        <Feld label="Zinssatz (%)"><BetragEingabe value={w.zinssatz} onChange={(e) => setW({ ...w, zinssatz: e.target.value })} className="w-20" /></Feld>
        <Feld label="Neue Rate (€)" hinweis="optional"><BetragEingabe value={w.rate} onChange={(e) => setW({ ...w, rate: e.target.value })} className="w-24" /></Feld>
        <Button disabled={!w.beginn || !w.ende || satz === null || anlegen.isPending} onClick={async () => {
          await anlegen.mutateAsync({ darlehen_id: id, beginn: w.beginn, ende: w.ende, zinssatz: satz ?? 0, rate: parseBetrag(w.rate) }).catch(() => undefined);
          setW({ beginn: "", ende: "", zinssatz: "", rate: "" });
        }}>Hinzufügen</Button>
      </div>
      {anlegen.isError ? <Hinweis art="fehler">{anlegen.error.message}</Hinweis> : null}
    </section>
  );
}

function Sondertilgungen({ id }: { id: number }) {
  const liste = useSondertilgungen(id);
  const anlegen = useSondertilgungAnlegen();
  const loeschen = useSondertilgungLoeschen();
  const [w, setW] = useState({ datum: heute(), betrag: "", quelle: "" });
  const betrag = parseBetrag(w.betrag);
  return (
    <section aria-label="Sondertilgungen" className="flex flex-col gap-2">
      <h3 className="m-0 text-[13px] font-semibold">Sondertilgungen <span className="font-normal text-muted">(Rate bleibt, Laufzeit wird kürzer)</span></h3>
      {liste.data?.map((s) => (
        <div key={s.id} className="flex items-center justify-between gap-2 border-t border-line-soft py-1 text-sm">
          <span><Datum iso={s.datum} />{s.quelle ? <span className="text-muted"> · {s.quelle}</span> : null}</span>
          <span className="flex items-center gap-2"><Betrag wert={s.betrag} /><Button groesse="klein" variante="leise" aria-label="Sondertilgung löschen" onClick={() => loeschen.mutate(s.id)}>×</Button></span>
        </div>
      ))}
      <div className="flex flex-wrap items-end gap-2">
        <Feld label="Datum"><Eingabe type="date" value={w.datum} onChange={(e) => setW({ ...w, datum: e.target.value })} /></Feld>
        <Feld label="Betrag (€)"><BetragEingabe value={w.betrag} onChange={(e) => setW({ ...w, betrag: e.target.value })} className="w-28" /></Feld>
        <Feld label="Quelle" hinweis="optional"><Eingabe value={w.quelle} onChange={(e) => setW({ ...w, quelle: e.target.value })} className="w-28" /></Feld>
        <Button disabled={!betrag || betrag <= 0 || anlegen.isPending} onClick={async () => {
          await anlegen.mutateAsync({ darlehen_id: id, datum: w.datum, betrag: betrag ?? 0, quelle: w.quelle.trim() || null }).catch(() => undefined);
          setW({ ...w, betrag: "", quelle: "" });
        }}>Hinzufügen</Button>
      </div>
    </section>
  );
}

const RATENAENDERUNG_ARTEN = { rate: "Rate ändern", tilgungsaussetzung: "Tilgung aussetzen", ratenaussetzung: "Raten aussetzen" } as const;
type RatenaenderungArt = keyof typeof RATENAENDERUNG_ARTEN;

function Ratenaenderungen({ id }: { id: number }) {
  const liste = useRatenaenderungen(id);
  const anlegen = useRatenaenderungAnlegen();
  const loeschen = useRatenaenderungLoeschen();
  const vorschau = useRatenaenderungVorschau(id);
  const [offen, setOffen] = useState<RatenaenderungArt | null>(null);
  const [w, setW] = useState({ ab: "", bis: "", rate: "", notiz: "" });
  const rate = parseBetrag(w.rate);
  const aussetzung = offen !== null && offen !== "rate";
  const ok = offen !== null && w.ab && (!aussetzung || w.bis) && (offen !== "rate" || (rate !== null && rate > 0));
  const zurueck = () => { setOffen(null); setW({ ab: "", bis: "", rate: "", notiz: "" }); vorschau.reset(); };
  return (
    <section aria-label="Ratenänderungen" className="flex flex-col gap-2">
      <h3 className="m-0 text-[13px] font-semibold">Ratenänderungen <span className="font-normal text-muted">(neue Rate, Tilgungs- oder Ratenaussetzung; ab muss kein Ratentermin sein)</span></h3>
      {liste.data?.map((r) => (
        <div key={r.id} className="flex items-center justify-between gap-2 border-t border-line-soft py-1 text-sm">
          <span>
            {RATENAENDERUNG_ARTEN[r.art]} · <Datum iso={r.ab} />{r.bis ? <> – <Datum iso={r.bis} /></> : null}
            {r.rate != null ? <> · Rate <Betrag wert={r.rate} /></> : null}{r.notiz ? <span className="text-muted"> · {r.notiz}</span> : null}
          </span>
          <Button groesse="klein" variante="leise" aria-label="Ratenänderung löschen" onClick={() => loeschen.mutate(r.id)}>×</Button>
        </div>
      ))}
      <div className="flex flex-wrap items-center gap-2">
        {(Object.keys(RATENAENDERUNG_ARTEN) as RatenaenderungArt[]).map((art) => (
          <Button key={art} groesse="klein" variante="leise" onClick={() => { setOffen(art); setW({ ab: "", bis: "", rate: "", notiz: "" }); vorschau.reset(); }}>{RATENAENDERUNG_ARTEN[art]}</Button>
        ))}
      </div>
      {offen !== null ? (
        <form aria-label={RATENAENDERUNG_ARTEN[offen]} className="flex flex-col gap-2 rounded-lg border border-line-soft p-3" onSubmit={async (e) => {
          e.preventDefault();
          await anlegen.mutateAsync({ darlehen_id: id, art: offen, ab: w.ab, bis: aussetzung ? w.bis : null, rate: rate ?? null, notiz: w.notiz.trim() || null }).catch(() => undefined);
          zurueck();
        }}>
          <div className="flex flex-wrap items-end gap-2">
            <Feld label="Ab (erster betroffener Ratentermin)"><Eingabe type="date" value={w.ab} onChange={(e) => setW({ ...w, ab: e.target.value })} /></Feld>
            {aussetzung ? <Feld label="Bis (letzter betroffener Ratentermin)"><Eingabe type="date" value={w.bis} onChange={(e) => setW({ ...w, bis: e.target.value })} /></Feld> : null}
            <Feld label={offen === "rate" ? "Neue Rate (€)" : "Rate danach (€)"} hinweis={offen === "rate" ? undefined : "optional"}>
              <BetragEingabe value={w.rate} onChange={(e) => setW({ ...w, rate: e.target.value })} className="w-28" />
            </Feld>
            <Feld label="Notiz" hinweis="optional"><Eingabe value={w.notiz} maxLength={500} onChange={(e) => setW({ ...w, notiz: e.target.value })} className="w-40" /></Feld>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button type="button" groesse="klein" disabled={!ok || vorschau.isPending} onClick={() => vorschau.mutate({ darlehen_id: id, art: offen, ab: w.ab, bis: aussetzung ? w.bis : null, rate: rate ?? null, notiz: w.notiz.trim() || null })}>Vorschau</Button>
            <Button type="submit" groesse="klein" variante="primaer" disabled={!ok || anlegen.isPending}>Speichern</Button>
            <Button type="button" groesse="klein" variante="leise" onClick={zurueck}>Abbrechen</Button>
          </div>
          {vorschau.data ? (
            <div role="region" aria-label="Vorschau der Ratenänderung" className="flex flex-col gap-1 text-[13px]">
              <span>Rate danach: <Betrag wert={vorschau.data.rate_danach} waehrung /></span>
              <span>Laufzeitende neu: <Datum iso={vorschau.data.laufzeitende_neu} /></span>
              {vorschau.data.zugeschlagene_zinsen > 0 ? <span>Zugeschlagene Zinsen: <Betrag wert={vorschau.data.zugeschlagene_zinsen} waehrung /></span> : null}
              {vorschau.data.hinweise.map((h) => <span key={h} className="text-muted">{h}</span>)}
            </div>
          ) : null}
          {vorschau.isError ? <Hinweis art="fehler">{vorschau.error.message}</Hinweis> : null}
          {anlegen.isError ? <Hinweis art="fehler">{anlegen.error.message}</Hinweis> : null}
        </form>
      ) : null}
      {loeschen.isError ? <Hinweis art="fehler">{loeschen.error.message}</Hinweis> : null}
    </section>
  );
}

const BELASTUNG_ARTEN = { bereitstellungszinsen: "Bereitstellungszinsen", gebuehr: "Gebühr", sonstiges: "Sonstige Belastung" } as const;
type BelastungArt = keyof typeof BELASTUNG_ARTEN;

function Belastungen({ id }: { id: number }) {
  const liste = useBelastungen(id);
  const anlegen = useBelastungAnlegen();
  const loeschen = useBelastungLoeschen();
  const [w, setW] = useState<{ datum: string; betrag: string; art: BelastungArt; notiz: string }>({ datum: heute(), betrag: "", art: "bereitstellungszinsen", notiz: "" });
  const betrag = parseBetrag(w.betrag);
  return (
    <section aria-label="Belastungen am Darlehenskonto" className="flex flex-col gap-2">
      <h3 className="m-0 text-[13px] font-semibold">Belastungen am Darlehenskonto <span className="font-normal text-muted">(z. B. Bereitstellungszinsen; erhöhen die Restschuld)</span></h3>
      <p className="m-0 text-[13px] text-muted">
        Die Bank bucht den Betrag auf das Darlehenskonto, nicht vom Girokonto ab. Vermetris legt dazu eine Ausgabe als Finanzierungskosten an,
        die nicht in Zahlungsfluss und Cashflow eingeht. Keine Steuerberatung.
      </p>
      {liste.data?.map((b) => (
        <div key={b.id} className="flex items-center justify-between gap-2 border-t border-line-soft py-1 text-sm">
          <span><Datum iso={b.datum} /> · {BELASTUNG_ARTEN[b.art]}{b.objekt ? <span className="text-muted"> · {b.objekt}</span> : null}{b.notiz ? <span className="text-muted"> · {b.notiz}</span> : null}</span>
          <span className="flex items-center gap-2"><Betrag wert={b.betrag} /><Button groesse="klein" variante="leise" aria-label="Belastung löschen" onClick={() => loeschen.mutate(b.id)}>×</Button></span>
        </div>
      ))}
      <div className="flex flex-wrap items-end gap-2">
        <Feld label="Datum"><Eingabe type="date" value={w.datum} onChange={(e) => setW({ ...w, datum: e.target.value })} /></Feld>
        <Feld label="Betrag (€)"><BetragEingabe value={w.betrag} onChange={(e) => setW({ ...w, betrag: e.target.value })} className="w-28" /></Feld>
        <Feld label="Art">
          <Auswahl value={w.art} onChange={(e) => setW({ ...w, art: e.target.value as BelastungArt })} className="h-9 w-48">
            {Object.entries(BELASTUNG_ARTEN).map(([k, t]) => <option key={k} value={k}>{t}</option>)}
          </Auswahl>
        </Feld>
        <Feld label="Notiz" hinweis="optional"><Eingabe value={w.notiz} maxLength={500} onChange={(e) => setW({ ...w, notiz: e.target.value })} className="w-40" /></Feld>
        <Button disabled={!betrag || betrag <= 0 || anlegen.isPending} onClick={async () => {
          await anlegen.mutateAsync({ id, body: { datum: w.datum, betrag: betrag ?? 0, art: w.art, notiz: w.notiz.trim() || null } }).catch(() => undefined);
          setW({ ...w, betrag: "", notiz: "" });
        }}>Hinzufügen</Button>
      </div>
      {anlegen.isError ? <Hinweis art="fehler">{anlegen.error.message}</Hinweis> : null}
      {loeschen.isError ? <Hinweis art="fehler">{loeschen.error.message}</Hinweis> : null}
    </section>
  );
}

function Bankplan({ d, plan }: { d: Darlehen; plan?: Darlehensplan }) {
  const hochladen = useBankplanHochladen();
  const loeschen = useBankplanLoeschen();
  const ergebnis = hochladen.data;
  return (
    <section aria-label="Tilgungsplan der Bank" className="flex flex-col gap-2">
      <h3 className="m-0 text-[13px] font-semibold">Tilgungsplan der Bank</h3>
      <p className="m-0 text-[13px] text-muted">
        CSV mit Spalten wie Datum, Rate, Zinsen, Tilgung, Restschuld (Semikolon oder Komma, deutsches Zahlenformat). Die Restschuld wird mit dem berechneten Plan verglichen.
        {plan && plan.bank_verglichen ? ` Verglichen: ${plan.bank_verglichen} Termine, Abweichungen: ${plan.abweichungen.length}.` : ""}
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <label className="inline-flex h-9 cursor-pointer items-center rounded-lg border border-line px-3 text-sm hover:bg-raised">
          CSV auswählen
          <input type="file" accept=".csv,text/csv" className="sr-only" aria-label="Tilgungsplan der Bank (CSV)" onChange={(e) => {
            const datei = e.target.files?.[0];
            if (datei) hochladen.mutate({ id: d.id, datei });
            e.target.value = "";
          }} />
        </label>
        {plan && (plan.bank_verglichen > 0 || plan.quelle === "bank") ? <Button groesse="klein" variante="leise" onClick={() => loeschen.mutate(d.id)}>Bankplan entfernen</Button> : null}
      </div>
      {ergebnis ? <Hinweis art={ergebnis.abweichungen.length ? "warnung" : "erfolg"}>{ergebnis.zeilen} Zeilen übernommen; {ergebnis.verglichen} Termine verglichen, {ergebnis.abweichungen.length} Abweichungen über 1 €.</Hinweis> : null}
      {hochladen.isError ? <Hinweis art="fehler">{hochladen.error.message}</Hinweis> : null}
      {plan && plan.abweichungen.length ? (
        <ul className="m-0 list-none p-0 text-[13px]" aria-label="Abweichungen">
          {plan.abweichungen.slice(0, 6).map((a) => (
            <li key={a.datum} className="flex justify-between gap-3 border-t border-line-soft py-1">
              <Datum iso={a.datum} /><span>Bank <Betrag wert={a.bank} /> · Plan <Betrag wert={a.plan} /> · <Betrag wert={a.differenz} className="text-warn" /></span>
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}

function ZinsenUebernehmen({ id }: { id: number }) {
  const aktuell = new Date().getFullYear();
  const [jahr, setJahr] = useState(aktuell - 1);
  const zinsen = useZinsen(id, `${jahr}-01-01`, `${jahr}-12-31`);
  const uebernehmen = useZinsenUebernehmen();
  const offen = (zinsen.data ?? []).filter((z) => !z.uebernommen);
  const summe = offen.reduce((s, z) => s + z.zinsen, 0);
  const los = (zusammenfassen: boolean) => uebernehmen.mutate({ id, von: `${jahr}-01-01`, bis: `${jahr}-12-31`, zusammenfassen });
  return (
    <section aria-label="Zinsen übernehmen" className="flex flex-col gap-2">
      <h3 className="m-0 text-[13px] font-semibold">Zinsen als Ausgabe übernehmen</h3>
      <p className="m-0 text-[13px] text-muted">Erst übernommene Zinsen zählen in Bewirtschaftung und Steuer als Schuldzinsen (Kategorie Finanzierungskosten).</p>
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <Auswahl aria-label="Jahr der Zinsen" value={jahr} onChange={(e) => setJahr(Number(e.target.value))} className="h-9 w-24">
          {[0, 1, 2, 3, 4, 5].map((n) => <option key={n} value={aktuell - n}>{aktuell - n}</option>)}
        </Auswahl>
        <span>{zinsen.data ? <>{(zinsen.data.length - offen.length)} von {zinsen.data.length} Raten übernommen · offen <Betrag wert={summe} waehrung /></> : "…"}</span>
        <Button groesse="klein" disabled={!offen.length || uebernehmen.isPending} onClick={() => los(false)}>Je Rate übernehmen</Button>
        <Button groesse="klein" disabled={!offen.length || uebernehmen.isPending} onClick={() => los(true)}>Als eine Ausgabe übernehmen</Button>
      </div>
      {uebernehmen.data ? <Hinweis art="erfolg">{uebernehmen.data.angelegt} Ausgabe(n) über {betragAlsText(uebernehmen.data.summe)} € angelegt.</Hinweis> : null}
      {uebernehmen.isError ? <Hinweis art="fehler">{uebernehmen.error.message}</Hinweis> : null}
    </section>
  );
}

/** Erst nach der Übernahme auf mehrere Objekte erweitert: gebuchte Zinsen stehen noch ganz beim ersten Objekt. */
function ZinsenAufteilen({ d }: { d: Darlehen }) {
  const jahre = d.ungeteilte_zinsen;
  const [ab, setAb] = useState(jahre[jahre.length - 1]);
  const aufteilen = useZinsenAufteilen();
  return (
    <section aria-label="Zinsen aufteilen" className="flex flex-col gap-2">
      <h3 className="m-0 text-[13px] font-semibold">Übernommene Zinsen auf die Objekte aufteilen</h3>
      <p className="m-0 text-[13px] text-muted">
        Zinsen aus {jahre.join(", ")} sind noch ganz bei einem Objekt gebucht. Vermetris kann sie nach den Kaufpreisanteilen ({d.objekt_aufteilung}) verteilen; die Summe bleibt gleich.
        Wähle nur Jahre, für die noch keine Steuererklärung abgegeben ist.
      </p>
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <Auswahl aria-label="Aufteilen ab Jahr" value={ab} onChange={(e) => setAb(Number(e.target.value))} className="h-9 w-28">
          {jahre.map((j) => <option key={j} value={j}>ab {j}</option>)}
        </Auswahl>
        <Button groesse="klein" disabled={aufteilen.isPending} onClick={() => aufteilen.mutate({ id: d.id, abJahr: ab })}>Zinsen aufteilen</Button>
      </div>
      {aufteilen.isError ? <Hinweis art="fehler">{aufteilen.error.message}</Hinweis> : null}
    </section>
  );
}

function PlanTabelle({ plan }: { plan: Darlehensplan }) {
  const [monatlich, setMonatlich] = useState(false);
  const mitAuszahlungen = plan.zeilen.some((z) => z.art === "auszahlung");
  const mitBelastungen = plan.zeilen.some((z) => z.art === "belastung");
  const jahre = useMemo(() => {
    const m = new Map<string, { jahr: string; zinsen: number; tilgung: number; sonder: number; auszahlungen: number; belastungen: number; rest: number | null }>();
    for (const z of plan.zeilen) {
      const j = z.datum.slice(0, 4);
      const e = m.get(j) ?? { jahr: j, zinsen: 0, tilgung: 0, sonder: 0, auszahlungen: 0, belastungen: 0, rest: 0 };
      if (z.art === "auszahlung") e.auszahlungen -= z.zahlung;
      else if (z.art === "belastung") e.belastungen -= z.tilgung;  // negative Tilgung = Erhöhung der Restschuld
      else {
        e.zinsen += z.zinsen;  // Einschließlich der Schlusszinsen einer Sondertilgung.
        if (z.art === "sondertilgung") e.sonder += z.tilgung;
        else e.tilgung += z.tilgung;
      }
      e.rest = z.restschuld ?? null;  // null = unbekannt (unklarer/unbelegter Bankstand)
      m.set(j, e);
    }
    return [...m.values()];
  }, [plan]);
  if (!plan.zeilen.length) return null;
  return (
    <section aria-label="Tilgungsplan" className="flex flex-col gap-2">
      <div className="flex items-center justify-between">
        <h3 className="m-0 text-[13px] font-semibold">Tilgungsplan {plan.quelle === "bank" ? "(Bank)" : "(berechnet)"}</h3>
        <label className="flex items-center gap-1.5 text-[13px] text-muted"><input type="checkbox" checked={monatlich} onChange={(e) => setMonatlich(e.target.checked)} /> monatlich</label>
      </div>
      <div className="max-h-96 overflow-auto rounded-lg border border-line-soft">
        <table className="w-full border-collapse text-[13px]">
          <thead className="sticky top-0 bg-surface text-left text-muted">
            <tr><th className="px-3 py-1.5">{monatlich ? "Datum" : "Jahr"}</th><th className="px-3 py-1.5 text-right">Zinsen</th><th className="px-3 py-1.5 text-right">Tilgung</th><th className="px-3 py-1.5 text-right">{monatlich ? "Zahlung" : "Sondertilgung"}</th>
              {mitAuszahlungen && <th className="px-3 py-1.5 text-right">Auszahlung</th>}
              {mitBelastungen && <th className="px-3 py-1.5 text-right">Belastung</th>}
              <th className="px-3 py-1.5 text-right">Restschuld</th></tr>
          </thead>
          <tbody className="font-mono tabular-nums">
            {monatlich
              ? plan.zeilen.map((z, i) => {
                const auszahlung = z.art === "auszahlung";
                const belastung = z.art === "belastung";
                const aussetzung = z.art === "aussetzung" || z.aussetzung != null;  // Ratenaussetzung
                const ohneRate = auszahlung || belastung;
                return <tr key={`${z.datum}-${i}`} className={`border-t border-line-soft ${ohneRate || z.art === "sondertilgung" || aussetzung ? "text-accent-text" : ""}`}>
                  <td className="px-3 py-1"><Datum iso={z.datum} />{auszahlung ? " Auszahlung" : belastung ? " Belastung" : z.art === "sondertilgung" ? " ST" : z.art === "aussetzung" ? " Ratenaussetzung" : z.aussetzung === "tilgungsaussetzung" ? " Tilgungsaussetzung" : ""}</td>
                  <td className="px-3 py-1 text-right"><Betrag wert={ohneRate ? null : z.zinsen} /></td>
                  <td className="px-3 py-1 text-right"><Betrag wert={ohneRate ? null : z.tilgung} /></td>
                  <td className="px-3 py-1 text-right"><Betrag wert={ohneRate ? null : z.zahlung} /></td>
                  {mitAuszahlungen && <td className="px-3 py-1 text-right"><Betrag wert={auszahlung ? -z.zahlung : null} /></td>}
                  {mitBelastungen && <td className="px-3 py-1 text-right"><Betrag wert={belastung ? -z.tilgung : null} /></td>}
                  <td className="px-3 py-1 text-right"><Betrag wert={z.restschuld} /></td>
                </tr>
              })
              : jahre.map((j) => (
                <tr key={j.jahr} className="border-t border-line-soft">
                  <td className="px-3 py-1">{j.jahr}</td><td className="px-3 py-1 text-right"><Betrag wert={j.zinsen} /></td><td className="px-3 py-1 text-right"><Betrag wert={j.tilgung} /></td>
                  <td className="px-3 py-1 text-right"><Betrag wert={j.sonder} /></td>
                  {mitAuszahlungen && <td className="px-3 py-1 text-right"><Betrag wert={j.auszahlungen} /></td>}
                  {mitBelastungen && <td className="px-3 py-1 text-right"><Betrag wert={j.belastungen} /></td>}
                  <td className="px-3 py-1 text-right"><Betrag wert={j.rest} /></td>
                </tr>
              ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
