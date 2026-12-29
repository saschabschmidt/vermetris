import { useState } from "react";
import type { FormEvent } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { useAnschaffungseinheiten, useAnschaffungspruefung, useAnschaffungspruefungAendern } from "../api/anschaffungspruefung";
import type { Anschaffungsposition, AnschaffungspositionIn, Anschaffungspruefung } from "../api/anschaffungspruefung";
import { useAusgaben } from "../api/ausgaben";
import { dateiUrl, useDokumenteAnZielen } from "../api/dokumente";
import type { Dokument } from "../api/dokumente";
import { erwerbName, useErwerbe } from "../api/stammdaten";
import BelegAuswahl from "../components/BelegAuswahl";
import {
  Auswahl, BetragEingabe, Button, Datum, Dialog, Eingabe, FehlerAnzeige, Feld, Hinweis, Laden, Panel, SeitenKopf,
} from "../design";
import { betragAlsText, parseBetrag } from "../lib/zahlen";

const zustand = {
  grundlage_offen: "Prüfgrundlage offen",
  ueberschritten: "15-%-Grenze überschritten",
  offene_positionen: "Belegte Summe innerhalb der Grenze · weitere Positionen offen",
  erreicht: "15-%-Grenze genau erreicht",
  unter_grenze: "Belegte Summe unter der 15-%-Grenze",
};

const einstufung = {
  offen: "Steuerliche Einstufung offen",
  einbeziehen: "Für die 15-%-Prüfung berücksichtigen",
  jaehrlicher_erhalt: "Üblicherweise jährlich anfallende Erhaltungsarbeit",
  erweiterung: "Erweiterung",
  ruecklagenzufuehrung: "Zuführung zur WEG-Erhaltungsrücklage",
  ausgeschlossen: "Anderer Ausschlussgrund",
};

const positionStatus = {
  einbezogen: "Einbezogen",
  offen: "Prüfung offen",
  ausserhalb: "Außerhalb des Dreijahreszeitraums",
  ausgeschlossen: "Ausgeschlossen",
};

const verausgabung = {
  laufendes_hausgeld: "Laufendes Hausgeld",
  ruecklage: "Erhaltungsrücklage",
  sonderumlage: "Sonderumlage",
  gemischt: "Mehrere Finanzierungsquellen",
};

const format = new Intl.NumberFormat("de-DE", { style: "currency", currency: "EUR", maximumFractionDigits: 4 });
const euro = (wert: string | number | null | undefined) => wert == null ? "–" : format.format(Number(wert));
const geldtext = (wert: string | number | null | undefined) => betragAlsText(wert == null ? null : Number(wert));
const wert = (form: FormData, name: string) => String(form.get(name) ?? "").trim() || null;
const geld = (form: FormData, name: string) => {
  const text = wert(form, name);
  if (!text) return null;
  const betrag = parseBetrag(text);
  if (betrag === null || betrag < 0) throw new Error("Bitte die Geldbeträge prüfen.");
  return betrag;
};

