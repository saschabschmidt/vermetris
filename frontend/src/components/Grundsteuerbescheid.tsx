import { useState } from "react";
import type { FormEvent } from "react";
import { neueAnlageId, serienkontoWert, useSerieErfassen, useSerienkonten } from "../api/bewirtschaftung";
import { dateiUrl, useDokumenteAnZielen } from "../api/dokumente";
import {
  useGrundsteuerAendern, useGrundsteuerAnlegen, useGrundsteuerbescheid, useGrundsteuerbescheide, useGrundsteuerLoeschen,
  useGrundsteuerVorschau,
} from "../api/grundsteuer";
import type { Schemas } from "../api/client";
import type { GrundsteuerAltbestand, GrundsteuerbescheidIn } from "../api/grundsteuer";
import { einheitName, useEinheiten, useImmobilien } from "../api/stammdaten";
import { Auswahl, Betrag, BetragEingabe, Button, Datum, Dialog, Eingabe, Feld, Hinweis, Laden, Panel, formatEUR } from "../design";
import { betragAlsText, heute, parseBetrag } from "../lib/zahlen";
import BelegAuswahl from "./BelegAuswahl";
import { SerienDialog } from "./SerienDialog";
import { Serienkonto } from "./Serienkonto";

export function Grundsteuerbescheide({ objektId, oeffnen }: { objektId: number; oeffnen: (id: number) => void }) {
  const liste = useGrundsteuerbescheide();
  const objekte = useImmobilien();
  const einheiten = useEinheiten();
  const [neu, setNeu] = useState(false);
  const [serie, setSerie] = useState<number | null>(null);
  const [folge, setFolge] = useState<number | null>(null);
  const [bearbeiten, setBearbeiten] = useState<number | null>(null);
  const [loeschen, setLoeschen] = useState<number | null>(null);
  const bescheide = liste.data?.filter((b) => !objektId || b.immobilie_id === objektId);
  // Folgejahr nur anbieten, wenn für denselben Bezug noch kein späterer Bescheid erfasst ist (07.12.2026).
  const hatNachfolger = (b: NonNullable<typeof bescheide>[number]) => liste.data?.some((x) => x.id !== b.id
    && x.immobilie_id === b.immobilie_id && x.einheit_id === b.einheit_id && x.leistung_von > b.leistung_bis) ?? false;
  return (
    <Panel titel="Grundsteuerbescheide" aktionen={<Button groesse="klein" onClick={() => setNeu(true)}>Bescheid erfassen</Button>}>
      <div className="px-4 pb-4">
        {liste.isPending && <Laden />}
        {liste.isError && <Hinweis art="fehler">{liste.error.message}</Hinweis>}
        {bescheide?.length === 0 && <p className="m-0 text-sm text-muted">Für diese Auswahl sind keine Grundsteuerbescheide erfasst.</p>}
        {bescheide?.map((b) => (
          <div role="group" aria-label={`Grundsteuerbescheid ${b.lieferant} ab ${b.leistung_von}`}
            className="flex items-center justify-between gap-3 border-t border-line-soft py-2 text-sm" key={b.id}>
            <div>
              <strong>{objekte.data?.find((o) => o.id === b.immobilie_id)?.name ?? "Grundsteuer"}</strong>
              {" · "}{b.einheit_id ? einheitName(einheiten.data?.find((e) => e.id === b.einheit_id)) : "Gesamtes Objekt"}
              <div className="text-muted">{b.lieferant} · <Datum iso={b.leistung_von} /> bis <Datum iso={b.leistung_bis} /></div>
            </div>
            <div className="flex flex-wrap items-center justify-end gap-3">
              <Betrag wert={Number(b.jahresbetrag)} waehrung />
              <Button groesse="klein" onClick={() => oeffnen(b.id)}>Raten ansehen</Button>
              <Button groesse="klein" onClick={() => setSerie(b.id)}>Serientermine</Button>
              {!hatNachfolger(b) && <Button groesse="klein" onClick={() => setFolge(b.id)}
                title="Gleicher Bescheid für das Folgejahr: gilt fort, bis ein neuer Bescheid kommt">Folgejahr übernehmen</Button>}
              <Button groesse="klein" variante="leise" onClick={() => setBearbeiten(b.id)}>Bearbeiten</Button>
              <Button groesse="klein" variante="leise" onClick={() => setLoeschen(b.id)}>Löschen</Button>
            </div>
          </div>
        ))}
      </div>
      {serie !== null && <SerienDialog art="einzel" id={serie} schliessen={() => setSerie(null)} />}
      {neu && <BescheidErfassen objektId={objektId} schliessen={() => setNeu(false)} fertig={(id) => { setNeu(false); oeffnen(id); }} />}
      {folge !== null && <FolgejahrErfassen id={folge} schliessen={() => setFolge(null)} fertig={(id) => { setFolge(null); oeffnen(id); }} />}
      {bearbeiten !== null && <FolgejahrErfassen id={bearbeiten} korrigieren schliessen={() => setBearbeiten(null)}
        fertig={(id) => { setBearbeiten(null); oeffnen(id); }} />}
      {loeschen !== null && <BescheidLoeschen id={loeschen} schliessen={() => setLoeschen(null)} />}
    </Panel>
  );
}

