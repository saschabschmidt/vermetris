// Bankumsatz zuordnen: ganz oder in Anteilen, immer bestätigt; Korrektur nur per Storno mit Grund.
import { useState } from "react";
import { useQueries, useQuery } from "@tanstack/react-query";
import { Auswahl, Betrag, BetragEingabe, Button, Datum, Dialog, Eingabe, Feld, Hinweis, Laden } from "../design";
import { ENTGELT_GRUNDLAGEN, ZIELE, useBankBelegvorschlaege, useBankentgeltHinweise, useBankMietmonatAendern, useBankStornieren, useBankVorschlaege, useBankZuordnen, useBankumsatz, useBankumsaetze, useBankkonten, zielText } from "../api/bank";
import type { BankAnteilIn, BankBelegvorschlag, Bankkonto, BankVorschlag, BankZiel, MietzahlungVorschau } from "../api/bank";
import { umfangText, useBetriebskosten } from "../api/betriebskosten";
import { monatText, useMietkonto, useRueckzahlungGuthaben } from "../api/mietkonto";
import { useAusgabengruppen } from "../api/ausgabengruppen";
import { useAusgaben, useKategorien } from "../api/ausgaben";
import type { Ausgabe } from "../api/ausgaben";
import { useDokumente } from "../api/dokumente";
import { AusgabeDialog } from "./AusgabeDialog";
import { AusgabengruppeDialog } from "./AusgabengruppeDialog";
import BelegAuswahl from "./BelegAuswahl";
import { GrundsteuerbescheidDialog } from "./Grundsteuerbescheid";
import { RuecklageZuordnung } from "./RuecklageZuordnung";
import { ErsatzZuordnung } from "./Tilgungsersatz";
import { ERSATZ_ZAHLUNGEN, ersatzText, useTilgungsersatz } from "../api/tilgungsersatz";
import type { TilgungsersatzZahlungsart } from "../api/tilgungsersatz";
import { ruecklageText, useRuecklagen } from "../api/ruecklagen";
import { useDarlehen } from "../api/finanzierung";
import { useDarlehensgruppen } from "../api/darlehensgruppen";
import { GruppenrateVorschau } from "./Darlehensgruppen";
import { einheitName, parteienAm, parteienTextVertrag, useEinheiten, useImmobilien, useMieter, useVertraege } from "../api/stammdaten";
import type { Einheit, Immobilie } from "../api/stammdaten";
import { WeitereEinheitenAuswahl } from "./WeitereEinheiten";
import { nkText } from "../lib/erwerb";
import { api, auspacken } from "../api/client";
import type { Kautionsanteil } from "../api/mietkonto";
import { betragAlsText, heute, parseBetrag } from "../lib/zahlen";
import { forderungTyp, monatAlsDatum } from "../lib/stichtag";
import { KostenbezugWahl } from "./KostenbezugWahl";
import { bezugAus, bezugEinheit, bezugVorgabe } from "../lib/kostenbezug";

function RueckzahlungGuthaben({ vertragId, datum }: { vertragId: number; datum: string }) {
  const betrag = useRueckzahlungGuthaben(vertragId, datum);
  return betrag.data == null ? null : <span className="self-center text-sm text-muted">
    Am Buchungstag rückzahlbar <Betrag wert={betrag.data} waehrung />
  </span>;
}

type Entwurf = {
  schluessel: number;
  ziel: BankZiel | "";
  betrag: string;
  vertrag: string;
  mietmonat: string;
  ratenmonat: string; // Ziel "darlehensrate": Monat als "JJJJ-MM", leer = Buchungsmonat
  ausgabe: string; // Ausgabe-ID oder "neu"
  objekt: string;
  einheit: string;
  kategorie: string;
  beleg: number | null; // neue Ausgabe: vorhandenes Dokument des Objekts
  darlehen: string;
  darlehensgruppe: string;
  bezug: string;
  notiz: string;
  abrechnung: string;
  zahlungsdatum: string;
  vorhandeneZahlung: string;
  kautionsanteil: string; // bei Ziel kaution/kaution_rueckzahlung Pflicht, wenn der Vertrag mehrere Anteile hat
  skontoUebernehmen: boolean; // Skonto: Differenz zwischen Umsatz und offener Ausgabe als Skonto buchen
  erwerb: string; // Ziel "erwerb": ausgewaehlter Erwerb
  nkPosition: string; // "" | "kaufpreis" | Nebenkosten-ID
  betragUebernehmen: boolean; // Ziel "erwerb": Betrag laut Bank als Rechnungsbetrag uebernehmen (Checkbox)
  bankentgeltArt: string; // Ziel "bankentgelt": kontofuehrung | sollzinsen | sonstiges_entgelt
  entgeltEinheiten: number[];
  kontoEinheitenMerken: boolean;
  ruecklage: string; // Ziel "ruecklage": Rücklage und Richtung
  ruecklageTyp: "" | "einlage" | "entnahme"; // leer = nach Vorzeichen des Umsatzes
  ersatz: string; // Ziel "tilgungsersatz": Vertrag und Art
  ersatzArt: "" | TilgungsersatzZahlungsart; // leer = Beitrag bzw. Auszahlung nach Vorzeichen
  verrechnungModus: "guthaben" | "verrechnen"; // Ziel "mietzahlung": Überschuss offen lassen (Standard) oder verrechnen
};

let zaehler = 0;
const leer = (betrag: string): Entwurf => ({ schluessel: ++zaehler, ziel: "", betrag, vertrag: "", mietmonat: "", ratenmonat: "", ausgabe: "", objekt: "", einheit: "", kategorie: "", beleg: null, darlehen: "", darlehensgruppe: "", bezug: "", notiz: "", abrechnung: "", zahlungsdatum: "", vorhandeneZahlung: "", kautionsanteil: "", skontoUebernehmen: false, erwerb: "", nkPosition: "", betragUebernehmen: false, bankentgeltArt: "kontofuehrung", entgeltEinheiten: [], kontoEinheitenMerken: false, ruecklage: "", ruecklageTyp: "", ersatz: "", ersatzArt: "", verrechnungModus: "guthaben" });

const kautionZiele = ["kaution", "kaution_rueckzahlung"];

const betriebskostenZiele = ["nk_nachzahlung", "nk_erstattung", "nk_ruecklastschrift"];
const vertragZiele = ["mietzahlung", "kaution", "mieter_sonstiges", "kaution_rueckzahlung", "mietrueckzahlung", ...betriebskostenZiele];

function BetriebskostenZuordnung({ entwurf, setzen, umsatz }: {
  entwurf: Entwurf; setzen: (teil: Partial<Entwurf>) => void;
  umsatz: NonNullable<ReturnType<typeof useBankumsatz>["data"]>;
}) {
  const a = useBetriebskosten(Number(entwurf.vertrag) || null);
  const istRuecklastschrift = entwurf.ziel === "nk_ruecklastschrift";
  const fruehereUmsaetze = useBankumsaetze(istRuecklastschrift && entwurf.abrechnung ? umsatz.bankkonto_id : null);
  const wirksame = (a.data ?? []).filter((abrechnung) => abrechnung.wirksame_fassung_id);
  const abrechnung = wirksame.find((eintrag) => eintrag.id === Number(entwurf.abrechnung));
  const ausgleiche = (abrechnung?.ausgleiche ?? []).filter((z) => !z.storniert_am && z.zahlung_id
    && z.art === (entwurf.ziel === "nk_nachzahlung" ? "nachzahlung" : "erstattung"));
  const datum = entwurf.zahlungsdatum || umsatz.buchungstag;
  return <>
    <Feld label="Betriebskostenabrechnung">
      <Auswahl value={entwurf.abrechnung} disabled={!entwurf.vertrag || a.isFetching} onChange={(e) => setzen({
        abrechnung: e.target.value, vorhandeneZahlung: "", bezug: "",
      })}>
        <option value="">{a.isFetching ? "Wird geladen …" : "Bitte wählen"}</option>
        {wirksame.map((eintrag) => <option key={eintrag.id} value={eintrag.id}>
          {eintrag.von} bis {eintrag.bis} · {umfangText[eintrag.umfang]} · Saldo {betragAlsText(eintrag.offen)} €
        </option>)}
      </Auswahl>
    </Feld>
    {a.isError ? <Hinweis art="fehler">{a.error.message}</Hinweis> : null}
    {entwurf.vertrag && a.isSuccess && !wirksame.length ? <span>Für diesen Vertrag wurde noch keine Abrechnung übernommen.</span> : null}
    <Feld label="Abweichendes Zahlungsdatum" hinweis="Standard ist der Buchungstag. Eine Abweichung in der Notiz begründen.">
      <Eingabe type="date" value={entwurf.zahlungsdatum} onChange={(e) => setzen({ zahlungsdatum: e.target.value, vorhandeneZahlung: "" })} />
    </Feld>
    {istRuecklastschrift && entwurf.abrechnung ? <Feld label="Früherer Bankeingang">
      <Auswahl value={entwurf.bezug} onChange={(e) => setzen({ bezug: e.target.value })}>
        <option value="">Bitte wählen</option>
        {(fruehereUmsaetze.data ?? []).filter((u) => u.betrag > 0 && u.status !== "offen" && u.buchungstag <= umsatz.buchungstag)
          .map((u) => <option key={u.id} value={u.id}>{u.buchungstag} · {u.gegenpartei ?? u.verwendungszweck} · {betragAlsText(u.betrag)} €</option>)}
      </Auswahl>
    </Feld> : null}
    {fruehereUmsaetze.isError ? <Hinweis art="fehler">{fruehereUmsaetze.error.message}</Hinweis> : null}
    {!istRuecklastschrift && entwurf.abrechnung ? <Feld label="Bereits gebuchten Ausgleich abgleichen">
      <Auswahl value={entwurf.vorhandeneZahlung} onChange={(e) => {
        const z = ausgleiche.find((item) => item.zahlung_id === Number(e.target.value));
        setzen({ vorhandeneZahlung: e.target.value, ...(z ? { betrag: betragAlsText(z.betrag) } : {}) });
      }}>
        <option value="">Neuen Ausgleich buchen</option>
        {ausgleiche.filter((z) => z.datum === datum).map((z) => <option key={z.id} value={z.zahlung_id!}>{z.datum} · {betragAlsText(z.betrag)} €</option>)}
      </Auswahl>
    </Feld> : null}
  </>;
}

