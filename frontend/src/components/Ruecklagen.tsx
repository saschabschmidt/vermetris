// Rücklagen je Objekt (rechnerisch, später um ein echtes Konto erweiterbar).
import { useState } from "react";
import { Link } from "react-router-dom";
import { Auswahl, Betrag, BetragEingabe, Button, Datum, Dialog, Eingabe, Feld, Hinweis, Panel, Tabelle } from "../design";
import type { Spalte } from "../design";
import { ZWECKE, useBewegungAnlegen, useBewegungLoeschen, useRuecklageLoeschen, useRuecklageSpeichern, useRuecklagen, useStufeAnlegen, useStufeLoeschen } from "../api/ruecklagen";
import type { Ruecklage } from "../api/ruecklagen";
import { useAusgaben } from "../api/ausgaben";
import { einheitName, useEinheiten, useImmobilien } from "../api/stammdaten";
import { formatDatum, formatEUR } from "../design/format";
import { betragAlsText, heute, parseBetrag } from "../lib/zahlen";

const TYPEN: [string, string][] = [["entnahme", "Entnahme"], ["einlage", "Einlage"], ["korrektur", "Korrektur (±)"]];

/** Wohnfläche als Text: 412,5 → „412,5“, 400 → „400“. */
function flaecheAlsText(wert: number): string {
  return wert.toFixed(2).replace(/0+$/, "").replace(/\.$/, "").replace(".", ",");
}

type Art = "betrag" | "prozent" | "flaeche";
const ARTEN: [Art, string, string][] = [["betrag", "€ je Monat", "Betrag je Monat (€)"], ["prozent", "% der Soll-Kaltmiete", "Prozent"], ["flaeche", "€ je m² und Jahr", "€ je m² und Jahr"]];

/** Zuführung in Worten, z. B. „12,00 €/m²/Jahr“. */
function satzText(art: string, wert: number): string {
  return `${betragAlsText(wert)} ${art === "prozent" ? "% der Soll-Kaltmiete" : art === "flaeche" ? "€/m²/Jahr" : "€/Monat"}`;
}

/** Erster Tag des Monats nach dem späteren der beiden Tage. */
function folgemonat(a: string, b: string): string {
  const [jahr, monat] = (a > b ? a : b).split("-").map(Number);
  return monat === 12 ? `${jahr + 1}-01-01` : `${jahr}-${String(monat + 1).padStart(2, "0")}-01`;
}

export function RuecklagenBereich({ immobilieId, einheitId }: { immobilieId: number; einheitId?: number }) {
  const ruecklagen = useRuecklagen(einheitId !== undefined ? undefined : immobilieId, einheitId);
  const einheiten = useEinheiten();
  const [dialog, setDialog] = useState<Ruecklage | "neu" | null>(null);
  const [offenId, setOffenId] = useState<number | null>(null);
  const summe = (ruecklagen.data ?? []).reduce((s, r) => s + r.bestand, 0);
  return (
    <Panel titel="Rücklagen" aktionen={<Button groesse="klein" variante="primaer" onClick={() => setDialog("neu")}>Rücklage anlegen</Button>}>
      <div className="flex flex-col px-4 pb-4">
        {(ruecklagen.data ?? []).length === 0 ? (
          <p className="m-0 text-sm text-muted">Lege Töpfe an, etwa für Instandhaltung, Mietausfall oder Steuern. Der Bestand wird aus der geplanten Zuführung berechnet.</p>
        ) : (
          <>
            <ul className="m-0 list-none p-0" aria-label="Rücklagen">
              {ruecklagen.data?.map((r) => (
                <li key={r.id} className="border-t border-line-soft py-2">
                  <div className="flex items-center justify-between gap-3 text-sm">
                    <button type="button" onClick={() => setOffenId(offenId === r.id ? null : r.id)} className="flex flex-col items-start bg-transparent p-0 text-left text-ink">
                      <span className="font-semibold">{r.name}</span>
                      <span className="text-[12.5px] text-muted">
                        {/* Auf der Objektseite stehen Töpfe mehrerer Einheiten untereinander, oft mit gleichem Namen. */}
                        {einheitId === undefined ? `${r.einheit_id != null ? einheitName(einheiten.data?.find((e) => e.id === r.einheit_id)) : "ganzes Objekt"} · ` : ""}
                        {ZWECKE.find(([k]) => k === r.zweck)?.[1]} ·{" "}
                        {satzText(r.aktuell_art, r.aktuell_wert)}
                        {r.aktuell_art !== "betrag" ? ` (derzeit ${betragAlsText(r.zufuehrung_aktuell)} €/Monat)` : ""}
                        {r.zufuehrung_gebucht ? " · zählt nur gebuchte Einlagen" : ""}
                        {r.zielbestand ? ` · Ziel ${betragAlsText(r.zielbestand)} €` : ""}
                      </span>
                    </button>
                    <Betrag wert={r.bestand} waehrung className={r.hinweise.length ? "text-warn" : ""} />
                  </div>
                  {r.hinweise.map((h) => <div key={h} className="mt-2"><Hinweis art="warnung">{h}</Hinweis></div>)}
                  {offenId === r.id ? <Detail r={r} bearbeiten={() => setDialog(r)} /> : null}
                </li>
              ))}
            </ul>
            <div className="flex justify-between border-t border-line pt-2 text-sm font-semibold"><span>Summe rechnerisch</span><Betrag wert={summe} waehrung /></div>
          </>
        )}
      </div>
      {dialog ? <RuecklageDialog immobilieId={immobilieId} einheitId={einheitId} ruecklage={dialog === "neu" ? undefined : dialog} schliessen={() => setDialog(null)} /> : null}
    </Panel>
  );
}

