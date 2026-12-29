// Objekt mit Einheiten und Verträgen; Einheit anlegen (Plan-Schritt 2.4).
import Ueberschuss from "../components/charts/Ueberschuss";
import MieteInflation from "../components/charts/MieteInflation";
import { VorschlagLink } from "../components/VorschlagLink";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { formatEUR,
  Auswahl,
  Betrag,
  BetragEingabe,
  Block,
  BlockAnordnenKnopf,
  BlockListe,
  BlockSeite,
  Button,
  Datum,
  Dialog,
  Eingabe,
  FehlerAnzeige,
  Feld,
  Hinweis,
  Laden,
  Leer,
  Panel,
  SeitenKopf,
  Tabelle,
} from "../design";
import type { Spalte } from "../design";
import {
  BUNDESLAENDER,
  useImmobilieAendern,
  aktiverVertragFuer,
  bankberichtUrl,
  erwerbName,
  useEinheitAendern,
  useErwerbAendern,
  useErwerbAnlegen,
  useErwerbLoeschen,
  useErwerbe,
  einheitName,
  parteienTextVertrag,
  useEinheitAnlegen,
  useEinheitLoeschen,
  useEinheiten,
  useImmobilien,
  useMieter,
  useVertraege,
} from "../api/stammdaten";
import type { Einheit, Erwerb } from "../api/stammdaten";
import { usePortfolioKpis } from "../api/portfolio";
import { BilderBereich } from "../components/Bilder";
import { EinheitBearbeiten } from "../components/EinheitBearbeiten";
import { betragAlsText, betragOptional, betragPflicht, datumOptional, datumPflicht, heute, parseBetrag } from "../lib/zahlen";
import { DokumenteBereich } from "../components/Dokumente";
import { NebenkostenEditor } from "../components/Nebenkosten";
import { useDokumente } from "../api/dokumente";
import { useDarlehen } from "../api/finanzierung";
import { ERWERB_ARTEN, UNENTGELTLICH, positionAusApi, positionenFuerApi } from "../lib/erwerb";
import type { PositionEntwurf } from "../lib/erwerb";
import { meaFuerApi, meaText } from "../lib/mea";
import { EINHEIT_TYPEN, einheitSchema, zimmerParsen, zimmerText } from "../lib/einheit";
import type { EinheitFormular } from "../lib/einheit";
import { afaSatzUeblich } from "../api/steuer";
import { BewirtschaftungObjekt } from "../components/Bewirtschaftung";
import { RuecklagenBereich } from "../components/Ruecklagen";
import { BewertungBereich } from "../components/Bewertungen";
import { MietwertBereich } from "../components/Mietwert";
import { RenditeObjekt } from "../components/Rendite";
import { EigentumBereich } from "../components/Eigentum";