function ausAnteil(a: BankAnteilIn): Entwurf {
  return {
    ...leer(a.betrag != null ? betragAlsText(a.betrag) : ""), ziel: a.ziel, vertrag: a.mietvertrag_id ? String(a.mietvertrag_id) : "",
    ausgabe: a.ausgabe_id ? String(a.ausgabe_id) : a.ausgabe_gruppe_id ? `gruppe-${a.ausgabe_gruppe_id}` : a.ausgabe_neu ? "neu" : "",
    objekt: a.ausgabe_neu ? String(a.ausgabe_neu.immobilie_id) : "", einheit: a.ausgabe_neu ? bezugAus(a.ausgabe_neu.einheit_id) : "",
    kategorie: a.ausgabe_neu?.kategorie ?? "", beleg: a.ausgabe_neu?.dokument_id ?? null, darlehen: a.darlehensgruppe_id ? "" : a.darlehen_id ? String(a.darlehen_id) : "",
    darlehensgruppe: a.darlehensgruppe_id ? String(a.darlehensgruppe_id) : "", bezug: a.bezug_umsatz_id ? String(a.bezug_umsatz_id) : "",
    kautionsanteil: a.kautionsanteil_id ? String(a.kautionsanteil_id) : "",
    mietmonat: a.ziel === "mietzahlung" && a.mietmonat ? a.mietmonat.slice(0, 7) : "",
    ratenmonat: a.ziel === "darlehensrate" && a.ratenmonat ? a.ratenmonat.slice(0, 7) : "",
    erwerb: a.erwerb_id ? String(a.erwerb_id) : "",
    nkPosition: a.erwerb_kaufpreis ? "kaufpreis" : a.erwerb_nebenkosten_id ? String(a.erwerb_nebenkosten_id) : "",
    bankentgeltArt: a.bankentgelt_art ?? "kontofuehrung",
    entgeltEinheiten: a.einheit_ids ?? [],
    ruecklage: a.ruecklage_id ? String(a.ruecklage_id) : "", ruecklageTyp: a.ruecklage_typ ?? "",
    ersatz: a.tilgungsersatz_id ? String(a.tilgungsersatz_id) : "", ersatzArt: a.tilgungsersatz_art ?? "",
    verrechnungModus: "guthaben",
  };
}

function ausVorschlag(v: BankVorschlag): Entwurf[] {
  // Sammelpruefung: ein Vorschlag kann mehrere Anteile haben (vollstaendiges Muster)
  if (v.anteile.length > 1) return v.anteile.map(ausAnteil);
  return [ausAnteil(v.anteile[0] ?? { ziel: v.ziel as BankZiel, betrag: v.betrag, mietvertrag_id: v.mietvertrag_id, ausgabe_id: v.ausgabe_id,
    ausgabe_neu: v.ausgabe_neu ? { immobilie_id: v.ausgabe_neu.immobilie_id, einheit_id: v.ausgabe_neu.einheit_id, kategorie: v.ausgabe_neu.kategorie } : null,
    darlehen_id: v.darlehen_id, darlehensgruppe_id: v.darlehensgruppe_id, bezug_umsatz_id: v.bezug_umsatz_id, einheit_ids: v.einheit_ids,
    bankentgelt_art: v.bankentgelt_art as BankAnteilIn["bankentgelt_art"], ruecklage_id: v.ruecklage_id, ruecklage_typ: v.ruecklage_typ,
    tilgungsersatz_id: v.tilgungsersatz_id, tilgungsersatz_art: v.tilgungsersatz_art })];
}

function ausBeleg(b: BankBelegvorschlag): Entwurf {
  return { ...leer(""), ziel: "ausgabe", ausgabe: "neu", objekt: String(b.immobilie_id), einheit: b.einheit_id ? String(b.einheit_id) : "", beleg: b.dokument_id };
}

function BelegDesObjekts({ objektId, beleg, setzen, vorschlaege }: {
  objektId: number; beleg: number | null; setzen: (id: number | null) => void; vorschlaege: BankBelegvorschlag[];
}) {
  const dokumente = useDokumente("immobilie", objektId);
  const objektDokumente = dokumente.data ?? [];
  // Passende Belege können auch an einer Einheit des Objekts abgelegt sein
  const weitere = vorschlaege.filter((b) => b.immobilie_id === objektId && !objektDokumente.some((d) => d.id === b.dokument_id))
    .map((b) => ({ id: b.dokument_id, dateiname: b.dateiname }));
  return <BelegAuswahl label="Beleg" hinweis="optional, Dokument des Objekts" leer="kein Beleg" wert={beleg} setzen={setzen}
    dokumente={[...weitere, ...objektDokumente]} ziel={{ typ: "immobilie", id: objektId, kategorie: "rechnung" }} />;
}

function BankentgeltEinheiten({ konto, buchungstag, entwurf, setze, einheiten, objekte }: {
  konto: Bankkonto | undefined; buchungstag: string; entwurf: Entwurf;
  setze: (werte: Partial<Entwurf>) => void; einheiten: Einheit[]; objekte: Immobilie[];
}) {
  const hinterlegt = konto?.einheit_ids ?? [];
  const ids = entwurf.entgeltEinheiten.length ? entwurf.entgeltEinheiten : hinterlegt;
  const hinweise = useBankentgeltHinweise(konto, buchungstag, ids);
  const abweichend = ids.length !== hinterlegt.length || ids.some((id) => !hinterlegt.includes(id));

  return <>
    {hinterlegt.length ? (
      <>
        <span className="text-[12.5px] text-muted">
          {abweichend ? "Einheiten aus dem Vorschlag" : "Einheiten des Kontos"}{": "}
          {ids.map((id) => {
            const hinterlegteEinheit = konto?.einheiten.find((e) => e.id === id);
            if (hinterlegteEinheit) return `${hinterlegteEinheit.name} · ${hinterlegteEinheit.objektname}`;
            const einheit = einheiten.find((e) => e.id === id);
            const objekt = objekte.find((o) => o.id === einheit?.immobilie_id);
            return [einheit ? einheitName(einheit) : `Einheit ${id}`, objekt?.name].filter(Boolean).join(" · ");
          }).join(", ")}
        </span>
        {abweichend && <Button groesse="klein" variante="leise" onClick={() => setze({ entgeltEinheiten: [] })}>
          Einheiten des Kontos verwenden
        </Button>}
      </>
    ) : (
      <>
        <WeitereEinheitenAuswahl einheiten={einheiten} immobilien={objekte} ausgewaehlt={ids}
          onChange={(entgeltEinheiten) => setze({ entgeltEinheiten })} />
        <label className="flex items-center gap-1.5 text-[13px]">
          <input type="checkbox" checked={entwurf.kontoEinheitenMerken}
            onChange={(e) => setze({ kontoEinheitenMerken: e.target.checked })} />
          Für dieses Konto merken
        </label>
      </>
    )}
    {konto && (hinterlegt.length > 0 || ids.length > 1) && <span className="text-[12.5px] text-muted">
      Aufteilung bei mehreren Einheiten: {ENTGELT_GRUNDLAGEN[konto.entgelt_grundlage]}
    </span>}
    {hinweise.data?.map((hinweis, i) => <Hinweis key={i} art="warnung">{hinweis}</Hinweis>)}
    {hinweise.isError && <Hinweis art="warnung">{hinweise.error.message}</Hinweis>}
  </>;
}

