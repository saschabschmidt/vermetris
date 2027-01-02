// Eingabefelder der Darlehenskonditionen; Kreditgeber mit Auswahl der bisher verwendeten.
import { Auswahl, BetragEingabe, Eingabe, Feld } from "../design";
import { ARTEN, RATENTAGE, ZINSBELASTUNGEN, ZINSMETHODEN, useKreditgeber } from "../api/finanzierung";
import { einheitName, erwerbName, useEinheiten, useErwerbe, useImmobilien } from "../api/stammdaten";
import { einheitIds, kaufEinheitenVorgabe } from "../lib/darlehen";
import type { Werte } from "../lib/darlehen";

const textfeld = "w-full rounded border border-line bg-surface px-2 py-1 font-sans text-sm text-ink";

type Optionen = { id: number; name: string }[];
export type EinheitenGruppe = { objekt: string; einheiten: [number, string][] };
type FelderProps = { w: Werte; setW: (w: Werte) => void; objektWaehlbar: boolean; ohneErwerb?: boolean; ohneEinheitswahl?: boolean };

export function Konditionen(props: FelderProps) {
  const kreditgeber = useKreditgeber();
  const immobilien = useImmobilien();
  const erwerbe = useErwerbe();
  const einheiten = useEinheiten();
  const { w, setW } = props;
  const objektId = Number(w.immobilie_id);
  const kauf = (einheiten.data ?? []).filter((e) => w.erwerb_id && e.erwerb_id === Number(w.erwerb_id));
  const objekte = (immobilien.data ?? []).filter((i) => i.id === objektId || kauf.some((e) => e.immobilie_id === i.id))
    .sort((a, b) => Number(b.id === objektId) - Number(a.id === objektId));
  // Neues Darlehen zu einem Kauf über mehrere Objekte: alle Einheiten des Kaufs vorbelegen.
  // Ohne Erwerb kann ein Darlehen nur Einheiten seines Objekts finanzieren.
  const erwerbWaehlen = (erwerbId: string) => {
    const vomKauf = (einheiten.data ?? []).filter((e) => e.erwerb_id === Number(erwerbId));
    const eigene = einheitIds(w).filter((id) => einheiten.data?.some((e) => e.id === id && e.immobilie_id === objektId));
    const ids = props.objektWaehlbar && erwerbId ? kaufEinheitenVorgabe(vomKauf) : eigene;
    setW({ ...w, erwerb_id: erwerbId, einheit_ids: ids.join(",") });
  };
  return <KonditionenFelder {...props} erwerbWaehlen={erwerbWaehlen} stammdaten={{
    kreditgeber: kreditgeber.data ?? [], objekte: immobilien.data ?? [],
    erwerbe: (erwerbe.data ?? []).filter((e) => e.immobilie_ids.includes(objektId)).map((e) => ({ id: e.id, name: erwerbName(e) })),
    einheiten: objekte.map((o) => ({
      objekt: o.name,
      einheiten: (o.id === objektId ? einheiten.data ?? [] : kauf).filter((e) => e.immobilie_id === o.id).map((e) => [e.id, einheitName(e)]),
    })),
  }} />;
}

