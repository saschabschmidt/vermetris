import { useState } from "react";
import { useGrundrissAendern, useGrundrissAnlegen, useGrundrissPruefen } from "../api/grundrisse";
import type { Aussenfaktor, Grundriss } from "../api/grundrisse";
import type { Einheit } from "../api/stammdaten";
import { Auswahl, Button, Dialog, Eingabe, Feld, Hinweis, Laden } from "../design";
import { heute } from "../lib/zahlen";
import { NUTZUNG } from "../lib/grundriss";
import type { Modell, RaumModell, TeilModell } from "../lib/grundriss";
import { AussenfaktorFeld, Befunde, Flaechen } from "./Grundriss";

type Hoehe = "ab_2m" | "1_bis_2m" | "unter_1m";
type Teil = { schluessel: number; bezeichnung: string; laenge: string; breite: string; flaeche: string; abzug: boolean; hoehe: Hoehe };
type RaumEingabe = { schluessel: number; id?: string; name: string; nutzung: string; plan: string; teile: Teil[] };


let zaehler = 0;
const neuerSchluessel = () => ++zaehler;
const leererTeil = (): Teil => ({ schluessel: neuerSchluessel(), bezeichnung: "", laenge: "", breite: "", flaeche: "", abzug: false, hoehe: "ab_2m" });
const leererRaum = (): RaumEingabe => ({ schluessel: neuerSchluessel(), name: "", nutzung: "wohnen", plan: "", teile: [leererTeil()] });

const zahl = (text: string): number | null => {
  const t = text.trim().replace(/\s/g, "").replace(",", ".");
  if (!t) return null;
  const n = Number(t);
  return Number.isFinite(n) ? n : null;
};
const text = (wert: number | undefined | null) => (wert == null ? "" : String(wert).replace(".", ","));
const qm = (wert: number) => `${wert.toLocaleString("de-DE", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} m²`;

function teilWert(t: Teil): number {
  const l = zahl(t.laenge), b = zahl(t.breite), f = zahl(t.flaeche);
  const wert = l !== null && b !== null ? l * b : (f ?? 0);
  return t.abzug ? -wert : wert;
}

function ausModell(modell: Modell): RaumEingabe[] {
  return (modell.geschosse?.[0]?.raeume ?? []).map((r) => ({
    schluessel: neuerSchluessel(), id: r.id, name: r.name, nutzung: r.nutzung, plan: text(r.flaeche_laut_plan),
    teile: (r.masse ?? []).map((t) => ({
      schluessel: neuerSchluessel(), bezeichnung: t.bezeichnung ?? "", laenge: text(t.laenge), breite: text(t.breite),
      flaeche: t.laenge == null ? text(t.flaeche) : "", abzug: !!t.abzug, hoehe: t.hoehe ?? "ab_2m",
    })),
  }));
}

function idAus(name: string, vergeben: Set<string>): string {
  const basis = name.toLowerCase().replace(/ä/g, "ae").replace(/ö/g, "oe").replace(/ü/g, "ue").replace(/ß/g, "ss")
    .replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 34) || "raum";
  let id = basis, n = 2;
  while (vergeben.has(id)) id = `${basis}-${n++}`;
  vergeben.add(id);
  return id;
}

function zuModell(raeume: RaumEingabe[], gesamt: string, vorlage: Modell | null): Modell {
  const vergeben = new Set(raeume.flatMap((r) => (r.id ? [r.id] : [])));
  const modellRaeume: RaumModell[] = raeume.map((r) => {
    const masse = r.teile.filter((t) => t.laenge.trim() || t.breite.trim() || t.flaeche.trim()).map((t): TeilModell => {
      const l = zahl(t.laenge), b = zahl(t.breite);
      const teil: TeilModell = l !== null || b !== null ? { laenge: l ?? undefined, breite: b ?? undefined } : { flaeche: zahl(t.flaeche) ?? undefined };
      if (t.abzug) teil.abzug = true;
      if (t.hoehe !== "ab_2m") teil.hoehe = t.hoehe;
      if (t.bezeichnung.trim()) teil.bezeichnung = t.bezeichnung.trim();
      return teil;
    });
    const plan = zahl(r.plan);
    return {
      id: r.id ?? idAus(r.name, vergeben), name: r.name.trim(), nutzung: r.nutzung, masse,
      ...(plan !== null ? { flaeche_laut_plan: plan } : {}),
    };
  });
  const flaeche = zahl(gesamt);
  const geschoss = vorlage?.geschosse?.[0];
  const { flaeche_laut_plan: _alt, ...rest } = vorlage ?? { format: "vermetris-grundriss", version: "1.0", quelle: { art: "aufmass" } };
  void _alt;
  return {
    ...rest,
    ...(flaeche !== null ? { flaeche_laut_plan: flaeche } : {}),
    geschosse: [{ ...(geschoss ?? { id: "wohnung", name: "Wohnung" }), waende: geschoss?.waende ?? [], raeume: modellRaeume }],
  };
}

