// Objekt mit Einheiten und Verträgen; Einheit anlegen (Plan-Schritt 2.4).
import { BankunterlagenLink } from "../components/BankunterlagenLink";
import Ueberschuss from "../components/charts/Ueberschuss";
import FinanzierungImVerlauf from "../components/charts/FinanzierungImVerlauf";
import MieteInflation from "../components/charts/MieteInflation";
import { VorschlagLink } from "../components/VorschlagLink";
import { ZurueckLink } from "../components/ZurueckLink";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import {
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
import { HaltefristText, OffenePunkte } from "../components/ErwerbAngaben";
import { ErwerbDialog } from "../components/ErwerbDialog";
import { heute, parseBetrag } from "../lib/zahlen";
import { DokumenteBereich } from "../components/Dokumente";
import { ERWERB_ARTEN } from "../lib/erwerb";
import { meaFuerApi, meaText } from "../lib/mea";
import { EINHEIT_TYPEN, einheitSchema, zimmerParsen, zimmerText } from "../lib/einheit";
import type { EinheitFormular } from "../lib/einheit";
import { BewirtschaftungObjekt } from "../components/Bewirtschaftung";
import { RuecklagenBereich } from "../components/Ruecklagen";
import { BewertungBereich } from "../components/Bewertungen";
import { MietwertBereich } from "../components/Mietwert";
import { RenditeObjekt } from "../components/Rendite";
import { EigentumBereich } from "../components/Eigentum";
import { EnergieausweisBereich } from "../components/Energieausweis";
import { HausAngabe } from "../components/HausAngabe";
import { OBJEKT_REITER } from "../components/seitenReiter";
import { gleicherWert } from "../lib/erwerb";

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
  const hausErwerbe = (erwerbe.data ?? []).filter((e) => e.immobilie_ids.includes(id));
  // Erwerbe mit Einheiten in diesem Objekt, dazu noch nicht zugeordnete Erwerbe
  const meineErwerbe = (erwerbe.data ?? []).filter((e) => e.immobilie_ids.includes(id) || e.einheit_ids.length === 0);

  const spalten: Spalte<Einheit>[] = [
    { kopf: "Einheit", breite: "minmax(160px, 1.6fr)", zelle: (e) => (
      <span className="flex flex-col items-start">
        <Link to={`/einheiten/${e.id}`} className="font-semibold text-ink hover:underline">{e.bezeichnung || e.typ}</Link>
        {e.adresse ? <span className="text-[12.5px] text-muted">{e.adresse}</span> : null}
      </span>
    ) },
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
        zurueck={<ZurueckLink zu="/objekte" titel="Objekte" />}
        titel={objekt.name}
        unter={objekt.adresse}
        aktionen={<>
          <VorschlagLink objektId={objekt.id} />
          <a href={bankberichtUrl(objekt.id)} target="_blank" rel="noreferrer" className="inline-flex h-10 items-center rounded-lg border border-line px-4 text-sm text-ink no-underline hover:bg-raised">
            Bankbericht (PDF)
          </a>
          <BankunterlagenLink einheiten={meineEinheiten} />
          <BlockAnordnenKnopf />
        </>}
      />
      <BlockListe reiter={OBJEKT_REITER}>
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
        <HausAngabe
          name="Baujahr" wert={objekt.baujahr} erwerb={gleicherWert(hausErwerbe.map((e) => e.baujahr))} ganzzahl
          speichern={(wert) => objektAendern.mutate({ id: objekt.id, body: { baujahr: wert } })}
        />
        <HausAngabe
          name="Grundstücksfläche" wert={objekt.grundstuecksflaeche} erwerb={gleicherWert(hausErwerbe.map((e) => e.arbeitshilfe?.grundstuecksflaeche))} einheit="m²"
          speichern={(wert) => objektAendern.mutate({ id: objekt.id, body: { grundstuecksflaeche: wert } })}
        />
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
            <Link to="/erwerbe" className="text-[13px] text-accent-text underline">Alle Erwerbe</Link>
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
                  <Link to={`/erwerbe/${e.id}`} className="font-semibold text-ink no-underline hover:underline">{erwerbName(e)}</Link>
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
                <span className="w-full text-[12.5px] text-muted">Haltefrist § 23 EStG: <HaltefristText erwerb={e} /></span>
                <OffenePunkte erwerb={e} />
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
      <Block id="finanzierungsverlauf" titel="Finanzierung im Verlauf"><FinanzierungImVerlauf key={objekt.id} umfang={{ ebene: "objekt", id: objekt.id }} /></Block>
      <Block id="bewertung" titel="Bewertung und Beleihung"><BewertungBereich immobilieId={objekt.id} /></Block>
      <Block id="mietwert" titel="Marktwert nach Miete"><MietwertBereich key={objekt.id} immobilieId={objekt.id} /></Block>
      <Block id="eigentum" titel="Eigentum je Einheit"><EigentumBereich immobilieId={objekt.id} /></Block>
      <Block id="ruecklagen" titel="Rücklagen"><RuecklagenBereich immobilieId={objekt.id} /></Block>
      <Block id="dokumente" titel="Dokumente zum Objekt"><DokumenteBereich typ="immobilie" id={objekt.id} titel="Dokumente zum Objekt" /></Block>
      <Block id="energieausweis" titel="Energieausweis"><EnergieausweisBereich immobilieId={objekt.id} /></Block>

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
