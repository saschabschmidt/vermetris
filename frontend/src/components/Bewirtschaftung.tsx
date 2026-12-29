// Bewirtschaftungsübersicht: Einnahmen, Ausgaben nach Gruppe, Kapitaldienst, Rücklagen, Cashflow.
import { useState } from "react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Auswahl, Betrag, FehlerAnzeige, Hinweis, Laden, Panel, Tabelle } from "../design";
import type { Spalte } from "../design";
import { useBewirtschaftung } from "../api/ruecklagen";
import type { Bewirtschaftung, UeEinheit, UeSumme } from "../api/ruecklagen";

type Objekt = Bewirtschaftung["objekte"][number];
type ZeileDaten = { key: string; objekt: Objekt; einheit?: UeEinheit; werte: UeSumme };

function jahre(): number[] {
  const j = new Date().getFullYear();
  return [j, j - 1, j - 2, j - 3];
}

function JahrWahl({ jahr, setJahr }: { jahr: number; setJahr: (j: number) => void }) {
  return (
    <Auswahl aria-label="Jahr" value={jahr} onChange={(e) => setJahr(Number(e.target.value))} className="h-8 w-24 text-[13px]">
      {jahre().map((j) => <option key={j} value={j}>{j}</option>)}
    </Auswahl>
  );
}

function Zeile({ label, wert, stark, leise, minus }: { label: ReactNode; wert: number; stark?: boolean; leise?: boolean; minus?: boolean }) {
  return (
    <div className={`flex items-center justify-between gap-3 border-t border-line-soft px-4 py-1.5 text-sm ${stark ? "font-semibold" : ""} ${leise ? "text-muted" : ""}`}>
      <span>{label}</span>
      <Betrag wert={minus && wert ? -wert : wert} className={stark && wert < 0 ? "text-warn" : ""} />
    </div>
  );
}

function Aufstellung({ d }: { d: UeSumme }) {
  return (
    <div className="flex flex-col pb-2">
      <Zeile label="Mieteinnahmen (Kaltmiete, Stellplätze)" wert={d.einnahmen.miete} />
      <Zeile label="Umlagen (NK-Vorauszahlungen)" wert={d.einnahmen.umlagen} />
      {d.einnahmen.nicht_zugeordnet ? <Zeile label="Zahlungen ohne Zuordnung" wert={d.einnahmen.nicht_zugeordnet} /> : null}
      {d.einnahmen.titel ? <Zeile label="Zinsen und Kosten laut Titel" wert={d.einnahmen.titel} /> : null}
      <Zeile label="Einnahmen" wert={d.einnahmen.summe} stark />
      <Zeile label={`Soll im Zeitraum: Miete ${fmt(d.einnahmen.soll_miete)}, Umlagen`} wert={d.einnahmen.soll_umlagen} leise />
      {d.ausgaben.gruppen.map((g) => <Zeile key={g.gruppe} label={g.gruppe} wert={g.betrag} minus />)}
      <Zeile label="Ausgaben (bezahlt)" wert={d.ausgaben.summe} stark minus />
      <Zeile label="davon umlagefähig" wert={d.ausgaben.umlagefaehig} leise />
      <Zeile label="Überschuss vor Kapitaldienst" wert={d.cashflow.vor_kapitaldienst} stark />
      <Zeile label="Zinsen laut Plan, noch nicht als Ausgabe übernommen" wert={d.kapitaldienst.zinsen} minus />
      <Zeile label="Tilgung laut Plan (mit Sondertilgungen)" wert={d.kapitaldienst.tilgung} minus />
      {d.tilgungsersatz.beitraege ? <Zeile label="Beiträge zum Tilgungsersatz" wert={d.tilgungsersatz.beitraege} minus /> : null}
      {d.tilgungsersatz.auszahlungen ? <Zeile label="Auszahlung aus dem Tilgungsersatz" wert={d.tilgungsersatz.auszahlungen} /> : null}
      <Zeile label="Cashflow nach Kapitaldienst" wert={d.cashflow.nach_kapitaldienst} stark />
      <Zeile label="Geplante Zuführung zu Rücklagen" wert={d.ruecklagen.zufuehrung} minus />
      {d.ruecklagen.einlagen ? <Zeile label="Einlagen in Rücklagen" wert={d.ruecklagen.einlagen} minus /> : null}
      {d.ruecklagen.entnahmen ? <Zeile label="Entnahmen aus Rücklagen" wert={d.ruecklagen.entnahmen} /> : null}
      <Zeile label="Frei verfügbar nach Rücklagen" wert={d.cashflow.nach_ruecklagen} stark />
      <div className="flex flex-wrap gap-x-6 gap-y-1 border-t border-line-soft px-4 pt-2 text-[13px] text-muted">
        <span>Rücklagen rechnerisch: <Betrag wert={d.ruecklagen.bestand} waehrung /></span>
        <span>Offene Rechnungen: {d.ausgaben.offen_anzahl} · <Betrag wert={d.ausgaben.offen} waehrung /></span>
        <Link to="/instandhaltung" className="text-accent-text underline">Offene Maßnahmen: {d.massnahmen.offen} · <Betrag wert={d.massnahmen.volumen} waehrung /></Link>
      </div>
    </div>
  );
}

