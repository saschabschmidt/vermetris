import { useState } from "react";
import { Link } from "react-router-dom";
import type { Mietkonto } from "../api/mietkonto";
import { useRueckzahlungErfassen, useRueckzahlungGuthaben, useRueckzahlungStornieren } from "../api/mietkonto";
import { Betrag, BetragEingabe, Button, Datum, Dialog, Eingabe, FehlerAnzeige, Feld, formatEUR } from "../design";
import { betragAlsText, heute, parseBetrag } from "../lib/zahlen";

export function RueckzahlungDialog({ vertragId, vorgangId, hoechstens, tag, schliessen }: {
  vertragId: number; vorgangId?: number; hoechstens: number; tag?: string; schliessen: () => void;
}) {
  const [datum, setDatum] = useState(tag && tag <= heute() ? tag : heute());
  const [eingabe, setBetrag] = useState<string | null>(null);
  const erfassen = useRueckzahlungErfassen(vertragId);
  const guthaben = useRueckzahlungGuthaben(vertragId, datum);
  const maximum = Math.min(hoechstens, guthaben.data ?? 0);
  // Vorbelegt mit dem rückzahlbaren Betrag: höchstens das freie Guthaben im Mietkonto
  const betrag = eingabe ?? (guthaben.data == null ? "" : betragAlsText(maximum));
  const wert = parseBetrag(betrag);
  const gueltig = wert != null && wert > 0 && wert <= maximum;

  return <Dialog offen titel="Rückzahlung an den Mieter erfassen" beiSchliessen={schliessen} schliessenGesperrt={erfassen.isPending}>
    <form className="grid gap-3" onSubmit={e => {
      e.preventDefault();
      if (!gueltig || erfassen.isPending) return;
      const daten = new FormData(e.currentTarget);
      erfassen.mutate({ datum, betrag: wert, grund: String(daten.get("grund") ?? "").trim(), mahnvorgang_id: vorgangId },
        { onSuccess: schliessen });
    }}>
      <Feld label="Ausgezahlt am"><Eingabe type="date" required max={heute()} value={datum} onChange={e => setDatum(e.target.value)} /></Feld>
      <Feld label="Betrag (€)" hinweis={guthaben.data == null ? undefined : maximum < hoechstens
        ? `Rückzahlbar ${formatEUR(maximum)} (freies Guthaben im Mietkonto)` : `Rückzahlbar ${formatEUR(maximum)}`}>
        <BetragEingabe required value={betrag} onChange={e => setBetrag(e.target.value)} />
      </Feld>
      <Feld label="Grund"><Eingabe name="grund" required maxLength={2000} defaultValue={vorgangId ? "Überzahlung im Mahnvorgang" : ""} /></Feld>
      {guthaben.isError && <FehlerAnzeige fehler={guthaben.error} />}
      {erfassen.isError && <FehlerAnzeige fehler={erfassen.error} />}
      <Button className="justify-self-end" type="submit" variante="primaer" disabled={!gueltig || erfassen.isPending}>Rückzahlung speichern</Button>
    </form>
  </Dialog>;
}

function RueckzahlungStornieren({ id, schliessen }: { id: number; schliessen: () => void }) {
  const storno = useRueckzahlungStornieren(id);
  return <Dialog offen titel="Rückzahlung stornieren" beiSchliessen={schliessen} schliessenGesperrt={storno.isPending}>
    <form className="grid gap-3" onSubmit={e => {
      e.preventDefault();
      const grund = String(new FormData(e.currentTarget).get("grund") ?? "").trim();
      storno.mutate(grund, { onSuccess: schliessen });
    }}>
      <Feld label="Stornogrund"><Eingabe name="grund" minLength={5} maxLength={2000} required /></Feld>
      {storno.isError && <FehlerAnzeige fehler={storno.error} />}
      <Button className="justify-self-end" type="submit" variante="gefahr" disabled={storno.isPending}>Rückzahlung stornieren</Button>
    </form>
  </Dialog>;
}

export function RueckzahlungenBereich({ konto }: { konto: Mietkonto }) {
  const [dialog, setDialog] = useState(false);
  const [storno, setStorno] = useState<number | null>(null);
  if (!konto.rueckzahlbares_guthaben && !konto.rueckzahlungen?.length) return null;
  return <section aria-label="Rückzahlungen" className="grid gap-2 text-sm">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="m-0 text-[13px] font-semibold">Rückzahlungen an Mieter</h3>
      {konto.rueckzahlbares_guthaben > 0 && <Button groesse="klein" onClick={() => setDialog(true)}>Rückzahlung erfassen</Button>}
    </div>
    {konto.rueckzahlungen?.map(r => <div key={r.id} className="flex flex-wrap items-center justify-between gap-2 border-t border-line-soft py-2">
      <span><Datum iso={r.datum} /> · <Betrag wert={Number(r.betrag)} waehrung /> · {r.grund}
        {r.mahnvorgang_id && <> · <Link className="text-accent-text underline" to={`/mahnwesen/vorgaenge/${r.mahnvorgang_id}`}>Mahnvorgang</Link></>}
      </span>
      {r.bank_zuordnung_id != null
        ? <span className="text-muted">Im Bankabgleich stornieren</span>
        : <Button groesse="klein" variante="leise" onClick={() => setStorno(r.id)}>Stornieren</Button>}
    </div>)}
    {dialog && <RueckzahlungDialog vertragId={konto.mietvertrag_id} hoechstens={konto.rueckzahlbares_guthaben} schliessen={() => setDialog(false)} />}
    {storno != null && <RueckzahlungStornieren id={storno} schliessen={() => setStorno(null)} />}
  </section>;
}
