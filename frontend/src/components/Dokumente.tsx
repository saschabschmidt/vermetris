// Dokumente eines Vertrags, Objekts, einer Einheit oder eines Darlehens (Plan-Schritt 2.6).
import { useRef, useState } from "react";
import type { DragEvent } from "react";
import { Auswahl, Button, Datum, Dialog, Eingabe, FehlerAnzeige, Feld, Hinweis, Laden, Panel } from "../design";
import { dateiUrl, groesseText, useAblage, useDokumentAendern, useDokumentLoeschen, useDokumente, useHochladen, useKategorien, usePruefen, useWiederherstellen } from "../api/dokumente";
import type { Dokument, ZielTyp } from "../api/dokumente";
import { ApiFehler } from "../api/client";

const ERLAUBT = ".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png";
const MAX_MB = 25;

export function DokumenteBereich({ typ, id, titel = "Dokumente", vorschlagKategorie = "sonstiges" }: { typ: ZielTyp; id: number; titel?: string; vorschlagKategorie?: string }) {
  const [papierkorb, setPapierkorb] = useState(false);
  const liste = useDokumente(typ, id, papierkorb);
  const ablage = useAblage();
  const kategorien = useKategorien();
  const loeschen = useDokumentLoeschen();
  const wiederherstellen = useWiederherstellen();
  const pruefen = usePruefen();
  const [zuLoeschen, setZuLoeschen] = useState<Dokument | null>(null);
  const [bearbeiten, setBearbeiten] = useState<Dokument | null>(null);
  const [pruefErgebnis, setPruefErgebnis] = useState<Record<number, boolean>>({});

  const kat = (schluessel: string) => kategorien.data?.[schluessel] ?? schluessel;

  return (
    <Panel
      titel={papierkorb ? `${titel} · Papierkorb` : titel}
      aktionen={
        <Button groesse="klein" variante="leise" aria-pressed={papierkorb} onClick={() => setPapierkorb((p) => !p)}>
          {papierkorb ? "Zurück zu den Dokumenten" : "Papierkorb"}
        </Button>
      }
    >
      {ablage.data && !ablage.data.verfuegbar ? (
        <div className="px-4 pb-3">
          <Hinweis art="fehler" titel="Dokumentenablage nicht erreichbar">{ablage.data.meldung}</Hinweis>
        </div>
      ) : null}

      {liste.isPending ? (
        <Laden />
      ) : liste.isError ? (
        <FehlerAnzeige fehler={liste.error} erneut={() => liste.refetch()} />
      ) : liste.data.length === 0 ? (
        <p className="m-0 px-4 pb-3 text-sm text-muted">{papierkorb ? "Der Papierkorb ist leer." : "Noch keine Dokumente."}</p>
      ) : (
        <ul className="m-0 list-none p-0" aria-label={titel}>
          {liste.data.map((d) => (
            <li key={d.id} className="flex flex-wrap items-center justify-between gap-3 border-t border-line-soft px-4 py-2.5 text-sm">
              <span className="flex min-w-0 flex-col">
                <a href={dateiUrl(d.id)} target="_blank" rel="noreferrer" className="truncate font-medium text-ink hover:underline">
                  {d.dateiname}
                </a>
                <span className="text-[12.5px] text-muted">
                  {kat(d.kategorie)}
                  {d.dokument_datum ? <> · <Datum iso={d.dokument_datum} /></> : null}
                  {" · "}
                  {groesseText(d.groesse)}
                  {d.beschreibung ? ` · ${d.beschreibung}` : ""}
                  {pruefErgebnis[d.id] === true ? <span className="text-ok"> · Prüfsumme in Ordnung</span> : null}
                  {pruefErgebnis[d.id] === false ? <span className="text-danger"> · Datei wurde verändert</span> : null}
                </span>
              </span>
              <span className="flex gap-1">
                {papierkorb ? (
                  <Button groesse="klein" onClick={() => wiederherstellen.mutate(d.id)} disabled={wiederherstellen.isPending}>Wiederherstellen</Button>
                ) : (
                  <>
                    <a href={dateiUrl(d.id, true)} className="inline-flex h-8 items-center rounded-lg px-3 text-[13px] text-muted no-underline hover:bg-raised hover:text-ink">Herunterladen</a>
                    <Button
                      groesse="klein"
                      variante="leise"
                      onClick={async () => {
                        const r = await pruefen.mutateAsync(d.id).catch(() => null);
                        if (r) setPruefErgebnis((p) => ({ ...p, [d.id]: r.unveraendert }));
                      }}
                    >
                      Prüfen
                    </Button>
                    <Button groesse="klein" variante="leise" aria-label={`${d.dateiname} bearbeiten`} onClick={() => setBearbeiten(d)}>Bearbeiten</Button>
                    <Button groesse="klein" variante="leise" aria-label={`${d.dateiname} löschen`} onClick={() => setZuLoeschen(d)}>Löschen</Button>
                  </>
                )}
              </span>
            </li>
          ))}
        </ul>
      )}
      {wiederherstellen.isError ? <div className="px-4 pb-3"><Hinweis art="fehler">{wiederherstellen.error.message}</Hinweis></div> : null}
      {pruefen.isError ? <div className="px-4 pb-3"><Hinweis art="fehler">{pruefen.error.message}</Hinweis></div> : null}

      {!papierkorb ? <Hochladen typ={typ} id={id} vorschlagKategorie={vorschlagKategorie} kategorien={kategorien.data ?? {}} /> : null}

      {bearbeiten ? <DokumentBearbeiten key={bearbeiten.id} dokument={bearbeiten} kategorien={kategorien.data ?? {}} schliessen={() => setBearbeiten(null)} /> : null}
      <Dialog
        offen={zuLoeschen !== null}
        titel="Dokument löschen?"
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
              In den Papierkorb
            </Button>
          </>
        }
      >
        <p className="m-0">„{zuLoeschen?.dateiname}“ wandert in den Papierkorb und lässt sich von dort wiederherstellen.</p>
        {loeschen.isError ? <div className="mt-3"><Hinweis art="fehler">{loeschen.error.message}</Hinweis></div> : null}
      </Dialog>
    </Panel>
  );
}

