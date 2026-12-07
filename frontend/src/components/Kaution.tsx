// Kautionskonto eines Vertrags (Entscheidung 3.5) mit Kautionsanteilen je Partei/gemeinsam
//: bei einem Anteil wie bisher, bei mehreren eine Anteilsliste mit Anlegen/Ändern/
// Auflösen (Übernahme mit Beleg oder Notiz), Bewegungen je Anteil sowie Rückzahlungs- und
// Verrechnungsvorschlag (nur Anzeige, keine automatische Buchung). Höchstgrenzen-Hinweis (§ 551)
// kommt aus der API (app/services/kaution.py anteile_hinweise).
import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Auswahl, Betrag, BetragEingabe, Button, Datum, Dialog, Eingabe, FehlerAnzeige, Feld, Hinweis, Kennzahl, Laden, Panel, StatusAnzeige, Tabelle, formatEUR } from "../design";
import type { Spalte, Status } from "../design";
import {
  useAnteilBewegung,
  useKautionEinzahlen,
  useKautionsanteilAendern,
  useKautionsanteilAnlegen,
  useKautionsanteilAufloesen,
  useKautionsanteile,
  useKautionsbewegung,
  useKautionsbewegungLoeschen,
  useKautionskonto,
  useVerrechnungsVorschlag,
} from "../api/mietkonto";
import type { Kautionsanteil } from "../api/mietkonto";
import { dateiUrl, useDokumente } from "../api/dokumente";
import BelegAuswahl from "./BelegAuswahl";
import type { Mietvertrag } from "../api/stammdaten";
import type { Schemas } from "../api/client";
import { betragAlsText, betragOptional, datumOptional, heute, parseBetrag } from "../lib/zahlen";

const TYPEN: Record<string, string> = { zinsen: "Zinsen", rueckzahlung: "Rückzahlung", einbehalt: "Einbehalt" };
const STATUS_TEXT: Record<string, string> = { keine: "keine Kaution", offen: "offen", vollstaendig: "vollständig", abgerechnet: "abgerechnet" };

// Vorläufige Regel wie bei den Parteien (app/api/miete.py anteil_aendern): Übernahme ohne Beleg nur mit Notiz ≥ 5 Zeichen
const UEBERNAHME_REGEL = "Übernahme des Anteils ohne Beleg nur mit Notiz (mindestens 5 Zeichen).";

function parteiName(vertrag: Mietvertrag, parteiId: number | null | undefined): string {
  if (parteiId == null) return "gemeinsam";
  return vertrag.parteien.find((p) => p.id === parteiId)?.name ?? "gemeinsam";
}

function anteilText(vertrag: Mietvertrag, a: Pick<Kautionsanteil, "partei_id" | "betrag"> | undefined): string {
  if (!a) return "–";
  return `${parteiName(vertrag, a.partei_id)} · ${a.betrag != null ? formatEUR(a.betrag) : "–"}`;
}

