// Wirtschaftsplan der WEG je Einheit ab Datum. Beim Speichern schreibt Vermetris die
// monatliche Hausgeld-Serie der Einheit fort (umlagefähig, nicht umlagefähig, Rücklage).
import { useState } from "react";
import type { FormEvent } from "react";
import { useKategorien } from "../api/ausgaben";
import { useBankkonten } from "../api/bank";
import { dateiUrl, useDokumenteAnZielen } from "../api/dokumente";
import { TELEKOMMUNIKATION, WEG_OHNE, euro, useHausgeldSerieWiederherstellen, useWirtschaftsplanLoeschen, useWirtschaftsplanSpeichern } from "../api/weg";
import type { WegAbrechnung, Wirtschaftsplan, WirtschaftsplanIn, useWirtschaftsplaene } from "../api/weg";
import { Auswahl, Betrag, BetragEingabe, Button, Datum, Dialog, Eingabe, FehlerAnzeige, Feld, Hinweis, Laden, formatEUR } from "../design";
import { verschoben } from "../lib/liste";
import { betragAlsText, heute, parseBetrag } from "../lib/zahlen";
import BelegAuswahl from "./BelegAuswahl";
import { PositionVerschieben } from "./PositionVerschieben";
import { WegBuchenKnopf } from "./WegBuchen";

type Zeile = { id: number; kategorie: string; bezeichnung: string; jahresbetrag: string; umlagefaehig: boolean; ist: number | null };
/** Kaufmännisch auf Cent runden wie das Backend (ROUND_HALF_UP, auch bei negativen Beträgen). */
const centRund = (x: number) => Math.sign(x) * Math.round(Math.abs(x) * 100) / 100;

function nachzahlungText(wert: number) {
  return wert > 0 ? `Nachzahlung ${formatEUR(wert)}` : wert < 0 ? `Erstattung ${formatEUR(-wert)}` : "kein Ausgleich";
}

