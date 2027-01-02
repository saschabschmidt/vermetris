// Ein Erwerb mit Eckdaten, Einheiten (auch aus mehreren Objekten), Nebenkosten, Darlehen, Rendite und Unterlagen.
import { ZurueckLink } from "../components/ZurueckLink";
import { useState } from "react";
import type { ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Betrag, Block, BlockAnordnenKnopf, BlockListe, BlockSeite, Button, Datum, FehlerAnzeige, Hinweis, Laden, Leer, Panel, SeitenKopf, Tabelle } from "../design";
import type { Spalte } from "../design";
import { useDarlehen } from "../api/finanzierung";
import type { Darlehen } from "../api/finanzierung";
import { useAufteilung } from "../api/kaufpreisaufteilung";
import { einheitName, erwerbName, useEinheiten, useErwerbe, useImmobilien } from "../api/stammdaten";
import type { Einheit, Erwerb } from "../api/stammdaten";
import { DokumenteBereich } from "../components/Dokumente";
import { HaltefristText, OffenePunkte } from "../components/ErwerbAngaben";
import { ErwerbDialog } from "../components/ErwerbDialog";
import { Kaufpreisaufteilung } from "../components/Kaufpreisaufteilung";
import { RenditeErwerb } from "../components/Rendite";
import FinanzierungImVerlauf from "../components/charts/FinanzierungImVerlauf";
import { ERWERB_REITER } from "../components/seitenReiter";
import { ERWERB_ARTEN, NK_STEUER, UNENTGELTLICH, nkText } from "../lib/erwerb";

const link = "text-ink underline decoration-line underline-offset-2 hover:decoration-ink";
const prozent = (n: number | null | undefined) => (n == null ? "–" : `${n.toLocaleString("de-DE")} %`);

export default function ErwerbDetail() {
  const id = Number(useParams().id);
  const navigate = useNavigate();
  const erwerbe = useErwerbe();
  const einheiten = useEinheiten();
  const immobilien = useImmobilien();
  const [bearbeiten, setBearbeiten] = useState(false);

  const fehler = erwerbe.error ?? einheiten.error ?? immobilien.error;
  if (fehler) return <Panel><FehlerAnzeige fehler={fehler} erneut={() => void Promise.all([erwerbe.refetch(), einheiten.refetch(), immobilien.refetch()])} /></Panel>;
  if (!erwerbe.data || !einheiten.data || !immobilien.data) return <Panel><Laden /></Panel>;
  const e = erwerbe.data.find((x) => x.id === id);
  if (!e) return <Panel><Leer titel="Erwerb nicht gefunden" aktion={<Link to="/erwerbe" className={link}>Zu den Erwerben</Link>} /></Panel>;

  const objektName = (objektId: number) => immobilien.data.find((o) => o.id === objektId)?.name ?? `Objekt ${objektId}`;
  const meine = einheiten.data.filter((x) => e.einheit_ids.includes(x.id))
    .sort((a, b) => objektName(a.immobilie_id).localeCompare(objektName(b.immobilie_id)) || a.id - b.id);
  return (
    <BlockSeite seite="erwerb">
      <SeitenKopf titel={erwerbName(e)} unter={e.immobilie_ids.map(objektName).join(" · ") || "Noch keiner Einheit zugeordnet"}
        zurueck={<ZurueckLink zu="/erwerbe" titel="Erwerbe" />}
        aktionen={<>
          <Link to={`/erwerbe/${e.id}/assistent`} className={`text-sm ${link}`}>Im Assistenten fortsetzen</Link>
          <Button variante="primaer" onClick={() => setBearbeiten(true)}>Bearbeiten</Button>
          <BlockAnordnenKnopf />
        </>} />
      <BlockListe reiter={ERWERB_REITER}>
        <Block id="eckdaten" titel="Eckdaten"><Eckdaten e={e} /></Block>
        <Block id="einheiten" titel="Einheiten"><EinheitenDesErwerbs e={e} einheiten={meine} objektName={objektName} /></Block>
        <Block id="nebenkosten" titel="Nebenkosten"><Nebenkosten e={e} /></Block>
        <Block id="kaufpreisaufteilung" titel="Kaufpreisaufteilung"><Kaufpreisaufteilung key={e.id} erwerbId={e.id} /></Block>
        <Block id="darlehen" titel="Darlehen"><DarlehenDesErwerbs e={e} /></Block>
        <Block id="finanzierungsverlauf" titel="Finanzierung im Verlauf"><FinanzierungImVerlauf key={e.id} umfang={{ ebene: "erwerb", id: e.id }} /></Block>
        <Block id="rendite" titel="Rendite"><RenditeErwerb key={e.id} erwerbId={e.id} /></Block>
        <Block id="dokumente" titel="Kaufvertrag und Unterlagen"><DokumenteBereich key={e.id} typ="erwerb" id={e.id} titel="Kaufvertrag und Unterlagen" vorschlagKategorie="kaufvertrag" /></Block>
      </BlockListe>
      {bearbeiten ? (
        <ErwerbDialog erwerb={e} einheiten={einheiten.data} objekte={immobilien.data} schliessen={() => setBearbeiten(false)}
          geloescht={() => navigate("/erwerbe", { replace: true })} />
      ) : null}
    </BlockSeite>
  );
}