export function KautionBereich({ vertrag }: { vertrag: Mietvertrag }) {
  const vertragId = vertrag.id;
  const konto = useKautionskonto(vertragId);
  const anteileQ = useKautionsanteile(vertragId);
  const dokumente = useDokumente("mietvertrag", vertragId);
  const einzahlen = useKautionEinzahlen(vertragId);
  const buchen = useKautionsbewegung(vertragId);
  const anteilBewegung = useAnteilBewegung(vertragId);
  const loeschen = useKautionsbewegungLoeschen(vertragId);
  const anlegen = useKautionsanteilAnlegen(vertragId);
  const aendern = useKautionsanteilAendern(vertragId);
  const aufloesen = useKautionsanteilAufloesen(vertragId);
  const verrechnung = useVerrechnungsVorschlag(vertragId);
  const [art, setArt] = useState<"einzahlung" | "zinsen" | "rueckzahlung" | "einbehalt">("einzahlung");
  const [datum, setDatum] = useState(heute());
  const [betrag, setBetrag] = useState("");
  const [notiz, setNotiz] = useState("");
  const [anteilId, setAnteilId] = useState("");
  const [formFehler, setFormFehler] = useState("");
  const [dialog, setDialog] = useState<null | { art: "anlegen" } | { art: "aendern"; anteil: Kautionsanteil } | { art: "aufloesen"; anteil: Kautionsanteil }>(null);
  const [verrechnen, setVerrechnen] = useState("");

  const anteile = anteileQ.data?.anteile ?? [];
  const mehrere = anteile.length > 1;

  if (konto.isPending || anteileQ.isPending) return <Panel titel="Kaution"><Laden /></Panel>;
  if (konto.isError) return <Panel titel="Kaution"><FehlerAnzeige fehler={konto.error} erneut={() => konto.refetch()} /></Panel>;
  const k = konto.data;
  const fehler = einzahlen.error ?? buchen.error ?? anteilBewegung.error ?? anlegen.error ?? aendern.error ?? aufloesen.error;

  const absenden = async () => {
    setFormFehler("");
    const wert = parseBetrag(betrag);
    if (!wert || wert <= 0) return;
    if (mehrere && !anteilId) {
      setFormFehler("Bitte den Kautionsanteil wählen.");
      return;
    }
    try {
      if (art === "einzahlung") {
        await einzahlen.mutateAsync({ datum, betrag: wert, kommentar: notiz.trim() || null, kautionsanteil_id: mehrere ? Number(anteilId) : null });
      } else if (mehrere) {
        await anteilBewegung.mutateAsync({ anteilId: Number(anteilId), body: { datum, typ: art, betrag: wert, notiz: notiz.trim() || null } });
      } else {
        await buchen.mutateAsync({ datum, typ: art, betrag: wert, notiz: notiz.trim() || null });
      }
      setBetrag("");
      setNotiz("");
    } catch {
      // Meldung erscheint unten
    }
  };

  const anteilSpalten: Spalte<Kautionsanteil>[] = [
    {
      kopf: "Partei",
      breite: "minmax(150px, 1.5fr)",
      zelle: (a) => (
        <span className="flex flex-col gap-0.5">
          <span className="font-medium">{parteiName(vertrag, a.partei_id)}</span>
          {a.notiz ? <span className="text-[12px] text-muted">Notiz: {a.notiz}</span> : null}
        </span>
      ),
    },
    { kopf: "Vereinbart", breite: "minmax(100px, 1fr)", rechts: true, zelle: (a) => <Betrag wert={a.betrag} waehrung /> },
    { kopf: "Raten", breite: "minmax(60px, 0.6fr)", rechts: true, zelle: (a) => <span className="font-mono">{a.raten ?? 1}</span> },
    {
      kopf: "Zahler",
      breite: "minmax(140px, 1.4fr)",
      zelle: (a) => <span>{a.zahler_art === "dritter" ? `Dritter: ${a.zahler_name ?? "–"}` : "Mieter"}</span>,
    },
    {
      kopf: "Rückzahlung (Vorschlag)",
      breite: "minmax(160px, 1.6fr)",
      zelle: (a) => <span>{a.rueckzahlung_vorschlag.an === "dritter" ? `an Dritten: ${a.rueckzahlung_vorschlag.name}` : `an Partei: ${a.rueckzahlung_vorschlag.name}`}</span>,
    },
    {
      kopf: "Abtretung",
      breite: "minmax(140px, 1.4fr)",
      zelle: (a) => (
        <span className="flex flex-col gap-0.5">
          {a.abtretung_angezeigt_am ? <Datum iso={a.abtretung_angezeigt_am} /> : <span className="text-muted">–</span>}
          {a.abtretung_dokument_id ? (
            <a href={dateiUrl(a.abtretung_dokument_id)} target="_blank" rel="noreferrer" className="text-[12px] text-accent-text underline">Beleg ansehen</a>
          ) : null}
        </span>
      ),
    },
    { kopf: "Anlage", breite: "minmax(140px, 1.4fr)", zelle: (a) => <span className="text-[13px]">{a.anlage ?? "–"}</span> },
    { kopf: "Eingezahlt", breite: "minmax(90px, 0.9fr)", rechts: true, zelle: (a) => <Betrag wert={a.eingezahlt} /> },
    { kopf: "Bestand", breite: "minmax(90px, 0.9fr)", rechts: true, zelle: (a) => <Betrag wert={a.bestand} className="font-semibold" /> },
    {
      kopf: "",
      breite: "minmax(170px, 1.7fr)",
      rechts: true,
      zelle: (a) => (
        <span className="flex justify-end gap-1">
          <Button groesse="klein" variante="leise" onClick={() => setDialog({ art: "aendern", anteil: a })}>Ändern</Button>
          <Button groesse="klein" variante="leise" aria-label={`Kautionsanteil ${parteiName(vertrag, a.partei_id)} auflösen`} onClick={() => setDialog({ art: "aufloesen", anteil: a })}>Auflösen</Button>
        </span>
      ),
    },
  ];

  return (
    <Panel
      titel="Kaution"
      aktionen={
        <>
          <Button groesse="klein" variante="primaer" onClick={() => setDialog({ art: "anlegen" })}>Kautionsanteil anlegen</Button>
          <StatusAnzeige status={(k.status === "vollstaendig" || k.status === "abgerechnet" ? "bezahlt" : k.status === "offen" ? "offen" : "hinweis") as Status}>{STATUS_TEXT[k.status]}</StatusAnzeige>
        </>
      }
    >
      <div className="flex flex-col gap-4 px-4 pb-4">
        <div className="grid grid-cols-[repeat(auto-fit,minmax(150px,1fr))] gap-3">
          <Kennzahl label="Vereinbart" wert={formatEUR(k.soll)} hinweis={k.raten > 1 ? `in ${k.raten} Raten` : undefined} />
          <Kennzahl label="Eingezahlt" wert={formatEUR(k.eingezahlt)} hinweis={k.offen > 0 ? `noch ${formatEUR(k.offen)} offen` : undefined} />
          <Kennzahl label="Bestand" wert={formatEUR(k.bestand)} hinweis={k.anlage ?? "Anlage nicht angegeben"} />
        </div>
        {/* Hinweise aus kautionskonto() und anteile_hinweise() zusammengeführt, jede Meldung nur einmal (Fachentscheidung):
            anteile_hinweise() liefert die §-551-Abs.-1-Meldung im Anteil-Wortlaut, daher diese aus konto.hinweise streichen */}
        {(() => {
          const kontoHinweise = anteileQ.data ? k.hinweise.filter((h) => !h.includes("§ 551 Abs. 1")) : k.hinweise;
          return [...new Set([...kontoHinweise, ...(anteileQ.data?.hinweise ?? [])])].map((h) => <Hinweis key={h} art="warnung">{h}</Hinweis>);
        })()}

        {mehrere ? (
          <section aria-label="Kautionsanteile" className="flex flex-col">
            <h3 className="m-0 mb-1 text-[13px] font-semibold">Kautionsanteile ({anteile.length})</h3>
            <Tabelle spalten={anteilSpalten} zeilen={anteile} schluessel={(a) => a.id} leer="Keine Anteile." mindestbreite={1180} />
          </section>
        ) : null}

        {k.ratenplan.length > 1 ? (
          <section aria-label="Ratenplan" className="flex flex-col">
            <h3 className="m-0 mb-1 text-[13px] font-semibold">Ratenplan (§ 551 Abs. 2 BGB)</h3>
            {k.ratenplan.map((r, i) => (
              <div key={r.faellig_am} className="grid grid-cols-[1fr_auto_auto] items-center gap-3 border-t border-line-soft py-1.5 text-sm">
                <span>{i + 1}. Rate · fällig <Datum iso={r.faellig_am} /></span>
                <Betrag wert={r.betrag} />
                <StatusAnzeige status={r.status as Status} />
              </div>
            ))}
          </section>
        ) : null}

        <section aria-label="Kautionsbuchungen" className="flex flex-col">
          <h3 className="m-0 mb-1 text-[13px] font-semibold">Buchungen</h3>
          {k.einzahlungen.length + k.bewegungen.length === 0 ? <span className="text-sm text-muted">Noch keine Buchungen.</span> : null}
          {[
            ...k.einzahlungen.map((z) => ({ key: `z${z.id}`, datum: z.datum, text: "Einzahlung", betrag: z.betrag, notiz: z.kommentar, id: null as number | null, minus: false, anteil: null as number | null })),
            ...k.bewegungen.map((b) => ({ key: `b${b.id}`, datum: b.datum, text: TYPEN[b.typ] ?? b.typ, betrag: b.betrag, notiz: b.notiz, id: b.id, minus: b.typ !== "zinsen", anteil: b.kautionsanteil_id ?? null })),
          ]
            .sort((a, b) => a.datum.localeCompare(b.datum))
            .map((x) => (
              <div key={x.key} className="flex items-center justify-between gap-3 border-t border-line-soft py-1.5 text-sm">
                <span>
                  <Datum iso={x.datum} /> · {x.text}
                  {mehrere && x.anteil !== null ? <span className="text-muted"> · {parteiName(vertrag, anteile.find((a) => a.id === x.anteil)?.partei_id)}</span> : null}
                  {x.notiz ? <span className="text-muted"> · {x.notiz}</span> : null}
                </span>
                <span className="flex items-center gap-2">
                  <Betrag wert={x.minus ? -x.betrag : x.betrag} />
                  {x.id !== null ? <Button groesse="klein" variante="leise" aria-label="Buchung löschen" onClick={() => loeschen.mutate(x.id!)}>×</Button> : null}
                </span>
              </div>
            ))}
        </section>

        <form
          aria-label="Kaution buchen"
          className="flex flex-wrap items-end gap-3 border-t border-line pt-4"
          onSubmit={(e) => {
            e.preventDefault();
            void absenden();
          }}
        >
          <Feld label="Art">
            <Auswahl value={art} onChange={(e) => setArt(e.target.value as typeof art)}>
              <option value="einzahlung">Einzahlung</option>
              <option value="zinsen">Zinsen</option>
              <option value="einbehalt">Einbehalt</option>
              <option value="rueckzahlung">Rückzahlung</option>
            </Auswahl>
          </Feld>
          {mehrere ? (
            <Feld label="Kautionsanteil" fehler={formFehler || undefined}>
              <Auswahl value={anteilId} onChange={(e) => setAnteilId(e.target.value)} aria-invalid={!!formFehler}>
                <option value="">Bitte wählen</option>
                {anteile.map((a) => <option key={a.id} value={a.id}>{anteilText(vertrag, a)}</option>)}
              </Auswahl>
            </Feld>
          ) : null}
          <Feld label="Datum"><Eingabe type="date" value={datum} onChange={(e) => setDatum(e.target.value)} /></Feld>
          <Feld label="Betrag (€)"><BetragEingabe value={betrag} onChange={(e) => setBetrag(e.target.value)} placeholder="0,00" className="w-28" /></Feld>
          <Feld label="Notiz" hinweis="optional"><Eingabe value={notiz} onChange={(e) => setNotiz(e.target.value)} /></Feld>
          <Button type="submit" variante="primaer" disabled={!parseBetrag(betrag) || einzahlen.isPending || buchen.isPending || anteilBewegung.isPending}>Buchen</Button>
        </form>
        {formFehler ? <Hinweis art="fehler">{formFehler}</Hinweis> : null}
        {fehler ? <Hinweis art="fehler" titel="Nicht gebucht">{fehler.message}</Hinweis> : null}

        {vertrag.enddatum ? (
          <section aria-label="Verrechnungsvorschlag" className="flex flex-col gap-2 border-t border-line pt-4">
            <h3 className="m-0 text-[13px] font-semibold">Verrechnung bei Vertragsende (nur Vorschlag, keine Buchung)</h3>
            <div className="flex flex-wrap items-end gap-3">
              <Feld label="Betrag (€)" hinweis="z. B. offene Forderung, die von der Kaution einbehalten werden soll">
                <BetragEingabe value={verrechnen} onChange={(e) => setVerrechnen(e.target.value)} placeholder="0,00" className="w-28" />
              </Feld>
              <Button
                groesse="klein"
                disabled={!((parseBetrag(verrechnen) ?? 0) > 0) || verrechnung.isPending}
                onClick={() => void verrechnung.mutateAsync(parseBetrag(verrechnen)!).catch(() => undefined)}
              >
                Vorschlag anzeigen
              </Button>
            </div>
            {verrechnung.isError ? <Hinweis art="fehler">{verrechnung.error.message}</Hinweis> : null}
            {verrechnung.data ? (
              <ul className="m-0 flex list-none flex-col gap-1 p-0 text-sm" aria-label="Verrechnungsvorschlag je Anteil">
                {(verrechnung.data.anteile as { kautionsanteil_id: number; betrag: number }[]).map((t) => (
                  <li key={t.kautionsanteil_id} className="flex justify-between gap-3 border-t border-line-soft py-1">
                    <span>{anteilText(vertrag, anteile.find((a) => a.id === t.kautionsanteil_id))}</span>
                    <Betrag wert={t.betrag} waehrung />
                  </li>
                ))}
                <li className="text-[12.5px] text-muted">Anteilig nach Anteilshöhe, Cent-Reste nach dem größten Rest verteilt. Wird nicht automatisch gebucht.</li>
              </ul>
            ) : null}
          </section>
        ) : null}
      </div>

      {dialog?.art === "anlegen" ? (
        <AnteilDialog vertrag={vertrag} dokumente={dokumente.data ?? []} anteil={null} mutation={anlegen} schliessen={() => setDialog(null)} />
      ) : null}
      {dialog?.art === "aendern" ? (
        <AnteilDialog vertrag={vertrag} dokumente={dokumente.data ?? []} anteil={dialog.anteil} mutation={aendern} schliessen={() => setDialog(null)} />
      ) : null}
      {dialog?.art === "aufloesen" ? (
        <Dialog
          offen
          titel={`Kautionsanteil auflösen: ${parteiName(vertrag, dialog.anteil.partei_id)}?`}
          beiSchliessen={() => setDialog(null)}
          aktionen={
            <>
              <Button variante="leise" onClick={() => setDialog(null)}>Abbrechen</Button>
              <Button
                variante="gefahr"
                disabled={aufloesen.isPending}
                onClick={async () => {
                  try {
                    await aufloesen.mutateAsync(dialog.anteil.id);
                    setDialog(null);
                  } catch {
                    // 409 erscheint im Dialog
                  }
                }}
              >
                Auflösen
              </Button>
            </>
          }
        >
          <p className="m-0">Der Anteil wird entfernt. Das geht nur, solange keine Bewegungen und keine Kautionseingänge dem Anteil zugeordnet sind.</p>
          {aufloesen.isError ? <div className="mt-3"><Hinweis art="fehler">{aufloesen.error.message}</Hinweis></div> : null}
        </Dialog>
      ) : null}
    </Panel>
  );
}

