// Dialoge hinter „Erfassen“ im Menü. Sie öffnen sich über der aktuellen Seite.
import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Auswahl, Dialog, Eingabe, FehlerAnzeige, Feld, Laden } from "../design";
import type { ZielTyp } from "../api/dokumente";
import { useMietuebersicht } from "../api/miete";
import { einheitName, erwerbName, parteienTextVertrag, useEinheiten, useErwerbe, useImmobilien, useMieter, useVertraege } from "../api/stammdaten";
import { heute } from "../lib/zahlen";
import type { ErfassenArt } from "../layout/erfassen";
import { AusgabeDialog } from "./AusgabeDialog";
import { DokumenteBereich } from "./Dokumente";
import { MassnahmeNeu } from "./MassnahmeNeu";

export default function ErfassenDialoge({ art, schliessen }: { art: ErfassenArt; schliessen: () => void }) {
  if (art === "ausgabe") return <AusgabeDialog schliessen={schliessen} />;
  if (art === "massnahme") return <MassnahmeNeu schliessen={schliessen} />;
  if (art === "dokument") return <DokumentAblegen schliessen={schliessen} />;
  return <MietzahlungWahl schliessen={schliessen} />;
}

/** Erst der Mieter, dann die Buchung bei den Mieten: Dort stehen offene Beträge und Zuordnung. */
function MietzahlungWahl({ schliessen }: { schliessen: () => void }) {
  const jetzt = new Date();
  const abfrage = useMietuebersicht(jetzt.getFullYear(), jetzt.getMonth() + 1);
  const vertraege = useVertraege();
  const mieter = useMieter();
  const navigate = useNavigate();
  const [text, setText] = useState("");
  const worte = text.toLowerCase().split(/\s+/).filter(Boolean);
  const zeilen = (abfrage.data?.zeilen ?? [])
    .map((z) => {
      const v = vertraege.data?.find((x) => x.id === z.mietvertrag_id);
      return { id: z.mietvertrag_id, name: v ? parteienTextVertrag(v, heute(), mieter.data) : z.mieter, ort: `${z.immobilie} · ${z.einheit}`, offen: Math.max(z.offen ?? 0, 0) + z.rueckstand_gesamt > 0 };
    })
    .filter((z) => worte.every((w) => `${z.name} ${z.ort}`.toLowerCase().includes(w)))
    .sort((a, b) => Number(b.offen) - Number(a.offen) || a.name.localeCompare(b.name, "de"));
  return (
    <Dialog offen ohneVerlustschutz titel="Mietzahlung: Von wem?" beiSchliessen={schliessen}>
      {abfrage.isPending ? <Laden /> : abfrage.isError ? <FehlerAnzeige fehler={abfrage.error} erneut={() => abfrage.refetch()} /> : (
        <div className="flex flex-col gap-3">
          <Eingabe type="search" aria-label="Mieter suchen" placeholder="Mieter, Objekt oder Einheit" value={text} onChange={(e) => setText(e.target.value)} />
          <ul aria-label="Mieter" className="m-0 flex max-h-[45vh] list-none flex-col overflow-y-auto p-0">
            {zeilen.map((z) => (
              <li key={z.id} className="border-t border-line-soft first:border-t-0">
                <button type="button" onClick={() => { schliessen(); navigate(`/mieten?vertrag=${z.id}`, { state: { erfassen: Date.now() } }); }}
                  className="flex min-h-11 w-full items-center justify-between gap-3 rounded-md bg-transparent px-2 py-2 text-left text-ink hover:bg-raised focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent">
                  <span className="flex min-w-0 flex-col"><span className="font-medium">{z.name}</span><span className="text-[12.5px] text-muted">{z.ort}</span></span>
                  {z.offen ? <span className="shrink-0 text-[12.5px] text-warn">offen</span> : null}
                </button>
              </li>
            ))}
          </ul>
          {zeilen.length === 0 ? <p className="m-0 text-muted">{text ? "Kein Mieter passt zur Suche." : "In diesem Monat läuft kein Mietvertrag."}</p> : null}
          <p className="m-0 text-[12.5px] text-muted">Zahlungen beendeter Verträge buchst du unter „Mieten“ im passenden Monat.</p>
        </div>
      )}
    </Dialog>
  );
}

const ZIELE: { typ: ZielTyp; titel: string; kategorie: string }[] = [
  { typ: "mietvertrag", titel: "Mietvertrag", kategorie: "mietvertrag" },
  { typ: "einheit", titel: "Einheit", kategorie: "sonstiges" },
  { typ: "immobilie", titel: "Objekt", kategorie: "sonstiges" },
  { typ: "erwerb", titel: "Erwerb", kategorie: "kaufvertrag" },
];

function DokumentAblegen({ schliessen }: { schliessen: () => void }) {
  const vertraege = useVertraege();
  const mieter = useMieter();
  const einheiten = useEinheiten();
  const immobilien = useImmobilien();
  const erwerbe = useErwerbe();
  const [typ, setTyp] = useState<ZielTyp>("mietvertrag");
  const [id, setId] = useState("");
  const ziel = ZIELE.find((z) => z.typ === typ)!;
  const eintraege = useMemo(() => {
    const ort = (einheitId: number) => {
      const e = einheiten.data?.find((x) => x.id === einheitId);
      return `${immobilien.data?.find((i) => i.id === e?.immobilie_id)?.name ?? "–"} · ${einheitName(e)}`;
    };
    const liste = typ === "mietvertrag" ? vertraege.data?.map((v) => ({ id: v.id, name: `${parteienTextVertrag(v, heute(), mieter.data)} · ${ort(v.einheit_id)}` }))
      : typ === "einheit" ? einheiten.data?.map((e) => ({ id: e.id, name: ort(e.id) }))
      : typ === "immobilie" ? immobilien.data?.map((i) => ({ id: i.id, name: i.name }))
      : erwerbe.data?.map((e) => ({ id: e.id, name: erwerbName(e) }));
    return [...(liste ?? [])].sort((a, b) => a.name.localeCompare(b.name, "de", { numeric: true }));
  }, [typ, vertraege.data, mieter.data, einheiten.data, immobilien.data, erwerbe.data]);
  return (
    <Dialog offen breit titel="Dokument ablegen" beiSchliessen={schliessen}>
      <div className="flex flex-col gap-4">
        <div className="grid gap-3 sm:grid-cols-[180px_minmax(0,1fr)]">
          <Feld label="Gehört zu">
            <Auswahl value={typ} onChange={(e) => { setTyp(e.target.value as ZielTyp); setId(""); }}>
              {ZIELE.map((z) => <option key={z.typ} value={z.typ}>{z.titel}</option>)}
            </Auswahl>
          </Feld>
          <Feld label={ziel.titel}>
            <Auswahl value={id} onChange={(e) => setId(e.target.value)}>
              <option value="">Bitte wählen</option>
              {eintraege.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
            </Auswahl>
          </Feld>
        </div>
        {id ? <DokumenteBereich key={`${typ}-${id}`} typ={typ} id={Number(id)} vorschlagKategorie={ziel.kategorie} /> : null}
      </div>
    </Dialog>
  );
}