function NkAbloesungHinweis({ vertragId, monat, zahlungsdatum }: { vertragId: number | null; monat: string; zahlungsdatum: string }) {
  const konto = useMietkonto(vertragId);
  if (!vertragId || !monat) return null;
  const eintrag = (konto.data?.abgeloeste_nk ?? []).find((e) => e.monat === `${monat}-01` && zahlungsdatum > e.wirksam_am);
  if (!eintrag) return null;
  return (
    <Hinweis art="warnung">
      Die Nebenkosten-Vorauszahlung {monatText(eintrag.monat)} ist durch die Betriebskostenabrechnung {eintrag.jahr} abgelöst (Zahlung nach deren Zugang).
    </Hinweis>
  );
}

function MietmonatEingabe({ buchungstag, monat, setzen, mitStandard = false }: {
  buchungstag: string; monat: string; setzen: (monat: string) => void; mitStandard?: boolean;
}) {
  const buchungsmonat = buchungstag.slice(0, 7);
  const [jahr, m] = buchungsmonat.split("-").map(Number);
  const folgemonat = `${m === 12 ? jahr + 1 : jahr}-${String(m % 12 + 1).padStart(2, "0")}`;
  return (
    <div className="flex flex-col gap-1.5">
      <Feld label="Mietmonat" hinweis={mitStandard && !monat ? "Leer: Monat im Verwendungszweck, sonst laufender Monat" : undefined}>
        <Eingabe type="month" value={monat} onChange={(e) => setzen(e.target.value)} />
      </Feld>
      <div className="flex flex-wrap gap-1.5">
        <Button groesse="klein" aria-pressed={monat === buchungsmonat} onClick={() => setzen(buchungsmonat)}>Buchungsmonat</Button>
        <Button groesse="klein" aria-pressed={monat === folgemonat} onClick={() => setzen(folgemonat)}>Folgemonat</Button>
        {mitStandard && monat ? <Button groesse="klein" variante="leise" onClick={() => setzen("")}>Nach Vorschlag</Button> : null}
      </div>
    </div>
  );
}

function RatenmonatEingabe({ buchungstag, monat, setzen }: {
  buchungstag: string; monat: string; setzen: (monat: string) => void;
}) {
  const buchungsmonat = buchungstag.slice(0, 7);
  const [jahr, m] = buchungsmonat.split("-").map(Number);
  const vormonat = `${m === 1 ? jahr - 1 : jahr}-${String((m + 10) % 12 + 1).padStart(2, "0")}`;
  return (
    <div className="flex flex-col gap-1.5">
      <Feld label="Ratenmonat" hinweis="Leer: Monat der Buchung. Z. B. Dezemberrate, die erst im Januar abgebucht wird.">
        <Eingabe type="month" value={monat} onChange={(e) => setzen(e.target.value)} />
      </Feld>
      <div className="flex flex-wrap gap-1.5">
        {/* Ein Knopf für den Standard (leer = Buchungsmonat) statt zwei gleich benannter */}
        <Button groesse="klein" aria-pressed={!monat || monat === buchungsmonat} onClick={() => setzen("")}>Buchungsmonat</Button>
        <Button groesse="klein" aria-pressed={monat === vormonat} onClick={() => setzen(vormonat)}>Vormonat</Button>
      </div>
    </div>
  );
}

