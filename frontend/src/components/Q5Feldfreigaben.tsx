import { useId, useState } from "react";
import type { FormEvent } from "react";
import { useBenutzer } from "../api/benutzer";
import type { Benutzer } from "../api/benutzer";
import { ApiFehler } from "../api/client";
import { useQ5Abschluesse } from "../api/q5";
import type { Abschluss, Aufstellung, Kreis, Stammdaten } from "../api/q5";
import { q5FelderFreigeben, q5FeldfreigabeWiderrufen, useQ5Feldfreigaben } from "../api/q5Freigaben";
import type { Q5Feld, Q5Feldfreigabe } from "../api/q5Freigaben";
import { Auswahl, Button, Dialog, Eingabe, FehlerAnzeige, Feld, Hinweis, Laden, Panel, Tabelle, formatDatum, formatZeitpunkt } from "../design";
import { heute } from "../lib/zahlen";

const gemeinsam: readonly Q5Feld[] = ["einnahmen", "werbungskosten", "afa", "nicht_abziehbar"];
const persoenlich: readonly Q5Feld[] = [...gemeinsam, "sondereinnahmen", "sonderwerbungskosten", "afa_individuell", "ergaenzung"];
const feldnamen: Record<Q5Feld, string> = {
  einnahmen: "Gemeinsame Einnahmen", werbungskosten: "Gemeinsame Werbungskosten", afa: "Gemeinsame AfA",
  nicht_abziehbar: "Nicht abziehbar", sondereinnahmen: "Sondereinnahmen", sonderwerbungskosten: "Sonderwerbungskosten",
  afa_individuell: "Individuelle AfA", ergaenzung: "Ergänzung (Abzug)",
};

type Kontext = { kreis: Kreis; a: Aufstellung; stamm: Stammdaten; neuLaden: () => void };

