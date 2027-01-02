// Vorschlag zur Anlage V je Erwerb, Einheit, Aktenzeichen oder Objekt und Jahr.
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Auswahl, Betrag, FehlerAnzeige, Feld, Hinweis, Laden, Leer, Panel, SeitenKopf } from "../design";
import { einheitName, erwerbName, useEinheiten, useErwerbe, useImmobilien } from "../api/stammdaten";
import { steuerAnlageVUrl, steuerExportUrl, steuerPaketUrl, useSteueraufstellung, useUntervermietung } from "../api/steuer";
import { useEigentuemer } from "../api/eigentum";
import type { SteuerAuswahl } from "../api/steuer";
import { SeitenReiter } from "../components/SeitenReiter";

type Vordruck = { zeile: string; kz?: string | null; kz_zeile?: string | null; text: string; pruefen?: boolean } | null | undefined;

/** Zeile und Kennzahl im amtlichen Vordruck der Anlage V, z. B. „73 · Kz 52“. */
function vordruckKurz(v: Vordruck): string {
  if (!v) return "";
  return v.kz ? `${v.zeile} · Kz ${v.kz}` : v.zeile;
}

function vordruckTitel(v: Vordruck): string | undefined {
  if (!v) return undefined;
  const summe = v.kz && v.kz_zeile ? ` Die Kennzahl ${v.kz} steht in Zeile ${v.kz_zeile} (Summe).` : "";
  return `Anlage V Zeile ${v.zeile}: ${v.text}.${summe}${v.pruefen ? " Zuordnung bitte mit der Steuerberatung prüfen." : ""}`;
}

function Zeile({ label, wert, stark, einzug, vordruck, mitVordruck }: {
  label: string; wert: number; stark?: boolean; einzug?: boolean; vordruck?: Vordruck | string; mitVordruck?: boolean;
}) {
  const v = typeof vordruck === "string" ? null : vordruck;
  return (
    <div className={`flex items-center justify-between gap-3 border-t border-line-soft px-4 py-1.5 text-sm ${stark ? "bg-raised font-semibold" : ""}`}>
      <span className={`flex-1 ${einzug ? "pl-4 text-muted" : ""}`}>{label}</span>
      {mitVordruck ? (
        <span className={`w-28 shrink-0 font-mono text-xs ${v?.pruefen ? "text-warn" : "text-muted"}`} title={vordruckTitel(v)}>
          {typeof vordruck === "string" ? vordruck : vordruckKurz(v)}{v?.pruefen ? " ?" : ""}
        </span>
      ) : null}
      <Betrag wert={wert} className={stark && wert < 0 ? "text-warn" : ""} />
    </div>
  );
}

const ARTEN = [["erwerb", "Erwerb"], ["einheit", "Einheit"], ["aktenzeichen", "Aktenzeichen"], ["objekt", "Objekt"]] as const;
type Art = (typeof ARTEN)[number][0];
const vergleich = new Intl.Collator("de-DE", { numeric: true });

