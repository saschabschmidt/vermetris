// Maßnahme anlegen, auf der Seite Instandhaltung und über „Erfassen“ im Menü.
import { useState } from "react";
import { Auswahl, BetragEingabe, Button, Dialog, Eingabe, Feld, Hinweis } from "../design";
import { useMassnahmeAnlegen } from "../api/bewirtschaftung";
import { useEinheiten, useImmobilien } from "../api/stammdaten";
import { heute, parseBetrag } from "../lib/zahlen";
import { KostenbezugWahl } from "./KostenbezugWahl";
import { bezugEinheit, bezugVorgabe } from "../lib/kostenbezug";

export function MassnahmeNeu({ schliessen }: { schliessen: () => void }) {
  const immobilien = useImmobilien();
  const einheiten = useEinheiten();
  const anlegen = useMassnahmeAnlegen();
  const [w, setW] = useState({ titel: "", immobilie_id: "", bezug: "", gemeldet_am: heute(), dienstleister: "", budget: "", beschreibung: "" });
  const objektEinheiten = einheiten.data?.filter((x) => String(x.immobilie_id) === w.immobilie_id);
  const bezug = w.bezug || bezugVorgabe(objektEinheiten);
  return (
    <Dialog offen titel="Maßnahme anlegen" beiSchliessen={schliessen}>
      <form aria-label="Maßnahme anlegen" className="flex flex-col gap-3" onSubmit={async (e) => {
        e.preventDefault();
        await anlegen.mutateAsync({ titel: w.titel.trim(), immobilie_id: Number(w.immobilie_id), einheit_id: bezugEinheit(bezug), gemeldet_am: w.gemeldet_am,
          dienstleister: w.dienstleister.trim() || null, budget: parseBetrag(w.budget), beschreibung: w.beschreibung.trim() || null, status: "gemeldet" }).then(schliessen).catch(() => undefined);
      }}>
        <div className="grid grid-cols-2 gap-3">
          <Feld label="Titel"><Eingabe value={w.titel} onChange={(e) => setW({ ...w, titel: e.target.value })} placeholder="z. B. Wasserschaden Bad" /></Feld>
          <Feld label="Gemeldet am"><Eingabe type="date" value={w.gemeldet_am} onChange={(e) => setW({ ...w, gemeldet_am: e.target.value })} /></Feld>
          <Feld label="Objekt">
            <Auswahl value={w.immobilie_id} onChange={(e) => setW({ ...w, immobilie_id: e.target.value, bezug: "" })}>
              <option value="">Bitte wählen</option>
              {immobilien.data?.map((i) => <option key={i.id} value={i.id}>{i.name}</option>)}
            </Auswahl>
          </Feld>
          <KostenbezugWahl einheiten={objektEinheiten ?? []} wert={bezug} setzen={(wert) => setW({ ...w, bezug: wert })} gesperrt={!w.immobilie_id} />
          <Feld label="Dienstleister" hinweis="optional"><Eingabe value={w.dienstleister} onChange={(e) => setW({ ...w, dienstleister: e.target.value })} /></Feld>
          <Feld label="Budget (€)" hinweis="bei größeren Maßnahmen"><BetragEingabe value={w.budget} onChange={(e) => setW({ ...w, budget: e.target.value })} placeholder="optional" /></Feld>
        </div>
        <Feld label="Beschreibung" hinweis="optional"><Eingabe value={w.beschreibung} onChange={(e) => setW({ ...w, beschreibung: e.target.value })} /></Feld>
        {anlegen.isError ? <Hinweis art="fehler">{anlegen.error.message}</Hinweis> : null}
        <div className="flex justify-end gap-2">
          <Button variante="leise" onClick={schliessen}>Abbrechen</Button>
          <Button type="submit" variante="primaer" disabled={!w.titel.trim() || !w.immobilie_id || !bezug || anlegen.isPending}>Anlegen</Button>
        </div>
      </form>
    </Dialog>
  );
}