/** Alle Rücklagen über alle Objekte (Startseite); Buchen und Bearbeiten auf der Seite der Einheit oder des Objekts. */
export function RuecklagenUebersicht({ ruecklagen }: { ruecklagen: Ruecklage[] }) {
  const einheiten = useEinheiten();
  const objekte = useImmobilien();
  const summe = (wert: (r: Ruecklage) => number) => ruecklagen.reduce((s, r) => s + wert(r), 0);
  const zwecke = ZWECKE.map(([k, name]) => ({ name, wert: ruecklagen.filter((r) => r.zweck === k).reduce((s, r) => s + r.bestand, 0), n: ruecklagen.filter((r) => r.zweck === k).length })).filter((z) => z.n);
  const spalten: Spalte<Ruecklage>[] = [
    { kopf: "Rücklage", breite: "minmax(150px, 1.4fr)", zelle: (r) => <span className="flex flex-col">
      <Link to={`${r.einheit_id != null ? `/einheiten/${r.einheit_id}` : `/objekte/${r.immobilie_id}`}#block-ruecklagen-titel`} className="font-semibold text-ink no-underline hover:underline">{r.name}</Link>
      <span className="text-[12.5px] text-muted">{ZWECKE.find(([k]) => k === r.zweck)?.[1]}{r.zufuehrung_gebucht ? " · nur gebuchte Einlagen" : ""}</span>
    </span> },
    { kopf: "Einheit", breite: "minmax(130px, 1.2fr)", zelle: (r) => r.einheit_id != null ? einheitName(einheiten.data?.find((e) => e.id === r.einheit_id)) : <span className="text-muted">ganzes Objekt</span> },
    { kopf: "Objekt", breite: "minmax(130px, 1.2fr)", zelle: (r) => objekte.data?.find((o) => o.id === r.immobilie_id)?.name ?? "" },
    { kopf: "Plan je Monat", breite: "minmax(110px, 0.9fr)", rechts: true, zelle: (r) => <Betrag wert={r.zufuehrung_aktuell} /> },
    { kopf: "Ziel", breite: "minmax(100px, 0.9fr)", rechts: true, zelle: (r) => r.zielbestand ? <Betrag wert={r.zielbestand} /> : <span className="text-muted">–</span> },
    { kopf: "Bestand", breite: "minmax(110px, 0.9fr)", rechts: true, zelle: (r) => <Betrag wert={r.bestand} className={r.bestand < 0 ? "text-warn" : ""} /> },
  ];
  return (
    <Panel titel="Rücklagen">
      <Tabelle spalten={spalten} zeilen={ruecklagen} schluessel={(r) => String(r.id)} mindestbreite={760} />
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-1 border-t border-line px-4 py-2 text-sm" role="group" aria-label="Summe der Rücklagen">
        <span className="text-[13px] text-muted">{zwecke.length > 1 ? zwecke.map((z) => `${z.name} ${formatEUR(z.wert)}`).join(" · ") : ""}</span>
        <span className="flex gap-4 font-semibold">
          <span>Plan je Monat <Betrag wert={summe((r) => r.zufuehrung_aktuell)} waehrung /></span>
          <span>Bestand <Betrag wert={summe((r) => r.bestand)} waehrung /></span>
        </span>
      </div>
    </Panel>
  );
}

