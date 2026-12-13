import { useId, useState } from "react";
import type { ReactNode } from "react";
import type { Dokument } from "../api/dokumente";
import type { KontoForderung, KontoZahlung } from "../api/mietkonto";
import { BUNDESLAENDER } from "../api/stammdaten";
import type { Schemas } from "../api/client";
import { folgestufeAnlegen, mahnobjektLoeschen, postenSpeichern, stufeSpeichern, useGerichtskosten, useMahndatenAendern, vorgangSpeichern, zahlungSpeichern } from "../api/mahnwesen";
import type { Mahnzahlung, Posten, Stufe, VorgangKurz } from "../api/mahnwesen";
import { Auswahl, BetragEingabe, Button, Dialog, Eingabe, FehlerAnzeige, Feld, Hinweis, formatDatum, formatEUR } from "../design";
import { betragAlsText, heute, parseBetrag, parseProzent } from "../lib/zahlen";
import { MAHNSTATUS, MAHNSTUFEN, POSTENARTEN, ZINSMETHODEN } from "../lib/mahnwesen";

const raster = "grid gap-3 sm:grid-cols-2";
const text = (daten: FormData, feld: string) => String(daten.get(feld) ?? "").trim();
const optional = (daten: FormData, feld: string) => text(daten, feld) || null;
const id = (daten: FormData, feld: string) => Number(text(daten, feld)) || null;

function betrag(daten: FormData, feld: string): number {
  const wert = parseBetrag(text(daten, feld));
  if (wert === null || wert < 0) throw new Error("Bitte einen gültigen, nicht negativen Betrag eingeben.");
  return wert;
}

function eingabebetrag(wert?: string | null) {
  return wert == null ? "" : betragAlsText(Number(wert));
}

export function FormularDialog<T>({ titel, schliessen, speichern, nachSpeichern, children }: {
  titel: string; schliessen: () => void; speichern: (daten: FormData) => Promise<T>; nachSpeichern?: (ergebnis: T) => void; children: ReactNode;
}) {
  const formular = useId();
  const aendern = useMahndatenAendern(speichern, nachSpeichern ?? schliessen);
  return <Dialog offen breit titel={titel} beiSchliessen={schliessen} schliessenGesperrt={aendern.isPending} aktionen={<>
    <Button onClick={schliessen} disabled={aendern.isPending}>Abbrechen</Button>
    <Button type="submit" form={formular} variante="primaer" disabled={aendern.isPending}>Speichern</Button>
  </>}>
    <form id={formular} className={raster} onSubmit={(e) => { e.preventDefault(); if (!aendern.isPending) aendern.mutate(new FormData(e.currentTarget, (e.nativeEvent as SubmitEvent).submitter)); }}>
      {children}
      {aendern.isError && <div className="sm:col-span-2"><FehlerAnzeige fehler={aendern.error} /></div>}
    </form>
  </Dialog>;
}

export function VorgangDialog({ vertragId, vorgang, schliessen }: { vertragId: number; vorgang?: VorgangKurz; schliessen: () => void }) {
  return <FormularDialog titel={vorgang ? "Mahnvorgang bearbeiten" : "Mahnvorgang anlegen"} schliessen={schliessen}
    speichern={(d) => vorgangSpeichern(vertragId, vorgang?.id, {
      bezeichnung: text(d, "bezeichnung"), status: text(d, "status") as Schemas["MahnvorgangEingabe"]["status"],
      zinsmethode: text(d, "zinsmethode") as Schemas["MahnvorgangEingabe"]["zinsmethode"], bemerkung: optional(d, "bemerkung"),
    })}>
    <Feld label="Bezeichnung"><Eingabe name="bezeichnung" required maxLength={250} defaultValue={vorgang?.bezeichnung} /></Feld>
    <Feld label="Status"><Auswahl name="status" defaultValue={vorgang?.status ?? "offen"}>
      {Object.entries(MAHNSTATUS).map(([wert, label]) => <option key={wert} value={wert}>{label}</option>)}
    </Auswahl></Feld>
    <Feld label="Zinsmethode"><Auswahl name="zinsmethode" defaultValue={vorgang?.zinsmethode ?? "30/360 US"}>
      {ZINSMETHODEN.map((methode) => <option key={methode}>{methode}</option>)}
    </Auswahl></Feld>
    <Feld label="Bemerkung"><Eingabe name="bemerkung" maxLength={4000} defaultValue={vorgang?.bemerkung ?? ""} /></Feld>
  </FormularDialog>;
}

