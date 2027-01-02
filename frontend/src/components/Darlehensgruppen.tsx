import { useState } from "react";
import { Link } from "react-router-dom";
import {
  Auswahl, Betrag, BetragEingabe, Button, Datum, Dialog, Eingabe, FehlerAnzeige,
  Feld, Hinweis, Laden, Leer, Panel, Tabelle,
} from "../design";
import type { Spalte } from "../design";
import { useDarlehen } from "../api/finanzierung";
import {
  useDarlehensgruppeAendern, useDarlehensgruppeAufloesen, useDarlehensgruppeZusammenfassen,
  useDarlehensgruppen, useDarlehensgruppenvorschlaege, useGruppenabloesungBuchen,
  useGruppenabloesungVorschau, useGruppendarlehenAnlegen, useGruppenrateAnlegen,
  useGruppenrateVorschau, useGruppensondertilgungAnlegen,
} from "../api/darlehensgruppen";
import type {
  Darlehensgruppe, Darlehensgruppenvorschlag, Gruppenabloesung, Gruppenaufteilung,
} from "../api/darlehensgruppen";
import type { Schemas } from "../api/client";
import { dateiUrl } from "../api/dokumente";
import { useImmobilien } from "../api/stammdaten";
import type { Immobilie } from "../api/stammdaten";
import { Konditionen } from "./DarlehenKonditionen";
import GruppenBelegAuswahl from "./GruppenBelegAuswahl";
import type { GruppenBelegZiel } from "./GruppenBelegAuswahl";
import { body as darlehenBody, startWerte } from "../lib/darlehen";
import type { Werte } from "../lib/darlehen";
import { betragAlsText, heute, parseBetrag } from "../lib/zahlen";

function prozent(wert: number) {
  return `${wert.toLocaleString("de-DE", { maximumFractionDigits: 2 })} %`;
}

function grundlageText(grundlage: string) {
  if (grundlage === "plan") return "Aufteilung nach den Planraten";
  if (grundlage === "quote") return "Aufteilung nach der Mittelverwendung";
  return "Aufteilung nach Restschuld";
}

function objektName(objekte: Immobilie[] | undefined, id: number) {
  return objekte?.find((o) => o.id === id)?.name ?? `Objekt ${id}`;
}

function GruppenHinweis({ text }: { text: string }) {
  const abweichend = text.toLocaleLowerCase("de-DE").includes("abweichend");
  const unbelegt = text.toLocaleLowerCase("de-DE").includes("unbelegt") || text.includes("kein Beleg");
  return <Hinweis art={abweichend ? "warnung" : "info"} titel={abweichend ? "Abweichend" : unbelegt ? "Unbelegt" : "Hinweis zur Gruppe"}>{text}</Hinweis>;
}

function AufteilungTabelle({ gruppe, aufteilung }: { gruppe: Darlehensgruppe; aufteilung: Gruppenaufteilung }) {
  const summe = aufteilung.teile.reduce((s, t) => s + t.betrag, 0);
  return (
    <div className="flex flex-col gap-2">
      <span className="text-[12.5px] text-muted">{grundlageText(aufteilung.grundlage)}</span>
      <table className="w-full text-[13px]" aria-label={`Aufteilung auf Teildarlehen der Gruppe ${gruppe.bezeichnung}`}>
        <thead>
          <tr className="text-left text-muted">
            <th className="font-medium">Objekt</th>
            <th className="font-medium">Mittelverwendung</th>
            <th className="text-right font-medium">Quote</th>
            <th className="text-right font-medium">Anteil</th>
          </tr>
        </thead>
        <tbody>
          {aufteilung.teile.map((teil) => {
            const darlehen = gruppe.teildarlehen.find((t) => t.darlehen_id === teil.darlehen_id);
            return (
              <tr key={teil.darlehen_id} className="border-t border-line-soft">
                <td>{darlehen?.objekt ?? `Darlehen ${teil.darlehen_id}`}</td>
                <td><Betrag wert={darlehen?.mittelverwendung} waehrung /></td>
                <td className="text-right">{darlehen ? prozent(darlehen.quote_prozent) : "–"}</td>
                <td className="text-right"><Betrag wert={teil.betrag} waehrung /></td>
              </tr>
            );
          })}
        </tbody>
        <tfoot>
          <tr className="border-t border-line font-medium">
            <td colSpan={3}>Summe</td>
            <td className="text-right"><Betrag wert={summe} waehrung /></td>
          </tr>
        </tfoot>
      </table>
      {aufteilung.hinweise.map((hinweis) => <Hinweis key={hinweis} art="warnung">{hinweis}</Hinweis>)}
    </div>
  );
}

export function GruppenrateVorschau({ gruppe, datum, betrag, ratenmonat }: { gruppe: Darlehensgruppe; datum: string; betrag: number | null; ratenmonat?: string | null }) {
  const vorschau = useGruppenrateVorschau(gruppe.id, datum, betrag, ratenmonat);
  if (!datum || betrag === null || betrag <= 0) return null;
  return (
    <section aria-label={`Ratevorschau für ${gruppe.bezeichnung}`} className="flex flex-col gap-2 rounded-lg border border-line p-3">
      <h3 className="m-0 text-[13px] font-semibold">Vorschau der Aufteilung</h3>
      {vorschau.isPending ? <Laden text="Aufteilung wird berechnet …" /> : null}
      {vorschau.isError ? <Hinweis art="fehler">{vorschau.error.message}</Hinweis> : null}
      {vorschau.data ? <AufteilungTabelle gruppe={gruppe} aufteilung={vorschau.data} /> : null}
    </section>
  );
}