export function WirtschaftsplanListe({ abfrage, bearbeiten }: {
  abfrage: ReturnType<typeof useWirtschaftsplaene>; bearbeiten: (plan: Wirtschaftsplan) => void;
}) {
  const loeschen = useWirtschaftsplanLoeschen();
  const wiederherstellen = useHausgeldSerieWiederherstellen();
  const [frage, setFrage] = useState<Wirtschaftsplan | null>(null);
  if (abfrage.isPending) return <Laden />;
  if (abfrage.isError) return <FehlerAnzeige fehler={abfrage.error} erneut={() => void abfrage.refetch()} />;
  if (!abfrage.data.length) {
    return <p className="m-0 text-sm text-muted">
      Mit einem Wirtschaftsplan legt Vermetris das monatliche Hausgeld als wiederkehrende Ausgabe an, aufgeteilt in umlagefähig,
      nicht umlagefähig und Rücklage. Eine bisherige Hausgeld-Serie der Einheit wird fortgeschrieben.
    </p>;
  }
  return <>
    <ul className="m-0 list-none p-0" aria-label="Wirtschaftspläne">
      {abfrage.data.map((p) => (
        <li key={p.id} className="flex flex-col gap-1 border-t border-line-soft py-2 text-sm">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span className="flex flex-col">
              <span className={p.ersetzt ? "text-muted" : "font-semibold"}>
                ab <Datum iso={p.gueltig_ab} /> · Hausgeld {formatEUR(Number(p.hausgeld_monat))} je Monat
                {p.beschluss_am ? <> · beschlossen am <Datum iso={p.beschluss_am} /></> : null}
                {p.ersetzt ? " · ersetzt durch neueren Beschluss" : null}
              </span>
              <span className="text-[12.5px] text-muted">
                umlagefähig {formatEUR(Number(p.monat.umlagefaehig))} · nicht umlagefähig {formatEUR(Number(p.monat.nicht_umlagefaehig))}
                {" "}· Rücklage {formatEUR(Number(p.monat.ruecklage))}
                {p.serie ? ` · Serie „${p.serie.bezeichnung}“ ab ${p.serie.erster_termin.split("-").reverse().join(".")}` : ""}
              </span>
            </span>
            <span className="flex items-center gap-2">
              {p.dokument_id ? <a className="text-accent-text underline" href={dateiUrl(p.dokument_id)} target="_blank" rel="noreferrer">Beleg</a> : null}
              {!p.ersetzt ? <>
                <Button groesse="klein" onClick={() => bearbeiten(p)}>Bearbeiten</Button>
                <Button groesse="klein" variante="leise" onClick={() => { loeschen.reset(); setFrage(p); }}>Löschen</Button>
              </> : null}
            </span>
          </div>
          {p.ausgleich ? <Hinweis art="info">
            Für {p.ausgleich.monate} {p.ausgleich.monate === 1 ? "Monat" : "Monate"} ab <Datum iso={p.gueltig_ab} /> wurde das Hausgeld schon zum alten Betrag erfasst:
            {" "}{nachzahlungText(Number(p.ausgleich.summe))} (umlagefähig {formatEUR(Number(p.ausgleich.umlagefaehig))},
            nicht umlagefähig {formatEUR(Number(p.ausgleich.nicht_umlagefaehig))}, Rücklage {formatEUR(Number(p.ausgleich.ruecklage))}).
            {" "}<WegBuchenKnopf art="ausgleich" id={p.id} summe={Number(p.ausgleich.summe)} anteile={p.ausgleich} gebucht={p.ausgleich_ausgabe_id != null} />
          </Hinweis> : null}
          {p.serie_fehlt ? <Hinweis art="warnung">
            Die Hausgeld-Serie dieses Plans wurde gelöscht. Vermetris kann sie aus dem Plan neu anlegen und schon erfasste Raten wieder verknüpfen.
            {" "}<Button groesse="klein" disabled={wiederherstellen.isPending} onClick={() => wiederherstellen.mutate(p.id)}>Serie wiederherstellen</Button>
          </Hinweis> : null}
          {wiederherstellen.variables === p.id && wiederherstellen.isError ? <Hinweis art="fehler">{wiederherstellen.error.message}</Hinweis> : null}
          {wiederherstellen.variables === p.id && wiederherstellen.isSuccess && p.serie ? <Hinweis art="erfolg">
            Die Hausgeld-Serie ist wieder angelegt. Bitte Empfänger und Konto unter den wiederkehrenden Kosten prüfen.
          </Hinweis> : null}
          {p.hinweise.map((h) => <Hinweis key={h} art="warnung">{h}</Hinweis>)}
        </li>
      ))}
    </ul>
    {frage ? (
      <Dialog offen titel="Wirtschaftsplan löschen" beiSchliessen={() => setFrage(null)} schliessenGesperrt={loeschen.isPending}
        aktionen={<>
          <Button disabled={loeschen.isPending} onClick={() => setFrage(null)}>Abbrechen</Button>
          <Button variante="gefahr" disabled={loeschen.isPending} onClick={() => loeschen.mutate(frage.id, { onSuccess: () => setFrage(null) })}>Löschen</Button>
        </>}>
        <p className="m-0">Der Plan ab <Datum iso={frage.gueltig_ab} /> und seine Hausgeld-Serie werden gelöscht, die bisherige Serie läuft wieder weiter.
          {frage.fassung > 1 ? " Der ersetzte Plan mit demselben Datum gilt dann wieder." : ""}
          Das geht nur, solange zur neuen Serie noch keine Rate erfasst ist.</p>
        {loeschen.isError ? <Hinweis art="fehler">{loeschen.error.message}</Hinweis> : null}
      </Dialog>
    ) : null}
  </>;
}

