import { useId, useState } from "react";
import {
  indexAusTabelle, indexText, useIndexAnpassen, useIndexBezug, useIndexHistorischSpeichern,
  useIndexHistorischVorschau, useIndexVorschlag, useVpi,
} from "../api/indexmiete";
import type { Indexanpassung, IndexanpassungHistorisch, IndexVorschlagEingabe } from "../api/indexmiete";
import { Betrag, Button, Datum, Dialog, Eingabe, Feld, Hinweis, Laden } from "../design";
import { betragAlsText, heute, parseBetrag } from "../lib/zahlen";

const AKTIONEN = {
  verknuepfen: "Die vorhandene Mietkondition wird verknüpft.",
  anlegen: "Eine Mietkondition wird angelegt.",
  aendern: "Die vorhandene Nettokaltmiete wird berichtigt.",
  dokumentieren: "Die Originalangaben werden im Vertrag dokumentiert.",
};

function dezimal(eingabe: string): number | null {
  return /^-?(?:\d+([,.]\d{1,2})?|\d{1,3}(\.\d{3})+(,\d{1,2})?)$/.test(eingabe.trim())
    ? parseBetrag(eingabe)
    : null;
}

const tag = (monat: string) => monat ? `${monat}-01` : undefined;
const monatText = (iso?: string | null) => iso ? `${iso.slice(5, 7)}/${iso.slice(0, 4)}` : "–";

