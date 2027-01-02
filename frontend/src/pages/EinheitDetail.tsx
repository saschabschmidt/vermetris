import { BankunterlagenLink } from "../components/BankunterlagenLink";
import Ueberschuss from "../components/charts/Ueberschuss";
import FinanzierungImVerlauf from "../components/charts/FinanzierungImVerlauf";
import MieteInflation from "../components/charts/MieteInflation";
import { ZurueckLink } from "../components/ZurueckLink";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { api, ApiFehler, auspacken } from "../api/client";
import { useEinheitenKpis } from "../api/portfolio";
import { aktiverVertragFuer, einheitName, erwerbName, parteienTextVertrag, useEinheit, useEinheitAendern, useErwerbe, useMieter, useVertraege } from "../api/stammdaten";
import type { Einheit, Erwerb } from "../api/stammdaten";
import { useZugriff } from "../auth/kontext";
import { BewertungBereich } from "../components/Bewertungen";
import { BewirtschaftungEinheit } from "../components/Bewirtschaftung";
import { BilderBereich } from "../components/Bilder";
import { DokumenteBereich } from "../components/Dokumente";
import { EigentumBereich } from "../components/Eigentum";
import { EinheitBearbeiten } from "../components/EinheitBearbeiten";
import { EinheitZaehlerBereich } from "../components/EinheitZaehler";
import { GrundrissBereich } from "../components/Grundriss";
import { OffeneEingabenBereich } from "../components/OffeneEingaben";
import { MietwertEinheitBereich } from "../components/Mietwert";
import { RenditeEinheit } from "../components/Rendite";
import { RuecklagenBereich } from "../components/Ruecklagen";
import { WegAbrechnungenBereich } from "../components/WegAbrechnungen";
import { AnmietungBereich, AnmietungDialog } from "../components/Anmietung";
import { useAnmietungen } from "../api/anmietungen";
import { LtvWert } from "../components/LtvWert";
import { EINHEIT_REITER } from "../components/seitenReiter";
import { Betrag, Block, BlockAnordnenKnopf, BlockListe, BlockSeite, Button, Datum, Dialog, FehlerAnzeige, Hinweis, Laden, Leer, Panel, SeitenKopf } from "../design";
import { meaText } from "../lib/mea";
import { zimmerText } from "../lib/einheit";
import { heute } from "../lib/zahlen";

const link = "text-ink underline decoration-line underline-offset-2 hover:decoration-ink";

