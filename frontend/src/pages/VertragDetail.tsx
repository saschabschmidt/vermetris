// Mietvertrag mit Konditionen und Zahlungen (Plan-Schritt 2.4).
import { ZurueckLink } from "../components/ZurueckLink";
import { useState } from "react";
import type { ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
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
  Panel,
  SeitenKopf,
  StatusAnzeige,
  Tabelle,
} from "../design";
import type { Spalte } from "../design";
import {
  einheitName,
  parteienTextVertrag,
  summeKondition,
  useEinheiten,
  useImmobilien,
  useKonditionAendern,
  useKonditionAnlegen,
  useKonditionLoeschen,
  useKonditionen,
  useMieter,
  useVertrag,
  useVertragAendern,
  useVertragLoeschen,
  useZahlungenDesVertrags,
} from "../api/stammdaten";
import type { Kondition, Mietvertrag } from "../api/stammdaten";
import BelegAuswahl from "../components/BelegAuswahl";
import { DokumenteBereich } from "../components/Dokumente";
import { ParteienBereich } from "../components/Parteien";
import { WeitereEinheitenAuswahl } from "../components/WeitereEinheiten";
import { BetriebskostenBereich } from "../components/Betriebskosten";
import { MietkontoBereich } from "../components/Mietkonto";
import { Mahnvorgaenge } from "../components/Mahnvorgaenge";
import { KautionBereich } from "../components/Kaution";
import { KuendigungBereich } from "../components/Kuendigung";
import { MietartBereich } from "../components/Mietart";
import { EmpfangskontoBereich } from "../components/Empfangskonto";
import { UebergabenBereich } from "../components/Uebergaben";
import { VERTRAG_REITER } from "../components/seitenReiter";
import { dateiUrl, useDokumente } from "../api/dokumente";
import { betragAlsText, betragOptional, datumOptional, datumPflicht, heute, parseBetrag } from "../lib/zahlen";


