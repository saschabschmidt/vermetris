import { Mahnverweise } from "./Mahnvorgaenge";
// Mietkonto eines Vertrags: Forderungen je Monat, Zahlungen mit Zuordnungen, Saldo.
import { useState } from "react";
import { Link } from "react-router-dom";
import { Betrag, BetragEingabe, Button, Datum, Dialog, Eingabe, FehlerAnzeige, Feld, Hinweis, Kennzahl, Laden, Panel, StatusAnzeige, formatEUR } from "../design";
import { monatText, useAnKonditionAngleichen, useErlassZuruecknehmen, useForderungserlass, useMietkonto, useMietmonatAendern, useZuordnungLoesen } from "../api/mietkonto";
import type { KontoForderung, KontoZahlung, Mietkonto } from "../api/mietkonto";
import { ZuordnungsDialog } from "./Zuordnung";
import { RueckzahlungenBereich } from "./Mietrueckzahlung";
import { Zahlungsverzug } from "./Zahlungsverzug";
import { StichtagZeile } from "./MietkontoStichtag";
import { forderungTyp } from "../lib/stichtag";
import { betragAlsText, heute, parseBetrag } from "../lib/zahlen";
import type { ZuzuordnendeZahlung } from "./Zuordnung";

function laufenderMonat(konto: Mietkonto): string | null {
  const stichtag = new Date(`${konto.stichtag}T00:00:00`).getTime();
  let beste: { delta: number; faellig: string; monat: string } | null = null;
  for (const f of konto.forderungen) {
    if (f.typ === "anfangssaldo" || f.typ === "nk_nachforderung") continue;
    const delta = Math.abs(new Date(`${f.faellig_am}T00:00:00`).getTime() - stichtag) / 86400000;
    if (delta > 31) continue;
    if (!beste || delta < beste.delta || (delta === beste.delta && f.faellig_am < beste.faellig)) {
      beste = { delta, faellig: f.faellig_am, monat: f.monat };
    }
  }
  if (!beste) return null;
  if (!konto.forderungen.some((f) => f.monat === beste!.monat && f.offen > 0)) return null;
  return beste.monat.slice(0, 7);
}

function MonatAendernDialog({ zahlung, konto, schliessen }: { zahlung: KontoZahlung; konto: Mietkonto; schliessen: () => void }) {
  const aendern = useMietmonatAendern();
  const [monat, setMonat] = useState(
    zahlung.zuordnungen[0]?.monat.slice(0, 7) ?? laufenderMonat(konto) ?? heute().slice(0, 7),
  );
  const monatErster = `${monat}-01`;
  const abloesung = konto.abgeloeste_nk.find((e) => e.monat === monatErster && zahlung.datum > e.wirksam_am);

  return (
    <Dialog offen titel="Monat ändern" beiSchliessen={schliessen} schliessenGesperrt={aendern.isPending}>
      <form className="flex flex-col gap-3" onSubmit={(e) => {
        e.preventDefault();
        if (monat && !aendern.isPending) {
          aendern.mutate({ zahlungId: zahlung.id, mietmonat: monatErster }, { onSuccess: schliessen });
        }
      }}>
        <p className="m-0 text-sm">
          Zahlung vom <Datum iso={zahlung.datum} /> über <Betrag wert={zahlung.betrag} waehrung />
          {zahlung.zuordnungen.length > 0 ? <> · bisher: {zahlung.zuordnungen.map((z) => monatText(z.monat)).join(", ")}</> : null}
        </p>
        <Feld label="Mietmonat">
          <Eingabe type="month" value={monat} onChange={(e) => setMonat(e.target.value)} required />
        </Feld>
        {abloesung ? (
          <Hinweis art="warnung">
            Die Nebenkosten-Vorauszahlung {monatText(abloesung.monat)} ist durch die Betriebskostenabrechnung {abloesung.jahr} abgelöst (Zahlung nach deren Zugang).
          </Hinweis>
        ) : null}
        <p className="m-0 text-[12.5px] text-muted">Kaltmiete und Nebenkosten werden gemeinsam in den gewählten Monat gelegt. Ein Rest, der nicht hineinpasst, bleibt unzugeordnet.</p>
        {aendern.isError ? <Hinweis art="fehler">{aendern.error.message}</Hinweis> : null}
        <div className="flex justify-end gap-2">
          <Button variante="leise" onClick={schliessen}>Abbrechen</Button>
          <Button type="submit" variante="primaer" disabled={!monat || aendern.isPending}>Monat übernehmen</Button>
        </div>
      </form>
    </Dialog>
  );
}