export function StufeDialog({ vorgangId, stufe, dokumente, schliessen }: {
  vorgangId: number; stufe?: Stufe; dokumente: Dokument[]; schliessen: () => void;
}) {
  const [art, setArt] = useState<Stufe["art"]>(stufe?.art ?? "mahnung");
  const [datum, setDatum] = useState(stufe?.datum ?? heute());
  const [beantragtAm, setBeantragtAm] = useState(stufe?.beantragt_am ?? "");
  const wertInCent = (stufe?.posten ?? []).filter(p => p.art === "hauptforderung")
    .reduce((summe, p) => summe + Math.round(Number(p.betrag) * 100), 0);
  const gebuehr = useGerichtskosten((wertInCent / 100).toFixed(2), beantragtAm || datum, art === "mahnbescheid");
  return <FormularDialog titel={stufe ? "Stufe bearbeiten" : "Stufe erfassen"} schliessen={schliessen}
    speichern={(d) => stufeSpeichern(vorgangId, stufe?.id, {
      art, datum, zugestellt_am: optional(d, "zugestellt_am"), beantragt_am: beantragtAm || null,
      gericht_bundesland: optional(d, "gericht_bundesland"),
      gericht: optional(d, "gericht"), aktenzeichen: optional(d, "aktenzeichen"),
      zinsen_berechnet_bis: optional(d, "zinsen_berechnet_bis"), dokument_id: id(d, "dokument_id"), bemerkung: optional(d, "bemerkung"),
    }, d.has("gerichtskosten_anlegen"), d.get("abgeglichen") === "ja")}>
    {stufe?.aus_vorstufe && <div className="sm:col-span-2 flex flex-col gap-2">
      <Hinweis>Vorschlag aus der vorigen Stufe – Beträge mit dem Bescheid abgleichen.</Hinweis>
      <label className="flex items-center gap-2"><input type="checkbox" name="abgeglichen" value="ja" />
        Alle Posten entsprechen jetzt dem Bescheid</label>
      <p className="text-muted text-sm">Erst anhaken, wenn Beträge und „Zinsen berechnet bis“ aus dem Bescheid übernommen sind. Danach rechnet Vermetris die Gerichtszinsen nach und berücksichtigt Zahlungen, die der Bescheid übersehen hat.</p>
    </div>}
    <Feld label="Art der Stufe"><Auswahl name="art" value={art} onChange={(e) => setArt(e.target.value as Stufe["art"])}>
      {Object.entries(MAHNSTUFEN).map(([wert, label]) => <option key={wert} value={wert}>{label}</option>)}
    </Auswahl></Feld>
    <Feld label="Erlass- oder Schreibdatum"><Eingabe type="date" name="datum" required value={datum} onChange={(e) => setDatum(e.target.value)} /></Feld>
    <Feld label="Zugestellt am"><Eingabe type="date" name="zugestellt_am" defaultValue={stufe?.zugestellt_am ?? ""} /></Feld>
    <Feld label="Zinsen berechnet bis" hinweis="Letzter Tag, der im Schriftstück bereits eingerechnet ist">
      <Eingabe type="date" name="zinsen_berechnet_bis" defaultValue={stufe?.zinsen_berechnet_bis ?? ""} />
    </Feld>
    {art === "mahnbescheid" && <Feld label="Beantragt am" hinweis="Ohne Angabe gilt das Datum der Stufe">
      <Eingabe type="date" name="beantragt_am" value={beantragtAm} onChange={(e) => setBeantragtAm(e.target.value)} />
    </Feld>}
    <Feld label="Bundesland des Gerichts" hinweis="Ohne Angabe gilt das Bundesland des Objekts">
      <Auswahl name="gericht_bundesland" defaultValue={stufe?.gericht_bundesland ?? ""}>
        <option value="">Bitte auswählen</option>
        {BUNDESLAENDER.map(([kuerzel, name]) => <option key={kuerzel} value={kuerzel}>{name}</option>)}
      </Auswahl>
    </Feld>
    <Feld label="Gericht"><Eingabe name="gericht" maxLength={250} defaultValue={stufe?.gericht ?? ""} /></Feld>
    <Feld label="Aktenzeichen"><Eingabe name="aktenzeichen" maxLength={250} defaultValue={stufe?.aktenzeichen ?? ""} /></Feld>
    <Feld label="Vertragsdokument"><Auswahl name="dokument_id" defaultValue={stufe?.dokument_id ?? ""}>
      <option value="">Kein Dokument</option>
      {stufe?.dokument_id && !dokumente.some(d => d.id === stufe.dokument_id) &&
        <option value={stufe.dokument_id}>Dokument {stufe.dokument_id}</option>}
      {dokumente.map((d) => <option key={d.id} value={d.id}>{d.dateiname}</option>)}
    </Auswahl></Feld>
    <Feld label="Bemerkung"><Eingabe name="bemerkung" maxLength={4000} defaultValue={stufe?.bemerkung ?? ""} /></Feld>
    {art === "mahnbescheid" && <div className="flex flex-wrap items-center gap-2 sm:col-span-2">
      {gebuehr.isError && <FehlerAnzeige fehler={gebuehr.error} />}
      {gebuehr.data != null && <>
        <span>Gerichtskosten (Nr. 1100 KV GKG): {formatEUR(Number(gebuehr.data))}</span>
        {stufe?.posten.some(p => p.kostenart === "gerichtskosten") ? <span className="text-muted">Bereits erfasst</span> :
          <Button type="submit" name="gerichtskosten_anlegen" value="ja" groesse="klein">Als Posten anlegen</Button>}
      </>}
    </div>}
  </FormularDialog>;
}