function DokumentBearbeiten({ dokument, kategorien, schliessen }: { dokument: Dokument; kategorien: Record<string, string>; schliessen: () => void }) {
  const aendern = useDokumentAendern();
  const [kategorie, setKategorie] = useState(dokument.kategorie);
  const [datum, setDatum] = useState(dokument.dokument_datum ?? "");
  const [beschreibung, setBeschreibung] = useState(dokument.beschreibung ?? "");
  return (
    <Dialog offen titel="Dokument bearbeiten" beiSchliessen={schliessen} aktionen={<>
      <Button variante="leise" onClick={schliessen}>Abbrechen</Button>
      <Button variante="primaer" disabled={aendern.isPending} onClick={() => aendern.mutate(
        { id: dokument.id, body: { kategorie, dokument_datum: datum || null, beschreibung: beschreibung.trim() || null } }, { onSuccess: schliessen },
      )}>Speichern</Button>
    </>}>
      <div className="flex flex-col gap-3">
        <p className="m-0 break-all">{dokument.dateiname}</p>
        <Feld label="Kategorie">
          <Auswahl value={kategorie} onChange={(e) => setKategorie(e.target.value)}>
            {Object.entries(kategorien).map(([wert, text]) => <option key={wert} value={wert}>{text}</option>)}
          </Auswahl>
        </Feld>
        <Feld label="Datum des Dokuments" hinweis="optional"><Eingabe type="date" value={datum} onChange={(e) => setDatum(e.target.value)} /></Feld>
        <Feld label="Beschreibung" hinweis="optional"><Eingabe value={beschreibung} onChange={(e) => setBeschreibung(e.target.value)} /></Feld>
        <p className="m-0 text-[12.5px] text-muted">Eine Änderung beendet die Freigabe des Dokuments für Eigentümer. Bei Bedarf danach neu freigeben.</p>
        {aendern.isError ? <Hinweis art="fehler">{aendern.error.message}</Hinweis> : null}
      </div>
    </Dialog>
  );
}

