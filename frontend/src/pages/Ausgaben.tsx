// Ausgaben und Rechnungen
import { useSearchParams } from "react-router-dom";
import { useState } from "react";
import { Auswahl, Betrag, Button, Datum, Dialog, Eingabe, FehlerAnzeige, Feld, Hinweis, Laden, Leer, Panel, SeitenKopf, StatusAnzeige, Tabelle, formatEUR } from "../design";
import type { Spalte } from "../design";
import { useAusgabe, useAusgabeLoeschen, useAusgaben, useKategorieAnlegen, useKategorien } from "../api/ausgaben";
import { useAusgabengruppen } from "../api/ausgabengruppen";
import type { Ausgabe } from "../api/ausgaben";
import { einheitName, useEinheiten, useImmobilien } from "../api/stammdaten";
import { AusgabengruppeDialog } from "../components/AusgabengruppeDialog";
import { AusgabeDialog } from "../components/AusgabeDialog";
import { GrundsteuerbescheidDialog, Grundsteuerbescheide } from "../components/Grundsteuerbescheid";
import { SeitenReiter } from "../components/SeitenReiter";
import { WiederkehrendeKosten } from "../components/Wiederkehrend";

export default function Ausgaben() {
  const [suche, setzen] = useSearchParams();
  const ausgabeId = Number(suche.get("ausgabe"));
  const verlinkteAusgabe = useAusgabe(ausgabeId);
  const linkSchliessen = () => setzen(vorher => {
    const neu = new URLSearchParams(vorher);
    neu.delete("ausgabe");
    return neu;
  }, { replace: true });
  const [objekt, setObjekt] = useState("");
  const [nurOffen, setNurOffen] = useState(false);
  const ausgaben = useAusgaben({ ...(objekt ? { immobilie_id: Number(objekt) } : {}), ...(nurOffen ? { offen: true } : {}) });
  const immobilien = useImmobilien();
  const einheiten = useEinheiten();
  const gruppen = useAusgabengruppen();
  const gruppenNamen = new Map(gruppen.data?.map((g) => [g.id, g.bezeichnung]));
  const kategorien = useKategorien();
  const loeschen = useAusgabeLoeschen();
  const [gruppe, setGruppe] = useState<number | "neu" | null>(null);
  const [dialog, setDialog] = useState<Ausgabe | "neu" | null>(null);
  const [zuLoeschen, setZuLoeschen] = useState<Ausgabe | null>(null);
  const [katOffen, setKatOffen] = useState(false);
  const [bescheid, setBescheid] = useState<number | null>(null);

  const katName = (k: string) => kategorien.data?.grund.find((g) => g.schluessel === k)?.name ?? k;
  const spalten: Spalte<Ausgabe>[] = [
    { kopf: "Datum", breite: "minmax(100px, 0.9fr)", zelle: (a) => <Datum iso={a.datum} /> },
    {
      kopf: "Lieferant · Kategorie",
      breite: "minmax(220px, 2.2fr)",
      zelle: (a) => (
        <button type="button" onClick={() => a.grundsteuerbescheid_id ? setBescheid(a.grundsteuerbescheid_id) : a.gruppe_id ? setGruppe(a.gruppe_id) : setDialog(a)} className="flex flex-col items-start bg-transparent p-0 text-left text-ink">
          <span className="font-semibold">{a.gruppe_id ? gruppenNamen.get(a.gruppe_id) ?? "Ausgabengruppe" : a.lieferant || "ohne Lieferant"}</span>
          {a.gruppe_id && <span className="text-[12.5px] text-muted">Verknüpfte Ausgabe · {einheitName(einheiten.data?.find((e) => e.id === a.einheit_id))}</span>}
          <span className="text-[12.5px] text-muted">{a.positionen.map((p) => katName(p.kategorie)).join(", ")}</span>
        </button>
      ),
    },
    {
      kopf: "Objekt · Einheit",
      breite: "minmax(160px, 1.4fr)",
      zelle: (a) => (
        <span className="flex flex-col">
          <span>{immobilien.data?.find((i) => i.id === a.immobilie_id)?.name ?? "–"}</span>
          <span className="text-[12.5px] text-muted">{a.einheit_id ? einheitName(einheiten.data?.find((e) => e.id === a.einheit_id)) : "ganzes Objekt"}</span>
        </span>
      ),
    },
    {
      kopf: "Betrag",
      breite: "minmax(100px, 1fr)",
      rechts: true,
      zelle: (a) => (
        <span className="flex flex-col items-end">
          <Betrag wert={a.summe} />
          {a.skonto ? <span className="text-[12px] text-muted">inkl. Skonto {formatEUR(a.skonto)}</span> : null}
        </span>
      ),
    },
    {
      kopf: "Bezahlt",
      breite: "minmax(120px, 1fr)",
      zelle: (a) => (a.bezahlt_am ? <StatusAnzeige status="bezahlt"><Datum iso={a.bezahlt_am} /></StatusAnzeige> : <StatusAnzeige status="offen" />),
    },
    {
      kopf: "",
      breite: "minmax(80px, 0.6fr)",
      rechts: true,
      zelle: (a) => a.gruppe_id || a.grundsteuerbescheid_id ? null : <Button groesse="klein" variante="leise" aria-label="Ausgabe löschen" onClick={() => setZuLoeschen(a)}>Löschen</Button>,
    },
  ];

  return (
    <>
      <SeitenKopf
        titel="Ausgaben"
        unter="Rechnungen und laufende Kosten je Objekt, mit Kategorie und Umlagefähigkeit"
        aktionen={
          <>
            <Button onClick={() => setKatOffen(true)}>Eigene Kategorien</Button>
            <Button onClick={() => setGruppe("neu")}>Beleg auf Einheiten aufteilen</Button>
            <Button variante="primaer" onClick={() => setDialog("neu")}>Ausgabe erfassen</Button>
          </>
        }
      />
      <SeitenReiter label="Kosten" reiter={[{ pfad: "/ausgaben", titel: "Ausgaben" }, { pfad: "/instandhaltung", titel: "Instandhaltung" }]} />
      <Panel
        aktionen={
          <div className="flex flex-wrap items-center gap-3">
            <Auswahl aria-label="Objekt filtern" value={objekt} onChange={(e) => setObjekt(e.target.value)}>
              <option value="">Alle Objekte</option>
              {immobilien.data?.map((i) => <option key={i.id} value={i.id}>{i.name}</option>)}
            </Auswahl>
            <label className="flex items-center gap-2 text-[13px] text-muted"><input type="checkbox" checked={nurOffen} onChange={(e) => setNurOffen(e.target.checked)} /> nur offene</label>
          </div>
        }
      >
        {ausgaben.isPending ? (
          <Laden />
        ) : ausgaben.isError ? (
          <FehlerAnzeige fehler={ausgaben.error} erneut={() => ausgaben.refetch()} />
        ) : ausgaben.data.length === 0 ? (
          <Leer titel="Noch keine Ausgaben" aktion={<Button variante="primaer" onClick={() => setDialog("neu")}>Erste Ausgabe erfassen</Button>}>
            Erfasse Rechnungen, Grundsteuer, Versicherungen oder Hausgeld. Hausgeld lässt sich in umlagefähig, nicht umlagefähig und WEG-Rücklage aufteilen.
          </Leer>
        ) : (
          <Tabelle spalten={spalten} zeilen={ausgaben.data} schluessel={(a) => a.id} mindestbreite={760} />
        )}
      </Panel>

      <Grundsteuerbescheide objektId={Number(objekt)} oeffnen={setBescheid} />
      <WiederkehrendeKosten />
      {bescheid !== null && <GrundsteuerbescheidDialog id={bescheid} schliessen={() => setBescheid(null)} />}

      {ausgabeId > 0 && (verlinkteAusgabe.data
        ? <AusgabeDialog key={ausgabeId} ausgabe={verlinkteAusgabe.data} schliessen={linkSchliessen} />
        : <Dialog offen titel="Verknüpfte Ausgabe" beiSchliessen={linkSchliessen}>
          {verlinkteAusgabe.isError ? <FehlerAnzeige fehler={verlinkteAusgabe.error} /> : <Laden />}
        </Dialog>)}
      {dialog ? <AusgabeDialog ausgabe={dialog === "neu" ? undefined : dialog} vorlage={dialog === "neu" && objekt ? { immobilie_id: Number(objekt) } : undefined} schliessen={() => setDialog(null)} /> : null}
      {gruppe !== null && <AusgabengruppeDialog art="ausgabe" id={gruppe === "neu" ? undefined : gruppe} schliessen={() => setGruppe(null)} />}
      {katOffen ? <EigeneKategorien schliessen={() => setKatOffen(false)} /> : null}
      <Dialog
        offen={zuLoeschen !== null}
        titel="Ausgabe löschen?"
        beiSchliessen={() => setZuLoeschen(null)}
        aktionen={
          <>
            <Button variante="leise" onClick={() => setZuLoeschen(null)}>Abbrechen</Button>
            <Button variante="gefahr" onClick={async () => { if (zuLoeschen) await loeschen.mutateAsync(zuLoeschen.id).catch(() => undefined); setZuLoeschen(null); }}>Löschen</Button>
          </>
        }
      >
        Die Ausgabe von {zuLoeschen?.lieferant || "ohne Lieferant"} wird gelöscht. Ein verknüpfter Beleg bleibt in den Dokumenten erhalten.
      </Dialog>
    </>
  );
}