export default function AnschaffungspruefungSeite() {
  const erwerbId = Number(useParams().id);
  const [params, setParams] = useSearchParams();
  const einheiten = useAnschaffungseinheiten(erwerbId);
  const erwerbe = useErwerbe();
  const erwerb = erwerbe.data?.find((e) => e.id === erwerbId);
  const einheit = einheiten.data?.find((e) => e.id === Number(params.get("einheit")))
    ?? einheiten.data?.find((e) => e.immobilie_id === Number(params.get("objekt")))
    ?? einheiten.data?.[0];

  if (!Number.isSafeInteger(erwerbId) || erwerbId <= 0) {
    return <Panel titel="Erwerb nicht gefunden"><div className="px-4 pb-4"><Link to="/erwerbe" className="text-accent-text underline">Zu den Erwerben</Link></div></Panel>;
  }
  return <div className="flex min-w-0 flex-col gap-4">
    <SeitenKopf titel="15-%-Prüfung" unter={erwerb ? erwerbName(erwerb) : undefined}
      zurueck={params.get("objekt")
        ? <Link className="text-muted hover:text-ink" to={`/objekte/${params.get("objekt")}`}>← Zum Objekt</Link>
        : <Link className="text-muted hover:text-ink" to={`/erwerbe/${erwerbId}`}>← Zum Erwerb</Link>} />
    {einheiten.isPending && <Panel><Laden /></Panel>}
    {einheiten.isError && <Panel><FehlerAnzeige fehler={einheiten.error} erneut={() => einheiten.refetch()} /></Panel>}
    {einheiten.data?.length === 0 && <Hinweis art="info">Bitte dem Erwerb zuerst eine Einheit zuordnen.</Hinweis>}
    {einheit && <>
      <div className="max-w-sm">
        <Feld label="Steuerlich zu prüfende Einheit">
          <Auswahl value={einheit.id} onChange={(e) => setParams((alt) => {
            alt.set("einheit", e.target.value);
            return alt;
          }, { replace: true })}>
            {einheiten.data?.map((e) => <option key={e.id} value={e.id}>{e.bezeichnung}</option>)}
          </Auswahl>
        </Feld>
      </div>
      <Pruefbereich key={einheit.id} erwerbId={erwerbId} einheitId={einheit.id} />
    </>}
  </div>;
}

function Pruefbereich({ erwerbId, einheitId }: { erwerbId: number; einheitId: number }) {
  const daten = useAnschaffungspruefung(erwerbId, einheitId);
  const [dialog, setDialog] = useState<"grundlage" | "neu" | Anschaffungsposition | null>(null);

  if (daten.isPending) return <Panel><Laden /></Panel>;
  if (daten.isError) return <Panel><FehlerAnzeige fehler={daten.error} erneut={() => daten.refetch()} /></Panel>;
  const a = daten.data;
  const rest = Number(a.verbleibend);
  return <>
    <Panel titel="Prüfstand" aktionen={<Button onClick={() => setDialog("grundlage")} groesse="klein">Prüfgrundlage bearbeiten</Button>}>
      <div className="flex flex-col gap-3 px-4 pb-4">
        <Hinweis art={a.status === "ueberschritten" ? "warnung" : "info"}>{zustand[a.status]}</Hinweis>
        <dl className="m-0 grid grid-cols-[minmax(0,1fr)_auto] gap-x-4 gap-y-2 text-sm">
          <dt>Gebäudeanschaffungskosten</dt><dd className="m-0 text-right">{euro(a.grundlage.gebaeudeanschaffung)}</dd>
          <dt>{a.grundlage.beginnart == null && a.frist_von ? "Eindeutig zuordenbarer Zeitraum" : "Dreijahreszeitraum"}</dt>
          <dd className="m-0 text-right">{a.frist_bis
            ? <><Datum iso={a.frist_von} /> bis <Datum iso={a.frist_bis} /></> : "–"}</dd>
          <dt>15-%-Grenzbetrag</dt><dd className="m-0 text-right">{euro(a.grenzbetrag)}</dd>
          <dt className="font-semibold">Einbezogene Nettoaufwendungen</dt><dd className="m-0 text-right font-semibold">{euro(a.summe)}</dd>
          <dt>{a.verbleibend != null && rest < 0 ? "Über dem Grenzbetrag" : "Bis zum Grenzbetrag"}</dt>
          <dd className="m-0 text-right">{a.verbleibend == null ? "–" : euro(Math.abs(rest))}</dd>
        </dl>
        {a.grundlage.beleg_id && <a className="self-start text-sm text-accent-text underline" href={dateiUrl(a.grundlage.beleg_id)}
          target="_blank" rel="noreferrer">Nachweis der Prüfgrundlage</a>}
        {a.basis_hinweise.map((h) => <Hinweis key={h} art="info">{h}</Hinweis>)}
        {a.moeglich_betroffene_vorjahre.length > 0 && <Hinweis art="warnung">
          Möglicherweise betroffene Vorjahre laut erfassten Zahlungsdaten {a.moeglich_betroffene_vorjahre.join(", ")}.
        </Hinweis>}
        {a.rueckwirkung_pruefen && <Hinweis art="warnung">
          Vor Abzug der Erstattungen liegt die erfasste Summe über der Grenze. Eine Rückwirkung auf Vorjahre prüfen.
        </Hinweis>}
      </div>
    </Panel>
    <Panel titel="Maßnahmen und Nachweise" aktionen={<Button groesse="klein" variante="primaer" onClick={() => setDialog("neu")}>Position erfassen</Button>}>
      {a.positionen.length === 0 ? <p className="m-0 px-4 pb-4 text-sm text-muted">Für diese Einheit ist noch keine Position erfasst.</p> :
        <ul className="m-0 list-none p-0">
          {a.positionen.map((p) => <li key={p.id} className="border-t border-line-soft px-4 py-3">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <h3 className="m-0 text-sm font-semibold">{p.bezeichnung}</h3>
                <p className="mb-0 mt-1 text-sm text-muted">
                  {p.quelle === "weg" ? "WEG-Maßnahme" : "Direkte Maßnahme"} · {positionStatus[p.status]}
                  {p.leistung_von && p.leistung_bis && <> · <Datum iso={p.leistung_von} /> bis <Datum iso={p.leistung_bis} /></>}
                </p>
              </div>
              <div className="flex items-center gap-3 text-sm">
                {p.pruefbetrag != null && <strong>{euro(p.pruefbetrag)}</strong>}
                <Button groesse="klein" variante="leise" onClick={() => setDialog(p)}>Bearbeiten</Button>
              </div>
            </div>
            {p.beleg_id && <a className="mt-1 inline-block text-sm text-accent-text underline" href={dateiUrl(p.beleg_id)}
              target="_blank" rel="noreferrer">{p.belegstelle ? `Beleg · ${p.belegstelle}` : "Beleg öffnen"}</a>}
            {p.hinweise.length > 0 && <ul className="my-2 pl-4 text-sm text-muted">{p.hinweise.map((h) => <li key={h}>{h}</li>)}</ul>}
          </li>)}
        </ul>}
    </Panel>
    {dialog !== null && <PruefungsDialog pruefung={a} dialog={dialog} schliessen={() => setDialog(null)} />}
  </>;
}