type DialogStand =
  | { art: "zusammenfassen"; vorschlag?: Darlehensgruppenvorschlag }
  | { art: "neu" }
  | { art: "mittel" | "rate" | "sonder" | "abloesung" | "aufloesen"; gruppe: Darlehensgruppe };

const teildarlehenSpalten: Spalte<Darlehensgruppe["teildarlehen"][number]>[] = [
  {
    kopf: "Objekt", breite: "minmax(150px, 1.5fr)",
    zelle: (t) => <Link to={`/objekte/${t.immobilie_id}`} className="font-semibold text-ink no-underline hover:underline">{t.objekt ?? `Objekt ${t.immobilie_id}`}</Link>,
  },
  { kopf: "Teildarlehen", breite: "minmax(100px, 0.8fr)", zelle: (t) => <span>Darlehen {t.darlehen_id}</span> },
  { kopf: "Mittelverwendung", breite: "minmax(130px, 1fr)", rechts: true, zelle: (t) => <Betrag wert={t.mittelverwendung} waehrung /> },
  { kopf: "Anteil", breite: "minmax(80px, 0.6fr)", rechts: true, zelle: (t) => prozent(t.quote_prozent) },
  { kopf: "Restschuld", breite: "minmax(120px, 1fr)", rechts: true, zelle: (t) => <Betrag wert={t.restschuld_aktuell} waehrung /> },
  { kopf: "Rate", breite: "minmax(100px, 0.8fr)", rechts: true, zelle: (t) => <Betrag wert={t.rate_aktuell} waehrung /> },
];