function MietzahlungGuthabenWahl({ vorschau, modus, setzen, name }: {
  vorschau: MietzahlungVorschau | undefined;
  modus: "guthaben" | "verrechnen";
  setzen: (modus: "guthaben" | "verrechnen") => void;
  name: string;
}) {
  if (!vorschau) return null;
  const gedeckt = vorschau.deckung.reduce((summe, d) => summe + d.vorgesehen, 0);
  return (
    <div className="flex flex-col gap-1.5 rounded-lg border border-line px-3 py-2" role="group" aria-label="Mietguthaben">
      <span className="text-[12.5px] text-muted">
        {vorschau.zielmonat
          ? <>Deckt {monatText(vorschau.zielmonat)}: {betragAlsText(gedeckt)} € · Überschuss: {betragAlsText(vorschau.ueberschuss)} €</>
          : <>Kein Zielmonat offen – der ganze Betrag bleibt Guthaben: {betragAlsText(vorschau.ueberschuss)} €</>}
      </span>
      <label className="flex items-center gap-1.5 text-[13px]">
        <input type="radio" name={name} checked={modus === "guthaben"} onChange={() => setzen("guthaben")} />
        Als Guthaben offen lassen
      </label>
      {vorschau.verrechnung.length > 0 ? (
        <label className="flex items-center gap-1.5 text-[13px]">
          <input type="radio" name={name} checked={modus === "verrechnen"} onChange={() => setzen("verrechnen")} />
          Mit offenen Rückständen verrechnen
        </label>
      ) : null}
      {modus === "verrechnen" && vorschau.verrechnung.length > 0 ? (
        <table className="w-full text-[12.5px]" aria-label="Verrechnungsvorschau">
          <thead>
            <tr className="text-left text-muted">
              <th className="font-medium">Monat</th><th className="font-medium">Art</th><th className="text-right font-medium">Betrag</th>
            </tr>
          </thead>
          <tbody>
            {vorschau.verrechnung.map((v) => (
              <tr key={v.forderung_id}>
                <td>{monatText(v.monat)}</td><td>{forderungTyp(v.typ)}</td><td className="text-right">{betragAlsText(v.betrag)} €</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr className="border-t border-line font-medium">
              <td colSpan={2}>Verbleibendes Guthaben</td><td className="text-right">{betragAlsText(vorschau.guthaben_nach_verrechnung)} €</td>
            </tr>
          </tfoot>
        </table>
      ) : null}
    </div>
  );
}

export function BankZuordnungDialog({ umsatzId, schliessen, weiter }: {
  umsatzId: number | null; schliessen: () => void; weiter?: () => void;
}) {
  const u = useBankumsatz(umsatzId);
  return (
    <Dialog offen={umsatzId !== null} titel="Bankumsatz zuordnen" beiSchliessen={schliessen}>
      {u.isError ? <Hinweis art="fehler">{u.error.message}</Hinweis>
        : u.isPending ? <Laden /> : u.data ? <Inhalt key={`${u.data.id}-${u.data.zuordnungen.length}-${u.data.status}`} u={u.data} schliessen={schliessen} weiter={weiter} /> : null}
    </Dialog>
  );
}

function Inhalt({ u, schliessen, weiter }: {
  u: NonNullable<ReturnType<typeof useBankumsatz>["data"]>; schliessen: () => void; weiter?: () => void;
}) {
  const eingang = u.betrag > 0;
  const [anteile, setAnteile] = useState<Entwurf[]>(() => (u.rest > 0 ? [leer("")] : []));
  const [grund, setGrund] = useState<Record<number, string>>({});
  const [korrektur, setKorrektur] = useState<{ id: number; monat: string } | null>(null);
  const [beleg, setBeleg] = useState<Ausgabe | null>(null);
  const zuordnen = useBankZuordnen();
  const stornieren = useBankStornieren();
  const mietmonatAendern = useBankMietmonatAendern();
  const vertraege = useVertraege();
  const mieter = useMieter();
  const einheiten = useEinheiten();
  const immobilien = useImmobilien();
  const ausgaben = useAusgaben();
  const ausgabengruppen = useAusgabengruppen();
  const kategorien = useKategorien();
  const darlehen = useDarlehen();
  const darlehensgruppen = useDarlehensgruppen();
  const ruecklagen = useRuecklagen();
  const ersatzVertraege = useTilgungsersatz();
  const ersatzName = (id: number | null | undefined, art: string | null | undefined) => {
    const t = ersatzVertraege.data?.find((x) => x.id === id);
    return `${ERSATZ_ZAHLUNGEN[(art ?? "beitrag") as TilgungsersatzZahlungsart]} · ${t ? ersatzText(t) : `Vertrag ${id}`}`;
  };
  const ruecklageName = (id: number | null | undefined, typ: string | null | undefined) => {
    const r = ruecklagen.data?.find((x) => x.id === id);
    return `${typ === "entnahme" ? "Entnahme" : "Einlage"} · ${r ? ruecklageText(r, einheiten.data, immobilien.data) : `Rücklage ${id}`}`;
  };
  const konten = useBankkonten();
  const konto = konten.data?.find((k) => k.id === u.bankkonto_id);
  const erwerbeQuery = useQuery({
    queryKey: ["erwerbe"],
    queryFn: () => auspacken(api.GET("/erwerbe")),
  });
  const erwerbe = erwerbeQuery.data ?? [];
  const vorschlaege = useBankVorschlaege(u.rest > 0 ? u.id : null);
  const belegvorschlaege = useBankBelegvorschlaege(u.rest > 0 && !eingang ? u.id : null);
  const gruppeFuerDarlehen = (id: number | null | undefined) => darlehensgruppen.data?.find((g) => g.teildarlehen.some((t) => t.darlehen_id === id));
  const gruppenrateErlaubt = u.waehrung === "EUR";
  const sichtbareVorschlaege = (vorschlaege.data ?? []).filter((v) => {
    const gruppeEnthalten = !!v.darlehensgruppe_id || v.anteile.some((a) => !!a.darlehensgruppe_id);
    const einzelnesTeildarlehen = !!(v.darlehen_id && gruppeFuerDarlehen(v.darlehen_id))
      || v.anteile.some((a) => a.ziel === "darlehensrate" && !!(a.darlehen_id && gruppeFuerDarlehen(a.darlehen_id)));
    return !einzelnesTeildarlehen && (gruppenrateErlaubt || !gruppeEnthalten);
  });
  const vorhandeneAusgaben = sichtbareVorschlaege.filter((v) => v.doppelt_moeglich);
  // Beleg in einen noch leeren Anteil übernehmen, sonst einen Anteil ergänzen: Eingaben bleiben erhalten
  const belegUebernehmen = (b: BankBelegvorschlag) => {
    const frei = anteile.findIndex((a) => !a.ziel || (a.ziel === "ausgabe" && a.ausgabe === "neu" && !a.kategorie));
    const neu = ausBeleg(b);
    setAnteile(frei < 0 ? [...anteile, neu] : anteile.map((a, i) => (i === frei ? { ...neu, betrag: a.betrag, notiz: a.notiz } : a)));
  };
  const rueckKandidaten = sichtbareVorschlaege.filter((v) => v.ziel === "ruecklastschrift" && v.bezug_umsatz_id);
  const vorschlagZiel = (v: BankVorschlag): string => {
    if (v.anteile.length > 1) return v.anteile.map((a) => {
      const gruppe = darlehensgruppen.data?.find((g) => g.id === a.darlehensgruppe_id);
      const darlehenName = darlehen.data?.find((d) => d.id === a.darlehen_id)?.kreditgeber;
      const ziel = gruppe ? `Darlehensgruppe ${gruppe.bezeichnung}` : a.ruecklage_id ? ruecklageName(a.ruecklage_id, a.ruecklage_typ) : a.tilgungsersatz_id ? ersatzName(a.tilgungsersatz_id, a.tilgungsersatz_art) : darlehenName ? darlehenName : "";
      return `${zielText(a.ziel)}${ziel ? ` ${ziel}` : ""}${a.ziel === "mietzahlung" && a.mietmonat ? ` ${monatText(a.mietmonat)}` : ""} · ${betragAlsText(a.betrag ?? 0)} €`;
    }).join(" + ");
    if (v.mietvertrag_id) return (vertragOptionen.find((o) => o.id === v.mietvertrag_id)?.text.replace(/ – Name passt$/, "") ?? `Vertrag ${v.mietvertrag_id}`)
      + (v.ziel === "mietzahlung" && v.mietmonat ? ` · ${monatText(v.mietmonat)}` : "");
    if (v.ausgabe_id) return ausgabeOptionen.find((o) => o.id === v.ausgabe_id)?.text ?? `Ausgabe ${v.ausgabe_id}`;
    const gruppeId = v.anteile[0]?.ausgabe_gruppe_id;
    if (gruppeId) return gruppenOptionen.find((g) => g.id === `gruppe-${gruppeId}`)?.text ?? `Gruppe ${gruppeId}`;
    if (v.ausgabe_neu) return `neue Ausgabe (${katName(v.ausgabe_neu.kategorie)}) · ${zielVon(v.ausgabe_neu.immobilie_id, v.ausgabe_neu.einheit_id)}`;
    if (v.darlehensgruppe_id) return `Darlehensgruppe ${darlehensgruppen.data?.find((g) => g.id === v.darlehensgruppe_id)?.bezeichnung ?? v.darlehensgruppe_id}`;
    if (v.darlehen_id) return darlehen.data?.find((d) => d.id === v.darlehen_id)?.kreditgeber ?? `Darlehen ${v.darlehen_id}`;
    if (v.ruecklage_id) return ruecklageName(v.ruecklage_id, v.ruecklage_typ);
    if (v.tilgungsersatz_id) return ersatzName(v.tilgungsersatz_id, v.tilgungsersatz_art);
    if (v.bezug_text) return v.bezug_text;
    return `${betragAlsText(v.betrag)} €`;
  };

  const ziele = ZIELE.filter((z) => z.richtung === "beide" || (z.richtung === "eingang") === eingang);
  const name = (u.gegenpartei ?? "").toLowerCase();
  // Anzeige aller heute beteiligten Parteien; Namensabgleich gegen alle heutigen Parteien
  const h = heute();
  const vertragOptionen = (vertraege.data ?? []).map((v) => {
    const passt = parteienAm(v.parteien, h).some((p) => {
      const nachname = mieter.data?.find((x) => x.id === p.mieter_id)?.nachname ?? (p.name.split(" ").pop() ?? "");
      return !!nachname && name.includes(nachname.toLowerCase());
    });
    return { id: v.id, passt, text: `${parteienTextVertrag(v, h, mieter.data)} · ${einheitName(einheiten.data?.find((e) => e.id === v.einheit_id))}${v.enddatum ? ` (bis ${v.enddatum.split("-").reverse().join(".")})` : ""}` };
  }).sort((a, b) => Number(b.passt) - Number(a.passt) || a.text.localeCompare(b.text));
  const betragAbs = Math.abs(u.betrag);
  // Gebuchtes Ziel einer Ausgabe: Objekt und Einheit bzw. „gesamtes Objekt“,
  // damit gleich hohe Zahlungen desselben Empfängers für verschiedene Einheiten unterscheidbar sind.
  const zielVon = (immobilieId: number | null | undefined, einheitId: number | null | undefined) => {
    const objekt = immobilien.data?.find((o) => o.id === immobilieId)?.name ?? "Objekt ?";
    return `${objekt} · ${einheitId ? einheitName(einheiten.data?.find((e) => e.id === einheitId)) : "ganzes Objekt"}`;
  };
  const katName = (k: string) => kategorien.data?.grund.find((g) => g.schluessel === k)?.name ?? k;
  // Eingänge passen nur zu Gutschriften (negativer Betrag), Ausgänge nur zu Ausgaben.
  const ausgabeOptionen = (ausgaben.data ?? []).filter((a) => a.gruppe_id == null && (eingang ? a.summe < 0 : a.summe >= 0)).map((a) => ({ id: a.id, gleich: Math.abs(Math.abs(a.summe) - betragAbs) < 0.005, offen: !a.bezahlt_am,
    summe: a.summe, skonto: a.skonto ?? null, bankzugeordnet: a.bankzugeordnet,
    text: `${a.datum.split("-").reverse().join(".")} · ${a.lieferant ?? "ohne Lieferant"} · ${zielVon(a.immobilie_id, a.einheit_id)} · ${betragAlsText(a.summe)} €${a.bezahlt_am ? " (bezahlt)" : ""}` }))
    .sort((a, b) => Number(b.gleich) - Number(a.gleich) || Number(b.offen) - Number(a.offen));

  const gruppenOptionen = (ausgabengruppen.data ?? []).filter((g) => Number(g.bankrest) > 0).map((g) => ({
    id: `gruppe-${g.id}`, rest: Number(g.bankrest),
    text: `Gruppe: ${g.bezeichnung} (${g.einheiten_anzahl} Einheiten) · ${betragAlsText(Number(g.bankrest))} € offen`,
  })).sort((a, b) => Number(Math.abs(b.rest - u.rest) < 0.005) - Number(Math.abs(a.rest - u.rest) < 0.005));
  const gruppenbuchungen = new Map<string, number>();
  for (const z of u.zuordnungen) {
    if (z.gruppenbuchung && !gruppenbuchungen.has(z.gruppenbuchung)) gruppenbuchungen.set(z.gruppenbuchung, z.id);
  }

  // Kautionsanteile der betroffenen Verträge laden (Anteilsauswahl bei kaution/kaution_rueckzahlung)
  const kautionVertraege = [...new Set(anteile.filter((a) => kautionZiele.includes(a.ziel) && a.vertrag).map((a) => Number(a.vertrag)))];
  const anteileQueries = useQueries({
    queries: kautionVertraege.map((vid) => ({
      queryKey: ["kautionsanteile", vid],
      queryFn: () => auspacken(api.GET("/miete/vertraege/{vertrag_id}/kautionsanteile", { params: { path: { vertrag_id: vid } } })),
    })),
  });
  const anteileJeVertrag = new Map(kautionVertraege.map((vid, i) => [vid, anteileQueries[i].data?.anteile ?? ([] as Kautionsanteil[])]));
  const anteilName = (vertragId: number, anteil: Kautionsanteil) => {
    const v = vertraege.data?.find((x) => x.id === vertragId);
    const partei = v?.parteien.find((p) => p.id === anteil.partei_id);
    return `${partei?.name ?? "gemeinsam"} · ${betragAlsText(anteil.betrag ?? 0)} €`;
  };

  // Mietguthaben: Vorschau je Mietzahlungs-Anteil – Zielmonat, Deckung, Überschuss, Verrechnungsvorschlag
  const vorschauQueries = useQueries({
    queries: anteile.map((a) => ({
      queryKey: ["mietzahlung-vorschau", u.id, a.schluessel, a.vertrag, a.betrag, a.mietmonat, u.buchungstag, u.gegenpartei, u.verwendungszweck],
      enabled: a.ziel === "mietzahlung" && !!a.vertrag,
      queryFn: () => auspacken(api.POST("/bank/mietzahlung/vorschau", { body: {
        mietvertrag_id: Number(a.vertrag),
        betrag: parseBetrag(a.betrag) ?? u.rest,
        buchungstag: u.buchungstag,
        mietmonat: a.mietmonat ? monatAlsDatum(a.mietmonat) : null,
        // wie beim Buchen: Gegenpartei und Verwendungszweck (bankzuordnung.zuordnen)
        verwendungszweck: `${u.gegenpartei ?? ""} ${u.verwendungszweck ?? ""}`,
      } })),
    })),
  });
  const vorschauJeAnteil = new Map(anteile.map((a, i) => [a.schluessel, vorschauQueries[i].data]));

  const setze = (i: number, teil: Partial<Entwurf>) => setAnteile(anteile.map((a, j) => (j === i ? { ...a, ...teil } : a)));
  const einheitenVon = (a: Entwurf) => einheiten.data?.filter((e) => e.immobilie_id === Number(a.objekt));
  const bezugVon = (a: Entwurf) => a.einheit || bezugVorgabe(einheitenVon(a));
  const summe = anteile.reduce((s, a) => s + (parseBetrag(a.betrag) ?? 0), 0);
  const ohneBetrag = anteile.filter((a) => !a.betrag.trim()).length;
  const fehler: string[] = [];
  anteile.forEach((a, i) => {
    const n = anteile.length > 1 ? `Anteil ${i + 1}: ` : "";
    if (!a.ziel) fehler.push(`${n}Ziel wählen`);
    if (a.betrag.trim() && !(parseBetrag(a.betrag)! > 0)) fehler.push(`${n}Betrag größer als 0`);
    if (!a.betrag.trim() && i !== anteile.length - 1) fehler.push(`${n}nur der letzte Anteil darf ohne Betrag sein`);
    if (vertragZiele.includes(a.ziel) && !a.vertrag) fehler.push(`${n}Mietvertrag wählen`);
    if (kautionZiele.includes(a.ziel) && a.vertrag && (anteileJeVertrag.get(Number(a.vertrag)) ?? []).length > 1 && !a.kautionsanteil)
      fehler.push(`${n}Kautionsanteil wählen`);
    if (a.ziel === "ausgabe" && !a.ausgabe) fehler.push(eingang ? `${n}Gutschrift wählen` : `${n}Ausgabe wählen oder neu anlegen`);
    if (a.ziel === "ausgabe" && a.ausgabe === "neu" && (!a.objekt || !a.kategorie)) fehler.push(`${n}Objekt und Kategorie wählen`);
    if (a.ziel === "ausgabe" && a.ausgabe === "neu" && a.objekt && !bezugVon(a)) fehler.push(`${n}Einheit oder ganzes Objekt wählen`);
    if (a.ziel === "darlehensrate" && !a.darlehen && !a.darlehensgruppe) fehler.push(`${n}Darlehen oder Darlehensgruppe wählen`);
    if (a.ziel === "darlehensrate" && a.darlehen && a.darlehensgruppe) fehler.push(`${n}nur Darlehen oder Darlehensgruppe wählen`);
    if (a.ziel === "darlehensrate" && a.darlehensgruppe && !gruppenrateErlaubt) fehler.push(`${n}Gruppenraten nur für EUR-Umsätze`);
    if (a.ziel === "darlehensrate" && a.darlehen && gruppeFuerDarlehen(Number(a.darlehen))) fehler.push(`${n}Teildarlehen nur über ihre Darlehensgruppe zuordnen`);
    if (betriebskostenZiele.includes(a.ziel) && !a.abrechnung) fehler.push(`${n}Betriebskostenabrechnung wählen`);
    if (betriebskostenZiele.includes(a.ziel) && a.zahlungsdatum && a.zahlungsdatum !== u.buchungstag && !a.notiz.trim()) fehler.push(`${n}abweichendes Zahlungsdatum begründen`);
    if (["ruecklastschrift", "nk_ruecklastschrift"].includes(a.ziel) && !a.bezug) fehler.push(`${n}zurückgebuchte Gutschrift wählen`);
    if (a.ziel === "erwerb" && !a.erwerb) fehler.push(`${n}Erwerb wählen`);
    if (a.ziel === "erwerb" && a.erwerb && !a.nkPosition) fehler.push(`${n}Position wählen (Kaufpreis oder Nebenkostenposition)`);
    if (a.ziel === "darlehen_auszahlung" && !a.darlehen) fehler.push(`${n}Darlehen wählen`);
    if (a.ziel === "ruecklage" && !a.ruecklage) fehler.push(`${n}Rücklage wählen`);
    if (a.ziel === "tilgungsersatz" && !a.ersatz) fehler.push(`${n}Vertrag wählen`);
    if (a.ziel === "bankentgelt" && !a.bankentgeltArt) fehler.push(`${n}Unterart wählen`);
    if (a.ziel === "bankentgelt" && !konto?.einheit_ids.length && !a.entgeltEinheiten.length) fehler.push(`${n}Einheit(en) wählen oder am Konto hinterlegen`);
    if (a.ziel === "mietzahlung" && a.verrechnungModus === "verrechnen" && !(vorschauJeAnteil.get(a.schluessel)?.verrechnung.length))
      fehler.push(`${n}Verrechnungsvorschau fehlt oder ist abgelaufen`);
  });
  if (summe - u.rest > 0.005) fehler.push("Die Anteile übersteigen den offenen Betrag");
  if (ohneBetrag > 1) fehler.push("Nur ein Anteil darf ohne Betrag sein");

  const body = (a: Entwurf): BankAnteilIn => ({
    ziel: a.ziel as BankZiel,
    betrag: a.betrag.trim() ? parseBetrag(a.betrag) : null,
    mietvertrag_id: a.vertrag ? Number(a.vertrag) : null,
    mietmonat: a.ziel === "mietzahlung" && a.mietmonat ? monatAlsDatum(a.mietmonat) : null,
    ratenmonat: a.ziel === "darlehensrate" && a.ratenmonat ? monatAlsDatum(a.ratenmonat) : null,
    ausgabe_id: a.ziel === "ausgabe" && a.ausgabe && a.ausgabe !== "neu" && !a.ausgabe.startsWith("gruppe-") ? Number(a.ausgabe) : null,
    ausgabe_gruppe_id: a.ziel === "ausgabe" && a.ausgabe.startsWith("gruppe-") ? Number(a.ausgabe.slice("gruppe-".length)) : null,
    ausgabe_neu: a.ziel === "ausgabe" && a.ausgabe === "neu"
      ? { immobilie_id: Number(a.objekt), einheit_id: bezugEinheit(bezugVon(a)), kategorie: a.kategorie, dokument_id: a.beleg }
      : null,
    bezug_umsatz_id: ["ruecklastschrift", "nk_ruecklastschrift"].includes(a.ziel) && a.bezug ? Number(a.bezug) : null,
    abrechnung_id: betriebskostenZiele.includes(a.ziel) && a.abrechnung ? Number(a.abrechnung) : null,
    zahlungsdatum: betriebskostenZiele.includes(a.ziel) && a.zahlungsdatum ? a.zahlungsdatum : null,
    vorhandene_zahlung_id: betriebskostenZiele.includes(a.ziel) && a.vorhandeneZahlung ? Number(a.vorhandeneZahlung) : null,
    notiz: a.notiz.trim() || null,
    kautionsanteil_id: kautionZiele.includes(a.ziel) && a.kautionsanteil ? Number(a.kautionsanteil) : null,
    skonto_uebernehmen: a.ziel === "ausgabe" && a.ausgabe && a.ausgabe !== "neu" && !a.ausgabe.startsWith("gruppe-") ? a.skontoUebernehmen : false,
    erwerb_id: a.ziel === "erwerb" && a.erwerb ? Number(a.erwerb) : null,
    erwerb_kaufpreis: a.ziel === "erwerb" && a.nkPosition === "kaufpreis",
    erwerb_nebenkosten_id: a.ziel === "erwerb" && a.nkPosition && a.nkPosition !== "kaufpreis" ? Number(a.nkPosition) : null,
    erwerb_betrag_uebernehmen: a.ziel === "erwerb" ? a.betragUebernehmen : false,
    darlehen_id: ["darlehensrate", "darlehen_auszahlung"].includes(a.ziel) && a.darlehen ? Number(a.darlehen) : null,
    darlehensgruppe_id: a.ziel === "darlehensrate" && a.darlehensgruppe ? Number(a.darlehensgruppe) : null,
    bankentgelt_art: a.ziel === "bankentgelt" ? (a.bankentgeltArt as BankAnteilIn["bankentgelt_art"]) : null,
    einheit_ids: a.ziel === "bankentgelt" && a.entgeltEinheiten.length ? a.entgeltEinheiten : null,
    bankentgelt_einheiten_merken: a.ziel === "bankentgelt" && a.kontoEinheitenMerken,
    ruecklage_id: a.ziel === "ruecklage" && a.ruecklage ? Number(a.ruecklage) : null,
    ruecklage_typ: a.ziel === "ruecklage" ? a.ruecklageTyp || (eingang ? "entnahme" : "einlage") : null,
    tilgungsersatz_id: a.ziel === "tilgungsersatz" && a.ersatz ? Number(a.ersatz) : null,
    tilgungsersatz_art: a.ziel === "tilgungsersatz" ? a.ersatzArt || (eingang ? "auszahlung" : "beitrag") : null,
    verrechnung: a.ziel === "mietzahlung" && a.verrechnungModus === "verrechnen"
      ? (vorschauJeAnteil.get(a.schluessel)?.verrechnung ?? []).map((v) => ({ forderung_id: v.forderung_id, betrag: v.betrag }))
      : null,
  });

  const speichern = (weitergehen: boolean) => {
    zuordnen.mutate({ id: u.id, anteile: anteile.map(body) }, {
      onSuccess: (daten) => {
        if (weitergehen && daten.rest === 0) weiter?.();
      },
    });
  };

  return (
    <div className="flex flex-col gap-3 text-sm">
      <div className="flex flex-col gap-0.5 rounded-lg border border-line px-3 py-2" aria-label="Umsatz" role="group">
        <span className="flex justify-between gap-3"><span><Datum iso={u.buchungstag} /> · {u.gegenpartei ?? "–"}</span><Betrag wert={u.betrag} waehrung /></span>
        <span className="text-[12.5px] text-muted">{u.verwendungszweck}</span>
        <span className="text-[12.5px] text-muted">Zugeordnet {betragAlsText(u.zugeordnet)} €, offen {betragAlsText(u.rest)} €</span>
      </div>

      {u.zuordnungen.length ? (
        <ul className="m-0 flex list-none flex-col gap-1 p-0" aria-label="Zuordnungen">
          {u.zuordnungen.map((z) => (
            <li key={z.id} className={`flex flex-col gap-1 border-t border-line-soft pt-1 ${z.status === "storniert" ? "opacity-60" : ""}`}>
              <span className="flex justify-between gap-3">
                <span>
                  {z.gruppenbuchung ? (gruppeFuerDarlehen(z.darlehen_id) ? `Anteil aus Darlehensgruppe „${gruppeFuerDarlehen(z.darlehen_id)?.bezeichnung}“` : "Anteil einer Ausgabengruppe") : zielText(z.ziel)}{z.ausgabe_erstellt ? " (neu angelegt)" : ""}{z.notiz ? ` · ${z.notiz}` : ""}{z.status === "storniert" ? ` · storniert: ${z.storno_grund}` : ""}
                  {z.ruecklage_id ? ` · ${ruecklageName(z.ruecklage_id, z.ruecklage_typ)}` : ""}
                  {z.tilgungsersatz_id ? ` · ${ersatzName(z.tilgungsersatz_id, z.tilgungsersatz_art)}` : ""}
                  {z.mietmonate?.length ? ` · ${z.mietmonate.map(monatText).join(", ")}` : ""}
                  {z.mietguthaben ? ` · ${betragAlsText(z.mietguthaben)} € Guthaben` : ""}
                </span>
                <Betrag wert={z.betrag} />
              </span>
              {z.ausgabe_id ? (() => {
                const a = ausgaben.data?.find((x) => x.id === z.ausgabe_id);
                return a ? (
                  <span className="flex flex-wrap items-center gap-2 text-[12.5px] text-muted" role="group" aria-label="Gebuchtes Ziel">
                    <span>{a.positionen.map((p) => katName(p.kategorie)).join(", ")} · {zielVon(a.immobilie_id, a.einheit_id)}</span>
                    <Button groesse="klein" variante="leise" onClick={() => setBeleg(a)}>Beleg öffnen</Button>
                  </span>
                ) : null;
              })() : null}
              {z.status === "bestaetigt" && (!z.gruppenbuchung || gruppenbuchungen.get(z.gruppenbuchung) === z.id) ? (
                <span className="flex flex-wrap items-center gap-2">
                  <Eingabe aria-label={z.gruppenbuchung ? "Grund für Storno der Gruppenzuordnung" : `Grund für Storno von ${zielText(z.ziel)}`} placeholder="Grund für das Storno" value={grund[z.id] ?? ""} onChange={(e) => setGrund({ ...grund, [z.id]: e.target.value })} className="w-56" />
                  <Button groesse="klein" disabled={!(grund[z.id] ?? "").trim() || stornieren.isPending} onClick={() => stornieren.mutate({ id: z.id, grund: grund[z.id] })}>{z.gruppenbuchung ? "Gruppenzuordnung stornieren" : "Stornieren"}</Button>
                  {z.ziel === "mietzahlung" && z.zahlung_id ? (
                    <Button groesse="klein" disabled={mietmonatAendern.isPending} onClick={() => {
                      mietmonatAendern.reset();
                      setKorrektur(korrektur?.id === z.id ? null : { id: z.id, monat: z.mietmonate?.length === 1 ? z.mietmonate[0].slice(0, 7) : "" });
                    }}>Mietmonat ändern</Button>
                  ) : null}
                </span>
              ) : null}
              {korrektur?.id === z.id && z.status === "bestaetigt" ? (
                <div className="flex flex-col gap-2 rounded-lg border border-line px-3 py-2">
                  <MietmonatEingabe buchungstag={u.buchungstag} monat={korrektur.monat} setzen={(monat) => setKorrektur({ id: z.id, monat })} />
                  <NkAbloesungHinweis vertragId={z.mietvertrag_id ?? null} monat={korrektur.monat} zahlungsdatum={u.buchungstag} />
                  <p className="m-0 text-[12.5px] text-muted">Die Zahlung wird auf offene Forderungen dieses Mietmonats verteilt. Ein Überschuss bleibt als Guthaben.</p>
                  {mietmonatAendern.isError ? <Hinweis art="fehler">{mietmonatAendern.error.message}</Hinweis> : null}
                  <Button className="self-start" groesse="klein" variante="primaer" disabled={!korrektur.monat || mietmonatAendern.isPending}
                    onClick={() => mietmonatAendern.mutate({ id: z.id, mietmonat: monatAlsDatum(korrektur.monat) }, { onSuccess: () => setKorrektur(null) })}>
                    Mietmonat speichern
                  </Button>
                </div>
              ) : null}
            </li>
          ))}
        </ul>
      ) : null}
      {stornieren.isError ? <Hinweis art="fehler">{stornieren.error.message}</Hinweis> : null}

      {u.rest > 0 && sichtbareVorschlaege.length ? (
        <div className="flex flex-col gap-1" role="group" aria-label="Vorschläge">
          <span className="text-[12.5px] text-muted">Vorschläge – werden erst mit „Zuordnung bestätigen“ gebucht</span>
          {sichtbareVorschlaege.map((v, i) => (
            <div key={i} className="flex items-start justify-between gap-3 rounded-lg border border-line px-3 py-2">
              <span className="flex flex-col">
                <span className="font-medium">{zielText(v.ziel)}{v.staerke === "hoch" ? "" : " (schwächer)"}: {vorschlagZiel(v)}</span>
                <span className="text-[12.5px] text-muted">{v.gruende.join(" · ")}</span>
                {v.hinweis ? <span className="text-[12.5px] text-warn">{v.hinweis}</span> : null}
              </span>
              <Button groesse="klein" onClick={() => setAnteile(ausVorschlag(v))}>Übernehmen</Button>
            </div>
          ))}
        </div>
      ) : null}

      {u.rest > 0 && belegvorschlaege.data?.length ? (
        <div className="flex flex-col gap-1" role="group" aria-label="Passende Belege">
          <span className="text-[12.5px] text-muted">Abgelegte Belege ohne Ausgabe – daraus eine neue Ausgabe mit Beleg vorbereiten</span>
          {belegvorschlaege.data.map((b) => (
            <div key={b.dokument_id} className="flex items-start justify-between gap-3 rounded-lg border border-line px-3 py-2">
              <span className="flex min-w-0 flex-col">
                <span className="break-words font-medium">{b.dateiname}{b.dokument_datum ? ` · ${b.dokument_datum.split("-").reverse().join(".")}` : ""} · {zielVon(b.immobilie_id, b.einheit_id)}</span>
                <span className="text-[12.5px] text-muted">{b.gruende.join(" · ")}</span>
              </span>
              <Button groesse="klein" onClick={() => belegUebernehmen(b)}>Neue Ausgabe mit Beleg</Button>
            </div>
          ))}
        </div>
      ) : null}
      {belegvorschlaege.isError ? <Hinweis art="fehler">{belegvorschlaege.error.message}</Hinweis> : null}

      {u.rest > 0 ? (
        <>
          {anteile.map((a, i) => (
            <fieldset key={a.schluessel} className="m-0 grid grid-cols-[repeat(auto-fit,minmax(180px,1fr))] gap-2 rounded-lg border border-line p-3">
              <legend className="px-1 text-[12.5px] text-muted">{anteile.length > 1 ? `Anteil ${i + 1}` : "Zuordnung"}</legend>
              <Feld label="Ziel">
                <Auswahl value={a.ziel} onChange={(e) => setze(i, { ziel: e.target.value as BankZiel, abrechnung: "", vorhandeneZahlung: "", zahlungsdatum: "", bezug: "", kautionsanteil: "", skontoUebernehmen: false, erwerb: "", nkPosition: "", bankentgeltArt: "kontofuehrung", ruecklage: "", ruecklageTyp: "", ersatz: "", ersatzArt: "", verrechnungModus: "guthaben" })}>
                  <option value="">Bitte wählen</option>
                  {ziele.map((z) => <option key={z.ziel} value={z.ziel}>{z.text}</option>)}
                </Auswahl>
              </Feld>
              <Feld label="Betrag (€)" hinweis={i === anteile.length - 1 ? "leer = Rest" : undefined}><BetragEingabe value={a.betrag} onChange={(e) => setze(i, { betrag: e.target.value })} /></Feld>
              {vertragZiele.includes(a.ziel) ? (
                <Feld label="Mietvertrag">
                  <Auswahl value={a.vertrag} onChange={(e) => setze(i, { vertrag: e.target.value, abrechnung: "", vorhandeneZahlung: "", bezug: "", kautionsanteil: "" })}>
                    <option value="">Bitte wählen</option>
                    {vertragOptionen.map((v) => <option key={v.id} value={v.id}>{v.text}{v.passt ? " – Name passt" : ""}</option>)}
                  </Auswahl>
                </Feld>
              ) : null}
              {a.ziel === "mietrueckzahlung" && a.vertrag && <RueckzahlungGuthaben vertragId={Number(a.vertrag)} datum={u.buchungstag} />}

              {kautionZiele.includes(a.ziel) && a.vertrag && (anteileJeVertrag.get(Number(a.vertrag)) ?? []).length > 1 ? (
                <Feld label="Kautionsanteil" hinweis="bei mehreren Anteilen Pflicht, sonst automatisch der einzige">
                  <Auswahl value={a.kautionsanteil} onChange={(e) => setze(i, { kautionsanteil: e.target.value })}>
                    <option value="">Bitte wählen</option>
                    {(anteileJeVertrag.get(Number(a.vertrag)) ?? []).map((an) => <option key={an.id} value={an.id}>{anteilName(Number(a.vertrag), an)}</option>)}
                  </Auswahl>
                </Feld>
              ) : null}
              {betriebskostenZiele.includes(a.ziel) ? <BetriebskostenZuordnung entwurf={a} setzen={(teil) => setze(i, teil)} umsatz={u} /> : null}
              {a.ziel === "mietzahlung" ? (
                <>
                  <MietmonatEingabe buchungstag={u.buchungstag} monat={a.mietmonat} setzen={(mietmonat) => setze(i, { mietmonat, verrechnungModus: "guthaben" })} mitStandard />
                  <NkAbloesungHinweis vertragId={a.vertrag ? Number(a.vertrag) : null} monat={a.mietmonat} zahlungsdatum={u.buchungstag} />
                  {a.vertrag ? <MietzahlungGuthabenWahl
                    vorschau={vorschauJeAnteil.get(a.schluessel)}
                    modus={a.verrechnungModus}
                    setzen={(modus) => setze(i, { verrechnungModus: modus })}
                    name={`verrechnung-${a.schluessel}`}
                  /> : null}
                </>
              ) : null}
              {a.ziel === "ausgabe" ? (
                <Feld label={eingang ? "Gutschrift" : "Ausgabe"}
                  hinweis={eingang ? "Ausgabe mit negativem Betrag, z. B. ein erstatteter Vorschuss" : undefined}>
                  <Auswahl value={a.ausgabe} onChange={(e) => setze(i, { ausgabe: e.target.value })}>
                    <option value="">Bitte wählen</option>
                    {!eingang && <option value="neu">Neue Ausgabe anlegen</option>}
                    {!eingang && gruppenOptionen.map((x) => <option key={x.id} value={x.id}>
                      {x.text}{Math.abs(x.rest - (parseBetrag(a.betrag) ?? u.rest)) < 0.005 ? " – Betrag passt" : ""}
                    </option>)}
                    {ausgabeOptionen.map((x) => <option key={x.id} value={x.id}>{x.text}{x.gleich ? " – Betrag passt" : ""}</option>)}
                  </Auswahl>
                </Feld>
              ) : null}
              {a.ziel === "ausgabe" && a.ausgabe && a.ausgabe !== "neu" && !a.ausgabe.startsWith("gruppe-") ? (() => {
                const opt = ausgabeOptionen.find((x) => x.id === Number(a.ausgabe));
                const anteil = parseBetrag(a.betrag) ?? u.rest;
                const differenz = opt ? Math.round((opt.summe - anteil) * 100) / 100 : 0;
                // Ausblenden nur bei bestehender Bankzuordnung oder vorhandenem Skonto; „bezahlt am“ allein sperrt nicht.
                if (eingang || !opt || opt.bankzugeordnet || opt.skonto != null || differenz <= 0) return null;
                const prozent = Math.round((differenz / opt.summe) * 10000) / 100;
                return (
                  <label className="flex items-center gap-1.5 text-[13px]">
                    <input type="checkbox" checked={a.skontoUebernehmen} onChange={(e) => setze(i, { skontoUebernehmen: e.target.checked })} />
                    Differenz als Skonto buchen ({betragAlsText(differenz)} €, {prozent.toFixed(2).replace(".", ",")} %)
                  </label>
                );
              })() : null}
              {a.ziel === "ausgabe" && a.ausgabe === "neu" ? (
                <>
                  <Feld label="Objekt">
                    <Auswahl value={a.objekt} onChange={(e) => setze(i, { objekt: e.target.value, einheit: "", beleg: null })}>
                      <option value="">Bitte wählen</option>
                      {immobilien.data?.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
                    </Auswahl>
                  </Feld>
                  <KostenbezugWahl einheiten={einheitenVon(a) ?? []} wert={bezugVon(a)} setzen={(einheit) => setze(i, { einheit })} gesperrt={!a.objekt} />
                  <Feld label="Kategorie">
                    <Auswahl value={a.kategorie} onChange={(e) => setze(i, { kategorie: e.target.value })}>
                      <option value="">Bitte wählen</option>
                      {kategorien.data?.grund.map((k) => <option key={k.schluessel} value={k.schluessel}>{k.name}</option>)}
                    </Auswahl>
                  </Feld>
                  {a.objekt ? <BelegDesObjekts objektId={Number(a.objekt)} beleg={a.beleg} setzen={(beleg) => setze(i, { beleg })} vorschlaege={belegvorschlaege.data ?? []} /> : null}
                  {vorhandeneAusgaben.length ? (
                    <div className="col-span-full"><Hinweis art="warnung">
                      Vielleicht ist diese Rechnung schon erfasst: {vorhandeneAusgaben.map(vorschlagZiel).join("; ")}.
                      Dann oben den Vorschlag übernehmen, damit sie nicht doppelt zählt.
                    </Hinweis></div>
                  ) : null}
                </>
              ) : null}
              {a.ziel === "darlehensrate" ? (
                <>
                  <Feld label="Darlehen" hinweis="Zins und Tilgung werden nicht aufgeteilt; Teildarlehen einer Gruppe nur über die Gruppe">
                    <Auswahl value={a.darlehen} onChange={(e) => setze(i, { darlehen: e.target.value, darlehensgruppe: "" })}>
                      <option value="">Bitte wählen</option>
                      {darlehen.data?.filter((d) => !gruppeFuerDarlehen(d.id)).map((d) => <option key={d.id} value={d.id}>{d.kreditgeber} · {betragAlsText(d.ursprungsbetrag)} €</option>)}
                    </Auswahl>
                  </Feld>
                  {gruppenrateErlaubt ? (
                    <Feld label="Darlehensgruppe" hinweis="statt eines einzelnen Darlehens; Vermetris teilt den Betrag auf">
                      <Auswahl value={a.darlehensgruppe} onChange={(e) => setze(i, { darlehensgruppe: e.target.value, darlehen: "" })}>
                        <option value="">Bitte wählen</option>
                        {darlehensgruppen.data?.map((g) => <option key={g.id} value={g.id}>{g.bezeichnung} · {g.kreditgeber} · Rate {betragAlsText(g.rate_aktuell)} €</option>)}
                      </Auswahl>
                    </Feld>
                  ) : <Hinweis art="info">Gruppenraten sind nur für Umsätze in EUR möglich.</Hinweis>}
                  {a.darlehensgruppe && gruppenrateErlaubt ? (() => {
                    const gruppe = darlehensgruppen.data?.find((g) => g.id === Number(a.darlehensgruppe));
                    return gruppe ? <GruppenrateVorschau gruppe={gruppe} datum={u.buchungstag} betrag={parseBetrag(a.betrag) ?? u.rest} ratenmonat={a.ratenmonat ? monatAlsDatum(a.ratenmonat) : null} /> : null;
                  })() : null}
                  <RatenmonatEingabe buchungstag={u.buchungstag} monat={a.ratenmonat} setzen={(ratenmonat) => setze(i, { ratenmonat })} />
                </>
              ) : null}
              {a.ziel === "erwerb" ? (
                <>
                  <Feld label="Erwerb">
                    <Auswahl value={a.erwerb} onChange={(e) => setze(i, { erwerb: e.target.value, nkPosition: "" })}>
                      <option value="">Bitte wählen</option>
                      {erwerbe.map((e) => <option key={e.id} value={e.id}>
                        {e.bezeichnung ?? `Erwerb vom ${e.datum}`} · Kaufpreis {betragAlsText(e.kaufpreis)} €
                        {e.kaufpreis_bank_gezahlt ? ` · über Bank ${betragAlsText(e.kaufpreis_bank_gezahlt)} €` : ""}
                      </option>)}
                    </Auswahl>
                  </Feld>
                  <Feld label="Position" hinweis="Kaufpreis oder Nebenkostenposition (Kostenträger Käufer)">
                    <Auswahl value={a.nkPosition} disabled={!a.erwerb} onChange={(e) => setze(i, { nkPosition: e.target.value, betragUebernehmen: false })}>
                      <option value="">Bitte wählen</option>
                      <option value="kaufpreis">Kaufpreis</option>
                      {(erwerbe.find((e) => e.id === Number(a.erwerb))?.nebenkosten_positionen ?? [])
                        .filter((p) => p.traeger === "kaeufer")
                        .map((p) => <option key={p.id} value={p.id}>
                          {nkText(p.art)}{p.bezeichnung ? ` – ${p.bezeichnung}` : ""} · {betragAlsText(p.betrag ?? 0)} €
                          {p.bezahlt_am ? " (bezahlt)" : p.bank_bezahlt ? ` · offen ${betragAlsText((p.betrag ?? 0) - p.bank_bezahlt)} €` : " (offen)"}
                        </option>)}
                    </Auswahl>
                  </Feld>
                  {a.nkPosition && a.nkPosition !== "kaufpreis" ? (() => {
                    const e = erwerbe.find((x) => x.id === Number(a.erwerb));
                    const p = a.nkPosition && a.nkPosition !== "kaufpreis"
                      ? e?.nebenkosten_positionen.find((x) => x.id === Number(a.nkPosition)) : null;
                    if (!p) return null;
                    const anteil = parseBetrag(a.betrag) ?? u.rest; // leerer Betrag = Rest des Umsatzes
                    if (p.status !== "schaetzung" && Math.abs((p.betrag ?? 0) - anteil) < 0.005) return null;
                    return (
                      <label className="flex items-center gap-1.5 text-[13px]">
                        <input type="checkbox" checked={a.betragUebernehmen} onChange={(e) => setze(i, { betragUebernehmen: e.target.checked })} />
                        Betrag laut Bank als Rechnungsbetrag übernehmen ({betragAlsText(anteil)} € statt {betragAlsText(p.betrag ?? 0)} €)
                        <span className="text-muted">– ändert die AfA-Bemessungsgrundlage</span>
                      </label>
                    );
                  })() : null}
                </>
              ) : null}
              {a.ziel === "darlehen_auszahlung" ? (
                <Feld label="Darlehen" hinweis="reine Ist-Buchung; der Tilgungsplan wird nicht geändert">
                  <Auswahl value={a.darlehen} onChange={(e) => setze(i, { darlehen: e.target.value })}>
                    <option value="">Bitte wählen</option>
                    {darlehen.data?.map((d) => <option key={d.id} value={d.id}>{d.kreditgeber} · {betragAlsText(d.ursprungsbetrag)} €</option>)}
                  </Auswahl>
                </Feld>
              ) : null}
              {a.ziel === "bankentgelt" ? (
                <>
                  <Feld label="Unterart">
                    <Auswahl value={a.bankentgeltArt} onChange={(e) => setze(i, { bankentgeltArt: e.target.value })}>
                      <option value="kontofuehrung">Kontoführung, Buchungsposten, Kartenentgelt</option>
                      <option value="sollzinsen">Sollzinsen (Dispo-/Überziehungszinsen)</option>
                      <option value="sonstiges_entgelt">Sonstiges Entgelt</option>
                    </Auswahl>
                  </Feld>
                  <BankentgeltEinheiten konto={konto} buchungstag={u.buchungstag} entwurf={a}
                    setze={(teil) => setze(i, teil)} einheiten={einheiten.data ?? []} objekte={immobilien.data ?? []} />
                  {konto?.art === "gemischt" ? <span className="text-[12.5px] text-muted">Anteil privat? Ggf. weiteren Anteil (privat) hinzufügen und aufteilen.</span> : null}
                </>
              ) : null}
              {a.ziel === "ruecklage" ? (
                <RuecklageZuordnung ruecklage={a.ruecklage} typ={a.ruecklageTyp || (eingang ? "entnahme" : "einlage")} setzen={(teil) => setze(i, teil)}
                  betrag={parseBetrag(a.betrag) ?? u.rest} buchungstag={u.buchungstag} umsatzId={u.id} />
              ) : null}
              {a.ziel === "tilgungsersatz" ? (
                <ErsatzZuordnung vertrag={a.ersatz} art={a.ersatzArt || (eingang ? "auszahlung" : "beitrag")} eingang={eingang} setzen={(teil) => setze(i, teil)}
                  betrag={parseBetrag(a.betrag) ?? u.rest} buchungstag={u.buchungstag} />
              ) : null}
              {a.ziel === "kapitalertrag" ? (
                <span className="text-[12.5px] text-muted">Kapitalertrag – nicht Anlage V: reine Einordnung ohne Buchung.</span>
              ) : null}
              {a.ziel === "ruecklastschrift" ? (
                rueckKandidaten.length ? (
                  <Feld label="Zurückgebuchte Gutschrift" hinweis="frühere Zuordnung wird storniert">
                    <Auswahl value={a.bezug} onChange={(e) => setze(i, { bezug: e.target.value })}>
                      <option value="">Bitte wählen</option>
                      {rueckKandidaten.map((v) => <option key={v.bezug_umsatz_id!} value={v.bezug_umsatz_id!}>{v.bezug_text}</option>)}
                    </Auswahl>
                  </Feld>
                ) : <span className="text-[12.5px] text-muted">Keine passende Gutschrift (gleicher Betrag, letzte 90 Tage) gefunden.</span>
              ) : null}
              <Feld label="Notiz" hinweis="optional"><Eingabe value={a.notiz} onChange={(e) => setze(i, { notiz: e.target.value })} /></Feld>
              {anteile.length > 1 ? <Button className="self-end" groesse="klein" variante="leise" onClick={() => setAnteile(anteile.filter((_, j) => j !== i))}>Anteil entfernen</Button> : null}
            </fieldset>
          ))}
          <Button className="self-start" groesse="klein" onClick={() => setAnteile([...anteile, leer("")])}>Weiteren Anteil hinzufügen</Button>
          {fehler.length ? <p className="m-0 text-[12.5px] text-muted">{fehler.join(" · ")}</p> : null}
          {zuordnen.isError ? <Hinweis art="fehler">{zuordnen.error.message}</Hinweis> : null}
          <span className="flex flex-wrap gap-2">
            <Button variante="primaer" disabled={!!fehler.length || zuordnen.isPending} onClick={() => speichern(false)}>Zuordnung bestätigen</Button>
            {weiter && (ohneBetrag > 0 || Math.abs(summe - u.rest) < 0.005) ? (
              <Button disabled={!!fehler.length || zuordnen.isPending} onClick={() => speichern(true)}>Bestätigen und weiter</Button>
            ) : null}
            <Button onClick={schliessen}>Schließen</Button>
          </span>
        </>
      ) : (
        <span className="flex gap-2"><Hinweis art="info">Dieser Umsatz ist vollständig zugeordnet.</Hinweis><Button onClick={schliessen}>Schließen</Button></span>
      )}
      {/* Korrektur der Einheit über die vorhandene Belegbearbeitung; falscher Beleg: Storno und neu zuordnen. */}
      {beleg ? (beleg.grundsteuerbescheid_id
        ? <GrundsteuerbescheidDialog id={beleg.grundsteuerbescheid_id} schliessen={() => setBeleg(null)} />
        : beleg.gruppe_id
          ? <AusgabengruppeDialog art="ausgabe" id={beleg.gruppe_id} schliessen={() => setBeleg(null)} />
          : <AusgabeDialog ausgabe={beleg} schliessen={() => setBeleg(null)} />) : null}
    </div>
  );
}
