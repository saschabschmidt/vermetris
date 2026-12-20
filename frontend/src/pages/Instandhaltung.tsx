// Instandhaltung und Sanierung: ein Modell „Maßnahme“.
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Auswahl, Betrag, BetragEingabe, Button, Datum, Dialog, Eingabe, FehlerAnzeige, Feld, Hinweis, Laden, Leer, Panel, SeitenKopf, StatusAnzeige, Tabelle } from "../design";
import type { Spalte, Status } from "../design";
import { STATUS, useAngebotAendern, useAngebotAnlegen, useAngebotLoeschen, useMassnahmeAendern, useMassnahmeAnlegen, useMassnahmeLoeschen, useMassnahmen } from "../api/bewirtschaftung";
import type { Massnahme } from "../api/bewirtschaftung";
import { useAusgaben } from "../api/ausgaben";
import { einheitName, useEinheiten, useImmobilien } from "../api/stammdaten";
import { AusgabeDialog } from "../components/AusgabeDialog";
import { DokumenteBereich } from "../components/Dokumente";
import { MassnahmeRaeume } from "../components/MassnahmeRaeume";
import { SeitenReiter } from "../components/SeitenReiter";
import { betragAlsText, heute, parseBetrag } from "../lib/zahlen";

const STATUS_FARBE: Record<string, Status> = { gemeldet: "offen", beauftragt: "teilweise", in_arbeit: "teilweise", erledigt: "bezahlt", verworfen: "hinweis" };

export default function Instandhaltung() {
  // ?massnahme=ID öffnet eine Maßnahme direkt, etwa aus dem Grundriss der Einheit.
  const [suche] = useSearchParams();
  const vorgewaehlt = Number(suche.get("massnahme")) || null;
  const [nurOffen, setNurOffen] = useState(vorgewaehlt === null);
  const massnahmen = useMassnahmen(nurOffen ? { offen: true } : {});
  const immobilien = useImmobilien();
  const [neu, setNeu] = useState(false);
  const [offenId, setOffenId] = useState<number | null>(vorgewaehlt);
  const offen = massnahmen.data?.find((m) => m.id === offenId);

  const spalten: Spalte<Massnahme>[] = [
    {
      kopf: "Maßnahme",
      breite: "minmax(220px, 2.2fr)",
      zelle: (m) => (
        <button type="button" onClick={() => setOffenId(m.id)} className="flex flex-col items-start bg-transparent p-0 text-left text-ink">
          <span className="font-semibold">{m.titel}</span>
          <span className="text-[12.5px] text-muted">{immobilien.data?.find((i) => i.id === m.immobilie_id)?.name}{m.dienstleister ? ` · ${m.dienstleister}` : ""}</span>
        </button>
      ),
    },
    { kopf: "Gemeldet", breite: "minmax(100px, 1fr)", zelle: (m) => <Datum iso={m.gemeldet_am} /> },
    { kopf: "Budget", breite: "minmax(100px, 1fr)", rechts: true, zelle: (m) => <Betrag wert={m.budget} /> },
    { kopf: "Rechnungen", breite: "minmax(100px, 1fr)", rechts: true, zelle: (m) => <Betrag wert={m.rechnungen_summe} className={m.hinweise.length ? "text-warn" : ""} /> },
    { kopf: "Status", breite: "minmax(110px, 1fr)", zelle: (m) => <StatusAnzeige status={STATUS_FARBE[m.status] ?? "offen"}>{STATUS.find(([k]) => k === m.status)?.[1]}</StatusAnzeige> },
  ];

  return (
    <>
      <SeitenKopf titel="Instandhaltung" unter="Reparaturen und Sanierungen mit Angeboten, Rechnungen und Dokumenten" aktionen={<Button variante="primaer" onClick={() => setNeu(true)}>Maßnahme anlegen</Button>} />
      <SeitenReiter label="Kosten" reiter={[{ pfad: "/ausgaben", titel: "Ausgaben" }, { pfad: "/instandhaltung", titel: "Instandhaltung" }]} />
      <Panel aktionen={<label className="flex items-center gap-2 text-[13px] text-muted"><input type="checkbox" checked={nurOffen} onChange={(e) => setNurOffen(e.target.checked)} /> nur offene</label>}>
        {massnahmen.isPending ? <Laden /> : massnahmen.isError ? <FehlerAnzeige fehler={massnahmen.error} erneut={() => massnahmen.refetch()} /> : massnahmen.data.length === 0 ? (
          <Leer titel={nurOffen ? "Keine offenen Maßnahmen" : "Noch keine Maßnahmen"} aktion={<Button variante="primaer" onClick={() => setNeu(true)}>Maßnahme anlegen</Button>}>
            Erfasse Schäden und Reparaturen ebenso wie größere Sanierungen mit Budget und Angeboten.
          </Leer>
        ) : (
          <Tabelle spalten={spalten} zeilen={massnahmen.data} schluessel={(m) => m.id} hervorgehoben={(m) => m.id === offenId} mindestbreite={720} />
        )}
      </Panel>
      {offen ? <MassnahmeDetail massnahme={offen} schliessen={() => setOffenId(null)} /> : null}
      {neu ? <NeueMassnahme schliessen={() => setNeu(false)} /> : null}
    </>
  );
}