export function DarlehensgruppenBereich() {
  const gruppen = useDarlehensgruppen();
  const vorschlaege = useDarlehensgruppenvorschlaege();
  const darlehen = useDarlehen();
  const immobilien = useImmobilien();
  const [dialog, setDialog] = useState<DialogStand | null>(null);
  const schliessen = () => setDialog(null);

  return (
    <Panel
      titel="Darlehensgruppen"
      aktionen={<div className="flex flex-wrap gap-2">
        <Button groesse="klein" onClick={() => setDialog({ art: "zusammenfassen" })}>Aus Bestand zusammenfassen</Button>
        <Button groesse="klein" variante="primaer" onClick={() => setDialog({ art: "neu" })}>Neues Gruppendarlehen</Button>
      </div>}
    >
      <div className="flex flex-col gap-4 px-4 pb-4">
        <p className="m-0 max-w-3xl text-[13px] text-muted">
          Ein Bankdarlehen für mehrere Objekte bleibt je Objekt ein eigenes Teildarlehen. Die Gruppe verteilt Raten,
          Sondertilgungen und Ablösungen nach der Mittelverwendung; Vermetris rechnet die Prozente daraus.
        </p>
        {gruppen.isPending ? <Laden /> : null}
        {gruppen.isError ? <FehlerAnzeige fehler={gruppen.error} erneut={() => gruppen.refetch()} /> : null}
        {gruppen.data?.length === 0 ? (
          <Leer titel="Noch keine Darlehensgruppen" aktion={<Button variante="primaer" onClick={() => setDialog({ art: "zusammenfassen" })}>Vorhandene Darlehen zusammenfassen</Button>}>
            Fassen Sie vorhandene Teildarlehen zusammen oder legen Sie ein neues Gruppendarlehen mit Verwendungen je Objekt an.
          </Leer>
        ) : null}
        {gruppen.data?.map((gruppe) => (
          <section key={gruppe.id} id={`darlehensgruppe-${gruppe.id}`} aria-label={`Darlehensgruppe ${gruppe.bezeichnung}`} className="flex scroll-mt-4 flex-col gap-3 rounded-lg border border-line p-3">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="flex min-w-0 flex-col gap-0.5">
                <h3 className="m-0 text-[15px] font-semibold">{gruppe.bezeichnung}</h3>
                <span className="text-[13px] text-muted">{gruppe.kreditgeber}</span>
              </div>
              <div className="flex flex-wrap gap-1.5">
                <Button groesse="klein" onClick={() => setDialog({ art: "mittel", gruppe })}>Mittelverwendung ändern</Button>
                <Button groesse="klein" onClick={() => setDialog({ art: "rate", gruppe })}>Rate erfassen</Button>
                <Button groesse="klein" onClick={() => setDialog({ art: "sonder", gruppe })}>Sondertilgung</Button>
                <Button groesse="klein" onClick={() => setDialog({ art: "abloesung", gruppe })}>Ablösung</Button>
                <Button groesse="klein" variante="gefahr" onClick={() => setDialog({ art: "aufloesen", gruppe })}>Auflösen</Button>
              </div>
            </div>
            <div className="grid grid-cols-[repeat(auto-fit,minmax(150px,1fr))] gap-3 text-sm" role="group" aria-label={`Kennzahlen der Gruppe ${gruppe.bezeichnung}`}>
              <span className="flex flex-col"><span className="text-[12.5px] text-muted">Summe Restschuld</span><Betrag wert={gruppe.restschuld_aktuell} waehrung /></span>
              <span className="flex flex-col"><span className="text-[12.5px] text-muted">Summe Rate</span><Betrag wert={gruppe.rate_aktuell} waehrung /></span>
              <span className="flex flex-col"><span className="text-[12.5px] text-muted">Mittelverwendung gesamt</span><Betrag wert={gruppe.mittelverwendung_summe} waehrung /></span>
              <span className="flex flex-col"><span className="text-[12.5px] text-muted">Ursprungsbetrag gesamt</span><Betrag wert={gruppe.ursprungsbetrag_summe} waehrung /></span>
            </div>
            <Tabelle spalten={teildarlehenSpalten} zeilen={gruppe.teildarlehen} schluessel={(t) => t.darlehen_id} mindestbreite={850} />
            {gruppe.notiz ? <p className="m-0 text-[13px] text-muted">{gruppe.notiz}</p> : null}
            {gruppe.dokument_id ? <a href={dateiUrl(gruppe.dokument_id)} target="_blank" rel="noreferrer" className="self-start text-[13px] font-semibold text-accent-text underline">Beleg der Aufteilung öffnen (Dokument {gruppe.dokument_id})</a> : null}
            {gruppe.hinweise.map((hinweis) => <GruppenHinweis key={hinweis} text={hinweis} />)}
          </section>
        ))}
        {vorschlaege.isError ? <Hinweis art="warnung">{vorschlaege.error.message}</Hinweis> : null}
        {vorschlaege.data?.length ? (
          <section aria-label="Vorschläge für den Bestandsumzug" className="flex flex-col gap-2 rounded-lg border border-line bg-raised p-3">
            <h3 className="m-0 text-[13px] font-semibold">Vorschläge für den Bestandsumzug</h3>
            {vorschlaege.data.map((vorschlag) => (
              <div key={vorschlag.darlehen_ids.join("-")} className="flex flex-wrap items-center justify-between gap-2 border-t border-line-soft pt-2 first:border-t-0 first:pt-0">
                <div className="flex min-w-0 flex-col text-[13px]">
                  <span className="font-medium">{vorschlag.kreditgeber} · Beginn <Datum iso={vorschlag.laufzeit_beginn} />{vorschlag.zinssatz != null ? ` · ${vorschlag.zinssatz} %` : ""}</span>
                  <span className="text-muted">{vorschlag.grund}</span>
                  <span className="text-muted">{vorschlag.darlehen_ids.map((id) => {
                    const d = darlehen.data?.find((x) => x.id === id);
                    return d ? `${objektName(immobilien.data, d.immobilie_id)} (Darlehen ${id})` : `Darlehen ${id}`;
                  }).join(" · ")}</span>
                </div>
                <Button groesse="klein" onClick={() => setDialog({ art: "zusammenfassen", vorschlag })}>Vorschlag übernehmen</Button>
              </div>
            ))}
          </section>
        ) : null}
      </div>
      {dialog?.art === "zusammenfassen" ? <ZusammenfassenDialog vorschlag={dialog.vorschlag} schliessen={schliessen} /> : null}
      {dialog?.art === "neu" ? <NeuesGruppendarlehenDialog schliessen={schliessen} /> : null}
      {dialog?.art === "mittel" ? <MittelverwendungDialog gruppe={dialog.gruppe} schliessen={schliessen} /> : null}
      {dialog?.art === "rate" ? <RateDialog gruppe={dialog.gruppe} schliessen={schliessen} /> : null}
      {dialog?.art === "sonder" ? <SondertilgungDialog gruppe={dialog.gruppe} schliessen={schliessen} /> : null}
      {dialog?.art === "abloesung" ? <AbloesungDialog gruppe={dialog.gruppe} schliessen={schliessen} /> : null}
      {dialog?.art === "aufloesen" ? <AufloesenDialog gruppe={dialog.gruppe} schliessen={schliessen} /> : null}
    </Panel>
  );
}