function statusDerForderung(f: KontoForderung, stichtag: string) {
  if (f.offen <= 0) return <StatusAnzeige status={f.erlasse.length || f.abgeloest ? "ausgeglichen" : "bezahlt"} />;
  if (f.faellig_am < stichtag) return <StatusAnzeige status="ueberfaellig" />;
  return f.offen < f.betrag ? <StatusAnzeige status="teilweise" /> : <StatusAnzeige status="offen" />;
}

function ErlassDialog({ forderung, stichtag, schliessen }: { forderung: KontoForderung; stichtag: string; schliessen: () => void }) {
  const [betrag, setBetrag] = useState(betragAlsText(forderung.offen));
  const [datum, setDatum] = useState(stichtag);
  const [grund, setGrund] = useState("");
  const erlassen = useForderungserlass();
  const wert = parseBetrag(betrag);

  return (
    <Dialog offen titel="Forderung erlassen" beiSchliessen={schliessen}>
      <form className="flex flex-col gap-3" onSubmit={(e) => {
        e.preventDefault();
        if (wert && wert > 0 && wert <= forderung.offen && datum && datum <= stichtag && !erlassen.isPending) {
          erlassen.mutate({ id: forderung.id, body: { betrag: wert, wirksam_am: datum, grund: grund.trim() || null } }, { onSuccess: schliessen });
        }
      }}>
        <p className="m-0 text-sm">{monatText(forderung.monat)} · {forderung.bezeichnung} · {formatEUR(forderung.offen)} offen</p>
        <Feld label="Erlassbetrag (€)"><BetragEingabe value={betrag} onChange={(e) => setBetrag(e.target.value)} required /></Feld>
        <Feld label="Wirksam am"><Eingabe type="date" max={stichtag} value={datum} onChange={(e) => setDatum(e.target.value)} required /></Feld>
        <Feld label="Grund" hinweis="optional"><Eingabe maxLength={2000} value={grund} onChange={(e) => setGrund(e.target.value)} /></Feld>
        {erlassen.isError ? <Hinweis art="fehler">{erlassen.error.message}</Hinweis> : null}
        <div className="flex justify-end gap-2">
          <Button variante="leise" onClick={schliessen}>Abbrechen</Button>
          <Button type="submit" variante="primaer" disabled={!wert || wert <= 0 || wert > forderung.offen || !datum || datum > stichtag || erlassen.isPending}>Erlass speichern</Button>
        </div>
      </form>
    </Dialog>
  );
}

type Erlass = KontoForderung["erlasse"][number];

function ErlassRuecknahmeDialog({ erlass, schliessen }: { erlass: Erlass; schliessen: () => void }) {
  const [grund, setGrund] = useState("");
  const zuruecknehmen = useErlassZuruecknehmen();
  const begruendung = grund.trim();
  const grundGueltig = Array.from(begruendung).length >= 5;

  return (
    <Dialog offen titel="Erlass zurücknehmen" beiSchliessen={schliessen}>
      <form className="flex flex-col gap-3" onSubmit={(e) => {
        e.preventDefault();
        if (grundGueltig && !zuruecknehmen.isPending) {
          zuruecknehmen.mutate({ id: erlass.id, grund: begruendung }, { onSuccess: schliessen });
        }
      }}>
        <p className="m-0 text-sm">{formatEUR(erlass.betrag)} erlassen am <Datum iso={erlass.wirksam_am} /></p>
        <Feld label="Stornogrund" hinweis="Mindestens 5 Zeichen">
          <Eingabe value={grund} onChange={(e) => setGrund(e.target.value)} required />
        </Feld>
        {zuruecknehmen.isError ? <Hinweis art="fehler">{zuruecknehmen.error.message}</Hinweis> : null}
        <div className="flex justify-end gap-2">
          <Button variante="leise" onClick={schliessen}>Abbrechen</Button>
          <Button type="submit" variante="primaer" disabled={!grundGueltig || zuruecknehmen.isPending}>Rücknahme bestätigen</Button>
        </div>
      </form>
    </Dialog>
  );
}