function NeueMassnahme({ schliessen }: { schliessen: () => void }) {
  const immobilien = useImmobilien();
  const einheiten = useEinheiten();
  const anlegen = useMassnahmeAnlegen();
  const [w, setW] = useState({ titel: "", immobilie_id: "", einheit_id: "", gemeldet_am: heute(), dienstleister: "", budget: "", beschreibung: "" });
  return (
    <Dialog offen titel="Maßnahme anlegen" beiSchliessen={schliessen}>
      <form aria-label="Maßnahme anlegen" className="flex flex-col gap-3" onSubmit={async (e) => {
        e.preventDefault();
        await anlegen.mutateAsync({ titel: w.titel.trim(), immobilie_id: Number(w.immobilie_id), einheit_id: w.einheit_id ? Number(w.einheit_id) : null, gemeldet_am: w.gemeldet_am,
          dienstleister: w.dienstleister.trim() || null, budget: parseBetrag(w.budget), beschreibung: w.beschreibung.trim() || null, status: "gemeldet" }).then(schliessen).catch(() => undefined);
      }}>
        <div className="grid grid-cols-2 gap-3">
          <Feld label="Titel"><Eingabe value={w.titel} onChange={(e) => setW({ ...w, titel: e.target.value })} placeholder="z. B. Wasserschaden Bad" /></Feld>
          <Feld label="Gemeldet am"><Eingabe type="date" value={w.gemeldet_am} onChange={(e) => setW({ ...w, gemeldet_am: e.target.value })} /></Feld>
          <Feld label="Objekt">
            <Auswahl value={w.immobilie_id} onChange={(e) => setW({ ...w, immobilie_id: e.target.value, einheit_id: "" })}>
              <option value="">Bitte wählen</option>
              {immobilien.data?.map((i) => <option key={i.id} value={i.id}>{i.name}</option>)}
            </Auswahl>
          </Feld>
          <Feld label="Einheit" hinweis="optional">
            <Auswahl value={w.einheit_id} onChange={(e) => setW({ ...w, einheit_id: e.target.value })}>
              <option value="">ganzes Objekt</option>
              {einheiten.data?.filter((x) => String(x.immobilie_id) === w.immobilie_id).map((x) => <option key={x.id} value={x.id}>{einheitName(x)}</option>)}
            </Auswahl>
          </Feld>
          <Feld label="Dienstleister" hinweis="optional"><Eingabe value={w.dienstleister} onChange={(e) => setW({ ...w, dienstleister: e.target.value })} /></Feld>
          <Feld label="Budget (€)" hinweis="bei größeren Maßnahmen"><BetragEingabe value={w.budget} onChange={(e) => setW({ ...w, budget: e.target.value })} placeholder="optional" /></Feld>
        </div>
        <Feld label="Beschreibung" hinweis="optional"><Eingabe value={w.beschreibung} onChange={(e) => setW({ ...w, beschreibung: e.target.value })} /></Feld>
        {anlegen.isError ? <Hinweis art="fehler">{anlegen.error.message}</Hinweis> : null}
        <div className="flex justify-end gap-2">
          <Button variante="leise" onClick={schliessen}>Abbrechen</Button>
          <Button type="submit" variante="primaer" disabled={!w.titel.trim() || !w.immobilie_id || anlegen.isPending}>Anlegen</Button>
        </div>
      </form>
    </Dialog>
  );
}

