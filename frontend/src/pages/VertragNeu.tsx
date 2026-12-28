import { useEffect, useState } from "react";
// Mietvertrag mit erster Kondition anlegen (Plan-Schritt 2.4, ersetzt MieterVertraege).
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Auswahl, BetragEingabe, Button, Eingabe, FehlerAnzeige, Feld, Hinweis, Laden, Panel, SeitenKopf, formatEUR } from "../design";
import { einheitName, mieterName, useEinheiten, useImmobilien, useMieter, useMieterAnlegen, useVertragAnlegen } from "../api/stammdaten";
import type { Einheit } from "../api/stammdaten";
import type { Schemas } from "../api/client";
import { WeitereEinheitenAuswahl } from "../components/WeitereEinheiten";
import { betragOptional, datumOptional, datumPflicht, parseBetrag } from "../lib/zahlen";
import { aktuellerMonat, monatAlsDatum, stichtagPruefen } from "../lib/stichtag";
import { useFormularschutz } from "../lib/verlustschutz";
import { MIETARTEN, NK_ARTEN, indexAusTabelle, indexText, useVpi, veroeffentlichtBis } from "../api/indexmiete";

// Mieter des Vertrags: Liste von Parteien, Reihenfolge = Listenreihenfolge.
// Der Entwurf wird per "Zur Liste hinzufügen" übernommen oder automatisch beim Absenden,
// wenn er ausgefüllt ist (bisheriges Ein-Mieter-Verhalten).
type ParteiEntwurf = { art: "neu" | "bestehend"; mieter_id: string; vorname: string; nachname: string; kontakt: string };
const entwurfLeer: ParteiEntwurf = { art: "neu", mieter_id: "", vorname: "", nachname: "", kontakt: "" };

const schema = z
  .object({
    immobilie_id: z.string().min(1, "Bitte ein Objekt wählen"),
    einheit_id: z.string().min(1, "Bitte eine Einheit wählen"),
    startdatum: datumPflicht,
    enddatum: datumOptional,
    kaution: betragOptional,
    kaltmiete: betragOptional,
    nk_vorauszahlung: betragOptional,
    stellplatzmiete: betragOptional,
    faelligkeitstag: z.string().refine((t) => !t || (/^\d{1,2}$/.test(t) && Number(t) >= 1 && Number(t) <= 28), "Ein Tag von 1 bis 28"),
    // Mietkonto geführt ab
    kontoModus: z.enum(["voll", "stichtag"]),
    konto_ab: z.string(),
    anfangssaldo: z.string(),
    anfangssaldo_kommentar: z.string().max(500, "Höchstens 500 Zeichen"),
    // Mietart und Nebenkostenart
    mietart: z.enum(["standard", "index", "staffel"]),
    nebenkosten_art: z.enum(["vorauszahlung", "pauschale", "inklusiv"]),
    index_monat: z.string(),
    index_wert: z.string(),
    index_basisjahr: z.string(),
    abschluss_am: datumOptional,
  })
  .superRefine((w, ctx) => {
    if (w.enddatum && w.enddatum < w.startdatum) ctx.addIssue({ code: "custom", path: ["enddatum"], message: "Das Ende liegt vor dem Beginn" });
    if (w.kontoModus === "stichtag") {
      const st = stichtagPruefen(w.startdatum, w.konto_ab, w.anfangssaldo);
      if (st.monat) ctx.addIssue({ code: "custom", path: ["konto_ab"], message: st.monat });
      if (st.saldo) ctx.addIssue({ code: "custom", path: ["anfangssaldo"], message: st.saldo });
    }
    if (w.mietart === "index" && (w.index_monat || w.index_wert.trim())) {
      const iw = parseBetrag(w.index_wert);
      if (!w.index_monat) ctx.addIssue({ code: "custom", path: ["index_monat"], message: "Bitte den Monat des Ausgangsindex wählen" });
      if (iw == null || iw <= 0) ctx.addIssue({ code: "custom", path: ["index_wert"], message: "Bitte einen Indexwert wie 117,8 angeben" });
      if (!/^\d{4}$/.test(w.index_basisjahr)) ctx.addIssue({ code: "custom", path: ["index_basisjahr"], message: "Basisjahr, z. B. 2020" });
    }
    if (![w.kaltmiete, w.nk_vorauszahlung, w.stellplatzmiete].some((b) => b.trim()))
      ctx.addIssue({ code: "custom", path: ["kaltmiete"], message: "Mindestens ein Betrag der Miete ist nötig" });
  });