function PruefungsDialog({ pruefung: a, dialog, schliessen }: {
  pruefung: Anschaffungspruefung; dialog: "grundlage" | "neu" | Anschaffungsposition; schliessen: () => void;
}) {
  const ziele = [
    { typ: "erwerb" as const, id: a.erwerb_id },
    { typ: "einheit" as const, id: a.einheit.id },
    { typ: "immobilie" as const, id: a.einheit.immobilie_id },
  ];
  const belege = useDokumenteAnZielen(ziele);
  const dokumente = belege.flatMap((q) => q.data ?? []);
  const hatFehler = belege.some((q) => q.isError);
  if (dialog === "grundlage") return <GrundlageForm a={a} dokumente={dokumente} belegeFehler={hatFehler} schliessen={schliessen} />;
  return <PositionForm a={a} p={dialog === "neu" ? undefined : dialog} dokumente={dokumente} belegeFehler={hatFehler} schliessen={schliessen} />;
}

type FormProps = { a: Anschaffungspruefung; dokumente: Dokument[]; belegeFehler: boolean; schliessen: () => void };

function GrundlageForm({ a, dokumente, belegeFehler, schliessen }: FormProps) {
  const speichern = useAnschaffungspruefungAendern(a.erwerb_id, a.einheit.id);
  const [beleg, setBeleg] = useState<number | null>(a.grundlage.beleg_id ?? null);
  const [fehler, setFehler] = useState("");
  function absenden(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    try {
      const gebaeudeanschaffung = geld(form, "gebaeudeanschaffung");
      if (gebaeudeanschaffung === 0) throw new Error("Bitte einen positiven Gebäudeanschaffungswert erfassen.");
      setFehler("");
      speichern.mutate({ art: "grundlage", body: {
        gebaeudeanschaffung, stichtag: wert(form, "stichtag"), beleg_id: beleg, grundlage: wert(form, "grundlage"),
        beginnart: wert(form, "beginnart") as typeof a.grundlage.beginnart,
      } }, { onSuccess: schliessen });
    } catch (problem) {
      setFehler(problem instanceof Error ? problem.message : "Bitte die Eingaben prüfen.");
    }
  }
  return <Dialog offen titel="Prüfgrundlage bearbeiten" beiSchliessen={schliessen} schliessenGesperrt={speichern.isPending}>
    <form onSubmit={absenden} className="flex flex-col gap-3">
      <Feld label="Gebäudeanschaffungskosten (€)" hinweis="Gebäudeanteil einschließlich zugehöriger Anschaffungsnebenkosten für diese Einheit.">
        <BetragEingabe name="gebaeudeanschaffung" defaultValue={geldtext(a.grundlage.gebaeudeanschaffung ?? a.basis_vorschlag)} />
      </Feld>
      <Feld label="Wirtschaftlicher Erwerbsstichtag">
        <Eingabe name="stichtag" type="date" defaultValue={a.grundlage.stichtag ?? a.stichtag_vorschlag ?? ""} />
      </Feld>
      <Feld label="Übergangszeitpunkt am Erwerbstag" hinweis="Ohne eindeutigen Nachweis bleiben Leistungen auf den Grenztagen offen.">
        <Auswahl name="beginnart" defaultValue={a.grundlage.beginnart ?? ""}>
          <option value="">Offen</option>
          <option value="tagesbeginn">Übergang zu Tagesbeginn</option>
          <option value="ereignis">Übergang im Tagesverlauf</option>
        </Auswahl>
      </Feld>
      <BelegAuswahl label="Nachweis der Prüfgrundlage" wert={beleg} setzen={setBeleg} dokumente={dokumente}
        ziel={{ typ: "erwerb", id: a.erwerb_id, kategorie: "kaufvertrag" }} />
      <Feld label="Grundlage und Fundstelle"><Eingabe name="grundlage" maxLength={2000} defaultValue={a.grundlage.grundlage ?? ""} /></Feld>
      {(fehler || speichern.error || belegeFehler) && <Hinweis art="fehler">{fehler || speichern.error?.message || "Belege konnten teilweise nicht geladen werden."}</Hinweis>}
      <div className="flex justify-end gap-2">
        <Button disabled={speichern.isPending} onClick={schliessen}>Abbrechen</Button>
        <Button variante="primaer" type="submit" disabled={speichern.isPending}>Prüfgrundlage speichern</Button>
      </div>
    </form>
  </Dialog>;
}

