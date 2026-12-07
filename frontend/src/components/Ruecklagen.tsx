// Rücklagen je Objekt (rechnerisch, später um ein echtes Konto erweiterbar).
import { useState } from "react";
import { Auswahl, Betrag, BetragEingabe, Button, Datum, Dialog, Eingabe, Feld, Hinweis, Panel } from "../design";
import { ZWECKE, useBewegungAnlegen, useBewegungLoeschen, useRuecklageLoeschen, useRuecklageSpeichern, useRuecklagen } from "../api/ruecklagen";
import type { Ruecklage } from "../api/ruecklagen";
import { useAusgaben } from "../api/ausgaben";
import { useEinheiten } from "../api/stammdaten";
import { betragAlsText, heute, parseBetrag } from "../lib/zahlen";

const TYPEN: [string, string][] = [["entnahme", "Entnahme"], ["einlage", "Einlage"], ["korrektur", "Korrektur (±)"]];

/** Wohnfläche als Text: 412,5 → „412,5“, 400 → „400“. */
function flaecheAlsText(wert: number): string {
  return wert.toFixed(2).replace(/0+$/, "").replace(/\.$/, "").replace(".", ",");
}

export function RuecklagenBereich({ immobilieId, einheitId }: { immobilieId: number; einheitId?: number }) {
  const ruecklagen = useRuecklagen(einheitId !== undefined ? undefined : immobilieId, einheitId);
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
                        {ZWECKE.find(([k]) => k === r.zweck)?.[1]} ·{" "}
                        {r.zufuehrung_art === "prozent"
                          ? `${betragAlsText(r.zufuehrung_wert)} % der Soll-Kaltmiete (derzeit ${betragAlsText(r.zufuehrung_aktuell)} €/Monat)`
                          : r.zufuehrung_art === "flaeche"
                            ? `${betragAlsText(r.zufuehrung_wert)} €/m²/Jahr (derzeit ${betragAlsText(r.zufuehrung_aktuell)} €/Monat)`
                            : `${betragAlsText(r.zufuehrung_wert)} €/Monat`}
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

function Detail({ r, bearbeiten }: { r: Ruecklage; bearbeiten: () => void }) {
  const anlegen = useBewegungAnlegen();
  const loeschenB = useBewegungLoeschen();
  const loeschenR = useRuecklageLoeschen();
  const rechnungen = useAusgaben({ immobilie_id: r.immobilie_id });
  const passendeRechnungen = r.einheit_id != null ? (rechnungen.data ?? []).filter((a) => a.einheit_id === r.einheit_id) : rechnungen.data;
  const [w, setW] = useState({ typ: "entnahme", datum: heute(), betrag: "", ausgabe_id: "", notiz: "" });
  const betrag = parseBetrag(w.betrag);
  const fehler = anlegen.error ?? loeschenR.error;
  return (
    <div className="mt-2 flex flex-col gap-3 rounded-lg bg-raised p-3">
      <p className="m-0 text-[13px] text-muted">
        Anfangsbestand <Betrag wert={r.anfangsbestand} waehrung /> ab <Datum iso={r.beginn} /> · Zuführungen bis heute <Betrag wert={r.zufuehrung_gesamt} waehrung />
        {r.konto_bezeichnung ? ` · Konto: ${r.konto_bezeichnung}` : ""}
      </p>
      {r.bewegungen.length ? (
        <ul className="m-0 list-none p-0 text-sm" aria-label={`Bewegungen ${r.name}`}>
          {r.bewegungen.map((b) => (
            <li key={b.id} className="flex items-center justify-between gap-3 border-t border-line-soft py-1">
              <span><Datum iso={b.datum} /> · {TYPEN.find(([k]) => k === b.typ)?.[1]}{b.ausgabe_id ? " · mit Rechnung" : ""}{b.notiz ? ` · ${b.notiz}` : ""}</span>
              <span className="flex items-center gap-2">
                <Betrag wert={b.typ === "entnahme" ? -b.betrag : b.betrag} />
                <Button groesse="klein" variante="leise" aria-label="Bewegung löschen" onClick={() => loeschenB.mutate(b.id)}>×</Button>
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
            <Auswahl value={w.ausgabe_id} onChange={(e) => setW({ ...w, ausgabe_id: e.target.value })} className="max-w-64">
              <option value="">ohne</option>
              {passendeRechnungen?.map((a) => <option key={a.id} value={a.id}>{a.datum} · {a.lieferant || "ohne Lieferant"} · {betragAlsText(a.summe)} €</option>)}
            </Auswahl>
          </Feld>
        ) : null}
        <Feld label="Notiz" hinweis="optional"><Eingabe value={w.notiz} onChange={(e) => setW({ ...w, notiz: e.target.value })} className="w-36" /></Feld>
        <Button disabled={betrag === null || betrag === 0 || anlegen.isPending} onClick={async () => {
          await anlegen.mutateAsync({ id: r.id, body: { typ: w.typ as "entnahme" | "einlage" | "korrektur", datum: w.datum, betrag: betrag ?? 0, ausgabe_id: w.ausgabe_id ? Number(w.ausgabe_id) : null, notiz: w.notiz.trim() || null } }).catch(() => undefined);
          setW({ ...w, betrag: "", ausgabe_id: "", notiz: "" });
        }}>Buchen</Button>
      </div>
      {fehler ? <Hinweis art="fehler">{fehler.message}</Hinweis> : null}
      <div className="flex gap-2">
        <Button groesse="klein" onClick={bearbeiten}>Bearbeiten</Button>
        <Button groesse="klein" variante="gefahr" onClick={() => loeschenR.mutate(r.id)}>Löschen</Button>
      </div>
    </div>
  );
}

function RuecklageDialog({ immobilieId, einheitId, ruecklage: r, schliessen }: { immobilieId: number; einheitId?: number; ruecklage?: Ruecklage; schliessen: () => void }) {
  const speichern = useRuecklageSpeichern();
  const einheiten = useEinheiten();
  const [w, setW] = useState({
    name: r?.name ?? "", zweck: r?.zweck ?? "instandhaltung", zufuehrung_art: r?.zufuehrung_art ?? "betrag",
    zufuehrung_wert: r ? betragAlsText(r.zufuehrung_wert) : "", beginn: r?.beginn ?? heute(), ende: r?.ende ?? "",
    anfangsbestand: r ? betragAlsText(r.anfangsbestand) : "", zielbestand: r?.zielbestand ? betragAlsText(r.zielbestand) : "",
    konto_bezeichnung: r?.konto_bezeichnung ?? "",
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
          immobilie_id: immobilieId, einheit_id: r?.einheit_id ?? einheitId ?? null, name: w.name.trim(), zweck: w.zweck as RuecklageZweck, zufuehrung_art: w.zufuehrung_art as "betrag" | "prozent" | "flaeche",
          zufuehrung_wert: parseBetrag(w.zufuehrung_wert) ?? 0, beginn: w.beginn, ende: w.ende || null, anfangsbestand: parseBetrag(w.anfangsbestand) ?? 0,
          zielbestand: parseBetrag(w.zielbestand), konto_bezeichnung: w.konto_bezeichnung.trim() || null, notiz: r?.notiz ?? null,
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
              <option value="betrag">€ je Monat</option>
              <option value="prozent">% der Soll-Kaltmiete</option>
              <option value="flaeche">€ je m² und Jahr</option>
            </Auswahl>
          </Feld>
          <Feld label={w.zufuehrung_art === "prozent" ? "Prozent" : w.zufuehrung_art === "flaeche" ? "€ je m² und Jahr" : "Betrag je Monat (€)"}>
            <BetragEingabe value={w.zufuehrung_wert} onChange={(e) => setW({ ...w, zufuehrung_wert: e.target.value })} />
          </Feld>
          <Feld label="Beginn"><Eingabe type="date" value={w.beginn} onChange={(e) => setW({ ...w, beginn: e.target.value })} /></Feld>
          <Feld label="Ende" hinweis="optional"><Eingabe type="date" value={w.ende} onChange={(e) => setW({ ...w, ende: e.target.value })} /></Feld>
          <Feld label="Anfangsbestand (€)" hinweis="optional"><BetragEingabe value={w.anfangsbestand} onChange={(e) => setW({ ...w, anfangsbestand: e.target.value })} /></Feld>
          <Feld label="Zielbestand (€)" hinweis="für den Unterdeckungshinweis"><BetragEingabe value={w.zielbestand} onChange={(e) => setW({ ...w, zielbestand: e.target.value })} /></Feld>
        </div>
        {w.zufuehrung_art === "flaeche" ? (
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