export default function ObjektDetail() {
  const id = Number(useParams().id);
  const immobilien = useImmobilien();
  const einheiten = useEinheiten();
  const vertraege = useVertraege();
  const mieter = useMieter();
  const erwerbe = useErwerbe();
  const objektAendern = useImmobilieAendern();
  const kpis = usePortfolioKpis();
  const loeschen = useEinheitLoeschen();
  const [zuLoeschen, setZuLoeschen] = useState<Einheit | null>(null);
  const [bearbeiten, setBearbeiten] = useState<Einheit | null>(null);
  const [bilderFuer, setBilderFuer] = useState<number | null>(null);
  const einheitAendern = useEinheitAendern();
  const [erwerbDialog, setErwerbDialog] = useState<Erwerb | "neu" | null>(null);

  if (immobilien.isPending) return <Panel><Laden /></Panel>;
  if (immobilien.isError) return <Panel><FehlerAnzeige fehler={immobilien.error} erneut={() => immobilien.refetch()} /></Panel>;
  const objekt = immobilien.data.find((i) => i.id === id);
  if (!objekt) {
    return (
      <Panel>
        <Leer titel="Objekt nicht gefunden" aktion={<Link to="/objekte" className="text-accent-text underline">Zu den Objekten</Link>} />
      </Panel>
    );
  }

  const meineEinheiten = (einheiten.data ?? []).filter((e) => e.immobilie_id === id);
  const h = heute();
  const aktiverVertrag = (e: Einheit) => aktiverVertragFuer(e.id, vertraege.data, h);
  const kauf = kpis.data?.pro_objekt.find((o) => o.immobilie_id === id);
  // Erwerbe mit Einheiten in diesem Objekt, dazu noch nicht zugeordnete Erwerbe
  const meineErwerbe = (erwerbe.data ?? []).filter((e) => e.immobilie_ids.includes(id) || e.einheit_ids.length === 0);

  const spalten: Spalte<Einheit>[] = [
    { kopf: "Einheit", breite: "minmax(160px, 1.6fr)", zelle: (e) => <Link to={`/einheiten/${e.id}`} className="font-semibold text-ink hover:underline">{e.bezeichnung || e.typ}</Link> },
    { kopf: "Typ", breite: "minmax(100px, 1fr)", zelle: (e) => e.typ },
    { kopf: "Fläche", breite: "minmax(80px, 0.8fr)", rechts: true, zelle: (e) => (e.flaeche ? <span className="font-mono tabular-nums">{String(e.flaeche).replace(".", ",")} m²</span> : "–") },
    { kopf: "Zimmer", breite: "minmax(70px, 0.6fr)", rechts: true, zelle: (e) => zimmerText(e.zimmeranzahl) || "–" },
    {
      kopf: "Anteil (MEA)",
      breite: "minmax(96px, 0.8fr)",
      rechts: true,
      // Lange Brüche (z. B. 4888/1000000) dürfen nach dem Schrägstrich umbrechen, statt die Spalte zu sprengen.
      zelle: (e) => {
        const text = meaText(e.mea_zaehler, e.mea_nenner);
        if (!text) return "–";
        const [z, n] = text.split("/");
        return <span className="font-mono text-[12.5px] tabular-nums" title={text}>{z}/<wbr />{n}</span>;
      },
    },
    {
      kopf: "Erwerb",
      breite: "minmax(140px, 1.3fr)",
      zelle: (e) =>
        e.erwerb_id ? (
          <span className="text-[13px]">{erwerbName(erwerbe.data?.find((x) => x.id === e.erwerb_id))}</span>
        ) : (
          <span className="text-[13px] text-note">nicht zugeordnet</span>
        ),
    },
    {
      kopf: "Aktueller Vertrag",
      breite: "minmax(180px, 1.6fr)",
      zelle: (e) => {
        const v = aktiverVertrag(e);
        return v ? (
          <Link to={`/vertraege/${v.id}`} className="text-ink hover:underline">
            {parteienTextVertrag(v, h, mieter.data)}
          </Link>
        ) : (
          <span className="text-muted">frei</span>
        );
      },
    },
    {
      kopf: "",
      breite: "minmax(230px, 1.5fr)",
      rechts: true,
      zelle: (e) => (
        <span className="flex justify-end gap-1">
          <Button groesse="klein" variante="leise" aria-label={`Bilder und Grundrisse von ${einheitName(e)}`} onClick={() => setBilderFuer(e.id)}>Bilder</Button>
          <Button groesse="klein" variante="leise" aria-label={`${einheitName(e)} bearbeiten`} onClick={() => setBearbeiten(e)}>Bearbeiten</Button>
          <Button groesse="klein" variante="leise" aria-label={`${einheitName(e)} löschen`} onClick={() => setZuLoeschen(e)}>Löschen</Button>
        </span>
      ),
    },
  ];

  return (
    <BlockSeite seite="objekt">
      <SeitenKopf
        zurueck={<Link to="/objekte" className="text-[13px] text-muted no-underline hover:text-ink">← Objekte</Link>}
        titel={objekt.name}
        unter={objekt.adresse}
        aktionen={<>
          <VorschlagLink objektId={objekt.id} />
          <a href={bankberichtUrl(objekt.id)} target="_blank" rel="noreferrer" className="inline-flex h-10 items-center rounded-lg border border-line px-4 text-sm text-ink no-underline hover:bg-raised">
            Bankbericht (PDF)
          </a>
          <BlockAnordnenKnopf />
        </>}
      />
      <BlockListe>
      <Block id="kennzahlen" titel="Kennzahlen" frei>
      <div className="grid grid-cols-[repeat(auto-fit,minmax(180px,1fr))] gap-3 text-sm">
        <Panel><div className="flex flex-col gap-1 px-4 py-3.5"><span className="text-[12.5px] text-muted">Erster Erwerb</span><Datum iso={kauf?.erstes_kaufdatum} /></div></Panel>
        <Panel>
          <div className="flex flex-col gap-1 px-4 py-3.5">
            <span className="text-[12.5px] text-muted">Kaufpreis (Summe der Erwerbe)</span>
            {kauf && kauf.kaufpreis_summe === null ? <span className="text-note">Aufteilung fehlt</span> : <Betrag wert={kauf?.kaufpreis_summe} waehrung />}
          </div>
        </Panel>
        <Panel>
          <div className="flex flex-col gap-1 px-4 py-3.5">
            <label htmlFor="bundesland" className="text-[12.5px] text-muted">Bundesland (Feiertage für die Fälligkeit)</label>
            <Auswahl
              id="bundesland"
              value={objekt.bundesland ?? ""}
              onChange={(ev) => objektAendern.mutate({ id: objekt.id, body: { bundesland: ev.target.value || null } })}
            >
              <option value="">nicht angegeben (nur bundesweite)</option>
              {BUNDESLAENDER.map(([k, n]) => <option key={k} value={k}>{n}</option>)}
            </Auswahl>
          </div>
        </Panel>
        <Panel><div className="flex flex-col gap-1 px-4 py-3.5"><span className="text-[12.5px] text-muted">Einheiten</span><span className="font-mono">{meineEinheiten.length}</span></div></Panel>
        <Panel>
          <div className="flex flex-col gap-1 px-4 py-3.5">
            <label htmlFor="flurstueck" className="text-[12.5px] text-muted">Flurstück</label>
            <Eingabe
              id="flurstueck"
              key={`flurstueck-${objekt.flurstueck ?? ""}`}
              defaultValue={objekt.flurstueck ?? ""}
              placeholder="Gemarkung, Flur, Flurstück"
              onBlur={(ev) => {
                const wert = ev.target.value.trim() || null;
                if (wert !== (objekt.flurstueck ?? null)) objektAendern.mutate({ id: objekt.id, body: { flurstueck: wert } });
              }}
            />
          </div>
        </Panel>
      </div>
      </Block>

      <Block id="einheiten" titel="Einheiten">
      <Panel titel="Einheiten">
        {einheiten.isPending ? (
          <Laden />
        ) : einheiten.isError ? (
          <FehlerAnzeige fehler={einheiten.error} erneut={() => einheiten.refetch()} />
        ) : (
          <Tabelle spalten={spalten} zeilen={meineEinheiten} schluessel={(e) => e.id} leer="Noch keine Einheiten. Lege unten die erste an." mindestbreite={800} />
        )}
        <NeueEinheit immobilieId={objekt.id} erwerbe={erwerbe.data ?? []} />
      </Panel>
      </Block>

      <Block id="bilder" titel="Bilder und Grundrisse">
      <Panel titel="Bilder und Grundrisse des Objekts">
        <div className="px-4 pb-4">
          <BilderBereich typ="immobilie" id={objekt.id} titelbildId={objekt.titelbild_dokument_id}
            titelbildSetzen={(dok) => objektAendern.mutate({ id: objekt.id, body: { titelbild_dokument_id: dok } })} />
          {objektAendern.isError ? <div className="mt-2"><Hinweis art="fehler">{objektAendern.error.message}</Hinweis></div> : null}
        </div>
      </Panel>
      </Block>

      <Block id="erwerbe" titel="Erwerbe">
      <Panel
        titel="Erwerbe"
        aktionen={
          <span className="flex items-center gap-2">
            <Link to={`/erwerbe/neu?objekt=${objekt.id}`} className="text-[13px] text-accent-text underline">Geführt erfassen</Link>
            <Button groesse="klein" variante="primaer" onClick={() => setErwerbDialog("neu")}>Erwerb erfassen</Button>
          </span>
        }
      >
        {kauf?.hinweise.map((t) => <div key={t} className="px-4 pb-2"><Hinweis art="info">{t}</Hinweis></div>)}
        {meineErwerbe.length === 0 ? (
          <p className="m-0 px-4 pb-4 text-sm text-muted">Noch kein Erwerb erfasst. Ein Erwerb ist ein Kauf mit Datum und Preis; er kann eine oder mehrere Einheiten umfassen, auch aus anderen Objekten.</p>
        ) : (
          <ul className="m-0 list-none p-0" aria-label="Erwerbe">
            {meineErwerbe.map((e) => (
              <li key={e.id} className="flex flex-wrap items-center justify-between gap-3 border-t border-line-soft px-4 py-2.5 text-sm">
                <span className="flex flex-col">
                  <span className="font-semibold">{erwerbName(e)}</span>
                  <span className="text-[12.5px] text-muted">
                    {e.einheit_ids.length} {e.einheit_ids.length === 1 ? "Einheit" : "Einheiten"}
                    {e.immobilie_ids.length > 1 ? ` in ${e.immobilie_ids.length} Objekten` : ""}
                    {e.datum_vorlaeufig && <span className="text-note"> · Übergang vorläufig</span>}
                    {e.hinweise.length ? <span className="text-note"> · {e.hinweise[0]}</span> : null}
                  </span>
                </span>
                <span className="flex items-center gap-3">
                  <span className="text-right">
                    <Betrag wert={e.kaufpreis} waehrung />
                    {e.nebenkosten ? <span className="block text-[12.5px] text-muted">+ <Betrag wert={e.nebenkosten} /> Nebenkosten</span> : null}
                    {e.art && e.art !== "kauf" ? <span className="block text-[12.5px] text-muted">{ERWERB_ARTEN.find(([k]) => k === e.art)?.[1]}</span> : null}
                  </span>
                  <Link to={`/erwerbe/${e.id}/anschaffungspruefung?objekt=${id}`} className="text-accent-text underline">15-%-Prüfung</Link>
                  <Link to={`/erwerbe/${e.id}/assistent`} className="text-accent-text underline">Im Assistenten fortsetzen</Link>
                  <Button groesse="klein" variante="leise" onClick={() => setErwerbDialog(e)}>Bearbeiten</Button>
                </span>
                {e.haltefrist ? (
                  <span className="w-full text-[12.5px] text-muted" title={e.haltefrist.hinweise.join(" ")}>
                    Haltefrist § 23 EStG:{" "}
                    {!e.haltefrist.frist_endet_am || e.haltefrist.status === "unbekannt"
                      ? `unbekannt – ${e.haltefrist.hinweise[0] ?? ""}`
                      : e.haltefrist.status === "abgelaufen"
                        ? <>bis <Datum iso={e.haltefrist.frist_endet_am} /> – abgelaufen</>
                        : <>bis <Datum iso={e.haltefrist.frist_endet_am} /> – läuft noch {e.haltefrist.restmonate ?? 0} {(e.haltefrist.restmonate ?? 0) === 1 ? "Monat" : "Monate"}</>}
                  </span>
                ) : null}
                {e.offene_punkte?.length ? <details className="w-full">
                  <summary className="cursor-pointer text-warn">{e.offene_punkte.length === 1 ? "1 offener Punkt" : `${e.offene_punkte.length} offene Punkte`}</summary>
                  <ul className="mb-0 mt-1 list-disc pl-5">
                    {e.offene_punkte.map((p) => <li key={p.schluessel}>
                      <Link to={`/erwerbe/${e.id}/assistent?schritt=${p.schritt}`} className="text-accent-text underline">{p.text}</Link>
                    </li>)}
                  </ul>
                </details> : <span className="w-full text-ok">vollständig</span>}
              </li>
            ))}
          </ul>
        )}
      </Panel>
      </Block>

      {bearbeiten ? <EinheitBearbeiten einheit={bearbeiten} erwerbe={erwerbe.data ?? []} schliessen={() => setBearbeiten(null)} /> : null}
      {bilderFuer !== null ? (() => {
        const e = (einheiten.data ?? []).find((x) => x.id === bilderFuer);
        return e ? (
          <Dialog offen titel={`Bilder und Grundrisse – ${einheitName(e)}`} beiSchliessen={() => setBilderFuer(null)}
            aktionen={<Button variante="leise" onClick={() => setBilderFuer(null)}>Schließen</Button>}>
            <BilderBereich typ="einheit" id={e.id} titelbildId={e.titelbild_dokument_id}
              titelbildSetzen={(dok) => einheitAendern.mutate({ id: e.id, body: { titelbild_dokument_id: dok } })} />
            {einheitAendern.isError ? <div className="mt-2"><Hinweis art="fehler">{einheitAendern.error.message}</Hinweis></div> : null}
          </Dialog>
        ) : null;
      })() : null}
      {erwerbDialog ? (
        <ErwerbDialog
          erwerb={erwerbDialog === "neu" ? undefined : erwerbDialog}
          objektId={objekt.id}
          einheiten={einheiten.data ?? []}
          objekte={immobilien.data}
          schliessen={() => setErwerbDialog(null)}
        />
      ) : null}

      <Block id="ueberschuss" titel="Einnahmen, Ausgaben und Überschuss"><Ueberschuss umfang={{ ebene: "objekt", id: objekt.id }} /></Block>
      <Block id="mietentwicklung" titel="Miete und Inflation"><MieteInflation umfang={{ ebene: "objekt", id: objekt.id }} /></Block>
      <Block id="bewirtschaftung" titel="Bewirtschaftung"><BewirtschaftungObjekt immobilieId={objekt.id} /></Block>
      <Block id="rendite" titel="Rendite"><RenditeObjekt immobilieId={objekt.id} /></Block>
      <Block id="bewertung" titel="Bewertung und Beleihung"><BewertungBereich immobilieId={objekt.id} /></Block>
      <Block id="mietwert" titel="Marktwert nach Miete"><MietwertBereich key={objekt.id} immobilieId={objekt.id} /></Block>
      <Block id="eigentum" titel="Eigentum je Einheit"><EigentumBereich immobilieId={objekt.id} /></Block>
      <Block id="ruecklagen" titel="Rücklagen"><RuecklagenBereich immobilieId={objekt.id} /></Block>
      <Block id="dokumente" titel="Dokumente zum Objekt"><DokumenteBereich typ="immobilie" id={objekt.id} titel="Dokumente zum Objekt" /></Block>

      <Dialog
        offen={zuLoeschen !== null}
        titel="Einheit löschen?"
        beiSchliessen={() => {
          setZuLoeschen(null);
          loeschen.reset();
        }}
        aktionen={
          <>
            <Button variante="leise" onClick={() => setZuLoeschen(null)}>Abbrechen</Button>
            <Button
              variante="gefahr"
              disabled={loeschen.isPending}
              onClick={async () => {
                if (!zuLoeschen) return;
                try {
                  await loeschen.mutateAsync(zuLoeschen.id);
                  setZuLoeschen(null);
                } catch {
                  // Meldung erscheint im Dialog
                }
              }}
            >
              Löschen
            </Button>
          </>
        }
      >
        <p className="m-0">{einheitName(zuLoeschen ?? undefined)} wird gelöscht. Das geht nur, wenn kein Mietvertrag mehr daran hängt.</p>
        {loeschen.isError ? <div className="mt-3"><Hinweis art="fehler">{loeschen.error.message}</Hinweis></div> : null}
      </Dialog>
      </BlockListe>
    </BlockSeite>
  );
}