const geldfelder = [
  ["nettoanteil", "Nettoanteil der Einheit (€)"],
  ["umsatzsteueranteil", "Umsatzsteueranteil (€)"],
  ["erstattung_netto", "Erstattungen netto (€)"],
] as const;

function PositionForm({ a, p, dokumente, belegeFehler, schliessen }: FormProps & { p?: Anschaffungsposition }) {
  const speichern = useAnschaffungspruefungAendern(a.erwerb_id, a.einheit.id);
  const ausgaben = useAusgaben({ immobilie_id: a.einheit.immobilie_id });
  const [quelle, setQuelle] = useState<AnschaffungspositionIn["quelle"]>(p?.quelle ?? "direkt");
  const [beleg, setBeleg] = useState<number | null>(p?.beleg_id ?? null);
  const [ausgabeId, setAusgabeId] = useState<number | null>(p?.ausgabe_position_id ?? null);
  const [vorausfuellen, setVorausfuellen] = useState(false);
  const [fehler, setFehler] = useState("");
  const [entfernen, setEntfernen] = useState(false);
  const auswahl = ausgaben.data?.filter((a1) => (a1.einheit_id == null || a1.einheit_id === a.einheit.id)
    && (a1.erwerb_id == null || a1.erwerb_id === a.erwerb_id))
    .flatMap((beleg) => beleg.positionen.map((position) => ({ beleg, position }))) ?? [];
  const gewaehlt = auswahl.find(({ position }) => position.id === ausgabeId);

  function verknuepfen(id: number | null) {
    setAusgabeId(id);
    const gewaehlt = auswahl.find(({ position }) => position.id === id);
    if (gewaehlt?.beleg.dokument_id) setBeleg(gewaehlt.beleg.dokument_id);
    setVorausfuellen(Boolean(gewaehlt));
  }

  function absenden(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    try {
      const body: AnschaffungspositionIn = {
        quelle, beleg_id: beleg, ausgabe_position_id: ausgabeId,
        bezeichnung: wert(form, "bezeichnung") ?? "", belegstelle: wert(form, "belegstelle"),
        einstufung: wert(form, "einstufung") as AnschaffungspositionIn["einstufung"],
        begruendung: wert(form, "begruendung"), leistung_von: wert(form, "leistung_von"), leistung_bis: wert(form, "leistung_bis"),
        nettoanteil: geld(form, "nettoanteil"), umsatzsteueranteil: geld(form, "umsatzsteueranteil"), erstattung_netto: geld(form, "erstattung_netto"),
        teilleistung_netto: geld(form, "teilleistung_netto"), teilerstattung_netto: geld(form, "teilerstattung_netto"),
        abgrenzung: wert(form, "abgrenzung"), verausgabt_am: wert(form, "verausgabt_am"),
        mittelherkunft: quelle === "weg" ? wert(form, "mittelherkunft") as AnschaffungspositionIn["mittelherkunft"] : null,
      };
      setFehler("");
      speichern.mutate({ art: "position", id: p?.id, body }, { onSuccess: schliessen });
    } catch (problem) {
      setFehler(problem instanceof Error ? problem.message : "Bitte die Eingaben prüfen.");
    }
  }

  return <Dialog offen breit titel={p ? "Prüfposition bearbeiten" : "Prüfposition erfassen"}
    beiSchliessen={schliessen} schliessenGesperrt={speichern.isPending}>
    <form onSubmit={absenden} className="grid min-w-0 gap-3 sm:grid-cols-2">
      <Feld label="Herkunft"><Auswahl value={quelle} onChange={(e) => setQuelle(e.target.value as AnschaffungspositionIn["quelle"])}>
        <option value="direkt">Direkt getragen</option><option value="weg">Anteilig über die WEG</option>
      </Auswahl></Feld>
      <Feld label="Vorhandene Ausgabeposition" hinweis="Beleg und Leistungsdaten werden vorgeschlagen. Nettoanteil anhand der Rechnung prüfen.">
        <Auswahl value={ausgabeId ?? ""} onChange={(e) => verknuepfen(Number(e.target.value) || null)}>
          <option value="">Ohne Verknüpfung</option>
          {ausgabeId && !gewaehlt && <option value={ausgabeId}>Ausgabeposition {ausgabeId}</option>}
          {auswahl.map(({ beleg, position }) => <option key={position.id} value={position.id}>
            {beleg.datum} · {position.text || beleg.lieferant || position.kategorie} · {euro(position.betrag)}
          </option>)}
        </Auswahl>
      </Feld>
      {ausgaben.isError && <Hinweis art="fehler">Ausgaben konnten nicht geladen werden.</Hinweis>}
      <Feld label="Maßnahme"><Eingabe key={vorausfuellen ? ausgabeId : "vorher"} name="bezeichnung" required maxLength={240}
        defaultValue={vorausfuellen ? gewaehlt?.position.text || gewaehlt?.beleg.beschreibung || p?.bezeichnung : p?.bezeichnung} /></Feld>
      <Feld label="Steuerliche Einstufung"><Auswahl name="einstufung" defaultValue={p?.einstufung ?? "offen"}>
        {Object.entries(einstufung).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </Auswahl></Feld>
      <BelegAuswahl label="Nachweis der Maßnahme" wert={beleg} setzen={setBeleg} dokumente={dokumente}
        ziel={{ typ: "erwerb", id: a.erwerb_id, kategorie: "rechnung" }} />
      <Feld label="Fundstelle im Beleg"><Eingabe name="belegstelle" maxLength={160} defaultValue={p?.belegstelle ?? ""} /></Feld>
      <div className="sm:col-span-2"><Feld label="Begründung der Einstufung">
        <Eingabe name="begruendung" maxLength={2000} defaultValue={p?.begruendung ?? ""} />
      </Feld></div>
      <Feld label="Ausgeführte Arbeiten von"><Eingabe key={vorausfuellen ? ausgabeId : "vorher"} name="leistung_von" type="date"
        defaultValue={(vorausfuellen ? gewaehlt?.beleg.leistung_von : p?.leistung_von) ?? ""} /></Feld>
      <Feld label="Ausgeführte Arbeiten bis"><Eingabe key={vorausfuellen ? ausgabeId : "vorher"} name="leistung_bis" type="date"
        defaultValue={(vorausfuellen ? gewaehlt?.beleg.leistung_bis : p?.leistung_bis) ?? ""} /></Feld>
      {geldfelder.map(([feld, label]) => <Feld key={feld} label={label} hinweis={feld === "erstattung_netto" ? "0 € eintragen, wenn keine Erstattung vorliegt." : undefined}>
        <BetragEingabe name={feld} defaultValue={geldtext(p?.[feld])} />
      </Feld>)}
      <Feld label={quelle === "weg" ? "Verausgabung durch die WEG am" : "Gezahlt am"}>
        <Eingabe key={`${quelle}/${vorausfuellen ? ausgabeId : "vorher"}`} name="verausgabt_am" type="date"
          defaultValue={(vorausfuellen && quelle === "direkt" ? gewaehlt?.beleg.bezahlt_am : p?.quelle === quelle ? p.verausgabt_am : null) ?? ""} />
      </Feld>
      {quelle === "weg" && <Feld label="Finanzierung der WEG-Maßnahme"><Auswahl name="mittelherkunft" defaultValue={p?.mittelherkunft ?? ""}>
        <option value="">Offen</option>
        {Object.entries(verausgabung).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </Auswahl></Feld>}
      <details open={p?.teilleistung_netto != null} className="rounded-md border border-line p-3 sm:col-span-2">
        <summary className="cursor-pointer font-medium">Maßnahme reicht über den Dreijahreszeitraum hinaus</summary>
        <div className="mt-2 grid gap-2 sm:grid-cols-2">
          <Feld label="Belegte Teilleistung im Zeitraum netto (€)"><BetragEingabe name="teilleistung_netto" defaultValue={geldtext(p?.teilleistung_netto)} /></Feld>
          <Feld label="Darauf entfallende Erstattung netto (€)"><BetragEingabe name="teilerstattung_netto" defaultValue={geldtext(p?.teilerstattung_netto)} /></Feld>
          <div className="sm:col-span-2"><Feld label="Nachweis der zeitlichen Abgrenzung"><Eingabe name="abgrenzung" maxLength={2000} defaultValue={p?.abgrenzung ?? ""} /></Feld></div>
        </div>
      </details>
      {(fehler || speichern.error || belegeFehler) && <div className="sm:col-span-2">
        <Hinweis art="fehler">{fehler || speichern.error?.message || "Belege konnten teilweise nicht geladen werden."}</Hinweis>
      </div>}
      <div className="flex flex-wrap justify-end gap-2 sm:col-span-2">
        {p && !entfernen && <Button variante="leise" disabled={speichern.isPending} onClick={() => setEntfernen(true)}>Entfernen</Button>}
        {p && entfernen && <Button variante="gefahr" disabled={speichern.isPending} onClick={() =>
          speichern.mutate({ art: "entfernen", id: p.id }, { onSuccess: schliessen })}>Position entfernen bestätigen</Button>}
        <Button disabled={speichern.isPending} onClick={schliessen}>Abbrechen</Button>
        <Button variante="primaer" type="submit" disabled={speichern.isPending}>Position speichern</Button>
      </div>
    </form>
  </Dialog>;
}
