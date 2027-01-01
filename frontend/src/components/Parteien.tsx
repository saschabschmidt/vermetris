// Vertragsparteien eines Mietvertrags: Tabelle mit Reihenfolge, Ein-/Austritt
// und Beleg/Notiz je Ereignis; Aktionen "Mieter tritt ein", "Austritt erfassen", "Korrigieren"
// über die Routen /miete/vertraege/{id}/parteien (app/api/miete.py).
import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Auswahl, Button, Datum, Dialog, Eingabe, Feld, Hinweis, Laden, Panel, Tabelle } from "../design";
import type { Spalte } from "../design";
import { dateiUrl, useDokumente } from "../api/dokumente";
import BelegAuswahl from "./BelegAuswahl";
import { WohnungsgeberDialog } from "./Wohnungsgeberbestaetigung";
import { einheitName, mieterName, useEinheiten, useMieter, useMieterBearbeiten, useParteiAustritt, useParteiEintritt, useParteiKorrigieren, useVertraege } from "../api/stammdaten";
import type { Einheit, Mieter, Mietvertrag, Vertragspartei } from "../api/stammdaten";
import type { Schemas } from "../api/client";
import { datumOptional, datumPflicht } from "../lib/zahlen";

// Vorläufige Regel, je Ereignis getrennt: app/api/miete.py _ereignis_beleg_oder_notiz
const NOTIZ_REGEL = "Ohne Beleg ist eine Notiz mit mindestens 5 Zeichen erforderlich (vorläufige Regel).";

function BelegNotiz({ dokumentId, notiz }: { dokumentId?: number | null; notiz?: string | null }) {
  if (!dokumentId && !notiz) return <span className="text-faint">–</span>;
  return (
    <span className="flex flex-col gap-0.5 text-[12px] text-muted">
      {dokumentId ? (
        <a href={dateiUrl(dokumentId)} target="_blank" rel="noreferrer" className="text-accent-text underline">Beleg ansehen</a>
      ) : null}
      {notiz ? <span className="whitespace-pre-wrap">Notiz: {notiz}</span> : null}
    </span>
  );
}

// Nur wer eine Wohnung bezieht, muss sich anmelden (wie KEINE_WOHNUNG in app/services/wohnungsgeber.py)
const KEINE_WOHNUNG = ["stellplatz", "garage", "gewerbe"];

type DialogState =
  | { art: "wohnungsgeber" }
  | { art: "eintritt" }
  | { art: "austritt"; partei: Vertragspartei }
  | { art: "korrektur"; partei: Vertragspartei }
  | { art: "mieter"; partei: Vertragspartei };

// Hinweis beim Bearbeiten der Mieterdaten (Namensänderung wirkt sich überall aus)
const NAMEN_HINWEIS = "Ändert den Namen überall, auch in künftig neu erzeugten Schreiben für frühere Zeiträume; bereits abgelegte Dokumente bleiben unverändert.";

