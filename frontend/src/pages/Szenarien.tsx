// Szenarien: Überschuss, Restschuld und Wert in drei Verläufen. Alle Annahmen sind änderbar und bleiben im Browser.
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Auswahl, Button, Eingabe, Feld, FehlerAnzeige, Hinweis, Laden, Panel, SeitenKopf, Tabelle, formatEUR } from "../design";
import type { Spalte } from "../design";
import { useSzenarien, useSzenarienVorgaben } from "../api/szenarien";
import type { SzenarienAnnahmen, SzenarienHinweis, Szenarien as SzenarienDaten, SzenarioErgebnis, SzenarioEreignis, SzenarioJahr, SzenarioSchluessel } from "../api/szenarien";
import { useEinheiten, useImmobilien } from "../api/stammdaten";
import { SZENARIEN, abweichungenLesen, abweichungenSpeichern, annahmenMischen, vorgabewert } from "../lib/szenarien";
import type { Abweichungen, Annahmenwert } from "../lib/szenarien";
import { parseProzent } from "../lib/zahlen";
import { UeberschussVerlauf, WertUndRestschuld } from "../components/charts/SzenarienDiagramme";

const ZEITRAEUME = [5, 10, 15, 20, 30];
const euro = (wert: number) => formatEUR(Math.round(wert)).replace(/,00(?=\s)/, "");
const alsText = (wert: number) => String(wert).replace(".", ",");

function useVerzoegert<T>(wert: T): T {
  const [stand, setStand] = useState(wert);
  useEffect(() => {
    const warten = window.setTimeout(() => setStand(wert), 400);
    return () => window.clearTimeout(warten);
  }, [wert]);
  return stand;
}

