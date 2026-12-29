import { useState } from "react";
import type { FormEvent } from "react";
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api, ApiFehler, auspacken } from "../api/client";
import type { Schemas } from "../api/client";
import { dateiUrl } from "../api/dokumente";
import { auszahlungenNeu } from "../api/finanzierung";
import { aenderungenSchluessel, darlehenVorschlagen, darlehensAenderungVorschlagen, objektVorschlagen, useOriginalbelege, useVorschlagsoptionen } from "../api/objektaenderungen";
import type { Vorschlagsoptionen } from "../api/objektaenderungen";
import { BUNDESLAENDER } from "../api/stammdaten";
import { useZugriff } from "../auth/kontext";
import { Auszahlungsfelder } from "../components/DarlehenAuszahlungen";
import { KonditionenFelder } from "../components/DarlehenKonditionen";
import { OriginalbelegFreigabeFelder } from "../components/OriginalbelegFreigabe";
import { BelegVorbereiten } from "../components/Vorschlagsbelege";
import { Vorschlagsperioden } from "../components/Vorschlagsperioden";
import { auszahlungsentwurf, auszahlungsvorschlag, auszahlungswerte, originalbelegFreigabe } from "../lib/auszahlungen";
import { periodenDaten, periodenEntwurf } from "../lib/vorschlagsperioden";
import { useFormularschutz } from "../lib/verlustschutz";
import { Auswahl, BetragEingabe, Button, Eingabe, FehlerAnzeige, Feld, Hinweis, Laden, Panel, SeitenKopf, formatDatum } from "../design";
import { body, startWerte } from "../lib/darlehen";
import { heute, parseBetrag, parseProzent } from "../lib/zahlen";
import NichtGefunden from "./NichtGefunden";

const link = "text-accent-text underline focus-visible:ring-2 focus-visible:ring-accent";
const vorgaenge = [
  ["stammdaten", "Objektstammdaten ändern"],
  ["neuanlage", "Gemeinsames Darlehen anlegen"],
  ["konditionen", "Darlehenskonditionen ändern"],
  ["auszahlungen", "Auszahlungen des Darlehens ändern"],
  ["erstzuordnung", "Einheiten und Auszahlungen eines Altdarlehens eintragen"],
  ["erwerb", "Erwerbsbezug ändern"],
  ["abloesung", "Gemeinsames Darlehen ablösen"],
] as const;
type Vorgang = (typeof vorgaenge)[number][0];
type Objekt = Schemas["Immobilie"];
type Darlehen = Schemas["Vorschlagsdarlehen"] | Schemas["Vorschlagsaltdarlehen"];
type Konditionen = Schemas["DarlehensKonditionenUpdate"];

function finanzierbareEinheiten(darlehen: Darlehen | undefined) {
  return darlehen && "finanzierbare_einheiten" in darlehen ? darlehen.finanzierbare_einheiten : [];
}

function einzigeEinheit(darlehen: Darlehen | undefined) {
  const einheiten = finanzierbareEinheiten(darlehen);
  return einheiten.length === 1 ? [einheiten[0].id] : [];
}

function anfrageId() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

function StammdatenFelder({ objekt }: { objekt: Objekt }) {
  return <div className="grid gap-3 sm:grid-cols-2">
    <Feld label="Objektname"><Eingabe name="name" required defaultValue={objekt.name} /></Feld>
    <Feld label="Adresse"><Eingabe name="adresse" required defaultValue={objekt.adresse} /></Feld>
    <Feld label="Bundesland"><Auswahl name="bundesland" defaultValue={objekt.bundesland ?? ""}>
      <option value="">Keins</option>
      {BUNDESLAENDER.map(([wert, name]) => <option key={wert} value={wert}>{name}</option>)}
    </Auswahl></Feld>
    <Feld label="Flurstück"><Eingabe name="flurstueck" defaultValue={objekt.flurstueck ?? ""} /></Feld>
  </div>;
}