export function FolgestufeDialog({ stufe, schliessen, pruefen }: {
  stufe: Stufe; schliessen: () => void; pruefen: (stufe: Stufe) => void;
}) {
  const standard = stufe.art === "mahnung" ? "mahnbescheid" : stufe.art === "mahnbescheid" ? "vollstreckungsbescheid" : "";
  return <FormularDialog titel="Folgestufe anlegen" schliessen={schliessen}
    nachSpeichern={pruefen} speichern={d => folgestufeAnlegen(stufe.id, {
      datum: text(d, "datum"), art: text(d, "art") as Stufe["art"],
    })}>
    <Feld label="Art der Folgestufe"><Auswahl name="art" defaultValue={standard} required>
      <option value="">Bitte auswählen</option>
      {Object.entries(MAHNSTUFEN).map(([wert, label]) => <option key={wert} value={wert}>{label}</option>)}
    </Auswahl></Feld>
    <Feld label="Datum der Folgestufe"><Eingabe type="date" name="datum" required defaultValue={heute()} /></Feld>
  </FormularDialog>;
}

const KOSTENARTEN = {
  gerichtskosten: "Gerichtskosten", anwaltskosten: "Anwaltskosten", auslagen: "Auslagen",
  mahnkosten: "Mahnkosten", sonstige: "Sonstige",
} as const;