function MassnahmeDetail({ massnahme: m, schliessen }: { massnahme: Massnahme; schliessen: () => void }) {
  const aendern = useMassnahmeAendern();
  const loeschen = useMassnahmeLoeschen();
  const angebotNeu = useAngebotAnlegen();
  const angebotAendern = useAngebotAendern();
  const angebotLoeschen = useAngebotLoeschen();
  const rechnungen = useAusgaben({ massnahme_id: m.id });
  const [rechnung, setRechnung] = useState(false);
  const [ang, setAng] = useState({ anbieter: "", gewerk: "", betrag: "" });
  const [budget, setBudget] = useState(betragAlsText(m.budget));
  const fehler = aendern.error ?? loeschen.error ?? angebotNeu.error;

  return (
    <Panel titel={m.titel} aktionen={<Button groesse="klein" variante="leise" onClick={schliessen}>Schließen</Button>}>
      <div className="flex flex-col gap-4 px-4 pb-4">
        {m.hinweise.map((h) => <Hinweis key={h} art="warnung">{h}</Hinweis>)}
        <div className="flex flex-wrap items-end gap-3">
          <Feld label="Status">
            <Auswahl value={m.status} onChange={(e) => aendern.mutate({ id: m.id, body: { status: e.target.value as "gemeldet" | "beauftragt" | "in_arbeit" | "erledigt" | "verworfen" } })}>
              {STATUS.map(([k, n]) => <option key={k} value={k}>{n}</option>)}
            </Auswahl>
          </Feld>
          <Feld label="Budget (€)"><BetragEingabe value={budget} onChange={(e) => setBudget(e.target.value)} onBlur={() => aendern.mutate({ id: m.id, body: { budget: parseBetrag(budget) } })} className="w-32" /></Feld>
          <span className="pb-2 text-[13px] text-muted">
            gemeldet <Datum iso={m.gemeldet_am} />{m.beauftragt_am ? <> · beauftragt <Datum iso={m.beauftragt_am} /></> : null}{m.erledigt_am ? <> · erledigt <Datum iso={m.erledigt_am} /></> : null}
          </span>
        </div>

        {m.einheit_id != null ? <MassnahmeRaeume massnahme={m} einheitId={m.einheit_id} /> : null}

        <section aria-label="Angebote" className="flex flex-col">
          <h3 className="m-0 mb-1 text-[13px] font-semibold">Angebote</h3>
          {m.angebote.map((a) => (
            <div key={a.id} className="flex items-center justify-between gap-3 border-t border-line-soft py-1.5 text-sm">
              <span>{a.anbieter}{a.gewerk ? <span className="text-muted"> · {a.gewerk}</span> : null}</span>
              <span className="flex items-center gap-2">
                <Betrag wert={a.betrag} />
                <label className="flex items-center gap-1 text-[13px]"><input type="checkbox" checked={a.angenommen} onChange={(e) => angebotAendern.mutate({ id: a.id, body: { ...a, angenommen: e.target.checked } })} /> angenommen</label>
                <Button groesse="klein" variante="leise" aria-label="Angebot löschen" onClick={() => angebotLoeschen.mutate(a.id)}>×</Button>
              </span>
            </div>
          ))}
          <div className="mt-2 flex flex-wrap items-end gap-2">
            <Feld label="Anbieter"><Eingabe value={ang.anbieter} onChange={(e) => setAng({ ...ang, anbieter: e.target.value })} /></Feld>
            <Feld label="Gewerk" hinweis="optional"><Eingabe value={ang.gewerk} onChange={(e) => setAng({ ...ang, gewerk: e.target.value })} className="w-32" /></Feld>
            <Feld label="Angebot (€)"><BetragEingabe value={ang.betrag} onChange={(e) => setAng({ ...ang, betrag: e.target.value })} className="w-28" /></Feld>
            <Button disabled={!ang.anbieter.trim() || parseBetrag(ang.betrag) === null} onClick={async () => {
              await angebotNeu.mutateAsync({ massnahmeId: m.id, body: { anbieter: ang.anbieter.trim(), gewerk: ang.gewerk.trim() || null, betrag: parseBetrag(ang.betrag) ?? 0, angenommen: false } }).catch(() => undefined);
              setAng({ anbieter: "", gewerk: "", betrag: "" });
            }}>Angebot hinzufügen</Button>
          </div>
        </section>

        <section aria-label="Rechnungen" className="flex flex-col">
          <div className="mb-1 flex items-center justify-between">
            <h3 className="m-0 text-[13px] font-semibold">Rechnungen · <Betrag wert={m.rechnungen_summe} waehrung /></h3>
            <Button groesse="klein" variante="primaer" onClick={() => setRechnung(true)}>Rechnung erfassen</Button>
          </div>
          {rechnungen.data?.map((r) => (
            <div key={r.id} className="flex items-center justify-between border-t border-line-soft py-1.5 text-sm">
              <span><Datum iso={r.datum} /> · {r.lieferant || "ohne Lieferant"}{r.bezahlt_am ? "" : <span className="text-warn"> · offen</span>}</span>
              <Betrag wert={r.summe} />
            </div>
          ))}
        </section>

        <DokumenteBereich typ="massnahme" id={m.id} titel="Dokumente zur Maßnahme" vorschlagKategorie="rechnung" />
        {fehler ? <Hinweis art="fehler">{fehler.message}</Hinweis> : null}
        <Button variante="gefahr" className="self-start" onClick={() => loeschen.mutateAsync(m.id).then(schliessen).catch(() => undefined)}>Maßnahme löschen</Button>
      </div>
      {rechnung ? (
        <AusgabeDialog
          vorlage={{ immobilie_id: m.immobilie_id, einheit_id: m.einheit_id ?? null, lieferant: m.dienstleister ?? null, massnahme_id: m.id, positionen: [{ kategorie: "instandhaltung", betrag: 0, umlagefaehig: false }] }}
          schliessen={() => setRechnung(false)}
        />
      ) : null}
    </Panel>
  );
}
