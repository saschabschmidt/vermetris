// Zahlung Forderungen zuordnen (Entscheidung 3.3): Vorschlag prüfen, anpassen, bestätigen.
// Auch Forderungen anderer Verträge lassen sich hinzufügen (Sammelzahlung).
import { useEffect, useMemo, useState } from "react";
import { Auswahl, Betrag, BetragEingabe, Button, Datum, Dialog, Feld, Hinweis, Laden, formatEUR } from "../design";
import { monatText, useMietkonto, useVorschlag, useZuordnen } from "../api/mietkonto";
import { einheitName, parteienTextVertrag, useEinheiten, useMieter, useVertraege } from "../api/stammdaten";
import { betragAlsText, heute, parseBetrag } from "../lib/zahlen";

export type ZuzuordnendeZahlung = { id: number; datum: string; betrag: number; rest: number; mietvertrag_id: number; kommentar?: string | null };

type Zeile = { forderung_id: number; mietvertrag_id: number; text: string; offen: number; betrag: string };

export function ZuordnungsDialog({ zahlung, schliessen }: { zahlung: ZuzuordnendeZahlung; schliessen: () => void }) {
  const vorschlag = useVorschlag(zahlung.id);
  const zuordnen = useZuordnen();
  const vertraege = useVertraege();
  const mieter = useMieter();
  const einheiten = useEinheiten();
  const [zeilen, setZeilen] = useState<Zeile[] | null>(null);
  const [weitererVertrag, setWeitererVertrag] = useState<number | null>(null);
  const fremdesKonto = useMietkonto(weitererVertrag);

  const h = heute();
  const vertragText = (id: number) => {
    const v = vertraege.data?.find((x) => x.id === id);
    if (!v) return `Vertrag ${id}`;
    // Parteien am heutigen Tag statt mieter_id
    return `${parteienTextVertrag(v, h, mieter.data)} · ${einheitName(einheiten.data?.find((e) => e.id === v.einheit_id))}`;
  };

  useEffect(() => {
    if (vorschlag.data && zeilen === null) {
      setZeilen(vorschlag.data.map((x) => ({
        forderung_id: x.forderung_id,
        mietvertrag_id: x.mietvertrag_id,
        text: `${monatText(x.monat)} · ${x.bezeichnung}`,
        offen: x.offen,
        betrag: betragAlsText(x.betrag),
      })));
    }
  }, [vorschlag.data, zeilen]);

  const summeCent = useMemo(() => (zeilen ?? []).reduce((s, z) => s + Math.round((parseBetrag(z.betrag) ?? 0) * 100), 0), [zeilen]);
  const restCent = Math.round(zahlung.rest * 100);
  const fehler = (zeilen ?? []).find((z) => (parseBetrag(z.betrag) ?? 0) > z.offen + 0.004)
    ? "Ein Betrag ist höher als der offene Betrag der Forderung."
    : summeCent > restCent
      ? `Zusammen ${formatEUR(summeCent / 100)}, die Zahlung hat aber nur ${formatEUR(zahlung.rest)} frei.`
      : null;
  const unveraendert = vorschlag.data !== undefined && zeilen !== null && zeilen.length === vorschlag.data.length &&
    zeilen.every((z, i) => z.forderung_id === vorschlag.data![i].forderung_id && parseBetrag(z.betrag) === vorschlag.data![i].betrag);

  const absenden = async () => {
    const positionen = (zeilen ?? [])
      .map((z) => ({ forderung_id: z.forderung_id, betrag: parseBetrag(z.betrag) ?? 0 }))
      .filter((p) => p.betrag > 0);
    if (!positionen.length) return;
    await zuordnen.mutateAsync({ zahlungId: zahlung.id, positionen, methode: unveraendert ? "vorschlag" : "manuell" }).then(schliessen).catch(() => undefined);
  };

  const hinzufuegen = (f: { id: number; monat: string; bezeichnung: string; offen: number }, vertragId: number) => {
    setZeilen((alt) => {
      const liste = alt ?? [];
      if (liste.some((z) => z.forderung_id === f.id)) return liste;
      const frei = Math.max(0, restCent - liste.reduce((s, z) => s + Math.round((parseBetrag(z.betrag) ?? 0) * 100), 0));
      return [...liste, { forderung_id: f.id, mietvertrag_id: vertragId, text: `${monatText(f.monat)} · ${f.bezeichnung}`, offen: f.offen, betrag: betragAlsText(Math.min(f.offen * 100, frei) / 100) }];
    });
  };

  return (
    <Dialog offen titel="Zahlung zuordnen" beiSchliessen={schliessen}>
      <div className="flex flex-col gap-3">
        <p className="m-0 text-sm">
          Zahlung vom <Datum iso={zahlung.datum} /> über <Betrag wert={zahlung.betrag} waehrung />
          {zahlung.rest !== zahlung.betrag ? <> (noch frei: <Betrag wert={zahlung.rest} waehrung />)</> : null}
          {zahlung.kommentar ? <span className="block text-[12.5px] text-muted">Verwendungszweck: {zahlung.kommentar}</span> : null}
        </p>
        <p className="m-0 text-[12.5px] text-muted">
          Vorschlag: zuerst im Verwendungszweck genannte Monate, sonst die älteste fällige Forderung (§ 366 BGB). Prüfen, anpassen, bestätigen.
        </p>
        {vorschlag.isPending || zeilen === null ? (
          <Laden text="Vorschlag wird berechnet …" />
        ) : zeilen.length === 0 ? (
          <Hinweis art="info">Für diesen Vertrag ist keine Forderung offen. Der Betrag bleibt als Guthaben stehen oder du ordnest ihn einem anderen Vertrag zu.</Hinweis>
        ) : (
          <ul className="m-0 flex list-none flex-col gap-2 p-0" aria-label="Zuordnungen">
            {zeilen.map((z, i) => (
              <li key={z.forderung_id} className="flex items-end justify-between gap-3 text-sm">
                <span className="flex flex-col">
                  <span>{z.text}</span>
                  <span className="text-[12.5px] text-muted">
                    {z.mietvertrag_id !== zahlung.mietvertrag_id ? `${vertragText(z.mietvertrag_id)} · ` : ""}offen {formatEUR(z.offen)}
                  </span>
                </span>
                <span className="flex items-end gap-1">
                  <BetragEingabe
                    aria-label={`Betrag für ${z.text}`}
                    value={z.betrag}
                    onChange={(e) => setZeilen((alt) => (alt ?? []).map((x, j) => (j === i ? { ...x, betrag: e.target.value } : x)))}
                    className="w-28"
                  />
                  <Button groesse="klein" variante="leise" aria-label={`${z.text} entfernen`} onClick={() => setZeilen((alt) => (alt ?? []).filter((_, j) => j !== i))}>×</Button>
                </span>
              </li>
            ))}
          </ul>
        )}

        <details className="text-sm">
          <summary className="cursor-pointer text-muted">Forderung eines anderen Vertrags hinzufügen (Sammelzahlung)</summary>
          <div className="mt-2 flex flex-col gap-2">
            <Feld label="Vertrag">
              <Auswahl value={weitererVertrag ?? ""} onChange={(e) => setWeitererVertrag(e.target.value ? Number(e.target.value) : null)}>
                <option value="">Bitte wählen</option>
                {vertraege.data?.filter((v) => v.id !== zahlung.mietvertrag_id).map((v) => <option key={v.id} value={v.id}>{vertragText(v.id)}</option>)}
              </Auswahl>
            </Feld>
            {weitererVertrag !== null && fremdesKonto.data
              ? fremdesKonto.data.forderungen.filter((f) => f.offen > 0 && f.typ !== "nk_nachforderung").slice(0, 12).map((f) => (
                  <div key={f.id} className="flex items-center justify-between gap-2">
                    <span>{monatText(f.monat)} · {f.bezeichnung} · offen {formatEUR(f.offen)}</span>
                    <Button groesse="klein" onClick={() => hinzufuegen(f, weitererVertrag)}>Hinzufügen</Button>
                  </div>
                ))
              : null}
          </div>
        </details>

        <div className="flex items-center justify-between text-sm">
          <span>Zugeordnet: <Betrag wert={summeCent / 100} waehrung /></span>
          <span className="text-muted">Rest als Guthaben: <Betrag wert={Math.max(0, restCent - summeCent) / 100} waehrung /></span>
        </div>
        {fehler ? <Hinweis art="fehler">{fehler}</Hinweis> : null}
        {zuordnen.isError ? <Hinweis art="fehler" titel="Nicht gespeichert">{zuordnen.error.message}</Hinweis> : null}
        <div className="flex justify-end gap-2">
          <Button variante="leise" onClick={schliessen}>Abbrechen</Button>
          <Button variante="primaer" disabled={!!fehler || summeCent === 0 || zuordnen.isPending} onClick={absenden}>Zuordnung bestätigen</Button>
        </div>
      </div>
    </Dialog>
  );
}
