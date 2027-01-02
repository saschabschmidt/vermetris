// Übergaben eines Mietvertrags: vorbereiten, ausdrucken, nachtragen, Scan und Fotos hinterlegen, abschließen.
import { useState } from "react";
import { Link } from "react-router-dom";
import { dateiUrl, useDokumente, useHochladen, vorschauUrl } from "../api/dokumente";
import type { Mietvertrag } from "../api/stammdaten";
import {
  UEBERGABE_ART, UNTERSCHRIFT, protokollUrl, useFotoLoeschen, useFotoUmordnen, useFotoZuordnen, useFristAbhaken, useNachtragAnlegen, useScanSetzen,
  useUebergabeAnlegen, useUebergabeFristen, useUebergabeLoeschen, useUebergaben,
} from "../api/uebergaben";
import type { Uebergabe } from "../api/uebergaben";
import { Auswahl, Button, Datum, Dialog, Eingabe, FehlerAnzeige, Feld, Hinweis, Laden, Panel, StatusAnzeige, formatDatum, utcZeit } from "../design";
import BelegAuswahl from "./BelegAuswahl";
import { UebergabeFormular } from "./UebergabeFormular";
import { WohnungsgeberDialog } from "./Wohnungsgeberbestaetigung";

const knopfLink = "inline-flex h-8 items-center rounded-lg border border-line px-3 text-[13px] text-ink no-underline hover:bg-raised";

function FotoLoeschen({ uebergabe: u, fotoId, schliessen }: { uebergabe: Uebergabe; fotoId: number; schliessen: () => void }) {
  const loeschen = useFotoLoeschen(u.id);
  const [grund, setGrund] = useState("");
  const fertig = u.status === "abgeschlossen";
  const stelle = u.fotos.findIndex((f) => f.id === fotoId);
  return (
    <Dialog offen titel={`Foto ${stelle + 1} löschen?`} beiSchliessen={schliessen} schliessenGesperrt={loeschen.isPending} ohneVerlustschutz aktionen={<>
      <Button variante="leise" disabled={loeschen.isPending} onClick={schliessen}>Abbrechen</Button>
      <Button variante="gefahr" disabled={loeschen.isPending || (fertig && grund.trim().length < 5)}
        onClick={() => loeschen.mutate({ fotoId, grund }, { onSuccess: schliessen })}>Löschen</Button>
    </>}>
      <div className="flex flex-col gap-3">
        <p className="m-0">
          Das Foto kommt in den Papierkorb unter „Unterlagen“.{stelle >= 0 && stelle < u.fotos.length - 1 ? " Die Fotos danach bekommen eine neue Nummer." : ""}
          {fertig ? " Die Löschung steht im Änderungsprotokoll." : ""}
        </p>
        {fertig ? <Feld label="Begründung" hinweis="mindestens 5 Zeichen"><Eingabe value={grund} maxLength={500} onChange={(e) => setGrund(e.target.value)} /></Feld> : null}
        {loeschen.isError ? <Hinweis art="fehler">{loeschen.error.message}</Hinweis> : null}
      </div>
    </Dialog>
  );
}

