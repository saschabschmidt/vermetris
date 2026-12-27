// Wiederkehrende Kosten: Vorlagen und Serientermine.
import { useState } from "react";
import { Auswahl, Betrag, BetragEingabe, Button, Datum, Dialog, Eingabe, Feld, Hinweis, Panel, formatEUR } from "../design";
import { neueAnlageId, serienkontoWert, TURNUS, useSerienkonten, useVorlageLoeschen, useVorlageSpeichern, useVorlagen } from "../api/bewirtschaftung";
import type { SerienArt, Vorlage } from "../api/bewirtschaftung";
import { useVorlagengruppen } from "../api/ausgabengruppen";
import { useKategorien } from "../api/ausgaben";
import { einheitName, useEinheiten, useImmobilien } from "../api/stammdaten";
import { betragAlsText, heute, parseBetrag } from "../lib/zahlen";
import { AusgabengruppeDialog } from "./AusgabengruppeDialog";
import { SerienDialog } from "./SerienDialog";
import { Serienkonto } from "./Serienkonto";

export function WiederkehrendeKosten() {
  const vorlagen = useVorlagen();
  const gruppen = useVorlagengruppen();
  const [gruppe, setGruppe] = useState<number | "neu" | null>(null);
  const loeschen = useVorlageLoeschen();
  const [frage, setFrage] = useState<Vorlage | null>(null);
  const [dialog, setDialog] = useState<Vorlage | "neu" | null>(null);
  const [serie, setSerie] = useState<{ art: SerienArt; id: number } | null>(null);

  return (
    <Panel titel="Wiederkehrende Kosten" aktionen={<div className="flex flex-wrap gap-2">
      <Button groesse="klein" onClick={() => setGruppe("neu")}>Vorlagengruppe anlegen</Button>
      <Button groesse="klein" onClick={() => setDialog("neu")}>Vorlage anlegen</Button>
    </div>}>
      <div className="flex flex-col gap-3 px-4 pb-4">
        {gruppen.isError && <Hinweis art="fehler">{gruppen.error.message}</Hinweis>}
        {vorlagen.isError && <Hinweis art="fehler">{vorlagen.error.message}</Hinweis>}
        {!vorlagen.data?.length && !gruppen.data?.length ? (
          <p className="m-0 text-sm text-muted">Lege eine Vorlage für Grundsteuer, Versicherungen oder Hausgeld an.</p>
        ) : (
          <ul className="m-0 list-none p-0" aria-label="Vorlagen">
            {gruppen.data?.map((g) => (
              <li key={`gruppe-${g.id}`} className="flex items-center justify-between gap-3 border-t border-line-soft py-1.5 text-sm">
                <button type="button" onClick={() => setGruppe(g.id)} className="bg-transparent p-0 text-left text-ink">
                  <span className="font-semibold">{g.bezeichnung}</span>
                  <span className="text-muted"> · {g.einheiten_anzahl} Einheiten · {TURNUS.find(([k]) => k === g.turnus)?.[1]} ab <Datum iso={g.erster_termin} /></span>
                </button>
                <span className="flex items-center gap-2">
                  <Betrag wert={Number(g.gesamtbetrag)} />
                  <Button groesse="klein" onClick={() => setSerie({ art: "gruppe", id: g.id })}>Termine</Button>
                </span>
              </li>
            ))}
            {vorlagen.data?.map((v) => (
              <li key={v.id} className="flex items-center justify-between gap-3 border-t border-line-soft py-1.5 text-sm">
                <button type="button" onClick={() => setDialog(v)} className="bg-transparent p-0 text-left text-ink">
                  <span className="font-semibold">{v.bezeichnung}</span>
                  <span className="text-muted"> · {TURNUS.find(([k]) => k === v.turnus)?.[1]} ab <Datum iso={v.erster_termin} /></span>
                </button>
                <span className="flex items-center gap-2">
                  <Betrag wert={v.summe} />
                  <Button groesse="klein" onClick={() => setSerie({ art: "einzel", id: v.id })}>Termine</Button>
                  <Button groesse="klein" variante="leise" aria-label={`${v.bezeichnung} löschen`} onClick={() => { loeschen.reset(); setFrage(v); }}>×</Button>
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
      {gruppe !== null && <AusgabengruppeDialog art="vorlage" id={gruppe === "neu" ? undefined : gruppe}
        schliessen={() => setGruppe(null)} nachAnlage={(id) => { setGruppe(null); setSerie({ art: "gruppe", id }); }} />}
      {dialog && <VorlageDialog vorlage={dialog === "neu" ? undefined : dialog} schliessen={() => setDialog(null)}
        nachAnlage={(id) => { setDialog(null); setSerie({ art: "einzel", id }); }} />}
      {serie && <SerienDialog art={serie.art} id={serie.id} schliessen={() => setSerie(null)} />}
      {frage && (
        <Dialog offen titel="Wiederkehrende Kosten löschen" beiSchliessen={() => setFrage(null)} schliessenGesperrt={loeschen.isPending}
          aktionen={<>
            <Button disabled={loeschen.isPending} onClick={() => setFrage(null)}>Abbrechen</Button>
            <Button variante="gefahr" disabled={loeschen.isPending} onClick={() => loeschen.mutate(frage.id, { onSuccess: () => setFrage(null) })}>Löschen</Button>
          </>}>
          <div className="flex flex-col gap-3">
            <p className="m-0">
              „{frage.bezeichnung}“ ({TURNUS.find(([k]) => k === frage.turnus)?.[1]} {formatEUR(frage.summe)}) wird gelöscht, künftige Termine entfallen.
              Schon erfasste Ausgaben bleiben erhalten, gehören dann aber zu keiner Serie mehr.
            </p>
            <p className="m-0">Läuft die Zahlung nur aus, trage stattdessen einen letzten Termin ein.</p>
            {loeschen.isError ? <Hinweis art="fehler">{loeschen.error.message}</Hinweis> : null}
          </div>
        </Dialog>
      )}
    </Panel>
  );
}

function VorlageDialog({ vorlage, schliessen, nachAnlage }: {
  vorlage?: Vorlage; schliessen: () => void; nachAnlage: (id: number) => void;
}) {
  const immobilien = useImmobilien();
  const einheiten = useEinheiten();
  const kategorien = useKategorien();
  const speichern = useVorlageSpeichern();
  const [anlageId] = useState(neueAnlageId);
  const [kontowahl, setKontowahl] = useState<number | null | undefined>(vorlage ? vorlage.bankkonto_id ?? null : undefined);
  const [w, setW] = useState({
    bezeichnung: vorlage?.bezeichnung ?? "",
    immobilie_id: vorlage ? String(vorlage.immobilie_id) : "",
    einheit_id: vorlage?.einheit_id ? String(vorlage.einheit_id) : "",
    lieferant: vorlage?.lieferant ?? "",
    turnus: vorlage?.turnus ?? "monatlich",
    erster_termin: vorlage?.erster_termin ?? heute(),
    letzter_termin: vorlage?.letzter_termin ?? "",
  });
  const [pos, setPos] = useState((vorlage?.positionen ?? [{ kategorie: "grundsteuer", betrag: 0, umlagefaehig: true }]).map((p) => ({ kategorie: p.kategorie, betrag: p.betrag ? betragAlsText(p.betrag) : "", umlagefaehig: p.umlagefaehig ?? false })));
  const einheitId = Number(w.einheit_id);
  const immobilieId = Number(w.immobilie_id);
  const objektEinheiten = einheiten.data?.filter((e) => e.immobilie_id === immobilieId) ?? [];
  const konten = useSerienkonten(einheitId ? [einheitId] : [], objektEinheiten.map((e) => e.id));
  const bankkontoId = serienkontoWert(konten.konten, kontowahl);
  const grund = kategorien.data?.grund ?? [];
  const ok = w.bezeichnung.trim() && w.immobilie_id && pos.every((p) => parseBetrag(p.betrag));
  return (
    <Dialog offen breit titel={vorlage ? "Vorlage bearbeiten" : "Vorlage anlegen"} beiSchliessen={schliessen}>
      <form
        aria-label="Vorlage"
        className="flex flex-col gap-3"
        onSubmit={async (e) => {
          e.preventDefault();
          if (!ok || speichern.isPending) return;
          await speichern.mutateAsync({
            id: vorlage?.id, anlageId,
            body: {
              bezeichnung: w.bezeichnung.trim(), immobilie_id: immobilieId, einheit_id: einheitId || null, bankkonto_id: bankkontoId, lieferant: w.lieferant.trim() || null,
              turnus: w.turnus as VorlageTurnus, erster_termin: w.erster_termin, letzter_termin: w.letzter_termin || null,
              positionen: pos.map((p) => ({ kategorie: p.kategorie, betrag: parseBetrag(p.betrag) ?? 0, umlagefaehig: p.umlagefaehig })),
            },
          }).then((v) => vorlage ? schliessen() : nachAnlage(v.id)).catch(() => undefined);
        }}
      >
        <div className="grid grid-cols-2 gap-3">
          <Feld label="Bezeichnung"><Eingabe value={w.bezeichnung} onChange={(e) => setW({ ...w, bezeichnung: e.target.value })} placeholder="z. B. Grundsteuer" /></Feld>
          <Feld label="Objekt">
            <Auswahl value={w.immobilie_id} onChange={(e) => { setW({ ...w, immobilie_id: e.target.value, einheit_id: "" }); setKontowahl(undefined); }}>
              <option value="">Bitte wählen</option>
              {immobilien.data?.map((i) => <option key={i.id} value={i.id}>{i.name}</option>)}
            </Auswahl>
          </Feld>
          <Feld label="Einheit">
            <Auswahl value={w.einheit_id} onChange={(e) => { setW({ ...w, einheit_id: e.target.value }); setKontowahl(undefined); }}>
              <option value="">Gesamtes Objekt</option>
              {objektEinheiten.map((e) =>
                <option key={e.id} value={e.id}>{einheitName(e)}</option>)}
            </Auswahl>
          </Feld>
          <Serienkonto {...konten} wert={bankkontoId} aendern={setKontowahl} />
          <Feld label="Lieferant" hinweis="optional"><Eingabe value={w.lieferant} onChange={(e) => setW({ ...w, lieferant: e.target.value })} /></Feld>
          <Feld label="Turnus">
            <Auswahl value={w.turnus} onChange={(e) => setW({ ...w, turnus: e.target.value })}>
              {TURNUS.map(([k, n]) => <option key={k} value={k}>{n}</option>)}
            </Auswahl>
          </Feld>
          <Feld label="Erster Termin"><Eingabe type="date" value={w.erster_termin} onChange={(e) => setW({ ...w, erster_termin: e.target.value })} /></Feld>
          <Feld label="Letzter Termin" hinweis="optional"><Eingabe type="date" value={w.letzter_termin} onChange={(e) => setW({ ...w, letzter_termin: e.target.value })} /></Feld>
        </div>
        {pos.map((p, i) => (
          <div key={i} className="flex flex-wrap items-end gap-2">
            <Feld label="Kategorie">
              <Auswahl value={p.kategorie} onChange={(e) => setPos(pos.map((x, j) => (j === i ? { ...x, kategorie: e.target.value, umlagefaehig: grund.find((k) => k.schluessel === e.target.value)?.umlagefaehig ?? false } : x)))}>
                {grund.map((k) => <option key={k.schluessel} value={k.schluessel}>{k.name}</option>)}
              </Auswahl>
            </Feld>
            <Feld label="Betrag (€)"><BetragEingabe value={p.betrag} onChange={(e) => setPos(pos.map((x, j) => (j === i ? { ...x, betrag: e.target.value } : x)))} className="w-28" /></Feld>
            <label className="flex items-center gap-1.5 pb-2 text-[13px]"><input type="checkbox" checked={p.umlagefaehig} onChange={(e) => setPos(pos.map((x, j) => (j === i ? { ...x, umlagefaehig: e.target.checked } : x)))} /> umlagefähig</label>
          </div>
        ))}
        <Button groesse="klein" className="self-start" onClick={() => setPos([...pos, { kategorie: "sonstiges", betrag: "", umlagefaehig: false }])}>Position hinzufügen</Button>
        {speichern.isError ? <Hinweis art="fehler">{speichern.error.message}</Hinweis> : null}
        <div className="flex justify-end gap-2">
          <Button variante="leise" onClick={schliessen}>Abbrechen</Button>
          <Button type="submit" variante="primaer" disabled={!ok || speichern.isPending}>Speichern</Button>
        </div>
      </form>
    </Dialog>
  );
}

type VorlageTurnus = "monatlich" | "vierteljaehrlich" | "halbjaehrlich" | "jaehrlich";