const anteilSchema = z.object({
  partei_id: z.string(),
  betrag: betragOptional,
  raten: z.enum(["1", "2", "3"]),
  zahler_art: z.enum(["mieter", "dritter"]),
  zahler_name: z.string().max(200),
  rueckzahlung_an: z.enum(["mieter", "dritter"]),
  rueckzahlung_name: z.string().max(200),
  abtretung_angezeigt_am: datumOptional,
  anlage: z.string().max(300),
  notiz: z.string().max(500),
});
type AnteilFormular = z.infer<typeof anteilSchema>;

function AnteilDialog({ vertrag, dokumente, anteil, mutation, schliessen }: {
  vertrag: Mietvertrag;
  dokumente: { id: number; dateiname: string }[];
  anteil: Kautionsanteil | null;
  mutation: ReturnType<typeof useKautionsanteilAnlegen> | ReturnType<typeof useKautionsanteilAendern>;
  schliessen: () => void;
}) {
  const neu = anteil === null;
  const [beleg, setBeleg] = useState<number | null>(anteil?.abtretung_dokument_id ?? null);
  const [regelFehler, setRegelFehler] = useState("");
  const { register, handleSubmit, formState, watch } = useForm<AnteilFormular>({
    resolver: zodResolver(anteilSchema),
    defaultValues: {
      partei_id: anteil?.partei_id ? String(anteil.partei_id) : "",
      betrag: betragAlsText(anteil?.betrag),
      raten: String(anteil?.raten ?? 1) as "1" | "2" | "3",
      zahler_art: anteil?.zahler_art === "dritter" ? "dritter" : "mieter",
      zahler_name: anteil?.zahler_name ?? "",
      rueckzahlung_an: anteil?.rueckzahlung_an === "dritter" ? "dritter" : "mieter",
      rueckzahlung_name: anteil?.rueckzahlung_name ?? "",
      abtretung_angezeigt_am: anteil?.abtretung_angezeigt_am ?? "",
      anlage: anteil?.anlage ?? "",
      notiz: anteil?.notiz ?? "",
    },
  });
  const f = formState.errors;
  const zahlerDritter = watch("zahler_art") === "dritter";
  const rueckDritter = watch("rueckzahlung_an") === "dritter";
  const parteiGeaendert = !neu && watch("partei_id") !== (anteil?.partei_id ? String(anteil.partei_id) : "");

  const absenden = handleSubmit(async (w) => {
    setRegelFehler("");
    if (parteiGeaendert && !beleg && w.notiz.trim().length < 5) {
      setRegelFehler(UEBERNAHME_REGEL);
      return;
    }
    const body: Schemas["KautionsanteilIn"] = {
      partei_id: w.partei_id ? Number(w.partei_id) : null,
      betrag: parseBetrag(w.betrag),
      raten: Number(w.raten),
      zahler_art: w.zahler_art,
      zahler_name: w.zahler_art === "dritter" ? w.zahler_name.trim() || null : null,
      rueckzahlung_an: w.rueckzahlung_an,
      rueckzahlung_name: w.rueckzahlung_an === "dritter" ? w.rueckzahlung_name.trim() || null : null,
      abtretung_angezeigt_am: w.abtretung_angezeigt_am || null,
      abtretung_dokument_id: beleg,
      anlage: w.anlage.trim() || null,
      notiz: w.notiz.trim() || null,
    };
    try {
      if (neu) {
        await (mutation as ReturnType<typeof useKautionsanteilAnlegen>).mutateAsync(body);
      } else {
        // partei_id nur mitsenden, wenn sie sich ändert (sonst greift die Übernahme-Regel unnötig)
        const update: Schemas["KautionsanteilUpdate"] = { ...body };
        if (!parteiGeaendert) delete update.partei_id;
        await (mutation as ReturnType<typeof useKautionsanteilAendern>).mutateAsync({ anteilId: anteil!.id, body: update });
      }
      schliessen();
    } catch {
      // Fehlermeldung steht als Hinweis im Dialog
    }
  });

  return (
    <Dialog offen breit titel={neu ? "Kautionsanteil anlegen" : `Kautionsanteil ändern: ${parteiName(vertrag, anteil?.partei_id)}`} beiSchliessen={schliessen}>
      <form onSubmit={(e) => void absenden(e).catch(() => undefined)} noValidate className="flex flex-col gap-3">
        <div className="grid grid-cols-2 gap-3">
          <Feld label="Partei" hinweis={neu ? "leer = gemeinsam" : "Wechsel = Übernahme durch die andere Partei, ohne Geldbewegung"}>
            <Auswahl {...register("partei_id")}>
              <option value="">gemeinsam</option>
              {vertrag.parteien.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </Auswahl>
          </Feld>
          <Feld label="Betrag (€)" fehler={f.betrag?.message}><BetragEingabe {...register("betrag")} placeholder="0,00" aria-invalid={!!f.betrag} /></Feld>
          <Feld label="Raten">
            <Auswahl {...register("raten")}>
              <option value="1">auf einmal</option>
              <option value="2">2 Raten</option>
              <option value="3">3 Raten</option>
            </Auswahl>
          </Feld>
          <Feld label="Zahler">
            <Auswahl {...register("zahler_art")}>
              <option value="mieter">Mieter</option>
              <option value="dritter">Dritter (z. B. Jobcenter)</option>
            </Auswahl>
          </Feld>
          {zahlerDritter ? <Feld label="Name des zahlenden Dritten"><Eingabe {...register("zahler_name")} placeholder="z. B. TEST-Jobcenter" /></Feld> : null}
          <Feld label="Rückzahlung an">
            <Auswahl {...register("rueckzahlung_an")}>
              <option value="mieter">die Partei</option>
              <option value="dritter">einen Dritten (z. B. abgetreten)</option>
            </Auswahl>
          </Feld>
          {rueckDritter ? <Feld label="Name des Rückzahlungsberechtigten"><Eingabe {...register("rueckzahlung_name")} placeholder="z. B. TEST-Jobcenter" /></Feld> : null}
          <Feld label="Abtretung angezeigt am" fehler={f.abtretung_angezeigt_am?.message} hinweis="optional"><Eingabe type="date" {...register("abtretung_angezeigt_am")} aria-invalid={!!f.abtretung_angezeigt_am} /></Feld>
          <Feld label="Anlage" hinweis="z. B. eigenes Kautionskonto bei …"><Eingabe {...register("anlage")} /></Feld>
        </div>
        <BelegAuswahl
          label="Abtretungsbeleg"
          wert={beleg}
          setzen={setBeleg}
          dokumente={dokumente}
          ziel={{ typ: "mietvertrag", id: vertrag.id, kategorie: "mietvertrag" }}
        />
        <Feld label="Notiz" hinweis={parteiGeaendert ? UEBERNAHME_REGEL : "optional"} fehler={regelFehler || f.notiz?.message}>
          <Eingabe {...register("notiz")} aria-invalid={!!(regelFehler || f.notiz)} />
        </Feld>
        {mutation.isError ? <Hinweis art="fehler" titel="Nicht gespeichert">{mutation.error.message}</Hinweis> : null}
        <div className="flex justify-end gap-2">
          <Button variante="leise" onClick={schliessen}>Abbrechen</Button>
          <Button type="submit" variante="primaer" disabled={formState.isSubmitting}>Speichern</Button>
        </div>
      </form>
    </Dialog>
  );
}