function Hochladen({ typ, id, vorschlagKategorie, kategorien }: { typ: ZielTyp; id: number; vorschlagKategorie: string; kategorien: Record<string, string> }) {
  const hochladen = useHochladen();
  const eingabe = useRef<HTMLInputElement>(null);
  const [datei, setDatei] = useState<File | null>(null);
  const [kategorie, setKategorie] = useState(vorschlagKategorie);
  const [datum, setDatum] = useState("");
  const [beschreibung, setBeschreibung] = useState("");
  const [ziehen, setZiehen] = useState(false);
  const [lokalerFehler, setLokalerFehler] = useState<string | null>(null);
  const [erfolg, setErfolg] = useState<string | null>(null);

  const waehlen = (f: File | undefined) => {
    setErfolg(null);
    hochladen.reset();
    if (!f) return;
    if (f.size > MAX_MB * 1024 * 1024) {
      setLokalerFehler(`Die Datei ist größer als ${MAX_MB} MB.`);
      setDatei(null);
      return;
    }
    setLokalerFehler(null);
    setDatei(f);
  };

  const fallenLassen = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setZiehen(false);
    waehlen(e.dataTransfer.files[0]);
  };

  const absenden = async () => {
    if (!datei) return;
    try {
      const dok = await hochladen.mutateAsync({ datei, objekt_typ: typ, objekt_id: id, kategorie, dokument_datum: datum || undefined, beschreibung: beschreibung.trim() || undefined });
      setErfolg(`„${dok.dateiname}“ wurde abgelegt.`);
      setDatei(null);
      setBeschreibung("");
      if (eingabe.current) eingabe.current.value = "";
    } catch {
      // Meldung erscheint unten
    }
  };

  return (
    <div className="flex flex-col gap-3 border-t border-line px-4 py-4">
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setZiehen(true);
        }}
        onDragLeave={() => setZiehen(false)}
        onDrop={fallenLassen}
        className={`flex flex-wrap items-center justify-between gap-3 rounded-lg border border-dashed px-4 py-3 text-sm ${ziehen ? "border-accent bg-accent-soft" : "border-line"}`}
      >
        <span className="text-muted">{datei ? <span className="text-ink">{datei.name} · {(datei.size / 1024).toFixed(0)} KB</span> : "PDF, JPG oder PNG hierher ziehen (bis 25 MB)"}</span>
        <label className="inline-flex h-8 cursor-pointer items-center rounded-lg border border-line px-3 text-[13px] text-ink hover:bg-raised">
          Datei auswählen
          <input ref={eingabe} type="file" accept={ERLAUBT} className="sr-only" onChange={(e) => waehlen(e.target.files?.[0])} aria-label="Datei auswählen" />
        </label>
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <Feld label="Kategorie">
          <Auswahl value={kategorie} onChange={(e) => setKategorie(e.target.value)}>
            {Object.entries(kategorien).map(([wert, text]) => <option key={wert} value={wert}>{text}</option>)}
          </Auswahl>
        </Feld>
        <Feld label="Datum des Dokuments" hinweis="optional"><Eingabe type="date" value={datum} onChange={(e) => setDatum(e.target.value)} /></Feld>
        <Feld label="Beschreibung" hinweis="optional"><Eingabe value={beschreibung} onChange={(e) => setBeschreibung(e.target.value)} className="min-w-56" /></Feld>
        <Button variante="primaer" disabled={!datei || hochladen.isPending} onClick={absenden}>{hochladen.isPending ? "Wird hochgeladen …" : "Hochladen"}</Button>
      </div>
      {lokalerFehler ? <Hinweis art="fehler">{lokalerFehler}</Hinweis> : null}
      {hochladen.isError ? (
        <Hinweis art={hochladen.error instanceof ApiFehler && hochladen.error.status === 409 ? "warnung" : "fehler"} titel="Nicht hochgeladen">
          {hochladen.error.message}
        </Hinweis>
      ) : null}
      {erfolg ? <Hinweis art="erfolg">{erfolg}</Hinweis> : null}
    </div>
  );
}