export function WirtschaftsplanDialog({ einheitId, immobilieId, plan, plaene, abrechnungen, schliessen }: {
  einheitId: number; immobilieId?: number; plan?: Wirtschaftsplan; plaene: Wirtschaftsplan[]; abrechnungen: WegAbrechnung[]; schliessen: () => void;
}) {
  const letzterPlan = plaene.at(0);
  const kategorien = useKategorien();
  const speichern = useWirtschaftsplanSpeichern();
  const doks = useDokumenteAnZielen([{ typ: "einheit", id: einheitId }, { typ: "immobilie", id: immobilieId ?? 0 }]);
  const dokumente = doks.flatMap((q) => q.data ?? []);
  const [grundlageId, setGrundlageId] = useState<number | null>(plan ? plan.weg_abrechnung_id : abrechnungen[0]?.id ?? null);
  const grundlage = abrechnungen.find((a) => a.id === grundlageId);
  const istJe = (kategorie: string, bezeichnung: string) => {
    const p = grundlage?.positionen.find((x) => x.kategorie === kategorie && x.bezeichnung === bezeichnung);
    return p ? Number(p.anteil) : null;
  };
  const ausGrundlage = (a: WegAbrechnung | undefined): Zeile[] => a
    ? a.positionen.map((p, i) => ({ id: i + 1, kategorie: p.kategorie, bezeichnung: p.bezeichnung, jahresbetrag: "", umlagefaehig: p.umlagefaehig, ist: Number(p.anteil) }))
    : letzterPlan
      ? letzterPlan.positionen.map((p, i) => ({ id: i + 1, kategorie: p.kategorie, bezeichnung: p.bezeichnung, jahresbetrag: euro(p.jahresbetrag), umlagefaehig: p.umlagefaehig, ist: null }))
      : [{ id: 1, kategorie: "", bezeichnung: "", jahresbetrag: "", umlagefaehig: false, ist: null }];
  const [zeilen, setZeilen] = useState<Zeile[]>(() => plan
    ? plan.positionen.map((p, i) => ({ id: i + 1, kategorie: p.kategorie, bezeichnung: p.bezeichnung, jahresbetrag: euro(p.jahresbetrag),
      umlagefaehig: p.umlagefaehig, ist: istJe(p.kategorie, p.bezeichnung) }))
    : ausGrundlage(grundlage));
  const [naechste, setNaechste] = useState(zeilen.length + 1);
  const [kopf, setKopf] = useState({
    gueltig_ab: plan?.gueltig_ab ?? `${Number(heute().slice(0, 4)) + (Number(heute().slice(5, 7)) > 6 ? 1 : 0)}-01-01`,
    beschluss_am: plan?.beschluss_am ?? "", hausgeld_monat: euro(plan?.hausgeld_monat),
    ruecklage_jahr: plan ? euro(plan.ruecklage_jahr) : grundlage?.ruecklage_zufuehrung != null ? euro(grundlage.ruecklage_zufuehrung) : "",
    lieferant: "", bankkonto_id: "", bemerkung: plan?.bemerkung ?? "",
  });
  const konten = useBankkonten(!plan);
  const [beleg, setBeleg] = useState<number | null>(plan?.dokument_id ?? null);
  const [fehler, setFehler] = useState("");
  const auswahl = (kategorien.data?.grund ?? []).filter((k) => !WEG_OHNE.has(k.schluessel));
  const umlegbar = (s: string) => !TELEKOMMUNIKATION.has(s) && !!auswahl.find((k) => k.schluessel === s)?.umlagefaehig;

  const betraege = zeilen.map((z) => parseBetrag(z.jahresbetrag) ?? 0);
  const kosten = betraege.reduce((s, x) => s + x, 0);
  const umlagefaehigJahr = zeilen.reduce((s, z, i) => s + (z.umlagefaehig ? betraege[i] : 0), 0);
  const hausgeld = parseBetrag(kopf.hausgeld_monat);
  const ruecklage = parseBetrag(kopf.ruecklage_jahr) ?? 0;
  const u = centRund(umlagefaehigJahr / 12);
  const r = centRund(ruecklage / 12);
  const n = hausgeld !== null ? centRund(hausgeld - u - r) : null;
  const abweichung = hausgeld !== null ? centRund(hausgeld * 12 - kosten - ruecklage) : null;

  // Neueste zuerst sortiert: Der letzte Treffer ist der nächste Plan nach dem eingegebenen Datum.
  const spaeterer = !plan && kopf.gueltig_ab ? plaene.filter((p) => p.gueltig_ab > kopf.gueltig_ab).at(-1) : undefined;

  const gleicher = !plan ? plaene.find((p) => p.gueltig_ab === kopf.gueltig_ab) : undefined;
  const [ersetzen, setErsetzen] = useState(false);

  const aendern = (id: number, teil: Partial<Zeile>) => { speichern.reset(); setZeilen((alt) => alt.map((z) => z.id === id ? { ...z, ...teil } : z)); };
  const kopfAendern = (teil: Partial<typeof kopf>) => { speichern.reset(); setKopf((k) => ({ ...k, ...teil })); };

  function absenden(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    try {
      const betrag = (text: string, wo: string) => {
        const wert = parseBetrag(text);
        if (wert === null) throw new Error(`${wo}: Bitte den Betrag prüfen.`);
        return wert;
      };
      const body: WirtschaftsplanIn = {
        einheit_id: einheitId, gueltig_ab: kopf.gueltig_ab, beschluss_am: kopf.beschluss_am || null, dokument_id: beleg,
        weg_abrechnung_id: grundlageId, hausgeld_monat: betrag(kopf.hausgeld_monat, "Hausgeld je Monat"),
        ruecklage_jahr: kopf.ruecklage_jahr.trim() ? betrag(kopf.ruecklage_jahr, "Zuführung zur Rücklage") : 0,
        ersetzen: !!gleicher && ersetzen, lieferant: kopf.lieferant.trim() || null, bankkonto_id: Number(kopf.bankkonto_id) || null, bemerkung: kopf.bemerkung.trim() || null,
        positionen: zeilen.map((z, i) => ({
          kategorie: z.kategorie, bezeichnung: z.bezeichnung.trim(), umlagefaehig: z.umlagefaehig,
          jahresbetrag: betrag(z.jahresbetrag, `Position ${i + 1}`),
        })),
      };
      setFehler("");
      speichern.mutate({ id: plan?.id, body }, { onSuccess: schliessen });
    } catch (problem) {
      setFehler(problem instanceof Error ? problem.message : "Bitte die Eingaben prüfen.");
    }
  }

  const zelle = "p-1 align-top";
  return (
    <Dialog offen breit sehrBreit titel={plan ? "Wirtschaftsplan bearbeiten" : "Wirtschaftsplan erfassen"} beiSchliessen={schliessen}
      schliessenGesperrt={speichern.isPending} aktionen={<Button disabled={speichern.isPending} onClick={schliessen}>Abbrechen</Button>}>
      <form className="flex flex-col gap-4" onSubmit={absenden}>
        {!plan ? <p className="m-0 text-sm" role="note">
          Beim Speichern endet die bisherige monatliche Hausgeld-Serie der Einheit, und eine neue Serie mit diesen Anteilen beginnt.
          Schon erfasste Monate bleiben unverändert; für Monate ab dem Gültigkeitsdatum zum alten Betrag weist Vermetris den Ausgleich aus.
        </p> : <Hinweis art="info">
          Bearbeiten ist für Korrekturen gedacht und ergibt keinen Ausgleich. Hat die WEG den Plan neu beschlossen, erfasse ihn mit
          „Wirtschaftsplan erfassen“, auch rückwirkend zum selben Datum.
        </Hinweis>}
        {gleicher ? <Hinweis art="info">
          Ab <Datum iso={gleicher.gueltig_ab} /> gilt schon ein Plan mit {formatEUR(Number(gleicher.hausgeld_monat))} je Monat.
          <label className="mt-2 flex items-start gap-2">
            <input type="checkbox" className="mt-1" required checked={ersetzen} onChange={(e) => { speichern.reset(); setErsetzen(e.target.checked); }} />
            <span>Rückwirkend neu beschlossen: Dieser Plan ersetzt ihn. Der alte Plan und die erfassten Raten bleiben erhalten,
              die Differenz erscheint als Nachzahlung oder Erstattung.</span>
          </label>
        </Hinweis> : null}
        {spaeterer ? <Hinweis art="info">
          Ab <Datum iso={spaeterer.gueltig_ab} /> gilt schon ein späterer Plan. Dieser Plan gilt nur bis dahin, der spätere Plan und seine Hausgeld-Serie bleiben unverändert.
        </Hinweis> : null}
        <fieldset disabled={speichern.isPending} className="m-0 grid min-w-0 gap-3 border-0 p-0 sm:grid-cols-4">
          <Feld label="Gültig ab" hinweis={plan ? "nicht änderbar" : undefined}>
            <Eingabe type="date" required readOnly={!!plan} value={kopf.gueltig_ab} onChange={(e) => kopfAendern({ gueltig_ab: e.target.value })} />
          </Feld>
          <Feld label="Beschlossen am" hinweis="optional"><Eingabe type="date" value={kopf.beschluss_am} onChange={(e) => kopfAendern({ beschluss_am: e.target.value })} /></Feld>
          <Feld label="Hausgeld je Monat (€)" hinweis="laut Beschluss, Anteil der Einheit">
            <BetragEingabe required value={kopf.hausgeld_monat} onChange={(e) => kopfAendern({ hausgeld_monat: e.target.value })} />
          </Feld>
          <Feld label="Zuführung zur Rücklage je Jahr (€)" hinweis={grundlage?.ruecklage_zufuehrung != null ? `laut Abrechnung ${formatEUR(Number(grundlage.ruecklage_zufuehrung))}` : "Anteil der Einheit"}>
            <BetragEingabe value={kopf.ruecklage_jahr} onChange={(e) => kopfAendern({ ruecklage_jahr: e.target.value })} />
          </Feld>
          <Feld label="Grundlage" hinweis="Jahresabrechnung für die Vergleichswerte">
            <Auswahl value={grundlageId ?? ""} disabled={!!plan && !abrechnungen.length} onChange={(e) => {
              const id = Number(e.target.value) || null;
              setGrundlageId(id);
              if (!plan) {
                const neu = ausGrundlage(abrechnungen.find((a) => a.id === id));
                setZeilen(neu);
                setNaechste(neu.length + 1);
              }
            }}>
              <option value="">Keine</option>
              {abrechnungen.map((a) => <option key={a.id} value={a.id}>Jahresabrechnung {a.von.slice(0, 4)}{a.von.slice(0, 4) !== a.bis.slice(0, 4) ? `/${a.bis.slice(0, 4)}` : ""}</option>)}
            </Auswahl>
          </Feld>
          {!plan ? <Feld label="Empfänger" hinweis="nur, wenn es noch keine Hausgeld-Serie gibt">
            <Eingabe maxLength={500} value={kopf.lieferant} onChange={(e) => kopfAendern({ lieferant: e.target.value })} />
          </Feld> : null}
          {!plan ? <Feld label="Konto" hinweis="nur, wenn es noch keine Hausgeld-Serie gibt">
            <Auswahl value={kopf.bankkonto_id} onChange={(e) => kopfAendern({ bankkonto_id: e.target.value })}>
              <option value="">Kein Konto</option>
              {(konten.data ?? []).filter((k) => k.aktiv).map((k) => <option key={k.id} value={k.id}>{k.name}</option>)}
            </Auswahl>
          </Feld> : null}
          <div className="sm:col-span-2"><Feld label="Bemerkung" hinweis="optional">
            <Eingabe maxLength={4000} value={kopf.bemerkung} onChange={(e) => kopfAendern({ bemerkung: e.target.value })} />
          </Feld></div>
          <div className="sm:col-span-4">
            <BelegAuswahl label="Wirtschaftsplan (Beleg)" hinweis="Dokument der Einheit oder des Objekts" leer="Kein Beleg" wert={beleg}
              setzen={(id) => { speichern.reset(); setBeleg(id); }} dokumente={dokumente} ziel={{ typ: "einheit", id: einheitId, kategorie: "abrechnung" }} />
          </div>
        </fieldset>

        <section aria-label="Positionen des Plans" className="flex flex-col gap-2">
          <h3 className="m-0 text-base font-semibold">Kosten laut Plan (Anteil der Einheit je Jahr)</h3>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[760px] border-collapse text-sm">
              <thead><tr className="text-left text-[12.5px] text-muted">
                <th scope="col" className={zelle}><span className="sr-only">Reihenfolge</span></th>
                <th scope="col" className={zelle}>Kostenart</th><th scope="col" className={zelle}>Bezeichnung</th><th scope="col" className={`${zelle} text-right`}>Laut Abrechnung</th>
                <th scope="col" className={zelle}>Plan je Jahr (€)</th><th scope="col" className={zelle}>Umlagefähig</th><th scope="col" className={zelle}><span className="sr-only">Aktion</span></th>
              </tr></thead>
              <tbody>
                {zeilen.map((z, index) => {
                  const nr = index + 1;
                  return (
                    <tr key={z.id} className="border-t border-line-soft">
                      <td className={zelle}><PositionVerschieben name={`Planposition ${nr}`} index={index} anzahl={zeilen.length}
                        verschieben={(delta) => { speichern.reset(); setFehler(""); setZeilen((alt) => verschoben(alt, index, delta)); }} /></td>
                      <td className={zelle}><Auswahl aria-label={`Kostenart Planposition ${nr}`} required value={z.kategorie}
                        onChange={(e) => aendern(z.id, { kategorie: e.target.value, umlagefaehig: umlegbar(e.target.value) })}>
                        <option value="">Bitte wählen</option>
                        {auswahl.map((k) => <option key={k.schluessel} value={k.schluessel}>{k.name}</option>)}
                      </Auswahl></td>
                      <td className={zelle}><Eingabe aria-label={`Bezeichnung Planposition ${nr}`} required maxLength={500} value={z.bezeichnung}
                        onChange={(e) => aendern(z.id, { bezeichnung: e.target.value })} /></td>
                      <td className={`${zelle} text-right tabular-nums`}>{z.ist !== null ? betragAlsText(z.ist) : "–"}</td>
                      <td className={zelle}><BetragEingabe aria-label={`Plan je Jahr Planposition ${nr}`} className="w-32" required value={z.jahresbetrag}
                        onChange={(e) => aendern(z.id, { jahresbetrag: e.target.value })} /></td>
                      <td className={`${zelle} text-center`}><input type="checkbox" aria-label={`Umlagefähig Planposition ${nr}`} checked={z.umlagefaehig}
                        disabled={!!z.kategorie && !umlegbar(z.kategorie)} onChange={(e) => aendern(z.id, { umlagefaehig: e.target.checked })} /></td>
                      <td className={zelle}><Button groesse="klein" variante="leise" aria-label={`Planposition ${nr} entfernen`} disabled={zeilen.length === 1}
                        onClick={() => setZeilen((alt) => alt.filter((x) => x.id !== z.id))}>×</Button></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <Button className="self-start" groesse="klein" onClick={() => {
            setZeilen((alt) => [...alt, { id: naechste, kategorie: "", bezeichnung: "", jahresbetrag: "", umlagefaehig: false, ist: null }]);
            setNaechste(naechste + 1);
          }}>Position hinzufügen</Button>
        </section>

        <dl className="m-0 grid gap-x-6 gap-y-1 text-sm sm:grid-cols-[auto_auto]" aria-label="Hausgeld je Monat">
          <dt className="text-muted">Kosten laut Plan je Jahr</dt><dd className="m-0"><Betrag wert={kosten} waehrung /></dd>
          <dt className="text-muted">umlagefähig je Monat</dt><dd className="m-0"><Betrag wert={u} waehrung /></dd>
          <dt className="text-muted">Rücklage je Monat</dt><dd className="m-0"><Betrag wert={r} waehrung /></dd>
          <dt className="text-muted">nicht umlagefähig je Monat</dt><dd className="m-0">{n !== null ? <Betrag wert={n} waehrung /> : "–"}</dd>
        </dl>
        {n !== null && n < 0 ? <Hinweis art="fehler">Das Hausgeld je Monat ist kleiner als umlagefähige Kosten und Rücklage je Monat.</Hinweis> : null}
        {abweichung !== null && Math.abs(abweichung) >= 1 ? <Hinweis art="warnung">
          Hausgeld × 12 liegt um {formatEUR(Math.abs(abweichung))} {abweichung > 0 ? "über" : "unter"} Kosten und Rücklage laut Plan.
          Der Unterschied steckt im nicht umlagefähigen Anteil.
        </Hinweis> : null}
        {fehler ? <Hinweis art="fehler">{fehler}</Hinweis> : null}
        {speichern.isError ? <Hinweis art="fehler" titel="Nicht gespeichert">{speichern.error.message}</Hinweis> : null}
        <div className="flex justify-end">
          {/* Ohne die Kostenarten sind die Auswahlfelder leer, und der Browser hielte das Speichern an. */}
          <Button type="submit" variante="primaer" disabled={speichern.isPending || kategorien.isPending}>Speichern</Button>
        </div>
      </form>
    </Dialog>
  );
}