function ZusammenfassenDialog({ vorschlag, schliessen }: { vorschlag?: Darlehensgruppenvorschlag; schliessen: () => void }) {
  const darlehen = useDarlehen();
  const gruppen = useDarlehensgruppen();
  const immobilien = useImmobilien();
  const zusammenfassen = useDarlehensgruppeZusammenfassen();
  const [ausgewaehlt, setAusgewaehlt] = useState<number[]>(() => vorschlag?.darlehen_ids ?? []);
  const [werte, setWerte] = useState<Record<number, string>>({});
  const [bezeichnung, setBezeichnung] = useState(vorschlag ? `Gruppe ${vorschlag.kreditgeber}` : "");
  const [kreditgeber, setKreditgeber] = useState(vorschlag?.kreditgeber ?? "");
  const [notiz, setNotiz] = useState("");
  const [dokument, setDokument] = useState<number | null>(null);
  const verfuegbar = (darlehen.data ?? []).filter((d) => !d.abgeloest_am && !(gruppen.data ?? []).some((g) => g.teildarlehen.some((t) => t.darlehen_id === d.id)));
  const gewaehlt = verfuegbar.filter((d) => ausgewaehlt.includes(d.id));
  const belegZiele: GruppenBelegZiel[] = [];
  for (const d of gewaehlt) {
    for (const ziel of [
      { typ: "darlehen" as const, id: d.id, label: `Darlehen ${d.id} · ${objektName(immobilien.data, d.immobilie_id)}` },
      { typ: "immobilie" as const, id: d.immobilie_id, label: `Objekt ${objektName(immobilien.data, d.immobilie_id)}` },
    ]) {
      if (!belegZiele.some((z) => z.typ === ziel.typ && z.id === ziel.id)) belegZiele.push(ziel);
    }
  }
  const gueltig = bezeichnung.trim().length > 0 && ausgewaehlt.length >= 2 && gewaehlt.length === ausgewaehlt.length
    && gewaehlt.every((d) => !werte[d.id]?.trim() || (parseBetrag(werte[d.id]) ?? 0) > 0);
  const umschalten = (id: number) => {
    setAusgewaehlt((alt) => alt.includes(id) ? alt.filter((x) => x !== id) : [...alt, id]);
    setDokument(null);
  };
  const speichern = () => {
    if (!gueltig) return;
    zusammenfassen.mutate({
      bezeichnung: bezeichnung.trim(), kreditgeber: kreditgeber.trim() || null, notiz: notiz.trim() || null, dokument_id: dokument,
      mitglieder: ausgewaehlt.map((id) => ({ darlehen_id: id, mittelverwendung: werte[id]?.trim() ? parseBetrag(werte[id]) : null })),
    }, { onSuccess: schliessen });
  };

  return (
    <Dialog offen titel="Darlehensgruppe zusammenfassen" beiSchliessen={schliessen} breit>
      <form aria-label="Darlehensgruppe zusammenfassen" className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); speichern(); }}>
        {vorschlag ? <Hinweis art="info">{vorschlag.grund}</Hinweis> : null}
        <div className="grid grid-cols-[repeat(auto-fit,minmax(180px,1fr))] gap-3">
          <Feld label="Bezeichnung"><Eingabe value={bezeichnung} onChange={(e) => setBezeichnung(e.target.value)} required /></Feld>
          <Feld label="Kreditgeber" hinweis="optional; ohne Angabe gilt der erste Kreditgeber"><Eingabe value={kreditgeber} onChange={(e) => setKreditgeber(e.target.value)} /></Feld>
        </div>
        <fieldset className="m-0 flex flex-col gap-2 rounded-lg border border-line p-3">
          <legend className="px-1 text-[12.5px] text-muted">Teildarlehen auswählen (mindestens zwei)</legend>
          {darlehen.isPending ? <Laden /> : null}
          {darlehen.isError ? <Hinweis art="fehler">{darlehen.error.message}</Hinweis> : null}
          {verfuegbar.map((d) => (
            <div key={d.id} className="flex flex-col gap-2 border-t border-line-soft pt-2 first:border-t-0 first:pt-0">
              <label className="flex items-start gap-2 text-[13px]">
                <input type="checkbox" checked={ausgewaehlt.includes(d.id)} onChange={() => umschalten(d.id)} />
                <span><span className="font-medium">{objektName(immobilien.data, d.immobilie_id)}</span> · {d.kreditgeber} · Darlehen {d.id} · <Betrag wert={d.ursprungsbetrag} waehrung /></span>
              </label>
              {ausgewaehlt.includes(d.id) ? (
                <Feld label={`Mittelverwendung für Darlehen ${d.id} (€)`} hinweis={`leer = Ursprungsbetrag ${betragAlsText(d.ursprungsbetrag)} €`}>
                  <BetragEingabe value={werte[d.id] ?? ""} onChange={(e) => setWerte({ ...werte, [d.id]: e.target.value })} />
                </Feld>
              ) : null}
            </div>
          ))}
          {!darlehen.isPending && !verfuegbar.length ? <span className="text-muted">Keine verfügbaren Darlehen außerhalb einer Gruppe.</span> : null}
        </fieldset>
        <GruppenBelegAuswahl ziele={belegZiele} wert={dokument} setzen={setDokument} />
        <Feld label="Notiz" hinweis="optional"><Eingabe value={notiz} onChange={(e) => setNotiz(e.target.value)} /></Feld>
        {zusammenfassen.isError ? <Hinweis art="fehler">{zusammenfassen.error.message}</Hinweis> : null}
        <div className="flex justify-end gap-2">
          <Button variante="leise" onClick={schliessen}>Abbrechen</Button>
          <Button type="submit" variante="primaer" disabled={!gueltig || zusammenfassen.isPending}>Gruppe zusammenfassen</Button>
        </div>
      </form>
    </Dialog>
  );
}

type VerwendungEntwurf = { schluessel: number; immobilie_id: string; mittelverwendung: string };