export default function Steuer() {
  const immobilien = useImmobilien();
  const einheiten = useEinheiten();
  const erwerbe = useErwerbe();
  const eigentuemer = useEigentuemer();
  const aktuell = new Date().getFullYear();
  // Auswahl und Jahr stehen in der Adresse: Zurück, Neuladen und Lesezeichen behalten sie.
  const [suche, setSuche] = useSearchParams();
  const jahr = Number(suche.get("jahr")) || aktuell - 1;
  const [schluessel, setSchluessel] = useState<"flaeche" | "kaufpreis">("flaeche");
  const [eigentuemerId, setEigentuemerId] = useState<number | undefined>(undefined);

  const objektNamen = new Map(immobilien.data?.map((i) => [i.id, i.name]));
  const nachText = (a: { text: string }, b: { text: string }) => vergleich.compare(a.text, b.text);
  const jeZeichen = new Map<string, string[]>();
  for (const e of einheiten.data ?? []) {
    const zeichen = e.grundsteuer_aktenzeichen?.trim();
    if (zeichen) jeZeichen.set(zeichen, [...(jeZeichen.get(zeichen) ?? []), e.bezeichnung || e.typ || `Einheit ${e.id}`]);
  }
  const optionen: Record<Art, { wert: string; text: string }[]> = {
    erwerb: (erwerbe.data ?? []).filter((e) => e.einheit_ids.length)
      .sort((a, b) => a.datum.localeCompare(b.datum) || a.id - b.id).map((e) => ({ wert: String(e.id), text: e.bezeichnung ? erwerbName(e) : `Erwerb vom ${erwerbName(e)}` })),
    einheit: (einheiten.data ?? []).map((e) => ({ wert: String(e.id), text: `${einheitName(e)} · ${objektNamen.get(e.immobilie_id) ?? ""}` })).sort(nachText),
    aktenzeichen: [...jeZeichen].map(([zeichen, namen]) => ({ wert: zeichen, text: `${zeichen} (${namen.join(", ")})` })).sort(nachText),
    objekt: (immobilien.data ?? []).map((i) => ({ wert: String(i.id), text: i.name })),
  };
  const geladen = immobilien.isSuccess && einheiten.isSuccess && erwerbe.isSuccess;
  // Vorgabe ist der Erwerb: Abschreibung und Darlehen hängen daran, und Wohnung mit Stellplatz stehen zusammen.
  const art: Art = ARTEN.find(([a]) => suche.has(a))?.[0] ?? ARTEN.find(([a]) => optionen[a].length)?.[0] ?? "objekt";
  const wert = suche.get(art) ?? optionen[art][0]?.wert;
  const waehlen = (neu: Art, neuerWert: string | undefined, neuesJahr = jahr) => {
    setEigentuemerId(undefined);
    setSuche({ ...(neuerWert === undefined ? {} : { [neu]: neuerWert }), jahr: String(neuesJahr) }, { replace: true });
  };

  const bezug: SteuerAuswahl = !geladen || wert === undefined ? {}
    : art === "aktenzeichen" ? { aktenzeichen: wert }
    : art === "erwerb" ? { erwerb_id: Number(wert) } : art === "einheit" ? { einheit_id: Number(wert) } : { immobilie_id: Number(wert) };
  const auswahl: SteuerAuswahl = art === "objekt" ? bezug : { ...bezug, schluessel };
  const alle = useSteueraufstellung(auswahl, jahr);
  const q = useSteueraufstellung(auswahl, jahr, eigentuemerId);
  const uv = useUntervermietung(jahr);
  const a = q.data;
  const mitVordruck = a?.formularjahr !== null && a?.formularjahr !== undefined;
  const beteiligte = alle.data?.eigentuemer_ids ?? [];
  const bezugsseite = art === "erwerb" ? { pfad: `/erwerbe/${wert}`, text: "Seite des Erwerbs" }
    : art === "einheit" ? { pfad: `/einheiten/${wert}`, text: "Seite der Einheit" }
    : art === "objekt" ? { pfad: `/objekte/${wert}`, text: "Objektseite, Erwerbe" } : null;
  const link = "inline-flex h-10 items-center rounded-lg border border-line px-4 text-sm text-ink no-underline hover:bg-raised";

  return (
    <>
      <SeitenKopf
        titel="Steuer"
        unter="Vorschlag zur Anlage V je Erwerb, Einheit, Aktenzeichen oder Objekt. Bitte mit der Steuerberatung prüfen."
        aktionen={a && !q.isPlaceholderData && !q.isError ? (
          <span className="flex gap-2">
            <a href={steuerExportUrl(auswahl, jahr, "csv", eigentuemerId)} className={link}>CSV</a>
            <a href={steuerExportUrl(auswahl, jahr, "pdf", eigentuemerId)} target="_blank" rel="noreferrer" className={link}>PDF</a>
            {mitVordruck && <a href={steuerAnlageVUrl(auswahl, jahr, eigentuemerId)} target="_blank" rel="noreferrer" className={link} title="Werte in der Reihenfolge des amtlichen Vordrucks mit Zeile und Kennzahl">Werte für die Anlage V</a>}
            {!eigentuemerId && <a href={steuerPaketUrl(auswahl, jahr)} className={link} title="Aufstellung, Einzelposten mit Belegnummern, AfA-Verzeichnis, Belege, Bescheinigungen und zugeordnete Bankumsätze als ZIP">Übergabepaket</a>}
          </span>
        ) : null}
      />
      <SeitenReiter label="Steuer" reiter={[{ pfad: "/steuer", titel: "Steuer" }, { pfad: "/steuer/beteiligte", titel: "Steuer je Beteiligtem" }]} />
      {geladen ? <div className="flex flex-wrap items-end gap-3">
        <Feld label="Aufstellung je">
          <Auswahl value={art} onChange={(e) => { const neu = e.target.value as Art; waehlen(neu, optionen[neu][0]?.wert); }}>
            {ARTEN.filter(([a]) => a === art || optionen[a].length).map(([a, titel]) => <option key={a} value={a}>{titel}</option>)}
          </Auswahl>
        </Feld>
        <Feld label={ARTEN.find(([a]) => a === art)![1]} hinweis={art === "aktenzeichen" ? "laut Grundsteuermessbescheid" : undefined}>
          <Auswahl value={wert ?? ""} onChange={(e) => waehlen(art, e.target.value)}>
            {optionen[art].map((o) => <option key={o.wert} value={o.wert}>{o.text}</option>)}
          </Auswahl>
        </Feld>
        <Feld label="Jahr">
          <Auswahl value={jahr} onChange={(e) => waehlen(art, wert, Number(e.target.value))}>
            {[0, 1, 2, 3, 4, 5].map((d) => <option key={d} value={aktuell - d}>{aktuell - d}</option>)}
          </Auswahl>
        </Feld>
        {a?.schluessel || schluessel === "kaufpreis" ? (
          <Feld label="Gemeinsame Kosten aufteilen nach" hinweis="Vorschlag">
            <Auswahl value={schluessel} onChange={(e) => setSchluessel(e.target.value as "flaeche" | "kaufpreis")}>
              <option value="flaeche">Wohnfläche (m²)</option>
              <option value="kaufpreis">Kaufpreisanteil</option>
            </Auswahl>
          </Feld>
        ) : null}
        {beteiligte.length || eigentuemerId !== undefined ? (
          <Feld label="Eigentümer">
            <Auswahl value={eigentuemerId ?? ""} onChange={(e) => setEigentuemerId(e.target.value ? Number(e.target.value) : undefined)}>
              <option value="">alle Eigentümer</option>
              {beteiligte.map((id) => <option key={id} value={id}>{eigentuemer.data?.find((x) => x.id === id)?.name ?? id}</option>)}
            </Auswahl>
          </Feld>
        ) : null}
      </div> : null}
      {eigentuemerId !== undefined ? (
        <Hinweis art="warnung" titel="Eigentümeranteil: keine steuerliche Einzelzuordnung">
          Die angezeigten und exportierten Jahresbeträge werden nur mit dem zeitgewichteten
          Eigentümeranteil multipliziert. Individuelle Aufwendungen, AfA-Zurechnung und
          Zahlungszeitpunkte bei Eigentümerwechseln sind nicht gesondert berücksichtigt.
          Bitte mit der Steuerberatung prüfen.
        </Hinweis>
      ) : null}
      {immobilien.data?.length === 0 ? (
        <Panel><Leer titel="Noch keine Objekte">Lege zuerst ein Objekt an.</Leer></Panel>
      ) : immobilien.isError || einheiten.isError || erwerbe.isError ? (
        <Panel><FehlerAnzeige fehler={immobilien.error ?? einheiten.error ?? erwerbe.error} erneut={() => { void immobilien.refetch(); void einheiten.refetch(); void erwerbe.refetch(); }} /></Panel>
      ) : q.isPending || q.isPlaceholderData ? <Panel><Laden /></Panel> : q.isError ? <Panel><FehlerAnzeige fehler={q.error} erneut={() => q.refetch()} /></Panel> : a ? (
        <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_380px]">
          <Panel titel={`Anlage V ${a.jahr} · ${a.name}`}>
            <div className="flex flex-col pb-2" aria-label="Aufstellung" role="region">
              {a.aktenzeichen.length ? (
                <p className="m-0 px-4 pb-2 text-[13px] text-muted">
                  Aktenzeichen laut Grundsteuermessbescheid (Anlage V Zeile 6): {a.aktenzeichen.map((z) => a.aktenzeichen.length > 1 ? `${z.aktenzeichen} (${z.einheiten.join(", ")})` : z.aktenzeichen).join("; ")}
                </p>
              ) : null}
              {mitVordruck ? (
                <div className="flex items-center justify-between gap-3 px-4 pb-1 text-xs text-muted">
                  <span className="flex-1" />
                  <span className="w-28 shrink-0" title="Zeile und Kennzahl im amtlichen Vordruck der Anlage V. Vorschlag, bitte von der Steuerberatung gegenprüfen lassen.">
                    Zeile/Kz. {a.formularjahr}
                  </span>
                  <span className="invisible"><Betrag wert={0} /></span>
                </div>
              ) : null}
              <Zeile label="Einnahmen" wert={a.einnahmen_summe} stark mitVordruck={mitVordruck} vordruck="32" />
              {a.einnahmen.map((x) => <Zeile key={x.zeile} label={x.zeile} wert={x.betrag} einzug mitVordruck={mitVordruck} vordruck={x.vordruck} />)}
              <Zeile label="Werbungskosten ohne AfA" wert={a.werbungskosten_summe} stark mitVordruck={mitVordruck} vordruck="" />
              {a.werbungskosten.map((g) => (
                <div key={g.gruppe}>
                  <Zeile label={g.gruppe} wert={g.summe} mitVordruck={mitVordruck} vordruck="" />
                  {g.posten.map((p) => <Zeile key={p.zeile} label={p.zeile} wert={p.betrag} einzug mitVordruck={mitVordruck} vordruck={p.vordruck} />)}
                </div>
              ))}
              <Zeile label="Absetzung für Abnutzung (AfA)" wert={a.afa_summe} stark mitVordruck={mitVordruck} vordruck="" />
              {a.afa.map((z) => (
                <Zeile key={z.erwerb_id} einzug wert={z.betrag} mitVordruck={mitVordruck} vordruck={z.vordruck}
                  label={`${z.bezeichnung}${z.afa_satz !== null && z.afa_satz !== undefined && z.bemessungsgrundlage ? ` · ${String(z.afa_satz).replace(".", ",")} % von ${z.bemessungsgrundlage.toLocaleString("de-DE", { minimumFractionDigits: 2 })} €` : ""}${z.anteil_objekt !== null && z.anteil_objekt !== undefined && z.anteil_objekt < 1 ? ` · Anteil ${Math.round(z.anteil_objekt * 1000) / 10} %` : ""}`} />
              ))}
              <Zeile label="Werbungskosten gesamt" wert={a.werbungskosten_gesamt} stark mitVordruck={mitVordruck} vordruck="83" />
              <Zeile label="Überschuss (+) / Verlust (−)" wert={a.ergebnis} stark mitVordruck={mitVordruck} vordruck="85" />
              {a.nicht_abziehbar.length ? (
                <div className="mt-2 px-4 text-[13px] text-muted">
                  Nicht abgezogen: {a.nicht_abziehbar.map((x) => `${x.zeile} ${x.betrag.toLocaleString("de-DE", { minimumFractionDigits: 2 })} €`).join(", ")}
                </div>
              ) : null}
            </div>
          </Panel>
          <div className="flex flex-col gap-3">
            {a.hinweise.map((h) => <Hinweis key={h} art="warnung">{h}</Hinweis>)}
            {a.afa.flatMap((z) => z.hinweise.map((h) => <Hinweis key={`${z.erwerb_id}-${h}`} art={h.includes("IX R 26/19") || h.includes("§ 6f EStG, für") || h.startsWith("AfA nach Kaufpreisanteil") ? "info" : "warnung"} titel={z.bezeichnung}>{h}</Hinweis>))}
            <Hinweis titel="Grundlage">
              Einnahmen nach Zahlungseingang, Werbungskosten nach Zahlungsausgang, AfA linear aus den Angaben am Erwerb.
              {bezugsseite ? <> <Link to={bezugsseite.pfad} className="text-accent-text underline">{bezugsseite.text}</Link>.</> : null}
              {" "}Keine Steuerberatung.
            </Hinweis>
          </div>
        </div>
      ) : null}
      {uv.data?.anmietungen.length ? <UntervermietungPanel daten={uv.data} /> : null}
    </>
  );
}

