// Frühwarnung im Mietkonto: Kündigungsschwelle nach § 543 BGB und Verzugszinsen auf offene Forderungen ohne Mahnvorgang.
import { useState } from "react";
import type { Schemas } from "../api/client";
import { useZahlungsverzug } from "../api/mahnwesen";
import { Betrag, Button, Datum, Eingabe, FehlerAnzeige, Feld, Hinweis, Tabelle, formatEUR } from "../design";
import type { Spalte } from "../design";
import { heute } from "../lib/zahlen";

type Schwelle = Schemas["Kuendigungsschwelle"];
type Zinszeile = Schemas["Verzugszinszeile"];

export function KuendigungsschwelleHinweis({ schwelle }: { schwelle: Schwelle }) {
  if (schwelle.stand === "keiner") return null;
  const art = schwelle.stand === "erreicht" ? "fehler" : schwelle.stand === "vorwarnung" ? "warnung" : "info";
  const titel = schwelle.stand === "erreicht" ? "Kündigungsschwelle erreicht"
    : schwelle.stand === "vorwarnung" ? "Mietrückstand von einer Monatsmiete"
      : schwelle.stand === "unterschritten" ? "Kündigungsschwelle nicht mehr erreicht" : "Mietrückstand ausgeglichen";
  return <Hinweis art={art} titel={titel}>
    <span className="grid gap-1">
      {(schwelle.hinweise ?? []).map((h) => <span key={h}>{h}</span>)}
    </span>
  </Hinweis>;
}

const zinsSpalten: Spalte<Zinszeile>[] = [
  { kopf: "Forderung", breite: "minmax(160px, 2fr)", zelle: (z) => z.bezeichnung },
  { kopf: "Fällig", breite: "110px", zelle: (z) => <Datum iso={z.faellig_am} /> },
  { kopf: "Betrag", breite: "100px", rechts: true, zelle: (z) => <Betrag wert={Number(z.betrag)} /> },
  { kopf: "Offen", breite: "100px", rechts: true, zelle: (z) => <Betrag wert={Number(z.offen)} /> },
  { kopf: "Zinstage", breite: "80px", rechts: true, zelle: (z) => z.zinstage },
  { kopf: "Zinsen", breite: "100px", rechts: true, zelle: (z) => <Betrag wert={Number(z.zinsen)} /> },
];

// Ausgeglichene Forderungen haben keinen offenen Betrag mehr.
const fruehereSpalten = zinsSpalten.filter((s) => s.kopf !== "Offen");

function Hinweiszeilen({ texte }: { texte: string[] }) {
  return <>{texte.map((h) => <p key={h} className="m-0 text-[12.5px] text-muted">{h}</p>)}</>;
}

export function Zahlungsverzug({ vertragId }: { vertragId: number }) {
  const [stichtag, setStichtag] = useState(heute());
  const [aufschlag, setAufschlag] = useState<string | null>(null);
  const [zinsenOffen, setZinsenOffen] = useState(false);
  const daten = useZahlungsverzug(vertragId, stichtag, aufschlag);
  if (daten.isError) return <FehlerAnzeige fehler={daten.error} titel="Zahlungsverzug konnte nicht berechnet werden" />;
  if (!daten.data) return null;
  const { kuendigungsschwelle, verzugszinsen, standard_aufschlag } = daten.data;
  // Beide Berechnungen betrachten verschiedene Forderungen (Miete bzw. alles ohne Mahnvorgang); gezeigt wird der größere Betrag.
  const angerechnet = Math.max(Number(verzugszinsen.guthaben_angerechnet), Number(kuendigungsschwelle.guthaben_angerechnet));
  // Ohne offene Forderung erscheint die Zeile nicht. Sie bleibt nur stehen, solange sie aufgeklappt ist, damit
  // sich ein geänderter Stichtag wieder zurückstellen lässt.
  const zinsenZeigen = verzugszinsen.zeilen.length > 0 || !!verzugszinsen.fehler || zinsenOffen;
  return <section aria-label="Zahlungsverzug" className="flex flex-col gap-2">
    <KuendigungsschwelleHinweis schwelle={kuendigungsschwelle} />
    {angerechnet > 0 && <Hinweis art="info" titel="Zahlung nicht zugeordnet">
      {formatEUR(angerechnet)} aus Zahlungen dieses Vertrags sind keiner Forderung zugeordnet, obwohl fällige Forderungen offen sind.
      Ordne die Zahlung unten zu. Für Rückstandswarnung und Verzugszinsen zählt sie schon ab dem Zahlungstag.
    </Hinweis>}
    {zinsenZeigen && <details open={zinsenOffen} onToggle={(e) => setZinsenOffen(e.currentTarget.open)} className="text-sm">
      <summary className="cursor-pointer font-semibold">
        Verzugszinsen ohne Mahnvorgang: {verzugszinsen.fehler ? "nicht berechnet" : <Betrag wert={Number(verzugszinsen.summe)} waehrung />}
      </summary>
      {zinsenOffen && <div className="mt-2 grid gap-2">
        <div className="flex flex-wrap items-end gap-3">
          <Feld label="Stichtag"><Eingabe type="date" value={stichtag} onChange={(e) => setStichtag(e.target.value || heute())} /></Feld>
          <Feld label="Aufschlag (Prozentpunkte)" hinweis="5 bei Wohnraum und Verbrauchern, 9 bei Gewerbe">
            <Eingabe type="number" min={0} max={20} step="0.01" value={aufschlag ?? String(Number(standard_aufschlag))}
              onChange={(e) => setAufschlag(e.target.value || null)} />
          </Feld>
          {aufschlag !== null && <Button groesse="klein" variante="leise" onClick={() => setAufschlag(null)}>Vorschlag</Button>}
        </div>
        {verzugszinsen.fehler ? <Hinweis art="warnung">{verzugszinsen.fehler}</Hinweis>
          : <Tabelle zeilen={verzugszinsen.zeilen} spalten={zinsSpalten} schluessel={(z) => z.forderung_id}
            mindestbreite={640} leer="Keine offenen Forderungen im Verzug ohne Mahnvorgang." />}
        <Hinweiszeilen texte={verzugszinsen.hinweise ?? []} />
      </div>}
    </details>}
    {verzugszinsen.frueher.length > 0 && <details className="text-sm">
      <summary className="cursor-pointer text-muted">Frühere verspätete Zahlungen</summary>
      <div className="mt-2 grid gap-2">
        <p className="m-0">Diese Forderungen sind ausgeglichen. Die Zinsen für die Zeit bis zur Zahlung sind nur nachrichtlich gerechnet.</p>
        <Tabelle zeilen={verzugszinsen.frueher} spalten={fruehereSpalten} schluessel={(z) => z.forderung_id} mindestbreite={560} />
        <Hinweiszeilen texte={verzugszinsen.hinweise_frueher ?? []} />
      </div>
    </details>}
  </section>;
}
