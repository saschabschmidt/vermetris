// Bewertung und Beleihung je Objekt; Bewertungen auch je Einheit, z. B. für eine ETW.
// Mit einheitId nur die Bewertungen dieser Einheit (die Beleihung steht dort im Panel Finanzierung).
import { useState } from "react";
import { Auswahl, Betrag, BetragEingabe, Button, Datum, Eingabe, FehlerAnzeige, Feld, Hinweis, Panel } from "../design";
import { METHODEN, useBewertungAnlegen, useBewertungLoeschen, useBewertungen } from "../api/bewertungen";
import type { BewertungIn } from "../api/bewertungen";
import { usePortfolioKpis } from "../api/portfolio";
import { LtvWert } from "./LtvWert";
import { einheitName, useEinheiten } from "../api/stammdaten";
import { heute, parseBetrag } from "../lib/zahlen";
import { KostenbezugWahl } from "./KostenbezugWahl";
import { bezugEinheit, bezugVorgabe } from "../lib/kostenbezug";

export function BewertungBereich({ immobilieId, einheitId }: { immobilieId: number; einheitId?: number }) {
  const kpis = usePortfolioKpis();
  const k = kpis.data?.pro_objekt.find((o) => o.immobilie_id === immobilieId);
  const alle = useBewertungen(immobilieId);
  const liste = (alle.data ?? []).filter((b) => einheitId === undefined || b.einheit_id === einheitId);
  const objektBewertung = einheitId !== undefined && (alle.data ?? []).some((b) => !b.einheit_id);
  const anlegen = useBewertungAnlegen();
  const loeschen = useBewertungLoeschen();
  const einheiten = (useEinheiten().data ?? []).filter((e) => e.immobilie_id === immobilieId);
  const [w, setW] = useState({ datum: heute(), methode: "gutachten", betrag: "", quelle: "", einheit: "" });
  const einheitText = (id: number | null | undefined) => (id ? einheitName(einheiten.find((e) => e.id === id)) : "ganzes Objekt");
  const betrag = parseBetrag(w.betrag);
  // Nur mit mehreren Einheiten steht die Wahl offen; bei einer einzigen bleibt es bei der Objektbewertung.
  const bezug = einheiten.length > 1 ? w.einheit || bezugVorgabe(einheiten) : "objekt";
  const methodeName = (m: string | null | undefined) => METHODEN.find(([x]) => x === m)?.[1] ?? m ?? "";

  return (
    <Panel titel={einheitId === undefined ? "Bewertung und Beleihung" : "Bewertung"}>
      <div className="flex flex-col gap-3 px-4 pb-4">
        {einheitId === undefined ? <div className="grid grid-cols-[repeat(auto-fit,minmax(150px,1fr))] gap-3 text-sm" aria-label="Beleihung" role="group">
          <div className="flex flex-col gap-0.5">
            <span className="text-[12.5px] text-muted">Wertbasis</span>
            <Betrag wert={k?.wert_basis} waehrung />
            <span className="text-[12px] text-muted">{k?.bewertung_datum ? <>{methodeName(k.bewertung_methode)} vom <Datum iso={k.bewertung_datum} /></> : k?.wert_basis ? "Kaufpreis" : "keine Angabe"}</span>
          </div>
          <div className="flex flex-col gap-0.5"><span className="text-[12.5px] text-muted">Restschuld</span><Betrag wert={k?.restschuld} waehrung /></div>
          <div className="flex flex-col gap-0.5"><span className="text-[12.5px] text-muted">Beleihung (LTV)</span><LtvWert ltv={k?.ltv} quelle={k?.ltv_quelle} details={k?.ltv_details} /></div>
        </div> : null}
        {einheitId === undefined && k?.hinweise.filter((h) => h.includes("Restschuld") || h.includes("Beleihung")).map((h) => <Hinweis key={h} art="warnung">{h}</Hinweis>)}
        {alle.isError ? <FehlerAnzeige fehler={alle.error} erneut={() => alle.refetch()} /> : liste.length ? (
          <ul className="m-0 list-none p-0 text-sm" aria-label="Bewertungen">
            {liste.map((b) => (
              <li key={b.id} className="flex items-center justify-between gap-3 border-t border-line-soft py-1.5">
                <span><Datum iso={b.datum} /> · {einheitId === undefined && einheiten.length > 1 ? <>{einheitText(b.einheit_id)} · </> : null}{methodeName(b.methode)}{b.quelle ? <span className="text-muted"> · {b.quelle}</span> : null}</span>
                <span className="flex items-center gap-2">
                  <Betrag wert={b.betrag} />
                  <Button groesse="klein" variante="leise" aria-label="Bewertung löschen" onClick={() => loeschen.mutate(b.id)}>×</Button>
                </span>
              </li>
            ))}
          </ul>
        ) : <p className="m-0 text-[13px] text-muted">{einheitId === undefined
          ? "Ohne Bewertung gilt der Kaufpreis aus den Erwerben als Wertbasis. Eine Eigentumswohnung lässt sich auch einzeln bewerten."
          : objektBewertung ? "Keine eigene Bewertung erfasst. Als Wertbasis dient der Anteil an der Bewertung des ganzen Objekts."
            : "Ohne eigene Bewertung gilt der Kaufpreis der Einheit als Wertbasis."}</p>}
        <div className="flex flex-wrap items-end gap-2">
          <Feld label="Datum"><Eingabe type="date" value={w.datum} onChange={(e) => setW({ ...w, datum: e.target.value })} /></Feld>
          {einheitId === undefined && einheiten.length > 1 ? (
            <KostenbezugWahl label="Bewertet" einheiten={einheiten} wert={bezug} setzen={(wert) => setW({ ...w, einheit: wert })} />
          ) : null}
          <Feld label="Methode">
            <Auswahl value={w.methode} onChange={(e) => setW({ ...w, methode: e.target.value })}>
              {METHODEN.map(([k2, n]) => <option key={k2} value={k2}>{n}</option>)}
            </Auswahl>
          </Feld>
          <Feld label="Wert (€)"><BetragEingabe value={w.betrag} onChange={(e) => setW({ ...w, betrag: e.target.value })} className="w-32" /></Feld>
          <Feld label="Quelle" hinweis="optional"><Eingabe value={w.quelle} onChange={(e) => setW({ ...w, quelle: e.target.value })} className="w-40" /></Feld>
          <Button disabled={!betrag || betrag <= 0 || (einheitId === undefined && !bezug) || anlegen.isPending} onClick={async () => {
            await anlegen.mutateAsync({ immobilie_id: immobilieId, datum: w.datum, methode: w.methode as BewertungIn["methode"], betrag: betrag ?? 0, quelle: w.quelle.trim() || null, einheit_id: einheitId ?? bezugEinheit(bezug) }).catch(() => undefined);
            setW({ ...w, betrag: "", quelle: "" });
          }}>Bewertung erfassen</Button>
        </div>
        {anlegen.isError ? <Hinweis art="fehler">{anlegen.error.message}</Hinweis> : null}
      </div>
    </Panel>
  );
}