function altText(a: GrundsteuerAltbestand) {
  return [
    `#${a.id}`, a.bezeichnung, a.datum, formatEUR(Number(a.betrag)),
    a.bezahlt_am && `bezahlt am ${a.bezahlt_am}`, a.referenz, a.dokument_id && `Beleg #${a.dokument_id}`,
  ].filter(Boolean).join(" · ");
}

type Bescheid = Schemas["GrundsteuerbescheidDetail"];

const plusJahr = (iso: string) => {
  const [j, m, t] = iso.split("-");
  return `${Number(j) + 1}-${m}-${m === "02" && t === "29" ? "28" : t}`;
};

/**
 * Grundsteuer gilt fort, bis ein neuer Bescheid kommt: denselben Bescheid ein Jahr später vorbelegen (07.12.2026).
 * Mit „korrigieren“ öffnet derselbe Dialog den erfassten Bescheid zum Bearbeiten (15.12.2026).
 */
function FolgejahrErfassen({ id, schliessen, fertig, korrigieren = false }: {
  id: number; schliessen: () => void; fertig: (id: number) => void; korrigieren?: boolean;
}) {
  const q = useGrundsteuerbescheid(id);
  if (!q.data) {
    return <Dialog offen titel={korrigieren ? "Grundsteuerbescheid bearbeiten" : "Grundsteuerbescheid für das Folgejahr"} beiSchliessen={schliessen}>
      {q.isError ? <Hinweis art="fehler">{q.error.message}</Hinweis> : <Laden />}
    </Dialog>;
  }
  return <BescheidErfassen objektId={q.data.immobilie_id} schliessen={schliessen} fertig={fertig} vorlage={q.data} korrigieren={korrigieren} />;
}

function BescheidLoeschen({ id, schliessen }: { id: number; schliessen: () => void }) {
  const q = useGrundsteuerbescheid(id);
  const loeschen = useGrundsteuerLoeschen();
  const b = q.data;
  return <Dialog offen titel="Grundsteuerbescheid löschen" beiSchliessen={schliessen} aktionen={<>
    <Button variante="leise" disabled={loeschen.isPending} onClick={schliessen}>Abbrechen</Button>
    <Button variante="gefahr" disabled={!b || loeschen.isPending}
      onClick={() => void loeschen.mutateAsync(id).then(schliessen).catch(() => undefined)}>Löschen bestätigen</Button>
  </>}>
    <div className="flex flex-col gap-3 text-sm">
      {q.isPending && <Laden />}
      {q.isError && <Hinweis art="fehler">{q.error.message}</Hinweis>}
      {b && <p className="m-0">
        Bescheid {b.lieferant}{b.referenz && ` · ${b.referenz}`}, <Datum iso={b.leistung_von} /> bis <Datum iso={b.leistung_bis} />,
        Jahresbetrag <Betrag wert={Number(b.jahresbetrag)} waehrung />, {b.raten.length} {b.raten.length === 1 ? "Rate" : "Raten"}.
      </p>}
      <Hinweis art="warnung">
        Die mit dem Bescheid angelegten Raten werden gelöscht. Ausgaben, die beim Erfassen als Rate übernommen wurden, bleiben als einfache Ausgaben erhalten.
        Raten mit Bankzuordnung lassen sich erst nach dem Storno der Zuordnung löschen. Zum Korrigieren falscher Termine genügt „Bearbeiten“.
      </Hinweis>
      {loeschen.isError && <Hinweis art="fehler">{loeschen.error.message}</Hinweis>}
    </div>
  </Dialog>;
}