export default function Szenarien() {
  const [parameter, setParameter] = useSearchParams();
  const immobilien = useImmobilien();
  const einheiten = useEinheiten();
  const vorgaben = useSzenarienVorgaben();
  const [abweichungen, setAbweichungen] = useState<Abweichungen>(abweichungenLesen);
  const [sicht, setSicht] = useState<SzenarioSchluessel>("basis");
  const verzoegert = useVerzoegert(abweichungen);

  const einheit = Number(parameter.get("einheit")) || null;
  const objekt = Number(parameter.get("objekt")) || null;
  const jahre = ZEITRAEUME.find((j) => String(j) === parameter.get("jahre")) ?? 15;
  const auswahl = einheit ? `einheit:${einheit}` : objekt ? `objekt:${objekt}` : "";
  const ergebnis = useSzenarien({
    immobilie_id: einheit ? null : objekt, einheit_id: einheit, jahre,
    annahmen: vorgaben.data ? annahmenMischen(vorgaben.data, verzoegert) : null,
  }, vorgaben.isSuccess);

  function setzen(name: string, wert: string) {
    const neu = new URLSearchParams(parameter);
    if (name === "auswahl") {
      neu.delete("einheit");
      neu.delete("objekt");
      const [art, id] = wert.split(":");
      if (id) neu.set(art, id);
    } else neu.set(name, wert);
    setParameter(neu, { replace: true });
  }

  function aendern(pfad: string, wert: Annahmenwert) {
    const neu = { ...abweichungen, [pfad]: wert };
    if (vorgaben.data && vorgabewert(vorgaben.data, pfad) === wert) delete neu[pfad];
    setAbweichungen(neu);
    abweichungenSpeichern(neu);
  }

  function zuruecksetzen() {
    setAbweichungen({});
    abweichungenSpeichern({});
  }

  const d = ergebnis.data;
  const gewaehlt = d?.szenarien.find((s) => s.schluessel === sicht);
  return <>
    <SeitenKopf titel="Szenarien" unter="Wie sich Überschuss, Schulden und Wert unter verschiedenen Annahmen entwickeln" />
    <div className="flex flex-wrap items-end gap-3" role="group" aria-label="Auswahl">
      <Feld label="Bestand">
        <Auswahl className="min-w-56" value={auswahl} onChange={(e) => setzen("auswahl", e.target.value)}>
          <option value="">Ganzer Bestand</option>
          {immobilien.data?.map((i) => <optgroup key={i.id} label={i.name}>
            <option value={`objekt:${i.id}`}>{i.name} (ganzes Objekt)</option>
            {einheiten.data?.filter((e) => e.immobilie_id === i.id).map((e) => <option key={e.id} value={`einheit:${e.id}`}>{e.bezeichnung || e.typ}</option>)}
          </optgroup>)}
        </Auswahl>
      </Feld>
      <Feld label="Zeitraum">
        <Auswahl value={jahre} onChange={(e) => setzen("jahre", e.target.value)}>
          {ZEITRAEUME.map((j) => <option key={j} value={j}>{j} Jahre</option>)}
        </Auswahl>
      </Feld>
    </div>
    {vorgaben.isError ? <Panel><FehlerAnzeige fehler={vorgaben.error} erneut={() => vorgaben.refetch()} /></Panel>
      : ergebnis.isError ? <Panel><FehlerAnzeige fehler={ergebnis.error} erneut={() => ergebnis.refetch()} /></Panel>
      : !vorgaben.data || !d || !gewaehlt ? <Panel><Laden /></Panel>
      : d.leer ? <Hinweis titel="Noch keine Prognose möglich">Sobald ein Mietvertrag, ein Darlehen oder wiederkehrende Kosten erfasst sind, erscheint hier das Ergebnis.</Hinweis>
      : <>
        <div className="grid items-start gap-4 xl:grid-cols-2">
          <div className="flex min-w-0 flex-col gap-4">
            <Ergebnis daten={d} rechnet={ergebnis.isPlaceholderData || verzoegert !== abweichungen} />
            <Panel titel="Überschuss je Jahr nach Zins und Tilgung">
              <div className="px-4 pb-4"><UeberschussVerlauf szenarien={d.szenarien} ereignisse={gewaehlt.ereignisse} /></div>
            </Panel>
          </div>
          <Annahmen vorgaben={vorgaben.data} abweichungen={abweichungen} erstes={d.erstes_jahr} aendern={aendern} zuruecksetzen={zuruecksetzen} />
        </div>
        <div className="flex flex-wrap items-center gap-1" role="group" aria-label="Szenario für die Einzelheiten">
          <span className="mr-2 text-sm text-muted">Einzelheiten für</span>
          {SZENARIEN.map((s) => <Button key={s.schluessel} groesse="klein" variante={sicht === s.schluessel ? "sekundaer" : "leise"}
            aria-pressed={sicht === s.schluessel} onClick={() => setSicht(s.schluessel)}>{s.name}</Button>)}
        </div>
        <Ereignisse key={`${sicht}-${auswahl}`} liste={gewaehlt.ereignisse} />
        <Panel titel="Wert und Restschuld am Jahresende"><div className="px-4 pb-4"><WertUndRestschuld szenario={gewaehlt} /></div></Panel>
        <Jahrestabelle szenario={gewaehlt} />
        <Hinweise titel="Angenommen, weil nicht erfasst" liste={d.angenommen} />
        <Hinweise titel="Nicht enthalten" liste={d.nicht_enthalten} />
        <Hinweise titel="Möglich, aber nicht eingerechnet" liste={d.moeglich} />
        <Rechenweg erstes={d.erstes_jahr} />
      </>}
  </>;
}

function Szenariokopf({ name, farbe }: { name: string; farbe: string }) {
  return <span className="inline-flex items-center gap-1.5 whitespace-nowrap font-semibold text-ink">
    <span aria-hidden="true" className="inline-block h-3 w-3 rounded-[3px]" style={{ background: farbe }} />{name}
  </span>;
}

function Kopfzeile({ erste }: { erste: string }) {
  return <thead><tr className="border-b border-line text-left">
    <th scope="col" className="py-2 pr-3 font-normal text-muted">{erste}</th>
    {SZENARIEN.map((s) => <th key={s.schluessel} scope="col" className="py-2 pl-3 text-right"><Szenariokopf {...s} /></th>)}
  </tr></thead>;
}

