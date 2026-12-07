// Zinsbescheinigung für private Darlehen (04.12.2026): Jahr wählen, Vorschau der Werte und Hinweise,
// Darlehensnehmer prüfen bzw. ändern, PDF herunterladen oder als Dokument ablegen. Offene Hinweise
// erscheinen nicht im PDF; vorher wird mit „Trotzdem erstellen?“ bestätigt.
import { useState } from "react";
import { Auswahl, Betrag, Button, Datum, Dialog, Eingabe, FehlerAnzeige, Feld, Hinweis, Laden, Tabelle } from "../design";
import type { Spalte } from "../design";
import { useZinsbescheinigung, useZinsbescheinigungAblegen, zinsbescheinigungPdfHerunterladen } from "../api/finanzierung";
import type { Zinsbescheinigung } from "../api/finanzierung";

export function ZinsbescheinigungBlock({ id }: { id: number }) {
  const aktuell = new Date().getFullYear();
  const [jahr, setJahr] = useState(aktuell);
  const [nehmer, setNehmer] = useState("");
  const [nehmerGesetzt, setNehmerGesetzt] = useState(false);
  const [trotzdem, setTrotzdem] = useState<null | "pdf" | "ablegen">(null);
  const v = useZinsbescheinigung(id, jahr);
  const ablegen = useZinsbescheinigungAblegen();
  const daten = v.data;
  const name = nehmerGesetzt ? nehmer : (daten?.darlehensnehmer.name ?? "");
  const hatHinweise = (daten?.hinweise.length ?? 0) > 0;

  const aktion = (art: "pdf" | "ablegen", uebersprungen = false) => {
    if (hatHinweise && !uebersprungen) {
      setTrotzdem(art);
      return;
    }
    if (art === "pdf") {
      void zinsbescheinigungPdfHerunterladen(id, jahr, name.trim() || undefined).catch(() => undefined);
    } else {
      void ablegen.mutateAsync({ id, jahr, darlehensnehmer: name.trim() || undefined }).catch(() => undefined);
    }
  };

  return (
    <section aria-label="Zinsbescheinigung" className="flex flex-col gap-2">
      <h3 className="m-0 text-[13px] font-semibold">Zinsbescheinigung</h3>
      <p className="m-0 text-[13px] text-muted">
        Jahresbescheinigung der gezahlten Darlehenszinsen für den privaten Darlehensgeber (keine Aussage zum Steuersatz).
      </p>
      <Auswahl aria-label="Jahr der Zinsbescheinigung" value={jahr} onChange={(e) => { setJahr(Number(e.target.value)); setNehmer(""); setNehmerGesetzt(false); }} className="h-9 w-24">
        {[0, 1, 2, 3, 4, 5].map((n) => <option key={n} value={aktuell - n}>{aktuell - n}</option>)}
      </Auswahl>
      {v.isPending ? <Laden /> : v.isError ? <FehlerAnzeige fehler={v.error} erneut={() => v.refetch()} /> : daten ? (
        <Vorschau daten={daten} name={name} setName={(n) => { setNehmer(n); setNehmerGesetzt(true); }} />
      ) : null}
      {daten?.hinweise.map((h) => <Hinweis key={h} art="warnung">{h}</Hinweis>)}
      {daten ? (
        <div className="flex flex-wrap gap-2">
          <Button groesse="klein" variante="sekundaer" disabled={v.isPending} onClick={() => aktion("pdf")}>PDF herunterladen</Button>
          <Button groesse="klein" disabled={ablegen.isPending} onClick={() => aktion("ablegen")}>Als Dokument ablegen</Button>
        </div>
      ) : null}
      {ablegen.isError ? <Hinweis art="fehler">{ablegen.error.message}</Hinweis> : null}
      {ablegen.isSuccess ? <Hinweis art="erfolg">PDF als Dokument am Darlehen abgelegt.</Hinweis> : null}
      {trotzdem ? (
        <Dialog offen titel="Trotzdem erstellen?" beiSchliessen={() => setTrotzdem(null)}>
          <div className="flex flex-col gap-3">
            <p className="m-0 text-sm">Es gibt offene Hinweise zur Bescheinigung:</p>
            <ul className="m-0 flex list-none flex-col gap-1 p-0 text-sm">
              {daten?.hinweise.map((h) => <li key={h}>{h}</li>)}
            </ul>
            <p className="m-0 text-sm text-muted">Die Hinweise erscheinen nicht im PDF.</p>
            <div className="flex justify-end gap-2">
              <Button groesse="klein" variante="leise" onClick={() => setTrotzdem(null)}>Abbrechen</Button>
              <Button groesse="klein" variante="primaer" onClick={() => { const art = trotzdem; setTrotzdem(null); if (art) aktion(art, true); }}>Trotzdem erstellen</Button>
            </div>
          </div>
        </Dialog>
      ) : null}
    </section>
  );
}