function Konditionsaenderung({ darlehen, perioden, periodenSetzen, periodenBearbeiten, periodenBearbeitenSetzen }: {
  darlehen: Darlehen;
  perioden: ReturnType<typeof periodenEntwurf>;
  periodenSetzen: (wert: ReturnType<typeof periodenEntwurf>) => void;
  periodenBearbeiten: boolean;
  periodenBearbeitenSetzen: (wert: boolean) => void;
}) {
  const alsText = (wert: number | null) => wert == null ? "" : String(wert).replace(".", ",");
  return <>
    <div className="grid gap-3 sm:grid-cols-2">
      <Feld label="Basiszinssatz (% p. a.)"><BetragEingabe name="zinssatz" defaultValue={alsText(darlehen.zinssatz)} /></Feld>
      <Feld label="Basisrate (€)"><BetragEingabe name="rate" defaultValue={alsText(darlehen.rate)} /></Feld>
      <Feld label="Laufzeitende"><Eingabe type="date" name="laufzeitende" defaultValue={darlehen.laufzeitende ?? ""} /></Feld>
      <Feld label="Zinsbindung bis"><Eingabe type="date" name="end_zinsbindung" defaultValue={darlehen.end_zinsbindung ?? ""} /></Feld>
    </div>
    {darlehen.zinsperioden === null ? <Hinweis art="warnung">Die Zinsperioden dieses Darlehens können hier nicht bearbeitet werden.</Hinweis> :
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={periodenBearbeiten} onChange={(e) => periodenBearbeitenSetzen(e.target.checked)} />
        Laufende und künftige Zinsperioden bearbeiten
      </label>}
    {periodenBearbeiten && <Vorschlagsperioden zeilen={perioden} setzen={periodenSetzen} />}
  </>;
}