// Erscheint nur in Jahren mit Anmietung zur Untervermietung.
function UntervermietungPanel({ daten }: { daten: NonNullable<ReturnType<typeof useUntervermietung>["data"]> }) {
  return (
    <div className="mt-4 grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,22rem)]">
      <Panel titel={`Untervermietung (Anlage V-Sonstige) ${daten.jahr}`}>
        <div className="pb-2" aria-label="Aufstellung Untervermietung">
          {daten.anmietungen.map((a) => (
            <section key={a.anmietung_id} aria-label={`Untervermietung ${a.hauptvermieter}`}>
              <div className="px-4 pt-3 text-[13px] font-semibold">Hauptvermieter: {a.hauptvermieter} · {a.einheiten.join(", ")}</div>
              <Zeile label="Einnahmen" wert={a.einnahmen_summe} stark />
              {a.einnahmen.map((z) => <Zeile key={z.zeile} label={z.zeile} wert={z.betrag} einzug />)}
              <Zeile label="Werbungskosten" wert={a.werbungskosten_summe} stark />
              {a.werbungskosten.map((z) => <Zeile key={z.zeile} label={z.zeile} wert={z.betrag} einzug />)}
              <Zeile label="Ergebnis" wert={a.ergebnis} stark />
            </section>
          ))}
          {daten.anmietungen.length > 1 ? <Zeile label="Summe aller Anmietungen" wert={daten.ergebnis} stark /> : null}
        </div>
      </Panel>
      <div className="flex flex-col gap-3">
        <Hinweis titel="Eintrag">{daten.zeile}</Hinweis>
        {daten.anmietungen.flatMap((a) => a.hinweise.map((h) => <Hinweis key={`${a.anmietung_id}-${h}`} art="warnung" titel={a.hauptvermieter}>{h}</Hinweis>))}
        {daten.hinweise.map((h) => <Hinweis key={h} art="info">{h}</Hinweis>)}
      </div>
    </div>
  );
}