function Vorschau({ daten, name, setName }: { daten: Zinsbescheinigung; name: string; setName: (n: string) => void }) {
  const z = daten.zahlungen;
  const zahlSpalten: Spalte<Zinsbescheinigung["zahlungen"][number]>[] = [
    { kopf: "Datum", breite: "minmax(90px, 1fr)", zelle: (x) => <Datum iso={x.datum} /> },
    { kopf: "Betrag", breite: "minmax(90px, 1fr)", rechts: true, zelle: (x) => <Betrag wert={x.betrag} /> },
    { kopf: "Zinsen", breite: "minmax(90px, 1fr)", rechts: true, zelle: (x) => (x.zinsen === null || x.zinsen === undefined ? "–" : <Betrag wert={x.zinsen} />) },
    { kopf: "Tilgung", breite: "minmax(90px, 1fr)", rechts: true, zelle: (x) => (x.tilgung === null || x.tilgung === undefined ? "–" : <Betrag wert={x.tilgung} />) },
  ];
  return (
    <div className="flex flex-col gap-2 rounded-md border border-line p-3 text-sm">
      <div className="grid grid-cols-[repeat(auto-fit,minmax(150px,1fr))] gap-2">
        <div className="flex flex-col"><span className="text-[12px] text-muted">Darlehensgeber</span><span>{daten.darlehensgeber.name}{daten.darlehensgeber.anschrift ? ` · ${daten.darlehensgeber.anschrift.replace(/\n/g, ", ")}` : ""}</span></div>
        <div className="flex flex-col"><span className="text-[12px] text-muted">Objekt</span><span>{daten.objekt.name}</span></div>
        <div className="flex flex-col"><span className="text-[12px] text-muted">Vertragsdatum</span><Datum iso={daten.vertragsdatum} /></div>
        <div className="flex flex-col"><span className="text-[12px] text-muted">Darlehensbetrag</span><Betrag wert={daten.darlehensbetrag} waehrung /></div>
        <div className="flex flex-col"><span className="text-[12px] text-muted">Zinssatz</span><span>{daten.zinssatz !== null && daten.zinssatz !== undefined ? `${String(daten.zinssatz).replace(".", ",")} % p. a.` : "–"}</span></div>
      </div>
      <Feld label={`Darlehensnehmer (laut Zuordnung zum ${daten.darlehensnehmer.stichtag ? new Date(daten.darlehensnehmer.stichtag + "T00:00:00").toLocaleDateString("de-DE") : "–"})`} hinweis="überschreibbar">
        <Eingabe value={name} onChange={(e) => setName(e.target.value)} />
      </Feld>
      {daten.darlehensnehmer.anschrift ? <p className="m-0 text-[12.5px] text-muted">Anschrift: {daten.darlehensnehmer.anschrift.replace(/\n/g, ", ")}</p> : null}
      <div className="grid grid-cols-[repeat(auto-fit,minmax(150px,1fr))] gap-2">
        <div className="flex flex-col"><span className="text-[12px] text-muted">Zinsen {daten.jahr}</span><Betrag wert={daten.summe_zinsen} waehrung /></div>
        <div className="flex flex-col"><span className="text-[12px] text-muted">Tilgung {daten.jahr}</span><Betrag wert={daten.summe_tilgung} waehrung /></div>
        <div className="flex flex-col"><span className="text-[12px] text-muted">Zahlungen gesamt</span><Betrag wert={daten.summe_zahlungen} waehrung /></div>
        <div className="flex flex-col"><span className="text-[12px] text-muted">Restschuld 01.01. ({daten.restschuld_01_01.quelle})</span><Betrag wert={daten.restschuld_01_01.wert} /></div>
        <div className="flex flex-col"><span className="text-[12px] text-muted">Restschuld 31.12. ({daten.restschuld_31_12.quelle})</span><Betrag wert={daten.restschuld_31_12.wert} /></div>
      </div>
      {z.length ? <Tabelle spalten={zahlSpalten} zeilen={z} schluessel={(x) => `${x.datum}-${x.betrag}`} mindestbreite={380} /> : <p className="m-0 text-[13px] text-muted">Keine Zahlungen in {daten.jahr} erfasst.</p>}
    </div>
  );
}