export function ParteienBereich({ vertrag }: { vertrag: Mietvertrag }) {
  const mieter = useMieter();
  const dokumente = useDokumente("mietvertrag", vertrag.id);
  const eintritt = useParteiEintritt(vertrag.id);
  const austritt = useParteiAustritt(vertrag.id);
  const korrigieren = useParteiKorrigieren(vertrag.id);
  const mieterBearbeiten = useMieterBearbeiten(vertrag.id);
  const vertraege = useVertraege();
  const einheiten = useEinheiten();
  const [dialog, setDialog] = useState<DialogState | null>(null);

  const mitWohnung = (einheiten.data ?? []).some((e) => vertrag.einheit_ids.includes(e.id) && !KEINE_WOHNUNG.includes(e.typ.toLowerCase()));
  const parteien = [...vertrag.parteien].sort((a, b) => a.reihenfolge - b.reihenfolge || a.id - b.id);

  const spalten: Spalte<Vertragspartei>[] = [
    { kopf: "#", breite: "minmax(36px, 0.4fr)", zelle: (p) => <span className="font-mono text-muted">{p.reihenfolge}</span> },
    { kopf: "Mieter", breite: "minmax(140px, 1.4fr)", zelle: (p) => p.name },
    {
      kopf: "Eintritt",
      breite: "minmax(160px, 1.6fr)",
      zelle: (p) => (
        <span className="flex flex-col gap-0.5">
          {p.eintritt ? <Datum iso={p.eintritt} /> : <span className="text-muted">ab Vertragsbeginn</span>}
          <BelegNotiz dokumentId={p.eintritt_dokument_id} notiz={p.eintritt_notiz} />
        </span>
      ),
    },
    {
      kopf: "Austritt",
      breite: "minmax(160px, 1.6fr)",
      zelle: (p) => (
        <span className="flex flex-col gap-0.5">
          {p.austritt ? <Datum iso={p.austritt} /> : <span className="text-muted">offen</span>}
          <BelegNotiz dokumentId={p.austritt_dokument_id} notiz={p.austritt_notiz} />
        </span>
      ),
    },
    {
      kopf: "",
      breite: "minmax(240px, 2fr)",
      rechts: true,
      zelle: (p) => (
        <span className="flex justify-end gap-1">
          {!p.austritt ? (
            <Button groesse="klein" variante="leise" onClick={() => setDialog({ art: "austritt", partei: p })}>Austritt erfassen</Button>
          ) : null}
          <Button groesse="klein" variante="leise" onClick={() => setDialog({ art: "korrektur", partei: p })}>Korrigieren</Button>
          <Button groesse="klein" variante="leise" onClick={() => setDialog({ art: "mieter", partei: p })}>Mieterdaten bearbeiten</Button>
        </span>
      ),
    },
  ];

  return (
    <Panel
      titel="Mieter"
      aktionen={
        <>
          {mitWohnung && parteien.length ? <Button groesse="klein" onClick={() => setDialog({ art: "wohnungsgeber" })}>Wohnungsgeberbestätigung</Button> : null}
          <Button groesse="klein" variante="primaer" onClick={() => setDialog({ art: "eintritt" })}>Mieter tritt ein</Button>
        </>
      }
    >
      {mieter.isPending || dokumente.isPending ? (
        <Laden />
      ) : (
        <Tabelle spalten={spalten} zeilen={parteien} schluessel={(p) => p.id} leer="Keine Parteien erfasst." mindestbreite={820} />
      )}
      {dialog?.art === "wohnungsgeber" ? <WohnungsgeberDialog vertragId={vertrag.id} schliessen={() => setDialog(null)} /> : null}
      {dialog?.art === "eintritt" ? (
        <EintrittDialog vertrag={vertrag} mieter={mieter.data ?? []} dokumente={dokumente.data ?? []} mutation={eintritt} schliessen={() => setDialog(null)} />
      ) : null}
      {dialog?.art === "austritt" ? (
        <AustrittDialog vertrag={vertrag} partei={dialog.partei} dokumente={dokumente.data ?? []} mutation={austritt} schliessen={() => setDialog(null)} />
      ) : null}
      {dialog?.art === "korrektur" ? (
        <KorrekturDialog vertrag={vertrag} partei={dialog.partei} mieter={mieter.data ?? []} dokumente={dokumente.data ?? []} mutation={korrigieren} schliessen={() => setDialog(null)} />
      ) : null}
      {dialog?.art === "mieter" ? (
        <MieterBearbeitenDialog
          partei={dialog.partei}
          mieter={mieter.data?.find((x) => x.id === dialog.partei.mieter_id)}
          weitereVertraege={(vertraege.data ?? []).filter((v) => v.id !== vertrag.id && v.parteien.some((p) => p.mieter_id === dialog.partei.mieter_id))}
          einheiten={einheiten.data ?? []}
          mutation={mieterBearbeiten}
          schliessen={() => setDialog(null)}
        />
      ) : null}
    </Panel>
  );
}

