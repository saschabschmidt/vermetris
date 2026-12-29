// Ausgabe bzw. Rechnung erfassen oder bearbeiten, mit mehreren Positionen (z. B. Hausgeld aufgeteilt).
import { useEffect, useState } from "react";
import { Auswahl, Betrag, BetragEingabe, Button, Datum, Dialog, Eingabe, Feld, Hinweis, formatEUR } from "../design";
import { useAusgabeBankvorschlaege, useAusgabeSpeichern, useKategorien } from "../api/ausgaben";
import type { Ausgabe, AusgabeNeu } from "../api/ausgaben";
import { useEinheiten, useImmobilien } from "../api/stammdaten";
import { useDokumente } from "../api/dokumente";
import BelegAuswahl from "./BelegAuswahl";
import { KostenbezugWahl } from "./KostenbezugWahl";
import { bezugAus, bezugEinheit, bezugVorgabe } from "../lib/kostenbezug";
import { betragAlsText, heute, parseBetrag, parseProzent } from "../lib/zahlen";

type Pos = { kategorie: string; eigene: string; betrag: string; umlagefaehig: boolean; text: string };

export type AusgabeVorlage = Partial<AusgabeNeu> & { positionen?: AusgabeNeu["positionen"] };

export function AusgabeDialog({ ausgabe, vorlage, schliessen }: { ausgabe?: Ausgabe; vorlage?: AusgabeVorlage; schliessen: () => void }) {
  const quelle = ausgabe ?? vorlage;
  const kategorien = useKategorien();
  const immobilien = useImmobilien();
  const einheiten = useEinheiten();
  const speichern = useAusgabeSpeichern();
  const [kopf, setKopf] = useState({
    datum: quelle?.datum ?? heute(),
    bezahlt_am: quelle?.bezahlt_am ?? "",
    lieferant: quelle?.lieferant ?? "",
    rechnungsnummer: quelle?.rechnungsnummer ?? "",
    beschreibung: quelle?.beschreibung ?? "",
    immobilie_id: quelle?.immobilie_id ? String(quelle.immobilie_id) : "",
    bezug: ausgabe || vorlage?.einheit_id !== undefined ? bezugAus(quelle?.einheit_id) : "",
    leistung_von: quelle?.leistung_von ?? "",
    leistung_bis: quelle?.leistung_bis ?? "",
    dokument_id: quelle?.dokument_id ? String(quelle.dokument_id) : "",
  });
  // Beim Bearbeiten mit Skonto zeigen die Positionen die Rechnungsbeträge.
  const hatSkonto = (quelle?.skonto ?? 0) > 0;
  // Neue Ausgabe startet im Prozent-Modus; beim Bearbeiten mit gespeichertem Skonto im Euro-Modus mit dem Betrag.
  const [skontoModus, setSkontoModus] = useState<"betrag" | "prozent">(hatSkonto ? "betrag" : "prozent");
  const [skontoText, setSkontoText] = useState(hatSkonto ? betragAlsText(quelle?.skonto) : "");
  // Cent-genauer Betrag (mit der Summe, für die er galt), aus dem die Prozent-Anzeige abgeleitet wurde.
  const [skontoBasis, setSkontoBasis] = useState<{ betrag: number; summe: number } | null>(null);
  const [bankumsatz, setBankumsatz] = useState("");
  const [positionen, setPositionen] = useState<Pos[]>(
    (quelle?.positionen ?? [{ kategorie: "instandhaltung", betrag: 0 }]).map((p: { kategorie: string; eigene_kategorie_id?: number | null; betrag: number; rechnungsbetrag?: number | null; umlagefaehig?: boolean | null; text?: string | null }) => ({
      kategorie: p.kategorie,
      eigene: p.eigene_kategorie_id ? String(p.eigene_kategorie_id) : "",
      betrag: hatSkonto && p.rechnungsbetrag != null ? betragAlsText(p.rechnungsbetrag) : p.betrag ? betragAlsText(p.betrag) : "",
      umlagefaehig: p.umlagefaehig ?? false,
      text: p.text ?? "",
    })),
  );
  const dokumente = useDokumente("immobilie", Number(kopf.immobilie_id) || 0);
  const objektEinheiten = einheiten.data?.filter((e) => String(e.immobilie_id) === kopf.immobilie_id);
  const bezug = kopf.bezug || bezugVorgabe(objektEinheiten);
  const grund = kategorien.data?.grund ?? [];
  const gruppen = [...new Set(grund.map((k) => k.steuergruppe))];
  const summe = positionen.reduce((s, p) => s + (parseBetrag(p.betrag) ?? 0), 0);
  // Prozent ist nur Eingabehilfe; gespeichert wird der Betrag auf Cent gerundet.
  // Kommt der Prozentwert aus einem umgerechneten Euro-Betrag (skontoBasis) und wurde nicht verändert,
  // gilt weiter genau dieser Betrag – sonst würde der gerundete Prozentwert Cents verschieben.
  const skontoBetrag = skontoModus === "prozent"
    ? skontoBasis !== null && skontoBasis.summe === summe
      ? skontoBasis.betrag
      : Math.round(summe * (parseProzent(skontoText) ?? 0) / 100 * 100) / 100
    : parseBetrag(skontoText) ?? 0;
  const zahlbetrag = Math.round((summe - skontoBetrag) * 100) / 100;
  const skontoProzent = skontoModus === "prozent" ? parseProzent(skontoText) : null;
  const skontoProzentText = skontoProzent !== null ? prozentAlsText(skontoProzent) : null;
  // Umschalten rechnet den Wert um: % -> Euro als zuletzt berechneter Betrag, Euro -> Prozent (2 Nachkommastellen).
  const skontoModusWechseln = (ziel: "betrag" | "prozent") => {
    if (ziel === skontoModus) return;
    if (ziel === "betrag") {
      setSkontoText(betragAlsText(skontoBetrag));
      setSkontoBasis(null);
    } else {
      setSkontoBasis(skontoBetrag > 0 ? { betrag: skontoBetrag, summe } : null);
      setSkontoText(summe > 0 && skontoBetrag > 0 ? prozentAlsText(skontoBetrag / summe * 100) : "");
    }
    setSkontoModus(ziel);
  };
  // Passende Bankumsätze: verzögert um 500 ms nach Änderung von Datum, Zahlbetrag, Lieferant oder Rechnungsnummer.
  const abgleichSichtbar = !ausgabe?.bankzugeordnet;
  const [abfrage, setAbfrage] = useState<{ datum: string; zahlbetrag: number; lieferant: string; rechnungsnummer: string; ausgabe_id?: number } | null>(null);
  useEffect(() => {
    if (!abgleichSichtbar || !kopf.datum || !(zahlbetrag > 0)) {
      setAbfrage(null);
      return;
    }
    const t = setTimeout(() => setAbfrage({
      datum: kopf.datum, zahlbetrag, lieferant: kopf.lieferant, rechnungsnummer: kopf.rechnungsnummer, ausgabe_id: ausgabe?.id,
    }), 500);
    return () => clearTimeout(t);
  }, [abgleichSichtbar, kopf.datum, zahlbetrag, kopf.lieferant, kopf.rechnungsnummer, ausgabe?.id]);
  const vorschlaege = useAusgabeBankvorschlaege(abfrage);
  // Gewählten Umsatz zurücksetzen, wenn er nicht mehr in den Vorschlägen steht oder der Bereich ausgeblendet wird.
  useEffect(() => {
    if (!abgleichSichtbar || abfrage === null) {
      setBankumsatz("");
      return;
    }
    if (bankumsatz && vorschlaege.isSuccess && !vorschlaege.data.some((t) => String(t.umsatz_id) === bankumsatz)) {
      setBankumsatz("");
    }
  }, [abgleichSichtbar, abfrage, bankumsatz, vorschlaege.isSuccess, vorschlaege.data]);
  const setze = (feld: keyof typeof kopf, wert: string) => setKopf((k) => ({ ...k, [feld]: wert }));
  const setzePos = (i: number, aenderung: Partial<Pos>) => setPositionen((ps) => ps.map((p, j) => (j === i ? { ...p, ...aenderung } : p)));
  const fehler =
    !kopf.immobilie_id ? "Bitte ein Objekt wählen." :
    !bezug ? "Bitte die Einheit oder das ganze Objekt wählen." :
    positionen.some((p) => !parseBetrag(p.betrag)) ? "Jede Position braucht einen Betrag." :
    skontoBetrag > 0 && positionen.some((p) => (parseBetrag(p.betrag) ?? 0) <= 0) ? "Skonto ist nur bei ausschließlich positiven Positionen möglich." :
    skontoProzent !== null && (skontoProzent <= 0 || skontoProzent >= 100) ? "Skonto in Prozent muss größer als 0 und kleiner als 100 sein." :
    skontoBetrag >= summe && skontoBetrag > 0 ? "Das Skonto muss kleiner als die Rechnungssumme sein." : null;
  const skontoHinweis = skontoModus === "prozent"
    ? (skontoProzent !== null && skontoProzent > 10 ? "ungewöhnlich hoch – Euro gemeint?" : "Prozent nur Eingabehilfe; gespeichert wird der Betrag")
    : "optional, leer = keins";

  const absenden = async () => {
    if (fehler) return;
    const body: AusgabeNeu = {
      datum: kopf.datum,
      bezahlt_am: kopf.bezahlt_am || null,
      lieferant: kopf.lieferant.trim() || null,
      rechnungsnummer: kopf.rechnungsnummer.trim() || null,
      beschreibung: kopf.beschreibung.trim() || null,
      immobilie_id: Number(kopf.immobilie_id),
      einheit_id: bezugEinheit(bezug),
      erwerb_id: quelle?.erwerb_id ?? null,
      leistung_von: kopf.leistung_von || null,
      leistung_bis: kopf.leistung_bis || null,
      dokument_id: kopf.dokument_id ? Number(kopf.dokument_id) : null,
      skonto: Math.round(skontoBetrag * 100) / 100,
      bankumsatz_id: bankumsatz ? Number(bankumsatz) : null,
      positionen: positionen.map((p) => ({
        kategorie: p.kategorie,
        eigene_kategorie_id: p.eigene ? Number(p.eigene) : null,
        betrag: parseBetrag(p.betrag) ?? 0,
        umlagefaehig: p.umlagefaehig,
        text: p.text.trim() || null,
      })),
      ...(vorlage && !ausgabe ? extraFelder(vorlage) : {}),
    };
    try {
      await speichern.mutateAsync({ id: ausgabe?.id, body });
      schliessen();
    } catch {
      // Meldung erscheint unten
    }
  };

  return (
    <Dialog offen titel={ausgabe ? "Ausgabe bearbeiten" : "Ausgabe erfassen"} beiSchliessen={schliessen}>
      <form aria-label="Ausgabe" className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); void absenden(); }}>
        <div className="grid grid-cols-2 gap-3">
          <Feld label="Objekt">
            <Auswahl value={kopf.immobilie_id} onChange={(e) => { setze("immobilie_id", e.target.value); setze("bezug", ""); setze("dokument_id", ""); }}>
              <option value="">Bitte wählen</option>
              {immobilien.data?.map((i) => <option key={i.id} value={i.id}>{i.name}</option>)}
            </Auswahl>
          </Feld>
          <KostenbezugWahl einheiten={objektEinheiten ?? []} wert={bezug} setzen={(wert) => setze("bezug", wert)} gesperrt={!kopf.immobilie_id} />
          <Feld label="Lieferant"><Eingabe value={kopf.lieferant} onChange={(e) => setze("lieferant", e.target.value)} placeholder="z. B. Stadtwerke" /></Feld>
          <Feld label="Rechnungsnummer" hinweis="optional"><Eingabe value={kopf.rechnungsnummer} onChange={(e) => setze("rechnungsnummer", e.target.value)} /></Feld>
          <Feld label="Rechnungsdatum"><Eingabe type="date" value={kopf.datum} onChange={(e) => setze("datum", e.target.value)} /></Feld>
          <Feld label="Bezahlt am" hinweis="leer = noch offen"><Eingabe type="date" value={kopf.bezahlt_am} onChange={(e) => setze("bezahlt_am", e.target.value)} /></Feld>
          <Feld label="Leistung von" hinweis="für Nebenkosten"><Eingabe type="date" value={kopf.leistung_von} onChange={(e) => setze("leistung_von", e.target.value)} /></Feld>
          <Feld label="Leistung bis"><Eingabe type="date" value={kopf.leistung_bis} onChange={(e) => setze("leistung_bis", e.target.value)} /></Feld>
        </div>

        <fieldset className="m-0 flex flex-col gap-2 border-0 p-0">
          <legend className="mb-1 text-[12.5px] text-muted">Positionen</legend>
          {positionen.map((p, i) => (
            <div key={i} className="flex flex-wrap items-end gap-2">
              <Feld label="Kategorie">
                <Auswahl
                  value={p.kategorie}
                  onChange={(e) => setzePos(i, { kategorie: e.target.value, eigene: "", umlagefaehig: grund.find((k) => k.schluessel === e.target.value)?.umlagefaehig ?? false })}
                >
                  {gruppen.map((g) => (
                    <optgroup key={g} label={g}>
                      {grund.filter((k) => k.steuergruppe === g).map((k) => <option key={k.schluessel} value={k.schluessel}>{k.name}</option>)}
                    </optgroup>
                  ))}
                </Auswahl>
              </Feld>
              {kategorien.data?.eigene.some((k) => k.grundkategorie === p.kategorie) ? (
                <Feld label="Unterkategorie">
                  <Auswahl value={p.eigene} onChange={(e) => setzePos(i, { eigene: e.target.value })}>
                    <option value="">–</option>
                    {kategorien.data.eigene.filter((k) => k.grundkategorie === p.kategorie).map((k) => <option key={k.id} value={k.id}>{k.name}</option>)}
                  </Auswahl>
                </Feld>
              ) : null}
              <Feld label="Betrag (€)"><BetragEingabe value={p.betrag} onChange={(e) => setzePos(i, { betrag: e.target.value })} className="w-28" /></Feld>
              <label className="flex items-center gap-1.5 pb-2 text-[13px]">
                <input type="checkbox" checked={p.umlagefaehig} onChange={(e) => setzePos(i, { umlagefaehig: e.target.checked })} /> umlagefähig
              </label>
              {positionen.length > 1 ? (
                <Button groesse="klein" variante="leise" aria-label="Position entfernen" onClick={() => setPositionen((ps) => ps.filter((_, j) => j !== i))}>×</Button>
              ) : null}
            </div>
          ))}
          <div className="flex items-center justify-between">
            <Button groesse="klein" onClick={() => setPositionen((ps) => [...ps, { kategorie: "sonstiges", eigene: "", betrag: "", umlagefaehig: false, text: "" }])}>Position hinzufügen</Button>
            <span className="text-sm">Summe <span className="font-mono">{formatEUR(summe)}</span></span>
          </div>
          <div className="flex flex-wrap items-end gap-3">
            <Feld label="Skonto" hinweis={skontoHinweis}>
              <div className="flex items-center gap-1.5">
                <div className="relative">
                  {skontoModus === "betrag"
                    ? <BetragEingabe value={skontoText} onChange={(e) => setSkontoText(e.target.value)} className="w-28 pr-8" aria-label="Skonto (€)" />
                    : <Eingabe value={skontoText} onChange={(e) => { setSkontoText(e.target.value); setSkontoBasis(null); }} className="w-20 pr-7" placeholder="z. B. 2" aria-label="Skonto (%)" />}
                  <span className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-sm text-muted" aria-hidden="true">{skontoModus === "betrag" ? "€" : "%"}</span>
                </div>
                <div role="group" aria-label="Skonto-Einheit" className="flex gap-1">
                  <Button groesse="klein" variante={skontoModus === "prozent" ? "sekundaer" : "leise"} aria-pressed={skontoModus === "prozent"} onClick={() => skontoModusWechseln("prozent")}>%</Button>
                  <Button groesse="klein" variante={skontoModus === "betrag" ? "sekundaer" : "leise"} aria-pressed={skontoModus === "betrag"} onClick={() => skontoModusWechseln("betrag")}>€</Button>
                </div>
              </div>
            </Feld>
            <span className="pb-2 text-sm text-muted">
              Rechnung <span className="font-mono">{formatEUR(summe)}</span>
              {skontoBetrag > 0 ? <> · Skonto {skontoProzentText !== null ? <><span className="font-mono">{skontoProzentText} %</span> = <span className="font-mono">{formatEUR(skontoBetrag)}</span></> : <span className="font-mono">{formatEUR(skontoBetrag)}</span>} · Zahlbetrag <span className="font-mono">{formatEUR(zahlbetrag)}</span></> : null}
            </span>
          </div>
        </fieldset>

        {abgleichSichtbar ? (
          <fieldset className="m-0 flex flex-col gap-2 border-0 p-0">
            <legend className="mb-1 text-[12.5px] text-muted">Passende Bankumsätze</legend>
            {abfrage && vorschlaege.isPending ? <span className="text-[12.5px] text-muted">Suche läuft …</span> : null}
            {abfrage && vorschlaege.isSuccess && vorschlaege.data.length === 0 ? <span className="text-[12.5px] text-muted">Keine passenden Umsätze.</span> : null}
            {vorschlaege.isError ? <Hinweis art="fehler">{vorschlaege.error.message}</Hinweis> : null}
            <label className="flex items-center gap-1.5 text-[13px]">
              <input type="radio" name="bankumsatz" checked={bankumsatz === ""} onChange={() => setBankumsatz("")} /> Nicht zuordnen
            </label>
            {(vorschlaege.data ?? []).map((t) => (
              <div key={t.umsatz_id} className="flex flex-col gap-1 rounded-lg border border-line px-3 py-2">
                <label className="flex flex-wrap items-center gap-1.5 text-[13px]">
                  <input type="radio" name="bankumsatz" checked={bankumsatz === String(t.umsatz_id)} onChange={() => setBankumsatz(String(t.umsatz_id))} />
                  <span><Datum iso={t.buchungstag} /> · <Betrag wert={t.betrag} waehrung /> · {t.gegenpartei ?? "–"}{t.kontoname ? ` · ${t.kontoname}` : ""}</span>
                </label>
                <span className="text-[12.5px] text-muted">
                  {t.gruende.join(" · ")}{t.verwendungszweck ? ` · ${t.verwendungszweck}` : ""}
                </span>
                {t.rest > zahlbetrag + 0.005 ? <span className="text-[12.5px] text-muted">Teilzuordnung über {formatEUR(zahlbetrag)}</span> : null}
                {t.rest < zahlbetrag - 0.005 && !t.skonto_differenz ? <span className="text-[12.5px] text-muted">Umsatz deckt nur {formatEUR(t.rest)} der Rechnung</span> : null}
                {t.skonto_differenz ? (
                  <Button className="self-start" groesse="klein" variante="leise"
                    onClick={() => { setSkontoModus("betrag"); setSkontoText(betragAlsText(t.skonto_differenz)); setSkontoBasis(null); setBankumsatz(String(t.umsatz_id)); }}>
                    Differenz {formatEUR(t.skonto_differenz)} als Skonto übernehmen
                  </Button>
                ) : null}
              </div>
            ))}
          </fieldset>
        ) : null}

        <div className="grid grid-cols-2 gap-3">
          <BelegAuswahl label="Beleg" hinweis="Dokument des Objekts" leer="kein Beleg" wert={Number(kopf.dokument_id) || null}
            setzen={(id) => setze("dokument_id", id ? String(id) : "")} dokumente={dokumente.data ?? []}
            ziel={{ typ: "immobilie", id: Number(kopf.immobilie_id) || 0, kategorie: "rechnung" }}
            ohneZiel="Zum Hochladen zuerst das Objekt wählen." />
          <Feld label="Beschreibung" hinweis="optional"><Eingabe value={kopf.beschreibung} onChange={(e) => setze("beschreibung", e.target.value)} /></Feld>
        </div>
        {fehler && speichern.isIdle ? <span className="text-[12.5px] text-muted">{fehler}</span> : null}
        {speichern.isError ? <Hinweis art="fehler" titel="Nicht gespeichert">{speichern.error.message}</Hinweis> : null}
        <div className="flex justify-end gap-2">
          <Button variante="leise" onClick={schliessen}>Abbrechen</Button>
          <Button type="submit" variante="primaer" disabled={!!fehler || speichern.isPending}>Speichern</Button>
        </div>
      </form>
    </Dialog>
  );
}

/** Prozent auf 2 Nachkommastellen gerundet, deutsche Schreibweise: 2 -> "2", 1.234 -> "1,23". */
function prozentAlsText(wert: number): string {
  return new Intl.NumberFormat("de-DE", { maximumFractionDigits: 2 }).format(Math.round(wert * 100) / 100);
}

/** Zusatzfelder, die eine Vorlage (z. B. wiederkehrende Kosten, Maßnahme) mitgibt. */
function extraFelder(v: AusgabeVorlage): Partial<AusgabeNeu> {
  const { positionen: _p, ...rest } = v;
  void _p;
  const erlaubt: Record<string, unknown> = {};
  for (const [k, w] of Object.entries(rest)) if (!(k in LEER)) erlaubt[k] = w;
  return erlaubt as Partial<AusgabeNeu>;
}

const LEER: Record<string, true> = {
  datum: true, bezahlt_am: true, lieferant: true, rechnungsnummer: true, beschreibung: true, immobilie_id: true,
  einheit_id: true, erwerb_id: true, leistung_von: true, leistung_bis: true, dokument_id: true,
};
