import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, auspacken } from "../api/client";
import type { Schemas } from "../api/client";
import { BetragEingabe, Button, Datum, Dialog, Eingabe, FehlerAnzeige, Feld, Hinweis, Laden, Panel, Tabelle, formatDatum } from "../design";
import type { Spalte } from "../design";
import { BASISZINSQUELLEN } from "../lib/mahnwesen";
import { parseProzent } from "../lib/zahlen";

type Satz = Schemas["BasiszinsAnsicht"];
const prozent = (wert: string) => Number(wert).toLocaleString("de-DE", { minimumFractionDigits: 2, maximumFractionDigits: 4 });

export function BasiszinssatzBereich() {
  const qc = useQueryClient();
  const saetze = useQuery({
    queryKey: ["basiszinssaetze"],
    queryFn: () => auspacken(api.GET("/zinsen/basiszins")),
  });
  const [beginn, setBeginn] = useState("");
  const [satz, setSatz] = useState("");
  const [loeschdatum, setLoeschdatum] = useState<string | null>(null);
  const aktualisieren = () => {
    void qc.invalidateQueries({ queryKey: ["basiszinssaetze"] });
    void qc.invalidateQueries({ queryKey: ["forderungsaufstellung"] });
  };
  const speichern = useMutation({
    mutationFn: () => {
      const wert = parseProzent(satz);
      if (wert === null) throw new Error("Bitte einen gültigen Prozentsatz eingeben.");
      return auspacken(api.POST("/zinsen/basiszins", { body: { gueltig_ab: beginn, satz: wert } }));
    },
    onSuccess: () => { aktualisieren(); setBeginn(""); setSatz(""); },
  });
  const abruf = useMutation({ mutationFn: () => auspacken(api.POST("/zinsen/basiszins/abrufen")), onSuccess: aktualisieren });
  const loeschen = useMutation({
    mutationFn: (gueltig_ab: string) => auspacken(api.DELETE("/zinsen/basiszins/{gueltig_ab}", { params: { path: { gueltig_ab } } })),
    onSuccess: () => { aktualisieren(); setLoeschdatum(null); },
  });
  const spalten: Spalte<Satz>[] = [
    { kopf: "Gültig ab", breite: "8rem", zelle: (s) => <Datum iso={s.gueltig_ab} /> },
    { kopf: "Satz", breite: "7rem", rechts: true, zelle: (s) => `${prozent(s.satz)} %` },
    { kopf: "Quelle", breite: "minmax(10rem, 1fr)", zelle: (s) => BASISZINSQUELLEN[s.quelle] },
    { kopf: "Aktionen", breite: "10rem", zelle: (s) => <div className="flex justify-end gap-1">
      <Button groesse="klein" variante="leise" aria-label={`Satz ab ${formatDatum(s.gueltig_ab)} bearbeiten`} onClick={() => {
        setBeginn(s.gueltig_ab);
        setSatz(prozent(s.satz));
      }}>Bearbeiten</Button>
      {s.quelle === "manuell" && <Button groesse="klein" variante="leise" onClick={() => {
        loeschen.reset();
        setLoeschdatum(s.gueltig_ab);
      }}>Löschen</Button>}
    </div> },
  ];
  return <Panel titel="Basiszinssatz" aktionen={
    <Button groesse="klein" onClick={() => abruf.mutate()} disabled={abruf.isPending}>Bei der Bundesbank abrufen</Button>
  }>
    <div className="grid gap-3 px-4 pb-4">
      <p className="m-0 text-sm text-muted">Der Abruf kontaktiert die Deutsche Bundesbank. Manuell erfasste Sätze bleiben erhalten.</p>
      {abruf.isError && <FehlerAnzeige fehler={abruf.error} titel="Abruf fehlgeschlagen" />}
      {abruf.data && <Hinweis art="info" titel={`${abruf.data.uebernommen} Halbjahressätze übernommen`}>
        {abruf.data.abweichungen.length > 0 && <ul className="my-1 pl-5">
          {abruf.data.abweichungen.map(a => <li key={a.gueltig_ab}>{formatDatum(a.gueltig_ab)} · {prozent(a.vorhanden)} % → {prozent(a.bundesbank)} % · {a.uebernommen ? "übernommen" : "manueller Satz beibehalten"}</li>)}
        </ul>}
      </Hinweis>}
      <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); speichern.mutate(); }}>
        <Feld label="Gültig ab" hinweis="1. Januar oder 1. Juli">
          <Eingabe type="date" required value={beginn} onChange={(e) => setBeginn(e.target.value)} />
        </Feld>
        <Feld label="Basiszinssatz (%)" hinweis="Negative Sätze sind möglich">
          <BetragEingabe value={satz} required onChange={(e) => setSatz(e.target.value)} />
        </Feld>
        <Button type="submit" variante="primaer" disabled={speichern.isPending}>Manuell speichern</Button>
      </form>
      {speichern.isError && <FehlerAnzeige fehler={speichern.error} titel="Basiszinssatz konnte nicht gespeichert werden" />}
      {saetze.isPending ? <Laden /> : saetze.isError ?
        <FehlerAnzeige fehler={saetze.error} erneut={() => void saetze.refetch()} /> :
        <Tabelle spalten={spalten} zeilen={[...saetze.data].reverse()} schluessel={(a) => a.gueltig_ab} leer="Keine Basiszinssätze gespeichert." />}
    </div>
    {loeschdatum && <Dialog offen titel="Manuellen Basiszinssatz löschen?" beiSchliessen={() => setLoeschdatum(null)}
      schliessenGesperrt={loeschen.isPending} aktionen={<>
        <Button onClick={() => setLoeschdatum(null)} disabled={loeschen.isPending}>Abbrechen</Button>
        <Button variante="gefahr" onClick={() => loeschen.mutate(loeschdatum)} disabled={loeschen.isPending}>Löschen</Button>
      </>}>
      <p>Der manuelle Satz ab <Datum iso={loeschdatum} /> wird gelöscht.</p>
      {loeschen.isError && <FehlerAnzeige fehler={loeschen.error} />}
    </Dialog>}
  </Panel>;
}