export function KonditionenFelder({ w, setW, objektWaehlbar, ohneErwerb = false, ohneEinheitswahl = false, erwerbWaehlen, stammdaten }: FelderProps & {
  erwerbWaehlen?: (erwerbId: string) => void;
  stammdaten: { kreditgeber: string[]; objekte: Optionen; erwerbe: Optionen; einheiten: EinheitenGruppe[] };
}) {
  const s = (k: keyof Werte) => (e: { target: { value: string } }) => setW({ ...w, [k]: e.target.value });
  return (
    <div className="grid grid-cols-[repeat(auto-fit,minmax(170px,1fr))] gap-3">
      {objektWaehlbar ? (
        <Feld label="Objekt">
          <Auswahl value={w.immobilie_id} onChange={(e) => setW({ ...w, immobilie_id: e.target.value, erwerb_id: "", einheit_ids: "" })}>
            <option value="">Bitte wählen</option>
            {stammdaten.objekte.map((i) => <option key={i.id} value={i.id}>{i.name}</option>)}
          </Auswahl>
        </Feld>
      ) : null}
      <Feld label="Kreditgeber" hinweis="Auswahl oder neuer Name">
        <Eingabe value={w.kreditgeber} onChange={s("kreditgeber")} list="vermetris-kreditgeber" autoComplete="off" />
      </Feld>
      <datalist id="vermetris-kreditgeber">{stammdaten.kreditgeber.map((k) => <option key={k} value={k} />)}</datalist>
      <Feld label="Bank oder privat" hinweis="privat = Zinsbescheinigung möglich">
        <Auswahl value={w.kreditgeber_art} onChange={s("kreditgeber_art")}>
          <option value="bank">Bank</option>
          <option value="privat">privat</option>
        </Auswahl>
      </Feld>
      {w.kreditgeber_art === "privat" ? (
        <>
          <Feld label="Anschrift des Gläubigers" hinweis="optional, für die Bescheinigung; PLZ und Ort in eine eigene Zeile">
            <textarea className={textfeld} rows={2} value={w.glaeubiger_anschrift} onChange={s("glaeubiger_anschrift")} />
          </Feld>
          <Feld label="Vertragsdatum" hinweis="optional"><Eingabe type="date" value={w.vertragsdatum} onChange={s("vertragsdatum")} /></Feld>
        </>
      ) : null}
      <Feld label="Darlehensbetrag (€)"><BetragEingabe value={w.ursprungsbetrag} onChange={s("ursprungsbetrag")} /></Feld>
      {ohneErwerb ? null : (
        <Feld label="Erwerb" hinweis="optional">
          <Auswahl value={w.erwerb_id} onChange={(e) => (erwerbWaehlen ? erwerbWaehlen(e.target.value) : s("erwerb_id")(e))}>
            <option value="">keiner</option>
            {stammdaten.erwerbe.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
          </Auswahl>
        </Feld>
      )}
      {ohneErwerb || ohneEinheitswahl || !w.immobilie_id ? null : (
        <EinheitenWahl
          gruppen={stammdaten.einheiten}
          gewaehlt={einheitIds(w)}
          setze={(ids) => setW({ ...w, einheit_ids: ids.join(",") })}
        />
      )}
      <Feld label="Darlehensart">
        <Auswahl value={w.art} onChange={s("art")}>
          <option value="">ohne Plan (Restschuld von Hand)</option>
          {ARTEN.map(([k, n]) => <option key={k} value={k}>{n}</option>)}
        </Auswahl>
      </Feld>
      <Feld label="Zinssatz (% p. a.)" hinweis="ohne Zinsperiode"><BetragEingabe value={w.zinssatz} onChange={s("zinssatz")} /></Feld>
      {w.art === "annuitaet" ? (
        <>
          <Feld label="Rate je Monat (€)" hinweis="Zins und Tilgung"><BetragEingabe value={w.rate} onChange={s("rate")} /></Feld>
          <Feld label="Anfängliche Tilgung (%)" hinweis="nur ohne Rate"><BetragEingabe value={w.anfaengliche_tilgung} onChange={s("anfaengliche_tilgung")} /></Feld>
          <Feld label="Tilgungsfreie Monate" hinweis="z. B. KfW"><Eingabe inputMode="numeric" value={w.tilgungsfreie_monate} onChange={s("tilgungsfreie_monate")} /></Feld>
        </>
      ) : null}
      <Feld label="Zinsmethode">
        <Auswahl value={w.zinsmethode} onChange={s("zinsmethode")}>
          {ZINSMETHODEN.map(([k, n]) => <option key={k} value={k}>{n}</option>)}
        </Auswahl>
      </Feld>
      <Feld label="Ratentag" hinweis="„Monatsletzter“ für Raten am 28./29., 30. oder 31.">
        <Auswahl value={w.ratentag} onChange={s("ratentag")}>
          {RATENTAGE.map(([k, n]) => <option key={k} value={k}>{n}</option>)}
        </Auswahl>
      </Feld>
      <Feld label="Zinsen abgerechnet" hinweis="laut Kontoauszug">
        <Auswahl value={w.zinsbelastung} onChange={s("zinsbelastung")}>
          {ZINSBELASTUNGEN.map(([k, n]) => <option key={k} value={k}>{n}</option>)}
        </Auswahl>
      </Feld>
      <Feld label="Auszahlung"><Eingabe type="date" value={w.laufzeit_beginn} onChange={s("laufzeit_beginn")} /></Feld>
      <Feld label="Erste Rate" hinweis="leer = 1 Monat danach"><Eingabe type="date" value={w.erste_rate_am} onChange={s("erste_rate_am")} /></Feld>
      <Feld label="Zinsbindung bis"><Eingabe type="date" value={w.end_zinsbindung} onChange={s("end_zinsbindung")} /></Feld>
      <Feld label="Laufzeitende" hinweis="optional"><Eingabe type="date" value={w.laufzeitende} onChange={s("laufzeitende")} /></Feld>
      {!w.art ? <Feld label="Restschuld (€)" hinweis="von Hand, ohne Plan"><BetragEingabe value={w.restschuld} onChange={s("restschuld")} /></Feld> : null}
      <Feld label="Notiz" hinweis="optional"><Eingabe value={w.tilgungsmodalitaet} onChange={s("tilgungsmodalitaet")} /></Feld>
    </div>
  );
}

// Finanzierte Einheiten: ohne Auswahl die Einheiten des Erwerbs, sonst alle des Objekts.
// Umfasst der Kauf mehrere Objekte, stehen dessen Einheiten je Objekt zur Wahl.
export function EinheitenWahl({ gruppen, gewaehlt, setze }: { gruppen: EinheitenGruppe[]; gewaehlt: number[]; setze: (ids: number[]) => void }) {
  if (gruppen.reduce((n, g) => n + g.einheiten.length, 0) < 2) return null;
  const mehrere = gruppen.length > 1;
  const umschalten = (id: number) => setze(gewaehlt.includes(id) ? gewaehlt.filter((x) => x !== id) : [...gewaehlt, id].sort((a, b) => a - b));
  return (
    <fieldset className="col-span-full m-0 flex flex-col gap-1.5 border-0 p-0">
      <legend className="mb-1 text-[12.5px] text-muted">
        {mehrere
          ? "Finanzierte Einheiten – ohne Auswahl die Einheiten des Erwerbs beim Objekt des Darlehens"
          : "Finanzierte Einheiten – ohne Auswahl die Einheiten des Erwerbs, sonst alle des Objekts"}
      </legend>
      {gruppen.map((g) => (
        <div key={g.objekt} role={mehrere ? "group" : undefined} aria-label={mehrere ? g.objekt : undefined} className="flex flex-wrap gap-x-4 gap-y-1">
          {mehrere ? <span className="w-full text-[13px] font-semibold sm:w-44">{g.objekt}</span> : null}
          {g.einheiten.map(([id, name]) => (
            <label key={id} className="flex items-center gap-1.5 text-[13.5px]">
              <input type="checkbox" checked={gewaehlt.includes(id)} onChange={() => umschalten(id)} /> {name}
            </label>
          ))}
        </div>
      ))}
      {mehrere ? (
        <p className="m-0 text-[12.5px] text-muted">
          Finanziert das Darlehen Einheiten aus mehreren Objekten, teilt Vermetris Restschuld, Rate und Zinsen nach den Kaufpreisanteilen auf.
        </p>
      ) : null}
    </fieldset>
  );
}