function Ergebnis({ daten, rechnet }: { daten: SzenarienDaten; rechnet: boolean }) {
  const nach = SZENARIEN.map((s) => daten.szenarien.find((x) => x.schluessel === s.schluessel)).filter((s): s is SzenarioErgebnis => s !== undefined);
  const letzte = (s: SzenarioErgebnis) => s.jahre[s.jahre.length - 1];
  const zeilen: { name: string; wert: (s: SzenarioErgebnis) => number | null; zusatz?: (s: SzenarioErgebnis) => string }[] = [
    { name: `Überschuss ${daten.erstes_jahr}`, wert: (s) => s.jahre[0].ueberschuss },
    { name: "Schwächstes Jahr", wert: (s) => s.jahre.find((z) => z.jahr === s.schwaechstes_jahr)?.ueberschuss ?? null, zusatz: (s) => ` (${s.schwaechstes_jahr})` },
    { name: `Summe bis ${daten.letztes_jahr}`, wert: (s) => s.summe },
    { name: `Restschuld Ende ${daten.letztes_jahr}`, wert: (s) => letzte(s).restschuld },
    { name: `Wert Ende ${daten.letztes_jahr}`, wert: (s) => letzte(s).wert },
  ];
  return <Panel titel="Ergebnis" aktionen={rechnet ? <span role="status" className="text-[13px] text-muted">Rechnet …</span> : undefined}>
    <div className={`overflow-x-auto px-4 pb-4 ${rechnet ? "opacity-60" : ""}`}>
      <table aria-label="Ergebnis je Szenario" className="w-full min-w-[480px] border-collapse text-sm">
        <Kopfzeile erste="" />
        <tbody>{zeilen.map((z) => <tr key={z.name} className="border-b border-line-soft last:border-0">
          <th scope="row" className="py-2.5 pr-3 text-left font-normal text-ink">{z.name}</th>
          {nach.map((s) => {
            const wert = z.wert(s);
            return <td key={s.schluessel} className={`whitespace-nowrap py-2.5 pl-3 text-right tabular-nums ${wert !== null && wert < 0 ? "text-danger" : "text-ink"}`}>
              {wert === null ? "–" : euro(wert)}{z.zusatz ? <span className="text-muted">{z.zusatz(s)}</span> : null}
            </td>;
          })}
        </tr>)}</tbody>
      </table>
      <p className="mb-0 mt-3 text-[13px] text-muted">Überschuss vor Steuern und eigener Rücklagenbildung, in Preisen des jeweiligen Jahres.</p>
    </div>
  </Panel>;
}

/** Zahlenfeld mit eigenem Text; übernommen wird nur ein gültiger Wert. */
function ZahlFeld({ label, wert, min, max, ganzzahl, aendern, className = "w-20" }: {
  label: string; wert: number; min: number; max: number; ganzzahl?: boolean; aendern: (wert: number) => void; className?: string;
}) {
  const [text, setText] = useState(alsText(wert));
  const zahl = parseProzent(text);
  const gueltig = (z: number | null): z is number => z !== null && z >= min && z <= max && (!ganzzahl || Number.isInteger(z));
  return <Eingabe aria-label={label} inputMode="decimal" className={`${className} text-right tabular-nums`} value={text} aria-invalid={!gueltig(zahl)}
    title={gueltig(zahl) ? undefined : `Zwischen ${min} und ${max}`}
    onChange={(e) => {
      setText(e.target.value);
      const neu = parseProzent(e.target.value);
      if (gueltig(neu)) aendern(neu);
    }} />;
}

type Annahmenzeile = { feld: string; name: string; einheit: string; min: number; max: number; ganzzahl?: boolean };
const ZEILEN: Annahmenzeile[] = [
  { feld: "anschlusszins", name: "Anschlusszins", einheit: "%", min: 0, max: 20 },
  { feld: "tilgung", name: "Tilgung nach Anschluss", einheit: "%", min: 0, max: 20 },
  { feld: "mietsteigerung", name: "Mieten ohne Index p. a.", einheit: "%", min: -20, max: 50 },
  { feld: "kosten_ueber_inflation", name: "Kosten über Inflation", einheit: "%-Pkt.", min: -20, max: 50 },
  { feld: "mietausfall", name: "Mietausfall", einheit: "%", min: 0, max: 100 },
  { feld: "leerstand_monate", name: "Leerstand je Wechsel", einheit: "Mon.", min: 0, max: 36, ganzzahl: true },
  { feld: "wertentwicklung", name: "Wertentwicklung p. a.", einheit: "%", min: -20, max: 50 },
];