export function PostenDialog({ stufeId, posten, forderungen, schliessen }: {
  stufeId: number; posten?: Posten; forderungen: KontoForderung[]; schliessen: () => void;
}) {
  const [art, setArt] = useState<Posten["art"]>(posten?.art ?? "hauptforderung");
  const [zinsart, setZinsart] = useState<NonNullable<Posten["zins_art"]>>(posten?.zins_art ?? "keine");
  const hauptforderung = art === "hauptforderung";
  const zinsregel = art !== "zinsen" && zinsart !== "keine";
  return <FormularDialog titel={posten ? "Posten bearbeiten" : "Posten erfassen"} schliessen={schliessen}
    speichern={(d) => {
      const zinswert = zinsregel ? parseProzent(text(d, "zins_wert")) : null;
      if (zinsregel && zinswert === null) throw new Error("Bitte einen gültigen Zinssatz eingeben.");
      return postenSpeichern(stufeId, posten?.id, {
        art, bezeichnung: text(d, "bezeichnung"), betrag: betrag(d, "betrag"),
        kostenart: optional(d, "kostenart") as Posten["kostenart"],
        rang: hauptforderung ? Number(text(d, "rang")) : null,
        zins_art: zinsregel ? zinsart : "keine", zins_wert: zinswert, zinsen_ab: optional(d, "zinsen_ab"),
        berechtigt_betrag: optional(d, "berechtigt_betrag") ? betrag(d, "berechtigt_betrag") : null,
        berechtigt_begruendung: optional(d, "berechtigt_begruendung"),
        forderung_ids: hauptforderung ? d.getAll("forderung").map(Number) : [],
      });
    }}>
    <Feld label="Art des Postens"><Auswahl value={art} onChange={(e) => setArt(e.target.value as Posten["art"])}>
      {Object.entries(POSTENARTEN).map(([wert, label]) => <option key={wert} value={wert}>{label}</option>)}
    </Auswahl></Feld>
    <Feld label="Bezeichnung"><Eingabe name="bezeichnung" required maxLength={250} defaultValue={posten?.bezeichnung} /></Feld>
    <Feld label="Betrag laut Bescheid (EUR)"><BetragEingabe name="betrag" required defaultValue={eingabebetrag(posten?.betrag)} /></Feld>
    {art === "kosten" && <Feld label="Kostenart"><Auswahl name="kostenart" defaultValue={posten?.kostenart ?? ""}>
      <option value="">Keine Kostenart</option>
      {Object.entries(KOSTENARTEN).map(([wert, label]) => <option key={wert} value={wert}>{label}</option>)}
    </Auswahl></Feld>}
    {hauptforderung && <Feld label="Tilgungsrang" hinweis="Kleinere Ränge werden zuerst getilgt">
      <Eingabe name="rang" type="number" min={0} step={1} required defaultValue={posten?.rang ?? 1} />
    </Feld>}
    {art !== "zinsen" && <Feld label="Zinsregel"><Auswahl value={zinsart} onChange={(e) => setZinsart(e.target.value as typeof zinsart)}>
      <option value="keine">Keine</option><option value="basis_plus">Basiszinssatz plus Aufschlag</option><option value="fest">Fester Zinssatz</option>
    </Auswahl></Feld>}
    {zinsregel && <>
      <Feld label={zinsart === "basis_plus" ? "Aufschlag (Prozentpunkte)" : "Fester Zinssatz (%)"}
        hinweis={zinsart === "basis_plus" ? "Vorschlag 5, bei Gewerbe 9" : undefined}>
        <BetragEingabe name="zins_wert" required defaultValue={posten?.zins_wert ?? (zinsart === "basis_plus" ? "5" : "")} key={zinsart} />
      </Feld>
      <Feld label="Zinsen ab"><Eingabe name="zinsen_ab" type="date" required defaultValue={posten?.zinsen_ab ?? ""} /></Feld>
    </>}
    {art !== "zinsen" && <>
      <Feld label="Berechtigter Betrag (EUR)"><BetragEingabe name="berechtigt_betrag" defaultValue={eingabebetrag(posten?.berechtigt_betrag)} /></Feld>
      <Feld label="Begründung der Berichtigung"><Eingabe name="berechtigt_begruendung" maxLength={4000} defaultValue={posten?.berechtigt_begruendung ?? ""} /></Feld>
    </>}
    {hauptforderung && <>
      <fieldset className="m-0 min-w-0 rounded-md border border-line p-2 sm:col-span-2">
        <legend className="text-[12.5px] text-muted">Forderungen aus dem Mietkonto verknüpfen</legend>
        {forderungen.length === 0 && <p className="m-0 text-muted">Keine Forderungen zum Auswählen verfügbar.</p>}
        <div className="grid max-h-40 gap-1 overflow-y-auto sm:grid-cols-2">
            {posten?.forderung_ids?.filter(id => !forderungen.some(f => f.id === id)).map(id => (
              <label key={id} className="flex items-start gap-2">
                <input type="checkbox" name="forderung" value={id} defaultChecked /> Verknüpfte Forderung {id}
              </label>
            ))}
            {forderungen.map((f) => <label key={f.id} className="flex items-start gap-2">
              <input type="checkbox" name="forderung" value={f.id} defaultChecked={posten?.forderung_ids?.includes(f.id)} />
              <span>{formatDatum(f.faellig_am)} · {f.bezeichnung} · {formatEUR(f.betrag)}</span>
            </label>)}
        </div>
      </fieldset>
    </>}
  </FormularDialog>;
}