const eintrittSchema = z
  .object({
    art: z.enum(["neu", "bestehend"]),
    mieter_id: z.string(),
    vorname: z.string(),
    nachname: z.string(),
    kontakt: z.string(),
    eintritt: datumPflicht,
    austritt: datumOptional,
    eintritt_notiz: z.string().max(500, "Höchstens 500 Zeichen"),
  })
  .superRefine((w, ctx) => {
    if (w.art === "bestehend" && !w.mieter_id) ctx.addIssue({ code: "custom", path: ["mieter_id"], message: "Bitte einen Mieter wählen" });
    if (w.art === "neu" && !w.vorname.trim()) ctx.addIssue({ code: "custom", path: ["vorname"], message: "Vorname erforderlich" });
    if (w.art === "neu" && !w.nachname.trim()) ctx.addIssue({ code: "custom", path: ["nachname"], message: "Nachname erforderlich" });
    if (w.austritt && w.austritt < w.eintritt) ctx.addIssue({ code: "custom", path: ["austritt"], message: "Der Austritt liegt vor dem Eintritt" });
  });
type EintrittFormular = z.infer<typeof eintrittSchema>;

function EintrittDialog({ vertrag, mieter, dokumente, mutation, schliessen }: {
  vertrag: Mietvertrag;
  mieter: Mieter[];
  dokumente: { id: number; dateiname: string }[];
  mutation: ReturnType<typeof useParteiEintritt>;
  schliessen: () => void;
}) {
  const [beleg, setBeleg] = useState<number | null>(null);
  const [notizFehler, setNotizFehler] = useState("");
  const { register, handleSubmit, watch, formState } = useForm<EintrittFormular>({
    resolver: zodResolver(eintrittSchema),
    defaultValues: {
      art: mieter.length ? "bestehend" : "neu",
      mieter_id: "",
      vorname: "",
      nachname: "",
      kontakt: "",
      eintritt: "",
      austritt: "",
      eintritt_notiz: "",
    },
  });
  const f = formState.errors;
  const art = watch("art");
  const absenden = handleSubmit(async (w) => {
    setNotizFehler("");
    if (!beleg && w.eintritt_notiz.trim().length < 5) {
      setNotizFehler(NOTIZ_REGEL);
      return;
    }
    const body: Schemas["ParteiEintrittIn"] = {
      eintritt: w.eintritt,
      austritt: w.austritt || null,
      eintritt_dokument_id: beleg,
      eintritt_notiz: w.eintritt_notiz.trim() || null,
    };
    if (w.art === "neu") {
      body.neuer_mieter = { vorname: w.vorname.trim(), nachname: w.nachname.trim(), kontakt_daten: w.kontakt.trim() || null };
    } else {
      body.mieter_id = Number(w.mieter_id);
    }
    try {
      await mutation.mutateAsync(body);
      schliessen();
    } catch {
      // Fehlermeldung steht als Hinweis im Dialog
    }
  });
  return (
    <Dialog offen titel="Mieter tritt ein" beiSchliessen={schliessen}>
      <form onSubmit={(e) => void absenden(e).catch(() => undefined)} noValidate className="flex flex-col gap-3">
        <div className="flex gap-4 text-sm" role="radiogroup" aria-label="Mieter hinzufügen">
          <label className="flex items-center gap-2">
            <input type="radio" value="neu" {...register("art")} /> Neuer Mieter
          </label>
          <label className="flex items-center gap-2">
            <input type="radio" value="bestehend" {...register("art")} disabled={!mieter.length} /> Bestehender Mieter
          </label>
        </div>
        {art === "bestehend" ? (
          <Feld label="Mieter" fehler={f.mieter_id?.message}>
            <Auswahl {...register("mieter_id")} aria-invalid={!!f.mieter_id} className="max-w-sm">
              <option value="">Bitte wählen</option>
              {mieter.map((m) => <option key={m.id} value={m.id}>{mieterName(m)}</option>)}
            </Auswahl>
          </Feld>
        ) : (
          <div className="flex flex-wrap gap-3">
            <Feld label="Vorname" fehler={f.vorname?.message}><Eingabe {...register("vorname")} aria-invalid={!!f.vorname} /></Feld>
            <Feld label="Nachname" fehler={f.nachname?.message}><Eingabe {...register("nachname")} aria-invalid={!!f.nachname} /></Feld>
            <Feld label="Kontakt" hinweis="optional, z. B. Telefon oder E-Mail"><Eingabe {...register("kontakt")} className="min-w-64" /></Feld>
          </div>
        )}
        <div className="grid grid-cols-2 gap-3">
          <Feld label="Eintritt" fehler={f.eintritt?.message}><Eingabe type="date" {...register("eintritt")} aria-invalid={!!f.eintritt} /></Feld>
          <Feld label="Austritt" hinweis="leer = offen" fehler={f.austritt?.message}><Eingabe type="date" {...register("austritt")} aria-invalid={!!f.austritt} /></Feld>
        </div>
        <BelegAuswahl
          label="Beleg"
          wert={beleg}
          setzen={setBeleg}
          dokumente={dokumente}
          ziel={{ typ: "mietvertrag", id: vertrag.id, kategorie: "mietvertrag" }}
        />
        <Feld label="Notiz" hinweis={NOTIZ_REGEL} fehler={notizFehler || f.eintritt_notiz?.message}>
          <Eingabe {...register("eintritt_notiz")} aria-invalid={!!(notizFehler || f.eintritt_notiz)} />
        </Feld>
        {mutation.isError ? <Hinweis art="fehler" titel="Nicht gespeichert">{mutation.error.message}</Hinweis> : null}
        <div className="flex justify-end gap-2">
          <Button variante="leise" onClick={schliessen}>Abbrechen</Button>
          <Button type="submit" variante="primaer" disabled={formState.isSubmitting}>Eintritt speichern</Button>
        </div>
      </form>
    </Dialog>
  );
}