function Annahmen({ vorgaben, abweichungen, erstes, aendern, zuruecksetzen }: {
  vorgaben: SzenarienAnnahmen; abweichungen: Abweichungen; erstes: number; aendern: (pfad: string, wert: Annahmenwert) => void; zuruecksetzen: () => void;
}) {
  const [runde, setRunde] = useState(0); // setzt nach „Vorgaben“ auch halb getippte Werte zurück
  const annahmen = annahmenMischen(vorgaben, abweichungen);
  const einzeljahre = Object.keys(vorgaben.basis.inflation);
  const zeilen: Annahmenzeile[] = [
    ...einzeljahre.map((j) => ({ feld: `inflation.${j}`, name: `Inflation ${j}`, einheit: "%", min: -20, max: 50 })),
    { feld: "inflation_danach", name: einzeljahre.length ? "Inflation danach" : "Inflation", einheit: "%", min: -20, max: 50 },
    ...ZEILEN,
  ];
  const g = annahmen.gemeinsam;
  const zahl = (pfad: string) => vorgabewert(annahmen, pfad) as number;
  return <Panel titel="Annahmen" aktionen={<Button groesse="klein" variante="leise" onClick={() => { zuruecksetzen(); setRunde(runde + 1); }}>Vorgaben wiederherstellen</Button>}>
    <div className="overflow-x-auto px-4 pb-4" key={runde}>
      <table aria-label="Annahmen je Szenario" className="w-full min-w-[440px] border-collapse text-sm">
        <Kopfzeile erste="Alle Werte sind änderbar" />
        <tbody>{zeilen.map((z) => <tr key={z.feld} className="border-b border-line-soft">
          <th scope="row" className="py-1 pr-3 text-left font-normal text-ink">{z.name} <span className="text-muted">({z.einheit})</span></th>
          {SZENARIEN.map((s) => <td key={s.schluessel} className="py-1 pl-3 text-right">
            <ZahlFeld label={`${z.name}, ${s.name}`} wert={zahl(`${s.schluessel}.${z.feld}`)} min={z.min} max={z.max} ganzzahl={z.ganzzahl}
              aendern={(wert) => aendern(`${s.schluessel}.${z.feld}`, wert)} />
          </td>)}
        </tr>)}</tbody>
      </table>
      <details className="mt-3 text-sm">
        <summary className="cursor-pointer text-ink">Weitere Annahmen für alle Szenarien</summary>
        <div className="mt-3 flex flex-col gap-3">
          <div className="flex flex-wrap items-end gap-3">
            <div className="flex flex-col gap-1 text-[12.5px] text-muted"><span aria-hidden="true">Instandhaltung (€ je m² und Jahr)</span>
              <ZahlFeld label="Instandhaltung in Euro je m² und Jahr" className="w-28" wert={g.instandhaltung_qm} min={0} max={1000} aendern={(w) => aendern("gemeinsam.instandhaltung_qm", w)} /></div>
            <div className="flex flex-col gap-1 text-[12.5px] text-muted"><span aria-hidden="true">Verwaltung (€ je Eigentumswohnung und Jahr)</span>
              <ZahlFeld label="Verwaltung in Euro je Eigentumswohnung und Jahr" className="w-28" wert={g.verwaltung_einheit} min={0} max={10000} aendern={(w) => aendern("gemeinsam.verwaltung_einheit", w)} /></div>
            <Feld label="Geplante Maßnahmen im Jahr">
              <Auswahl value={g.massnahmen_jahr ?? ""} onChange={(e) => aendern("gemeinsam.massnahmen_jahr", e.target.value ? Number(e.target.value) : null)}>
                <option value="">nicht einrechnen</option>
                {Array.from({ length: 10 }, (_, i) => erstes + i).map((j) => <option key={j} value={j}>{j}</option>)}
              </Auswahl>
            </Feld>
          </div>
          <Schalter wert={g.freie_einheiten_vermieten} aendern={(w) => aendern("gemeinsam.freie_einheiten_vermieten", w)}>Heute leer stehende Einheiten wieder vermieten</Schalter>
          <Schalter wert={g.angespannter_markt} aendern={(w) => aendern("gemeinsam.angespannter_markt", w)}>Angespannter Wohnungsmarkt: Kappungsgrenze 15 statt 20 % in drei Jahren</Schalter>
          <Schalter wert={g.indexbremse} aendern={(w) => aendern("gemeinsam.indexbremse", w)}>Indexbremse: Steigerungen über 3 % im Jahr zählen nur zur Hälfte (noch nicht in Kraft)</Schalter>
        </div>
      </details>
      <p className="mb-0 mt-3 text-[13px] text-muted">Änderungen bleiben in diesem Browser gespeichert. Die Inflation bis 2029 folgt der Prognose der Bundesbank vom Dezember 2026, danach dem Ziel der EZB; die übrigen Werte sind Annahmen.</p>
    </div>
  </Panel>;
}