function fmt(wert: number): string {
  return wert.toLocaleString("de-DE", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export function BewirtschaftungObjekt({ immobilieId }: { immobilieId: number }) {
  const [jahr, setJahr] = useState(new Date().getFullYear());
  const q = useBewirtschaftung(jahr, immobilieId);
  const o = q.data?.objekte[0];
  return (
    <Panel titel="Bewirtschaftung" aktionen={<JahrWahl jahr={jahr} setJahr={setJahr} />}>
      {q.isPending ? <Laden /> : q.isError ? <FehlerAnzeige fehler={q.error} erneut={() => q.refetch()} /> : o ? (
        <>
          {o.hinweise.length ? <div className="flex flex-col gap-2 px-4 pb-3">{o.hinweise.map((h) => <Hinweis key={h} art="warnung">{h}</Hinweis>)}</div> : null}
          <Aufstellung d={o} />
        </>
      ) : null}
    </Panel>
  );
}

/** Einnahmen und Kosten einer Einheit; gemeinsame Beträge des Hauses bleiben beim Objekt und werden nur genannt. */
export function BewirtschaftungEinheit({ immobilieId, einheitId }: { immobilieId: number; einheitId: number }) {
  const [jahr, setJahr] = useState(new Date().getFullYear());
  const q = useBewirtschaftung(jahr, immobilieId);
  const o = q.data?.objekte[0];
  const e = o?.einheiten.find((x) => x.einheit_id === einheitId);
  const g = o && o.einheiten.length > 1 ? o.gemeinsam : undefined;
  const gemeinsam = g ? ([["Einnahmen", g.einnahmen.summe], ["Ausgaben", g.ausgaben.summe], ["Kapitaldienst", g.kapitaldienst.summe],
    ["Beiträge zum Tilgungsersatz", g.tilgungsersatz.beitraege], ["Auszahlung aus dem Tilgungsersatz", g.tilgungsersatz.auszahlungen]] as const).filter(([, wert]) => wert) : [];
  return (
    <Panel titel="Einnahmen und Kosten" aktionen={<JahrWahl jahr={jahr} setJahr={setJahr} />}>
      {q.isPending ? <Laden /> : q.isError ? <FehlerAnzeige fehler={q.error} erneut={() => q.refetch()} /> : e ? (
        <>
          <Aufstellung d={e} />
          {gemeinsam.length ? (
            <p className="m-0 px-4 pb-4 pt-1 text-[13px] text-muted">
              Nicht enthalten, weil für mehrere Einheiten gebucht: {gemeinsam.map(([name, wert], i) => <span key={name}>{i ? ", " : ""}{name} <Betrag wert={wert} waehrung /></span>)}.{" "}
              <Link to={`/objekte/${immobilieId}`} className="text-accent-text underline">Zum Objekt</Link>
            </p>
          ) : null}
        </>
      ) : null}
    </Panel>
  );
}

export function BewirtschaftungPortfolio() {
  const [jahr, setJahr] = useState(new Date().getFullYear());
  const [details, setDetails] = useState(false);
  const q = useBewirtschaftung(jahr);
  // Hauptzeilen sind die Einheiten (auch ohne Buchungen), darunter je Objekt die gemeinsamen Beträge einmal.
  const zeilen: ZeileDaten[] = (q.data?.objekte ?? []).flatMap((o) => [
    ...o.einheiten.map((e) => ({ key: `e-${e.einheit_id}`, objekt: o, einheit: e, werte: e })),
    ...(o.gemeinsam ? [{ key: `g-${o.immobilie_id}`, objekt: o, werte: o.gemeinsam }] : []),
  ]);
  const spalten: Spalte<ZeileDaten>[] = [
    { kopf: "Einheit", breite: "minmax(140px, 1.4fr)", zelle: (z) => z.einheit
      ? <Link to={`/einheiten/${z.einheit.einheit_id}`} className="font-semibold text-ink no-underline hover:underline">{z.einheit.bezeichnung ?? `Einheit ${z.einheit.einheit_id}`}</Link>
      : <span className="text-muted">Gemeinsam</span> },
    { kopf: "Objekt", breite: "minmax(140px, 1.4fr)", zelle: (z) => <Link to={`/objekte/${z.objekt.immobilie_id}`} className="text-ink no-underline hover:underline">{z.objekt.name}</Link> },
    { kopf: "Einnahmen", breite: "minmax(100px, 1fr)", rechts: true, zelle: (z) => <Betrag wert={z.werte.einnahmen.summe} /> },
    { kopf: "Ausgaben", breite: "minmax(100px, 1fr)", rechts: true, zelle: (z) => <Betrag wert={z.werte.ausgaben.summe} /> },
    { kopf: "Kapitaldienst", breite: "minmax(100px, 1fr)", rechts: true, zelle: (z) => <Betrag wert={z.werte.kapitaldienst.summe} /> },
    { kopf: "Cashflow", breite: "minmax(100px, 1fr)", rechts: true, zelle: (z) => <Betrag wert={z.werte.cashflow.nach_kapitaldienst} className={z.werte.cashflow.nach_kapitaldienst < 0 ? "text-warn" : ""} /> },
    { kopf: "Rücklagen", breite: "minmax(100px, 1fr)", rechts: true, zelle: (z) => <Betrag wert={z.werte.ruecklagen.bestand} className={z.werte.ruecklagen.toepfe.some((t) => t.hinweise.length) ? "text-warn" : ""} /> },
    { kopf: "Maßnahmen", breite: "minmax(90px, 0.8fr)", rechts: true, zelle: (z) => <span className="font-mono">{z.werte.massnahmen.offen}</span> },
  ];
  return (
    <Panel titel="Bewirtschaftung" aktionen={<JahrWahl jahr={jahr} setJahr={setJahr} />}>
      {q.isPending ? <Laden /> : q.isError ? <FehlerAnzeige fehler={q.error} erneut={() => q.refetch()} /> : (
        <>
          <Tabelle spalten={spalten} zeilen={zeilen} schluessel={(z) => z.key} mindestbreite={860} />
          <div className="flex items-center justify-between border-t border-line px-4 py-2 text-sm font-semibold">
            <span>Portfolio {q.data.jahr}</span>
            <span className="flex gap-4">
              <span>Cashflow <Betrag wert={q.data.summe.cashflow.nach_kapitaldienst} waehrung /></span>
              <button type="button" onClick={() => setDetails(!details)} className="bg-transparent p-0 text-[13px] font-normal text-accent-text underline">
                {details ? "Aufstellung ausblenden" : "Aufstellung zeigen"}
              </button>
            </span>
          </div>
          {details ? <Aufstellung d={q.data.summe} /> : null}
        </>
      )}
    </Panel>
  );
}