export function IndexanpassungDialog({ vertragId, anpassung, schliessen }: {
  vertragId: number;
  anpassung?: Indexanpassung;
  schliessen: () => void;
}) {
  const [historisch, setHistorisch] = useState(!!anpassung);
  const [bestaetigt, setBestaetigt] = useState(false);
  const [abrunden, setAbrunden] = useState(false);
  const [betrag, setBetrag] = useState<{ feld: "miete" | "aenderung"; text: string }>({
    feld: "miete", text: betragAlsText(anpassung?.miete_neu),
  });
  const [werte, setWerte] = useState({
    wirksam: anpassung?.wirksam_ab ?? "",
    zugang: anpassung ? (anpassung.zugang_am ?? "") : heute(),
    basisjahr: String(anpassung?.basisjahr ?? ""),
    altMonat: (anpassung?.index_alt_monat ?? "").slice(0, 7),
    altWert: betragAlsText(anpassung?.index_alt_wert),
    neuMonat: anpassung?.index_neu_monat.slice(0, 7) ?? "",
    neuWert: betragAlsText(anpassung?.index_neu_wert),
    mieteAlt: betragAlsText(anpassung?.miete_alt),
    notiz: anpassung?.notiz ?? "",
  });
  const speichern = useIndexAnpassen(vertragId);
  const historischSpeichern = useIndexHistorischSpeichern(vertragId);
  const vpi = useVpi();
  const basisListe = useId();
  const basis = werte.basisjahr ? Number(werte.basisjahr) : undefined;
  const basisGueltig = basis === undefined || (Number.isInteger(basis) && basis >= 1990 && basis <= 2100);
  const altEingabe = dezimal(werte.altWert);
  const neuEingabe = dezimal(werte.neuWert);
  const indexEingabeGueltig = (text: string, wert: number | null) => !text.trim() || (wert != null && wert > 0 && wert < 10000);
  const indexGueltig = basisGueltig && indexEingabeGueltig(werte.altWert, altEingabe) && indexEingabeGueltig(werte.neuWert, neuEingabe);
  const setze = (teil: Partial<typeof werte>) => {
    setWerte((bisher) => ({ ...bisher, ...teil }));
    setBestaetigt(false);
    speichern.reset();
    historischSpeichern.reset();
  };
  const wechsleModus = (aktiv: boolean) => {
    setHistorisch(aktiv);
    setAbrunden(false);
    setBetrag({ feld: "miete", text: "" });
    setze({ zugang: aktiv ? "" : heute(), basisjahr: "", altWert: "", neuWert: "", neuMonat: "" });
  };

  const normal: IndexVorschlagEingabe | null = !historisch && werte.zugang && indexGueltig ? {
    zugang: werte.zugang, index_monat: tag(werte.neuMonat), basisjahr: basis,
    index_alt_wert: altEingabe ?? undefined, index_neu_wert: neuEingabe ?? undefined, abrunden,
  } : null;
  const rechnung = useIndexVorschlag(vertragId, normal);
  const hBezug = useIndexBezug(vertragId, historisch && basisGueltig ? werte.wirksam : "", basis);

  const hBasis = basis ?? hBezug.data?.basisjahr;
  const hAltMonat = werte.altMonat || (hBezug.data?.index_alt_monat ?? "").slice(0, 7);
  const hAltVorschlag = hAltMonat === hBezug.data?.index_alt_monat?.slice(0, 7)
    ? hBezug.data.index_alt_wert
    : indexAusTabelle(vpi.data, hAltMonat, String(hBasis ?? ""))?.wert;
  const hNeuVorschlag = indexAusTabelle(vpi.data, werte.neuMonat, String(hBasis ?? ""))?.wert;

  const mieteAlt = historisch
    ? (werte.mieteAlt.trim() ? dezimal(werte.mieteAlt) : hBezug.data?.miete_alt)
    : rechnung.data?.miete_alt;
  const betragEingabe = dezimal(betrag.text);
  const mieteEingabe = betragEingabe == null ? undefined : betrag.feld === "miete" ? betragEingabe
    : mieteAlt == null ? undefined : Math.round((mieteAlt + betragEingabe) * 100) / 100;
  const betragGueltig = !betrag.text.trim() || (mieteEingabe !== undefined && mieteEingabe >= 0);

  const abweichend = useIndexVorschlag(vertragId, normal && mieteEingabe !== undefined && betragGueltig
    ? { ...normal, miete_neu: mieteEingabe } : null);
  const vorschlag = betrag.text.trim() ? abweichend : rechnung;
  const v = vorschlag.data;

  const hAlt = altEingabe ?? hAltVorschlag;
  const hNeu = neuEingabe ?? hNeuVorschlag;
  const hAltTag = tag(hAltMonat);
  const hNeuTag = tag(werte.neuMonat);
  const nachtrag: IndexanpassungHistorisch | null =
    historisch && werte.wirksam && indexGueltig && betragGueltig && hBasis != null && hAltTag && hNeuTag
    && hAlt != null && hNeu != null && mieteAlt != null && mieteAlt >= 0
      ? {
        anpassung_id: anpassung?.id, wirksam_ab: werte.wirksam, zugang_am: werte.zugang || null,
        basisjahr: hBasis, index_alt_monat: hAltTag, index_alt_wert: hAlt, index_neu_monat: hNeuTag,
        index_neu_wert: hNeu, miete_alt: mieteAlt, miete_neu: mieteEingabe, abrunden,
      }
      : null;
  const hVorschau = useIndexHistorischVorschau(vertragId, nachtrag);
  const plan = hVorschau.data;
  const laedt = historisch ? hVorschau.isFetching : vorschlag.isFetching || rechnung.isFetching;
  const schreibt = speichern.isPending || historischSpeichern.isPending;
  const mieteBerechnet = historisch ? plan?.miete_berechnet : rechnung.data?.miete_berechnet;
  const mieteNeu = historisch ? plan?.miete_neu : v?.miete_neu;
  const differenz = mieteNeu != null && mieteAlt != null ? Math.round((mieteNeu - mieteAlt) * 100) / 100 : undefined;
  const notiz = werte.notiz.trim() || null;
  const fehler = (historisch ? hVorschau.error || hBezug.error || historischSpeichern.error : vorschlag.error || speichern.error);
  const speicherbar = historisch
    ? hVorschau.isSuccess && plan && nachtrag
    : vorschlag.isSuccess && v?.moeglich && bestaetigt && betragGueltig;

  const uebernehmen = () => {
    if (historisch && nachtrag && plan) {
      historischSpeichern.mutate(
        { ...nachtrag, notiz, miete_neu: plan.miete_neu, erwartete_aktion: plan.aktion, erwartet_gueltig_bis: plan.gueltig_bis },
        { onSuccess: schliessen, onError: () => void hVorschau.refetch() },
      );
    } else if (!historisch && v?.moeglich) {
      speichern.mutate({
        zugang_am: werte.zugang,
        basisjahr: v.basisjahr, index_monat: v.index_neu_monat,
        index_alt_wert: v.index_alt_wert, index_neu_wert: v.index_neu_wert,
        miete_neu: v.miete_neu, abrunden, notiz,
        erwartet_miete_alt: v.miete_alt, erwartet_index_alt_monat: v.index_alt_monat,
      }, { onSuccess: schliessen, onError: () => setBestaetigt(false) });
    }
  };

  return (
    <Dialog offen titel="Indexanpassung prüfen" beiSchliessen={schliessen} aktionen={
      <>
        <Button variante="leise" onClick={schliessen}>Schließen</Button>
        <Button variante="primaer" disabled={!speicherbar || laedt || schreibt} onClick={uebernehmen}>
          {historisch ? "Speichern" : "Anpassung übernehmen"}
        </Button>
      </>
    }>
      <div className="flex flex-col gap-3 text-sm">
        <fieldset disabled={schreibt} className="m-0 grid grid-cols-1 gap-3 border-0 p-0 sm:grid-cols-2">
          <label className="flex items-center gap-2 sm:col-span-2">
            <input type="checkbox" checked={historisch} disabled={!!anpassung} onChange={(e) => wechsleModus(e.target.checked)} />
            Historischen Nachtrag erfassen
          </label>
          <Feld label="Zugang der Erklärung" hinweis={historisch ? "Falls bekannt" : "Geplant oder tatsächlich"}>
            <Eingabe type="date" value={werte.zugang} onChange={(e) => setze({ zugang: e.target.value })} />
          </Feld>
          {historisch ? (
            <Feld label="Wirksam ab">
              <Eingabe type="date" max={heute()} value={werte.wirksam} readOnly={!!anpassung} onChange={(e) => setze({ wirksam: e.target.value })} />
            </Feld>
          ) : null}
          <Feld label="Basisjahr" hinweis={historisch ? "Laut damaliger Erklärung" : "Leer verwendet die verfügbare Reihe"}>
            <Eingabe inputMode="numeric" list={basisListe} placeholder={String((historisch ? hBasis : rechnung.data?.basisjahr) ?? "")}
              value={werte.basisjahr} onChange={(e) => setze({ basisjahr: e.target.value, altWert: "", neuWert: "" })} />
          </Feld>
          <datalist id={basisListe}>
            {[...new Set((vpi.data ?? []).map((x) => x.basisjahr))].sort((a, b) => b - a).map((jahr) => <option key={jahr} value={jahr} />)}
          </datalist>
          {historisch ? (
            <Feld label="Bezugsmonat">
              <Eingabe type="month" value={hAltMonat} onChange={(e) => setze({ altMonat: e.target.value, altWert: "" })} />
            </Feld>
          ) : null}
          <Feld label="Indexmonat" hinweis={historisch ? undefined : "Leer verwendet den neuesten verfügbaren Monat"}>
            <Eingabe type="month" value={werte.neuMonat} onChange={(e) => setze({ neuMonat: e.target.value, neuWert: "" })} />
          </Feld>
          <Feld label="Index vorher (Punkte)" hinweis={!historisch && rechnung.data?.index_alt_monat
            ? `Bezugsmonat ${monatText(rechnung.data.index_alt_monat)}`
            : "Leer übernimmt den verfügbaren Wert"}>
            <Eingabe inputMode="decimal" placeholder={betragAlsText(historisch ? hAltVorschlag : rechnung.data?.index_alt_wert)}
              value={werte.altWert} onChange={(e) => setze({ altWert: e.target.value })} />
          </Feld>
          <Feld label="Index nachher (Punkte)" hinweis="Leer übernimmt den verfügbaren Wert">
            <Eingabe inputMode="decimal" placeholder={betragAlsText(historisch ? hNeuVorschlag : rechnung.data?.index_neu_wert)}
              value={werte.neuWert} onChange={(e) => setze({ neuWert: e.target.value })} />
          </Feld>
          {historisch ? (
            <Feld label="Bisherige Nettokaltmiete">
              <Eingabe inputMode="decimal" placeholder={betragAlsText(hBezug.data?.miete_alt)} value={werte.mieteAlt}
                onChange={(e) => setze({ mieteAlt: e.target.value })} />
            </Feld>
          ) : null}
          <label className="flex items-center gap-2 sm:col-span-2">
            <input type="checkbox" checked={abrunden}
              onChange={(e) => { setAbrunden(e.target.checked); setBestaetigt(false); }} />
            Nettokaltmiete auf volle Euro abrunden
          </label>
          <Feld label="Geltend gemachte Nettokaltmiete">
            <Eingabe inputMode="decimal" placeholder={betragAlsText(mieteNeu)}
              value={betrag.feld === "miete" ? betrag.text : betragAlsText(mieteNeu)}
              onChange={(e) => { setBetrag({ feld: "miete", text: e.target.value }); setBestaetigt(false); }} />
          </Feld>
          <Feld label="Monatliche Änderung">
            <Eingabe inputMode="decimal" placeholder={betragAlsText(differenz)}
              value={betrag.feld === "aenderung" ? betrag.text : betragAlsText(differenz)}
              onChange={(e) => { setBetrag({ feld: "aenderung", text: e.target.value }); setBestaetigt(false); }} />
          </Feld>
          <div className="sm:col-span-2">
            <Feld label="Notiz" hinweis="Optional"><Eingabe value={werte.notiz} onChange={(e) => setze({ notiz: e.target.value })} /></Feld>
          </div>
        </fieldset>
        {!indexGueltig ? <Hinweis art="fehler">Bitte ein gültiges Basisjahr und positive Indexwerte mit bis zu zwei Nachkommastellen eingeben.</Hinweis> : null}
        {!betragGueltig ? <Hinweis art="fehler">Bitte einen Betrag mit bis zu zwei Nachkommastellen eingeben. Die neue Kaltmiete muss mindestens null Euro betragen.</Hinweis> : null}
        {laedt ? <Laden /> : null}
        {fehler ? <Hinweis art="fehler">{fehler.message}</Hinweis> : null}
        {mieteBerechnet != null ? (
          <dl className="m-0 grid grid-cols-2 gap-x-4 gap-y-1 rounded-lg border border-line bg-raised px-4 py-3">
            {!historisch && rechnung.data ? (
              <>
                <dt className="text-muted">Index (Basis {rechnung.data.basisjahr} = 100)</dt>
                <dd className="m-0">{indexText(rechnung.data.index_alt_wert ?? 0)} ({monatText(rechnung.data.index_alt_monat)}) → {indexText(rechnung.data.index_neu_wert ?? 0)} ({monatText(rechnung.data.index_neu_monat)})</dd>
              </>
            ) : null}
            {mieteAlt != null ? (
              <>
                <dt className="text-muted">Bisherige Nettokaltmiete</dt>
                <dd className="m-0"><Betrag wert={mieteAlt} waehrung /></dd>
              </>
            ) : null}
            <dt className="text-muted">Berechnete Nettokaltmiete</dt>
            <dd className="m-0"><Betrag wert={mieteBerechnet} waehrung /></dd>
            {mieteNeu != null ? (
              <>
                <dt className="text-muted">Geltend gemachte Nettokaltmiete</dt>
                <dd className="m-0 font-semibold">
                  <Betrag wert={mieteNeu} waehrung />
                  {differenz != null ? <> ({differenz > 0 ? "+" : ""}<Betrag wert={differenz} waehrung /> monatlich)</> : null}
                </dd>
              </>
            ) : null}
            {historisch ? null : (
              <>
                <dt className="text-muted">Wirksam ab</dt>
                <dd className="m-0"><Datum iso={v?.wirksam_ab ?? rechnung.data?.wirksam_ab} /></dd>
              </>
            )}
          </dl>
        ) : null}
        {plan && nachtrag ? (
          <p className="m-0">{AKTIONEN[plan.aktion]} Wirksam ab <Datum iso={nachtrag.wirksam_ab} />
            {plan.gueltig_bis ? <> bis <Datum iso={plan.gueltig_bis} /></> : null}.
          </p>
        ) : null}
        {(historisch ? plan?.hinweise : (v ?? rechnung.data)?.hinweise)?.map((h) => <Hinweis key={h} art="info">{h}</Hinweis>)}
        {v?.moeglich && v.erklaerung_text ? (
          <>
            <Feld label="Textvorschlag für die Erklärung" hinweis="Vor dem Versand prüfen und um Absender, Empfänger und Datum ergänzen">
              <textarea readOnly value={v.erklaerung_text} rows={7} className="w-full rounded-md border border-line bg-surface px-3 py-2 font-sans text-sm text-ink" />
            </Feld>
            <span><Button groesse="klein" onClick={() => void navigator.clipboard?.writeText(v.erklaerung_text ?? "")}>Text kopieren</Button></span>
            <label className="flex items-start gap-2">
              <input type="checkbox" checked={bestaetigt} disabled={schreibt}
                onChange={(e) => setBestaetigt(e.target.checked)} />
              <span>Die Erklärung ist dem Mieter am <Datum iso={werte.zugang} /> in Textform zugegangen.</span>
            </label>
          </>
        ) : null}
      </div>
    </Dialog>
  );
}