function NeueEinheit({ immobilieId, erwerbe }: { immobilieId: number; erwerbe: Erwerb[] }) {
  const anlegen = useEinheitAnlegen();
  const { register, handleSubmit, formState, reset } = useForm<EinheitFormular>({
    resolver: zodResolver(einheitSchema),
    defaultValues: { typ: "Wohnung", bezeichnung: "", nummer_im_haus: "", flaeche: "", zimmeranzahl: "", erwerb_id: "", kaufpreisanteil: "", mea: "", aktenzeichen: "" },
  });
  const f = formState.errors;
  const absenden = handleSubmit(async (w) => {
    await anlegen.mutateAsync({
      erwerb_id: w.erwerb_id ? Number(w.erwerb_id) : null,
      kaufpreisanteil: parseBetrag(w.kaufpreisanteil),
      immobilie_id: immobilieId,
      typ: w.typ,
      bezeichnung: w.bezeichnung.trim() || null,
      nummer_im_haus: w.nummer_im_haus?.trim() || null,
      flaeche: parseBetrag(w.flaeche),
      zimmeranzahl: zimmerParsen(w.zimmeranzahl) as number | null,
      ...meaFuerApi(w.mea),
    });
    reset({ typ: w.typ, bezeichnung: "", nummer_im_haus: "", flaeche: "", zimmeranzahl: "", erwerb_id: w.erwerb_id, kaufpreisanteil: "", mea: "", aktenzeichen: "" });
  });
  return (
    <form onSubmit={absenden} noValidate aria-label="Einheit anlegen" className="flex flex-col gap-3 border-t border-line px-4 py-4">
      <h3 className="m-0 text-[13px] font-semibold">Einheit anlegen</h3>
      <div className="flex flex-wrap items-end gap-3">
        <Feld label="Typ">
          <Auswahl {...register("typ")}>
            {EINHEIT_TYPEN.map((t) => <option key={t} value={t}>{t}</option>)}
          </Auswahl>
        </Feld>
        <Feld label="Bezeichnung" fehler={f.bezeichnung?.message}><Eingabe {...register("bezeichnung")} placeholder="z. B. WE 3 oder TG 4" className="w-44" /></Feld>
        <Feld label="Nummer im Haus" fehler={f.nummer_im_haus?.message}><Eingabe {...register("nummer_im_haus")} placeholder="optional, z. B. Whg. 7" className="w-36" /></Feld>
        <Feld label="Fläche (m²)" fehler={f.flaeche?.message}><BetragEingabe {...register("flaeche")} placeholder="optional" className="w-28" aria-invalid={!!f.flaeche} /></Feld>
        <Feld label="Zimmer" fehler={f.zimmeranzahl?.message}><Eingabe {...register("zimmeranzahl")} inputMode="decimal" placeholder="optional" className="w-24" aria-invalid={!!f.zimmeranzahl} /></Feld>
        <Feld label="Erwerb">
          <Auswahl {...register("erwerb_id")}>
            <option value="">später zuordnen</option>
            {erwerbe.map((e) => <option key={e.id} value={e.id}>{erwerbName(e)}</option>)}
          </Auswahl>
        </Feld>
        <Feld label="Kaufpreisanteil (€)" fehler={f.kaufpreisanteil?.message} hinweis="nur bei Bedarf"><BetragEingabe {...register("kaufpreisanteil")} placeholder="optional" className="w-32" aria-invalid={!!f.kaufpreisanteil} /></Feld>
        <Feld label="Anteil am Objekt (MEA bzw. Miteigentumsanteil)" fehler={f.mea?.message} hinweis="laut Teilungserklärung oder Grundbuch (Bruchteil am Flurstück), z. B. 125/1000, 4,888/1000 oder 1/40"><Eingabe {...register("mea")} placeholder="z. B. 4,888/1000" className="w-32" aria-invalid={!!f.mea} /></Feld>
        <Button type="submit" variante="primaer" disabled={formState.isSubmitting}>Einheit anlegen</Button>
      </div>
      {anlegen.isError ? <Hinweis art="fehler" titel="Speichern nicht möglich">{anlegen.error.message}</Hinweis> : null}
      {anlegen.isSuccess ? <Hinweis art="erfolg">Einheit angelegt.</Hinweis> : null}
    </form>
  );
}