function Fotos({ uebergabe: u }: { uebergabe: Uebergabe }) {
  const hochladen = useHochladen();
  const zuordnen = useFotoZuordnen(u.id);
  const umordnen = useFotoUmordnen(u.id);
  const [zuLoeschen, setZuLoeschen] = useState<number | null>(null);
  const [raum, setRaum] = useState("");
  const [laeuft, setLaeuft] = useState("");
  const [fehler, setFehler] = useState<string[]>([]);
  const raeume = <>
    <option value="">Allgemein</option>
    {u.inhalt.raeume.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
  </>;
  const raumname = (id: string | null | undefined) => u.inhalt.raeume.find((r) => r.id === id)?.name ?? "Allgemein";

  // Nacheinander, damit die Reihenfolge der Auswahl erhalten bleibt; ein Fehler hält die übrigen Bilder nicht auf.
  const ablegen = async (dateien: File[]) => {
    const meldungen: string[] = [];
    for (const [nummer, datei] of dateien.entries()) {
      setLaeuft(`Foto ${nummer + 1} von ${dateien.length} wird hochgeladen …`);
      try {
        const dok = await hochladen.mutateAsync({ datei, objekt_typ: "mietvertrag", objekt_id: u.mietvertrag_id, kategorie: "foto",
          dokument_datum: u.uebergeben_am ?? undefined, beschreibung: `Übergabe zum ${UEBERGABE_ART[u.art]}, ${raumname(raum)}` });
        await zuordnen.mutateAsync({ dokument_id: dok.id, raum_id: raum || null });
      } catch (e) {
        meldungen.push(`${datei.name}: ${e instanceof Error ? e.message : "nicht hochgeladen"}`);
      }
    }
    setLaeuft("");
    setFehler(meldungen);
  };

  return (
    <section aria-label="Fotos zur Übergabe" className="flex flex-col gap-2">
      <div className="flex flex-wrap items-end gap-2">
        <Feld label="Fotos zu">
          <Auswahl value={raum} onChange={(e) => setRaum(e.target.value)} disabled={!!laeuft}>{raeume}</Auswahl>
        </Feld>
        <label className={`${knopfLink} h-9 cursor-pointer focus-within:ring-2 focus-within:ring-accent ${laeuft ? "pointer-events-none opacity-50" : ""}`}>
          Fotos hochladen
          <input type="file" multiple accept=".jpg,.jpeg,.png,image/jpeg,image/png" className="sr-only" aria-label="Fotos hochladen" disabled={!!laeuft}
            onChange={(e) => {
              const dateien = [...(e.target.files ?? [])];
              e.target.value = "";
              if (dateien.length) void ablegen(dateien);
            }} />
        </label>
        {laeuft ? <span role="status" className="pb-2 text-[12.5px] text-muted">{laeuft}</span> : null}
      </div>
      {fehler.length ? <Hinweis art="fehler" titel="Nicht alle Fotos wurden übernommen">{fehler.join(" ")}</Hinweis> : null}
      {u.fotos.length ? (
        <ul className="m-0 grid list-none grid-cols-[repeat(auto-fill,minmax(150px,1fr))] gap-3 p-0">
          {u.fotos.map((f, i) => (
            <li key={f.id} className="flex flex-col gap-1 text-[12.5px] text-muted">
              <a href={dateiUrl(f.dokument_id)} target="_blank" rel="noreferrer">
                <img src={vorschauUrl(f.dokument_id)} alt={`Foto ${i + 1}, ${raumname(f.raum_id)}`} loading="lazy" className="h-24 w-full rounded-lg border border-line object-cover" />
              </a>
              <span className="flex items-center gap-1.5">
                {i + 1}.
                <Auswahl aria-label={`Raum zu Foto ${i + 1}`} className="min-w-0 flex-1" disabled={umordnen.isPending} value={f.raum_id ?? ""}
                  onChange={(e) => umordnen.mutate({ fotoId: f.id, raum_id: e.target.value || null })}>{raeume}</Auswahl>
              </span>
              <span><Button groesse="klein" variante="leise" aria-label={`Foto ${i + 1} löschen`} disabled={umordnen.isPending} onClick={() => setZuLoeschen(f.id)}>Löschen</Button></span>
            </li>
          ))}
        </ul>
      ) : null}
      {umordnen.isError ? <Hinweis art="fehler">{umordnen.error.message}</Hinweis> : null}
      {zuLoeschen !== null ? <FotoLoeschen uebergabe={u} fotoId={zuLoeschen} schliessen={() => setZuLoeschen(null)} /> : null}
    </section>
  );
}

function Nachtrag({ uebergabe: u }: { uebergabe: Uebergabe }) {
  const anlegen = useNachtragAnlegen(u.id);
  const [text, setText] = useState("");
  return (
    <section aria-label="Nachträge" className="flex flex-col gap-2">
      {u.nachtraege.map((n) => (
        <p key={n.id} className="m-0 text-sm"><span className="text-muted">Nachtrag vom {formatDatum(utcZeit(n.erstellt_am).toLocaleDateString("sv-SE"))}:</span> {n.text}</p>
      ))}
      <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => {
        e.preventDefault();
        anlegen.mutate(text.trim(), { onSuccess: () => setText("") });
      }}>
        <Feld label="Nachtrag mit heutigem Datum">
          <Eingabe value={text} maxLength={2000} placeholder="z. B. ein später bemerkter Schaden" onChange={(e) => setText(e.target.value)} className="w-96 max-w-full" />
        </Feld>
        <Button type="submit" disabled={!text.trim() || anlegen.isPending}>Anfügen</Button>
      </form>
      {anlegen.isError ? <Hinweis art="fehler">{anlegen.error.message}</Hinweis> : null}
    </section>
  );
}