const TITELARTEN: Stufe["art"][] = ["vollstreckungsbescheid", "urteil", "vergleich", "sonstiger_titel"];

/** Wie im Backend: jüngster Titel, sonst jüngste Stufe. */
function massgeblicheStufe(stufen: Stufe[]): Stufe | undefined {
  const rang = (s: Stufe) => [TITELARTEN.includes(s.art) ? 1 : 0, s.datum, s.id] as const;
  const sortiert = [...stufen].sort((a, b) => {
    const [x, y] = [rang(a), rang(b)];
    return x[0] - y[0] || x[1].localeCompare(y[1]) || x[2] - y[2];
  });
  return sortiert[sortiert.length - 1];
}

export function ZahlungDialog({ vorgangId, zahlung, stufen, mietzahlungen, schliessen }: {
  vorgangId: number; zahlung?: Mahnzahlung; stufen: Stufe[]; mietzahlungen: KontoZahlung[]; schliessen: () => void;
}) {
  const [anrechnung, setAnrechnung] = useState(zahlung?.anrechnung ?? "gesetzlich");
  const [datum, setDatum] = useState(zahlung?.datum ?? heute());
  const [betragText, setBetragText] = useState(eingabebetrag(zahlung?.betrag));
  // Neue Zahlungen vor dem Titel sind meist solche, die der Titel übersehen hat.
  const [beruecksichtigt, setBeruecksichtigt] = useState(zahlung?.im_titel_beruecksichtigt ?? false);
  const titel = massgeblicheStufe(stufen);
  const vorTitel = titel !== undefined && datum < titel.datum;
  return <FormularDialog titel={zahlung ? "Zahlung bearbeiten" : "Zahlung erfassen"} schliessen={schliessen}
    speichern={(d) => zahlungSpeichern(vorgangId, zahlung?.id, {
      datum, betrag: betrag(d, "betrag"), anrechnung, posten_id: id(d, "posten_id"), zahlung_id: id(d, "zahlung_id"),
      im_titel_beruecksichtigt: vorTitel ? beruecksichtigt : true, bemerkung: optional(d, "bemerkung"),
    })}>
    <Feld label="Zahlungsquelle"><Auswahl name="zahlung_id" defaultValue={zahlung?.zahlung_id ?? ""} onChange={(e) => {
      const quelle = mietzahlungen.find((z) => z.id === Number(e.target.value));
      if (quelle) {
        setDatum(quelle.datum);
        setBetragText(betragAlsText(quelle.betrag));
      }
    }}>
      <option value="">Freie Eingabe</option>
      {zahlung?.zahlung_id && !mietzahlungen.some(z => z.id === zahlung.zahlung_id) &&
        <option value={zahlung.zahlung_id}>Mietkonto-Zahlung {zahlung.zahlung_id}</option>}
      {mietzahlungen.map((z) => <option key={z.id} value={z.id}>
        {formatDatum(z.datum)} · {formatEUR(z.betrag)}{z.kommentar ? ` · ${z.kommentar}` : ""}
      </option>)}
    </Auswahl></Feld>
    <Feld label="Zahlungsdatum"><Eingabe type="date" required value={datum} onChange={(e) => setDatum(e.target.value)} /></Feld>
    <Feld label="Zahlungsbetrag (EUR)"><BetragEingabe name="betrag" required value={betragText} onChange={(e) => setBetragText(e.target.value)} /></Feld>
    <Feld label="Anrechnung"><Auswahl value={anrechnung} onChange={(e) => setAnrechnung(e.target.value as typeof anrechnung)}>
      <option value="gesetzlich">Gesetzlich</option><option value="posten">Auf einen bestimmten Posten</option>
    </Auswahl></Feld>
    {anrechnung === "posten" && <Feld label="Posten"><Auswahl name="posten_id" required defaultValue={zahlung?.posten_id ?? ""}>
      <option value="">Bitte auswählen</option>
      {stufen.filter((s) => s.posten.length > 0).map((s) => <optgroup key={s.id} label={`${MAHNSTUFEN[s.art]} · ${formatDatum(s.datum)}`}>
        {s.posten.map((p) => <option key={p.id} value={p.id}>{p.bezeichnung}</option>)}
      </optgroup>)}
    </Auswahl></Feld>}
    <Feld label="Bemerkung"><Eingabe name="bemerkung" maxLength={4000} defaultValue={zahlung?.bemerkung ?? ""} /></Feld>
    {vorTitel && titel && <div className="sm:col-span-2 flex flex-col gap-1">
      <label className="flex items-center gap-2">
        <input type="checkbox" checked={beruecksichtigt} onChange={(e) => setBeruecksichtigt(e.target.checked)} />
        Bereits in „{MAHNSTUFEN[titel.art]}“ vom {formatDatum(titel.datum)} abgezogen
      </label>
      <p className="text-muted text-sm">
        Die Zahlung liegt vor dieser Stufe. Nicht angehakt: Der Bescheid hat sie übersehen, und
        Vermetris zieht sie im berichtigten Stand ab. Angehakt: Sie steckt schon in den Beträgen des Bescheids.
      </p>
    </div>}
  </FormularDialog>;
}