function NeuesGruppendarlehenDialog({ schliessen }: { schliessen: () => void }) {
  const anlegen = useGruppendarlehenAnlegen();
  const immobilien = useImmobilien();
  const [w, setW] = useState<Werte>(() => startWerte());
  const [bezeichnung, setBezeichnung] = useState("");
  const [notiz, setNotiz] = useState("");
  const [dokument, setDokument] = useState<number | null>(null);
  const [verwendungen, setVerwendungen] = useState<VerwendungEntwurf[]>([
    { schluessel: 1, immobilie_id: "", mittelverwendung: "" },
    { schluessel: 2, immobilie_id: "", mittelverwendung: "" },
  ]);
  const ursprungsbetrag = parseBetrag(w.ursprungsbetrag);
  const summe = verwendungen.reduce((s, v) => s + (parseBetrag(v.mittelverwendung) ?? 0), 0);
  const ids = verwendungen.map((v) => v.immobilie_id).filter(Boolean);
  const belegZiele: GruppenBelegZiel[] = verwendungen.filter((v) => v.immobilie_id).map((v) => ({
    typ: "immobilie" as const, id: Number(v.immobilie_id), label: `Objekt ${objektName(immobilien.data, Number(v.immobilie_id))}`,
  }));
  const gueltig = bezeichnung.trim().length > 0 && w.kreditgeber.trim().length > 0 && (ursprungsbetrag ?? 0) > 0
    && verwendungen.length >= 2 && new Set(ids).size === ids.length
    && verwendungen.every((v) => v.immobilie_id && (parseBetrag(v.mittelverwendung) ?? 0) > 0);
  const setzen = (schluessel: number, teil: Partial<VerwendungEntwurf>) => {
    setVerwendungen((alt) => alt.map((v) => v.schluessel === schluessel ? { ...v, ...teil } : v));
    if (teil.immobilie_id !== undefined) setDokument(null);
  };
  const speichern = () => {
    if (!gueltig) return;
    const basis = darlehenBody(w);
    const payload: Schemas["GruppendarlehenCreate"] = {
      bezeichnung: bezeichnung.trim(), notiz: notiz.trim() || null, dokument_id: dokument,
      kreditgeber: basis.kreditgeber, kreditgeber_art: basis.kreditgeber_art,
      ursprungsbetrag: basis.ursprungsbetrag, restschuld: basis.restschuld, zinssatz: basis.zinssatz,
      laufzeit_beginn: basis.laufzeit_beginn, laufzeitende: basis.laufzeitende, end_zinsbindung: basis.end_zinsbindung,
      tilgungsmodalitaet: basis.tilgungsmodalitaet, art: basis.art, rate: basis.rate,
      anfaengliche_tilgung: basis.anfaengliche_tilgung, tilgungsfreie_monate: basis.tilgungsfreie_monate,
      zinsmethode: basis.zinsmethode, zinsbelastung: basis.zinsbelastung, erste_rate_am: basis.erste_rate_am,
      ratentag: basis.ratentag, grundschuld: basis.grundschuld,
      verwendungen: verwendungen.map((v) => ({ immobilie_id: Number(v.immobilie_id), mittelverwendung: parseBetrag(v.mittelverwendung) ?? 0 })),
    };
    anlegen.mutate(payload, { onSuccess: schliessen });
  };

  return (
    <Dialog offen titel="Neues Gruppendarlehen" beiSchliessen={schliessen} sehrBreit>
      <form aria-label="Neues Gruppendarlehen" className="flex flex-col gap-4" onSubmit={(e) => { e.preventDefault(); speichern(); }}>
        <Feld label="Bezeichnung der Gruppe"><Eingabe value={bezeichnung} onChange={(e) => setBezeichnung(e.target.value)} required /></Feld>
        <Konditionen w={w} setW={setW} objektWaehlbar={false} ohneErwerb ohneEinheitswahl />
        <Feld label="Notiz zur Darlehensgruppe" hinweis="optional"><Eingabe value={notiz} onChange={(e) => setNotiz(e.target.value)} /></Feld>
        <fieldset className="m-0 flex flex-col gap-3 rounded-lg border border-line p-3">
          <legend className="px-1 text-[12.5px] text-muted">Mittelverwendung je Objekt</legend>
          {verwendungen.map((v, index) => (
            <div key={v.schluessel} className="grid grid-cols-[repeat(auto-fit,minmax(180px,1fr))] items-end gap-2 border-t border-line-soft pt-3 first:border-t-0 first:pt-0">
              <Feld label={`Objekt ${index + 1}`}>
                <Auswahl value={v.immobilie_id} onChange={(e) => setzen(v.schluessel, { immobilie_id: e.target.value })} required>
                  <option value="">Bitte wählen</option>
                  {immobilien.data?.map((o) => <option key={o.id} value={o.id} disabled={verwendungen.some((x) => x.schluessel !== v.schluessel && x.immobilie_id === String(o.id))}>{o.name}</option>)}
                </Auswahl>
              </Feld>
              <Feld label={`Mittelverwendung ${index + 1} (€)`}><BetragEingabe value={v.mittelverwendung} onChange={(e) => setzen(v.schluessel, { mittelverwendung: e.target.value })} required /></Feld>
              {verwendungen.length > 2 ? <Button groesse="klein" variante="leise" onClick={() => setVerwendungen((alt) => alt.filter((x) => x.schluessel !== v.schluessel))}>Verwendung entfernen</Button> : null}
            </div>
          ))}
          <Button className="self-start" groesse="klein" onClick={() => setVerwendungen((alt) => [...alt, { schluessel: Math.max(...alt.map((v) => v.schluessel)) + 1, immobilie_id: "", mittelverwendung: "" }])}>Weiteres Objekt hinzufügen</Button>
          <span className="text-[13px] text-muted">Summe der Mittelverwendungen: <Betrag wert={summe} waehrung /></span>
          {ursprungsbetrag !== null && Math.abs(ursprungsbetrag - summe) > 0.005 ? <Hinweis art="warnung">Die Summe der Mittelverwendungen weicht vom Darlehensbetrag ab. Bitte prüfen Sie die Aufteilung.</Hinweis> : null}
        </fieldset>
        <GruppenBelegAuswahl ziele={belegZiele} wert={dokument} setzen={setDokument} />
        {anlegen.isError ? <Hinweis art="fehler">{anlegen.error.message}</Hinweis> : null}
        <div className="flex justify-end gap-2">
          <Button variante="leise" onClick={schliessen}>Abbrechen</Button>
          <Button type="submit" variante="primaer" disabled={!gueltig || anlegen.isPending}>Gruppendarlehen anlegen</Button>
        </div>
      </form>
    </Dialog>
  );
}