function Loeschen({ uebergabe: u, schliessen }: { uebergabe: Uebergabe; schliessen: () => void }) {
  const loeschen = useUebergabeLoeschen();
  const [grund, setGrund] = useState("");
  const fertig = u.status === "abgeschlossen";
  return (
    <Dialog offen titel="Übergabeprotokoll löschen?" beiSchliessen={schliessen} schliessenGesperrt={loeschen.isPending} ohneVerlustschutz aktionen={<>
      <Button variante="leise" onClick={schliessen}>Abbrechen</Button>
      <Button variante="gefahr" disabled={loeschen.isPending || (fertig && grund.trim().length < 5)}
        onClick={() => loeschen.mutate({ id: u.id, grund }, { onSuccess: schliessen })}>Löschen</Button>
    </>}>
      <div className="flex flex-col gap-3">
        <p className="m-0">Scan und Fotos bleiben in den Dokumenten des Vertrags.{fertig ? " Der bisherige Inhalt steht weiter im Änderungsprotokoll." : ""}</p>
        {fertig ? <Feld label="Begründung" hinweis="mindestens 5 Zeichen"><Eingabe value={grund} maxLength={500} onChange={(e) => setGrund(e.target.value)} /></Feld> : null}
        {loeschen.isError ? <Hinweis art="fehler">{loeschen.error.message}</Hinweis> : null}
      </div>
    </Dialog>
  );
}

function Karte({ uebergabe: u, bearbeiten }: { uebergabe: Uebergabe; bearbeiten: () => void }) {
  const dokumente = useDokumente("mietvertrag", u.mietvertrag_id);
  const scan = useScanSetzen(u.id);
  const frist = useFristAbhaken(u.id);
  const [dialog, setDialog] = useState<"loeschen" | "wohnungsgeber" | null>(null);
  const entwurf = u.status === "entwurf";
  const art = UEBERGABE_ART[u.art];
  const tag = u.uebergeben_am ?? u.termin_am;
  const mitWohnung = u.inhalt.raeume.some((r) => !["stellplatz", "garage"].includes(r.nutzung ?? ""));
  return (
    <article aria-label={`Übergabe zum ${art}`} className="flex flex-col gap-3 border-t border-line px-4 py-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="flex items-center gap-3">
          <strong>{art}{tag ? <> · <Datum iso={tag} /></> : null}</strong>
          <StatusAnzeige status={entwurf ? "offen" : "bezahlt"}>{entwurf ? "Entwurf" : "abgeschlossen"}</StatusAnzeige>
        </span>
        <span className="flex flex-wrap gap-2">
          {entwurf ? <Button groesse="klein" variante="primaer" onClick={bearbeiten}>Bearbeiten und nachtragen</Button> : null}
          {entwurf && !u.nachgetragen ? <a className={knopfLink} href={protokollUrl(u.id, true)}>Zum Ausdrucken (PDF)</a> : null}
          <a className={knopfLink} href={protokollUrl(u.id)}>Mit Angaben (PDF)</a>
          {u.art === "einzug" && !u.nachgetragen && mitWohnung ? <Button groesse="klein" variante="leise" onClick={() => setDialog("wohnungsgeber")}>Wohnungsgeberbestätigung</Button> : null}
          <Button groesse="klein" variante="leise" aria-label={`Übergabe zum ${art} löschen`} onClick={() => setDialog("loeschen")}>Löschen</Button>
        </span>
      </div>
      {u.hinweise.map((h) => <Hinweis key={h} art="warnung">{h}</Hinweis>)}
      {u.frist_bis ? (
        <span className="flex flex-wrap items-center gap-2 text-[13px] text-muted">
          {u.frist_erledigt_am ? <>Frist bis {formatDatum(u.frist_bis)}: erledigt seit {formatDatum(u.frist_erledigt_am)}</> : <>Vermetris erinnert ab 60 Tagen vor dem Fristende auf der Startseite.</>}
          <Button groesse="klein" variante="leise" disabled={frist.isPending} onClick={() => frist.mutate(!u.frist_erledigt_am)}>
            {u.frist_erledigt_am ? "Wieder erinnern" : "Keine Ansprüche offen"}
          </Button>
        </span>
      ) : null}
      {entwurf && u.offen.length ? (
        <div className="text-[13px] text-muted">
          Vor dem Abschließen fehlt noch:
          <ul className="m-0 pl-5">{u.offen.map((o) => <li key={o}>{o}</li>)}</ul>
        </div>
      ) : null}
      {!entwurf ? <p className="m-0 text-[13px] text-muted">{UNTERSCHRIFT[u.unterschrift]}{u.unterschrift_notiz ? `: ${u.unterschrift_notiz}` : ""}</p> : null}
      {u.notiz ? <p className="m-0 text-[13px] text-muted">Interne Notiz: {u.notiz}</p> : null}
      {entwurf || u.protokoll_dokument_id == null ? (
        <BelegAuswahl label="Unterschriebenes Protokoll" wert={u.protokoll_dokument_id} setzen={(id) => scan.mutate(id)} disabled={scan.isPending}
          dokumente={(dokumente.data ?? []).filter((d) => d.kategorie === "protokoll")} leer="Noch nicht hinterlegt"
          ziel={{ typ: "mietvertrag", id: u.mietvertrag_id, kategorie: "protokoll" }} />
      ) : <a href={dateiUrl(u.protokoll_dokument_id)} target="_blank" rel="noreferrer" className="self-start text-sm text-accent-text underline">Unterschriebenes Protokoll ansehen</a>}
      {scan.isError ? <Hinweis art="fehler">{scan.error.message}</Hinweis> : null}
      {frist.isError ? <Hinweis art="fehler">{frist.error.message}</Hinweis> : null}
      <Fotos uebergabe={u} />
      {!entwurf ? <Nachtrag uebergabe={u} /> : null}
      {dialog === "loeschen" ? <Loeschen uebergabe={u} schliessen={() => setDialog(null)} /> : null}
      {dialog === "wohnungsgeber" ? <WohnungsgeberDialog vertragId={u.mietvertrag_id} schliessen={() => setDialog(null)} /> : null}
    </article>
  );
}