function Detail({ r, bearbeiten }: { r: Ruecklage; bearbeiten: () => void }) {
  const anlegen = useBewegungAnlegen();
  const loeschenB = useBewegungLoeschen();
  const loeschenR = useRuecklageLoeschen();
  const loeschenS = useStufeLoeschen();
  const [aendern, setAendern] = useState(false);
  const rechnungen = useAusgaben({ immobilie_id: r.immobilie_id });
  // Alle Töpfe des Objekts: Eine Rechnung kann aus mehreren Töpfen bezahlt werden, aber nur bis zu ihrem Betrag.
  const alleToepfe = useRuecklagen(r.immobilie_id);
  const [zuLoeschen, setZuLoeschen] = useState<"topf" | Ruecklage["bewegungen"][number] | Ruecklage["stufen"][number] | null>(null);
  const offen = (a: { id: number; summe: number }) => Math.round((a.summe - (alleToepfe.data ?? []).flatMap((t) => t.bewegungen)
    .filter((b) => b.ausgabe_id === a.id).reduce((s, b) => s + b.betrag, 0)) * 100) / 100;
  const passendeRechnungen = (rechnungen.data ?? []).filter((a) => (r.einheit_id == null || a.einheit_id === r.einheit_id) && offen(a) > 0);
  const [w, setW] = useState({ typ: "entnahme", datum: heute(), betrag: "", ausgabe_id: "", notiz: "" });
  const betrag = parseBetrag(w.betrag);
  const fehler = anlegen.error ?? loeschenB.error ?? loeschenS.error ?? loeschenR.error;
  return (
    <div className="mt-2 flex flex-col gap-3 rounded-lg bg-raised p-3">
      <p className="m-0 text-[13px] text-muted">
        Anfangsbestand <Betrag wert={r.anfangsbestand} waehrung /> ab <Datum iso={r.beginn} /> ·{" "}
        {r.zufuehrung_gebucht
          ? <>gebuchte Einlagen <Betrag wert={r.einlagen_gesamt} waehrung />, laut Plan bis heute <Betrag wert={r.zufuehrung_gesamt} waehrung /></>
          : <>Zuführungen bis heute <Betrag wert={r.zufuehrung_gesamt} waehrung /></>}
        {r.konto_bezeichnung ? ` · Konto: ${r.konto_bezeichnung}` : ""}
      </p>
      {r.stufen.length ? (
        <ul className="m-0 list-none p-0 text-sm" aria-label={`Zuführungen ${r.name}`}>
          <li className="border-t border-line-soft py-1"><Datum iso={r.beginn} /> · Zuführung {satzText(r.zufuehrung_art, r.zufuehrung_wert)}</li>
          {r.stufen.map((s) => (
            <li key={s.id} className="flex items-center justify-between gap-3 border-t border-line-soft py-1">
              <span><Datum iso={s.gueltig_ab} /> · Zuführung {satzText(s.zufuehrung_art, s.zufuehrung_wert)}</span>
              <Button groesse="klein" variante="leise" aria-label="Geänderte Zuführung löschen" onClick={() => setZuLoeschen(s)}>×</Button>
            </li>
          ))}
        </ul>
      ) : null}
      {r.bewegungen.length ? (
        <ul className="m-0 list-none p-0 text-sm" aria-label={`Bewegungen ${r.name}`}>
          {r.bewegungen.map((b) => (
            <li key={b.id} className="flex items-center justify-between gap-3 border-t border-line-soft py-1">
              <span><Datum iso={b.datum} /> · {TYPEN.find(([k]) => k === b.typ)?.[1]}{b.ausgabe_id ? " · mit Rechnung" : ""}{b.notiz ? ` · ${b.notiz}` : ""}</span>
              <span className="flex items-center gap-2">
                <Betrag wert={b.typ === "entnahme" ? -b.betrag : b.betrag} />
                {b.bankumsatz_id
                  ? <span className="text-[12.5px] text-muted" title="Zum Entfernen die Zuordnung unter „Bankumsätze“ stornieren">Bank</span>
                  : <Button groesse="klein" variante="leise" aria-label="Bewegung löschen" onClick={() => setZuLoeschen(b)}>×</Button>}
              </span>
            </li>
          ))}
        </ul>
      ) : null}
      <div className="flex flex-wrap items-end gap-2">
        <Feld label="Art">
          <Auswahl value={w.typ} onChange={(e) => setW({ ...w, typ: e.target.value, ausgabe_id: "" })}>
            {TYPEN.map(([k, n]) => <option key={k} value={k}>{n}</option>)}
          </Auswahl>
        </Feld>
        <Feld label="Datum"><Eingabe type="date" value={w.datum} onChange={(e) => setW({ ...w, datum: e.target.value })} /></Feld>
        <Feld label="Betrag (€)"><BetragEingabe value={w.betrag} onChange={(e) => setW({ ...w, betrag: e.target.value })} className="w-28" /></Feld>
        {w.typ === "entnahme" ? (
          <Feld label="Rechnung" hinweis="optional">
            <Auswahl value={w.ausgabe_id} className="max-w-64" onChange={(e) => {
              const a = passendeRechnungen.find((x) => String(x.id) === e.target.value);
              setW(a ? { ...w, ausgabe_id: e.target.value, betrag: betragAlsText(offen(a)), datum: a.bezahlt_am ?? a.datum } : { ...w, ausgabe_id: "" });
            }}>
              <option value="">ohne</option>
              {passendeRechnungen.map((a) => <option key={a.id} value={a.id}>{formatDatum(a.datum)} · {a.lieferant || "ohne Lieferant"} · {betragAlsText(offen(a))} €</option>)}
            </Auswahl>
          </Feld>
        ) : null}
        <Feld label="Notiz" hinweis="optional"><Eingabe value={w.notiz} onChange={(e) => setW({ ...w, notiz: e.target.value })} className="w-36" /></Feld>
        <Button disabled={betrag === null || betrag === 0 || anlegen.isPending} onClick={() => {
          anlegen.mutate({ id: r.id, body: { typ: w.typ as "entnahme" | "einlage" | "korrektur", datum: w.datum, betrag: betrag ?? 0, ausgabe_id: w.ausgabe_id ? Number(w.ausgabe_id) : null, notiz: w.notiz.trim() || null } },
            { onSuccess: () => setW({ ...w, betrag: "", ausgabe_id: "", notiz: "" }) });
        }}>Buchen</Button>
      </div>
      {fehler ? <Hinweis art="fehler">{fehler.message}</Hinweis> : null}
      <div className="flex gap-2">
        <Button groesse="klein" onClick={() => setAendern(true)}>Zuführung ändern</Button>
        <Button groesse="klein" onClick={bearbeiten}>Bearbeiten</Button>
        <Button groesse="klein" variante="gefahr" onClick={() => setZuLoeschen("topf")}>Löschen</Button>
      </div>
      {aendern ? <StufeDialog r={r} schliessen={() => setAendern(false)} /> : null}
      <Dialog
        offen={zuLoeschen !== null}
        titel={zuLoeschen === "topf" ? "Rücklage löschen?" : zuLoeschen && "gueltig_ab" in zuLoeschen ? "Geänderte Zuführung löschen?" : "Bewegung löschen?"}
        beiSchliessen={() => setZuLoeschen(null)}
        aktionen={<>
          <Button variante="leise" onClick={() => setZuLoeschen(null)}>Abbrechen</Button>
          <Button variante="gefahr" onClick={() => {
            if (zuLoeschen === "topf") loeschenR.mutate(r.id);
            else if (zuLoeschen && "gueltig_ab" in zuLoeschen) loeschenS.mutate(zuLoeschen.id);
            else if (zuLoeschen) loeschenB.mutate(zuLoeschen.id);
            setZuLoeschen(null);
          }}>Löschen</Button>
        </>}
      >
        {zuLoeschen === "topf" ? `Die Rücklage „${r.name}“ wird gelöscht.`
          : zuLoeschen && "gueltig_ab" in zuLoeschen ? `Ab ${formatDatum(zuLoeschen.gueltig_ab)} gilt wieder die Zuführung davor. Der Bestand wird neu berechnet.`
          : zuLoeschen ? `${TYPEN.find(([k]) => k === zuLoeschen.typ)?.[1]} vom ${formatDatum(zuLoeschen.datum)} über ${betragAlsText(zuLoeschen.betrag)} € wird gelöscht. Eine verknüpfte Rechnung bleibt erhalten.` : null}
      </Dialog>
    </div>
  );
}