export function VonHandDialog({ einheit, fassung, schliessen }: { einheit: Einheit; fassung?: Grundriss; schliessen: (neu?: number) => void }) {
  const vorlage = fassung ? (fassung.modell as Modell) : null;
  const [raeume, setRaeume] = useState<RaumEingabe[]>(() => (vorlage ? ausModell(vorlage) : [leererRaum()]));
  const [gesamt, setGesamt] = useState(text(vorlage?.flaeche_laut_plan));
  const [faktor, setFaktor] = useState<Aussenfaktor>(fassung?.faktor_aussenflaechen ?? "0.25");
  const [gueltigAb, setGueltigAb] = useState(fassung?.gueltig_ab ?? heute());
  const [bezeichnung, setBezeichnung] = useState(fassung?.bezeichnung ?? "");
  const [geprueft, setGeprueft] = useState<string | null>(null);
  const pruefen = useGrundrissPruefen(einheit.id);
  const anlegen = useGrundrissAnlegen(einheit.id);
  const aendern = useGrundrissAendern(einheit.id);
  const inhalt = JSON.stringify(zuModell(raeume, gesamt, vorlage));
  const aktuell = geprueft === `${inhalt}|${faktor}`;
  const unvollstaendig = raeume.some((r) => !r.name.trim());
  const speichern = fassung ? aendern : anlegen;

  function starten(f = faktor) {
    setGeprueft(`${inhalt}|${f}`);
    pruefen.mutate({ inhalt, faktor_aussenflaechen: f });
  }

  function raumAendern(schluessel: number, aenderung: Partial<RaumEingabe>) {
    setRaeume((alt) => alt.map((r) => (r.schluessel === schluessel ? { ...r, ...aenderung } : r)));
  }

  function teilAendern(raum: RaumEingabe, schluessel: number, aenderung: Partial<Teil>) {
    raumAendern(raum.schluessel, { teile: raum.teile.map((t) => (t.schluessel === schluessel ? { ...t, ...aenderung } : t)) });
  }

  function sichern() {
    const body = { inhalt, faktor_aussenflaechen: faktor, gueltig_ab: gueltigAb, bezeichnung: bezeichnung.trim() || null };
    if (fassung) aendern.mutate({ id: fassung.id, body }, { onSuccess: (neu) => schliessen(neu.id) });
    else anlegen.mutate(body, { onSuccess: (neu) => schliessen(neu.id) });
  }

  const summe = raeume.reduce((s, r) => s + r.teile.reduce((t, teil) => t + teilWert(teil), 0), 0);

  return <Dialog offen sehrBreit titel={fassung ? "Räume bearbeiten" : "Räume von Hand erfassen"} beiSchliessen={() => schliessen()} aktionen={<>
    <Button onClick={() => schliessen()}>Abbrechen</Button>
    <Button disabled={unvollstaendig || pruefen.isPending} onClick={() => starten()}>Prüfen</Button>
    <Button variante="primaer" disabled={!aktuell || !pruefen.data?.gueltig || !gueltigAb || speichern.isPending} onClick={sichern}>Speichern</Button>
  </>}>
    <div className="flex flex-col gap-4">
      <p className="m-0 text-muted">
        Tragen Sie die Räume wie in einer Wohnflächenberechnung ein: je Zeile Länge × Breite in Metern oder eine Fläche.
        Abzüge (z. B. Schornstein, Vorsprung) markieren Sie als Abzug, Flächen unter Dachschrägen mit ihrer Höhe.
      </p>
      {raeume.map((r, i) => {
        const raumSumme = r.teile.reduce((s, t) => s + teilWert(t), 0);
        return <fieldset key={r.schluessel} aria-label={`Raum ${i + 1}`} className="m-0 flex flex-col gap-2 rounded-lg border border-line p-3">
          <div className="flex flex-wrap items-end gap-2">
            <Feld label="Raum"><Eingabe value={r.name} maxLength={100} onChange={(e) => raumAendern(r.schluessel, { name: e.target.value })} /></Feld>
            <Feld label="Nutzung">
              <Auswahl value={r.nutzung} onChange={(e) => raumAendern(r.schluessel, { nutzung: e.target.value })}>
                {Object.entries(NUTZUNG).map(([wert, name]) => <option key={wert} value={wert}>{name}</option>)}
              </Auswahl>
            </Feld>
            <Feld label="Fläche laut Unterlagen (m²)">
              <Eingabe className="w-28" inputMode="decimal" value={r.plan} onChange={(e) => raumAendern(r.schluessel, { plan: e.target.value })} />
            </Feld>
            <span className="pb-2 font-mono tabular-nums" aria-label={`Summe Raum ${i + 1}`}>= {qm(raumSumme)}</span>
            {raeume.length > 1 ? <Button groesse="klein" variante="leise" onClick={() => setRaeume((alt) => alt.filter((x) => x.schluessel !== r.schluessel))}>Raum entfernen</Button> : null}
          </div>
          {r.teile.map((t, j) => <div key={t.schluessel} role="group" aria-label={`Raum ${i + 1}, Zeile ${j + 1}`} className="flex flex-wrap items-center gap-2">
            <Eingabe className="w-40" aria-label="Bezeichnung der Zeile" placeholder="Bezeichnung (optional)" value={t.bezeichnung}
              onChange={(e) => teilAendern(r, t.schluessel, { bezeichnung: e.target.value })} />
            <Eingabe className="w-24" aria-label="Länge (m)" placeholder="Länge" inputMode="decimal" value={t.laenge} disabled={!!t.flaeche.trim()}
              onChange={(e) => teilAendern(r, t.schluessel, { laenge: e.target.value })} />
            <span aria-hidden="true">×</span>
            <Eingabe className="w-24" aria-label="Breite (m)" placeholder="Breite" inputMode="decimal" value={t.breite} disabled={!!t.flaeche.trim()}
              onChange={(e) => teilAendern(r, t.schluessel, { breite: e.target.value })} />
            <span className="text-muted">oder</span>
            <Eingabe className="w-24" aria-label="Fläche (m²)" placeholder="Fläche" inputMode="decimal" value={t.flaeche}
              disabled={!!(t.laenge.trim() || t.breite.trim())} onChange={(e) => teilAendern(r, t.schluessel, { flaeche: e.target.value })} />
            <label className="flex items-center gap-1">
              <input type="checkbox" checked={t.abzug} onChange={(e) => teilAendern(r, t.schluessel, { abzug: e.target.checked })} /> Abzug
            </label>
            <Auswahl aria-label="Lichte Höhe" value={t.hoehe} onChange={(e) => teilAendern(r, t.schluessel, { hoehe: e.target.value as Hoehe })}>
              <option value="ab_2m">ab 2 m</option>
              <option value="1_bis_2m">1 bis 2 m (zur Hälfte)</option>
              <option value="unter_1m">unter 1 m (zählt nicht)</option>
            </Auswahl>
            {r.teile.length > 1 ? <Button groesse="klein" variante="leise" aria-label="Zeile entfernen"
              onClick={() => raumAendern(r.schluessel, { teile: r.teile.filter((x) => x.schluessel !== t.schluessel) })}>×</Button> : null}
          </div>)}
          <span><Button groesse="klein" variante="leise" onClick={() => raumAendern(r.schluessel, { teile: [...r.teile, leererTeil()] })}>Zeile hinzufügen</Button></span>
        </fieldset>;
      })}
      <span><Button groesse="klein" onClick={() => setRaeume((alt) => [...alt, leererRaum()])}>Raum hinzufügen</Button></span>
      <p className="m-0 text-muted">Summe der Zeilen ohne Faktoren und Höhenabzug: <span className="font-mono tabular-nums">{qm(summe)}</span></p>
      <div className="flex flex-wrap items-end gap-3">
        <Feld label="Wohnfläche laut Unterlagen (m²)" hinweis="zur Kontrolle, z. B. aus der alten Berechnung">
          <Eingabe className="w-28" inputMode="decimal" value={gesamt} onChange={(e) => setGesamt(e.target.value)} />
        </Feld>
        <Feld label="Gültig ab"><Eingabe type="date" value={gueltigAb} onChange={(e) => setGueltigAb(e.target.value)} /></Feld>
        <Feld label="Bezeichnung" hinweis="neutral, z. B. Bestand">
          <Eingabe value={bezeichnung} maxLength={200} onChange={(e) => setBezeichnung(e.target.value)} />
        </Feld>
        <AussenfaktorFeld wert={faktor} aendern={(wert) => {
          setFaktor(wert);
          if (geprueft?.startsWith(`${inhalt}|`)) starten(wert);
        }} />
      </div>
      {unvollstaendig ? <p className="m-0 text-muted">Jeder Raum braucht einen Namen.</p> : null}
      {pruefen.isPending ? <Laden /> : pruefen.isError ? <Hinweis art="fehler">{pruefen.error.message}</Hinweis> : pruefen.data ? <>
        {pruefen.data.gueltig && !pruefen.data.befunde.length ? <Hinweis art="erfolg">Keine Auffälligkeiten.</Hinweis> : null}
        <Befunde bericht={pruefen.data} />
        <Flaechen bericht={pruefen.data} stammdaten={einheit.flaeche} />
      </> : null}
      {speichern.isError && <Hinweis art="fehler">{speichern.error.message}</Hinweis>}
    </div>
  </Dialog>;
}