function MittelverwendungDialog({ gruppe, schliessen }: { gruppe: Darlehensgruppe; schliessen: () => void }) {
  const aendern = useDarlehensgruppeAendern();
  const [werte, setWerte] = useState<Record<number, string>>(() => Object.fromEntries(gruppe.teildarlehen.map((t) => [t.darlehen_id, betragAlsText(t.mittelverwendung)])));
  const [dokument, setDokument] = useState<number | null>(gruppe.dokument_id ?? null);
  const belegZiele: GruppenBelegZiel[] = [];
  for (const t of gruppe.teildarlehen) {
    for (const ziel of [
      { typ: "darlehen" as const, id: t.darlehen_id, label: `Darlehen ${t.darlehen_id} · ${t.objekt ?? `Objekt ${t.immobilie_id}`}` },
      { typ: "immobilie" as const, id: t.immobilie_id, label: `Objekt ${t.objekt ?? t.immobilie_id}` },
    ]) {
      if (!belegZiele.some((z) => z.typ === ziel.typ && z.id === ziel.id)) belegZiele.push(ziel);
    }
  }
  const summe = gruppe.teildarlehen.reduce((s, t) => s + (parseBetrag(werte[t.darlehen_id] ?? "") ?? 0), 0);
  const gueltig = gruppe.teildarlehen.every((t) => (parseBetrag(werte[t.darlehen_id] ?? "") ?? 0) > 0);
  const speichern = () => {
    if (!gueltig) return;
    aendern.mutate({ id: gruppe.id, body: { dokument_id: dokument, mitglieder: gruppe.teildarlehen.map((t) => ({ darlehen_id: t.darlehen_id, mittelverwendung: parseBetrag(werte[t.darlehen_id] ?? "") })) } }, { onSuccess: schliessen });
  };
  return (
    <Dialog offen titel={`Mittelverwendung ändern – ${gruppe.bezeichnung}`} beiSchliessen={schliessen} breit>
      <form aria-label="Mittelverwendung ändern" className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); speichern(); }}>
        <p className="m-0 text-muted">Die neuen Prozente gelten für künftige Aufteilungen. Bereits gebuchte Beträge bleiben unverändert.</p>
        {gruppe.teildarlehen.map((t) => {
          const wert = parseBetrag(werte[t.darlehen_id] ?? "") ?? 0;
          return (
            <div key={t.darlehen_id} className="grid grid-cols-[repeat(auto-fit,minmax(160px,1fr))] items-end gap-2">
              <Feld label={`Mittelverwendung für ${t.objekt ?? `Darlehen ${t.darlehen_id}`} (€)`}><BetragEingabe value={werte[t.darlehen_id] ?? ""} onChange={(e) => setWerte({ ...werte, [t.darlehen_id]: e.target.value })} required /></Feld>
              <span className="pb-2 text-[13px] text-muted">Neue Quote: {summe > 0 ? prozent(wert / summe * 100) : "–"}</span>
            </div>
          );
        })}
        <span className="text-[13px] text-muted">Summe: <Betrag wert={summe} waehrung /></span>
        <GruppenBelegAuswahl ziele={belegZiele} wert={dokument} setzen={setDokument} />
        {aendern.isError ? <Hinweis art="fehler">{aendern.error.message}</Hinweis> : null}
        <div className="flex justify-end gap-2"><Button variante="leise" onClick={schliessen}>Abbrechen</Button><Button type="submit" variante="primaer" disabled={!gueltig || aendern.isPending}>Mittelverwendung speichern</Button></div>
      </form>
    </Dialog>
  );
}

