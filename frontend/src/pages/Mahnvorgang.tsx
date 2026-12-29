import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useBetriebskosten } from "../api/betriebskosten";
import { dateiUrl, useDokumente } from "../api/dokumente";
import { alleMahnzahlungenBuchen, postenAusgabeAnlegen, postenAusgabeTrennen, postenAusgabeVerknuepfen, gerichtskostenBerichtigen, mahnzahlungBuchen, mahnzahlungBuchungLoeschen, mietzahlungUebernehmen, useMahndatenAendern, useMahnvorgang } from "../api/mahnwesen";
import type { Mahnzahlung, Posten, Stufe, Vorgang } from "../api/mahnwesen";
import { useMietkonto } from "../api/mietkonto";
import { Forderungsaufstellung } from "../components/Forderungsaufstellung";
import { FolgestufeDialog, MahndatenLoeschen, PostenDialog, StufeDialog, VorgangDialog, ZahlungDialog } from "../components/Mahnformulare";
import { KostenAusgabe } from "../components/KostenAusgabe";
import { KostenErstattung } from "../components/KostenErstattung";
import { TitelRest } from "../components/TitelAufrechnung";
import { Vollstreckung } from "../components/Vollstreckung";
import { Mahnfristen } from "../components/Mahnfristen";
import type { Loeschziel } from "../components/Mahnformulare";
import { Betrag, Button, Datum, FehlerAnzeige, Hinweis, Laden, Panel, SeitenKopf, Tabelle, formatDatum } from "../design";
import type { Spalte } from "../design";
import { MAHNSTATUS, MAHNSTUFEN, POSTENARTEN } from "../lib/mahnwesen";

type Dialogwahl =
  | { art: "vorgang" }
  | { art: "stufe"; stufe?: Stufe }
  | { art: "folgestufe"; stufe: Stufe }
  | { art: "posten"; stufeId: number; posten?: Posten }
  | { art: "zahlung"; zahlung?: Mahnzahlung }
  | { art: "loeschen"; ziel: Loeschziel };

const link = "text-accent-text underline";