const austrittSchema = z.object({
  austritt: datumPflicht,
  austritt_notiz: z.string().max(500, "Höchstens 500 Zeichen"),
});
type AustrittFormular = z.infer<typeof austrittSchema>;

function AustrittDialog({ vertrag, partei, dokumente, mutation, schliessen }: {
  vertrag: Mietvertrag;
  partei: Vertragspartei;
  dokumente: { id: number; dateiname: string }[];
  mutation: ReturnType<typeof useParteiAustritt>;
  schliessen: () => void;
}) {
  const [beleg, setBeleg] = useState<number | null>(partei.austritt_dokument_id ?? null);
  const [notizFehler, setNotizFehler] = useState("");
  const { register, handleSubmit, formState } = useForm<AustrittFormular>({
    resolver: zodResolver(austrittSchema),
    defaultValues: { austritt: partei.austritt ?? "", austritt_notiz: partei.austritt_notiz ?? "" },
  });
  const f = formState.errors;
  const absenden = handleSubmit(async (w) => {
    setNotizFehler("");
    if (!beleg && w.austritt_notiz.trim().length < 5) {
      setNotizFehler(NOTIZ_REGEL);
      return;
    }
    try {
      await mutation.mutateAsync({
        parteiId: partei.id,
        body: { austritt: w.austritt, austritt_dokument_id: beleg, austritt_notiz: w.austritt_notiz.trim() || null },
      });
      schliessen();
    } catch {
      // Fehlermeldung steht als Hinweis im Dialog
    }
  });
  return (
    <Dialog offen titel={`Austritt erfassen: ${partei.name}`} beiSchliessen={schliessen}>
      <form onSubmit={(e) => void absenden(e).catch(() => undefined)} noValidate className="flex flex-col gap-3">
        <Feld label="Austritt" fehler={f.austritt?.message}><Eingabe type="date" {...register("austritt")} aria-invalid={!!f.austritt} /></Feld>
        <BelegAuswahl
          label="Beleg"
          wert={beleg}
          setzen={setBeleg}
          dokumente={dokumente}
          ziel={{ typ: "mietvertrag", id: vertrag.id, kategorie: "mietvertrag" }}
        />
        <Feld label="Notiz" hinweis={NOTIZ_REGEL} fehler={notizFehler || f.austritt_notiz?.message}>
          <Eingabe {...register("austritt_notiz")} aria-invalid={!!(notizFehler || f.austritt_notiz)} />
        </Feld>
        {mutation.isError ? <Hinweis art="fehler" titel="Nicht gespeichert">{mutation.error.message}</Hinweis> : null}
        <div className="flex justify-end gap-2">
          <Button variante="leise" onClick={schliessen}>Abbrechen</Button>
          <Button type="submit" variante="primaer" disabled={formState.isSubmitting}>Austritt speichern</Button>
        </div>
      </form>
    </Dialog>
  );
}