function StufeDialog({ r, schliessen }: { r: Ruecklage; schliessen: () => void }) {
  const anlegen = useStufeAnlegen();
  const [w, setW] = useState({ art: r.aktuell_art as Art, wert: "", ab: folgemonat(heute(), r.beginn) });
  const wert = parseBetrag(w.wert);
  return (
    <Dialog offen titel="Zuführung ändern" beiSchliessen={schliessen}>
      <form aria-label="Zuführung ändern" className="flex flex-col gap-3" onSubmit={(e) => {
        e.preventDefault();
        if (wert !== null) anlegen.mutate({ id: r.id, body: { gueltig_ab: w.ab, zufuehrung_art: w.art, zufuehrung_wert: wert } }, { onSuccess: schliessen });
      }}>
        <p className="m-0 text-sm text-muted">Bisher {satzText(r.aktuell_art, r.aktuell_wert)}. Die Monate vor der Änderung bleiben unverändert.</p>
        <div className="grid grid-cols-2 gap-3">
          <Feld label="Zuführung">
            <Auswahl value={w.art} onChange={(e) => setW({ ...w, art: e.target.value as Art })}>
              {ARTEN.map(([k, n]) => <option key={k} value={k}>{n}</option>)}
            </Auswahl>
          </Feld>
          <Feld label={ARTEN.find(([k]) => k === w.art)?.[2] ?? ""}><BetragEingabe value={w.wert} onChange={(e) => setW({ ...w, wert: e.target.value })} /></Feld>
          <Feld label="Gültig ab" hinweis="gilt für den ganzen Monat"><Eingabe type="date" required value={w.ab} onChange={(e) => setW({ ...w, ab: e.target.value })} /></Feld>
        </div>
        {anlegen.isError ? <Hinweis art="fehler">{anlegen.error.message}</Hinweis> : null}
        <div className="flex justify-end gap-2">
          <Button variante="leise" onClick={schliessen}>Abbrechen</Button>
          <Button type="submit" variante="primaer" disabled={wert === null || wert < 0 || anlegen.isPending}>Speichern</Button>
        </div>
      </form>
    </Dialog>
  );
}