export function MietkontoBereich({ vertragId }: { vertragId: number }) {
  const konto = useMietkonto(vertragId);
  const loesen = useZuordnungLoesen();
  const [zuordnen, setZuordnen] = useState<ZuzuordnendeZahlung | null>(null);
  const [erlassId, setErlassId] = useState<number | null>(null);
  const angleichen = useAnKonditionAngleichen();
  const [ruecknahme, setRuecknahme] = useState<Erlass | null>(null);
  const [nurOffene, setNurOffene] = useState(false);
  const [alle, setAlle] = useState(false);
  const [alleZahlungen, setAlleZahlungen] = useState(false);
  const [monatAendern, setMonatAendern] = useState<KontoZahlung | null>(null);

  if (konto.isPending) return <Panel titel="Mietkonto"><Laden /></Panel>;
  if (konto.isError) return <Panel titel="Mietkonto"><FehlerAnzeige fehler={konto.error} erneut={() => konto.refetch()} /></Panel>;
  const k = konto.data;
  // Zahlungen mit freiem Rest bleiben immer sichtbar, sie warten auf eine Zuordnung.
  const zahlungen = alleZahlungen ? k.zahlungen : k.zahlungen.filter((z, i) => i < 6 || z.verfuegbarer_rest > 0);
  const monate = [...new Set(k.forderungen.map((f) => f.monat))];
  const sichtbareMonate = nurOffene
    ? [...new Set(k.forderungen.filter((f) => f.offen > 0).map((f) => f.monat))]
    : alle ? monate : monate.slice(0, 6);
  const saldo = k.summen.saldo;
  const erlassForderung = k.forderungen.find((f) => f.id === erlassId);

  const zahlungZuordnen = (z: KontoZahlung) => setZuordnen({ id: z.id, datum: z.datum, betrag: z.betrag, rest: z.verfuegbarer_rest, mietvertrag_id: z.mietvertrag_id, kommentar: z.kommentar });

  return (
    <Panel titel="Mietkonto" aktionen={<div className="flex gap-4">
      <Link to={`/vertraege/${k.mietvertrag_id}/kontoauszug`} className="text-[13px] text-accent-text underline">Kontoauszug</Link>
      <Link to="/mieten" className="text-[13px] text-accent-text underline">Zahlung in der Mietübersicht buchen</Link>
    </div>}>
      <div className="flex flex-col gap-4 px-4 pb-4">
        <StichtagZeile vertragId={vertragId} />
        <div className="grid grid-cols-[repeat(auto-fit,minmax(160px,1fr))] gap-3">
          <Kennzahl label="Saldo" wert={formatEUR(Math.abs(saldo))} hinweis={saldo > 0 ? "Rückstand" : saldo < 0 ? "Guthaben" : "ausgeglichen"} />
          <Kennzahl label="Offen (fällig)" wert={formatEUR(k.summen.offen_faellig)} />
          {k.summen.erlassen > 0 ? <Kennzahl label="Erlassen (fällige Forderungen)" wert={formatEUR(k.summen.erlassen)} /> : null}
          {!!k.summen.erstattung_offen && <Kennzahl label="Betriebskosten zu erstatten" wert={formatEUR(k.summen.erstattung_offen)} />}
          <Kennzahl label="Nicht zugeordnet" wert={formatEUR(k.summen.guthaben)} hinweis="aus Zahlungen dieses Vertrags" />
        </div>
        {k.hinweise.map((h) => <Hinweis key={h} art="warnung">{h}</Hinweis>)}
        {k.saldo_veraltet.map((s) => (
          <Hinweis key={s.abrechnung_id} art="warnung">
            Betriebskostenabrechnung {s.jahr}: Seit der Übernahme wurden Vorauszahlungen von {formatEUR(s.betrag)} nachträglich zugeordnet – Saldo veraltet, bitte an der Abrechnung korrigieren.{" "}
            <Link to={`/vertraege/${vertragId}?reiter=betriebskosten`} className="underline">Zur Abrechnung</Link>
          </Hinweis>
        ))}

        <Zahlungsverzug vertragId={vertragId} />
        <RueckzahlungenBereich konto={k} />
        <section aria-label="Forderungen" className="flex flex-col">
          <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
            <h3 className="m-0 text-[13px] font-semibold">Forderungen</h3>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={nurOffene} onChange={(e) => setNurOffene(e.target.checked)} />
              Nur offene Monate
            </label>
          </div>
          {monate.length === 0 ? <span className="text-sm text-muted">Noch keine Forderungen – ohne Kondition entsteht kein Soll.</span> : null}
          {nurOffene && monate.length > 0 && sichtbareMonate.length === 0 ? <span className="text-sm text-muted">Keine offenen Forderungen.</span> : null}
          {sichtbareMonate.map((m) => {
            const fs = k.forderungen.filter((f) => f.monat === m);
            return (
              <div key={m} role="group" aria-label={monatText(m)} className="border-t border-line-soft py-2">
                <div className="flex items-center justify-between text-sm">
                  <span className="font-semibold">{monatText(m)}</span>
                  <span className="text-[12.5px] text-muted">fällig <Datum iso={fs[0].faellig_am} /></span>
                </div>
                {fs.map((f) => (
                  <div key={f.id} className="flex flex-col gap-1 py-0.5 text-sm">
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                      <span className="mr-auto text-muted">{f.bezeichnung}{f.tage < f.tage_im_monat ? ` (${f.tage}/${f.tage_im_monat} Tage)` : ""}</span>
                      <Betrag wert={f.betrag} />
                      <Betrag wert={f.offen} className={f.offen > 0 ? "text-warn" : "text-faint"} />
                      {statusDerForderung(f, k.stichtag)}
                      {f.offen > 0 && f.typ !== "nk_nachforderung" ? <Button groesse="klein" variante="leise" onClick={() => setErlassId(f.id)}>Rest erlassen</Button> : null}
                    </div>
                    {!!f.abgeloest && <span className="pl-4 text-[13px] text-muted">Durch Abrechnung abgelöst · {formatEUR(f.abgeloest)}</span>}
                    {f.laut_kondition != null ? <div className="flex flex-wrap items-center gap-x-2 pl-4 text-[13px] text-warn">
                      <span>Laut Kondition {formatEUR(f.laut_kondition)} – gespeichert {formatEUR(f.betrag)}, weil schon Zahlungen daran hängen.</span>
                      <Button groesse="klein" variante="leise" disabled={angleichen.isPending}
                        onClick={() => angleichen.mutate(f.id)}>An Kondition angleichen</Button>
                    </div> : null}
                    {angleichen.isError && angleichen.variables === f.id ? <div className="pl-4"><FehlerAnzeige fehler={angleichen.error} titel="Angleichen nicht möglich" /></div> : null}
                    <Mahnverweise vorgaenge={f.mahnvorgaenge} />
                    {f.passt_zur_kondition === false ? <span className="pl-4 text-[13px] text-warn">
                      Passt zu keiner aktuellen Kondition. Bitte Konditionen prüfen oder die Zahlung mit „Monat ändern“ umlegen.
                    </span> : null}
                    {f.erlasse.map((e) => (
                      <div key={e.id} className="flex flex-wrap items-center justify-between gap-x-2 pl-4 text-[13px] text-muted">
                        <span>{formatEUR(e.betrag)} erlassen am <Datum iso={e.wirksam_am} />{e.grund ? ` · ${e.grund}` : ""}</span>
                        <Button groesse="klein" variante="leise" onClick={() => setRuecknahme(e)}>Erlass zurücknehmen</Button>
                      </div>
                    ))}
                  </div>
                ))}
              </div>
            );
          })}
          {!nurOffene && monate.length > 6 ? (
            <Button groesse="klein" variante="leise" onClick={() => setAlle((a) => !a)} className="self-start">
              {alle ? "Nur die letzten 6 Monate" : `Alle ${monate.length} Monate anzeigen`}
            </Button>
          ) : null}
        </section>

        <section aria-label="Zahlungen" className="flex flex-col">
          <h3 className="m-0 mb-1 text-[13px] font-semibold">Zahlungen</h3>
          {k.zahlungen.length === 0 ? <span className="text-sm text-muted">Noch keine Mietzahlungen.</span> : null}
          {zahlungen.map((z) => (
            <div key={z.id} className="flex flex-col gap-1 border-t border-line-soft py-2 text-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span>
                  <Datum iso={z.datum} /> · <Betrag wert={z.betrag} waehrung />
                  {z.mietvertrag_id !== vertragId ? <span className="text-[12.5px] text-muted"> · Sammelzahlung eines anderen Vertrags</span> : null}
                  {z.kommentar ? <span className="text-[12.5px] text-muted"> · {z.kommentar}</span> : null}
                </span>
                {z.mietvertrag_id === vertragId && !z.art.startsWith("nk_") ? (
                  <span className="flex gap-2">
                    {z.verfuegbarer_rest > 0 ? <Button groesse="klein" variante="primaer" onClick={() => zahlungZuordnen(z)}>{formatEUR(z.verfuegbarer_rest)} zuordnen</Button> : null}
                    {!z.mahnvorgaenge?.length && <Button groesse="klein" variante="leise" onClick={() => setMonatAendern(z)}>Monat ändern</Button>}
                  </span>
                ) : null}
              </div>
              <Mahnverweise vorgaenge={z.mahnvorgaenge} label="Titelbuchung im Mahnvorgang" />
              {z.rest > z.verfuegbarer_rest && <span className="text-muted">
                <Betrag wert={z.rest - z.verfuegbarer_rest} waehrung /> Titelanteil ohne Zuordnung
              </span>}
              {z.zuordnungen.map((zo) => (
                <div key={zo.id} className="flex items-center justify-between pl-4 text-[13px] text-muted">
                  <span>→ {monatText(zo.monat)} · {forderungTyp(zo.typ)}{zo.methode === "vorschlag" ? " (Vorschlag bestätigt)" : ""}</span>
                  <span className="flex items-center gap-2">
                    <Betrag wert={zo.betrag} />
                    {zo.methode !== "betriebskosten" && zo.methode !== "mahnwesen" && <Button groesse="klein" variante="leise" aria-label="Zuordnung lösen" onClick={() => loesen.mutate(zo.id)} disabled={loesen.isPending}>lösen</Button>}
                  </span>
                </div>
              ))}
            </div>
          ))}
          {k.zahlungen.length > zahlungen.length || alleZahlungen ? (
            <Button groesse="klein" variante="leise" onClick={() => setAlleZahlungen((a) => !a)} className="self-start">
              {alleZahlungen ? "Nur die letzten Zahlungen" : `Alle ${k.zahlungen.length} Zahlungen anzeigen`}
            </Button>
          ) : null}
          {loesen.isError ? <Hinweis art="fehler">{loesen.error.message}</Hinweis> : null}
        </section>
      </div>
      {zuordnen ? <ZuordnungsDialog zahlung={zuordnen} schliessen={() => setZuordnen(null)} /> : null}
      {monatAendern ? <MonatAendernDialog zahlung={monatAendern} konto={k} schliessen={() => setMonatAendern(null)} /> : null}
      {erlassForderung ? <ErlassDialog key={erlassForderung.id} forderung={erlassForderung} stichtag={k.stichtag} schliessen={() => setErlassId(null)} /> : null}
      {ruecknahme ? <ErlassRuecknahmeDialog key={ruecknahme.id} erlass={ruecknahme} schliessen={() => setRuecknahme(null)} /> : null}
    </Panel>
  );
}