function Akteninhalt({ vorgang }: { vorgang: Vorgang }) {
  const [dialog, setDialog] = useState<Dialogwahl | null>(null);
  const navigieren = useNavigate();
  const mietkonto = useMietkonto(vorgang.mietvertrag_id);
  const abrechnungen = useBetriebskosten(vorgang.mietvertrag_id);
  const dokumente = useDokumente("mietvertrag", vorgang.mietvertrag_id);
  const vertragPfad = `/vertraege/${vorgang.mietvertrag_id}`;
  const mietzahlung = useMahndatenAendern((id: number) => mietzahlungUebernehmen(vorgang.id, id), () => undefined);
  const berichtigen = useMahndatenAendern(gerichtskostenBerichtigen, () => undefined);
  const buchung = useMahndatenAendern((z: Mahnzahlung) => mahnzahlungBuchen(z.id), () => undefined);
  const alleBuchungen = useMahndatenAendern(() => alleMahnzahlungenBuchen(vorgang.id), () => undefined);
  const rueckgaengig = useMahndatenAendern((z: Mahnzahlung) => mahnzahlungBuchungLoeschen(z.id), () => undefined);
  const buchungLaeuft = buchung.isPending || alleBuchungen.isPending || rueckgaengig.isPending;
  const buchungsfehler = buchung.error || alleBuchungen.error || rueckgaengig.error;
  const schliessen = () => setDialog(null);
  const loeschen = (ziel: Loeschziel) => setDialog({ art: "loeschen", ziel });
  const zahlungen = mietkonto.data?.zahlungen ?? [];
  const forderungen = (mietkonto.data?.forderungen ?? []).filter(f => !["titelzinsen", "titelkosten"].includes(f.typ));
  const postenNamen = new Map(vorgang.stufen.flatMap((s) => s.posten.map(p => [p.id, p.bezeichnung])));

  const gebuehren = new Map(vorgang.gerichtskosten_vorschlaege.map(v => [v.stufe_id, v]));
  const passendeAusgabe = (posten: Posten) => {
    const ids = new Set(vorgang.stufen.filter(s => s.id !== posten.stufe_id).flatMap(s => s.posten)
      .filter(p => p.art === posten.art && p.kostenart === posten.kostenart && Number(p.betrag) === Number(posten.betrag))
      .flatMap(p => p.ausgabe_id != null ? [p.ausgabe_id] : []));
    return ids.size === 1 ? [...ids][0] : undefined;
  };

  const postenSpalten: Spalte<Posten>[] = [
    { kopf: "Posten", breite: "minmax(11rem, 1.5fr)", zelle: (p) => <div>{p.bezeichnung}<div className="text-xs text-muted">
      {POSTENARTEN[p.art]}{p.rang != null && ` · Rang ${p.rang}`}
      {p.forderung_ids?.length ? ` · ${p.forderung_ids.length} Mietkonto-Forderung(en)` : ""}
    </div>
      {(abrechnungen.data ?? []).filter(a => a.forderung_id != null && p.forderung_ids?.includes(a.forderung_id)).map(a =>
        <div key={a.id} className="text-xs text-muted">
          Nachforderung aus <Link className={link} to={`${vertragPfad}#betriebskosten-${a.id}`}>Betriebskostenabrechnung{" "}
            <Datum iso={a.von} /> bis <Datum iso={a.bis} /></Link> – Tilgung erscheint dort als „über Mahnvorgang getilgt“.
        </div>)}
    </div> },
    { kopf: "Betrag", breite: "8rem", rechts: true, zelle: (p) => <Betrag wert={Number(p.betrag)} waehrung /> },
    { kopf: "Zinsregel", breite: "minmax(12rem, 1fr)", zelle: (p) => p.zins_art === "keine" ? "–" : <>
      {p.zins_art === "fest" ? `${p.zins_wert} % fest` : `Basiszins + ${p.zins_wert} Prozentpunkte`} ab <Datum iso={p.zinsen_ab} />
    </> },
    { kopf: "Berechtigt", breite: "minmax(12rem, 1fr)", rechts: true, zelle: p => {
      const v = gebuehren.get(p.stufe_id);
      return <div className="grid gap-1">
        {p.berechtigt_betrag != null ? <Betrag wert={Number(p.berechtigt_betrag)} waehrung /> : "–"}
        {v?.posten_id === p.id && <div className="grid gap-1 text-left text-xs text-muted">
          <span>Gebühr aus berichtigtem Streitwert: <Betrag wert={Number(v.betrag)} waehrung /></span>
          <span>Ob der Mieter die Differenz tragen muss, ist eine Rechtsfrage. Vermetris rechnet nur nach.</span>
          {Number(p.berechtigt_betrag) !== Number(v.betrag) && <Button groesse="klein" disabled={berichtigen.isPending}
            onClick={() => berichtigen.mutate(p.id)}>Als berechtigten Betrag übernehmen</Button>}
        </div>}
      </div>;
    } },
    { kopf: "Aktionen", breite: "10rem", zelle: (p) => <span className="flex justify-end gap-1">
      <Button groesse="klein" variante="leise" onClick={() => setDialog({ art: "posten", stufeId: p.stufe_id, posten: p })}>Bearbeiten</Button>
      <Button groesse="klein" variante="leise" onClick={() => loeschen({ art: "posten", id: p.id, bezeichnung: p.bezeichnung })}>Löschen</Button>
    </span> },
  ];
  const zahlungsSpalten: Spalte<Mahnzahlung>[] = [
    { kopf: "Datum", breite: "7rem", zelle: (z) => <Datum iso={z.datum} /> },
    { kopf: "Betrag", breite: "8rem", rechts: true, zelle: (z) => <Betrag wert={Number(z.betrag)} waehrung /> },
    { kopf: "Anrechnung", breite: "minmax(9rem, 1fr)", zelle: (z) => z.posten_id ? postenNamen.get(z.posten_id) : "Gesetzlich" },
    { kopf: "Quelle", breite: "8rem", zelle: (z) => z.zahlung_id ? "Mietkonto" : "Freie Eingabe" },
    { kopf: "Im Titel berücksichtigt", breite: "9rem", zelle: (z) => z.im_titel_beruecksichtigt ? "Ja" : "Nein" },
    { kopf: "Bemerkung", breite: "minmax(10rem, 1fr)", zelle: (z) => z.bemerkung || "–" },
    { kopf: "Buchung im Mietkonto", breite: "minmax(14rem, 1fr)", zelle: z => z.zahlung_id ? <div className="grid gap-1">
      {z.gebucht_am && <span>{z.buchung_veraltet ? "Buchung veraltet – neu buchen" : "Im Mietkonto gebucht"}</span>}
      {z.gebucht_am && !z.buchung_veraltet && <TitelRest zahlung={z} />}
      <div className="flex flex-wrap gap-1">
        {(!z.gebucht_am || z.buchung_veraltet) && <Button groesse="klein" disabled={buchungLaeuft}
          onClick={() => buchung.mutate(z)}>{z.gebucht_am ? "Neu buchen" : "Im Mietkonto buchen"}</Button>}
        {z.gebucht_am && <Button groesse="klein" variante="leise" disabled={buchungLaeuft}
          onClick={() => rueckgaengig.mutate(z)}>Buchung rückgängig machen</Button>}
      </div>
    </div> : null },
    { kopf: "Aktionen", breite: "10rem", zelle: (z) => <span className="flex justify-end gap-1">
      <Button groesse="klein" variante="leise" onClick={() => setDialog({ art: "zahlung", zahlung: z })}>Bearbeiten</Button>
      <Button groesse="klein" variante="leise" onClick={() => loeschen({ art: "zahlung", id: z.id,
        bezeichnung: `Zahlung vom ${formatDatum(z.datum)}` })}>Löschen</Button>
    </span> },
  ];

  return <>
    <SeitenKopf titel={vorgang.bezeichnung} zurueck={<Link className={link} to={`${vertragPfad}?reiter=mietkonto`}>Zum Mietvertrag</Link>}
      unter={`${MAHNSTATUS[vorgang.status]} · ${vorgang.zinsmethode}`} aktionen={<>
        <Button onClick={() => setDialog({ art: "vorgang" })}>Vorgang bearbeiten</Button>
        <Button variante="leise" onClick={() => loeschen({ art: "vorgang", id: vorgang.id, bezeichnung: vorgang.bezeichnung })}>Vorgang löschen</Button>
      </>} />
    {vorgang.bemerkung && <p className="m-0 text-sm text-muted">{vorgang.bemerkung}</p>}
    {vorgang.fristen && <Panel titel="Fristen">
      <div className="grid gap-3 px-4 pb-4 text-sm">
        <Mahnfristen fristen={vorgang.fristen} />
        {vorgang.stufen.some(s => s.art === "mahnbescheid" && s.zugestellt_am) && <div>
          <h3 className="m-0 font-semibold">Zahlungen seit Zustellung des Mahnbescheids (§ 699 Abs. 1 ZPO)</h3>
          <ul className="my-1 pl-5">{vorgang.zahlungen_seit_mahnbescheid.map(z => <li key={z.id}>
            <Datum iso={z.datum} /> · <Betrag wert={Number(z.betrag)} waehrung />
          </li>)}</ul>
          <span>Summe <Betrag wert={Number(vorgang.summe_seit_mahnbescheid)} waehrung /></span>
        </div>}
      </div>
    </Panel>}
    {vorgang.verjaehrung_hinweise.length > 0 && <Panel titel="Verjährung">
      <div className="grid gap-2 px-4 pb-4 text-sm">
        {vorgang.verjaehrung_hinweise.map(h => <Hinweis key={h} art={h.startsWith("Achtung") ? "warnung" : "info"}>{h}</Hinweis>)}
        <p className="m-0 text-[12.5px] text-muted">Ohne Gewähr. Hemmung, etwa durch Verhandlungen oder eine Ratenzahlungsvereinbarung,
          und ein Anerkenntnis des Mieters (§ 212 Abs. 1 Nr. 1 BGB) kann Vermetris nicht erkennen.</p>
      </div>
    </Panel>}
    <Forderungsaufstellung vorgangId={vorgang.id} vertragId={vorgang.mietvertrag_id} hatStufen={vorgang.stufen.length > 0} />
    <Panel titel="Mahnstufen" aktionen={<Button variante="primaer" groesse="klein" onClick={() => setDialog({ art: "stufe" })}>Stufe erfassen</Button>}>
      <div className="grid gap-3 px-4 pb-4">
        {vorgang.stufen.length === 0 && <p className="m-0 text-sm text-muted">Keine Stufen erfasst.</p>}
        {dokumente.isError && <FehlerAnzeige fehler={dokumente.error} titel="Vertragsdokumente konnten nicht geladen werden" />}
        {berichtigen.isError && <FehlerAnzeige fehler={berichtigen.error} />}
        {vorgang.stufen.map((s) => <section key={s.id} className="min-w-0 rounded-md border border-line">
          <div className="flex flex-wrap items-start justify-between gap-2 p-3">
            <div className="grid gap-1 text-sm">
              <h3 className="m-0 font-semibold">{MAHNSTUFEN[s.art]} · <Datum iso={s.datum} /></h3>
              {(s.gericht || s.aktenzeichen) && <span>{[s.gericht, s.aktenzeichen].filter(Boolean).join(" · ")}</span>}
              {s.aus_vorstufe && <span className="text-muted">Vorschlag aus der vorigen Stufe – Beträge mit dem Bescheid abgleichen.</span>}
              {s.beantragt_am && <span>Beantragt am <Datum iso={s.beantragt_am} /></span>}
              {s.zugestellt_am && <span>Zugestellt am <Datum iso={s.zugestellt_am} /></span>}
              {s.zinsen_berechnet_bis && <span>Zinsen berechnet bis <Datum iso={s.zinsen_berechnet_bis} /></span>}
              {s.dokument_id && <a className={link} href={dateiUrl(s.dokument_id)}>Vertragsdokument öffnen</a>}
              {s.bemerkung && <span className="text-muted">{s.bemerkung}</span>}
              {gebuehren.get(s.id)?.hinweis && <span className="text-muted">{gebuehren.get(s.id)?.hinweis}</span>}
            </div>
            <div className="flex flex-wrap gap-1">
              <Button groesse="klein" onClick={() => setDialog({ art: "posten", stufeId: s.id })}>Posten erfassen</Button>
              <Button groesse="klein" variante="leise" onClick={() => setDialog({ art: "stufe", stufe: s })}>Stufe bearbeiten</Button>
              <Button groesse="klein" variante="leise" onClick={() => setDialog({ art: "folgestufe", stufe: s })}>Folgestufe anlegen</Button>
              <Button groesse="klein" variante="leise" onClick={() => loeschen({ art: "stufe", id: s.id, bezeichnung: MAHNSTUFEN[s.art] })}>Stufe löschen</Button>
            </div>
          </div>
          <Tabelle zeilen={s.posten} spalten={[...postenSpalten, {
            kopf: "Eigene Ausgabe und Erstattung", breite: "minmax(12rem, 1fr)", zelle: p =>
              (p.art === "kosten" || p.art === "sonstiges") && <div className="grid gap-2">
                <KostenAusgabe
                  posten={p} vorgangId={vorgang.id} vertragId={vorgang.mietvertrag_id} datum={s.datum} vorschlagId={passendeAusgabe(p)}
                  dokumentId={s.dokument_id} dokumente={dokumente.data ?? []} anlegen={body => postenAusgabeAnlegen(p.id, body)}
                  verknuepfen={id => postenAusgabeVerknuepfen(p.id, id)} trennen={() => postenAusgabeTrennen(p.id)} />
                <KostenErstattung posten={p} ziel={{ art: "posten", id: p.id }} vorgangId={vorgang.id} />
              </div>,
          }]} schluessel={(p) => p.id} mindestbreite={900} leer="Keine Posten erfasst." />
        </section>)}
      </div>
    </Panel>
    <Vollstreckung vorgang={vorgang} dokumente={dokumente.data ?? []} />
    <Panel titel="Zahlungen" aktionen={<div className="flex flex-wrap gap-2">
      {vorgang.zahlungen.some(z => z.zahlung_id && (!z.gebucht_am || z.buchung_veraltet)) &&
        <Button groesse="klein" disabled={buchungLaeuft} onClick={() => alleBuchungen.mutate(undefined)}>Alle buchen</Button>}
      <Button variante="primaer" groesse="klein" onClick={() => setDialog({ art: "zahlung" })}>Zahlung erfassen</Button>
    </div>}>
      {buchungsfehler && <FehlerAnzeige fehler={buchungsfehler} titel="Buchen nicht möglich" />}
      {mietkonto.isError && <FehlerAnzeige fehler={mietkonto.error} titel="Mietkonto konnte nicht geladen werden" />}
      {vorgang.fehlende_mietzahlungen.length > 0 && <div className="grid gap-2 px-4 pb-3 text-sm">
        <h3 className="m-0 font-semibold">Mietkonto-Zahlungen ohne Mahnzahlung</h3>
        {vorgang.fehlende_mietzahlungen.map(z => <div key={z.id} className="flex flex-wrap items-center gap-2">
          <span><Datum iso={z.datum} /> · <Betrag wert={Number(z.betrag)} waehrung /></span>
          <Button groesse="klein" disabled={mietzahlung.isPending} onClick={() => mietzahlung.mutate(z.id)}>In den Vorgang übernehmen</Button>
        </div>)}
      </div>}
      {mietzahlung.isError && <FehlerAnzeige fehler={mietzahlung.error} />}
      <Tabelle zeilen={vorgang.zahlungen} spalten={zahlungsSpalten} schluessel={(z) => z.id} mindestbreite={1000} leer="Keine Zahlungen erfasst." />
    </Panel>
    {dialog?.art === "vorgang" && <VorgangDialog vertragId={vorgang.mietvertrag_id} vorgang={vorgang} schliessen={schliessen} />}
    {dialog?.art === "stufe" && <StufeDialog vorgangId={vorgang.id} vertragId={vorgang.mietvertrag_id} stufe={dialog.stufe} dokumente={dokumente.data ?? []} schliessen={schliessen} />}
    {dialog?.art === "folgestufe" && <FolgestufeDialog stufe={dialog.stufe} schliessen={schliessen}
      pruefen={stufe => setDialog({ art: "stufe", stufe })} />}
    {dialog?.art === "posten" && <PostenDialog stufeId={dialog.stufeId} posten={dialog.posten} forderungen={forderungen} schliessen={schliessen} />}
    {dialog?.art === "zahlung" && <ZahlungDialog vorgangId={vorgang.id} zahlung={dialog.zahlung} stufen={vorgang.stufen}
      mietzahlungen={zahlungen.filter(z => z.betrag > 0)} schliessen={schliessen} />}
    {dialog?.art === "loeschen" && <MahndatenLoeschen ziel={dialog.ziel} schliessen={schliessen}
      fertig={() => { schliessen(); if (dialog.ziel.art === "vorgang") navigieren(`${vertragPfad}?reiter=mietkonto`); }} />}
  </>;
}

export default function Mahnvorgang() {
  const id = Number(useParams().id);
  const vorgang = useMahnvorgang(id);
  if (vorgang.isPending) return <Panel><Laden /></Panel>;
  if (vorgang.isError) return <Panel><FehlerAnzeige fehler={vorgang.error} erneut={() => void vorgang.refetch()} /></Panel>;
  return <Akteninhalt key={id} vorgang={vorgang.data} />;
}
