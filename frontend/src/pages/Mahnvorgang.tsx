import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { dateiUrl, useDokumente } from "../api/dokumente";
import { useMahnvorgang } from "../api/mahnwesen";
import type { Mahnzahlung, Posten, Stufe, Vorgang } from "../api/mahnwesen";
import { useMietkonto } from "../api/mietkonto";
import { Forderungsaufstellung } from "../components/Forderungsaufstellung";
import { MahndatenLoeschen, PostenDialog, StufeDialog, VorgangDialog, ZahlungDialog } from "../components/Mahnformulare";
import type { Loeschziel } from "../components/Mahnformulare";
import { Betrag, Button, Datum, FehlerAnzeige, Laden, Panel, SeitenKopf, Tabelle, formatDatum } from "../design";
import type { Spalte } from "../design";
import { MAHNSTATUS, MAHNSTUFEN, POSTENARTEN } from "../lib/mahnwesen";

type Dialogwahl =
  | { art: "vorgang" }
  | { art: "stufe"; stufe?: Stufe }
  | { art: "posten"; stufeId: number; posten?: Posten }
  | { art: "zahlung"; zahlung?: Mahnzahlung }
  | { art: "loeschen"; ziel: Loeschziel };

const link = "text-accent-text underline";

function Akteninhalt({ vorgang }: { vorgang: Vorgang }) {
  const [dialog, setDialog] = useState<Dialogwahl | null>(null);
  const navigieren = useNavigate();
  const mietkonto = useMietkonto(vorgang.mietvertrag_id);
  const dokumente = useDokumente("mietvertrag", vorgang.mietvertrag_id);
  const vertragPfad = `/vertraege/${vorgang.mietvertrag_id}`;
  const schliessen = () => setDialog(null);
  const loeschen = (ziel: Loeschziel) => setDialog({ art: "loeschen", ziel });
  const zahlungen = mietkonto.data?.zahlungen ?? [];
  const forderungen = mietkonto.data?.forderungen ?? [];
  const postenNamen = new Map(vorgang.stufen.flatMap((s) => s.posten.map(p => [p.id, p.bezeichnung])));

  const postenSpalten: Spalte<Posten>[] = [
    { kopf: "Posten", breite: "minmax(11rem, 1.5fr)", zelle: (p) => <div>{p.bezeichnung}<div className="text-xs text-muted">
      {POSTENARTEN[p.art]}{p.rang != null && ` · Rang ${p.rang}`}
      {p.forderung_ids?.length ? ` · ${p.forderung_ids.length} Mietkonto-Forderung(en)` : ""}
    </div></div> },
    { kopf: "Betrag", breite: "8rem", rechts: true, zelle: (p) => <Betrag wert={Number(p.betrag)} waehrung /> },
    { kopf: "Zinsregel", breite: "minmax(12rem, 1fr)", zelle: (p) => p.zins_art === "keine" ? "–" : <>
      {p.zins_art === "fest" ? `${p.zins_wert} % fest` : `Basiszins + ${p.zins_wert} Prozentpunkte`} ab <Datum iso={p.zinsen_ab} />
    </> },
    { kopf: "Berechtigt", breite: "8rem", rechts: true, zelle: (p) => p.berechtigt_betrag != null ?
      <Betrag wert={Number(p.berechtigt_betrag)} waehrung /> : "–" },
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
    { kopf: "Aktionen", breite: "10rem", zelle: (z) => <span className="flex justify-end gap-1">
      <Button groesse="klein" variante="leise" onClick={() => setDialog({ art: "zahlung", zahlung: z })}>Bearbeiten</Button>
      <Button groesse="klein" variante="leise" onClick={() => loeschen({ art: "zahlung", id: z.id,
        bezeichnung: `Zahlung vom ${formatDatum(z.datum)}` })}>Löschen</Button>
    </span> },
  ];

  return <>
    <SeitenKopf titel={vorgang.bezeichnung} zurueck={<Link className={link} to={vertragPfad}>Zum Mietvertrag</Link>}
      unter={`${MAHNSTATUS[vorgang.status]} · ${vorgang.zinsmethode}`} aktionen={<>
        <Button onClick={() => setDialog({ art: "vorgang" })}>Vorgang bearbeiten</Button>
        <Button variante="leise" onClick={() => loeschen({ art: "vorgang", id: vorgang.id, bezeichnung: vorgang.bezeichnung })}>Vorgang löschen</Button>
      </>} />
    {vorgang.bemerkung && <p className="m-0 text-sm text-muted">{vorgang.bemerkung}</p>}
    <Forderungsaufstellung vorgangId={vorgang.id} hatStufen={vorgang.stufen.length > 0} />
    <Panel titel="Mahnstufen" aktionen={<Button variante="primaer" groesse="klein" onClick={() => setDialog({ art: "stufe" })}>Stufe erfassen</Button>}>
      <div className="grid gap-3 px-4 pb-4">
        {vorgang.stufen.length === 0 && <p className="m-0 text-sm text-muted">Keine Stufen erfasst.</p>}
        {dokumente.isError && <FehlerAnzeige fehler={dokumente.error} titel="Vertragsdokumente konnten nicht geladen werden" />}
        {vorgang.stufen.map((s) => <section key={s.id} className="min-w-0 rounded-md border border-line">
          <div className="flex flex-wrap items-start justify-between gap-2 p-3">
            <div className="grid gap-1 text-sm">
              <h3 className="m-0 font-semibold">{MAHNSTUFEN[s.art]} · <Datum iso={s.datum} /></h3>
              {(s.gericht || s.aktenzeichen) && <span>{[s.gericht, s.aktenzeichen].filter(Boolean).join(" · ")}</span>}
              {s.zugestellt_am && <span>Zugestellt am <Datum iso={s.zugestellt_am} /></span>}
              {s.zinsen_berechnet_bis && <span>Zinsen berechnet bis <Datum iso={s.zinsen_berechnet_bis} /></span>}
              {s.dokument_id && <a className={link} href={dateiUrl(s.dokument_id)}>Vertragsdokument öffnen</a>}
              {s.bemerkung && <span className="text-muted">{s.bemerkung}</span>}
            </div>
            <div className="flex flex-wrap gap-1">
              <Button groesse="klein" onClick={() => setDialog({ art: "posten", stufeId: s.id })}>Posten erfassen</Button>
              <Button groesse="klein" variante="leise" onClick={() => setDialog({ art: "stufe", stufe: s })}>Stufe bearbeiten</Button>
              <Button groesse="klein" variante="leise" onClick={() => loeschen({ art: "stufe", id: s.id, bezeichnung: MAHNSTUFEN[s.art] })}>Stufe löschen</Button>
            </div>
          </div>
          <Tabelle zeilen={s.posten} spalten={postenSpalten} schluessel={(p) => p.id} mindestbreite={700} leer="Keine Posten erfasst." />
        </section>)}
      </div>
    </Panel>
    <Panel titel="Zahlungen" aktionen={<Button variante="primaer" groesse="klein" onClick={() => setDialog({ art: "zahlung" })}>Zahlung erfassen</Button>}>
      {mietkonto.isError && <FehlerAnzeige fehler={mietkonto.error} titel="Mietkonto konnte nicht geladen werden" />}
      <Tabelle zeilen={vorgang.zahlungen} spalten={zahlungsSpalten} schluessel={(z) => z.id} mindestbreite={750} leer="Keine Zahlungen erfasst." />
    </Panel>
    {dialog?.art === "vorgang" && <VorgangDialog vertragId={vorgang.mietvertrag_id} vorgang={vorgang} schliessen={schliessen} />}
    {dialog?.art === "stufe" && <StufeDialog vorgangId={vorgang.id} stufe={dialog.stufe} dokumente={dokumente.data ?? []} schliessen={schliessen} />}
    {dialog?.art === "posten" && <PostenDialog stufeId={dialog.stufeId} posten={dialog.posten} forderungen={forderungen} schliessen={schliessen} />}
    {dialog?.art === "zahlung" && <ZahlungDialog vorgangId={vorgang.id} zahlung={dialog.zahlung} stufen={vorgang.stufen}
      mietzahlungen={zahlungen.filter(z => z.betrag > 0)} schliessen={schliessen} />}
    {dialog?.art === "loeschen" && <MahndatenLoeschen ziel={dialog.ziel} schliessen={schliessen}
      fertig={() => { schliessen(); if (dialog.ziel.art === "vorgang") navigieren(vertragPfad); }} />}
  </>;
}

export default function Mahnvorgang() {
  const id = Number(useParams().id);
  const vorgang = useMahnvorgang(id);
  if (vorgang.isPending) return <Panel><Laden /></Panel>;
  if (vorgang.isError) return <Panel><FehlerAnzeige fehler={vorgang.error} erneut={() => void vorgang.refetch()} /></Panel>;
  return <Akteninhalt key={id} vorgang={vorgang.data} />;
}