export function UebergabenBereich({ vertrag }: { vertrag: Mietvertrag }) {
  const liste = useUebergaben(vertrag.id);
  const anlegen = useUebergabeAnlegen(vertrag.id);
  const [offen, setOffen] = useState<Uebergabe | null>(null);
  const neu = (art: Uebergabe["art"], nachgetragen = false) => anlegen.mutate({ art, nachgetragen }, { onSuccess: setOffen });
  const endet = !!(vertrag.kuendigung_zum || vertrag.enddatum);
  return (
    <Panel titel="Übergaben" aktionen={<>
      {liste.data && !liste.data.some((u) => u.art === "einzug") ? (
        <Button groesse="klein" variante="leise" disabled={anlegen.isPending} onClick={() => neu("einzug", true)}>Altes Einzugsprotokoll nachtragen</Button>
      ) : null}
      <Button groesse="klein" variante={endet ? "sekundaer" : "primaer"} disabled={anlegen.isPending} onClick={() => neu("einzug")}>Einzug vorbereiten</Button>
      <Button groesse="klein" variante={endet ? "primaer" : "sekundaer"} disabled={anlegen.isPending} onClick={() => neu("auszug")}>Auszug vorbereiten</Button>
    </>}>
      {anlegen.isError ? <div className="px-4 pb-3"><Hinweis art="fehler">{anlegen.error.message}</Hinweis></div> : null}
      {liste.isPending ? <Laden /> : liste.isError ? <FehlerAnzeige fehler={liste.error} erneut={() => liste.refetch()} /> : liste.data.length === 0 ? (
        <p className="m-0 px-4 pb-4 text-sm text-muted">
          Noch keine Übergabe. Vermetris schlägt Räume, Schlüssel und Zähler passend zur Einheit vor und erstellt das Protokoll zum Ausdrucken.
          Gibt es schon ein unterschriebenes Einzugsprotokoll, trage es nach; dann steht der Zustand beim Einzug später neben dem beim Auszug.
        </p>
      ) : liste.data.map((u) => <Karte key={u.id} uebergabe={u} bearbeiten={() => setOffen(u)} />)}
      {offen ? <UebergabeFormular key={offen.id} uebergabe={offen} schliessen={() => setOffen(null)} /> : null}
    </Panel>
  );
}

/** Startseite: Auszüge, deren Ansprüche in den nächsten 60 Tagen verjähren. */
export function UebergabeFristenBereich() {
  const fristen = useUebergabeFristen();
  if (fristen.isError) return <FehlerAnzeige fehler={fristen.error} titel="Fristen nach Auszügen konnten nicht geladen werden" />;
  if (!fristen.data?.length) return null;
  return (
    <Panel titel="Nach dem Auszug: Ansprüche verjähren bald">
      <ul className="m-0 flex list-none flex-col gap-2 px-4 pb-4 text-sm">
        {fristen.data.map((f) => (
          <li key={f.uebergabe_id}>
            <Link to={`/vertraege/${f.mietvertrag_id}?reiter=uebergabe`} className="text-accent-text underline">{f.mieter || "Vertrag"}</Link>
            <span className="block text-[13px] text-muted">
              Ersatzansprüche wegen Schäden nur bis <Datum iso={f.frist_bis} /> (§ 548 BGB) · Rückgabe am <Datum iso={f.rueckgabe_am} />
            </span>
          </li>
        ))}
      </ul>
    </Panel>
  );
}