function Schalter({ wert, aendern, children }: { wert: boolean; aendern: (wert: boolean) => void; children: string }) {
  return <label className="flex items-start gap-2"><input type="checkbox" className="mt-0.5 accent-accent" checked={wert} onChange={(e) => aendern(e.target.checked)} />{children}</label>;
}

function Ereignisse({ liste }: { liste: SzenarioEreignis[] }) {
  const [alle, setAlle] = useState(false);
  const spalten: Spalte<SzenarioEreignis & { id: number }>[] = [
    { kopf: "Monat", breite: "90px", zelle: (e) => <span className="tabular-nums text-muted">{e.monat.slice(5, 7)}/{e.monat.slice(0, 4)}</span> },
    { kopf: "Was", breite: "minmax(180px, 1fr)", zelle: (e) => <span className="font-medium">{e.titel}</span> },
    { kopf: "Änderung", breite: "minmax(280px, 2fr)", zelle: (e) => e.text },
  ];
  const zeilen = liste.map((e, id) => ({ ...e, id }));
  return <Panel titel="Was sich wann ändert" aktionen={liste.length > 10 ? <Button groesse="klein" variante="leise" onClick={() => setAlle(!alle)}>{alle ? "Weniger anzeigen" : `Alle ${liste.length} anzeigen`}</Button> : undefined}>
    <Tabelle spalten={spalten} zeilen={alle ? zeilen : zeilen.slice(0, 10)} schluessel={(e) => e.id} mindestbreite={600}
      leer="Im gewählten Zeitraum endet weder ein Vertrag noch eine Zinsbindung." />
  </Panel>;
}

function Jahrestabelle({ szenario }: { szenario: SzenarioErgebnis }) {
  const [offen, setOffen] = useState(false);
  const mitMassnahmen = szenario.jahre.some((z) => z.massnahmen > 0);
  const mitErsatz = szenario.jahre.some((z) => z.tilgungsersatz > 0);
  const spalte = (kopf: string, wert: (z: SzenarioJahr) => number | null): Spalte<SzenarioJahr> => ({
    kopf, breite: "minmax(100px, 1fr)", rechts: true,
    zelle: (z) => { const w = wert(z); return <span className={`tabular-nums ${w !== null && w < 0 ? "text-danger" : ""}`}>{w === null ? "–" : euro(w)}</span>; },
  });
  const spalten: Spalte<SzenarioJahr>[] = [
    { kopf: "Jahr", breite: "80px", zelle: (z) => z.jahr },
    spalte("Miete", (z) => z.miete), spalte("Kosten", (z) => z.kosten),
    ...(mitMassnahmen ? [spalte("Maßnahmen", (z) => z.massnahmen)] : []),
    spalte("Zins", (z) => z.zins), spalte("Tilgung", (z) => z.tilgung),
    ...(mitErsatz ? [spalte("Tilgungsersatz", (z) => z.tilgungsersatz)] : []),
    spalte("Überschuss", (z) => z.ueberschuss),
    spalte("Restschuld", (z) => z.restschuld), spalte("Wert", (z) => z.wert),
  ];
  return <Panel titel="Werte je Jahr" aktionen={<Button groesse="klein" variante="leise" aria-expanded={offen} onClick={() => setOffen(!offen)}>{offen ? "Tabelle ausblenden" : "Tabelle anzeigen"}</Button>}>
    {offen && <Tabelle spalten={spalten} zeilen={szenario.jahre} schluessel={(z) => z.jahr} mindestbreite={860} />}
  </Panel>;
}

