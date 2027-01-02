// Dialog „Erwerb erfassen/bearbeiten“ mit Nebenkosten, Einheiten, Steuerangaben und Unterlagen.
import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Auswahl, BetragEingabe, Button, Dialog, Eingabe, Feld, Hinweis, formatEUR } from "../design";
import { useDokumente } from "../api/dokumente";
import { useDarlehen } from "../api/finanzierung";
import { einheitName, useErwerbAendern, useErwerbAnlegen, useErwerbLoeschen } from "../api/stammdaten";
import type { Einheit, Erwerb } from "../api/stammdaten";
import { afaSatzUeblich } from "../api/steuer";
import { ERWERB_ARTEN, UNENTGELTLICH, positionAusApi, positionenFuerApi } from "../lib/erwerb";
import type { PositionEntwurf } from "../lib/erwerb";
import { betragAlsText, betragOptional, betragPflicht, datumOptional, datumPflicht, parseBetrag } from "../lib/zahlen";
import { DokumenteBereich } from "./Dokumente";
import { NebenkostenEditor } from "./Nebenkosten";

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

/** Erwerb erfassen oder bearbeiten; `objektId` stellt die Einheiten dieses Objekts voran, ohne Angabe stehen alle zur Wahl. */
export function ErwerbDialog({
  erwerb,
  objektId,
  einheiten,
  objekte,
  schliessen,
  geloescht = schliessen,
}: {
  erwerb?: Erwerb;
  objektId?: number;
  einheiten: Einheit[];
  objekte: { id: number; name: string }[];
  schliessen: () => void;
  geloescht?: () => void;
}) {
  const anlegen = useErwerbAnlegen();
  const aendern = useErwerbAendern();
  const loeschen = useErwerbLoeschen();
  const [auswahl, setAuswahl] = useState<number[]>(erwerb?.einheit_ids ?? []);
  const [andereZeigen, setAndereZeigen] = useState(() => objektId === undefined || (erwerb?.immobilie_ids ?? []).some((o) => o !== objektId));
  const [st, setSt] = useState<SteuerWerte>(() => steuerStart(erwerb));
  const [positionen, setPositionen] = useState<PositionEntwurf[]>(() => (erwerb?.nebenkosten_positionen ?? []).map(positionAusApi));
  const [nkFehler, setNkFehler] = useState<string | null>(null);
  const belege = useDokumente("erwerb", erwerb?.id ?? 0);
  const darlehenAlle = useDarlehen();
  const darlehenOptionen: [number, string][] = (darlehenAlle.data ?? [])
    .filter((d) => (erwerb && d.erwerb_id === erwerb.id) || (erwerb?.immobilie_ids ?? [objektId]).some((o) => o !== undefined && d.immobilie_ids.includes(o)))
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
          {objektId === undefined ? null : (
            <label className="mt-1 flex items-center gap-2 text-[13px] text-muted">
              <input type="checkbox" checked={andereZeigen} onChange={(e) => setAndereZeigen(e.target.checked)} />
              Einheiten aus anderen Objekten anzeigen
            </label>
          )}
        </fieldset>
        <SteuerFelder erwerb={erwerb} st={st} setSt={setSt} />
        {fehler ? <Hinweis art="fehler" titel="Nicht möglich">{fehler.message}</Hinweis> : null}
        <div className="flex justify-between gap-2">
          {erwerb ? (
            <Button
              variante="gefahr"
              disabled={loeschen.isPending}
              onClick={async () => {
                try {
                  await loeschen.mutateAsync(erwerb.id);
                  geloescht();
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
};

function zahlText(n: number | null | undefined): string {
  return n === null || n === undefined ? "" : String(n).replace(".", ",");
}

function steuerStart(e?: Erwerb): SteuerWerte {
  return {
    methode: e?.gebaeudeanteil_methode ?? "", gebaeudeanteil: zahlText(e?.gebaeudeanteil), afa_satz: zahlText(e?.afa_satz), afa_beginn: e?.afa_beginn ?? "",
    baujahr: e?.baujahr ? String(e.baujahr) : "",
  };
}

function ganz(t: string): number | null {
  const n = parseInt(t, 10);
  return Number.isFinite(n) ? n : null;
}

function steuerBody(st: SteuerWerte) {
  return {
    gebaeudeanteil_methode: (st.methode || null) as "frei" | "kaufvertrag" | "arbeitshilfe" | null,
    gebaeudeanteil: parseBetrag(st.gebaeudeanteil),
    afa_satz: parseBetrag(st.afa_satz),
    afa_beginn: st.afa_beginn || null,
    baujahr: ganz(st.baujahr),
  };
}

function SteuerFelder({ erwerb, st, setSt }: { erwerb?: Erwerb; st: SteuerWerte; setSt: (s: SteuerWerte) => void }) {
  const [offen, setOffen] = useState(Boolean(st.methode || st.gebaeudeanteil || st.afa_satz));
  const setze = (k: keyof SteuerWerte) => (e: { target: { value: string } }) => setSt({ ...st, [k]: e.target.value });
  const ueblich = afaSatzUeblich(ganz(st.baujahr));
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
          <p className="m-0 text-[13px] text-muted">
            {erwerb ? "Die Arbeitshilfe des BMF ausfüllen und den Gebäudeanteil je Einheit festlegen: auf der Seite des Erwerbs unter „Kaufpreisaufteilung“."
              : "Nach dem Anlegen lässt sich auf der Seite des Erwerbs unter „Kaufpreisaufteilung“ die Arbeitshilfe des BMF ausfüllen."}
          </p>
        </>
      ) : null}
    </fieldset>
  );
}