export type Loeschziel = { art: "vorgang" | "stufe" | "posten" | "zahlung"; id: number; bezeichnung: string };
export function MahndatenLoeschen({ ziel, schliessen, fertig }: { ziel: Loeschziel; schliessen: () => void; fertig: () => void }) {
  const loeschen = useMahndatenAendern(() => mahnobjektLoeschen(ziel.art, ziel.id), fertig);
  return <Dialog offen titel="Erfassung löschen?" beiSchliessen={schliessen} schliessenGesperrt={loeschen.isPending} aktionen={<>
    <Button onClick={schliessen} disabled={loeschen.isPending}>Abbrechen</Button>
    <Button variante="gefahr" onClick={() => loeschen.mutate(undefined)} disabled={loeschen.isPending}>Löschen</Button>
  </>}>
    <p>{ziel.bezeichnung} wird aus der Mahnakte entfernt.</p>
    {ziel.art === "vorgang" && <p>Alle erfassten Stufen, Posten, Zahlungen und Vollstreckungsmaßnahmen des Vorgangs werden ebenfalls entfernt.</p>}
    {ziel.art === "stufe" && <p>Alle Posten dieser Stufe werden ebenfalls entfernt.</p>}
    {loeschen.isError && <FehlerAnzeige fehler={loeschen.error} />}
  </Dialog>;
}
