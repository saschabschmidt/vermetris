// Nebenkosten eines Erwerbs als Positionen – Schätzung oder Rechnung, Kostenträger,
// steuerlicher Vorschlag und Beleg (eine Rechnung aus den Dokumenten des Erwerbs).
import { useState } from "react";
import { Auswahl, BetragEingabe, Button, Eingabe, formatEUR } from "../design";
import type { Dokument } from "../api/dokumente";
import BelegAuswahl from "./BelegAuswahl";
import { betragAlsText, parseBetrag } from "../lib/zahlen";
import { NK_ARTEN, NK_STEUER, anschaffungsnebenkosten, neuePosition, nkText, steuerVorschlag } from "../lib/erwerb";
import type { PositionEntwurf } from "../lib/erwerb";

type Props = {
  positionen: PositionEntwurf[];
  setPositionen: (p: PositionEntwurf[]) => void;
  kaufpreis: number | null;
  /** Dokumente des Erwerbs; null = Erwerb noch nicht gespeichert */
  belege: Dokument[] | null;
  /** Erwerb, bei dem neu hochgeladene Rechnungen abgelegt werden */
  erwerbId?: number;
  /** Darlehen, denen Finanzierungskosten zugeordnet werden können: [id, Text] */
  darlehen?: [number, string][];
  /** Hinweis bei Einordnung „Finanzierung“, wenn die Darlehenszuordnung nicht hier, sondern später erfolgt */
  darlehenHinweis?: string;
};

