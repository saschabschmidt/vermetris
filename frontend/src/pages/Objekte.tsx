// Objekte: Liste, Anlegen, Löschen, Bankbericht (Plan-Schritt 2.4, ersetzt ImmobilienList).
import { useState } from "react";
import { Link } from "react-router-dom";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import {
  Auswahl,
  Betrag,
  Button,
  Datum,
  Dialog,
  Eingabe,
  FehlerAnzeige,
  Feld,
  Hinweis,
  Laden,
  Leer,
  Panel,
  SeitenKopf,
  Tabelle,
} from "../design";
import type { Spalte } from "../design";
import { BUNDESLAENDER, bankberichtUrl, useEinheiten, useImmobilieAnlegen, useImmobilieLoeschen, useImmobilien } from "../api/stammdaten";
import type { Immobilie } from "../api/stammdaten";
import { usePortfolioKpis } from "../api/portfolio";

const schema = z.object({
  name: z.string().trim().min(1, "Bitte einen Namen eingeben"),
  adresse: z.string().trim().min(1, "Bitte eine Adresse eingeben"),
  bundesland: z.string(),
  flurstueck: z.string().trim().max(300, "Höchstens 300 Zeichen"),
});
type Formular = z.infer<typeof schema>;

export default function Objekte() {
  const immobilien = useImmobilien();
  const einheiten = useEinheiten();
  const loeschen = useImmobilieLoeschen();
  const [neuOffen, setNeuOffen] = useState(false);
  const [zuLoeschen, setZuLoeschen] = useState<Immobilie | null>(null);

  const kpis = usePortfolioKpis();
  const kauf = (id: number) => kpis.data?.pro_objekt.find((o) => o.immobilie_id === id);
  const anzahlEinheiten = (id: number) => einheiten.data?.filter((e) => e.immobilie_id === id).length ?? 0;

  const spalten: Spalte<Immobilie>[] = [
    {
      kopf: "Objekt",
      breite: "minmax(220px, 2.4fr)",
      zelle: (i) => (
        <Link to={`/objekte/${i.id}`} className="flex flex-col text-ink no-underline hover:underline">
          <span className="font-semibold">{i.name}</span>
          <span className="text-[12.5px] text-muted">{i.adresse}</span>
        </Link>
      ),
    },
    { kopf: "Einheiten", breite: "minmax(80px, 0.8fr)", rechts: true, zelle: (i) => <span className="font-mono tabular-nums">{anzahlEinheiten(i.id)}</span> },
    { kopf: "Erster Erwerb", breite: "minmax(110px, 1fr)", zelle: (i) => <Datum iso={kauf(i.id)?.erstes_kaufdatum} /> },
    {
      kopf: "Kaufpreis",
      breite: "minmax(130px, 1fr)",
      rechts: true,
      zelle: (i) => {
        const k = kauf(i.id);
        return k && k.kaufpreis_summe === null && k.hinweise.length ? (
          <span className="text-[13px] text-note" title={k.hinweise.join(" ")}>Aufteilung fehlt</span>
        ) : (
          <Betrag wert={k?.kaufpreis_summe} waehrung />
        );
      },
    },
    {
      kopf: "Aktionen",
      breite: "minmax(170px, 1.2fr)",
      rechts: true,
      zelle: (i) => (
        <span className="flex justify-end gap-1">
          <a href={bankberichtUrl(i.id)} target="_blank" rel="noreferrer" className="inline-flex h-8 items-center rounded-lg border border-line px-3 text-[13px] text-ink no-underline hover:bg-raised">
            Bankbericht (PDF)
          </a>
          <Button groesse="klein" variante="leise" aria-label={`${i.name} löschen`} onClick={() => setZuLoeschen(i)}>Löschen</Button>
        </span>
      ),
    },
  ];

  return (
    <>
      <SeitenKopf
        titel="Objekte"
        unter={immobilien.data ? `${immobilien.data.length} Objekte` : undefined}
        aktionen={
          <span className="flex gap-2">
            <Link to="/erwerbe/neu" className="inline-flex h-10 items-center rounded-lg border border-line px-4 text-sm text-ink no-underline hover:bg-raised">Erwerb erfassen</Link>
            <Button variante="primaer" onClick={() => setNeuOffen(true)}>Objekt anlegen</Button>
          </span>
        }
      />
      <Panel>
        {immobilien.isPending ? (
          <Laden />
        ) : immobilien.isError ? (
          <FehlerAnzeige fehler={immobilien.error} erneut={() => immobilien.refetch()} />
        ) : immobilien.data.length === 0 ? (
          <Leer titel="Noch keine Objekte" aktion={<Button variante="primaer" onClick={() => setNeuOffen(true)}>Erstes Objekt anlegen</Button>}>
            Ein Objekt ist ein Haus oder eine Anlage; darin legst du Wohnungen und Stellplätze an.
          </Leer>
        ) : (
          <Tabelle spalten={spalten} zeilen={immobilien.data} schluessel={(i) => i.id} mindestbreite={760} />
        )}
      </Panel>

      <NeuesObjekt offen={neuOffen} schliessen={() => setNeuOffen(false)} />

      <Dialog
        offen={zuLoeschen !== null}
        titel="Objekt löschen?"
        beiSchliessen={() => {
          setZuLoeschen(null);
          loeschen.reset();
        }}
        aktionen={
          <>
            <Button variante="leise" onClick={() => setZuLoeschen(null)}>Abbrechen</Button>
            <Button
              variante="gefahr"
              disabled={loeschen.isPending}
              onClick={async () => {
                if (!zuLoeschen) return;
                try {
                  await loeschen.mutateAsync(zuLoeschen.id);
                  setZuLoeschen(null);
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
        <p className="m-0">„{zuLoeschen?.name}“ wird gelöscht. Das geht nur, wenn keine Einheiten, Darlehen oder anderen Daten mehr daran hängen.</p>
        {loeschen.isError ? <div className="mt-3"><Hinweis art="fehler">{loeschen.error.message}</Hinweis></div> : null}
      </Dialog>
    </>
  );
}

function NeuesObjekt({ offen, schliessen }: { offen: boolean; schliessen: () => void }) {
  const anlegen = useImmobilieAnlegen();
  const { register, handleSubmit, formState, reset } = useForm<Formular>({
    resolver: zodResolver(schema),
    defaultValues: { name: "", adresse: "", bundesland: "", flurstueck: "" },
  });
  const zu = () => {
    reset();
    anlegen.reset();
    schliessen();
  };
  const absenden = handleSubmit(async (w) => {
    await anlegen.mutateAsync({
      name: w.name.trim(),
      adresse: w.adresse.trim(),
      bundesland: w.bundesland || null,
      flurstueck: w.flurstueck || null,
    });
    zu();
  });
  const f = formState.errors;
  return (
    <Dialog offen={offen} titel="Objekt anlegen" beiSchliessen={zu}>
      <form onSubmit={absenden} noValidate className="flex flex-col gap-3">
        <Feld label="Name" fehler={f.name?.message}><Eingabe {...register("name")} placeholder="z. B. Lindenhof 12" aria-invalid={!!f.name} /></Feld>
        <Feld label="Adresse" fehler={f.adresse?.message}><Eingabe {...register("adresse")} placeholder="Straße, PLZ Ort" aria-invalid={!!f.adresse} /></Feld>
        <div className="grid grid-cols-2 gap-3">
          <Feld label="Bundesland" hinweis="für Feiertage bei der Fälligkeit">
            <Auswahl {...register("bundesland")}>
              <option value="">nicht angegeben</option>
              {BUNDESLAENDER.map(([k, n]) => <option key={k} value={k}>{n}</option>)}
            </Auswahl>
          </Feld>
          <Feld label="Flurstück" hinweis="optional, z. B. Gemarkung, Flur, Flurstück" fehler={f.flurstueck?.message}><Eingabe {...register("flurstueck")} /></Feld>
        </div>
        <p className="m-0 text-[12.5px] text-muted">Kaufdaten erfasst du danach am Objekt als Erwerb, das Eigentum je Einheit. Ob finanziert ist, ergibt sich aus den Darlehen.</p>
        {anlegen.isError ? <Hinweis art="fehler" titel="Speichern nicht möglich">{anlegen.error.message}</Hinweis> : null}
        <div className="flex justify-end gap-2">
          <Button variante="leise" onClick={zu}>Abbrechen</Button>
          <Button type="submit" variante="primaer" disabled={formState.isSubmitting}>Anlegen</Button>
        </div>
      </form>
    </Dialog>
  );
}
