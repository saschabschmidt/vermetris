import { Link } from "react-router-dom";
import type { AufstellungZeile, Immobilienaufstellung } from "../api/banktabellen";
import { Betrag, Tabelle } from "../design";
import type { Spalte } from "../design";
import { ltvKuerzel } from "../lib/ltv";

const zahl = (wert: string | null | undefined) => (wert == null ? null : Number(wert));
const flaeche = new Intl.NumberFormat("de-DE", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const tag = (iso: string | null) => (iso ? new Date(`${iso}T00:00:00`).toLocaleDateString("de-DE") : "–");

type Zeile = Pick<AufstellungZeile, "wohnflaeche" | "verkehrswert" | "kaltmiete" | "kosten" | "restschuld" | "rate" | "grundschuld"> & Partial<AufstellungZeile>;

const betrag = (feld: "verkehrswert" | "kaltmiete" | "kosten" | "restschuld" | "rate" | "grundschuld") => (z: Zeile) => <Betrag wert={zahl(z[feld])} />;

/** Angaben je Darlehen untereinander, damit Kreditgeber, Zinssatz und Zinsbindung zusammenpassen. */
const jeDarlehen = (text: (d: AufstellungZeile["darlehen"][number]) => string) => (z: Zeile) => (z.darlehen?.length
  ? <span className="flex flex-col">{z.darlehen.map((d) => <span key={d.darlehen_id}>{text(d)}</span>)}</span>
  : z.name === undefined ? null : "–");

function spalten(a: Immobilienaufstellung): Spalte<Zeile>[] {
  return [
    { kopf: "Position", breite: "minmax(130px, 1.2fr)", zelle: (z) => <span className="font-medium">{z.name ?? "Summe"}</span> },
    { kopf: "Anschrift", breite: "minmax(150px, 1.4fr)", zelle: (z) => z.anschrift },
    { kopf: "Eigentümer (Anteil)", breite: "minmax(140px, 1.2fr)", zelle: (z) => z.eigentuemer },
    { kopf: "Objektart", breite: "minmax(120px, 1fr)", zelle: (z) => z.objektart },
    { kopf: "Baujahr", breite: "80px", zelle: (z) => (z.name === undefined ? null : z.baujahr ?? "–") },
    { kopf: "Wohnfläche [m²]", breite: "100px", rechts: true, zelle: (z) => (z.wohnflaeche == null ? "–" : flaeche.format(Number(z.wohnflaeche))) },
    { kopf: "Grundstück [m²]", breite: "100px", rechts: true, zelle: (z) => (z.name === undefined ? null : z.grundstueck == null ? "–" : flaeche.format(Number(z.grundstueck))) },
    { kopf: "Verkehrswert", breite: "140px", rechts: true, zelle: (z) => <><Betrag wert={zahl(z.verkehrswert)} />{z.verkehrswert && z.wert_quelle ? ` (${ltvKuerzel(z.wert_quelle)})` : ""}</> },
    { kopf: "Kaltmiete im Monat", breite: "110px", rechts: true, zelle: (z) => <><Betrag wert={zahl(z.kaltmiete)} />{z.miete_geschaetzt ? " *" : ""}</> },
    ...(a.kosten_jahr ? [{ kopf: `Nicht umlegbare Kosten ${a.kosten_jahr}`, breite: "120px", rechts: true, zelle: betrag("kosten") }] : []),
    { kopf: "Kreditgeber", breite: "minmax(130px, 1.1fr)", zelle: jeDarlehen((d) => d.kreditgeber + (d.auch_andere ? " ¹" : "")) },
    { kopf: "Restschuld", breite: "120px", rechts: true, zelle: betrag("restschuld") },
    { kopf: "Rate im Monat", breite: "100px", rechts: true, zelle: betrag("rate") },
    { kopf: "Zinssatz", breite: "80px", rechts: true, zelle: jeDarlehen((d) => (d.zinssatz == null ? "–" : `${flaeche.format(Number(d.zinssatz))} %`)) },
    { kopf: "Zinsbindung bis", breite: "110px", zelle: jeDarlehen((d) => tag(d.zinsbindung)) },
    { kopf: "Grundschuld", breite: "120px", rechts: true, zelle: betrag("grundschuld") },
  ];
}

const ZIEL: Record<Immobilienaufstellung["offen"][number]["ziel"], (id: number) => string> = {
  objekt: (id) => `/objekte/${id}`, einheit: (id) => `/einheiten/${id}`, darlehen: (id) => `/finanzierung?darlehen=${id}`,
};

export function ImmobilienaufstellungAnzeige({ a }: { a: Immobilienaufstellung }) {
  const felder = [...new Set(a.offen.map((o) => o.feld))];
  const zeilen: Zeile[] = [...a.zeilen, a.summe];
  const bemerkungen = a.zeilen.flatMap((z) => (z.bemerkung ? [`${z.name}: ${z.bemerkung}.`] : []));
  return <>
    <p className="m-0 px-4 pb-3 text-sm text-muted">
      {a.auszug ? `Auszug: ${a.einheiten} von ${a.einheiten_gesamt} Einheiten des Bestands.` : `Gesamter Bestand: ${a.einheiten} ${a.einheiten === 1 ? "Einheit" : "Einheiten"}.`}
    </p>
    <Tabelle spalten={spalten(a)} zeilen={zeilen} schluessel={(z) => z.einheit_ids?.join("-") ?? "summe"} hervorgehoben={(z) => z.name === undefined} mindestbreite={a.kosten_jahr ? 1960 : 1840} />
    {felder.length > 0 && <div className="px-4 py-3 text-sm">
      <div className="pb-1 font-medium">Noch nicht erfasst</div>
      <ul className="m-0 pl-4">{felder.map((feld) => <li key={feld}>{feld}:{" "}
        {a.offen.filter((o) => o.feld === feld).map((o, i) => <span key={`${o.ziel}-${o.ziel_id}`}>{i ? ", " : ""}<Link className="text-accent-text underline" to={ZIEL[o.ziel](o.ziel_id)}>{o.name}</Link></span>)}
      </li>)}</ul>
    </div>}
    <ul className="m-0 list-none px-4 py-3 text-[13px] text-muted">
      {[...bemerkungen, ...a.hinweise, ...a.fussnoten].map((t) => <li key={t}>{t}</li>)}
    </ul>
  </>;
}