function EigeneKategorien({ schliessen }: { schliessen: () => void }) {
  const kategorien = useKategorien();
  const anlegen = useKategorieAnlegen();
  const [grund, setGrund] = useState("instandhaltung");
  const [name, setName] = useState("");
  return (
    <Dialog offen titel="Eigene Kategorien" beiSchliessen={schliessen}>
      <div className="flex flex-col gap-3">
        <p className="m-0 text-[12.5px] text-muted">Eigene Unterkategorien hängen an einer festen Grundkategorie und übernehmen deren Umlagefähigkeit und steuerliche Zuordnung.</p>
        <ul className="m-0 list-none p-0 text-sm">
          {kategorien.data?.eigene.map((k) => (
            <li key={k.id} className="border-t border-line-soft py-1.5">{k.name} <span className="text-muted">· {kategorien.data.grund.find((g) => g.schluessel === k.grundkategorie)?.name}</span></li>
          ))}
        </ul>
        <div className="flex flex-wrap items-end gap-2">
          <Feld label="Grundkategorie">
            <Auswahl value={grund} onChange={(e) => setGrund(e.target.value)}>
              {kategorien.data?.grund.map((g) => <option key={g.schluessel} value={g.schluessel}>{g.name}</option>)}
            </Auswahl>
          </Feld>
          <Feld label="Name"><Eingabe value={name} onChange={(e) => setName(e.target.value)} placeholder="z. B. Heizungswartung" /></Feld>
          <Button variante="primaer" disabled={!name.trim()} onClick={async () => { await anlegen.mutateAsync({ grundkategorie: grund, name: name.trim() }).catch(() => undefined); setName(""); }}>Anlegen</Button>
        </div>
        {anlegen.isError ? <Hinweis art="fehler">{anlegen.error.message}</Hinweis> : null}
        <div className="flex justify-end"><Button onClick={schliessen}>Fertig</Button></div>
      </div>
    </Dialog>
  );
}