const erwerbSchema = z.object({
  art: z.enum(["kauf", "erbschaft", "schenkung", "neubau", "sonstiges"]),
  bezeichnung: z.string().trim().max(80),
  vertragsdatum: datumOptional,
  datum: datumPflicht,
  datum_vorlaeufig: z.boolean(),
  mieten_ab: datumOptional,
  lasten_ab: datumOptional,
  kaufpreis: betragPflicht,
  vorgaenger_afa_basis: betragOptional,
  vorgaenger_afa_bisher: betragOptional,
  vorgaenger_anschaffung_am: datumOptional,
  notiz: z.string().max(1000),
});
type ErwerbFormular = z.infer<typeof erwerbSchema>;
function ErwerbDialog({
  erwerb,
  objektId,
  einheiten,
  objekte,
  schliessen,
}: {
  erwerb?: Erwerb;
  objektId: number;
  einheiten: Einheit[];
  objekte: { id: number; name: string }[];
  schliessen: () => void;
}) {
  const anlegen = useErwerbAnlegen();
  const aendern = useErwerbAendern();
  const loeschen = useErwerbLoeschen();
  const [auswahl, setAuswahl] = useState<number[]>(erwerb?.einheit_ids ?? []);
  const [andereZeigen, setAndereZeigen] = useState(() => (erwerb?.immobilie_ids ?? []).some((o) => o !== objektId));
  const [st, setSt] = useState<SteuerWerte>(() => steuerStart(erwerb));
  const [positionen, setPositionen] = useState<PositionEntwurf[]>(() => (erwerb?.nebenkosten_positionen ?? []).map(positionAusApi));
  const [nkFehler, setNkFehler] = useState<string | null>(null);
  const belege = useDokumente("erwerb", erwerb?.id ?? 0);
  const darlehenAlle = useDarlehen();
  const darlehenOptionen: [number, string][] = (darlehenAlle.data ?? [])
    .filter((d) => (erwerb && d.erwerb_id === erwerb.id) || (erwerb?.immobilie_ids ?? [objektId]).includes(d.immobilie_id))
    .map((d) => [d.id, `${d.kreditgeber} · ${betragAlsText(d.ursprungsbetrag)} €`]);
  const { register, handleSubmit, formState, watch } = useForm<ErwerbFormular>({
    resolver: zodResolver(erwerbSchema),
    defaultValues: {
      art: (erwerb?.art ?? "kauf") as ErwerbFormular["art"],
      bezeichnung: erwerb?.bezeichnung ?? "",
      vertragsdatum: erwerb?.vertragsdatum ?? "",
      datum: erwerb?.datum ?? "",
      datum_vorlaeufig: erwerb?.datum_vorlaeufig ?? false,
      mieten_ab: erwerb?.mieten_ab ?? "",
      lasten_ab: erwerb?.lasten_ab ?? "",
      kaufpreis: betragAlsText(erwerb?.kaufpreis),
      vorgaenger_afa_basis: betragAlsText(erwerb?.vorgaenger_afa_basis),
      vorgaenger_afa_bisher: betragAlsText(erwerb?.vorgaenger_afa_bisher),
      vorgaenger_anschaffung_am: erwerb?.vorgaenger_anschaffung_am ?? "",
      notiz: erwerb?.notiz ?? "",
    },
  });
  const art = watch("art");
  const kaufpreisWert = parseBetrag(watch("kaufpreis"));
  const f = formState.errors;
  const sichtbar = einheiten
    .filter((e) => andereZeigen || e.immobilie_id === objektId)
    .sort((a, b) => (a.immobilie_id === objektId ? -1 : 0) - (b.immobilie_id === objektId ? -1 : 0) || a.immobilie_id - b.immobilie_id || a.id - b.id);
  const umschalten = (id: number) => setAuswahl((a) => (a.includes(id) ? a.filter((x) => x !== id) : [...a, id]));

  const absenden = handleSubmit(async (w) => {
    const nk = positionenFuerApi(positionen);
    setNkFehler(nk.fehler);
    if (nk.fehler) return;
    const unentgeltlich = UNENTGELTLICH.includes(w.art);
    const body = {
      art: w.art,
      bezeichnung: w.bezeichnung.trim() || null,
      vertragsdatum: w.vertragsdatum || null,
      datum: w.datum,
      datum_vorlaeufig: w.datum_vorlaeufig,
      mieten_ab: w.mieten_ab || null,
      lasten_ab: w.lasten_ab || null,
      kaufpreis: parseBetrag(w.kaufpreis) ?? 0,
      vorgaenger_afa_basis: unentgeltlich ? parseBetrag(w.vorgaenger_afa_basis) : null,
      vorgaenger_afa_bisher: unentgeltlich ? parseBetrag(w.vorgaenger_afa_bisher) : null,
      vorgaenger_anschaffung_am: unentgeltlich ? w.vorgaenger_anschaffung_am || null : null,
      notiz: w.notiz.trim() || null,
      einheit_ids: auswahl,
      nebenkosten_positionen: nk.werte,
      ...steuerBody(st),
    };
    if (erwerb) await aendern.mutateAsync({ id: erwerb.id, body });
    else await anlegen.mutateAsync(body);
    schliessen();
  });
  const fehler = anlegen.error ?? aendern.error ?? loeschen.error;

  return (
    <Dialog offen titel={erwerb ? "Erwerb bearbeiten" : "Erwerb erfassen"} beiSchliessen={schliessen}>
      <form onSubmit={absenden} noValidate className="flex flex-col gap-3" aria-label={erwerb ? "Erwerb bearbeiten" : "Erwerb erfassen"}>
        <div className="grid grid-cols-2 gap-3">
          <Feld label="Art des Erwerbs">
            <Auswahl {...register("art")}>{ERWERB_ARTEN.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</Auswahl>
          </Feld>
          <Feld label="Bezeichnung" hinweis="optional, z. B. Kauf WE 3"><Eingabe {...register("bezeichnung")} /></Feld>
          <Feld label="Vertragsdatum (Beurkundung)" fehler={f.vertragsdatum?.message} hinweis="optional"><Eingabe type="date" {...register("vertragsdatum")} aria-invalid={!!f.vertragsdatum} /></Feld>
          <Feld label="Übergang (Nutzen und Lasten)" fehler={f.datum?.message} hinweis="Stichtag für Eigentum, Mieten und AfA"><Eingabe type="date" {...register("datum")} aria-invalid={!!f.datum} /></Feld>
          <Feld label={art === "neubau" ? "Herstellungskosten (€)" : "Kaufpreis (€)"} fehler={f.kaufpreis?.message} hinweis={UNENTGELTLICH.includes(art) ? "bei Erbschaft oder Schenkung 0" : undefined}>
            <BetragEingabe {...register("kaufpreis")} placeholder="0,00" aria-invalid={!!f.kaufpreis} />
          </Feld>
        </div>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" {...register("datum_vorlaeufig")} />Übergang noch nicht sicher (voraussichtlich)</label>
        {erwerb ? (
          <div className="text-[13px] text-muted" role="group" aria-label="Kaufpreis über Bankkonten">
            Über Bankkonten gezahlt: <span className="font-mono text-ink">{formatEUR(erwerb.kaufpreis_bank_gezahlt)}</span> von <span className="font-mono text-ink">{formatEUR(erwerb.kaufpreis)}</span>
            {erwerb.kaufpreis_bank_zuordnungen.length ? (
              <ul className="m-0 mt-1 flex list-none flex-col gap-0.5 p-0">
                {erwerb.kaufpreis_bank_zuordnungen.map((z) => (
                  <li key={z.bankumsatz_id}>Zahlung vom {z.datum.split("-").reverse().join(".")} · <span className="font-mono text-ink">{formatEUR(z.betrag)}</span> (Bankumsatz #{z.bankumsatz_id})</li>
                ))}
              </ul>
            ) : null}
            <p className="m-0 mt-1">Der Rest wurde ggf. direkt aus dem Darlehen an den Verkäufer oder über ein Notaranderkonto gezahlt.</p>
          </div>
        ) : null}
        <details className="text-sm" open={!!(erwerb?.mieten_ab || erwerb?.lasten_ab)}>
          <summary className="cursor-pointer text-[13px] text-muted">Abweichungen laut Notarvertrag</summary>
          <div className="mt-2 grid grid-cols-2 gap-3">
            <Feld label="Mieten stehen zu ab" fehler={f.mieten_ab?.message} hinweis="leer = Übergang"><Eingabe type="date" {...register("mieten_ab")} /></Feld>
            <Feld label="Lasten und Kosten trägt ab" fehler={f.lasten_ab?.message} hinweis="leer = Übergang"><Eingabe type="date" {...register("lasten_ab")} /></Feld>
          </div>
        </details>
        {UNENTGELTLICH.includes(art) ? (
          <fieldset className="m-0 grid grid-cols-2 gap-3 border-0 p-0">
            <legend className="col-span-2 mb-1 text-[12.5px] text-muted">Werte des Rechtsvorgängers – für die Fortführung der AfA (Vorschlag, bitte mit Steuerberatung prüfen)</legend>
            <Feld label="AfA-Bemessungsgrundlage des Rechtsvorgängers (€)" fehler={f.vorgaenger_afa_basis?.message} hinweis="Gebäudeanteil"><BetragEingabe {...register("vorgaenger_afa_basis")} placeholder="optional" /></Feld>
            <Feld label="Bisher abgeschrieben (€)" fehler={f.vorgaenger_afa_bisher?.message}><BetragEingabe {...register("vorgaenger_afa_bisher")} placeholder="optional" /></Feld>
            <Feld label="Angeschafft vom Rechtsvorgänger am" fehler={f.vorgaenger_anschaffung_am?.message}><Eingabe type="date" {...register("vorgaenger_anschaffung_am")} /></Feld>
          </fieldset>
        ) : null}
        <NebenkostenEditor positionen={positionen} setPositionen={setPositionen} kaufpreis={kaufpreisWert} belege={erwerb ? belege.data ?? [] : null} erwerbId={erwerb?.id} darlehen={darlehenOptionen} />
        {nkFehler ? <Hinweis art="fehler">{nkFehler}</Hinweis> : null}
        <fieldset className="m-0 flex flex-col gap-1.5 border-0 p-0">
          <legend className="mb-1 text-[12.5px] text-muted">Einheiten dieses Erwerbs</legend>
          {sichtbar.length === 0 ? <span className="text-sm text-muted">Noch keine Einheiten angelegt.</span> : null}
          {sichtbar.map((e) => (
            <label key={e.id} className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={auswahl.includes(e.id)} onChange={() => umschalten(e.id)} />
              <span>
                {einheitName(e)}
                {e.immobilie_id !== objektId ? <span className="text-muted"> · {objekte.find((o) => o.id === e.immobilie_id)?.name}</span> : null}
                {e.erwerb_id && e.erwerb_id !== erwerb?.id ? <span className="text-note"> · gehört zu einem anderen Erwerb</span> : null}
              </span>
            </label>
          ))}
          <label className="mt-1 flex items-center gap-2 text-[13px] text-muted">
            <input type="checkbox" checked={andereZeigen} onChange={(e) => setAndereZeigen(e.target.checked)} />
            Einheiten aus anderen Objekten anzeigen
          </label>
        </fieldset>
        <SteuerFelder st={st} setSt={setSt} />
        {fehler ? <Hinweis art="fehler" titel="Nicht möglich">{fehler.message}</Hinweis> : null}
        <div className="flex justify-between gap-2">
          {erwerb ? (
            <Button
              variante="gefahr"
              disabled={loeschen.isPending}
              onClick={async () => {
                try {
                  await loeschen.mutateAsync(erwerb.id);
                  schliessen();
                } catch {
                  // Meldung erscheint oben
                }
              }}
            >
              Löschen
            </Button>
          ) : <span />}
          <span className="flex gap-2">
            <Button variante="leise" onClick={schliessen}>Abbrechen</Button>
            <Button type="submit" variante="primaer" disabled={formState.isSubmitting}>Speichern</Button>
          </span>
        </div>
      </form>
      {erwerb ? <div className="mt-4"><DokumenteBereich typ="erwerb" id={erwerb.id} titel="Kaufvertrag und Unterlagen" vorschlagKategorie="kaufvertrag" /></div> : null}
    </Dialog>
  );
}

// --- Steuer am Erwerb ---
type SteuerWerte = {
  methode: string; gebaeudeanteil: string; afa_satz: string; afa_beginn: string; baujahr: string;
  flaeche: string; bodenrichtwert: string; mea_z: string; mea_n: string; wohnflaeche: string; gebaeudeart: string; ergebnis_vom: string;
};

function zahlText(n: number | null | undefined): string {
  return n === null || n === undefined ? "" : String(n).replace(".", ",");
}

function steuerStart(e?: Erwerb): SteuerWerte {
  const ah = e?.arbeitshilfe;
  return {
    methode: e?.gebaeudeanteil_methode ?? "", gebaeudeanteil: zahlText(e?.gebaeudeanteil), afa_satz: zahlText(e?.afa_satz), afa_beginn: e?.afa_beginn ?? "",
    baujahr: e?.baujahr ? String(e.baujahr) : "", flaeche: zahlText(ah?.grundstuecksflaeche), bodenrichtwert: zahlText(ah?.bodenrichtwert),
    mea_z: ah?.miteigentumsanteil_zaehler ? String(ah.miteigentumsanteil_zaehler) : "", mea_n: ah?.miteigentumsanteil_nenner ? String(ah.miteigentumsanteil_nenner) : "",
    wohnflaeche: zahlText(ah?.wohnflaeche), gebaeudeart: ah?.gebaeudeart ?? "", ergebnis_vom: ah?.ergebnis_vom ?? "",
  };
}

function ganz(t: string): number | null {
  const n = parseInt(t, 10);
  return Number.isFinite(n) ? n : null;
}

function steuerBody(st: SteuerWerte) {
  const ah = {
    grundstuecksflaeche: parseBetrag(st.flaeche), bodenrichtwert: parseBetrag(st.bodenrichtwert), miteigentumsanteil_zaehler: ganz(st.mea_z),
    miteigentumsanteil_nenner: ganz(st.mea_n), wohnflaeche: parseBetrag(st.wohnflaeche), gebaeudeart: st.gebaeudeart.trim() || null, ergebnis_vom: st.ergebnis_vom || null,
  };
  return {
    gebaeudeanteil_methode: (st.methode || null) as "frei" | "kaufvertrag" | "arbeitshilfe" | null,
    gebaeudeanteil: parseBetrag(st.gebaeudeanteil),
    afa_satz: parseBetrag(st.afa_satz),
    afa_beginn: st.afa_beginn || null,
    baujahr: ganz(st.baujahr),
    arbeitshilfe: Object.values(ah).some((v) => v !== null) ? ah : null,
  };
}

function SteuerFelder({ st, setSt }: { st: SteuerWerte; setSt: (s: SteuerWerte) => void }) {
  const [offen, setOffen] = useState(Boolean(st.methode || st.gebaeudeanteil || st.afa_satz));
  const setze = (k: keyof SteuerWerte) => (e: { target: { value: string } }) => setSt({ ...st, [k]: e.target.value });
  const ueblich = afaSatzUeblich(ganz(st.baujahr));
  const flaeche = parseBetrag(st.flaeche), brw = parseBetrag(st.bodenrichtwert), z = ganz(st.mea_z), n = ganz(st.mea_n);
  const bodenwert = flaeche && brw ? flaeche * brw * (z && n ? z / n : 1) : null;
  return (
    <fieldset className="m-0 flex flex-col gap-3 rounded-lg border border-line-soft p-3">
      <legend className="px-1 text-[12.5px] text-muted">
        <button type="button" onClick={() => setOffen(!offen)} className="bg-transparent p-0 text-[12.5px] text-accent-text underline">
          Steuer: Gebäudeanteil und AfA {offen ? "ausblenden" : "erfassen"}
        </button>
      </legend>
      {offen ? (
        <>
          <div className="grid grid-cols-2 gap-3">
            <Feld label="Aufteilung nach">
              <Auswahl value={st.methode} onChange={setze("methode")}>
                <option value="">noch nicht festgelegt</option>
                <option value="kaufvertrag">Kaufvertrag</option>
                <option value="arbeitshilfe">Arbeitshilfe des BMF</option>
                <option value="frei">eigener Festlegung</option>
              </Auswahl>
            </Feld>
            <Feld label="Gebäudeanteil (%)" hinweis="Anteil an Kaufpreis und Nebenkosten"><BetragEingabe value={st.gebaeudeanteil} onChange={setze("gebaeudeanteil")} placeholder="z. B. 75,00" /></Feld>
            <Feld label="Baujahr" hinweis="Jahr der Fertigstellung"><Eingabe inputMode="numeric" value={st.baujahr} onChange={setze("baujahr")} /></Feld>
            <Feld label="AfA-Satz (%)" hinweis={ueblich ? `üblich linear: ${ueblich} % (§ 7 Abs. 4 EStG)` : "linear, z. B. 2 %"}><BetragEingabe value={st.afa_satz} onChange={setze("afa_satz")} placeholder={ueblich ?? ""} /></Feld>
            <Feld label="AfA ab" hinweis="leer = Kaufdatum"><Eingabe type="date" value={st.afa_beginn} onChange={setze("afa_beginn")} /></Feld>
          </div>
          {st.methode === "arbeitshilfe" ? (
            <div className="flex flex-col gap-3">
              <p className="m-0 text-[13px] text-muted">
                Eingaben für die Excel-Arbeitshilfe des BMF zur Aufteilung eines Gesamtkaufpreises. Das Ergebnis der Arbeitshilfe oben als Gebäudeanteil eintragen.
              </p>
              <div className="grid grid-cols-2 gap-3">
                <Feld label="Grundstücksfläche (m²)"><BetragEingabe value={st.flaeche} onChange={setze("flaeche")} /></Feld>
                <Feld label="Bodenrichtwert (€/m²)"><BetragEingabe value={st.bodenrichtwert} onChange={setze("bodenrichtwert")} /></Feld>
                <Feld label="Miteigentumsanteil" hinweis="Zähler / Nenner, bei Wohnungseigentum">
                  <span className="flex items-center gap-1.5">
                    <Eingabe aria-label="Miteigentumsanteil Zähler" inputMode="numeric" value={st.mea_z} onChange={setze("mea_z")} className="w-20" /> /
                    <Eingabe aria-label="Miteigentumsanteil Nenner" inputMode="numeric" value={st.mea_n} onChange={setze("mea_n")} className="w-24" />
                  </span>
                </Feld>
                <Feld label="Wohn- oder Nutzfläche (m²)"><BetragEingabe value={st.wohnflaeche} onChange={setze("wohnflaeche")} /></Feld>
                <Feld label="Gebäudeart" hinweis="wie in der Arbeitshilfe"><Eingabe value={st.gebaeudeart} onChange={setze("gebaeudeart")} /></Feld>
                <Feld label="Ergebnis ermittelt am"><Eingabe type="date" value={st.ergebnis_vom} onChange={setze("ergebnis_vom")} /></Feld>
              </div>
              {bodenwert ? <p className="m-0 text-[13px] text-muted">Bodenwert laut Eingaben: {bodenwert.toLocaleString("de-DE", { maximumFractionDigits: 0 })} € (nur zur Kontrolle)</p> : null}
            </div>
          ) : null}
          <Hinweis titel="Kaufvertrag geht vor">
            Maßgeblich ist grundsätzlich die Aufteilung im Kaufvertrag, sofern sie die realen Wertverhältnisse nicht grundlegend verfehlt. Die Arbeitshilfe des BMF ist für Finanzgerichte nicht bindend (BFH IX R 26/19).
          </Hinweis>
        </>
      ) : null}
    </fieldset>
  );
}
