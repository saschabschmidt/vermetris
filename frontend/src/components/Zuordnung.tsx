// Zahlung Forderungen zuordnen: Vorschlag prüfen, anpassen, bestätigen.
// Weitere offene Monate und Forderungen anderer Verträge (Sammelzahlung) lassen sich hinzufügen.
import { useEffect, useMemo, useState } from "react";
import { Auswahl, Betrag, BetragEingabe, Button, Datum, Dialog, Feld, Hinweis, Laden, formatEUR } from "../design";
import { monatText, useMietkonto, useVorschlag, useZuordnen } from "../api/mietkonto";
import type { KontoForderung } from "../api/mietkonto";
import { einheitName, parteienTextVertrag, useEinheiten, useMieter, useVertraege } from "../api/stammdaten";
import { betragAlsText, heute, parseBetrag } from "../lib/zahlen";

export type ZuzuordnendeZahlung = { id: number; datum: string; betrag: number; rest: number; mietvertrag_id: number; kommentar?: string | null };

/** `fest`: vom Nutzer eingegeben oder hinzugefügt – beim Ergänzen wird davon nichts abgezogen. */
type Zeile = { forderung_id: number; mietvertrag_id: number; text: string; offen: number; betrag: string; fest: boolean };

// Betriebskostennachforderungen gleicht man an der Abrechnung aus, Zinsen und Kosten laut Titel im Mahnvorgang.
const NICHT_HIER = ["nk_nachforderung", "titelzinsen", "titelkosten"];
const zuordenbar = (f: KontoForderung) => f.offen > 0 && !NICHT_HIER.includes(f.typ);

const cent = (betrag: string) => Math.round((parseBetrag(betrag) ?? 0) * 100);

/** Ergänzt Forderungen. Reicht der freie Rest nicht, geben die unveränderten Vorschläge ab, der letzte zuerst. */
function ergaenzen(zeilen: Zeile[], forderungen: KontoForderung[], vertragId: number, restCent: number): Zeile[] {
  const neue = forderungen.filter((f) => !zeilen.some((z) => z.forderung_id === f.id));
  let frei = Math.max(0, restCent - zeilen.reduce((s, z) => s + cent(z.betrag), 0));
  let fehlt = Math.max(0, neue.reduce((s, f) => s + Math.round(f.offen * 100), 0) - frei);
  const bleibt: Zeile[] = [];
  for (const z of [...zeilen].reverse()) {
    const abgabe = z.fest ? 0 : Math.min(fehlt, cent(z.betrag));
    fehlt -= abgabe;
    frei += abgabe;
    if (abgabe === 0) bleibt.unshift(z);
    else if (cent(z.betrag) > abgabe) bleibt.unshift({ ...z, betrag: betragAlsText((cent(z.betrag) - abgabe) / 100) });
  }
  for (const f of neue) {
    const betrag = Math.min(frei, Math.round(f.offen * 100));
    frei -= betrag;
    bleibt.push({ forderung_id: f.id, mietvertrag_id: vertragId, text: `${monatText(f.monat)} · ${f.bezeichnung}`, offen: f.offen, betrag: betragAlsText(betrag / 100), fest: true });
  }
  return bleibt;
}