export function NebenkostenEditor({ positionen, setPositionen, kaufpreis, belege, erwerbId, darlehen = [], darlehenHinweis }: Props) {
  const [neueArt, setNeueArt] = useState("grunderwerbsteuer");
  const aendern = (schluessel: string, werte: Partial<PositionEntwurf>) =>
    setPositionen(positionen.map((p) => (p.schluessel === schluessel ? { ...p, ...werte } : p)));
  const satzGeaendert = (p: PositionEntwurf, text: string) => {
    const satz = parseBetrag(text);
    const werte: Partial<PositionEntwurf> = { schaetz_satz: text };
    if (satz !== null && kaufpreis) werte.betrag = betragAlsText(Math.round(kaufpreis * satz) / 100);
    aendern(p.schluessel, werte);
  };
  const summe = anschaffungsnebenkosten(positionen);

  return (
    <fieldset className="m-0 flex flex-col gap-2 border-0 p-0" aria-label="Nebenkosten">
      <legend className="mb-1 text-[12.5px] text-muted">Nebenkosten</legend>
      {positionen.length === 0 ? <span className="text-sm text-muted">Noch keine Position. Füge unten die Kosten einzeln hinzu.</span> : null}
      {positionen.map((p) => {
        const name = nkText(p.art);
        return (
          <div key={p.schluessel} role="group" aria-label={`Position ${name}`} className="flex flex-col gap-2 rounded-lg border border-line-soft p-2.5">
            <div className="flex flex-wrap items-end gap-2">
              <span className="min-w-40 flex-1 text-sm font-semibold">{name}</span>
              <label className="flex flex-col gap-1 text-[12px] text-muted">Status
                <Auswahl aria-label={`${name}: Status`} value={p.status} onChange={(e) => aendern(p.schluessel, { status: e.target.value as PositionEntwurf["status"] })}>
                  <option value="rechnung">Rechnung</option>
                  <option value="schaetzung">Schätzung</option>
                </Auswahl>
              </label>
              {p.status === "schaetzung" ? (
                <label className="flex flex-col gap-1 text-[12px] text-muted">% vom Kaufpreis
                  <BetragEingabe aria-label={`${name}: Satz in Prozent`} value={p.schaetz_satz} onChange={(e) => satzGeaendert(p, e.target.value)} className="w-24" placeholder="z. B. 1,5" />
                </label>
              ) : null}
              <label className="flex flex-col gap-1 text-[12px] text-muted">bezahlt am
                <Eingabe type="date" aria-label={`${name}: bezahlt am`} value={p.bezahltAm} onChange={(e) => aendern(p.schluessel, { bezahltAm: e.target.value })} />
              </label>
              <span className="flex flex-col gap-1 text-[12px] text-muted">über Bank
                <span className="text-[13px] text-ink">{formatEUR(p.bankBezahlt)}</span>
              </span>
              <label className="flex flex-col gap-1 text-[12px] text-muted">Betrag (€)
                <BetragEingabe aria-label={`${name}: Betrag`} value={p.betrag} onChange={(e) => aendern(p.schluessel, { betrag: e.target.value })} className="w-32"
                  placeholder={p.traeger === "verkaeufer" ? "optional" : "0,00"} />
              </label>
              <label className="flex flex-col gap-1 text-[12px] text-muted">Trägt
                <Auswahl aria-label={`${name}: Kostenträger`} value={p.traeger} onChange={(e) => aendern(p.schluessel, { traeger: e.target.value as PositionEntwurf["traeger"] })}>
                  <option value="kaeufer">Käufer</option>
                  <option value="verkaeufer">Verkäufer laut Vertrag</option>
                </Auswahl>
              </label>
              <label className="flex flex-col gap-1 text-[12px] text-muted">Steuerlich (Vorschlag)
                <Auswahl aria-label={`${name}: steuerliche Einordnung`} value={p.steuer} onChange={(e) => aendern(p.schluessel, { steuer: e.target.value as PositionEntwurf["steuer"] })}>
                  {NK_STEUER.map(([k, t]) => <option key={k} value={k}>{t}{k === steuerVorschlag(p.art) ? " (Vorschlag)" : ""}</option>)}
                </Auswahl>
              </label>
              <Button groesse="klein" variante="leise" aria-label={`${name} entfernen`} onClick={() => setPositionen(positionen.filter((x) => x.schluessel !== p.schluessel))}>Entfernen</Button>
            </div>
            <div className="flex flex-wrap items-end gap-2">
              <label className="flex min-w-48 flex-1 flex-col gap-1 text-[12px] text-muted">Bezeichnung oder Notiz
                <Eingabe aria-label={`${name}: Bezeichnung`} value={p.bezeichnung} onChange={(e) => aendern(p.schluessel, { bezeichnung: e.target.value })} placeholder="optional" />
              </label>
              {p.steuer === "finanzierung" && darlehen.length ? (
                <label className="flex flex-col gap-1 text-[12px] text-muted">Darlehen
                  <Auswahl aria-label={`${name}: Darlehen`} value={p.darlehen_id ?? ""} onChange={(e) => aendern(p.schluessel, { darlehen_id: e.target.value ? Number(e.target.value) : null })}>
                    <option value="">keinem zugeordnet</option>
                    {darlehen.map(([id, text]) => <option key={id} value={id}>{text}</option>)}
                  </Auswahl>
                </label>
              ) : null}
              {belege ? (
                <div className="flex flex-col gap-1 text-[12px] text-muted">Beleg
                  <BelegAuswahl kompakt label={`${name}: Beleg`} leer="kein Beleg" wert={p.beleg_dokument_id ?? null}
                    setzen={(id) => aendern(p.schluessel, { beleg_dokument_id: id })} dokumente={belege}
                    ziel={erwerbId ? { typ: "erwerb", id: erwerbId, kategorie: "rechnung" } : null} />
                </div>
              ) : (
                <span className="text-[12px] text-muted">Beleg: nach dem Speichern hier auswählen oder direkt hochladen.</span>
              )}
            </div>
            {p.traeger === "verkaeufer" ? <span className="text-[12px] text-muted">Trägt laut Vertrag der Verkäufer: wird dokumentiert, zählt nicht zu deinen Kosten.</span> : null}
            {p.steuer === "finanzierung" && darlehenHinweis ? <span className="text-[12px] text-muted">{darlehenHinweis}</span> : null}
            {p.status === "schaetzung" ? <span className="text-[12px] text-note">Schätzung – bitte durch den Rechnungsbetrag ersetzen, sobald die Rechnung vorliegt.</span> : null}
          </div>
        );
      })}
      <div className="flex flex-wrap items-end justify-between gap-2">
        <span className="flex items-end gap-2">
          <Auswahl aria-label="Art der neuen Position" value={neueArt} onChange={(e) => setNeueArt(e.target.value)}>
            {NK_ARTEN.map(([k, t]) => <option key={k} value={k}>{t}</option>)}
          </Auswahl>
          <Button groesse="klein" onClick={() => setPositionen([...positionen, neuePosition(neueArt)])}>Position hinzufügen</Button>
        </span>
        <span className="text-sm text-muted">Anschaffungsnebenkosten: <span className="font-mono text-ink">{formatEUR(summe)}</span></span>
      </div>
    </fieldset>
  );
}