function zielpfad(h: SzenarienHinweis): { pfad: string; text: string } | null {
  switch (h.ziel) {
    case "einheit": return { pfad: `/einheiten/${h.ziel_id}`, text: "Einheit öffnen" };
    case "vertrag": return { pfad: `/vertraege/${h.ziel_id}`, text: "Vertrag öffnen" };
    case "objekt": return { pfad: `/objekte/${h.ziel_id}`, text: "Objekt öffnen" };
    case "darlehen": return { pfad: `/finanzierung?darlehen=${h.ziel_id}`, text: "Darlehen öffnen" };
    case "kosten": return { pfad: "/ausgaben", text: "Kosten erfassen" };
    case "massnahmen": return { pfad: "/instandhaltung", text: "Maßnahmen öffnen" };
    default: return null;
  }
}

function Hinweise({ titel, liste }: { titel: string; liste: SzenarienHinweis[] }) {
  if (!liste.length) return null;
  return <Panel titel={titel}>
    <ul className="m-0 flex list-none flex-col gap-2 px-4 pb-4 text-sm text-ink">
      {liste.map((h) => {
        const ziel = zielpfad(h);
        return <li key={`${h.text}-${h.ziel}-${h.ziel_id}`}>{h.text}{ziel ? <> <Link to={ziel.pfad} className="whitespace-nowrap text-accent-text">{ziel.text}</Link></> : null}</li>;
      })}
    </ul>
  </Panel>;
}

function Rechenweg({ erstes }: { erstes: number }) {
  return <Panel titel="So wird gerechnet">
    <ul className="m-0 list-disc px-8 pb-4 text-sm text-muted">
      <li>Die Prognose beginnt mit dem Jahr {erstes}. Vergangene Zahlungen kommen nicht vor.</li>
      <li>Miete ist Kaltmiete und Stellplatz abzüglich Mietausfall. Umlagefähige Kosten trägt der Mieter; bei Leerstand und Inklusivmiete zählen sie als Kosten.</li>
      <li>Indexmieten steigen alle zwölf Monate mit der Inflation, andere Mieten nach vereinbarten Staffeln alle drei Jahre um den angenommenen Satz bis zur Kappungsgrenze. Ob die ortsübliche Vergleichsmiete das zulässt, prüft Vermetris nicht.</li>
      <li>Unbefristete Verträge laufen weiter. Nach einem Vertragsende folgt der unterschriebene neue Vertrag, sonst Leerstand und eine Neuvermietung zur Marktmiete oder zur letzten Miete.</li>
      <li>Nach der Zinsbindung gilt: Rate = Restschuld × (Anschlusszins + Tilgung) / 12. Erfasste Anschlusskonditionen haben Vorrang. Ist die neue Rate niedriger als die bisherige, steigt der Überschuss, dafür dauert die Tilgung länger. Einzelne Darlehen zeigen die <Link to="/finanzierung/zinsszenario" className="text-accent-text">Zinsszenarien</Link>.</li>
      <li>Beiträge zum Tilgungsersatz eines Darlehens mindern den Überschuss. Die erwartete Auszahlung trägt geplante Sondertilgungen und mindert die Restschuld am Ende der Zinsbindung oder Laufzeit; sie zählt nicht als Überschuss, auch nicht ein Rest nach der Ablösung.</li>
      <li>Prognose auf Basis der Annahmen, keine Finanz- oder Steuerberatung.</li>
    </ul>
  </Panel>;
}