function RuecklageDialog({ immobilieId, einheitId, ruecklage: r, schliessen }: { immobilieId: number; einheitId?: number; ruecklage?: Ruecklage; schliessen: () => void }) {
  const speichern = useRuecklageSpeichern();
  const einheiten = useEinheiten();
  const [w, setW] = useState({
    name: r?.name ?? "", zweck: r?.zweck ?? "instandhaltung", zufuehrung_art: r?.zufuehrung_art ?? "betrag",
    zufuehrung_wert: r ? betragAlsText(r.zufuehrung_wert) : "", beginn: r?.beginn ?? heute(), ende: r?.ende ?? "",
    anfangsbestand: r ? betragAlsText(r.anfangsbestand) : "", zielbestand: r?.zielbestand ? betragAlsText(r.zielbestand) : "",
    konto_bezeichnung: r?.konto_bezeichnung ?? "", gebucht: r?.zufuehrung_gebucht ?? false,
  });
  // Wie im Backend: Stellplätze und Garagen haben keine Wohn-/Nutzfläche (Vorschau mit dem
  // heutigen Bestand); beim Bearbeiten zählt die gespeicherte Einheit des Topfs.
  const zielEinheit = r?.einheit_id ?? einheitId;
  const flaecheGesamt = (einheiten.data ?? [])
    .filter((e) => e.immobilie_id === immobilieId && (zielEinheit == null || e.id === zielEinheit)
      && !["stellplatz", "garage"].includes((e.typ ?? "").trim().toLowerCase()))
    .reduce((s, e) => s + (e.flaeche ?? 0), 0);
  const wert = parseBetrag(w.zufuehrung_wert) ?? 0;
  const vorschauMonat = Math.round((flaecheGesamt * wert * 100) / 12) / 100;
  return (
    <Dialog offen titel={r ? "Rücklage bearbeiten" : "Rücklage anlegen"} beiSchliessen={schliessen}>
      <form aria-label="Rücklage" className="flex flex-col gap-3" onSubmit={async (e) => {
        e.preventDefault();
        await speichern.mutateAsync({ id: r?.id, body: {
          immobilie_id: immobilieId, einheit_id: r?.einheit_id ?? einheitId ?? null, name: w.name.trim(), zweck: w.zweck as RuecklageZweck, zufuehrung_art: w.zufuehrung_art as Art,
          zufuehrung_wert: parseBetrag(w.zufuehrung_wert) ?? 0, beginn: w.beginn, ende: w.ende || null, anfangsbestand: parseBetrag(w.anfangsbestand) ?? 0,
          zielbestand: parseBetrag(w.zielbestand), konto_bezeichnung: w.konto_bezeichnung.trim() || null, notiz: r?.notiz ?? null,
          zufuehrung_gebucht: w.gebucht,
        } }).then(schliessen).catch(() => undefined);
      }}>
        <div className="grid grid-cols-2 gap-3">
          <Feld label="Name"><Eingabe value={w.name} onChange={(e) => setW({ ...w, name: e.target.value })} placeholder="z. B. Instandhaltung" /></Feld>
          <Feld label="Zweck">
            <Auswahl value={w.zweck} onChange={(e) => setW({ ...w, zweck: e.target.value })}>
              {ZWECKE.map(([k, n]) => <option key={k} value={k}>{n}</option>)}
            </Auswahl>
          </Feld>
          <Feld label="Zuführung">
            <Auswahl value={w.zufuehrung_art} onChange={(e) => setW({ ...w, zufuehrung_art: e.target.value })}>
              {ARTEN.map(([k, n]) => <option key={k} value={k}>{n}</option>)}
            </Auswahl>
          </Feld>
          <Feld label={ARTEN.find(([k]) => k === w.zufuehrung_art)?.[2] ?? ""}>
            <BetragEingabe value={w.zufuehrung_wert} onChange={(e) => setW({ ...w, zufuehrung_wert: e.target.value })} />
          </Feld>
          <Feld label="Beginn"><Eingabe type="date" value={w.beginn} onChange={(e) => setW({ ...w, beginn: e.target.value })} /></Feld>
          <Feld label="Ende" hinweis="optional"><Eingabe type="date" value={w.ende} onChange={(e) => setW({ ...w, ende: e.target.value })} /></Feld>
          <Feld label="Anfangsbestand (€)" hinweis="optional"><BetragEingabe value={w.anfangsbestand} onChange={(e) => setW({ ...w, anfangsbestand: e.target.value })} /></Feld>
          <Feld label="Zielbestand (€)" hinweis="für den Unterdeckungshinweis"><BetragEingabe value={w.zielbestand} onChange={(e) => setW({ ...w, zielbestand: e.target.value })} /></Feld>
        </div>
        <Feld label="Bestand wächst durch" hinweis={w.gebucht ? "Einlagen von Hand oder aus Bankumsätzen; der Plan dient nur zum Vergleich" : "rechnet jeden Monat die geplante Zuführung hinzu"}>
          <Auswahl value={w.gebucht ? "gebucht" : "plan"} onChange={(e) => setW({ ...w, gebucht: e.target.value === "gebucht" })}>
            <option value="plan">geplante Zuführung</option>
            <option value="gebucht">nur gebuchte Einlagen</option>
          </Auswahl>
        </Feld>
        {r && !w.gebucht && (w.zufuehrung_art !== r.zufuehrung_art || wert !== r.zufuehrung_wert) ? (
          <Hinweis>Diese Zuführung gilt rückwirkend ab Beginn, der Bestand ändert sich. Für einen neuen Betrag ab einem Datum nimm „Zuführung ändern“.</Hinweis>
        ) : null}
        {w.zufuehrung_art === "flaeche" && einheiten.isSuccess ? (
          <p className="m-0 text-sm text-muted" aria-label="Zuführungsvorschau">
            {flaecheAlsText(flaecheGesamt)} m² × {betragAlsText(wert)} € ÷ 12 = {betragAlsText(vorschauMonat)} € je Monat
          </p>
        ) : null}
        <Feld label="Konto" hinweis="optional, nur zur Information"><Eingabe value={w.konto_bezeichnung} onChange={(e) => setW({ ...w, konto_bezeichnung: e.target.value })} placeholder="z. B. Tagesgeld Rücklage" /></Feld>
        {speichern.isError ? <Hinweis art="fehler">{speichern.error.message}</Hinweis> : null}
        <div className="flex justify-end gap-2">
          <Button variante="leise" onClick={schliessen}>Abbrechen</Button>
          <Button type="submit" variante="primaer" disabled={!w.name.trim() || speichern.isPending}>Speichern</Button>
        </div>
      </form>
    </Dialog>
  );
}

type RuecklageZweck = "instandhaltung" | "mietausfall" | "steuern" | "grundsteuer" | "sonstiges";