function Wert({ name, children }: { name: string; children: ReactNode }) {
  return <div><dt>{name}</dt><dd>{children}</dd></div>;
}

function Eckdaten({ e }: { e: Erwerb }) {
  const aufteilung = useAufteilung(e.id);  // gewichtet, wenn Einheiten eigene Gebäudeanteile haben
  return (
    <Panel titel="Eckdaten" aktionen={<Link to={`/erwerbe/${e.id}/anschaffungspruefung`} className={`text-[13px] ${link}`}>15-%-Prüfung</Link>}>
      <div className="flex flex-col gap-3 px-4 pb-4 text-sm">
        <OffenePunkte erwerb={e} offen />
        <dl className="m-0 grid grid-cols-[repeat(auto-fit,minmax(160px,1fr))] gap-3 [&_dd]:m-0 [&_dt]:text-muted">
          <Wert name="Art">{ERWERB_ARTEN.find(([k]) => k === e.art)?.[1] ?? "Kauf"}</Wert>
          <Wert name="Vertragsdatum"><Datum iso={e.vertragsdatum} /></Wert>
          <Wert name="Übergang"><Datum iso={e.datum} />{e.datum_vorlaeufig ? <span className="text-note"> (vorläufig)</span> : null}</Wert>
          <Wert name={e.art === "neubau" ? "Herstellungskosten" : "Kaufpreis"}><Betrag wert={e.kaufpreis} waehrung /></Wert>
          <Wert name="Nebenkosten"><Betrag wert={e.nebenkosten} waehrung /></Wert>
          {UNENTGELTLICH.includes(e.art ?? "kauf") ? null : <Wert name="Über Bankkonten gezahlt"><Betrag wert={e.kaufpreis_bank_gezahlt} waehrung /></Wert>}
          <Wert name="Gebäudeanteil">{prozent(aufteilung.data ? aufteilung.data.gebaeudeanteil : e.gebaeudeanteil)}</Wert>
          <Wert name="AfA-Satz">{prozent(e.afa_satz)}</Wert>
          <Wert name="Baujahr">{e.baujahr ?? "–"}</Wert>
          <Wert name="Haltefrist § 23 EStG"><HaltefristText erwerb={e} /></Wert>
        </dl>
        {e.notiz ? <p className="m-0 whitespace-pre-line text-muted">{e.notiz}</p> : null}
      </div>
    </Panel>
  );
}

function EinheitenDesErwerbs({ e, einheiten, objektName }: { e: Erwerb; einheiten: Einheit[]; objektName: (id: number) => string }) {
  const spalten: Spalte<Einheit>[] = [
    { kopf: "Einheit", breite: "minmax(150px, 1.5fr)", zelle: (x) => <Link to={`/einheiten/${x.id}`} className="font-semibold text-ink no-underline hover:underline">{einheitName(x)}</Link> },
    { kopf: "Objekt", breite: "minmax(150px, 1.5fr)", zelle: (x) => <Link to={`/objekte/${x.immobilie_id}`} className="text-ink no-underline hover:underline">{objektName(x.immobilie_id)}</Link> },
    { kopf: "Fläche", breite: "minmax(80px, 0.7fr)", rechts: true, zelle: (x) => <span className="font-mono tabular-nums">{x.flaeche == null ? "–" : `${x.flaeche.toLocaleString("de-DE")} m²`}</span> },
    { kopf: "Kaufpreisanteil", breite: "minmax(130px, 1fr)", rechts: true, zelle: (x) => <Betrag wert={x.kaufpreisanteil ?? (einheiten.length === 1 ? e.kaufpreis : null)} waehrung /> },
  ];
  return (
    <Panel titel="Einheiten">
      {einheiten.length ? <Tabelle spalten={spalten} zeilen={einheiten} schluessel={(x) => x.id} mindestbreite={560} />
        : <p className="m-0 px-4 pb-4 text-sm text-muted">Diesem Erwerb ist noch keine Einheit zugeordnet.</p>}
      {e.hinweise.length ? <div className="flex flex-col gap-2 px-4 py-3">{e.hinweise.map((h) => <Hinweis key={h} art="info">{h}</Hinweis>)}</div> : null}
    </Panel>
  );
}