function FreigabeForm({ abschluss, konten, gespeichert, neuLaden }: {
  abschluss: Abschluss; konten: Benutzer[]; gespeichert: () => Promise<void>; neuLaden: () => void;
}) {
  const [konto, setKonto] = useState("");
  const [bezug, setBezug] = useState("");
  const [person, setPerson] = useState("");
  const [ab, setAb] = useState(heute);
  const [laedt, setLaedt] = useState(false);
  const [fehler, setFehler] = useState<Error>();
  const [meldung, setMeldung] = useState("");
  const veraltet = fehler instanceof ApiFehler && fehler.status === 409;
  const feldwahl = bezug === "kreis" ? gemeinsam : person ? persoenlich : [];

  async function freigeben(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (laedt || veraltet) return;
    const formular = e.currentTarget;
    const werte = new FormData(formular);
    const erlaubteFelder = werte.getAll("feld");
    const felder = feldwahl.filter((feld) => erlaubteFelder.includes(feld)).map((feld) => ({
      feld, eigentuemer_id: bezug === "kreis" ? null : Number(person),
    }));
    const zweck = String(werte.get("zweck") ?? "").trim();
    const grundlage = String(werte.get("grundlage") ?? "").trim();
    setMeldung("");
    setFehler(undefined);
    if (!felder.length || !zweck || !grundlage) {
      setFehler(new Error("Wähle mindestens ein Feld und gib Zweck und Grundlage an."));
      return;
    }
    setLaedt(true);
    try {
      await q5FelderFreigeben(abschluss.kreis_id, abschluss.jahr, {
        abschluss_id: abschluss.id, benutzer_id: Number(konto), felder, zweck, grundlage,
        gueltig_ab: ab, gueltig_bis: String(werte.get("bis") ?? "") || null,
      });
      formular.reset();
      setKonto("");
      setBezug("");
      setPerson("");
      setAb(heute());
      await gespeichert();
      setMeldung("Feldfreigaben gespeichert.");
    } catch (error) {
      setFehler(error instanceof Error ? error : new Error("Die Freigabe konnte nicht gespeichert werden."));
    } finally {
      setLaedt(false);
    }
  }

  return (
    <form aria-label="Feldfreigabe erteilen" onSubmit={(e) => void freigeben(e)} className="grid gap-3 rounded-lg border border-line p-4">
      <p className="m-0 text-sm text-muted">Abschluss #{abschluss.id} · bestätigt am {formatZeitpunkt(abschluss.bestaetigt_am)}</p>
      <fieldset disabled={laedt || veraltet} className="m-0 grid gap-3 border-0 p-0">
        <div className="grid gap-3 sm:grid-cols-2">
          <Feld label="Empfängerkonto" hinweis="Das Konto braucht einen belegten persönlichen Anteil im Kreisjahr.">
            <Auswahl required value={konto} onChange={(e) => setKonto(e.target.value)}>
              <option value="">Konto wählen</option>
              {konten.map((b) => <option key={b.id} value={b.id}>{b.anzeigename} ({b.login})</option>)}
            </Auswahl>
          </Feld>
          <Feld label="Bezug der Felder">
            <Auswahl required value={bezug} onChange={(e) => { setBezug(e.target.value); setPerson(""); }}>
              <option value="">Bezug wählen</option>
              <option value="kreis">Gemeinsame Werte des Kreises</option>
              <option value="person">Anteil einer Person</option>
            </Auswahl>
          </Feld>
        </div>
        {bezug === "person" && <Feld label="Beteiligte Person">
          <Auswahl value={person} required onChange={(e) => setPerson(e.target.value)}>
            <option value="">Person wählen</option>
            {abschluss.daten.beteiligte.map((b) => <option key={b.eigentuemer_id} value={b.eigentuemer_id}>{b.name} (#{b.eigentuemer_id})</option>)}
          </Auswahl>
        </Feld>}
        {feldwahl.length > 0 && <fieldset key={`${konto}:${bezug}:${person}`} className="m-0 grid gap-2 rounded border border-line p-3 sm:grid-cols-2">
          <legend className="px-1 text-sm font-semibold">Felder</legend>
          {feldwahl.map((feld) => <label key={feld} className="flex gap-2 text-sm">
            <input type="checkbox" name="feld" value={feld} className="accent-accent focus-visible:ring-2 focus-visible:ring-accent" />{feldnamen[feld]}
          </label>)}
        </fieldset>}
        {bezug === "kreis" && <p className="m-0 text-sm text-muted">Ein gemeinsamer Wert erscheint erst, wenn die fremden Anteile dieses Feldes ebenfalls freigegeben sind.</p>}
        <div className="grid gap-3 sm:grid-cols-2">
          <Feld label="Zweck"><Eingabe name="zweck" required maxLength={2000} /></Feld>
          <Feld label="Grundlage"><Eingabe name="grundlage" required maxLength={2000} /></Feld>
          <Feld label="Gültig ab"><Eingabe type="date" required value={ab} onChange={(e) => setAb(e.target.value)} /></Feld>
          <Feld label="Gültig bis" hinweis="optional"><Eingabe type="date" name="bis" min={ab || undefined} /></Feld>
        </div>
        <Button type="submit" variante="primaer" className="justify-self-start">{laedt ? "Wird gespeichert …" : "Felder freigeben"}</Button>
      </fieldset>
      {fehler && <Hinweis art="fehler">{fehler.message}</Hinweis>}
      {veraltet && <Button className="justify-self-start" onClick={neuLaden}>Abschluss neu laden</Button>}
      {meldung && <Hinweis art="erfolg">{meldung}</Hinweis>}
    </form>
  );
}

function freigabeStatus(f: Q5Feldfreigabe, abschluesse: Abschluss[], aktuell?: Abschluss) {
  if (f.widerrufen_am) return `Widerrufen am ${formatZeitpunkt(f.widerrufen_am)}`;
  if (abschluesse.some((a) => a.id === f.abschluss_id && a.ersetzt_am)) return "Abschluss ersetzt";
  if (!aktuell) return "Abschluss derzeit nicht bestätigt";
  if (f.abschluss_id !== aktuell.id) return "Anderer Abschluss";
  if (f.gueltig_ab > heute()) return "Geplant";
  if (f.gueltig_bis && f.gueltig_bis < heute()) return "Abgelaufen";
  return "Im Gültigkeitszeitraum";
}

function FreigabeVerwaltung({ kreis, a, stamm, neuLaden }: Kontext) {
  const abschluesseLaden = a.status !== "nicht_unterstuetzt";
  const abschluesse = useQ5Abschluesse(kreis.id, abschluesseLaden);
  const benutzer = useBenutzer();
  const liste = useQ5Feldfreigaben(kreis.id, a.jahr);
  const [auswahl, setAuswahl] = useState<Q5Feldfreigabe>();
  const [laedt, setLaedt] = useState(false);
  const [fehler, setFehler] = useState("");
  const [meldung, setMeldung] = useState("");
  const aktuell = a.status === "vollstaendig_zur_pruefung" ? abschluesse.data?.find((z) => (
    z.jahr === a.jahr && z.ersetzt_am === null && z.version === a.version
  )) : undefined;
  const konten = benutzer.data?.filter((b) => b.aktiv && b.rollen.includes("eigentuemer"));
  const kontoname = (id: number) => benutzer.data?.find((b) => b.id === id)?.login ?? `Konto #${id}`;
  const namensbezug = (id?: number | null) => id == null ? "Gemeinsame Werte" : (
    stamm.eigentuemer.find((p) => p.id === id)?.name ?? `Person #${id}`
  );

  async function widerrufen(f: Q5Feldfreigabe) {
    if (laedt) return;
    setFehler("");
    setMeldung("");
    setLaedt(true);
    try {
      await q5FeldfreigabeWiderrufen(f.id);
      setAuswahl(undefined);
      await liste.refetch();
      setMeldung("Feldfreigabe widerrufen.");
    } catch (error) {
      setFehler(error instanceof Error ? error.message : "Die Freigabe konnte nicht widerrufen werden.");
    } finally {
      setLaedt(false);
    }
  }

  return <div className="grid gap-4 px-4 pb-4">
    <p className="m-0 text-sm text-muted">{kreis.name} · Steuerjahr {a.jahr}</p>
    {(liste.isPending || benutzer.isPending || (abschluesseLaden && abschluesse.isPending)) && <Laden />}
    {liste.isError && <FehlerAnzeige fehler={liste.error} erneut={() => void liste.refetch()} />}
    {benutzer.isError && <FehlerAnzeige fehler={benutzer.error} erneut={() => void benutzer.refetch()} />}
    {abschluesseLaden && abschluesse.isError && <FehlerAnzeige fehler={abschluesse.error} erneut={() => void abschluesse.refetch()} />}
    {meldung && <Hinweis art="erfolg">{meldung}</Hinweis>}
    {liste.data && <Tabelle mindestbreite={950} zeilen={liste.data} schluessel={(f) => f.id} leer="Für dieses Kreisjahr sind keine Feldfreigaben erteilt." spalten={[
      { kopf: "Empfänger", breite: "minmax(130px,1fr)", zelle: (f) => kontoname(f.benutzer_id) },
      { kopf: "Feld und Bezug", breite: "minmax(170px,1fr)", zelle: (f) => <>{feldnamen[f.feld]}<br /><span className="text-muted">{namensbezug(f.eigentuemer_id)}</span></> },
      { kopf: "Zweck und Grundlage", breite: "minmax(160px,1.2fr)", zelle: (f) => <div className="break-words">{f.zweck}<br /><span className="text-muted">{f.grundlage}</span></div> },
      { kopf: "Abschluss und Gültigkeit", breite: "minmax(175px,1fr)", zelle: (f) => <>#{f.abschluss_id}<br />{formatDatum(f.gueltig_ab)} bis {f.gueltig_bis ? formatDatum(f.gueltig_bis) : "offen"}</> },
      { kopf: "Status", breite: "minmax(180px,1fr)", zelle: (f) => freigabeStatus(f, abschluesse.data ?? [], aktuell) },
      { kopf: "Aktion", breite: "125px", zelle: (f) => !f.widerrufen_am && <Button groesse="klein" onClick={() => {
        setFehler(""); setAuswahl(f);
      }}>Widerrufen</Button> },
    ]} />}
    {!aktuell && (!abschluesseLaden || abschluesse.isSuccess) && <Hinweis>Für neue Freigaben braucht dieses Kreisjahr einen aktuell bestätigten Abschluss.</Hinweis>}
    {aktuell && konten?.length === 0 && <Hinweis>Lege zuerst unter Einstellungen ein aktives Eigentümerkonto an.</Hinweis>}
    {aktuell && !!konten?.length && <FreigabeForm key={aktuell.id} abschluss={aktuell} konten={konten}
      gespeichert={async () => { setMeldung(""); await liste.refetch(); }} neuLaden={neuLaden} />}
    {auswahl && <Dialog offen titel="Feldfreigabe widerrufen" beiSchliessen={() => setAuswahl(undefined)} schliessenGesperrt={laedt}
      aktionen={<><Button variante="leise" disabled={laedt} onClick={() => setAuswahl(undefined)}>Abbrechen</Button>
        <Button variante="primaer" disabled={laedt} onClick={() => void widerrufen(auswahl)}>Widerrufen</Button></>}>
      <div className="grid gap-3">
        <p className="m-0">Widerrufe „{feldnamen[auswahl.feld]}“ ({namensbezug(auswahl.eigentuemer_id)}) für {kontoname(auswahl.benutzer_id)}, Abschluss #{auswahl.abschluss_id}.</p>
        <p className="m-0 text-muted">Der Widerruf betrifft diese einzelne Freigabe. Weitere Freigaben desselben Feldes gelten nach ihrem eigenen Zeitraum.</p>
        {fehler && <Hinweis art="fehler">{fehler}</Hinweis>}
      </div>
    </Dialog>}
  </div>;
}

export function Q5Feldfreigaben(kontext: Kontext) {
  const [offen, setOffen] = useState(false);
  const id = useId();
  return <Panel titel="Feldfreigaben" aktionen={
    <Button aria-expanded={offen} aria-controls={id} onClick={() => setOffen(!offen)}>
      {offen ? "Freigaben ausblenden" : "Freigaben verwalten"}
    </Button>
  }>
    <div id={id} hidden={!offen}>{offen && <FreigabeVerwaltung {...kontext} />}</div>
  </Panel>;
}