export default function VertragDetail() {
  const id = Number(useParams().id);
  const navigate = useNavigate();
  const vertrag = useVertrag(id);
  const konditionen = useKonditionen(id);
  const zahlungen = useZahlungenDesVertrags(id);
  const mieter = useMieter();
  const einheiten = useEinheiten();
  const immobilien = useImmobilien();
  const vertragLoeschen = useVertragLoeschen();
  const konditionLoeschen = useKonditionLoeschen(id);

  const [konditionDialog, setKonditionDialog] = useState<{ modus: "neu" } | { modus: "aendern"; kondition: Kondition } | null>(null);
  const [vertragDialog, setVertragDialog] = useState(false);
  const [loeschDialog, setLoeschDialog] = useState<"vertrag" | Kondition | null>(null);

  if (vertrag.isPending) return <Panel><Laden /></Panel>;
  if (vertrag.isError) {
    return (
      <Panel>
        <FehlerAnzeige fehler={vertrag.error} erneut={() => vertrag.refetch()} titel="Vertrag konnte nicht geladen werden" />
        <div className="px-4 pb-4"><Link to="/vertraege" className="text-accent-text underline">Zu den Verträgen</Link></div>
      </Panel>
    );
  }
  const v = vertrag.data;
  const e = einheiten.data?.find((x) => x.id === v.einheit_id);
  const objekt = immobilien.data?.find((x) => x.id === e?.immobilie_id);
  const h = heute();
  // alle heute beteiligten Parteien in Reihenfolge statt nur mieter_id
  const name = parteienTextVertrag(v, h, mieter.data);
  const liste = konditionen.data ?? [];
  const aktuell = liste.find((k) => k.gueltig_ab <= h && (!k.gueltig_bis || k.gueltig_bis >= h));
  const offeneVorgaengerin = liste.some((k) => !k.gueltig_bis);

  const spalten: Spalte<Kondition>[] = [
    { kopf: "Gültig ab", breite: "minmax(100px, 1fr)", zelle: (k) => <Datum iso={k.gueltig_ab} /> },
    { kopf: "bis", breite: "minmax(100px, 1fr)", zelle: (k) => (k.gueltig_bis ? <Datum iso={k.gueltig_bis} /> : <span className="text-muted">offen</span>) },
    { kopf: "Kaltmiete", breite: "minmax(90px, 1fr)", rechts: true, zelle: (k) => <Betrag wert={k.kaltmiete} /> },
    { kopf: "NK", breite: "minmax(80px, 0.9fr)", rechts: true, zelle: (k) => <Betrag wert={k.nk_vorauszahlung} /> },
    { kopf: "Stellplatz", breite: "minmax(80px, 0.9fr)", rechts: true, zelle: (k) => <Betrag wert={k.stellplatzmiete} /> },
    { kopf: "Summe", breite: "minmax(90px, 1fr)", rechts: true, zelle: (k) => <Betrag wert={summeKondition(k)} className="font-semibold" /> },
    {
      kopf: "Beleg",
      breite: "minmax(70px, 0.7fr)",
      zelle: (k) =>
        k.dokument_id ? (
          <a href={dateiUrl(k.dokument_id)} target="_blank" rel="noreferrer" className="text-[13px] text-accent-text underline">ansehen</a>
        ) : (
          <span className="text-faint">–</span>
        ),
    },
    {
      kopf: "",
      breite: "minmax(150px, 1.2fr)",
      rechts: true,
      zelle: (k) => (
        <span className="flex justify-end gap-1">
          <Button groesse="klein" variante="leise" onClick={() => setKonditionDialog({ modus: "aendern", kondition: k })}>Bearbeiten</Button>
          <Button groesse="klein" variante="leise" aria-label={`Kondition ab ${k.gueltig_ab} löschen`} onClick={() => setLoeschDialog(k)}>Löschen</Button>
        </span>
      ),
    },
  ];

  return (
    <BlockSeite seite="vertrag">
      <SeitenKopf
        zurueck={<ZurueckLink zu="/vertraege" titel="Verträge" />}
        titel={name}
        unter={
          <>
            {(v.einheit_ids.length ? v.einheit_ids : [v.einheit_id]).map((x, i) => (
              <span key={x}>{i > 0 && " + "}<Link to={`/einheiten/${x}`} className="text-muted hover:text-ink">{einheitName(einheiten.data?.find((u) => u.id === x))}</Link></span>
            ))}
            {objekt && <> · <Link to={`/objekte/${objekt.id}`} className="text-muted hover:text-ink">{objekt.name}</Link></>}
            {" · seit "}<Datum iso={v.startdatum} />
            {v.enddatum ? <> bis <Datum iso={v.enddatum} /></> : " (unbefristet)"}
            {v.kuendigung_zum ? <span className="text-note"> · gekündigt zum <Datum iso={v.kuendigung_zum} /></span> : null}
          </>
        }
        aktionen={
          <>
            <Button onClick={() => setVertragDialog(true)}>Vertrag bearbeiten</Button>
            <Button variante="leise" onClick={() => setLoeschDialog("vertrag")}>Löschen</Button>
            <BlockAnordnenKnopf />
          </>
        }
      />
      <BlockListe reiter={VERTRAG_REITER}>
      <Block id="uebersicht" titel="Übersicht" frei>
      <div className="grid grid-cols-[repeat(auto-fit,minmax(180px,1fr))] gap-3">
        <Info label="Aktuelle Monatsmiete">{aktuell ? <Betrag wert={summeKondition(aktuell)} waehrung /> : <StatusAnzeige status="kondition_fehlt" />}</Info>
        <Info label="Kaution"><Betrag wert={v.kaution} waehrung /></Info>
        <Info label="Fälligkeit">{v.faelligkeitstag ? `am ${v.faelligkeitstag}. des Monats` : "3. Werktag"}</Info>
        <Info label="Zahlungen gesamt"><span className="font-mono">{zahlungen.data?.length ?? "–"}</span></Info>
        <KuendigungBereich key={`${v.kuendigung_zum}-${v.enddatum}`} vertrag={v} />
      </div>
      </Block>

      <Block id="konditionen" titel="Mietkonditionen">
      <Panel titel="Mietkonditionen" aktionen={<Button groesse="klein" variante="primaer" onClick={() => setKonditionDialog({ modus: "neu" })}>Neue Kondition</Button>}>
        {konditionen.isPending ? (
          <Laden />
        ) : konditionen.isError ? (
          <FehlerAnzeige fehler={konditionen.error} erneut={() => konditionen.refetch()} />
        ) : (
          <Tabelle
            spalten={spalten}
            zeilen={liste}
            schluessel={(k) => k.id}
            hervorgehoben={(k) => k.id === aktuell?.id}
            leer="Noch keine Kondition. Ohne Kondition entsteht kein Soll in der Mietübersicht."
            mindestbreite={760}
          />
        )}
      </Panel>
      </Block>

      <Block id="parteien" titel="Parteien"><ParteienBereich vertrag={v} /></Block>

      <Block id="mietart" titel="Mietart und Nebenkosten"><MietartBereich vertrag={v} /></Block>
      <Block id="empfangskonto" titel="Empfangskonto der Miete"><EmpfangskontoBereich key={v.id} vertrag={v} /></Block>

      <Block id="dokumente" titel="Dokumente"><DokumenteBereich typ="mietvertrag" id={id} vorschlagKategorie="mietvertrag" /></Block>

      <Block id="betriebskosten" titel="Betriebskostenabrechnungen"><BetriebskostenBereich vertrag={v} einheiten={einheiten.data ?? []} /></Block>
      <Block id="mietkonto" titel="Mietkonto"><MietkontoBereich vertragId={id} /></Block>
      <Block id="mahnvorgaenge" titel="Mahnvorgänge"><Mahnvorgaenge vertragId={id} /></Block>
      <Block id="kaution" titel="Kaution"><KautionBereich vertrag={v} /></Block>
      <Block id="uebergabe" titel="Übergaben"><UebergabenBereich vertrag={v} /></Block>

      {konditionDialog ? (
        <KonditionDialog
          vertrag={v}
          kondition={konditionDialog.modus === "aendern" ? konditionDialog.kondition : undefined}
          offeneVorgaengerin={offeneVorgaengerin}
          schliessen={() => setKonditionDialog(null)}
        />
      ) : null}
      {vertragDialog ? <VertragBearbeiten vertrag={v} schliessen={() => setVertragDialog(false)} /> : null}

      <Dialog
        offen={loeschDialog !== null}
        titel={loeschDialog === "vertrag" ? "Mietvertrag löschen?" : "Kondition löschen?"}
        beiSchliessen={() => {
          setLoeschDialog(null);
          vertragLoeschen.reset();
          konditionLoeschen.reset();
        }}
        aktionen={
          <>
            <Button variante="leise" onClick={() => setLoeschDialog(null)}>Abbrechen</Button>
            <Button
              variante="gefahr"
              disabled={vertragLoeschen.isPending || konditionLoeschen.isPending}
              onClick={async () => {
                try {
                  if (loeschDialog === "vertrag") {
                    await vertragLoeschen.mutateAsync(id);
                    navigate("/vertraege");
                  } else if (loeschDialog) {
                    await konditionLoeschen.mutateAsync(loeschDialog.id);
                  }
                  setLoeschDialog(null);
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
        <p className="m-0">
          {loeschDialog === "vertrag"
            ? "Der Vertrag und seine Konditionen werden gelöscht. Das geht nur, solange keine Zahlungen dazu gebucht sind. Zum Beenden eines Vertrags trage stattdessen ein Vertragsende ein."
            : "Die Kondition wird gelöscht. Frühere und spätere Konditionen bleiben unverändert."}
        </p>
        {vertragLoeschen.isError ? <div className="mt-3"><Hinweis art="fehler">{vertragLoeschen.error.message}</Hinweis></div> : null}
        {konditionLoeschen.isError ? <div className="mt-3"><Hinweis art="fehler">{konditionLoeschen.error.message}</Hinweis></div> : null}
      </Dialog>
      </BlockListe>
    </BlockSeite>
  );
}

function Info({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-1 rounded-xl border border-line bg-surface px-4 py-3.5 text-sm">
      <span className="text-[12.5px] text-muted">{label}</span>
      <span className="text-base font-semibold">{children}</span>
    </div>
  );
}

const konditionSchema = z
  .object({
    gueltig_ab: datumPflicht,
    gueltig_bis: datumOptional,
    kaltmiete: betragOptional,
    nk_vorauszahlung: betragOptional,
    stellplatzmiete: betragOptional,
    kommentar: z.string().max(500),
    dokument_id: z.string(),
    vorherigeBeenden: z.boolean(),
  })
  .superRefine((w, ctx) => {
    if (w.gueltig_bis && w.gueltig_bis < w.gueltig_ab) ctx.addIssue({ code: "custom", path: ["gueltig_bis"], message: "„bis“ liegt vor „ab“" });
    if (![w.kaltmiete, w.nk_vorauszahlung, w.stellplatzmiete].some((b) => b.trim()))
      ctx.addIssue({ code: "custom", path: ["kaltmiete"], message: "Mindestens ein Betrag ist nötig" });
  });
type KonditionFormular = z.infer<typeof konditionSchema>;

function KonditionDialog({ vertrag, kondition, offeneVorgaengerin, schliessen }: { vertrag: Mietvertrag; kondition?: Kondition; offeneVorgaengerin: boolean; schliessen: () => void }) {
  const anlegen = useKonditionAnlegen(vertrag.id);
  const aendern = useKonditionAendern(vertrag.id);
  const dokumente = useDokumente("mietvertrag", vertrag.id);
  const neu = !kondition;
  const { register, handleSubmit, formState, watch, setValue } = useForm<KonditionFormular>({
    resolver: zodResolver(konditionSchema),
    defaultValues: {
      gueltig_ab: kondition?.gueltig_ab ?? "",
      gueltig_bis: kondition?.gueltig_bis ?? "",
      kaltmiete: betragAlsText(kondition?.kaltmiete),
      nk_vorauszahlung: betragAlsText(kondition?.nk_vorauszahlung),
      stellplatzmiete: betragAlsText(kondition?.stellplatzmiete),
      kommentar: kondition?.kommentar ?? "",
      dokument_id: kondition?.dokument_id ? String(kondition.dokument_id) : "",
      vorherigeBeenden: neu && offeneVorgaengerin,
    },
  });
  const f = formState.errors;
  const absenden = handleSubmit(async (w) => {
    const werte = {
      gueltig_ab: w.gueltig_ab,
      gueltig_bis: w.gueltig_bis || null,
      kaltmiete: parseBetrag(w.kaltmiete),
      nk_vorauszahlung: parseBetrag(w.nk_vorauszahlung),
      stellplatzmiete: parseBetrag(w.stellplatzmiete),
      kommentar: w.kommentar.trim() || null,
      dokument_id: w.dokument_id ? Number(w.dokument_id) : null,
    };
    if (kondition) await aendern.mutateAsync({ id: kondition.id, body: werte });
    else await anlegen.mutateAsync({ body: { ...werte, mietvertrag_id: vertrag.id }, vorherigeBeenden: w.vorherigeBeenden });
    schliessen();
  });
  const fehler = anlegen.error ?? aendern.error;
  return (
    <Dialog offen titel={neu ? "Neue Mietkondition" : "Mietkondition bearbeiten"} beiSchliessen={schliessen}>
      <form onSubmit={absenden} noValidate className="flex flex-col gap-3">
        <div className="grid grid-cols-2 gap-3">
          <Feld label="Gültig ab" fehler={f.gueltig_ab?.message}><Eingabe type="date" {...register("gueltig_ab")} aria-invalid={!!f.gueltig_ab} /></Feld>
          <Feld label="Gültig bis" fehler={f.gueltig_bis?.message} hinweis="leer = offen"><Eingabe type="date" {...register("gueltig_bis")} aria-invalid={!!f.gueltig_bis} /></Feld>
          <Feld label="Kaltmiete (€)" fehler={f.kaltmiete?.message}><BetragEingabe {...register("kaltmiete")} placeholder="0,00" aria-invalid={!!f.kaltmiete} /></Feld>
          <Feld label="NK-Vorauszahlung (€)" fehler={f.nk_vorauszahlung?.message}><BetragEingabe {...register("nk_vorauszahlung")} placeholder="0,00" aria-invalid={!!f.nk_vorauszahlung} /></Feld>
          <Feld label="Stellplatzmiete (€)" fehler={f.stellplatzmiete?.message}><BetragEingabe {...register("stellplatzmiete")} placeholder="0,00" aria-invalid={!!f.stellplatzmiete} /></Feld>
          <Feld label="Kommentar" hinweis="z. B. Mieterhöhung nach § 558 BGB"><Eingabe {...register("kommentar")} /></Feld>
          <BelegAuswahl label="Beleg" hinweis="Dokument dieses Vertrags, z. B. das Erhöhungsschreiben" leer="kein Beleg"
            wert={Number(watch("dokument_id")) || null} setzen={(id) => setValue("dokument_id", id ? String(id) : "", { shouldDirty: true })}
            dokumente={dokumente.data ?? []} ziel={{ typ: "mietvertrag", id: vertrag.id, kategorie: "mieterhoehung" }} />
        </div>
        {neu && offeneVorgaengerin ? (
          <label className="flex items-start gap-2 text-sm">
            <input type="checkbox" {...register("vorherigeBeenden")} className="mt-0.5" />
            <span>Bisherige offene Kondition zum Vortag beenden</span>
          </label>
        ) : null}
        {fehler ? <Hinweis art="fehler" titel="Speichern nicht möglich">{fehler.message}</Hinweis> : null}
        <div className="flex justify-end gap-2">
          <Button variante="leise" onClick={schliessen}>Abbrechen</Button>
          <Button type="submit" variante="primaer" disabled={formState.isSubmitting}>Speichern</Button>
        </div>
      </form>
    </Dialog>
  );
}

const vertragSchema = z
  .object({
    startdatum: datumPflicht,
    enddatum: datumOptional,
    kaution: betragOptional,
    faelligkeitstag: z.string().refine((t) => !t || (/^\d{1,2}$/.test(t) && Number(t) >= 1 && Number(t) <= 28), "Ein Tag von 1 bis 28"),
    kaution_raten: z.enum(["1", "2", "3"]),
    kaution_anlage: z.string().max(300),
  })
  .superRefine((w, ctx) => {
    if (w.enddatum && w.enddatum < w.startdatum) ctx.addIssue({ code: "custom", path: ["enddatum"], message: "Das Ende liegt vor dem Beginn" });
  });
type VertragFormular = z.infer<typeof vertragSchema>;

function VertragBearbeiten({ vertrag, schliessen }: { vertrag: Mietvertrag; schliessen: () => void }) {
  const aendern = useVertragAendern(vertrag.id);
  const einheiten = useEinheiten();
  const immobilien = useImmobilien();
  const [weitere, setWeitere] = useState<number[]>(vertrag.weitere_einheit_ids);
  const { register, handleSubmit, formState } = useForm<VertragFormular>({
    resolver: zodResolver(vertragSchema),
    defaultValues: {
      startdatum: vertrag.startdatum,
      enddatum: vertrag.enddatum ?? "",
      kaution: betragAlsText(vertrag.kaution),
      faelligkeitstag: vertrag.faelligkeitstag ? String(vertrag.faelligkeitstag) : "",
      kaution_raten: String(vertrag.kaution_raten ?? 1) as "1" | "2" | "3",
      kaution_anlage: vertrag.kaution_anlage ?? "",
    },
  });
  const f = formState.errors;
  const absenden = handleSubmit(async (w) => {
    await aendern.mutateAsync({
      startdatum: w.startdatum,
      enddatum: w.enddatum || null,
      kaution: parseBetrag(w.kaution),
      faelligkeitstag: w.faelligkeitstag ? Number(w.faelligkeitstag) : null,
      kaution_raten: Number(w.kaution_raten),
      kaution_anlage: w.kaution_anlage.trim() || null,
      weitere_einheit_ids: weitere.filter((x) => x !== vertrag.einheit_id),
    });
    schliessen();
  });
  return (
    <Dialog offen titel="Vertrag bearbeiten" beiSchliessen={schliessen}>
      <form onSubmit={(e) => void absenden(e).catch(() => undefined)} noValidate className="flex flex-col gap-3">
        <div className="grid grid-cols-2 gap-3">
          <Feld label="Beginn" fehler={f.startdatum?.message}><Eingabe type="date" {...register("startdatum")} aria-invalid={!!f.startdatum} /></Feld>
          <Feld label="Ende" fehler={f.enddatum?.message} hinweis="leer = unbefristet"><Eingabe type="date" {...register("enddatum")} aria-invalid={!!f.enddatum} /></Feld>
          <Feld label="Kaution (€)" fehler={f.kaution?.message}><BetragEingabe {...register("kaution")} placeholder="optional" aria-invalid={!!f.kaution} /></Feld>
          <Feld label="Fälligkeit" fehler={f.faelligkeitstag?.message} hinweis="leer = 3. Werktag; sonst Kalendertag"><Eingabe {...register("faelligkeitstag")} inputMode="numeric" placeholder="3. Werktag" /></Feld>
          <Feld label="Kaution in Raten">
            <Auswahl {...register("kaution_raten")}>
              <option value="1">auf einmal</option>
              <option value="2">2 Raten</option>
              <option value="3">3 Raten</option>
            </Auswahl>
          </Feld>
          <Feld label="Anlage der Kaution" hinweis="z. B. Mietkautionskonto bei …"><Eingabe {...register("kaution_anlage")} /></Feld>
        </div>
        {einheiten.data && immobilien.data ? (
          <WeitereEinheitenAuswahl
            einheiten={einheiten.data}
            immobilien={immobilien.data}
            hauptId={vertrag.einheit_id}
            ausgewaehlt={weitere}
            onChange={setWeitere}
          />
        ) : (
          <Laden />
        )}
        <p className="m-0 text-[12.5px] text-muted">Konditionen werden dabei nicht automatisch angepasst. Eine Kondition über das Vertragsende hinaus bitte selbst beenden.</p>
        {aendern.isError ? <Hinweis art="fehler" titel="Speichern nicht möglich">{aendern.error.message}</Hinweis> : null}
        <div className="flex justify-end gap-2">
          <Button variante="leise" onClick={schliessen}>Abbrechen</Button>
          <Button type="submit" variante="primaer" disabled={formState.isSubmitting}>Speichern</Button>
        </div>
      </form>
    </Dialog>
  );
}