function RateDialog({ gruppe, schliessen }: { gruppe: Darlehensgruppe; schliessen: () => void }) {
  const anlegen = useGruppenrateAnlegen();
  const [datum, setDatum] = useState(heute());
  const [betrag, setBetrag] = useState(betragAlsText(gruppe.rate_aktuell));
  const [ratenmonat, setRatenmonat] = useState("");
  const [notiz, setNotiz] = useState("");
  const betragZahl = parseBetrag(betrag);
  const gueltig = !!datum && (betragZahl ?? 0) > 0;
  const speichern = () => {
    if (!gueltig) return;
    anlegen.mutate({ id: gruppe.id, body: { datum, betrag: betragZahl ?? 0, ratenmonat: ratenmonat ? `${ratenmonat}-01` : null, notiz: notiz.trim() || null } }, { onSuccess: schliessen });
  };
  return (
    <Dialog offen titel={`Rate erfassen – ${gruppe.bezeichnung}`} beiSchliessen={schliessen} breit>
      <form aria-label="Gruppenrate erfassen" className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); speichern(); }}>
        <div className="grid grid-cols-[repeat(auto-fit,minmax(170px,1fr))] gap-3">
          <Feld label="Zahlungsdatum"><Eingabe type="date" value={datum} onChange={(e) => setDatum(e.target.value)} required /></Feld>
          <Feld label="Betrag (€)"><BetragEingabe value={betrag} onChange={(e) => setBetrag(e.target.value)} required /></Feld>
          <Feld label="Ratenmonat" hinweis="optional; leer = Zahlungsmonat"><Eingabe type="month" value={ratenmonat} onChange={(e) => setRatenmonat(e.target.value)} /></Feld>
        </div>
        <GruppenrateVorschau gruppe={gruppe} datum={datum} betrag={betragZahl} ratenmonat={ratenmonat ? `${ratenmonat}-01` : null} />
        <Feld label="Notiz" hinweis="optional"><Eingabe value={notiz} onChange={(e) => setNotiz(e.target.value)} /></Feld>
        {anlegen.isError ? <Hinweis art="fehler">{anlegen.error.message}</Hinweis> : null}
        <div className="flex justify-end gap-2"><Button variante="leise" onClick={schliessen}>Abbrechen</Button><Button type="submit" variante="primaer" disabled={!gueltig || anlegen.isPending}>Rate erfassen</Button></div>
      </form>
    </Dialog>
  );
}

function SondertilgungDialog({ gruppe, schliessen }: { gruppe: Darlehensgruppe; schliessen: () => void }) {
  const anlegen = useGruppensondertilgungAnlegen();
  const [datum, setDatum] = useState(heute());
  const [betrag, setBetrag] = useState("");
  const [quelle, setQuelle] = useState("");
  const betragZahl = parseBetrag(betrag);
  const gueltig = !!datum && (betragZahl ?? 0) > 0;
  const speichern = () => {
    if (!gueltig) return;
    anlegen.mutate({ id: gruppe.id, body: { datum, betrag: betragZahl ?? 0, quelle: quelle.trim() || null } }, { onSuccess: schliessen });
  };
  return (
    <Dialog offen titel={`Sondertilgung – ${gruppe.bezeichnung}`} beiSchliessen={schliessen}>
      <form aria-label="Gruppensondertilgung erfassen" className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); speichern(); }}>
        <Hinweis art="info">Vermetris verteilt die Sondertilgung nach der Mittelverwendung und prüft die Restschuld jedes Teildarlehens.</Hinweis>
        <Feld label="Datum"><Eingabe type="date" value={datum} onChange={(e) => setDatum(e.target.value)} required /></Feld>
        <Feld label="Betrag (€)"><BetragEingabe value={betrag} onChange={(e) => setBetrag(e.target.value)} required /></Feld>
        <Feld label="Quelle" hinweis="optional"><Eingabe value={quelle} onChange={(e) => setQuelle(e.target.value)} /></Feld>
        {anlegen.isError ? <Hinweis art="fehler">{anlegen.error.message}</Hinweis> : null}
        <div className="flex justify-end gap-2"><Button variante="leise" onClick={schliessen}>Abbrechen</Button><Button type="submit" variante="primaer" disabled={!gueltig || anlegen.isPending}>Sondertilgung erfassen</Button></div>
      </form>
    </Dialog>
  );
}