export function ZuordnungsDialog({ zahlung, schliessen }: { zahlung: ZuzuordnendeZahlung; schliessen: () => void }) {
  const vorschlag = useVorschlag(zahlung.id);
  const zuordnen = useZuordnen();
  const vertraege = useVertraege();
  const mieter = useMieter();
  const einheiten = useEinheiten();
  const [zeilen, setZeilen] = useState<Zeile[] | null>(null);
  const [weitererVertrag, setWeitererVertrag] = useState<number | null>(null);
  const fremdesKonto = useMietkonto(weitererVertrag);
  // Erst nach dem Vorschlag laden: Beide gleichen vorher die Forderungen des Vertrags ab.
  const eigenesKonto = useMietkonto(vorschlag.data ? zahlung.mietvertrag_id : null);
  const [weitererMonat, setWeitererMonat] = useState("");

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
        fest: false,
      })));
    }
  }, [vorschlag.data, zeilen]);

  const summeCent = useMemo(() => (zeilen ?? []).reduce((s, z) => s + cent(z.betrag), 0), [zeilen]);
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

  const hinzufuegen = (forderungen: KontoForderung[], vertragId: number) =>
    setZeilen((alt) => ergaenzen(alt ?? [], forderungen, vertragId, restCent));

  // Offene Monate des eigenen Vertrags, die noch nicht vollständig in der Liste stehen (neueste zuerst)
  const weitereForderungen = (eigenesKonto.data?.forderungen ?? [])
    .filter((f) => zuordenbar(f) && !(zeilen ?? []).some((z) => z.forderung_id === f.id));
  const weitereMonate = [...new Set(weitereForderungen.map((f) => f.monat))].map((monat) => {
    const forderungen = weitereForderungen.filter((f) => f.monat === monat).sort((x, y) => x.faellig_am.localeCompare(y.faellig_am) || x.id - y.id);
    return { monat, forderungen, offen: forderungen.reduce((s, f) => s + Math.round(f.offen * 100), 0) / 100 };
  });
  const gewaehlterMonat = weitereMonate.find((m) => m.monat === weitererMonat);

  return (
    <Dialog offen titel="Zahlung zuordnen" beiSchliessen={schliessen}>
      <div className="flex flex-col gap-3">
        <p className="m-0 text-sm">
          Zahlung vom <Datum iso={zahlung.datum} /> über <Betrag wert={zahlung.betrag} waehrung />
          {zahlung.rest !== zahlung.betrag ? <> (noch frei: <Betrag wert={zahlung.rest} waehrung />)</> : null}
          {zahlung.kommentar ? <span className="block text-[12.5px] text-muted">Verwendungszweck: {zahlung.kommentar}</span> : null}
        </p>
        <p className="m-0 text-[12.5px] text-muted">
          Vorschlag: zuerst im Verwendungszweck genannte Monate, sonst der laufende Monat, danach die älteste fällige Forderung (§ 366 BGB). Prüfen, anpassen, bestätigen.
        </p>
        {vorschlag.isPending || zeilen === null ? (
          <Laden text="Vorschlag wird berechnet …" />
        ) : zeilen.length === 0 && vorschlag.data?.length ? (
          <p className="m-0 text-sm text-muted">Noch nichts zugeordnet. Wähle unten einen Monat oder lass den Betrag als Guthaben stehen.</p>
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
                    onChange={(e) => setZeilen((alt) => (alt ?? []).map((x, j) => (j === i ? { ...x, betrag: e.target.value, fest: true } : x)))}
                    className="w-28"
                  />
                  <Button groesse="klein" variante="leise" aria-label={`${z.text} entfernen`} onClick={() => setZeilen((alt) => (alt ?? []).filter((_, j) => j !== i))}>×</Button>
                </span>
              </li>
            ))}
          </ul>
        )}

        {zeilen !== null && weitereMonate.length ? (
          <div className="flex flex-col gap-1">
            <div className="flex items-end gap-2">
              <div className="min-w-0 flex-1">
                <Feld label="Anderer offener Monat">
                  <Auswahl value={gewaehlterMonat ? weitererMonat : ""} onChange={(e) => setWeitererMonat(e.target.value)}>
                    <option value="">Bitte wählen</option>
                    {weitereMonate.map((m) => <option key={m.monat} value={m.monat}>{monatText(m.monat)} · offen {formatEUR(m.offen)}</option>)}
                  </Auswahl>
                </Feld>
              </div>
              <Button disabled={!gewaehlterMonat} onClick={() => {
                if (!gewaehlterMonat) return;
                hinzufuegen(gewaehlterMonat.forderungen, zahlung.mietvertrag_id);
                setWeitererMonat("");
              }}>Monat hinzufügen</Button>
            </div>
            <span className="text-[12.5px] text-muted">Reicht der Rest nicht, wird der Vorschlag gekürzt. Selbst eingetragene Beträge bleiben.</span>
          </div>
        ) : null}
        {eigenesKonto.isError ? <Hinweis art="warnung">Die offenen Monate konnten nicht geladen werden: {eigenesKonto.error.message}</Hinweis> : null}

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
              ? fremdesKonto.data.forderungen.filter(zuordenbar).slice(0, 12).map((f) => (
                  <div key={f.id} className="flex items-center justify-between gap-2">
                    <span>{monatText(f.monat)} · {f.bezeichnung} · offen {formatEUR(f.offen)}</span>
                    <Button groesse="klein" onClick={() => hinzufuegen([f], weitererVertrag)}>Hinzufügen</Button>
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