const korrekturSchema = z
  .object({
    mieter_id: z.string(),
    reihenfolge: z.string().refine((t) => !t || (/^\d+$/.test(t) && Number(t) >= 1), "Eine Zahl ab 1"),
    eintritt: datumOptional,
    austritt: datumOptional,
    eintritt_notiz: z.string().max(500, "Höchstens 500 Zeichen"),
    austritt_notiz: z.string().max(500, "Höchstens 500 Zeichen"),
  })
  .superRefine((w, ctx) => {
    if (w.eintritt && w.austritt && w.austritt < w.eintritt) {
      ctx.addIssue({ code: "custom", path: ["austritt"], message: "Der Austritt liegt vor dem Eintritt" });
    }
  });
type KorrekturFormular = z.infer<typeof korrekturSchema>;

function KorrekturDialog({ vertrag, partei, mieter, dokumente, mutation, schliessen }: {
  vertrag: Mietvertrag;
  partei: Vertragspartei;
  mieter: Mieter[];
  dokumente: { id: number; dateiname: string }[];
  mutation: ReturnType<typeof useParteiKorrigieren>;
  schliessen: () => void;
}) {
  const [belegEin, setBelegEin] = useState<number | null>(partei.eintritt_dokument_id ?? null);
  const [belegAus, setBelegAus] = useState<number | null>(partei.austritt_dokument_id ?? null);
  const [fehler, setFehler] = useState("");
  const { register, handleSubmit, formState } = useForm<KorrekturFormular>({
    resolver: zodResolver(korrekturSchema),
    defaultValues: {
      mieter_id: String(partei.mieter_id),
      reihenfolge: String(partei.reihenfolge),
      eintritt: partei.eintritt ?? "",
      austritt: partei.austritt ?? "",
      eintritt_notiz: partei.eintritt_notiz ?? "",
      austritt_notiz: partei.austritt_notiz ?? "",
    },
  });
  const f = formState.errors;
  const absenden = handleSubmit(async (w) => {
    setFehler("");
    const body: Schemas["ParteiKorrekturIn"] = {};
    if (w.mieter_id && Number(w.mieter_id) !== partei.mieter_id) body.mieter_id = Number(w.mieter_id);
    if (w.reihenfolge && Number(w.reihenfolge) !== partei.reihenfolge) body.reihenfolge = Number(w.reihenfolge);
    // Je Ereignis nurmitsenden, wenn sich etwas ändert (sonst greift die Beleg/Notiz-Regel unnötig)
    const eintrittGeaendert =
      w.eintritt !== (partei.eintritt ?? "") || belegEin !== (partei.eintritt_dokument_id ?? null) || w.eintritt_notiz.trim() !== (partei.eintritt_notiz ?? "");
    if (eintrittGeaendert) {
      if (!belegEin && w.eintritt_notiz.trim().length < 5) {
        setFehler(`Eintritt: ${NOTIZ_REGEL}`);
        return;
      }
      body.eintritt = w.eintritt || null;
      body.eintritt_dokument_id = belegEin;
      body.eintritt_notiz = w.eintritt_notiz.trim() || null;
    }
    const austrittGeaendert =
      w.austritt !== (partei.austritt ?? "") || belegAus !== (partei.austritt_dokument_id ?? null) || w.austritt_notiz.trim() !== (partei.austritt_notiz ?? "");
    if (austrittGeaendert) {
      if (!belegAus && w.austritt_notiz.trim().length < 5) {
        setFehler(`Austritt: ${NOTIZ_REGEL}`);
        return;
      }
      body.austritt = w.austritt || null;
      body.austritt_dokument_id = belegAus;
      body.austritt_notiz = w.austritt_notiz.trim() || null;
    }
    try {
      await mutation.mutateAsync({ parteiId: partei.id, body });
      schliessen();
    } catch {
      // Fehlermeldung steht als Hinweis im Dialog
    }
  });
  return (
    <Dialog offen breit titel={`Partei korrigieren: ${partei.name}`} beiSchliessen={schliessen}>
      <form onSubmit={(e) => void absenden(e).catch(() => undefined)} noValidate className="flex flex-col gap-3">
        <div className="grid grid-cols-2 gap-3">
          <Feld label="Mieter">
            <Auswahl {...register("mieter_id")}>
              {mieter.map((m) => <option key={m.id} value={m.id}>{mieterName(m)}</option>)}
            </Auswahl>
          </Feld>
          <Feld label="Reihenfolge" fehler={f.reihenfolge?.message}><Eingabe {...register("reihenfolge")} inputMode="numeric" aria-invalid={!!f.reihenfolge} /></Feld>
          <Feld label="Eintritt" hinweis="leer = ab Vertragsbeginn" fehler={f.eintritt?.message}><Eingabe type="date" {...register("eintritt")} aria-invalid={!!f.eintritt} /></Feld>
          <Feld label="Austritt" hinweis="leer = offen" fehler={f.austritt?.message}><Eingabe type="date" {...register("austritt")} aria-invalid={!!f.austritt} /></Feld>
        </div>
        <fieldset className="m-0 flex flex-col gap-3 border-0 p-0">
          <legend className="mb-1 text-[12.5px] text-muted">Eintritt: Beleg oder Notiz</legend>
          <BelegAuswahl label="Beleg Eintritt" wert={belegEin} setzen={setBelegEin} dokumente={dokumente} ziel={{ typ: "mietvertrag", id: vertrag.id, kategorie: "mietvertrag" }} />
          <Feld label="Notiz Eintritt" hinweis={NOTIZ_REGEL} fehler={f.eintritt_notiz?.message}>
            <Eingabe {...register("eintritt_notiz")} aria-invalid={!!f.eintritt_notiz} />
          </Feld>
        </fieldset>
        <fieldset className="m-0 flex flex-col gap-3 border-0 p-0">
          <legend className="mb-1 text-[12.5px] text-muted">Austritt: Beleg oder Notiz</legend>
          <BelegAuswahl label="Beleg Austritt" wert={belegAus} setzen={setBelegAus} dokumente={dokumente} ziel={{ typ: "mietvertrag", id: vertrag.id, kategorie: "mietvertrag" }} />
          <Feld label="Notiz Austritt" hinweis={NOTIZ_REGEL} fehler={f.austritt_notiz?.message}>
            <Eingabe {...register("austritt_notiz")} aria-invalid={!!f.austritt_notiz} />
          </Feld>
        </fieldset>
        {fehler ? <Hinweis art="fehler">{fehler}</Hinweis> : null}
        {mutation.isError ? <Hinweis art="fehler" titel="Nicht gespeichert">{mutation.error.message}</Hinweis> : null}
        <div className="flex justify-end gap-2">
          <Button variante="leise" onClick={schliessen}>Abbrechen</Button>
          <Button type="submit" variante="primaer" disabled={formState.isSubmitting}>Speichern</Button>
        </div>
      </form>
    </Dialog>
  );
}