type Formular = z.infer<typeof schema>;

export default function VertragNeu() {
  const [suche] = useSearchParams();
  const einheiten = useEinheiten();
  if (einheiten.isPending) return <Panel><Laden /></Panel>;
  if (einheiten.isError) return <Panel><FehlerAnzeige fehler={einheiten.error} erneut={() => einheiten.refetch()} /></Panel>;
  const vorauswahl = einheiten.data.find((e) => String(e.id) === suche.get("einheit"));
  return <VertragFormular key={vorauswahl?.id ?? "neu"} einheiten={einheiten.data} vorauswahl={vorauswahl} />;
}

function VertragFormular({ einheiten, vorauswahl }: { einheiten: Einheit[]; vorauswahl?: Einheit }) {
  const navigate = useNavigate();
  const immobilien = useImmobilien();
  const mieter = useMieter();
  const mieterAnlegen = useMieterAnlegen();
  const vertragAnlegen = useVertragAnlegen();
  const formularschutz = useFormularschutz();

  const { register, handleSubmit, formState, watch, setValue } = useForm<Formular>({
    resolver: zodResolver(schema),
    defaultValues: {
      immobilie_id: vorauswahl ? String(vorauswahl.immobilie_id) : "", einheit_id: vorauswahl ? String(vorauswahl.id) : "",
      startdatum: "", enddatum: "", kaution: "", kaltmiete: "", nk_vorauszahlung: "", stellplatzmiete: "", faelligkeitstag: "",
      kontoModus: "voll", konto_ab: aktuellerMonat(), anfangssaldo: "", anfangssaldo_kommentar: "",
      mietart: "standard", nebenkosten_art: "vorauszahlung", index_monat: "", index_wert: "", index_basisjahr: "2020", abschluss_am: "",
    },
  });
  const f = formState.errors;
  const immobilieId = watch("immobilie_id");
  const [parteiListe, setParteiListe] = useState<ParteiEntwurf[]>([]);
  const [entwurf, setEntwurf] = useState<ParteiEntwurf>(entwurfLeer);
  const [listeFehler, setListeFehler] = useState("");
  const summe = ["kaltmiete", "nk_vorauszahlung", "stellplatzmiete"].reduce((s, feld) => s + (parseBetrag(watch(feld as "kaltmiete")) ?? 0), 0);
  const passendeEinheiten = einheiten.filter((e) => String(e.immobilie_id) === immobilieId);
  const hauptId = watch("einheit_id");
  const [weitere, setWeitere] = useState<number[]>([]);
  const kontoModus = watch("kontoModus");
  const kontoAb = watch("konto_ab");
  const anfangssaldo = watch("anfangssaldo");
  const mietart = watch("mietart");
  const nkArt = watch("nebenkosten_art");
  const abschluss = watch("abschluss_am");
  const vpi = useVpi();
  const tabelle = indexAusTabelle(vpi.data, watch("index_monat"), watch("index_basisjahr"));
  const indexWertEingabe = parseBetrag(watch("index_wert"));
  const veroeffentlicht = veroeffentlichtBis(abschluss);
  useEffect(() => {
    // Stichtag im laufenden Monat: Saldo 0,00 vorschlagen
    if (kontoModus === "stichtag" && kontoAb === aktuellerMonat() && !anfangssaldo.trim()) setValue("anfangssaldo", "0,00");
  }, [kontoModus, kontoAb, anfangssaldo, setValue]);

  const entwurfAusgefuellt = entwurf.art === "bestehend" ? !!entwurf.mieter_id : !!(entwurf.vorname.trim() || entwurf.nachname.trim());

  const hinzufuegen = () => {
    setListeFehler("");
    if (entwurf.art === "bestehend" && !entwurf.mieter_id) {
      setListeFehler("Bitte einen bestehenden Mieter wählen.");
      return;
    }
    if (entwurf.art === "neu" && (!entwurf.vorname.trim() || !entwurf.nachname.trim())) {
      setListeFehler("Für einen neuen Mieter bitte Vor- und Nachname angeben.");
      return;
    }
    setParteiListe((liste) => [...liste, { ...entwurf }]);
    setEntwurf({ ...entwurfLeer, art: entwurf.art });
  };

  const verschieben = (i: number, delta: number) =>
    setParteiListe((liste) => {
      const neu = [...liste];
      const j = i + delta;
      const tmp = neu[i];
      neu[i] = neu[j];
      neu[j] = tmp;
      return neu;
    });

  const absenden = handleSubmit(async (w) => {
    setListeFehler("");
    // Ausgefüllten Entwurf noch übernehmen (Ein-Mieter-Flow wie bisher)
    const liste = [...parteiListe];
    if (entwurfAusgefuellt) {
      if (entwurf.art === "bestehend" && !entwurf.mieter_id) {
        setListeFehler("Bitte einen bestehenden Mieter wählen.");
        return;
      }
      if (entwurf.art === "neu" && (!entwurf.vorname.trim() || !entwurf.nachname.trim())) {
        setListeFehler("Für einen neuen Mieter bitte Vor- und Nachname angeben.");
        return;
      }
      liste.push({ ...entwurf });
    }
    if (!liste.length) {
      setListeFehler("Bitte mindestens einen Mieter hinzufügen.");
      return;
    }
    const bestehende = liste.filter((x) => x.art === "bestehend").map((x) => Number(x.mieter_id));
    if (new Set(bestehende).size !== bestehende.length) {
      setListeFehler("Derselbe Mieter darf nicht zweimal im Vertrag stehen.");
      return;
    }
    // parteien statt mieter_id; Reihenfolge = Listenreihenfolge
    const parteien: Schemas["VertragsparteiIn"][] = [];
    for (const eintrag of liste) {
      let mieterId: number;
      if (eintrag.art === "bestehend") {
        mieterId = Number(eintrag.mieter_id);
      } else {
        mieterId = (await mieterAnlegen.mutateAsync({
          vorname: eintrag.vorname.trim(),
          nachname: eintrag.nachname.trim(),
          kontakt_daten: eintrag.kontakt.trim() || null,
        })).id;
      }
      parteien.push({ mieter_id: mieterId });
    }
    const vertrag = await vertragAnlegen.mutateAsync({
      einheit_id: Number(w.einheit_id),
      weitere_einheit_ids: weitere.filter((x) => x !== Number(w.einheit_id)),
      parteien,
      startdatum: w.startdatum,
      enddatum: w.enddatum || null,
      kaution: parseBetrag(w.kaution),
      faelligkeitstag: w.faelligkeitstag ? Number(w.faelligkeitstag) : null,
      mietart: w.mietart,
      nebenkosten_art: w.nebenkosten_art,
      abschluss_am: w.abschluss_am || null,
      ...(w.mietart === "index" && w.index_monat && parseBetrag(w.index_wert) != null
        ? { index_basis_monat: `${w.index_monat}-01`, index_basis_wert: parseBetrag(w.index_wert), index_basisjahr: Number(w.index_basisjahr) }
        : {}),
      ...(w.kontoModus === "stichtag"
        ? { konto_ab: monatAlsDatum(w.konto_ab), anfangssaldo: parseBetrag(w.anfangssaldo), anfangssaldo_kommentar: w.anfangssaldo_kommentar.trim() || null }
        : {}),
      erste_kondition: {
        kaltmiete: parseBetrag(w.kaltmiete),
        nk_vorauszahlung: parseBetrag(w.nk_vorauszahlung),
        stellplatzmiete: parseBetrag(w.stellplatzmiete),
      },
    });
    navigate(`/vertraege/${vertrag.id}`);
  });

  if (immobilien.isPending || mieter.isPending) return <Panel><Laden /></Panel>;
  const fehler = immobilien.error ?? mieter.error;
  if (fehler) return <Panel><FehlerAnzeige fehler={fehler} /></Panel>;

  const fehlerSpeichern = mieterAnlegen.error ?? vertragAnlegen.error;

  return (
    <>
      <SeitenKopf
        zurueck={<Link to={vorauswahl ? `/einheiten/${vorauswahl.id}` : "/vertraege"} className="text-[13px] text-muted no-underline hover:text-ink">
          {vorauswahl ? `← ${einheitName(vorauswahl)}` : "← Verträge"}
        </Link>}
        titel="Mietvertrag anlegen"
        unter="Vertrag und erste Mietkondition werden zusammen gespeichert."
      />
      <form onSubmit={(e) => void absenden(e).catch(() => undefined)} noValidate className="flex flex-col gap-6" aria-label="Mietvertrag anlegen" {...formularschutz}>
        <Panel titel="Mietsache">
          <div className="flex flex-wrap items-end gap-3 px-4 pb-4">
            <Feld label="Objekt" fehler={f.immobilie_id?.message}>
              <Auswahl {...register("immobilie_id", { onChange: () => { setValue("einheit_id", ""); setWeitere([]); } })} aria-invalid={!!f.immobilie_id} className="min-w-56">
                <option value="">Bitte wählen</option>
                {immobilien.data?.map((i) => <option key={i.id} value={i.id}>{i.name}</option>)}
              </Auswahl>
            </Feld>
            <Feld label="Einheit" fehler={f.einheit_id?.message}>
              <Auswahl {...register("einheit_id")} disabled={!immobilieId} aria-invalid={!!f.einheit_id} className="min-w-56">
                <option value="">{immobilieId && passendeEinheiten.length === 0 ? "Keine Einheit vorhanden" : "Bitte wählen"}</option>
                {passendeEinheiten.map((e) => <option key={e.id} value={e.id}>{einheitName(e)}</option>)}
              </Auswahl>
            </Feld>
            {immobilieId ? (
              <Link to={`/objekte/${immobilieId}`} className="pb-2 text-[13px] text-accent-text underline">Einheit anlegen</Link>
            ) : null}
          </div>
          {hauptId ? (
            <div className="px-4 pb-4">
              <WeitereEinheitenAuswahl
                einheiten={einheiten}
                immobilien={immobilien.data ?? []}
                hauptId={Number(hauptId)}
                ausgewaehlt={weitere}
                onChange={setWeitere}
              />
            </div>
          ) : null}
        </Panel>

        <Panel titel="Mieter" aktionen={<span className="text-[13px] text-muted">mehrere möglich, z. B. Ehepaar oder WG</span>}>
          <div className="flex flex-col gap-3 px-4 pb-4">
            {parteiListe.length > 0 ? (
              <ol className="m-0 flex list-none flex-col gap-2 p-0" aria-label="Parteien des Vertrags">
                {parteiListe.map((p, i) => (
                  <li key={i} className="flex flex-wrap items-center gap-2 rounded-lg border border-line bg-raised px-3 py-2 text-sm">
                    <span className="font-mono text-muted">{i + 1}.</span>
                    <span className="font-medium">
                      {p.art === "bestehend"
                        ? mieterName(mieter.data?.find((m) => m.id === Number(p.mieter_id)))
                        : `${p.vorname} ${p.nachname}`.trim()}
                    </span>
                    <span className="ml-auto flex gap-1">
                      <Button groesse="klein" variante="leise" aria-label={`Partei ${i + 1} nach oben verschieben`} disabled={i === 0} onClick={() => verschieben(i, -1)}>↑</Button>
                      <Button groesse="klein" variante="leise" aria-label={`Partei ${i + 1} nach unten verschieben`} disabled={i === parteiListe.length - 1} onClick={() => verschieben(i, 1)}>↓</Button>
                      <Button groesse="klein" variante="leise" aria-label={`Partei ${i + 1} entfernen`} onClick={() => setParteiListe((liste) => liste.filter((_, j) => j !== i))}>Entfernen</Button>
                    </span>
                  </li>
                ))}
              </ol>
            ) : null}
            <div className="flex gap-4 text-sm" role="radiogroup" aria-label="Mieter hinzufügen">
              <label className="flex items-center gap-2">
                <input type="radio" value="neu" checked={entwurf.art === "neu"} onChange={() => setEntwurf((e) => ({ ...e, art: "neu" }))} /> Neuer Mieter
              </label>
              <label className="flex items-center gap-2">
                <input type="radio" value="bestehend" checked={entwurf.art === "bestehend"} onChange={() => setEntwurf((e) => ({ ...e, art: "bestehend" }))} disabled={!mieter.data?.length} /> Bestehender Mieter
              </label>
            </div>
            {entwurf.art === "bestehend" ? (
              <Feld label="Mieter">
                <Auswahl value={entwurf.mieter_id} onChange={(e) => setEntwurf((x) => ({ ...x, mieter_id: e.target.value }))} className="max-w-sm">
                  <option value="">Bitte wählen</option>
                  {mieter.data?.map((m) => <option key={m.id} value={m.id}>{mieterName(m)}</option>)}
                </Auswahl>
              </Feld>
            ) : (
              <div className="flex flex-wrap gap-3">
                <Feld label="Vorname"><Eingabe value={entwurf.vorname} onChange={(e) => setEntwurf((x) => ({ ...x, vorname: e.target.value }))} /></Feld>
                <Feld label="Nachname"><Eingabe value={entwurf.nachname} onChange={(e) => setEntwurf((x) => ({ ...x, nachname: e.target.value }))} /></Feld>
                <Feld label="Kontakt" hinweis="optional, z. B. Telefon oder E-Mail"><Eingabe value={entwurf.kontakt} onChange={(e) => setEntwurf((x) => ({ ...x, kontakt: e.target.value }))} className="min-w-64" /></Feld>
              </div>
            )}
            <div className="flex flex-wrap items-center gap-3">
              <Button groesse="klein" variante="sekundaer" onClick={hinzufuegen}>Zur Liste hinzufügen</Button>
              <span className="text-[12.5px] text-muted">Die Reihenfolge der Liste ist die Reihenfolge im Vertrag.</span>
            </div>
            {listeFehler ? <Hinweis art="fehler">{listeFehler}</Hinweis> : null}
          </div>
        </Panel>

        <Panel titel="Laufzeit und Kaution">
          <div className="flex flex-wrap gap-3 px-4 pb-4">
            <Feld label="Beginn" fehler={f.startdatum?.message}><Eingabe type="date" {...register("startdatum")} aria-invalid={!!f.startdatum} /></Feld>
            <Feld label="Ende" fehler={f.enddatum?.message} hinweis="leer = unbefristet"><Eingabe type="date" {...register("enddatum")} aria-invalid={!!f.enddatum} /></Feld>
            <Feld label="Kaution (€)" fehler={f.kaution?.message}><BetragEingabe {...register("kaution")} placeholder="optional" className="w-32" aria-invalid={!!f.kaution} /></Feld>
            <Feld label="Fälligkeit" fehler={f.faelligkeitstag?.message} hinweis="leer = 3. Werktag; sonst Kalendertag">
              <Eingabe {...register("faelligkeitstag")} inputMode="numeric" placeholder="3. Werktag" className="w-32" aria-invalid={!!f.faelligkeitstag} />
            </Feld>
          </div>
        </Panel>

        <Panel titel="Mietkonto" aktionen={<span className="text-[13px] text-muted">Historie lässt sich später nachtragen</span>}>
          <div className="flex flex-col gap-3 px-4 pb-4">
            <fieldset className="m-0 flex flex-col gap-1.5 border-0 p-0">
              <legend className="mb-1 text-[12.5px] text-muted">Ab wann führt Vermetris das Mietkonto?</legend>
              <label className="flex items-center gap-2 text-sm">
                <input type="radio" value="voll" {...register("kontoModus")} /> Volle Historie ab Vertragsbeginn
              </label>
              <label className="flex items-center gap-2 text-sm">
                <input type="radio" value="stichtag" {...register("kontoModus")} /> Ab einem Stichtag mit Anfangssaldo, z. B. bei laufenden Verträgen
              </label>
            </fieldset>
            {kontoModus === "stichtag" ? (
              <div className="flex flex-wrap gap-3">
                <Feld label="Geführt ab (Monat)" fehler={f.konto_ab?.message}>
                  <Eingabe type="month" {...register("konto_ab")} aria-invalid={!!f.konto_ab} />
                </Feld>
                <Feld label="Saldo zum Stichtag (€)" fehler={f.anfangssaldo?.message} hinweis="positiv = Rückstand, negativ = Guthaben">
                  <BetragEingabe {...register("anfangssaldo")} placeholder="0,00" className="w-36" aria-invalid={!!f.anfangssaldo} />
                </Feld>
                <Feld label="Kommentar zum Saldo" fehler={f.anfangssaldo_kommentar?.message} hinweis="optional, z. B. laut Altakte">
                  <Eingabe {...register("anfangssaldo_kommentar")} />
                </Feld>
              </div>
            ) : null}
          </div>
        </Panel>

        <Panel titel="Mietart und Nebenkosten">
          <div className="flex flex-col gap-3 px-4 pb-4">
            <div className="flex flex-wrap gap-3">
              <Feld label="Mietart" hinweis="laut Mietvertrag">
                <Auswahl {...register("mietart")} className="min-w-64">{MIETARTEN.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</Auswahl>
              </Feld>
              <Feld label="Nebenkosten">
                <Auswahl {...register("nebenkosten_art")} className="min-w-64">{NK_ARTEN.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</Auswahl>
              </Feld>
            </div>
            {mietart === "index" ? (
              <fieldset className="m-0 flex flex-wrap gap-3 border-0 p-0">
                <legend className="mb-1 text-[12.5px] text-muted">Ausgangsindex laut Vertrag (Verbraucherpreisindex für Deutschland), kann auch später ergänzt werden</legend>
                <Feld label="Vertrag geschlossen am" fehler={f.abschluss_am?.message} hinweis="für den damals veröffentlichten Indexstand">
                  <Eingabe type="date" {...register("abschluss_am")} aria-invalid={!!f.abschluss_am} />
                </Feld>
                <Feld label="Monat" fehler={f.index_monat?.message}><Eingabe type="month" {...register("index_monat")} aria-invalid={!!f.index_monat} /></Feld>
                <Feld label="Wert (Punkte)" fehler={f.index_wert?.message}><Eingabe {...register("index_wert")} inputMode="decimal" placeholder="z. B. 117,8" className="w-28" aria-invalid={!!f.index_wert} /></Feld>
                <Feld label="Basisjahr" fehler={f.index_basisjahr?.message} hinweis="derzeit 2020 = 100"><Eingabe {...register("index_basisjahr")} inputMode="numeric" className="w-24" aria-invalid={!!f.index_basisjahr} /></Feld>
              </fieldset>
            ) : null}
            {mietart === "index" && veroeffentlicht ? (
              <p className="m-0 text-[12.5px] text-muted">
                Zum Vertragsschluss war voraussichtlich der Wert für {veroeffentlicht.moeglich === veroeffentlicht.sicher ? veroeffentlicht.sicher : `${veroeffentlicht.sicher} oder bereits ${veroeffentlicht.moeglich}`} der
                neueste veröffentlichte (Faustregel: endgültige Werte erscheinen etwa Mitte des Folgemonats). Maßgeblich ist der Monat laut Vertrag.
              </p>
            ) : null}
            {mietart === "index" && watch("index_monat") ? (
              tabelle ? (
                <span className="flex flex-wrap items-center gap-2 text-[12.5px] text-muted">
                  Laut Indextabelle: {indexText(tabelle.wert)} (Basis {tabelle.basisjahr} = 100).
                  {indexWertEingabe !== tabelle.wert ? (
                    <Button groesse="klein" onClick={() => setValue("index_wert", indexText(tabelle.wert), { shouldValidate: true })}>Wert übernehmen</Button>
                  ) : <span>Stimmt mit der Eingabe überein.</span>}
                  {indexWertEingabe != null && indexWertEingabe !== tabelle.wert ? <span className="text-note">Weicht von der Eingabe ab – bitte mit dem Vertrag vergleichen.</span> : null}
                </span>
              ) : (
                <span className="text-[12.5px] text-muted">Für diesen Monat und dieses Basisjahr ist noch kein Indexwert erfasst (Einstellungen → Verbraucherpreisindex).</span>
              )
            ) : null}
            {mietart === "staffel" ? <p className="m-0 text-[12.5px] text-muted">Die Staffeln (Datum und neue Kaltmiete) werden nach dem Anlegen im Vertrag unter „Staffeln erfassen“ eingetragen.</p> : null}
            {nkArt !== "vorauszahlung" ? (
              <p className="m-0 text-[12.5px] text-muted">Bei Pauschale oder Inklusivmiete den enthaltenen Betrag als „NK-Vorauszahlung“ eintragen oder in der Kaltmiete lassen. Heizung und Warmwasser sind nach der Heizkostenverordnung in der Regel verbrauchsabhängig abzurechnen.</p>
            ) : null}
          </div>
        </Panel>

        <Panel titel="Erste Mietkondition" aktionen={<span className="text-[13px] text-muted">gilt ab Vertragsbeginn</span>}>
          <div className="flex flex-wrap items-end gap-3 px-4 pb-4">
            <Feld label="Kaltmiete (€)" fehler={f.kaltmiete?.message}><BetragEingabe {...register("kaltmiete")} placeholder="0,00" className="w-32" aria-invalid={!!f.kaltmiete} /></Feld>
            <Feld label="NK-Vorauszahlung (€)" fehler={f.nk_vorauszahlung?.message}><BetragEingabe {...register("nk_vorauszahlung")} placeholder="0,00" className="w-32" aria-invalid={!!f.nk_vorauszahlung} /></Feld>
            <Feld label="Stellplatzmiete (€)" fehler={f.stellplatzmiete?.message}><BetragEingabe {...register("stellplatzmiete")} placeholder="0,00" className="w-32" aria-invalid={!!f.stellplatzmiete} /></Feld>
            <span className="pb-2 text-sm text-muted">Monatlich: <span className="font-mono text-ink">{formatEUR(summe)}</span></span>
          </div>
        </Panel>

        {fehlerSpeichern ? <Hinweis art="fehler" titel="Speichern nicht möglich">{fehlerSpeichern.message}</Hinweis> : null}
        <div className="flex justify-end gap-2">
          <Button variante="leise" onClick={() => navigate("/vertraege")}>Abbrechen</Button>
          <Button type="submit" variante="primaer" disabled={formState.isSubmitting}>
            {formState.isSubmitting ? "Wird gespeichert …" : "Mietvertrag anlegen"}
          </Button>
        </div>
      </form>
    </>
  );
}