function AbloesungDialog({ gruppe, schliessen }: { gruppe: Darlehensgruppe; schliessen: () => void }) {
  const vorschauMutation = useGruppenabloesungVorschau();
  const buchen = useGruppenabloesungBuchen();
  const [datum, setDatum] = useState(heute());
  const [bankbetrag, setBankbetrag] = useState("");
  const [quelle, setQuelle] = useState("");
  const [vorschau, setVorschau] = useState<Gruppenabloesung | null>(null);
  const [gebucht, setGebucht] = useState(false);
  const differenzNegativ = vorschau?.differenz != null && vorschau.differenz < 0;
  const bankbetragZahl = parseBetrag(bankbetrag);
  const payload = (): Schemas["GruppenabloesungIn"] => ({ datum, bankbetrag: bankbetragZahl, quelle: quelle.trim() || null });
  const aendern = (setzen: (wert: string) => void, wert: string) => {
    setzen(wert);
    setVorschau(null);
    setGebucht(false);
    vorschauMutation.reset();
    buchen.reset();
  };
  const vorschauLaden = () => {
    if (!datum) return;
    vorschauMutation.mutate({ id: gruppe.id, body: payload() }, { onSuccess: (daten) => { setVorschau(daten); setGebucht(false); } });
  };
  const abloesungBuchen = () => {
    if (!vorschau || gebucht || differenzNegativ) return;
    buchen.mutate({ id: gruppe.id, body: payload() }, { onSuccess: (daten) => { setVorschau(daten); setGebucht(true); } });
  };
  return (
    <Dialog offen titel={`Ablösung – ${gruppe.bezeichnung}`} beiSchliessen={schliessen} breit>
      <div className="flex flex-col gap-3">
        <div className="grid grid-cols-[repeat(auto-fit,minmax(170px,1fr))] gap-3">
          <Feld label="Ablösedatum"><Eingabe type="date" value={datum} onChange={(e) => aendern(setDatum, e.target.value)} required /></Feld>
          <Feld label="Bankbetrag (€)" hinweis="optional; für den Differenz-Hinweis"><BetragEingabe value={bankbetrag} onChange={(e) => aendern(setBankbetrag, e.target.value)} /></Feld>
          <Feld label="Quelle" hinweis="optional"><Eingabe value={quelle} onChange={(e) => aendern(setQuelle, e.target.value)} /></Feld>
        </div>
        <Button className="self-start" variante="sekundaer" disabled={!datum || vorschauMutation.isPending} onClick={vorschauLaden}>Vorschau laden</Button>
        {vorschauMutation.isError ? <Hinweis art="fehler">{vorschauMutation.error.message}</Hinweis> : null}
        {vorschau ? (
          <section aria-label="Ablösungsvorschau" className="flex flex-col gap-3 rounded-lg border border-line p-3">
            <h3 className="m-0 text-[13px] font-semibold">Ablösungsvorschau</h3>
            <Tabelle
              spalten={[
                { kopf: "Objekt", breite: "minmax(160px, 1.5fr)", zelle: (t: Gruppenabloesung["teildarlehen"][number]) => gruppe.teildarlehen.find((x) => x.darlehen_id === t.darlehen_id)?.objekt ?? `Objekt ${t.immobilie_id}` },
                { kopf: "Restschuld laut Plan", breite: "minmax(150px, 1fr)", rechts: true, zelle: (t: Gruppenabloesung["teildarlehen"][number]) => <Betrag wert={t.restschuld} waehrung /> },
              ]}
              zeilen={vorschau.teildarlehen}
              schluessel={(t) => t.darlehen_id}
              mindestbreite={420}
            />
            <span className="flex justify-between gap-3 font-medium"><span>Restschuld gesamt</span><Betrag wert={vorschau.restschuld_summe} waehrung /></span>
            {vorschau.bankbetrag != null ? <span className="flex justify-between gap-3"><span>Bankbetrag</span><Betrag wert={vorschau.bankbetrag} waehrung /></span> : null}
            {vorschau.differenz != null ? <Hinweis art="warnung" titel="Differenz zum Bankbetrag"><span>Differenz (Bankbetrag minus Restschuld): <Betrag wert={vorschau.differenz} waehrung /></span></Hinweis> : null}
            {vorschau.hinweise.map((hinweis) => <Hinweis key={hinweis} art="warnung">{hinweis}</Hinweis>)}
          </section>
        ) : null}
        {differenzNegativ ? <Hinweis art="warnung" titel="Ablösung nicht möglich">Der Bankbetrag ist kleiner als die Restschuld laut Plan. Bitte Plan und Ist-Raten prüfen.</Hinweis> : null}
        {gebucht ? <Hinweis art="erfolg">Die Ablösung wurde als Sondertilgung je Teildarlehen gebucht.</Hinweis> : null}
        {buchen.isError ? <Hinweis art="fehler">{buchen.error.message}</Hinweis> : null}
        <div className="flex justify-end gap-2">
          <Button variante="leise" onClick={schliessen}>{gebucht ? "Schließen" : "Abbrechen"}</Button>
          <Button variante="primaer" disabled={!vorschau || gebucht || differenzNegativ || buchen.isPending} onClick={abloesungBuchen}>Ablösung buchen</Button>
        </div>
      </div>
    </Dialog>
  );
}

function AufloesenDialog({ gruppe, schliessen }: { gruppe: Darlehensgruppe; schliessen: () => void }) {
  const aufloesen = useDarlehensgruppeAufloesen();
  return (
    <Dialog offen titel={`Darlehensgruppe auflösen – ${gruppe.bezeichnung}`} beiSchliessen={schliessen}>
      <div className="flex flex-col gap-3">
        <p className="m-0">Soll die Gruppe „{gruppe.bezeichnung}“ aufgelöst werden?</p>
        <Hinweis art="warnung">Die Teildarlehen, Ist-Raten, Sondertilgungen und Bankzuordnungen bleiben erhalten. Nur die gemeinsame Gruppierung wird entfernt.</Hinweis>
        {aufloesen.isError ? <Hinweis art="fehler">{aufloesen.error.message}</Hinweis> : null}
        <div className="flex justify-end gap-2">
          <Button variante="leise" onClick={schliessen}>Abbrechen</Button>
          <Button variante="gefahr" disabled={aufloesen.isPending} onClick={() => aufloesen.mutate(gruppe.id, { onSuccess: schliessen })}>Gruppe auflösen</Button>
        </div>
      </div>
    </Dialog>
  );
}

export function DarlehensgruppeVerweis({ darlehenId, schliessen }: { darlehenId: number; schliessen: () => void }) {
  const gruppen = useDarlehensgruppen();
  const gruppe = gruppen.data?.find((g) => g.teildarlehen.some((t) => t.darlehen_id === darlehenId));
  if (!gruppe) return null;
  return (
    <Hinweis art="info" titel="Darlehensgruppe">
      <a href={`#darlehensgruppe-${gruppe.id}`} onClick={schliessen} className="font-semibold text-accent-text underline">Gruppe „{gruppe.bezeichnung}“ anzeigen</a>
      <span className="text-muted"> · {gruppe.kreditgeber}</span>
    </Hinweis>
  );
}