function Nebenkosten({ e }: { e: Erwerb }) {
  const positionen = e.nebenkosten_positionen;
  return (
    <Panel titel="Nebenkosten">
      {positionen.length ? (
        <ul className="m-0 list-none p-0 text-sm" aria-label="Nebenkosten">
          {positionen.map((p) => (
            <li key={p.id} className="flex items-baseline justify-between gap-3 border-t border-line-soft px-4 py-2">
              <span>{nkText(p.art)}{p.bezeichnung ? ` – ${p.bezeichnung}` : ""}
                <span className="block text-[12.5px] text-muted">
                  {[NK_STEUER.find(([k]) => k === p.steuer)?.[1], p.status === "schaetzung" ? "geschätzt" : "laut Rechnung", p.traeger === "verkaeufer" ? "trägt der Verkäufer" : null].filter(Boolean).join(" · ")}
                </span>
              </span>
              <Betrag wert={p.betrag} waehrung />
            </li>
          ))}
        </ul>
      ) : <p className="m-0 px-4 pb-4 text-sm text-muted">Keine einzelnen Nebenkosten erfasst.</p>}
    </Panel>
  );
}

function DarlehenDesErwerbs({ e }: { e: Erwerb }) {
  const darlehen = useDarlehen();
  const meine = (darlehen.data ?? []).filter((d) => d.erwerb_id === e.id || d.einheit_ids_wirksam.some((id) => e.einheit_ids.includes(id)));
  const spalten: Spalte<Darlehen>[] = [
    {
      kopf: "Darlehen", breite: "minmax(180px, 1.8fr)",
      zelle: (d) => (
        <Link to={`/finanzierung?darlehen=${d.id}`} className="flex flex-col text-ink no-underline hover:underline">
          <span className="font-semibold">{d.kreditgeber}</span>
          {d.einheit_ids_wirksam.some((id) => !e.einheit_ids.includes(id)) ? <span className="text-[12.5px] text-muted">finanziert auch Einheiten außerhalb dieses Erwerbs</span> : null}
          {d.abgeloest_am ? <span className="text-[12.5px] text-muted">Abgelöst am <Datum iso={d.abgeloest_am} /></span> : null}
        </Link>
      ),
    },
    { kopf: "Betrag", breite: "minmax(110px, 1fr)", rechts: true, zelle: (d) => <Betrag wert={d.ursprungsbetrag} waehrung /> },
    { kopf: "Restschuld heute", breite: "minmax(120px, 1fr)", rechts: true, zelle: (d) => <Betrag wert={d.restschuld_aktuell} waehrung /> },
    { kopf: "Rate", breite: "minmax(90px, 0.8fr)", rechts: true, zelle: (d) => <Betrag wert={d.rate_aktuell} waehrung /> },
    { kopf: "Zinsbindung bis", breite: "minmax(110px, 0.9fr)", zelle: (d) => <Datum iso={d.end_zinsbindung} /> },
  ];
  return (
    <Panel titel="Darlehen" aktionen={<Link to={`/erwerbe/${e.id}/assistent?schritt=5`} className={`text-[13px] ${link}`}>Darlehen zuordnen oder anlegen</Link>}>
      {darlehen.isPending ? <Laden /> : darlehen.isError ? <FehlerAnzeige fehler={darlehen.error} erneut={() => darlehen.refetch()} /> : meine.length
        ? <Tabelle spalten={spalten} zeilen={meine} schluessel={(d) => d.id} mindestbreite={640} />
        : <p className="m-0 px-4 pb-4 text-sm text-muted">Kein Darlehen zu diesem Erwerb erfasst.</p>}
    </Panel>
  );
}