export default function EinheitDetail() {
  const id = Number(useParams().id);
  const { istAdmin } = useZugriff();
  const einheit = useEinheit(id);
  const [bearbeiten, setBearbeiten] = useState(false);
  const [anmieten, setAnmieten] = useState(false);
  const anmietungen = useAnmietungen({ einheit_id: id });
  const erwerbe = useErwerbe();
  const vertraege = useVertraege();
  const mieter = useMieter();
  const finanz = useEinheitenKpis();
  const aendern = useEinheitAendern();
  const objektId = einheit.data?.immobilie_id;
  const objekt = useQuery({
    queryKey: ["objekt-der-einheit", objektId],
    queryFn: () => auspacken(api.GET("/immobilien/{immobilie_id}", { params: { path: { immobilie_id: objektId! } }, cache: "no-store" })),
    enabled: objektId !== undefined,
    staleTime: 0,
    gcTime: 0,
  });

  if (!Number.isSafeInteger(id) || id <= 0 || (einheit.error instanceof ApiFehler && einheit.error.status === 404)) {
    return <Panel><Leer titel="Einheit nicht gefunden" aktion={<Link to="/einheiten" className={link}>Zu den Einheiten</Link>} /></Panel>;
  }
  if (einheit.isPending) return <Panel><Laden /></Panel>;
  if (einheit.isError) return <Panel><FehlerAnzeige fehler={einheit.error} erneut={() => einheit.refetch()} /></Panel>;

  const e = einheit.data;
  return (
    <BlockSeite seite="einheit">
      <SeitenKopf titel={einheitName(e)}
        unter={e.adresse || objekt.data?.adresse}
        zurueck={<ZurueckLink zu="/einheiten" titel="Einheiten" />}
        aktionen={<>
          <Link to={`/objekte/${e.immobilie_id}`} className={link}>{objekt.data?.name ?? "Zum Objekt"}</Link>
          {istAdmin ? <BankunterlagenLink einheiten={[e]} /> : null}
          <BlockAnordnenKnopf />
        </>} />
      <BlockListe reiter={EINHEIT_REITER}>
        {istAdmin ? (
          <>
            <Block id="offen" titel="Offene Eingaben"><OffeneEingabenBereich einheitId={e.id} bearbeiten={() => setBearbeiten(true)} /></Block>
            <Block id="stammdaten" titel="Stammdaten"><Stammdaten einheit={e} erwerb={erwerbe.data?.find((x) => x.id === e.erwerb_id)} bearbeiten={() => setBearbeiten(true)}
              anmieten={!e.erwerb_id && anmietungen.isSuccess && !anmietungen.data.length ? () => setAnmieten(true) : undefined} /></Block>
            <Block id="zaehler" titel="Zähler"><EinheitZaehlerBereich key={e.id} einheitId={e.id} /></Block>
            {anmietungen.data?.length ? (
              <Block id="anmietung" titel="Angemietet (Untervermietung)"><AnmietungBereich einheit={e} anmietungen={anmietungen.data} /></Block>
            ) : null}
            <Block id="vertraege" titel="Mietverträge">
              <Panel titel="Mietverträge" aktionen={<Link to={`/vertraege/neu?einheit=${e.id}`} className={link}>Mietvertrag anlegen</Link>}>
                <VertragsListe einheit={e} vertraege={vertraege} mieter={mieter} />
              </Panel>
            </Block>
            <Block id="bewirtschaftung" titel="Einnahmen und Kosten"><BewirtschaftungEinheit key={e.id} immobilieId={e.immobilie_id} einheitId={e.id} /></Block>
            <Block id="ueberschuss" titel="Einnahmen, Ausgaben und Überschuss"><Ueberschuss umfang={{ ebene: "einheit", id: e.id }} /></Block>
            <Block id="mietentwicklung" titel="Miete und Inflation"><MieteInflation umfang={{ ebene: "einheit", id: e.id }} /></Block>
            <Block id="rendite" titel="Rendite"><RenditeEinheit key={e.id} einheitId={e.id} /></Block>
            <Block id="finanzierung" titel="Finanzierung">
              <Panel titel="Finanzierung" aktionen={<Link to="/finanzierung" className={link}>Zur Finanzierung</Link>}>
                <Finanzierung periode={finanz} einheitId={e.id} />
              </Panel>
            </Block>
            <Block id="finanzierungsverlauf" titel="Finanzierung im Verlauf"><FinanzierungImVerlauf key={e.id} umfang={{ ebene: "einheit", id: e.id }} /></Block>
            <Block id="bewertung" titel="Bewertung"><BewertungBereich key={e.id} immobilieId={e.immobilie_id} einheitId={e.id} /></Block>
            <Block id="mietwert" titel="Marktwert nach Miete"><MietwertEinheitBereich key={e.id} einheitId={e.id} /></Block>
            <Block id="eigentum" titel="Eigentum"><EigentumBereich key={e.id} immobilieId={e.immobilie_id} einheitId={e.id} /></Block>
            <Block id="weg" titel="WEG"><WegAbrechnungenBereich einheitId={e.id} immobilieId={objektId} /></Block>
            <Block id="ruecklagen" titel="Rücklagen">{objektId !== undefined ? <RuecklagenBereich immobilieId={objektId} einheitId={e.id} /> : null}</Block>
            <Block id="dokumente" titel="Dokumente zur Einheit"><DokumenteBereich key={e.id} typ="einheit" id={e.id} titel="Dokumente zur Einheit" /></Block>
            <Block id="grundriss" titel="Digitaler Grundriss"><GrundrissBereich einheit={e} /></Block>
            <Block id="bilder" titel="Bilder und Grundrisse">
              <Panel titel="Bilder und Grundrisse">
                <div className="px-4 pb-4">
                  <BilderBereich typ="einheit" id={e.id} titelbildId={e.titelbild_dokument_id}
                    titelbildSetzen={(dok) => aendern.mutate({ id: e.id, body: { titelbild_dokument_id: dok } })} />
                  {aendern.isError && <Hinweis art="fehler">{aendern.error.message}</Hinweis>}
                </div>
              </Panel>
            </Block>
            {anmieten ? <AnmietungDialog einheit={e} schliessen={() => setAnmieten(false)} /> : null}
            {bearbeiten && (erwerbe.isSuccess
              ? <EinheitBearbeiten einheit={e} erwerbe={erwerbe.data} schliessen={() => setBearbeiten(false)} />
              : <Dialog offen titel="Einheit bearbeiten" beiSchliessen={() => setBearbeiten(false)}>
                  {erwerbe.isError ? <FehlerAnzeige fehler={erwerbe.error} erneut={() => erwerbe.refetch()} /> : <Laden />}
                </Dialog>)}
          </>
        ) : <Block id="stammdaten" titel="Stammdaten"><Stammdaten einheit={e} /></Block>}
      </BlockListe>
    </BlockSeite>
  );
}