function BescheidErfassen({ objektId, schliessen, fertig, vorlage, korrigieren = false }: {
  objektId: number; schliessen: () => void; fertig: (id: number) => void; vorlage?: Bescheid; korrigieren?: boolean;
}) {
  const objekte = useImmobilien();
  const einheiten = useEinheiten();
  const vorschau = useGrundsteuerVorschau();
  const speichern = useGrundsteuerAnlegen();
  const aendern = useGrundsteuerAendern(vorlage?.id ?? 0);
  const verschieben = korrigieren ? (iso: string) => iso : plusJahr;
  const [anlageId, setAnlageId] = useState(neueAnlageId);
  const [objekt, setObjekt] = useState(objektId);
  const [bezug, setBezug] = useState(vorlage ? (vorlage.einheit_id ? String(vorlage.einheit_id) : "objekt") : "");
  const [beleg, setBeleg] = useState(korrigieren && vorlage?.dokument_id ? String(vorlage.dokument_id) : "");
  const [kontowahl, setKontowahl] = useState<number | null | undefined>(vorlage?.bankkonto_id ?? undefined);
  const vorlageRaten = vorlage?.raten.map((r) => ({
    termin: verschieben(r.termin), betrag: betragAlsText(Number(r.betrag)),
    ausgabe_id: korrigieren ? r.ausgabe_id : null, bezahlt: korrigieren && Number(r.offen) < r.betrag,
  })) ?? [];
  const [raten, setRaten] = useState(vorlageRaten.length ? vorlageRaten.map((_, i) => i) : [0]);
  const [naechsteRate, setNaechsteRate] = useState(Math.max(1, vorlageRaten.length));
  const [daten, setDaten] = useState<GrundsteuerbescheidIn | null>(null);
  const [wahl, setWahl] = useState<Record<string, string>>({});
  const [fehler, setFehler] = useState("");
  const jahr = heute().slice(0, 4);
  const objektEinheiten = einheiten.data?.filter((e) => e.immobilie_id === objekt) ?? [];
  const einheit = Number(bezug) || null;
  const konten = useSerienkonten(einheit ? [einheit] : [], objektEinheiten.map((e) => e.id));
  const konto = serienkontoWert(konten.konten, kontowahl);
  const doks = useDokumenteAnZielen([
    { typ: "immobilie", id: objekt }, { typ: "einheit", id: einheit ?? 0 },
  ]);
  const konflikte = vorschau.data?.konflikte ?? [];
  const ratenvorschau = vorschau.data?.raten ?? [];

  function pruefen(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const feld = (name: string) => String(form.get(name) ?? "").trim();
    const jahresbetrag = parseBetrag(feld("jahresbetrag"), { aufCentRunden: false }) ?? 0;
    const plan = raten.map((id) => ({
      termin: feld(`datum-${id}`), betrag: parseBetrag(feld(`betrag-${id}`), { aufCentRunden: false }) ?? 0,
    }));
    setFehler("");
    if (jahresbetrag <= 0 || plan.some((r) => r.betrag <= 0)) {
      setFehler("Bitte für den Jahresbetrag und jede Rate einen positiven Betrag angeben.");
      return;
    }
    const body = {
      immobilie_id: objekt, einheit_id: einheit, bankkonto_id: konto, dokument_id: Number(beleg) || null,
      jahresbetrag, leistung_von: feld("leistung_von"), leistung_bis: feld("leistung_bis"),
      lieferant: feld("lieferant"), referenz: feld("referenz") || null, raten: plan,
    };
    if (korrigieren && vorlage) {
      // Bestehende Raten behalten ihre Ausgabe, damit Zahlungen und Bankzuordnungen erhalten bleiben.
      const mitId = { ...body, raten: plan.map((r, i) => ({ ...r, ausgabe_id: vorlageRaten[raten[i]]?.ausgabe_id ?? null })) };
      void aendern.mutateAsync(mitId).then((b) => fertig(b.id)).catch(() => undefined);
      return;
    }
    void vorschau.mutateAsync(body).then(() => setDaten(body)).catch(() => undefined);
  }

  async function anlegen() {
    if (!daten) return;
    await speichern.mutateAsync({
      ...daten, anlage_id: anlageId,
      auswahl: Object.entries(wahl).filter(([, id]) => id !== "").map(([termin, id]) => ({
        termin, ausgabe_id: Number(id) || null,
      })),
    }).then((b) => fertig(b.id)).catch(() => undefined);
  }

  return (
    <Dialog offen breit titel={korrigieren ? "Grundsteuerbescheid bearbeiten" : vorlage ? "Grundsteuerbescheid für das Folgejahr" : "Grundsteuerbescheid erfassen"} beiSchliessen={schliessen}>
      <form className={daten ? "hidden" : "flex flex-col gap-3"} onSubmit={pruefen}>
        {korrigieren && <Hinweis art="info">
          Termine, Beträge und Angaben lassen sich korrigieren. Bereits bezahlte Raten behalten ihren Betrag; ihr Termin ist änderbar.
          Objekt und Kostenbezug bleiben fest. Für einen anderen Bezug den Bescheid löschen und neu erfassen.
        </Hinweis>}
        {vorlage && !korrigieren && <Hinweis art="info">
          Vorbelegt aus dem Bescheid <Datum iso={vorlage.leistung_von} /> bis <Datum iso={vorlage.leistung_bis} />: gleicher Jahresbetrag und gleiche Raten, ein Jahr später.
          Die Grundsteuer gilt in dieser Höhe fort, bis ein neuer Bescheid kommt. Bitte prüfen und dann die Bankbuchungen zuordnen.
        </Hinweis>}
        <div className="grid gap-3 sm:grid-cols-2">
          <Feld label="Objekt"><Auswahl required value={objekt || ""} disabled={korrigieren} onChange={(e) => {
            setObjekt(Number(e.target.value)); setBezug(""); setBeleg(""); setKontowahl(undefined);
          }}>
            <option value="">Bitte wählen</option>
            {objekte.data?.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
          </Auswahl></Feld>
          <Feld label="Kostenbezug"><Auswahl required value={bezug} disabled={!objekt || korrigieren} onChange={(e) => {
            setBezug(e.target.value); setBeleg(""); setKontowahl(undefined);
          }}>
            <option value="">Bitte wählen</option>
            <option value="objekt">Gesamtes Objekt</option>
            {objektEinheiten.map((u) => <option key={u.id} value={u.id}>{einheitName(u)}</option>)}
          </Auswahl></Feld>
          <Feld label="Erhebende Stelle"><Eingabe name="lieferant" required maxLength={200} defaultValue={vorlage?.lieferant} /></Feld>
          <Feld label="Jahresbetrag (€)"><BetragEingabe name="jahresbetrag" required defaultValue={vorlage ? betragAlsText(Number(vorlage.jahresbetrag)) : undefined} /></Feld>
          <Feld label="Leistungszeitraum von"><Eingabe type="date" name="leistung_von" defaultValue={vorlage ? verschieben(vorlage.leistung_von) : `${jahr}-01-01`} required /></Feld>
          <Feld label="Leistungszeitraum bis"><Eingabe type="date" name="leistung_bis" defaultValue={vorlage ? verschieben(vorlage.leistung_bis) : `${jahr}-12-31`} required /></Feld>
          <Feld label="Bescheidreferenz" hinweis="Optional"><Eingabe name="referenz" maxLength={200} defaultValue={vorlage?.referenz ?? undefined} /></Feld>
          <BelegAuswahl label="Bescheidbeleg" hinweis="Optional" leer="Ohne Beleg" wert={Number(beleg) || null}
            setzen={(id) => setBeleg(id ? String(id) : "")} dokumente={doks.flatMap((q) => q.data ?? [])}
            ziel={einheit ? { typ: "einheit", id: einheit, kategorie: "sonstiges" } : bezug === "objekt" ? { typ: "immobilie", id: objekt, kategorie: "sonstiges" } : null}
            ohneZiel="Optional. Zum Hochladen zuerst Objekt und Kostenbezug wählen." />
          <Serienkonto {...konten} wert={konto} aendern={setKontowahl} />
        </div>
        <div className="flex flex-col gap-2">
          {raten.map((id, i) => <div key={id} className="flex flex-wrap items-end gap-2">
            <Feld label={`Fälligkeit Rate ${i + 1}`}><Eingabe type="date" name={`datum-${id}`} required defaultValue={vorlageRaten[id]?.termin} /></Feld>
            <Feld label={`Betrag Rate ${i + 1} (€)`} hinweis={vorlageRaten[id]?.bezahlt ? "Bereits (teil)bezahlt" : undefined}>
              <BetragEingabe name={`betrag-${id}`} required defaultValue={vorlageRaten[id]?.betrag} /></Feld>
            {raten.length > 1 && <Button groesse="klein" variante="leise" aria-label={`Rate ${i + 1} entfernen`} onClick={() => setRaten(raten.filter((r) => r !== id))}>Entfernen</Button>}
          </div>)}
        </div>
        <Button groesse="klein" className="self-start" onClick={() => { setRaten([...raten, naechsteRate]); setNaechsteRate(naechsteRate + 1); }}>Rate hinzufügen</Button>
        {(fehler || vorschau.error || aendern.error) && <Hinweis art="fehler">{fehler || vorschau.error?.message || aendern.error?.message}</Hinweis>}
        <div className="flex justify-end gap-2">
          <Button variante="leise" onClick={schliessen}>Abbrechen</Button>
          <Button type="submit" variante="primaer" disabled={!bezug || vorschau.isPending || aendern.isPending}>
            {korrigieren ? "Änderungen speichern" : "Raten und Altbelege prüfen"}</Button>
        </div>
      </form>
      {daten && <div className="flex flex-col gap-3">
        <p className="m-0 text-sm">Jahresbetrag <Betrag wert={Number(daten.jahresbetrag)} waehrung /></p>
        {konflikte.length > 0 && <Hinweis art="fehler">
          Die folgenden belegten Ausgaben passen zu keiner einzelnen Rate. Prüfe diese Ausgaben vor der Anlage.
          <ul>{konflikte.map((a) => <li key={a.id}>{altText(a)}</li>)}</ul>
        </Hinweis>}
        {ratenvorschau.map((r) => {
          const offen = r.altbestand.filter((a) => !Object.entries(wahl).some(([t, id]) => t !== r.termin && id === String(a.id)));
          return <div key={r.termin} className="border-t border-line-soft pt-2 text-sm">
            <strong><Datum iso={r.termin} /> · <Betrag wert={Number(r.betrag)} waehrung /></strong>
            {r.altbestand.length > 0 && <Feld label={`Ausgabe für ${r.termin}`}>
              <Auswahl value={wahl[r.termin] ?? ""} onChange={(e) => setWahl({ ...wahl, [r.termin]: e.target.value })}>
                <option value="">Bitte prüfen und wählen</option>
                <option value="neu">Rate neu anlegen</option>
                {offen.map((a) => <option key={a.id} value={a.id} disabled={!a.uebernehmbar}>{altText(a)}{!a.uebernehmbar && " · nicht als Rate übernehmbar"}</option>)}
              </Auswahl>
            </Feld>}
          </div>;
        })}
        {speichern.isError && <Hinweis art="fehler">{speichern.error.message}</Hinweis>}
        <div className="flex justify-end gap-2">
          <Button variante="leise" disabled={speichern.isPending} onClick={() => {
            setDaten(null); setWahl({}); setAnlageId(neueAnlageId()); speichern.reset(); vorschau.reset();
          }}>Zurück</Button>
          <Button variante="primaer" disabled={speichern.isPending || konflikte.length > 0 || ratenvorschau.some((r) =>
            !wahl[r.termin] && r.altbestand.some((a) => !Object.values(wahl).includes(String(a.id))))} onClick={() => void anlegen()}>Bescheid speichern</Button>
        </div>
      </div>}
    </Dialog>
  );
}

export function GrundsteuerbescheidDialog({ id, schliessen }: { id: number; schliessen: () => void }) {
  const { data: b, isPending, error } = useGrundsteuerbescheid(id);
  const objekte = useImmobilien();
  const einheiten = useEinheiten();
  return (
    <Dialog offen breit titel="Grundsteuerbescheid" beiSchliessen={schliessen}
      aktionen={<Button onClick={schliessen}>Schließen</Button>}>
      {isPending && <Laden />}
      {error && <Hinweis art="fehler">{error.message}</Hinweis>}
      {b && <div className="flex flex-col gap-3 text-sm">
        <div>
          <strong>{objekte.data?.find((o) => o.id === b.immobilie_id)?.name}</strong>
          {" · "}{b.einheit_id ? einheitName(einheiten.data?.find((e) => e.id === b.einheit_id)) : "Gesamtes Objekt"}
          <div>{b.lieferant}{b.referenz && ` · ${b.referenz}`}</div>
          <div>Leistungszeitraum <Datum iso={b.leistung_von} /> bis <Datum iso={b.leistung_bis} /></div>
          {b.dokument_id && <a className="underline" href={dateiUrl(b.dokument_id)} target="_blank" rel="noreferrer">Bescheidbeleg öffnen</a>}
        </div>
        <div className="flex flex-wrap gap-4">
          <span>Jahresbetrag <Betrag wert={Number(b.jahresbetrag)} waehrung /></span>
          <span>Insgesamt offen <Betrag wert={b.raten.reduce((summe, r) => summe + Math.round(Number(r.offen) * 100), 0) / 100} waehrung /></span>
        </div>
        <div className="overflow-x-auto"><table className="w-full min-w-[32rem] border-collapse text-left">
          <thead><tr className="border-b border-line"><th scope="col">Fälligkeit</th><th scope="col">Rate</th><th scope="col">Offen</th><th scope="col">Zahlungsstand</th></tr></thead>
          <tbody>{b.raten.map((r) => <tr key={r.termin} className="border-b border-line-soft">
            <td className="py-2"><Datum iso={r.termin} /></td>
            <td><Betrag wert={r.betrag} waehrung /></td>
            <td><Betrag wert={Number(r.offen)} waehrung /></td>
            <td>
              <span>{r.status === "bezahlt" ? "Bezahlt" : Number(r.offen) < r.betrag ? "Teilbezahlt" : r.faellig ? "Fällig" : "Geplant"}</span>
              <Ratenabgleich rate={r} bescheidId={id} />
            </td>
          </tr>)}</tbody>
        </table></div>
      </div>}
    </Dialog>
  );
}


function Ratenabgleich({ rate, bescheidId }: { rate: Schemas["GrundsteuerRateRead"]; bescheidId: number }) {
  const buchen = useSerieErfassen("einzel", bescheidId);
  const [wahl, setWahl] = useState("");
  const treffer = rate.bankvorschlaege.find((kandidat) => kandidat.vorschlag_hash === wahl);
  return <>
    {rate.bankzahlungen.length > 0 && <ul className="m-0 list-none p-0 text-muted">
      {rate.bankzahlungen.map((z) => <li key={z.umsatz_id}>
        <Datum iso={z.buchungstag} /> · <Betrag wert={Number(z.betrag)} waehrung />
      </li>)}
    </ul>}
    {rate.bankvorschlaege.length > 0 && <div className="my-2 flex flex-col gap-2">
      <Feld label={`Bankumsatz für ${rate.termin}`}>
        <Auswahl value={treffer ? wahl : ""} onChange={(e) => setWahl(e.target.value)}>
          <option value="">Bitte wählen</option>
          {rate.bankvorschlaege.map((z) => <option key={z.umsatz_id} value={z.vorschlag_hash}>
            {z.buchungstag} · {formatEUR(Number(z.rest))} · {z.gegenpartei || z.verwendungszweck || `Umsatz #${z.umsatz_id}`}
          </option>)}
        </Auswahl>
      </Feld>
      {treffer && <div className="text-muted">
        {treffer.verwendungszweck && <div>{treffer.verwendungszweck}</div>}
        {treffer.gruende.join(" · ")}
      </div>}
      <Button groesse="klein" className="self-start" disabled={!treffer || buchen.isPending} onClick={() => {
        if (!treffer) return;
        void buchen.mutateAsync({ zahlungen: [{
          termin: rate.termin, umsatz_id: treffer.umsatz_id, vorschlag_hash: treffer.vorschlag_hash,
        }] }).then(() => setWahl("")).catch(() => undefined);
      }}>Zahlung bestätigen</Button>
    </div>}
    {buchen.isError && <Hinweis art="fehler">{buchen.error.message}</Hinweis>}
  </>;
}