const mieterBearbeitenSchema = z
  .object({
    vorname: z.string(),
    nachname: z.string(),
    kontakt: z.string(),
  })
  .superRefine((w, ctx) => {
    if (!w.vorname.trim()) ctx.addIssue({ code: "custom", path: ["vorname"], message: "Vorname erforderlich" });
    if (!w.nachname.trim()) ctx.addIssue({ code: "custom", path: ["nachname"], message: "Nachname erforderlich" });
  });
type MieterBearbeitenFormular = z.infer<typeof mieterBearbeitenSchema>;

function MieterBearbeitenDialog({ partei, mieter, weitereVertraege, einheiten, mutation, schliessen }: {
  partei: Vertragspartei;
  mieter: Mieter | undefined;
  weitereVertraege: Mietvertrag[];
  einheiten: Einheit[];
  mutation: ReturnType<typeof useMieterBearbeiten>;
  schliessen: () => void;
}) {
  const { register, handleSubmit, formState } = useForm<MieterBearbeitenFormular>({
    resolver: zodResolver(mieterBearbeitenSchema),
    defaultValues: {
      vorname: mieter?.vorname ?? "",
      nachname: mieter?.nachname ?? "",
      kontakt: mieter?.kontakt_daten ?? "",
    },
  });
  const f = formState.errors;
  const absenden = handleSubmit(async (w) => {
    try {
      await mutation.mutateAsync({
        id: partei.mieter_id,
        body: { vorname: w.vorname.trim(), nachname: w.nachname.trim(), kontakt_daten: w.kontakt.trim() || null },
      });
      schliessen();
    } catch {
      // Fehlermeldung steht als Hinweis im Dialog
    }
  });
  return (
    <Dialog offen titel={`Mieterdaten bearbeiten: ${partei.name}`} beiSchliessen={schliessen}>
      <form onSubmit={(e) => void absenden(e).catch(() => undefined)} noValidate className="flex flex-col gap-3">
        <div className="flex flex-wrap gap-3">
          <Feld label="Vorname" fehler={f.vorname?.message}><Eingabe {...register("vorname")} aria-invalid={!!f.vorname} /></Feld>
          <Feld label="Nachname" fehler={f.nachname?.message}><Eingabe {...register("nachname")} aria-invalid={!!f.nachname} /></Feld>
          <Feld label="Kontakt" hinweis="optional, z. B. Telefon oder E-Mail"><Eingabe {...register("kontakt")} className="min-w-64" /></Feld>
        </div>
        <Hinweis>{NAMEN_HINWEIS}</Hinweis>
        {weitereVertraege.length ? (
          <Hinweis titel="Auch Partei in weiteren Verträgen">
            <span className="flex flex-col gap-0.5">
              {weitereVertraege.map((v) => (
                <span key={v.id}>
                  auch in Vertrag {einheitName(einheiten.find((x) => x.id === v.einheit_id))} (ab <Datum iso={v.startdatum} />)
                </span>
              ))}
            </span>
          </Hinweis>
        ) : null}
        {mutation.isError ? <Hinweis art="fehler" titel="Nicht gespeichert">{mutation.error.message}</Hinweis> : null}
        <div className="flex justify-end gap-2">
          <Button variante="leise" onClick={schliessen}>Abbrechen</Button>
          <Button type="submit" variante="primaer" disabled={formState.isSubmitting}>Speichern</Button>
        </div>
      </form>
    </Dialog>
  );
}