function Stammdaten({ einheit: e, erwerb, bearbeiten, anmieten }: { einheit: Einheit; erwerb?: Erwerb; bearbeiten?: () => void; anmieten?: () => void }) {
  return <Panel titel="Stammdaten" aktionen={bearbeiten && <>
    {/* Untervermietung angemieteter Einheiten: nur bei Einheiten ohne Erwerb, leise */}
    {anmieten ? <Button groesse="klein" variante="leise" onClick={anmieten}>Angemietet erfassen</Button> : null}
    <Button groesse="klein" onClick={bearbeiten}>Einheit bearbeiten</Button>
  </>}>
    <dl className="m-0 grid grid-cols-[repeat(auto-fit,minmax(130px,1fr))] gap-3 px-4 pb-4 text-sm [&_dd]:m-0 [&_dt]:text-muted">
      <div><dt>Typ</dt><dd>{e.typ}</dd></div>
      {e.nummer_im_haus ? <div><dt>Nummer im Haus</dt><dd>{e.nummer_im_haus}</dd></div> : null}
      <div><dt>Fläche</dt><dd>{e.flaeche == null ? "–" : `${e.flaeche.toLocaleString("de-DE")} m²`}</dd></div>
      <div><dt>Zimmer</dt><dd>{zimmerText(e.zimmeranzahl) || "–"}</dd></div>
      <div><dt>Miteigentumsanteil</dt><dd>{meaText(e.mea_zaehler, e.mea_nenner) || "–"}</dd></div>
      {erwerb ? <div><dt>Erwerb</dt><dd><Link to={`/erwerbe/${erwerb.id}`} className={link}>{erwerbName(erwerb)}</Link></dd></div> : null}
      {e.besonderheit ? <div><dt>Besonderheit</dt><dd>{e.besonderheit}</dd></div> : null}
    </dl>
  </Panel>;
}

function VertragsListe({ einheit, vertraege, mieter }: { einheit: Einheit; vertraege: ReturnType<typeof useVertraege>; mieter: ReturnType<typeof useMieter> }) {
  const tag = heute();
  const laufend = aktiverVertragFuer(einheit.id, vertraege.data, tag);
  const liste = (vertraege.data ?? [])
    .filter((v) => v.einheit_id === einheit.id || v.einheit_ids.includes(einheit.id))
    .sort((a, b) => b.startdatum.localeCompare(a.startdatum) || b.id - a.id);
  if (vertraege.isPending || mieter.isPending) return <Laden />;
  if (vertraege.isError || mieter.isError) {
    return <FehlerAnzeige fehler={vertraege.error ?? mieter.error} erneut={() => void Promise.all([vertraege.refetch(), mieter.refetch()])} />;
  }
  if (liste.length === 0) return <Leer titel="Keine Mietverträge erfasst" />;
  return (
    <ul className="m-0 list-none divide-y divide-line px-4 pb-2 text-sm">
      {liste.map((v) => <li key={v.id} className="flex flex-wrap items-baseline gap-x-3 gap-y-1 py-2.5">
        <Link to={`/vertraege/${v.id}`} className={`font-medium ${link}`}>{parteienTextVertrag(v, tag, mieter.data)}</Link>
        <span className="text-muted"><Datum iso={v.startdatum} />{v.enddatum ? <> bis <Datum iso={v.enddatum} /></> : null}</span>
        {v.id === laufend?.id && <span className="text-muted">Laufender Vertrag</span>}
      </li>)}
    </ul>
  );
}

function Finanzierung({ periode, einheitId }: { periode: ReturnType<typeof useEinheitenKpis>; einheitId: number }) {
  const finanzierung = periode.data?.find((f) => f.einheit_id === einheitId);
  if (periode.isPending) return <Laden />;
  if (periode.isError) return <FehlerAnzeige fehler={periode.error} erneut={() => periode.refetch()} />;
  return (
    <div className="space-y-2 px-4 pb-4 text-sm">
      <dl className="m-0 grid grid-cols-[repeat(auto-fit,minmax(130px,1fr))] gap-3 [&_dd]:m-0 [&_dt]:text-muted">
        <div><dt>Restschuld{finanzierung?.anteilig ? " (Aufteilungsvorschlag)" : ""}</dt><dd><Betrag wert={finanzierung?.restschuld} waehrung /></dd></div>
        <div><dt>Wertbasis</dt><dd><Betrag wert={finanzierung?.wert_basis} waehrung /></dd></div>
        <div><dt>Beleihung (LTV)</dt><dd><LtvWert ltv={finanzierung?.ltv} quelle={finanzierung?.ltv_quelle} details={finanzierung?.ltv_details} /></dd></div>
      </dl>
      {finanzierung?.hinweise.map((hinweis, index) => <p key={index} className="m-0 text-muted">{hinweis}</p>)}
    </div>
  );
}