function Entwurf({ objekt, optionen, darlehenId, finanzierung, vorbelegung, aktualisieren }: {
  objekt: Objekt; optionen: Vorschlagsoptionen; darlehenId: number; finanzierung: boolean;
  vorbelegung: string | null; aktualisieren: () => Promise<unknown>;
}) {
  const { istAdmin } = useZugriff();
  const navigate = useNavigate();
  const formularschutz = useFormularschutz();
  const qc = useQueryClient();
  const altdarlehen = optionen.altdarlehen.find((d) => d.id === darlehenId);
  const erstzuordnungVorbelegt = vorbelegung === "erstzuordnung" && !!altdarlehen;
  const erstesDarlehen = erstzuordnungVorbelegt ? altdarlehen
    : optionen.darlehen.find((d) => d.id === darlehenId) ?? optionen.darlehen[0];
  const [objektBeimOeffnen] = useState(objekt);
  const [darlehen, setDarlehen] = useState<Darlehen | undefined>(erstesDarlehen);
  const [einheitenAuswahl, setEinheitenAuswahl] = useState(() => einzigeEinheit(erstesDarlehen));
  const [finanzierungBelegt, setFinanzierungBelegt] = useState(false);
  const [vorgang, setVorgang] = useState<Vorgang>(!finanzierung ? "stammdaten"
    : erstzuordnungVorbelegt ? "erstzuordnung"
      : erstesDarlehen ? (vorbelegung === "auszahlungen" && optionen.vollstaendiges_eigentum ? "auszahlungen" : "konditionen")
      : optionen.vollstaendiges_eigentum ? "neuanlage" : "stammdaten");
  const darlehenskandidaten = vorgang === "erstzuordnung" ? optionen.altdarlehen : optionen.darlehen;
  const aktuellesDarlehen = darlehenskandidaten.find((d) => d.id === darlehen?.id);
  const finanzierbare = finanzierbareEinheiten(darlehen);
  const [belegId, setBelegId] = useState(0);
  const [belegVorbereiten, setBelegVorbereiten] = useState(false);
  const [originalbeleg, setOriginalbeleg] = useState(false);
  const [person, setPerson] = useState(optionen.personen.length === 1 ? optionen.personen[0].id : 0);
  const [werte, setWerte] = useState(() => startWerte(undefined, objekt.id));
  const [anfrage] = useState(anfrageId);
  const [perioden, setPerioden] = useState(() => periodenEntwurf(erstesDarlehen?.zinsperioden ?? []));
  const [auszahlungen, setAuszahlungen] = useState(() => auszahlungsentwurf(erstesDarlehen?.auszahlungen ?? []));
  const [periodenBearbeiten, setPeriodenBearbeiten] = useState(false);
  const [formularfehler, setFormularfehler] = useState("");
  const originalMoeglich = istAdmin && !!aktuellesDarlehen && (vorgang === "auszahlungen" || vorgang === "erstzuordnung");
  const originalAktiv = originalMoeglich && originalbeleg;
  const originaloptionen = useOriginalbelege(aktuellesDarlehen?.id ?? 0, vorgang === "erstzuordnung", originalAktiv);
  const belege = originalAktiv ? originaloptionen.data?.belege ?? [] : optionen.belege;
  const personen = originaloptionen.data?.personen ?? [];
  const beleg = belege.find((b) => b.id === belegId);
  const brauchtDarlehen = vorgang !== "stammdaten" && vorgang !== "neuanlage";
  const erwerbe = optionen.erwerb_ids.map((id) => ({ id, name: `Erwerb #${id}` }));

  function moeglich(art: Vorgang) {
    if (art === "stammdaten") return true;
    if (art === "konditionen") return optionen.darlehen.length > 0;
    if (art === "erstzuordnung") return istAdmin && optionen.altdarlehen.length > 0;
    if (!optionen.vollstaendiges_eigentum) return false;
    if (art === "neuanlage") return true;
    return optionen.darlehen.length > 0 && (art !== "erwerb" || erwerbe.length > 0);
  }

  const speichern = useMutation({
    mutationFn: async (form: FormData) => {
      if (!beleg || !moeglich(vorgang)) throw new Error("Bitte prüfe den Vorgang und wähle einen freigegebenen Beleg aus.");
      if (!istAdmin && !optionen.personen.some((p) => p.id === person)) throw new Error("Bitte wähle die Person aus, für die du den Vorschlag erfasst.");
      const grundlage = { beleg_id: beleg.id, eigentuemer_id: istAdmin ? undefined : person };
      const text = (feld: string) => String(form.get(feld) ?? "").trim();
      if (vorgang === "stammdaten") {
        const daten: Schemas["ImmobilieUpdate"] = {};
        for (const feld of ["name", "adresse", "bundesland", "flurstueck"] as const) {
          const wert = text(feld) || null;
          if (wert !== (objektBeimOeffnen[feld] ?? null)) daten[feld] = wert;
        }
        return objektVorschlagen(objekt.id, { ...grundlage, daten });
      }
      if (vorgang === "neuanlage") {
        const daten = body(werte);
        if (!daten.kreditgeber || daten.ursprungsbetrag <= 0) throw new Error("Bitte gib einen Kreditgeber und einen positiven Darlehensbetrag an.");
        for (const feld of ["zinssatz", "anfaengliche_tilgung"] as const) {
          const wert = parseProzent(werte[feld]);
          if (werte[feld].trim() && wert == null) throw new Error("Bitte gib für Zinssatz und anfängliche Tilgung gültige Prozentsätze ein.");
          daten[feld] = wert;
        }
        return darlehenVorschlagen({ ...grundlage, anfrage_id: anfrage, daten: { ...daten, einheit_ids: optionen.einheit_ids } });
      }
      if (!darlehen || !aktuellesDarlehen) throw new Error("Bitte wähle ein Darlehen aus.");
      if (vorgang === "auszahlungen" || vorgang === "erstzuordnung") {
        if (JSON.stringify(aktuellesDarlehen.auszahlungen) !== JSON.stringify(darlehen.auszahlungen)) {
          throw new Error("Die Auszahlungen haben sich geändert. Wähle das Darlehen erneut und prüfe den aktuellen Stand.");
        }
        const daten = auszahlungsvorschlag(auszahlungen, istAdmin);
        if (vorgang === "erstzuordnung") {
          if (!einheitenAuswahl.length || !finanzierungBelegt) throw new Error("Wähle die finanzierten Einheiten und prüfe den Beleg.");
          if (finanzierbareEinheiten(aktuellesDarlehen).map((e) => e.id).join() !== finanzierbare.map((e) => e.id).join()) {
            throw new Error("Die Einheiten des Altdarlehens haben sich geändert. Wähle das Darlehen erneut.");
          }
        }
        return darlehensAenderungVorschlagen(darlehen.id, {
          ...grundlage, daten: vorgang === "erstzuordnung" ? { ...daten, einheit_ids: einheitenAuswahl } : daten,
          originalbeleg: originalAktiv ? originalbelegFreigabe(form, personen) : undefined,
        });
      }
      if (vorgang === "erwerb") {
        return darlehensAenderungVorschlagen(darlehen.id, { ...grundlage, daten: { erwerb_id: Number(text("erwerb_id")) } });
      }
      if (vorgang === "abloesung") {
        return darlehensAenderungVorschlagen(darlehen.id, { ...grundlage, daten: { abgeloest_am: text("abgeloest_am") } });
      }
      const daten: Konditionen = {};
      for (const feld of ["zinssatz", "rate"] as const) {
        const wert = feld === "zinssatz" ? parseProzent(text(feld)) : parseBetrag(text(feld), { aufCentRunden: false });
        if (text(feld) && wert == null) throw new Error("Bitte gib für Basiszinssatz und Basisrate gültige Zahlen ein.");
        if (wert !== darlehen[feld]) daten[feld] = wert;
      }
      for (const feld of ["laufzeitende", "end_zinsbindung"] as const) {
        const wert = text(feld) || null;
        if (wert !== darlehen[feld]) daten[feld] = wert;
      }
      if (periodenBearbeiten && darlehen.zinsperioden !== null) {
        if (JSON.stringify(aktuellesDarlehen.zinsperioden) !== JSON.stringify(darlehen.zinsperioden)) {
          throw new Error("Die Zinsperioden haben sich geändert. Wähle das Darlehen erneut und prüfe den aktuellen Stand.");
        }
        daten.zinsperioden = periodenDaten(perioden);
      }
      return darlehensAenderungVorschlagen(darlehen.id, { ...grundlage, daten });
    },
    onSuccess: (aenderung) => {
      if ("auszahlungen" in aenderung.vorschlag) {
        auszahlungenNeu(qc);
      } else {
        void qc.invalidateQueries({ queryKey: aenderungenSchluessel });
      }
      if (aenderung.status === "wirksam" && !("auszahlungen" in aenderung.vorschlag)) {
        for (const key of ["immobilien", "eigener-bestand", "darlehen", "eigene-finanzierung"]) {
          void qc.invalidateQueries({ queryKey: [key] });
        }
      }
      navigate(`/aenderungen/${aenderung.id}`);
    },
  });

  function senden(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (speichern.isPending) return;
    if (vorgang === "stammdaten") {
      const form = new FormData(e.currentTarget);
      if (!String(form.get("name")).trim() || !String(form.get("adresse")).trim()) {
        setFormularfehler("Bitte gib einen Objektnamen und eine Adresse ein.");
        return;
      }
    }
    setFormularfehler("");
    speichern.mutate(new FormData(e.currentTarget));
  }

  function darlehenWaehlen(neu: Darlehen | undefined) {
    setDarlehen(neu);
    if (originalbeleg) setBelegId(0);
    setPerioden(periodenEntwurf(neu?.zinsperioden ?? []));
    setAuszahlungen(auszahlungsentwurf(neu?.auszahlungen ?? []));
    setPeriodenBearbeiten(false);
    setEinheitenAuswahl(einzigeEinheit(neu));
    setFinanzierungBelegt(false);
  }

  return <>
    {istAdmin && !originalAktiv && <Button className="self-start" aria-expanded={belegVorbereiten} onClick={() => setBelegVorbereiten(!belegVorbereiten)}>Beleg vorbereiten</Button>}
    {belegVorbereiten && !originalAktiv && <BelegVorbereiten objektId={objekt.id} belege={optionen.belege} aktualisieren={aktualisieren} auswaehlen={setBelegId} />}
    <Panel titel="Vorschlag">
      <form aria-label="Neuer Vorschlag" className="grid gap-4 p-4" onSubmit={senden} {...formularschutz}>
        <fieldset disabled={speichern.isPending} className="grid min-w-0 gap-4 border-0 p-0">
          <Feld label="Vorgang"><Auswahl value={vorgang} onChange={(e) => {
            const neu = e.target.value as Vorgang;
            speichern.reset();
            if ((vorgang === "erstzuordnung") !== (neu === "erstzuordnung")) darlehenWaehlen(undefined);
            if (originalbeleg) setBelegId(0);
            setOriginalbeleg(false);
            setVorgang(neu);
          }}>
            {vorgaenge.filter(([art]) => moeglich(art)).map(([art, text]) => <option key={art} value={art}>{text}</option>)}
          </Auswahl></Feld>
          {!istAdmin && <Feld label="Vorschlag im Namen von"><Auswahl required value={person || ""} onChange={(e) => setPerson(Number(e.target.value))}>
            <option value="">Person wählen</option>
            {optionen.personen.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Auswahl></Feld>}
          {originalMoeglich && <label className="flex items-start gap-2 text-sm">
            <input type="checkbox" checked={originalAktiv} onChange={(e) => {
              setOriginalbeleg(e.target.checked);
              setBelegId(0);
              speichern.reset();
            }} className="mt-1 accent-accent" />
            <span>Originalbeleg nur für diesen Vorschlag freigeben</span>
          </label>}
          <Feld label={originalAktiv ? "Originalbeleg" : "Freigegebener Objektbeleg"}>
            <Auswahl required value={beleg?.id ?? ""} onChange={(e) => setBelegId(Number(e.target.value))}>
              <option value="">Beleg wählen</option>
              {belege.map((b) => <option key={b.id} value={b.id}>{b.dateiname} · {formatDatum(b.dokument_datum)}</option>)}
            </Auswahl>
          </Feld>
          {beleg ? <a className={link} href={dateiUrl(beleg.id)} target="_blank" rel="noreferrer">Ausgewählten Beleg ansehen</a>
            : !originalAktiv && !belege.length && <Hinweis>Für dieses Objekt ist kein Beleg für Vorschläge freigegeben.</Hinweis>}
          {originalAktiv && (originaloptionen.isPending ? <Laden /> : originaloptionen.isError ? (
            <FehlerAnzeige fehler={originaloptionen.error} erneut={() => void originaloptionen.refetch()} />
          ) : <>
            {!belege.length && <Hinweis>Hinterlege einen datierten Originalbeleg beim Darlehen oder beim Objekt.</Hinweis>}
            {!personen.length && <Hinweis>Für jede betroffene Einheit muss aktuelles Eigentum erfasst sein.</Hinweis>}
            {beleg && personen.length > 0 && <OriginalbelegFreigabeFelder key={`${beleg.id}-${personen.map((p) => p.id).join()}`} personen={personen} />}
          </>)}
          {brauchtDarlehen && <Feld label="Gemeinsames Darlehen"><Auswahl required value={aktuellesDarlehen?.id ?? ""} onChange={(e) =>
            darlehenWaehlen(darlehenskandidaten.find((d) => d.id === Number(e.target.value)))}>
            <option value="">Darlehen wählen</option>
            {darlehenskandidaten.map((d) => <option key={d.id} value={d.id}>Darlehen #{d.id}</option>)}
          </Auswahl></Feld>}
          {vorgang === "stammdaten" && <StammdatenFelder objekt={objektBeimOeffnen} />}
          {vorgang === "neuanlage" && <>
            <p className="m-0 text-sm text-muted">Das Darlehen wird allen {optionen.einheit_ids.length} Einheiten des Objekts zugeordnet.</p>
            <KonditionenFelder w={werte} setW={setWerte} objektWaehlbar={false} ohneEinheitswahl
              stammdaten={{ kreditgeber: [], objekte: [], erwerbe, einheiten: [] }} />
          </>}
          {vorgang === "konditionen" && darlehen && <Konditionsaenderung key={darlehen.id} darlehen={darlehen}
            perioden={perioden} periodenSetzen={setPerioden} periodenBearbeiten={periodenBearbeiten} periodenBearbeitenSetzen={setPeriodenBearbeiten} />}
          {(vorgang === "auszahlungen" || vorgang === "erstzuordnung") && darlehen && <section aria-label="Auszahlungen im Vorschlag" className="grid gap-3">
            {vorgang === "erstzuordnung" && <>
              <fieldset className="grid min-w-0 gap-2 rounded-md border border-line-soft p-3">
                <legend className="px-1 text-sm">Finanzierte Einheiten</legend>
                {finanzierbare.map((einheit) => <label key={einheit.id} className="flex items-center gap-2 text-sm">
                  <input type="checkbox" checked={einheitenAuswahl.includes(einheit.id)} onChange={(e) => {
                    setEinheitenAuswahl(e.target.checked
                      ? [...einheitenAuswahl, einheit.id] : einheitenAuswahl.filter((id) => id !== einheit.id));
                    setFinanzierungBelegt(false);
                  }} />
                  {einheit.bezeichnung}
                </label>)}
              </fieldset>
              <label className="flex items-start gap-2 text-sm">
                <input type="checkbox" required className="mt-1" checked={finanzierungBelegt}
                  onChange={(e) => setFinanzierungBelegt(e.target.checked)} />
                <span>Der Beleg bestätigt die Finanzierung der ausgewählten Einheiten.
                  Erwerbsbezug und bisherige Ist-Raten bleiben erhalten.</span>
              </label>
            </>}
            <p className="m-0 text-sm text-muted">Die bisher bestätigten Auszahlungen gelten bis zur letzten Bestätigung.</p>
            {auszahlungen.map((zeile, index) => <fieldset key={zeile.schluessel} className="grid min-w-0 gap-2 rounded-md border border-line-soft p-3">
              <legend className="px-1 text-sm">Auszahlung {index + 1}</legend>
              <Auszahlungsfelder werte={zeile} mitNotiz={istAdmin} setzen={(werte) =>
                setAuszahlungen((bisher) => bisher.map((z) => z.schluessel === zeile.schluessel ? { ...z, ...werte } : z))} />
              <Button groesse="klein" variante="leise" className="justify-self-start"
                onClick={() => setAuszahlungen((bisher) => bisher.filter((z) => z.schluessel !== zeile.schluessel))}>
                Auszahlung entfernen
              </Button>
            </fieldset>)}
            {!auszahlungen.length && <Hinweis>Wenn danach keine Auszahlungen gespeichert sind, rechnet der Plan wieder mit einer einmaligen Vollauszahlung zum Laufzeitbeginn.</Hinweis>}
            <Button className="justify-self-start" onClick={() => setAuszahlungen((bisher) => [
              ...bisher, { ...auszahlungswerte(), schluessel: (bisher.at(-1)?.schluessel ?? -1) + 1 },
            ])}>Auszahlung hinzufügen</Button>
          </section>}
          {vorgang === "erwerb" && darlehen && <Feld label="Zielerwerb"><Auswahl name="erwerb_id" required defaultValue="">
            <option value="">Erwerb wählen</option>
            {erwerbe.map(({ id, name }) => <option key={id} value={id}>{name}</option>)}
          </Auswahl></Feld>}
          {vorgang === "abloesung" && darlehen && <Feld label="Ablösedatum"><Eingabe name="abgeloest_am" type="date" max={heute()} required /></Feld>}
          {(formularfehler || speichern.isError) && <Hinweis art="fehler">{formularfehler || speichern.error?.message}</Hinweis>}
          {speichern.error instanceof ApiFehler && [403, 404, 409].includes(speichern.error.status) &&
            <Button className="justify-self-start" onClick={() => {
              void aktualisieren();
              if (originalAktiv) void originaloptionen.refetch();
            }}>Auswahl aktualisieren</Button>}
          <Button type="submit" variante="primaer" className="justify-self-start" disabled={!beleg || !moeglich(vorgang)
            || (originalAktiv && !personen.length)
            || (brauchtDarlehen && !aktuellesDarlehen) || (vorgang === "erstzuordnung" && (!einheitenAuswahl.length || !finanzierungBelegt))}>
            {speichern.isPending ? "Wird erfasst …" : "Vorschlag erfassen"}
          </Button>
        </fieldset>
      </form>
    </Panel>
  </>;
}

export default function NeuerVorschlag() {
  const [params, setParams] = useSearchParams();
  const id = Number(params.get("objekt"));
  const hatObjekt = Number.isSafeInteger(id) && id > 0;
  const finanzierung = params.get("art") === "finanzierung";
  const vorbelegung = params.get("vorgang");
  const liste = useInfiniteQuery({
    queryKey: ["objektauswahl-vorschlag"],
    initialPageParam: 0,
    queryFn: ({ pageParam, signal }) => auspacken(api.GET("/immobilien/", { params: { query: { skip: pageParam, limit: 100 } }, signal })),
    getNextPageParam: (aktuell, seiten) => aktuell.length === 100 ? seiten.length * 100 : undefined,
  });
  const objekt = useQuery({
    queryKey: ["immobilien", "vorschlagsobjekt", id],
    queryFn: ({ signal }) => auspacken(api.GET("/immobilien/{immobilie_id}", { params: { path: { immobilie_id: id } }, signal })),
    enabled: hatObjekt,
  });
  const optionen = useVorschlagsoptionen(id);
  if ([objekt.error, optionen.error].some((error) => error instanceof ApiFehler && error.status === 404)) return <NichtGefunden />;
  const objekte = liste.data?.pages.flat() ?? [];
  if (objekt.data && !objekte.some((o) => o.id === id)) objekte.push(objekt.data);

  return <>
    <SeitenKopf titel="Neuer Vorschlag" zurueck={<Link className={link} to={hatObjekt && !finanzierung ? `/objekte/${id}` : finanzierung ? "/finanzierung" : "/objekte"}>
      {finanzierung ? "Zur Finanzierung" : "Zurück zum Bestand"}
    </Link>} />
    <div className="flex flex-wrap items-end gap-2">
      <Feld label="Objekt"><Auswahl value={hatObjekt ? id : ""} onChange={(e) => {
        const neu = new URLSearchParams();
        if (e.target.value) neu.set("objekt", e.target.value);
        if (finanzierung) neu.set("art", "finanzierung");
        setParams(neu);
      }}>
        <option value="">{liste.isPending ? "Objekte werden geladen …" : "Objekt wählen"}</option>
        {objekte.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
      </Auswahl></Feld>
      {liste.hasNextPage && <Button disabled={liste.isFetchingNextPage} onClick={() => void liste.fetchNextPage()}>Weitere Objekte laden</Button>}
    </div>
    {liste.isError && <FehlerAnzeige fehler={liste.error} erneut={() => void liste.refetch()} />}
    {hatObjekt && (objekt.isError ? <FehlerAnzeige fehler={objekt.error} erneut={() => void objekt.refetch()} />
      : optionen.isError ? <FehlerAnzeige fehler={optionen.error} erneut={() => void optionen.refetch()} />
      : objekt.isPending || optionen.isPending ? <Laden />
      : !optionen.data.berechtigt ? <Hinweis>Für einen Vorschlag muss eine dir zugeordnete Person aktuell an allen Einheiten beteiligt sein.</Hinweis>
      : <Entwurf key={id} objekt={objekt.data} optionen={optionen.data} finanzierung={finanzierung}
        vorbelegung={vorbelegung} darlehenId={Number(params.get("darlehen"))}
        aktualisieren={() => optionen.refetch()} />)}
  </>;
}
